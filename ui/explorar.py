"""
explorar.py — `Explorador` para QML: BUSCAR, el esquema de los archivos sin índice y los nombres
del autocompletado, pedidos al proceso aparte (`core/analysis/motor.py`).

Nada de aquí trabaja en el hilo de la ventana: se manda el pedido por la tubería y la respuesta
vuelve por señal. Un solo proceso para todas las ventanas de CODE; arranca solo, en un hilo, la
primera vez que se le pide algo, y si muriera se vuelve a arrancar.
"""
from __future__ import annotations

import threading
import weakref

from PySide6.QtCore import Property, QObject, Signal, Slot
from PySide6.QtQml import QmlElement

from .. import __version__
from ..core.analysis import motor
from ..core.store import registry

QML_IMPORT_NAME = "chimera"
QML_IMPORT_MAJOR_VERSION = 1


class _Proceso:
    def __init__(self) -> None:
        self._candado = threading.Lock()
        self._conn = None
        self._proc = None
        self._arrancando = False
        self._previos: list[dict] = []
        self._clientes: weakref.WeakValueDictionary[int, Explorador] = weakref.WeakValueDictionary()

    def registrar(self, cliente: "Explorador") -> None:
        self._clientes[id(cliente)] = cliente

    def pedir(self, mensaje: dict) -> None:
        with self._candado:
            vivo = self._proc is not None and self._proc.is_alive() and self._conn is not None
            if not vivo:
                self._previos.append(mensaje)
                if not self._arrancando:
                    self._arrancando = True
                    threading.Thread(target=self._arrancar, name="motor-arranque", daemon=True).start()
                return
            conn = self._conn
        try:
            conn.send(mensaje)
        except (OSError, ValueError):
            with self._candado:
                self._proc = None
            self.pedir(mensaje)

    def _arrancar(self) -> None:
        # En un hilo: crear el proceso son ~100 ms que la ventana no tiene por qué esperar.
        try:
            # Aquí, en el hilo, y no arriba: importarlo son ~80 ms del arranque de la ventana.
            import multiprocessing
            contexto = multiprocessing.get_context("spawn")
            padre, hijo = contexto.Pipe(duplex=True)
            proc = contexto.Process(target=motor.servir, name="chimera-motor", daemon=True,
                                    args=(hijo, str(registry.HOME / "explorar"), __version__))
            proc.start()
            hijo.close()
        except Exception:  # noqa: BLE001 — sin proceso, BUSCAR y el autocompletado se quedan quietos
            with self._candado:
                self._arrancando = False
            return
        threading.Thread(target=self._escuchar, args=(padre,), name="motor-escucha", daemon=True).start()
        with self._candado:
            self._conn, self._proc, self._arrancando = padre, proc, False
            previos, self._previos = self._previos, []
        for mensaje in previos:
            try:
                padre.send(mensaje)
            except (OSError, ValueError):
                break

    def _escuchar(self, conn) -> None:
        while True:
            try:
                mensaje = conn.recv()
            except (EOFError, OSError):
                return
            cliente = self._clientes.get(mensaje.get("cliente"))
            if cliente is not None:
                cliente._llegar(mensaje)


_PROCESO = _Proceso()


@QmlElement
class Explorador(QObject):
    """Lo que ven BUSCAR, el esquema y el autocompletado. Todo vuelve por señal."""

    cambio = Signal()
    #: (pedido, datos de `explorar.buscar`)
    resultados = Signal(int, "QVariantMap")
    #: (pedido, datos de `explorar.relacionado`)
    relacionadoListo = Signal(int, "QVariantMap")
    #: (pedido, datos de `explorar.ficha`): la tarjeta al pasar el ratón
    fichaLista = Signal(int, "QVariantMap")
    #: (pedido, ruta, [{name, kind, line, sig}])
    simbolosListos = Signal(int, str, "QVariantList")
    #: (pedido, prefijo, [{texto, tipo, letra, rel, linea, firma, doc, marcas, veces}])
    completado = Signal(int, str, "QVariantList")
    #: (pedido, ruta, marcas de git del margen)
    marcasListas = Signal(int, str, "QVariantList")
    #: (pedido, ruta, [{name, line, col, tabs, chars}]) del texto de ahora, para las lentes
    simbolosDelTextoListos = Signal(int, str, "QVariantList")
    #: (pedido, terminal, línea, sugerencias de `terminal_complete.completar`)
    terminalCompletada = Signal(int, str, str, "QVariantList")
    #: (pedido, terminal, línea, {problemas, tokens} de `terminal_revisar.revisar`), tras la anterior
    terminalRevisada = Signal(int, str, str, "QVariantMap")
    _hecho = Signal(int)
    _avance = Signal()

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        # A métodos del objeto, nunca a una lambda: así llegan al hilo de la ventana.
        self._hecho.connect(self._al_llegar)
        self._avance.connect(self._al_avanzar)
        self._estado = ""
        self._progreso = ""
        self._cifras: dict = {}
        self._pedido = 0
        self._llegadas: dict[int, tuple[str, dict]] = {}
        self._hechos = (0, 0)
        _PROCESO.registrar(self)

    estado = Property(str, lambda self: self._estado, notify=cambio)
    progreso = Property(str, lambda self: self._progreso, notify=cambio)
    cifras = Property("QVariantMap", lambda self: self._cifras, notify=cambio)

    def _pedir(self, tipo: str, raiz: str, datos: dict) -> int:
        self._pedido += 1
        _PROCESO.pedir({"tipo": tipo, "raiz": raiz, "cliente": id(self), "numero": self._pedido, **datos})
        return self._pedido

    @Slot(str)
    def preparar(self, raiz: str) -> None:
        """Lee la carpeta por adelantado (o la carga del disco): en el otro proceso, no cuesta nada."""
        if raiz:
            self._pedir("preparar", raiz, {})

    @Slot(str, str, str, "QVariantMap", result=int)
    def buscar(self, raiz: str, consulta: str, modo: str, opciones) -> int:
        if not raiz:
            return 0
        return self._pedir("buscar", raiz, {"consulta": consulta, "modo": modo, "opciones": dict(opciones or {})})

    @Slot(str, str, str, int, result=int)
    def relacionado(self, raiz: str, nombre: str, ruta: str, linea: int) -> int:
        if not raiz:
            return 0
        return self._pedir("relacionado", raiz, {"nombre": nombre, "ruta": ruta, "linea": linea})

    @Slot(str, str, str, int, result=int)
    def ficha(self, raiz: str, nombre: str, ruta: str, linea: int) -> int:
        """Definición, firma y cuántas veces sale `nombre` (vuelve por `fichaLista`)."""
        if not raiz or not nombre:
            return 0
        return self._pedir("ficha", raiz, {"nombre": nombre, "ruta": ruta, "linea": linea})

    @Slot(str, str, result=int)
    def simbolos(self, raiz: str, ruta: str) -> int:
        """El esquema de un archivo sin índice (vuelve por `simbolosListos`)."""
        return self._pedir("simbolos", raiz, {"ruta": ruta}) if ruta else 0

    @Slot(str, str, str, result=int)
    def completar(self, raiz: str, ruta: str, prefijo: str) -> int:
        """Nombres del proyecto para lo que se escribe (vuelve por `completado`)."""
        return self._pedir("completar", raiz, {"ruta": ruta, "prefijo": prefijo}) if raiz and prefijo else 0

    @Slot(str, QObject, result=int)
    def marcasGit(self, ruta: str, herramientas) -> int:
        """Las marcas de git del margen; el texto se lee en Python (no pasa por QML)."""
        if not ruta or herramientas is None:
            return 0
        return self._pedir("marcas", "", {"ruta": ruta, "texto": herramientas.texto_completo()})

    @Slot(str, QObject, result=int)
    def simbolosDelTexto(self, ruta: str, herramientas) -> int:
        if not ruta or herramientas is None:
            return 0
        return self._pedir("simbolosTexto", "", {"ruta": ruta, "texto": herramientas.texto_completo()})

    @Slot(str, str, str, str, str, str, result=int)
    def completarTerminal(self, terminal: str, linea: str, cwd: str, raiz: str, shell: str, carpeta: str) -> int:
        """Lo que va detrás del comando (carpetas, ramas, scripts…), sin parar la terminal."""
        return self._pedir("terminal", "", {"ruta": terminal, "linea": linea, "cwd": cwd, "raizTerminal": raiz,
                                            "shell": shell, "carpetaEditor": carpeta})

    @Slot(str)
    def tocar(self, ruta: str) -> None:
        """Un archivo recién guardado: se relee ya, sin esperar a la próxima búsqueda."""
        if ruta:
            _PROCESO.pedir({"tipo": "tocar", "raiz": "", "cliente": id(self), "ruta": ruta})

    # ── desde el hilo que escucha ───────────────────────────────────────────
    def _llegar(self, mensaje: dict) -> None:
        try:
            if mensaje["tipo"] == "avance":
                self._hechos = (mensaje["hechos"], mensaje["total"])
                self._avance.emit()
                return
            self._llegadas[mensaje["numero"]] = (mensaje["tipo"], mensaje["datos"])
            self._hecho.emit(mensaje["numero"])
        except RuntimeError:
            pass                                       # la ventana ya se cerró

    # ── en el hilo de la ventana ────────────────────────────────────────────
    @Slot()
    def _al_avanzar(self) -> None:
        hechos, total = self._hechos
        self._estado = "leyendo" if hechos < total else "listo"
        self._progreso = f"{hechos:,} de {total:,}".replace(",", ".")
        self.cambio.emit()

    @Slot(int)
    def _al_llegar(self, numero: int) -> None:
        llegada = self._llegadas.pop(numero, None)
        if llegada is None:
            return
        tipo, datos = llegada
        if tipo == "simbolos":
            self.simbolosListos.emit(numero, datos.get("ruta", ""), datos.get("lista", []))
            return
        if tipo == "completar":
            self.completado.emit(numero, datos.get("prefijo", ""), datos.get("lista", []))
            return
        if tipo == "ficha":
            self.fichaLista.emit(numero, datos)
            return
        if tipo == "marcas":
            self.marcasListas.emit(numero, datos.get("ruta", ""), datos.get("lista", []))
            return
        if tipo == "simbolosTexto":
            self.simbolosDelTextoListos.emit(numero, datos.get("ruta", ""), datos.get("lista", []))
            return
        if tipo == "terminal":
            self.terminalCompletada.emit(numero, datos.get("ruta", ""), datos.get("linea", ""), datos.get("lista", []))
            self.terminalRevisada.emit(numero, datos.get("ruta", ""), datos.get("linea", ""),
                                       datos.get("revision") or {"problemas": [], "tokens": []})
            return
        self._estado = "listo"
        self._progreso = ""
        self._cifras = {k: datos[k] for k in ("archivos", "simbolos", "comentarios", "recortado") if k in datos}
        self.cambio.emit()
        if tipo == "buscar":
            self.resultados.emit(numero, datos)
        elif tipo == "relacionado":
            self.relacionadoListo.emit(numero, datos)
