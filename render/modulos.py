"""
modulos.py — la rama por módulos (cuando se pide), y entrar en ellos.

Con diez mil archivos un dibujo de todos es una maraña, por mucho que se pinte fino. Aquí cada carpeta
hija de la que se mira es un módulo (una tarjeta con su nombre, sus cifras y el reparto de papeles) y
las dependencias entre archivos se suman en hilos entre módulos. Se colocan por niveles: abajo lo que
no depende de nadie de aquí, encima quien lo usa; lo que sube va en rojo, contra las capas. Lo de fuera
que usa esta carpeta va arriba y lo de fuera que ella usa, abajo, en contorno discontinuo.

Sólo cuando se pide (el mando «por módulos»): por defecto la rama es el proyecto entero, sea del tamaño
que sea. Doble clic en un módulo entra en él; cuando lo que queda ya cabe en la vista, la rama de siempre
con sus archivos. Sin Qt, como el resto de las maquetas.
"""
from __future__ import annotations

import math
from collections import defaultdict

from ..core.analysis import ProjectView, RepoEnfocado
from .scene import Link, Node, NodeShape, Scene
from .theme import ROLE_COLORS, THEME

#: Una carpeta con estos archivos o menos ya se enseña con los suyos, en la rama de siempre.
HOJA_MAX = 150
#: Al abrir se salta el envoltorio (`src/`, `django/`) que tiene casi todo.
ENVOLTORIO = 0.85
#: Cuántos grupos de fuera, como mucho, arriba y abajo.
FUERA_MAX = 6
#: Módulos por renglón antes de partir un nivel en dos: más alto que ancho cabe mejor en el lienzo.
FILA_MAX = 5
MOD_H = 84.0
MOD_W_MIN, MOD_W_MAX = 190.0, 340.0
COL_GAP = 28.0
NIVEL_GAP = 104.0
#: Prefijo de los grupos de fuera; un módulo acaba en «/».
FUERA = "fuera:"
#: Con más archivos sueltos que esto, van juntos en un módulo («<carpeta>/*/»): 192 tarjetas de archivo
#: entre dos módulos (cppeditor) no dejaban ver los módulos.
SUELTOS_MAX = 16
SUELTOS = "*"
#: Desde cuántos módulos, en reposo, sólo los hilos más gruesos (y todos los rojos).
MUCHOS_MODULOS = 30
HILOS_MAX = 120


def es_modulo(path: str) -> bool:
    return path.endswith("/") or path.startswith(FUERA)


def carpeta_de(path: str) -> str:
    """La carpeta a la que lleva un módulo o un grupo de fuera."""
    return path[len(FUERA):] if path.startswith(FUERA) else path.rstrip("/")


def _bajo(raiz: str, path: str) -> bool:
    """Si `path` cuelga de `raiz`; «carpeta/*» es sólo lo suelto de la carpeta, sin sus subcarpetas."""
    if raiz == SUELTOS or raiz.endswith("/" + SUELTOS):
        base = raiz[:-len(SUELTOS)].rstrip("/")
        resto = path[len(base) + 1:] if base else path
        return (not base or path.startswith(base + "/")) and "/" not in resto
    return not raiz or path.startswith(raiz + "/")


def raiz_efectiva(view: ProjectView, raiz: str | None) -> str:
    """`None` = recién abierto: se baja por los envoltorios que lo tienen casi todo."""
    if raiz is not None:
        return raiz.strip("/")
    raiz = ""
    while True:
        dentro = [f.path for f in view.files if _bajo(raiz, f.path)]
        if len(dentro) <= HOJA_MAX:
            return raiz
        cuenta: dict[str, int] = defaultdict(int)
        sueltos = 0
        for path in dentro:
            resto = path[len(raiz) + 1:] if raiz else path
            if "/" in resto:
                cuenta[resto.split("/", 1)[0]] += 1
            else:
                sueltos += 1
        if not cuenta or sueltos > 3:
            return raiz
        mayor, cuantos = max(cuenta.items(), key=lambda kv: kv[1])
        if cuantos < ENVOLTORIO * len(dentro):
            return raiz
        raiz = f"{raiz}/{mayor}" if raiz else mayor


def subvista(view: ProjectView, raiz: str) -> ProjectView:
    """El mismo proyecto con sólo lo que cuelga de `raiz` (para la rama de siempre de una hoja)."""
    guardadas = view.__dict__.setdefault("_subvistas", {})
    hecha = guardadas.get(raiz)
    if hecha is None:
        fuera = frozenset(f.path for f in view.files if not _bajo(raiz, f.path))
        hecha = guardadas[raiz] = ProjectView(RepoEnfocado(view.repo, fuera), view.name, view.root)
        hecha.__dict__["accesorios"] = frozenset()
    return hecha


def _fuera_de(raiz: str, path: str) -> str:
    """El grupo de fuera de un archivo: su carpeta un nivel por debajo de lo que comparte con `raiz`."""
    partes, mias = path.split("/")[:-1], raiz.split("/") if raiz else []
    comun = 0
    while comun < min(len(partes), len(mias)) and partes[comun] == mias[comun]:
        comun += 1
    return "/".join(partes[:comun + 1]) or "(raíz)"


def _niveles(nodos: list[str], deps: dict[str, set[str]]) -> dict[str, int]:
    """Nivel de cada módulo: 0 lo que no depende de nadie de aquí; un ciclo cuenta como un solo nudo."""
    indice, bajo, pila, en_pila, grupo = {}, {}, [], set(), {}
    contador = [0]

    def visitar(raiz: str) -> None:                  # Tarjan sin recursión
        trabajo = [(raiz, iter(sorted(deps.get(raiz, ()))))]
        indice[raiz] = bajo[raiz] = contador[0]
        contador[0] += 1
        pila.append(raiz)
        en_pila.add(raiz)
        while trabajo:
            nodo, hijos = trabajo[-1]
            for hijo in hijos:
                if hijo not in indice:
                    indice[hijo] = bajo[hijo] = contador[0]
                    contador[0] += 1
                    pila.append(hijo)
                    en_pila.add(hijo)
                    trabajo.append((hijo, iter(sorted(deps.get(hijo, ())))))
                    break
                if hijo in en_pila:
                    bajo[nodo] = min(bajo[nodo], indice[hijo])
            else:
                trabajo.pop()
                if trabajo:
                    padre = trabajo[-1][0]
                    bajo[padre] = min(bajo[padre], bajo[nodo])
                if bajo[nodo] == indice[nodo]:
                    while True:
                        miembro = pila.pop()
                        en_pila.discard(miembro)
                        grupo[miembro] = nodo
                        if miembro == nodo:
                            break

    for nodo in nodos:
        if nodo not in indice:
            visitar(nodo)
    nivel: dict[str, int] = {}
    miembros: dict[str, list[str]] = defaultdict(list)
    for m in nodos:
        miembros[grupo[m]].append(m)

    # Con los ciclos hechos un nudo el grafo ya no tiene vueltas: basta recordar lo calculado.
    def de(g: str) -> int:
        if g not in nivel:
            nivel[g] = 1 + max((de(grupo[dep]) for miembro in miembros[g]
                                for dep in deps.get(miembro, ()) if grupo[dep] != g), default=-1)
        return nivel[g]

    return {m: de(grupo[m]) for m in nodos}, grupo


def modulos(view: ProjectView, painter, raiz: str | None) -> Scene:
    """La escena de la rama por módulos de `raiz` (`None` = al abrir). `scene._raiz` dice cuál quedó."""
    raiz = raiz_efectiva(view, raiz)
    scene = Scene(mode="rama")
    scene._raiz = raiz
    scene._modulos = True

    # ── a qué módulo va cada archivo ─────────────────────────────────────────
    prefijo = f"{raiz}/" if raiz else ""
    sueltos = [f for f in view.files if _bajo(raiz, f.path) and "/" not in f.path[len(prefijo):]]
    juntos = len(sueltos) > SUELTOS_MAX
    modulo_de: dict[str, str] = {}
    cifras: dict[str, list] = defaultdict(lambda: [0, 0, defaultdict(int)])
    for f in view.files:
        if not _bajo(raiz, f.path):
            modulo_de[f.path] = FUERA + _fuera_de(raiz, f.path)
            continue
        resto = f.path[len(raiz) + 1:] if raiz else f.path
        if "/" in resto:
            mod = prefijo + resto.split("/", 1)[0] + "/"
        else:
            mod = prefijo + SUELTOS + "/" if juntos else f.path
        modulo_de[f.path] = mod
        c = cifras[mod]
        c[0] += 1
        c[1] += f.lines
        c[2][f.role] += 1

    # ── las dependencias, sumadas ────────────────────────────────────────────
    entre: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0])     # [cuántas, hacia atrás]
    seguras: dict[tuple[str, str], int] = defaultdict(int)
    probables = view.graph.probables
    for src, dst in view.simple_edges:
        a, b = modulo_de.get(src), modulo_de.get(dst)
        if a is None or b is None or a == b or (a.startswith(FUERA) and b.startswith(FUERA)):
            continue
        par = entre[(a, b)]
        par[0] += 1
        par[1] += view.is_backward(src, dst)
        seguras[(a, b)] += (src, dst) not in probables

    internos = sorted(cifras)
    deps: dict[str, set[str]] = defaultdict(set)
    for (a, b) in entre:
        if a in cifras and b in cifras:
            deps[a].add(b)
    nivel, grupo = _niveles(internos, deps)
    en_ciclo = {m for m in internos if sum(1 for o in internos if grupo[o] == grupo[m]) > 1}

    # Los de fuera: arriba quien usa esto, abajo lo que esto usa; los que más.
    usan = defaultdict(int)
    usados = defaultdict(int)
    for (a, b), (n, _) in entre.items():
        if a.startswith(FUERA) and b in cifras:
            usan[a] += n
        elif b.startswith(FUERA) and a in cifras:
            usados[b] += n
    arriba = sorted(usan, key=lambda g: (-usan[g], g))[:FUERA_MAX]
    abajo = sorted(usados, key=lambda g: (-usados[g], g))[:FUERA_MAX]

    # ── colocar por niveles ──────────────────────────────────────────────────
    maximo = max(nivel.values(), default=0)
    # Con muchos módulos, filas más anchas: ochenta de cinco en cinco eran una torre de diecisiete pisos.
    por_fila = max(FILA_MAX, round(math.sqrt(len(internos) * 2.2)))
    filas: list[list[str]] = []
    if arriba:
        filas.append(arriba)
    for n in range(maximo, -1, -1):
        de_nivel = sorted((m for m in internos if nivel[m] == n), key=lambda m: (-cifras[m][0], m))
        for i in range(0, len(de_nivel), por_fila):
            filas.append(de_nivel[i:i + por_fila])
    if abajo:
        filas.append(abajo)
    filas = _ordenar(filas, entre)

    mayor = max((cifras[m][0] for m in internos), default=1)

    def ancho(m: str) -> float:
        if m.startswith(FUERA) or m not in cifras:
            return MOD_W_MIN
        t = math.sqrt(cifras[m][0] / mayor)
        return MOD_W_MIN + (MOD_W_MAX - MOD_W_MIN) * t

    y = 0.0
    donde: dict[str, Node] = {}
    for fila in filas:
        total = sum(ancho(m) for m in fila) + COL_GAP * (len(fila) - 1)
        x = -total / 2
        for m in fila:
            w = ancho(m)
            donde[m] = scene.add_node(_nodo(view, m, x + w / 2, y, w, cifras, painter, m in en_ciclo))
            x += w + COL_GAP
        y += MOD_H + NIVEL_GAP

    # ── los hilos ────────────────────────────────────────────────────────────
    tope = max((n for (a, b), (n, _) in entre.items() if a in donde and b in donde), default=1)
    # Con muchos módulos, en reposo sólo las arterias (y lo rojo); lo demás y lo de fuera, al encender.
    muchos = len(internos) > MUCHOS_MODULOS
    visibles = set(sorted((k for k in entre if k[0] in cifras and k[1] in cifras),
                          key=lambda k: -entre[k][0])[:HILOS_MAX]) if muchos else None
    for (a, b), (n, atras) in sorted(entre.items()):
        na, nb = donde.get(a), donde.get(b)
        if na is None or nb is None:
            continue
        hilo = _hilo(na, nb, n, atras, tope)
        hilo.probable = not seguras[(a, b)]         # ninguna de las que suma está confirmada
        # Dentro de un ciclo todos van con todos: en reposo era un abanico de arcos; salen al encender uno.
        hilo.oculta = a in en_ciclo and b in en_ciclo and grupo[a] == grupo[b]
        if muchos and ((not hilo.backward and (a, b) not in visibles)
                       or a.startswith(FUERA) or b.startswith(FUERA)):
            hilo.oculta = True
        scene.add_link(hilo)

    # El resumen va junto a las migas, en la ventana: dentro del dibujo pisaba la fila de fuera.
    modulos_n = sum(1 for m in internos if m.endswith("/"))
    scene._resumen = f"{modulos_n} módulos · {_miles(sum(cifras[m][0] for m in internos))} archivos"
    return scene.index()


def _ordenar(filas: list[list[str]], entre) -> list[list[str]]:
    """Cada fila ordenada por el centro de sus vecinos de arriba y de abajo: menos cruces, sin esfuerzo."""
    vecinos: dict[str, set[str]] = defaultdict(set)
    for (a, b) in entre:
        vecinos[a].add(b)
        vecinos[b].add(a)
    for _ in range(3):
        for i in list(range(1, len(filas))) + list(range(len(filas) - 2, -1, -1)):
            otra = filas[i - 1] if i > 0 else filas[i + 1]
            sitio = {m: j for j, m in enumerate(otra)}

            def centro(m: str) -> float:
                cerca = [sitio[v] for v in vecinos[m] if v in sitio]
                return sum(cerca) / len(cerca) if cerca else len(otra) / 2

            filas[i] = sorted(filas[i], key=lambda m: (centro(m), m))
    return filas


def _nodo(view: ProjectView, m: str, x: float, y: float, w: float, cifras, painter,
          ciclo: bool = False) -> Node:
    if m.startswith(FUERA):
        carpeta = m[len(FUERA):]
        return Node(path=m, label=carpeta.rsplit("/", 1)[-1] or carpeta, x=x, y=y + MOD_H / 2, width=w,
                    height=MOD_H - 30, color=THEME.palette.ink_faint, shape=NodeShape.MODULE,
                    role="fuera", detail=carpeta, rank=0)
    if not m.endswith("/"):                          # un archivo suelto en la carpeta que se mira
        row = view.by_path[m]
        # Dentro de su carpeta basta el nombre: las migas ya dicen dónde se está.
        return Node(path=m, label=m.rsplit("/", 1)[-1], x=x, y=y + MOD_H / 2, width=w, height=MOD_H - 24,
                    color=painter.of(m), shape=NodeShape.MODULE, role=row.role.value,
                    detail=f"{row.lines} líneas", rank=1)
    archivos, lineas, papeles = cifras[m]
    reparto = tuple((ROLE_COLORS.get(p, THEME.palette.ink_faint), n / archivos)
                    for p, n in sorted(papeles.items(), key=lambda kv: -kv[1]))
    nombre = m.rstrip("/").rsplit("/", 1)[-1]
    if nombre == SUELTOS:
        carpeta = m.rstrip("/")[:-len(SUELTOS)].rstrip("/")
        nombre = f"archivos de {carpeta.rsplit('/', 1)[-1] or view.name}"
    return Node(path=m, label=nombre, x=x, y=y + MOD_H / 2, width=w, height=MOD_H,
                color=THEME.palette.ink, shape=NodeShape.MODULE, role="módulo",
                detail=f"{_miles(archivos)} archivo{'s' if archivos != 1 else ''} · {_lineas(lineas)}"
                       + (" · en ciclo" if ciclo else ""),
                rank=float(archivos), reparto=reparto)


def _hilo(a: Node, b: Node, cuantas: int, atras: int, tope: int) -> Link:
    """De quien depende (arriba) a su dependencia (abajo); lo que sube, en rojo. Grosor y opacidad por cuántas."""
    t = math.log1p(cuantas) / math.log1p(max(1, tope))
    sube = b.y < a.y - 1.0
    rojo = atras * 2 >= cuantas
    if abs(b.y - a.y) < 1.0:                        # en la misma fila: un arco por encima
        x0, y0, x1, y1 = a.x, a.y - a.height / 2, b.x, b.y - b.height / 2
        alto = 40.0 + abs(b.x - a.x) * 0.15
        puntos = (x0, y0, x0, y0 - alto, x1, y1 - alto, x1, y1)
    elif sube:
        x0, y0, x1, y1 = a.x, a.y - a.height / 2, b.x, b.y + b.height / 2
        medio = (y0 + y1) / 2
        puntos = (x0, y0, x0, medio, x1, medio, x1, y1)
    else:
        x0, y0, x1, y1 = a.x, a.y + a.height / 2, b.x, b.y - b.height / 2
        medio = (y0 + y1) / 2
        puntos = (x0, y0, x0, medio, x1, medio, x1, y1)
    fuera = a.role == "fuera" or b.role == "fuera"
    return Link(src=a.path, dst=b.path, points=puntos,
                color=THEME.palette.danger if rojo else THEME.palette.ink,
                width=0.8 + 1.6 * t, backward=rojo, arrow=True,
                alfa=(0.3 + 0.5 * t) if rojo else ((0.10 + 0.25 * t) if fuera else (0.16 + 0.5 * t)))


def _miles(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def _lineas(n: int) -> str:
    return f"{n / 1000:.0f} k líneas" if n >= 10_000 else f"{_miles(n)} líneas"


def rama_de(view: ProjectView, painter, raiz: str | None, clasica, por_modulos: bool = False) -> Scene:
    """La rama que toca: el proyecto entero salvo que se pida por módulos; y por módulos, al llegar a una
    carpeta pequeña, la de siempre con sólo sus archivos. `clasica(vista)` hace la de siempre."""
    if not por_modulos:
        return clasica(view)
    efectiva = raiz_efectiva(view, raiz)
    dentro = [f.path for f in view.files if _bajo(efectiva, f.path)]
    corte = len(efectiva) + 1 if efectiva else 0
    carpetas = {p[corte:].split("/", 1)[0] for p in dentro if "/" in p[corte:]}
    if not efectiva and not carpetas:                # sin carpetas no hay módulos que enseñar
        return clasica(view)
    # Pequeña, sin subcarpetas o «sus archivos sueltos»: la rama de siempre con ellos.
    if efectiva and (len(dentro) <= HOJA_MAX or not carpetas):
        escena = clasica(subvista(view, efectiva))
        escena._raiz = efectiva
        escena._modulos = False
        return escena
    return modulos(view, painter, efectiva)
