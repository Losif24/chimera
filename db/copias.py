"""
copias.py — dónde van las copias de seguridad de una base antes de cambiarla.

En las preferencias de Chimera (`HOME/copias_db/<base>/`), no junto a la base:
llenarle la carpeta del proyecto de `.bak` al usuario sería otra forma de
ensuciar. Se quedan las últimas `GUARDADAS` de cada base.
"""
from __future__ import annotations

import hashlib
import os
from datetime import datetime
from pathlib import Path

from ..core.store import registry

GUARDADAS = 5


def carpeta(base: str) -> Path:
    """Una carpeta por base: el nombre y un trozo de la ruta (dos `tienda.db` distintas no se mezclan)."""
    ruta = os.path.normcase(os.path.abspath(base))
    marca = hashlib.sha1(ruta.encode("utf-8")).hexdigest()[:8]
    return registry.HOME / "copias_db" / f"{Path(base).stem}-{marca}"


def nueva(base: str, ahora: datetime | None = None) -> Path:
    """La ruta de la copia de ahora; de paso, borra las que sobran."""
    ahora = ahora or datetime.now()
    destino = carpeta(base) / f"{Path(base).stem}-{ahora:%Y-%m-%d-%H%M%S}{Path(base).suffix or '.db'}"
    podar(base, dejar=GUARDADAS - 1)
    return destino


def listar(base: str) -> list[Path]:
    """Las copias de esa base, la más nueva primero."""
    lugar = carpeta(base)
    if not lugar.is_dir():
        return []
    return sorted((p for p in lugar.iterdir() if p.is_file()), key=lambda p: p.name, reverse=True)


def podar(base: str, dejar: int = GUARDADAS) -> None:
    for vieja in listar(base)[max(dejar, 0):]:
        try:
            vieja.unlink()
        except OSError:
            pass
