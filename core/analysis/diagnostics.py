"""
diagnostics.py — violaciones de capas, ciclos y reglas, en la línea exacta del
archivo que las causa.

No se recalcula nada de lo que ya calculan `capas` y `ciclos`: se reutilizan
tal cual `Architecture.is_backward` (la misma prueba que usa `Architecture`,
con el signo que costó arreglar una vez — ver `architecture.py`),
`DependencyGraph` y `reglas.infracciones`.  Lo único nuevo aquí es la LÍNEA:
una arista sólo sabe «este archivo depende de aquél», no en qué renglón.

Dos caminos:

- `file_diagnostics` sale del índice y busca la línea en el texto que se le
  dé (el del disco): es lo que lista el panel de problemas del proyecto.
- `en_vivo` sale del TEXTO QUE SE ESTÁ ESCRIBIENDO: lee sus imports con su
  línea y columna, los resuelve con el mismo `ImportResolver` que el índice y
  avisa en cuanto se escribe un `#include` que va contra las capas, que
  cerraría un ciclo o que rompe `chimera.reglas` — sin guardar ni reindexar.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from ..langs import of as language_of
from ..model import EdgeKind
from . import reglas as R
from .graph import STRUCTURAL

#: Una raíz desde la que escriben rutas al menos tantos archivos es de fiar (como `build.CONSENSO`).
CONSENSO = 3


@dataclass(slots=True)
class Diagnostic:
    """Un aviso sobre una línea concreta de un archivo."""

    line: int
    kinds: tuple[str, ...]     # ("regla",) · ("capa",) · ("ciclo",) · combinados
    message: str
    #: False: la flecha es deducida (el proyecto no confirma adónde apunta): aviso suave.
    seguro: bool = True
    #: Dónde subrayar dentro de la línea (−1: sin subrayado) y cuántos caracteres.
    col: int = -1
    largo: int = 0
    #: El archivo al que apunta, y la línea de `chimera.reglas` que rompe (0: ninguna).
    destino: str = ""
    regla: int = 0


@dataclass(slots=True)
class ProjectDiagnostic:
    """Un `Diagnostic`, pero con el archivo delante — para la lista de
    «problemas» de TODO el proyecto, no de uno solo."""

    path: str
    line: int
    kinds: tuple[str, ...]
    message: str
    seguro: bool = True
    regla: int = 0


def _read(root: Path, path: str) -> str | None:
    try:
        return (root / path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _primeras(text: str, palabras: set[str]) -> dict[str, tuple[int, int]]:
    """(línea, columna) de la primera vez que aparece cada palabra suelta, en UNA pasada.

    Una búsqueda por palabra recorría el archivo entero por cada flecha de símbolo: en un
    `.cpp` de quince mil líneas con cien flechas, eso no se puede hacer al ritmo de teclear."""
    if not palabras:
        return {}
    patron = re.compile(r"\b(" + "|".join(re.escape(p) for p in sorted(palabras, key=len, reverse=True))
                        + r")\b")
    out: dict[str, tuple[int, int]] = {}
    for lineno, linea in enumerate(text.splitlines(), start=1):
        for m in patron.finditer(linea):
            out.setdefault(m.group(1), (lineno, m.start()))
        if len(out) == len(palabras):
            break
    return out


def _salidas(view) -> dict[str, list]:
    """Las aristas estructurales resueltas, agrupadas por quién depende: una vez por índice
    (el panel del proyecto recorría la tabla entera una vez por archivo)."""
    guardado = view.__dict__.get("_salidas_diag")
    if guardado is None:
        guardado = {}
        for edge in view.repo.edges(STRUCTURAL):
            if edge.resolved and edge.src != edge.dst:
                guardado.setdefault(edge.src, []).append(edge)
        view.__dict__["_salidas_diag"] = guardado
    return guardado


def _nombre(view, path: str) -> str:
    fila = view.by_path.get(path)
    return fila.name if fila is not None else path.rsplit("/", 1)[-1]


def _capa_de(view, path: str) -> str | None:
    """La capa de un archivo; uno recién creado (aún sin indexar), la de sus vecinos de carpeta."""
    fila = view.by_path.get(path)
    if fila is not None:
        return fila.layer
    carpeta = path.rsplit("/", 1)[0] if "/" in path else ""
    vecino = next((f for f in view.files if f.folder == carpeta), None)
    return vecino.layer if vecino is not None else None


def _razones(view, path: str, destino: str, reglas, en_ciclo: bool,
             ya_existe: bool) -> list[tuple[str, str, int]]:
    """(tipo, mensaje, línea de la regla) de una dependencia `path → destino`."""
    out: list[tuple[str, str, int]] = []
    nombre = _nombre(view, destino)
    for i in R.infracciones(reglas, [(path, destino)]):
        out.append(("regla", f"rompe la regla «{i.regla.texto}» (chimera.reglas, línea {i.regla.linea})",
                    i.regla.linea))
    capa_a, capa_b = _capa_de(view, path), _capa_de(view, destino)
    if capa_a and capa_b and capa_a != capa_b and view.architecture.is_backward(capa_a, capa_b):
        out.append(("capa", f"va contra las capas: {capa_a} depende de {capa_b} ({nombre})", 0))
    if en_ciclo:
        out.append(("ciclo", f"en un ciclo con {nombre}" if ya_existe
                    else f"cierra un ciclo: {nombre} ya depende de este archivo", 0))
    return out


def _juntar(por_sitio: dict[tuple[int, int], list]) -> list[Diagnostic]:
    """Un aviso por LÍNEA, con todas sus razones (orden regla · capa · ciclo); se subraya el
    primer sitio de la línea, que es el del import cuando lo hay (van antes que los símbolos)."""
    orden = {"regla": 0, "capa": 1, "ciclo": 2}
    por_linea: dict[int, tuple[int, list]] = {}
    for (linea, col), entradas in por_sitio.items():
        primero = por_linea.get(linea)
        if primero is None:
            por_linea[linea] = (col, list(entradas))
        else:
            primero[1].extend(entradas)
    out: list[Diagnostic] = []
    for linea, (col, entradas) in sorted(por_linea.items()):
        largo = next(l for *_x, l, _d in entradas)
        razones = sorted({(k, m, n) for k, m, n, _s, _l, _d in entradas}, key=lambda r: (orden[r[0]], r[1]))
        kinds = tuple(dict.fromkeys(k for k, _m, _n in razones))
        seguro = any(s for *_x, s, _l, _d in entradas)
        mensaje = "; ".join(m for _k, m, _n in razones)
        if not seguro:
            mensaje += " · deducida: el proyecto no confirma que apunte ahí"
        out.append(Diagnostic(line=linea, kinds=kinds, message=mensaje[:1].upper() + mensaje[1:],
                              seguro=seguro, col=col, largo=largo,
                              destino=entradas[0][5], regla=min((n for _k, _m, n in razones if n), default=0)))
    return out


# ── desde el índice (panel de problemas) ────────────────────────────────────
def file_diagnostics(view, path: str, text: str | None = None) -> list[Diagnostic]:
    """Violaciones de capas, ciclos y reglas que salen de ESTE archivo según el índice, con la
    línea buscada en `text` (el disco si no se da).

    A lo sumo un `Diagnostic` por sitio: si una misma arista es a la vez violación de capas Y
    parte de un ciclo —pasa, sobre todo en ciclos entre capas—, sale una vez con las razones juntas.
    """
    if path not in view.by_path:
        return []
    if text is None:
        text = _read(view.root, path)
    if text is None:
        return []
    my_cycle = next((c for c in view.graph.cycles if path in c.members), None)
    reglas = R.de_la_vista(view)
    probables = view.graph.probables

    pendientes: list[tuple] = []
    palabras: set[str] = set()
    for edge in _salidas(view).get(path, ()):
        en_ciclo = my_cycle is not None and edge.dst in my_cycle.members
        razones = _razones(view, path, edge.dst, reglas, en_ciclo, ya_existe=True)
        if not razones:
            continue
        pendientes.append((edge, razones))
        if edge.kind is not EdgeKind.INCLUDE:
            palabras.add(edge.detail)

    lineas = text.splitlines()
    sitios_simbolo = _primeras(text, palabras)
    por_sitio: dict[tuple[int, int], list] = {}
    for edge, razones in pendientes:
        if edge.kind is EdgeKind.INCLUDE:
            sitio = next(((n, linea.find(edge.detail)) for n, linea in enumerate(lineas, start=1)
                          if edge.detail and edge.detail in linea), None)
        else:
            sitio = sitios_simbolo.get(edge.detail)
        if sitio is None:
            continue
        seguro = (edge.src, edge.dst) not in probables
        for kind, mensaje, n in razones:
            por_sitio.setdefault(sitio, []).append((kind, mensaje, n, seguro, len(edge.detail), edge.dst))
    return _juntar(por_sitio)


def project_diagnostics(view) -> list[ProjectDiagnostic]:
    """Cada aviso de capas, ciclos y reglas de TODO el proyecto — para el panel de «problemas».

    Recorre `file_diagnostics` archivo a archivo en vez de fundir la lógica en un único paso:
    evita mantener dos caminos que calculen la misma violación de dos formas que se desalineen.
    Sólo se abren los archivos que tienen algo que avisar."""
    out = []
    salidas = _salidas(view)
    for row in view.files:
        if row.path not in salidas:
            continue
        for d in file_diagnostics(view, row.path):
            out.append(ProjectDiagnostic(path=row.path, line=d.line, kinds=d.kinds,
                                         message=d.message, seguro=d.seguro, regla=d.regla))
    return out


# ── en vivo, sobre el texto del editor ──────────────────────────────────────
def _resolver(view):
    """El `ImportResolver` del índice (todos sus archivos, raíces declaradas y las que usan
    muchos), hecho una vez por índice: resolver un import al teclear cuesta microsegundos."""
    guardado = view.__dict__.get("_resolver_vivo")
    if guardado is not None:
        return guardado
    from ..raices import leer
    from ..resolve import ImportResolver
    filas = view.repo.files(None)
    raiz = Path(view.root)
    resolver = ImportResolver(filas, leer(raiz, [raiz / f.path for f in filas]))
    resolver.conocidas = _raices_usadas(view)
    view.__dict__["_resolver_vivo"] = resolver
    return resolver


def _raices_usadas(view) -> set[str]:
    """Las carpetas desde las que escriben rutas al menos `CONSENSO` archivos, sacadas de las
    flechas seguras del índice (lo mismo que decide `build._import_edges`)."""
    from ..resolve import _via_raiz
    usos: dict[str, set[str]] = {}
    for edge in view.repo.edges((EdgeKind.INCLUDE,)):
        if not edge.resolved or not edge.seguro:
            continue
        spec = language_of(Path(edge.src).suffix.lower())
        escrito = edge.detail.lower()
        if spec is not None and spec.module_sep != "/" and not escrito.startswith("."):
            escrito = escrito.replace(spec.module_sep, "/")
        partes = [p for p in escrito.split("/") if p not in ("", ".")]
        destino = edge.dst.lower()
        for ruta in (destino, destino.rsplit(".", 1)[0]):
            via = _via_raiz(ruta.split("/"), partes)
            if via.startswith("raiz:"):
                usos.setdefault(via[5:], set()).add(edge.src)
                break
    return {r for r, quien in usos.items() if len(quien) >= CONSENSO}


def _arriba(view, path: str) -> frozenset[str]:
    """Quién depende de `path`, directa o indirectamente: si un import nuevo apunta a uno de
    éstos, cierra un ciclo.  Una vez por archivo e índice."""
    cache = view.__dict__.setdefault("_arriba_vivo", {})
    if path not in cache:
        cache[path] = view.graph.reach(path, upstream=True) if path in view.graph.into or \
            path in view.graph.out else frozenset()
    return cache[path]


def en_vivo(view, path: str, texto: str) -> list[Diagnostic]:
    """Los avisos del texto que se está escribiendo: imports (resueltos al momento) y, del
    índice, los símbolos que usa este archivo, con la línea y la columna de AHORA."""
    from ..build import _es_solo_la_puerta
    from ..resolve import ADIVINADA, EXACTA
    from ..scan.scanner import imports_con_posicion

    ext = Path(path).suffix.lower()
    spec = language_of(ext)
    if spec is None:
        return []
    sep = spec.module_sep
    resolver = _resolver(view)
    reglas = R.de_la_vista(view)
    arriba = _arriba(view, path)
    probables = view.graph.probables
    existentes = {e.dst for e in _salidas(view).get(path, ())}
    declaradas = resolver._declaradas | resolver.conocidas

    resuelto: dict[str, list[str]] = {}
    via_de: dict[str, str] = {}
    sitio: dict[str, tuple[int, int, int]] = {}
    for raw, linea, col, largo in imports_con_posicion(texto, ext):
        hit, via = resolver.resolve_con_via(raw, path, ext)
        destinos = [t for t in hit if t != path and t in view.by_path]
        if destinos and raw not in resuelto:
            resuelto[raw], via_de[raw], sitio[raw] = destinos, via, (linea, col, largo)

    def cierta(raw: str, destino: str) -> bool:
        if (path, destino) in existentes:
            return (path, destino) not in probables
        via = via_de[raw]
        if via == EXACTA:
            return True
        return via.startswith("raiz:") and (via[5:] == "" or via[5:] in declaradas)

    por_sitio: dict[tuple[int, int], list] = {}
    vistos: set[str] = set()
    for raw, destinos in resuelto.items():
        # Los mismos descartes que el índice: la puerta de un paquete y el nombre de dentro.
        if _es_solo_la_puerta(raw, destinos, resuelto, sep, resolver):
            continue
        cabeza = raw.rsplit(sep, 1)[0] if sep in raw.lstrip(sep) else ""
        if via_de[raw] == ADIVINADA and cabeza in via_de and via_de[cabeza] != ADIVINADA:
            continue
        linea, col, largo = sitio[raw]
        for destino in destinos:
            vistos.add(destino)
            razones = _razones(view, path, destino, reglas, destino in arriba,
                               ya_existe=destino in existentes)
            for kind, mensaje, n in razones:
                por_sitio.setdefault((linea, col), []).append(
                    (kind, mensaje, n, cierta(raw, destino), largo, destino))

    # Los símbolos no se leen del texto al teclear: son los del índice, en su sitio de ahora.
    pendientes = []
    for edge in _salidas(view).get(path, ()):
        if edge.kind is EdgeKind.INCLUDE or edge.dst in vistos:
            continue
        razones = _razones(view, path, edge.dst, reglas, edge.dst in arriba, ya_existe=True)
        if razones:
            pendientes.append((edge, razones))
    lugares = _primeras(texto, {e.detail for e, _r in pendientes})
    for edge, razones in pendientes:
        lugar = lugares.get(edge.detail)
        if lugar is None:
            continue
        seguro = (edge.src, edge.dst) not in probables
        for kind, mensaje, n in razones:
            por_sitio.setdefault(lugar, []).append((kind, mensaje, n, seguro, len(edge.detail), edge.dst))
    return _juntar(por_sitio)
