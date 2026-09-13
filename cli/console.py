"""
console.py — escribir en la terminal sin ensuciar la salida.

Dos reglas.

**El color es opcional y se detecta, no se supone.**  Si la salida va a un
archivo o a una tubería —`chimera capas > capas.txt`, `chimera ver X | grep`— los
códigos de color se cuelan en el texto y lo estropean.  Se miran las señales de
siempre: si no hay terminal detrás, o el entorno pide que no haya color, no hay
color.

**Los avisos van por el canal de errores.**  «Indexando…» no es el resultado del
comando; el resultado es el informe.  Mezclarlos hace que redirigir la salida a
un archivo se lleve dentro las líneas de progreso.
"""
from __future__ import annotations

import os
import sys

_ANSI = {
    "reset": "\033[0m", "bold": "\033[1m", "dim": "\033[2m",
    "accent": "\033[38;5;179m", "good": "\033[38;5;79m",
    "warn": "\033[38;5;215m", "bad": "\033[38;5;203m",
}


def _supported() -> bool:
    if os.environ.get("NO_COLOR"):
        return False
    if not sys.stdout.isatty():
        return False
    if sys.platform == "win32":
        # La terminal moderna de Windows entiende ANSI; la consola heredada no,
        # y se delata por no traer esta variable.
        return bool(os.environ.get("WT_SESSION") or
                    os.environ.get("TERM") or
                    os.environ.get("ANSICON"))
    return True


COLOR = _supported()


def paint(text: str, style: str) -> str:
    if not COLOR or style not in _ANSI:
        return text
    return f"{_ANSI[style]}{text}{_ANSI['reset']}"


def out(text: str = "") -> None:
    """El resultado del comando.  Esto es lo que se puede redirigir."""
    print(text)


def note(text: str) -> None:
    """Progreso y contexto.  Va por el canal de errores a propósito."""
    print(paint(text, "dim"), file=sys.stderr)


def ok(text: str) -> None:
    print(paint(text, "good"), file=sys.stderr)


def warn(text: str) -> None:
    print(paint(text, "warn"), file=sys.stderr)


def fail(text: str, code: int = 2) -> None:
    """Dice qué ha fallado y se va.  Sin traza: el usuario no ha roto nada."""
    print(paint(text, "bad"), file=sys.stderr)
    raise SystemExit(code)


def heading(text: str) -> str:
    return paint(text, "bold")


def width() -> int:
    """El ancho de la terminal, acotado: una ventana de 300 columnas hace tablas
    que no se leen porque el ojo pierde la fila al volver."""
    try:
        return max(64, min(120, os.get_terminal_size().columns - 2))
    except OSError:
        return 96
