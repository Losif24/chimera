"""estructura.py — ESTRUCTURA: el proyecto como árbol de carpetas desplegado, de izquierda a derecha.

Cada carpeta es un marco: arriba su cabecera (nombre, cuántos archivos y líneas guarda y el reparto de
papeles) y dentro sus archivos, con el color de su papel y el icono de su lenguaje. Sus subcarpetas
cuelgan a la derecha por ramas en codo; cada rama ocupa su propia franja, así que nada se pisa.

Hecho para proyectos grandes: las cadenas de una sola hija van en un paso («core/analysis»), una
carpeta con muchas hijas las reparte en columnas y una carpeta enorme ordena sus archivos por papel.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from ..core.analysis import ProjectView
from ..core.analysis.hierarchy import build_tree
from ..core.model import ROLE_ORDER, FolderNode
from .layout import ColorScheme, _title
from .scene import Frame, Label, Link, Node, NodeShape, Scene, files_text
from .theme import ROLE_COLORS, THEME

HUB_R = 46.0
FOLDER_W, FOLDER_H = 220.0, 52.0
FILE_W, FILE_H = 200.0, 30.0
FILE_GAP_X, FILE_GAP_Y = 12.0, 8.0
#: Aire alrededor de los archivos de una carpeta, dentro de su marco.
BLOCK_PAD = 8.0
#: De una carpeta a sus hijas (la rama baja por el medio) y entre ramas hermanas.
GAP_X = 90.0
GAP_Y = 18.0
#: Con las hijas en varias columnas, la rama corre por encima de ellas: lo que se baja para dejarle sitio.
BUS_H = 48.0
#: Columnas de hijas como mucho, y lo que cuesta cada una de más frente a apilarlas (lectura más simple).
MAX_COLUMNAS = 6
COLUMNA_COSTE = 0.15
#: Un bloque de archivos nunca sale más de esto veces más ancho que alto, por pequeño que sea el tope.
ASPECTO_BLOQUE = 3.0
#: Desde cuántos archivos una carpeta los ordena por papel y tamaño: de lejos se leen franjas de color.
ENORME = 40
#: Archivos en alto antes de abrir otra columna en el bloque: por omisión y los que se prueban a medida.
FILAS = 12
_TOPES = (4, 6, 8, 12, 16, 24, 36, 60)
#: Sin lienzo (copiar o guardar): el reparto que mejor llena una página apaisada, para que al pegarlo
#: en Word, Docs o Notion, encajado al ancho, la letra salga lo más grande posible.
PAGINA = (1600.0, 1000.0)
#: La leyenda de la imagen (sin lienzo): el ancho de cada entrada y su paso, en unidades de escena.
PAPEL_W = 120.0
PAPEL_PASO = 140.0
#: La leyenda de papeles en el lienzo, en píxeles de pantalla: lo que ocupa cada entrada y lo que sube sobre el árbol.
LEYENDA_PX = 92.0
LEYENDA_BAJO = 28.0
#: Lo que separa dos renglones de la cabecera: la altura de la letra más el aire que exige el pintor.
RENGLON_PX = 25.0
#: Lo que la cabecera (título, cifras, pista y hasta dos filas de leyenda) quita al alto del lienzo.
CABECERA_PX = 180.0

_ORDEN_PAPEL = {papel: i for i, papel in enumerate(ROLE_ORDER)}


@dataclass(eq=False)
class _Caja:
    """Una carpeta tal como se dibuja (o la raíz, o los archivos sueltos de la raíz), con sus medidas
    para el tope en curso. `paso`: las carpetas de una sola hija compactadas delante de ella."""

    nodo: FolderNode | None
    nombre: str
    paso: tuple[FolderNode, ...]
    archivos: list[str]
    hijos: list["_Caja"]
    raiz: bool = False
    w: float = 0.0              # la caja propia: marco, cabecera o nudo
    h: float = 0.0
    ancla: float = 0.0          # de dónde sale y adónde llega la rama, desde su borde de arriba
    filas: int = 0
    arriba: float = 0.0         # dónde empiezan las hijas, desde su borde de arriba
    columnas: list[list[int]] = field(default_factory=list)
    anchos: list[float] = field(default_factory=list)
    W: float = 0.0              # la rama entera
    H: float = 0.0

    @property
    def ruta(self) -> str:
        """La ruta del nodo que la representa: «carpeta/», "" la raíz y «/*» lo suelto de la raíz."""
        if self.raiz:
            return ""
        return self.nodo.path + "/" if self.nodo is not None else "/*"


def estructura(view: ProjectView, painter: ColorScheme, size: tuple[float, float] | None = None) -> Scene:
    """El árbol de carpetas del proyecto con sus archivos; a medida del lienzo, el bloque de archivos
    de cada carpeta y las columnas de hijas se eligen para dejar el dibujo más grande."""
    scene = Scene(mode="estructura", nombres_fuera=False)
    raiz = getattr(view, "tree", None) or build_tree(view.files)
    if not raiz.total_files:
        _title(scene, f"Estructura de {view.name}", "Este proyecto no tiene archivos que enseñar.",
               "", bottom=0.0)
        return scene.index()

    arbol = _arbol(raiz, view)
    tope, zoom, aspecto = _plan(arbol, size)
    _medir(arbol, tope, aspecto)
    entrada = view.entry
    # El nudo arriba a la izquierda, con su primera hija a su altura; la cabecera encima no lo roza.
    y0 = HUB_R + 10.0 - arbol.ancla
    scene.hub = Node(
        path="", label=view.name, x=0.0, y=y0 + arbol.ancla, color=THEME.palette.accent,
        shape=NodeShape.HUB, radius=HUB_R, lang=entrada.lang if entrada else "",
        detail=f"{files_text(raiz.total_files)} · {raiz.total_lines} líneas")
    _poner(scene, view, painter, arbol, -HUB_R, y0, "")
    (_cabecera if size is not None else _cabecera_hoja)(scene, view, raiz, zoom)
    return scene.index()


def _cabecera_hoja(scene: Scene, view: ProjectView, raiz: FolderNode, zoom: float) -> None:
    """La cabecera de la imagen que se copia o guarda: rótulos de escena (la imagen se hace a su
    tamaño, no hay zoom de pantalla que los mantenga)."""
    presentes = [r for r in ROLE_ORDER if raiz.roles.get(r)]
    fila = -30.0
    for i, papel in enumerate(presentes):
        scene.labels.append(Label(
            text=f"{papel.value} · {raiz.roles[papel]}", x=i * PAPEL_PASO, y=fila,
            color=THEME.palette.ink_dim, size=THEME.typography.small, max_width=PAPEL_W,
            max_size=12.0, marca=ROLE_COLORS.get(papel, THEME.palette.ink_faint)))
    carpetas = sum(1 for n in raiz.walk() if n.path)
    _title(scene, f"Estructura de {view.name}",
           f"{carpetas} carpeta{'s' if carpetas != 1 else ''} · {files_text(raiz.total_files)} · "
           f"{raiz.total_lines} líneas",
           "de izquierda a derecha: la raíz, sus carpetas y los archivos de cada una; "
           "el color dice el papel de cada archivo",
           bottom=fila - 44.0, x=max(n.x for n in scene.nodes) / 2 if scene.nodes else 0.0)


def _cabecera(scene: Scene, view: ProjectView, raiz: FolderNode, zoom: float) -> None:
    """Título, cifras, pista y leyenda de papeles encima del árbol, a tamaño de pantalla: se leen
    al encajar entero (a zoom 0,1 una letra de escena no se vería) y al acercarse siguen igual.

    Las medidas van en píxeles y se pasan a unidades con el zoom del encaje; la leyenda se reparte
    en las filas que caben en el ancho del dibujo."""
    u = 1.0 / max(zoom, 0.02)
    izquierda = -HUB_R
    ancho = max(n.x + n.width / 2 for n in scene.nodes) - izquierda
    centro = izquierda + ancho / 2
    presentes = [r for r in ROLE_ORDER if raiz.roles.get(r)]
    por_fila = max(1, min(len(presentes), int(ancho * zoom // LEYENDA_PX)))
    filas = math.ceil(len(presentes) / por_fila) if presentes else 0
    celda = ancho / por_fila
    letra = max(12, round(12.0 * u))                       # a pantalla: 11-16 px, lo decide el pintor
    y = -LEYENDA_BAJO * u
    for fila in range(filas - 1, -1, -1):
        for col, papel in enumerate(presentes[fila * por_fila:(fila + 1) * por_fila]):
            scene.labels.append(Label(
                text=f"{papel.value} · {raiz.roles[papel]}", x=izquierda + (col + 0.5) * celda, y=y,
                color=THEME.palette.ink_dim, size=letra, max_size=letra * 4, align="center",
                max_width=celda, grow=True, pantalla=True, prioridad=2000.0 - fila * 10 - col,
                marca=ROLE_COLORS.get(papel, THEME.palette.ink_faint)))
        y -= RENGLON_PX * u
    carpetas = sum(1 for n in raiz.walk() if n.path)
    lineas = (
        ("raíz → carpetas → archivos · el color es el papel", THEME.palette.ink_faint, False, 2500.0, False),
        (f"{carpetas} carpeta{'s' if carpetas != 1 else ''} · {files_text(raiz.total_files)} · "
         f"{raiz.total_lines} líneas", THEME.palette.ink_dim, False, 2900.0, True),
        (f"Estructura de {view.name}", THEME.palette.ink, True, 3000.0, True))
    y -= 8.0 * u
    for texto, color, negrita, prioridad, crece in lineas:
        scene.labels.append(Label(
            text=texto, x=centro, y=y, color=color, size=letra * (2 if negrita else 1),
            max_size=letra * 8, bold=negrita, align="center", max_width=ancho, grow=crece,
            pantalla=True, prioridad=prioridad))
        y -= (RENGLON_PX + 8.0 if negrita else RENGLON_PX) * u


# ── el árbol que se dibuja ───────────────────────────────────────────────────
def _arbol(raiz: FolderNode, view: ProjectView) -> _Caja:
    """La raíz con lo que cuelga de ella: primero sus archivos sueltos (si los hay), luego sus carpetas."""
    hijos = [_Caja(None, "", (), _ordenados(raiz.files, view), [])] if raiz.files else []
    hijos += [_unidad(c, view) for c in raiz.children if c.total_files]
    return _Caja(raiz, view.name, (), [], hijos, raiz=True)


def _unidad(nodo: FolderNode, view: ProjectView) -> _Caja:
    """Una carpeta y su rama; si no tiene archivos propios y sólo una hija, van juntas en un paso."""
    cadena = [nodo]
    while not cadena[-1].files:
        hijas = [c for c in cadena[-1].children if c.total_files]
        if len(hijas) != 1:
            break
        cadena.append(hijas[0])
    final = cadena[-1]
    return _Caja(final, "/".join(n.name for n in cadena), tuple(cadena[:-1]),
                 _ordenados(final.files, view),
                 [_unidad(c, view) for c in final.children if c.total_files])


def _ordenados(archivos: list[str], view: ProjectView) -> list[str]:
    """Por nombre; en una carpeta enorme, por papel y de mayor a menor, para que se lea por franjas."""
    if len(archivos) < ENORME:
        return list(archivos)
    filas = view.by_path

    def clave(ruta: str):
        row = filas.get(ruta)
        if row is None:
            return (len(_ORDEN_PAPEL), 0, ruta.lower())
        return (_ORDEN_PAPEL.get(row.role, len(_ORDEN_PAPEL)), -row.lines, ruta.lower())
    return sorted(archivos, key=clave)


# ── medidas ──────────────────────────────────────────────────────────────────
def _bloque(n: int, tope: int) -> tuple[int, int, float, float]:
    """(columnas, filas, ancho, alto) del bloque de `n` archivos con ese tope de filas, aire incluido.

    El tope cede si el bloque saldría más de `ASPECTO_BLOQUE` veces más ancho que alto: una carpeta
    de seiscientos archivos con tope 4 era una tira de ciento cincuenta columnas."""
    if not n:
        return 0, 0, 0.0, 0.0
    paso_x, paso_y = FILE_W + FILE_GAP_X, FILE_H + FILE_GAP_Y
    filas = max(min(n, tope), math.ceil(math.sqrt(n * paso_x / (paso_y * ASPECTO_BLOQUE))))
    cols = math.ceil(n / filas)
    filas = math.ceil(n / cols)
    return (cols, filas, cols * paso_x - FILE_GAP_X + 2 * BLOCK_PAD,
            filas * paso_y - FILE_GAP_Y + 2 * BLOCK_PAD)


def _medir(caja: _Caja, tope: int, aspecto: float) -> None:
    """La caja propia y la rama entera de abajo arriba; las hijas, en las columnas que dejan la rama
    más cerca de la forma del lienzo (`aspecto` = ancho / alto)."""
    for hija in caja.hijos:
        _medir(hija, tope, aspecto)
    if caja.raiz:
        caja.w, caja.h = 2 * HUB_R, 2 * HUB_R + 12.0
        caja.ancla = caja.h / 2
    else:
        _, caja.filas, ancho, alto = _bloque(len(caja.archivos), tope)
        if caja.nodo is None:
            # Sin cabecera: el primer renglón de archivos a la altura de la rama, como una cabecera.
            caja.w, caja.h = ancho, alto + _HOLGURA_SUELTOS
        else:
            caja.w, caja.h = max(FOLDER_W, ancho), FOLDER_H + alto
        caja.ancla = FOLDER_H / 2
    if not caja.hijos:
        caja.columnas, caja.anchos, caja.arriba = [], [], 0.0
        caja.W, caja.H = caja.w, caja.h
        return

    altos = [h.H for h in caja.hijos]
    mejor = None
    for k in range(1, min(MAX_COLUMNAS, len(caja.hijos)) + 1):
        if k > 1 and len(caja.hijos) < 3:
            break
        columnas = _repartir(altos, k)
        anchos = [max(caja.hijos[i].W for i in col) for col in columnas]
        arriba = caja.ancla - FOLDER_H / 2 + (BUS_H if len(columnas) > 1 else 0.0)
        alto = max(sum(altos[i] for i in col) + GAP_Y * (len(col) - 1) for col in columnas)
        W = caja.w + GAP_X * len(columnas) + sum(anchos)
        H = max(caja.h, arriba + alto)
        nota = abs(math.log(W / H) - math.log(aspecto)) + COLUMNA_COSTE * (len(columnas) - 1)
        if mejor is None or nota < mejor[0] - 1e-9:
            mejor = (nota, columnas, anchos, arriba, W, H)
    _, caja.columnas, caja.anchos, caja.arriba, caja.W, caja.H = mejor


#: Lo que baja el bloque de archivos sueltos de la raíz para que su primer renglón quede a la altura
#: de la rama (en una carpeta lo pone su cabecera).
_HOLGURA_SUELTOS = FOLDER_H / 2 - FILE_H / 2 - BLOCK_PAD


def _repartir(altos: list[float], k: int) -> list[list[int]]:
    """Las hijas en `k` columnas seguidas y de alto parecido, sin cambiar su orden."""
    if k <= 1:
        return [list(range(len(altos)))]
    objetivo = (sum(altos) + GAP_Y * (len(altos) - 1)) / k
    columnas: list[list[int]] = [[]]
    acumulado = 0.0
    for i, alto in enumerate(altos):
        if columnas[-1] and len(columnas) < k and acumulado + alto / 2 > objetivo:
            columnas.append([])
            acumulado = 0.0
        columnas[-1].append(i)
        acumulado += alto + GAP_Y
    return columnas


def _plan(arbol: _Caja, size: tuple[float, float] | None) -> tuple[int, float, float]:
    """El tope de filas que deja el dibujo más grande en el lienzo, a qué zoom y con qué forma (sin
    lienzo, la de `PAGINA` y zoom 1: el título no crece porque la imagen ya se hace a su tamaño)."""
    if size is None:
        tope, _, aspecto = _plan(arbol, PAGINA)
        return tope, 1.0, aspecto
    aspecto = min(4.0, max(0.5, size[0] / max(1.0, size[1])))
    mejor = (FILAS, -1.0)
    for tope in _TOPES:
        _medir(arbol, tope, aspecto)
        zoom = min(size[0] / max(1.0, arbol.W), max(size[1] - CABECERA_PX, 40.0) / max(1.0, arbol.H))
        if zoom > mejor[1] * 1.02:
            mejor = (tope, zoom)
    return mejor[0], mejor[1], aspecto


# ── colocar ──────────────────────────────────────────────────────────────────
def _poner(scene: Scene, view: ProjectView, painter: ColorScheme, caja: _Caja, x: float, y: float,
           grupo: str) -> None:
    """La caja con su borde de arriba a la izquierda en (x, y) y sus hijas a la derecha, por columnas.

    La rama: de la caja a la derecha hasta la última columna, un tronco que baja en cada una y un
    tramo recto hasta cada hija; todo en codo, como un árbol de carpetas."""
    if not caja.raiz:
        _dibujar(scene, view, painter, caja, x, y, grupo)
    if not caja.hijos:
        return
    ruta = caja.ruta
    tronco = ruta + "|rama"
    salida_y = y + caja.ancla
    cx = x + caja.w + GAP_X
    ultimo = cx - GAP_X / 2
    for columna, ancho in zip(caja.columnas, caja.anchos):
        t = cx - GAP_X / 2
        yy = y + caja.arriba
        fondo = salida_y
        for i in columna:
            hija = caja.hijos[i]
            _poner(scene, view, painter, hija, cx, yy, caja.nodo.path if caja.nodo is not None else "")
            yc = yy + hija.ancla
            _tramo(scene, ruta, hija.ruta, t, yc, cx, yc)
            fondo = max(fondo, yc)
            yy += hija.H + GAP_Y
        if fondo > salida_y + 0.5:
            _tramo(scene, ruta, tronco, t, salida_y, t, fondo)
        ultimo = t
        cx += ancho + GAP_X
    _tramo(scene, ruta, tronco, x + caja.w, salida_y, ultimo, salida_y)


def _dibujar(scene: Scene, view: ProjectView, painter: ColorScheme, caja: _Caja, x: float, y: float,
             grupo: str) -> None:
    """El marco de una carpeta: su cabecera arriba (y debajo, invisibles, las de paso compactadas) y
    sus archivos dentro, de arriba abajo y por columnas."""
    nodo = caja.nodo
    if caja.archivos:
        scene.frames.append(Frame(x=x, y=y, width=caja.w, height=caja.h, color=THEME.palette.border_strong,
                                  label=nodo.path if nodo is not None else "", fill=0.03))
    arriba = y + _HOLGURA_SUELTOS
    if nodo is not None:
        ruta = nodo.path + "/"
        total = sum(nodo.roles.values()) or 1
        reparto = tuple((ROLE_COLORS.get(r, THEME.palette.ink_faint), nodo.roles[r] / total)
                        for r in ROLE_ORDER if nodo.roles.get(r))
        detalle = f"{files_text(nodo.total_files)} · {nodo.total_lines} líneas"
        color = ROLE_COLORS.get(nodo.dominant_role, THEME.palette.ink_faint)
        cabecera = dict(x=x + caja.w / 2, y=y + FOLDER_H / 2, color=color, shape=NodeShape.MODULE,
                        width=caja.w, height=FOLDER_H, group=grupo, role="carpeta", detail=detalle,
                        reparto=reparto, rank=float(nodo.total_files))
        scene.add_node(Node(path=ruta, label=caja.nombre, titulo_lejos=True, **cabecera))
        # Las carpetas de paso («core» en «core/analysis») siguen siendo nodos, con la misma caja:
        # el buscador las encuentra y vuela hasta ellas.
        for paso in caja.paso:
            scene.add_node(Node(path=paso.path + "/", label=paso.name, fantasma=ruta, **cabecera))
        arriba = y + FOLDER_H

    filas = caja.filas
    for i, ruta in enumerate(caja.archivos):
        col, fila = divmod(i, filas)
        row = view.by_path.get(ruta)
        scene.add_node(Node(
            path=ruta, label=ruta.rsplit("/", 1)[-1],
            x=x + BLOCK_PAD + col * (FILE_W + FILE_GAP_X) + FILE_W / 2,
            y=arriba + BLOCK_PAD + fila * (FILE_H + FILE_GAP_Y) + FILE_H / 2,
            color=painter.of(ruta), shape=NodeShape.CARD, width=FILE_W, height=FILE_H,
            group=nodo.path if nodo is not None else "", role=row.role.value if row else "",
            lang=row.lang if row else "", detail=f"{row.lines} líneas · {row.role.value}" if row else "",
            rank=float(row.lines) if row else -1.0))


def _tramo(scene: Scene, src: str, dst: str, x0: float, y0: float, x1: float, y1: float) -> None:
    """Un tramo recto de rama (la curva con sus controles sobre la recta), fino de lejos."""
    dx, dy = (x1 - x0) / 3, (y1 - y0) / 3
    scene.add_link(Link(src=src, dst=dst, points=(x0, y0, x0 + dx, y0 + dy, x1 - dx, y1 - dy, x1, y1),
                        color=THEME.palette.ink_faint, width=1.0, alfa=0.55, adelgaza=True))
