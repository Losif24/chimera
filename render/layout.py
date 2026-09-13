"""
layout.py — dónde va cada cosa.  Matemáticas puras, sin una línea de Qt.

Cuatro vistas, y ninguna es «todo a la vez y ya te apañarás»: un grafo con todos
los archivos de un proyecto grande es una bola de pelo — bonita, ilegible,
inútil.  Cada vista contesta UNA pregunta.

RAMA      ¿cómo se organiza el proyecto, y qué se sale de su carpeta?  El
          arranque en el centro; una carpeta por bloque alrededor, y sus
          archivos dentro.  La mayoría de las dependencias se quedan
          dentro del propio bloque —lo esperable, casi no se ve—; las
          que cruzan a otra carpeta son acoplamiento de verdad, y se
          pintan encendidas y curvas hacia el centro para saltar a la
          vista sin tener que seguir cada línea una a una.
CAPAS     ¿la arquitectura se respeta?  Una columna por carpeta, ordenadas por
          quién depende de quién.  Las flechas hacia atrás en rojo son lo único
          que hay que mirar.
VECINDARIO ¿qué toco si cambio ESTO?  Un archivo en el centro y sus vecinos a N
          saltos.  Es la vista que se usa el noventa por ciento del tiempo.
PESO      ¿dónde está el volumen del proyecto?  Un mapa de bloques anidado que
          se calcula recursivamente sobre el árbol de carpetas.  Es la única
          vista que contesta «¿por dónde se me ha ido el proyecto de las manos?»
          sin abrir un solo archivo.

Que esto no importe Qt no es purismo: es lo que permite probar una posición con
una aserción en lugar de con una captura de pantalla.
"""
from __future__ import annotations

import math
from collections.abc import Iterable

from ..core.analysis import ProjectView
from ..core.model import FolderNode
from .scene import Emphasis, Frame, Label, Link, Node, NodeShape, Scene
from .theme import THEME, ROLE_COLORS, categorical_palette

CARD_W, CARD_H = 172.0, 30.0


class ColorScheme:
    """Cómo se elige el color de un nodo.

    Existe como objeto y no como parámetro suelto porque las cuatro vistas
    tienen que colorear IGUAL: cuando cada una decidía por su cuenta, la
    leyenda decía una cosa y una de las vistas pintaba otra.
    """

    def __init__(self, view: ProjectView, by_role: bool = True):
        self.view = view
        self.by_role = by_role
        self._groups = {name: i for i, name in enumerate(view.layer_order)}
        self._palette = categorical_palette(len(self._groups))

    def of(self, path: str) -> str:
        row = self.view.by_path.get(path)
        if row is None:
            return THEME.palette.ink_faint
        if self.by_role:
            return ROLE_COLORS.get(row.role, THEME.palette.ink_faint)
        if not self._palette:
            return THEME.palette.ink_faint
        return self._palette[self._groups.get(row.layer, 0) % len(self._palette)]

    def group(self, name: str, order: Iterable[str]) -> str:
        names = list(order)
        palette = categorical_palette(len(names))
        if not palette:
            return THEME.palette.ink_faint
        index = names.index(name) if name in names else 0
        return palette[index % len(palette)]


# ── 1 · el mapa conceptual ───────────────────────────────────────────────────
#: La tarjeta mide lo mismo que en `layers()`/`neighbourhood()` (CARD_W,
#: CARD_H) para que las vistas de tarjetas compartan proporción.
ORBIT_GAP = 10.0           # entre tarjetas dentro del bloque de una carpeta
ORBIT_BLOCK_GAP = 60.0     # entre el bloque de una carpeta y el siguiente
ORBIT_MIN_RADIUS = 340.0   # el anillo de carpetas nunca es más pequeño que esto
HUB_RADIUS = 62.0          # el nudo del arranque, en el centro


def concept_map(view: ProjectView, painter: ColorScheme) -> Scene:
    """Todo el proyecto como un mapa: el arranque en el centro, una carpeta
    por bloque alrededor y sus archivos dentro.  Sin arcos —la carpeta se
    reconoce porque sus archivos están juntos y rotulados, no porque tengan
    una banda de color rodeándolos—.

    Lo que importa mirar son las flechas que SALEN de un bloque.  Una
    dependencia entre dos archivos de la misma carpeta es lo esperable —ahí
    vive, para eso está la carpeta— y se dibuja casi invisible, de fondo.
    Una que cruza a otra carpeta es acoplamiento real, y se pinta encendida
    y curva hacia el centro, igual que las conexiones del propio arranque:
    todo lo que de verdad importa acaba pasando cerca del medio del mapa.
    """
    scene = Scene(mode="rama")
    files = view.files
    if not files:
        return scene.index()

    entry = view.entry or max(
        files, key=lambda f: len(view.graph.depends_on(f.path)))
    root_path = entry.path

    folders: dict[str, list] = {}
    for row in files:
        if row.path == root_path:
            continue
        folders.setdefault(row.folder, []).append(row)
    order = sorted(folders)

    blocks = []
    for name in order:
        members = sorted(folders[name], key=lambda f: f.path)
        cols = max(1, round(math.sqrt(len(members))))
        rows = math.ceil(len(members) / cols)
        width = cols * CARD_W + (cols - 1) * ORBIT_GAP
        height = rows * CARD_H + (rows - 1) * ORBIT_GAP
        bubble = math.hypot(width, height) / 2 + ORBIT_BLOCK_GAP / 2
        blocks.append((name, members, cols, width, height, bubble))

    # El anillo mide lo que hace falta para que ningún bloque choque con el
    # siguiente —tratando cada bloque como si fuera redondo, que desperdicia
    # un poco de sitio en las esquinas pero evita calcular la superposición
    # real de dos rectángulos a distintos ángulos—, con un mínimo para que un
    # proyecto pequeño no quede todo apelotonado contra el arranque.
    circumference = sum(bubble * 2 for *_, bubble in blocks)
    radius = max(ORBIT_MIN_RADIUS, HUB_RADIUS + 200.0,
                 circumference / (2 * math.pi))

    angle = -math.pi / 2
    for name, members, cols, width, height, bubble in blocks:
        span = (bubble * 2) / radius
        centre_angle = angle + span / 2
        cx = math.cos(centre_angle) * radius
        cy = math.sin(centre_angle) * radius
        angle += span

        colour = painter.group(name, order)
        left, top = cx - width / 2, cy - height / 2
        bottom = top + height
        # El título va SIEMPRE alejándose del centro, no siempre arriba: para
        # un bloque de la mitad de abajo del anillo, "arriba" apunta hacia el
        # propio arranque —y hacia lo que haya de camino—, no hacia fuera.
        label_y = top - 30 if cy < 0 else bottom + 30
        scene.labels.append(Label(
            text=(name.upper() if name else "(RAÍZ)"), x=cx, y=label_y,
            color=colour, size=THEME.typography.small, bold=True,
            align="center", max_width=width))

        for i, row in enumerate(members):
            r, c = divmod(i, cols)
            x = left + c * (CARD_W + ORBIT_GAP) + CARD_W / 2
            y = top + r * (CARD_H + ORBIT_GAP) + CARD_H / 2
            scene.add_node(Node(
                path=row.path, label=row.name, x=x, y=y,
                color=painter.of(row.path), shape=NodeShape.CARD,
                width=CARD_W, height=CARD_H, group=name, role=row.role.value,
                detail=f"{row.lines} líneas"))

        link = _orbit_link(0.0, 0.0, cx, cy, root_path, "", False, 0.0, 0.0)
        link.decorative = True
        scene.add_link(link)

    scene.hub = Node(
        path=root_path, label=entry.name, x=0.0, y=0.0,
        color=THEME.palette.accent, shape=NodeShape.HUB, radius=HUB_RADIUS,
        lang=entry.lang, detail=f"{entry.lines} líneas")

    for src, dst in view.simple_edges:
        if src == root_path or dst == root_path:
            continue
        a, b = scene.node(src), scene.node(dst)
        if a is None or b is None:
            continue
        backward = view.is_backward(src, dst)
        if backward:
            scene.add_link(_card_link(a, b, True))
        elif a.group != b.group:
            link = _orbit_link(a.x, a.y, b.x, b.y, src, dst, False, 0.35,
                               CARD_H / 2 + 3)
            link.color = THEME.palette.accent
            scene.add_link(link)
        else:
            link = _card_link(a, b, False)
            link.decorative = True
            scene.add_link(link)

    for other in sorted(view.graph.depends_on(root_path)):
        node = scene.node(other)
        if node is None:
            continue
        scene.add_link(_orbit_link(0.0, 0.0, node.x, node.y, root_path, other,
                                   view.is_backward(root_path, other), 0.0,
                                   CARD_H / 2 + 3))
    for other in sorted(view.graph.used_by(root_path)):
        node = scene.node(other)
        if node is None:
            continue
        scene.add_link(_orbit_link(node.x, node.y, 0.0, 0.0, other, root_path,
                                   view.is_backward(other, root_path), 0.0,
                                   HUB_RADIUS + 4))

    return scene.index()


def _orbit_link(x0: float, y0: float, x1: float, y1: float, src: str, dst: str,
                backward: bool, bow: float, arrow_inset: float) -> Link:
    """Una conexión del mapa: recta si `bow` es cero, curva hacia el centro
    si no —el rasgo que hace que cruzar de carpeta se note incluso antes de
    leer una sola etiqueta: la línea se despega de la recta directa y pasa
    cerca del arranque, como si todo el mapa colgara de ahí.
    """
    cx1, cy1 = x0 - x0 * bow, y0 - y0 * bow
    cx2, cy2 = x1 - x1 * bow, y1 - y1 * bow
    return Link(
        src=src, dst=dst, points=(x0, y0, cx1, cy1, cx2, cy2, x1, y1),
        color=THEME.palette.danger if backward else THEME.palette.muted,
        width=1.6 if backward else 1.0, backward=backward, arrow=True,
        arrow_inset=arrow_inset)


# ── 2 · capas ───────────────────────────────────────────────────────────────
#: Cuántas tarjetas caben en alto antes de que la columna deje de leerse.
COLUMN_ROWS = 26


def layers(view: ProjectView, painter: ColorScheme,
           only_backward: bool = False) -> Scene:
    """Una columna por capa, ordenadas de cimiento a cúspide.

    Una capa con cien archivos no cabe en una columna: son cuatro mil píxeles
    de alto, y al encajarlo en la pantalla las tarjetas quedan del tamaño de
    una mota.  Cuando una capa pasa del tope, se parte en varias columnas
    pegadas bajo la MISMA etiqueta: sigue siendo una capa, sólo que doblada.
    """
    scene = Scene(mode="capas")
    order = view.layer_order
    columns: dict[str, list] = {name: [] for name in order}
    for row in view.files:
        columns.setdefault(row.layer, []).append(row)

    x = 0.0
    for name in order:
        members = sorted(columns.get(name, []), key=lambda f: f.path)
        if not members:
            continue
        colour = painter.group(name, order)
        strips = math.ceil(len(members) / COLUMN_ROWS)
        rows_each = math.ceil(len(members) / strips)
        band = (strips - 1) * (CARD_W + 18)
        # El título va atado al ancho REAL de la columna —no a los 320 px por
        # omisión de `Label`—, si no una carpeta con nombre largo se mete en
        # el título de la columna de al lado: el hueco entre columnas (130 px
        # tras `CARD_W`) sólo protege de eso si el título mismo no lo cruza.
        column_width = band + CARD_W

        scene.labels.append(Label(
            text=name.upper(), x=x + band / 2, y=-52.0, color=colour,
            size=THEME.typography.medium, bold=True, align="center",
            max_width=column_width))
        scene.labels.append(Label(
            text=f"{len(members)} archivos", x=x + band / 2, y=-34.0,
            color=THEME.palette.ink_faint, size=THEME.typography.tiny,
            align="center", max_width=column_width))

        for index, row in enumerate(members):
            strip, slot = divmod(index, rows_each)
            scene.add_node(Node(
                path=row.path, label=row.name,
                x=x + strip * (CARD_W + 18), y=slot * (CARD_H + 12),
                color=painter.of(row.path), shape=NodeShape.CARD,
                width=CARD_W, height=CARD_H, group=name, role=row.role.value,
                detail=f"{row.lines} líneas"))
        x += band + CARD_W + 130

    for src, dst in view.simple_edges:
        backward = view.is_backward(src, dst)
        if only_backward and not backward:
            continue
        a, b = scene.node(src), scene.node(dst)
        if a is None or b is None:
            continue
        scene.add_link(_card_link(a, b, backward))
    return scene.index()


def _card_link(a: Node, b: Node, backward: bool) -> Link:
    dx = (b.x - a.x) * 0.45
    return Link(
        src=a.path, dst=b.path,
        points=(a.x, a.y, a.x + dx, a.y, b.x - dx, b.y, b.x, b.y),
        color=THEME.palette.danger if backward else THEME.palette.muted,
        width=1.8 if backward else 1.0, backward=backward, arrow=True,
        arrow_inset=CARD_W / 2 + 3)


# ── 3 · vecindario ──────────────────────────────────────────────────────────
#: Lo que separa dos columnas de tarjetas, y lo que separa dos tarjetas dentro
#: de una columna.
COL_GAP = 92.0
ROW_GAP = 12.0
#: A partir de aquí una columna se parte en dos.  Una tira de cuarenta tarjetas
#: mide mil seiscientos píxeles de alto: para ver la de abajo hay que perder de
#: vista el archivo del centro, que es justo lo que se está mirando.
MAX_ROWS = 16


def neighbourhood(view: ProjectView, painter: ColorScheme, centre: str | None,
                  hops: int = 1) -> Scene:
    """Un archivo en el centro, lo que tira de él a la izquierda y lo que
    necesita a la derecha.

    **Antes esto eran anillos concéntricos y no servía.**  Un radio fijo por
    salto reparte los vecinos por una circunferencia, y una circunferencia de
    doscientos setenta píxeles de radio tiene mil setecientos de perímetro: en
    cuanto un archivo tiene veinte vecinos —y el que más los tiene de un
    proyecto normal pasa de cien— las tarjetas se montan unas sobre otras.
    Medido sobre un proyecto real: ciento dieciséis vecinos y quinientas ochenta
    y siete parejas de tarjetas encimadas.  No era una vista apretada, era una
    vista ilegible.

    En columnas no se solapa NUNCA, porque la posición de cada tarjeta se
    calcula a partir de las que ya hay puestas y no de un ángulo.  Y de paso la
    vista dice algo que los anillos no podían decir: **de qué lado está cada
    uno**.  A la izquierda quien depende de este archivo —los que se enteran si
    lo tocas— y a la derecha de quien depende él —lo que hay que entender para
    entenderlo.  Que es exactamente la pregunta con la que se abre esta vista.
    """
    scene = Scene(mode="vecindario")
    if not centre or centre not in view.by_path:
        # Sin archivo elegido esto enseñaba UN CÍRCULO con el nombre del
        # proyecto y nada más: ni qué es esta vista, ni qué hay que hacer para
        # que enseñe algo.  Quien la abría por primera vez veía un círculo
        # solo y se quedaba igual —«¿y esto para qué sirve?»—.  El círculo se
        # queda, porque es el sitio por donde se empieza a leer un proyecto,
        # pero ahora va acompañado de las dos frases que faltaban.
        entry = view.entry
        scene.hub = Node(
            path=entry.path if entry else "", label=view.name, x=0.0, y=0.0,
            color=THEME.palette.accent, shape=NodeShape.HUB, radius=58.0,
            detail=f"{len(view.files)} archivos")
        _title(scene, "VECINDARIO",
               "Elige un archivo —en la lista de la izquierda o pulsándolo en "
               "cualquier otra vista— y aquí sale con lo que tiene alrededor.",
               "a la izquierda, lo que se rompe si lo tocas  ·  a la derecha, "
               "lo que necesita para funcionar", y=-120.0)
        return scene.index()

    arriba = _rings(view.graph.used_by, centre, hops)      # tiran de él
    abajo = _rings(view.graph.depends_on, centre, hops)    # él tira de ellos
    ocupados = {centre}
    columnas: list[tuple[str, float, int]] = []

    row = view.by_path[centre]
    node = scene.add_node(Node(
        path=centre, label=row.name, x=0.0, y=0.0, color=painter.of(centre),
        shape=NodeShape.CARD, width=CARD_W, height=CARD_H, role=row.role.value,
        detail=f"{row.lines} líneas · {row.layer}"))
    node.emphasis = Emphasis.FOCUS

    columnas += _side(scene, view, painter, arriba, ocupados, -1,
                      Emphasis.UPSTREAM)
    columnas += _side(scene, view, painter, abajo, ocupados, +1,
                      Emphasis.DOWNSTREAM)

    presentes = {n.path for n in scene.nodes}
    # Ordenado, y no por gusto: recorrer un conjunto sigue el orden de sus
    # huellas, que cambia de una ejecución a otra.  Las aristas se dibujan en
    # el orden en que se meten, así que sin ordenar el mismo grafo salía con
    # unas líneas encima de otras hoy y al revés mañana.
    for src in sorted(presentes):
        for dst in sorted(view.graph.depends_on(src)):
            if dst not in presentes:
                continue
            a, b = scene.node(src), scene.node(dst)
            if a is None or b is None:
                continue
            # Las flechas que no tocan al archivo del centro son verdad, pero
            # no son la pregunta: se dibujan detrás y a media luz para que el
            # haz que entra y sale del centro siga siendo lo que se ve.
            aparte = centre not in (src, dst)
            link = _card_link(a, b, view.is_backward(src, dst))
            if aparte:
                link.decorative = True
                link.width = 0.7
                link.emphasis = Emphasis.MUTED
            scene.add_link(link)

    _headings(scene, columnas, bool(arriba), bool(abajo))
    rompen = sum(len(anillo) for anillo in arriba)
    necesita = sum(len(anillo) for anillo in abajo)
    _title(
        scene, f"VECINDARIO DE {row.name.upper()}",
        f"{rompen} archivo{'s' if rompen != 1 else ''} se entera"
        f"{'n' if rompen != 1 else ''} si lo tocas · necesita "
        f"{necesita} para funcionar"
        + ("" if hops == 1 else f" · a {hops} saltos"),
        "la pregunta de esta vista es «¿qué toco si cambio esto?»",
        y=min(n.y for n in scene.nodes) - CARD_H * 4.6)
    return scene.index()


def _title(scene: Scene, titulo: str, subtitulo: str, pie: str,
           y: float) -> None:
    """Los tres renglones que dicen qué se está mirando.

    Mismo patrón que el encabezado de las gráficas (`charts._heading`) y por
    el mismo motivo: un dibujo que no dice qué mide es bonito e inútil, y esto
    viaja dentro de la imagen cuando se exporta o se pega en un tíquet.

    Centrado en el eje del archivo del medio y no alineado a la izquierda como
    en las gráficas: aquí el dibujo crece hacia los dos lados desde el centro,
    así que un título pegado a la izquierda quedaría flotando lejos de todo.
    """
    for texto, salto, color, size, bold in (
            (titulo, 0.0, THEME.palette.ink, THEME.typography.medium, True),
            (subtitulo, 30.0, THEME.palette.ink_dim,
             THEME.typography.small, False),
            (pie, 56.0, THEME.palette.ink_faint,
             THEME.typography.tiny, False)):
        if not texto:
            continue
        scene.labels.append(Label(
            text=texto, x=0.0, y=y + salto, color=color, size=size,
            bold=bold, align="center",
            max_width=max(240.0, len(texto) * size * 0.62)))


def _headings(scene: Scene, columnas: list[tuple[str, float, int]],
              hay_arriba: bool, hay_abajo: bool) -> None:
    """Los rótulos: de qué lado está cada uno, y a qué distancia.

    Sin esto la vista es simétrica y muda —dos montones de tarjetas a los lados
    de una— y hay que adivinar cuál de los dos montones se rompe si tocas el
    del medio.  Con esto contesta sola.
    """
    if not scene.nodes:
        return
    techo = min(n.y for n in scene.nodes)
    for texto, x, ancho in columnas:
        scene.labels.append(Label(
            text=texto, x=x, y=techo - CARD_H * 1.1,
            color=THEME.palette.ink_faint, size=THEME.typography.small,
            align="center", max_width=ancho))
    fila = techo - CARD_H * 2.6
    izquierda = [x for _, x, _ in columnas if x < 0]
    derecha = [x for _, x, _ in columnas if x > 0]
    if hay_arriba and izquierda:
        scene.labels.append(Label(
            text="SE ROMPEN SI LO TOCAS  \u2192", x=sum(izquierda) / len(izquierda),
            y=fila, color=THEME.palette.positive,
            size=THEME.typography.small, bold=True, align="center"))
    if hay_abajo and derecha:
        scene.labels.append(Label(
            text="\u2190  LO QUE NECESITA PARA FUNCIONAR",
            x=sum(derecha) / len(derecha), y=fila, color=THEME.palette.info,
            size=THEME.typography.small, bold=True, align="center"))


def _rings(step, centre: str, hops: int) -> list[list[str]]:
    """Los vecinos por distancia, siguiendo la relación en un solo sentido.

    Un archivo entra en el anillo donde se le encuentra ANTES: si se llega a él
    en un salto y también en tres, lo que cuenta es que está a un salto.
    """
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
          emphasis: Emphasis) -> list[tuple[str, float, int]]:
    """Un lado entero: una columna por salto, apilando hacia fuera.

    El ancho de cada salto se calcula ANTES de colocar el siguiente, así que dos
    columnas nunca se pisan por muchos vecinos que traiga la primera.  Devuelve
    dónde ha quedado cada salto, para poder rotularlo cuando ya está todo puesto
    y se sabe dónde está el techo del dibujo.
    """
    puestas: list[tuple[str, float, int]] = []
    offset = CARD_W / 2 + COL_GAP
    for distance, group in enumerate(rings, start=1):
        group = [p for p in group if p not in taken and p in view.by_path]
        if not group:
            continue
        taken.update(group)
        # Los de la misma carpeta, juntos: leer una columna ordenada por
        # carpeta cuenta de dónde viene el acoplamiento; ordenada por nombre no
        # cuenta nada.
        group.sort(key=lambda p: (view.by_path[p].folder, view.by_path[p].name))
        columns = _chunks(group, MAX_ROWS)
        for index, column in enumerate(columns):
            x = direction * (offset + index * (CARD_W + COL_GAP) + CARD_W / 2)
            top = -((len(column) - 1) * (CARD_H + ROW_GAP)) / 2
            for slot, path in enumerate(column):
                row = view.by_path[path]
                node = scene.add_node(Node(
                    path=path, label=row.name, x=x,
                    y=top + slot * (CARD_H + ROW_GAP),
                    color=painter.of(path), shape=NodeShape.CARD,
                    width=CARD_W, height=CARD_H, role=row.role.value,
                    detail=f"{row.lines} líneas · {row.layer}"))
                node.emphasis = emphasis
        ancho = len(columns) * (CARD_W + COL_GAP) - COL_GAP
        centro_x = direction * (offset + ancho / 2)
        etiqueta = (f"a un salto \u00b7 {len(group)}" if distance == 1
                    else f"a {distance} saltos \u00b7 {len(group)}")
        puestas.append((etiqueta, centro_x, int(ancho)))
        offset += len(columns) * (CARD_W + COL_GAP)
    return puestas


def _chunks(items: list[str], size: int) -> list[list[str]]:
    """Reparte en columnas del mismo alto en vez de llenar la primera.

    Con veinte vecinos y un tope de dieciséis, llenar deja una columna de
    dieciséis y otra de cuatro; repartir deja dos de diez, que ocupa la mitad de
    alto y se lee de una vez.
    """
    if len(items) <= size:
        return [items]
    columns = (len(items) + size - 1) // size
    each = (len(items) + columns - 1) // columns
    return [items[i:i + each] for i in range(0, len(items), each)]


# ── 4 · el mapa de peso, recursivo ──────────────────────────────────────────
#: Alto reservado para el título de una carpeta, dentro de su propio marco.
FOLDER_HEADER_H = 15.0
#: Por debajo de esto una carpeta no lleva título ni hueco para él.
FOLDER_LABEL_MIN = 26.0


def weight_map(view: ProjectView, painter: ColorScheme,
               width: float = 1500.0, height: float = 950.0) -> Scene:
    """El proyecto por volumen, en bloques anidados.

    Cada carpeta ocupa el espacio que le corresponde por líneas, y dentro se
    reparte otra vez entre sus hijas con la misma regla.  Eso es recursión de la
    que se ve: el algoritmo que reparte un rectángulo entre carpetas es EL MISMO
    que reparte cada una de ellas entre las suyas, sin saber a qué profundidad
    está ni cuántos niveles quedan.

    Se usa el reparto «cuadrado»: en cada paso se decide si cortar en vertical u
    horizontal según cuál deja los bloques más cerca del cuadrado.  Repartir
    siempre en la misma dirección produce tiras larguísimas de un píxel de alto
    donde no se lee ni el nombre ni el color.
    """
    scene = Scene(mode="peso")
    root = view.tree
    if not root.total_lines:
        return scene.index()
    _place(view, painter, scene, root, 0.0, 0.0, width, height, depth=0)
    return scene.index()


def _place(view: ProjectView, painter: ColorScheme, scene: Scene, node: FolderNode,
           x: float, y: float, width: float, height: float, depth: int) -> None:
    """Reparte un rectángulo entre los hijos de un nodo, y baja a cada uno."""
    if width < 8 or height < 8:
        return

    children: list[tuple[object, float]] = [
        (child, float(child.total_lines))
        for child in node.children if child.total_lines > 0]
    children += [(path, float(view.by_path[path].lines))
                 for path in node.files if path in view.by_path
                 and view.by_path[path].lines > 0]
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
                # `_label()` centra el texto en `label.y`, así que el ancla va
                # en el CENTRO del hueco reservado (no en su borde de arriba,
                # que dejaba la mitad del título asomando al bloque vecino).
                # El 3.0 es el `padding` que tendrá ITEM al recursar en él —
                # siempre 3.0, porque su profundidad ahí ya es `depth + 1`.
                scene.labels.append(Label(
                    text=item.name.upper(), x=bx + 5,
                    y=by + 3.0 + FOLDER_HEADER_H / 2,
                    color=colour, size=THEME.typography.tiny, bold=True,
                    max_width=bw - 8, max_size=FOLDER_HEADER_H - 3.0))
            scene.frames.append(Frame(x=bx, y=by, width=bw, height=bh,
                                      color=colour, label=item.path,
                                      depth=depth))
            _place(view, painter, scene, item, bx, by, bw, bh, depth + 1)
        else:
            row = view.by_path[item]
            scene.add_node(Node(
                path=row.path, label=row.name, x=bx + bw / 2, y=by + bh / 2,
                color=painter.of(row.path), shape=NodeShape.CARD,
                width=max(2.0, bw - 2), height=max(2.0, bh - 2),
                group=row.folder, role=row.role.value,
                detail=f"{row.lines} líneas · {row.role.value}"))


def _squarify(items: list[tuple[object, float]], x: float, y: float,
              width: float, height: float):
    """Reparto «cuadrado» clásico: coloca en filas y cambia de dirección.

    Se van metiendo elementos en la fila actual mientras eso MEJORE la
    proporción del peor bloque de la fila; en cuanto la empeora, se cierra la
    fila y se empieza otra en el espacio que queda.
    """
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
    return max(side_squared * biggest / total_squared,
               total_squared / (side_squared * smallest))


#: Al final del archivo y no arriba con los demás `import`: `charts` necesita
#: `ColorScheme`, que se define AQUÍ, así que importarlo desde la cabecera
#: cerraría el círculo.  Del otro lado, `charts` sólo lo necesita para anotar
#: un tipo y lo pide bajo `TYPE_CHECKING`: en tiempo de ejecución la
#: dependencia va en un solo sentido.
from .charts import hotspot_map, size_histogram, zone_bars  # noqa: E402

#: Todas las vistas, por su nombre.  Es la tabla que consultan la ventana
#: (`ui/bridge.py`) y la línea de órdenes (`cli/commands.py`), así que añadir
#: una vista es añadir una línea aquí y no tocar ninguna de las dos.
LAYOUTS = {
    "rama": concept_map,
    "capas": layers,
    "vecindario": neighbourhood,
    "peso": weight_map,
    "calor": hotspot_map,
    "reparto": zone_bars,
    "lineas": size_histogram,
}
