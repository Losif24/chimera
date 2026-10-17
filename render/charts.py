"""charts.py — las vistas que no son un grafo, con las mismas piezas de escena y sin Qt.

CALOR ¿qué archivo me va a doler tocar? · REPARTO ¿en qué se ha gastado el proyecto? · TAMAÑOS ¿cómo se reparten los tamaños?
· HISTORIA ¿hacia dónde va la arquitectura?
"""
from __future__ import annotations

import math
import zlib
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..core.analysis import GIANT_LINES, ProjectView
from ..core.model import ROLE_ORDER, ZONE_ORDER
from .scene import BARRA_PREFIJO, Frame, Label, Link, Node, NodeShape, Scene, files_text, text_width
from .theme import ROLE_COLORS, THEME

if TYPE_CHECKING:                       # pragma: no cover - sólo para tipos
    from .layout import ColorScheme

#: El área de datos por omisión (PNG, línea de órdenes); en la ventana se ajusta al lienzo.
PLOT_W = 1180.0
PLOT_H = 620.0

#: Diámetro máximo de un punto del mapa de calor; con cientos de archivos encoge (`_diametro`).
DOT = 11.0

#: Radio y opacidad del halo que deja cada archivo: los halos se suman, así que donde se
#: amontonan brilla más.  Es el «calor» del mapa, sin celdas que no caen en ningún valor.
HALO = 13.0
HALO_ALFA = 0.075
#: Con muchos archivos, cada halo más tenue: si no, trescientos en la misma columna son una
#: mancha blanca que tapa los puntos (la luz total se reparte entre todos).
HALO_LUZ = 8.0

#: Margen interior de los ejes del mapa de calor: el archivo de 1 commit o de 1 línea queda
#: dentro del área y no sobre la raya del borde.
MARGEN_EJE = 0.045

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


def _marcas_log(top: float, bottom: float, largo: float) -> list[float]:
    """Las potencias de diez y, si sobra sitio, el 2 y el 5 de cada una: con dos décadas en
    quinientos píxeles, «1 · 10 · 77» no dejaba leer si un punto está en 3 o en 30."""
    marcas = _decades(top, bottom)
    if largo / max(1, len(marcas)) < 150.0:
        return marcas
    extra = []
    paso = max(1.0, bottom)
    while paso < top:
        for k in (2.0, 5.0):
            v = paso * k
            if bottom < v < top * 0.8:
                extra.append(v)
        paso *= 10.0
    return sorted(set(marcas) | set(extra))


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


#: Archivos que enseña la ficha de una barra al pasar el ratón.
FICHA_ARCHIVOS = 10


def _barra_viva(scene: Scene, gid: str, titulo: str, resumen: str, color: str,
                x: float, y: float, ancho: float, alto: float, filas, nombre) -> None:
    """Hace sensible una barra ya dibujada: al señalarla sale su ficha con los archivos más grandes
    (`filas`, de mayor a menor) y al pulsar uno se elige.  Una barra fina conserva un alto mínimo
    para poder acertarla."""
    alto = max(alto, 22.0)
    ruta = BARRA_PREFIJO + gid
    scene.add_node(Node(path=ruta, label="", x=x + ancho / 2, y=y + alto / 2, color=color,
                        shape=NodeShape.BARRA, width=max(ancho, 6.0), height=alto, detail=resumen))
    scene.grupos[ruta] = {
        "titulo": titulo, "resumen": resumen, "color": color, "total": len(filas),
        "archivos": [{"path": f.path, "name": nombre(f.path), "detalle": f"{f.lines} líneas"}
                     for f in filas[:FICHA_ARCHIVOS]],
    }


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


def _axes(scene: Scene, caja: _Caja, x_top: float, y_top: float, x_title: str, y_title: str,
          log: bool = False, x_bottom: float = 0.0, y_bottom: float = 0.0,
          x_title_max: float = 0.0, margen: float = 0.0) -> None:
    """Rejilla, marcas y nombres de eje; ningún texto dentro del área de datos.

    `x_title_max` fija el ancho del título del eje X cuando a su lado hay algo en lo que no debe crecer.
    `margen`: la parte de cada eje que queda libre en los extremos (ver `MARGEN_EJE`)."""
    if log:
        def dentro(t: float) -> float:
            return margen + (1.0 - 2.0 * margen) * t
        verticales = [(v, dentro(_log_pos(v, y_top, y_bottom)))
                      for v in _marcas_log(y_top, y_bottom, caja.h)]
        horizontales = [(v, dentro(_log_pos(v, x_top, x_bottom)))
                        for v in _marcas_log(x_top, x_bottom, caja.w)]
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
def _diametro(archivos: int) -> float:
    """Con cientos de puntos, más finos: el fondo ya dice dónde se amontonan."""
    return DOT if archivos <= 60 else 8.0 if archivos <= 200 else 6.0


def _azar(path: str, sal: str) -> float:
    """Un número de −1 a 1 que depende sólo de la ruta: el mismo proyecto da el mismo dibujo."""
    return (zlib.crc32(f"{sal}:{path}".encode("utf-8")) % 20001) / 10000.0 - 1.0


def hotspot_map(view: ProjectView, painter: ColorScheme,
                size: tuple[float, float] | None = None) -> Scene:
    """Cada archivo, un punto EN SU VALOR: cuánto cambia contra cuánto mide; sin git, de cuántos
    depende.  Debajo, el calor: cuántos archivos caen en cada trozo del plano.

    Antes los puntos empatados se apartaban en espiral a la celda libre más cercana, y con 355
    archivos en trece filas de celdas eso los mandaba lejos: uno de 423 líneas salía en la fila de
    las diez mil.  Ahora un punto sólo se mueve dentro de la franja de su propio valor."""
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
    util_w, util_h = caja.w * (1.0 - 2.0 * MARGEN_EJE), caja.h * (1.0 - 2.0 * MARGEN_EJE)

    def px_de(valor: float) -> float:
        return caja.w * MARGEN_EJE + util_w * _log_pos(valor, x_top, x_bottom)

    def py_de(valor: float) -> float:
        return caja.h - caja.h * MARGEN_EJE - util_h * _log_pos(valor, y_top, y_bottom)

    x_title = ("veces que ha cambiado  ·  commits que lo tocan" if by_commits else
               "cuántos archivos dependen de él  ·  el historial de git no los distingue" if historial else
               "cuántos archivos dependen de él  ·  sin historial de git a mano")
    # Las medianas parten el mapa en cuatro: arriba a la derecha, sombreado, es lo que importa.
    medio_x = sorted(_x_of(f.path) for f in files)[len(files) // 2]
    medio_y = sorted(f.lines for f in files)[len(files) // 2]
    separan = x_bottom < medio_x < x_top and y_bottom < medio_y < y_top
    calientes = sorted((f for f in files if _x_of(f.path) > medio_x and f.lines > medio_y),
                       key=lambda f: (-_log_pos(_x_of(f.path), x_top) * _log_pos(f.lines, y_top), f.path))
    eje = "cambia más" if by_commits else "tiene más dependientes"
    if separan and calientes:
        uno = len(calientes) == 1
        lectura = (f"{files_text(len(calientes))} {'es' if uno else 'son'} a la vez "
                   f"{'grande' if uno else 'grandes'} y de los que más se {'toca' if uno else 'tocan'} "
                   f"(zona sombreada); el primero, {view.nombre(calientes[0].path)}.")
    else:
        lectura = f"Arriba = más líneas; a la derecha = {eje}. Ninguno destaca en las dos cosas a la vez."
    _heading(
        scene, "MAPA DE CALOR",
        lectura + " Pasa el ratón por un punto para ver su ficha.",
        "ejes en potencias de diez (si no, dos gigantes aplastan al resto)  ·  rayas = medianas  ·  "
        "azul = grupo enredado  ·  rojo = contra las capas  ·  resplandor = amontonados",
        width=caja.w if size is None else size[0] - 40.0, lift=8.0)

    _axes(scene, caja, x_top, y_top, x_title, "líneas del archivo ↑", log=True,
          x_bottom=x_bottom, y_bottom=y_bottom, x_title_max=caja.w + 100.0 if side else 0.0,
          margen=MARGEN_EJE)

    if GIANT_LINES <= y_top:
        # La raya de los gigantes: se ve cuántos pasan del umbral sin contarlos en una lista.
        giant_y = py_de(GIANT_LINES)
        _grid_line(scene, 0.0, giant_y, caja.w, 1.0, THEME.palette.ink_dim)
        scene.labels.append(Label(
            text=f"{GIANT_LINES} líneas", x=caja.w + 12.0, y=giant_y,
            color=THEME.palette.ink_dim, size=THEME.typography.tiny, align="left",
            max_width=110.0 if side else text_width(f"{GIANT_LINES} líneas", THEME.typography.tiny),
            grow=not side))

    cyclic = view.graph.cyclic_nodes
    breaking = {v.src for v in view.architecture.violations}

    qx, qy = px_de(medio_x), py_de(medio_y)
    if 0 < medio_x < x_top:
        _grid_line(scene, qx, 0.0, 1.0, caja.h, THEME.palette.border_strong)
    if 0 < medio_y < y_top:
        _grid_line(scene, 0.0, qy, caja.w, 1.0, THEME.palette.border_strong)
    # Sólo si las dos medianas separan de verdad: con la mitad de los archivos en 1 commit, la
    # mediana es el mínimo y la «zona caliente» era medio mapa.
    if separan:
        scene.frames.append(Frame(x=qx, y=0.0, width=caja.w - qx, height=qy, color=THEME.palette.danger,
                                  fill=0.05, borde=False))
        rotulo = "sombreado: más grande y más movido que la mitad"
        scene.labels.append(Label(text=rotulo, x=caja.w, y=-24.0, color=THEME.palette.ink_faint,
                                  size=THEME.typography.tiny, align="right",
                                  max_width=text_width(rotulo, THEME.typography.tiny), grow=True))

    # Cada punto en su valor; los empatados se reparten DENTRO de la franja de su valor (hasta
    # medio camino del siguiente), nunca en la de otro.  De mayor a menor: los grandes, encima.
    diametro = _diametro(len(files))
    radio = diametro / 2
    luz = _clamp(HALO_LUZ / len(files), 0.02, HALO_ALFA)
    donde: dict[str, tuple[float, float]] = {}
    for row in sorted(files, key=lambda f: (f.lines, f.path)):
        x_value = _x_of(row.path)
        px, py = px_de(x_value), py_de(row.lines)
        hueco = min(abs(px_de(x_value + 1) - px) * 0.42, 14.0)
        px += _azar(row.path, "x") * hueco
        py += _azar(row.path, "y") * 2.5
        px = _clamp(px, radio, caja.w - radio)
        py = _clamp(py, radio, caja.h - radio)
        donde[row.path] = (px, py)
        # El halo: suma luz con los vecinos; recortado al área para no pintar sobre los ejes.
        halo = min(HALO, px, py, caja.w - px, caja.h - py) + radio
        scene.frames.append(Frame(x=px - halo, y=py - halo, width=2 * halo, height=2 * halo,
                                  color=THEME.palette.ink, fill=luz, borde=False, redondo=True))
        # El color dice el ESTADO, no el papel: con los colores de papel la leyenda mentiría.
        if row.path in cyclic:
            color = THEME.palette.info
        elif row.path in breaking:
            color = THEME.palette.danger
        else:
            color = THEME.palette.ink_faint
        scene.add_node(Node(
            path=row.path, label=view.nombre(row.path), x=px, y=py,
            color=color, shape=NodeShape.DOT, width=diametro, height=diametro, radius=radio,
            group=row.layer, role=row.role.value, lang=row.lang,
            detail=f"{row.lines} líneas · {x_value}"))

    recientes = view.repo.churn_reciente if by_commits else {}
    dias = view.ventana_dias

    def _tendencia(path: str) -> str:
        """Si se está calentando o se ha enfriado: lo caro que además se mueve ahora es lo urgente."""
        t = view.tendencia(path) if by_commits and dias else 0
        if t > 0:
            return f"▲ {recientes.get(path, 0)} en {dias} días"
        return f"▼ quieto {dias} días" if t < 0 else ""

    _worst(scene, caja, files, _x_of, x_top, y_top, by_commits, cyclic, breaking, side, fila,
           view.nombre, _tendencia, donde)
    return scene.index()


def _worst(scene: Scene, caja: _Caja, files, x_of, x_top: float, y_top: float,
           by_commits: bool, cyclic, breaking, side: bool, fila: float = NAME_ROW,
           nombre=lambda p: p.rsplit("/", 1)[-1], tendencia=lambda p: "",
           donde: dict[str, tuple[float, float]] | None = None) -> None:
    """Los más arriba a la derecha, con nombre y con su número también SOBRE el mapa: la gráfica
    pasa de describir a señalar, y la lista se lee contra los puntos."""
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
        pulso = tendencia(row.path)
        if pulso:
            detalle += f" · {pulso}"
        scene.labels.append(Label(
            text=detalle, x=detalle_x, y=y, color=THEME.palette.ink_dim, size=tiny,
            max_width=text_width(detalle, tiny), grow=True))
        if donde and row.path in donde:
            # Un aro y el mismo número junto a su punto, del lado que tenga sitio y dentro del área.
            px, py = donde[row.path]
            scene.frames.append(Frame(x=px - 8.0, y=py - 8.0, width=16.0, height=16.0, color=color,
                                      fill=0.0001, redondo=True))
            izquierda = px > caja.w - 30.0
            scene.labels.append(Label(
                text=str(i + 1), x=px - 12.0 if izquierda else px + 12.0, y=max(8.0, py - 10.0),
                color=color, size=tiny, bold=True, align="right" if izquierda else "left",
                max_width=text_width(str(i + 1), tiny, True), grow=True))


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
                             f"{files_text(len(group))} · {lines} líneas · {round(share * 100)} %",
                             sorted(group, key=lambda f: (-f.lines, f.path))))
    por_papel = []
    for role in ROLE_ORDER:
        count = counts.get(role, 0)
        if count:
            share = count / total_files
            por_papel.append((role.value, ROLE_COLORS.get(role, THEME.palette.ink_faint), share,
                              f"{files_text(count)} · {round(share * 100)} %",
                              sorted((f for f in files if f.role is role), key=lambda f: (-f.lines, f.path))))

    bar_max, row_h, gap = BAR_MAX, ROW_H, BLOCK_GAP
    if size is not None:
        # La barra se queda con todo el ancho que no ocupan los nombres de la izquierda.
        margen = max(text_width(nombre, THEME.typography.small, True) for nombre, *_ in por_zona + por_papel)
        bar_max = _clamp(size[0] - margen - 34.0, 160.0, BAR_MAX)
        row_h = _clamp((size[1] - 250.0) / max(1, len(por_zona) + len(por_papel)), 40.0, ROW_H)
        gap = row_h * 1.5

    mayor = max(por_zona, key=lambda z: z[2])
    lectura = (f"{mayor[0]} concentra el {round(mayor[2] * 100)} % de las líneas "
               f"({files_text(len(mayor[4]))}).")
    if len(por_zona) > 1:
        resto = sorted((z for z in por_zona if z is not mayor), key=lambda z: -z[2])[0]
        lectura += f" Le sigue {resto[0]} con el {round(resto[2] * 100)} %."
    _heading(
        scene, "REPARTO",
        lectura + " Pasa el ratón por una barra para ver sus archivos más grandes.",
        "por lo que hace cada archivo, no por su carpeta  ·  zonas: la barra mide líneas  ·  "
        "papeles: la barra mide archivos",
        width=bar_max)

    tiny = THEME.typography.tiny
    y = 0.0
    for titulo, filas in (("POR ZONA", por_zona), ("POR PAPEL", por_papel)):
        if titulo == "POR PAPEL":
            y += gap
        scene.labels.append(Label(
            text=titulo, x=-14.0, y=y - 26.0, color=THEME.palette.ink_faint, size=tiny,
            bold=True, align="right", max_width=text_width(titulo, tiny, True), grow=True))
        for nombre, color, share, cifra, grupo in filas:
            _fila_reparto(scene, y, nombre, color, share, cifra, bar_max)
            _barra_viva(scene, f"{titulo}/{nombre}", nombre, cifra, color, 0.0, y - 4.0,
                        bar_max, BAR_H + 26.0, grupo, view.nombre)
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
    en_columna: list[list] = [[] for _ in names]
    for row in files:
        index = len(edges)
        for i, edge in enumerate(edges):
            if row.lines <= edge:
                index = i
                break
        en_columna[index].append(row)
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

    gigantes = en_columna[-1]
    mediana = sorted(f.lines for f in files)[len(files) // 2]
    todas = sum(f.lines for f in files) or 1
    if gigantes:
        uno = len(gigantes) == 1
        parte = round(100 * sum(f.lines for f in gigantes) / todas)
        lectura = (f"{files_text(len(gigantes))} de {len(files)} pasa{'' if uno else 'n'} de "
                   f"{GIANT_LINES} líneas y guarda{'' if uno else 'n'} el {parte} % del código.")
    else:
        lectura = f"Ninguno pasa de {GIANT_LINES} líneas: todo se lee de una vez."
    _heading(
        scene, "TAMAÑOS",
        f"{lectura} La mitad mide {mediana} líneas o menos. Pasa el ratón por una columna para ver sus archivos.",
        "", width=ancho, lift=HEAD_LINE * (len(renglones) - 1))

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
        if total:
            grupo = sorted(en_columna[i], key=lambda f: (-f.lines, f.path))
            _barra_viva(scene, f"tamano/{name}", f"{name} líneas",
                        f"{files_text(total)} · {round(100 * total / len(files))} % de los archivos",
                        THEME.palette.ink, x, top, col_w, max_h - top, grupo, view.nombre)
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


# ── 7 · la historia ─────────────────────────────────────────────────────────
#: Las medidas de la historia, de arriba abajo: (campo de `tiempo.Foto`, nombre, tinta, unidad).
#: El color dice el estado, como en el mapa de calor: azul enredado, rojo contra las capas.
MEDIDAS = (
    ("archivos", "Archivos", "ink", ""),
    ("dependencias", "Dependencias", "ink", ""),
    ("ciclos", "Grupos enredados", "info", ""),
    ("atras", "Contra las capas", "danger", ""),
    ("salud", "Salud de las capas", "ink", "%"),
)
FILA_H = 92.0
#: Lo que ocupa, a la izquierda del trazo, la escala (mínimo y máximo de cada fila).
ESCALA_W = 58.0
CIFRA_W = 150.0
#: La columna «fecha  huella» de la lista de commits.
COMMIT_W = 150.0


def evolucion(fotos, nombre: str, size: tuple[float, float] | None = None,
              aviso: str = "") -> Scene:
    """Una fila por medida y un punto por commit: sube, baja o se queda, sin ejes que leer.

    `fotos` son `tiempo.Foto` del más viejo al último.  Sin fotos se dibuja el esqueleto —las
    filas vacías— con `aviso` en medio (calculando, sin historial de git…): la vista no salta
    de tamaño cuando llegan los datos."""
    scene = Scene(mode="historia")
    ancho = PLOT_W if size is None else _clamp(size[0] - 80.0, 480.0, PLOT_W)
    # El nombre de cada medida va ENCIMA de su línea: en un lienzo estrecho, una columna de
    # nombres a la izquierda se comía la mitad del trazo y los cortaba («Grupos enred…»).
    cifra_w = _clamp(ancho * 0.16, 90.0, CIFRA_W)
    # En la ventana, las filas se llevan dos tercios del alto y la lista de commits lo que sobre
    # (sólo los últimos que quepan): con todo, la gráfica se alejaba y la letra se hacía ilegible.
    if size is None:
        fila_h, en_lista = FILA_H, len(fotos or ())
    else:
        disponible = size[1] - 200.0
        fila_h = _clamp(disponible * 0.66 / len(MEDIDAS), 66.0, FILA_H)
        en_lista = int((disponible - fila_h * len(MEDIDAS) - 50.0) // 20.0)
        en_lista = en_lista if en_lista >= 3 else 0
    trazo_h = fila_h - 50.0
    x0, x1 = ESCALA_W, ancho - cifra_w
    tiny, small = THEME.typography.tiny, THEME.typography.small

    if fotos:
        titulo = (f"{nombre}: {len(fotos)} commits, del {_dia(fotos[0].fecha)} al {_dia(fotos[-1].fecha)}. "
                  "Cada fila es una medida con su propia escala; a la derecha, su valor en el último "
                  "commit y cuánto cambió desde el primero.")
        unidades = aviso or ("cada punto es un commit, en su fecha  ·  azul = grupos de archivos enredados  ·  "
                             "rojo = dependencias que van contra las capas")
    else:
        titulo = (f"{nombre}: la arquitectura commit a commit, medida con las mismas reglas que el mapa. "
                  "Cada commit se indexa una vez y queda guardado.")
        unidades = ""
    _heading(scene, "HISTORIA DE LA ARQUITECTURA", titulo, unidades, width=ancho)

    for fila, (_campo, rotulo, _tinta, _unidad) in enumerate(MEDIDAS):
        top = fila * fila_h
        _grid_line(scene, x0, top + trazo_h + 34.0, x1 - x0, 1.0)
        scene.labels.append(Label(text=rotulo, x=0.0, y=top, color=THEME.palette.ink_dim, size=small,
                                  max_width=text_width(rotulo, small), grow=True))
    if not fotos:
        # El esqueleto: las filas sin datos y, en medio, qué está pasando.
        medio = len(MEDIDAS) * fila_h / 2 - 20.0
        for i, renglon in enumerate(_wrap(aviso or "Sin commits que comparar.", small, x1 - x0 - 40.0)[:3]):
            scene.labels.append(Label(text=renglon, x=(x0 + x1) / 2, y=medio + i * 20.0,
                                      color=THEME.palette.ink if i == 0 else THEME.palette.ink_dim,
                                      size=small, align="center", max_width=x1 - x0 - 20.0))
        return scene.index()

    fechas = [f.fecha for f in fotos]
    span = (max(fechas) - min(fechas)) or 1

    def x_de(fecha: int) -> float:
        return x0 + (x1 - x0) * (fecha - min(fechas)) / span if len(fotos) > 1 else (x0 + x1) / 2

    for fila, (campo, _rotulo, tinta, unidad) in enumerate(MEDIDAS):
        top = fila * fila_h + 24.0              # bajo el nombre de la medida
        color = getattr(THEME.palette, tinta)
        valores = [float(getattr(f, campo)) * (100.0 if unidad == "%" else 1.0) for f in fotos]
        bajo, alto = min(valores), max(valores)

        def y_de(v: float) -> float:
            if alto == bajo:
                return top + trazo_h / 2
            return top + trazo_h - trazo_h * (v - bajo) / (alto - bajo)
        puntos = [(x_de(f.fecha), y_de(v)) for f, v in zip(fotos, valores)]
        for (xa, ya), (xb, yb) in zip(puntos, puntos[1:]):
            scene.add_link(Link(src="", dst="", color=color, width=1.4, alfa=0.85,
                                points=(xa, ya, xa + (xb - xa) / 3, ya + (yb - ya) / 3,
                                        xa + 2 * (xb - xa) / 3, ya + 2 * (yb - ya) / 3, xb, yb)))
        for i, (px, py) in enumerate(puntos):
            ultimo = i == len(puntos) - 1
            lado = 7.0 if ultimo else 4.0
            scene.frames.append(Frame(x=px - lado / 2, y=py - lado / 2, width=lado, height=lado,
                                      color=color, fill=1.0 if ultimo else 0.8))
        # Los extremos de la escala, en gris: sin ellos una fila plana y una que dobla se parecen.
        for v in {bajo, alto}:
            scene.labels.append(Label(text=_cifra(v, unidad), x=x0 - 10.0, y=y_de(v), color=THEME.palette.ink_faint,
                                      size=tiny, align="right", max_width=ESCALA_W - 10.0, grow=True))
        ultimo, primero = valores[-1], valores[0]
        scene.labels.append(Label(text=_cifra(ultimo, unidad), x=x1 + 22.0, y=top + trazo_h / 2 - 8.0,
                                  color=THEME.palette.ink, size=THEME.typography.medium, bold=True,
                                  max_width=cifra_w - 24.0, grow=True))
        cambio = ultimo - primero
        if cambio:
            texto = ("+" if cambio > 0 else "−") + _cifra(abs(cambio), " pt" if unidad else "")
            scene.labels.append(Label(text=texto, x=x1 + 22.0, y=top + trazo_h / 2 + 13.0,
                                      color=THEME.palette.ink_faint, size=tiny, max_width=cifra_w - 24.0,
                                      grow=True))

    # Las fechas, abajo: la primera, la última y las de en medio que quepan sin pisarse.
    base = len(MEDIDAS) * fila_h + 4.0
    ultima_x = -1e9
    for i, f in enumerate(fotos):
        px = x_de(f.fecha)
        extremo = i in (0, len(fotos) - 1)
        if not extremo and (px - ultima_x < 90.0 or x_de(fotos[-1].fecha) - px < 90.0):
            continue
        scene.labels.append(Label(text=_dia(f.fecha), x=px, y=base, color=THEME.palette.ink_faint,
                                  size=tiny, align="center", max_width=86.0))
        ultima_x = px

    # Qué commit es cada punto: fecha, huella y asunto, del último hacia atrás (los que quepan).
    if not en_lista:
        return scene.index()
    y = base + 44.0
    scene.labels.append(Label(text="LOS COMMITS", x=0.0, y=y, color=THEME.palette.ink_faint, size=tiny,
                              bold=True, max_width=text_width("LOS COMMITS", tiny, True), grow=True))
    mostrados = list(reversed(fotos))[:en_lista]
    if len(mostrados) < len(fotos):
        resto = f"y {len(fotos) - len(mostrados)} más, en «ch historia»"
        scene.labels.append(Label(text=resto, x=COMMIT_W, y=y, color=THEME.palette.ink_faint, size=tiny,
                                  max_width=text_width(resto, tiny), grow=True))
    for f in mostrados:
        y += 20.0
        scene.labels.append(Label(text=f"{_dia(f.fecha)}  {f.sha[:7]}", x=0.0, y=y,
                                  color=THEME.palette.ink_dim, size=tiny, max_width=COMMIT_W - 8.0, grow=True))
        # `grow`: al alejarse la letra crece para seguir legible, y el recorte de rutas del pintor
        # dejaba «…/Feat…» en los asuntos con una barra.
        scene.labels.append(Label(text=_recorta(f.asunto or "—", ancho - COMMIT_W, tiny), x=COMMIT_W, y=y,
                                  color=THEME.palette.ink, size=tiny, max_width=ancho - COMMIT_W, grow=True))
    return scene.index()


def _recorta(texto: str, ancho: float, size: float) -> str:
    """Un asunto de commit se lee por el principio: se corta por la derecha, no por el medio."""
    # Con margen: `text_width` estima, y si se queda corta el pintor recorta por el medio.
    ancho *= 0.88
    if text_width(texto, size) <= ancho:
        return texto
    while texto and text_width(texto + "…", size) > ancho:
        texto = texto[:-1]
    return texto.rstrip() + "…"


def historia_guardada(view: ProjectView, painter: "ColorScheme",
                      size: tuple[float, float] | None = None) -> Scene:
    """La historia que ya se calculó de este proyecto, sin indexar nada (la de `ch historia` o
    la de la ventana): dibujar no puede costar minutos de git."""
    from pathlib import Path

    from .. import __version__
    from ..core import tiempo
    from ..core.store import registry
    fotos = tiempo.guardadas(registry.HOME / "tiempo" / registry.slug(Path(view.root)), __version__)
    return evolucion(fotos, view.name, size=size,
                     aviso="" if fotos else "Todavía no se ha calculado: ábrela en ANÁLISIS o usa «ch historia».")


def _dia(fecha: int) -> str:
    """dd/mm/aa en la hora de Bogotá (el reloj del usuario, no UTC)."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    try:
        zona = ZoneInfo("America/Bogota")
    except Exception:                                   # sin base de zonas: UTC−5 fijo
        from datetime import timedelta, timezone
        zona = timezone(timedelta(hours=-5))
    return datetime.fromtimestamp(fecha, zona).strftime("%d/%m/%y")


def _cifra(v: float, unidad: str = "") -> str:
    texto = f"{v:,.0f}".replace(",", ".") if abs(v) >= 10 or v == int(v) else f"{v:.1f}".replace(".", ",")
    return texto + (" %" if unidad == "%" else unidad)


CHARTS = {
    "calor": hotspot_map,
    "reparto": zone_bars,
    "lineas": size_histogram,
    "historia": historia_guardada,
}
