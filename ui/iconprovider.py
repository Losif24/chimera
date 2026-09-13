"""
iconprovider.py — cómo llegan los iconos a la ventana.

Qt Quick sabe pedir imágenes por dirección: `image://icono/lupa/E8B339`.  Esto
las atiende dibujándolas en el momento, del tamaño y del color que se hayan
pedido.

Es lo que permite tener iconos de verdad sin traerse una librería entera ni
guardar cuarenta PNG en tres tamaños.  Y sobre todo, es lo que permite que un
icono cambie de color al pasar el ratón por encima sin que exista un segundo
archivo con la versión ámbar: el color va en la dirección.
"""
from __future__ import annotations

from PySide6.QtCore import QSize
from PySide6.QtGui import QImage
from PySide6.QtQuick import QQuickImageProvider

from ..render import icons

PROVIDER_ID = "icono"
DEFAULT_SIZE = 20


class IconProvider(QQuickImageProvider):
    """Dibuja los iconos que pide el QML, del color que se le indique."""

    def __init__(self):
        super().__init__(QQuickImageProvider.Image)
        self._cache: dict[tuple[str, str, int], QImage] = {}

    def requestImage(self, request: str, size: QSize,
                     requested: QSize) -> QImage:
        name, _, colour = request.partition("/")
        colour = "#" + (colour or "D6D6DA").lstrip("#")
        side = requested.width() if requested.width() > 0 else DEFAULT_SIZE

        key = (name, colour, side)
        cached = self._cache.get(key)
        if cached is None:
            cached = icons.render(name, side, colour)
            self._cache[key] = cached
        if size is not None:
            size.setWidth(cached.width())
            size.setHeight(cached.height())
        return cached
