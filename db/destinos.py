"""
destinos.py — contra qué base ejecuta CODE un archivo .sql (ver `ui/sql_en_db.py`).

Las que conoce DB —sus conexiones guardadas y las bases SQLite recientes— más las
que hay junto al archivo o en la raíz de su proyecto. La elegida se recuerda POR
ARCHIVO (`HOME/sql_destinos.json`): en un mismo proyecto puede haber un .sql para
la base de pruebas y otro para la de producción. Sin Qt: lo usa CODE, que no abre
ninguna base (eso lo hace DB, en su proceso).
"""
from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path

from ..core.store import registry
from . import archivo, conexiones, recientes

#: Archivos recordados como mucho (los más viejos se olvidan).
MAXIMO = 300


def _archivo() -> Path:
    return registry.HOME / "sql_destinos.json"


def _normal(ruta: str) -> str:
    return os.path.normcase(os.path.abspath(ruta))


def clave_de(destino: dict) -> str:
    if destino.get("tipo") == "conexion":
        return "conexion:" + str(destino.get("id") or "")
    return "sqlite:" + _normal(str(destino.get("ruta") or ""))


def _sqlite(ruta: str, detalle: str) -> dict:
    p = Path(ruta)
    return {"tipo": "sqlite", "ruta": str(p), "nombre": p.name, "detalle": detalle, "motor": "sqlite",
            "produccion": False, "clave": clave_de({"tipo": "sqlite", "ruta": str(p)})}


def _bases_en(carpeta: Path) -> list[str]:
    """Las bases SQLite de una carpeta, sin entrar en subcarpetas (se mira la cabecera)."""
    try:
        candidatos = sorted(p for p in carpeta.iterdir() if p.suffix.lower() in archivo.EXTENSIONES and p.is_file())
    except OSError:
        return []
    return [str(p) for p in candidatos if archivo.que_es(str(p))["ok"]]


def listar(ruta_sql: str, raiz: str = "") -> list[dict]:
    """[{tipo, ruta | id, nombre, detalle, motor, produccion, clave}]: primero las que están junto
    al archivo o en la raíz del proyecto, luego las recientes de DB y las conexiones guardadas."""
    salida, vistas = [], set()

    def poner(destino: dict) -> None:
        if destino["clave"] not in vistas:
            vistas.add(destino["clave"])
            salida.append(destino)

    if not raiz and ruta_sql:
        # Un .sql abierto suelto (sin carpeta): la raíz de su proyecto, si está en la biblioteca.
        dentro = registry.project_for_path(Path(ruta_sql))
        raiz = str(dentro[0].root_path) if dentro is not None else ""
    carpetas = [Path(ruta_sql).parent] if ruta_sql else []
    if raiz and (not carpetas or _normal(raiz) != _normal(str(carpetas[0]))):
        carpetas.append(Path(raiz))
    for carpeta in carpetas:
        for ruta in _bases_en(carpeta):
            poner(_sqlite(ruta, "junto al archivo" if carpeta == carpetas[0] and ruta_sql else "en el proyecto"))
    for reciente in recientes.leer():
        if reciente["existe"] and reciente.get("motor", "sqlite") == "sqlite":
            poner(_sqlite(reciente["ruta"], "reciente en DB · " + reciente["carpeta"]))
    for perfil in conexiones.leer():
        motor = conexiones.nombre_motor(perfil)
        poner({"tipo": "conexion", "id": perfil["id"], "nombre": perfil["nombre"], "motor": perfil["motor"],
               "detalle": f"{motor} · {perfil['host']}:{perfil['puerto']}/{perfil.get('base') or ''}",
               "produccion": bool(perfil.get("produccion")),
               "clave": clave_de({"tipo": "conexion", "id": perfil["id"]})})
    return salida


def _todos() -> dict:
    try:
        datos = json.loads(registry._con_reintentos(lambda: _archivo().read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {}
    return datos if isinstance(datos, dict) else {}


def _vigente(destino: dict) -> dict:
    """El destino con lo de hoy (nombre, producción…), o {} si ya no existe."""
    if destino.get("tipo") == "conexion":
        perfil = conexiones.perfil(str(destino.get("id") or ""))
        if perfil is None:
            return {}
        motor = conexiones.nombre_motor(perfil)
        return {"tipo": "conexion", "id": perfil["id"], "nombre": perfil["nombre"], "motor": perfil["motor"],
                "detalle": f"{motor} · {perfil['host']}:{perfil['puerto']}/{perfil.get('base') or ''}",
                "produccion": bool(perfil.get("produccion")), "clave": clave_de(destino)}
    ruta = str(destino.get("ruta") or "")
    return _sqlite(ruta, "") if ruta and archivo.que_es(ruta)["ok"] else {}


def elegido(ruta_sql: str) -> dict:
    """El que se eligió para ese archivo, si sigue existiendo; si no, {} (hay que elegir)."""
    guardado = _todos().get(_normal(ruta_sql)) if ruta_sql else None
    return _vigente(guardado) if isinstance(guardado, dict) else {}


def recordar(ruta_sql: str, destino: dict) -> dict:
    """Lo guarda para ese archivo y devuelve lo mismo que `elegido`."""
    limpio = ({"tipo": "conexion", "id": destino.get("id")} if destino.get("tipo") == "conexion"
              else {"tipo": "sqlite", "ruta": os.path.abspath(str(destino.get("ruta") or ""))})
    datos = _todos()
    datos.pop(_normal(ruta_sql), None)
    datos[_normal(ruta_sql)] = limpio                   # al final: el más reciente
    datos = dict(list(datos.items())[-MAXIMO:])
    ruta = _archivo()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_suffix(".json.tmp")
    temporal.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    registry._con_reintentos(lambda: os.replace(temporal, ruta))
    return elegido(ruta_sql)


def mensaje(ruta_sql: str, destino: dict, texto: str, cursor: int, desde: int, hasta: int, modo: str) -> dict:
    """Lo que se manda a DB (ver `DbApp.ejecutarDesdeCode`): «actual» es la sentencia del
    cursor; «todo», lo elegido o, sin nada elegido, el archivo entero. El texto va aparte
    (`guardar_texto`): si DB no está abierto, el mensaje viaja en su línea de órdenes, y
    Windows la corta en 32.767 caracteres."""
    base = ({"tipo": "conexion", "id": destino.get("id")} if destino.get("tipo") == "conexion"
            else {"tipo": "sqlite", "ruta": destino.get("ruta")})
    return {"cmd": "ejecutarSql", "base": base, "archivo": os.path.abspath(ruta_sql), "textoEn": guardar_texto(texto),
            "cursor": int(cursor), "desde": int(desde), "hasta": int(hasta),
            "modo": "actual" if modo == "actual" else "todo"}


# ── el texto, de CODE a DB ──────────────────────────────────────────────────
def _encargos() -> Path:
    return registry.HOME / "encargos_sql"


def guardar_texto(texto: str) -> str:
    """El texto en un archivo de un solo uso (lo borra `leer_texto`); de paso se barren los que
    se quedaron de hace más de un día (un DB que no llegó a abrirse)."""
    carpeta = _encargos()
    carpeta.mkdir(parents=True, exist_ok=True)
    viejo = time.time() - 86400
    for resto in carpeta.glob("*.sql"):
        try:
            if resto.stat().st_mtime < viejo:
                resto.unlink()
        except OSError:
            pass
    ruta = carpeta / f"{uuid.uuid4().hex}.sql"
    ruta.write_text(texto, encoding="utf-8", newline="")
    return str(ruta)


def leer_texto(ruta: str) -> str | None:
    """Lo que dejó CODE, y lo borra. Sólo de su carpeta: la ruta llega por un mensaje, y
    con cualquier otra DB podría acabar leyendo (y borrando) un archivo ajeno."""
    try:
        p = Path(ruta).resolve()
        if p.parent != _encargos().resolve() or p.suffix != ".sql":
            return None
        texto = p.read_text(encoding="utf-8")
        p.unlink()
        return texto
    except (OSError, UnicodeDecodeError):
        return None
