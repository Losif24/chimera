"""
usos.py — dónde se usa una tabla en el código («dónde se usa esta tabla»).

Busca su nombre como palabra entera y sin distinguir mayúsculas (en SQL no
importan) con el recorrido del buscador de CODE (`core/analysis/recorrer.py`):
sin dependencias, compilados ni binarios, así que la propia base no sale. Cada
línea dice qué parece:

- «sql»: el nombre va detrás de FROM, JOIN, INTO, UPDATE, TABLE, REFERENCES…
- «modelo»: la tabla de un ORM (`__tablename__`, `db_table`, `@Table`, `$table`…).
- «mencion»: cualquier otra (una variable, un texto, un comentario).

Lo que parece SQL o un modelo va primero: es lo que se rompe al renombrar o borrar
la tabla. Y dónde buscar: el proyecto que contiene la base si es un archivo; si
no, el que se eligió para ella (`HOME/db_proyectos.json`).
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Callable

from ..core.analysis.recorrer import archivos, coincidencias, leer
from ..core.analysis.search import patron, tramos
from ..core.store import registry

#: Líneas como mucho: más no se leen y la búsqueda dice que se cortó.
LIMITE = 2000
CLASES = ("sql", "modelo", "mencion")


def nombre_a_buscar(tabla: str, esquema: str = "") -> str:
    """«ventas.cupones» (PostgreSQL, otro esquema) se busca como «cupones»: en el código
    casi nunca va con el esquema delante, y con él también casa como palabra."""
    if esquema and tabla.startswith(esquema + "."):
        return tabla[len(esquema) + 1:]
    return tabla


def _clasificadores(nombre: str) -> tuple[re.Pattern, re.Pattern]:
    n = re.escape(nombre)
    # Con esquema o comillas delante: «public.clientes», «"clientes"», «`clientes`», «[dbo].[clientes]».
    delante = r"(?:[\w\"`\[\]]+\.)?[\"`\[]?"
    sql = re.compile(rf"\b(?:from|join|into|update|table|references|exists|truncate)\s+{delante}{n}(?!\w)", re.I)
    comilla = r"[\"'`]"
    modelo = re.compile(
        rf"(?:__tablename__|db_table|table_name|tableName|\$table)\s*[:=]\s*{comilla}{n}{comilla}"
        rf"|@Table\s*\(\s*(?:name\s*=\s*)?{comilla}{n}{comilla}"
        rf"|(?:\bTable|\.table)\s*\(\s*{comilla}{n}{comilla}", re.I)
    return sql, modelo


def buscar(raiz: str | Path, nombre: str, limite: int = LIMITE,
           cancelado: Callable[[], bool] | None = None) -> dict:
    """{archivos: [{rel, ruta, lineas: [{linea, texto, spans, clase}], cuentas}], total,
    resumen {sql, modelo, mencion}, truncado, ms}. Los archivos con SQL o modelos, primero."""
    inicio = time.perf_counter()
    salida = {"buscado": nombre, "carpeta": str(raiz), "archivos": [], "total": 0,
              "resumen": {c: 0 for c in CLASES}, "truncado": False, "ms": 0}
    if not nombre or not raiz or not Path(raiz).is_dir():
        return salida
    expresion = patron(nombre, mayusculas=False, palabra=True)
    sql, modelo = _clasificadores(nombre)
    for ruta in archivos(raiz):
        if cancelado is not None and cancelado():
            break
        leido = leer(ruta)
        if leido is None:
            continue
        lineas, vistas = [], set()
        for numero, _columna, _m, contenido in coincidencias(leido[0], expresion):
            if numero in vistas:
                continue                    # una fila por línea, con todas sus coincidencias
            vistas.add(numero)
            if salida["total"] >= limite:
                salida["truncado"] = True
                break
            texto = contenido.strip()
            clase = "sql" if sql.search(texto) else "modelo" if modelo.search(texto) else "mencion"
            lineas.append({"linea": numero, "texto": texto[:400], "clase": clase,
                           "spans": [list(t) for t in tramos(expresion, texto[:400])]})
            salida["total"] += 1
            salida["resumen"][clase] += 1
        if lineas:
            cuentas = {c: sum(1 for x in lineas if x["clase"] == c) for c in CLASES}
            salida["archivos"].append({"rel": ruta.relative_to(raiz).as_posix(), "ruta": str(ruta),
                                       "lineas": lineas, "cuentas": cuentas})
        if salida["truncado"]:
            break
    salida["archivos"].sort(key=lambda a: (-(a["cuentas"]["sql"] + a["cuentas"]["modelo"]), a["rel"].lower()))
    salida["ms"] = int((time.perf_counter() - inicio) * 1000)
    return salida


# ── dónde buscar ────────────────────────────────────────────────────────────
def _archivo() -> Path:
    return registry.HOME / "db_proyectos.json"


def _clave(base: str) -> str:
    """Una base de archivo, por su ruta normalizada; una conexión («postgres://…#id»), tal cual."""
    return base if "://" in base else os.path.normcase(os.path.abspath(base))


def _elegidos() -> dict:
    try:
        datos = json.loads(registry._con_reintentos(lambda: _archivo().read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {}
    return datos if isinstance(datos, dict) else {}


def _proyecto(nombre: str) -> dict:
    p = registry.find(nombre)
    return {"proyecto": p.name, "carpeta": str(p.root_path)} if p is not None else {}


def donde_buscar(base: str) -> dict:
    """{proyecto, carpeta, automatico} o {} si no se sabe todavía (hay que preguntar).
    Una base que vive dentro de un proyecto de la biblioteca busca en él sin preguntar."""
    elegido = _elegidos().get(_clave(base))
    if isinstance(elegido, dict):
        if elegido.get("proyecto"):
            hallado = _proyecto(elegido["proyecto"])
            if hallado and Path(hallado["carpeta"]).is_dir():
                return {**hallado, "automatico": False}
        elif elegido.get("carpeta") and Path(elegido["carpeta"]).is_dir():
            return {"proyecto": "", "carpeta": elegido["carpeta"], "automatico": False}
    if "://" not in base:
        dentro = registry.project_for_path(Path(base))
        if dentro is not None and dentro[0].root_path.is_dir():
            return {"proyecto": dentro[0].name, "carpeta": str(dentro[0].root_path), "automatico": True}
    return {}


def elegir(base: str, proyecto: str = "", carpeta: str = "") -> dict:
    """Lo recuerda para esa base y devuelve lo mismo que `donde_buscar`."""
    datos = _elegidos()
    datos[_clave(base)] = {"proyecto": proyecto} if proyecto else {"carpeta": os.path.abspath(carpeta)}
    ruta = _archivo()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_suffix(".json.tmp")
    temporal.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    registry._con_reintentos(lambda: os.replace(temporal, ruta))
    return donde_buscar(base)


def opciones(base: str) -> list[dict]:
    """Dónde se puede buscar: los proyectos de la biblioteca y, si la base es un archivo,
    su carpeta (una base junto a un código que no está en la biblioteca)."""
    salida = [{"proyecto": p.name, "carpeta": str(p.root_path), "nombre": p.name}
              for p in sorted(registry.all_projects(), key=lambda p: p.name.lower()) if p.root_path.is_dir()]
    if "://" not in base:
        carpeta = str(Path(base).resolve().parent)
        if not any(os.path.normcase(o["carpeta"]) == os.path.normcase(carpeta) for o in salida):
            salida.append({"proyecto": "", "carpeta": carpeta, "nombre": "La carpeta de la base"})
    return salida
