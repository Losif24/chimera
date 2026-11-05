"""layout.py — dónde va cada cosa, en matemáticas puras sin Qt; cada vista contesta UNA pregunta.

RAMA ¿cómo se organiza y qué se sale de su carpeta? · CAPAS ¿se respeta la arquitectura?
VECINDARIO ¿qué toco si cambio esto? · PESO ¿dónde está el volumen del proyecto?
"""
from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass

from ..core.analysis import ProjectView
from ..core.model import FolderNode
from .legibilidad import extra_px
from .scene import (Emphasis, Frame, Label, Link, Node, NodeShape, Scene,
                    files_text, text_width)
from .theme import THEME, ROLE_COLORS, domain_color, domain_of

CARD_W, CARD_H = 172.0, 30.0
VACIA_PISTA = "vacía"
VACIA_MAX_W = 360.0
CARD_HALF = (CARD_W / 2, CARD_H / 2)


class ColorScheme:
    """Cómo se elige el color de un nodo: el mismo criterio en las cuatro vistas y la leyenda."""

    def __init__(self, view: ProjectView, by_role: bool = True):
        self.view = view
        self.by_role = by_role

    def of(self, path: str) -> str:
        row = self.view.by_path.get(path)
        if row is None:
            return THEME.palette.ink_faint
        if self.by_role:
            return ROLE_COLORS.get(row.role, THEME.palette.ink_faint)
        return self.group(row.layer, self.view.layer_order)

    def group(self, name: str, order: Iterable[str]) -> str:
        """El color de dominio de una carpeta o capa (core azul, ui cian…); sin dominio, por turno."""
        names = tuple(order)
        indices = self.__dict__.get("_indices")
        if indices is None or indices[0] != names:
            indices = self.__dict__["_indices"] = (names, {n: i for i, n in enumerate(names)})
        return domain_color(name, indices[1].get(name, 0))


# ── 1 · el mapa conceptual ───────────────────────────────────────────────────
ORBIT_GAP = 10.0           # entre tarjetas dentro del bloque de una carpeta
ORBIT_BLOCK_GAP = 60.0     # entre el bloque de una carpeta y el siguiente
ORBIT_HUB_GAP = 90.0       # aire mínimo entre el nudo y el bloque más cercano
HUB_RADIUS = 62.0          # el nudo del arranque, en el centro
#: Hasta cuántas carpetas caben en un solo anillo; más, en anillos concéntricos.
RING_MAX_BLOCKS = 8
#: A partir de cuántas dependencias entre carpetas la rama las dibuja en haces, y su grosor máximo.
AGRUPAR_DESDE = 1500
HAZ_MAX = 1.6
#: Haces que se dibujan en reposo: los más gruesos hacia delante y hacia atrás.
HACES_MAX = 220
HACES_ATRAS_MAX = 40
#: Hasta cuántas carpetas se dibuja el tronco del arranque a cada una.
TRONCOS_MAX = 40
#: El fondo de cada carpeta (y su aire) sólo hasta este número de carpetas: con cientos es ruido.
FONDOS_MAX = 120
FONDO_PAD = 12.0
#: Cuántas carpetas, como mucho, llevan el rótulo en claro (las más pobladas).
PRINCIPALES = 12
#: Jerarquía de tarjetas por conexiones: lo de fuera, el 20 % más enlazado y el 5 % de arriba.
ALTO_FUERA, ALTO_MEDIO, ALTO_CLAVE = 24.0, 38.0, 46.0
#: El recinto de un dominio: radio de tarjeta (5) más su aire, y un borde que se intuye.
RECINTO_RADIO = 5.0 + FONDO_PAD
RECINTO_RELLENO, RECINTO_TRAZO = 0.10, 0.34
#: Las de dentro de una carpeta (secundarias) y las que cruzan de dominio (principales).
GROSOR_DENTRO, GROSOR_CRUCE = 0.7, 1.35


def concept_map(view: ProjectView, painter: ColorScheme, vacias: Iterable[str] | None = None) -> Scene:
    """El arranque en el centro y una carpeta por bloque alrededor; lo que cruza de carpeta se enciende.

    `vacias`: carpetas sin archivos (recién creadas), que salen como bloques vacíos donde soltar archivos."""
    scene = Scene(mode="rama")
    files = view.files
    if not files:
        return scene.index()

    entry = view.entry or max(files, key=lambda f: len(view.graph.depends_on(f.path)))
    root_path = entry.path

    folders: dict[str, list] = {}
    for row in files:
        if row.path == root_path:
            continue
        folders.setdefault(row.folder, []).append(row)
    order = sorted(folders)
    # Los colores salen del orden de las carpetas con código: una vacía nueva no se los cambia a las demás.
    huecas = sorted(set(vacias or ()) - set(folders))

    alto = _altos(view, files)
    blocks = []
    filas: dict[str, list[float]] = {}
    for name in order + huecas:
        # Las más enlazadas primero (arriba a la izquierda) y, a igualdad, por ruta.
        members = sorted(folders.get(name, []), key=lambda f: (-alto[f.path], f.path))
        cols = max(1, round(math.sqrt(len(members))))
        rows = max(1, math.ceil(len(members) / cols))
        filas[name] = [max(alto[f.path] for f in members[r * cols:(r + 1) * cols]) if members else CARD_H
                       for r in range(rows)]
        width = cols * CARD_W + (cols - 1) * ORBIT_GAP
        height = sum(filas[name]) + (rows - 1) * ORBIT_GAP
        if not members:
            # Vacía: tan ancha como su ruta y alta como dos tarjetas, para soltar sin apuntar.
            width = min(VACIA_MAX_W, max(CARD_W, text_width(name.upper(), THEME.typography.small, True)))
            height = 2 * CARD_H + ORBIT_GAP
        # El círculo del bloque incluye su título arriba o abajo, para que ningún vecino lo pise.
        bubble = math.hypot(width, height + 106.0) / 2 + ORBIT_BLOCK_GAP / 6
        blocks.append((name, members, cols, width, height, bubble))

    sitios = _en_anillo(blocks) if len(blocks) <= RING_MAX_BLOCKS else _en_anillos(blocks)
    # Jerarquía de rótulos: con muchas carpetas, las más pobladas (una docena) se leen primero, en claro.
    tamanos = sorted((len(b[1]) for b in blocks), reverse=True)
    principal = tamanos[min(PRINCIPALES, len(tamanos) // 10) - 1] if len(blocks) > 12 else None
    centros: dict[str, tuple[float, float, float, float]] = {}
    for (name, members, cols, width, height, bubble), (cx, cy) in zip(blocks, sitios):
        centros[name] = (cx, cy, width / 2, height / 2)
        colour = painter.group(name, order) if members else THEME.palette.ink_faint
        left, top = cx - width / 2, cy - height / 2
        if not members:
            scene.frames.append(Frame(x=left, y=top, width=width, height=height,
                                      color=THEME.palette.ink_faint, label=name, fill=0.04, dashed=True))
            scene.labels.append(Label(
                text=VACIA_PISTA, x=cx, y=cy, color=THEME.palette.ink_faint,
                size=THEME.typography.tiny, align="center", max_width=width - 12, grow=True))
        elif len(blocks) <= FONDOS_MAX:
            # El recinto del dominio, teñido de su color: se ve dónde acaba uno sin leer el rótulo.
            scene.frames.append(Frame(
                x=left - FONDO_PAD, y=top - FONDO_PAD, width=width + 2 * FONDO_PAD,
                height=height + 2 * FONDO_PAD, color=colour, label=name, fill=RECINTO_RELLENO,
                radio=RECINTO_RADIO, trazo=RECINTO_TRAZO))
        # El título se aleja del centro: arriba en la mitad de arriba, abajo en la de abajo.
        label_y = top - 30 if cy < 0 else top + height + 30
        scene.labels.append(_titulo_carpeta(name, cx, label_y, colour, painter, width, not members,
                                            float(len(members)),
                                            principal is not None and len(members) >= principal))
        scene.zones.append((name, left - 18, top - 48, left + width + 18, top + height + 48))

        y_fila = [top + sum(filas[name][:r]) + r * ORBIT_GAP for r in range(len(filas[name]))]
        for i, row in enumerate(members):
            r, col = divmod(i, cols)
            h = alto[row.path]
            scene.add_node(Node(
                path=row.path, label=view.nombre(row.path),
                x=left + col * (CARD_W + ORBIT_GAP) + CARD_W / 2,
                y=y_fila[r] + filas[name][r] / 2,
                color=painter.of(row.path) if painter.by_role else colour, shape=NodeShape.CARD,
                width=CARD_W, height=h, group=name, role=row.role.value,
                detail=f"{row.lines} líneas", rank=_rango(h, view, row.path)))

        # El tronco del arranque a cada carpeta: con cientos de carpetas era un erizo de radios.
        if len(blocks) <= TRONCOS_MAX:
            trunk = _orbit_link(0.0, 0.0, cx, cy, root_path, "", False, 0.0)
            trunk.decorative = True
            scene.add_link(trunk)

    scene.hub = Node(
        path=root_path, label=entry.name, x=0.0, y=0.0,
        color=THEME.palette.accent, shape=NodeShape.HUB, radius=HUB_RADIUS,
        lang=entry.lang, detail=f"{entry.lines} líneas")

    # Una pasada para contar los cruces (la tinta depende de cuántos son) y otra para dibujar.
    nodo = scene._by_path.get
    pares = []
    cruzan = 0
    for src, dst in view.simple_edges:
        if src == root_path or dst == root_path:
            continue
        a, b = nodo(src), nodo(dst)
        if a is None or b is None:
            continue
        pares.append((src, dst, a, b))
        cruzan += a.group != b.group
    tinta_cruce = _tinta_por_cantidad(cruzan)
    # Con miles de cruces, en reposo va un haz por par de carpetas y la arista de cada archivo
    # sólo sale al encenderlo: en Qt Creator el 3 % hacia atrás, en rojo, tapaba el 97 % sano.
    agrupar = cruzan > AGRUPAR_DESDE
    haces: dict[tuple[str, str, bool], int] = {}
    for src, dst, a, b in pares:
        atras = view.is_backward(src, dst)
        if agrupar and a.group != b.group:
            clave = (a.group, b.group, atras)
            haces[clave] = haces.get(clave, 0) + 1
        if atras:
            link = _card_link(a, b, True)
        elif a.group != b.group:
            # Principal: cruza de dominio, más gruesa y más clara que las de dentro.
            link = _orbit_link(a.x, a.y, b.x, b.y, src, dst, False, 0.35, half=(b.width / 2, b.height / 2))
            link.color = tinta_cruce
            link.width = GROSOR_CRUCE
        else:
            link = _card_link(a, b, False)
            link.decorative = True
            link.width = GROSOR_DENTRO
        # Agrupando, en reposo tampoco van las de dentro de cada carpeta: decenas de miles de adornos.
        link.oculta = agrupar and (a.group != b.group or link.decorative)
        scene.add_link(link)
    # Sólo las arterias: con 939 carpetas (Qt Creator) salían 3.600 haces, otra maraña.
    adelante = sorted((c for c in haces.items() if not c[0][2]), key=lambda c: (-c[1], c[0]))[:HACES_MAX]
    atras_ = sorted((c for c in haces.items() if c[0][2]), key=lambda c: (-c[1], c[0]))[:HACES_ATRAS_MAX]
    tope = max((c for _, c in adelante + atras_), default=1)
    for (origen, destino, atras), cuantas in sorted(adelante + atras_):
        x0, y0, _, _ = centros[origen]
        x1, y1, mw, mh = centros[destino]
        haz = _orbit_link(x0, y0, x1, y1, "", "", atras, 0.35, half=(mw, mh))
        # Hilos, no brochazos: cuántas agrupa va sobre todo en la opacidad. Sin punta: la
        # dirección se lee al encender un archivo, y cien puntas en reposo eran cien manchas.
        t = math.log1p(cuantas) / math.log1p(tope)
        haz.width = min(HAZ_MAX, 0.7 + 0.9 * t)
        haz.alfa = (0.14 + 0.31 * t) if atras else (0.08 + 0.40 * t)
        haz.color = THEME.palette.danger if atras else THEME.palette.ink
        haz.arrow = False
        scene.add_link(haz)

    # Lo que el arranque pone en marcha: en blanco, es por donde se empieza a leer.
    for other in sorted(view.graph.depends_on(root_path)):
        node = scene.node(other)
        if node is None:
            continue
        backward = view.is_backward(root_path, other)
        link = _orbit_link(0.0, 0.0, node.x, node.y, root_path, other, backward, 0.0,
                           half=CARD_HALF)
        if not backward:
            link.color = THEME.palette.accent
        scene.add_link(link)
    for other in sorted(view.graph.used_by(root_path)):
        node = scene.node(other)
        if node is None:
            continue
        scene.add_link(_orbit_link(node.x, node.y, 0.0, 0.0, other, root_path,
                                   view.is_backward(other, root_path), 0.0,
                                   inset=HUB_RADIUS + 4))

    return _mutuas(_adelgazar_atras(scene)).index()


def _altos(view: ProjectView, files: list) -> dict[str, float]:
    """Alto de cada tarjeta según sus conexiones: lo que más se usa abulta más (y se lee antes)."""
    grados = {f.path: len(view.graph.depends_on(f.path)) + len(view.graph.used_by(f.path)) for f in files}
    orden = sorted(grados.values())
    medio = orden[int(len(orden) * 0.80)] if orden else 0
    clave = orden[min(len(orden) - 1, int(len(orden) * 0.95))] if orden else 0
    altos = {}
    for f in files:
        g = grados[f.path]
        if domain_of(f.folder) == "external":
            altos[f.path] = ALTO_FUERA
        elif g >= max(4, clave):
            altos[f.path] = ALTO_CLAVE
        elif g >= max(2, medio):
            altos[f.path] = ALTO_MEDIO
        else:
            altos[f.path] = CARD_H
    return altos


def _rango(alto: float, view: ProjectView, path: str) -> float:
    """Quién gana sitio para su nombre: primero su escalón y, dentro, sus conexiones."""
    grado = len(view.graph.depends_on(path)) + len(view.graph.used_by(path))
    return {ALTO_CLAVE: 2000.0, ALTO_MEDIO: 1000.0}.get(alto, 0.0) + grado


#: Separación de las dos curvas de un par que se usa en los dos sentidos.
MUTUA_SEP = 16.0


def _mutuas(scene: Scene) -> Scene:
    """A y B que se usan entre sí: cada sentido se curva hacia su izquierda; dos arcos con su punta."""
    pares = {(link.src, link.dst) for link in scene.links if link.src and link.dst and not link.decorative}
    for link in scene.links:
        if not link.src or link.decorative or (link.dst, link.src) not in pares:
            continue
        x0, y0, cx1, cy1, cx2, cy2, x1, y1 = link.points
        largo = math.hypot(x1 - x0, y1 - y0)
        if largo < 1.0:
            continue
        nx, ny = -(y1 - y0) / largo * MUTUA_SEP, (x1 - x0) / largo * MUTUA_SEP
        link.points = (x0, y0, cx1 + nx, cy1 + ny, cx2 + nx, cy2 + ny, x1, y1)
    return scene


def _en_anillo(blocks: list[tuple]) -> list[tuple[float, float]]:
    """Pocos bloques: un anillo, el primero centrado arriba, cada uno tan cerca del nudo como permite su lado."""
    ring = sum(b[5] * 2 for b in blocks) / (2 * math.pi)
    angle = -math.pi / 2 - (blocks[0][5] * 2 / ring) / 2 if blocks else 0.0
    sitios = []
    for _, _, _, width, height, bubble in blocks:
        span = (bubble * 2) / ring
        centre_angle = angle + span / 2
        angle += span
        c, s = math.cos(centre_angle), math.sin(centre_angle)
        reach = abs(c) * width / 2 + abs(s) * height / 2
        radius = max(ring, HUB_RADIUS + ORBIT_HUB_GAP + reach)
        sitios.append((c * radius, s * radius))
    return sitios


def _en_anillos(blocks: list[tuple]) -> list[tuple[float, float]]:
    """Muchos bloques: anillos concéntricos, los grandes dentro; un solo anillo dejaba el centro vacío y el mapa sin caber."""
    orden = sorted(range(len(blocks)), key=lambda i: (-blocks[i][5], blocks[i][0]))
    sitios: list[tuple[float, float]] = [(0.0, 0.0)] * len(blocks)
    borde = HUB_RADIUS + ORBIT_HUB_GAP * 0.6
    i = 0
    while i < len(orden):
        grande = blocks[orden[i]][5]
        radio = borde + grande
        # Un 8 % de holgura: la cuerda entre dos vecinos es algo más corta que el arco que se les reparte.
        capacidad = 2 * math.pi * radio * 0.92
        anillo: list[int] = []
        usado = 0.0
        while i < len(orden) and (not anillo or usado + 2 * blocks[orden[i]][5] <= capacidad):
            anillo.append(orden[i])
            usado += 2 * blocks[orden[i]][5]
            i += 1
        extra = max(0.0, 2 * math.pi * radio - usado) / len(anillo)
        angulo = -math.pi / 2 - (2 * blocks[anillo[0]][5] + extra) / radio / 2
        for j in anillo:
            paso = (2 * blocks[j][5] + extra) / radio
            centro = angulo + paso / 2
            angulo += paso
            sitios[j] = (math.cos(centro) * radio, math.sin(centro) * radio)
        borde = radio + grande
    return sitios


def _titulo_carpeta(name: str, x: float, y: float, colour: str, painter: ColorScheme,
                    ancho: float, crece: bool, prioridad: float, principal: bool = False) -> Label:
    """El rótulo de una carpeta en un mapa: su ruta tal cual, en gris y sin negrita (en claro y un
    punto mayor si es de las principales).

    En mayúsculas, en negrita y de un color por carpeta, cien rótulos gritaban a la vez. El color
    del grupo queda en un cuadradito, y sólo si las tarjetas lo llevan (sin «colorear por papel»)."""
    # Más archivos, más letra y más contraste: desde lejos se distingue la carpeta grande de la pequeña.
    miembros = prioridad - 1000 if prioridad >= 1000 else prioridad
    return Label(text=name or "(raíz)", x=x, y=y, color=THEME.palette.ink if principal or miembros >= 4 else THEME.palette.ink_dim,
                 size=THEME.typography.body if principal else THEME.typography.small,
                 align="center", max_width=ancho, grow=crece,
                 pantalla=True, prioridad=prioridad, marca="" if painter.by_role else colour,
                 extra_px=extra_px(miembros))


def _tinta_por_cantidad(n: int) -> str:
    """Blanco hasta ~30 aristas y un gris cada vez más hondo hasta 500: mil blancas son una maraña."""
    if n <= 30:
        return THEME.palette.accent
    t = min(1.0, math.log(n / 30) / math.log(500 / 30))
    nivel = round(255 - (255 - 0x3A) * t)
    return f"#{nivel:02X}{nivel:02X}{nivel:02X}"


def _orbit_link(x0: float, y0: float, x1: float, y1: float, src: str, dst: str,
                backward: bool, bow: float, *, inset: float = 0.0,
                half: tuple[float, float] = (0.0, 0.0)) -> Link:
    """Recta si `bow` es cero; si no, curva hacia el centro (cruzar de carpeta se ve antes de leer)."""
    if bow:
        cx1, cy1 = x0 - x0 * bow, y0 - y0 * bow
        cx2, cy2 = x1 - x1 * bow, y1 - y1 * bow
    else:
        # Controles a 1/3 y 2/3: sobre el destino, la punta no sabría hacia dónde mira.
        cx1, cy1 = x0 + (x1 - x0) / 3, y0 + (y1 - y0) / 3
        cx2, cy2 = x0 + (x1 - x0) * 2 / 3, y0 + (y1 - y0) * 2 / 3
    return Link(
        src=src, dst=dst, points=(x0, y0, cx1, cy1, cx2, cy2, x1, y1),
        color=THEME.palette.danger if backward else THEME.palette.muted,
        width=1.1 if backward else 1.0, backward=backward, arrow=True,
        arrow_inset=inset, target_half=half)


# ── 2 · capas ───────────────────────────────────────────────────────────────
#: Tarjetas en alto antes de doblar la columna bajo la misma etiqueta (por omisión).
COLUMN_ROWS = 26
COLUMN_GAP_X = 130.0
STRIP_GAP = 18.0
#: Topes de tarjetas por columna que se prueban al maquetar a medida.
_TOPES = (80, 60, 44, 34, 26, 20, 16, 12, 10, 8, 6)
#: Cada banda de más tiene que ganar al menos esto de zoom: un proyecto pequeño se queda en una fila.
_PREMIO_BANDA = 0.93


@dataclass(frozen=True)
class _Cabecera:
    """Título y cuenta encima de cada columna, medidos para el zoom al que se van a ver."""

    title_size: float
    count_size: float
    title_y: float
    count_y: float
    head: float                     # alto que ocupan encima de la banda
    gap: float                      # de una banda a la siguiente


#: La de siempre (PNG, una sola fila): renglones a -66 y -36, sin techo de letra propio.
_CABECERA_FIJA = _Cabecera(0.0, 0.0, -66.0, -36.0, 80.0, 110.0)


def _cabecera(zoom: float) -> _Cabecera:
    """La cabecera para ese zoom: el título se ve a 11 px en pantalla y nunca toca la banda de encima."""
    title = max(13.0, min(64.0, 11.0 / zoom))
    count = max(10.0, min(48.0, 10.0 / zoom))
    count_y = -(21.0 + count * 0.65)
    title_y = count_y - (count * 0.65 + title * 0.65 + 4.0)
    head = -title_y + title * 0.65
    return _Cabecera(title, count, title_y, count_y, head, head + 10.0)


def _columna(n: int, tope: int) -> tuple[int, int, float, float]:
    """(tiras, filas por tira, ancho, alto) de una capa de `n` archivos con ese tope de filas."""
    strips = math.ceil(n / tope)
    rows_each = math.ceil(n / strips)
    return (strips, rows_each, strips * CARD_W + (strips - 1) * STRIP_GAP,
            rows_each * (CARD_H + 12) - 12)


def _bandas(columnas: list[tuple], objetivo: float) -> list[list[int]]:
    """Reparte las columnas en bandas, en orden, como renglones de texto de ese ancho."""
    bandas: list[list[int]] = [[]]
    ancho = 0.0
    for i, (_, _, w, _) in enumerate(columnas):
        if bandas[-1] and ancho + COLUMN_GAP_X + w > objetivo + 1.0:
            bandas.append([])
            ancho = 0.0
        ancho = w if not bandas[-1] else ancho + COLUMN_GAP_X + w
        bandas[-1].append(i)
    return bandas


def _medidas(columnas: list[tuple], bandas: list[list[int]], cab: _Cabecera) -> tuple[float, float]:
    """Ancho y alto de la escena con ese reparto y esa cabecera."""
    ancho = max(sum(columnas[i][2] for i in b) + COLUMN_GAP_X * (len(b) - 1) for b in bandas)
    alto = cab.head + sum(max(columnas[i][3] for i in b) for b in bandas) + cab.gap * (len(bandas) - 1)
    return ancho, alto


def _plan_capas(tamaños: list[int], size: tuple[float, float] | None
                ) -> tuple[int, list[list[int]], _Cabecera]:
    """Tope de filas, bandas y cabecera que dejan el dibujo más grande en el lienzo (sin lienzo, una fila)."""
    if size is None or not tamaños:
        return COLUMN_ROWS, [list(range(len(tamaños)))], _CABECERA_FIJA
    mejor, plan = -1.0, (COLUMN_ROWS, [list(range(len(tamaños)))], _CABECERA_FIJA)
    for tope in _TOPES:
        columnas = [_columna(n, tope) for n in tamaños]
        total = sum(c[2] for c in columnas) + COLUMN_GAP_X * (len(columnas) - 1)
        vistas: set[tuple] = set()
        for k in range(1, len(columnas) + 1):
            bandas = _bandas(columnas, total / k)
            firma = tuple(len(b) for b in bandas)
            if firma in vistas:
                continue
            vistas.add(firma)
            # Dos pasadas: el zoom decide la cabecera y la cabecera mueve un poco el zoom.
            ancho, alto = _medidas(columnas, bandas, _CABECERA_FIJA)
            cab = _cabecera(min(size[0] / ancho, size[1] / alto))
            ancho, alto = _medidas(columnas, bandas, cab)
            zoom = min(size[0] / ancho, size[1] / alto)
            nota = zoom * _PREMIO_BANDA ** (len(bandas) - 1)
            if nota > mejor * 1.03:
                mejor, plan = nota, (tope, bandas, _cabecera(zoom))
    return plan


def layers(view: ProjectView, painter: ColorScheme, only_backward: bool = False,
           size: tuple[float, float] | None = None) -> Scene:
    """Una columna por capa, de cimiento a cúspide; a medida del lienzo, las capas se parten en bandas."""
    scene = Scene(mode="capas")
    order = view.layer_order
    columns: dict[str, list] = {name: [] for name in order}
    for row in view.files:
        columns.setdefault(row.layer, []).append(row)

    presentes = [name for name in order if columns.get(name)]
    tope, bandas, cab = _plan_capas([len(columns[name]) for name in presentes], size)
    # El título puede asomar al hueco entre columnas: cada vecino se queda con menos de la mitad.
    holgura = 0.0 if size is None else COLUMN_GAP_X * 0.9

    top = 0.0
    for banda in bandas:
        x = 0.0
        alto = 0.0
        for i in banda:
            name = presentes[i]
            members = sorted(columns[name], key=lambda f: f.path)
            colour = painter.group(name, order)
            strips, rows_each, column_width, column_height = _columna(len(members), tope)
            band = (strips - 1) * (CARD_W + STRIP_GAP)
            alto = max(alto, column_height)

            if len(presentes) <= FONDOS_MAX:
                # El carril de la capa, teñido de su dominio, con su cabecera dentro.
                scene.frames.append(Frame(
                    x=x - CARD_W / 2 - FONDO_PAD, y=top - cab.head - 4.0,
                    width=band + CARD_W + 2 * FONDO_PAD,
                    height=cab.head + 4.0 + column_height - CARD_H / 2 + FONDO_PAD,
                    color=colour, label=name, fill=RECINTO_RELLENO,
                    radio=RECINTO_RADIO, trazo=RECINTO_TRAZO))
            titulo = _titulo_carpeta(name, x + band / 2, top + cab.title_y, colour, painter,
                                     column_width + holgura, False, 1000.0 + len(members))
            titulo.size, titulo.max_size = THEME.typography.medium, cab.title_size
            scene.labels.append(titulo)
            scene.labels.append(Label(
                text=files_text(len(members)), x=x + band / 2, y=top + cab.count_y,
                color=THEME.palette.ink_faint, size=THEME.typography.tiny,
                align="center", max_width=column_width + holgura, max_size=cab.count_size,
                pantalla=True, prioridad=float(len(members))))

            for index, row in enumerate(members):
                strip, slot = divmod(index, rows_each)
                scene.add_node(Node(
                    path=row.path, label=view.nombre(row.path),
                    x=x + strip * (CARD_W + STRIP_GAP), y=top + slot * (CARD_H + 12),
                    color=painter.of(row.path), shape=NodeShape.CARD,
                    width=CARD_W, height=CARD_H, group=name, role=row.role.value,
                    detail=f"{row.lines} líneas",
                    rank=float(len(view.graph.depends_on(row.path)) + len(view.graph.used_by(row.path)))))
            x += band + CARD_W + COLUMN_GAP_X
        top += alto + cab.gap

    # Con decenas de miles, las que van en el sentido de las capas esperan a que se encienda su archivo:
    # la pregunta de esta vista es lo rojo, y 60.000 grises en reposo sólo la tapaban (y costaban 1 s pintarlas).
    ocultar = len(view.simple_edges) > CAPAS_OCULTAR_DESDE
    for src, dst in view.simple_edges:
        backward = view.is_backward(src, dst)
        if only_backward and not backward:
            continue
        a, b = scene.node(src), scene.node(dst)
        if a is None or b is None:
            continue
        link = _card_link(a, b, backward)
        link.oculta = ocultar and not backward
        if a.group == b.group and not backward:
            # Dentro de la misma capa: secundaria, fina y casi transparente hasta que se elige.
            link.width, link.alfa = GROSOR_DENTRO, 0.10
        scene.add_link(link)
    return _mutuas(_adelgazar_atras(scene)).index()


#: Desde cuántas dependencias las de Capas que respetan la arquitectura sólo salen al encenderse.
CAPAS_OCULTAR_DESDE = 4000


#: A partir de cuántas dependencias hacia atrás se afinan: cientos a 2,5 px son una mancha roja.
ATRAS_MUCHAS = 60


def _adelgazar_atras(scene: Scene) -> Scene:
    """Con muchas dependencias hacia atrás, a trazo fino: siguen en rojo y se distinguen una a una."""
    atras = [link for link in scene.links if link.backward and link.src]   # los haces no: su grosor dice cuántas
    if len(atras) > ATRAS_MUCHAS:
        for link in atras:
            link.width = 0.8
    return scene


def _card_link(a: Node, b: Node, backward: bool) -> Link:
    """De tarjeta a tarjeta; en la misma columna, un arco por la izquierda en vez de atravesarlas."""
    colour = THEME.palette.danger if backward else THEME.palette.muted
    width = 1.8 if backward else 1.0
    if abs(b.x - a.x) < 1.0:
        x0, x1 = a.x - a.width / 2, b.x - b.width / 2
        bulge = min(90.0, 22.0 + abs(b.y - a.y) * 0.22)
        return Link(src=a.path, dst=b.path,
                    points=(x0, a.y, x0 - bulge, a.y, x1 - bulge, b.y, x1, b.y),
                    color=colour, width=width, backward=backward, arrow=True, arrow_inset=3.0)
    dx = (b.x - a.x) * 0.45
    return Link(
        src=a.path, dst=b.path,
        points=(a.x, a.y, a.x + dx, a.y, b.x - dx, b.y, b.x, b.y),
        color=colour, width=width, backward=backward, arrow=True,
        target_half=(b.width / 2, b.height / 2))


# ── 3 · vecindario ──────────────────────────────────────────────────────────
COL_GAP = 92.0
ROW_GAP = 12.0
#: A partir de aquí una columna se parte en dos, para no perder de vista el centro.
MAX_ROWS = 16
#: Separación vertical de los renglones de rótulo: dos a esta distancia no se tocan ni al tamaño máximo.
LINE = 32.0
#: Entre renglones de un mismo párrafo del título.
PARA_LINE_V = 20.0


#: Topes de tarjetas por columna que se prueban cuando el vecindario se maqueta a medida.
_TOPES_VECINOS = (16, 24, 32, 48, 64, 96, 128, 192)


def _tope_vecinos(arriba: list[list[str]], abajo: list[list[str]],
                  size: tuple[float, float] | None) -> tuple[int, float]:
    """Tarjetas por columna (16 de siempre, más si hay cientos de vecinos) y el zoom al que se verá."""
    if size is None:
        return MAX_ROWS, 1.0
    mejor, plan = -1.0, (MAX_ROWS, 1.0)
    for tope in _TOPES_VECINOS:
        columnas = sum(math.ceil(len(anillo) / tope) for anillo in arriba + abajo)
        ancho = CARD_W + columnas * (CARD_W + COL_GAP) + COL_GAP
        filas = max([min(len(anillo), tope) for anillo in arriba + abajo] or [1])
        zoom = 1.0
        # Dos pasadas: los rótulos crecen cuanto más lejos se vea, y eso quita un poco de sitio.
        for _ in range(2):
            alto = filas * (CARD_H + ROW_GAP) + LINE * 6 * max(1.0, 1.0 / zoom)
            zoom = min(size[0] / ancho, size[1] / alto)
        if zoom > mejor * 1.02:
            mejor, plan = zoom, (tope, zoom)
    return plan


def neighbourhood(view: ProjectView, painter: ColorScheme, centre: str | None,
                  hops: int = 1, size: tuple[float, float] | None = None) -> Scene:
    """Un archivo en el centro: a la izquierda quien tira de él, a la derecha lo que necesita."""
    scene = Scene(mode="vecindario")
    if not centre or centre not in view.by_path:
        entry = view.entry
        scene.hub = Node(
            path=entry.path if entry else "", label=view.name, x=0.0, y=0.0,
            color=THEME.palette.accent, shape=NodeShape.HUB, radius=58.0,
            lang=entry.lang if entry else "", detail=files_text(len(view.files)))
        _title(scene, "VECINDARIO",
               "Elige un archivo —en la lista de la izquierda o pulsándolo en "
               "cualquier otra vista— y aquí sale con lo que tiene alrededor.",
               "a la izquierda, lo que se rompe si lo tocas  ·  a la derecha, "
               "lo que necesita para funcionar", bottom=-100.0)
        return scene.index()

    arriba = _rings(view.graph.used_by, centre, hops)      # tiran de él
    abajo = _rings(view.graph.depends_on, centre, hops)    # él tira de ellos
    ocupados = {centre}
    columnas: list[tuple[str, float, int]] = []

    row = view.by_path[centre]
    node = scene.add_node(Node(
        path=centre, label=view.nombre(centre), x=0.0, y=0.0, color=painter.of(centre),
        shape=NodeShape.CARD, width=CARD_W, height=CARD_H, role=row.role.value,
        detail=f"{row.lines} líneas · {row.layer}"))
    node.emphasis = Emphasis.FOCUS

    tope, zoom = _tope_vecinos(arriba, abajo, size)
    # Cuánto más grandes van los rótulos para leerse a ~11 px al zoom previsto.
    k = max(1.0, 1.0 / zoom)
    columnas += _side(scene, view, painter, arriba, ocupados, -1, Emphasis.UPSTREAM, tope)
    columnas += _side(scene, view, painter, abajo, ocupados, +1, Emphasis.DOWNSTREAM, tope)

    presentes = {n.path for n in scene.nodes}
    # Ordenado: el orden de un conjunto cambia entre ejecuciones y las aristas se pintan en orden.
    for src in sorted(presentes):
        for dst in sorted(view.graph.depends_on(src)):
            if dst not in presentes:
                continue
            a, b = scene.node(src), scene.node(dst)
            if a is None or b is None:
                continue
            link = _card_link(a, b, view.is_backward(src, dst))
            if centre not in (src, dst):
                # Verdad, pero no la pregunta: detrás y a media luz.
                link.decorative = True
                link.width = 0.7
                link.emphasis = Emphasis.MUTED
            scene.add_link(link)

    techo = min(n.y for n in scene.nodes) - CARD_H / 2
    _headings(scene, columnas, bool(arriba), bool(abajo), techo, k)
    rompen = sum(len(anillo) for anillo in arriba)
    necesita = sum(len(anillo) for anillo in abajo)
    # Sobre la masa de tarjetas y no sobre el archivo: con todo a un lado, sobresaldría al vacío.
    centro_x = (min(n.left for n in scene.nodes) + max(n.left + n.width for n in scene.nodes)) / 2
    _title(
        scene, f"Vecindario de {view.nombre(centre)}",
        f"{files_text(rompen)} se entera{'n' if rompen != 1 else ''} si lo tocas · "
        f"necesita {necesita} para funcionar" + ("" if hops == 1 else f" · a {hops} saltos"),
        "la pregunta de esta vista es «¿qué toco si cambio esto?»",
        bottom=techo - (18.0 + LINE * 2.3) * k, k=k, x=centro_x)
    return _adelgazar_atras(scene).index()


def _ancho_escalado(texto: str, size: float, bold: bool, k: float) -> float:
    """El ancho de un rótulo agrandado `k` veces; la estimación de siempre ya lleva holgura, así que se recorta."""
    return text_width(texto, size, bold) * (k * 0.78 if k > 1.0 else 1.0)


def _wrap(texto: str, size: float, width: float) -> list[str]:
    """Parte un texto en renglones que caben en `width` según la estimación de `text_width`."""
    per_line = max(12, int(width / (size * 0.62)))
    renglones: list[str] = []
    actual = ""
    for palabra in texto.split():
        prueba = f"{actual} {palabra}".strip()
        if len(prueba) > per_line and actual:
            renglones.append(actual)
            actual = palabra
        else:
            actual = prueba
    if actual:
        renglones.append(actual)
    return renglones


def _title(scene: Scene, titulo: str, subtitulo: str, pie: str, bottom: float,
           k: float = 1.0, x: float = 0.0) -> None:
    """Título, subtítulo y pie centrados en `x`, apilados hacia arriba desde `bottom`.

    `k` agranda letra, ancho y renglones cuando el dibujo se va a ver de lejos (y los parte más cortos)."""
    corte = 620.0 if k <= 1.0 else 280.0
    parrafos = [[(titulo, THEME.palette.ink, THEME.typography.medium, True)],
                [(t, THEME.palette.ink_dim, THEME.typography.small, False)
                 for t in _wrap(subtitulo, THEME.typography.small, corte)]]
    if pie:
        parrafos.append([(t, THEME.palette.ink_faint, THEME.typography.tiny, False)
                         for t in _wrap(pie, THEME.typography.tiny, corte if k > 1.0 else 2000.0)])
    # De abajo arriba: renglones de un párrafo a interlineado, párrafos a un renglón entero.
    y = bottom
    for p, parrafo in enumerate(reversed(parrafos)):
        if p:
            y -= (LINE - PARA_LINE_V) * k
        for texto, color, size, bold in reversed(parrafo):
            scene.labels.append(Label(
                text=texto, x=x, y=y, color=color, size=size, bold=bold, align="center",
                max_width=_ancho_escalado(texto, size, bold, k), grow=True,
                max_size=size * k if k > 1.0 else 0.0))
            y -= PARA_LINE_V * k


def _headings(scene: Scene, columnas: list[tuple[str, float, int]],
              hay_arriba: bool, hay_abajo: bool, techo: float, k: float = 1.0) -> None:
    """Qué lado es cuál y a qué distancia; los dos rótulos crecen hacia fuera y no se encuentran."""
    size = THEME.typography.small
    techo_k = size * k if k > 1.0 else 0.0
    for texto, x, ancho in columnas:
        scene.labels.append(Label(
            text=texto, x=x, y=techo - 18.0 * k, color=THEME.palette.ink_faint,
            size=size, align="center", max_width=max(ancho, _ancho_escalado(texto, size, False, k)),
            max_size=techo_k))
    fila = techo - (18.0 + LINE * 1.15) * k
    borde = CARD_W / 2 + COL_GAP * 0.3
    if hay_arriba:
        texto = "Se rompen si lo tocas  →"
        scene.labels.append(Label(
            text=texto, x=-borde, y=fila, color=THEME.palette.positive, size=size,
            align="right", max_width=_ancho_escalado(texto, size, False, k), grow=True,
            max_size=techo_k))
    if hay_abajo:
        texto = "←  Lo que necesita para funcionar"
        scene.labels.append(Label(
            text=texto, x=borde, y=fila, color=THEME.palette.info, size=size,
            align="left", max_width=_ancho_escalado(texto, size, False, k), grow=True,
            max_size=techo_k))


def _rings(step, centre: str, hops: int) -> list[list[str]]:
    """Los vecinos por distancia en un solo sentido; cada uno en el salto donde aparece antes."""
    seen = {centre}
    rings: list[list[str]] = []
    frontier = {centre}
    for _ in range(max(1, hops)):
        nxt: set[str] = set()
        for path in frontier:
            for other in step(path):
                if other not in seen:
                    seen.add(other)
                    nxt.add(other)
        if not nxt:
            break
        rings.append(sorted(nxt))
        frontier = nxt
    return rings


def _side(scene: Scene, view: ProjectView, painter: ColorScheme,
          rings: list[list[str]], taken: set[str], direction: int,
          emphasis: Emphasis, tope: int = MAX_ROWS) -> list[tuple[str, float, int]]:
    """Un lado entero: una columna por salto, apilando hacia fuera sin pisarse nunca."""
    puestas: list[tuple[str, float, int]] = []
    offset = CARD_W / 2 + COL_GAP
    for distance, group in enumerate(rings, start=1):
        group = [p for p in group if p not in taken and p in view.by_path]
        if not group:
            continue
        taken.update(group)
        # Los de la misma carpeta, juntos: cuenta de dónde viene el acoplamiento.
        group.sort(key=lambda p: (view.by_path[p].folder, view.by_path[p].name))
        columns = _chunks(group, tope)
        for index, column in enumerate(columns):
            x = direction * (offset + index * (CARD_W + COL_GAP) + CARD_W / 2)
            top = -((len(column) - 1) * (CARD_H + ROW_GAP)) / 2
            for slot, path in enumerate(column):
                row = view.by_path[path]
                node = scene.add_node(Node(
                    path=path, label=view.nombre(path), x=x,
                    y=top + slot * (CARD_H + ROW_GAP),
                    color=painter.of(path), shape=NodeShape.CARD,
                    width=CARD_W, height=CARD_H, role=row.role.value,
                    detail=f"{row.lines} líneas · {row.layer}"))
                node.emphasis = emphasis
        ancho = len(columns) * (CARD_W + COL_GAP) - COL_GAP
        centro_x = direction * (offset + ancho / 2)
        etiqueta = (f"a un salto · {len(group)}" if distance == 1
                    else f"a {distance} saltos · {len(group)}")
        puestas.append((etiqueta, centro_x, int(ancho)))
        offset += len(columns) * (CARD_W + COL_GAP)
    return puestas


def _chunks(items: list[str], size: int) -> list[list[str]]:
    """Reparte en columnas del mismo alto en vez de llenar la primera."""
    if len(items) <= size:
        return [items]
    columns = (len(items) + size - 1) // size
    each = (len(items) + columns - 1) // columns
    return [items[i:i + each] for i in range(0, len(items), each)]


# ── 4 · el mapa de peso, recursivo ──────────────────────────────────────────
FOLDER_HEADER_H = 15.0
#: Por debajo de esto una carpeta no lleva título ni hueco para él.
FOLDER_LABEL_MIN = 26.0
#: Tamaño por omisión (PNG, línea de órdenes); en la ventana se ajusta al hueco del lienzo.
PESO_W, PESO_H = 1500.0, 950.0


def weight_map(view: ProjectView, painter: ColorScheme, width: float = PESO_W,
               height: float = PESO_H, size: tuple[float, float] | None = None) -> Scene:
    """El proyecto por volumen en bloques anidados; el mismo reparto «cuadrado» a cada nivel."""
    if size is not None:
        width, height = max(320.0, size[0]), max(240.0, size[1])
    scene = Scene(mode="peso")
    root = view.tree
    if not root.total_lines:
        return scene.index()
    scene.zones.append(("", 0.0, 0.0, width, height))
    _place(view, painter, scene, root, 0.0, 0.0, width, height, depth=0)
    return scene.index()


def _place(view: ProjectView, painter: ColorScheme, scene: Scene, node: FolderNode,
           x: float, y: float, width: float, height: float, depth: int) -> None:
    """Reparte un rectángulo entre los hijos de un nodo, y baja a cada uno."""
    if width < 8 or height < 8:
        return

    children: list[tuple[object, float]] = [
        (child, float(child.total_lines)) for child in node.children if child.total_lines > 0]
    children += [(path, float(view.by_path[path].lines))
                 for path in node.files if path in view.by_path and view.by_path[path].lines > 0]
    if not children:
        return
    children.sort(key=lambda item: -item[1])

    padding = 3.0 if depth else 0.0
    has_header = depth and width > FOLDER_LABEL_MIN and height > FOLDER_LABEL_MIN
    header = FOLDER_HEADER_H if has_header else 0.0
    inner_x, inner_y = x + padding, y + padding + header
    inner_w = max(1.0, width - padding * 2)
    inner_h = max(1.0, height - padding * 2 - header)

    for item, box in _squarify(children, inner_x, inner_y, inner_w, inner_h):
        bx, by, bw, bh = box
        if isinstance(item, FolderNode):
            colour = painter.group(item.path.split("/")[0], view.layer_order)
            if bw > FOLDER_LABEL_MIN and bh > FOLDER_LABEL_MIN:
                # Centrado en el hueco que reserva la recursión (padding 3 + cabecera).
                # Como en la rama y las capas: el nombre tal cual y en gris; el color va en el marco.
                scene.labels.append(Label(
                    text=item.name, x=bx + 5, y=by + 3.0 + FOLDER_HEADER_H / 2,
                    color=THEME.palette.ink_dim, size=THEME.typography.tiny,
                    max_width=bw - 8, max_size=FOLDER_HEADER_H - 3.0))
            scene.frames.append(Frame(x=bx, y=by, width=bw, height=bh,
                                      color=colour, label=item.path, depth=depth))
            scene.zones.append((item.path, bx, by, bx + bw, by + bh))
            _place(view, painter, scene, item, bx, by, bw, bh, depth + 1)
        else:
            row = view.by_path[item]
            scene.add_node(Node(
                path=row.path, label=view.nombre(row.path), x=bx + bw / 2, y=by + bh / 2,
                color=painter.of(row.path), shape=NodeShape.CARD,
                width=max(2.0, bw - 2), height=max(2.0, bh - 2),
                group=row.folder, role=row.role.value, rank=float(row.lines),
                detail=f"{row.lines} líneas · {row.role.value}"))


def _squarify(items: list[tuple[object, float]], x: float, y: float,
              width: float, height: float):
    """Reparto «cuadrado»: se llena la fila mientras mejore el peor bloque, y se cambia de dirección."""
    total = sum(value for _, value in items)
    if total <= 0:
        return
    scale = (width * height) / total
    remaining = [(item, value * scale) for item, value in items]

    while remaining:
        horizontal = width >= height
        side = height if horizontal else width
        row: list[tuple[object, float]] = []
        row_sum = 0.0
        while remaining:
            candidate = remaining[0]
            if row and _worst(row_sum + candidate[1], row + [candidate], side) \
                    > _worst(row_sum, row, side):
                break
            row.append(candidate)
            row_sum += candidate[1]
            remaining.pop(0)

        thickness = row_sum / side if side else 0.0
        offset = 0.0
        for item, area in row:
            length = area / thickness if thickness else 0.0
            if horizontal:
                yield item, (x, y + offset, thickness, length)
            else:
                yield item, (x + offset, y, length, thickness)
            offset += length
        if horizontal:
            x += thickness
            width = max(0.0, width - thickness)
        else:
            y += thickness
            height = max(0.0, height - thickness)
        if width < 1 or height < 1:
            return


def _worst(total: float, row: list[tuple[object, float]], side: float) -> float:
    """La peor proporción de la fila: cuanto más cerca de 1, más cuadrada."""
    if not row or total <= 0 or side <= 0:
        return float("inf")
    biggest = max(value for _, value in row)
    smallest = min(value for _, value in row)
    if smallest <= 0:
        return float("inf")
    side_squared = side * side
    total_squared = total * total
    return max(side_squared * biggest / total_squared, total_squared / (side_squared * smallest))


# Abajo y no arriba: `charts` sólo pide `ColorScheme` para anotar tipos, así no hay círculo.
from .charts import historia_guardada, hotspot_map, size_histogram, zone_bars  # noqa: E402
# Igual que las gráficas: el flujo y la estructura piden `_title` y `ColorScheme` de aquí.
from .estructura import estructura  # noqa: E402
from .flujo import diagrama_flujo  # noqa: E402

#: Todas las vistas por nombre: la consultan la ventana y la línea de órdenes.
def marcar_probables(scene: Scene, view: ProjectView) -> Scene:
    """Las flechas que el proyecto no confirma (`DependencyGraph.probables`) van a trazos: la
    rama, las capas o el vecindario no pueden presentar una deducción como un hecho."""
    probables = view.graph.probables
    if probables:
        for link in scene.links:
            if (link.src, link.dst) in probables:
                link.probable = True
    return scene


def marcar_reglas(scene: Scene, view: ProjectView) -> Scene:
    """Las dependencias que rompen una regla de `chimera.reglas` van en rojo, como las que van
    contra las capas: el mapa y `ch comprobar` dicen lo mismo."""
    from ..core.analysis import reglas as R
    reglas = R.de_la_vista(view)
    if not reglas:
        return scene
    rotas = {(i.src, i.dst) for i in R.infracciones(reglas, view.simple_edges)}
    for link in scene.links:
        if (link.src, link.dst) in rotas:
            link.backward = True
            link.color = THEME.palette.danger
    scene._reglas_rotas = len(rotas)
    return scene


LAYOUTS = {
    "rama": concept_map,
    "capas": layers,
    "vecindario": neighbourhood,
    "peso": weight_map,
    "calor": hotspot_map,
    "reparto": zone_bars,
    "lineas": size_histogram,
    "historia": historia_guardada,
    "flujo": diagrama_flujo,
    "estructura": estructura,
}

#: Las que se maquetan a la medida del lienzo (reciben `size=(ancho, alto)` en píxeles).
RESPONSIVE = frozenset({"capas", "vecindario", "peso", "calor", "reparto", "lineas", "historia",
                        "flujo", "estructura"})
