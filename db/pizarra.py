"""
pizarra.py — una base SQLite que ya existe, para escribir SQL sin crear nada antes.

Vive en las preferencias (`HOME/pizarra.sqlite`) y se crea la primera vez que se
pide; lo que se haga en ella se conserva entre sesiones hasta que se vacíe.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from ..core.store import registry
from .sql import comillas

NOMBRE = "Pizarra"


def ruta() -> Path:
    return registry.HOME / "pizarra.sqlite"


def es_pizarra(r: str) -> bool:
    try:
        return Path(r).resolve() == ruta().resolve()
    except OSError:
        return False


def asegurar() -> str:
    """La ruta de la pizarra, creándola (vacía) si todavía no existe."""
    p = ruta()
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        crear(str(p))
    return str(p)


def crear(destino: str) -> None:
    """Un archivo SQLite nuevo y válido (con cabecera, no un archivo de 0 bytes)."""
    con = sqlite3.connect(destino)
    try:
        # Crear y quitar una tabla obliga a escribir la cabecera del archivo.
        con.execute("CREATE TABLE _chimera_nueva (x)")
        con.execute("DROP TABLE _chimera_nueva")
        con.commit()
    finally:
        con.close()


def vaciar(motor) -> None:
    """Quita todas las tablas, vistas, índices y disparadores (en el hilo del motor).
    No se borra el archivo: la conexión lo tiene abierto."""
    if motor.en_transaccion:
        motor.ejecutar("ROLLBACK", 1)
    _, filas = motor.recorrer_consulta(
        "SELECT type, name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' "
        "AND type IN ('table', 'view') ORDER BY type = 'view' DESC")
    objetos = list(filas)
    motor.ejecutar("PRAGMA foreign_keys = OFF", 1)
    try:
        for tipo, nombre in objetos:
            motor.ejecutar(f"DROP {'VIEW' if tipo == 'view' else 'TABLE'} IF EXISTS {comillas(nombre)}", 1)
    finally:
        motor.ejecutar("PRAGMA foreign_keys = ON", 1)
    motor.ejecutar("VACUUM", 1)
