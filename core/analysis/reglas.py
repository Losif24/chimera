"""
reglas.py — las reglas de arquitectura que escribe el propio proyecto, y quién las rompe.

Las capas se deducen del árbol; lo que el equipo QUIERE —«el núcleo no conoce la interfaz»,
«los motores sólo tiran del modelo»— no se puede deducir: se escribe.  Un archivo de texto en
la raíz, `chimera.reglas`, una regla por línea:

    core     !-> ui              # core no puede depender de ui
    render   !-> ui, cli
    core/model => core/model     # model sólo puede depender de sí mismo
    **/tests !-> **/internal

A la izquierda, de quién se habla; a la derecha, carpetas (o patrones con `*`).  `!->` prohíbe;
`=>` permite sólo eso (y lo de la propia carpeta).  Sirve igual en el mapa que en CI
(`ch comprobar`), porque se evalúa sobre el mismo grafo.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path

ARCHIVO = "chimera.reglas"
_LINEA = re.compile(r"^\s*(?P<origen>\S+)\s*(?P<op>!->|=>)\s*(?P<destinos>.+?)\s*$")


@dataclass(frozen=True)
class Regla:
    origen: str
    prohibe: bool                   # True: `!->`; False: `=>` (sólo éstos)
    destinos: tuple[str, ...]
    linea: int
    texto: str


@dataclass(frozen=True)
class Infraccion:
    regla: Regla
    src: str
    dst: str
    seguro: bool                    # False: la flecha es deducida (no rompe CI, avisa)


def leer(raiz: Path) -> tuple[list[Regla], list[str]]:
    """Las reglas de `chimera.reglas` y las líneas que no se entendieron (para decirlo)."""
    archivo = Path(raiz) / ARCHIVO
    try:
        texto = archivo.read_text(encoding="utf-8")
    except OSError:
        return [], []
    return analizar(texto)


def de_la_vista(view) -> list[Regla]:
    """Las reglas del proyecto de `view`, releídas sólo si `chimera.reglas` cambió en disco:
    editarlas en CODE y guardar se nota en el acto, sin reindexar."""
    raiz = getattr(view, "root", None)
    if not raiz:
        return []
    archivo = Path(raiz) / ARCHIVO
    try:
        sello = archivo.stat().st_mtime_ns
    except OSError:
        sello = None
    guardado = view.__dict__.get("_reglas_leidas")
    if guardado is not None and guardado[0] == sello:
        return guardado[1]
    reglas = leer(raiz)[0] if sello is not None else []
    view.__dict__["_reglas_leidas"] = (sello, reglas)
    return reglas


def analizar(texto: str) -> tuple[list[Regla], list[str]]:
    reglas: list[Regla] = []
    malas: list[str] = []
    for n, cruda in enumerate(texto.splitlines(), 1):
        linea = cruda.split("#", 1)[0].strip()
        if not linea:
            continue
        hallada = _LINEA.match(linea)
        if hallada is None:
            malas.append(f"línea {n}: «{cruda.strip()}»")
            continue
        destinos = tuple(d.strip().strip("/") for d in hallada["destinos"].split(",") if d.strip())
        reglas.append(Regla(hallada["origen"].strip("/"), hallada["op"] == "!->", destinos,
                            n, linea))
    return reglas, malas


def casa(patron: str, path: str) -> bool:
    """`core` casa con `core/x.py` y con `core/a/b.py`; con comodines, contra la carpeta o la ruta."""
    if any(c in patron for c in "*?["):
        carpeta = path.rsplit("/", 1)[0] if "/" in path else ""
        return (fnmatchcase(path, patron) or fnmatchcase(carpeta, patron)
                or fnmatchcase(path, patron + "/*"))
    return path == patron or path.startswith(patron + "/")


def infracciones(reglas: list[Regla], pares, probables=frozenset()) -> list[Infraccion]:
    """Cada dependencia (`pares`: (src, dst)) que rompe alguna regla, una vez por regla."""
    out: list[Infraccion] = []
    for regla in reglas:
        for src, dst in pares:
            if not casa(regla.origen, src) or casa(regla.origen, dst):
                continue
            nombrado = any(casa(d, dst) for d in regla.destinos)
            if nombrado == regla.prohibe:
                out.append(Infraccion(regla, src, dst, (src, dst) not in probables))
    out.sort(key=lambda i: (i.regla.linea, i.src, i.dst))
    return out
