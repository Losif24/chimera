"""
walker.py — recorrer el proyecto sin entrar donde no hay nada que ver.

El recorrido es recursivo y PODA: en cuanto una carpeta está en la lista de
descartes, no se baja por ella.  El diseño anterior recorría el árbol entero con
`rglob("*")` y descartaba después, mirando si alguna parte de la ruta estaba en
la lista — o sea que entraba en `node_modules`, listaba sus veinte mil archivos
y los tiraba uno a uno.  Podar en la puerta cuesta una comprobación por carpeta;
descartar después cuesta una por archivo, y en un proyecto con dependencias
instaladas eso es la diferencia entre un segundo y un minuto.
"""
from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

#: Carpetas que nunca contienen fuente propia: dependencias, artefactos de
#: compilación y metadatos de herramientas.
SKIP_DIRS = frozenset({
    "x64", "x86", "debug", "release", ".git", ".hg", ".svn", ".vs", "build",
    "generated", "obj", "bin", "node_modules", "__pycache__", ".vscode",
    "dist", ".idea", "venv", ".venv", "env", "site-packages", "target",
    ".gradle", "cmake-build-debug", "cmake-build-release", "vendor",
    "third_party", "external", ".next", "coverage", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", ".tox", ".eggs", "bower_components",
    "pods", "deriveddata", ".dart_tool", ".terraform", "out", "cmake_install",
})

#: Un archivo de código escrito por una persona no pesa dos megas.  Lo que los
#: pasa es generado —una tabla de datos, un parser volcado, un bundle— y leerlo
#: sólo aporta ruido al grafo y tiempo al reloj.
MAX_BYTES = 2_000_000


def walk(root: Path, skip: frozenset[str] = SKIP_DIRS,
         max_bytes: int = MAX_BYTES,
         extra_exts: frozenset[str] = frozenset(),
         sin_limite: frozenset[str] = frozenset()) -> list[Path]:
    """Todos los archivos candidatos del proyecto, podando por el camino.

    `extra_exts` suma extensiones que el indexador no lee (los `.md` y las
    imágenes que enseña el árbol de CODE); el indexado llama sin ellas.
    `sin_limite`: extensiones a las que no se aplica `max_bytes` (una foto
    pesa más de dos megas y no por eso es «generada»)."""
    from .scanner import kind_of

    found: list[Path] = []
    for entry in _descend(str(root), skip):
        path = Path(entry.path)
        sufijo = path.suffix.lower()
        if kind_of(path) is None and sufijo not in extra_exts:
            continue
        if sufijo in sin_limite:
            found.append(path)
            continue
        try:
            if entry.stat().st_size > max_bytes:
                continue
        except OSError:
            continue
        found.append(path)
    found.sort()
    return found


def walk_arbol(root: Path, skip: frozenset[str] = SKIP_DIRS) -> tuple[list[Path], list[Path]]:
    """Para el árbol de CODE: TODOS los archivos (cualquier extensión y tamaño: un `.txt`
    o un `.json` recién creados también se ven) y las carpetas sin nada dentro, que
    sin esto no salían —una carpeta recién creada está vacía—."""
    archivos: list[Path] = []
    vacias: list[Path] = []

    def bajar(carpeta: str) -> None:
        try:
            with os.scandir(carpeta) as entries:
                hijos = list(entries)
        except OSError:
            return
        algo = False
        for entry in hijos:
            try:
                if entry.is_dir(follow_symlinks=False):
                    if entry.name.lower() not in skip:
                        algo = True
                        bajar(entry.path)
                elif entry.is_file(follow_symlinks=False):
                    algo = True
                    archivos.append(Path(entry.path))
            except OSError:
                continue
        if not algo and carpeta != str(root):
            vacias.append(Path(carpeta))

    bajar(str(root))
    archivos.sort()
    vacias.sort()
    return archivos, vacias


def _descend(directory: str, skip: frozenset[str]) -> Iterator[os.DirEntry]:
    """Recorrido recursivo en profundidad, saltándose ramas enteras.

    Se apoya en `scandir` y no en `listdir` + `stat` porque el sistema de
    archivos ya devuelve, junto al nombre, si la entrada es carpeta: preguntarlo
    aparte es una llamada al sistema por archivo que no hace falta.
    """
    try:
        with os.scandir(directory) as entries:
            children = list(entries)
    except OSError:
        return
    for entry in children:
        try:
            if entry.is_dir(follow_symlinks=False):
                if entry.name.lower() in skip:
                    continue
                yield from _descend(entry.path, skip)
            elif entry.is_file(follow_symlinks=False):
                yield entry
        except OSError:
            continue
