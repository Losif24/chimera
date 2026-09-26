"""
sql.py — lo que se sabe de un texto SQL sin preguntarle a la base.

Partir un script en sentencias (con su posición, para «ejecutar la que está
bajo el cursor»), decir si una sentencia lee, escribe o cambia la estructura,
y avisar de las que hacen daño sin pedirlo (un DELETE sin WHERE). También las
comillas: un nombre siempre va con `comillas()` y un valor siempre como
parámetro; `literal()` sólo sirve para ENSEÑAR el SQL que se va a ejecutar.

Un lector de fichas propio y pequeño, no un analizador: un `;` dentro de una
cadena, de un comentario o del cuerpo BEGIN…END de un disparador no parte la
sentencia, y eso es casi todo lo que hace falta saber.
"""
from __future__ import annotations

import decimal
import math
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Sentencia:
    texto: str
    inicio: int     # posición en el script del primer carácter
    fin: int        # posición siguiente al último (el `;` incluido si lo lleva)


@dataclass(frozen=True)
class _Ficha:
    tipo: str       # palabra · cadena · nombre · numero · signo
    valor: str
    inicio: int


_PALABRA = re.compile(r"[A-Za-z_][A-Za-z0-9_$]*")
_NUMERO = re.compile(r"(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")


def _fichas(texto: str):
    """Las fichas del texto, saltando espacios y comentarios."""
    i, n = 0, len(texto)
    while i < n:
        c = texto[i]
        if c.isspace():
            i += 1
        elif texto.startswith("--", i):
            fin = texto.find("\n", i)
            i = n if fin == -1 else fin + 1
        elif texto.startswith("/*", i):
            fin = texto.find("*/", i + 2)
            i = n if fin == -1 else fin + 2
        elif c in "'\"`":
            # Comilla doblada = comilla dentro ('O''Brien', "a""b").
            j = i + 1
            while j < n:
                if texto[j] == c:
                    if j + 1 < n and texto[j + 1] == c:
                        j += 2
                        continue
                    break
                j += 1
            yield _Ficha("cadena" if c == "'" else "nombre", texto[i:j + 1], i)
            i = j + 1
        elif c == "[":
            fin = texto.find("]", i)
            fin = n - 1 if fin == -1 else fin
            yield _Ficha("nombre", texto[i:fin + 1], i)
            i = fin + 1
        elif c.isalpha() or c == "_":
            m = _PALABRA.match(texto, i)
            yield _Ficha("palabra", m.group(0), i)
            i = m.end()
        elif c.isdigit() or (c == "." and i + 1 < n and texto[i + 1].isdigit()):
            m = _NUMERO.match(texto, i)
            yield _Ficha("numero", m.group(0), i)
            i = m.end()
        else:
            yield _Ficha("signo", c, i)
            i += 1


def dividir(script: str) -> list[Sentencia]:
    """Las sentencias del script, sin las vacías ni las que son sólo comentario."""
    sentencias: list[Sentencia] = []
    inicio: int | None = None
    palabras: list[str] = []          # las primeras, para reconocer CREATE TRIGGER
    profundidad = 0                   # BEGIN/CASE … END dentro de un disparador
    ultimo = 0

    def cerrar(fin: int) -> None:
        nonlocal inicio, palabras, profundidad
        if inicio is not None:
            sentencias.append(Sentencia(script[inicio:fin], inicio, fin))
        inicio, palabras, profundidad = None, [], 0

    for ficha in _fichas(script):
        if ficha.tipo == "signo" and ficha.valor == ";" and profundidad == 0:
            if inicio is not None:
                cerrar(ficha.inicio + 1)
            continue
        if inicio is None:
            inicio = ficha.inicio
        ultimo = ficha.inicio + len(ficha.valor)
        if ficha.tipo == "palabra":
            palabra = ficha.valor.upper()
            if len(palabras) < 4:
                palabras.append(palabra)
            if _es_disparador(palabras):
                if palabra in ("BEGIN", "CASE"):
                    profundidad += 1
                elif palabra == "END" and profundidad > 0:
                    profundidad -= 1
    if inicio is not None:
        cerrar(ultimo)
    return sentencias


def _es_disparador(palabras: list[str]) -> bool:
    """CREATE [TEMP|TEMPORARY] TRIGGER: su cuerpo lleva `;` que no la terminan."""
    if palabras[:1] != ["CREATE"]:
        return False
    resto = palabras[1:]
    if resto[:1] in (["TEMP"], ["TEMPORARY"]):
        resto = resto[1:]
    return resto[:1] == ["TRIGGER"]


def sentencia_en(script: str, posicion: int) -> Sentencia | None:
    """La sentencia bajo el cursor: la que lo contiene; entre dos, la de antes
    si el cursor sigue en su última línea y si no la siguiente."""
    sentencias = dividir(script)
    if not sentencias:
        return None
    anterior = None
    for s in sentencias:
        if s.inicio <= posicion <= s.fin:
            return s
        if s.fin < posicion:
            anterior = s
        elif anterior is None:
            return s
        else:
            misma_linea = "\n" not in script[anterior.fin:posicion]
            return anterior if misma_linea else s
    return anterior


# ── qué hace una sentencia ──────────────────────────────────────────────────
LECTURA, ESCRITURA, ESTRUCTURA, TRANSACCION, OTRA = "lectura", "escritura", "estructura", "transaccion", "otra"

_VERBOS = {
    "SELECT": LECTURA, "VALUES": LECTURA, "EXPLAIN": LECTURA, "SHOW": LECTURA, "DESCRIBE": LECTURA,
    "INSERT": ESCRITURA, "UPDATE": ESCRITURA, "DELETE": ESCRITURA, "REPLACE": ESCRITURA,
    "UPSERT": ESCRITURA, "MERGE": ESCRITURA,
    "CREATE": ESTRUCTURA, "ALTER": ESTRUCTURA, "DROP": ESTRUCTURA, "TRUNCATE": ESTRUCTURA,
    "RENAME": ESTRUCTURA, "REINDEX": ESTRUCTURA, "VACUUM": ESTRUCTURA,
    "BEGIN": TRANSACCION, "COMMIT": TRANSACCION, "ROLLBACK": TRANSACCION, "END": TRANSACCION,
    "SAVEPOINT": TRANSACCION, "RELEASE": TRANSACCION, "START": TRANSACCION,
}


def verbo(texto: str) -> str:
    """La primera palabra de la sentencia (sin comentarios delante), en mayúsculas."""
    return next((f.valor.upper() for f in _fichas(texto) if f.tipo == "palabra"), "")


def clasificar(texto: str) -> str:
    """lectura · escritura · estructura · transaccion · otra."""
    fichas = list(_fichas(texto))
    palabras = [f.valor.upper() for f in fichas if f.tipo == "palabra"]
    if not palabras:
        return OTRA
    verbo = palabras[0]
    if verbo == "WITH":
        # El verbo de verdad va después de las expresiones comunes, fuera de paréntesis.
        nivel = 0
        for f in fichas[1:]:
            if f.tipo == "signo":
                nivel += (f.valor == "(") - (f.valor == ")")
            elif f.tipo == "palabra" and nivel == 0 and f.valor.upper() in _VERBOS:
                return _VERBOS[f.valor.upper()]
        return LECTURA
    if verbo == "PRAGMA":
        # `PRAGMA x` lee; `PRAGMA x = 1` y `PRAGMA x(1)` con argumento pueden cambiar.
        return ESTRUCTURA if any(f.valor == "=" for f in fichas if f.tipo == "signo") else LECTURA
    return _VERBOS.get(verbo, OTRA)


def devuelve_filas(texto: str) -> bool:
    """Si al ejecutarla se esperan filas (para pedir la primera página)."""
    return clasificar(texto) == LECTURA or bool(re.search(r"\bRETURNING\b", texto, re.I))


def _nombre(fichas: list[_Ficha], i: int) -> tuple[str, int]:
    """El nombre que empieza en `fichas[i]` (con esquema delante o no), sin comillas."""
    partes, j = [], i
    while j < len(fichas) and fichas[j].tipo in ("palabra", "nombre"):
        partes.append(sin_comillas(fichas[j].valor))
        if j + 1 < len(fichas) and fichas[j + 1].valor == ".":
            j += 2
            continue
        return partes[-1], j + 1
    return (partes[-1] if partes else ""), j


def _nivel_cero(fichas: list[_Ficha], desde: int):
    nivel = 0
    for f in fichas[desde:]:
        if f.tipo == "signo":
            nivel += (f.valor == "(") - (f.valor == ")")
        elif nivel == 0:
            yield f


def riesgo(texto: str) -> dict | None:
    """{motivo, nombre} si la sentencia merece escribir el nombre antes de ejecutarla:
    borra o cambia TODAS las filas, o elimina un objeto o una columna."""
    fichas = list(_fichas(texto))
    palabras = [f.valor.upper() if f.tipo == "palabra" else f.valor for f in fichas]
    if not palabras:
        return None
    verbo = palabras[0]
    sin_where = not any(f.tipo == "palabra" and f.valor.upper() == "WHERE" for f in _nivel_cero(fichas, 1))
    if verbo == "DELETE" and sin_where:
        i = palabras.index("FROM") + 1 if "FROM" in palabras else 1
        nombre, _ = _nombre(fichas, i)
        return {"motivo": f"Borra TODAS las filas de «{nombre}».", "nombre": nombre}
    if verbo == "UPDATE" and sin_where:
        i = 1
        while i < len(palabras) and palabras[i] in ("OR", "ROLLBACK", "ABORT", "REPLACE", "FAIL", "IGNORE"):
            i += 1
        nombre, _ = _nombre(fichas, i)
        return {"motivo": f"Cambia TODAS las filas de «{nombre}».", "nombre": nombre}
    if verbo == "DROP" and len(palabras) > 2:
        objeto = palabras[1]
        i = 2
        if palabras[i:i + 2] == ["IF", "EXISTS"]:
            i += 2
        nombre, _ = _nombre(fichas, i)
        que = {"TABLE": "la tabla", "VIEW": "la vista", "INDEX": "el índice", "TRIGGER": "el disparador",
               "DATABASE": "la base", "SCHEMA": "el esquema"}.get(objeto, objeto.lower())
        return {"motivo": f"Elimina {que} «{nombre}».", "nombre": nombre}
    if verbo == "TRUNCATE":
        i = 2 if palabras[1:2] == ["TABLE"] else 1
        nombre, _ = _nombre(fichas, i)
        return {"motivo": f"Vacía «{nombre}».", "nombre": nombre}
    if verbo == "ALTER" and palabras[1:2] == ["TABLE"]:
        nombre, j = _nombre(fichas, 2)
        resto = palabras[j:]
        if "DROP" in resto:
            k = resto.index("DROP") + 1
            if resto[k:k + 1] == ["COLUMN"]:
                k += 1
            columna, _ = _nombre(fichas, j + k)
            return {"motivo": f"Quita la columna «{columna}» de «{nombre}».", "nombre": nombre}
    return None


# ── nombres y valores ───────────────────────────────────────────────────────
def comillas(nombre: str) -> str:
    """Un nombre de tabla o columna, siempre entre comillas dobles (vale en SQLite y PostgreSQL)."""
    return '"' + nombre.replace('"', '""') + '"'


def sin_comillas(nombre: str) -> str:
    if len(nombre) >= 2 and nombre[0] in "\"`" and nombre[-1] == nombre[0]:
        return nombre[1:-1].replace(nombre[0] * 2, nombre[0])
    if len(nombre) >= 2 and nombre[0] == "[" and nombre[-1] == "]":
        return nombre[1:-1]
    return nombre


def literal(valor) -> str:
    """El valor escrito como en SQL, para ENSEÑARLO (se ejecuta siempre con parámetros)."""
    if valor is None:
        return "NULL"
    if isinstance(valor, bool):
        return "1" if valor else "0"
    if isinstance(valor, int):
        return str(valor)
    if isinstance(valor, float):
        return "NULL" if math.isnan(valor) else repr(valor)
    if isinstance(valor, decimal.Decimal):
        return "NULL" if valor.is_nan() else str(valor)
    if isinstance(valor, (bytes, bytearray, memoryview)):
        return "X'" + bytes(valor).hex().upper() + "'"
    return "'" + str(valor).replace("'", "''") + "'"
