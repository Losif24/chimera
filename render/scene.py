"""scene.py — el dibujo descrito sin dibujarlo: nodos, enlaces y rótulos con coordenadas.

La misma escena sirve para la pantalla, el PNG y el portapapeles; una cuadrícula localiza el nodo bajo el ratón.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum

CELL = 120.0        # lado de la celda de la cuadrícula de localización


def text_width(text: str, size: float, bold: bool = False) -> float:
    """Ancho de un texto estimado por lo alto (sin Qt): pasarse deja aire, quedarse corto recorta."""
    return max(60.0, len(text) * size * (0.80 if bold else 0.62))


def files_text(count: int) -> str:
    """«1 archivo», «13 archivos»."""
    return f"{count} archivo{'s' if count != 1 else ''}"


class NodeShape(str, Enum):
    CARD = "card"           # tarjeta rectangular con etiqueta dentro
    HUB = "hub"             # el nodo central del proyecto
    DOT = "dot"             # un punto de gráfica, sin texto
    MODULE = "module"       # una carpeta entera en la rama por módulos: nombre, cifras y reparto
    BARRA = "barra"         # la zona sensible de una barra/columna de gráfica: no dibuja, sólo responde al ratón


#: Las formas que se tocan y se ocupan como rectángulo (no como círculo).
RECTANGULARES = (NodeShape.CARD, NodeShape.MODULE, NodeShape.BARRA)

#: El camino de una barra interactiva: «barra::<id>». No es un archivo; su ficha vive en `Scene.grupos`.
BARRA_PREFIJO = "barra::"


class Emphasis(str, Enum):
    """El papel de un elemento en la mirada actual (no su color)."""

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
    #: Cuánto importa su nombre cuando no caben todos (negativo = por sus conexiones).
    rank: float = -1.0
    #: Un módulo: qué parte de sus archivos es de cada papel, ((color, fracción), …), para su barra.
    reparto: tuple = ()
    #: Segundo renglón, tenue, dentro de la tarjeta (el «archivo:línea» de un paso del flujo).
    pie: str = ""
    #: Ruta del nodo que lo tapa ("" = ninguno): una carpeta de paso compactada en la Estructura
    #: («core» dentro de «core/analysis»). Existe para buscarla y volar a su caja; no se pinta ni se toca.
    fantasma: str = ""
    #: De lejos, cuando su tarjeta ya no se lee, su nombre sale encima a tamaño de pantalla
    #: (las carpetas de la Estructura; `rank` = cuántos archivos guarda, decide quién gana sitio).
    titulo_lejos: bool = False

    @property
    def left(self) -> float:
        if self.shape in RECTANGULARES:
            return self.x - self.width / 2
        return self.x - self.radius

    @property
    def top(self) -> float:
        if self.shape in RECTANGULARES:
            return self.y - self.height / 2
        return self.y - self.radius

    def hit_radius(self) -> float:
        """Zona sensible al ratón: más grande que el dibujo en los puntos pequeños."""
        if self.shape in RECTANGULARES:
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
    #: Retirada de la punta en un destino redondo (el nudo).
    arrow_inset: float = 0.0
    #: Medio ancho y medio alto de la tarjeta destino: la punta se para en su borde.
    target_half: tuple[float, float] = (0.0, 0.0)
    #: Adorno estructural (el tronco de una carpeta), no una dependencia real.
    decorative: bool = False
    #: Sólo se dibuja encendida (al pasar o elegir): en reposo la representa el haz de su carpeta.
    oculta: bool = False
    #: Opacidad propia en reposo (0 = la de su estilo): un haz la lleva según cuántas agrupa.
    alfa: float = 0.0
    #: Deducida por parecido, no confirmada por el proyecto (`Edge.seguro`): va a trazos.
    probable: bool = False
    #: Trazo propio en grosores (raya, hueco, …) para distinguir clases de flecha; `probable` manda.
    patron: tuple = ()
    #: Rama que se afina y aclara al alejarse (la Estructura): de lejos son cientos y tapan el dibujo.
    adelgaza: bool = False


@dataclass(slots=True)
class Frame:
    """Un rectángulo: contorno de carpeta, barra de gráfica o raya de rejilla."""

    x: float
    y: float
    width: float
    height: float
    color: str
    label: str = ""
    depth: int = 0
    #: Relleno de 0 a 1; cero deja mandar a la profundidad (contornos casi transparentes).
    fill: float = 0.0
    #: Contorno discontinuo: un hueco que espera algo (la carpeta vacía de la rama).
    dashed: bool = False
    #: Sin contorno: una mancha de relleno (el halo del mapa de calor, la zona caliente).
    borde: bool = True
    #: Elipse en vez de rectángulo (halos y aros de la gráfica).
    redondo: bool = False
    #: Radio de las esquinas y opacidad del contorno (0 = la de siempre): el recinto de un dominio
    #: va redondeado como sus tarjetas más su aire y con un borde que se intuye, no que se lee.
    radio: float = 3.0
    trazo: float = 0.0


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
    #: Techo propio del tamaño de letra en unidades de escena, en lugar de `MAX_LABEL_PX` (0 = el general).
    max_size: float = 0.0
    #: Texto libre (títulos, cifras): su ancho crece con la letra en vez de recortarse.
    grow: bool = False
    #: Título de mapa: se lee a cualquier zoom (tamaño de pantalla) y compite por sitio con los demás.
    pantalla: bool = False
    prioridad: float = 0.0
    #: Cuadradito de color delante del título ("" = ninguno): el grupo, cuando las tarjetas llevan su color.
    marca: str = ""
    #: Píxeles de pantalla que se suman a la letra (carpetas muy pobladas: se leen antes desde lejos).
    extra_px: int = 0


@dataclass
class Scene:
    """Un dibujo completo, con su índice espacial."""

    nodes: list[Node] = field(default_factory=list)
    links: list[Link] = field(default_factory=list)
    frames: list[Frame] = field(default_factory=list)
    labels: list[Label] = field(default_factory=list)
    mode: str = ""
    hub: Node | None = None
    #: Dónde se puede soltar un archivo para moverlo: (carpeta relativa, x0, y0, x1, y1).
    zones: list[tuple[str, float, float, float, float]] = field(default_factory=list)
    #: El nombre que no cabe en su tarjeta sale fuera, en una etiqueta; la Estructura lo apaga (son
    #: miles de archivos) y sólo saca el del que se mira.
    nombres_fuera: bool = True
    #: La ficha de cada barra interactiva (id → título, resumen, color y sus archivos más grandes).
    grupos: dict = field(default_factory=dict)

    _by_path: dict[str, Node] = field(default_factory=dict, repr=False)
    _grid: dict[tuple[int, int], list[Node]] = field(default_factory=dict, repr=False)
    _links_by_node: dict[str, list[Link]] = field(default_factory=dict, repr=False)

    # ── construcción ────────────────────────────────────────────────────────
    def add_node(self, node: Node) -> Node:
        self.nodes.append(node)
        self._by_path[node.path] = node
        self.__dict__.pop("_bounds", None)
        return node

    def add_link(self, link: Link) -> Link:
        self.links.append(link)
        self.__dict__.pop("_bounds", None)
        return link

    def index(self) -> Scene:
        """Cuadrícula y adyacencia, una vez al terminar de construir."""
        for cache in ("_bounds", "_luz", "_cajas", "_indices", "_boceto"):
            self.__dict__.pop(cache, None)
        self._grid.clear()
        for node in self.nodes:
            if node.fantasma:
                continue        # lo toca el que lo tapa
            reach = node.hit_radius()
            for cell in _cells(node.x, node.y, reach):
                self._grid.setdefault(cell, []).append(node)
        self._links_by_node.clear()
        # Lo mismo por posición: lo que enciende `spotlight` se pinta sin recorrer la escena entera.
        enlaces_de: dict[str, list[int]] = {}
        for i, link in enumerate(self.links):
            self._links_by_node.setdefault(link.src, []).append(link)
            self._links_by_node.setdefault(link.dst, []).append(link)
            enlaces_de.setdefault(link.src, []).append(i)
            enlaces_de.setdefault(link.dst, []).append(i)
        self.__dict__["_enlaces_de"] = enlaces_de
        self.__dict__["_pos"] = {id(node): i for i, node in enumerate(self.nodes)}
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
            if node.shape in RECTANGULARES:
                inside = (abs(node.x - x) <= node.width / 2
                          and abs(node.y - y) <= node.height / 2)
                if not inside:
                    continue
            elif distance > node.hit_radius():
                continue
            if distance < best_distance:
                best, best_distance = node, distance
        return best

    def zone_at(self, x: float, y: float) -> tuple[str, float, float, float, float] | None:
        """La carpeta más pequeña que contiene el punto (en el mapa de peso van anidadas)."""
        dentro = [z for z in self.zones if z[1] <= x <= z[3] and z[2] <= y <= z[4]]
        return min(dentro, key=lambda z: (z[3] - z[1]) * (z[4] - z[2])) if dentro else None

    def bounds(self) -> tuple[float, float, float, float]:
        """El rectángulo que lo contiene todo: (x, y, ancho, alto).

        Guardado hasta que cambie la escena: encajar lo recorría entero cada vez (75 ms en Qt Creator)."""
        hecho = self.__dict__.get("_bounds")
        if hecho is None:
            hecho = self.__dict__["_bounds"] = self._medir()
        return hecho

    def _medir(self) -> tuple[float, float, float, float]:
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
        # La curva vive dentro de sus puntos de control: un arco que se abomba no se sale del encuadre.
        for link in self.links:
            xs += link.points[0::2]
            ys += link.points[1::2]
        for label in self.labels:
            # Crece hacia el lado de su alineación; la que crece con la letra, con holgura.
            span = (label.max_width or 130.0) * (1.15 if label.grow else 1.0)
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

    def cajas_enlaces(self) -> list[tuple[float, float, float, float]]:
        """La caja de cada enlace por sus puntos de control, en el orden de `links` (medida una vez)."""
        cajas = self.__dict__.get("_cajas")
        if cajas is None or len(cajas) != len(self.links):
            cajas = self.__dict__["_cajas"] = [
                (min(p[0], p[2], p[4], p[6]), min(p[1], p[3], p[5], p[7]),
                 max(p[0], p[2], p[4], p[6]), max(p[1], p[3], p[5], p[7]))
                for p in (link.points for link in self.links)]
        return cajas

    def en_ventana(self, ventana: tuple[float, float, float, float]) -> tuple[list[int] | None, list[int] | None]:
        """(nodos, enlaces) que pueden tocar `ventana`, por índice y en orden; None = recorrer todos.

        Con la ventana sobre casi todo el dibujo (encajado) no se construye nada."""
        x, y, w, h = self.bounds()
        limites = (x, y, x + w, y + h)
        from .indice_espacial import IndiceEspacial, cubre_casi_todo
        if cubre_casi_todo(ventana, limites):
            return None, None
        firma = (len(self.nodes), len(self.links))
        indices = self.__dict__.get("_indices")
        if indices is None or indices[0] != firma:
            nodos = IndiceEspacial([(n.left, n.top, n.left + n.width, n.top + n.height) for n in self.nodes],
                                   limites)
            indices = self.__dict__["_indices"] = (firma, nodos, IndiceEspacial(self.cajas_enlaces(), limites))
        return indices[1].en(ventana), indices[2].en(ventana)

    # ── énfasis ─────────────────────────────────────────────────────────────
    @property
    def luz_gen(self) -> int:
        """Sube cada vez que cambia lo encendido: quien pinta en otro hilo sabe si le cambiaron la escena."""
        return self.__dict__.get("_luz_gen", 0)

    def _recordar_luz(self, foco: str, enlaces: list[int], nodos: list[int]) -> None:
        self.__dict__["_luz"] = ((len(self.nodes), len(self.links)), foco, enlaces, nodos)
        self.__dict__["_luz_gen"] = self.luz_gen + 1

    def luz(self) -> tuple[str, list[int], list[int]] | None:
        """(foco, enlaces encendidos, nodos encendidos o anclados), por índice y en orden, tal como los
        dejó `spotlight`; None si no se sabe (nadie la iluminó o la escena cambió después)."""
        luz = self.__dict__.get("_luz")
        if luz is None or luz[0] != (len(self.nodes), len(self.links)):
            return None
        nodos = luz[3]
        anclados = [i for i in self.__dict__.get("_anclados", ())
                    if i < len(self.nodes) and self.nodes[i].anchored and i not in nodos]
        return luz[1], luz[2], sorted(nodos + anclados) if anclados else nodos

    def anclar(self, path: str) -> None:
        """Marca el nodo anclado (va siempre encendido) y lo recuerda para la capa viva."""
        anclados = []
        for i, node in enumerate(self.nodes):
            node.anchored = bool(path) and node.path == path
            if node.anchored:
                anclados.append(i)
        self.__dict__["_anclados"] = anclados
        self.__dict__["_luz_gen"] = self.luz_gen + 1

    def clear_emphasis(self) -> None:
        for node in self.nodes:
            node.emphasis = Emphasis.NORMAL
        for link in self.links:
            link.emphasis = Emphasis.BACKWARD if link.backward else Emphasis.NORMAL
        self._recordar_luz("", [], [])

    def spotlight(self, path: str | None) -> None:
        """Enciende las conexiones de un archivo y apaga el resto (sólo recorre las suyas)."""
        if not path or path not in self._by_path:
            self.clear_emphasis()
            return
        # Una carpeta de paso no se pinta: se enciende la que la tapa.
        path = self._by_path[path].fantasma or path
        if path not in self._by_path:
            self.clear_emphasis()
            return
        for node in self.nodes:
            node.emphasis = Emphasis.MUTED
        for link in self.links:
            link.emphasis = Emphasis.MUTED

        centre = self._by_path[path]
        centre.emphasis = Emphasis.FOCUS
        encendidos = [centre]
        for link in self._links_by_node.get(path, ()):
            other_path = link.dst if link.src == path else link.src
            outgoing = link.src == path
            link.emphasis = Emphasis.DOWNSTREAM if outgoing else Emphasis.UPSTREAM
            other = self._by_path.get(other_path)
            if other is not None and other.emphasis is Emphasis.MUTED:
                other.emphasis = Emphasis.DOWNSTREAM if outgoing else Emphasis.UPSTREAM
                encendidos.append(other)
        pos = self.__dict__.get("_pos")
        if pos is None or len(pos) != len(self.nodes):
            # Piezas añadidas después de `index()`: las posiciones no valen, el pintor recorre todo.
            self.__dict__.pop("_luz", None)
            self.__dict__["_luz_gen"] = self.luz_gen + 1
            return
        self._recordar_luz(path, sorted(set(self.__dict__.get("_enlaces_de", {}).get(path, ()))),
                           sorted(pos[id(n)] for n in encendidos if id(n) in pos))


def _cells(x: float, y: float, reach: float):
    """Las celdas que toca un círculo, para meterlo en todas."""
    x0, x1 = int((x - reach) // CELL), int((x + reach) // CELL)
    y0, y1 = int((y - reach) // CELL), int((y + reach) // CELL)
    for cx in range(x0, x1 + 1):
        for cy in range(y0, y1 + 1):
            yield (cx, cy)
