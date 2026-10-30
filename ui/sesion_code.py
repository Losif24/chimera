"""
sesion_code.py — las pestañas que CODE tenía abiertas en cada proyecto o carpeta.

Al volver a un proyecto (al arrancar o al cambiar a él) se reabren sus archivos donde se
dejaron: cursor, primera línea a la vista, mitad del editor dividido y pestaña activa. Se
guarda en las preferencias de Chimera (`HOME/sesion_code.json`), no en el repositorio, con la
ruta entera de cada archivo; lo que ya no existe se descarta en silencio al leer.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QUrl

from ..core.store import registry

#: Sesiones recordadas (se olvidan las más viejas) y pestañas por sesión.
MAX_SESIONES = 60
MAX_PESTANAS = 80


def _archivo() -> Path:
    return registry.HOME / "sesion_code.json"


def _normalizar(clave: str) -> str:
    """«folder:C:\\X» y «folder:c:/x» son la misma carpeta en Windows."""
    if clave.startswith("folder:"):
        return "folder:" + os.path.normcase(os.path.abspath(clave[7:])).replace("\\", "/")
    return clave


def misma(a: str, b: str) -> bool:
    """Dos claves que son la misma sesión (una carpeta, escrita de cualquier forma)."""
    return bool(a) and bool(b) and _normalizar(a) == _normalizar(b)


def clave_de_encargo(mensaje: dict) -> str:
    """La sesión que pide un encargo de otra app; "" si no pide ninguna (`focus`, un archivo
    sin proyecto). La raíz de un proyecto es ESE proyecto, como en `CodeEditor.openStandalone`."""
    cmd = mensaje.get("cmd")
    if cmd == "openProject":
        nombre = str(mensaje.get("name") or "")
    elif cmd == "openFile":
        nombre = str(mensaje.get("project") or "")
    elif cmd == "openFolder":
        carpeta = str(mensaje.get("folder") or "")
        if carpeta.startswith("file:"):
            carpeta = QUrl(carpeta).toLocalFile()
        if not carpeta:
            return ""
        hallado = registry.project_for_path(Path(carpeta))
        if hallado is None or hallado[1]:
            return _normalizar("folder:" + carpeta)
        nombre = hallado[0].name
    else:
        return ""
    return "project:" + nombre if nombre else ""


def _todas() -> dict:
    try:
        datos = json.loads(registry._con_reintentos(lambda: _archivo().read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {}
    return datos if isinstance(datos, dict) else {}


def recientes(maximo: int = 10) -> list[dict]:
    """Lo último abierto en CODE según sus sesiones, lo más nuevo primero, como `recentCode`
    (`{kind, value}`). Si esa lista se pierde, «Continuar en CODE» sale de aquí."""
    todas = {k: v for k, v in _todas().items() if isinstance(v, dict)}
    hora = lambda k: todas[k]["hora"] if isinstance(todas[k].get("hora"), (int, float)) else 0
    out = []
    for clave in sorted(todas, key=hora, reverse=True)[:maximo]:
        tipo, _, valor = clave.partition(":")
        if tipo == "folder" and valor:
            # La clave va en minúsculas (`_normalizar`); la ruta real recupera las mayúsculas.
            out.append({"kind": "folder", "value": os.path.realpath(valor).replace("\\", "/")})
        elif tipo == "project" and valor:
            out.append({"kind": "project", "value": valor})
    return out


def _entero(valor, defecto: int = 1) -> int:
    try:
        return max(1, int(valor))
    except (TypeError, ValueError):
        return defecto


def limpiar(datos: dict, existe: Callable[[str], bool] = os.path.isfile) -> dict:
    """Sólo los archivos que siguen en disco; la activa y la de cada mitad apuntan a las que
    quedan (−1 si la suya ya no está)."""
    pestanas, nuevo = [], {}
    for i, p in enumerate(datos.get("pestanas") or []):
        if len(pestanas) >= MAX_PESTANAS:
            break
        ruta = p.get("ruta") if isinstance(p, dict) else None
        if not isinstance(ruta, str) or not ruta or not existe(ruta):
            continue
        nuevo[i] = len(pestanas)
        pestanas.append({"ruta": ruta.replace("\\", "/"), "grupo": 1 if p.get("grupo") == 1 else 0,
                         "linea": _entero(p.get("linea")), "col": _entero(p.get("col")),
                         "arriba": _entero(p.get("arriba"))})

    def indice(valor) -> int:
        try:
            return nuevo.get(int(valor), -1)
        except (TypeError, ValueError):
            return -1

    visibles = list(datos.get("visibles") or [])[:2] + [-1, -1]
    try:
        division = float(datos.get("division", 0.5))
    except (TypeError, ValueError):
        division = 0.5
    return {"pestanas": pestanas, "activa": indice(datos.get("activa")),
            "visibles": [indice(visibles[0]), indice(visibles[1])],
            "division": min(0.85, max(0.15, division))}


def leer(clave: str, existe: Callable[[str], bool] = os.path.isfile) -> dict:
    """La sesión de `clave` («project:nombre» o «folder:ruta»), ya limpia; vacía si no hay."""
    guardada = _todas().get(_normalizar(clave)) if clave else None
    return limpiar(guardada if isinstance(guardada, dict) else {}, existe)


def guardar(clave: str, datos: dict) -> None:
    """Sustituye la sesión de `clave`. Sin pestañas también se guarda: cerrarlas todas es una
    decisión y no deben reaparecer al volver. Si no cambió nada, no se escribe."""
    if not clave:
        return
    clave = _normalizar(clave)
    todas = _todas()
    sesion = limpiar(datos, existe=lambda _ruta: True)
    anterior = todas.get(clave)
    if isinstance(anterior, dict) and {k: v for k, v in anterior.items() if k != "hora"} == sesion:
        return
    sesion["hora"] = time.time()
    todas[clave] = sesion
    if len(todas) > MAX_SESIONES:
        por_hora = sorted(todas, key=lambda k: todas[k].get("hora", 0) if isinstance(todas[k], dict) else 0)
        for vieja in por_hora[:len(todas) - MAX_SESIONES]:
            del todas[vieja]
    ruta = _archivo()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_suffix(".json.tmp")
    temporal.write_text(json.dumps(todas, ensure_ascii=False), encoding="utf-8")
    registry._con_reintentos(lambda: os.replace(temporal, ruta))
