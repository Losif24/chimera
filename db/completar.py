"""
completar.py — qué proponer bajo el cursor del editor SQL, según dónde está.

Tras FROM o JOIN, tablas; tras «alias.», las columnas de esa tabla; en SELECT,
WHERE u ON, las columnas de las tablas de ESA sentencia (con su alias); tras
JOIN … ON, las condiciones que dicen las claves foráneas. Sin analizador: las
fichas de `formato.py` y unas cuantas reglas.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from . import formato
from .sql import dividir, sin_comillas

_SIMPLE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*$")
_MAXIMO = 40

_CLAVE_TABLA = {"FROM", "JOIN", "INTO", "UPDATE", "TABLE", "REFERENCES", "DESCRIBE"}
_CLAVE_COLUMNA = {"SELECT", "WHERE", "AND", "OR", "BY", "SET", "HAVING", "ON", "NOT", "WHEN", "THEN",
                  "ELSE", "DISTINCT", "RETURNING", "CASE", "BETWEEN", "LIKE", "IN", "IS"}
_DESPUES_DE_TABLA = {"WHERE", "JOIN", "LEFT", "RIGHT", "INNER", "FULL", "CROSS", "NATURAL", "ON", "GROUP",
                     "ORDER", "LIMIT", "HAVING", "UNION", "SET", "USING", "VALUES", "OFFSET", "WINDOW",
                     "RETURNING", "EXCEPT", "INTERSECT", "OUTER", "DEFAULT", "SELECT"}

_INICIO = ["SELECT", "INSERT INTO", "UPDATE", "DELETE FROM", "WITH", "CREATE TABLE", "CREATE INDEX",
           "CREATE VIEW", "ALTER TABLE", "DROP TABLE", "BEGIN", "COMMIT", "ROLLBACK", "EXPLAIN"]
_PALABRAS = ["SELECT", "FROM", "WHERE", "AND", "OR", "NOT", "NULL", "IS NULL", "IS NOT NULL", "LIKE", "IN",
             "BETWEEN", "EXISTS", "DISTINCT", "AS", "CASE", "WHEN", "THEN", "ELSE", "END", "JOIN",
             "LEFT JOIN", "INNER JOIN", "RIGHT JOIN", "FULL JOIN", "CROSS JOIN", "ON", "USING",
             "GROUP BY", "ORDER BY", "HAVING", "LIMIT", "OFFSET", "ASC", "DESC", "UNION", "UNION ALL",
             "INTERSECT", "EXCEPT", "VALUES", "SET", "RETURNING", "DEFAULT", "PRIMARY KEY",
             "FOREIGN KEY", "REFERENCES", "UNIQUE", "CHECK", "INDEX", "NOT NULL", "ON CONFLICT",
             "DO NOTHING", "DO UPDATE SET", "OVER", "PARTITION BY", "TRUE", "FALSE"] + _INICIO
_FUNCIONES = {
    "comun": ["COUNT", "SUM", "AVG", "MIN", "MAX", "COALESCE", "NULLIF", "ABS", "ROUND", "LENGTH",
              "LOWER", "UPPER", "TRIM", "SUBSTR", "REPLACE", "CAST", "ROW_NUMBER", "RANK",
              "DENSE_RANK", "LAG", "LEAD", "FIRST_VALUE", "LAST_VALUE", "NTILE"],
    "sqlite": ["IFNULL", "IIF", "GROUP_CONCAT", "STRFTIME", "DATE", "TIME", "DATETIME", "JULIANDAY",
               "UNIXEPOCH", "PRINTF", "INSTR", "TYPEOF", "JSON_EXTRACT", "JSON_OBJECT", "JSON_ARRAY",
               "RANDOM", "HEX", "QUOTE", "TOTAL"],
    "postgres": ["NOW", "DATE_TRUNC", "DATE_PART", "EXTRACT", "TO_CHAR", "TO_DATE", "TO_TIMESTAMP",
                 "AGE", "STRING_AGG", "ARRAY_AGG", "JSON_AGG", "JSONB_AGG", "JSONB_BUILD_OBJECT",
                 "JSON_BUILD_OBJECT", "GENERATE_SERIES", "UNNEST", "CONCAT", "CONCAT_WS",
                 "SPLIT_PART", "REGEXP_REPLACE", "GREATEST", "LEAST", "GEN_RANDOM_UUID",
                 "CURRENT_DATE", "CURRENT_TIMESTAMP", "PG_SIZE_PRETTY", "PG_TOTAL_RELATION_SIZE"],
    "mysql": ["IFNULL", "IF", "NOW", "CURDATE", "DATE_FORMAT", "DATEDIFF", "DATE_ADD", "DATE_SUB",
              "GROUP_CONCAT", "CONCAT", "CONCAT_WS", "JSON_EXTRACT", "JSON_OBJECT", "UUID",
              "GREATEST", "LEAST", "UNIX_TIMESTAMP", "FROM_UNIXTIME"],
}
_PLANTILLAS = [
    ("sel*", "SELECT * FROM tabla", "SELECT *\nFROM ${tabla}\nLIMIT 100;"),
    ("selc", "SELECT count(*) …", "SELECT count(*)\nFROM ${tabla};"),
    ("ins", "INSERT INTO … VALUES", "INSERT INTO ${tabla} (${columnas})\nVALUES (${valores});"),
    ("upd", "UPDATE … SET … WHERE", "UPDATE ${tabla}\nSET ${columna} = \nWHERE ;"),
    ("del", "DELETE FROM … WHERE", "DELETE FROM ${tabla}\nWHERE ;"),
    ("ct", "CREATE TABLE …", "CREATE TABLE nueva (\n    id INTEGER PRIMARY KEY,\n    nombre TEXT NOT NULL\n);"),
    ("cte", "WITH … AS ( … )", "WITH datos AS (\n    SELECT *\n    FROM ${tabla}\n)\nSELECT *\nFROM datos;"),
    ("grp", "GROUP BY con count", "SELECT ${columna}, count(*) AS cuantas\nFROM ${tabla}\nGROUP BY ${columna}\nORDER BY cuantas DESC;"),
    ("tx", "BEGIN … COMMIT", "BEGIN;\n\nCOMMIT;"),
]


@dataclass
class _Tabla:
    nombre: str
    tipo: str
    esquema: str
    columnas: list[dict]
    foraneas: list[dict]


class Catalogo:
    """Las tablas de un esquema (ver `Esquema.a_dict`), preparadas para buscar rápido."""

    def __init__(self, esquema: dict):
        self.motor = esquema.get("motor", "sqlite")
        self.tablas: dict[str, _Tabla] = {}
        for t in esquema.get("tablas", []):
            tabla = _Tabla(t["nombre"], t.get("tipo", "tabla"), t.get("esquema", ""),
                           t.get("columnas", []), t.get("claves_foraneas", []))
            self.tablas.setdefault(t["nombre"].lower(), tabla)
        self.esquemas = sorted({t.esquema for t in self.tablas.values() if t.esquema})

    def tabla(self, nombre: str) -> _Tabla | None:
        return self.tablas.get(sin_comillas(nombre).lower())

    def nombre(self, texto: str) -> str:
        """Con comillas sólo si hace falta (en PostgreSQL, también con mayúsculas)."""
        simple = _SIMPLE.match(texto) and texto.upper() not in formato.PALABRAS
        if self.motor == "postgres" and texto != texto.lower():
            simple = False
        if simple:
            return texto
        c = "`" if self.motor == "mysql" else '"'
        return c + texto.replace(c, c * 2) + c


def _referencias(fichas: list) -> dict[str, str]:
    """alias o nombre (en minúsculas) → tabla, de lo que hay tras FROM, JOIN, UPDATE, INTO."""
    out: dict[str, str] = {}
    n = len(fichas)
    i = 0
    en_from = False
    while i < n:
        f = fichas[i]
        u = f.valor.upper() if f.tipo == "palabra" else f.valor
        toca = u in ("JOIN", "UPDATE", "INTO") or (u == "FROM") or (en_from and u == ",")
        if u == "FROM":
            en_from = True
        elif f.tipo == "palabra" and u in _DESPUES_DE_TABLA and u != "JOIN":
            en_from = False
        if not toca or i + 1 >= n:
            i += 1
            continue
        j = i + 1
        if fichas[j].tipo not in ("palabra", "nombre") or fichas[j].valor.upper() in _DESPUES_DE_TABLA:
            i += 1
            continue
        nombre = sin_comillas(fichas[j].valor)
        while j + 2 < n and fichas[j + 1].valor == "." and fichas[j + 2].tipo in ("palabra", "nombre"):
            j += 2
            nombre = sin_comillas(fichas[j].valor)
        out[nombre.lower()] = nombre
        k = j + 1
        if k < n and fichas[k].tipo == "palabra" and fichas[k].valor.upper() == "AS":
            k += 1
        if k < n and fichas[k].tipo in ("palabra", "nombre") and fichas[k].valor.upper() not in _DESPUES_DE_TABLA \
                and fichas[k].valor.upper() not in formato.PALABRAS:
            out[sin_comillas(fichas[k].valor).lower()] = nombre
        i = j + 1
    return out


def _contexto(antes: list) -> tuple[str, str]:
    """(qué toca: tabla · columna · inicio · lista_insert, la palabra clave que lo decide)."""
    nivel = 0
    for k in range(len(antes) - 1, -1, -1):
        f = antes[k]
        if f.tipo == "signo":
            if f.valor == ")":
                nivel += 1
            elif f.valor == "(":
                if nivel == 0:
                    # «INSERT INTO t (» → columnas de t.
                    if k >= 2 and antes[k - 2].valor.upper() == "INTO":
                        return "lista_insert", antes[k - 1].valor
                    if k >= 1 and antes[k - 1].tipo == "palabra" and antes[k - 1].valor.upper() == "VALUES":
                        return "valores", ""
                    continue
                nivel -= 1
            continue
        if nivel > 0 or f.tipo != "palabra":
            continue
        u = f.valor.upper()
        if u in _CLAVE_TABLA:
            # «FROM t, |» también pide tablas; «FROM t |» ya pide alias o cláusula.
            despues = antes[k + 1:]
            if not despues or (despues[-1].valor == "," and u == "FROM"):
                return "tabla", u
            return "tras_tabla", u
        if u in _CLAVE_COLUMNA:
            return "columna", u
        if u in ("VALUES",):
            return "valores", u
    return "inicio", ""


def completar(texto: str, posicion: int, catalogo: Catalogo | None, forzado: bool = False) -> dict:
    """{lista: [{texto, insertar, tipo, detalle}], largo}: lo que se propone y cuántos
    caracteres antes del cursor se sustituyen."""
    posicion = max(0, min(posicion, len(texto)))
    m = re.search(r'(?:([A-Za-z_][A-Za-z0-9_$]*|"[^"]*"|`[^`]*`)\.)?("?[A-Za-z_À-￿][\w$]*|"?)$',
                  texto[max(0, posicion - 200):posicion])
    prefijo = m.group(2) if m else ""
    calificador = sin_comillas(m.group(1)) if m and m.group(1) else ""
    if not forzado and not calificador and len(prefijo.lstrip('"')) < 1:
        return {"lista": [], "largo": 0}
    buscado = prefijo.lstrip('"').lower()

    # La sentencia del cursor: desde el `;` anterior hasta el siguiente.
    inicio = 0
    for s in dividir(texto):
        if s.inicio <= posicion <= s.fin and s.fin > s.inicio:
            inicio = s.inicio
            break
        if s.fin <= posicion:
            inicio = s.fin
    fin = texto.find(";", posicion)
    sentencia = texto[inicio:fin if fin != -1 else len(texto)]
    todas = [f for f in formato.fichas(sentencia) if f.tipo not in ("linea", "bloque")]
    corte = posicion - inicio - len(prefijo) - (len(m.group(1)) + 1 if m and m.group(1) else 0)
    antes = [f for f in todas if f.inicio < corte]
    refs = _referencias(todas)
    motor = catalogo.motor if catalogo else "sqlite"
    salida: list[tuple[int, dict]] = []
    vistos: set[str] = set()

    def poner(rango: int, texto_: str, tipo: str, detalle: str = "", insertar: str | None = None):
        clave = (insertar or texto_).lower()
        if clave in vistos:
            return
        t = texto_.lower()
        if buscado:
            if t.startswith(buscado):
                pass
            elif len(buscado) >= 2 and buscado in t:
                rango += 50
            else:
                return
            if t == buscado and insertar is None:
                return
        vistos.add(clave)
        salida.append((rango, {"texto": texto_, "insertar": insertar if insertar is not None else texto_,
                               "tipo": tipo, "detalle": detalle}))

    def columnas_de(tabla: _Tabla, rango: int, alias: str = ""):
        for c in tabla.columnas:
            detalle = (c.get("tipo") or "").lower()
            if c.get("pk"):
                detalle = ("clave · " + detalle).strip(" ·")
            elif not c.get("nula", True):
                detalle = (detalle + " · obligatoria").strip(" ·")
            nombre = catalogo.nombre(c["nombre"])
            poner(rango, c["nombre"], "columna", detalle, (alias + "." if alias else "") + nombre)

    def palabra(p: str) -> str:
        return p.lower() if buscado and prefijo.lstrip('"').islower() else p

    if catalogo is None:
        for p in _PALABRAS:
            poner(30, p, "palabra", insertar=palabra(p))
        return _final(salida, prefijo, m)

    # «x.»: columnas de la tabla (o del alias); o tablas de un esquema de PostgreSQL.
    if calificador:
        tabla = catalogo.tabla(refs.get(calificador.lower(), calificador))
        if tabla:
            columnas_de(tabla, 0)
            poner(5, "*", "columna", "todas las columnas")
        elif calificador in catalogo.esquemas:
            for t in catalogo.tablas.values():
                if t.esquema == calificador:
                    poner(0, t.nombre, "vista" if t.tipo == "vista" else "tabla", t.esquema,
                          catalogo.nombre(t.nombre))
        return _final(salida, prefijo, m)

    que, clave = _contexto(antes)
    usadas = [catalogo.tabla(t) for t in dict.fromkeys(refs.values())]
    usadas = [t for t in usadas if t]
    alias_de = {}
    for a, t in refs.items():
        if a != t.lower():
            alias_de.setdefault(t.lower(), a)

    if que == "tabla":
        for t in sorted(catalogo.tablas.values(), key=lambda t: t.nombre.lower()):
            detalle = ("vista" if t.tipo == "vista" else "tabla") + f" · {len(t.columnas)} col."
            if t.esquema and motor == "postgres" and t.esquema != "public":
                detalle = t.esquema + " · " + detalle
            poner(0, t.nombre, "vista" if t.tipo == "vista" else "tabla", detalle, catalogo.nombre(t.nombre))
        if motor == "postgres":
            for e in catalogo.esquemas:
                poner(20, e, "esquema", "esquema", catalogo.nombre(e) + ".")
    elif que == "tras_tabla" and clave == "JOIN" or (que == "columna" and clave == "ON" and usadas):
        # JOIN t |  o  JOIN t ON |: la condición que dicen las claves foráneas.
        for cond in _condiciones(usadas, alias_de, catalogo):
            poner(0, cond, "union", "por la clave foránea")
        if que == "columna":
            for t in usadas:
                columnas_de(t, 10, alias_de.get(t.nombre.lower(), t.nombre if len(usadas) > 1 else ""))
        else:
            for p in ("ON", "AS", "USING", "WHERE", "LEFT JOIN", "INNER JOIN"):
                poner(20, p, "palabra", insertar=palabra(p))
    elif que == "lista_insert":
        tabla = catalogo.tabla(clave)
        if tabla:
            libres = [c for c in tabla.columnas if not c.get("generada")]
            todas_txt = ", ".join(catalogo.nombre(c["nombre"]) for c in libres)
            if not buscado and libres:
                poner(0, "todas las columnas", "plantilla", f"{len(libres)} columnas", todas_txt)
            columnas_de(tabla, 5)
    elif que == "columna" or que == "valores":
        varias = len(usadas) > 1
        for t in usadas:
            columnas_de(t, 0, alias_de.get(t.nombre.lower(), t.nombre) if varias else "")
        if clave == "SELECT" and usadas and not buscado:
            lista = ", ".join(
                ((alias_de.get(t.nombre.lower(), t.nombre) + ".") if varias else "") + catalogo.nombre(c["nombre"])
                for t in usadas for c in t.columnas)
            poner(1, "todas las columnas, una a una", "plantilla", "", lista)
        for f in _FUNCIONES["comun"] + _FUNCIONES.get(motor, []):
            poner(20, f + "()", "funcion", "función", palabra(f) + "(")
        for p in _PALABRAS:
            poner(30, p, "palabra", insertar=palabra(p))
        if not usadas:
            # Aún no hay FROM: todas las columnas conocidas, con su tabla al lado.
            for t in catalogo.tablas.values():
                for c in t.columnas:
                    poner(25, c["nombre"], "columna", t.nombre, catalogo.nombre(c["nombre"]))
    elif que == "tras_tabla":
        for p in ("WHERE", "AS", "JOIN", "LEFT JOIN", "INNER JOIN", "GROUP BY", "ORDER BY", "LIMIT", "SET",
                  "VALUES", "ON CONFLICT", "RETURNING", "(" if clave == "INTO" else ""):
            if p:
                poner(0, p, "palabra", insertar=palabra(p))
    else:
        primera = next(iter(sorted(catalogo.tablas)), "")
        for atajo, texto_, cuerpo in _PLANTILLAS:
            if not buscado or atajo.startswith(buscado) or texto_.lower().startswith(buscado):
                tabla = catalogo.tablas.get(primera) if primera else None
                rel = cuerpo.replace("${tabla}", catalogo.nombre(tabla.nombre) if tabla else "tabla")
                cols = [c for c in (tabla.columnas if tabla else []) if not c.get("generada")]
                rel = rel.replace("${columnas}", ", ".join(catalogo.nombre(c["nombre"]) for c in cols) or "columna")
                rel = rel.replace("${valores}", ", ".join("?" if motor == "sqlite" else "NULL" for _ in cols) or "")
                rel = rel.replace("${columna}", catalogo.nombre(cols[0]["nombre"]) if cols else "columna")
                salida.append((10, {"texto": texto_, "insertar": rel, "tipo": "plantilla", "detalle": atajo}))
        for p in _INICIO:
            poner(0, p, "palabra", insertar=palabra(p))
        for p in _PALABRAS:
            poner(30, p, "palabra", insertar=palabra(p))
    return _final(salida, prefijo, m)


def _condiciones(usadas: list[_Tabla], alias_de: dict, catalogo: Catalogo) -> list[str]:
    """«a.x = b.y» por cada clave foránea entre la última tabla unida y las anteriores."""
    if len(usadas) < 2:
        return []
    nueva = usadas[-1]
    out = []

    def nom(t):
        return alias_de.get(t.nombre.lower(), catalogo.nombre(t.nombre))

    for vieja in usadas[:-1]:
        for desde, hacia in ((nueva, vieja), (vieja, nueva)):
            for fk in desde.foraneas:
                if fk.get("tabla", "").lower() != hacia.nombre.lower():
                    continue
                partes = [f"{nom(desde)}.{catalogo.nombre(c)} = {nom(hacia)}.{catalogo.nombre(a)}"
                          for c, a in zip(fk.get("columnas", []), fk.get("a_columnas", []))]
                if partes:
                    out.append(" AND ".join(partes))
    return out


def _final(salida: list[tuple[int, dict]], prefijo: str, m) -> dict:
    salida.sort(key=lambda par: par[0])
    return {"lista": [d for _, d in salida[:_MAXIMO]], "largo": len(prefijo)}
