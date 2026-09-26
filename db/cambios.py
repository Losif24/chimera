"""
cambios.py — lo editado en la rejilla, convertido en el SQL que lo guarda.

Editar una celda no escribe nada: la rejilla apunta el cambio y aquí se
convierte en sentencias CON PARÁMETROS (lo que se ejecuta) y en el mismo SQL
con los valores escritos (lo que se enseña antes de guardar), en el dialecto
de cada motor (`dialectos.py`). Se ejecutan en este orden: borrar, cambiar y
añadir; borrar primero libera los valores únicos que una fila nueva quiera usar.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .dialectos import SQLITE, Dialecto


@dataclass(frozen=True)
class Sentencia:
    sql: str            # con marcadores: lo que se ejecuta
    params: list
    legible: str        # con los valores escritos: lo que se enseña


def _donde(d: Dialecto, clave: list[str], valores: list) -> tuple[str, list, str]:
    partes, legibles, params = [], [], []
    for columna, valor in zip(clave, valores):
        if valor is None:
            partes.append(f"{d.comillas_param(columna)} IS NULL")
            legibles.append(f"{d.comillas(columna)} IS NULL")
        else:
            partes.append(f"{d.comillas_param(columna)} = {d.marcador}")
            legibles.append(f"{d.comillas(columna)} = {d.literal(valor)}")
            params.append(valor)
    return " AND ".join(partes), params, " AND ".join(legibles)


def sentencias(tabla: str, clave: list[str], ediciones: list[tuple[list, dict]],
               borradas: list[list], nuevas: list[dict], dialecto: Dialecto = SQLITE,
               tabla_sql: str = "") -> list[Sentencia]:
    """`ediciones`: [(valores de la clave, {columna: nuevo})]; `borradas`: [valores de la clave];
    `nuevas`: [{columna: valor}] (las que no se dan toman su valor por defecto).
    `tabla_sql`: el nombre ya entre comillas y con su esquema (si no, se pone `tabla`)."""
    d = dialecto
    t = tabla_sql or d.comillas(tabla)
    tp = t.replace("%", "%%") if d.marcador == "%s" else t
    salida: list[Sentencia] = []
    quitadas = {repr(v) for v in borradas}
    for valores in borradas:
        donde, params, legible = _donde(d, clave, valores)
        salida.append(Sentencia(f"DELETE FROM {tp} WHERE {donde}", params, f"DELETE FROM {t} WHERE {legible};"))
    for valores, cambios_fila in ediciones:
        if repr(valores) in quitadas or not cambios_fila:
            continue
        sets = ", ".join(f"{d.comillas_param(c)} = {d.marcador}" for c in cambios_fila)
        sets_legible = ", ".join(f"{d.comillas(c)} = {d.literal(v)}" for c, v in cambios_fila.items())
        donde, params, legible = _donde(d, clave, valores)
        salida.append(Sentencia(f"UPDATE {tp} SET {sets} WHERE {donde}", list(cambios_fila.values()) + params,
                                f"UPDATE {t} SET {sets_legible} WHERE {legible};"))
    for fila in nuevas:
        if not fila:
            # MySQL no entiende DEFAULT VALUES: «() VALUES ()» es lo suyo.
            vacia = "() VALUES ()" if d.nombre == "mysql" else "DEFAULT VALUES"
            salida.append(Sentencia(f"INSERT INTO {tp} {vacia}", [], f"INSERT INTO {t} {vacia};"))
            continue
        columnas_p = ", ".join(d.comillas_param(c) for c in fila)
        columnas = ", ".join(d.comillas(c) for c in fila)
        salida.append(Sentencia(f"INSERT INTO {tp} ({columnas_p}) VALUES ({', '.join([d.marcador] * len(fila))})",
                                list(fila.values()),
                                f"INSERT INTO {t} ({columnas}) VALUES ({', '.join(d.literal(v) for v in fila.values())});"))
    return salida


# ── del texto escrito al valor que se guarda ────────────────────────────────
def afinidad(tipo: str) -> str:
    """La afinidad de SQLite de un tipo declarado (sqlite.org/datatype3.html, 3.1)."""
    t = tipo.upper()
    if "INT" in t:
        return "integer"
    if any(p in t for p in ("CHAR", "CLOB", "TEXT")):
        return "text"
    if "BLOB" in t or not t.strip():
        return "blob"
    if any(p in t for p in ("REAL", "FLOA", "DOUB")):
        return "real"
    return "numeric"


_ENTERO = re.compile(r"^[+-]?\d+$")
_DECIMAL = re.compile(r"^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$")


def convertir(texto: str, tipo: str, motor: str = "sqlite"):
    """Lo escrito en una celda, con el tipo que pide su columna.

    En SQLite, «12» en una columna INTEGER es 12, no el texto «12» (SQLite
    guarda lo que le den). PostgreSQL y MySQL saben el tipo de cada columna y
    convierten ellos el texto, con sus reglas (fechas, booleanos, decimales
    exactos): allí se manda tal cual."""
    if motor != "sqlite":
        return texto
    af = afinidad(tipo)
    limpio = texto.strip()
    if af in ("integer", "numeric", "real"):
        if _ENTERO.match(limpio):
            return float(limpio) if af == "real" else int(limpio)
        if _DECIMAL.match(limpio):
            numero = float(limpio)
            return int(numero) if af == "integer" and numero.is_integer() else numero
    return texto
