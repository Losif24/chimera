"""
charts.py — las tres vistas que no son un grafo.

Las cuatro de `layout.py` contestan preguntas sobre CONEXIONES: quién depende
de quién, qué se sale de su carpeta, qué toco si cambio esto.  Hay otras tres
preguntas que un proyecto también responde y que hasta ahora sólo se leían como
tabla en los informes —donde hay que sumar columnas con el dedo para
enterarse—:

CALOR     ¿qué archivo me va a doler tocar?  Cada archivo es un punto: cuánto
          cambia contra cuánto mide.  Arriba a la derecha están los grandes que
          además se tocan seguido, que es donde se rompen las cosas.
REPARTO   ¿en qué se ha gastado este proyecto?  La tabla de zonas y papeles del
          Resumen, con la proporción dibujada en vez de escrita.
TAMAÑOS   ¿cómo se reparten los tamaños de archivo?  El informe ya avisa de los
          que pasan de 1500 líneas; esto enseña la distribución entera, que es
          lo que dice si esos gigantes son la excepción o la costumbre.

**Nada aquí es una librería de gráficos.**  Se dibujan con las mismas tres
piezas que las otras vistas —`Node`, `Frame`, `Label`— y las pinta el mismo
`painter.py`, así que salen igual en pantalla, en el PNG exportado y en el
portapapeles, y se pueden probar con una aserción sobre coordenadas en vez de
con una captura de pantalla.  Una barra es un `Frame` con relleno; un punto es
un `Node` pequeño —y por ser un `Node` de verdad, pasar el ratón por encima
dice de qué archivo es en la barra de estado y pulsarlo lo abre, cosa que una
imagen de gráfico no haría—.

Como en `layout.py`: cero Qt en este archivo.
"""
from __future__ import annotations

import math
from typing import TYPE_CHECKING

from ..core.analysis import GIANT_LINES, ProjectView
from ..core.model import ROLE_ORDER, ZONE_ORDER
from .scene import Frame, Label, Node, NodeShape, Scene
from .theme import ROLE_COLORS, THEME

if TYPE_CHECKING:                       # pragma: no cover - sólo para tipos
    from .layout import ColorScheme

#: El área de datos, en unidades de escena.  Del mismo orden que las vistas de
#: tarjetas (una tarjeta mide 172×30) para que cambiar de vista no sea un salto
#: de escala: el encuadre automático deja las tres gráficas con la letra del
#: mismo tamaño aparente que un nombre de archivo en el grafo.
PLOT_W = 1180.0
PLOT_H = 620.0

#: El lado de un punto del mapa de calor, y el paso de la rejilla en la que se
#: reparten.  El paso es mayor que el punto para que dos vecinos se distingan
#: como dos y no como una mancha.
DOT = 11.0
DOT_STEP = 13.0

#: Cuántas celdas como mucho se aparta un punto de la suya cuando está ocupada.
#: Con tope, porque sin él la espiral acaba colocando un archivo de cinco
#: líneas que nunca cambió a la altura de uno de trescientas: el hueco libre
#: más cercano puede quedar lejos, y un punto que aterriza lejos MIENTE sobre
#: sus dos coordenadas, que es peor que taparse con otro. Tres celdas son 39
#: unidades de 1180: menos del 4 % del eje, un error que no cambia ninguna
#: lectura. Pasado el tope se deja donde toca, encima de quien ya estuviera.
SPREAD_REACH = 3

#: Cuántas marcas lleva cada eje, sin contar el cero.
TICKS = 5

#: Cuántos archivos se nombran debajo del mapa de calor.  Seis: los que caben
#: en un vistazo.  Una lista de veinte vuelve a ser una tabla, y una tabla ya
#: hay —la de la pestaña «Riesgo»—; lo que aquí falta es el puñado que hay que
#: mirar HOY.
NAMED = 6
#: Separación entre renglones del listado.  Treinta y cuatro y no veintiséis:
#: una etiqueta puede llegar a dibujarse a 26 unidades de alto cuando la
#: escena se ve alejada, y dos renglones a esa distancia se tocarían.
NAME_ROW = 34.0

#: Los tres huecos de encabezado, medidos desde el borde de arriba del área de
#: datos hacia arriba.  Separados de sobra: `painter._label()` puede llegar a
#: dibujar un texto a 26 unidades de alto cuando la escena se ve alejada, así
#: que dos renglones a menos de 28 de distancia se tocarían justo cuando menos
#: se espera.
TITLE_Y = -116.0
SUBTITLE_Y = -84.0
UNITS_Y = -54.0


# ── piezas compartidas ──────────────────────────────────────────────────────
def _nice_top(value: float) -> float:
    """El techo redondo por encima de `value`: 1, 2, 2.5 o 5 por una potencia
    de diez.

    Sin esto el eje acaba en «847» y las marcas caen en 169,4 · 338,8 · 508,2:
    números que nadie lee.  Con esto acaba en 1000 y las marcas son 200, 400,
    600 — que es lo que se puede comparar de un vistazo contra otro proyecto.
    """
    if value <= 0:
        return float(TICKS)
    if value <= TICKS:
        # Con un techo de 3 y cinco marcas, el eje sale rotulado 0 · 0,6 ·
        # 1,2 · 1,8: decimales para contar archivos, que siempre son enteros.
        return float(TICKS)
    exponent = math.floor(math.log10(value))
    base = 10.0 ** exponent
    for step in (1.0, 2.0, 2.5, 5.0):
        if value <= step * base:
            return step * base
    return 10.0 * base


def _files_text(count: int) -> str:
    """«1 archivo», «13 archivos».  El singular importa: es un rótulo que se
    lee en una imagen que se comparte, no una traza de depuración."""
    return f"{count} archivo{'s' if count != 1 else ''}"


def _text_width(text: str, size: int, bold: bool = False) -> float:
    """Cuánto ocupa un texto, a ojo pero por lo alto.

    `Scene.bounds()` reserva `max_width` para cada etiqueta, así que ponerle a
    todas el ancho del área de datos deja la escena más ancha que su
    contenido: el encuadre automático mete ese vacío en la ventana y el dibujo
    sale más pequeño de lo que cabe —en «reparto» era un tercio del ancho—.

    Medir de verdad exigiría `QFontMetrics`, o sea Qt, o sea romper la regla de
    este archivo.  Se estima por caracteres con un factor GENEROSO (0,62 del
    tamaño de letra, contra ~0,5 real de la Segoe UI): pasarse deja un poco de
    aire de más, quedarse corto recortaría el texto con puntos suspensivos, y
    de los dos errores sólo uno se ve.

    La negrita necesita bastante más —0,80—: con el 0,62 de la redonda, el
    rótulo «LOS QUE MÁS CUESTA TOCAR» salía cortado en «…CUESTA TO…», que es
    justo el error que este cálculo existe para evitar.
    """
    return max(60.0, len(text) * size * (0.80 if bold else 0.62))


def _log_floor(minimo: float) -> float:
    """Dónde empieza un eje logarítmico: la potencia de diez justo por debajo
    del valor más pequeño que hay.

    Si el eje empieza siempre en cero, el tramo entre 0 y el primer dato se
    lleva un pedazo del dibujo para no enseñar nada: en «líneas por archivo»,
    donde el más corto tiene cinco, el tercio de abajo salía en blanco.  Y si
    el mínimo ES cero —«veces que ha cambiado», donde no haberse tocado nunca
    es un dato de los importantes— el eje sigue empezando en cero.
    """
    if minimo <= 0:
        return 0.0
    paso = 1.0
    while paso * 10.0 <= minimo:
        paso *= 10.0
    return paso


def _log_pos(value: float, top: float, bottom: float = 0.0) -> float:
    """De 0 a 1, en escala logarítmica y admitiendo el cero.

    `log10(1 + v)` en vez de `log10(v)`: un archivo con cero cambios existe y
    tiene que caer en el origen, no en menos infinito.
    """
    lo = math.log10(1.0 + max(0.0, bottom))
    hi = math.log10(1.0 + max(bottom, top))
    if hi <= lo:
        return 0.0
    v = math.log10(1.0 + max(bottom, min(top, max(0.0, value))))
    return (v - lo) / (hi - lo)


def _decades(top: float, bottom: float = 0.0) -> list[float]:
    """Las marcas de un eje logarítmico: el suelo, las potencias de diez que
    quepan, y el techo.  Son los números que cualquiera lee sin pensar."""
    marcas = [bottom]
    paso = max(1.0, bottom * 10.0)
    while paso < top:
        if paso > bottom:
            marcas.append(paso)
        paso *= 10.0
    if marcas[-1] < top:
        marcas.append(float(top))
    return marcas


def _tick_text(value: float) -> str:
    """El número de una marca de eje, sin decimales de adorno."""
    if value >= 1000 and value == int(value):
        return f"{int(value):,}".replace(",", " ")
    if value == int(value):
        return str(int(value))
    return f"{value:.1f}".replace(".", ",")


def _heading(scene: Scene, title: str, subtitle: str, units: str) -> None:
    """Los tres renglones de arriba, iguales en las tres gráficas.

    Van como `Label` de la escena y no como texto de la ventana a propósito:
    una gráfica exportada a PNG sin decir qué mide es un dibujo bonito e
    inservible, y el título tiene que viajar dentro de la imagen.
    """
    scene.labels.append(Label(
        text=title, x=0.0, y=TITLE_Y, color=THEME.palette.ink,
        size=THEME.typography.medium, bold=True,
        max_width=_text_width(title, THEME.typography.medium, True)))
    if subtitle:
        scene.labels.append(Label(
            text=subtitle, x=0.0, y=SUBTITLE_Y, color=THEME.palette.ink_dim,
            size=THEME.typography.small,
            max_width=_text_width(subtitle, THEME.typography.small)))
    if units:
        scene.labels.append(Label(
            text=units, x=0.0, y=UNITS_Y, color=THEME.palette.ink_faint,
            size=THEME.typography.tiny,
            max_width=_text_width(units, THEME.typography.tiny)))


def _grid_line(scene: Scene, x: float, y: float, width: float,
               height: float, color: str = "") -> None:
    """Una raya de la rejilla: un `Frame` de un pelo de grosor.

    `Frame` y no `Link` porque un enlace de la escena significa «A depende de
    B» —lo cuentan la barra de estado y el exportador— y una línea de rejilla
    no depende de nada.
    """
    scene.frames.append(Frame(x=x, y=y, width=width, height=height,
                              color=color or THEME.palette.border))


def _bar(scene: Scene, x: float, y: float, width: float, height: float,
         color: str, strength: float = 0.55) -> None:
    """Una barra maciza.  `fill` explícito: el relleno por omisión de un
    `Frame` (0,05) es el de un contorno de carpeta en el mapa de peso, y a esa
    transparencia una barra no se lee como una barra."""
    if width <= 0 or height <= 0:
        return
    scene.frames.append(Frame(x=x, y=y, width=width, height=height,
                              color=color, fill=strength))


def _free_cell(taken: set[tuple[int, int]], col: int, row: int,
               cols: int, rows: int) -> tuple[int, int]:
    """La celda pedida, o la libre más cercana si esa ya está ocupada.

    En un proyecto de verdad hay decenas de archivos con exactamente las
    mismas coordenadas —los que nunca han cambiado y miden cuatro líneas— y,
    sin apartarlos, doscientos puntos se dibujan uno encima de otro: el mapa
    diría «aquí hay treinta archivos» donde hay doscientos, que es peor que no
    decir nada.

    La espiral tiene un orden FIJO —anillo a anillo, y dentro de cada anillo
    siempre en el mismo sentido— y no un desplazamiento al azar: exportar la
    misma escena dos veces tiene que dar la misma imagen, y con ruido aleatorio
    no la daba.

    Y NUNCA sale del rectángulo de datos (`cols`×`rows`): un punto empujado por
    debajo del borde de abajo se metería entre los números del eje horizontal,
    que es justo el solape que las pruebas de etiquetas vigilan en las otras
    vistas.  Y se aparta como mucho `SPREAD_REACH` celdas: pasado eso se deja
    encima de quien ya estuviera, porque un punto que aterriza lejos miente
    sobre sus dos coordenadas y eso es peor que taparse con otro.
    """
    col = max(0, min(cols - 1, col))
    row = max(0, min(rows - 1, row))
    if (col, row) not in taken:
        return col, row

    def _ok(candidate: tuple[int, int]) -> bool:
        return (0 <= candidate[0] < cols and 0 <= candidate[1] < rows
                and candidate not in taken)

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


def _axes(scene: Scene, x_top: float, y_top: float,
          x_title: str, y_title: str, log: bool = False,
          x_bottom: float = 0.0, y_bottom: float = 0.0) -> None:
    """La rejilla, las marcas de los dos ejes y el nombre de cada uno.

    Las marcas del eje vertical se escriben a la IZQUIERDA del área de datos
    (`align="right"`, con techo de ancho) y las del horizontal por DEBAJO: no
    hay ni un texto dentro del rectángulo donde caen los datos, que es lo que
    garantiza que ninguna etiqueta tape un punto por muy apretada que quede la
    nube.
    """
    if log:
        verticales = [(v, _log_pos(v, y_top, y_bottom))
                      for v in _decades(y_top, y_bottom)]
        horizontales = [(v, _log_pos(v, x_top, x_bottom))
                        for v in _decades(x_top, x_bottom)]
    else:
        verticales = [(y_top * i / TICKS, i / TICKS) for i in range(TICKS + 1)]
        horizontales = [(x_top * i / TICKS, i / TICKS) for i in range(TICKS + 1)]

    for valor, t in verticales:
        y = PLOT_H - PLOT_H * t
        _grid_line(scene, 0.0, y, PLOT_W, 1.0)
        scene.labels.append(Label(
            text=_tick_text(valor), x=-16.0, y=y,
            color=THEME.palette.ink_faint, size=THEME.typography.tiny,
            align="right", max_width=140.0))
    for valor, t in horizontales:
        x = PLOT_W * t
        _grid_line(scene, x, 0.0, 1.0, PLOT_H)
        scene.labels.append(Label(
            text=_tick_text(valor), x=x, y=PLOT_H + 28.0,
            color=THEME.palette.ink_faint, size=THEME.typography.tiny,
            align="center", max_width=PLOT_W / TICKS - 24.0))

    scene.labels.append(Label(
        text=x_title, x=PLOT_W / 2, y=PLOT_H + 66.0,
        color=THEME.palette.ink_dim, size=THEME.typography.small,
        align="center", max_width=PLOT_W / 2))
    scene.labels.append(Label(
        text=y_title, x=-16.0, y=-40.0, color=THEME.palette.ink_dim,
        size=THEME.typography.small, align="right", max_width=300.0))


# ── 5 · el mapa de calor ────────────────────────────────────────────────────
def hotspot_map(view: ProjectView, painter: ColorScheme) -> Scene:
    """Cada archivo, un punto: cuánto cambia contra cuánto mide.

    Es el cruce clásico —frecuencia de cambio × tamaño— y el mismo que ya
    calcula `metrics.risk_hotspots()` para la pestaña «Riesgo», sólo que ahí
    sale como una lista de quince y aquí salen TODOS: la lista dice cuáles son
    los peores, el mapa dice si son quince casos sueltos o la forma normal del
    proyecto.

    **Sin historial de git el eje horizontal cambia de significado**, y se
    dice en el propio eje: sin `git log` todos los archivos tendrían cero
    cambios y la nube se aplastaría contra el margen izquierdo, así que en ese
    caso se mide de cuánta gente depende cada archivo —que también contesta
    «cuánto duele tocarlo» y siempre está disponible—.  Nunca se inventa un
    número: se mide otro y se escribe cuál.

    `painter` no se usa —el color aquí lo decide el ESTADO del archivo, no
    su papel; ver más abajo— pero se recibe igual porque la tabla `LAYOUTS`
    llama a todas las vistas con la misma firma.
    """
    scene = Scene(mode="calor")
    files = [f for f in view.files if f.lines > 0]
    churn = view.churn
    by_commits = any(churn.get(f.path, 0) > 0 for f in files)

    if not files:
        _heading(scene, "MAPA DE CALOR", "No hay ningún archivo que medir.", "")
        return scene.index()

    def _x_of(path: str) -> int:
        return (churn.get(path, 0) if by_commits
                else view.graph.fan_in.get(path, 0))

    # Los techos SIN redondear a números bonitos: en logarítmico las marcas
    # ya son potencias de diez, y redondear 17 248 hasta 20 000 sólo empujaría
    # la nube hacia abajo sin ganar nada.
    x_top = float(max((_x_of(f.path) for f in files), default=1)) or 1.0
    y_top = float(max(f.lines for f in files))
    x_bottom = _log_floor(min(_x_of(f.path) for f in files))
    y_bottom = _log_floor(min(f.lines for f in files))

    x_title = ("veces que ha cambiado  ·  commits que lo tocan"
               if by_commits else
               "cuántos archivos dependen de él  ·  sin historial de git a mano")
    _heading(
        scene, "MAPA DE CALOR",
        "Los dos ejes van en potencias de diez: con escala lineal, dos "
        "archivos de diecisiete mil líneas aplastan a los otros trescientos "
        "contra el suelo y no se ve nada. Las dos rayas son las medianas.",
        "cada punto es un archivo  ·  azul = está en un grupo enredado  ·  "
        "ámbar = tiene una dependencia contra las capas  ·  los que caen en "
        "el mismo sitio se apartan una celda para no taparse")
    _axes(scene, x_top, y_top, x_title, "líneas del archivo ↑", log=True,
          x_bottom=x_bottom, y_bottom=y_bottom)

    if GIANT_LINES <= y_top:  # noqa: SIM102 - la raya de los gigantes
        # La misma raya que el informe menciona en palabras («archivos que
        # pasan de 1500 líneas»): dibujada, se ve de una vez cuántos están por
        # encima en lugar de tener que contarlos en una lista.
        giant_y = PLOT_H - PLOT_H * _log_pos(GIANT_LINES, y_top, y_bottom)
        _grid_line(scene, 0.0, giant_y, PLOT_W, 1.0, THEME.palette.warning)
        scene.labels.append(Label(
            text=f"{GIANT_LINES} líneas", x=PLOT_W + 14.0, y=giant_y,
            color=THEME.palette.warning, size=THEME.typography.tiny,
            align="left", max_width=180.0))

    cyclic = view.graph.cyclic_nodes
    breaking = {v.src for v in view.architecture.violations}

    # Las dos medianas, que parten el mapa en cuatro. El cuadrante de arriba a
    # la derecha —más grande que la mitad Y se toca más que la mitad— es el
    # que importa, y sin las dos rayas hay que estimarlo a ojo. Van en
    # `border_strong` y no en un color con significado: son una referencia,
    # no un aviso.
    medio_x = sorted(_x_of(f.path) for f in files)[len(files) // 2]
    medio_y = sorted(f.lines for f in files)[len(files) // 2]
    if 0 < medio_x < x_top:
        _grid_line(scene, PLOT_W * _log_pos(medio_x, x_top, x_bottom), 0.0,
                   1.0, PLOT_H, THEME.palette.border_strong)
    if 0 < medio_y < y_top:
        _grid_line(scene, 0.0,
                   PLOT_H - PLOT_H * _log_pos(medio_y, y_top, y_bottom),
                   PLOT_W, 1.0, THEME.palette.border_strong)

    # De mayor a menor: el archivo grande se queda con su celda exacta y son
    # los pequeños —de los que hay cientos y da igual un píxel— los que se
    # apartan al hueco de al lado.
    cols, rows = int(PLOT_W // DOT_STEP), int(PLOT_H // DOT_STEP)
    taken: set[tuple[int, int]] = set()
    for row in sorted(files, key=lambda f: (-f.lines, f.path)):
        x_value = _x_of(row.path)
        px = PLOT_W * _log_pos(x_value, x_top, x_bottom)
        py = PLOT_H - PLOT_H * _log_pos(row.lines, y_top, y_bottom)
        cell = _free_cell(taken, int(px // DOT_STEP), int(py // DOT_STEP),
                          cols, rows)
        taken.add(cell)
        # Gris y NO el color del papel (`painter.of`), aunque se tenga a mano:
        # el azul de «gráfico» es exactamente `info` y el ámbar de «almacén»
        # es exactamente `warning`, así que colorear por papel hacía que la
        # leyenda de arriba mintiera —había puntos azules que no estaban en
        # ningún ciclo—. Aquí el color significa UNA cosa: en qué estado está
        # el archivo. Y sobre un fondo gris, los dos estados que importan se
        # ven de lejos, que es lo que no pasaba con ocho colores compitiendo.
        if row.path in cyclic:
            color = THEME.palette.info
        elif row.path in breaking:
            color = THEME.palette.warning
        else:
            color = THEME.palette.muted
        scene.add_node(Node(
            path=row.path, label=row.name,
            x=cell[0] * DOT_STEP + DOT_STEP / 2,
            y=cell[1] * DOT_STEP + DOT_STEP / 2,
            color=color, shape=NodeShape.CARD, width=DOT, height=DOT,
            group=row.layer, role=row.role.value, lang=row.lang,
            detail=f"{row.lines} líneas · {x_value}"))

    _worst(scene, view, files, _x_of, x_top, y_top, by_commits,
           cyclic, breaking)
    return scene.index()


def _worst(scene: Scene, view: ProjectView, files, x_of, x_top: float,
           y_top: float, by_commits: bool, cyclic, breaking) -> None:
    """Los que caen más arriba y más a la derecha, con nombre y apellidos.

    Es lo que le faltaba a esta gráfica para servir de algo.  Una nube de
    trescientos puntos grises contesta «¿cómo está el proyecto?» —bien, mal,
    apelotonado— pero no contesta «¿y entonces qué hago?»: para eso hay que ir
    punto por punto con el ratón hasta dar con los de la esquina.  Escritos
    debajo, la gráfica pasa de describir a señalar.

    El orden es el producto de las dos coordenadas ya normalizadas, que es la
    misma idea que `metrics.RiskFile.risk` (cuánto se toca × cuánto pesa) pero
    medida sobre lo que el mapa está enseñando de verdad —incluido el caso sin
    historial de git, donde el eje pasa a ser de cuánta gente depende—.  Así
    lo que se nombra es SIEMPRE lo que está más lejos en la esquina, y no otra
    cosa parecida calculada por su cuenta.
    """
    if not files:
        return
    ranking = sorted(
        files,
        key=lambda f: (-_log_pos(x_of(f.path), x_top)
                       * _log_pos(f.lines, y_top), -f.lines, f.path))[:NAMED]
    # Nada que señalar si ni el primero se ha movido nunca: en un proyecto sin
    # historial y sin dependencias, cualquier orden sería inventado.
    if x_of(ranking[0].path) <= 0:
        return

    y = PLOT_H + 116.0
    scene.labels.append(Label(
        text="LOS QUE MÁS CUESTA TOCAR", x=0.0, y=y,
        color=THEME.palette.ink_faint, size=THEME.typography.tiny, bold=True,
        max_width=_text_width("LOS QUE MÁS CUESTA TOCAR",
                              THEME.typography.tiny, True)))
    unidad = "cambios" if by_commits else "dependientes"
    for i, row in enumerate(ranking):
        y += NAME_ROW
        marca = ("en un grupo enredado" if row.path in cyclic
                 else "rompe las capas" if row.path in breaking else "")
        color = (THEME.palette.info if row.path in cyclic
                 else THEME.palette.warning if row.path in breaking
                 else THEME.palette.ink)
        nombre = f"{i + 1}   {row.name}"
        scene.labels.append(Label(
            text=nombre, x=0.0, y=y, color=color,
            size=THEME.typography.small,
            max_width=_text_width(nombre, THEME.typography.small)))
        detalle = (f"{row.lines} líneas · {x_of(row.path)} {unidad}"
                   + (f" · {marca}" if marca else ""))
        scene.labels.append(Label(
            text=detalle, x=360.0, y=y, color=THEME.palette.ink_dim,
            size=THEME.typography.tiny,
            max_width=_text_width(detalle, THEME.typography.tiny)))


# ── 6 · el reparto ──────────────────────────────────────────────────────────
#: Alto de una fila y de su barra.  La fila deja aire de sobra por arriba y por
#: abajo para que el nombre de al lado —que puede crecer hasta 26 unidades al
#: alejar— no toque el de la fila siguiente.
ROW_H = 52.0
BAR_H = 26.0
BAR_MAX = 880.0
BLOCK_GAP = 96.0


def zone_bars(view: ProjectView, painter: ColorScheme) -> Scene:
    """En qué se ha gastado el proyecto: por zona y por papel.

    Es la tabla «Cómo se reparte» del Resumen, con la proporción dibujada.  La
    tabla ya trae los números y esto no los sustituye —siguen escritos al final
    de cada barra—: lo que añade es que «la mitad de este proyecto es interfaz»
    se vea sin restar dos columnas mentalmente.

    Dos bloques y no uno: la ZONA es el corte gordo (cuatro cajones) y el PAPEL
    es el fino (ocho).  Mezclarlos en una sola lista da doce barras de las que
    cuatro son la suma de las otras ocho, y eso se lee mal.
    """
    scene = Scene(mode="reparto")
    files = view.files
    if not files:
        _heading(scene, "REPARTO", "No hay ningún archivo que repartir.", "")
        return scene.index()

    total_lines = sum(f.lines for f in files) or 1
    zones: dict[str, list] = {}
    for row in files:
        zones.setdefault(row.role.zone, []).append(row)

    _heading(
        scene, "REPARTO",
        "Clasificado por lo que hace cada archivo por dentro, no por la "
        "carpeta donde está. La barra mide líneas; el número, archivos.",
        "arriba, el corte gordo (zonas)  ·  abajo, el papel exacto de cada "
        "archivo")

    y = 0.0
    scene.labels.append(Label(
        text="POR ZONA", x=-16.0, y=y - 34.0, color=THEME.palette.ink_faint,
        size=THEME.typography.tiny, bold=True, align="right", max_width=300.0))
    for zone in ZONE_ORDER:
        group = zones.get(zone)
        if not group:
            continue
        lines = sum(f.lines for f in group)
        share = lines / total_lines
        color = painter.group(zone, ZONE_ORDER)
        _bar(scene, 0.0, y, BAR_MAX * share, BAR_H, color)
        scene.labels.append(Label(
            text=zone, x=-16.0, y=y + BAR_H / 2, color=color,
            size=THEME.typography.small, bold=True, align="right",
            max_width=260.0))
        scene.labels.append(Label(
            text=(cifra := f"{_files_text(len(group))} · {lines} líneas · "
                           f"{round(share * 100)} %"),
            x=BAR_MAX * share + 16.0, y=y + BAR_H / 2,
            color=THEME.palette.ink_dim, size=THEME.typography.tiny,
            align="left",
            max_width=_text_width(cifra, THEME.typography.tiny)))
        y += ROW_H

    total_files = len(files) or 1
    counts = view.overview.roles
    y += BLOCK_GAP
    scene.labels.append(Label(
        text="POR PAPEL", x=-16.0, y=y - 34.0, color=THEME.palette.ink_faint,
        size=THEME.typography.tiny, bold=True, align="right", max_width=300.0))
    for role in ROLE_ORDER:
        count = counts.get(role, 0)
        if not count:
            continue
        share = count / total_files
        color = ROLE_COLORS.get(role, THEME.palette.ink_faint)
        _bar(scene, 0.0, y, BAR_MAX * share, BAR_H, color)
        scene.labels.append(Label(
            text=role.value, x=-16.0, y=y + BAR_H / 2, color=color,
            size=THEME.typography.small, bold=True, align="right",
            max_width=260.0))
        scene.labels.append(Label(
            text=(cifra := f"{_files_text(count)} · "
                           f"{round(share * 100)} %"),
            x=BAR_MAX * share + 16.0, y=y + BAR_H / 2,
            color=THEME.palette.ink_dim, size=THEME.typography.tiny,
            align="left",
            max_width=_text_width(cifra, THEME.typography.tiny)))
        y += ROW_H
    return scene.index()


# ── 7 · los tamaños ─────────────────────────────────────────────────────────
#: Los cortes, en líneas.  No son redondos por gusto: los tres primeros parten
#: la franja donde vive la mayoría de los archivos de cualquier proyecto —y si
#: fueran de mil en mil, el noventa por ciento caería en la primera barra y el
#: histograma no diría nada—; el último es el mismo umbral que el informe ya
#: usa para avisar de los gigantes.
BUCKETS: tuple[int, ...] = (50, 150, 300, 600, 1000, GIANT_LINES)
COLUMN_W = 118.0
COLUMN_GAP = 46.0
COLUMN_MAX_H = 520.0


def size_histogram(view: ProjectView, painter: ColorScheme) -> Scene:
    """Cuántos archivos hay de cada tamaño, y de qué zona son.

    El informe ya avisa de los que pasan de 1500 líneas, pero un aviso de
    outliers no dice si son la excepción o el final de una cuesta.  Cada barra
    va partida por zona porque «los gigantes son todos de interfaz» y «los
    gigantes están repartidos» son dos proyectos distintos con el mismo número
    de gigantes.
    """
    scene = Scene(mode="lineas")
    files = view.files
    if not files:
        _heading(scene, "TAMAÑOS", "No hay ningún archivo que medir.", "")
        return scene.index()

    edges = list(BUCKETS)
    names = [f"≤ {edges[0]}"]
    names += [f"{edges[i] + 1}–{edges[i + 1]}" for i in range(len(edges) - 1)]
    names.append(f"> {edges[-1]}")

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
    _heading(
        scene, "TAMAÑOS",
        f"Cuántos archivos hay de cada tamaño. La última columna son los que "
        f"ya no se leen de una vez: más de {GIANT_LINES} líneas.", "")

    # La leyenda: un `Label` por zona, cada uno de SU color. Ocupa el renglón
    # que en las otras dos gráficas lleva la línea de unidades —de ahí que
    # `_heading` reciba "" ahí arriba— porque un `Label` sólo sabe de un color
    # y una leyenda de cuatro colores en un solo texto sería gris entera.
    legend_x = 0.0
    for zone in ZONE_ORDER:
        scene.labels.append(Label(
            text=f"■ {zone}", x=legend_x, y=UNITS_Y,
            color=painter.group(zone, ZONE_ORDER),
            size=THEME.typography.tiny, align="left", max_width=170.0))
        legend_x += 190.0

    step = COLUMN_W + COLUMN_GAP
    for i, (name, bucket) in enumerate(zip(names, columns)):
        total = sum(bucket.values())
        x = i * step
        height = COLUMN_MAX_H * total / tallest
        top = COLUMN_MAX_H - height
        cursor = top
        for zone in ZONE_ORDER:
            count = bucket.get(zone, 0)
            if not count:
                continue
            slice_h = height * count / total
            _bar(scene, x, cursor, COLUMN_W, slice_h,
                 painter.group(zone, ZONE_ORDER))
            cursor += slice_h
        # La columna vacía también se dibuja —una raya al ras del suelo— para
        # que el hueco se lea como «aquí no hay ninguno» y no como «aquí falta
        # una columna».
        _grid_line(scene, x, COLUMN_MAX_H, COLUMN_W, 1.0)
        scene.labels.append(Label(
            text=str(total), x=x + COLUMN_W / 2, y=top - 22.0,
            color=THEME.palette.ink if total else THEME.palette.ink_faint,
            size=THEME.typography.small, bold=bool(total), align="center",
            max_width=COLUMN_W))
        scene.labels.append(Label(
            text=name, x=x + COLUMN_W / 2, y=COLUMN_MAX_H + 28.0,
            color=(THEME.palette.warning if i == len(names) - 1
                   else THEME.palette.ink_faint),
            size=THEME.typography.tiny, align="center", max_width=COLUMN_W))
    scene.labels.append(Label(
        text="líneas por archivo", x=(len(names) - 1) * step / 2 + COLUMN_W / 2,
        y=COLUMN_MAX_H + 66.0, color=THEME.palette.ink_dim,
        size=THEME.typography.small, align="center", max_width=400.0))
    return scene.index()


CHARTS = {
    "calor": hotspot_map,
    "reparto": zone_bars,
    "lineas": size_histogram,
}
