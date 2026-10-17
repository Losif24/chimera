"""
formato.py — da forma a un texto SQL: palabras clave en mayúsculas, una cláusula
por línea, listas alineadas, subconsultas y CASE sangrados.

Sin analizador: un lector de fichas propio que, a diferencia del de `sql.py`,
conserva los comentarios. Si el resultado no tiene exactamente las mismas fichas
que el original (salvo mayúsculas), se devuelve el texto tal cual.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

_PALABRA = re.compile(r"[A-Za-z_À-￿][A-Za-z0-9_$À-￿]*")
_NUMERO = re.compile(r"(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")
_DOLAR = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*)?\$")
_OPERADORES = ("->>", "#>>", "::", "<=", ">=", "<>", "!=", "==", "||", "->", "#>", "@>", "<@",
               "&&", ":=", "=>", "**", "<<", ">>")

PALABRAS = set("""
ABORT ACTION ADD AFTER ALL ALTER ALWAYS ANALYZE AND ANY AS ASC ATTACH AUTOINCREMENT AUTO_INCREMENT
BEFORE BEGIN BETWEEN BY CASCADE CASE CAST CHECK COLLATE COLUMN COMMIT CONFLICT CONSTRAINT CREATE
CROSS CURRENT CURRENT_DATE CURRENT_TIME CURRENT_TIMESTAMP DATABASE DEFAULT DEFERRABLE DEFERRED
DELETE DESC DETACH DISTINCT DO DROP EACH ELSE END ESCAPE EXCEPT EXCLUDE EXCLUSIVE EXISTS EXPLAIN
FAIL FETCH FILTER FIRST FOLLOWING FOR FOREIGN FROM FULL GENERATED GLOB GROUP GROUPS HAVING IF
IGNORE ILIKE IMMEDIATE IN INDEX INDEXED INITIALLY INNER INSERT INSTEAD INTERSECT INTO IS ISNULL
JOIN LAST LATERAL LEFT LIKE LIMIT MATCH MATERIALIZED NATURAL NEXT NO NOT NOTHING NOTNULL NULL
NULLS OF OFFSET ON ONLY OR ORDER OTHERS OUTER OVER PARTITION PLAN PRAGMA PRECEDING PRIMARY QUERY
RAISE RANGE RECURSIVE REFERENCES REGEXP REINDEX RELEASE RENAME REPLACE RESTRICT RETURNING RIGHT
ROLLBACK ROW ROWS SAVEPOINT SCHEMA SELECT SET SHOW SIMILAR STORED STRICT TABLE TEMP TEMPORARY
THEN TIES TO TRANSACTION TRIGGER TRUNCATE UNBOUNDED UNION UNIQUE UPDATE USING VACUUM VALUES VIEW
VIRTUAL WHEN WHERE WINDOW WITH WITHOUT KEY TRUE FALSE SEQUENCE EXTENSION GRANT REVOKE PROCEDURE
FUNCTION RETURNS LANGUAGE DECLARE DUPLICATE ENGINE CHARSET UNSIGNED ZONE INTERVAL ASYMMETRIC
SYMMETRIC CONCURRENTLY VERBOSE BUFFERS COSTS FORMAT TIMING SUMMARY START WORK ISOLATION LEVEL
""".split())
TIPOS = set("""
INTEGER INT SMALLINT BIGINT TINYINT MEDIUMINT REAL DOUBLE PRECISION FLOAT NUMERIC DECIMAL TEXT
VARCHAR CHAR CHARACTER VARYING NCHAR NVARCHAR CLOB BLOB BOOLEAN BOOL DATE TIME TIMESTAMP TIMESTAMPTZ
DATETIME SERIAL BIGSERIAL SMALLSERIAL UUID JSON JSONB BYTEA MONEY INET CIDR TINYTEXT MEDIUMTEXT
LONGTEXT LONGBLOB MEDIUMBLOB BINARY VARBINARY ENUM YEAR BIT
""".split())
FUNCIONES = set("""
COUNT SUM AVG MIN MAX COALESCE IFNULL NULLIF IIF ABS ROUND LENGTH LOWER UPPER TRIM LTRIM RTRIM
SUBSTR SUBSTRING INSTR REPLACE PRINTF FORMAT DATE TIME DATETIME JULIANDAY STRFTIME UNIXEPOCH
GROUP_CONCAT STRING_AGG ARRAY_AGG JSON_EXTRACT JSON_OBJECT JSON_ARRAY JSON_AGG JSONB_AGG
JSON_BUILD_OBJECT TYPEOF RANDOM HEX QUOTE ROW_NUMBER RANK DENSE_RANK NTILE LAG LEAD FIRST_VALUE
LAST_VALUE NTH_VALUE PERCENT_RANK CUME_DIST NOW EXTRACT DATE_TRUNC DATE_PART TO_CHAR TO_DATE
TO_TIMESTAMP AGE CONCAT CONCAT_WS POSITION GREATEST LEAST CEIL CEILING FLOOR POWER SQRT MOD
EXISTS CAST CONVERT GENERATE_SERIES UNNEST LEFT RIGHT SPLIT_PART REGEXP_REPLACE
""".split())
# Cláusulas cuyas comas parten la lista en una línea por elemento.
_COMA_PARTE = {"SELECT", "SET", "VALUES", "RETURNING", "FROM", "WITH", "WITH RECURSIVE"}
_UNIONES = {"LEFT", "RIGHT", "FULL", "INNER", "OUTER", "CROSS", "NATURAL"}
_ESPACIO_ANTES_PAREN = {"IN", "VALUES", "AS", "EXISTS", "ON", "USING", "AND", "OR", "NOT", "THEN",
                        "ELSE", "WHEN", "SELECT", "FROM", "WHERE", "JOIN", "INTO", "TABLE", "BY",
                        "RETURNS", "CHECK", "KEY", "REFERENCES", "UNIQUE", "OVER", "FILTER", "SET",
                        "IS", "LIKE", "ANY", "ALL", "SOME", "WITH", "LATERAL", "DO", "INDEX", "VIEW"}


@dataclass
class _Ficha:
    tipo: str       # palabra · cadena · nombre · numero · signo · parametro · linea · bloque
    valor: str
    inicio: int
    pegada: bool    # sin espacio ni comentario delante en el original


def fichas(texto: str) -> list[_Ficha]:
    """Todas las fichas, comentarios incluidos (los espacios no)."""
    out: list[_Ficha] = []
    i, n, fin_ant = 0, len(texto), -1

    def poner(tipo, j):
        nonlocal i
        out.append(_Ficha(tipo, texto[i:j], i, i == fin_ant))
        i = j

    while i < n:
        c = texto[i]
        fin_ant = out[-1].inicio + len(out[-1].valor) if out else -1
        if c.isspace():
            i += 1
        elif texto.startswith("--", i):
            j = texto.find("\n", i)
            poner("linea", n if j == -1 else j)
        elif texto.startswith("/*", i):
            j = texto.find("*/", i + 2)
            poner("bloque", n if j == -1 else j + 2)
        elif c in "'\"`" or (c in "EeBbXxNn" and texto.startswith("'", i + 1)):
            q = "'" if c not in "\"`" else c
            j = i + (2 if c not in "'\"`" else 1)
            while j < n:
                if texto[j] == q:
                    if j + 1 < n and texto[j + 1] == q:
                        j += 2
                        continue
                    break
                if texto[j] == "\\" and c in "Ee":
                    j += 1
                j += 1
            poner("nombre" if q != "'" else "cadena", min(j + 1, n))
        elif c == "[":
            j = texto.find("]", i)
            poner("nombre", n if j == -1 else j + 1)
        elif c == "$":
            m = _DOLAR.match(texto, i)
            if m:
                j = texto.find(m.group(0), m.end())
                poner("cadena", n if j == -1 else j + len(m.group(0)))
            elif i + 1 < n and texto[i + 1].isdigit():
                j = i + 1
                while j < n and texto[j].isdigit():
                    j += 1
                poner("parametro", j)
            else:
                poner("signo", i + 1)
        elif c.isalpha() or c == "_":
            poner("palabra", _PALABRA.match(texto, i).end())
        elif c.isdigit() or (c == "." and i + 1 < n and texto[i + 1].isdigit()):
            poner("numero", _NUMERO.match(texto, i).end())
        elif c in ":@" and i + 1 < n and (texto[i + 1].isalpha() or texto[i + 1] == "_") \
                and not (c == ":" and i > 0 and texto[i - 1] == ":"):
            poner("parametro", _PALABRA.match(texto, i + 1).end())
        elif c == "%" and texto.startswith(("%s", "%("), i):
            j = i + 2 if texto[i + 1] == "s" else texto.find(")s", i) + 2
            poner("parametro", j if j > i + 1 else i + 1)
        elif c == "?":
            j = i + 1
            while j < n and texto[j].isdigit():
                j += 1
            poner("parametro", j)
        else:
            op = next((o for o in _OPERADORES if texto.startswith(o, i)), c)
            poner("signo", i + len(op))
    return out


@dataclass
class _Marco:
    tipo: str               # raiz · sub · def · linea · case · bloque
    base: int               # columna de las cláusulas
    cierre: int             # columna del cierre en su propia línea
    clausula: str = ""
    col_clausula: int = 0
    col_items: int | None = None
    esperando: bool = False
    entre: bool = False     # BETWEEN … AND: ese AND no parte la línea
    vacio: bool = True
    extra: dict = field(default_factory=dict)


class _Formateador:
    def __init__(self, sangria: int, nombres: set[str]):
        self.paso = " " * sangria
        self.ancho = sangria
        self.nombres = nombres
        self.lineas: list[str] = []
        self.linea = ""
        self.ant: _Ficha | None = None
        self.pegar = False                  # el anterior fue un signo unario
        self.marcos = [_Marco("raiz", 0, 0)]
        self.verbo = ""

    # ── escribir ────────────────────────────────────────────────────────────
    def nueva(self, col: int) -> None:
        if self.linea.strip():
            self.lineas.append(self.linea.rstrip())
        self.linea = " " * max(col, 0)

    def sangria(self) -> int:
        return len(self.linea) - len(self.linea.lstrip(" "))

    def escribir(self, texto: str, espacio: bool = True, cuenta: bool = True) -> int:
        if not self.linea.strip():
            col = len(self.linea)
            self.linea += texto
        else:
            if espacio and not self.pegar:
                self.linea += " "
            col = len(self.linea)
            self.linea += texto
        self.pegar = False
        m = self.marcos[-1]
        m.vacio = False
        if m.esperando and cuenta:
            m.col_items, m.esperando = col, False
        return col

    # ── decidir ─────────────────────────────────────────────────────────────
    def espacio_antes(self, f: _Ficha) -> bool:
        a = self.ant
        if a is None:
            return False
        if f.valor in (",", ";", ")", ".", "::", "]") or a.valor in ("(", ".", "::", "["):
            return False
        if f.valor == "(":
            if a.tipo == "palabra" and a.valor.upper() in FUNCIONES | TIPOS \
                    and a.valor.upper() not in _ESPACIO_ANTES_PAREN:
                return False
            if a.tipo in ("palabra", "nombre") and f.pegada and a.valor.upper() not in _ESPACIO_ANTES_PAREN:
                return False
        return True

    def mayusculas(self, f: _Ficha, i: int, todas: list[_Ficha]) -> str:
        v = f.valor
        u = v.upper()
        if self.ant is not None and self.ant.valor == ".":
            return v
        sig = todas[i + 1] if i + 1 < len(todas) else None
        if sig is not None and sig.valor == "." and sig.pegada:
            return v
        if self.ant is not None and self.ant.valor.upper() == "AS" and u not in TIPOS:
            return v
        if v.lower() in self.nombres and u not in ("SELECT", "FROM", "WHERE", "ORDER", "GROUP", "BY"):
            return v
        if u in PALABRAS or u in TIPOS:
            return u
        if u in FUNCIONES and sig is not None and sig.valor == "(":
            return u
        return v

    def clausula(self, palabras: list[str], i: int, m: _Marco) -> tuple[str, int] | None:
        """(nombre, fichas que ocupa) si en `i` empieza una cláusula que va en su línea."""
        def pal(k):
            return palabras[i + k] if i + k < len(palabras) else ""
        u = pal(0)
        prev = palabras[i - 1] if i > 0 else ""
        if u in ("GROUP", "ORDER") and pal(1) == "BY":
            return f"{u} BY", 2
        if u in _UNIONES or u == "JOIN":
            k = 0
            while pal(k) in _UNIONES:
                k += 1
            if pal(k) == "JOIN":
                return " ".join(palabras[i:i + k + 1]), k + 1
            return None
        if u == "UNION":
            return ("UNION ALL", 2) if pal(1) == "ALL" else ("UNION", 1)
        if u in ("INTERSECT", "EXCEPT"):
            return u, 1
        if u == "INSERT":
            if pal(1) == "INTO":
                return "INSERT INTO", 2
            if pal(1) == "OR" and pal(3) == "INTO":
                return f"INSERT OR {pal(2)} INTO", 4
            return None
        if u == "REPLACE" and pal(1) == "INTO" and m.vacio:
            return "REPLACE INTO", 2
        if u == "DELETE" and pal(1) == "FROM":
            return "DELETE FROM", 2
        if u == "ON":
            if pal(1) == "CONFLICT":
                return "ON CONFLICT", 2
            if pal(1) == "DUPLICATE":
                return "ON DUPLICATE KEY UPDATE", 4
            if m.clausula.endswith("JOIN"):
                return "ON", 1
            return None
        if u == "WITH" and m.vacio:
            return ("WITH RECURSIVE", 2) if pal(1) == "RECURSIVE" else ("WITH", 1)
        if u == "UPDATE" and m.vacio:
            return "UPDATE", 1
        if u == "SET" and self.verbo in ("UPDATE", "INSERT", "WITH") and prev != "DO" or (u == "SET" and prev == "UPDATE"):
            return "SET", 1
        if u == "VALUES" and (self.verbo in ("INSERT", "REPLACE") or m.vacio):
            return "VALUES", 1
        if u == "FROM" and prev in ("DISTINCT",):
            return None
        if u in ("SELECT", "FROM", "WHERE", "HAVING", "LIMIT", "OFFSET", "RETURNING", "WINDOW"):
            if u in ("LIMIT", "OFFSET") and self.verbo not in ("SELECT", "WITH", "DELETE", "UPDATE", "VALUES"):
                return None
            return u, 1
        return None

    # ── el recorrido ────────────────────────────────────────────────────────
    def formatear(self, todas: list[_Ficha]) -> str:
        palabras = [f.valor.upper() if f.tipo == "palabra" else f.valor for f in todas]
        disparador = False
        i = 0
        while i < len(todas):
            f = todas[i]
            m = self.marcos[-1]
            u = palabras[i]
            if f.tipo in ("linea", "bloque"):
                # Un comentario no cuenta como contenido: tras él, WITH o UPDATE siguen abriendo.
                vacio = m.vacio
                if f.tipo == "linea":
                    self.escribir(f.valor.rstrip(), cuenta=False)
                    self.nueva(self.sangria())
                elif "\n" in f.valor:
                    col = self.sangria()
                    self.nueva(col)
                    self.escribir(f.valor, cuenta=False)
                    self.nueva(col)
                else:
                    self.escribir(f.valor, self.ant is not None, cuenta=False)
                m.vacio = vacio
                i += 1
                continue
            if not self.verbo and f.tipo == "palabra":
                self.verbo = u
                disparador = u == "CREATE" and "TRIGGER" in palabras[i + 1:i + 3]
            if f.tipo == "palabra" and m.tipo in ("raiz", "sub", "bloque"):
                hecho = self.palabra_de_clausula(palabras, i, m)
                if hecho:
                    i += hecho
                    continue
            if f.tipo == "palabra":
                if self.palabra_especial(f, u, m, disparador, palabras, i, todas):
                    i += 1
                    continue
            if f.tipo == "signo":
                if self.signo(f, palabras, i, m):
                    i += 1
                    continue
            texto = self.mayusculas(f, i, todas) if f.tipo == "palabra" else f.valor
            unario = f.valor in ("-", "+") and (self.ant is None or self.ant.tipo == "signo" and self.ant.valor != ")"
                                                or self.ant.tipo == "palabra" and self.ant.valor.upper() in PALABRAS)
            self.escribir(texto, self.espacio_antes(f))
            self.pegar = unario or f.valor in ("(", ".", "::")
            self.ant = f
            i += 1
        if self.linea.strip():
            self.lineas.append(self.linea.rstrip())
        while self.lineas and not self.lineas[-1].strip():
            self.lineas.pop()
        return "\n".join(self.lineas)

    def palabra_de_clausula(self, palabras, i, m: _Marco) -> int:
        hallada = self.clausula(palabras, i, m)
        if hallada is None:
            if palabras[i] in ("AND", "OR") and m.clausula in ("WHERE", "HAVING", "ON"):
                if m.entre and palabras[i] == "AND":
                    m.entre = False
                    return 0
                self.nueva(m.col_clausula + max(0, len(m.clausula) - len(palabras[i])))
                self.escribir(palabras[i], cuenta=False)
                self.ant = _Ficha("palabra", palabras[i], 0, False)
                return 1
            return 0
        nombre, k = hallada
        if nombre == "ON":
            self.nueva(m.base + self.ancho)
        else:
            self.nueva(m.base)
        m.col_clausula = self.escribir(nombre, cuenta=False)
        m.clausula, m.col_items, m.esperando, m.entre = nombre, None, True, False
        self.ant = _Ficha("palabra", nombre.split()[-1], 0, False)
        if nombre in ("UNION", "UNION ALL", "INTERSECT", "EXCEPT"):
            m.esperando = False
        return k

    def palabra_especial(self, f, u, m: _Marco, disparador, palabras, i, todas) -> bool:
        if u == "BETWEEN":
            m.entre = True
            return False
        if u == "CASE":
            col = self.escribir("CASE", self.espacio_antes(f))
            self.marcos.append(_Marco("case", col + self.ancho, col))
            self.ant = f
            return True
        if u in ("WHEN", "ELSE") and m.tipo == "case":
            self.nueva(m.base)
            self.escribir(u)
            self.ant = f
            return True
        if u == "END" and m.tipo in ("case", "bloque"):
            self.marcos.pop()
            self.nueva(m.cierre)
            self.escribir("END")
            self.ant = f
            return True
        if u == "BEGIN" and disparador and m.tipo == "raiz":
            self.nueva(m.base)
            self.escribir("BEGIN")
            self.marcos.append(_Marco("bloque", m.base + self.ancho, m.base))
            self.nueva(m.base + self.ancho)
            self.ant = f
            return True
        return False

    def signo(self, f, palabras, i, m: _Marco) -> bool:
        v = f.valor
        if v == "(":
            sig = palabras[i + 1] if i + 1 < len(palabras) else ""
            ind = self.sangria()
            if sig in ("SELECT", "WITH", "VALUES"):
                self.escribir("(", self.espacio_antes(f))
                self.marcos.append(_Marco("sub", ind + self.ancho, ind))
                self.ant = f
                self.pegar = True
                return True
            if self.verbo == "CREATE" and m.tipo == "raiz" and "TABLE" in palabras[:i] \
                    and not m.extra.get("def") and "AS" not in palabras[:i]:
                m.extra["def"] = True
                self.escribir("(", True)
                self.marcos.append(_Marco("def", ind + self.ancho, ind))
                self.nueva(ind + self.ancho)
                self.ant = f
                return True
            self.escribir("(", self.espacio_antes(f))
            self.marcos.append(_Marco("linea", m.base, -1))
            self.ant = f
            self.pegar = True
            return True
        if v == ")":
            if len(self.marcos) > 1 and self.marcos[-1].tipo in ("sub", "def", "linea"):
                cerrado = self.marcos.pop()
                if cerrado.tipo in ("sub", "def"):
                    self.nueva(cerrado.cierre)
                    self.escribir(")", False)
                    self.ant = f
                    return True
            self.escribir(")", False)
            self.ant = f
            return True
        if v == ",":
            self.escribir(",", False)
            self.ant = f
            if m.tipo == "def":
                self.nueva(m.base)
            elif m.tipo in ("raiz", "sub", "bloque") and m.clausula in _COMA_PARTE:
                if m.clausula.startswith("WITH"):
                    self.nueva(m.base)
                else:
                    self.nueva(m.col_items if m.col_items is not None else m.base + self.ancho)
            return True
        if v == ";":
            self.escribir(";", False)
            self.ant = f
            if m.tipo == "bloque":
                self.nueva(m.base)
                m.clausula = ""
                m.vacio = True
                return True
            if self.linea.strip():
                self.lineas.append(self.linea.rstrip())
            self.lineas.append("")
            self.linea = ""
            self.marcos = [_Marco("raiz", 0, 0)]
            self.verbo = ""
            self.ant = None
            return True
        return False


def _iguales(a: list[_Ficha], b: list[_Ficha]) -> bool:
    if len(a) != len(b):
        return False
    for x, y in zip(a, b):
        if x.tipo != y.tipo:
            return False
        if x.tipo == "palabra":
            if x.valor.upper() != y.valor.upper():
                return False
        elif x.tipo == "linea":
            if x.valor.rstrip() != y.valor.rstrip():
                return False
        elif x.valor != y.valor:
            return False
    return True


def formatear(texto: str, sangria: int = 4, nombres: set[str] | None = None) -> str:
    """El SQL con forma. `nombres` (en minúsculas): tablas y columnas que no se pasan a
    mayúsculas aunque coincidan con una palabra clave. Nunca cambia lo que se ejecuta."""
    originales = fichas(texto)
    if not originales:
        return texto
    try:
        salida = _Formateador(sangria, nombres or set()).formatear(originales)
    except Exception:       # una forma rara de escribir no puede romper el editor
        return texto
    if not _iguales(originales, fichas(salida)):
        return texto
    return salida + ("\n" if texto.endswith("\n") else "")

