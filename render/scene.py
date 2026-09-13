"""
scene.py — el dibujo, descrito sin dibujarlo.

Una escena es una lista de nodos, enlaces y etiquetas con coordenadas y
colores.  No sabe pintar: sabe QUÉ hay y DÓNDE.  Quien pinta es otro, y por eso
la misma escena sirve para la pantalla, para un PNG y para el portapapeles sin
una sola línea repetida.

Ésa fue la duda al pasar la ventana a Qt Quick: la vista anterior se apoyaba en
`QGraphicsView`, que trae de serie el copiar-como-imagen y el exportar a PNG en
dos líneas.  Separando el modelo del pintor eso deja de ser una propiedad del
widget y pasa a ser una propiedad del programa: pintar en pantalla y pintar en
un `QImage` son la misma llamada con otro lienzo detrás.

**La localización.**  Encontrar qué nodo hay bajo el ratón recorriendo la lista
entera es aceptable con cincuenta nodos y no lo es con dos mil, y es una
operación que ocurre en CADA movimiento del ratón.  La escena guarda una
cuadrícula: se mira sólo la celda de debajo del cursor y sus vecinas.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum

CELL = 120.0        # lado de la celda de la cuadrícula de localización


class NodeShape(str, Enum):
    CARD = "card"           # tarjeta rectangular con etiqueta dentro
    HUB = "hub"             # el nodo central del proyecto


class Emphasis(str, Enum):
    """Cómo se está mirando ahora mismo un elemento.

    No es su color: es su PAPEL en la mirada actual.  El mismo nodo es `NORMAL`
    mientras nadie lo toca, `FOCUS` cuando es el elegido y `MUTED` cuando el
    foco está en otro sitio.  Guardarlo como estado en vez de recalcular colores
    permite que encender un archivo sea cambiar un campo y repintar, y no volver
    a construir la escena entera.
    """

    NORMAL = "normal"
    FOCUS = "focus"
    UPSTREAM = "upstream"       # depende de mí
    DOWNSTREAM = "downstream"   # yo dependo de él
    MUTED = "muted"
    BACKWARD = "backward"       # dependencia contra la arquitectura


@dataclass(slots=True)
class Node:
    path: str
    label: str
    x: float
    y: float
    color: str
    shape: NodeShape = NodeShape.CARD
    width: float = 168.0
    height: float = 30.0
    radius: float = 4.0
    group: str = ""
    role: str = ""
    lang: str = ""                  # qué lenguaje habla, para el icono
    detail: str = ""
    emphasis: Emphasis = Emphasis.NORMAL
    anchored: bool = False

    @property
    def left(self) -> float:
        if self.shape is NodeShape.CARD:
            return self.x - self.width / 2
        return self.x - self.radius

    @property
    def top(self) -> float:
        if self.shape is NodeShape.CARD:
            return self.y - self.height / 2
        return self.y - self.radius

    def hit_radius(self) -> float:
        """Cuánto margen se le da al ratón para acertarle.

        Un punto de tres píxeles es imposible de señalar con precisión, así que
        la zona sensible es más grande que el dibujo.  No es una trampa: es que
        lo que el usuario apunta es el NOMBRE, no el punto.
        """
        if self.shape is NodeShape.CARD:
            return max(self.width, self.height) / 2
        if self.shape is NodeShape.HUB:
            return self.radius
        return max(12.0, self.radius * 3)


@dataclass(slots=True)
class Link:
    src: str
    dst: str
    points: tuple[float, ...]       # x0,y0, cx1,cy1, cx2,cy2, x1,y1
    color: str
    width: float = 1.0
    backward: bool = False
    emphasis: Emphasis = Emphasis.NORMAL
    arrow: bool = False
    #: Cuánto se retira la punta de la flecha del centro del nodo destino.
    #: Lo sabe quien COLOCA los nodos, no quien los pinta: el pintor no
    #: tiene por qué conocer el ancho de una tarjeta, y cuando lo tenía
    #: escrito a mano la flecha se clavaba en mitad del texto en cuanto
    #: alguien cambiaba ese ancho.
    arrow_inset: float = 0.0
    #: Adorno estructural (el tronco de una carpeta), no una dependencia real.
    decorative: bool = False


@dataclass(slots=True)
class Frame:
    """Un rectángulo de agrupación: el contorno de una carpeta en el mapa de peso.

    Tiene su propio tipo en vez de reutilizar `Node` con los campos cambiados
    de significado: un rectángulo guardado en algo pensado para un punto o una
    tarjeta funciona hasta que alguien lee el código y se cree la mentira.
    """

    x: float
    y: float
    width: float
    height: float
    color: str
    label: str = ""
    depth: int = 0
    #: Cuánto se rellena, de 0 a 1.  Cero —lo de siempre— deja que mande la
    #: profundidad: un contorno de carpeta del mapa de peso se pinta casi
    #: transparente a propósito, porque lo que importa ahí son las tarjetas de
    #: dentro y el marco sólo las agrupa.  Una BARRA de una gráfica es al
    #: revés: el rectángulo ES el dato, y a un cinco por ciento de opacidad no
    #: se lee como una barra sino como una sombra.
    fill: float = 0.0


@dataclass(slots=True)
class Label:
    text: str
    x: float
    y: float
    color: str
    size: int = 11
    bold: bool = False
    rotation: float = 0.0
    align: str = "left"             # left | center | right
    max_width: float = 0.0
    #: Techo del tamaño de letra, en unidades de escena.  0 = sin techo propio
    #: (sólo manda `MAX_LABEL_PX`).  Es lo que impide que un título crezca al
    #: alejar más de lo que mide el hueco donde vive.
    max_size: float = 0.0


@dataclass
class Scene:
    """Un dibujo completo, con su índice espacial."""

    nodes: list[Node] = field(default_factory=list)
    links: list[Link] = field(default_factory=list)
    frames: list[Frame] = field(default_factory=list)
    labels: list[Label] = field(default_factory=list)
    mode: str = ""
    hub: Node | None = None

    _by_path: dict[str, Node] = field(default_factory=dict, repr=False)
    _grid: dict[tuple[int, int], list[Node]] = field(default_factory=dict,
                                                     repr=False)
    _links_by_node: dict[str, list[Link]] = field(default_factory=dict,
                                                  repr=False)

    # ── construcción ────────────────────────────────────────────────────────
    def add_node(self, node: Node) -> Node:
        self.nodes.append(node)
        self._by_path[node.path] = node
        return node

    def add_link(self, link: Link) -> Link:
        self.links.append(link)
        return link

    def index(self) -> Scene:
        """Prepara la cuadrícula y las listas de adyacencia.

        Se llama una vez al terminar de construir.  A partir de ahí, encender
        las conexiones de un archivo es mirar su lista y no recorrer las
        novecientas aristas del proyecto.
        """
        self._grid.clear()
        for node in self.nodes:
            reach = node.hit_radius()
            for cell in _cells(node.x, node.y, reach):
                self._grid.setdefault(cell, []).append(node)
        self._links_by_node.clear()
        for link in self.links:
            self._links_by_node.setdefault(link.src, []).append(link)
            self._links_by_node.setdefault(link.dst, []).append(link)
        return self

    # ── consulta ────────────────────────────────────────────────────────────
    def node(self, path: str) -> Node | None:
        return self._by_path.get(path)

    def links_of(self, path: str) -> list[Link]:
        return self._links_by_node.get(path, [])

    def at(self, x: float, y: float) -> Node | None:
        """El nodo bajo un punto, mirando sólo la celda que le toca."""
        best: Node | None = None
        best_distance = float("inf")
        for node in self._grid.get((int(x // CELL), int(y // CELL)), ()):
            distance = math.hypot(node.x - x, node.y - y)
            if node.shape is NodeShape.CARD:
                inside = (abs(node.x - x) <= node.width / 2
                          and abs(node.y - y) <= node.height / 2)
                if not inside:
                    continue
            elif distance > node.hit_radius():
                continue
            if distance < best_distance:
                best, best_distance = node, distance
        return best

    def bounds(self) -> tuple[float, float, float, float]:
        """El rectángulo que lo contiene todo: (x, y, ancho, alto).

        Medirlo a ojo con un margen simétrico tiene dos formas de salir mal, y
        las dos se ven: si se queda corto, el dibujo se corta al exportarlo;
        si se pasa, la imagen sale con un marco negro enorme y la vista se
        abre alejada de más.
        """
        if not self.nodes and not self.frames and self.hub is None:
            return (0.0, 0.0, 1.0, 1.0)
        xs: list[float] = []
        ys: list[float] = []
        for node in self.nodes:
            xs += [node.x - node.width / 2, node.x + node.width / 2]
            ys += [node.y - node.height / 2, node.y + node.height / 2]
        if self.hub is not None:
            radius = self.hub.radius + 8
            xs += [self.hub.x - radius, self.hub.x + radius]
            ys += [self.hub.y - radius, self.hub.y + radius]
        for frame in self.frames:
            xs += [frame.x, frame.x + frame.width]
            ys += [frame.y, frame.y + frame.height]
        for label in self.labels:
            # Una etiqueta crece hacia UN lado, el que diga su alineación, y
            # además puede ir girada.  Reservarle sitio a los dos lados metía
            # en la caja mil quinientos píxeles de nada a la izquierda del mapa
            # de peso, y la vista se abría con el dibujo en una esquina.
            span = label.max_width or 130.0
            angle = math.radians(label.rotation)
            dx, dy = math.cos(angle) * span, math.sin(angle) * span
            if label.align == "right":
                corners = [(label.x - dx, label.y - dy), (label.x, label.y)]
            elif label.align == "center":
                corners = [(label.x - dx / 2, label.y - dy / 2),
                           (label.x + dx / 2, label.y + dy / 2)]
            else:
                corners = [(label.x, label.y), (label.x + dx, label.y + dy)]
            for cx, cy in corners:
                xs.append(cx)
                ys += [cy - 16, cy + 16]
        left, right = min(xs), max(xs)
        top, bottom = min(ys), max(ys)
        return (left, top, max(1.0, right - left), max(1.0, bottom - top))

    # ── énfasis ─────────────────────────────────────────────────────────────
    def clear_emphasis(self) -> None:
        for node in self.nodes:
            node.emphasis = Emphasis.NORMAL
        for link in self.links:
            link.emphasis = (Emphasis.BACKWARD if link.backward
                             else Emphasis.NORMAL)

    def spotlight(self, path: str | None) -> None:
        """Enciende las conexiones de un archivo y apaga el resto.

        Recorre las aristas del nodo, no todas: con novecientas conexiones y el
        ratón moviéndose, la diferencia entre mirar quince y mirar novecientas
        es la diferencia entre que responda y que se arrastre.
        """
        if not path or path not in self._by_path:
            self.clear_emphasis()
            return
        for node in self.nodes:
            node.emphasis = Emphasis.MUTED
        for link in self.links:
            link.emphasis = Emphasis.MUTED

        centre = self._by_path[path]
        centre.emphasis = Emphasis.FOCUS
        for link in self._links_by_node.get(path, ()):
            other_path = link.dst if link.src == path else link.src
            outgoing = link.src == path
            link.emphasis = (Emphasis.DOWNSTREAM if outgoing
                             else Emphasis.UPSTREAM)
            other = self._by_path.get(other_path)
            if other is not None and other.emphasis is Emphasis.MUTED:
                other.emphasis = (Emphasis.DOWNSTREAM if outgoing
                                  else Emphasis.UPSTREAM)


def _cells(x: float, y: float, reach: float):
    """Las celdas que toca un círculo, para meterlo en todas."""
    x0, x1 = int((x - reach) // CELL), int((x + reach) // CELL)
    y0, y1 = int((y - reach) // CELL), int((y + reach) // CELL)
    for cx in range(x0, x1 + 1):
        for cy in range(y0, y1 + 1):
            yield (cx, cy)
