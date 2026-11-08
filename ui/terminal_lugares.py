"""
terminal_lugares.py — lo que recuerda Chimera Terminal entre una vez y otra.

Las carpetas por las que pasó la shell (cuántas veces y cuándo), las favoritas
fijadas a mano y los últimos comandos de TODAS las carpetas. Los comandos ya los
guarda `terminal_suggest` por proyecto; aquí sólo se juntan. Las carpetas van en
`terminal_lugares.json`; la primera vez se siembran con las de `terminal_dirs.json`.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from ..core.store import registry
from . import terminal_complete, terminal_suggest

_ARCHIVO = registry.HOME / "terminal_lugares.json"
_MAX_CARPETAS = 60
_MAX_FAVORITAS = 40


def _clave(ruta: str) -> str:
    return os.path.normcase(os.path.abspath(ruta))


def _leer() -> dict:
    try:
        datos = json.loads(_ARCHIVO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        datos = None
    if not isinstance(datos, dict):
        datos = {"carpetas": _sembrar(), "favoritas": []}
    if not isinstance(datos.get("carpetas"), dict):
        datos["carpetas"] = {}
    if not isinstance(datos.get("favoritas"), list):
        datos["favoritas"] = []
    return datos


def _sembrar() -> dict:
    """Las recientes que ya apuntaba la terminal de CODE, sin fecha (van al final)."""
    try:
        viejas = json.loads(terminal_complete._DIRS_FILE.read_text(encoding="utf-8"))  # noqa: SLF001
    except (OSError, ValueError):
        return {}
    salida = {}
    for lista in (viejas.values() if isinstance(viejas, dict) else []):
        for ruta in lista if isinstance(lista, list) else []:
            if isinstance(ruta, str) and ruta:
                salida.setdefault(os.path.abspath(ruta), [1, 0.0])
    return salida


def _guardar(datos: dict) -> None:
    try:
        _ARCHIVO.parent.mkdir(parents=True, exist_ok=True)
        temporal = _ARCHIVO.with_suffix(".json.tmp")
        temporal.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
        os.replace(temporal, _ARCHIVO)
    except OSError:
        pass


def _ficha(ruta: str, veces: int, cuando: float, favoritas: set[str]) -> dict:
    camino = Path(ruta)
    return {"ruta": str(camino), "nombre": camino.name or str(camino), "padre": str(camino.parent),
            "veces": int(veces), "cuando": float(cuando),
            "hace": terminal_suggest._hace(cuando) if cuando else "",  # noqa: SLF001
            "existe": camino.is_dir(), "favorita": _clave(ruta) in favoritas}


# ── carpetas ────────────────────────────────────────────────────────────────
def apuntar(carpeta: str, ahora: float | None = None) -> None:
    """La shell entró en `carpeta`: sube a la primera de las recientes."""
    if not carpeta or not Path(carpeta).is_dir():
        return
    ahora = time.time() if ahora is None else ahora
    datos = _leer()
    carpetas = datos["carpetas"]
    normal = os.path.abspath(carpeta)
    previa = next((r for r in carpetas if _clave(r) == _clave(normal)), None)
    veces = int(carpetas.pop(previa, [0, 0])[0]) if previa else 0
    carpetas[normal] = [veces + 1, ahora]
    if len(carpetas) > _MAX_CARPETAS:
        orden = sorted(carpetas.items(), key=lambda kv: -kv[1][1])
        datos["carpetas"] = dict(orden[:_MAX_CARPETAS])
    _guardar(datos)


def carpetas(limite: int = 30) -> list[dict]:
    """Las recientes, la última primero (las favoritas también salen aquí, marcadas)."""
    datos = _leer()
    favoritas = {_clave(r) for r in datos["favoritas"]}
    orden = sorted(datos["carpetas"].items(), key=lambda kv: (-kv[1][1], -kv[1][0]))
    return [_ficha(r, v, c, favoritas) for r, (v, c) in orden[:limite]]


def favoritas() -> list[dict]:
    datos = _leer()
    claves = {_clave(r) for r in datos["favoritas"]}
    usos = {_clave(r): vc for r, vc in datos["carpetas"].items()}
    return [_ficha(r, *usos.get(_clave(r), [0, 0.0]), claves) for r in datos["favoritas"]]


def fijar(carpeta: str, fijada: bool) -> None:
    if not carpeta:
        return
    datos = _leer()
    normal = os.path.abspath(carpeta)
    resto = [r for r in datos["favoritas"] if _clave(r) != _clave(normal)]
    datos["favoritas"] = ([normal] + resto if fijada else resto)[:_MAX_FAVORITAS]
    _guardar(datos)


def olvidar(carpeta: str) -> None:
    datos = _leer()
    datos["carpetas"] = {r: vc for r, vc in datos["carpetas"].items() if _clave(r) != _clave(carpeta)}
    _guardar(datos)


def inicial() -> str:
    """Donde abre la primera pestaña: la última carpeta que aún existe, o la del usuario."""
    for ficha in carpetas(10):
        if ficha["existe"]:
            return ficha["ruta"]
    return str(Path.home())


# ── comandos ────────────────────────────────────────────────────────────────
def comandos(limite: int = 40) -> list[dict]:
    """Los últimos comandos de todas las carpetas, sin repetir: cada uno con la carpeta
    donde se escribió la última vez y cuántas veces se ha usado en total."""
    historia = terminal_suggest._load_history()  # noqa: SLF001
    ultimos: dict[str, dict] = {}
    veces: dict[str, int] = {}
    for raiz, entrada in historia.get("roots", {}).items():
        if not isinstance(entrada, dict):
            continue
        for comando, cuenta in (entrada.get("cmds") or {}).items():
            if isinstance(cuenta, list) and cuenta:
                veces[comando] = veces.get(comando, 0) + int(cuenta[0])
        for fila in entrada.get("log") or []:
            if not isinstance(fila, list) or len(fila) != 3:
                continue
            cuando, comando, carpeta = fila
            previo = ultimos.get(comando)
            if previo is None or cuando >= previo["cuando"]:
                ultimos[comando] = {"command": comando, "carpeta": carpeta or raiz, "raiz": raiz,
                                    "cuando": float(cuando)}
    orden = sorted(ultimos.values(), key=lambda c: -c["cuando"])[:limite]
    for c in orden:
        c["veces"] = max(1, veces.get(c["command"], 1))
        c["hace"] = terminal_suggest._hace(c["cuando"])  # noqa: SLF001
        c["nombreCarpeta"] = Path(c["carpeta"]).name or c["carpeta"]
    return orden
