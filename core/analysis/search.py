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

`patron` es el ÚNICO sitio donde se construye lo que se busca —texto tal cual,
palabra completa o expresión regular—: lo usan esta búsqueda, la de una
carpeta suelta y el reemplazo (`ui/reemplazar.py`), así que las tres encuentran
exactamente lo mismo.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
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
    #: (inicio, fin) de cada coincidencia dentro de `text`: el panel resalta lo que casó de
    #: verdad (con una regex, el QML no podría repetir la búsqueda: su JavaScript no es Python).
    spans: tuple[tuple[int, int], ...] = field(default_factory=tuple)


class PatronInvalido(ValueError):
    """Una expresión regular mal escrita; el mensaje dice qué y dónde."""


def patron(consulta: str, mayusculas: bool = False, palabra: bool = False,
           regex: bool = False) -> re.Pattern:
    """Lo que se busca, compilado: literal (escapado) o expresión regular (sintaxis de Python),
    entera o como palabra completa.  `^` y `$` son de cada línea, también al reemplazar sobre el
    archivo entero."""
    cuerpo = consulta if regex else re.escape(consulta)
    if palabra:
        cuerpo = rf"(?<!\w)(?:{cuerpo})(?!\w)"
    try:
        return re.compile(cuerpo, (0 if mayusculas else re.IGNORECASE) | re.MULTILINE)
    except re.error as error:
        donde = f" (posición {error.pos + 1})" if error.pos is not None else ""
        raise PatronInvalido(f"{error.msg}{donde}") from error


def tramos(expresion: re.Pattern, linea: str) -> tuple[tuple[int, int], ...]:
    """Dónde casa `expresion` en una línea, relativo a la línea SIN la sangría (como `Hit.text`);
    las coincidencias vacías (un `^` suelto) no cuentan."""
    sangria = len(linea) - len(linea.lstrip())
    visible = len(linea.strip())
    return tuple((max(0, m.start() - sangria), min(visible, m.end() - sangria))
                 for m in expresion.finditer(linea) if m.end() > m.start())


def _read(root: Path, path: str) -> str | None:
    try:
        return (root / path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def search_text(view, query: str, *, case_sensitive: bool = False, whole_word: bool = False,
                regex: bool = False) -> tuple[list[Hit], int]:
    """Cada línea de cada archivo de código donde casa `query` (ver `patron`).

    Devuelve `(resultados, total_antes_de_cortar)`: el segundo número es lo
    que deja ver «y N más» sin tener que recorrer el proyecto una segunda
    vez sólo para contar.  Una regex mal escrita lanza `PatronInvalido`.
    """
    if not regex:
        query = query.strip()
    if len(query.strip()) < MIN_QUERY_LEN:
        return [], 0
    expresion = patron(query, case_sensitive, whole_word, regex)
    # Texto tal cual: primero la comparación barata, y la regex sólo en las líneas que casan.
    literal = None if regex else (query if case_sensitive else query.lower())

    out: list[Hit] = []
    total = 0
    for row in view.files:
        text = _read(view.root, row.path)
        if text is None:
            continue
        for lineno, line in enumerate(text.splitlines(), start=1):
            if literal is not None and literal not in (line if case_sensitive else line.lower()):
                continue
            encontrados = tramos(expresion, line)
            if not encontrados:
                continue
            total += 1
            if len(out) < MAX_RESULTS:
                out.append(Hit(path=row.path, line=lineno, text=line.strip(), spans=encontrados))
    return out, total
