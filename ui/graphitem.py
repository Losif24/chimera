"""graphitem.py — el grafo dentro de Qt Quick, pintado con el mismo `ScenePainter` que el PNG.

El fondo apagado se rasteriza en un pixmap (ventana + margen) y encima va sólo lo encendido:
arrastrar es copiar el pixmap y cambiar de nodo es repintar decenas de curvas, no miles.
"""
from __future__ import annotations

import time

from PySide6.QtCore import (Property, QPointF, QRectF, QSizeF, Qt, QTimer,
                            Signal, Slot, QEasingCurve, QVariantAnimation)
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtQml import QmlElement
from PySide6.QtQuick import QQuickPaintedItem

from ..render.painter import ScenePainter
from ..render.scene import Emphasis, Scene
from ..render.theme import THEME

QML_IMPORT_NAME = "chimera"
QML_IMPORT_MAJOR_VERSION = 1

#: El mínimo deja que hasta un proyecto de miles de archivos quepa entero al encajar.
MIN_ZOOM, MAX_ZOOM = 0.02, 6.0
WHEEL_STEP = 1.16
#: El encuadre automático no amplía más que esto: un vecindario de dos archivos no llena la pantalla.
FIT_MAX_ZOOM = 1.5

#: Lo que se pinta de más alrededor de la ventana: se puede arrastrar sin rasterizar.
BASE_MARGIN_PX = 260.0

#: Techo de las cuatro imágenes de fondo juntas (pareja activa + repuesto); pasado, se recorta el margen.
BASE_PIXEL_BUDGET = 24_000_000
BASE_PIXMAPS = 4

#: Con la mano en movimiento se rasteriza como mucho un tercio del tiempo, según lo que cuesta cada vista.
REBUILD_DUTY = 3.0
MIN_REBUILD_GAP_MS = 16.0
MAX_REBUILD_GAP_MS = 200.0

#: Tras la última rueda o arrastre, cuánto se espera para dejarlo nítido.
SETTLE_MS = 120

#: Más estirado que esto se nota el borrón: sale a cuenta rasterizar.
MAX_STRETCH = 2.0

#: Tras cambiar de tamaño, cuánto se espera antes de avisar (las vistas a medida se rehacen).
RESIZE_SETTLE_MS = 160


@QmlElement
class GraphItem(QQuickPaintedItem):
    """El lienzo del grafo: pinta una escena y traduce el ratón a rutas."""

    nodeHovered = Signal(str)
    nodeClicked = Signal(str)
    nodeActivated = Signal(str)
    nodeMenuRequested = Signal(str, float, float)
    backgroundClicked = Signal()
    viewChanged = Signal()
    insetsChanged = Signal()
    #: El hueco útil ha cambiado y ya está quieto: las vistas a medida se rehacen.
    viewportSettled = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptedMouseButtons(Qt.LeftButton | Qt.RightButton | Qt.MiddleButton)
        self.setAcceptHoverEvents(True)
        self.setFlag(QQuickPaintedItem.ItemHasContents, True)
        self.setRenderTarget(QQuickPaintedItem.FramebufferObject)
        self.setAntialiasing(True)

        self._scene: Scene | None = None
        self._painter = ScenePainter()
        self._zoom = 1.0
        self._pan = QPointF(0.0, 0.0)
        self._hovered = ""
        self._selected = ""
        self._anchor = ""
        self._dragging = False
        self._drag_from = QPointF()
        self._pan_from = QPointF()
        self._moved = 0.0
        self._animation: QVariantAnimation | None = None
        # El encuadre es del programa hasta que el usuario toca el zoom o arrastra.
        self._user_view = False
        #: Lo que tapan los mandos flotantes (izquierda, arriba, derecha, abajo), en píxeles.
        self._insets = [0.0, 0.0, 0.0, 0.0]

        # Un doble clic llega como press, release, press: el primero se retrasa para distinguirlo.
        self._click_timer = QTimer(self)
        self._click_timer.setSingleShot(True)
        self._click_timer.setInterval(180)
        self._click_timer.timeout.connect(self._emit_pending_click)
        self._pending_click = ""

        # Dos imágenes de fondo para que una arista encendida salga por DETRÁS de las fichas apagadas.
        self._base_below: QPixmap | None = None
        self._base_above: QPixmap | None = None
        self._base_zoom = 0.0
        self._base_dimmed = False
        self._base_revision = -1
        self._base_rect = (0.0, 0.0, 0.0, 0.0)      # escena que cubre: (x0, y0, x1, y1)
        #: La pareja del otro énfasis, guardada: entrar y salir de un nodo es un cambio de puntero.
        self._spare: tuple | None = None
        #: Sube cuando cambia algo que el fondo lleva dibujado (escena, ancla), no el foco.
        self._revision = 0
        self._last_build = 0.0
        self._build_ms = 0.0

        self._settle_timer = QTimer(self)
        self._settle_timer.setSingleShot(True)
        self._settle_timer.setInterval(SETTLE_MS)
        self._settle_timer.timeout.connect(self._settle)

        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.setInterval(RESIZE_SETTLE_MS)
        self._resize_timer.timeout.connect(self.viewportSettled)

    # ── la escena ───────────────────────────────────────────────────────────
    def set_scene(self, scene: Scene | None, *, keep_view: bool = False) -> None:
        self._scene = scene
        if scene is not None:
            scene.spotlight(self._anchor or self._selected or None)
        self._invalidate()
        if not keep_view:
            self.fit()
        self.update()

    @property
    def scene(self) -> Scene | None:
        return self._scene

    def _invalidate(self) -> None:
        """Lo dibujado en el fondo ya no vale; el repuesto se suelta aquí mismo."""
        self._revision += 1
        self._spare = None

    # ── pintar ──────────────────────────────────────────────────────────────
    def paint(self, painter: QPainter) -> None:
        painter.fillRect(QRectF(0, 0, self.width(), self.height()), QColor(THEME.palette.canvas))
        scene = self._scene
        if scene is None:
            return

        dimmed = self._focus() != ""
        if not self._ensure_base(dimmed):
            # Sin imagen utilizable: la escena entera, a pelo.
            painter.save()
            painter.translate(self._pan)
            painter.scale(self._zoom, self._zoom)
            self._painter.paint(painter, scene, self._zoom, clip=self._visible())
            painter.restore()
            return

        self._blit(painter, self._base_below)
        self._live(painter, "abajo", dimmed)
        self._blit(painter, self._base_above)
        self._live(painter, "arriba", dimmed)

    def _live(self, painter: QPainter, part: str, dimmed: bool) -> None:
        """Lo encendido, encima del fondo: unas decenas de elementos."""
        if not dimmed:
            return
        painter.save()
        painter.translate(self._pan)
        painter.scale(self._zoom, self._zoom)
        self._painter.paint(painter, self._scene, self._zoom, clip=self._visible(),
                            only_live=True, part=part)
        painter.restore()

    def _focus(self) -> str:
        """Qué archivo ilumina el grafo ahora; mismo orden que `_refresh_spotlight()`."""
        if self._scene is None:
            return ""
        path = self._hovered or self._anchor or self._selected
        return path if path and self._scene.node(path) is not None else ""

    def _visible(self) -> tuple[float, float, float, float]:
        """La ventana, en coordenadas de la escena."""
        x0, y0 = self.to_scene(0.0, 0.0)
        x1, y1 = self.to_scene(self.width(), self.height())
        return (x0, y0, x1, y1)

    # ── las imágenes de fondo ───────────────────────────────────────────────
    def _take_spare(self, dimmed: bool) -> None:
        """Cambia la pareja activa por la guardada si es la que toca y sigue valiendo."""
        spare = self._spare
        if spare is None or spare[0] != dimmed:
            return
        _, below, above, zoom, rect, revision = spare
        if revision != self._revision or zoom != self._zoom or below is None:
            return
        self._spare = (self._base_dimmed, self._base_below, self._base_above,
                       self._base_zoom, self._base_rect, self._base_revision)
        self._base_below, self._base_above = below, above
        self._base_zoom, self._base_rect = zoom, rect
        self._base_revision, self._base_dimmed = revision, dimmed

    def _ensure_base(self, dimmed: bool) -> bool:
        """Deja listas las dos imágenes; `False` si ninguna sirve ni estirada."""
        if self._base_dimmed != dimmed:
            self._take_spare(dimmed)
        usable = (self._base_below is not None and self._base_dimmed == dimmed
                  and self._base_revision == self._revision)
        self._exact = usable and self._base_zoom == self._zoom and self._covers(self._visible())
        if self._exact:
            return True

        # Con la mano en movimiento se rehace de tanto en tanto; sólo se frena si hay algo que estirar.
        busy = usable and (self._dragging or self._settle_timer.isActive())
        elapsed = (time.perf_counter() - self._last_build) * 1000
        gap = min(MAX_REBUILD_GAP_MS, max(MIN_REBUILD_GAP_MS, self._build_ms * REBUILD_DUTY))
        if not busy or elapsed >= gap:
            if self._build_base(dimmed):
                self._exact = True
                return True
        self._settle_timer.start()

        if not usable or not self._base_zoom:
            return False
        stretch = self._zoom / self._base_zoom
        return 1 / MAX_STRETCH <= stretch <= MAX_STRETCH

    def _blit(self, painter: QPainter, pixmap: QPixmap | None) -> None:
        """Copia una de las dos imágenes en su sitio, estirada si el zoom va a medias."""
        if pixmap is None:
            return
        x0, y0, x1, y1 = self._base_rect
        origin = QPointF(self._pan.x() + x0 * self._zoom, self._pan.y() + y0 * self._zoom)
        if self._exact:
            painter.drawPixmap(origin, pixmap)
            return
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        painter.drawPixmap(QRectF(origin, QSizeF((x1 - x0) * self._zoom, (y1 - y0) * self._zoom)),
                           pixmap, QRectF(pixmap.rect()))

    def _covers(self, box: tuple[float, float, float, float]) -> bool:
        x0, y0, x1, y1 = self._base_rect
        return box[0] >= x0 and box[1] >= y0 and box[2] <= x1 and box[3] <= y1

    def _build_base(self, dimmed: bool) -> bool:
        """Rasteriza la ventana más el margen en las dos imágenes."""
        started = time.perf_counter()
        width, height = self.width(), self.height()
        if self._scene is None or width < 1 or height < 1 or self._zoom <= 0:
            return False

        # La pareja del otro énfasis se aparta como repuesto en vez de pintarle encima.
        if self._base_below is not None and self._base_dimmed != dimmed:
            self._spare = (self._base_dimmed, self._base_below, self._base_above,
                           self._base_zoom, self._base_rect, self._base_revision)
            self._base_below = None
            self._base_above = None

        ratio = self.window().devicePixelRatio() if self.window() else 1.0
        margin = BASE_MARGIN_PX
        while margin > 0 and ((width + margin * 2) * (height + margin * 2)
                              * ratio * ratio * BASE_PIXMAPS) > BASE_PIXEL_BUDGET:
            margin = 0.0 if margin < 16 else margin / 2

        target = (max(1, round((width + margin * 2) * ratio)),
                  max(1, round((height + margin * 2) * ratio)))
        if (self._base_below is None
                or (self._base_below.width(), self._base_below.height()) != target):
            self._base_below = QPixmap(*target)
            self._base_above = QPixmap(*target)
            self._base_below.setDevicePixelRatio(ratio)
            self._base_above.setDevicePixelRatio(ratio)

        x0, y0 = self.to_scene(-margin, -margin)
        x1, y1 = self.to_scene(width + margin, height + margin)
        force = Emphasis.MUTED if dimmed else None

        # Abajo lleva el lienzo; arriba va transparente para que se vean las aristas.
        self._base_below.fill(QColor(THEME.palette.canvas))
        self._base_above.fill(Qt.transparent)
        for pixmap, part in ((self._base_below, "abajo"), (self._base_above, "arriba")):
            painter = QPainter(pixmap)
            try:
                painter.translate(-x0 * self._zoom, -y0 * self._zoom)
                painter.scale(self._zoom, self._zoom)
                self._painter.paint(painter, self._scene, self._zoom,
                                    clip=(x0, y0, x1, y1), force=force, part=part)
            finally:
                painter.end()

        self._base_rect = (x0, y0, x1, y1)
        self._base_zoom = self._zoom
        self._base_dimmed = dimmed
        self._base_revision = self._revision
        ahora = time.perf_counter()
        self._build_ms = (ahora - started) * 1000
        self._last_build = ahora
        return True

    def _settle(self) -> None:
        """La mano ha parado: toca dejarlo nítido."""
        self.update()

    # ── coordenadas ─────────────────────────────────────────────────────────
    def to_scene(self, x: float, y: float) -> tuple[float, float]:
        return ((x - self._pan.x()) / self._zoom, (y - self._pan.y()) / self._zoom)

    def _node_at(self, x: float, y: float) -> str:
        if self._scene is None:
            return ""
        node = self._scene.at(*self.to_scene(x, y))
        return node.path if node else ""

    # ── el hueco útil ───────────────────────────────────────────────────────
    def _margin(self) -> float:
        """Aire alrededor del dibujo encajado: menos cuanto más estrecho es el lienzo."""
        return max(20.0, min(48.0, min(self.width(), self.height()) * 0.05))

    def _usable_rect(self) -> QRectF:
        """Lo que queda libre de mandos flotantes y de aire, en píxeles del lienzo."""
        left, top, right, bottom = self._insets
        m = self._margin()
        return QRectF(left + m, top + m,
                      max(1.0, self.width() - left - right - m * 2),
                      max(1.0, self.height() - top - bottom - m * 2))

    def usable_size(self) -> tuple[float, float] | None:
        """El hueco útil para las vistas a medida, o `None` si el lienzo aún no tiene tamaño."""
        if self.width() < 120 or self.height() < 120:
            return None
        rect = self._usable_rect()
        return (rect.width(), rect.height())

    def _set_inset(self, index: int, value: float) -> None:
        if abs(self._insets[index] - value) < 0.5:
            return
        self._insets[index] = float(value)
        self.insetsChanged.emit()
        if not self._user_view:
            self.fit()
        self._resize_timer.start()

    insetLeft = Property(float, lambda self: self._insets[0],
                         lambda self, v: self._set_inset(0, v), notify=insetsChanged)
    insetTop = Property(float, lambda self: self._insets[1],
                        lambda self, v: self._set_inset(1, v), notify=insetsChanged)
    insetRight = Property(float, lambda self: self._insets[2],
                          lambda self, v: self._set_inset(2, v), notify=insetsChanged)
    insetBottom = Property(float, lambda self: self._insets[3],
                           lambda self, v: self._set_inset(3, v), notify=insetsChanged)

    # ── zoom y encuadre ─────────────────────────────────────────────────────
    @Slot()
    def fit(self) -> None:
        """Encaja la escena entera en el hueco que dejan libre los mandos."""
        self._user_view = False
        if self._scene is None or self.width() <= 1 or self.height() <= 1:
            # Sin tamaño todavía: lo pedirá `geometryChange` cuando lo tenga.
            return
        zoom, pan = self._fit_for(self._scene.bounds())
        self._apply_view(zoom, pan)

    def _fit_for(self, bounds: tuple[float, float, float, float]) -> tuple[float, QPointF]:
        """El zoom y el desplazamiento que encajarían ese rectángulo, sin aplicarlos."""
        if self.width() <= 1 or self.height() <= 1:
            return self._zoom, QPointF(self._pan)
        x, y, width, height = bounds
        area = self._usable_rect()
        zoom = max(MIN_ZOOM, min(FIT_MAX_ZOOM, area.width() / width, area.height() / height))
        centre = area.center()
        pan = QPointF(centre.x() - (x + width / 2) * zoom, centre.y() - (y + height / 2) * zoom)
        return zoom, pan

    @Slot(str)
    def centre_on(self, path: str) -> None:
        """Lleva un archivo al centro del hueco útil sin cambiar la ampliación."""
        self._user_view = True
        if self._scene is None:
            return
        node = self._scene.node(path)
        if node is None:
            return
        centre = self._usable_rect().center()
        self._animate_to(self._zoom, QPointF(centre.x() - node.x * self._zoom,
                                             centre.y() - node.y * self._zoom))

    @Slot(float)
    def zoom_by(self, factor: float) -> None:
        self._zoom_at(factor, self._usable_rect().center())

    def _zoom_at(self, factor: float, focus: QPointF) -> None:
        """Amplía dejando quieto el punto bajo el cursor."""
        self._user_view = True
        target = max(MIN_ZOOM, min(MAX_ZOOM, self._zoom * factor))
        if abs(target - self._zoom) < 1e-6:
            return
        ratio = target / self._zoom
        self._apply_view(target, focus - (focus - self._pan) * ratio)

    def _apply_view(self, zoom: float, pan: QPointF) -> None:
        self._zoom, self._pan = zoom, pan
        # Mover la vista cuenta como mano en movimiento: los pasos siguientes estiran y `_settle` afila.
        self._settle_timer.start()
        self.viewChanged.emit()
        self.update()

    def _animate_to(self, zoom: float, pan: QPointF) -> None:
        if self._animation is not None:
            self._animation.stop()
        start_zoom, start_pan = self._zoom, QPointF(self._pan)
        animation = QVariantAnimation(self)
        animation.setDuration(THEME.metrics.normal)
        animation.setStartValue(0.0)
        animation.setEndValue(1.0)
        animation.setEasingCurve(QEasingCurve.OutCubic)
        animation.valueChanged.connect(
            lambda t: self._apply_view(start_zoom + (zoom - start_zoom) * t,
                                       start_pan + (pan - start_pan) * t))
        animation.start()
        self._animation = animation

    # ── énfasis ─────────────────────────────────────────────────────────────
    def _refresh_spotlight(self) -> None:
        if self._scene is None:
            return
        self._scene.spotlight(self._hovered or self._anchor or self._selected or None)
        for node in self._scene.nodes:
            node.anchored = bool(self._anchor) and node.path == self._anchor
        self.update()

    @Slot(str)
    def select(self, path: str) -> None:
        self._selected = path
        self._refresh_spotlight()

    @Slot(str)
    def set_anchor(self, path: str) -> None:
        self._anchor = path
        # El aro del ancla va dentro del fondo: cambiarlo obliga a rehacerlo.
        self._invalidate()
        self._refresh_spotlight()

    def selected(self) -> str:
        return self._selected

    def anchor(self) -> str:
        return self._anchor

    # ── ratón ───────────────────────────────────────────────────────────────
    def hoverMoveEvent(self, event) -> None:
        path = self._node_at(event.position().x(), event.position().y())
        if path == self._hovered:
            return
        self._hovered = path
        self.setCursor(Qt.PointingHandCursor if path else Qt.ArrowCursor)
        self._refresh_spotlight()
        self.nodeHovered.emit(path)

    def hoverEnterEvent(self, event) -> None:
        # Entrar ya encima de un nodo también lo enciende, sin esperar al siguiente movimiento.
        self.hoverMoveEvent(event)

    def hoverLeaveEvent(self, _event) -> None:
        if not self._hovered:
            return
        self._hovered = ""
        self._refresh_spotlight()
        self.nodeHovered.emit("")

    def mousePressEvent(self, event) -> None:
        position = event.position()
        if event.button() == Qt.RightButton:
            path = self._node_at(position.x(), position.y())
            self.nodeMenuRequested.emit(path, position.x(), position.y())
            event.accept()
            return
        self._dragging = True
        self._moved = 0.0
        self._drag_from = QPointF(position)
        self._pan_from = QPointF(self._pan)
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        if not self._dragging:
            return
        delta = event.position() - self._drag_from
        self._moved = max(self._moved, abs(delta.x()) + abs(delta.y()))
        if self._moved > 4.0:
            self._user_view = True
        self._apply_view(self._zoom, self._pan_from + delta)

    def mouseReleaseEvent(self, event) -> None:
        was_dragging = self._dragging
        self._dragging = False
        if self._moved > 4.0:
            if was_dragging:
                self._settle_timer.start()
            return              # eso era arrastrar el lienzo, no pulsar nada
        path = self._node_at(event.position().x(), event.position().y())
        if not path:
            self.backgroundClicked.emit()
            return
        self._pending_click = path
        self._click_timer.start()

    def mouseDoubleClickEvent(self, event) -> None:
        self._click_timer.stop()
        self._pending_click = ""
        path = self._node_at(event.position().x(), event.position().y())
        if path:
            self.nodeActivated.emit(path)

    def _emit_pending_click(self) -> None:
        if self._pending_click:
            self.nodeClicked.emit(self._pending_click)
            self._pending_click = ""

    def wheelEvent(self, event) -> None:
        step = WHEEL_STEP if event.angleDelta().y() > 0 else 1 / WHEEL_STEP
        self._zoom_at(step, QPointF(event.position()))
        event.accept()

    def geometryChange(self, new_geometry, old_geometry) -> None:
        super().geometryChange(new_geometry, old_geometry)
        if new_geometry.width() > 1 and not self._user_view:
            self.fit()
        if new_geometry.size() != old_geometry.size():
            self._resize_timer.start()

    # ── propiedades para QML ────────────────────────────────────────────────
    def _get_zoom(self) -> float:
        return self._zoom

    zoom = Property(float, _get_zoom, notify=viewChanged)

    def _get_hovered(self) -> str:
        return self._hovered

    hovered = Property(str, _get_hovered, notify=nodeHovered)

    def _get_hovered_box(self) -> QRectF:
        """Dónde está en pantalla el archivo bajo el ratón: la ficha flotante se aparta si lo tapa."""
        node = self._scene.node(self._hovered) if self._scene is not None and self._hovered else None
        if node is None:
            return QRectF()
        return QRectF(self._pan.x() + node.left * self._zoom, self._pan.y() + node.top * self._zoom,
                      node.width * self._zoom, node.height * self._zoom)

    hoveredBox = Property(QRectF, _get_hovered_box, notify=nodeHovered)
