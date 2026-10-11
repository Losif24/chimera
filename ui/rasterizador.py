"""rasterizador.py — los fondos del lienzo, pintados en un hilo aparte.

Una escena grande (Flujo, Estructura) tarda cientos de ms en pintarse entera; hecho en el hilo de
render, la ventana se congelaba al cambiar de vista o al soltar la rueda. Aquí se pinta con su
propio `ScenePainter` sobre QImage y el lienzo enseña mientras tanto la imagen anterior estirada o
un boceto. Sólo cuenta el último pedido: los de en medio se descartan sin pintarse."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QImage, QPainter

from ..render.painter import ScenePainter
from ..render.scene import Emphasis, Scene
from ..render.theme import THEME
from .turnos import cediendo

#: La rejilla de puntos del lienzo: paso en píxeles de pantalla y opacidad de cada punto.
REJILLA_PX = 24
REJILLA_ALFA = 38

_tesela: QImage | None = None


def pintar_rejilla(painter: QPainter, ancho: float, alto: float, ox: float, oy: float) -> None:
    """Puntos tenues cada `REJILLA_PX`, pegados al dibujo (se mueven al arrastrar). Sólo en pantalla."""
    global _tesela
    tesela = _tesela
    if tesela is None:
        tesela = QImage(REJILLA_PX, REJILLA_PX, QImage.Format_ARGB32_Premultiplied)
        tesela.fill(Qt.transparent)
        punto = QPainter(tesela)
        punto.fillRect(QRectF(0, 0, 1, 1), QColor(255, 255, 255, REJILLA_ALFA))
        punto.end()
        _tesela = tesela
    painter.save()
    painter.setBrushOrigin(QPointF(ox % REJILLA_PX, oy % REJILLA_PX))
    painter.fillRect(QRectF(0, 0, ancho, alto), QBrush(tesela))
    painter.restore()


@dataclass(frozen=True)
class Pedido:
    """Todo lo que hace falta para pintar los dos fondos sin mirar el lienzo."""

    escena: Scene
    zoom: float
    rect: tuple[float, float, float, float]      # trozo de escena cubierto: (x0, y0, x1, y1)
    pixeles: tuple[int, int]
    ratio: float
    apagado: bool
    revision: int
    rejilla: tuple[float, float, float, float]   # (ancho, alto, ox, oy) lógicos de los puntos

    @property
    def clave(self) -> tuple:
        return (id(self.escena), self.revision, self.apagado, self.zoom, self.rect, self.pixeles)


@dataclass(frozen=True)
class Fondo:
    """Lo pintado: abajo (lienzo, marcos y aristas) y arriba (tarjetas y rótulos). None = descartado."""

    pedido: Pedido
    abajo: QImage | None
    arriba: QImage | None
    ms: float


def pintar_fondos(pintor: ScenePainter, pedido: Pedido, abajo: QImage | None = None,
                  arriba: QImage | None = None) -> tuple[QImage, QImage]:
    """Las dos imágenes de fondo de un pedido; la misma rutina en el hilo de render y en el de fondo.

    `abajo`/`arriba`: imágenes de la misma medida para pintar encima (sólo en el hilo que las usa)."""
    if abajo is None or arriba is None:
        abajo = QImage(*pedido.pixeles, QImage.Format_ARGB32_Premultiplied)
        arriba = QImage(*pedido.pixeles, QImage.Format_ARGB32_Premultiplied)
    abajo.setDevicePixelRatio(pedido.ratio)
    arriba.setDevicePixelRatio(pedido.ratio)
    abajo.fill(QColor(THEME.palette.canvas))
    arriba.fill(Qt.transparent)
    rejilla = QPainter(abajo)
    try:
        pintar_rejilla(rejilla, *pedido.rejilla)
    finally:
        rejilla.end()
    x0, y0, x1, y1 = pedido.rect
    force = Emphasis.MUTED if pedido.apagado else None
    for imagen, parte in ((abajo, "abajo"), (arriba, "arriba")):
        painter = QPainter(imagen)
        try:
            painter.translate(-x0 * pedido.zoom, -y0 * pedido.zoom)
            painter.scale(pedido.zoom, pedido.zoom)
            pintor.paint(painter, pedido.escena, pedido.zoom, clip=(x0, y0, x1, y1), force=force, part=parte)
        finally:
            painter.end()
    return abajo, arriba


class Rasterizador:
    """Un hilo que pinta fondos por encargo; `entregar` se llama desde ese hilo (que emita una señal)."""

    def __init__(self, entregar: Callable[[Fondo], None]):
        self._entregar = entregar
        self._cond = threading.Condition()
        self._pedido: Pedido | None = None
        self._hilo: threading.Thread | None = None
        # El suyo: las cachés del pintor (fuentes, anchos, recortes) no se comparten entre hilos.
        self._pintor = ScenePainter()

    def pedir(self, pedido: Pedido) -> None:
        with self._cond:
            self._pedido = pedido
            if self._hilo is None:
                self._hilo = threading.Thread(target=self._bucle, name="lienzo-fondo", daemon=True)
                self._hilo.start()
            self._cond.notify()

    def cancelar(self) -> None:
        """Suelta lo que aún no empezó (la escena cambió); lo que está a medias se entrega y se descarta."""
        with self._cond:
            self._pedido = None

    def _bucle(self) -> None:
        while True:
            with self._cond:
                while self._pedido is None:
                    self._cond.wait()
                pedido, self._pedido = self._pedido, None
            gen = pedido.escena.luz_gen
            empezado = time.perf_counter()
            try:
                with cediendo():
                    abajo, arriba = pintar_fondos(self._pintor, pedido)
            except Exception:  # noqa: BLE001 — un fallo de pintado no tumba el hilo
                import traceback
                traceback.print_exc()
                abajo = arriba = None
            # Sin apagar, el fondo lleva lo que estuviera encendido: si cambió a medias, no vale.
            # La colocación de nombres que se calculó entretanto puede venir mezclada: se rehace.
            if not pedido.apagado and pedido.escena.luz_gen != gen:
                abajo = arriba = None
                pedido.escena.__dict__.pop("_rotulos", None)
            self._entregar(Fondo(pedido, abajo, arriba, (time.perf_counter() - empezado) * 1000))
