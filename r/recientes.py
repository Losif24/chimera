"""
recientes.py — los scripts y carpetas de trabajo de Chimera R, el más reciente primero.

En `HOME/r_recientes.json`: los lee la ventana de R y el launcher («CONTINUAR EN R»).
Una ruta se compara sin mayúsculas ni barras distintas (en Windows es la misma).
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from ..core.store import registry

MAXIMO = 20
#: Lo que Chimera R abre como script (y ofrece el Explorador con «Abrir con Chimera R»).
EXTENSIONES = (".r",)


def es_script(ruta: str | Path) -> bool:
    return Path(ruta).suffix.lower() in EXTENSIONES


def _archivo() -> Path:
    return registry.HOME / "r_recientes.json"


def _clave(ruta: str) -> str:
    return os.path.normcase(os.path.abspath(ruta))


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


def leer() -> list[dict]:
    """[{ruta, nombre, carpeta, tipo («script» o «carpeta»), hora, existe}]."""
    salida = []
    for d in _todas():
        ruta = Path(d["ruta"])
        tipo = d.get("tipo") if d.get("tipo") in ("script", "carpeta") else "script"
        existe = ruta.is_file() if tipo == "script" else ruta.is_dir()
        salida.append({**d, "tipo": tipo, "nombre": ruta.name or str(ruta),
                       "carpeta": str(ruta.parent if tipo == "script" else ruta), "existe": existe})
    return salida


def anotar(ruta: str, tipo: str = "script") -> None:
    nueva = {"ruta": os.path.abspath(ruta), "tipo": tipo, "hora": int(time.time())}
    _guardar([nueva] + [d for d in _todas() if _clave(d["ruta"]) != _clave(nueva["ruta"])])


def olvidar(ruta: str) -> None:
    lista = _todas()
    quedan = [d for d in lista if _clave(d["ruta"]) != _clave(ruta)]
    if len(quedan) != len(lista):
        _guardar(quedan)
