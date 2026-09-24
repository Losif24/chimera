"""painter.py — pintar una escena: la misma rutina para la pantalla, el PNG y el portapapeles.

Mover el ratón cambia el énfasis, no la geometría: colores, fuentes y plumas se cachean.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QPainter, QPainterPath,
                           QPen, QPixmap)

from .scene import Emphasis, Frame, Label, Link, Node, NodeShape, Scene
from .theme import THEME

MUTED_ALPHA = 0.13
#: Una ramita de carpeta: menos todavía que una arista apagada.
BRANCH_ALPHA = 0.15
NORMAL_ALPHA = 0.42
LIVE_ALPHA = 0.95

#: Relativo a este archivo, para que se encuentren igual en desarrollo que empaquetados.
_LANG_ICON_DIR = Path(__file__).resolve().parent.parent / "resources" / "icons"

#: Lenguaje → archivo de icono; sin entrada, el nudo va sin logo.
LANG_ICONS: dict[str, str] = {
    "Python": "python", "C/C++": "cpp", "C#": "csharp",
    "JavaScript/TypeScript": "js_ts", "Java/Kotlin": "java", "Go": "go",
    "Rust": "rust", "Swift": "swift", "Dart": "dart", "PHP": "php",
    "Ruby": "ruby",
}

#: Suelo y techo de un rótulo, en píxeles de pantalla / unidades de escena.
MIN_LABEL_PX = 11.0
MAX_LABEL_PX = 26.0

#: Letra de las tarjetas en pantalla: nunca menos de 10 px ni más de 15 px, sea cual sea el zoom.
CARD_TEXT_MIN_PX = 10.0
CARD_TEXT_MAX_PX = 15.0
#: Por debajo de esto (px en pantalla) la tarjeta va sin nombre: sería una mancha.
CARD_TEXT_MIN_H = 11.0
CARD_TEXT_MIN_W = 36.0

#: Por debajo de esto (px en pantalla) una tarjeta se pinta como tesela maciza del color de su papel.
TILE_MIN_W = 18.0
TILE_MIN_H = 9.0
TILE_ALPHA = {Emphasis.NORMAL: 0.62, Emphasis.MUTED: 0.16}

#: Radio mínimo de un punto de gráfica en pantalla.
DOT_MIN_PX = 3.0

#: Debajo de esto la punta de flecha es una mancha de tres píxeles.
ARROW_MIN_ZOOM = 0.35

#: Lo que el foco ilumina: la capa que se repinta en cada fotograma.
_LIVE = frozenset({Emphasis.FOCUS, Emphasis.UPSTREAM, Emphasis.DOWNSTREAM})

#: Con más aristas encendidas que esto, se atenúan en proporción: novecientas opacas son un muro.
LIVE_MANY = 60
LIVE_DAMP_MIN = 0.2


def _outside(x0: float, y0: float, x1: float, y1: float,
             clip: tuple[float, float, float, float] | None) -> bool:
    """Si esa caja no toca la ventana (flotantes sueltos: se pregunta miles de veces)."""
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
    Emphasis.NORMAL: EmphasisStyle(THEME.palette.muted, NORMAL_ALPHA, 1.0, THEME.palette.ink_dim),
    Emphasis.FOCUS: EmphasisStyle(THEME.palette.accent, 1.0, 2.0, THEME.palette.ink),
    Emphasis.UPSTREAM: EmphasisStyle(THEME.palette.positive, LIVE_ALPHA, 1.7, THEME.palette.ink),
    Emphasis.DOWNSTREAM: EmphasisStyle(THEME.palette.info, LIVE_ALPHA, 1.7, THEME.palette.ink),
    Emphasis.MUTED: EmphasisStyle(THEME.palette.muted, MUTED_ALPHA, 1.0, THEME.palette.ink_faint),
    Emphasis.BACKWARD: EmphasisStyle(THEME.palette.danger, 0.75, 1.4, THEME.palette.danger),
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
        self._damp = 1.0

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
        """El icono del lenguaje, o None; el None también se guarda para no reintentar."""
        if lang not in self._icons:
            name = LANG_ICONS.get(lang)
            pixmap = None
            if name:
                loaded = QPixmap(str(_LANG_ICON_DIR / f"{name}.png"))
                if not loaded.isNull():
                    pixmap = loaded
            self._icons[lang] = pixmap
        return self._icons[lang]

    def pen(self, colour: str, alpha: float, width: float,
            cosmetic: bool = True, cap=Qt.RoundCap) -> QPen:
        """Una pluma reutilizada por (color, opacidad, grosor): nadie la modifica después."""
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
        """El texto ya recortado; el ancho va exacto para no compartir un recorte ajeno."""
        key = (text, size, bold, width, mode)
        cached = self._elided.get(key)
        if cached is None:
            if len(self._elided) > 4000:
                self._elided.clear()
            cached = self._elided[key] = self.metrics(size, bold).elidedText(text, mode, width)
        return cached

    def font(self, size: int, bold: bool = False) -> QFont:
        key = (size, bold)
        cached = self._fonts.get(key)
        if cached is None:
            cached = QFont(THEME.typography.ui)
            cached.setPixelSize(max(1, size))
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
        """De atrás hacia delante. `clip` ventana en escena; `force` un énfasis para todo;
        `only_live` sólo lo encendido; `part` "abajo" (marcos, aristas) o "arriba" (tarjetas, rótulos, nudo)."""
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.TextAntialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        zoom = max(zoom, 1e-4)
        vivas = 0 if force is not None else sum(1 for link in scene.links if link.emphasis in _LIVE)
        self._damp = 1.0 if vivas <= LIVE_MANY else max(LIVE_DAMP_MIN, math.sqrt(LIVE_MANY / vivas))

        # El recorte también en Qt: una arista que cruza la ventana se descarta antes de rasterizarla.
        if clip is not None:
            painter.save()
            painter.setClipRect(QRectF(clip[0], clip[1], clip[2] - clip[0], clip[3] - clip[1]))

        arrows = zoom >= ARROW_MIN_ZOOM
        below = part is None or part == "abajo"
        above = part is None or part == "arriba"

        if not only_live and below:
            for frame in scene.frames:
                if _outside(frame.x, frame.y, frame.x + frame.width, frame.y + frame.height, clip):
                    continue
                self._frame(painter, frame)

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
                            max(points[1], points[3], points[5], points[7]), clip):
                    continue
                if live and not only_live:
                    lit.append((link, emphasis))
                    continue
                dull.append((link, emphasis))
            self._links(painter, dull, arrows)
            # Las encendidas van una a una: son decenas, opacas, y su orden se nota.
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
            if _outside(node.left, node.top, node.left + node.width, node.top + node.height, clip):
                continue
            if live and not only_live:
                lit_nodes.append((node, emphasis))
                continue
            self._card(painter, node, emphasis, zoom)
        for node, emphasis in lit_nodes:
            self._card(painter, node, emphasis, zoom)

        if not only_live:
            for label in scene.labels:
                span = (label.max_width or 320.0) * (3.0 if label.grow else 1.0)
                if _outside(label.x - span, label.y - span, label.x + span, label.y + span, clip):
                    continue
                self._label(painter, label, zoom)
            if scene.hub is not None:
                self._hub(painter, scene.hub, zoom)
        if clip is not None:
            painter.restore()

    # ── piezas ──────────────────────────────────────────────────────────────
    def _frame(self, painter: QPainter, frame: Frame) -> None:
        rect = QRectF(frame.x, frame.y, frame.width, frame.height)
        fill = frame.fill if frame.fill > 0.0 else 0.05 + 0.03 * frame.depth
        painter.setBrush(self.color(frame.color, fill))
        painter.setPen(QPen(self.color(frame.color, 0.55), 1.0, Qt.DashLine if frame.dashed else Qt.SolidLine))
        painter.drawRoundedRect(rect, 3, 3)

    def _link_style(self, link: Link, emphasis: Emphasis) -> tuple:
        """(color, opacidad, grosor) de una arista; lo piden la suelta y la agrupada."""
        if link.decorative:
            return (link.color, BRANCH_ALPHA, link.width)
        style = _STYLES[emphasis]
        if link.backward and emphasis is Emphasis.NORMAL:
            style = _STYLES[Emphasis.BACKWARD]
        colour = link.color if emphasis in (Emphasis.NORMAL, Emphasis.MUTED) else style.color
        if emphasis in _LIVE and self._damp < 1.0:
            return (colour, style.alpha * self._damp, link.width * 1.1)
        return (colour, style.alpha, link.width * style.width_scale)

    def _links(self, painter: QPainter, links: list[tuple[Link, Emphasis]], arrows: bool) -> None:
        """Las apagadas de golpe: un `QPainterPath` por pluma, de la más tenue a la más viva."""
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
            if link.arrow and arrows and not link.decorative and emphasis is not Emphasis.MUTED:
                heads.setdefault(key, []).append((x1, y1, cx2, cy2, link.arrow_inset, link.target_half))

        order.sort(key=lambda k: (k[1], k[2]))
        for key in order:
            painter.setPen(self.pen(*key))
            painter.setBrush(Qt.NoBrush)
            painter.drawPath(strokes[key])
            # Puntas una a una: treinta sobre la misma tarjeta suman opacidad y dicen «de aquí depende medio proyecto».
            puntas = heads.get(key)
            if puntas:
                colour = self.color(key[0], key[1])
                for x1, y1, cx2, cy2, inset, half in puntas:
                    self._arrow(painter, x1, y1, cx2, cy2, inset, half, colour)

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
        if link.arrow and arrows and not link.decorative and emphasis is not Emphasis.MUTED:
            self._arrow(painter, x1, y1, cx2, cy2, link.arrow_inset, link.target_half,
                        self.color(colour, alpha))

    def _arrow(self, painter: QPainter, x: float, y: float, from_x: float, from_y: float,
               inset: float, half: tuple[float, float], colour: QColor) -> None:
        """La punta, parada en el borde de la tarjeta destino (o a `inset` de un destino redondo)."""
        angle = math.atan2(y - from_y, x - from_x)
        c, s = math.cos(angle), math.sin(angle)
        if half[0] > 0.0:
            along_x = half[0] / abs(c) if abs(c) > 1e-6 else math.inf
            along_y = half[1] / abs(s) if abs(s) > 1e-6 else math.inf
            inset = min(along_x, along_y) + 3.0
        tip_x, tip_y = x - c * inset, y - s * inset
        head = QPainterPath()
        head.moveTo(tip_x, tip_y)
        head.lineTo(tip_x - 9 * math.cos(angle - 0.42), tip_y - 9 * math.sin(angle - 0.42))
        head.lineTo(tip_x - 9 * math.cos(angle + 0.42), tip_y - 9 * math.sin(angle + 0.42))
        head.closeSubpath()
        painter.setPen(Qt.NoPen)
        painter.setBrush(colour)
        painter.drawPath(head)

    def _card(self, painter: QPainter, node: Node,
              emphasis: Emphasis | None = None, zoom: float = 1.0) -> None:
        if emphasis is None:
            emphasis = node.emphasis
        if node.shape is NodeShape.DOT:
            self._dot(painter, node, emphasis, zoom)
            return
        if node.width * zoom < TILE_MIN_W or node.height * zoom < TILE_MIN_H:
            self._tile(painter, node, emphasis, zoom)
            return
        style = _STYLES[emphasis]
        rect = QRectF(node.left, node.top, node.width, node.height)
        live = emphasis is not Emphasis.MUTED

        if node.anchored:
            pen = QPen(self.color(THEME.palette.accent, 0.9), 1.6, Qt.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(rect.adjusted(-4, -4, 4, 4), 8, 8)

        painter.setBrush(self.color(THEME.palette.raised if live else THEME.palette.surface,
                                    1.0 if live else 0.55))
        border = style.color if emphasis is not Emphasis.NORMAL else node.color
        # SquareCap explícito: el remate por omisión de la caché es el redondo de las aristas.
        painter.setPen(self.pen(border, style.alpha if live else 0.3,
                                2.0 if emphasis is Emphasis.FOCUS else 1.1,
                                cosmetic=False, cap=Qt.SquareCap))
        painter.drawRoundedRect(rect, 5, 5)

        if node.width > 40:
            painter.setPen(Qt.NoPen)
            painter.setBrush(self.color(node.color, 1.0 if live else 0.35))
            painter.drawRoundedRect(QRectF(rect.left() + 3, rect.top() + 4, 3, rect.height() - 8),
                                    1.5, 1.5)

        if node.width * zoom < CARD_TEXT_MIN_W or node.height * zoom < CARD_TEXT_MIN_H:
            return
        size = max(THEME.typography.small, CARD_TEXT_MIN_PX / zoom)
        size = int(round(min(size, CARD_TEXT_MAX_PX / zoom, node.height * 0.6)))
        if size < 1:
            return
        bold = emphasis is Emphasis.FOCUS
        painter.setFont(self.font(size, bold))
        painter.setPen(self.color(style.ink, 1.0 if live else 0.5))
        pad = max(11.0, 6.0 / zoom)
        available = rect.width() - pad - 5.0
        if available <= size:
            return
        text = self.elided(node.label, size, bold, available)
        if text != node.label and len(text) < 5:
            return          # «p…y» no nombra nada: mejor la tarjeta limpia
        painter.drawText(QRectF(rect.left() + pad, rect.top(), available, rect.height()),
                         Qt.AlignVCenter | Qt.AlignLeft, text)

    def _tile(self, painter: QPainter, node: Node, emphasis: Emphasis, zoom: float) -> None:
        """Una tarjeta que ya no se lee: tesela maciza del color de su papel (o del foco que la enciende)."""
        style = _STYLES[emphasis]
        colour = node.color if emphasis in (Emphasis.NORMAL, Emphasis.MUTED) else style.color
        alpha = TILE_ALPHA.get(emphasis, LIVE_ALPHA)
        rect = QRectF(node.left, node.top, node.width, node.height)
        painter.setPen(Qt.NoPen)
        painter.setBrush(self.color(colour, alpha))
        painter.drawRect(rect)
        if emphasis is Emphasis.FOCUS or node.anchored:
            aire = 2.0 / zoom
            painter.setPen(self.pen(THEME.palette.accent, 1.0, 1.5))
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(rect.adjusted(-aire, -aire, aire, aire))

    def _dot(self, painter: QPainter, node: Node, emphasis: Emphasis, zoom: float) -> None:
        """Un punto de gráfica: redondo, con un aro blanco cuando es el que se mira."""
        style = _STYLES[emphasis]
        live = emphasis is not Emphasis.MUTED
        radius = max(node.radius, DOT_MIN_PX / zoom)
        colour = node.color if emphasis in (Emphasis.NORMAL, Emphasis.MUTED) else style.color
        painter.setPen(Qt.NoPen)
        painter.setBrush(self.color(colour, 0.92 if live else 0.22))
        centre = QPointF(node.x, node.y)
        painter.drawEllipse(centre, radius, radius)
        if emphasis is Emphasis.FOCUS or node.anchored:
            painter.setPen(self.pen(THEME.palette.accent, 1.0, 1.5))
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(centre, radius + 3.0 / zoom, radius + 3.0 / zoom)

    def _hub(self, painter: QPainter, hub: Node, zoom: float = 1.0) -> None:
        """El nudo del arranque: se pinta el último, encima de todo, en blanco."""
        radius = hub.radius
        centre = QPointF(hub.x, hub.y)
        painter.setPen(QPen(self.color(THEME.palette.accent, 0.3), 1.4, Qt.DashLine))
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(centre, radius + 6, radius + 6)

        painter.setBrush(self.color(THEME.palette.surface, 0.97))
        painter.setPen(QPen(self.color(THEME.palette.accent, 0.9), 1.6))
        painter.drawEllipse(centre, radius, radius)

        # El logo del lenguaje con sus colores de marca, de fondo: en qué habla es parte de «por dónde se empieza».
        icon = self.lang_icon(hub.lang) if hub.lang else None
        if icon is not None:
            painter.save()
            clip = QPainterPath()
            clip.addEllipse(centre, radius - 3, radius - 3)
            painter.setClipPath(clip, Qt.IntersectClip)
            painter.setOpacity(0.5)
            side = radius * 1.7
            painter.drawPixmap(QRectF(hub.x - side / 2, hub.y - side / 2, side, side),
                               icon, QRectF(icon.rect()))
            painter.restore()

        name_size = int(round(min(max(THEME.typography.medium, 11.0 / zoom), radius * 0.4)))
        tiny = int(round(min(max(THEME.typography.tiny, 9.0 / zoom), radius * 0.25)))
        gap = name_size * 0.5 + tiny * 0.95
        halo = 1.2 / zoom

        name = hub.path.rsplit("/", 1)[-1] if hub.path else hub.label
        name = self.metrics(name_size, True).elidedText(name, Qt.ElideMiddle, radius * 1.75)
        renglones = [("ARRANQUE", tiny, True, THEME.palette.ink_dim, hub.y - gap - tiny, tiny * 2),
                     (name, name_size, True, THEME.palette.ink, hub.y - name_size, name_size * 2)]
        if hub.detail:
            detail = self.metrics(tiny).elidedText(hub.detail, Qt.ElideMiddle, radius * 1.8)
            renglones.append((detail, tiny, False, THEME.palette.ink_dim, hub.y + gap - tiny, tiny * 2))
        for texto, size, bold, tinta, top, alto in renglones:
            caja = QRectF(hub.x - radius, top, radius * 2, alto)
            painter.setFont(self.font(size, bold))
            # Un halo oscuro alrededor de la letra: se lee encima de cualquier color del logo.
            painter.setPen(self.color(THEME.palette.canvas, 0.85))
            for dx, dy in ((-halo, 0.0), (halo, 0.0), (0.0, -halo), (0.0, halo)):
                painter.drawText(caja.translated(dx, dy), Qt.AlignCenter, texto)
            painter.setPen(self.color(tinta))
            painter.drawText(caja, Qt.AlignCenter, texto)

    def _label(self, painter: QPainter, label: Label, zoom: float = 1.0) -> None:
        painter.save()
        painter.translate(label.x, label.y)
        if label.rotation:
            painter.rotate(label.rotation)
        ceiling = label.max_size or MAX_LABEL_PX
        size = int(round(min(ceiling, max(label.size, MIN_LABEL_PX / max(zoom, 1e-4)))))
        painter.setFont(self.font(size, label.bold))
        painter.setPen(self.color(label.color))
        width = label.max_width or 320.0
        if label.grow and label.max_width:
            width = label.max_width * max(1.0, size / max(1, label.size))
        flags = {"left": Qt.AlignLeft, "center": Qt.AlignHCenter, "right": Qt.AlignRight}[label.align]
        offset = {"left": 0.0, "center": -width / 2, "right": -width}[label.align]
        text = label.text
        if label.max_width:
            # Medido al tamaño con el que se dibuja, no al de la escena.
            text = self.elided(text, size, label.bold, width, Qt.ElideRight)
        # Sin recorte vertical: la caja de 1,15× centra el renglón pero la Segoe necesita ~1,33× de alto.
        box_h = size * 1.15
        painter.drawText(QRectF(offset, -box_h / 2, width, box_h),
                         flags | Qt.AlignVCenter | Qt.TextDontClip, text)
        painter.restore()


# ── el mismo dibujo, sobre un lienzo distinto ───────────────────────────────
#: Resolución de un PNG: entre 2× y 4× mientras quepa en el presupuesto de píxeles, nunca bajo 1×.
MAX_SCALE = 4.0
MIN_SCALE = 2.0
PIXEL_BUDGET = 320_000_000
FLOOR_SCALE = 1.0


def best_scale(width: float, height: float, margin: float = 40.0) -> float:
    """Cuánto se puede ampliar esta escena sin pasarse del presupuesto."""
    points = max(1.0, (width + margin * 2) * (height + margin * 2))
    fits = math.sqrt(PIXEL_BUDGET / points)
    if fits >= MIN_SCALE:
        return min(MAX_SCALE, fits)
    return max(FLOOR_SCALE, fits)


def render_to_image(scene: Scene, *, scale: float | None = None,
                    margin: float = 40.0, background: str | None = None,
                    alpha: bool = True):
    """La escena entera como imagen, con el MISMO pintor; `alpha` se apaga para el portapapeles."""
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
        # Sin `painter.scale`: el `devicePixelRatio` del QImage ya escala.
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        painter.setRenderHint(QPainter.LosslessImageRendering, True)
        painter.translate(margin - x, margin - y)
        ScenePainter().paint(painter, scene, 1.0)
    finally:
        painter.end()
    return image
