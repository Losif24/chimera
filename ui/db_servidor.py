"""
db_servidor.py — lo que ve el panel del servidor de Chimera (`DbServidor.qml`):
instalarlo, arrancarlo y apagarlo, sus bases, e importar de XAMPP.

Lo que tarda (descargar, crear, importar) va en un hilo con `Tareas`, una tarea a
la vez. Su avance llega a la ventana por `avance`: el hilo deja el último dato y
da un toque a un método de este objeto, que vive en la ventana (ver `db_trabajo.py`).
"""
from __future__ import annotations

import threading
import time
from pathlib import Path

from PySide6.QtCore import QObject, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices

from ..db import importar
from ..db import servidor_propio as propio
from ..db.archivo import tamano_legible
from ..db.motores.base import ErrorDeBase
from .db_trabajo import Tareas


class ServidorPuente(QObject):
    estadoCambio = Signal("QVariantMap")
    #: (tarea, qué hace ahora, hecho, total); total 0 = sin medida.
    avance = Signal(str, str, float, float)
    #: (tarea, {ok, error, cancelada, pideClave, …lo que devuelva}).
    terminado = Signal(str, "QVariantMap")
    _toque = Signal()

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._tareas = Tareas(self)
        self._ocupado = ""
        self._cancelar = False
        self._libre = threading.Event()
        self._libre.set()
        self._cerrojo = threading.Lock()
        self._ultimo: tuple | None = None
        self._enviado = 0.0
        self._toque.connect(self._repartir)

    # ── estado ──────────────────────────────────────────────────────────────
    @Slot(result="QVariantMap")
    def estado(self) -> dict:
        e = propio.estado()
        for b in e["bases"]:
            b["tamanoTexto"] = tamano_legible(b["tamano"])
            b["id"] = propio.PREFIJO + b["nombre"]
        e["descargaTexto"] = tamano_legible(e["descarga"])
        e["ocupado"] = self._ocupado
        return e

    def _emitir_estado(self) -> None:
        self.estadoCambio.emit(self.estado())

    @Slot(str, result=str)
    def idDe(self, nombre: str) -> str:
        """El id de conexión de una de sus bases (con él se abre como cualquier otra)."""
        return propio.PREFIJO + nombre

    @Slot(result="QVariantMap")
    def datosConexion(self) -> dict:
        """Para usar el servidor desde otros programas (una app PHP, un cliente de MySQL)."""
        return {"host": propio.HOST, "puerto": propio.puerto(), "usuario": propio.USUARIO, "clave": propio.clave()}

    @Slot(result="QVariantList")
    def registro(self) -> list:
        return propio.ultimas_lineas()

    @Slot(bool)
    def setApagarAlSalir(self, valor: bool) -> None:
        propio.poner_apagar_al_salir(valor)
        self._emitir_estado()

    @Slot(int, result=str)
    def cambiarPuerto(self, numero: int) -> str:
        try:
            propio.cambiar_puerto(numero)
        except ErrorDeBase as e:
            return e.mensaje
        self._emitir_estado()
        return ""

    @Slot()
    def abrirCarpeta(self) -> None:
        propio.carpeta().mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(propio.carpeta())))

    @Slot()
    def abrirCopias(self) -> None:
        propio.copias().mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(propio.copias())))

    # ── tareas ──────────────────────────────────────────────────────────────
    def _lanzar(self, que: str, trabajo) -> bool:
        if self._ocupado:
            return False
        self._ocupado, self._cancelar = que, False
        self._libre.clear()
        self._emitir_estado()

        def envuelto():
            try:
                return trabajo()
            finally:
                self._libre.set()           # desde el hilo: `al_cerrar` espera con la ventana parada

        def hecho(resultado, error):
            self._ocupado = ""
            if error is None:
                salida = {"ok": True, **(resultado or {})}
            else:
                salida = {"ok": False, "error": getattr(error, "mensaje", None) or str(error),
                          "cancelada": bool(getattr(error, "cancelada", False)),
                          "pideClave": isinstance(error, importar.PideClave)}
            self._emitir_estado()
            self.terminado.emit(que, salida)

        self._tareas.lanzar(envuelto, hecho)
        return True

    def _avance(self, fase: str, texto: str, hecho: float, total: float) -> None:
        """En el hilo de la tarea: deja el último y avisa (como mucho unas 12 veces por segundo)."""
        with self._cerrojo:
            self._ultimo = (self._ocupado or fase, texto, float(hecho), float(total))
        ahora = time.monotonic()
        if ahora - self._enviado >= 0.08:
            self._enviado = ahora
            self._toque.emit()

    @Slot()
    def _repartir(self) -> None:
        with self._cerrojo:
            ultimo, self._ultimo = self._ultimo, None
        if ultimo is not None:
            self.avance.emit(*ultimo)

    def _cancelado(self) -> bool:
        return self._cancelar

    @Slot()
    def cancelar(self) -> None:
        self._cancelar = True

    @Slot(result=str)
    def ocupado(self) -> str:
        return self._ocupado

    # ── instalar ────────────────────────────────────────────────────────────
    def _preparar(self, zip_: Path | None, puerto: int) -> dict:
        if not propio.tiene_motor():
            descargado = zip_ is None
            zip_ = zip_ or propio.descargar(self._avance, self._cancelado)
            propio.extraer(zip_, self._avance, self._cancelado)
            if descargado:
                zip_.unlink(missing_ok=True)        # 95 MB que ya no hacen falta
        propio.crear(puerto, self._avance)
        self._avance("arrancar", "Arrancando el servidor", 0, 0)
        propio.arrancar()
        return {"bases": propio.bases()}

    @Slot(int, result=bool)
    def instalar(self, puerto: int) -> bool:
        """Descarga MariaDB (si no está), crea sus datos y lo arranca."""
        return self._lanzar("instalar", lambda: self._preparar(None, puerto))

    @Slot(str, int, result=bool)
    def instalarDesdeZip(self, ruta: str, puerto: int) -> bool:
        """Sin internet: el zip ya descargado (tiene que ser el mismo, byte a byte)."""
        def trabajo():
            propio.comprobar_zip(Path(ruta))
            return self._preparar(Path(ruta), puerto)
        return self._lanzar("instalar", trabajo)

    # ── arrancar, apagar, sus bases ─────────────────────────────────────────
    @Slot(result=bool)
    def arrancar(self) -> bool:
        def trabajo():
            propio.arrancar()
            return {"bases": propio.bases()}
        return self._lanzar("arrancar", trabajo)

    @Slot(result=bool)
    def apagar(self) -> bool:
        def trabajo():
            propio.apagar()
            return {}
        return self._lanzar("apagar", trabajo)

    @Slot(result=bool)
    def refrescar(self) -> bool:
        """Relee sus bases (si está en marcha): alguien pudo crearlas desde fuera."""
        def trabajo():
            return {"bases": propio.bases()} if propio.en_marcha() else {}
        return self._lanzar("refrescar", trabajo)

    @Slot(str, result=bool)
    def crearBase(self, nombre: str) -> bool:
        def trabajo():
            propio.arrancar()
            propio.crear_base(nombre)
            return {"nombre": nombre.strip()}
        return self._lanzar("crearBase", trabajo)

    @Slot(str, result=bool)
    def borrarBase(self, nombre: str) -> bool:
        def trabajo():
            propio.arrancar()
            return {"nombre": nombre, "copia": propio.borrar_base(nombre)}
        return self._lanzar("borrarBase", trabajo)

    # ── importar de XAMPP ───────────────────────────────────────────────────
    @Slot(result="QVariantList")
    def origenes(self) -> list:
        """Los XAMPP de este equipo, cada uno con sus bases y cómo se leerán."""
        return [{**importar.describir(x["datos"], x)} for x in importar.origenes()]

    @Slot(str, result="QVariantMap")
    def describirCarpeta(self, ruta: str) -> dict:
        """Una carpeta de datos elegida a mano (de otra instalación, o copiada de otro equipo)."""
        suya = next((x for x in importar.origenes()
                     if Path(x["datos"]).resolve() == Path(ruta).resolve()), None) if ruta else None
        return importar.describir(ruta, suya)

    @Slot("QVariantMap", "QVariantList", bool, str, bool, result=bool)
    def importar(self, origen: dict, carpetas: list, reemplazar: bool, clave: str, con_clave: bool) -> bool:
        """`carpetas`: las de las bases elegidas (o sus nombres). `con_clave`: se escribió la
        contraseña del root de XAMPP (vacía también vale)."""
        origen, carpetas = dict(origen), [str(c) for c in carpetas]

        def trabajo():
            return importar.importar(origen, carpetas, reemplazar, clave if con_clave else None,
                                     self._avance, self._cancelado)
        return self._lanzar("importar", trabajo)

    # ── al cerrar Chimera DB ────────────────────────────────────────────────
    def al_cerrar(self) -> None:
        """Corta lo que haya en marcha (el lector de paso se apaga y su copia se borra) y,
        si así se eligió, apaga el servidor."""
        if self._ocupado:
            self._cancelar = True
            self._libre.wait(30)
        try:
            if propio.estado()["apagarAlSalir"] and propio.en_marcha():
                propio.apagar_sin_esperar()
        except Exception:
            pass                # salir nunca se queda colgado por el servidor
