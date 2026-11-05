"""
r_bridge.py — lo que ve `RApp.qml`.

La consola es un Rterm dentro de la terminal de Chimera (`TerminalPanel`): aquí
sólo se le prepara el programa y el entorno (`r/runtime.py`) y se vigila la
carpeta de la sesión, donde `r/sesion.R` deja `estado.json` al acabar cada
orden. Lo demás —páginas de datos, gráficas, paquetes, ayuda— se lo pide la
ventana al servidor de ayuda del propio R (`sesionLista` trae su puerto).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QGuiApplication, QImage

from ..core.store import registry
from ..r import ayuda, codigo, recientes, runtime
from ..render.theme import SINTAXIS_CODE, tema_code
from . import enlaces, ipc
from .bridge import _local_path, _save_json_atomico, para_qml
from .db_bridge import DENSIDADES
from .r_modelo import ModeloR


def _prefs_archivo() -> Path:
    return registry.HOME / "r_prefs.json"


def _prefs() -> dict:
    try:
        datos = json.loads(_prefs_archivo().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return datos if isinstance(datos, dict) else {}


def _leer_json(ruta: Path) -> dict | None:
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None          # a medio escribir o aún no está: la próxima vuelta
    return datos if isinstance(datos, dict) else None


class RBridge(QObject):
    #: Lo que dejó `sesion.R` tras una orden: {n, fin, mensaje, carpeta, objetos, graficas, peticiones}.
    estadoCambio = Signal("QVariantMap")
    #: La sesión ya contesta: {puerto, pid, r, biblioteca}.
    sesionLista = Signal("QVariantMap")
    aviso = Signal(str)
    #: El PNG de «Copiar la gráfica», de vuelta al hilo de la ventana (el portapapeles es suyo).
    _pngCopiado = Signal(bytes)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._pngCopiado.connect(self._al_portapapeles)
        self._base = runtime.carpeta()
        self._sesion: Path | None = None
        self._n = -1
        self._puerto = 0
        self._pid = 0
        self._marca_estado: tuple | None = None
        self._trozos = 0
        #: La codificación y el fin de línea de cada script abierto, para guardarlo igual.
        self._formato: dict[str, tuple[str, str]] = {}
        self._modelos: list[ModeloR] = []
        # Mirar un archivo cada poco es más fiable que un QFileSystemWatcher con renombrados.
        self._reloj = QTimer(self)
        self._reloj.setInterval(120)
        self._reloj.timeout.connect(self._mirar)

    # ── el R de Chimera ─────────────────────────────────────────────────────
    @Slot(result="QVariantMap")
    def infoR(self) -> dict:
        marca = runtime.marca(self._base) if self._base else {}
        return {"hay": self._base is not None, "version": str(marca.get("r") or ""),
                "carpeta": str(self._base or ""), "paquetesSerie": len(marca.get("paquetes") or {}),
                "biblioteca": str(runtime.biblioteca_usuario(str(marca.get("r") or ""))) if self._base else ""}

    @Slot(str, result="QVariantMap")
    def nuevaSesion(self, carpeta: str) -> dict:
        """El programa y el entorno de una consola nueva (la anterior se da por muerta)."""
        self._cerrar_sesion()
        if self._base is None:
            return {"ok": False, "error": "Esta instalación de Chimera no trae R."}
        self._sesion = runtime.nueva_sesion()
        self._n, self._puerto, self._marca_estado = -1, 0, None
        self._reloj.start()
        carpeta = carpeta if carpeta and Path(carpeta).is_dir() else self.carpetaInicial()
        return {"ok": True, "programa": runtime.programa(self._base), "carpeta": carpeta,
                "entorno": runtime.entorno(self._sesion, runtime.version(self._base))}

    def _cerrar_sesion(self) -> None:
        self._reloj.stop()
        for modelo in list(self._modelos):
            self._soltar(modelo)
        runtime.terminar(self._pid)
        self._pid = 0
        if self._sesion is not None:
            shutil.rmtree(self._sesion, ignore_errors=True)
        self._sesion = None

    def cerrar_todo(self) -> None:
        self._cerrar_sesion()

    @Slot()
    def _mirar(self) -> None:
        if self._sesion is None:
            return
        if not self._puerto:
            info = _leer_json(self._sesion / "sesion.json")
            if info and info.get("puerto"):
                self._puerto = int(info["puerto"])
                self._pid = int(info.get("pid") or 0)
                self.sesionLista.emit(info)
        ruta = self._sesion / "estado.json"
        try:
            st = ruta.stat()
        except OSError:
            return
        marca = (st.st_mtime_ns, st.st_size)
        if marca == self._marca_estado:
            return
        estado = _leer_json(ruta)
        if estado is None:
            return
        self._marca_estado = marca
        if int(estado.get("n", 0)) != self._n:
            self._n = int(estado.get("n", 0))
            self.estadoCambio.emit(estado)

    @Slot(int, int, float)
    def tamanoGrafica(self, ancho: int, alto: int, escala: float) -> None:
        """El tamaño del panel de gráficas: R dibuja las nuevas a esa medida."""
        if self._sesion is None or ancho < 50 or alto < 50:
            return
        destino = self._sesion / "tamano.json"
        temporal = destino.with_suffix(".tmp")
        temporal.write_text(json.dumps({"ancho": ancho, "alto": alto, "escala": escala}), encoding="utf-8")
        try:
            os.replace(temporal, destino)
        except OSError:
            pass

    # ── mandar código a la consola ──────────────────────────────────────────
    @Slot(str, int, result="QVariantMap")
    def ordenEn(self, texto: str, linea: int) -> dict:
        rango = codigo.orden_en(texto, linea)
        return {"desde": rango[0], "hasta": rango[1]} if rango else {}

    @Slot(str, int, result=int)
    def siguienteLinea(self, texto: str, despues_de: int) -> int:
        return codigo.siguiente_linea(texto, despues_de)

    @Slot(str, result=str)
    def paraConsola(self, texto: str) -> str:
        """Lo que se escribe en la consola para ejecutar `texto`: tal cual, o un `source()` de
        un archivo de la sesión si es largo (ver `r/codigo.py:para_consola`)."""
        directo = codigo.para_consola(texto)
        if directo is not None or self._sesion is None:
            return directo or ""
        self._trozos += 1
        ruta = self._sesion / f"trozo-{self._trozos}.R"
        ruta.write_text(texto, encoding="utf-8")
        return codigo.orden_source(str(ruta))

    @Slot(str, result=str)
    def ordenSource(self, ruta: str) -> str:
        return codigo.orden_source(ruta)

    @Slot(str, result=str)
    def ordenSetwd(self, carpeta: str) -> str:
        return 'setwd("' + carpeta.replace("\\", "/").replace('"', '\\"') + '")'

    # ── scripts ─────────────────────────────────────────────────────────────
    @Slot(str, result="QVariantMap")
    def leerScript(self, ruta: str) -> dict:
        try:
            crudo = Path(ruta).read_bytes()
        except OSError as error:
            return {"ok": False, "error": f"No se pudo leer: {error.strerror or error}"}
        if b"\x00" in crudo[:4096]:
            return {"ok": False, "error": "No es un archivo de texto."}
        # Los scripts de antes de R 4.2 solían guardarse en Windows-1252; latin-1 no falla nunca.
        for codificacion in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                texto = crudo.decode(codificacion)
                break
            except UnicodeDecodeError:
                continue
        fin = "\r\n" if b"\r\n" in crudo else "\n"
        self._formato[os.path.normcase(os.path.abspath(ruta))] = (codificacion, fin)
        recientes.anotar(ruta, "script")
        return {"ok": True, "texto": texto.replace("\r\n", "\n"),
                "latin": codificacion != "utf-8-sig"}

    @Slot(str, str, result="QVariantMap")
    def guardarScript(self, ruta: str, texto: str) -> dict:
        """Con la codificación y los fines de línea que tenía (un script nuevo, UTF-8)."""
        codificacion, fin = self._formato.get(os.path.normcase(os.path.abspath(ruta)), ("utf-8", "\n"))
        if codificacion == "utf-8-sig":
            codificacion = "utf-8"
        try:
            datos = texto.replace("\r\n", "\n").replace("\n", fin).encode(codificacion)
        except UnicodeEncodeError:
            datos, codificacion = texto.replace("\n", fin).encode("utf-8"), "utf-8"
        try:
            destino = Path(ruta)
            destino.parent.mkdir(parents=True, exist_ok=True)
            temporal = destino.with_name(destino.name + ".chimera-tmp")
            temporal.write_bytes(datos)
            os.replace(temporal, destino)
        except OSError as error:
            return {"ok": False, "error": f"No se pudo guardar: {error.strerror or error}"}
        self._formato[os.path.normcase(os.path.abspath(ruta))] = (codificacion, fin)
        recientes.anotar(ruta, "script")
        return {"ok": True, "error": ""}

    @Slot(result="QVariantList")
    def recientes(self) -> list:
        return recientes.leer()

    @Slot(str, str)
    def anotarReciente(self, ruta: str, tipo: str) -> None:
        recientes.anotar(ruta, tipo)
        if tipo == "carpeta":
            self._guardar_pref("carpeta", ruta)

    @Slot(str)
    def olvidarReciente(self, ruta: str) -> None:
        recientes.olvidar(ruta)

    @Slot(result=str)
    def carpetaInicial(self) -> str:
        """La última carpeta de trabajo; si no, Documentos."""
        guardada = str(_prefs().get("carpeta", ""))
        if guardada and Path(guardada).is_dir():
            return guardada
        documentos = Path.home() / "Documents"
        return str(documentos if documentos.is_dir() else Path.home())

    def _guardar_pref(self, clave: str, valor) -> None:
        # A .tmp y luego reemplazar: matado a mitad (el instalador), no queda el archivo roto.
        _save_json_atomico(_prefs_archivo(), {**_prefs(), clave: valor})

    # ── datos, gráficas y ayuda ─────────────────────────────────────────────
    @Slot(str, str, result=QObject)
    def modeloDatos(self, id_: str, titulo: str) -> QObject | None:
        """Una tabla para la rejilla (`DbRejilla`): la pide a R por páginas."""
        if not self._puerto:
            return None
        modelo = ModeloR(self._puerto, id_, titulo, self)
        modelo.aviso.connect(self.aviso)
        self._modelos.append(modelo)
        return modelo

    @Slot(QObject)
    def soltarModelo(self, modelo: QObject) -> None:
        if isinstance(modelo, ModeloR):
            self._soltar(modelo)

    def _soltar(self, modelo: ModeloR) -> None:
        if modelo in self._modelos:
            self._modelos.remove(modelo)
        modelo.soltar()
        modelo.deleteLater()

    def _png(self, id_: str, ancho: int, alto: int, escala: float) -> bytes:
        url = (f"http://127.0.0.1:{self._puerto}/custom/chimera/grafica?id={id_}"
               f"&ancho={ancho}&alto={alto}&escala={escala}")
        with urllib.request.urlopen(url, timeout=60) as respuesta:
            return respuesta.read()

    @Slot(str, str, int, int)
    def guardarGrafica(self, id_: str, ruta: str, ancho: int, alto: int) -> None:
        """La gráfica a PNG, al doble de resolución (se ve bien impresa o en una diapositiva)."""
        if not self._puerto or not ruta:
            return

        def trabajo():
            try:
                Path(ruta).write_bytes(self._png(id_, ancho, alto, 2))
                self.aviso.emit(f"Gráfica guardada en {ruta}")
            except OSError as error:
                self.aviso.emit(f"No se pudo guardar la gráfica: {error}")

        threading.Thread(target=trabajo, daemon=True).start()

    @Slot(str, int, int)
    def copiarGrafica(self, id_: str, ancho: int, alto: int) -> None:
        """En otro hilo: con R ocupado, la petición espera y la ventana no puede esperar con ella."""
        if not self._puerto:
            return

        def trabajo():
            try:
                self._pngCopiado.emit(self._png(id_, ancho, alto, 2))
            except OSError as error:
                self.aviso.emit(f"No se pudo copiar la gráfica: {error}")

        threading.Thread(target=trabajo, daemon=True).start()

    @Slot(bytes)
    def _al_portapapeles(self, datos: bytes) -> None:
        QGuiApplication.clipboard().setImage(QImage.fromData(datos, "PNG"))
        self.aviso.emit("Gráfica copiada")

    @Slot(str, str, result="QVariantMap")
    def limpiarAyuda(self, html: str, url: str) -> dict:
        return {"html": ayuda.limpiar(html, url), "titulo": ayuda.titulo(html)}

    @Slot(str, result=bool)
    def esDeR(self, url: str) -> bool:
        return ayuda.es_de_r(url, self._puerto)

    @Slot(str)
    def abrirEnNavegador(self, url: str) -> None:
        QDesktopServices.openUrl(QUrl(url))

    @Slot(str, result=bool)
    def abrirUrl(self, url: str) -> bool:
        """Lo mismo que `Bridge.abrirUrl`: la terminal compartida abre así sus enlaces web."""
        listo = enlaces.normalizar(url)
        return bool(listo) and QDesktopServices.openUrl(QUrl(listo))

    # ── CODE, el Explorador y el portapapeles ───────────────────────────────
    @Slot(str, int)
    def abrirEnCode(self, ruta: str, linea: int) -> None:
        dentro = registry.project_for_path(Path(ruta))
        if dentro is not None:
            mensaje = {"cmd": "openFile", "project": dentro[0].name, "path": dentro[1], "line": linea}
        else:
            mensaje = {"cmd": "soloArchivo", "path": str(Path(ruta)), "line": linea}
        ipc.send("code", mensaje)

    @Slot(str)
    def mostrarEnCarpeta(self, ruta: str) -> None:
        if sys.platform == "win32":
            subprocess.Popen(["explorer", "/select,", str(Path(ruta))])
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(ruta).parent)))

    @Slot(str)
    def abrirCarpeta(self, carpeta: str) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(carpeta))

    @Slot(str, result=str)
    def localPath(self, url: str) -> str:
        path = _local_path(url)
        return str(path) if path is not None else ""

    @Slot(str, result=str)
    def rutaNativa(self, ruta: str) -> str:
        return str(Path(ruta)) if ruta else ""

    @Slot(str, result=str)
    def urlDeArchivo(self, ruta: str) -> str:
        return QUrl.fromLocalFile(ruta).toString() if ruta else ""

    @Slot(str)
    def copyText(self, texto: str) -> None:
        QGuiApplication.clipboard().setText(texto)

    @Slot(result=str)
    def clipboardText(self) -> str:
        return QGuiApplication.clipboard().text()

    # Lo que pide `TerminalPanel` (la consola de R es un programa, no una shell: sin
    # sugerencias de comandos ni sesión anterior que reponer).
    @Slot(result=str)
    def terminalFontFamily(self) -> str:
        from .terminal import terminal_font_family
        return terminal_font_family()

    @Slot(str, str, str, str, str, result="QVariantList")
    def terminalCompletions(self, line: str, cwd: str, root: str, shell: str, editor_dir: str) -> list:
        return []

    @Slot(str, str, str, str, result="QVariantMap")
    def terminalProblems(self, line: str, cwd: str, root: str, shell: str) -> dict:
        return {"problemas": [], "tokens": []}

    @Slot(str, str, str, str, result="QVariantMap")
    def terminalErrorDe(self, text: str, cwd: str, command: str, shell: str) -> dict:
        return {}

    @Slot(str, str)
    def recordTerminalDir(self, root: str, folder: str) -> None:
        pass

    @Slot(str, result="QVariantMap")
    def takeTerminalSession(self, folder: str) -> dict:
        return {}

    # ── el aspecto ──────────────────────────────────────────────────────────
    def attach_context(self, contexto) -> None:
        self._contexto = contexto

    def poner_tema(self) -> None:
        """Los colores de CODE (un banco de trabajo como el editor) y las medidas compactas de DB,
        que son las de la rejilla de datos."""
        tema = para_qml(tema_code())
        tema.update(DENSIDADES["compacta"])
        if getattr(self, "_contexto", None) is not None:
            self._contexto.setContextProperty("theme", tema)

    @Slot(result="QVariantMap")
    def coloresSintaxis(self) -> dict:
        return dict(SINTAXIS_CODE)
