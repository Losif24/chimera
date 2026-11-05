"""painter.py — pintar una escena: la misma rutina para la pantalla, el PNG y el portapapeles.

Mover el ratón cambia el énfasis, no la geometría: colores, fuentes y plumas se cachean.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QImage, QPainter, QPainterPath,
                           QPen)

from .legibilidad import primeros_por_carpeta
from .scene import Emphasis, Frame, Label, Link, Node, NodeShape, Scene, files_text
from .theme import THEME

#: Lo que no tiene que ver con lo elegido queda al 7 %: se intuye la red, se lee sólo lo encendido.
MUTED_ALPHA = 0.07
#: Una ramita de carpeta (secundaria): fina y al 10 % en reposo; al elegir su archivo se enciende como las demás.
BRANCH_ALPHA = 0.10
#: Una dependencia deducida por parecido (`Link.probable`): trazo de 4 y hueco de 3 (en grosores).
TRAZOS = [4.0, 3.0]
NORMAL_ALPHA = 0.42
LIVE_ALPHA = 0.95

#: Relativo a este archivo, para que se encuentren igual en desarrollo que empaquetados.
_LANG_ICON_DIR = Path(__file__).resolve().parent.parent / "resources" / "icons"

#: Lenguaje → archivo de icono; sin entrada, el nudo va sin logo.
LANG_ICONS: dict[str, str] = {
    "Python": "python", "C/C++": "cpp", "C#": "csharp",
    "JavaScript/TypeScript": "js_ts", "Java/Kotlin": "java", "Go": "go",
    "Rust": "rust", "Swift": "swift", "Dart": "dart", "PHP": "php",
    "Ruby": "ruby", "QML": "qt", "R": "r",
}

#: Suelo y techo de un rótulo, en píxeles de pantalla / unidades de escena.
MIN_LABEL_PX = 11.0
MAX_LABEL_PX = 26.0

#: Letra dentro de la tarjeta, en píxeles de pantalla: de 11 a 14 sea cual sea el zoom.
CARD_TEXT_MIN_PX = 11
CARD_TEXT_MAX_PX = 14
#: El pie de una tarjeta (`Node.pie`): su letra y el alto en pantalla desde el que cabe con el nombre.
PIE_PX = 11
PIE_MIN_H = 32.0
#: Tarjeta más pequeña que esto en pantalla: su nombre sale fuera, en una etiqueta.
CARD_TEXT_MIN_H = 12.0
CARD_TEXT_MIN_W = 40.0

#: La etiqueta de un nombre que no cabe en su tarjeta: 11 px, y sólo si no pisa otra (como en un mapa).
NAME_PX = 11
NAME_H = 17.0
NAME_MAX_W = 190.0
NAME_GAP = 3.0
#: Títulos de mapa (carpetas, capas): entre 11 y 16 px en pantalla; nunca se encogen al alejarse.
TITLE_MIN_PX = 11
TITLE_MAX_PX = 16
TITLE_MIN_W = 150.0
#: La letra del lienzo (títulos, nombres, cifras de las gráficas).
FUENTE_LIENZO = "Bahnschrift"
#: Lo que ocupa el cuadradito de color delante de un título, con su aire.
MARCA_W = 11.0
#: Una extensión que llevan al menos estos archivos se quita de las etiquetas: todos son «.py».
DOMINANT_EXT = 0.7
#: Lado de la celda de la rejilla que evita que dos etiquetas se pisen, en píxeles.
LABEL_CELL = 96.0
#: Cuántos nombres, de más a menos importante, prueban sitio fuera de su tarjeta.
MAX_CANDIDATOS = 600

#: Por debajo de esto (px en pantalla) una tarjeta se pinta como tesela maciza del color de su papel.
TILE_MIN_W = 18.0
TILE_MIN_H = 9.0
TILE_ALPHA = {Emphasis.NORMAL: 0.5, Emphasis.MUTED: 0.14}

#: Radio mínimo de un punto de gráfica en pantalla.
DOT_MIN_PX = 3.0

#: Debajo de esto la punta de flecha es una mancha de tres píxeles.
ARROW_MIN_ZOOM = 0.35
#: Un tramo apagado más pequeño que esto en pantalla (de ancho y de alto, en píxeles) no se pinta.
LINK_MIN_PX = 0.6

#: Una carpeta (`NodeShape.MODULE`) dice nombre y cifras desde este tamaño en pantalla; por debajo, sólo el nombre.
MODULO_LEE_W = 90.0
MODULO_LEE_H = 26.0
#: El título de lejos de una carpeta (`Node.titulo_lejos`): de 11 px a este techo según cuántos archivos guarda.
CARPETA_MAX_PX = 20
#: Una rama que adelgaza (`Link.adelgaza`): a este zoom ya va entera; de lejos, hasta esta fracción.
ADELGAZA_ZOOM = 0.45
ADELGAZA_MIN = 0.4
#: Aristas normales: por debajo de este zoom se aclaran, hasta esta fracción de su opacidad.
LEJOS_ZOOM, LEJOS_MIN = 0.6, 0.5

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
    Emphasis.BACKWARD: EmphasisStyle(THEME.palette.danger, 0.6, 1.15, THEME.palette.danger),
}


class ScenePainter:
    """Dibuja escenas.  Se crea una vez y se reutiliza en cada fotograma."""

    def __init__(self, vectorial: bool = False):
        #: Pinta en SVG/PDF: lo que en pantalla es un truco de píxeles, ahí va como geometría.
        self.vectorial = vectorial
        #: Los iconos de lenguaje de las tarjetas (en un SVG, cada uno va incrustado como PNG).
        self.iconos = True
        self._colors: dict[tuple[str, int], QColor] = {}
        self._fonts: dict[tuple[int, bool], QFont] = {}
        self._metrics: dict[tuple[int, bool], QFontMetricsF] = {}
        self._icons: dict[str, QImage | None] = {}
        self._pens: dict[tuple, QPen] = {}
        self._elided: dict[tuple, str] = {}
        self._widths: dict[tuple, float] = {}
        self._damp = 1.0
        self._ext = ""
        self._zoom = 1.0

    # ── cachés ──────────────────────────────────────────────────────────────
    def color(self, value: str, alpha: float = 1.0) -> QColor:
        key = (value, round(alpha * 255))
        cached = self._colors.get(key)
        if cached is None:
            cached = QColor(value)
            cached.setAlpha(key[1])
            self._colors[key] = cached
        return cached

    def lang_icon(self, lang: str) -> QImage | None:
        """El icono del lenguaje, o None; el None también se guarda para no reintentar.

        QImage y no QPixmap: se pinta también en el hilo de render y en el del rasterizador."""
        if lang not in self._icons:
            name = LANG_ICONS.get(lang)
            pixmap = None
            if name:
                loaded = QImage(str(_LANG_ICON_DIR / f"{name}.png"))
                if not loaded.isNull():
                    pixmap = loaded
            self._icons[lang] = pixmap
        return self._icons[lang]

    def pen(self, colour: str, alpha: float, width: float,
            cosmetic: bool = True, cap=Qt.RoundCap, trazos: bool | tuple = False) -> QPen:
        """Una pluma reutilizada por (color, opacidad, grosor): nadie la modifica después.

        `trazos`: True = los de lo probable; una tupla = un trazo propio (las clases de flecha del flujo)."""
        key = (colour, round(alpha * 255), width, cosmetic, cap, trazos)
        cached = self._pens.get(key)
        if cached is None:
            cached = QPen(self.color(colour, alpha), width)
            cached.setCosmetic(cosmetic)
            cached.setCapStyle(Qt.FlatCap if trazos else cap)
            if trazos:
                cached.setDashPattern(list(trazos) if isinstance(trazos, tuple) else TRAZOS)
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

    def elided_path(self, text: str, size: int, bold: bool, width: float) -> str:
        """Una ruta que no cabe pierde las carpetas del MEDIO, no el final: «TESTS/…/TEST_BODY».

        Cortada por la derecha, quince carpetas de FastAPI se leían todas «TESTS/TEST_TUTORIAL/TES…»."""
        if "/" not in text or self.width(text, size, bold) <= width:
            return self.elided(text, size, bold, width, Qt.ElideRight)
        partes = text.split("/")
        pruebas = ([f"{partes[0]}/…/{partes[-1]}"] if len(partes) > 2 else []) + [f"…/{partes[-1]}"]
        for prueba in pruebas:
            if self.width(prueba, size, bold) <= width:
                return prueba
        return self.elided(pruebas[-1], size, bold, width, Qt.ElideRight)

    def elided_nombre(self, text: str, size: int, bold: bool, width: float) -> str:
        """«carpeta/archivo» que no cabe: se recorta la carpeta y el archivo queda entero («depen…/models»).

        Por el medio salían «depen…odels» y «opena…odels»: dos `models` sin nombre ninguno."""
        if "/" not in text or self.width(text, size, bold) <= width:
            return self.elided(text, size, bold, width, Qt.ElideMiddle)
        carpeta, archivo = text.rsplit("/", 1)
        cola = "/" + archivo
        sitio = width - self.width(cola, size, bold)
        if sitio < self.width("…", size, bold):
            return self.elided(text, size, bold, width, Qt.ElideMiddle)
        return self.elided(carpeta, size, bold, sitio, Qt.ElideRight) + cola

    def font(self, size: int, bold: bool = False) -> QFont:
        key = (size, bold)
        cached = self._fonts.get(key)
        if cached is None:
            cached = QFont()
            # La del lanzador, con la del sistema detrás: el mapa lleva la voz de Chimera, no la de Windows.
            cached.setFamilies([FUENTE_LIENZO, THEME.typography.ui])
            cached.setPixelSize(max(1, size))
            # Seminegrita y no negrita: con la de 700 el lienzo entero pesaba (y parecía de juguete).
            cached.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
            self._fonts[key] = cached
        return cached

    def metrics(self, size: int, bold: bool = False) -> QFontMetricsF:
        key = (size, bold)
        cached = self._metrics.get(key)
        if cached is None:
            cached = QFontMetricsF(self.font(size, bold))
            self._metrics[key] = cached
        return cached

    def width(self, text: str, size: int, bold: bool = False) -> float:
        key = (text, size, bold)
        cached = self._widths.get(key)
        if cached is None:
            if len(self._widths) > 8000:
                self._widths.clear()
            cached = self._widths[key] = self.metrics(size, bold).horizontalAdvance(text)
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
        self._zoom = zoom
        self._ext = self._ext_de(scene)
        # Lo encendido ya lo apuntó `spotlight`: contarlo o pintar sólo eso no recorre la escena entera.
        luz = scene.luz() if force is None else None
        if force is not None:
            vivas = 0
        elif luz is not None:
            vivas = len(luz[1])
        else:
            vivas = sum(1 for link in scene.links if link.emphasis in _LIVE)
        self._damp = 1.0 if vivas <= LIVE_MANY else max(LIVE_DAMP_MIN, math.sqrt(LIVE_MANY / vivas))
        if only_live and luz is not None:
            idx_nodos, idx_enlaces = luz[2], luz[1]
        elif clip is not None:
            idx_nodos, idx_enlaces = scene.en_ventana(clip)
        else:
            idx_nodos = idx_enlaces = None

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
            links, cajas = scene.links, scene.cajas_enlaces()
            for i in range(len(links)) if idx_enlaces is None else idx_enlaces:
                link = links[i]
                emphasis = link.emphasis if force is None else force
                live = emphasis in _LIVE
                if (only_live or link.oculta) and not live:
                    continue
                x0, y0, x1, y1 = cajas[i]
                if _outside(x0, y0, x1, y1, clip):
                    continue
                # Un tramo apagado de menos de medio píxel no se ve: el Flujo encajado eran miles así.
                if not live and (x1 - x0) * zoom < LINK_MIN_PX and (y1 - y0) * zoom < LINK_MIN_PX:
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
        # Las teselas apagadas van en lote, un `drawRects` por color: en Qt Creator eran 31.000 llamadas.
        teselas: dict[tuple[str, float], list[QRectF]] = {}
        nodes = scene.nodes
        for node in nodes if idx_nodos is None else (nodes[i] for i in idx_nodos):
            if node.fantasma:
                continue        # la tapa otra, que es la que se pinta
            emphasis = node.emphasis if force is None else force
            live = emphasis in _LIVE or node.anchored
            if only_live and not live:
                continue
            if _outside(node.left, node.top, node.left + node.width, node.top + node.height, clip):
                continue
            if live and not only_live:
                lit_nodes.append((node, emphasis))
                continue
            if (node.shape is NodeShape.CARD and emphasis in TILE_ALPHA
                    and (node.width * zoom < TILE_MIN_W or node.height * zoom < TILE_MIN_H)):
                teselas.setdefault((node.color, TILE_ALPHA[emphasis]), []).append(
                    QRectF(node.left, node.top, node.width, node.height))
                continue
            self._card(painter, node, emphasis, zoom)
        if teselas:
            painter.setPen(Qt.NoPen)
            for (colour, alpha), rects in teselas.items():
                painter.setBrush(self.color(colour, alpha))
                painter.drawRects(rects)
        for node, emphasis in lit_nodes:
            self._card(painter, node, emphasis, zoom)

        if not only_live:
            for label in scene.labels:
                if label.pantalla:
                    continue        # va con los nombres, en `_rotulos`
                span = (label.max_width or 320.0) * (3.0 if label.grow else 1.0)
                if _outside(label.x - span, label.y - span, label.x + span, label.y + span, clip):
                    continue
                self._label(painter, label, zoom)
            if scene.hub is not None:
                self._hub(painter, scene.hub, zoom)
        self._rotulos(painter, scene, zoom, clip, force, only_live)
        if clip is not None:
            painter.restore()

    def boceto(self, painter: QPainter, scene: Scene) -> None:
        """El dibujo de urgencia mientras el de verdad se pinta en otro hilo: marcos y tarjetas como
        rectángulos macizos de su color, sin aristas ni letra. Un `drawRects` por color, guardado."""
        lotes = scene.__dict__.get("_boceto")
        if lotes is None:
            marcos: dict[str, list[QRectF]] = {}
            for frame in scene.frames:
                marcos.setdefault(frame.color, []).append(QRectF(frame.x, frame.y, frame.width, frame.height))
            tarjetas: dict[str, list[QRectF]] = {}
            for node in scene.nodes:
                if node.fantasma or node.shape is NodeShape.BARRA:
                    continue
                if node.shape in (NodeShape.CARD, NodeShape.MODULE):
                    caja = QRectF(node.left, node.top, node.width, node.height)
                else:
                    caja = QRectF(node.x - node.radius, node.y - node.radius, 2 * node.radius, 2 * node.radius)
                tarjetas.setdefault(node.color, []).append(caja)
            lotes = scene.__dict__["_boceto"] = (list(marcos.items()), list(tarjetas.items()))
        painter.setPen(Qt.NoPen)
        for (colour, rects), alpha in [(lote, 0.06) for lote in lotes[0]] + [(lote, TILE_ALPHA[Emphasis.NORMAL])
                                                                           for lote in lotes[1]]:
            painter.setBrush(self.color(colour, alpha))
            painter.drawRects(rects)
        if scene.hub is not None:
            painter.setBrush(self.color(THEME.palette.accent, 0.3))
            painter.drawEllipse(QPointF(scene.hub.x, scene.hub.y), scene.hub.radius, scene.hub.radius)

    # ── piezas ──────────────────────────────────────────────────────────────
    def _frame(self, painter: QPainter, frame: Frame) -> None:
        rect = QRectF(frame.x, frame.y, frame.width, frame.height)
        fill = frame.fill if frame.fill > 0.0 else 0.05 + 0.03 * frame.depth
        painter.setBrush(self.color(frame.color, fill))
        if frame.borde:
            painter.setPen(QPen(self.color(frame.color, frame.trazo or 0.55), 1.0,
                                Qt.DashLine if frame.dashed else Qt.SolidLine))
        else:
            painter.setPen(Qt.NoPen)
        if frame.redondo:
            painter.drawEllipse(rect)
        else:
            painter.drawRoundedRect(rect, frame.radio, frame.radio)

    def _velo_cerca(self) -> float:
        """De cerca las aristas sueltas se apagan por escalones: dejan de tapar los nombres de las tarjetas."""
        return 1.0 if self._zoom < 1.0 else max(0.45, 1.0 - 0.2 * round(self._zoom - 1.0, 0) - 0.15)

    def _link_style(self, link: Link, emphasis: Emphasis) -> tuple:
        """(color, opacidad, grosor, a trazos) de una arista; lo piden la suelta y la agrupada."""
        trazos = True if link.probable else (link.patron or False)
        if link.decorative and (emphasis in (Emphasis.NORMAL, Emphasis.MUTED) or not link.dst):
            return (link.color, BRANCH_ALPHA if emphasis is Emphasis.NORMAL else MUTED_ALPHA, link.width, False)
        if link.adelgaza and emphasis is Emphasis.NORMAL:
            # Por escalones de una décima: la pluma va en caché y el zoom cambia en cada fotograma.
            fino = min(1.0, max(ADELGAZA_MIN, round(self._zoom / ADELGAZA_ZOOM, 1)))
            return (link.color, (link.alfa or NORMAL_ALPHA) * (0.4 + 0.6 * fino), link.width * fino, trazos)
        if link.alfa and emphasis is Emphasis.NORMAL:
            return (link.color, link.alfa * self._velo_cerca(), link.width, trazos)
        style = _STYLES[emphasis]
        if link.backward and emphasis is Emphasis.NORMAL:
            style = _STYLES[Emphasis.BACKWARD]
        colour = link.color if emphasis in (Emphasis.NORMAL, Emphasis.MUTED) else style.color
        if emphasis in _LIVE and self._damp < 1.0:
            return (colour, style.alpha * self._damp, link.width * 1.1, trazos)
        alpha = style.alpha
        if emphasis is Emphasis.NORMAL and not link.backward and self._zoom < LEJOS_ZOOM:
            # De lejos mil aristas suman una mancha gris: se aclaran por escalones de cinco centésimas
            # (la pluma va en caché) y las rojas, las que importan, quedan por encima.
            alpha *= LEJOS_MIN + (1.0 - LEJOS_MIN) * round(self._zoom / LEJOS_ZOOM * 20) / 20
        return (colour, alpha, link.width * style.width_scale, trazos)

    def _links(self, painter: QPainter, links: list[tuple[Link, Emphasis]], arrows: bool) -> None:
        """Las apagadas de golpe: un `QPainterPath` por pluma, de la más tenue a la más viva."""
        if not links:
            return
        order: list[tuple] = []
        strokes: dict[tuple, QPainterPath] = {}
        heads: dict[tuple, list[tuple]] = {}
        for link, emphasis in links:
            x0, y0, cx1, cy1, cx2, cy2, x1, y1 = link.points
            # Los tramos rectos en horizontal o vertical (Flujo, Estructura) van sin suavizar: salen
            # igual de limpios y el Flujo encajado se pinta en la mitad de tiempo.
            recto = not self.vectorial and (x0 == cx1 == cx2 == x1 or y0 == cy1 == cy2 == y1)
            key = (*self._link_style(link, emphasis), recto)
            stroke = strokes.get(key)
            if stroke is None:
                stroke = strokes[key] = QPainterPath()
                order.append(key)
            stroke.moveTo(x0, y0)
            stroke.cubicTo(cx1, cy1, cx2, cy2, x1, y1)
            if link.arrow and arrows and emphasis is not Emphasis.MUTED and (
                    not link.decorative or emphasis is not Emphasis.NORMAL):
                heads.setdefault(key, []).append((x1, y1, cx2, cy2, link.arrow_inset, link.target_half))

        order.sort(key=lambda k: (k[1], k[2]))
        for key in order:
            painter.setPen(self.pen(key[0], key[1], key[2], trazos=key[3]))
            painter.setBrush(Qt.NoBrush)
            painter.setRenderHint(QPainter.Antialiasing, not key[4])
            painter.drawPath(strokes[key])
            painter.setRenderHint(QPainter.Antialiasing, True)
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
        colour, alpha, width, trazos = self._link_style(link, emphasis)
        painter.setPen(self.pen(colour, alpha, width, trazos=trazos))
        painter.setBrush(Qt.NoBrush)
        x0, y0, cx1, cy1, cx2, cy2, x1, y1 = link.points
        path = QPainterPath(QPointF(x0, y0))
        path.cubicTo(QPointF(cx1, cy1), QPointF(cx2, cy2), QPointF(x1, y1))
        painter.drawPath(path)
        if link.arrow and arrows and emphasis is not Emphasis.MUTED and (
                    not link.decorative or emphasis is not Emphasis.NORMAL):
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
        if node.shape is NodeShape.BARRA:
            self._barra(painter, node, emphasis, zoom)
            return
        if node.shape is NodeShape.MODULE:
            self._modulo(painter, node, emphasis, zoom)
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
                                    1.0 if live else 0.45))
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

        dentro = self._dentro_de(node, zoom)
        if dentro is None:
            return          # no cabe: su nombre sale fuera, en `_rotulos`
        size, renglones, pad, available = dentro
        bold = emphasis is Emphasis.FOCUS
        # Con pie («archivo:línea») y sitio para dos renglones: el nombre en uno y el pie debajo, tenue.
        pie = node.pie if node.pie and node.height * zoom >= PIE_MIN_H else ""
        if pie:
            size = min(size, CARD_TEXT_MAX_PX - 1)
            renglones = [self.elided("".join(renglones), size, bold, available, Qt.ElideRight)]
        # En píxeles de pantalla: la letra sale entera y nítida a cualquier zoom, no escalada.
        painter.save()
        painter.scale(1.0 / zoom, 1.0 / zoom)
        painter.setFont(self.font(size, bold))
        painter.setPen(self.color(style.ink, 1.0 if live else 0.5))
        paso = size * 1.2
        alto_pie = PIE_PX * 1.25 if pie else 0.0
        arriba = rect.center().y() * zoom - (paso * len(renglones) + alto_pie) / 2
        for i, renglon in enumerate(renglones):
            if bold and len(renglones) == 1:
                renglon = self.elided(renglon, size, True, available)
            painter.drawText(QRectF(rect.left() * zoom + pad, arriba + i * paso, available, paso),
                             Qt.AlignVCenter | Qt.AlignLeft | Qt.TextDontClip, renglon)
        if pie:
            painter.setFont(self.font(PIE_PX))
            painter.setPen(self.color(THEME.palette.ink_faint, 1.0 if live else 0.5))
            painter.drawText(QRectF(rect.left() * zoom + pad, arriba + paso * len(renglones), available, alto_pie),
                             Qt.AlignVCenter | Qt.AlignLeft, self.elided_path(pie, PIE_PX, False, available))
        # El icono del lenguaje al final de la tarjeta, sólo si el nombre le deja sitio (la estructura).
        icono = self.lang_icon(node.lang) if node.lang and self.iconos else None
        lado = min(16.0, node.height * zoom - 10.0)
        if icono is not None and lado >= 10.0:
            ocupado = pad + max(self.width(r, size, bold) for r in renglones)
            derecha = (rect.right() * zoom) - lado - 6.0
            if rect.left() * zoom + ocupado + 6.0 <= derecha:
                painter.drawImage(QRectF(derecha, rect.center().y() * zoom - lado / 2, lado, lado),
                                  icono, QRectF(icono.rect()))
        painter.restore()

    def _dentro_de(self, node: Node, zoom: float):
        """`_dentro` con el nombre corto de la escena del nodo (lo guarda la escena en `_rotulos`)."""
        return self._dentro(node, zoom, self._corto_actual(node.label))

    def _dentro(self, node: Node, zoom: float, corto: str = "") -> tuple[int, list[str], float, float] | None:
        """(letra, renglones, sangría, ancho) del nombre dentro de la tarjeta, en pantalla; `None` si no cabe.

        Entero; si no, sin la extensión de todos (`corto`); si no, partido en renglones; recortado sólo si aún dice algo."""
        ancho, alto = node.width * zoom, node.height * zoom
        if node.shape is not NodeShape.CARD or alto < CARD_TEXT_MIN_H or ancho < CARD_TEXT_MIN_W:
            return None
        # Tras la raya de color (de 3 a 6 en la escena) y con aire.
        pad = max(7.0, 6.0 * zoom + 5.0) if node.width > 40 else 6.0
        available = ancho - pad - 6.0
        mayor = int(min(CARD_TEXT_MAX_PX, max(CARD_TEXT_MIN_PX, round(alto * 0.46))))
        if available < CARD_TEXT_MIN_PX * 2:
            return None
        textos = (node.label, corto) if corto and corto != node.label else (node.label,)
        tallas = range(mayor, CARD_TEXT_MIN_PX - 1, -1)
        # Un renglón antes que dos, y la talla que pide la tarjeta antes que la extensión: vecinas iguales, letra igual.
        for size in tallas:
            for texto in textos:
                if self.width(texto, size) <= available:
                    return size, [texto], pad, available
        for size in tallas:
            renglones_max = min(3, int((alto - 4.0) // (size * 1.2)))
            if renglones_max < 2:
                continue
            for texto in reversed(textos):
                renglones = self._renglones(texto, size, available, renglones_max)
                if renglones:
                    return size, renglones, pad, available
        text = self.elided_nombre(textos[-1], CARD_TEXT_MIN_PX, False, available)
        # «p…y» no nombra nada: mejor fuera, entero.
        return (CARD_TEXT_MIN_PX, [text], pad, available) if len(text) >= 8 else None

    def _renglones(self, texto: str, size: int, ancho: float, maximo: int) -> list[str] | None:
        """El texto en `maximo` renglones como mucho, partido sólo por «_ - / .» o una mayúscula; nunca a media palabra."""
        key = ("renglones", texto, size, int(ancho), maximo)
        if key in self._elided:
            return self._elided[key]
        renglones: list[str] = []
        for trozo in _TROZOS.findall(texto):
            if self.width(trozo, size) > ancho:
                renglones = []
                break
            if renglones and self.width(renglones[-1] + trozo, size) <= ancho:
                renglones[-1] += trozo
            else:
                renglones.append(trozo)
        hecho = renglones if 0 < len(renglones) <= maximo else None
        self._elided[key] = hecho
        return hecho

    def _modulo(self, painter: QPainter, node: Node, emphasis: Emphasis, zoom: float) -> None:
        """Una carpeta entera: nombre, cifras y el reparto de papeles en una raya; elegida, en bloque
        invertido. Lo de fuera, en contorno discontinuo. La letra, a tamaño de pantalla."""
        fuera = node.role == "fuera"
        foco = emphasis is Emphasis.FOCUS
        apagado = emphasis is Emphasis.MUTED
        vivo = emphasis in (Emphasis.UPSTREAM, Emphasis.DOWNSTREAM)
        rect = QRectF(node.left, node.top, node.width, node.height)
        radio = 8.0
        if foco:
            painter.setBrush(self.color(THEME.palette.ink))
            painter.setPen(Qt.NoPen)
        elif fuera:
            painter.setBrush(Qt.NoBrush)
            pluma = QPen(self.color(THEME.palette.ink_faint, 0.35 if apagado else 0.8), 1.0, Qt.DashLine)
            pluma.setCosmetic(True)
            painter.setPen(pluma)
        else:
            painter.setBrush(self.color(THEME.palette.raised, 0.6 if apagado else 0.97))
            borde = _STYLES[emphasis].color if vivo else THEME.palette.border_strong
            painter.setPen(self.pen(borde, 0.4 if apagado else 1.0, 1.4 if vivo else 1.0, cap=Qt.SquareCap))
        painter.drawRoundedRect(rect, radio, radio)

        # El reparto de papeles, en una raya fina abajo: de qué está hecho sin abrirlo.
        if node.reparto and not fuera:
            x = rect.left() + 12.0
            ancho = rect.width() - 24.0
            y = rect.bottom() - 9.0
            painter.setPen(Qt.NoPen)
            for colour, parte in node.reparto:
                trozo = ancho * parte
                painter.setBrush(self.color(colour, 0.35 if apagado else 0.85))
                painter.drawRect(QRectF(x, y, max(0.0, trozo - 1.0), 3.0))
                x += trozo

        ancho_px, alto_px = node.width * zoom, node.height * zoom
        if ancho_px < 34 or alto_px < 14:
            return
        estrecha = ancho_px < MODULO_LEE_W or alto_px < MODULO_LEE_H     # sólo el nombre: las cifras no caben
        if estrecha and node.titulo_lejos:
            return          # su nombre ya va encima, más grande, en `_rotulos`
        tinta = THEME.palette.ink_inverse if foco else (THEME.palette.ink_dim if fuera else THEME.palette.ink)
        segunda = "#5C5C5C" if foco else THEME.palette.ink_faint
        painter.save()
        painter.scale(1.0 / zoom, 1.0 / zoom)
        grande = int(min(15, max(11, round(alto_px * 0.2))))
        chica = max(10, grande - 3)
        izquierda = rect.left() * zoom + 11.0
        disponible = ancho_px - 20.0 - (10.0 if not fuera and node.path.endswith("/") else 0.0)
        centro = rect.center().y() * zoom - (4.0 if node.reparto else 0.0)
        if estrecha:
            grande = 10
            izquierda = rect.left() * zoom + 6.0
            disponible = ancho_px - 12.0
            painter.setFont(self.font(grande, True))
            painter.setPen(self.color(tinta, 0.45 if apagado else 1.0))
            painter.drawText(QRectF(izquierda, rect.top() * zoom, disponible, alto_px),
                             Qt.AlignLeft | Qt.AlignVCenter,
                             self.elided(node.label, grande, True, disponible, Qt.ElideRight))
            painter.restore()
            return
        painter.setFont(self.font(grande, True))
        painter.setPen(self.color(tinta, 0.45 if apagado else 1.0))
        painter.drawText(QRectF(izquierda, centro - grande * 1.25, disponible, grande * 1.3),
                         Qt.AlignLeft | Qt.AlignVCenter,
                         # Por la derecha: «middlew…» se reconoce; «mi…re» no.
                         self.elided(node.label, grande, True, disponible, Qt.ElideRight))
        painter.setFont(self.font(chica))
        painter.setPen(self.color(segunda, 0.45 if apagado else 1.0))
        detalle = ("fuera · " + node.detail) if fuera else node.detail
        painter.drawText(QRectF(izquierda, centro + 1.0, disponible, chica * 1.4),
                         Qt.AlignLeft | Qt.AlignVCenter, self.elided_path(detalle, chica, False, disponible))
        if not fuera and node.path.endswith("/") and node.role != "carpeta":
            # Se puede entrar: una flecha discreta a la derecha (las carpetas de ESTRUCTURA no entran).
            painter.setFont(self.font(grande))
            painter.setPen(self.color(segunda, 0.45 if apagado else 0.9))
            painter.drawText(QRectF(rect.right() * zoom - 17.0, rect.top() * zoom, 12.0, alto_px),
                             Qt.AlignCenter, "›")
        painter.restore()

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

    def _barra(self, painter: QPainter, node: Node, emphasis: Emphasis, zoom: float) -> None:
        """La barra de una gráfica ya está dibujada; esta pieza sólo la subraya cuando se mira."""
        if emphasis is not Emphasis.FOCUS:
            return
        caja = QRectF(node.left, node.top, node.width, node.height).adjusted(-3, -3, 3, 3)
        painter.setBrush(self.color(THEME.palette.ink, 0.07))
        painter.setPen(self.pen(THEME.palette.accent, 1.0, 1.4))
        painter.drawRoundedRect(caja, 4, 4)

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
            painter.drawImage(QRectF(hub.x - side / 2, hub.y - side / 2, side, side),
                              icon, QRectF(icon.rect()))
            painter.restore()

        if not self._hub_cabe(hub, zoom):
            return          # demasiado pequeño: su nombre va debajo, en `_rotulos`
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
            if self.vectorial:
                ancho = self.width(texto, size, bold)
                self._halo_vector(painter, texto, size, bold, caja.center().x() - ancho / 2,
                                  caja.center().y(), 0.85, halo * 2)
            else:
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
            text = self.elided_path(text, size, label.bold, width)
        # Sin recorte vertical: la caja de 1,15× centra el renglón pero la Segoe necesita ~1,33× de alto.
        box_h = size * 1.15
        painter.drawText(QRectF(offset, -box_h / 2, width, box_h),
                         flags | Qt.AlignVCenter | Qt.TextDontClip, text)
        painter.restore()

    # ── títulos y nombres a tamaño de pantalla, sin pisarse ─────────────────
    @staticmethod
    def _hub_cabe(hub: Node, zoom: float) -> bool:
        """Si el nombre del arranque se lee dentro de su círculo (10 px o más en pantalla)."""
        return hub.radius * 0.4 * zoom >= 10.0

    def _cabe_dentro(self, node: Node, zoom: float) -> bool:
        """Si su nombre se lee dentro de la tarjeta; si no, sale fuera en una etiqueta."""
        return self._dentro_de(node, zoom) is not None

    @staticmethod
    def _px_titulo(label: Label, zoom: float) -> int:
        ceiling = label.max_size or MAX_LABEL_PX
        escena = min(ceiling, max(label.size, MIN_LABEL_PX / zoom))
        extra = label.extra_px
        return int(round(min(TITLE_MAX_PX + extra, max(TITLE_MIN_PX + extra, escena * zoom + extra))))

    @staticmethod
    def _grados(scene: Scene) -> dict[str, int]:
        """Conexiones de cada archivo: decide qué nombre se queda cuando no caben todos."""
        grados = scene.__dict__.get("_grados")
        if grados is None:
            grados = {}
            for link in scene.links:
                if not link.decorative:
                    grados[link.src] = grados.get(link.src, 0) + 1
                    grados[link.dst] = grados.get(link.dst, 0) + 1
            scene.__dict__["_grados"] = grados
        return grados

    @staticmethod
    def _ext_de(scene: Scene) -> str:
        """La extensión que llevan casi todos: en un proyecto de Python, «.py» no distingue a nadie."""
        ext = scene.__dict__.get("_ext")
        if ext is None:
            cuenta = Counter(n.label.rsplit(".", 1)[-1] for n in scene.nodes if "." in n.label[1:])
            comun, veces = cuenta.most_common(1)[0] if cuenta else ("", 0)
            ext = "." + comun if comun and veces >= DOMINANT_EXT * len(scene.nodes) else ""
            scene.__dict__["_ext"] = ext
        return ext

    def _corto_actual(self, nombre: str) -> str:
        """El nombre sin la extensión dominante de la escena que se está pintando."""
        ext = self._ext
        return nombre[:-len(ext)] if ext and nombre.endswith(ext) and len(nombre) > len(ext) + 2 else nombre

    def _colocar(self, scene: Scene, zoom: float, vivos: bool) -> list[tuple]:
        """Qué título y qué nombre caben sin pisarse: el arranque, los títulos, el foco, lo encendido y el resto.

        No depende de la ventana, sólo del zoom y del foco: al arrastrar no aparecen ni se van nombres."""
        luz = scene.luz()
        foco = luz[0] if luz is not None else next((n.path for n in scene.nodes if n.emphasis is Emphasis.FOCUS), "")
        clave = (round(zoom, 5), vivos, foco)
        cache = scene.__dict__.setdefault("_rotulos", {})
        hecho = cache.get(clave)
        if hecho is not None:
            return hecho
        if len(cache) > 16:
            cache.clear()
        fijos, fondo, ocupadas, dentro, dibujo = self._fijo(scene, zoom)
        colocados = list(fijos)
        if scene.nombres_fuera:
            candidatos = [n for n in scene.nodes
                          if n.shape is NodeShape.CARD and n.path not in dentro and not n.fantasma
                          and n.emphasis is not Emphasis.MUTED and (not vivos or n.emphasis in _LIVE)]
        else:
            # Miles de archivos: de lejos son teselas y de cerca llevan el nombre dentro; fuera, sólo el que se mira.
            candidatos = [n for n in scene.nodes
                          if n.shape is NodeShape.CARD and n.emphasis is Emphasis.FOCUS
                          and not n.fantasma and not self._cabe_dentro(n, zoom)]
        if candidatos:
            rejilla = _Rejilla(fondo)
            grados = self._grados(scene)
            peso = lambda n: n.rank if n.rank >= 0 else grados.get(n.path, 0)  # noqa: E731
            # Lo encendido primero; el resto por turnos entre carpetas, para que cada una tenga su nombre.
            candidatos = (sorted((n for n in candidatos if n.emphasis in _LIVE),
                                 key=lambda n: (n.emphasis is Emphasis.FOCUS, peso(n)), reverse=True)
                          + primeros_por_carpeta([n for n in candidatos if n.emphasis not in _LIVE],
                                                 lambda n: n.group, peso))
            # De lejos caben unas decenas: probar sitio para once mil costaba 1,5 s y no ponía ni una más.
            for node in candidatos[:MAX_CANDIDATOS]:
                bold = node.emphasis is Emphasis.FOCUS
                texto = self._corto_actual(node.label)
                ancho = self.width(texto, NAME_PX, bold) + 16
                if ancho > NAME_MAX_W:
                    texto = self.elided_nombre(texto, NAME_PX, bold, NAME_MAX_W - 16)
                    ancho = NAME_MAX_W
                caja = self._sitio(node, zoom, ancho, rejilla, ocupadas, dibujo, forzar=bold)
                if caja is not None:
                    rejilla.poner(caja)
                    colocados.append(("nombre", node, caja, texto, NAME_PX))
        cache[clave] = colocados
        return colocados

    def _fijo(self, scene: Scene, zoom: float) -> tuple:
        """Lo que no cambia con el foco, una vez por zoom: el arranque, los títulos y lo que ningún nombre tapa.

        (colocados, rejilla de lo ocupado, rejilla de tarjetas, tarjetas con nombre dentro, límites del dibujo)."""
        cache = scene.__dict__.setdefault("_fijo", {})
        clave = round(zoom, 5)
        hecho = cache.get(clave)
        if hecho is not None:
            return hecho
        if len(cache) > 8:
            cache.clear()
        self._ext = self._ext_de(scene)
        rejilla = _Rejilla()
        colocados: list[tuple] = []

        hub = scene.hub
        if hub is not None and not self._hub_cabe(hub, zoom):
            texto = hub.path.rsplit("/", 1)[-1] if hub.path else hub.label
            ancho = min(NAME_MAX_W, self.width(texto, NAME_PX, True) + 16)
            cx, abajo = hub.x * zoom, (hub.y + hub.radius + 6) * zoom + 3
            caja = (cx - ancho / 2, abajo, cx + ancho / 2, abajo + NAME_H)
            rejilla.poner(caja)
            colocados.append(("nudo", hub, caja, self.elided(texto, NAME_PX, True, ancho - 14), NAME_PX))

        limites = scene.__dict__.get("_limites")
        if limites is None:
            bx, by, bw, bh = scene.bounds()
            limites = scene.__dict__["_limites"] = (bx, by, bx + bw, by + bh)
        izquierda, derecha = limites[0] * zoom, limites[2] * zoom
        for label in sorted((l for l in scene.labels if l.pantalla), key=lambda l: -l.prioridad):
            size = self._px_titulo(label, zoom)
            texto = label.text
            marca = MARCA_W if label.marca else 0.0
            ancho = self.width(texto, size, label.bold) + marca
            permitido = max(TITLE_MIN_W, label.max_width * zoom) if label.max_width else 320.0
            if ancho > permitido and not label.grow:
                texto = self.elided_path(texto, size, label.bold, permitido - marca)
                ancho = self.width(texto, size, label.bold) + marca
            x = label.x * zoom
            x0 = {"left": x, "center": x - ancho / 2, "right": x - ancho}[label.align]
            # A tamaño de pantalla un título es más ancho que su bloque: en el borde del dibujo se
            # salía del lienzo («TS/TEST_APPS/…» en Flask). Se corre hacia dentro.
            if ancho <= derecha - izquierda:
                x0 = min(max(x0, izquierda), derecha - ancho)
            alto = size * 1.3
            caja = (x0, label.y * zoom - alto / 2, x0 + ancho, label.y * zoom + alto / 2)
            if rejilla.libre(caja):
                rejilla.poner(caja)
                colocados.append(("titulo", label, caja, texto, size))
        self._titulos_lejos(scene, zoom, rejilla, colocados, izquierda, derecha)

        # Lo que ya se lee (el nudo, las tarjetas con nombre dentro, los rótulos) no se tapa.
        if hub is not None:
            r = (hub.radius + 6) * zoom
            rejilla.poner((hub.x * zoom - r, hub.y * zoom - r, hub.x * zoom + r, hub.y * zoom + r))
        # Fuera del centro, una etiqueta sólo va sobre el vacío: encima de otra tarjeta la nombraría a ella.
        ocupadas = _Rejilla()
        dentro: set[str] = set()
        # Sin nombres fuera (la Estructura) nadie consulta estas rejillas: miles de tarjetas medidas en balde.
        for n in scene.nodes if scene.nombres_fuera else ():
            if n.shape not in (NodeShape.CARD, NodeShape.MODULE) or n.fantasma:
                continue
            caja = (n.left * zoom, n.top * zoom, (n.left + n.width) * zoom, (n.top + n.height) * zoom)
            ocupadas.poner(caja)
            if n.shape is NodeShape.MODULE or self._cabe_dentro(n, zoom):
                dentro.add(n.path)
                rejilla.poner(caja)
        for label in scene.labels:
            if not label.pantalla and not label.rotation:
                caja = self._caja_rotulo(label, zoom)
                rejilla.poner(caja)
                ocupadas.poner(caja)
        hecho = cache[clave] = (colocados, rejilla, ocupadas, dentro, tuple(v * zoom for v in limites))
        return hecho

    def _titulos_lejos(self, scene: Scene, zoom: float, rejilla: "_Rejilla", colocados: list,
                       izquierda: float, derecha: float) -> None:
        """Las carpetas cuya cabecera ya no se lee: nombre y archivos encima, a tamaño de pantalla, de la
        más grande a la más pequeña y sin pisarse; cuanto más guarda, más grande la letra."""
        orden = scene.__dict__.get("_titulos_lejos")
        if orden is None:
            orden = scene.__dict__["_titulos_lejos"] = sorted(
                (n for n in scene.nodes if n.titulo_lejos and not n.fantasma), key=lambda n: -n.rank)
        for node in orden:
            if node.width * zoom >= MODULO_LEE_W and node.height * zoom >= MODULO_LEE_H:
                continue
            size = int(min(CARPETA_MAX_PX, TITLE_MIN_PX + round(2.2 * math.log2(1.0 + max(0.0, node.rank) / 20.0))))
            texto = f"{node.label} · {files_text(int(node.rank))}" if node.rank >= 0 else node.label
            permitido = max(TITLE_MIN_W, node.width * zoom) - MARCA_W
            if self.width(texto, size, True) > permitido:
                texto = self.elided_path(texto, size, True, permitido)
            ancho = self.width(texto, size, True) + MARCA_W
            x0 = node.x * zoom - ancho / 2
            if ancho <= derecha - izquierda:
                x0 = min(max(x0, izquierda), derecha - ancho)
            alto = size * 1.3
            caja = (x0, node.y * zoom - alto / 2, x0 + ancho, node.y * zoom + alto / 2)
            if rejilla.libre(caja):
                rejilla.poner(caja)
                titulo = Label(text=texto, x=node.x, y=node.y, color=THEME.palette.ink, size=size,
                               bold=True, align="center", marca=node.color)
                colocados.append(("titulo", titulo, caja, texto, size))

    def _caja_rotulo(self, label: Label, zoom: float) -> tuple:
        """Dónde cae en pantalla un rótulo normal, con la misma letra y el mismo ancho que `_label`."""
        ceiling = label.max_size or MAX_LABEL_PX
        size = int(round(min(ceiling, max(label.size, MIN_LABEL_PX / max(zoom, 1e-4)))))
        tope = label.max_width or 320.0
        if label.grow and label.max_width:
            tope = label.max_width * max(1.0, size / max(1, label.size))
        ancho = min(tope, self.width(label.text, size, label.bold)) * zoom
        x, y, alto = label.x * zoom, label.y * zoom, size * 1.15 * zoom
        x0 = {"left": x, "center": x - ancho / 2, "right": x - ancho}[label.align]
        return (x0, y - alto / 2, x0 + ancho, y + alto / 2)

    @staticmethod
    def _sitio(node: Node, zoom: float, ancho: float, rejilla: "_Rejilla", ocupadas: "_Rejilla",
               dibujo: tuple, forzar: bool) -> tuple | None:
        """Encima de su tarjeta; si está ocupado, debajo, arriba o a un lado, sobre el vacío y dentro del dibujo.

        `forzar`: el que se mira sale siempre, aunque tape a otro."""
        cx, cy = node.x * zoom, node.y * zoom
        x0, y0 = node.left * zoom, node.top * zoom
        x1, y1 = x0 + node.width * zoom, y0 + node.height * zoom
        # En el borde del dibujo, la etiqueta (más ancha que su tarjeta) se corre hacia dentro:
        # en el mapa de peso de Qt Creator se leía «exteditor/texteditor.cpp».
        izquierda = cx - ancho / 2
        if ancho <= dibujo[2] - dibujo[0]:
            izquierda = min(max(izquierda, dibujo[0]), dibujo[2] - ancho)
        centro = (izquierda, cy - NAME_H / 2, izquierda + ancho, cy + NAME_H / 2)
        if forzar or rejilla.libre(centro):
            return centro
        for caja in ((cx - ancho / 2, y1 + 4, cx + ancho / 2, y1 + 4 + NAME_H),
                     (cx - ancho / 2, y0 - 4 - NAME_H, cx + ancho / 2, y0 - 4),
                     (x1 + 4, cy - NAME_H / 2, x1 + 4 + ancho, cy + NAME_H / 2),
                     (x0 - 4 - ancho, cy - NAME_H / 2, x0 - 4, cy + NAME_H / 2)):
            dentro = (caja[0] >= dibujo[0] and caja[1] >= dibujo[1]
                      and caja[2] <= dibujo[2] and caja[3] <= dibujo[3])
            if dentro and rejilla.libre(caja) and ocupadas.libre(caja):
                return caja
        return None

    def _rotulos(self, painter: QPainter, scene: Scene, zoom: float,
                 clip: tuple[float, float, float, float] | None,
                 force: Emphasis | None, only_live: bool) -> None:
        """Los colocados, en píxeles de pantalla: el fondo apagado lleva los títulos; la capa viva, los nombres."""
        # El fondo apagado no lleva nombres: sólo lo fijo, que no depende del foco (y se puede pintar
        # en otro hilo mientras el ratón cambia lo encendido sin dejar una colocación a medias).
        colocados = (self._fijo(scene, zoom)[0] if force is Emphasis.MUTED and not only_live
                     else self._colocar(scene, zoom, only_live))
        if not colocados:
            return
        vista = None if clip is None else (clip[0] * zoom, clip[1] * zoom, clip[2] * zoom, clip[3] * zoom)
        painter.save()
        painter.scale(1.0 / zoom, 1.0 / zoom)
        for tipo, obj, caja, texto, size in colocados:
            if (only_live and tipo != "nombre") or (force is Emphasis.MUTED and tipo == "nombre"):
                continue
            if _outside(*caja, vista):
                continue
            rect = QRectF(caja[0], caja[1], caja[2] - caja[0], caja[3] - caja[1])
            if tipo == "titulo":
                self._titulo(painter, obj, rect, texto, size)
            elif tipo == "nudo":
                self._etiqueta(painter, rect, texto, Emphasis.NORMAL, THEME.palette.accent, nudo=True)
            else:
                self._etiqueta(painter, rect, texto, obj.emphasis, obj.color)
        painter.restore()

    def _titulo(self, painter: QPainter, label: Label, rect: QRectF, texto: str, size: int) -> None:
        """Un título con halo del color del lienzo: se lee encima de aristas y teselas.

        En una ruta, las carpetas de delante en gris y la suya en claro: se ve dónde está sin que cien
        rótulos griten a la vez. El color del grupo, si lo lleva, en un cuadradito delante."""
        painter.setFont(self.font(size, label.bold))
        x = rect.left()
        if label.marca:
            lado = max(6.0, size * 0.5)
            painter.setPen(Qt.NoPen)
            painter.setBrush(self.color(label.marca, 0.9))
            painter.drawRoundedRect(QRectF(x, rect.center().y() - lado / 2, lado, lado), 1.5, 1.5)
            x += MARCA_W
        corte = texto.rfind("/") + 1
        trozos = ((texto[:corte], THEME.palette.ink_faint), (texto[corte:], label.color)) if corte \
            else ((texto, label.color),)
        flags = Qt.AlignLeft | Qt.AlignVCenter | Qt.TextDontClip
        for trozo, tinta in trozos:
            if not trozo:
                continue
            caja = QRectF(x, rect.top(), max(1.0, rect.right() - x), rect.height())
            if self.vectorial:
                self._halo_vector(painter, trozo, size, label.bold, x, caja.center().y(), 0.92, 2.4)
            else:
                painter.setPen(self.color(THEME.palette.canvas, 0.92))
                for dx, dy in _HALO:
                    painter.drawText(caja.translated(dx, dy), flags, trozo)
            painter.setPen(self.color(tinta))
            painter.drawText(caja, flags, trozo)
            x += self.width(trozo, size, label.bold)

    def _halo_vector(self, painter: QPainter, texto: str, size: int, bold: bool, x: float, centro_y: float,
                     alfa: float, grosor: float) -> None:
        """En SVG/PDF el halo es el contorno del trazo: copias desplazadas del texto ensuciaban el
        documento («cccooorree// core/re/» al buscar o copiar)."""
        metricas = self.metrics(size, bold)
        contorno = QPainterPath()
        contorno.addText(QPointF(x, centro_y + (metricas.ascent() - metricas.descent()) / 2),
                         self.font(size, bold), texto)
        pluma = QPen(self.color(THEME.palette.canvas, alfa), grosor)
        pluma.setJoinStyle(Qt.RoundJoin)
        painter.strokePath(contorno, pluma)

    def _etiqueta(self, painter: QPainter, rect: QRectF, texto: str,
                  emphasis: Emphasis, colour: str, nudo: bool = False) -> None:
        """El nombre fuera de su tarjeta: ficha oscura con la raya de su papel; el foco, en bloque invertido.

        `nudo`: el arranque, con borde blanco y en negrita (el foco ya es el bloque blanco)."""
        foco = emphasis is Emphasis.FOCUS
        if foco:
            painter.setBrush(self.color(THEME.palette.ink))
            painter.setPen(Qt.NoPen)
        else:
            # En reposo el borde es neutro y el papel va sólo en la raya: cien fichas con el borde
            # de su color eran confeti. Encendida, el borde dice de qué lado está.
            normal = emphasis is Emphasis.NORMAL and not nudo
            borde = THEME.palette.border_strong if normal else (
                colour if emphasis is Emphasis.NORMAL else _STYLES[emphasis].color)
            painter.setBrush(self.color(THEME.palette.raised, 0.94))
            painter.setPen(self.pen(borde, 1.0 if normal else 0.9, 1.0, cap=Qt.SquareCap))
        painter.drawRoundedRect(rect, 4, 4)
        if not foco and not nudo:
            painter.setPen(Qt.NoPen)
            painter.setBrush(self.color(colour))
            painter.drawRoundedRect(QRectF(rect.left() + 3, rect.top() + 4, 2, rect.height() - 8), 1, 1)
        painter.setFont(self.font(NAME_PX, foco or nudo))
        painter.setPen(self.color(THEME.palette.canvas if foco else THEME.palette.ink))
        painter.drawText(rect.adjusted(8, 0, -6, 0) if not nudo else rect, Qt.AlignCenter | Qt.TextDontClip, texto)


#: Los trozos por los que se puede partir un nombre: tras «_ - /», antes de «.» o de una mayúscula.
_TROZOS = re.compile(r"[^_\-/.A-Z]*[_\-/]+|\.[^_\-/.]*|[A-Z]+[^_\-/.A-Z]*[_\-/]*|[^_\-/.A-Z]+")

#: Ocho vecinos a 1,2 px: el halo que despega un título del fondo.
_HALO = tuple((dx * 1.2, dy * 1.2) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy)


class _Rejilla:
    """Cajas ya ocupadas en pantalla, por celdas: comprobar un hueco mira sólo las cercanas.

    `fondo`: otra rejilla que sólo se consulta (lo fijo de un zoom, compartido por todos los focos)."""

    __slots__ = ("_celdas", "_fondo")

    def __init__(self, fondo: "_Rejilla | None" = None):
        self._celdas: dict[tuple[int, int], list[tuple]] = {}
        self._fondo = fondo

    def libre(self, caja: tuple) -> bool:
        x0, y0, x1, y1 = caja[0] - NAME_GAP, caja[1] - NAME_GAP, caja[2] + NAME_GAP, caja[3] + NAME_GAP
        celdas = self._celdas
        for cx in range(int(caja[0] // LABEL_CELL), int(caja[2] // LABEL_CELL) + 1):
            for cy in range(int(caja[1] // LABEL_CELL), int(caja[3] // LABEL_CELL) + 1):
                for a0, b0, a1, b1 in celdas.get((cx, cy), ()):
                    if a0 < x1 and x0 < a1 and b0 < y1 and y0 < b1:
                        return False
        return self._fondo is None or self._fondo.libre(caja)

    def poner(self, caja: tuple) -> None:
        celdas = self._celdas
        for cx in range(int(caja[0] // LABEL_CELL), int(caja[2] // LABEL_CELL) + 1):
            for cy in range(int(caja[1] // LABEL_CELL), int(caja[3] // LABEL_CELL) + 1):
                celdas.setdefault((cx, cy), []).append(caja)


# ── el mismo dibujo, sobre un lienzo distinto ───────────────────────────────
#: Resolución de una imagen: hasta 4× mientras quepa; si no cabe ni a 1×, se dibuja como la pantalla
#: a ese zoom (teselas y nombres que no se pisan) en vez de hacer una imagen que nadie abre.
MAX_SCALE = 4.0
MIN_SCALE = 2.0
#: Un PNG que abre cualquier visor (Qt no lee más de 256 MB): ~56 millones de píxeles. De lado, menos
#: de 8000: los chats de IA rechazan las imágenes más largas (el Flujo salía de 15 744 px de alto).
PIXEL_BUDGET = 56_000_000
PNG_MAX_SIDE = 7_900
#: Windows pasa la imagen copiada como mapa de bits entero: con cientos de MB se pega vacía.
CLIPBOARD_BUDGET = 24_000_000
CLIPBOARD_MAX_SIDE = 7_900


def best_scale(width: float, height: float, margin: float = 40.0,
               budget: float = PIXEL_BUDGET, max_side: float = PNG_MAX_SIDE) -> float:
    """Cuánto se puede ampliar esta escena sin pasarse del presupuesto ni del lado máximo."""
    lados = (width + margin * 2, height + margin * 2)
    fits = min(math.sqrt(budget / max(1.0, lados[0] * lados[1])), max_side / max(1.0, *lados))
    return min(MAX_SCALE, fits)


def render_to_image(scene: Scene, *, scale: float | None = None,
                    margin: float = 40.0, background: str | None = None,
                    alpha: bool = True, budget: float = PIXEL_BUDGET,
                    max_side: float = PNG_MAX_SIDE):
    """La escena entera como imagen, con el MISMO pintor; `alpha` se apaga para el portapapeles."""
    from PySide6.QtGui import QImage

    x, y, width, height = scene.bounds()
    if scale is None:
        scale = best_scale(width, height, margin, budget, max_side)
    # Hasta 1× se amplía con el `devicePixelRatio`; por debajo, el pintor decide como a ese zoom.
    zoom = min(1.0, scale)
    pixel_width = max(1, int((width + margin * 2) * scale))
    pixel_height = max(1, int((height + margin * 2) * scale))
    fmt = QImage.Format_ARGB32_Premultiplied if alpha else QImage.Format_RGB32
    image = QImage(pixel_width, pixel_height, fmt)
    if image.isNull():
        return image
    image.setDevicePixelRatio(scale / zoom)
    image.fill(QColor(background or THEME.palette.canvas))

    painter = QPainter(image)
    try:
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        painter.setRenderHint(QPainter.LosslessImageRendering, True)
        painter.scale(zoom, zoom)
        painter.translate(margin - x, margin - y)
        ScenePainter().paint(painter, scene, zoom)
    finally:
        painter.end()
    return image


#: Un PDF no admite páginas de más de 200 pulgadas por lado (14 400 puntos).
PDF_MAX_PT = 14_000.0
FORMATOS_VECTOR = ("svg", "pdf")
#: Con más tarjetas con icono de lenguaje que esto, el SVG o el PDF van sin iconos (~14 KB cada uno).
VECTOR_MAX_ICONOS = 150


def render_to_vector(scene: Scene, path, formato: str, *, titulo: str = "",
                     margin: float = 40.0, rect: tuple | None = None) -> bool:
    """La escena entera en SVG o PDF con el MISMO pintor, a zoom 1: cada tarjeta con su nombre dentro y
    nítida a cualquier ampliación, para un documento, una presentación o la imprenta. Sin presupuesto de
    píxeles: el PNG de Qt Creator se quedaba en un cuarto de su tamaño; el vector no."""
    from PySide6.QtCore import QMarginsF, QSize, QSizeF

    # `rect` (x0, y0, x1, y1): sólo ese trozo, recortado (lo dibujado o lo que se ve); `path` puede
    # ser un QBuffer abierto para dejar el SVG en memoria (el portapapeles).
    x, y, width, height = scene.bounds() if rect is None else (rect[0], rect[1], rect[2] - rect[0],
                                                                rect[3] - rect[1])
    ancho, alto = width + margin * 2, height + margin * 2
    en_memoria = hasattr(path, "write")
    if formato == "svg":
        from PySide6.QtSvg import QSvgGenerator

        destino = QSvgGenerator()
        if en_memoria:
            destino.setOutputDevice(path)
        else:
            destino.setFileName(str(path))
        destino.setSize(QSize(math.ceil(ancho), math.ceil(alto)))
        destino.setViewBox(QRectF(0, 0, ancho, alto))
        destino.setTitle(titulo)
        destino.setDescription("Chimera · ANÁLISIS")
        escala = 1.0
    elif formato == "pdf":
        from PySide6.QtGui import QPageSize, QPdfWriter

        escala = min(1.0, PDF_MAX_PT / max(ancho, alto))
        destino = QPdfWriter(str(path))
        destino.setResolution(72)                   # una unidad de escena, un punto
        destino.setPageSize(QPageSize(QSizeF(ancho * escala, alto * escala), QPageSize.Unit.Point,
                                      titulo or "Chimera"))
        destino.setPageMargins(QMarginsF(0, 0, 0, 0))
        destino.setTitle(titulo)
        destino.setCreator("Chimera")
    else:
        raise ValueError(f"formato vectorial desconocido: {formato}")

    painter = QPainter(destino)
    if not painter.isActive():
        return False
    try:
        painter.fillRect(QRectF(0, 0, ancho * escala, alto * escala), QColor(THEME.palette.canvas))
        painter.scale(escala, escala)
        painter.translate(margin - x, margin - y)
        pintor = ScenePainter(vectorial=True)
        # Cada icono va incrustado: con cientos de tarjetas el SVG pesaba 14 MB y tardaba en abrirse.
        pintor.iconos = sum(1 for n in scene.nodes if n.lang) <= VECTOR_MAX_ICONOS
        pintor.paint(painter, scene, 1.0, clip=rect)
    finally:
        painter.end()
    return True if en_memoria else Path(path).is_file()


# ── copiar para pegar en un documento o un chat ──────────────────────────────
#: La letra al doble de su tamaño de pantalla: nítida al pegar en Word, Docs, Notion o un chat aunque
#: se amplíe. Hasta 0,75× las tarjetas siguen con su nombre (11 px) y casi entero; por debajo se
#: recorta o desaparece, y la copia ofrece llevarse sólo lo que se ve.
PEGAR_ESCALA = 2.0
PEGAR_LEGIBLE = 0.75
#: Aire alrededor de lo dibujado, en píxeles de la imagen e igual por los cuatro lados.
PEGAR_MARGEN = 32
#: Lo dibujado se mide en una pasada barata de este lado, con esta holgura (unidades de escena).
_MEDIDA_LADO = 1600
_MEDIDA_HOLGURA = 10.0
#: Lo que cuesta el SVG del portapapeles, en piezas: cada icono de lenguaje va incrustado y pesa
#: como treinta. Por encima del tope (Estructura de TradingTuff: 11 MB y 5 s) sólo va el PNG.
SVG_MAX_PIEZAS = 6_000
SVG_PIEZAS_ICONO = 30
#: Si ni con la caja de `bounds()` se llega a esta escala, medir lo dibujado no salva la letra:
#: se pinta una vez y el recorte fino lo hacen los píxeles (el flujo de chimera: 563 pasos).
_MEDIR_DESDE = 0.5


@dataclass
class Copia:
    """Una imagen lista para pegar: a qué escala salió, si se lee y qué trozo de escena lleva."""
    imagen: object
    escala: float
    legible: bool
    rect: tuple


def _escala_que_cabe(ancho: float, alto: float, margen: float, budget: float, max_side: float) -> float:
    """La mayor escala a la que (ancho, alto), más el margen en píxeles, cabe en el presupuesto."""
    escala = min(math.sqrt(budget / max(1.0, ancho * alto)),
                 (max_side - 2 * margen) / max(1.0, ancho, alto))
    while escala > 1e-3 and (ancho * escala + 2 * margen) * (alto * escala + 2 * margen) > budget:
        escala *= 0.98
    return max(1e-3, escala)


def _caja_no_fondo(image, fondo: int | None) -> tuple[int, int, int, int] | None:
    """(x0, y0, x1, y1) de los píxeles que no son el fondo (sin fondo, los no transparentes).
    Sin numpy o sin nada pintado devuelve None y la imagen se queda como está."""
    try:
        import numpy as np
    except ImportError:
        return None
    ancho, alto = image.width(), image.height()
    filas = np.frombuffer(image.constBits(), dtype=np.uint32,
                          count=image.bytesPerLine() // 4 * alto).reshape(alto, -1)[:, :ancho]
    marcado = (filas >> 24) != 0 if fondo is None else filas != np.uint32(fondo)
    ys = np.flatnonzero(marcado.any(axis=1))
    if not len(ys):
        return None
    xs = np.flatnonzero(marcado[ys[0]:ys[-1] + 1].any(axis=0))
    return int(xs[0]), int(ys[0]), int(xs[-1]) + 1, int(ys[-1]) + 1


def rect_dibujado(scene: Scene, rect: tuple | None = None, zoom: float = 1.0) -> tuple:
    """(x0, y0, x1, y1) de lo que de verdad se pinta a ese zoom, dentro de `rect` si llega.

    `bounds()` reserva el ancho máximo de cada rótulo; esto lo pinta en pequeño y mide los píxeles,
    así la copia no arrastra franjas vacías. Sin numpy o sin nada pintado, se queda con `bounds()`."""
    from PySide6.QtGui import QImage

    x, y, w, h = scene.bounds()
    x0, y0, x1, y1 = x, y, x + w, y + h
    if rect is not None:
        x0, y0, x1, y1 = max(x0, rect[0]), max(y0, rect[1]), min(x1, rect[2]), min(y1, rect[3])
        if x1 <= x0 or y1 <= y0:
            return tuple(rect)
    s = _MEDIDA_LADO / max(1.0, x1 - x0, y1 - y0)
    image = QImage(max(1, math.ceil((x1 - x0) * s)), max(1, math.ceil((y1 - y0) * s)),
                   QImage.Format_ARGB32_Premultiplied)
    if image.isNull():
        return (x0, y0, x1, y1)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    try:
        painter.scale(s, s)
        painter.translate(-x0, -y0)
        ScenePainter().paint(painter, scene, zoom, clip=(x0, y0, x1, y1))
    finally:
        painter.end()
    caja = _caja_no_fondo(image, None)
    if caja is None:
        return (x0, y0, x1, y1)
    a = _MEDIDA_HOLGURA + 1.0 / s
    return (max(x0, x0 + caja[0] / s - a), max(y0, y0 + caja[1] / s - a),
            min(x1, x0 + caja[2] / s + a), min(y1, y0 + caja[3] / s + a))


def imagen_para_pegar(scene: Scene, rect: tuple | None = None, *, escala: float = PEGAR_ESCALA,
                      budget: float = CLIPBOARD_BUDGET, max_side: float = CLIPBOARD_MAX_SIDE,
                      margen: int = PEGAR_MARGEN, background: str | None = None) -> Copia:
    """Lo dibujado (o el trozo `rect`) a `escala` si cabe en el presupuesto, recortado a lo pintado y
    con el mismo aire por los cuatro lados. Lleva sus puntos por pulgada: quien los respeta la pone
    a su tamaño de pantalla y nítida; quien no, la encaja igual."""
    from PySide6.QtGui import QImage

    x, y, w, h = scene.bounds()
    caja = (x, y, x + w, y + h)
    if rect is not None:
        caja = (max(x, rect[0]), max(y, rect[1]), min(x + w, rect[2]), min(y + h, rect[3]))
        if caja[2] <= caja[0] or caja[3] <= caja[1]:
            caja = tuple(rect)
    k = min(escala, _escala_que_cabe(caja[2] - caja[0], caja[3] - caja[1], margen, budget, max_side))
    if k >= _MEDIR_DESDE:
        # Lo dibujado a zoom 1 (sin el ancho reservado de los rótulos) deja ampliar más; si aun así no
        # llega a 1×, el pintor dibujará como a ese zoom y vale la caja de `bounds()`.
        dibujado = rect_dibujado(scene, rect)
        k1 = min(escala, _escala_que_cabe(dibujado[2] - dibujado[0], dibujado[3] - dibujado[1],
                                          margen, budget, max_side))
        if k1 >= PEGAR_LEGIBLE:
            caja, k = dibujado, k1
    ancho, alto = caja[2] - caja[0], caja[3] - caja[1]
    zoom = min(1.0, k)
    fondo = QColor(background or THEME.palette.canvas)
    lienzo = QImage(max(1, math.ceil(ancho * k) + 2 * margen), max(1, math.ceil(alto * k) + 2 * margen),
                    QImage.Format_RGB32)
    if lienzo.isNull():
        return Copia(lienzo, k, False, caja)
    lienzo.setDevicePixelRatio(k / zoom)
    lienzo.fill(fondo)
    painter = QPainter(lienzo)
    try:
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        painter.setRenderHint(QPainter.LosslessImageRendering, True)
        painter.scale(zoom, zoom)
        painter.translate(margen / k - caja[0], margen / k - caja[1])
        ScenePainter().paint(painter, scene, zoom, clip=caja)
    finally:
        painter.end()
    lienzo.setDevicePixelRatio(1.0)

    # Recorte fino a lo pintado y el margen limpio otra vez: la medida barata deja algo de holgura.
    imagen = lienzo
    pintado = _caja_no_fondo(lienzo, fondo.rgb() & 0xFFFFFFFF)
    if pintado is not None and pintado != (margen, margen, lienzo.width() - margen, lienzo.height() - margen):
        px0, py0, px1, py1 = pintado
        imagen = QImage(px1 - px0 + 2 * margen, py1 - py0 + 2 * margen, QImage.Format_RGB32)
        imagen.fill(fondo)
        copia = QPainter(imagen)
        copia.drawImage(margen, margen, lienzo, px0, py0, px1 - px0, py1 - py0)
        copia.end()
    puntos = round(96.0 * k / 0.0254)
    imagen.setDotsPerMeterX(puntos)
    imagen.setDotsPerMeterY(puntos)
    return Copia(imagen, k, k >= PEGAR_LEGIBLE, caja)


def svg_para_pegar(scene: Scene, rect: tuple | None = None, *, titulo: str = "") -> bytes:
    """La misma copia en SVG (letra y líneas nítidas a cualquier tamaño), o b"" si sería enorme."""
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice

    piezas = len(scene.nodes) + len(scene.links) + len(scene.labels)
    piezas += SVG_PIEZAS_ICONO * sum(1 for n in scene.nodes if n.lang)
    if piezas > SVG_MAX_PIEZAS:
        return b""
    datos = QByteArray()
    buffer = QBuffer(datos)
    buffer.open(QIODevice.WriteOnly)
    hecho = render_to_vector(scene, buffer, "svg", titulo=titulo, margin=PEGAR_MARGEN / PEGAR_ESCALA,
                             rect=rect if rect is not None else rect_dibujado(scene))
    buffer.close()
    return bytes(datos.data()) if hecho else b""
