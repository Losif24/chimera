"""
pantallas.py — lo que QML no sabe de las pantallas: su área útil.

QML conoce el tamaño entero de cada pantalla, no el que deja libre la barra de
tareas. Las ventanas sin marco (`VentanaSinMarco.qml`) maximizan a mano sobre
ese área y el launcher se centra en ella. Va en el contexto de TODAS las
ventanas (`app._contexto_comun`, como `pantallas`) para que ninguna app nueva
tenga que repetirlo en su puente.
"""
from __future__ import annotations

from PySide6.QtCore import QObject, QPoint, Slot
from PySide6.QtGui import QCursor, QGuiApplication, QScreen


def _area(pantalla: QScreen) -> dict:
    area = pantalla.availableGeometry()
    return {"x": area.x(), "y": area.y(), "width": area.width(), "height": area.height()}


class Pantallas(QObject):
    @Slot(int, int, result="QVariantMap")
    def areaUtil(self, x: int, y: int) -> dict:
        """La de la pantalla que contiene el punto (la principal si ninguna)."""
        return _area(QGuiApplication.screenAt(QPoint(x, y)) or QGuiApplication.primaryScreen())

    @Slot(result="QVariantMap")
    def areaDelRaton(self) -> dict:
        """La de la pantalla donde está el ratón: la del icono que se pulsó."""
        return _area(QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen())


_UNICA: list[Pantallas] = []


def pantallas() -> Pantallas:
    """Una para todo el proceso: no guarda estado, y el contexto de QML no se
    queda con la referencia (sin ésta, el recolector se la llevaría)."""
    if not _UNICA:
        _UNICA.append(Pantallas())
    return _UNICA[0]
