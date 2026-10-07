"""
sql_en_db.py — ejecutar el .sql que se edita en CODE contra una base, en Chimera DB.

CODE no abre bases: manda a DB (por `ipc`) el texto del archivo, el cursor y lo
elegido, y DB lo ejecuta con todo lo suyo —pedir el nombre de lo que borra todo,
producción en sólo lectura, cancelar, los resultados en su rejilla—. Aquí sólo lo
que ve CODE: contra qué bases se puede y cuál va con cada archivo (`db/destinos.py`).
"""
from __future__ import annotations

from PySide6.QtCore import Property, QObject, Signal, Slot
from PySide6.QtQml import QmlElement

from . import ipc

QML_IMPORT_NAME = "chimera"
QML_IMPORT_MAJOR_VERSION = 1


def _destinos():
    """`db.destinos` trae las conexiones de DB enteras (urllib incluido: ~90 ms medidos al
    abrir CODE): se importa con el primer .sql, no al arrancar."""
    from ..db import destinos
    return destinos


@QmlElement
class SqlEnDb(QObject):
    #: Se eligió otra base para algún archivo (la ficha de la barra se relee).
    cambiado = Signal()

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._revision = 0

    revision = Property(int, lambda self: self._revision, notify=cambiado)

    @Slot(str, str, result="QVariantList")
    def destinos(self, ruta: str, raiz: str) -> list:
        """Las bases posibles para ese .sql (`raiz`: la carpeta del proyecto abierto)."""
        return _destinos().listar(ruta, raiz)

    @Slot(str, result="QVariantMap")
    def elegido(self, ruta: str) -> dict:
        return _destinos().elegido(ruta) if ruta else {}

    @Slot(str, "QVariantMap", result="QVariantMap")
    def elegir(self, ruta: str, destino: dict) -> dict:
        elegido = _destinos().recordar(ruta, dict(destino))
        self._revision += 1
        self.cambiado.emit()
        return elegido

    @Slot(str, "QVariantMap", str, int, int, int, str, result=bool)
    def ejecutar(self, ruta: str, destino: dict, texto: str, cursor: int, desde: int, hasta: int,
                 modo: str) -> bool:
        """A DB (la abre si no lo estaba). `modo`: «actual» (la sentencia del cursor) o «todo»
        (lo elegido o, sin nada elegido, el archivo entero)."""
        return ipc.send("db", _destinos().mensaje(ruta, dict(destino), texto, cursor, desde, hasta, modo))
