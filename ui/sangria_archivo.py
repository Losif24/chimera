"""
sangria_archivo.py — cómo está sangrado un archivo (espacios o tabulaciones, de a cuánto) y
cómo pasarlo de uno a otro.

Sin Qt. El editor usaba siempre cuatro espacios: en un Makefile, un archivo de Go o un
proyecto con tabulaciones, Tab metía espacios y la sangría quedaba mezclada.
"""
from __future__ import annotations

from collections import Counter

ESPACIOS, TABS = "espacios", "tabs"
ANCHO_POR_DEFECTO = 4
#: Cuántas líneas se miran: la sangría de un archivo se nota en las primeras miles.
LIMITE_LINEAS = 5000
#: Saltos de sangría que valen como «un nivel», de más a menos preferido en un empate.
_NIVELES = (4, 2, 8, 3, 6)


def unidad(estilo: str, ancho: int) -> str:
    """Lo que inserta Tab: una tabulación o `ancho` espacios."""
    return "\t" if estilo == TABS else " " * max(1, ancho)


def detectar(texto: str) -> tuple[str, int] | None:
    """(estilo, ancho) con el que está sangrado el archivo, o None si no se puede saber.

    Con tabulaciones el ancho es el de la tabulación en pantalla (4). Con espacios sale del
    salto más repetido entre una línea y la siguiente; las de un solo espacio (el « * » de los
    comentarios de Javadoc) no cuentan."""
    tabs = espacios = 0
    saltos: Counter[int] = Counter()
    anchos: Counter[int] = Counter()
    previo = 0
    for linea in texto.split("\n", LIMITE_LINEAS)[:LIMITE_LINEAS]:
        contenido = linea.lstrip(" \t")
        if not contenido or contenido == "\r":
            continue
        cabeza = linea[:len(linea) - len(contenido)]
        if not cabeza:
            previo = 0
            continue
        if cabeza[0] == "\t":
            tabs += 1
            previo = -1
            continue
        if len(cabeza) < 2 or "\t" in cabeza:
            continue
        espacios += 1
        anchos[len(cabeza)] += 1
        if previo >= 0 and abs(len(cabeza) - previo) in _NIVELES:
            saltos[abs(len(cabeza) - previo)] += 1
        previo = len(cabeza)
    if not tabs and not espacios:
        return None
    if tabs > espacios:
        return TABS, ANCHO_POR_DEFECTO
    if saltos:
        mejor = min(saltos, key=lambda n: (-saltos[n], _NIVELES.index(n)))
        return ESPACIOS, mejor
    minimo = min(anchos)
    return ESPACIOS, minimo if minimo in _NIVELES else ANCHO_POR_DEFECTO


def _columnas(cabeza: str, parada: int) -> int:
    """Hasta qué columna llega la sangría `cabeza` con paradas de tabulación cada `parada`."""
    n = 0
    for c in cabeza:
        n = n + parada - n % parada if c == "\t" else n + 1
    return n


def a_espacios(texto: str, ancho: int) -> str:
    """Cada tabulación de la sangría pasa a espacios (paradas cada `ancho`)."""
    ancho = max(1, ancho)
    salida = []
    for linea in texto.split("\n"):
        contenido = linea.lstrip(" \t")
        cabeza = linea[:len(linea) - len(contenido)]
        salida.append(" " * _columnas(cabeza, ancho) + contenido if contenido and "\t" in cabeza else linea)
    return "\n".join(salida)


def a_tabulaciones(texto: str, ancho: int) -> str:
    """Cada `ancho` columnas de sangría pasan a una tabulación; lo que sobre queda en espacios."""
    ancho = max(1, ancho)
    salida = []
    for linea in texto.split("\n"):
        contenido = linea.lstrip(" \t")
        cabeza = linea[:len(linea) - len(contenido)]
        if not cabeza or not contenido:
            salida.append(linea)
            continue
        columnas = _columnas(cabeza, ancho)
        salida.append("\t" * (columnas // ancho) + " " * (columnas % ancho) + contenido)
    return "\n".join(salida)
