"""
conexiones.py — las conexiones guardadas a PostgreSQL y MySQL (y, sin guardarse,
las bases del servidor propio de Chimera: ver `servidor_propio.perfiles`).

En las preferencias (`HOME/db_conexiones.json`): servidor, puerto, base, usuario,
cifrado y si es de producción. La contraseña NO: va al Administrador de
credenciales de Windows (`credenciales.py`), y sólo si se pide recordarla.
`sin_clave`: el servidor no pide contraseña (un MySQL o un PostgreSQL local de
desarrollo): se conecta con ella vacía y no se pregunta.
"""
from __future__ import annotations

import json
import os
import uuid
from pathlib import Path

from ..core.store import registry
from . import credenciales, servidor_propio

MOTORES = {"postgres": {"nombre": "PostgreSQL", "puerto": 5432},
           "mysql": {"nombre": "MySQL", "puerto": 3306}}
CIFRADO = ("preferir", "exigir", "no")
_CAMPOS = ("id", "nombre", "motor", "host", "puerto", "base", "usuario", "ssl", "produccion", "sin_clave",
           "arrancar_local", "limite")
#: Segundos que puede durar una sentencia antes de que el servidor la corte (0: sin límite).
LIMITES = (0, 30, 60, 300, 900, 3600)


def _archivo() -> Path:
    return registry.HOME / "db_conexiones.json"


def _todas() -> list[dict]:
    try:
        datos = json.loads(registry._con_reintentos(lambda: _archivo().read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return []
    return [d for d in datos if isinstance(d, dict) and d.get("id")] if isinstance(datos, list) else []


def _escribir(lista: list[dict]) -> None:
    ruta = _archivo()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_suffix(".json.tmp")
    temporal.write_text(json.dumps(lista, ensure_ascii=False, indent=1), encoding="utf-8")
    registry._con_reintentos(lambda: os.replace(temporal, ruta))


def clave_de(perfil: dict) -> str:
    """Con qué se nombra la base abierta (historial, pestañas): «postgres://usuario@host:5432/base#id».
    Con el id: dos perfiles a la misma base (uno de producción, en sólo lectura) son dos conexiones."""
    return (f"{perfil.get('motor')}://{perfil.get('usuario') or ''}@{perfil.get('host') or 'localhost'}:"
            f"{perfil.get('puerto') or MOTORES.get(perfil.get('motor'), {}).get('puerto', '')}/{perfil.get('base') or ''}"
            f"#{perfil.get('id') or ''}")


def leer() -> list[dict]:
    """Los perfiles, con `ruta` (su clave) y `recordada` (hay contraseña guardada). Al
    final, las bases del servidor de Chimera (`propio`: no se guardan ni se editan aquí;
    su contraseña es la del servidor)."""
    salida = []
    for p in _todas():
        salida.append({**{c: p.get(c) for c in _CAMPOS}, "ruta": clave_de(p),
                       "recordada": credenciales.leer(p["id"]) is not None, "propio": False})
    for p in servidor_propio.perfiles():
        salida.append({**p, "ruta": clave_de(p), "recordada": True})
    return salida


def nombre_motor(perfil: dict) -> str:
    """«PostgreSQL», «MySQL» o, para una base del servidor propio, «Chimera»."""
    return "Chimera" if perfil.get("propio") else MOTORES.get(perfil.get("motor"), {}).get("nombre", perfil.get("motor"))


def perfil(id_: str) -> dict | None:
    return next((p for p in leer() if p["id"] == id_), None)


def validar(datos: dict) -> str:
    if datos.get("motor") not in MOTORES:
        return "Elige PostgreSQL o MySQL."
    if not str(datos.get("host") or "").strip():
        return "Falta el servidor (localhost, una IP o un nombre)."
    try:
        puerto = int(datos.get("puerto") or 0)
    except (TypeError, ValueError):
        puerto = 0
    if not 0 < puerto < 65536:
        return "El puerto tiene que ser un número entre 1 y 65535."
    if not str(datos.get("usuario") or "").strip():
        return "Falta el usuario."
    if datos.get("motor") == "mysql" and not str(datos.get("base") or "").strip():
        return "En MySQL hace falta el nombre de la base."
    return ""


def guardar(datos: dict, clave: str | None = None, recordar: bool = False) -> dict:
    """Crea o cambia un perfil. Con `recordar`, la contraseña va al Administrador de
    credenciales; sin él, se borra la que hubiera. Sin contraseña (`sin_clave`), tampoco
    queda ninguna guardada."""
    error = validar(datos)
    if servidor_propio.es_propio(str(datos.get("id") or "")):
        error = "Las bases del servidor de Chimera se cambian desde su panel."
    if error:
        return {"ok": False, "error": error}
    motor = datos["motor"]
    anterior = next((p for p in _todas() if p["id"] == datos.get("id")), {}) if datos.get("id") else {}
    nuevo = {
        "id": datos.get("id") or uuid.uuid4().hex[:12],
        "nombre": str(datos.get("nombre") or "").strip() or f"{MOTORES[motor]['nombre']} · {datos['host']}",
        "motor": motor,
        "host": str(datos["host"]).strip(),
        "puerto": int(datos["puerto"]),
        "base": str(datos.get("base") or "").strip(),
        "usuario": str(datos["usuario"]).strip(),
        "ssl": datos.get("ssl") if datos.get("ssl") in CIFRADO else "preferir",
        "produccion": bool(datos.get("produccion")),
        "sin_clave": bool(datos.get("sin_clave")),
        "limite": max(0, min(int(datos.get("limite") or 0), 86400)),
        # Lo decide la ventanita de «no está en marcha» (ver `servidores_locales.py`), no el formulario.
        "arrancar_local": bool(datos.get("arrancar_local", anterior.get("arrancar_local", False))),
    }
    lista = [p for p in _todas() if p["id"] != nuevo["id"]]
    lista.append(nuevo)
    _escribir(sorted(lista, key=lambda p: p["nombre"].lower()))
    if nuevo["sin_clave"] or not recordar:
        credenciales.borrar(nuevo["id"])
    elif clave:
        credenciales.guardar(nuevo["id"], nuevo["usuario"], clave)
    return {"ok": True, **nuevo, "ruta": clave_de(nuevo)}


def marcar_arranque(id_: str, arrancar: bool) -> None:
    """Si su servidor local (el MySQL de XAMPP) se arranca solo cuando está apagado."""
    lista = _todas()
    for p in lista:
        if p["id"] == id_:
            p["arrancar_local"] = bool(arrancar)
    _escribir(lista)


def marcar_sin_clave(id_: str, sin_clave: bool) -> None:
    """Al conectar: se escribió una vacía y se pidió recordarla (o una de verdad, que lo deshace)."""
    lista = _todas()
    for p in lista:
        if p["id"] == id_:
            p["sin_clave"] = bool(sin_clave)
    _escribir(lista)
    if sin_clave:
        credenciales.borrar(id_)


def borrar(id_: str) -> None:
    _escribir([p for p in _todas() if p["id"] != id_])
    credenciales.borrar(id_)
