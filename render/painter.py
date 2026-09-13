"""
painter.py — pintar una escena.  El mismo código para la pantalla y para el PNG.

Aquí estaba el riesgo de mudar la ventana a Qt Quick.  La vista anterior vivía
sobre `QGraphicsView`, que trae de regalo el «copiar como imagen» y el «guardar
PNG» en dos líneas, y eso no es un detalle: un mapa que no se puede pegar en un
tíquet acaba siendo una captura de pantalla recortada a mano.

La solución no fue quedarse: fue quitarle esa responsabilidad al widget.  Pintar
es una función que recibe un `QPainter`, y a un `QPainter` le da igual estar
enganchado a un elemento de Qt Quick, a un `QImage` de dos mil píxeles o a una
impresora.  Una sola rutina, tres destinos, y ninguna posibilidad de que la
imagen exportada se vea distinta de lo que hay en pantalla — que es justo lo que
pasa cuando hay dos rutinas.

**El repintado.**  Mover el ratón por encima del grafo cambia el énfasis, no la
geometría.  Por eso las fuentes, los colores y las plumas se cachean: en un
proyecto con novecientas aristas, construir un `QColor` por arista y por
fotograma es medio milisegundo tirado sesenta veces por segundo.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QPainter, QPainterPath,
                           QPen, QPixmap)

from .scene import Emphasis, Frame, Label, Link, Node, Scene
from .theme import THEME

MUTED_ALPHA = 0.13
#: Lo que se ve una ramita de carpeta: menos todavía que una arista apagada.
BRANCH_ALPHA = 0.15
NORMAL_ALPHA = 0.34
LIVE_ALPHA = 0.95

#: Dónde viven los iconos de lenguaje, relativo a este archivo — no al
#: directorio de trabajo, para que se encuentren igual en desarrollo que
#: empaquetados (commands/build.bat los copia ahí con --add-data).
#: Los de marca real —Python, C++, Java, JS, Go, PHP, Rust, C#— vienen de un
#: logo oficial recortado; Swift, Dart y Ruby siguen dibujados a mano porque
#: no había una referencia de esos en la lámina.
_LANG_ICON_DIR = Path(__file__).resolve().parent.parent / "resources" / "icons"

#: El nombre que da `core/langs/definitions.py` para cada archivo de icono.
#: Un lenguaje sin entrada aquí —o sin el archivo correspondiente— se queda
#: con el punto de color de siempre: un icono a medias es peor que ninguno.
LANG_ICONS: dict[str, str] = {
    "Python": "python", "C/C++": "cpp", "C#": "csharp",
    "JavaScript/TypeScript": "js_ts", "Java/Kotlin": "java", "Go": "go",
    "Rust": "rust", "Swift": "swift", "Dart": "dart", "PHP": "php",
    "Ruby": "ruby",
}

#: El nombre de cada archivo, en pantalla, nunca por debajo de esto — sea
#: cual sea el zoom. Sin este suelo, alejar lo bastante deja el nombre como
#: un borrón de tres píxeles: presente, pero inútil de leer.
MIN_LABEL_PX = 11.0

#: ...y nunca por ENCIMA de esto tampoco. Compensar el zoom sin techo
#: convertía un título de cluster en una letra de metro y medio al alejar
#: del todo (MIN_ZOOM llega a 0.06: 11 / 0.06 ≈ 183 píxeles) — se salía de
#: su sitio y tapaba medio grafo. Con techo, a partir de cierto punto el
#: título simplemente se vuelve pequeño de verdad al alejar, que es lo que
#: se espera de un mapa, no que un texto crezca sin límite.
MAX_LABEL_PX = 26.0

#: Debajo de esto la punta de flecha son tres píxeles: un `drawPath` por
#: arista tirado en una mancha que no apunta a nada.
ARROW_MIN_ZOOM = 0.35

#: Lo que el foco ilumina: la capa que se repinta en cada fotograma.
_LIVE = frozenset({Emphasis.FOCUS, Emphasis.UPSTREAM, Emphasis.DOWNSTREAM})


def _outside(x0: float, y0: float, x1: float, y1: float,
             clip: tuple[float, float, float, float] | None) -> bool:
    """Si esa caja no toca la ventana.  Con flotantes sueltos y no con
    `QRectF`: se pregunta miles de veces por fotograma."""
    if clip is None:
        return False
    return x1 < clip[0] or x0 > clip[2] or y1 < clip[1] or y0 > clip[3]


@dataclass(frozen=True)
class EmphasisStyle:
    """Cómo se ve un elemento según el papel que juega en la mirada actual."""

    color: str
    alpha: float
    width_scale: float
    ink: str


_STYLES: dict[Emphasis, EmphasisStyle] = {
    Emphasis.NORMAL: EmphasisStyle(THEME.palette.muted, NORMAL_ALPHA, 1.0,
                                   THEME.palette.ink_dim),
    Emphasis.FOCUS: EmphasisStyle(THEME.palette.accent, 1.0, 2.0,
                                  THEME.palette.ink),
    Emphasis.UPSTREAM: EmphasisStyle(THEME.palette.positive, LIVE_ALPHA, 1.7,
                                     THEME.palette.ink),
    Emphasis.DOWNSTREAM: EmphasisStyle(THEME.palette.info, LIVE_ALPHA, 1.7,
                                       THEME.palette.ink),
    Emphasis.MUTED: EmphasisStyle(THEME.palette.muted, MUTED_ALPHA, 1.0,
                                  THEME.palette.ink_faint),
    Emphasis.BACKWARD: EmphasisStyle(THEME.palette.danger, 0.75, 1.4,
                                     THEME.palette.danger),
}


class ScenePainter:
    """Dibuja escenas.  Se crea una vez y se reutiliza en cada fotograma."""

    def __init__(self):
        self._colors: dict[tuple[str, int], QColor] = {}
        self._fonts: dict[tuple[int, bool], QFont] = {}
        self._metrics: dict[tuple[int, bool], QFontMetricsF] = {}
        self._icons: dict[str, QPixmap | None] = {}
        self._pens: dict[tuple, QPen] = {}
        self._elided: dict[tuple, str] = {}

    # ── cachés ──────────────────────────────────────────────────────────────
    def color(self, value: str, alpha: float = 1.0) -> QColor:
        key = (value, round(alpha * 255))
        cached = self._colors.get(key)
        if cached is None:
            cached = QColor(value)
            cached.setAlpha(key[1])
            self._colors[key] = cached
        return cached

    def lang_icon(self, lang: str) -> QPixmap | None:
        """El icono del lenguaje, o None si no hay uno para pintar.

        `None` se guarda en la caché igual que un `QPixmap`: sin eso, un
        lenguaje sin icono —o sin el archivo en disco— probaría a cargarlo
        de nuevo en cada nodo y cada fotograma.
        """
        if lang not in self._icons:
            name = LANG_ICONS.get(lang)
            pixmap = None
            if name:
                path = _LANG_ICON_DIR / f"{name}.png"
                loaded = QPixmap(str(path))
                if not loaded.isNull():
                    pixmap = loaded
            self._icons[lang] = pixmap
        return self._icons[lang]

    def pen(self, colour: str, alpha: float, width: float,
            cosmetic: bool = True, cap=Qt.RoundCap) -> QPen:
        """Una pluma reutilizada.

        Construir un `QPen` y ajustarle el grosor, el remate y si es cosmética
        son cuatro saltos de Python a C++ POR ARISTA y por fotograma; con mil
        cuatrocientas aristas eso pesaba más que dibujarlas.  La pluma no
        depende del fotograma, sólo de (color, opacidad, grosor), así que se
        guarda.  Nadie la modifica después de pedirla: si alguna vez hiciera
        falta una variante, se pide con otra clave, no se toca la guardada.
        """
        key = (colour, round(alpha * 255), width, cosmetic, cap)
        cached = self._pens.get(key)
        if cached is None:
            cached = QPen(self.color(colour, alpha), width)
            cached.setCosmetic(cosmetic)
            cached.setCapStyle(cap)
            self._pens[key] = cached
        return cached

    def elided(self, text: str, size: int, bold: bool, width: float,
               mode=Qt.ElideMiddle) -> str:
        """El texto ya recortado a lo ancho que hay.

        Medir un texto es recorrerlo glifo a glifo, y el resultado sólo depende
        del texto, la letra y el ancho —ninguno de los tres cambia entre
        fotogramas—.  Sin caché eran cuatrocientas mediciones por fotograma
        para escribir exactamente lo mismo que en el anterior.
        """
        # El ancho va EXACTO y no redondeado: dos tarjetas de 171,6 y 172,4
        # comparten un «172» y comparten el resultado, y donde el nombre cabe
        # justo, una de las dos acaba con puntos suspensivos que no le tocan.
        key = (text, size, bold, width, mode)
        cached = self._elided.get(key)
        if cached is None:
            if len(self._elided) > 4000:
                # Cambiar de proyecto renueva todos los nombres; sin este
                # tope, la tabla se queda con los del proyecto anterior para
                # siempre.
                self._elided.clear()
            cached = self._elided[key] = self.metrics(size, bold).elidedText(
                text, mode, width)
        return cached

    def font(self, size: int, bold: bool = False) -> QFont:
        key = (size, bold)
        cached = self._fonts.get(key)
        if cached is None:
            cached = QFont(THEME.typography.ui)
            cached.setPixelSize(size)
            cached.setBold(bold)
            self._fonts[key] = cached
        return cached

    def metrics(self, size: int, bold: bool = False) -> QFontMetricsF:
        key = (size, bold)
        cached = self._metrics.get(key)
        if cached is None:
            cached = QFontMetricsF(self.font(size, bold))
            self._metrics[key] = cached
        return cached

    # ── entrada ─────────────────────────────────────────────────────────────
    def paint(self, painter: QPainter, scene: Scene, zoom: float = 1.0, *,
              clip: tuple[float, float, float, float] | None = None,
              force: Emphasis | None = None,
              only_live: bool = False,
              part: str | None = None) -> None:
        """El orden importa: lo de atrás primero, y las etiquetas al final.

        `zoom` es la ampliación del lienzo (1.0 al exportar): sostiene el
        suelo legible de las etiquetas y decide si hay puntas de flecha.

        Los otros cuatro son para pintar por capas (ver `ui/graphitem.py`);
        sin ellos pinta la escena entera, como siempre.

        `clip`       ventana en coordenadas de escena; fuera no se dibuja.
        `force`      pinta todo con ese énfasis: el fondo apagado, que así
                     no depende de QUÉ nodo tiene el foco y se puede cachear.
        `only_live`  sólo lo encendido: la capa de encima.
        `part`       `"abajo"` (marcos, aristas) o `"arriba"` (tarjetas,
                     títulos, nudo), para meter lo encendido en medio.
        """
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.TextAntialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)

        # El recorte, TAMBIÉN en el `QPainter` y no sólo en el bucle de
        # Python de más abajo.  Son dos filtros distintos y hacen falta los
        # dos: el de Python descarta lo que ni se acerca —una tarjeta que cae
        # fuera ni se intenta—, pero una arista que CRUZA la ventana de lado a
        # lado sí hay que dibujarla, y sin decirle a Qt dónde está el borde,
        # Qt rasteriza la curva entera y tira lo que sobra al final.  Con el
        # borde puesto la descarta antes de tocar un píxel.
        #
        # Medido sobre TradingTuff (322 archivos, 1331 dependencias), sólo las
        # aristas de la vista «rama»: 65 → 14 ms al encaje, 196 → 23 ms
        # ampliado seis veces.  Y el resultado es el MISMO píxel a píxel: el
        # rectángulo del recorte es justo el de la imagen que se está
        # pintando, así que lo que se deja de dibujar es lo que de todas
        # formas caía fuera.
        if clip is not None:
            painter.save()
            painter.setClipRect(QRectF(clip[0], clip[1],
                                       clip[2] - clip[0], clip[3] - clip[1]))

        arrows = zoom >= ARROW_MIN_ZOOM
        below = part is None or part == "abajo"
        above = part is None or part == "arriba"

        if not only_live and below:
            for frame in scene.frames:
                if _outside(frame.x, frame.y, frame.x + frame.width,
                            frame.y + frame.height, clip):
                    continue
                self._frame(painter, frame)

        # Apagadas primero; lo encendido se aparta en la misma pasada para no
        # recorrer las mil aristas dos veces.
        if below:
            lit: list[tuple[Link, Emphasis]] = []
            dull: list[tuple[Link, Emphasis]] = []
            for link in scene.links:
                emphasis = link.emphasis if force is None else force
                live = emphasis in _LIVE
                if only_live and not live:
                    continue
                points = link.points
                if _outside(min(points[0], points[2], points[4], points[6]),
                            min(points[1], points[3], points[5], points[7]),
                            max(points[0], points[2], points[4], points[6]),
                            max(points[1], points[3], points[5], points[7]),
                            clip):
                    continue
                if live and not only_live:
                    lit.append((link, emphasis))
                    continue
                dull.append((link, emphasis))
            self._links(painter, dull, arrows)
            # Las encendidas son decenas y van una a una: agruparlas no
            # ahorraría nada medible y sí perdería su orden entre ellas, que
            # aquí sí se nota porque van opacas.
            for link, emphasis in lit:
                self._link(painter, link, emphasis, arrows)

        if not above:
            if clip is not None:
                painter.restore()
            return

        lit_nodes: list[tuple[Node, Emphasis]] = []
        for node in scene.nodes:
            emphasis = node.emphasis if force is None else force
            live = emphasis in _LIVE or node.anchored
            if only_live and not live:
                continue
            if _outside(node.left, node.top, node.left + node.width,
                        node.top + node.height, clip):
                continue
            if live and not only_live:
                lit_nodes.append((node, emphasis))
                continue
            self._card(painter, node, emphasis)
        for node, emphasis in lit_nodes:
            self._card(painter, node, emphasis)

        if not only_live:
            for label in scene.labels:
                # Margen generoso: la caja exacta de un texto girado costaría
                # más que dibujarlo.
                span = label.max_width or 320.0
                if _outside(label.x - span, label.y - span,
                            label.x + span, label.y + span, clip):
                    continue
                self._label(painter, label, zoom)
            if scene.hub is not None:
                self._hub(painter, scene.hub)
        if clip is not None:
            painter.restore()

    # ── piezas ──────────────────────────────────────────────────────────────
    def _frame(self, painter: QPainter, frame: Frame) -> None:
        rect = QRectF(frame.x, frame.y, frame.width, frame.height)
        fill = frame.fill if frame.fill > 0.0 else 0.05 + 0.03 * frame.depth
        painter.setBrush(self.color(frame.color, fill))
        painter.setPen(QPen(self.color(frame.color, 0.55), 1.0))
        painter.drawRoundedRect(rect, 3, 3)

    def _link_style(self, link: Link, emphasis: Emphasis) -> tuple:
        """La pluma de una arista, resumida en (color, opacidad, grosor).

        Aparte porque la piden dos: el que dibuja una arista suelta y el que
        las agrupa.  Cuando el cálculo estaba dentro del que dibuja, agrupar
        obligaba a repetirlo, y dos copias de «de qué color va esto» es como se
        acaba teniendo una capa encendida de un tono y su fondo de otro.
        """
        if link.decorative:
            #: Las ramitas de carpeta van muy apagadas a propósito.  Son
            #: contexto —dicen cuántos archivos cuelgan de cada nudo—, no
            #: información: con la misma fuerza que una dependencia real,
            #: doscientas ramitas tapan las treinta y cinco flechas que sí hay
            #: que mirar.
            return (link.color, BRANCH_ALPHA, link.width)
        style = _STYLES[emphasis]
        if link.backward and emphasis is Emphasis.NORMAL:
            style = _STYLES[Emphasis.BACKWARD]
        colour = (link.color if emphasis in (Emphasis.NORMAL,
                                             Emphasis.MUTED)
                  else style.color)
        return (colour, style.alpha, link.width * style.width_scale)

    def _links(self, painter: QPainter, links: list[tuple[Link, Emphasis]],
               arrows: bool) -> None:
        """Todas las aristas apagadas de golpe, agrupadas por pluma.

        Una a una costaban dos tercios del fotograma en la vista «rama», y no
        por dibujarlas: por el ida y vuelta a Qt de cada una —construir la
        pluma, construir el camino, ponerla, dibujarlo— mil cuatrocientas
        veces.  Apagadas hay POQUÍSIMAS plumas distintas: en «rama» son cuatro,
        en «capas» dos.  Metiendo todas las curvas de una misma pluma en un
        solo `QPainterPath`, el fotograma pasa de mil cuatrocientos `drawPath`
        a cuatro.

        Lo que cambia respecto a dibujarlas una a una es el ORDEN entre plumas
        distintas: donde se cruzan dos aristas de distinto color, ahora se
        mezclan al revés.  Los grupos van de la pluma MÁS APAGADA a la más
        viva, así que ese cambio tiene una dirección y es la buena: la
        dependencia hacia atrás —roja, al 75 %, la única que hay que mirar en
        la vista de capas— deja de quedar tapada por la maraña gris al 13 %
        que se dibujara después de ella.  Antes eso dependía de en qué orden
        vinieran las aristas; ahora es una regla.

        Las encendidas —opacas, y donde el orden entre ellas sí se nota— siguen
        yendo una a una y en su orden, fuera de aquí.
        """
        if not links:
            return
        order: list[tuple] = []
        strokes: dict[tuple, QPainterPath] = {}
        heads: dict[tuple, list[tuple]] = {}
        for link, emphasis in links:
            key = self._link_style(link, emphasis)
            stroke = strokes.get(key)
            if stroke is None:
                stroke = strokes[key] = QPainterPath()
                order.append(key)
            x0, y0, cx1, cy1, cx2, cy2, x1, y1 = link.points
            stroke.moveTo(x0, y0)
            stroke.cubicTo(cx1, cy1, cx2, cy2, x1, y1)
            # Una punta apagada es una mancha al 13% que cuesta otro camino.
            if (link.arrow and arrows and not link.decorative
                    and emphasis is not Emphasis.MUTED):
                heads.setdefault(key, []).append(
                    (x1, y1, cx2, cy2, link.arrow_inset))

        # De menos a más opaca, y a igualdad de opacidad, de más fina a más
        # gruesa: lo que grita, encima.
        order.sort(key=lambda k: (k[1], k[2]))
        for key in order:
            painter.setPen(self.pen(*key))
            painter.setBrush(Qt.NoBrush)
            painter.drawPath(strokes[key])
            # Las puntas del grupo, justo detrás de sus curvas y antes del
            # grupo siguiente: así se conserva el orden que había cuando cada
            # arista se dibujaba entera de una vez.
            #
            # Y UNA A UNA, no metidas todas en un camino como las curvas.  Se
            # probó a agruparlas y se vio en la imagen: donde treinta flechas
            # apuntan a la misma tarjeta, sus treinta triángulos caen casi
            # encima, y dibujados por separado sus opacidades se suman hasta
            # dar un triángulo macizo —que es como se ve de qué archivo
            # depende medio proyecto—. En un solo camino se rellenan UNA vez y
            # el triángulo queda al 34%: casi invisible. Son unas decenas y
            # sólo aparecen cuando el zoom pasa de `ARROW_MIN_ZOOM`, así que
            # no están en el camino caliente y no hay nada que ahorrar aquí.
            puntas = heads.get(key)
            if puntas:
                colour = self.color(key[0], key[1])
                for x1, y1, cx2, cy2, inset in puntas:
                    self._arrow(painter, x1, y1, cx2, cy2, inset, colour)

    def _link(self, painter: QPainter, link: Link,
              emphasis: Emphasis | None = None, arrows: bool = True) -> None:
        if emphasis is None:
            emphasis = link.emphasis
        colour, alpha, width = self._link_style(link, emphasis)
        painter.setPen(self.pen(colour, alpha, width))
        painter.setBrush(Qt.NoBrush)

        x0, y0, cx1, cy1, cx2, cy2, x1, y1 = link.points
        path = QPainterPath(QPointF(x0, y0))
        path.cubicTo(QPointF(cx1, cy1), QPointF(cx2, cy2), QPointF(x1, y1))
        painter.drawPath(path)

        if (link.arrow and arrows and not link.decorative
                and emphasis is not Emphasis.MUTED):
            self._arrow(painter, x1, y1, cx2, cy2, link.arrow_inset,
                        self.color(colour, alpha))

    def _arrow_into(self, head: QPainterPath, x: float, y: float,
                    from_x: float, from_y: float, inset: float) -> None:
        """Añade un triángulo al camino que se le pase, sin dibujar nada.

        Separado del que dibuja para que todas las puntas del mismo color
        quepan en un solo camino y salgan de un solo `drawPath`, igual que las
        curvas.
        """
        angle = math.atan2(y - from_y, x - from_x)
        tip_x = x - math.cos(angle) * inset
        tip_y = y - math.sin(angle) * 6.0
        head.moveTo(tip_x, tip_y)
        head.lineTo(tip_x - 9 * math.cos(angle - 0.42),
                    tip_y - 9 * math.sin(angle - 0.42))
        head.lineTo(tip_x - 9 * math.cos(angle + 0.42),
                    tip_y - 9 * math.sin(angle + 0.42))
        head.closeSubpath()

    def _arrow(self, painter: QPainter, x: float, y: float,
               from_x: float, from_y: float, inset: float,
               colour: QColor) -> None:
        head = QPainterPath()
        self._arrow_into(head, x, y, from_x, from_y, inset)
        painter.setPen(Qt.NoPen)
        painter.setBrush(colour)
        painter.drawPath(head)

    def _card(self, painter: QPainter, node: Node,
              emphasis: Emphasis | None = None) -> None:
        if emphasis is None:
            emphasis = node.emphasis
        style = _STYLES[emphasis]
        rect = QRectF(node.left, node.top, node.width, node.height)
        live = emphasis is not Emphasis.MUTED

        if node.anchored:
            pen = QPen(self.color(THEME.palette.accent, 0.9), 1.6, Qt.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(rect.adjusted(-4, -4, 4, 4), 8, 8)

        painter.setBrush(self.color(THEME.palette.raised if live
                                    else THEME.palette.surface,
                                    1.0 if live else 0.55))
        border = (style.color if emphasis is not Emphasis.NORMAL
                  else node.color)
        # `Qt.SquareCap`, que es el remate de fábrica de un `QPen`: la caché
        # lo guarda explícitamente porque su valor por omisión es el redondo
        # de las aristas, y un contorno de tarjeta con otro remate no sale
        # igual —dos píxeles en las esquinas, pero distintos—.
        painter.setPen(self.pen(border, style.alpha if live else 0.3,
                                2.0 if emphasis is Emphasis.FOCUS else 1.1,
                                cosmetic=False, cap=Qt.SquareCap))
        painter.drawRoundedRect(rect, 5, 5)

        if node.width > 40:
            painter.setPen(Qt.NoPen)
            painter.setBrush(self.color(node.color, 1.0 if live else 0.35))
            painter.drawRoundedRect(
                QRectF(rect.left() + 3, rect.top() + 4, 3, rect.height() - 8),
                1.5, 1.5)

        if node.width < 34 or node.height < 13:
            return          # a este tamaño la etiqueta sería una mancha
        size = THEME.typography.small
        bold = emphasis is Emphasis.FOCUS
        painter.setFont(self.font(size, bold))
        painter.setPen(self.color(style.ink, 1.0 if live else 0.5))
        available = rect.width() - 16
        text = self.elided(node.label, size, bold, available)
        painter.drawText(QRectF(rect.left() + 11, rect.top(),
                                available, rect.height()),
                         Qt.AlignVCenter | Qt.AlignLeft, text)

    def _hub(self, painter: QPainter, hub: Node) -> None:
        """El nudo central: el arranque del programa.

        Se dibuja el último porque tapa lo que haya debajo a propósito — es el
        punto por el que se empieza a leer un proyecto que no se conoce.
        """
        radius = hub.radius
        painter.setPen(QPen(self.color(THEME.palette.accent, 0.5), 1.6,
                            Qt.DashLine))
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(QPointF(hub.x, hub.y), radius + 6, radius + 6)

        painter.setBrush(self.color(THEME.palette.surface, 0.97))
        painter.setPen(QPen(self.color(THEME.palette.accent, 0.85), 1.6))
        painter.drawEllipse(QPointF(hub.x, hub.y), radius, radius)

        # El lenguaje en el que arranca el proyecto, de fondo: en qué habla
        # este archivo es tan parte de «por dónde se empieza» como su
        # nombre. Recortado a un círculo un poco menor para no picar por
        # encima del anillo de trazos, y detrás del texto para que
        # ARRANQUE/nombre/detalle se sigan leyendo igual de bien.
        icon = self.lang_icon(hub.lang) if hub.lang else None
        if icon is not None:
            painter.save()
            clip = QPainterPath()
            clip.addEllipse(QPointF(hub.x, hub.y), radius - 3, radius - 3)
            painter.setClipPath(clip)
            painter.setOpacity(0.45)
            side = radius * 1.7
            half = side / 2
            painter.drawPixmap(QRectF(hub.x - half, hub.y - half, side, side),
                               icon, QRectF(icon.rect()))
            painter.restore()

        painter.setFont(self.font(THEME.typography.tiny, True))
        painter.setPen(self.color(THEME.palette.accent))
        painter.drawText(QRectF(hub.x - radius, hub.y - 24, radius * 2, 13),
                         Qt.AlignCenter, "ARRANQUE")

        name = hub.path.rsplit("/", 1)[-1] if hub.path else hub.label
        size = THEME.typography.medium
        painter.setFont(self.font(size, True))
        painter.setPen(self.color(THEME.palette.ink))
        name = self.metrics(size, True).elidedText(name, Qt.ElideMiddle,
                                                   radius * 1.75)
        painter.drawText(QRectF(hub.x - radius, hub.y - 9, radius * 2, 18),
                         Qt.AlignCenter, name)

        if hub.detail:
            painter.setFont(self.font(THEME.typography.tiny))
            painter.setPen(self.color(THEME.palette.ink_faint))
            detail = self.metrics(THEME.typography.tiny).elidedText(
                hub.detail, Qt.ElideMiddle, radius * 1.8)
            painter.drawText(QRectF(hub.x - radius, hub.y + 11, radius * 2, 14),
                             Qt.AlignCenter, detail)

    def _label(self, painter: QPainter, label: Label, zoom: float = 1.0) -> None:
        painter.save()
        painter.translate(label.x, label.y)
        if label.rotation:
            painter.rotate(label.rotation)
        zoom_safe = max(zoom, 1e-4)
        ceiling = min(MAX_LABEL_PX, label.max_size) if label.max_size else MAX_LABEL_PX
        size = int(round(min(ceiling, max(label.size, MIN_LABEL_PX / zoom_safe))))
        painter.setFont(self.font(size, label.bold))
        painter.setPen(self.color(label.color))
        width = label.max_width or 320.0
        flags = {"left": Qt.AlignLeft, "center": Qt.AlignHCenter,
                 "right": Qt.AlignRight}[label.align]
        offset = {"left": 0.0, "center": -width / 2, "right": -width}[label.align]
        text = label.text
        if label.max_width:
            # Medido con el MISMO tamaño con el que se va a dibujar, no con
            # `label.size` sin ajustar: si no, un título se recortaba para
            # cuando era pequeño y se dibujaba ya crecido por el zoom —el
            # texto se salía de `max_width` sin que nada lo avisara.
            text = self.elided(text, size, label.bold, label.max_width,
                               Qt.ElideRight)
        # `drawText(QRectF, ...)` RECORTA lo que no cabe en el rect: con un
        # alto fijo de 16, un título crecido por el zoom (hasta `size=26`)
        # salía con las letras cortadas por arriba y por abajo. El alto va
        # atado al tamaño real de esta letra, no a un número suelto.
        box_h = size * 1.15
        painter.drawText(QRectF(offset, -box_h / 2, width, box_h),
                         flags | Qt.AlignVCenter, text)
        painter.restore()


# ── el mismo dibujo, sobre un lienzo distinto ───────────────────────────────
#: Hasta dónde se sube la resolución de una imagen exportada, y a partir de
#: dónde deja de compensar.
#:
#: Cuatro veces el tamaño en pantalla es el punto donde un texto de once puntos
#: sigue siendo nítido en una pantalla de alta densidad y al imprimirlo; por
#: encima ya no se gana nada visible y el archivo crece al cuadrado.  El mínimo
#: de dos es lo que hace falta para que no se vea borroso en ningún sitio.
MAX_SCALE = 4.0
MIN_SCALE = 2.0

#: El techo en píxeles totales.  El cálculo de abajo (250 archivos ≈
#: 3000×3000 puntos) era optimista: medido de verdad sobre TradingTuff —304
#: archivos, la «rama completa»— la escena sale a 8244×7990. Con el techo
#: viejo (40 millones) eso ni siquiera llegaba a `MIN_SCALE`: caía al suelo
#: de 1×, la imagen «legible al hacer zoom» que se pedía compartir salía en
#: realidad SIN supermuestreo ninguno —del tamaño de la pantalla, no más
#: nítida—. Subido para que un proyecto de ese tamaño SÍ alcance el doble
#: (sqrt(320M / (8324×8070)) ≈ 2,18×): sigue siendo un techo, no un tamaño
#: fijo —un grafo pequeño sale igual al máximo (`MAX_SCALE`) y uno todavía
#: más grande que TradingTuff baja lo justo para caber, nunca revienta la
#: memoria—.
PIXEL_BUDGET = 320_000_000


#: El suelo absoluto.  Por debajo del tamaño real el texto de las tarjetas ya
#: no se lee, y una imagen ilegible no es una imagen más ligera: es ninguna.
FLOOR_SCALE = 1.0


def best_scale(width: float, height: float, margin: float = 40.0) -> float:
    """Cuánto se puede ampliar esta escena sin pasarse del presupuesto.

    Entre el doble y el cuádruple mientras quepa, que es donde el texto se ve
    afilado en cualquier pantalla y al imprimir.  Y si ni al doble cabe —haría
    falta un proyecto de varios miles de archivos— se baja hasta el tamaño real
    antes que intentar reservar medio giga y devolver una imagen vacía.
    """
    points = max(1.0, (width + margin * 2) * (height + margin * 2))
    fits = math.sqrt(PIXEL_BUDGET / points)
    if fits >= MIN_SCALE:
        return min(MAX_SCALE, fits)
    return max(FLOOR_SCALE, fits)


def render_to_image(scene: Scene, *, scale: float | None = None,
                    margin: float = 40.0, background: str | None = None,
                    alpha: bool = True):
    """La escena entera como imagen, lista para guardar o para el portapapeles.

    Es la prueba de que la separación funciona: aquí no se vuelve a decidir
    cómo se ve un nodo ni de qué color va una arista hacia atrás.  Se crea un
    lienzo, se le da al MISMO pintor y sale idéntico a la pantalla.

    **La resolución se elige, no se fija.**  Estaba clavada en el doble, que es
    lo mismo para un vecindario de diez archivos que para el proyecto entero: el
    pequeño salía muy por debajo de lo que podía y el grande, aun así, enorme.
    Ahora se amplía todo lo que se pueda dentro de un presupuesto de píxeles, así
    que la imagen de un vecindario se pega en un tíquet con el texto afilado y la
    del proyecto completo sigue cabiendo en memoria.

    `alpha` se apaga para el portapapeles.  Una imagen con canal alfa pegada en
    un programa que no lo entiende sale con el fondo en negro o en cuadros, y
    aquí el fondo es opaco de todas formas: el canal no aporta nada y sí puede
    estropear el pegado.
    """
    from PySide6.QtGui import QImage

    x, y, width, height = scene.bounds()
    if scale is None:
        scale = best_scale(width, height, margin)
    pixel_width = max(1, int((width + margin * 2) * scale))
    pixel_height = max(1, int((height + margin * 2) * scale))
    fmt = QImage.Format_ARGB32_Premultiplied if alpha else QImage.Format_RGB32
    image = QImage(pixel_width, pixel_height, fmt)
    image.setDevicePixelRatio(scale)
    image.fill(QColor(background or THEME.palette.canvas))

    painter = QPainter(image)
    try:
        # Nada de `painter.scale(scale, scale)` aquí.  Un `QImage` con
        # `devicePixelRatio` ya escala solo, así que escalar a mano encima
        # multiplica dos veces: el dibujo salía al cuadrado del tamaño pedido y
        # pegado a la esquina de arriba a la izquierda, con el resto en negro.
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        painter.setRenderHint(QPainter.LosslessImageRendering, True)
        painter.translate(margin - x, margin - y)
        # zoom=1.0: `scale` de aquí arriba es resolución para que se vea
        # nítido, no una ampliación —el dibujo se exporta a como se ve la
        # escena de por sí, igual que si el zoom interactivo estuviera al 100%.
        ScenePainter().paint(painter, scene, 1.0)
    finally:
        painter.end()
    return image
