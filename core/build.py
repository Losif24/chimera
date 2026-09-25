"""
build.py — construir el índice: el único sitio donde se ve el proyecto entero.

El escáner mira un archivo cada vez y no puede contestar tres preguntas que sólo
tienen respuesta con todos los archivos delante:

1. **¿Qué carpeta es una capa?**  Casi todos los proyectos viven dentro de una
   carpeta contenedora (`Proyecto/Proyecto/…`, `src/…`).  Tomar la primera
   carpeta como capa deja UNA sola capa con todo dentro, que es lo mismo que no
   tener capas.  Se quita el prefijo que comparten TODOS los fuentes y se toma
   la siguiente: eso sí son las capas reales.
2. **¿A qué archivo apunta un include?**  `"../UI/Theme.hpp"` y `"Theme.hpp"`
   son el mismo archivo, y qué prefijo lleva cada uno depende de dónde esté
   quien lo incluye, no del archivo incluido.
3. **¿Qué identificadores son DEL proyecto?**  Sin ese filtro cada archivo
   «menciona» dos mil palabras y el grafo se vuelve ruido.

Por eso el trabajo va en dos pasadas y la segunda depende de la primera.  Y por
eso esta parte no está ni en el escáner —que corre en otro proceso y sólo ve un
archivo— ni en el que escribe, que no tiene por qué deducir nada.

**El historial de git también se pregunta aquí, aunque no sea una deducción.**
Es la única otra cosa —junto con el propio recorrido del árbol— que sale a
preguntarle algo al sistema en vez de mirar sólo los archivos ya leídos, y
`build()` ya corre entera en el hilo de fondo del indexador: es el único
sitio del programa donde preguntarle a un proceso externo, y tardar, no dejan
la ventana sin responder.
"""
from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .analysis.churn import git_actividad
from .analysis.metrics import lenguajes_por_peso
from .langs import of as language_of
from .model import Edge, EdgeKind, FileFacts, Kind
from .raices import Raices, leer as leer_raices
from .resolve import ADIVINADA, EXACTA, ImportResolver
from .scan import scan_all, walk
from .store import IndexWriter
from .store.cache import ScanCache

#: Un identificador de dos letras casa con demasiadas cosas para ser una pista.
MIN_SYMBOL_LEN = 3
MIN_STEM_LEN = 3
#: Una carpeta desde la que empiezan las rutas de al menos tantos archivos es una raíz de
#: verdad (`Lib/` en CPython, `src/libs` en Qt Creator) aunque ningún archivo la declare.
CONSENSO = 3
#: Hasta cuántos includes de distancia confirma un símbolo de C/C++ (ver `_symbol_edges`).
#: En Qt Creator de 3 a 6 recupera 384 flechas; de 6 a 10, una.
CIERRE_HONDO = 6

Log = Callable[[str], None]


@dataclass
class BuildReport:
    """Lo que costó indexar, para poder decirlo en vez de mostrar una barra."""

    root: Path
    files: int = 0
    build_files: int = 0
    #: Cuántos archivos no hubo ni que abrir porque no habían cambiado.
    reused: int = 0
    lines: int = 0
    symbols: int = 0
    languages: list[str] = field(default_factory=list)
    layer_prefix: str = ""
    edges: dict[str, int] = field(default_factory=dict)
    #: Cuántas de las resueltas son deducidas por parecido, y de dónde salieron las raíces.
    probables: int = 0
    fuentes_de_rutas: list[str] = field(default_factory=list)
    seconds: dict[str, float] = field(default_factory=dict)

    #: Las rutas que vio el recorrido: código más archivos de construcción.
    #: `files` sólo cuenta el código, así que quien quiera preguntar «¿sigue
    #: habiendo los mismos archivos que cuando indexé?» tiene que comparar
    #: contra ESTE número y no contra aquél.
    @property
    def scanned(self) -> int:
        return self.files + self.build_files

    @property
    def total_seconds(self) -> float:
        return sum(self.seconds.values())

    @property
    def total_edges(self) -> int:
        return sum(self.edges.values())


def build(root: Path, db: Path, *, log: Log = lambda _m: None,
          workers: int | None = None) -> BuildReport:
    """Indexa un proyecto entero y deja el resultado en `db`."""
    root = root.resolve()
    report = BuildReport(root=root)
    clock = _Clock(report.seconds)

    with clock("recorrer"):
        paths = walk(root)
        stats = _stats(paths, root)
    log(f"{len(paths)} archivos candidatos")

    with clock("leer"):
        cache = ScanCache.read(db)
        fresh, reused = _split(paths, root, stats, cache)
        report.reused = len(reused)
        if reused:
            log(f"{len(reused)} sin cambios desde la última vez")
        facts = scan_all(fresh, root, workers=workers) + reused
        # El orden del índice no puede depender de cómo se haya repartido el
        # trabajo: con el mismo proyecto delante tiene que salir el mismo
        # archivo, byte a byte, se haya leído todo o sólo lo que cambió.
        facts.sort(key=lambda f: f.path)

    with clock("deducir"):
        report.layer_prefix = _assign_layers(facts)
        raices = leer_raices(root, paths)
        report.fuentes_de_rutas = raices.fuentes
        edges = _resolve(facts, raices)

    with clock("historial"):
        actividad = git_actividad(root)

    source = [f for f in facts if f.kind is Kind.SOURCE]
    report.files = len(source)
    report.build_files = len(facts) - len(source)
    report.lines = sum(f.lines for f in source)
    report.symbols = sum(len(f.symbols) for f in facts)
    report.languages = lenguajes_por_peso(source)
    for edge in edges:
        key = edge.kind.value if edge.resolved else "externo"
        report.edges[key] = report.edges.get(key, 0) + 1
        report.probables += edge.resolved and not edge.seguro

    with clock("guardar"):
        with IndexWriter(db) as writer:
            writer.write(facts, edges, {
                "root": str(root),
                "files": report.files,
                "lines": report.lines,
                "languages": ",".join(report.languages),
                "layer_prefix": report.layer_prefix,
                "fuentes_de_rutas": ";".join(report.fuentes_de_rutas),
                "commits_total": actividad.total,
                "commits_recientes": actividad.total_reciente,
                "ventana_dias": actividad.dias,
            }, stats, actividad.commits, actividad.recientes)
    return report


def _stats(paths: list[Path], root: Path) -> dict[str, tuple[float, int]]:
    """Fecha y tamaño de cada archivo, en una pasada.

    Preguntarle al sistema por doscientos cincuenta archivos cuesta un par de
    milisegundos; leerlos y analizarlos cuesta tres segundos.  De esa diferencia
    vive el indexado incremental entero.
    """
    out: dict[str, tuple[float, int]] = {}
    for path in paths:
        try:
            info = path.stat()
        except OSError:
            continue
        out[path.relative_to(root).as_posix()] = (info.st_mtime, info.st_size)
    return out


def _split(paths: list[Path], root: Path,
           stats: dict[str, tuple[float, int]],
           cache: ScanCache) -> tuple[list[Path], list[FileFacts]]:
    """Los que hay que leer, y los que ya se leyeron y siguen igual."""
    if not cache.size:
        return paths, []
    fresh: list[Path] = []
    reused: list[FileFacts] = []
    for path in paths:
        rel = path.relative_to(root).as_posix()
        stat = stats.get(rel)
        facts = cache.take(rel, *stat) if stat else None
        if facts is None:
            fresh.append(path)
        else:
            reused.append(facts)
    return fresh, reused


# ── 1 · las capas ───────────────────────────────────────────────────────────
#: Si una sola capa se lleva más de esta parte del proyecto, no es una capa: es
#: la carpeta contenedora disfrazada, y las capas de verdad están dentro.
DOMINANT_SHARE = 0.7


def _assign_layers(facts: list[FileFacts]) -> str:
    """Reasigna capa y carpeta quitando el prefijo común.  Devuelve el prefijo."""
    sources = [f.path for f in facts if f.kind is Kind.SOURCE]
    prefix = _layer_prefix(sources)
    cut = len(prefix)
    for f in facts:
        rest = f.path.split("/")[cut:]
        f.layer = rest[0] if len(rest) > 1 else "(raíz)"
        f.folder = "/".join(rest[:-1]) or "(raíz)"
    return "/".join(prefix)


def _layer_prefix(paths: list[str]) -> list[str]:
    """Hasta dónde hay que bajar para encontrar las capas de verdad.

    Se empieza por el prefijo que comparten TODOS los archivos, y luego se sigue
    bajando mientras una sola carpeta se lleve casi todo el proyecto.  Lo
    segundo hace falta porque el prefijo común se rompe con un solo archivo
    suelto: un `setup.py` o un lanzador en la raíz basta para que no haya
    prefijo, y entonces las siete capas reales de `paquete/` quedan metidas
    dentro de una única capa llamada `paquete` — que es lo mismo que no tener
    capas.

    Es recursivo por naturaleza: bajar un nivel deja el mismo problema un nivel
    más abajo, y se para cuando ninguna carpeta domina o cuando ya no queda
    nada dentro.
    """
    prefix = _common_prefix(paths)
    while True:
        depth = len(prefix)
        below = [p.split("/") for p in paths if len(p.split("/")) > depth + 1]
        if not below:
            return prefix
        counts: dict[str, int] = {}
        for parts in below:
            counts[parts[depth]] = counts.get(parts[depth], 0) + 1
        winner = max(counts, key=lambda k: counts[k])
        if counts[winner] < len(paths) * DOMINANT_SHARE:
            return prefix
        # Bajar sólo si dentro hay más de una carpeta que mirar; si no, el
        # nivel siguiente sería otra capa única y no se habría ganado nada.
        inside = {parts[depth + 1] for parts in below
                  if parts[depth] == winner and len(parts) > depth + 2}
        if len(inside) < 2:
            return prefix
        prefix = prefix + [winner]


def _common_prefix(paths: list[str]) -> list[str]:
    """Las carpetas que comparten TODOS los archivos de código."""
    if len(paths) < 2:
        return []
    parts = [p.split("/")[:-1] for p in paths]
    shortest = min(len(p) for p in parts)
    prefix: list[str] = []
    for i in range(shortest):
        column = {p[i] for p in parts}
        if len(column) != 1:
            break
        prefix.append(parts[0][i])
    return prefix


# ── 2 · las aristas ─────────────────────────────────────────────────────────
def _resolve(facts: list[FileFacts], raices: Raices | None = None) -> list[Edge]:
    """Todas las dependencias del proyecto, por las tres vías."""
    imports = _import_edges(facts, raices)
    reachable: dict[str, set[str]] = {}
    seguros: dict[str, set[str]] = {}
    for edge in imports:
        if edge.resolved:
            reachable.setdefault(edge.src, set()).add(edge.dst)
            if edge.seguro:
                seguros.setdefault(edge.src, set()).add(edge.dst)
    return imports + _symbol_edges(facts, reachable, seguros) + _mention_edges(facts)


def _import_edges(facts: list[FileFacts], raices: Raices | None = None) -> list[Edge]:
    """Un include o import por arista, resuelto contra el propio proyecto.

    El trabajo fino —qué archivo es `..langs.spec`— está en `resolve.py`, que
    es donde tiene sentido: aquí sólo se recorre y se decide qué hacer con lo
    que no resuelve.

    Y hay una regla para eso: **un import compuesto cuyo prefijo tampoco
    resuelve no se apunta dos veces**.  `from dataclasses import dataclass,
    field` deja tres rastros —`dataclasses`, `dataclasses.dataclass` y
    `dataclasses.field`— y los tres son la MISMA dependencia externa.  Sin este
    descarte, la ficha de un archivo listaba veinte dependencias de fuera donde
    hay cuatro bibliotecas, y eso tapaba lo único que interesa de la lista: si
    algo que debería ser de casa está saliendo fuera.

    **Y cada flecha dice si es segura.**  Lo es si se encontró como la
    encontraría el compilador —la ruta escrita, desde quien importa, desde una
    carpeta que el proyecto declara o desde una que usan al menos `CONSENSO`
    archivos—; si se casó por parecido, queda como «probable».
    """
    resolver = ImportResolver(facts, raices)
    out: list[Edge | tuple] = []
    usos: dict[str, set[str]] = {}          # raíz → quién escribe rutas desde ella

    def resuelve(f: FileFacts):
        resuelto: dict[str, list[str]] = {}
        via_de: dict[str, str] = {}
        missing: list[str] = []
        for raw in f.imports:
            hit, via = resolver.resolve_con_via(raw, f.path, f.ext)
            targets = [t for t in hit if t != f.path]
            if targets:
                resuelto[raw] = targets
                via_de[raw] = via
                if via.startswith("raiz:"):
                    usos.setdefault(via[5:], set()).add(f.path)
            else:
                missing.append(raw)
        return resuelto, via_de, missing

    hechos = {f.path: resuelve(f) for f in facts}
    # Segunda pasada, sólo para lo dudoso: con las raíces que ya usa el proyecto, un empate
    # (`frameobject.h` en `Include/` y en `Include/cpython/`) se decide por la que usan todos.
    resolver.conocidas = {r for r, quien in usos.items() if len(quien) >= CONSENSO}
    for f in facts:
        if ADIVINADA in hechos[f.path][1].values():
            hechos[f.path] = resuelve(f)

    for f in facts:
        spec = language_of(f.ext)
        sep = spec.module_sep if spec is not None else "/"
        written = set(f.imports)
        resuelto, via_de, missing = hechos[f.path]

        found: dict[str, str] = {}
        vias: dict[str, list[str]] = {}
        for raw, targets in resuelto.items():
            if _es_solo_la_puerta(raw, targets, resuelto, sep, resolver):
                continue
            # `from django.apps import apps` deja `django.apps.apps`: si el módulo resolvió sin
            # dudas y esto sólo por parecido (`tests/apps/apps.py`), es un nombre de dentro.
            cabeza = raw.rsplit(sep, 1)[0] if sep in raw.lstrip(sep) else ""
            if (via_de[raw] == ADIVINADA and cabeza in via_de
                    and via_de[cabeza] != ADIVINADA):
                continue
            for target in targets:
                found.setdefault(target, raw)
                vias.setdefault(target, []).append(via_de[raw])
        for target, raw in found.items():
            out.append((f.path, target, raw, vias[target]))
        for raw in missing:
            head = raw.rsplit(sep, 1)[0] if sep in raw else ""
            if head and head in written:
                continue
            out.append(Edge(f.path, raw, EdgeKind.INCLUDE, raw, resolved=False))

    declaradas = raices.carpetas if raices is not None else set()

    def cierta(via: str) -> bool:
        if via == EXACTA:
            return True
        if via == ADIVINADA:
            return False
        raiz = via[5:]
        return raiz == "" or raiz in declaradas or len(usos.get(raiz, ())) >= CONSENSO

    return [e if isinstance(e, Edge) else
            Edge(e[0], e[1], EdgeKind.INCLUDE, e[2], seguro=any(cierta(v) for v in e[3]))
            for e in out]


def _es_solo_la_puerta(raw: str, targets: list[str],
                       resuelto: dict[str, list[str]], sep: str,
                       resolver: ImportResolver) -> bool:
    """Si esta flecha sólo apunta a la puerta de la carpeta a la que se entra.

    `from . import roles` deja dos rastros: `.`, que es el `__init__.py` del
    paquete, y `.roles`, que es el archivo.  Dibujar los dos pone al paquete
    dependiendo de su miembro mientras el miembro depende del paquete — un
    ciclo de mentira por cada carpeta del proyecto, y con él una «arquitectura
    anudada» que no existía.

    Lo que NO es este caso: `import app` junto a `from app.interfaz import x`.
    Ahí el prefijo entra por una puerta y lo concreto sale por otra distinta, y
    las dos dependencias son ciertas.  Por eso la condición no es «hay algo más
    largo» sino «hay algo más largo DETRÁS DE ESTA MISMA PUERTA».
    """
    if not all(resolver.es_puerta(t) for t in targets):
        return False
    carpetas = {t.rsplit("/", 1)[0] for t in targets}
    for otro, destinos in resuelto.items():
        if otro == raw:
            continue
        if not (otro.startswith(raw + sep) or
                (raw.endswith(sep) and otro.startswith(raw))):
            continue
        if any(d.rsplit("/", 1)[0] in carpetas for d in destinos):
            return True
    return False


def _symbol_edges(facts: list[FileFacts], reachable: dict[str, set[str]],
                  seguros: dict[str, set[str]] | None = None) -> list[Edge]:
    """Quién usa un símbolo que define otro.

    Ésta es la vía que ve el acoplamiento que no aparece en ningún `#include`:
    un tipo usado a través de una declaración adelantada, una función libre, un
    enum compartido.

    Dos filtros, y los dos salieron de ver al programa mentir sobre sí mismo.

    **Un nombre que define más de un archivo no sirve de pista.**  `Overview`,
    `Search`, `Index` o `Layers` son nombres que en un proyecto mediano existen
    dos o tres veces sin ninguna relación entre ellos.  Atribuirlos al primero
    que apareció inventa una dependencia entre dos archivos que no se conocen —
    y como esas flechas van en las dos direcciones, salían luego como ciclos.

    **Lo propio cuenta también por su nombre corto.**  Un método `FolderNode.walk`
    se guarda con el nombre largo, así que al mirar «¿es mío este `walk`?» la
    respuesta salía que no, y el archivo acababa dependiendo de cualquier otro
    que tuviera una función `walk` suelta.

    Y un tercero, el que más ensuciaba: **en los lenguajes donde hay que
    importar, un símbolo sólo cuenta si el archivo importa de dónde sale.**  Una
    variable local llamada `out` casaba con la función `out()` de otro módulo, y
    con eso el núcleo del programa aparecía dependiendo de la consola diez veces.
    En C y C++ no se aplica: allí una cabecera arrastra a las suyas y un tipo
    llega sin que nadie lo pida, que es justo donde este rastro sirve para algo.

    Un símbolo casa por su NOMBRE, así que la flecha sólo es segura si además
    quien lo usa importa (con import seguro) el archivo que lo define.
    """
    from .analysis.metrics import es_accesorio, es_ajeno
    from .langs import of as language_of
    spec_of = {f.path: language_of(f.ext) for f in facts}
    accesorio = {f.path for f in facts if es_accesorio(f.path)}
    ajeno = {f.path for f in facts if es_ajeno(f.path)}
    owners: dict[str, set[str]] = {}
    kind_of: dict[str, str] = {}
    for f in facts:
        for name, kind in f.defines:
            if "::" in name or "." in name or len(name) < MIN_SYMBOL_LEN:
                continue
            owners.setdefault(name, set()).add(f.path)
            kind_of[name] = kind
    owner = {name: next(iter(paths))
             for name, paths in owners.items() if len(paths) == 1}

    # En C y C++ un tipo llega por la cadena de cabeceras: confirmado si su archivo (o su pareja
    # `.h`/`.cpp`) está a `CIERRE_HONDO` includes seguros o menos.
    stem_of = {f.path: f.stem for f in facts}
    pareja: dict[str, set[str]] = {}
    for f in facts:
        pareja.setdefault(f.path.rsplit(".", 1)[0].lower(), set()).add(f.path)
    memo: dict[str, frozenset[str]] = {}

    def cierre(src: str) -> frozenset[str]:
        if src not in memo:
            vistos, frente = set(), [src]
            for _ in range(CIERRE_HONDO):
                frente = [d for s in frente for d in (seguros or {}).get(s, ()) if d not in vistos]
                vistos.update(frente)
            memo[src] = frozenset(p for d in vistos for p in pareja[d.rsplit(".", 1)[0].lower()])
        return memo[src]

    out: list[Edge] = []
    for f in facts:
        if f.kind is not Kind.SOURCE:
            continue
        mine = set()
        for name, _kind in f.defines:
            mine.add(name)
            mine.add(name.rsplit("::", 1)[-1].rsplit(".", 1)[-1])
        spec = language_of(f.ext)
        gated = spec is not None and spec.explicit_imports
        scope = spec.symbol_kinds if spec is not None else frozenset()
        allowed = reachable.get(f.path, frozenset())
        confirmados = (seguros or {}).get(f.path, frozenset()) if gated else cierre(f.path)
        # El vocabulario es un conjunto, y recorrer un conjunto sigue el
        # orden de sus huellas: cambia entre ejecuciones del intérprete.
        # Ordenado, dos indexados del mismo proyecto dan el mismo índice,
        # que es lo que permite comparar dos bases para ver si algo ha
        # cambiado de verdad.
        for ident in sorted(f.idents):
            target = owner.get(ident)
            if target is None or target == f.path or ident in mine:
                continue
            if gated and target not in allowed:
                continue
            if scope and kind_of.get(ident) not in scope:
                continue
            # Un `namespace col` de un .cpp casaba con cada variable `col` del proyecto (54 flechas falsas).
            if kind_of.get(ident) == "namespace" and ident not in f.qualifiers:
                continue
            # Qt Creator: 2.000 .cpp dependían de un `isEmpty` de un .qml, de un `emit` de un .py
            # y de un `start` de un .go. Un símbolo sólo se usa desde su propio lenguaje.
            if spec_of.get(target) is not spec:
                continue
            # …y de `templ01.cpp`, una prueba que declara un `QString` de mentira (9.314 flechas):
            # el producto no tira de pruebas ni ejemplos, y lo de terceros sólo cuenta si se incluye.
            if target in accesorio and f.path not in accesorio:
                continue
            if target in ajeno and target not in allowed:
                continue
            # En QML el tipo ES el archivo (`GraphCanvas { }` → GraphCanvas.qml): la regla del lenguaje.
            es_el_archivo = spec is not None and spec.file_is_type and stem_of[target] == ident
            # `class ChartWidget;` es el código diciendo de qué tipo depende, sin cabecera por medio.
            out.append(Edge(f.path, target, EdgeKind.SYMBOL, ident,
                            seguro=es_el_archivo or target in confirmados or ident in f.adelantadas))
    return out


def _mention_edges(facts: list[FileFacts]) -> list[Edge]:
    """Quién nombra a quién por nombre de archivo.

    Ésta es la vía que ve los archivos de registro: un `.vcxproj` no incluye
    nada ni usa símbolos, pero NOMBRA archivos, y ahí vive la mitad del
    acoplamiento real de un proyecto compilado — el ritual de dar de alta un
    archivo nuevo en el sistema de compilación, en un script, en una lista.

    **Se busca la palabra entera, no el trozo.**  Antes esto era «¿aparece el
    texto `Theme` en algún sitio del archivo?», y así `ThemeManager` contaba
    como una mención de `Theme.hpp`.  Eso inventa dependencias que no existen y
    ensucia justo lo que sostiene el aprendizaje de convenciones.  Comparar
    palabras enteras además cambia el coste: de mirar cada nombre dentro de cada
    archivo —el número de archivos al cuadrado— a una intersección de conjuntos
    por archivo.  En un proyecto de doscientos apenas se nota; en uno de cinco
    mil es la diferencia entre indexar y esperar.

    Se comparan en minúsculas porque un `CMakeLists.txt` escribe
    `chartwidget.cpp` y el archivo se llama `ChartWidget.cpp`: son el mismo.

    **Sólo miran los archivos de registro, y es la mitad de la idea.**  Aplicado
    también al código, esto convierte cualquier palabra que se llame como un
    archivo en una flecha: un `self.commands` de la línea de órdenes apuntando a
    `commands.py`, una variable `source` apuntando a `source.py`.  Eran
    trescientas dependencias inventadas en un proyecto de cincuenta archivos,
    y cada una ensuciaba dos cosas a la vez: el «quién depende de mí» de la
    ficha y —peor— el aprendizaje de convenciones, que se apoya en quién se
    parece a quién.  Lo que el código usa de verdad ya lo dicen las otras dos
    vías, que miran el import y el símbolo y no la coincidencia de palabras.
    """
    owners: dict[str, list[str]] = {}
    for f in facts:
        if len(f.stem) >= MIN_STEM_LEN:
            owners.setdefault(f.stem.lower(), []).append(f.path)

    out: list[Edge] = []
    for f in facts:
        if f.kind is not Kind.BUILD:
            continue
        vocabulary = {w.lower() for w in f.idents}
        for raw in f.imports:
            # `#include "UI/Theme.hpp"` es una CADENA, así que el blanqueado ya
            # se la comió: el nombre hay que sacarlo de la lista de imports.
            vocabulary.add(raw.rsplit("/", 1)[-1].split(".")[0].lower())
        # La intersección se ordena antes de recorrerla: sin eso el índice
        # sale con las mismas filas en distinto orden en cada indexado, y dos
        # índices del mismo proyecto dejan de poder compararse.
        for stem in sorted(vocabulary & owners.keys()):
            for target in owners[stem]:
                if target != f.path:
                    out.append(Edge(f.path, target, EdgeKind.NAME, stem))
    return out


class _Clock:
    """Cronómetro por etapa.  Sirve para decir dónde se fue el tiempo."""

    def __init__(self, into: dict[str, float]):
        self._into = into
        self._label = ""
        self._start = 0.0

    def __call__(self, label: str) -> _Clock:
        self._label = label
        return self

    def __enter__(self) -> _Clock:
        self._start = time.perf_counter()
        return self

    def __exit__(self, *_exc) -> None:
        self._into[self._label] = time.perf_counter() - self._start
