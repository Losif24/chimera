"""
auditoria.py — la bitácora de auditoría: qué se cambió, en qué base, quién y cuándo.

A diferencia del historial (lo último que se escribió, para repetirlo), aquí sólo
entra lo que cambia algo —escrituras, estructura, permisos, transacciones y cortes
del monitor—, con el usuario del servidor y el de Windows, y no se poda por base:
`HOME/db_auditoria/AAAA-MM.jsonl`, un archivo por mes, una línea por hecho.

Cada línea lleva la huella (sha256) de la anterior: si alguien borra o cambia una
línea a mano, `verificar()` dice dónde se rompió la cadena.
"""
from __future__ import annotations

import csv
import getpass
import hashlib
import json
import os
import threading
import time
from pathlib import Path

from ..core.store import registry
from . import sql as dbsql

MESES = 24
_cerrojo = threading.Lock()
#: Ruta de la base → {nombre, usuario, motor}: lo pone la ventana al conectar.
_conocidas: dict[str, dict] = {}


def carpeta() -> Path:
    return registry.HOME / "db_auditoria"


def conocer(ruta: str, nombre: str, usuario: str = "", motor: str = "") -> None:
    _conocidas[ruta] = {"nombre": nombre, "usuario": usuario, "motor": motor}


def _equipo() -> str:
    try:
        return getpass.getuser()
    except Exception:
        return os.environ.get("USERNAME", "")


def _ultima_huella(archivo: Path) -> str:
    """La huella de la última línea del archivo del mes (o la del mes anterior si está vacío)."""
    candidatos = [archivo] + sorted((p for p in carpeta().glob("*.jsonl") if p.name < archivo.name), reverse=True)[:1]
    for p in candidatos:
        try:
            with open(p, "rb") as f:
                f.seek(0, os.SEEK_END)
                tam = f.tell()
                f.seek(max(0, tam - 65536))
                lineas = f.read().splitlines()
        except OSError:
            continue
        for linea in reversed(lineas):
            try:
                return json.loads(linea).get("huella", "")
            except ValueError:
                continue
    return ""


def _huella(anterior: str, entrada: dict) -> str:
    cuerpo = json.dumps({k: v for k, v in entrada.items() if k != "huella"}, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256((anterior + cuerpo).encode("utf-8")).hexdigest()


def anotar(ruta: str, texto: str, filas: int | None = None, ms: int = 0, error: str = "",
           origen: str = "consulta", clase: str = "", ahora: float | None = None) -> bool:
    """Apunta una sentencia si cambia algo (las lecturas no entran). Cierto si se apuntó."""
    texto = texto.strip()
    if not texto:
        return False
    clase = clase or dbsql.clasificar(texto)
    if clase == dbsql.LECTURA:
        return False
    peligro = dbsql.riesgo(texto)
    quien = _conocidas.get(ruta, {})
    ahora = time.time() if ahora is None else ahora
    entrada = {"hora": round(ahora, 3), "base": quien.get("nombre") or Path(ruta).name or ruta, "ruta": ruta,
               "motor": quien.get("motor", ""), "usuario": quien.get("usuario", ""), "equipo": _equipo(),
               "origen": origen, "clase": clase, "sql": dbsql.ocultar_claves(texto),
               "filas": filas, "ms": int(ms), "error": error,
               "riesgo": peligro["motivo"] if peligro else ""}
    archivo = carpeta() / f"{time.strftime('%Y-%m', time.localtime(ahora))}.jsonl"
    with _cerrojo:
        archivo.parent.mkdir(parents=True, exist_ok=True)
        entrada["previa"] = _ultima_huella(archivo)
        entrada["huella"] = _huella(entrada["previa"], entrada)
        with open(archivo, "a", encoding="utf-8") as f:
            f.write(json.dumps(entrada, ensure_ascii=False) + "\n")
        _podar()
    return True


def _podar() -> None:
    meses = sorted(carpeta().glob("*.jsonl"))
    for viejo in meses[:max(0, len(meses) - MESES)]:
        try:
            viejo.unlink()
        except OSError:
            pass


def _todas():
    """Todas las entradas, de la más vieja a la más nueva, con su número de línea."""
    for archivo in sorted(carpeta().glob("*.jsonl")):
        try:
            with open(archivo, encoding="utf-8") as f:
                for n, linea in enumerate(f, 1):
                    try:
                        entrada = json.loads(linea)
                    except ValueError:
                        yield archivo, n, None
                        continue
                    yield archivo, n, entrada if isinstance(entrada, dict) else None
        except OSError:
            continue


def buscar(texto: str = "", base: str = "", clase: str = "", desde: float = 0, hasta: float = 0,
           solo_errores: bool = False, limite: int = 1000) -> list[dict]:
    """Lo apuntado, lo más nuevo primero. `texto` busca en el SQL, el usuario y la base."""
    texto = texto.lower().strip()
    salida = []
    for _archivo, _n, e in _todas():
        if e is None:
            continue
        if base and e.get("ruta") != base:
            continue
        if clase and e.get("clase") != clase:
            continue
        hora = e.get("hora", 0)
        if (desde and hora < desde) or (hasta and hora > hasta):
            continue
        if solo_errores and not e.get("error"):
            continue
        if texto and texto not in " ".join(str(e.get(k, "")) for k in ("sql", "usuario", "base", "equipo",
                                                                        "riesgo", "error")).lower():
            continue
        salida.append(e)
    salida.reverse()
    return salida[:limite] if limite else salida


def bases() -> list[dict]:
    """Las bases que salen en la bitácora: [{ruta, base}], para el filtro."""
    vistas: dict[str, str] = {}
    for _archivo, _n, e in _todas():
        if e and e.get("ruta"):
            vistas[e["ruta"]] = e.get("base", e["ruta"])
    return [{"ruta": r, "base": b} for r, b in sorted(vistas.items(), key=lambda x: x[1].lower())]


def verificar() -> dict:
    """Recorre la cadena de huellas: {ok, lineas, archivo, linea} (dónde se rompió, si se rompió).
    La primera línea guardada arranca de su `previa`: los meses podados ya no están."""
    anterior, total = None, 0
    for archivo, n, e in _todas():
        total += 1
        if anterior is None and e is not None:
            anterior = e.get("previa", "")
        if e is None or e.get("huella") != _huella(anterior, e):
            return {"ok": False, "lineas": total, "archivo": archivo.name, "linea": n}
        anterior = e["huella"]
    return {"ok": True, "lineas": total, "archivo": "", "linea": 0}


_COLUMNAS = ("hora", "base", "motor", "usuario", "equipo", "origen", "clase", "sql", "filas", "ms", "error", "riesgo")


def exportar(destino: str, entradas: list[dict]) -> int:
    """A CSV (para Excel: UTF-8 con BOM y `;`) o a JSON según la extensión. Devuelve cuántas."""
    ruta = Path(destino)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    if ruta.suffix.lower() == ".json":
        ruta.write_text(json.dumps(entradas, ensure_ascii=False, indent=1), encoding="utf-8")
        return len(entradas)
    with open(ruta, "w", encoding="utf-8-sig", newline="") as f:
        escritor = csv.writer(f, delimiter=";")
        escritor.writerow(_COLUMNAS)
        for e in entradas:
            fila = [e.get(c, "") for c in _COLUMNAS]
            fila[0] = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(e.get("hora", 0)))
            escritor.writerow(["" if v is None else v for v in fila])
    return len(entradas)
