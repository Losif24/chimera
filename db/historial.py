"""
historial.py — lo que se ha ejecutado en cada base, lo último primero.

En las preferencias (`HOME/db_historial.json`), no junto a la base. Una misma
sentencia repetida seguida no se apunta dos veces: se le actualiza la hora.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from ..core.store import registry
from .sql import ocultar_claves

POR_BASE = 200
BASES = 40


def _archivo() -> Path:
    return registry.HOME / "db_historial.json"


def _clave(base: str) -> str:
    """Un archivo, por su ruta normalizada; una conexión a un servidor («motor://…»), tal cual."""
    return base if "://" in base else os.path.normcase(os.path.abspath(base))


def _todo() -> dict:
    try:
        datos = json.loads(registry._con_reintentos(lambda: _archivo().read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {}
    return datos if isinstance(datos, dict) else {}


def leer(base: str) -> list[dict]:
    """[{sql, hora, ms, filas, error}], la más reciente primero."""
    lista = _todo().get(_clave(base))
    return [d for d in lista if isinstance(d, dict) and isinstance(d.get("sql"), str)] if isinstance(lista, list) else []


def anotar(base: str, sql: str, ms: int, filas: int | None = None, error: str = "") -> None:
    sql = ocultar_claves(sql.strip())      # una contraseña escrita en el SQL no se guarda
    if not sql:
        return
    todo = _todo()
    clave = _clave(base)
    lista = [d for d in todo.get(clave, []) if isinstance(d, dict)]
    entrada = {"sql": sql, "hora": int(time.time()), "ms": int(ms), "filas": filas, "error": error}
    if lista and lista[0].get("sql") == sql:
        lista[0] = entrada
    else:
        lista.insert(0, entrada)
    todo[clave] = lista[:POR_BASE]
    if len(todo) > BASES:
        por_hora = sorted(todo, key=lambda k: (todo[k][0].get("hora", 0) if todo[k] else 0))
        for vieja in por_hora[:len(todo) - BASES]:
            del todo[vieja]
    ruta = _archivo()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_suffix(".json.tmp")
    temporal.write_text(json.dumps(todo, ensure_ascii=False), encoding="utf-8")
    registry._con_reintentos(lambda: os.replace(temporal, ruta))
