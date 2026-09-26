"""
recientes.py — las bases abiertas hace poco, la más reciente primero: archivos
SQLite y conexiones a servidores (las guardadas y las del servidor de Chimera).

Viven en las preferencias de Chimera (`HOME/db_recientes.json`), no junto a la
base: las lee la ventana de DB y el launcher («BASES RECIENTES»). Un archivo se
guarda con la ruta tal cual se abrió y se compara sin mayúsculas ni barras
distintas (en Windows son el mismo archivo); una conexión, por su id: si luego se
le cambia el servidor o el puerto, sigue siendo la misma.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Callable

from ..core.store import registry

MAXIMO = 20


def _archivo() -> Path:
    return registry.HOME / "db_recientes.json"


def _clave(d: dict) -> str:
    if d.get("id"):
        return "#" + d["id"]
    return os.path.normcase(os.path.abspath(d["ruta"]))


def _todas() -> list[dict]:
    try:
        datos = json.loads(registry._con_reintentos(lambda: _archivo().read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return []
    if not isinstance(datos, list):
        return []
    return [d for d in datos if isinstance(d, dict) and isinstance(d.get("ruta"), str) and d["ruta"]]


def _guardar(lista: list[dict]) -> None:
    ruta = _archivo()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_suffix(".json.tmp")
    temporal.write_text(json.dumps(lista[:MAXIMO], ensure_ascii=False), encoding="utf-8")
    registry._con_reintentos(lambda: os.replace(temporal, ruta))


def _detalle(perfil: dict) -> str:
    return f"{perfil['host']}:{perfil['puerto']}/{perfil.get('base') or ''}"


def _de_conexion(d: dict, perfiles: dict) -> dict:
    """Una conexión con lo de hoy (su nombre y su servidor pueden haber cambiado); si ya
    no existe, con lo que se apuntó y `existe` en falso."""
    from .conexiones import nombre_motor
    p = perfiles.get(d["id"])
    if p is None:
        return {**d, "nombre": d.get("nombre") or d["ruta"], "carpeta": "", "detalle": d.get("detalle", ""),
                "motor": d.get("motor") or "mysql", "motorNombre": d.get("motorNombre") or "", "conexion": True,
                "existe": False}
    return {**d, "ruta": p["ruta"], "nombre": p["nombre"], "carpeta": "", "motor": p["motor"],
            "detalle": _detalle(p), "motorNombre": nombre_motor(p), "conexion": True, "existe": True}


def leer(existe: Callable[[str], bool] = os.path.isfile) -> list[dict]:
    """[{ruta, nombre, carpeta, detalle, motor, motorNombre, conexion, id, hora, existe}]:
    las que ya no están se enseñan igual (una unidad desconectada vuelve), marcadas."""
    lista = _todas()
    perfiles = {}
    if any(d.get("id") for d in lista):
        from .conexiones import leer as conexiones
        perfiles = {p["id"]: p for p in conexiones()}
    salida = []
    for d in lista:
        if d.get("id"):
            salida.append(_de_conexion(d, perfiles))
            continue
        ruta = Path(d["ruta"])
        salida.append({**d, "nombre": ruta.name, "carpeta": str(ruta.parent), "detalle": str(ruta.parent),
                       "motor": d.get("motor") or "sqlite", "motorNombre": "SQLite", "conexion": False,
                       "existe": bool(existe(d["ruta"]))})
    return salida


def _poner(nueva: dict) -> None:
    """La pone la primera (sin repetirla) y olvida las que pasan de `MAXIMO`."""
    _guardar([nueva] + [d for d in _todas() if _clave(d) != _clave(nueva)])


def anotar(ruta: str, motor: str = "sqlite") -> None:
    _poner({"ruta": os.path.abspath(ruta), "motor": motor, "hora": int(time.time())})


def anotar_conexion(perfil: dict) -> None:
    """Una conexión que se abrió: su id y, por si luego se borra, cómo se llamaba."""
    from .conexiones import nombre_motor
    _poner({"ruta": perfil["ruta"], "id": perfil["id"], "motor": perfil["motor"], "nombre": perfil["nombre"],
            "detalle": _detalle(perfil), "motorNombre": nombre_motor(perfil), "hora": int(time.time())})


def olvidar(ruta: str) -> None:
    """Un archivo por su ruta; una conexión por su clave («mysql://…#id»: vale su id)."""
    if "://" in ruta:
        ident = ruta.rsplit("#", 1)[-1]
        fuera = lambda d: d["ruta"] == ruta or (bool(ident) and d.get("id") == ident)     # noqa: E731
    else:
        fuera = lambda d: not d.get("id") and _clave(d) == _clave({"ruta": ruta})        # noqa: E731
    lista = _todas()
    quedan = [d for d in lista if not fuera(d)]
    if len(quedan) != len(lista):
        _guardar(quedan)
