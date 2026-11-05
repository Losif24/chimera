"""graphitem.py — el grafo dentro de Qt Quick, pintado con el mismo `ScenePainter` que el PNG.

El fondo apagado se rasteriza en un pixmap (ventana + margen) y encima va sólo lo encendido:
arrastrar es copiar el pixmap y cambiar de nodo es repintar decenas de curvas, no miles.
"""
from __future__ import annotations

import math
import threading
import time
from collections import deque

from PySide6.QtCore import (Property, QAbstractAnimation, QObject, QPointF, QRectF, QSizeF, Qt, QThread,
                            QTimer, Signal, Slot, QEasingCurve, QVariantAnimation)
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtQml import QmlElement
from PySide6.QtQuick import QQuickPaintedItem

from ..render.painter import ScenePainter
from ..render.scene import RECTANGULARES, Scene
from ..render.theme import THEME, animaciones_reducidas
from .paleta_code import plano
from .turnos import cediendo
from .rasterizador import Fondo, Pedido, Rasterizador, pintar_fondos, pintar_rejilla

QML_IMPORT_NAME = "chimera"
QML_IMPORT_MAJOR_VERSION = 1

#: El mínimo deja que hasta un proyecto de miles de archivos quepa entero al encajar (y un Diagrama
#: de flujo de cientos de pasos: el de chimera pide 0,014).
MIN_ZOOM, MAX_ZOOM = 0.004, 6.0
WHEEL_STEP = 1.16
#: El encuadre automático no amplía más que esto: un vecindario de dos archivos no llena la pantalla.
FIT_MAX_ZOOM = 1.5
#: Por debajo de esto la letra no se lee: un dibujo alto se encaja a lo ancho y se recorre.
LEGIBLE_ZOOM = 0.3

#: Lo que se pinta de más alrededor de la ventana: se puede arrastrar sin rasterizar.
BASE_MARGIN_PX = 260.0

#: Techo de las cuatro imágenes de fondo juntas (pareja activa + repuesto); pasado, se recorta el margen.
BASE_PIXEL_BUDGET = 24_000_000
BASE_PIXMAPS = 4

#: Con la mano en movimiento se rasteriza como mucho un tercio del tiempo, según lo que cuesta cada vista.
#: El tope deja que una vista pesada (medio segundo por imagen) se estire entre tanto en vez de
#: rasterizar cada 200 ms y dejar la rueda y el arrastre sin respuesta.
REBUILD_DUTY = 3.0
MIN_REBUILD_GAP_MS = 16.0
MAX_REBUILD_GAP_MS = 1500.0

#: Tras la última rueda o arrastre, cuánto se espera para dejarlo nítido.
SETTLE_MS = 120

#: Más estirado que esto se nota el borrón: sale a cuenta rasterizar.
MAX_STRETCH = 2.0

#: Tras cambiar de tamaño, cuánto se espera antes de avisar (las vistas a medida se rehacen).
RESIZE_SETTLE_MS = 160

#: Mantener pulsado un archivo este tiempo sin moverlo lo «levanta» para soltarlo en otra carpeta.
HOLD_TO_CARRY_MS = 420

#: Transiciones: cambiar de escena funde la anterior; encender un archivo sube la luz poco a poco.
FUNDIDO_MS = 200
LUZ_MS = 110
#: La rueda: una muesca (120) multiplica el zoom por WHEEL_STEP y un panel táctil avanza en proporción.
#: El zoom persigue su objetivo con esta constante (~95 % en 3τ = 120 ms), sin saltos de escalón.
RUEDA_TAU_MS = 40.0
#: Soltar un arrastre rápido: el dibujo sigue y frena solo. Velocidades en px/ms; frenado exponencial.
INERCIA_TAU_MS = 160.0
INERCIA_ARRANQUE, INERCIA_TOPE, INERCIA_FIN = 0.25, 4.0, 0.02
#: La velocidad sale de los últimos 80 ms del arrastre; parado 50 ms antes de soltar, no hay inercia.
INERCIA_VENTANA_MS, INERCIA_QUIETO_MS = 80.0, 50.0
#: Luz de su color detrás de lo encendido, (alcance en px de pantalla, opacidad en el centro):
#: el foco siempre; sus vecinos sólo si son pocos (con muchos sería niebla). Capas de dentro a fuera.
BRILLO_FOCO, BRILLO_VECINO, BRILLO_VECINOS = (22.0, 0.34), (12.0, 0.2), 24
BRILLO_CAPAS = (1.0, 0.8, 0.6, 0.42, 0.26, 0.12)

#: Desde este tamaño de escena, o si su último fondo costó esto, se pinta en el hilo del rasterizador
#: y el lienzo enseña entretanto la imagen anterior estirada o un boceto: nunca se congela.
FONDO_HILO_PIEZAS = 1500
FONDO_HILO_MS = 35.0
#: Lo que se ve de la pareja sin apagar mientras llega la apagada (al pasar por encima de un archivo).
OPACIDAD_ESPERA = 0.4

#: El buscador: cuántas filas devuelve y cuánto dura el vuelo hasta lo encontrado (según lo lejos).
BUSCAR_TOPE = 50
VUELO_MIN_MS, VUELO_MAX_MS = 650, 900
#: Curvatura del vuelo: cuanto más alta, más se aleja la cámara para cruzar distancias largas.
VUELO_RHO = math.sqrt(2.0)
#: Al llegar, la tarjeta con este aire alrededor (en veces su tamaño) es lo que se encaja.
VUELO_AIRE = 2.2
#: Si ya se estaba más cerca que el encaje pero sin pasar de esto, el vuelo conserva el zoom.
VUELO_ZOOM_LEER = 2.5
#: Los aros que laten alrededor de lo encontrado al llegar: cuántos y en cuánto tiempo.
HALO_PULSOS, HALO_MS = 3, 1500


@QmlElement
class GraphItem(QQuickPaintedItem):
    """El lienzo del grafo: pinta una escena y traduce el ratón a rutas."""

    nodeHovered = Signal(str)
    nodeClicked = Signal(str)
    nodeActivated = Signal(str)
    nodeMenuRequested = Signal(str, float, float)
    backgroundClicked = Signal()
    viewChanged = Signal()
    #: Zoom pedido a mano (rueda, + / −, los botones): QML enseña un momento el «N %».
    zoomManual = Signal()
    insetsChanged = Signal()
    #: El hueco útil ha cambiado y ya está quieto: las vistas a medida se rehacen.
    viewportSettled = Signal()
    #: Se soltó un archivo levantado sobre otra carpeta: (archivo, carpeta destino).
    nodeDropped = Signal(str, str)
    #: Botón derecho sobre el fondo de una carpeta (Rama, Mapa de peso): (carpeta, x, y).
    zoneMenuRequested = Signal(str, float, float)
    carryChanged = Signal()
    #: Llegó otra escena (otra vista, otro proyecto): el buscador abierto vuelve a buscar en ella.
    escenaCambiada = Signal()
    #: Cambió el archivo encendido (señalado, elegido o anclado): el minimapa lo marca.
    focoCambiado = Signal()
    #: Una escena puesta desde otro hilo, reenviada al de la ventana: (escena, conservar encuadre).
    _escenaDeOtroHilo = Signal(object, bool)
    #: Desde `paint` (hilo de render): que el de la ventana arranque el temporizador de afilar.
    _afilarPedido = Signal()
    #: Del hilo del rasterizador: un fondo pintado (`Fondo`), atendido en el de la ventana.
    _fondoListo = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptedMouseButtons(Qt.LeftButton | Qt.RightButton | Qt.MiddleButton)
        self.setAcceptHoverEvents(True)
        self.setFlag(QQuickPaintedItem.ItemHasContents, True)
        self.setRenderTarget(QQuickPaintedItem.FramebufferObject)
        self.setAntialiasing(True)

        self._scene: Scene | None = None
        self._painter = ScenePainter()
        self._painter_previo = ScenePainter()        # el del hilo del calentador: cachés propias
        self._previo_cerrojo = threading.Lock()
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
        # QImage y no QPixmap: `paint` corre en el hilo de render de Qt Quick, y un QPixmap no se
        # puede usar fuera del de la ventana.
        self._base_below: QImage | None = None
        self._base_above: QImage | None = None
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
        self._afilarPedido.connect(self._afilar_luego, Qt.QueuedConnection)

        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.setInterval(RESIZE_SETTLE_MS)
        self._resize_timer.timeout.connect(self.viewportSettled)

        # Levantar un archivo con una pulsación larga y soltarlo en otra carpeta.
        self._hold_timer = QTimer(self)
        self._hold_timer.setSingleShot(True)
        self._hold_timer.setInterval(HOLD_TO_CARRY_MS)
        self._hold_timer.timeout.connect(self._levantar)
        self._hold_path = ""
        self._carry = ""
        self._carry_pos = QPointF()
        self._drop: tuple | None = None

        #: El último fotograma de la escena anterior, que se desvanece encima de la nueva.
        self._fantasma: QImage | None = None
        self._fantasma_alfa = 0.0
        self._fundido = self._animacion(FUNDIDO_MS, self._al_fundir)
        self._fundido.finished.connect(self._fin_fundido)
        # valueChanged no siempre llegaba (el fantasma se quedaba a opacidad 1 tapando la vista nueva):
        # el desvanecido se calcula por RELOJ y este pulso sólo pide repintar.
        self._fantasma_t0 = 0.0
        self._pulso_fundido = QTimer(self)
        self._pulso_fundido.setInterval(16)
        self._pulso_fundido.timeout.connect(self._latir_fundido)
        #: De 0 a 1 al cambiar lo encendido: el fondo apagado y las aristas vivas entran a la vez.
        # Por RELOJ, como el fantasma: valueChanged no llegaba y lo resaltado parpadeaba o no salía.
        self._luz_t0 = -1e9
        self._pulso_luz = QTimer(self)
        self._pulso_luz.setInterval(16)
        self._pulso_luz.timeout.connect(self._latir_luz)

        # El buscador: el vuelo en curso, el nodo que late al llegar y la vista a la que vuelve Esc.
        self._vuelo: QVariantAnimation | None = None
        self._halo_path = ""
        self._halo_t = 1.0
        self._halo_t0 = 0.0
        self._pulso_halo = QTimer(self)
        self._pulso_halo.setInterval(16)
        self._pulso_halo.timeout.connect(self._al_latir)
        self._vista_guardada: tuple | None = None
        self._escenaDeOtroHilo.connect(self._poner_de_otro_hilo, Qt.QueuedConnection)

        # La cámara que se mueve sola: el zoom de la rueda persiguiendo su objetivo y la inercia al
        # soltar. Con las animaciones del sistema apagadas, ni una ni otra: la rueda salta como antes.
        self._quieto = animaciones_reducidas()
        self._rueda_objetivo: float | None = None
        self._rueda_foco = QPointF()
        self._inercia: tuple[float, float] | None = None
        self._rastro: deque = deque(maxlen=16)
        self._camara_t = 0.0
        self._pulso_camara = QTimer(self)
        self._pulso_camara.setInterval(16)
        self._pulso_camara.timeout.connect(self._al_mover_camara)

        # Los fondos de las escenas grandes, en otro hilo: el último que llegó y el que se espera.
        self._rasterizador = Rasterizador(self._fondoListo.emit)
        self._fondoListo.connect(self._al_llegar_fondo, Qt.QueuedConnection)
        self._listo: Fondo | None = None
        self._pendiente: tuple | None = None

    # ── la escena ───────────────────────────────────────────────────────────
    def set_scene(self, scene: Scene | None, *, keep_view: bool = False) -> None:
        # Sólo en el hilo de la ventana: desde otro, los temporizadores no arrancan (el fundido
        # tampoco) y la escena anterior se quedaba encima. Se reenvía y se pone allí.
        if QThread.currentThread() is not self.thread():
            self._escenaDeOtroHilo.emit(scene, keep_view)
            return
        self._soltar_sin_mover()
        self._parar_camara()
        if self._animation is not None:
            self._animation.stop()                   # el acercamiento de entrar en un módulo acaba aquí
        if self._scene is not None and scene is not None and self.width() > 1 and self.isVisible():
            self._fantasma = self._instantanea()
            self._fantasma_alfa = 1.0
            self._fantasma_t0 = time.perf_counter()
            self._fundido.stop()
            if self._fantasma is not None:
                self._fundido.start()
                self._pulso_fundido.start()
        self._scene = scene
        # Lo pintado o pedido era de la anterior: fuera, para que mientras llega el fondo nuevo no se
        # enseñe estirada otra escena.
        self._rasterizador.cancelar()
        self._pendiente = self._listo = None
        self._base_below = self._base_above = None
        if scene is not None:
            scene.spotlight(self._anchor or self._selected or None)
        # Lo del buscador era de la escena anterior: ni late ni hay vista a la que volver.
        self._pulso_halo.stop()
        self._halo_path = ""
        self._vista_guardada = None
        self._invalidate()
        # Conservar el encuadre sólo si lo puso el usuario: el automático se rehace con la escena nueva.
        if not keep_view or not self._user_view:
            self.fit()
        if scene is not None:
            self._adoptar_previo(scene)
        self.update()
        self.escenaCambiada.emit()

    @Slot(object, bool)
    def _poner_de_otro_hilo(self, scene, keep_view: bool) -> None:
        self.set_scene(scene, keep_view=keep_view)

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
        self._rejilla(painter, self.width(), self.height(), self._pan.x(), self._pan.y())
        scene = self._scene
        if scene is None:
            return

        dimmed = self._focus() != ""
        if not self._ensure_base(dimmed):
            if self._pendiente is not None:
                # El fondo se está pintando en otro hilo: lo que haya de antes, o un boceto.
                self._pintar_mientras(painter, scene, dimmed)
                self._pintar_fantasma(painter)
                self._pintar_halo(painter)
                return
            # Sin imagen utilizable: la escena entera, a pelo.
            painter.save()
            painter.translate(self._pan)
            painter.scale(self._zoom, self._zoom)
            self._painter.paint(painter, scene, self._zoom, clip=self._visible())
            painter.restore()
            self._pintar_arrastre(painter)
            self._pintar_zona(painter)
            self._pintar_halo(painter)
            return

        luz = self._luz                                   # una sola lectura por fotograma
        fundiendo = luz < 1.0
        previo = self._par_previo(dimmed) if fundiendo and self.__dict__.get("_fundir_fondo") else None
        if previo is not None:
            # Se apaga o se enciende el fondo: el par de antes debajo y el nuevo encima, cada vez más opaco.
            self._blit(painter, previo[0])
            self._blit(painter, previo[1])
            painter.setOpacity(luz)
        vivo = luz if fundiendo else 1.0            # de un archivo a otro sólo sube lo encendido
        self._blit(painter, self._base_below)
        painter.setOpacity(vivo)
        if dimmed:
            self._pintar_brillo(painter, scene)
        self._live(painter, "abajo", dimmed)
        painter.setOpacity(luz if previo is not None else 1.0)
        self._blit(painter, self._base_above)
        painter.setOpacity(vivo)
        self._live(painter, "arriba", dimmed)
        painter.setOpacity(1.0)
        self._pintar_arrastre(painter)
        self._pintar_zona(painter)
        self._pintar_fantasma(painter)
        self._pintar_halo(painter)

    def _pintar_fantasma(self, painter: QPainter) -> None:
        """La escena anterior desvaneciéndose encima de la nueva."""
        # El fantasma sólo existe mientras se funde: pasado su tiempo se suelta y no tapa nada.
        if self._fantasma is not None:
            t = (time.perf_counter() - self._fantasma_t0) * 1000 / FUNDIDO_MS
            if t >= 1.0:
                # Esto corre en el hilo de render: sólo se suelta la imagen. Parar aquí el pulso
                # («Timers cannot be stopped from another thread») tumbaba la ventana al pulsar un archivo.
                self._fantasma = None
                self._fantasma_alfa = 0.0
            else:
                self._fantasma_alfa = (1.0 - t) ** 3          # OutCubic al revés
        fantasma = self._fantasma
        if fantasma is not None:
            painter.setOpacity(self._fantasma_alfa)
            painter.drawImage(QPointF(0, 0), fantasma)
            painter.setOpacity(1.0)

    def _soltar_fantasma(self) -> None:
        self._fantasma = None
        self._fantasma_alfa = 0.0
        self._pulso_fundido.stop()

    @Slot()
    def _latir_fundido(self) -> None:
        """En el hilo de la ventana: el pulso se para él solo cuando el fantasma ya se fue."""
        if self._fantasma is None or (time.perf_counter() - self._fantasma_t0) * 1000 >= FUNDIDO_MS:
            self._soltar_fantasma()
        self.update()

    @Slot()
    def _fin_fundido(self) -> None:
        if self._fantasma is not None and (time.perf_counter() - self._fantasma_t0) * 1000 >= FUNDIDO_MS:
            self._soltar_fantasma()
        self.update()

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
        self._adoptar()
        if self._base_dimmed != dimmed:
            self._take_spare(dimmed)
        usable = (self._base_below is not None and self._base_dimmed == dimmed
                  and self._base_revision == self._revision)
        self._exact = usable and self._base_zoom == self._zoom and self._covers(self._visible())
        if self._exact:
            return True

        # Con la mano en movimiento se rehace de tanto en tanto; sólo se frena si hay algo que estirar.
        # Si la de ahora ya no se puede estirar, se rehace YA: pintar la escena entera a pelo cuesta
        # lo mismo y se repetía en cada fotograma (el Flujo de 563 pasos: 0,7 s por paso de rueda).
        stretch = self._zoom / self._base_zoom if usable and self._base_zoom else 0.0
        estirable = 1 / MAX_STRETCH <= stretch <= MAX_STRETCH
        busy = usable and (self._dragging or self._settle_timer.isActive())
        elapsed = (time.perf_counter() - self._last_build) * 1000
        gap = min(MAX_REBUILD_GAP_MS, max(MIN_REBUILD_GAP_MS, self._build_ms * REBUILD_DUTY))
        if not busy or elapsed >= gap or not estirable:
            pedido = self._pedido(dimmed)
            if pedido is not None and self._en_hilo():
                self._pedir_fondo(pedido)
                # Mientras llega, la de ahora estirada aunque se note: mejor borrosa que congelada.
                return usable
            if pedido is not None and self._build_base(pedido):
                self._exact = True
                return True
        # Esto corre en el hilo de render: el temporizador se arranca en el de la ventana, en cola
        # (arrancarlo aquí daba «Timers cannot be started from another thread» y nunca afilaba).
        self._afilarPedido.emit()
        return estirable

    @Slot()
    def _afilar_luego(self) -> None:
        self._settle_timer.start()

    def _blit(self, painter: QPainter, imagen: QImage | None, exacto: bool | None = None,
              zoom: float | None = None, rect: tuple | None = None) -> None:
        """Copia una imagen de fondo en su sitio, estirada si el zoom va a medias (por omisión, la pareja activa)."""
        if imagen is None:
            return
        x0, y0, x1, y1 = self._base_rect if rect is None else rect
        if zoom is not None:
            exacto = zoom == self._zoom
        origin = QPointF(self._pan.x() + x0 * self._zoom, self._pan.y() + y0 * self._zoom)
        if self._exact if exacto is None else exacto:
            painter.drawImage(origin, imagen)
            return
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        painter.drawImage(QRectF(origin, QSizeF((x1 - x0) * self._zoom, (y1 - y0) * self._zoom)),
                          imagen, QRectF(imagen.rect()))

    def _covers(self, box: tuple[float, float, float, float]) -> bool:
        x0, y0, x1, y1 = self._base_rect
        return box[0] >= x0 and box[1] >= y0 and box[2] <= x1 and box[3] <= y1

    def _pedido(self, dimmed: bool) -> Pedido | None:
        """Qué hay que rasterizar para la vista de ahora: la ventana más el margen."""
        if self._scene is None or self._zoom <= 0:
            return None
        return self._pedido_para(self._scene, self._zoom, self._pan, dimmed, self._revision)

    def _pedido_para(self, escena: Scene, zoom: float, pan: QPointF, dimmed: bool,
                     revision: int) -> Pedido | None:
        """Lo mismo para cualquier escena y encuadre (el precalentado pinta antes de mostrarla)."""
        width, height = self.width(), self.height()
        if width < 1 or height < 1:
            return None
        ratio = self.window().devicePixelRatio() if self.window() else 1.0
        margin = BASE_MARGIN_PX
        while margin > 0 and ((width + margin * 2) * (height + margin * 2)
                              * ratio * ratio * BASE_PIXMAPS) > BASE_PIXEL_BUDGET:
            margin = 0.0 if margin < 16 else margin / 2
        target = (max(1, round((width + margin * 2) * ratio)),
                  max(1, round((height + margin * 2) * ratio)))
        x0, y0 = (-margin - pan.x()) / zoom, (-margin - pan.y()) / zoom
        x1, y1 = (width + margin - pan.x()) / zoom, (height + margin - pan.y()) / zoom
        return Pedido(escena, zoom, (x0, y0, x1, y1), target, ratio, dimmed, revision,
                      (width + margin * 2, height + margin * 2, pan.x() + margin, pan.y() + margin))

    def fondo_previo(self, escena: Scene) -> None:
        """Pinta de antemano el fondo con el encuadre que tendrá `escena` al mostrarse (se llama desde
        el hilo del calentador): cambiar a ella ya no espera al rasterizador."""
        if escena is self._scene or "_previo" in escena.__dict__ or self.width() <= 1 or self.height() <= 1:
            return
        try:
            zoom, pan = self._fit_for(escena.bounds(), escena)
            pedido = self._pedido_para(escena, zoom, pan, False, 0)
            if pedido is None:
                return
            with self._previo_cerrojo:
                escena.spotlight(None)               # lo que se pinta es lo apagado de énfasis
                gen = escena.luz_gen
                with cediendo():
                    abajo, arriba = pintar_fondos(self._painter_previo, pedido)
                if escena.luz_gen == gen:
                    escena.__dict__["_previo"] = (pedido, abajo, arriba)
        except Exception:  # noqa: BLE001 — sin precalentado se pinta al mostrarla, como siempre
            pass

    def _adoptar_previo(self, escena: Scene) -> None:
        """Si el fondo precalentado de `escena` es para este mismo encuadre y tamaño, pasa a ser el activo."""
        previo = escena.__dict__.pop("_previo", None)
        if previo is None or self._focus() or self._anchor:
            return
        pedido, abajo, arriba = previo
        ahora = self._pedido_para(escena, self._zoom, self._pan, False, self._revision)
        if (ahora is None or ahora.zoom != pedido.zoom or ahora.pixeles != pedido.pixeles
                or ahora.ratio != pedido.ratio or ahora.rect != pedido.rect or ahora.rejilla != pedido.rejilla):
            return
        self._poner_par(False, abajo, arriba, pedido.zoom, pedido.rect)
        self._last_build = time.perf_counter()

    def _poner_par(self, dimmed: bool, below: QImage, above: QImage, zoom: float, rect: tuple) -> None:
        """Deja una pareja como la activa; la del otro énfasis se aparta como repuesto."""
        if self._base_below is not None and self._base_dimmed != dimmed:
            self._spare = (self._base_dimmed, self._base_below, self._base_above,
                           self._base_zoom, self._base_rect, self._base_revision)
        self._base_below, self._base_above = below, above
        self._base_zoom, self._base_rect = zoom, rect
        self._base_dimmed, self._base_revision = dimmed, self._revision

    def _build_base(self, pedido: Pedido) -> bool:
        """Rasteriza aquí mismo (escenas pequeñas), reutilizando las imágenes si tienen la medida."""
        started = time.perf_counter()
        reusar = (self._base_below is not None and self._base_dimmed == pedido.apagado
                  and (self._base_below.width(), self._base_below.height()) == pedido.pixeles)
        below, above = pintar_fondos(self._painter, pedido,
                                     *((self._base_below, self._base_above) if reusar else ()))
        self._poner_par(pedido.apagado, below, above, pedido.zoom, pedido.rect)
        ahora = time.perf_counter()
        self._build_ms = (ahora - started) * 1000
        self._last_build = ahora
        pedido.escena.__dict__["_coste_fondo_ms"] = self._build_ms
        return True

    # ── el rasterizador de fondo ────────────────────────────────────────────
    def _en_hilo(self) -> bool:
        """Si el fondo de esta escena se pinta en otro hilo: grande, o cara la última vez."""
        escena = self._scene
        if len(escena.nodes) + len(escena.links) + len(escena.labels) >= FONDO_HILO_PIEZAS:
            return True
        return escena.__dict__.get("_coste_fondo_ms", 0.0) >= FONDO_HILO_MS

    def _pedir_fondo(self, pedido: Pedido) -> None:
        clave = pedido.clave
        if clave == self._pendiente:
            return
        self._pendiente = clave
        self._last_build = time.perf_counter()
        self._rasterizador.pedir(pedido)

    @Slot(object)
    def _al_llegar_fondo(self, fondo: Fondo) -> None:
        """En el hilo de la ventana: se guarda y lo adopta el próximo `paint` (que es quien usa los fondos)."""
        if fondo.pedido.clave == self._pendiente:
            self._pendiente = None
        if fondo.abajo is not None:
            self._build_ms = fondo.ms
            fondo.pedido.escena.__dict__["_coste_fondo_ms"] = fondo.ms
            self._listo = fondo
        self.update()

    def _adoptar(self) -> None:
        """El fondo que llegó pasa a ser la pareja activa si sigue siendo de esta escena y de este estado."""
        fondo, self._listo = self._listo, None
        if fondo is None or fondo.abajo is None:
            return
        pedido = fondo.pedido
        if pedido.escena is not self._scene or pedido.revision != self._revision:
            return
        self._poner_par(pedido.apagado, fondo.abajo, fondo.arriba, pedido.zoom, pedido.rect)

    def _pintar_mientras(self, painter: QPainter, scene: Scene, dimmed: bool) -> None:
        """Mientras llega el fondo: la pareja que haya (la del otro énfasis, más tenue si ahora toca
        apagar, con lo encendido encima); sin ninguna, un boceto de rectángulos."""
        par = None
        if self._base_below is not None:
            par = (self._base_below, self._base_above, self._base_zoom, self._base_rect, self._base_dimmed)
        elif self._spare is not None and self._spare[1] is not None:
            par = (self._spare[1], self._spare[2], self._spare[3], self._spare[4], self._spare[0])
        if par is None:
            painter.save()
            painter.translate(self._pan)
            painter.scale(self._zoom, self._zoom)
            self._painter.boceto(painter, scene)
            painter.restore()
            return
        below, above, zoom, rect, apagada = par
        painter.setOpacity(OPACIDAD_ESPERA if dimmed and not apagada else 1.0)
        self._blit(painter, below, zoom=zoom, rect=rect)
        self._blit(painter, above, zoom=zoom, rect=rect)
        painter.setOpacity(1.0)
        self._live(painter, "abajo", dimmed)
        self._live(painter, "arriba", dimmed)
        self._pintar_arrastre(painter)

    @Slot()
    def _settle(self) -> None:
        """La mano ha parado: toca dejarlo nítido."""
        self.update()

    # ── transiciones ────────────────────────────────────────────────────────
    def _animacion(self, ms: int, paso) -> QVariantAnimation:
        animacion = QVariantAnimation(self)
        animacion.setDuration(ms)
        animacion.setStartValue(0.0)
        animacion.setEndValue(1.0)
        animacion.setEasingCurve(QEasingCurve.OutCubic)
        animacion.valueChanged.connect(paso)
        return animacion

    def _al_fundir(self, t: float) -> None:
        self._fantasma_alfa = 1.0 - t
        if t >= 1.0:
            self._soltar_fantasma()
        self.update()

    @property
    def _luz(self) -> float:
        """0 al cambiar el foco y 1 pasado LUZ_MS (OutCubic), según el reloj."""
        t = (time.perf_counter() - self._luz_t0) * 1000 / LUZ_MS
        return 1.0 if t >= 1.0 else 1.0 - (1.0 - max(0.0, t)) ** 3

    @Slot()
    def _latir_luz(self) -> None:
        if self._luz >= 1.0:
            self._pulso_luz.stop()
        self.update()

    def _encender(self) -> None:
        self._luz_t0 = time.perf_counter()
        self._pulso_luz.start()

    @Slot()
    def _al_latir(self) -> None:
        self._halo_t = min(1.0, (time.perf_counter() - self._halo_t0) * 1000 / HALO_MS)
        if self._halo_t >= 1.0:
            self._halo_path = ""
            self._pulso_halo.stop()
        self.update()

    def _instantanea(self) -> QImage | None:
        """Lo que se ve ahora, en una imagen: el fantasma que se desvanece al cambiar de escena.

        Sólo con los fondos ya hechos (None si no valen): llamar aquí a `paint` los rehacía en el
        hilo de la ventana mientras el de render los pintaba, y salía negro."""
        if self._base_below is None or self._base_revision != self._revision:
            return None
        ratio = self.window().devicePixelRatio() if self.window() else 1.0
        imagen = QImage(max(1, round(self.width() * ratio)), max(1, round(self.height() * ratio)),
                        QImage.Format_RGB32)
        imagen.setDevicePixelRatio(ratio)
        imagen.fill(QColor(THEME.palette.canvas))
        pintor = QPainter(imagen)
        try:
            exacto = self._base_zoom == self._zoom
            self._blit(pintor, self._base_below, exacto)
            self._blit(pintor, self._base_above, exacto)
        finally:
            pintor.end()
        return imagen

    def _par_previo(self, dimmed: bool) -> tuple | None:
        """El par de fondos del otro énfasis si sigue valiendo para este encuadre (para el fundido)."""
        spare = self._spare
        if spare is None or spare[0] == dimmed or spare[1] is None:
            return None
        _, below, above, zoom, rect, revision = spare
        if revision != self._revision or zoom != self._zoom or rect != self._base_rect:
            return None
        return below, above

    def _rejilla(self, painter: QPainter, ancho: float, alto: float, ox: float, oy: float) -> None:
        """Puntos tenues pegados al dibujo: el vacío se lee como lienzo de trabajo (`pintar_rejilla`)."""
        pintar_rejilla(painter, ancho, alto, ox, oy)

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
        self._parar_camara()
        if self._scene is None or self.width() <= 1 or self.height() <= 1:
            # Sin tamaño todavía: lo pedirá `geometryChange` cuando lo tenga.
            return
        zoom, pan = self._fit_for(self._scene.bounds())
        self._apply_view(zoom, pan)

    def _fit_for(self, bounds: tuple[float, float, float, float],
                 escena: Scene | None = None) -> tuple[float, QPointF]:
        """El zoom y el desplazamiento que encajarían ese rectángulo, sin aplicarlos."""
        if self.width() <= 1 or self.height() <= 1:
            return self._zoom, QPointF(self._pan)
        x, y, width, height = bounds
        area = self._usable_rect()
        zoom = max(MIN_ZOOM, min(FIT_MAX_ZOOM, area.width() / width, area.height() / height))
        # Un dibujo hecho para leerse desde su principio (el flujo) que entero no se lee: se empieza
        # por la parte que él mismo señala, con la letra legible, y el resto se recorre.
        escena = escena or self._scene
        inicio = escena.__dict__.get("_inicio") if escena is not None else None
        if inicio is not None and zoom < LEGIBLE_ZOOM:
            x, y, width, height = inicio
            zoom = max(MIN_ZOOM, min(FIT_MAX_ZOOM, area.width() / width, area.height() / height))
            return zoom, QPointF(area.center().x() - (x + width / 2) * zoom,
                                 area.top() - y * zoom if height * zoom > area.height()
                                 else area.center().y() - (y + height / 2) * zoom)
        centre = area.center()
        pan = QPointF(centre.x() - (x + width / 2) * zoom, centre.y() - (y + height / 2) * zoom)
        # Un dibujo largo y estrecho (el flujo, la estructura) encajado entero queda en una tira de
        # trazos ilegibles: se encaja a lo ancho, con la letra legible, y se empieza por arriba.
        ancho = min(FIT_MAX_ZOOM, area.width() / width)
        if zoom < LEGIBLE_ZOOM <= ancho and height > width:
            zoom = ancho
            pan = QPointF(centre.x() - (x + width / 2) * zoom, area.top() - y * zoom)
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

    def acercar_a(self, path: str) -> None:
        """Entrar en un módulo: la cámara se acerca a él (el cambio de escena llega a mitad y se funde)."""
        node = self._scene.node(path) if self._scene is not None else None
        if node is None:
            return
        zoom = min(MAX_ZOOM, self._zoom * 2.4)
        centro = self._usable_rect().center()
        self._animate_to(zoom, QPointF(centro.x() - node.x * zoom, centro.y() - node.y * zoom))

    def alejar(self) -> None:
        """Salir de un módulo: la cámara se aleja desde el centro antes de cambiar de escena."""
        centro = self._usable_rect().center()
        zoom = max(MIN_ZOOM, self._zoom / 2.4)
        self._animate_to(zoom, centro - (centro - self._pan) * (zoom / self._zoom))

    def camara(self) -> tuple[float, float, float]:
        """(zoom, x, y): el punto de la escena en el centro del hueco útil, para un enlace."""
        centro = self._usable_rect().center()
        x, y = self.to_scene(centro.x(), centro.y())
        return self._zoom, x, y

    def poner_camara(self, zoom: float, x: float, y: float) -> None:
        """Lleva ese punto de la escena al centro con ese zoom, deslizando (lo contrario de `camara`)."""
        self._user_view = True
        zoom = max(MIN_ZOOM, min(MAX_ZOOM, zoom))
        centro = self._usable_rect().center()
        self._animate_to(zoom, QPointF(centro.x() - x * zoom, centro.y() - y * zoom))

    @Slot(str, float, float, result=str)
    def vecino(self, path: str, dx: float, dy: float) -> str:
        """El archivo más cercano en la dirección (dx, dy) desde `path`; sin `path`, el del centro de la vista."""
        if self._scene is None or not self._scene.nodes:
            return ""
        origen = self._scene.node(path) if path else None
        # Las carpetas de paso de la Estructura comparten caja con la que las tapa: no son destino.
        nodos = [n for n in self._scene.nodes
                 if not getattr(n, "fantasma", "") and n.shape.value != "barra"] or self._scene.nodes
        if origen is None:
            centro = self._usable_rect().center()
            cx, cy = self.to_scene(centro.x(), centro.y())
            return min(nodos, key=lambda n: (n.x - cx) ** 2 + (n.y - cy) ** 2).path
        mejor, nota_mejor = "", float("inf")
        for nodo in nodos:
            vx, vy = nodo.x - origen.x, nodo.y - origen.y
            avance = vx * dx + vy * dy
            if nodo is origen or avance <= 1.0:
                continue
            # Lo alineado gana: desviarse de lado cuesta el doble que avanzar.
            nota = avance + 2.2 * abs(vx * dy - vy * dx)
            if nota < nota_mejor:
                mejor, nota_mejor = nodo.path, nota
        return mejor

    @Slot(str)
    def asegurarVisible(self, path: str) -> None:
        """Si el archivo quedó fuera del hueco útil, lo trae al centro sin cambiar el zoom."""
        nodo = self._scene.node(path) if self._scene is not None else None
        if nodo is None:
            return
        caja = QRectF(self._pan.x() + nodo.left * self._zoom, self._pan.y() + nodo.top * self._zoom,
                      nodo.width * self._zoom, nodo.height * self._zoom)
        if not self._usable_rect().contains(caja):
            self.centre_on(path)

    @Slot(float)
    def zoom_by(self, factor: float) -> None:
        self._zoom_at(factor, self._usable_rect().center())

    @Slot(float)
    def acercar(self, factor: float) -> None:
        """Los botones y las teclas + / −: el mismo paso que `zoom_by`, pero deslizando."""
        self._user_view = True
        target = max(MIN_ZOOM, min(MAX_ZOOM, self._zoom * factor))
        focus = self._usable_rect().center()
        self._animate_to(target, focus - (focus - self._pan) * (target / self._zoom))
        self.zoomManual.emit()

    @Slot()
    def encajar(self) -> None:
        """«Encajar todo» pedido a mano (F, el botón): como `fit`, pero deslizando hasta el encuadre."""
        self._user_view = False
        if self._scene is None or self.width() <= 1 or self.height() <= 1:
            return
        zoom, pan = self._fit_for(self._scene.bounds())
        self._animate_to(zoom, pan)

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
        self._parar_camara()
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

    # ── la cámara que se mueve sola: rueda suave e inercia ──────────────────
    def _arrancar_camara(self) -> None:
        if not self._pulso_camara.isActive():
            self._camara_t = time.perf_counter()
            self._pulso_camara.start()

    def _parar_camara(self) -> None:
        self._rueda_objetivo = None
        self._inercia = None
        self._pulso_camara.stop()

    @Slot()
    def _al_mover_camara(self) -> None:
        """Un paso de la rueda suave y de la inercia, por RELOJ como los fundidos: un fotograma
        que llega tarde avanza más, no deja la cámara atrás."""
        ahora = time.perf_counter()
        ms = min(50.0, (ahora - self._camara_t) * 1000)
        self._camara_t = ahora
        zoom, pan = self._zoom, QPointF(self._pan)
        objetivo = self._rueda_objetivo
        if objetivo is not None:
            nuevo = zoom * (objetivo / zoom) ** (1.0 - math.exp(-ms / RUEDA_TAU_MS))
            if abs(math.log(objetivo / nuevo)) < 0.002:
                nuevo, self._rueda_objetivo = objetivo, None
            # El punto bajo el cursor se queda quieto, como con el salto de antes.
            foco = self._rueda_foco
            pan = foco - (foco - pan) * (nuevo / zoom)
            zoom = nuevo
        if self._inercia is not None:
            vx, vy = self._inercia
            pan += QPointF(vx * ms, vy * ms)
            frena = math.exp(-ms / INERCIA_TAU_MS)
            vx, vy = vx * frena, vy * frena
            self._inercia = (vx, vy) if math.hypot(vx, vy) > INERCIA_FIN else None
        if self._rueda_objetivo is None and self._inercia is None:
            self._pulso_camara.stop()
        self._apply_view(zoom, pan)

    def _soltar_con_inercia(self) -> None:
        """Al soltar un arrastre rápido el dibujo sigue y frena solo, como un mapa. La velocidad, de
        los últimos `INERCIA_VENTANA_MS`; si la mano ya se había parado, se queda donde está."""
        if self._quieto or len(self._rastro) < 2:
            return
        t1, p1 = self._rastro[-1]
        if (time.perf_counter() - t1) * 1000 > INERCIA_QUIETO_MS:
            return
        t0, p0 = next((t, p) for t, p in self._rastro if (t1 - t) * 1000 <= INERCIA_VENTANA_MS)
        ms = (t1 - t0) * 1000
        if ms < 8.0:
            return
        vx, vy = (p1.x() - p0.x()) / ms, (p1.y() - p0.y()) / ms
        rapidez = math.hypot(vx, vy)
        if rapidez < INERCIA_ARRANQUE:
            return
        tope = min(1.0, INERCIA_TOPE / rapidez)
        self._inercia = (vx * tope, vy * tope)
        self._arrancar_camara()

    def mirar_a(self, x: float, y: float, suave: bool = False) -> None:
        """Centra el hueco útil en el punto (x, y) de la escena sin cambiar el zoom (el minimapa)."""
        self._cortar_vuelo()
        self._user_view = True
        centro = self._usable_rect().center()
        pan = QPointF(centro.x() - x * self._zoom, centro.y() - y * self._zoom)
        if suave and not self._quieto:
            self._animate_to(self._zoom, pan)
        else:
            if self._animation is not None:
                self._animation.stop()
            self._parar_camara()
            self._apply_view(self._zoom, pan)

    # ── buscar y volar ──────────────────────────────────────────────────────
    def _nodo(self, path: str):
        """El nodo de esa ruta; el centro (hub) también cuenta aunque no esté en la lista de nodos."""
        if self._scene is None or not path:
            return None
        hub = self._scene.hub
        return self._scene.node(path) or (hub if hub is not None and hub.path == path else None)

    @staticmethod
    def _caja(nodo) -> QRectF:
        """Lo que ocupa un nodo en la escena: la tarjeta entera o el cuadrado que envuelve su círculo."""
        if nodo.shape in RECTANGULARES:
            return QRectF(nodo.left, nodo.top, nodo.width, nodo.height)
        return QRectF(nodo.x - nodo.radius, nodo.y - nodo.radius, 2 * nodo.radius, 2 * nodo.radius)

    @Slot(str, result="QVariant")
    def buscar(self, texto: str) -> dict:
        """Los nodos de la escena que casan con `texto`, sin tildes ni mayúsculas y mejor nota primero.
        Devuelve {filas, total}: como mucho `BUSCAR_TOPE` filas {path, label, ruta, color, marcas}
        (marcas = posiciones del nombre que casan, para resaltarlas) y cuántas casaban en total."""
        consulta = plano(" ".join(texto.split()))
        if self._scene is None or not consulta:
            return {"filas": [], "total": 0}
        nodos = list(self._scene.nodes)
        if self._scene.hub is not None:
            nodos.append(self._scene.hub)
        notas, vistos = [], set()
        for nodo in nodos:
            if not nodo.path or nodo.path in vistos:
                continue
            vistos.add(nodo.path)
            nota = nota_busqueda(consulta, nodo)
            if nota is not None:
                notas.append((nota, len(nodo.label), nodo.path, nodo))
        # Una carpeta de paso («core/» dentro de «core/analysis/») sobra si ya sale la que la tapa.
        casan = {fila[2] for fila in notas}
        notas = [fila for fila in notas if getattr(fila[3], "fantasma", "") not in casan]
        notas.sort(key=lambda fila: fila[:3])
        filas = []
        for *_, nodo in notas[:BUSCAR_TOPE]:
            inicio = plano(nodo.label).find(consulta)
            filas.append({"path": nodo.path, "label": nodo.label or nodo.path,
                          "ruta": nodo.pie or nodo.path, "color": nodo.color,
                          "marcas": list(range(inicio, inicio + len(consulta))) if inicio >= 0 else []})
        return {"filas": filas, "total": len(notas)}

    @Slot(str)
    def volarA(self, path: str) -> None:
        """Lleva la cámara hasta un nodo: si queda lejos se aleja, cruza y vuelve a acercarse hasta que
        su tarjeta se lee bien; al llegar lo elige y lo hace latir. Arrastrar o la rueda cortan el vuelo."""
        nodo = self._nodo(path)
        if nodo is None or self.width() <= 1 or self.height() <= 1:
            return
        caja = self._caja(nodo)
        ancho, alto = max(caja.width(), 120.0) * VUELO_AIRE, max(caja.height(), 60.0) * VUELO_AIRE
        zoom, _ = self._fit_for((caja.center().x() - ancho / 2, caja.center().y() - alto / 2, ancho, alto))
        if zoom <= self._zoom <= VUELO_ZOOM_LEER:
            zoom = self._zoom
        self._volar(caja.center().x(), caja.center().y(), zoom, lambda: self._al_llegar(path))

    def _volar(self, x: float, y: float, zoom: float, al_llegar=None) -> None:
        """Vuela hasta dejar el punto (x, y) de la escena en el centro del hueco útil con ese zoom."""
        self._cortar_vuelo()
        self._parar_camara()
        if self._animation is not None:
            self._animation.stop()
        self._pulso_halo.stop()
        self._halo_path = ""
        self._user_view = True
        area = self._usable_rect()
        origen = self.to_scene(area.center().x(), area.center().y())
        punto, largo = camino_de_vuelo(origen, area.width() / self._zoom, (x, y), area.width() / zoom)
        if largo < 0.02 and math.dist(origen, (x, y)) * zoom < 2.0:
            if al_llegar is not None:
                al_llegar()                           # ya estaba ahí: sólo el latido
            return

        def paso(t: float) -> None:
            cx, cy, visible = punto(t)
            actual = max(MIN_ZOOM, min(MAX_ZOOM, self._usable_rect().width() / visible))
            centro = self._usable_rect().center()
            self._apply_view(actual, QPointF(centro.x() - cx * actual, centro.y() - cy * actual))

        vuelo = QVariantAnimation(self)
        vuelo.setDuration(int(max(VUELO_MIN_MS, min(VUELO_MAX_MS, 520 + 110 * largo))))
        vuelo.setStartValue(0.0)
        vuelo.setEndValue(1.0)
        vuelo.setEasingCurve(QEasingCurve.InOutCubic)
        vuelo.valueChanged.connect(paso)
        if al_llegar is not None:
            # `finished` sólo llega si el vuelo acaba solo: cortado por la mano no elige nada.
            vuelo.finished.connect(al_llegar)
        vuelo.start()
        self._animation = self._vuelo = vuelo

    def _al_llegar(self, path: str) -> None:
        if self._nodo(path) is None:
            return
        self.select(path)
        self._halo_path = path
        self._pulso_halo.stop()
        self._halo_t0 = time.perf_counter()
        self._pulso_halo.start()

    def _cortar_vuelo(self) -> None:
        """La mano manda: si hay un vuelo en marcha se queda donde esté."""
        if self._vuelo is not None:
            self._vuelo.stop()
            self._vuelo = None

    @Slot()
    def guardarVista(self) -> None:
        """Al abrir el buscador: la cámara y lo elegido, para que Esc vuelva justo aquí."""
        self._vista_guardada = (*self.camara(), self._selected, self._user_view)

    @Slot()
    def volverAVista(self) -> None:
        """Esc en el buscador: vuelve volando a donde se estaba y a lo que estaba elegido."""
        guardada, self._vista_guardada = self._vista_guardada, None
        if guardada is None or self._scene is None:
            return
        zoom, x, y, elegido, del_usuario = guardada
        self.select(elegido)
        self._volar(x, y, zoom)
        self._user_view = del_usuario

    # ── la carpeta bajo el ratón (Rama completa) ────────────────────────────
    def _hover_zona(self, x: float, y: float, path: str, fuera: bool = False) -> None:
        """Enciende la carpeta bajo el ratón si no hay archivo debajo; sólo en la rama."""
        escena = self._scene
        nombre = None
        if not fuera and not path and escena is not None and escena.mode == "rama" and escena.zones:
            zona = escena.zone_at(*self.to_scene(x, y))
            nombre = zona[0] if zona is not None else None
        if nombre != self.__dict__.get("_zona_hover"):
            self.__dict__["_zona_hover"] = nombre
            self.update()

    def _pintar_zona(self, painter: QPainter) -> None:
        """Contorno y ficha (archivos · líneas) de la carpeta señalada, encima del dibujo, en pantalla."""
        nombre = self.__dict__.get("_zona_hover")
        escena = self._scene
        if nombre is None or escena is None or self._carry:
            return
        resumen = escena.__dict__.get("_resumen_zonas")
        if resumen is None:
            resumen = escena.__dict__["_resumen_zonas"] = {}
            for nodo in escena.nodes:
                n, lineas = resumen.get(nodo.group, (0, 0))
                try:
                    lineas += int(str(nodo.detail).split()[0])
                except (ValueError, IndexError):
                    pass
                resumen[nodo.group] = (n + 1, lineas)
        marco = next((f for f in escena.frames if f.label == nombre), None)
        if marco is None:
            return
        z = self._zoom
        rect = QRectF(self._pan.x() + marco.x * z, self._pan.y() + marco.y * z, marco.width * z, marco.height * z)
        n, lineas = resumen.get(nombre, (0, 0))
        texto = f"{nombre or '(raíz)'}  ·  {n} archivos  ·  {lineas:,} líneas".replace(",", ".")
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setBrush(QColor(255, 255, 255, 14))
        painter.setPen(QPen(QColor(255, 255, 255, 110), 1.2))
        painter.drawRoundedRect(rect, 4, 4)
        fuente = painter.font()
        fuente.setPixelSize(11)
        fuente.setBold(True)
        painter.setFont(fuente)
        ancho = min(painter.fontMetrics().horizontalAdvance(texto) + 20, max(120.0, self.width() - 16))
        ficha = QRectF(max(8.0, min(rect.left(), self.width() - ancho - 8)), max(8.0, rect.top() - 28), ancho, 22)
        painter.setPen(QPen(QColor(255, 255, 255, 90), 1.0))
        painter.setBrush(QColor(0, 0, 0, 235))
        painter.drawRoundedRect(ficha, 6, 6)
        painter.setPen(QColor(255, 255, 255))
        painter.drawText(ficha.adjusted(10, 0, -10, 0), Qt.AlignLeft | Qt.AlignVCenter,
                         painter.fontMetrics().elidedText(texto, Qt.ElideMiddle, int(ancho - 20)))
        painter.restore()

    def _pintar_brillo(self, painter: QPainter, scene: Scene) -> None:
        """Luz del color de cada archivo detrás de lo encendido, como una lámpara bajo la tarjeta. Va
        entre el fondo de abajo y las tarjetas: sólo asoma alrededor. Capas de relleno concéntricas
        (un degradado de verdad no se ajusta a una tarjeta alargada); unas decenas en pantalla."""
        luz = scene.luz()
        foco = self._nodo(self._focus())
        if luz is None or foco is None:
            return
        nodos = [(foco, BRILLO_FOCO)]
        if len(luz[2]) <= BRILLO_VECINOS:
            nodos += [(scene.nodes[i], BRILLO_VECINO) for i in luz[2]
                      if scene.nodes[i] is not foco and not scene.nodes[i].fantasma]
        ancho, alto = self.width(), self.height()
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setPen(Qt.NoPen)
        for nodo, (alcance, fuerza) in nodos:
            caja = self._caja(nodo)
            rect = QRectF(self._pan.x() + caja.left() * self._zoom, self._pan.y() + caja.top() * self._zoom,
                          caja.width() * self._zoom, caja.height() * self._zoom)
            if (rect.right() + alcance < 0 or rect.left() - alcance > ancho
                    or rect.bottom() + alcance < 0 or rect.top() - alcance > alto):
                continue
            redondo = nodo.shape not in RECTANGULARES
            esquina = min(nodo.radius * self._zoom, rect.width() / 2, rect.height() / 2)
            color = QColor(nodo.color)
            color.setAlphaF(fuerza / len(BRILLO_CAPAS))
            painter.setBrush(color)
            for paso in BRILLO_CAPAS:
                d = alcance * paso
                borde = rect.adjusted(-d, -d, d, d)
                if redondo:
                    painter.drawEllipse(borde)
                else:
                    painter.drawRoundedRect(borde, esquina + d, esquina + d)
        painter.restore()

    def _pintar_halo(self, painter: QPainter) -> None:
        """Aros que crecen y se apagan alrededor de lo encontrado, encima de todo (sólo en pantalla)."""
        nodo = self._nodo(self._halo_path) if self._halo_path else None
        if nodo is None:
            return
        caja = self._caja(nodo)
        rect = QRectF(self._pan.x() + caja.left() * self._zoom, self._pan.y() + caja.top() * self._zoom,
                      caja.width() * self._zoom, caja.height() * self._zoom)
        redondo = nodo.shape not in RECTANGULARES
        esquina = nodo.radius * self._zoom
        color = QColor(THEME.palette.accent)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setBrush(Qt.NoBrush)
        fase = (self._halo_t * HALO_PULSOS) % 1.0
        crece = 4.0 + 20.0 * (1.0 - (1.0 - fase) ** 3)
        for aro, alfa, grosor in ((crece, 0.85 * (1.0 - fase), 2.0),
                                  (3.0, min(1.0, (1.0 - self._halo_t) / 0.3), 1.6)):
            color.setAlphaF(max(0.0, min(1.0, alfa)))
            painter.setPen(QPen(color, grosor))
            borde = rect.adjusted(-aro, -aro, aro, aro)
            if redondo:
                painter.drawEllipse(borde)
            else:
                painter.drawRoundedRect(borde, esquina + aro, esquina + aro)
        painter.restore()

    # ── énfasis ─────────────────────────────────────────────────────────────
    def _refresh_spotlight(self) -> None:
        if self._scene is None:
            return
        foco = self._hovered or self._anchor or self._selected or ""
        antes = self.__dict__.get("_foco_pintado", "")
        if foco != antes:
            self.__dict__["_foco_pintado"] = foco
            self.__dict__["_fundir_fondo"] = bool(foco) != bool(antes)
            self._encender()
        self._scene.spotlight(foco or None)
        self._scene.anclar(self._anchor)
        self.update()
        if foco != antes:
            self.focoCambiado.emit()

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

    # ── levantar un archivo y soltarlo en otra carpeta ──────────────────────
    @Slot()
    def _levantar(self) -> None:
        """La pulsación larga cumplió su tiempo sin moverse: el archivo va pegado al ratón."""
        if not self._hold_path or self._scene is None or not self._scene.zones:
            return
        self._carry = self._hold_path
        self._carry_pos = QPointF(self._drag_from)
        self._drop = None
        self._dragging = False
        self.setCursor(Qt.ClosedHandCursor)
        self.carryChanged.emit()
        self.update()

    def _soltar_sin_mover(self) -> None:
        self._hold_timer.stop()
        self._hold_path = ""
        if self._carry:
            self._carry = ""
            self._drop = None
            self.setCursor(Qt.ArrowCursor)
            self.carryChanged.emit()
            self.update()

    def _destino(self, pos: QPointF) -> tuple | None:
        """La carpeta bajo el ratón si es otra que la del archivo levantado."""
        if self._scene is None:
            return None
        zona = self._scene.zone_at(*self.to_scene(pos.x(), pos.y()))
        nodo = self._scene.node(self._carry)
        origen = nodo.group if nodo is not None else None
        return zona if zona is not None and zona[0] != origen else None

    def _pintar_arrastre(self, painter: QPainter) -> None:
        """La carpeta destino resaltada y una ficha fantasma que sigue al ratón."""
        if not self._carry or self._scene is None:
            return
        nodo = self._scene.node(self._carry)
        if nodo is None:
            return
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        blanco, tenue = QColor(THEME.palette.ink), QColor(THEME.palette.ink_faint)
        fuente = painter.font()
        fuente.setFamily(THEME.typography.ui)
        if self._drop is not None:
            carpeta, x0, y0, x1, y1 = self._drop
            caja = QRectF(self._pan.x() + x0 * self._zoom, self._pan.y() + y0 * self._zoom,
                          (x1 - x0) * self._zoom, (y1 - y0) * self._zoom)
            relleno = QColor(blanco)
            relleno.setAlphaF(0.07)
            painter.setBrush(relleno)
            painter.setPen(QPen(blanco, 1.5, Qt.DashLine))
            painter.drawRoundedRect(caja, 6, 6)
        texto = nodo.label
        destino = ("→ " + ((self._drop[0] or "la raíz") + "/")) if self._drop is not None \
            else "suéltalo sobre otra carpeta"
        fuente.setPixelSize(12)
        fuente.setBold(True)
        painter.setFont(fuente)
        ancho = max(170.0, painter.fontMetrics().horizontalAdvance(texto) + 28.0)
        ficha = QRectF(self._carry_pos.x() + 14, self._carry_pos.y() + 10, ancho, 44)
        fondo = QColor(THEME.palette.overlay)
        fondo.setAlphaF(0.95)
        painter.setBrush(fondo)
        painter.setPen(QPen(blanco if self._drop is not None else tenue, 1.2))
        painter.drawRoundedRect(ficha, 6, 6)
        painter.setPen(QColor(nodo.color))
        painter.setBrush(QColor(nodo.color))
        painter.drawRoundedRect(QRectF(ficha.left() + 5, ficha.top() + 7, 3, ficha.height() - 14), 1.5, 1.5)
        painter.setPen(blanco)
        painter.drawText(QRectF(ficha.left() + 14, ficha.top() + 5, ancho - 20, 18),
                         Qt.AlignLeft | Qt.AlignVCenter, texto)
        fuente.setPixelSize(11)
        fuente.setBold(False)
        painter.setFont(fuente)
        painter.setPen(blanco if self._drop is not None else tenue)
        painter.drawText(QRectF(ficha.left() + 14, ficha.top() + 22, ancho - 20, 16),
                         Qt.AlignLeft | Qt.AlignVCenter,
                         painter.fontMetrics().elidedText(destino, Qt.ElideMiddle, int(ancho - 20)))
        painter.restore()

    def _get_carrying(self) -> str:
        return self._carry

    carrying = Property(str, _get_carrying, notify=carryChanged)

    # ── ratón ───────────────────────────────────────────────────────────────
    def hoverMoveEvent(self, event) -> None:
        path = self._node_at(event.position().x(), event.position().y())
        self._hover_zona(event.position().x(), event.position().y(), path)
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
        self._hover_zona(0.0, 0.0, "", fuera=True)
        if not self._hovered:
            return
        self._hovered = ""
        self._refresh_spotlight()
        self.nodeHovered.emit("")

    def mousePressEvent(self, event) -> None:
        position = event.position()
        # Pulsar el lienzo lo enfoca (Ctrl+F busca en él) y corta un vuelo del buscador en marcha.
        self._cortar_vuelo()
        self._parar_camara()
        self._rastro.clear()
        if not self.hasActiveFocus():
            self.forceActiveFocus(Qt.MouseFocusReason)
        if event.button() == Qt.RightButton:
            self._soltar_sin_mover()
            path = self._node_at(position.x(), position.y())
            zona = None if path or self._scene is None else \
                self._scene.zone_at(*self.to_scene(position.x(), position.y()))
            if zona is not None:
                self.zoneMenuRequested.emit(zona[0], position.x(), position.y())
            else:
                self.nodeMenuRequested.emit(path, position.x(), position.y())
            event.accept()
            return
        self._dragging = True
        self._moved = 0.0
        self._drag_from = QPointF(position)
        self._pan_from = QPointF(self._pan)
        # Sobre un archivo, en una vista con carpetas: si no se mueve, al rato se levanta.
        self._hold_path = self._node_at(position.x(), position.y())
        if self._hold_path and self._scene is not None and self._scene.zones:
            self._hold_timer.start()
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._carry:
            self._carry_pos = QPointF(event.position())
            self._drop = self._destino(self._carry_pos)
            self.update()
            return
        if not self._dragging:
            return
        delta = event.position() - self._drag_from
        self._moved = max(self._moved, abs(delta.x()) + abs(delta.y()))
        if self._moved > 4.0:
            self._user_view = True
            self._hold_timer.stop()
        self._rastro.append((time.perf_counter(), QPointF(event.position())))
        self._apply_view(self._zoom, self._pan_from + delta)

    def mouseReleaseEvent(self, event) -> None:
        if self._carry:
            path, destino = self._carry, self._drop
            self._dragging = False
            self._soltar_sin_mover()
            if destino is not None:
                self.nodeDropped.emit(path, destino[0])
            return
        self._hold_timer.stop()
        was_dragging = self._dragging
        self._dragging = False
        if self._moved > 4.0:
            if was_dragging:
                self._soltar_con_inercia()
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

    @Slot()
    def _emit_pending_click(self) -> None:
        if self._pending_click:
            self.nodeClicked.emit(self._pending_click)
            self._pending_click = ""

    def wheelEvent(self, event) -> None:
        self._cortar_vuelo()
        event.accept()
        # Una muesca son 120: el panel táctil manda trozos, y cada uno contaba como un paso entero.
        muescas = event.angleDelta().y() / 120.0
        if not muescas:
            return                  # rueda de lado: no es zoom (antes alejaba)
        self._inercia = None
        if self._animation is not None:
            self._animation.stop()
        base = self._rueda_objetivo or self._zoom
        objetivo = max(MIN_ZOOM, min(MAX_ZOOM, base * WHEEL_STEP ** muescas))
        if self._quieto:
            self._zoom_at(objetivo / self._zoom, QPointF(event.position()))
        else:
            self._user_view = True
            self._rueda_objetivo, self._rueda_foco = objetivo, QPointF(event.position())
            self._arrancar_camara()
        self.zoomManual.emit()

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


# ── el buscador, sin Qt (lo prueban `pruebas/test_buscar_diagrama.py`) ─────
def nota_busqueda(consulta: str, nodo) -> int | None:
    """Cuánto se parece un nodo a `consulta` (ya en `plano`): 0 nombre exacto, 1 empieza así,
    2 una palabra del nombre empieza así, 3 trozo del nombre, 4 de la ruta, 5 del detalle o del pie,
    6 cada palabra suelta en algún sitio; `None` si no casa."""
    nombre = plano(nodo.label or "")
    ruta = plano(nodo.path or "")
    base = ruta.rsplit("/", 1)[-1]
    if consulta in (nombre, base):
        return 0
    if nombre.startswith(consulta) or base.startswith(consulta):
        return 1
    inicio = nombre.find(consulta)
    if inicio > 0:
        return 2 if not nombre[inicio - 1].isalnum() else 3
    if consulta in ruta:
        return 4
    resto = plano(f"{nodo.detail} {nodo.pie}")
    if consulta in resto:
        return 5
    palabras = consulta.split()
    todo = f"{nombre} {ruta} {resto}"
    if len(palabras) > 1 and all(p in todo for p in palabras):
        return 6
    return None


def camino_de_vuelo(origen: tuple[float, float], ancho0: float, destino: tuple[float, float],
                    ancho1: float, rho: float = VUELO_RHO):
    """El vuelo de van Wijk y Nuij («Smooth and efficient zooming and panning», 2003): para cada t de
    0 a 1, el centro y el ancho de escena que se ve. Lejos sube lo justo para ver ambos extremos y
    vuelve a bajar; cerca es casi un deslizamiento. Devuelve (función, largo del vuelo)."""
    (x0, y0), (x1, y1) = origen, destino
    dx, dy = x1 - x0, y1 - y0
    d2 = dx * dx + dy * dy
    rho2 = rho * rho
    if d2 < 1e-6:
        largo = math.log(ancho1 / ancho0) / rho
        return (lambda t: (x0 + t * dx, y0 + t * dy, ancho0 * math.exp(rho * t * largo))), abs(largo)
    d1 = math.sqrt(d2)
    b0 = (ancho1 * ancho1 - ancho0 * ancho0 + rho2 * rho2 * d2) / (2 * ancho0 * rho2 * d1)
    b1 = (ancho1 * ancho1 - ancho0 * ancho0 - rho2 * rho2 * d2) / (2 * ancho1 * rho2 * d1)
    # log(√(b²+1) − b) = −asinh(b): la forma estable con distancias enormes.
    r0, r1 = -math.asinh(b0), -math.asinh(b1)
    largo = (r1 - r0) / rho
    cosh0, sinh0 = math.cosh(r0), math.sinh(r0)

    def punto(t: float) -> tuple[float, float, float]:
        s = rho * t * largo + r0
        u = ancho0 / (rho2 * d1) * (cosh0 * math.tanh(s) - sinh0)
        return x0 + u * dx, y0 + u * dy, ancho0 * cosh0 / math.cosh(s)

    return punto, largo
