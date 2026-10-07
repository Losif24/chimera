"""
arbol_cache.py — el árbol de CODE de la última vez, para enseñarlo al instante.

Recorrer el disco de un proyecto grande tarda, y lo normal es que no haya
cambiado desde la última vez. CODE enseña lo guardado y el recorrido de verdad
va en un hilo (`Bridge._releer_arbol`): si algo cambió, el árbol se pone al día solo.

Sin Qt: se escribe desde ese hilo.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
from pathlib import Path

from ..core.store import registry

CARPETA = registry.HOME / "arbol_cache"
#: Lo leído en esta sesión, por raíz: volver a un proyecto no toca el disco.
_memoria: dict[str, list[dict]] = {}


def _clave(raiz: str | Path) -> str:
    return os.path.normcase(os.path.normpath(str(raiz)))


def _archivo(clave: str) -> Path:
    return CARPETA / (hashlib.sha1(clave.encode("utf-8")).hexdigest()[:20] + ".json")


def leer(raiz: str | Path) -> list[dict] | None:
    """Las filas guardadas de esa raíz, o `None` si nunca se leyó."""
    clave = _clave(raiz)
    filas = _memoria.get(clave)
    if filas is not None:
        return filas
    try:
        datos = json.loads(_archivo(clave).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(datos, dict) or datos.get("raiz") != clave or not isinstance(datos.get("filas"), list):
        return None
    _memoria[clave] = datos["filas"]
    return datos["filas"]


def guardar(raiz: str | Path, filas: list[dict]) -> None:
    """En memoria ya y en disco para la próxima vez; un fallo al escribir no importa."""
    clave = _clave(raiz)
    _memoria[clave] = filas
    destino = _archivo(clave)
    try:
        destino.parent.mkdir(parents=True, exist_ok=True)
        # Uno por hilo: dos lecturas del mismo árbol pueden acabar a la vez.
        temporal = destino.with_suffix(f".{threading.get_ident()}.tmp")
        temporal.write_text(json.dumps({"raiz": clave, "filas": filas}, ensure_ascii=False), encoding="utf-8")
        os.replace(temporal, destino)
    except OSError:
        pass
