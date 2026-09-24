"""charts.py — las tres vistas que no son un grafo, con las mismas piezas de escena y sin Qt.

CALOR ¿qué archivo me va a doler tocar? · REPARTO ¿en qué se ha gastado el proyecto? · TAMAÑOS ¿cómo se reparten los tamaños?
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..core.analysis import GIANT_LINES, ProjectView
from ..core.model import ROLE_ORDER, ZONE_ORDER
from .scene import Frame, Label, Node, NodeShape, Scene, files_text, text_width
from .theme import ROLE_COLORS, THEME

if TYPE_CHECKING:                       # pragma: no cover - sólo para tipos
    from .layout import ColorScheme

#: El área de datos por omisión (PNG, línea de órdenes); en la ventana se ajusta al lienzo.
PLOT_W = 1180.0
PLOT_H = 620.0

#: Diámetro de un punto del mapa de calor y paso de la rejilla que los reparte.
DOT = 11.0
DOT_STEP = 13.0

#: Celdas que como mucho se aparta un punto ocupado: más lejos mentiría sobre sus coordenadas.
SPREAD_REACH = 3

#: Marcas de cada eje, sin contar el cero.
TICKS = 5

#: Archivos que se nombran bajo el mapa de calor, y su separación.
NAMED = 6
NAME_ROW = 34.0

#: Los renglones del encabezado, desde el borde de arriba del área de datos.
TITLE_Y = -116.0
SUBTITLE_Y = -84.0
UNITS_Y = -54.0
HEAD_LINE = 30.0
#: Entre renglones de un mismo párrafo del encabezado.
PARA_LINE = 20.0

#: A partir de este ancho de lienzo la lista de nombres va a la derecha del mapa, no debajo.
SIDE_LIST_MIN = 900.0


@dataclass(frozen=True)
class _Caja:
    """El área de datos de una gráfica, en unidades de escena."""

    w: float
    h: float


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


# ── piezas compartidas ──────────────────────────────────────────────────────
def _log_floor(minimo: float) -> float:
    """El inicio de un eje logarítmico: la potencia de diez bajo el mínimo (o cero si hay ceros)."""
    if minimo <= 0:
        return 0.0
    paso = 1.0
    while paso * 10.0 <= minimo:
        paso *= 10.0
    return paso


def _log_pos(value: float, top: float, bottom: float = 0.0) -> float:
    """De 0 a 1 en escala logarítmica con `log10(1 + v)`, para que el cero caiga en el origen."""
    lo = math.log10(1.0 + max(0.0, bottom))
    hi = math.log10(1.0 + max(bottom, top))
    if hi <= lo:
        return 0.0
    v = math.log10(1.0 + max(bottom, min(top, max(0.0, value))))
    return (v - lo) / (hi - lo)


def _decades(top: float, bottom: float = 0.0) -> list[float]:
    """Marcas logarítmicas: el suelo, las potencias de diez y el techo si no pisa a la última."""
    marcas = [bottom]
    paso = max(1.0, bottom * 10.0)
    while paso < top:
        if paso > bottom:
            marcas.append(paso)
        paso *= 10.0
    if marcas[-1] < top and (marcas[-1] <= 0 or top >= marcas[-1] * 2):
        marcas.append(float(top))
    return marcas


def _tick_text(value: float) -> str:
    """El número de una marca de eje, sin decimales de adorno."""
    if value >= 1000 and value == int(value):
        return f"{int(value):,}".replace(",", " ")
    if value == int(value):
        return str(int(value))
    return f"{value:.1f}".replace(".", ",")


def _wrap(texto: str, size: float, width: float) -> list[str]:
    """Renglones que caben en `width` con la misma estimación que `text_width`."""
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


def _heading(scene: Scene, title: str, subtitle: str, units: str, width: float = PLOT_W,
             lift: float = 0.0) -> None:
    """Título, subtítulo y unidades en párrafos partidos en renglones, apilados hacia arriba."""
    wrap_w = max(360.0, width)
    parrafos: list[list[tuple[str, str, int, bool]]] = [[(title, THEME.palette.ink, THEME.typography.medium, True)]]
    if subtitle:
        parrafos.append([(t, THEME.palette.ink_dim, THEME.typography.small, False)
                         for t in _wrap(subtitle, THEME.typography.small, wrap_w)])
    if units:
        parrafos.append([(t, THEME.palette.ink_faint, THEME.typography.tiny, False)
                         for t in _wrap(units, THEME.typography.tiny, wrap_w)])
    y = (UNITS_Y if units else SUBTITLE_Y) - lift
    for p, parrafo in enumerate(reversed(parrafos)):
        if p:
            y -= HEAD_LINE - PARA_LINE + (2.0 if p == len(parrafos) - 1 else 0.0)
        for texto, color, size, bold in reversed(parrafo):
            scene.labels.append(Label(
                text=texto, x=0.0, y=y, color=color, size=size, bold=bold,
                max_width=text_width(texto, size, bold), grow=True))
            y -= PARA_LINE


def _grid_line(scene: Scene, x: float, y: float, width: float, height: float, color: str = "") -> None:
    """Una raya de rejilla: un `Frame` de un pelo (un `Link` diría «A depende de B»)."""
    scene.frames.append(Frame(x=x, y=y, width=width, height=height,
                              color=color or THEME.palette.border))


def _bar(scene: Scene, x: float, y: float, width: float, height: float,
         color: str, strength: float = 0.55) -> None:
    """Una barra maciza: relleno explícito, el de un contorno de carpeta no se lee como barra."""
    if width <= 0 or height <= 0:
        return
    scene.frames.append(Frame(x=x, y=y, width=width, height=height, color=color, fill=strength))


def _free_cell(taken: set[tuple[int, int]], col: int, row: int,
               cols: int, rows: int) -> tuple[int, int]:
    """La celda pedida o la libre más cercana: espiral de orden fijo, dentro del área y con tope."""
    col = max(0, min(cols - 1, col))
    row = max(0, min(rows - 1, row))
    if (col, row) not in taken:
        return col, row

    def _ok(candidate: tuple[int, int]) -> bool:
        return 0 <= candidate[0] < cols and 0 <= candidate[1] < rows and candidate not in taken

    for ring in range(1, SPREAD_REACH + 1):
        for delta in range(-ring, ring + 1):
            for candidate in ((col + delta, row - ring), (col + delta, row + ring)):
                if _ok(candidate):
                    return candidate
        for delta in range(-ring + 1, ring):
            for candidate in ((col - ring, row + delta), (col + ring, row + delta)):
                if _ok(candidate):
                    return candidate
    return col, row


def _axes(scene: Scene, caja: _Caja, x_top: float, y_top: float, x_title: str, y_title: str,
          log: bool = False, x_bottom: float = 0.0, y_bottom: float = 0.0,
          x_title_max: float = 0.0) -> None:
    """Rejilla, marcas y nombres de eje; ningún texto dentro del área de datos.

    `x_title_max` fija el ancho del título del eje X cuando a su lado hay algo en lo que no debe crecer."""
    if log:
        verticales = [(v, _log_pos(v, y_top, y_bottom)) for v in _decades(y_top, y_bottom)]
        horizontales = [(v, _log_pos(v, x_top, x_bottom)) for v in _decades(x_top, x_bottom)]
    else:
        verticales = [(y_top * i / TICKS, i / TICKS) for i in range(TICKS + 1)]
        horizontales = [(x_top * i / TICKS, i / TICKS) for i in range(TICKS + 1)]

    tiny = THEME.typography.tiny
    for valor, t in verticales:
        y = caja.h - caja.h * t
        _grid_line(scene, 0.0, y, caja.w, 1.0)
        texto = _tick_text(valor)
        scene.labels.append(Label(
            text=texto, x=-12.0, y=y, color=THEME.palette.ink_faint, size=tiny,
            align="right", max_width=text_width(texto, tiny)))
    for valor, t in horizontales:
        x = caja.w * t
        _grid_line(scene, x, 0.0, 1.0, caja.h)
        scene.labels.append(Label(
            text=_tick_text(valor), x=x, y=caja.h + 28.0, color=THEME.palette.ink_faint,
            size=tiny, align="center", max_width=max(40.0, caja.w / TICKS - 24.0)))

    small = THEME.typography.small
    scene.labels.append(Label(
        text=x_title, x=caja.w / 2, y=caja.h + 60.0, color=THEME.palette.ink_dim,
        size=small, align="center", max_width=x_title_max or text_width(x_title, small),
        grow=not x_title_max))
    # El del eje vertical encima del área, pegado a su esquina: no ensancha el margen izquierdo.
    scene.labels.append(Label(
        text=y_title, x=0.0, y=-24.0, color=THEME.palette.ink_dim, size=small,
        max_width=text_width(y_title, small), grow=True))


# ── 5 · el mapa de calor ────────────────────────────────────────────────────
def hotspot_map(view: ProjectView, painter: ColorScheme,
                size: tuple[float, float] | None = None) -> Scene:
    """Cada archivo, un punto: cuánto cambia contra cuánto mide; sin git, de cuántos depende."""
    scene = Scene(mode="calor")
    files = [f for f in view.files if f.lines > 0]
    churn = view.churn
    # Con commits que no distinguen a nadie (un clon de un solo commit, un repositorio recién
    # creado) todos caían en la misma columna: entonces el eje es de cuántos dependen.
    historial = any(churn.get(f.path, 0) > 0 for f in files)
    by_commits = any(churn.get(f.path, 0) > 1 for f in files)

    if not files:
        _heading(scene, "MAPA DE CALOR", "No hay ningún archivo que medir.", "")
        return scene.index()

    side = size is not None and size[0] >= SIDE_LIST_MIN
    if size is None:
        caja = _Caja(PLOT_W, PLOT_H)
    elif side:
        caja = _Caja(_clamp(size[0] * 0.62 - 90.0, 420.0, PLOT_W),
                     _clamp(size[1] - 215.0, 200.0, PLOT_H))
    else:
        caja = _Caja(_clamp(size[0] - 100.0, 300.0, PLOT_W), _clamp(size[1] - 380.0, 150.0, PLOT_H))
    fila = NAME_ROW if size is None else 30.0

    def _x_of(path: str) -> int:
        return churn.get(path, 0) if by_commits else view.graph.fan_in.get(path, 0)

    # Techos sin redondear: en logarítmico las marcas ya son potencias de diez.
    x_top = float(max((_x_of(f.path) for f in files), default=1)) or 1.0
    y_top = float(max(f.lines for f in files))
    x_bottom = _log_floor(min(_x_of(f.path) for f in files))
    y_bottom = _log_floor(min(f.lines for f in files))

    x_title = ("veces que ha cambiado  ·  commits que lo tocan" if by_commits else
               "cuántos archivos dependen de él  ·  el historial de git no los distingue" if historial else
               "cuántos archivos dependen de él  ·  sin historial de git a mano")
    _heading(
        scene, "MAPA DE CALOR",
        "Los dos ejes van en potencias de diez: con escala lineal, dos "
        "archivos de diecisiete mil líneas aplastan a los otros trescientos "
        "contra el suelo y no se ve nada. Las dos rayas son las medianas.",
        "cada punto es un archivo  ·  azul = está en un grupo enredado  ·  "
        "rojo = tiene una dependencia contra las capas  ·  los que caen en "
        "el mismo sitio se apartan una celda para no taparse",
        width=caja.w if size is None else size[0] - 40.0, lift=8.0)
    _axes(scene, caja, x_top, y_top, x_title, "líneas del archivo ↑", log=True,
          x_bottom=x_bottom, y_bottom=y_bottom, x_title_max=caja.w + 100.0 if side else 0.0)

    if GIANT_LINES <= y_top:
        # La raya de los gigantes: se ve cuántos pasan del umbral sin contarlos en una lista.
        giant_y = caja.h - caja.h * _log_pos(GIANT_LINES, y_top, y_bottom)
        _grid_line(scene, 0.0, giant_y, caja.w, 1.0, THEME.palette.ink_dim)
        scene.labels.append(Label(
            text=f"{GIANT_LINES} líneas", x=caja.w + 12.0, y=giant_y,
            color=THEME.palette.ink_dim, size=THEME.typography.tiny, align="left",
            max_width=110.0 if side else text_width(f"{GIANT_LINES} líneas", THEME.typography.tiny),
            grow=not side))

    cyclic = view.graph.cyclic_nodes
    breaking = {v.src for v in view.architecture.violations}

    # Las medianas parten el mapa en cuatro: arriba a la derecha es lo que importa.
    medio_x = sorted(_x_of(f.path) for f in files)[len(files) // 2]
    medio_y = sorted(f.lines for f in files)[len(files) // 2]
    if 0 < medio_x < x_top:
        _grid_line(scene, caja.w * _log_pos(medio_x, x_top, x_bottom), 0.0, 1.0, caja.h,
                   THEME.palette.border_strong)
    if 0 < medio_y < y_top:
        _grid_line(scene, 0.0, caja.h - caja.h * _log_pos(medio_y, y_top, y_bottom), caja.w, 1.0,
                   THEME.palette.border_strong)

    # De mayor a menor: el grande conserva su celda y se apartan los pequeños.
    cols, rows = int(caja.w // DOT_STEP), int(caja.h // DOT_STEP)
    taken: set[tuple[int, int]] = set()
    for row in sorted(files, key=lambda f: (-f.lines, f.path)):
        x_value = _x_of(row.path)
        px = caja.w * _log_pos(x_value, x_top, x_bottom)
        py = caja.h - caja.h * _log_pos(row.lines, y_top, y_bottom)
        cell = _free_cell(taken, int(px // DOT_STEP), int(py // DOT_STEP), cols, rows)
        taken.add(cell)
        # El color dice el ESTADO, no el papel: con los colores de papel la leyenda mentiría.
        if row.path in cyclic:
            color = THEME.palette.info
        elif row.path in breaking:
            color = THEME.palette.danger
        else:
            color = THEME.palette.ink_faint
        scene.add_node(Node(
            path=row.path, label=view.nombre(row.path),
            x=cell[0] * DOT_STEP + DOT_STEP / 2, y=cell[1] * DOT_STEP + DOT_STEP / 2,
            color=color, shape=NodeShape.DOT, width=DOT, height=DOT, radius=DOT / 2,
            group=row.layer, role=row.role.value, lang=row.lang,
            detail=f"{row.lines} líneas · {x_value}"))

    _worst(scene, caja, files, _x_of, x_top, y_top, by_commits, cyclic, breaking, side, fila, view.nombre)
    return scene.index()


def _worst(scene: Scene, caja: _Caja, files, x_of, x_top: float, y_top: float,
           by_commits: bool, cyclic, breaking, side: bool, fila: float = NAME_ROW,
           nombre=lambda p: p.rsplit("/", 1)[-1]) -> None:
    """Los más arriba a la derecha, con nombre: la gráfica pasa de describir a señalar."""
    if not files:
        return
    ranking = sorted(
        files,
        key=lambda f: (-_log_pos(x_of(f.path), x_top) * _log_pos(f.lines, y_top),
                       -f.lines, f.path))[:NAMED]
    # Si ni el primero se ha movido nunca, cualquier orden sería inventado.
    if x_of(ranking[0].path) <= 0:
        return

    tiny, small = THEME.typography.tiny, THEME.typography.small
    cabecera = "LOS QUE MÁS CUESTA TOCAR"
    if side:
        x0, y = caja.w + 130.0, 0.0
    else:
        x0, y = 0.0, caja.h + 108.0
    scene.labels.append(Label(
        text=cabecera, x=x0, y=y, color=THEME.palette.ink_faint, size=tiny, bold=True,
        max_width=text_width(cabecera, tiny, True), grow=True))
    unidad = "cambios" if by_commits else "dependientes"
    detalle_x = x0 + (200.0 if side else _clamp(caja.w * 0.5, 200.0, 360.0))
    for i, row in enumerate(ranking):
        # La cabecera crece hacia la derecha: la primera fila, al menos a un renglón entero.
        y += max(fila, HEAD_LINE + 2.0) if i == 0 else fila
        marca = ("en un grupo enredado" if row.path in cyclic
                 else "rompe las capas" if row.path in breaking else "")
        color = (THEME.palette.info if row.path in cyclic
                 else THEME.palette.danger if row.path in breaking
                 else THEME.palette.ink)
        texto = f"{i + 1}   {nombre(row.path)}"
        scene.labels.append(Label(
            text=texto, x=x0, y=y, color=color, size=small, max_width=detalle_x - x0 - 12.0))
        detalle = f"{row.lines} líneas · {x_of(row.path)} {unidad}" + (f" · {marca}" if marca else "")
        scene.labels.append(Label(
            text=detalle, x=detalle_x, y=y, color=THEME.palette.ink_dim, size=tiny,
            max_width=text_width(detalle, tiny), grow=True))


# ── 6 · el reparto ──────────────────────────────────────────────────────────
#: Alto de fila, grosor de la barra y largo de la barra al 100 %, por omisión.
ROW_H = 52.0
BAR_H = 12.0
BAR_MAX = 880.0
BLOCK_GAP = 96.0


def _fila_reparto(scene: Scene, y: float, nombre: str, color: str, share: float,
                  cifra: str, bar_max: float) -> None:
    """Una fila: el nombre a la izquierda, la barra sobre su pista del 100 % y la cifra debajo."""
    tiny, small = THEME.typography.tiny, THEME.typography.small
    scene.frames.append(Frame(x=0.0, y=y, width=bar_max, height=BAR_H,
                              color=THEME.palette.overlay, label="pista", fill=1.0))
    _bar(scene, 0.0, y, bar_max * share, BAR_H, color, strength=0.75)
    scene.labels.append(Label(
        text=nombre, x=-14.0, y=y + BAR_H / 2, color=color, size=small, bold=True,
        align="right", max_width=text_width(nombre, small, True), grow=True))
    scene.labels.append(Label(
        text=cifra, x=0.0, y=y + BAR_H + 12.0, color=THEME.palette.ink_dim, size=tiny,
        max_width=text_width(cifra, tiny), grow=True))


def zone_bars(view: ProjectView, painter: ColorScheme,
              size: tuple[float, float] | None = None) -> Scene:
    """En qué se ha gastado el proyecto: por zona (corte gordo) y por papel (fino)."""
    scene = Scene(mode="reparto")
    files = view.files
    if not files:
        _heading(scene, "REPARTO", "No hay ningún archivo que repartir.", "")
        return scene.index()

    total_lines = sum(f.lines for f in files) or 1
    total_files = len(files) or 1
    zones: dict[str, list] = {}
    for row in files:
        zones.setdefault(row.role.zone, []).append(row)
    counts = view.overview.roles

    por_zona = []
    for zone in ZONE_ORDER:
        group = zones.get(zone)
        if group:
            lines = sum(f.lines for f in group)
            share = lines / total_lines
            por_zona.append((zone, painter.group(zone, ZONE_ORDER), share,
                             f"{files_text(len(group))} · {lines} líneas · {round(share * 100)} %"))
    por_papel = []
    for role in ROLE_ORDER:
        count = counts.get(role, 0)
        if count:
            share = count / total_files
            por_papel.append((role.value, ROLE_COLORS.get(role, THEME.palette.ink_faint), share,
                              f"{files_text(count)} · {round(share * 100)} %"))

    bar_max, row_h, gap = BAR_MAX, ROW_H, BLOCK_GAP
    if size is not None:
        # La barra se queda con todo el ancho que no ocupan los nombres de la izquierda.
        margen = max(text_width(nombre, THEME.typography.small, True) for nombre, *_ in por_zona + por_papel)
        bar_max = _clamp(size[0] - margen - 34.0, 160.0, BAR_MAX)
        row_h = _clamp((size[1] - 250.0) / max(1, len(por_zona) + len(por_papel)), 40.0, ROW_H)
        gap = row_h * 1.5

    _heading(
        scene, "REPARTO",
        "Clasificado por lo que hace cada archivo por dentro, no por la "
        "carpeta donde está. La barra mide líneas; el número, archivos.",
        "arriba, el corte gordo (zonas)  ·  abajo, el papel exacto de cada archivo",
        width=bar_max)

    tiny = THEME.typography.tiny
    y = 0.0
    for titulo, filas in (("POR ZONA", por_zona), ("POR PAPEL", por_papel)):
        if titulo == "POR PAPEL":
            y += gap
        scene.labels.append(Label(
            text=titulo, x=-14.0, y=y - 26.0, color=THEME.palette.ink_faint, size=tiny,
            bold=True, align="right", max_width=text_width(titulo, tiny, True), grow=True))
        for nombre, color, share, cifra in filas:
            _fila_reparto(scene, y, nombre, color, share, cifra, bar_max)
            y += row_h
    return scene.index()


# ── 7 · los tamaños ─────────────────────────────────────────────────────────
#: Los cortes en líneas: tres para la franja donde vive casi todo y el último, el umbral de gigante.
BUCKETS: tuple[int, ...] = (50, 150, 300, 600, 1000, GIANT_LINES)
COLUMN_W = 118.0
COLUMN_GAP = 46.0
COLUMN_MAX_H = 520.0


def size_histogram(view: ProjectView, painter: ColorScheme,
                   size: tuple[float, float] | None = None) -> Scene:
    """Cuántos archivos hay de cada tamaño, cada columna partida por zona."""
    scene = Scene(mode="lineas")
    files = view.files
    if not files:
        _heading(scene, "TAMAÑOS", "No hay ningún archivo que medir.", "")
        return scene.index()

    edges = list(BUCKETS)
    names = [f"≤ {edges[0]}"]
    names += [f"{edges[i] + 1}–{edges[i + 1]}" for i in range(len(edges) - 1)]
    names.append(f"> {edges[-1]}")

    col_w, col_gap, max_h = COLUMN_W, COLUMN_GAP, COLUMN_MAX_H
    if size is not None:
        total = _clamp(size[0] - 40.0, 440.0, len(names) * COLUMN_W + (len(names) - 1) * COLUMN_GAP)
        step = total / (len(names) - 0.28)
        col_w, col_gap = step * 0.72, step * 0.28
        max_h = _clamp(size[1] - 260.0, 150.0, COLUMN_MAX_H)
    step = col_w + col_gap
    ancho = len(names) * step - col_gap

    columns: list[dict[str, int]] = [{} for _ in names]
    for row in files:
        index = len(edges)
        for i, edge in enumerate(edges):
            if row.lines <= edge:
                index = i
                break
        bucket = columns[index]
        bucket[row.role.zone] = bucket.get(row.role.zone, 0) + 1

    tallest = max((sum(c.values()) for c in columns), default=0) or 1

    # La leyenda, un rótulo por zona en su color; si no cabe en un renglón, sube otro.
    tiny = THEME.typography.tiny
    renglones: list[list[tuple[str, str, float]]] = [[]]
    x = 0.0
    for zone in ZONE_ORDER:
        texto = f"■ {zone}"
        w = text_width(texto, tiny) * 1.3
        if x and x + w > ancho:
            renglones.append([])
            x = 0.0
        renglones[-1].append((texto, painter.group(zone, ZONE_ORDER), x))
        x += w + 24.0
    for i, fila in enumerate(renglones):
        for texto, color, lx in fila:
            scene.labels.append(Label(
                text=texto, x=lx, y=UNITS_Y - HEAD_LINE * (len(renglones) - 1 - i),
                color=color, size=tiny, align="left", max_width=text_width(texto, tiny) * 1.3))

    _heading(
        scene, "TAMAÑOS",
        f"Cuántos archivos hay de cada tamaño. La última columna son los que "
        f"ya no se leen de una vez: más de {GIANT_LINES} líneas.", "",
        width=ancho, lift=HEAD_LINE * (len(renglones) - 1))

    for i, (name, bucket) in enumerate(zip(names, columns)):
        total = sum(bucket.values())
        x = i * step
        height = max_h * total / tallest
        top = max_h - height
        cursor = top
        for zone in ZONE_ORDER:
            count = bucket.get(zone, 0)
            if not count:
                continue
            slice_h = height * count / total
            _bar(scene, x, cursor, col_w, slice_h, painter.group(zone, ZONE_ORDER))
            cursor += slice_h
        # La columna vacía también: una raya al ras dice «aquí no hay ninguno».
        _grid_line(scene, x, max_h, col_w, 1.0)
        scene.labels.append(Label(
            text=str(total), x=x + col_w / 2, y=top - 20.0,
            color=THEME.palette.ink if total else THEME.palette.ink_faint,
            size=THEME.typography.small, bold=bool(total), align="center", max_width=col_w))
        gigante = i == len(names) - 1
        scene.labels.append(Label(
            text=name, x=x + col_w / 2, y=max_h + 24.0,
            color=THEME.palette.ink if gigante else THEME.palette.ink_faint,
            size=tiny, bold=gigante, align="center", max_width=step - 4.0))
    scene.labels.append(Label(
        text="líneas por archivo", x=ancho / 2, y=max_h + 56.0, color=THEME.palette.ink_dim,
        size=THEME.typography.small, align="center",
        max_width=text_width("líneas por archivo", THEME.typography.small), grow=True))
    return scene.index()


CHARTS = {
    "calor": hotspot_map,
    "reparto": zone_bars,
    "lineas": size_histogram,
}
