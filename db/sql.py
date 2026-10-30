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
_DOLAR = re.compile(r"\$(?:[A-Za-z_][A-Za-z0-9_]*)?\$")


def _fichas(texto: str, desde: int = 0, dolar: bool = True, barra: bool = False):
    """Las fichas del texto, saltando espacios y comentarios. `$$ … $$` y
    `$etiqueta$ … $etiqueta$` (cuerpos de PostgreSQL) son una cadena, salvo con
    `dolar=False`: tras un `DELIMITER $$` de MySQL esos signos cierran sentencias.
    `barra=True` (MySQL): dentro de una cadena, la barra invertida escapa lo que sigue."""
    i, n = desde, len(texto)
    while i < n:
        c = texto[i]
        if c.isspace():
            i += 1
        elif c == "$" and dolar and (m := _DOLAR.match(texto, i)):
            fin = texto.find(m.group(0), m.end())
            fin = n if fin == -1 else fin + len(m.group(0))
            yield _Ficha("cadena", texto[i:fin], i)
            i = fin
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
                if barra and c != "`" and texto[j] == "\\":
                    j += 2
                    continue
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


def dividir(script: str, barra: bool = False) -> list[Sentencia]:
    """Las sentencias del script, sin las vacías ni las que son sólo comentario.
    Entiende `DELIMITER //` del cliente de MySQL (la línea no se envía y el `//`
    no va en el texto) y, sin él, deja entero el cuerpo BEGIN … END de un
    disparador, procedimiento, función o evento. `barra`: cadenas de MySQL con barra invertida."""
    sentencias: list[Sentencia] = []
    inicio: int | None = None
    palabras: list[str] = []          # las primeras, para reconocer CREATE PROCEDURE…
    profundidad = 0                   # BEGIN/CASE … END dentro de un cuerpo
    tras_end = False                  # END visto: la palabra siguiente dice qué cierra
    ultimo = 0
    separador = ";"
    desde = 0

    def cerrar(fin: int, hasta: int | None = None) -> None:
        nonlocal inicio, palabras, profundidad, tras_end
        if inicio is not None:
            texto = script[inicio:fin if hasta is None else hasta].rstrip()
            if texto:
                sentencias.append(Sentencia(texto, inicio, fin))
        inicio, palabras, profundidad, tras_end = None, [], 0, False

    while True:
        reiniciar = None
        for ficha in _fichas(script, desde, dolar=separador == ";", barra=barra):
            if inicio is None and ficha.tipo == "palabra" and ficha.valor.upper() == "DELIMITER" \
                    and not script[script.rfind("\n", 0, ficha.inicio) + 1:ficha.inicio].strip():
                fin_linea = script.find("\n", ficha.inicio)
                fin_linea = len(script) if fin_linea == -1 else fin_linea
                nuevo = script[ficha.inicio + len(ficha.valor):fin_linea].split()
                if nuevo:
                    separador = nuevo[0]
                    reiniciar = fin_linea
                    break
            if separador != ";":
                # `END$$` llega como una sola palabra (MySQL admite `$` en los nombres).
                pos = -1
                if ficha.tipo == "signo" and script.startswith(separador, ficha.inicio):
                    pos = ficha.inicio
                elif ficha.tipo == "palabra":
                    if separador.isalnum():
                        pos = ficha.inicio if ficha.valor.upper() == separador.upper() else -1
                    elif (k := ficha.valor.find(separador)) >= 0:
                        pos = ficha.inicio + k
                if pos >= 0:
                    if inicio is None and pos > ficha.inicio:
                        inicio = ficha.inicio
                    cerrar(pos + len(separador), pos)
                    reiniciar = pos + len(separador)
                    break
            elif ficha.tipo == "signo" and ficha.valor == ";":
                if tras_end:
                    profundidad, tras_end = profundidad - 1, False
                if profundidad <= 0:
                    if inicio is not None:
                        cerrar(ficha.inicio + 1)
                    continue
            if inicio is None:
                inicio = ficha.inicio
            ultimo = ficha.inicio + len(ficha.valor)
            if ficha.tipo == "palabra" and separador == ";":
                palabra = ficha.valor.upper()
                if len(palabras) < 12:
                    palabras.append(palabra)
                if tras_end:
                    # END IF / END LOOP / END WHILE … cierran algo que no se contó;
                    # END CASE cierra un CASE contado; END a secas o END etiqueta, un BEGIN.
                    tras_end = False
                    if palabra in ("IF", "LOOP", "WHILE", "REPEAT", "FOR"):
                        continue
                    profundidad -= 1
                    if palabra == "CASE":
                        continue
                if palabras == ["BEGIN", "NOT", "ATOMIC"]:
                    profundidad += 1          # su BEGIN llegó antes de saber que era un bloque
                elif _con_cuerpo(palabras):
                    if palabra in ("BEGIN", "CASE"):
                        profundidad += 1
                    elif palabra == "END" and profundidad > 0:
                        tras_end = True
        if reiniciar is None:
            break
        desde = reiniciar
    if inicio is not None:
        cerrar(ultimo)
    return sentencias


_CON_CUERPO = {"TRIGGER", "PROCEDURE", "FUNCTION", "EVENT"}
_ANTES_DEL_OBJETO = {"OR", "REPLACE", "TEMP", "TEMPORARY", "AGGREGATE", "IF", "NOT", "EXISTS"}


def _con_cuerpo(palabras: list[str]) -> bool:
    """CREATE [OR REPLACE] [DEFINER = …] TRIGGER / PROCEDURE / FUNCTION / EVENT, o
    el bloque anónimo BEGIN NOT ATOMIC de MariaDB: su cuerpo lleva `;` que no la terminan."""
    if palabras[:3] == ["BEGIN", "NOT", "ATOMIC"]:
        return True
    if palabras[:1] != ["CREATE"]:
        return False
    usuario = 0                       # DEFINER = usuario@equipo: hasta dos palabras sueltas
    for p in palabras[1:]:
        if p in _CON_CUERPO:
            return True
        if p == "DEFINER":
            usuario = 2
        elif p in _ANTES_DEL_OBJETO:
            continue
        elif usuario > 0:
            usuario -= 1
        else:
            return False
    return False


def sentencia_en(script: str, posicion: int, barra: bool = False) -> Sentencia | None:
    """La sentencia bajo el cursor: la que lo contiene; entre dos, la de antes
    si el cursor sigue en su última línea y si no la siguiente."""
    sentencias = dividir(script, barra=barra)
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


def _usuario(fichas: list[_Ficha], i: int) -> str:
    """El usuario en `fichas[i]`: 'ana'@'localhost', `ana`, ana o "ana" → ana."""
    if i >= len(fichas):
        return ""
    f = fichas[i]
    if f.tipo == "cadena":
        return f.valor[1:-1].replace("''", "'")
    return sin_comillas(f.valor) if f.tipo in ("palabra", "nombre") else ""


def _cierra(fichas: list[_Ficha], desde: int) -> int:
    """La posición del `)` que cierra el `(` de `fichas[desde]`."""
    nivel = 0
    for k in range(desde, len(fichas)):
        if fichas[k].tipo == "signo":
            nivel += (fichas[k].valor == "(") - (fichas[k].valor == ")")
            if nivel == 0:
                return k
    return len(fichas)


def _pelar(fichas: list[_Ficha]) -> list[_Ficha]:
    while len(fichas) >= 2 and fichas[0].valor == "(" and _cierra(fichas, 0) == len(fichas) - 1:
        fichas = fichas[1:-1]
    return fichas


def _siempre_cierta(fichas: list[_Ficha]) -> bool:
    """WHERE 1, WHERE TRUE, WHERE 1 = 1, WHERE 'a' = 'a', o algo de eso unido con OR:
    un WHERE que no filtra nada."""
    partes, actual, nivel = [], [], 0
    for f in _pelar(fichas):
        if f.tipo == "signo":
            nivel += (f.valor == "(") - (f.valor == ")")
        if nivel == 0 and f.tipo == "palabra" and f.valor.upper() == "OR":
            partes.append(actual)
            actual = []
        else:
            actual.append(f)
    partes.append(actual)
    for parte in map(_pelar, partes):
        if len(parte) == 1 and (parte[0].valor.upper() == "TRUE"
                                or (parte[0].tipo == "numero" and float(parte[0].valor) != 0)):
            return True
        if len(parte) == 3 and parte[1].valor == "=" and parte[0].tipo in ("numero", "cadena") \
                and parte[0].valor == parte[2].valor:
            return True
    return False


def _filtro(fichas: list[_Ficha]) -> list[_Ficha] | None:
    """Lo que hay tras el WHERE de primer nivel (hasta ORDER, LIMIT, RETURNING o `;`), o None sin WHERE."""
    nivel, dentro, cond = 0, False, []
    for f in fichas[1:]:
        palabra = f.valor.upper() if f.tipo == "palabra" else ""
        if nivel == 0 and (palabra in ("ORDER", "LIMIT", "RETURNING") or f.valor == ";") and dentro:
            break
        if dentro:
            cond.append(f)
        elif nivel == 0 and palabra == "WHERE":
            dentro = True
        if f.tipo == "signo":
            nivel += (f.valor == "(") - (f.valor == ")")
    return cond if dentro else None


_OBJETOS = {"TABLE": "la tabla", "VIEW": "la vista", "INDEX": "el índice", "TRIGGER": "el disparador",
            "DATABASE": "la base", "SCHEMA": "el esquema", "USER": "el usuario", "ROLE": "el rol",
            "PROCEDURE": "el procedimiento", "FUNCTION": "la función", "EVENT": "el evento",
            "SEQUENCE": "la secuencia", "TYPE": "el tipo", "EXTENSION": "la extensión",
            "MATERIALIZED": "la vista materializada"}
_PERMISOS_DE_TODO = {"ALL", "SUPER", "GRANT", "FILE", "SHUTDOWN", "SUPERUSER"}


def riesgo(texto: str) -> dict | None:
    """{motivo, nombre} si la sentencia merece escribir el nombre antes de ejecutarla:
    borra o cambia TODAS las filas, elimina un objeto, una columna o una clave,
    o toca usuarios y permisos de forma que cuesta deshacer."""
    fichas = list(_fichas(texto))
    palabras = [f.valor.upper() if f.tipo == "palabra" else f.valor for f in fichas]
    if not palabras:
        return None
    verbo = palabras[0]
    if verbo in ("DELETE", "UPDATE"):
        cond = _filtro(fichas)
        if cond is not None and not _siempre_cierta(cond):
            return None
        todas = "TODAS las filas" + (" (su WHERE no filtra nada)" if cond is not None else "")
        if verbo == "DELETE":
            i = palabras.index("FROM") + 1 if "FROM" in palabras else 1
            nombre, _ = _nombre(fichas, i)
            return {"motivo": f"Borra {todas} de «{nombre}».", "nombre": nombre}
        i = 1
        while i < len(palabras) and palabras[i] in ("OR", "ROLLBACK", "ABORT", "REPLACE", "FAIL", "IGNORE",
                                                     "LOW_PRIORITY"):
            i += 1
        nombre, _ = _nombre(fichas, i)
        return {"motivo": f"Cambia {todas} de «{nombre}».", "nombre": nombre}
    if verbo == "DROP" and len(palabras) > 2:
        objeto = palabras[1]
        i = 3 if objeto == "MATERIALIZED" else 2
        if palabras[i:i + 2] == ["IF", "EXISTS"]:
            i += 2
        if objeto in ("USER", "ROLE"):
            nombre = _usuario(fichas, i)
        else:
            nombre, _ = _nombre(fichas, i)
        que = _OBJETOS.get(objeto, objeto.lower())
        return {"motivo": f"Elimina {que} «{nombre}».", "nombre": nombre}
    if verbo == "TRUNCATE":
        i = 2 if palabras[1:2] == ["TABLE"] else 1
        nombre, _ = _nombre(fichas, i)
        return {"motivo": f"Vacía «{nombre}».", "nombre": nombre}
    if verbo == "ALTER" and palabras[1:2] == ["TABLE"]:
        i = 4 if palabras[2:4] == ["IF", "EXISTS"] else 2
        nombre, j = _nombre(fichas, i)
        resto = palabras[j:]
        if "DROP" in resto:
            k = resto.index("DROP") + 1
            clase = resto[k:k + 2]
            if clase[:1] == ["PRIMARY"]:
                return {"motivo": f"Quita la clave primaria de «{nombre}».", "nombre": nombre}
            que, salto = {"FOREIGN": ("la clave foránea", 2), "CONSTRAINT": ("la restricción", 1),
                          "CHECK": ("la restricción", 1), "INDEX": ("el índice", 1), "KEY": ("el índice", 1),
                          "PARTITION": ("la partición", 1), "COLUMN": ("la columna", 1)}.get(
                              clase[0] if clase else "", ("la columna", 0))
            k += salto
            if resto[k:k + 2] == ["IF", "EXISTS"]:
                k += 2
            objeto, _ = _nombre(fichas, j + k)
            return {"motivo": f"Quita {que} «{objeto}» de «{nombre}».", "nombre": nombre}
        return None
    if verbo in ("GRANT", "REVOKE"):
        hacia = "TO" if verbo == "GRANT" else "FROM"
        if hacia not in palabras:
            return None
        k = palabras.index(hacia)
        permisos = set(palabras[1:palabras.index("ON") if "ON" in palabras else k])
        usuario = _usuario(fichas, k + 1)
        if verbo == "REVOKE":
            if "ALL" in permisos:
                return {"motivo": f"Quita todos los permisos a «{usuario}».", "nombre": usuario}
            return None
        en_todo = "ON" in palabras and palabras[palabras.index("ON") + 1:palabras.index("ON") + 4] == ["*", ".", "*"]
        if permisos & _PERMISOS_DE_TODO:
            motivo = f"Da todos los permisos a «{usuario}»." if "ALL" in permisos \
                else f"Da a «{usuario}» permisos de administrador."
        elif en_todo:
            motivo = f"Da a «{usuario}» permisos sobre todas las bases del servidor."
        elif "OPTION" in palabras[k:]:
            motivo = f"Deja que «{usuario}» reparta sus permisos a otros."
        else:
            return None
        return {"motivo": motivo, "nombre": usuario}
    if verbo in ("ALTER", "SET", "RENAME") and len(palabras) > 2:
        if verbo == "SET" and palabras[1:3] == ["PASSWORD", "FOR"]:
            usuario = _usuario(fichas, 3)
            return {"motivo": f"Cambia la contraseña de «{usuario}».", "nombre": usuario}
        if palabras[1] in ("USER", "ROLE"):
            i = 4 if palabras[2:4] == ["IF", "EXISTS"] else 2
            usuario = _usuario(fichas, i)
            resto = set(palabras[i + 1:])
            if verbo == "RENAME":
                return {"motivo": f"Cambia el nombre del usuario «{usuario}».", "nombre": usuario}
            if resto & {"IDENTIFIED", "PASSWORD"}:
                return {"motivo": f"Cambia la contraseña de «{usuario}».", "nombre": usuario}
            if "SUPERUSER" in resto:
                return {"motivo": f"Convierte a «{usuario}» en superusuario.", "nombre": usuario}
            if "LOCK" in resto:
                return {"motivo": f"Bloquea la cuenta «{usuario}».", "nombre": usuario}
    return None


_CLAVE = re.compile(r"(IDENTIFIED\s+(?:WITH\s+\S+\s+)?(?:BY|AS)\s+(?:PASSWORD\s+)?"
                    r"|(?:^|;)\s*SET\s+PASSWORD[^=;]*=\s*(?:PASSWORD\s*\(\s*)?|PASSWORD\s*\(?\s*)'(?:[^'\\]|\\.|'')*'",
                    re.I | re.M)


def ocultar_claves(texto: str) -> str:
    """Las contraseñas de CREATE USER, ALTER USER/ROLE y SET PASSWORD, cambiadas por •••:
    lo que se apunta (historial, bitácora) no puede guardarlas."""
    return _CLAVE.sub(lambda m: m.group(1) + "'•••'", texto)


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
