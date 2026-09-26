"""
recorrer.py — los archivos de texto de una carpeta, como los ve el buscador de CODE.

Sin índice (vale igual para una carpeta suelta) y sin lo que no es código: se
salta binarios, archivos de más de 2 MB y carpetas de dependencias o de
compilación. Lo usan buscar y reemplazar en CODE (`ui/reemplazar.py`) y «dónde
se usa esta tabla» en DB (`db/usos.py`), que no puede depender de la ventana.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

#: Carpetas que no se recorren: dependencias, compilados y herramientas.
IGNORADAS = frozenset({".git", "node_modules", "__pycache__", ".venv", "venv", ".idea", ".vs", ".mypy_cache",
                       ".pytest_cache", ".gradle", ".next", ".dart_tool", "dist", "build", "out", "bin", "obj",
                       "target", "coverage"})
MAX_BYTES = 2 * 1024 * 1024
_CODIFICACIONES = ("utf-8-sig", "utf-8", "cp1252")


def leer(ruta: Path) -> tuple[str, str, bytes] | None:
    """(texto, codificación, bytes) o None si no es texto (binario, muy grande, ilegible)."""
    try:
        if ruta.stat().st_size > MAX_BYTES:
            return None
        crudo = ruta.read_bytes()
    except OSError:
        return None
    if b"\0" in crudo[:8000]:
        return None
    # utf-8-sig también lee sin BOM, pero al escribir lo añadiría.
    for codificacion in _CODIFICACIONES if crudo.startswith(b"\xef\xbb\xbf") else _CODIFICACIONES[1:]:
        try:
            return crudo.decode(codificacion), codificacion, crudo
        except UnicodeDecodeError:
            continue
    return None


def archivos(raiz: str | Path):
    for carpeta, subcarpetas, nombres in os.walk(raiz):
        subcarpetas[:] = sorted(s for s in subcarpetas if s not in IGNORADAS and not s.startswith("."))
        for nombre in sorted(nombres):
            yield Path(carpeta) / nombre


def coincidencias(texto: str, expresion: re.Pattern):
    """(línea desde 1, columna, coincidencia, texto de la línea) de cada coincidencia no vacía."""
    linea, inicio_linea = 1, 0
    for m in expresion.finditer(texto):
        if m.start() == m.end():
            continue
        linea += texto.count("\n", inicio_linea, m.start())
        inicio_linea = texto.rfind("\n", 0, m.start()) + 1
        fin_linea = texto.find("\n", m.start())
        contenido = texto[inicio_linea:fin_linea if fin_linea >= 0 else len(texto)].rstrip("\r")
        yield linea, m.start() - inicio_linea, m, contenido
