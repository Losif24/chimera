"""
search.py — buscar texto de verdad dentro de los archivos, no sólo en sus
rutas.

`Repository.find()` ya contesta «¿qué archivos se llaman así?» mirando
rutas; esto contesta «¿qué archivos DICEN esto?», leyendo cada uno. Es la
otra mitad de una búsqueda, y la que un proyecto grande echa en falta antes
que ninguna otra.

A propósito NO busca en cada tecla, a diferencia de `findSymbols` —que
pregunta al índice ya en memoria—: esto lee TODOS los archivos del disco,
así que el llamador (`ui.bridge.searchText`) lo pide con Intro, no con cada
letra.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

#: Con menos letras, casi cualquier archivo del proyecto encaja: una
#: búsqueda así no filtra nada, sólo tarda.
MIN_QUERY_LEN = 2

#: Una palabra de una letra en un proyecto de verdad puede dar decenas de
#: miles de líneas. Un panel con eso dentro no es una lista que se pueda
#: mirar, es ruido — se corta y se dice cuánto se dejó fuera, el mismo
#: criterio que ya usa `IMPACT_RING_LIMIT` en `ui.bridge`.
MAX_RESULTS = 500


@dataclass(slots=True)
class Hit:
    path: str
    line: int
    text: str


def _read(root: Path, path: str) -> str | None:
    try:
        return (root / path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def search_text(view, query: str, *, case_sensitive: bool = False
                ) -> tuple[list[Hit], int]:
    """Cada línea de cada archivo de código que contiene `query` tal cual.

    Devuelve `(resultados, total_antes_de_cortar)`: el segundo número es lo
    que deja ver «y N más» sin tener que recorrer el proyecto una segunda
    vez sólo para contar.
    """
    query = query.strip()
    if len(query) < MIN_QUERY_LEN:
        return [], 0
    needle = query if case_sensitive else query.lower()

    out: list[Hit] = []
    total = 0
    for row in view.files:
        text = _read(view.root, row.path)
        if text is None:
            continue
        for lineno, line in enumerate(text.splitlines(), start=1):
            haystack = line if case_sensitive else line.lower()
            if needle in haystack:
                total += 1
                if len(out) < MAX_RESULTS:
                    out.append(Hit(path=row.path, line=lineno, text=line.strip()))
    return out, total
