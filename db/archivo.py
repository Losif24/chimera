"""
archivo.py — si un archivo es una base de datos, y de qué motor.

Se mira la cabecera, no la extensión: `.db` lo usan medio mundo de formatos y
una base SQLite puede llamarse como quiera. Sólo se leen los primeros bytes; el
archivo no se abre como base (eso no crea `-journal` ni `-wal` al lado).
"""
from __future__ import annotations

import os
from pathlib import Path

#: Las extensiones que el instalador y los diálogos ofrecen abrir con DB.
EXTENSIONES = (".db", ".sqlite", ".sqlite3", ".db3")

#: Los 16 primeros bytes de toda base SQLite 3 (sqlite.org/fileformat.html).
CABECERA_SQLITE = b"SQLite format 3\x00"


def que_es(ruta: str) -> dict:
    """{ok, ruta, nombre, carpeta, motor, tamano} o {ok: False, ruta, error}."""
    ruta = os.path.abspath(ruta)
    p = Path(ruta)
    if not p.exists():
        return {"ok": False, "ruta": ruta, "error": f"No existe: {ruta}"}
    if not p.is_file():
        return {"ok": False, "ruta": ruta, "error": f"No es un archivo: {ruta}"}
    try:
        with open(p, "rb") as f:
            cabecera = f.read(len(CABECERA_SQLITE))
        tamano = p.stat().st_size
    except OSError as e:
        return {"ok": False, "ruta": ruta, "error": f"No se puede leer {p.name}: {e.strerror or e}"}
    # Una base recién creada y vacía (0 bytes) también es SQLite válida.
    if cabecera != CABECERA_SQLITE and tamano > 0:
        return {"ok": False, "ruta": ruta, "error": f"{p.name} no es una base de datos SQLite."}
    return {"ok": True, "ruta": ruta, "nombre": p.name, "carpeta": str(p.parent), "motor": "sqlite",
            "tamano": tamano}


def tamano_legible(bytes_: int) -> str:
    """«812 B», «4,2 KB», «1,3 MB», con coma decimal."""
    valor = float(bytes_)
    for unidad in ("B", "KB", "MB", "GB"):
        if valor < 1024 or unidad == "GB":
            texto = f"{valor:.0f}" if unidad == "B" or valor >= 100 else f"{valor:.1f}"
            return f"{texto.replace('.', ',')} {unidad}"
        valor /= 1024
    return f"{bytes_} B"
