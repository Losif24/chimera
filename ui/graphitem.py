"""
graphitem.py — el grafo dentro de Qt Quick.

`QQuickPaintedItem` es el puente: es un elemento de Qt Quick como cualquier otro
—se coloca en un `Layout`, se anima, se le ponen cosas encima— pero por dentro
se pinta con un `QPainter`.  Eso permitió mudar la ventana a Qt Quick sin tirar
el pintor, y sobre todo sin partirlo en dos: lo que se ve aquí y lo que sale al
guardar el PNG lo dibuja exactamente la misma rutina.

**Lo que se repinta y cuándo.**  Mover el ratón por encima del grafo dispara un
evento por píxel recorrido.  Repintar en cada uno es tirar el ordenador: lo que
cambia no es el ratón, es QUÉ NODO hay debajo, y eso cambia unas pocas veces por
segundo.  Así que se repinta cuando cambia el nodo, no cuando cambia el ratón.

**Y aun así se repintaba demasiado.**  TradingTuff —249 archivos, 1030
dependencias— costaba 250 ms por fotograma, y se pagaban enteros en cada paso
de arrastre, de rueda y de ratón.  El 83% se iba en las aristas.

Se arregla partiendo el dibujo en dos: un `QPixmap` con todo el grafo apagado
—rasterizado una vez, cubriendo la ventana más un margen— y encima el nodo con
el foco y sus aristas, que son decenas.  Arrastrar es copiar el pixmap;
cambiar de nodo bajo el ratón es repintar decenas de curvas en vez de dos mil.

El fondo se guarda apagado ENTERO —no se le quita lo encendido— para que no
dependa de QUÉ nodo tiene el foco: así pasear el ratón reutiliza la misma
imagen.  Y el pintor recorta por la ventana: de cerca, casi todo queda fuera.

**El desplazamiento y el zoom** viven aquí y no en la escena.  La escena está en
coordenadas del proyecto y no sabe nada de la ventana; este elemento es el que
traduce entre las dos, y por eso puede ampliar sin recalcular una sola posición.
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

MIN_ZOOM, MAX_ZOOM = 0.06, 6.0
WHEEL_STEP = 1.16

#: Cuánto se pinta de más alrededor de la ventana: lo que se puede arrastrar
#: sin rasterizar nada.
BASE_MARGIN_PX = 260.0

#: Techo de las imágenes de fondo juntas.  Pasado, se recorta el margen.
#: Son CUATRO: la pareja apagada y la encendida (ver `_spare`), y el techo las
#: cuenta todas para que guardar las dos no doble la memoria — en una ventana
#: normal ni se roza, así que en la práctica el margen se queda como estaba.
BASE_PIXEL_BUDGET = 24_000_000
BASE_PIXMAPS = 4

#: Con la mano en movimiento, qué parte del tiempo se puede estar
#: rasterizando: un tercio.  Entre medias se copia el fondo que hay, corrido o
#: estirado, que cuesta un par de milisegundos.
#:
#: Proporcional al coste medido y no un número fijo, porque las siete vistas no
#: cuestan lo mismo ni de lejos: el fondo de «rama» sobre un proyecto de
#: trescientos archivos ronda los 70 ms y el de una gráfica los 6.  Con un
#: techo único, o la vista cara va a tirones o la barata se pasa el rato
#: enseñando una imagen estirada cuando podría rehacerla entera entre
#: fotograma y fotograma.  Con esto, las gráficas se redibujan NÍTIDAS
#: prácticamente en cada paso de rueda y «rama» estira un poco entre repintados
#: — cada una según lo que cuesta.
REBUILD_DUTY = 3.0
#: Y los dos topes: nunca más seguido que un fotograma a 60 Hz —rehacerlo dos
#: veces para el mismo cuadro es trabajo tirado— ni más espaciado que esto, o
#: la imagen estirada se queda demasiado tiempo en pantalla.
MIN_REBUILD_GAP_MS = 16.0
MAX_REBUILD_GAP_MS = 200.0

#: Cuánto se espera, tras la última rueda o arrastre, para dejarlo nítido.
SETTLE_MS = 120

#: Más estirado que esto ya se nota el borrón: sale a cuenta rasterizar.
#:
#: Bajado de 3 a 2 al meter el freno de la rueda.  Antes daba igual —con cada
#: muesca se rehacía el fondo, así que nunca se llegaba a estirar de verdad—;
#: ahora sí se estira, y tres veces es un borrón que se ve.  Al doble no: son
#: cuatro muescas seguidas (1,16⁴ ≈ 1,8) antes de pagar un rasterizado, o sea
#: que sigue habiendo de sobra para que el gesto vaya suelto, pero la imagen
#: que se enseña mientras tanto no llega a verse mal.
MAX_STRETCH = 2.0


@QmlElement
class GraphItem(QQuickPaintedItem):
    """El lienzo del grafo: pinta una escena y traduce el ratón a rutas."""

    nodeHovered = Signal(str)
    nodeClicked = Signal(str)
    nodeActivated = Signal(str)
    nodeMenuRequested = Signal(str, float, float)
    backgroundClicked = Signal()
    viewChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptedMouseButtons(Qt.LeftButton | Qt.RightButton |
                                     Qt.MiddleButton)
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
        # Mientras nadie haya tocado el zoom ni arrastrado, el encuadre es del
        # programa y se rehace al cambiar el tamaño.  En cuanto el usuario mueve
        # algo, deja de serlo: recolocarle la vista porque ha estirado el panel
        # es quitarle de las manos lo que estaba mirando.
        self._user_view = False

        # Un doble clic llega como press, release, press: el primer press ya ha
        # emitido «seleccionado» cuando se descubre que era un doble.  Se retrasa
        # lo justo para poder distinguirlos sin que se note.
        self._click_timer = QTimer(self)
        self._click_timer.setSingleShot(True)
        self._click_timer.setInterval(180)
        self._click_timer.timeout.connect(self._emit_pending_click)
        self._pending_click = ""

        # ── las imágenes de fondo y su validez ──────────────────────────────
        # Dos, para que una arista encendida salga de DETRÁS de las fichas
        # apagadas en vez de cruzarles la cara.
        self._base_below: QPixmap | None = None
        self._base_above: QPixmap | None = None
        self._base_zoom = 0.0
        self._base_dimmed = False
        self._base_revision = -1
        #: El rectángulo de ESCENA que cubre la imagen: (x0, y0, x1, y1).
        self._base_rect = (0.0, 0.0, 0.0, 0.0)
        #: La pareja del OTRO énfasis, guardada tal cual.
        #:
        #: El fondo se rasteriza de dos maneras —entero apagado cuando algo
        #: tiene el foco, y normal cuando no—, y pasear el ratón por el grafo
        #: alterna entre las dos en cuanto se entra y se sale de un nodo.  Con
        #: una sola pareja guardada, cada uno de esos cruces rasterizaba el
        #: grafo ENTERO: medido sobre TradingTuff, veinte cruces = veinte
        #: rasterizados de 50 ms, o sea 20 fotogramas por segundo sólo por
        #: mover el ratón por encima.  Guardando la otra, el cruce pasa a ser
        #: un cambio de puntero.
        #: `(dimmed, abajo, arriba, zoom, rect, revision)`, o `None`.
        self._spare: tuple | None = None
        #: Sube cuando cambia algo que el fondo lleva dibujado (escena, ancla).
        #: Mover el foco NO lo toca: para eso el fondo va entero apagado.
        self._revision = 0
        self._last_build = 0.0
        #: Lo que tardó el último rasterizado, en milisegundos.  De él sale
        #: cada cuánto se puede repetir mientras la mano se mueve.
        self._build_ms = 0.0

        # Tras la última rueda o el último arrastre, rehacer el fondo nítido.
        self._settle_timer = QTimer(self)
        self._settle_timer.setSingleShot(True)
        self._settle_timer.setInterval(SETTLE_MS)
        self._settle_timer.timeout.connect(self._settle)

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
        """Lo que hay dibujado en el fondo ya no vale.

        El repuesto se suelta aquí mismo en vez de dejar que caduque solo por
        la revisión: son varios megas de imagen que ya no sirven para nada, y
        el próximo `_take_spare` los rechazaría igualmente.
        """
        self._revision += 1
        self._spare = None

    # ── pintar ──────────────────────────────────────────────────────────────
    def paint(self, painter: QPainter) -> None:
        painter.fillRect(QRectF(0, 0, self.width(), self.height()),
                         QColor(THEME.palette.canvas))
        scene = self._scene
        if scene is None:
            return

        # Hay foco cuando algo está iluminado: entonces el fondo va apagado y
        # lo encendido se pinta aparte, en medio de las dos capas.
        dimmed = self._focus() != ""
        if not self._ensure_base(dimmed):
            # Sin imagen utilizable: la escena entera, como se hacía siempre.
            painter.save()
            painter.translate(self._pan)
            painter.scale(self._zoom, self._zoom)
            self._painter.paint(painter, scene, self._zoom,
                                clip=self._visible())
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
        self._painter.paint(painter, self._scene, self._zoom,
                            clip=self._visible(), only_live=True, part=part)
        painter.restore()

    def _focus(self) -> str:
        """Qué archivo está iluminando el grafo ahora mismo, si hay alguno.

        El mismo orden que `_refresh_spotlight()`, y tiene que serlo: si no,
        el fondo se guardaría apagado con la escena encendida.
        """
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
        """Cambia la pareja activa por la guardada, si la guardada es la que
        toca ahora y sigue valiendo.  Si no, no hace nada.

        Es un intercambio de referencias: no copia ni un píxel.
        """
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
        """Deja listas las dos imágenes de fondo.  `False` si no hay ninguna
        que sirva —ni siquiera estirada— y toca pintar la escena a pelo.
        """
        if self._base_dimmed != dimmed:
            self._take_spare(dimmed)
        usable = (self._base_below is not None
                  and self._base_dimmed == dimmed
                  and self._base_revision == self._revision)
        self._exact = (usable and self._base_zoom == self._zoom
                       and self._covers(self._visible()))
        if self._exact:
            return True

        # Con la mano en movimiento se rehace de tanto en tanto; el resto de
        # fotogramas salen de lo que ya hay, corrido o estirado.
        # Sólo se frena cuando hay un fondo que estirar (`usable`).  Si la
        # escena o el ancla acaban de cambiar, la imagen guardada ya no vale
        # para nada y saltarse el rasterizado no ahorra: obliga a pintar la
        # escena entera a pelo en ese fotograma y en todos los siguientes, que
        # es MÁS caro que rehacer el fondo una vez.
        busy = usable and (self._dragging or self._settle_timer.isActive())
        elapsed = (time.perf_counter() - self._last_build) * 1000
        gap = min(MAX_REBUILD_GAP_MS,
                  max(MIN_REBUILD_GAP_MS, self._build_ms * REBUILD_DUTY))
        if not busy or elapsed >= gap:
            if self._build_base(dimmed):
                self._exact = True
                return True
        self._settle_timer.start()

        if not usable or not self._base_zoom:
            return False
        # Zoom a medias: se estira lo que hay y `_settle` lo deja nítido.
        stretch = self._zoom / self._base_zoom
        return 1 / MAX_STRETCH <= stretch <= MAX_STRETCH

    def _blit(self, painter: QPainter, pixmap: QPixmap | None) -> None:
        """Copia una de las dos imágenes en su sitio."""
        if pixmap is None:
            return
        x0, y0, x1, y1 = self._base_rect
        origin = QPointF(self._pan.x() + x0 * self._zoom,
                         self._pan.y() + y0 * self._zoom)
        if self._exact:
            painter.drawPixmap(origin, pixmap)
            return
        # El tamaño sale del rectángulo y su zoom, no de dividir el del
        # pixmap: eso redondea con la densidad de pantalla y da saltos.
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        painter.drawPixmap(
            QRectF(origin, QSizeF((x1 - x0) * self._zoom,
                                  (y1 - y0) * self._zoom)),
            pixmap, QRectF(pixmap.rect()))

    def _covers(self, box: tuple[float, float, float, float]) -> bool:
        x0, y0, x1, y1 = self._base_rect
        return (box[0] >= x0 and box[1] >= y0 and box[2] <= x1 and box[3] <= y1)

    def _build_base(self, dimmed: bool) -> bool:
        """Rasteriza la ventana más el margen en las dos imágenes."""
        started = time.perf_counter()
        width, height = self.width(), self.height()
        if self._scene is None or width < 1 or height < 1 or self._zoom <= 0:
            return False

        # Cambiar de énfasis no tira la pareja que había: se aparta como
        # repuesto y se rasteriza sobre imágenes nuevas.  Sin apartarla, se
        # pintaría encima de ella y el próximo cruce del ratón volvería a
        # costar un rasterizado entero, que es justo lo que se quiere evitar.
        if self._base_below is not None and self._base_dimmed != dimmed:
            self._spare = (self._base_dimmed, self._base_below,
                           self._base_above, self._base_zoom,
                           self._base_rect, self._base_revision)
            self._base_below = None
            self._base_above = None

        ratio = self.window().devicePixelRatio() if self.window() else 1.0
        # El margen se recorta antes que pasarse del presupuesto de píxeles.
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

        # La esquina de las imágenes es la de la ventana retrocedida el margen.
        x0, y0 = self.to_scene(-margin, -margin)
        x1, y1 = self.to_scene(width + margin, height + margin)
        force = Emphasis.MUTED if dimmed else None

        # Abajo lleva el lienzo; arriba va transparente para que se vean las
        # aristas de debajo.
        self._base_below.fill(QColor(THEME.palette.canvas))
        self._base_above.fill(Qt.transparent)
        for pixmap, part in ((self._base_below, "abajo"),
                             (self._base_above, "arriba")):
            painter = QPainter(pixmap)
            try:
                painter.translate(-x0 * self._zoom, -y0 * self._zoom)
                painter.scale(self._zoom, self._zoom)
                self._painter.paint(painter, self._scene, self._zoom,
                                    clip=(x0, y0, x1, y1), force=force,
                                    part=part)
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
        return ((x - self._pan.x()) / self._zoom,
                (y - self._pan.y()) / self._zoom)

    def _node_at(self, x: float, y: float) -> str:
        if self._scene is None:
            return ""
        node = self._scene.at(*self.to_scene(x, y))
        return node.path if node else ""

    # ── zoom y encuadre ─────────────────────────────────────────────────────
    @Slot()
    def fit(self) -> None:
        """Encaja la escena entera en la ventana, con aire alrededor."""
        self._user_view = False
        if self._scene is None or self.width() <= 1 or self.height() <= 1:
            # Todavía no tiene tamaño: lo pedirá `geometryChange` cuando lo
            # tenga.  Antes esta salida era definitiva y el grafo se quedaba con
            # el encuadre de un lienzo de cero píxeles — o sea, ampliadísimo.
            return
        zoom, pan = self._fit_for(self._scene.bounds())
        self._apply_view(zoom, pan)

    def _fit_for(self, bounds: tuple[float, float, float, float]
                ) -> tuple[float, QPointF]:
        """El zoom y el desplazamiento que encajarían ESE rectángulo, sin
        aplicarlos — lo que usa `fit()` para no repetir la cuenta dos veces.
        """
        if self.width() <= 1 or self.height() <= 1:
            return self._zoom, QPointF(self._pan)
        x, y, width, height = bounds
        margin = 60.0
        zoom = max(MIN_ZOOM, min(MAX_ZOOM,
                                 min((self.width() - margin * 2) / width,
                                     (self.height() - margin * 2) / height)))
        pan = QPointF(self.width() / 2 - (x + width / 2) * zoom,
                     self.height() / 2 - (y + height / 2) * zoom)
        return zoom, pan

    @Slot(str)
    def centre_on(self, path: str) -> None:
        """Lleva un archivo al centro sin cambiar la ampliación."""
        self._user_view = True
        if self._scene is None:
            return
        node = self._scene.node(path)
        if node is None:
            return
        self._animate_to(self._zoom,
                         QPointF(self.width() / 2 - node.x * self._zoom,
                                 self.height() / 2 - node.y * self._zoom))

    @Slot(float)
    def zoom_by(self, factor: float) -> None:
        self._zoom_at(factor, QPointF(self.width() / 2, self.height() / 2))

    def _zoom_at(self, factor: float, focus: QPointF) -> None:
        """Amplía dejando quieto el punto que hay bajo el cursor.

        Ampliar respecto al centro de la ventana obliga a recolocar a mano
        después de cada rueda; respecto al cursor, el sitio que se está mirando
        se queda donde estaba y no hay que perseguirlo.
        """
        self._user_view = True
        target = max(MIN_ZOOM, min(MAX_ZOOM, self._zoom * factor))
        if abs(target - self._zoom) < 1e-6:
            return
        ratio = target / self._zoom
        self._apply_view(target, focus - (focus - self._pan) * ratio)

    def _apply_view(self, zoom: float, pan: QPointF) -> None:
        self._zoom, self._pan = zoom, pan
        # Mover la vista cuenta como mano en movimiento, igual que arrastrar.
        #
        # Sin esta línea el freno de ahí arriba no llegaba a actuar NUNCA con
        # la rueda: sólo se consideraba «ocupado» mientras se arrastraba o
        # mientras el temporizador de asentar estuviera corriendo, y ese
        # temporizador sólo arrancaba cuando el rasterizado se saltaba.  Como
        # cada paso de rueda sí rasterizaba, nunca se saltaba, nunca arrancaba
        # el temporizador y el paso siguiente volvía a rasterizar entero: en
        # «rama» eran 200 ms por muesca de rueda, o sea cinco fotogramas por
        # segundo mientras se hacía zoom.  Con esto, el primer paso deja el
        # fondo nítido, los siguientes lo estiran —un par de milisegundos— y
        # `_settle` lo vuelve a dejar nítido al soltar.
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
            lambda t: self._apply_view(
                start_zoom + (zoom - start_zoom) * t,
                start_pan + (pan - start_pan) * t))
        animation.start()
        self._animation = animation

    # ── énfasis ─────────────────────────────────────────────────────────────
    def _refresh_spotlight(self) -> None:
        if self._scene is None:
            return
        self._scene.spotlight(self._hovered or self._anchor or self._selected
                              or None)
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
        # El aro del ancla va dentro del fondo: cambiarlo sí obliga a
        # rehacerlo, al revés que mover el foco.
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
            return              # el ratón se ha movido, lo que se mira no
        self._hovered = path
        self.setCursor(Qt.PointingHandCursor if path else Qt.ArrowCursor)
        self._refresh_spotlight()
        self.nodeHovered.emit(path)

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
            # Soltado: si el fondo se quedó corto, rehacerlo ahora.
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

    # ── propiedades para QML ────────────────────────────────────────────────
    def _get_zoom(self) -> float:
        return self._zoom

    zoom = Property(float, _get_zoom, notify=viewChanged)

    def _get_hovered(self) -> str:
        return self._hovered

    hovered = Property(str, _get_hovered, notify=nodeHovered)
