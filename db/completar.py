"""
completar.py — qué proponer bajo el cursor del editor SQL, según dónde está.

Tras FROM o JOIN, tablas (tras JOIN, primero las que se unen por clave foránea,
con su ON ya escrito); tras «alias.», las columnas de esa tabla, de un WITH o de
una subconsulta; en SELECT, WHERE u ON, las columnas que se ven desde el cursor;
tras ORDER BY, ASC o DESC; en CREATE TABLE y ALTER TABLE, los tipos y las
restricciones del motor; en DROP y PRAGMA, lo suyo. Casa por el principio, por
iniciales («fc» → fecha_creacion) o por letras en orden, y sube lo que más se
elige. Sin analizador: las fichas de `formato.py` y unas cuantas reglas.
"""
from __future__ import annotations

import bisect
import html
import json
import math
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import formato
from .sql import dividir, sin_comillas

_SIMPLE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*$")
_MAXIMO = 40
_USOS_MAXIMO = 400

_CLAVE_TABLA = {"FROM", "JOIN", "INTO", "UPDATE", "TABLE", "REFERENCES", "DESCRIBE"}
_CLAVE_COLUMNA = {"SELECT", "WHERE", "AND", "OR", "BY", "SET", "HAVING", "ON", "NOT", "WHEN", "THEN",
                  "ELSE", "DISTINCT", "RETURNING", "CASE", "BETWEEN", "LIKE", "IN", "IS"}
_DESPUES_DE_TABLA = {"WHERE", "JOIN", "LEFT", "RIGHT", "INNER", "FULL", "CROSS", "NATURAL", "ON", "GROUP",
                     "ORDER", "LIMIT", "HAVING", "UNION", "SET", "USING", "VALUES", "OFFSET", "WINDOW",
                     "RETURNING", "EXCEPT", "INTERSECT", "OUTER", "DEFAULT", "SELECT"}
# Dónde acaba la lista de un SELECT.
_FIN_LISTA = {"FROM", "INTO", "WHERE", "GROUP", "HAVING", "WINDOW", "ORDER", "LIMIT", "UNION", "INTERSECT",
              "EXCEPT"}

_INICIO = ["SELECT", "INSERT INTO", "UPDATE", "DELETE FROM", "WITH", "CREATE TABLE", "CREATE INDEX",
           "CREATE VIEW", "ALTER TABLE", "DROP TABLE", "BEGIN", "COMMIT", "ROLLBACK", "EXPLAIN"]
_INICIO_MOTOR = {"sqlite": ["PRAGMA", "VACUUM", "ANALYZE"],
                 "postgres": ["TRUNCATE", "VACUUM", "ANALYZE", "SHOW"],
                 "mysql": ["SHOW TABLES", "SHOW CREATE TABLE", "DESCRIBE", "TRUNCATE TABLE"]}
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
# Qué pide cada función y qué hace: la ayuda de la lista y la que sale al abrir su
# paréntesis. «motor:NOMBRE» manda sobre «NOMBRE» donde un motor la tiene distinta.
_FIRMAS = {
    "COUNT": (["expresión | *"], "Cuántas filas; con una expresión, sin contar sus NULL."),
    "SUM": (["expresión"], "La suma (NULL si no hay filas)."),
    "AVG": (["expresión"], "La media, sin contar los NULL."),
    "MIN": (["expresión"], "El menor valor."),
    "MAX": (["expresión"], "El mayor valor."),
    "COALESCE": (["valor", "valor…"], "El primero que no sea NULL."),
    "NULLIF": (["a", "b"], "NULL si a = b; si no, a."),
    "ABS": (["número"], "El número sin signo."),
    "ROUND": (["número", "[decimales]"], "Redondeado a esos decimales (sin ellos, a entero)."),
    "LENGTH": (["texto"], "Cuántos caracteres tiene."),
    "mysql:LENGTH": (["texto"], "Cuántos bytes ocupa (los caracteres: CHAR_LENGTH)."),
    "LOWER": (["texto"], "En minúsculas."),
    "UPPER": (["texto"], "En mayúsculas."),
    "TRIM": (["texto"], "Sin espacios al principio ni al final."),
    "SUBSTR": (["texto", "desde", "[cuántos]"], "Un trozo del texto; la primera letra es la 1."),
    "REPLACE": (["texto", "busca", "pon"], "Cambia cada vez que aparece."),
    "CAST": (["valor AS tipo"], "Lo convierte a otro tipo."),
    "ROW_NUMBER": ([], "Número de fila en su ventana: 1, 2, 3… (con OVER)."),
    "RANK": ([], "Puesto, con huecos tras los empates (con OVER)."),
    "DENSE_RANK": ([], "Puesto, sin huecos tras los empates (con OVER)."),
    "LAG": (["expresión", "[filas]", "[si_no_hay]"], "El valor de una fila anterior (con OVER)."),
    "LEAD": (["expresión", "[filas]", "[si_no_hay]"], "El valor de una fila siguiente (con OVER)."),
    "FIRST_VALUE": (["expresión"], "El primero de la ventana (con OVER)."),
    "LAST_VALUE": (["expresión"], "El último de la ventana (con OVER)."),
    "NTILE": (["grupos"], "Reparte las filas en n grupos iguales (con OVER)."),
    "IFNULL": (["valor", "si_es_null"], "El valor, o el segundo si es NULL."),
    "IIF": (["condición", "si_sí", "si_no"], "Uno u otro según la condición."),
    "IF": (["condición", "si_sí", "si_no"], "Uno u otro según la condición."),
    "GROUP_CONCAT": (["expresión", "[separador]"], "Junta los valores del grupo en un texto (con comas)."),
    "mysql:GROUP_CONCAT": (["expresión [SEPARATOR ',']"], "Junta los valores del grupo en un texto."),
    "STRFTIME": (["formato", "fecha", "[modificador…]"], "La fecha con formato: '%d/%m/%Y', '%H:%M'…"),
    "DATE": (["fecha", "[modificador…]"], "La fecha AAAA-MM-DD; 'now', 'localtime', '+1 day'…"),
    "TIME": (["fecha", "[modificador…]"], "La hora HH:MM:SS."),
    "DATETIME": (["fecha", "[modificador…]"], "Fecha y hora AAAA-MM-DD HH:MM:SS."),
    "JULIANDAY": (["fecha"], "Días julianos: restando dos, los días entre fechas."),
    "UNIXEPOCH": (["fecha", "[modificador…]"], "Segundos desde 1970."),
    "PRINTF": (["formato", "valor…"], "Texto con formato: '%.2f', '%05d'…"),
    "INSTR": (["texto", "busca"], "Dónde aparece (0 si no está)."),
    "TYPEOF": (["valor"], "Qué guarda: integer, real, text, blob o null."),
    "JSON_EXTRACT": (["json", "ruta…"], "Un valor de un JSON: '$.cliente.nombre'."),
    "JSON_OBJECT": (["clave", "valor…"], "Un objeto JSON con esos pares."),
    "JSON_ARRAY": (["valor…"], "Una lista JSON."),
    "RANDOM": ([], "Un entero al azar."),
    "HEX": (["valor"], "En hexadecimal."),
    "QUOTE": (["valor"], "Escrito como un literal SQL."),
    "TOTAL": (["expresión"], "Como SUM, pero 0.0 si no hay filas."),
    "NOW": ([], "La fecha y la hora de ahora."),
    "postgres:NOW": ([], "La fecha y la hora en que empezó la transacción."),
    "DATE_TRUNC": (["'unidad'", "fecha"], "Recortada a la unidad: 'day', 'month', 'hour'…"),
    "DATE_PART": (["'campo'", "fecha"], "Un campo de la fecha: 'year', 'month', 'dow'…"),
    "EXTRACT": (["campo FROM fecha"], "Un campo de la fecha: YEAR, MONTH, DOW, EPOCH…"),
    "TO_CHAR": (["valor", "'formato'"], "Fecha o número a texto: 'DD/MM/YYYY', 'FM999G990D00'…"),
    "TO_DATE": (["texto", "'formato'"], "De texto a fecha."),
    "TO_TIMESTAMP": (["texto | segundos", "['formato']"], "De texto, o de segundos Unix, a fecha y hora."),
    "AGE": (["fecha", "[desde]"], "El tiempo entre dos fechas (o hasta hoy)."),
    "STRING_AGG": (["expresión", "separador"], "Junta los textos del grupo."),
    "ARRAY_AGG": (["expresión"], "Junta los valores del grupo en una lista."),
    "JSON_AGG": (["expresión"], "Junta los valores del grupo en una lista JSON."),
    "JSONB_AGG": (["expresión"], "Junta los valores del grupo en una lista JSONB."),
    "JSON_BUILD_OBJECT": (["clave", "valor…"], "Un objeto JSON con esos pares."),
    "JSONB_BUILD_OBJECT": (["clave", "valor…"], "Un objeto JSONB con esos pares."),
    "GENERATE_SERIES": (["desde", "hasta", "[paso]"], "Una fila por cada valor (números o fechas)."),
    "UNNEST": (["lista"], "Una fila por cada elemento de la lista."),
    "CONCAT": (["valor…"], "Junta textos (se salta los NULL)."),
    "mysql:CONCAT": (["valor…"], "Junta textos (NULL si alguno es NULL)."),
    "CONCAT_WS": (["separador", "valor…"], "Junta textos con un separador entre ellos."),
    "SPLIT_PART": (["texto", "separador", "parte"], "El trozo n-ésimo (desde 1)."),
    "REGEXP_REPLACE": (["texto", "patrón", "pon", "['g']"], "Cambia lo que casa con una expresión regular."),
    "GREATEST": (["valor…"], "El mayor de la lista."),
    "LEAST": (["valor…"], "El menor de la lista."),
    "GEN_RANDOM_UUID": ([], "Un UUID al azar."),
    "CURRENT_DATE": ([], "La fecha de hoy."),
    "CURRENT_TIMESTAMP": ([], "La fecha y la hora de ahora."),
    "PG_SIZE_PRETTY": (["bytes"], "Bytes en algo legible: «12 MB»."),
    "PG_TOTAL_RELATION_SIZE": (["'tabla'"], "Lo que ocupa una tabla con sus índices, en bytes."),
    "CURDATE": ([], "La fecha de hoy."),
    "DATE_FORMAT": (["fecha", "'formato'"], "Fecha a texto: '%d/%m/%Y %H:%i'."),
    "DATEDIFF": (["fecha", "fecha"], "Días de la segunda a la primera."),
    "DATE_ADD": (["fecha", "INTERVAL n unidad"], "Le suma tiempo: INTERVAL 7 DAY."),
    "DATE_SUB": (["fecha", "INTERVAL n unidad"], "Le resta tiempo: INTERVAL 1 MONTH."),
    "UUID": ([], "Un UUID nuevo."),
    "UNIX_TIMESTAMP": (["[fecha]"], "Segundos desde 1970."),
    "FROM_UNIXTIME": (["segundos", "['formato']"], "De segundos Unix a fecha y hora."),
}
# Se escriben sin paréntesis: CURRENT_DATE() falla en PostgreSQL.
_SIN_PARENTESIS = {"CURRENT_DATE", "CURRENT_TIMESTAMP", "CURRENT_TIME"}
_AYUDA = {
    "SELECT": "Qué columnas o cálculos devolver.",
    "FROM": "De qué tablas.",
    "WHERE": "Qué filas: las que cumplen la condición.",
    "GROUP BY": "Una fila por cada grupo de valores iguales.",
    "HAVING": "Qué grupos: se filtra tras GROUP BY.",
    "ORDER BY": "En qué orden: ASC de menor a mayor, DESC al revés.",
    "LIMIT": "Cuántas filas como mucho.",
    "OFFSET": "Cuántas filas saltarse antes de empezar.",
    "JOIN": "Une otra tabla: sólo las filas que tienen pareja.",
    "INNER JOIN": "Une otra tabla: sólo las filas que tienen pareja.",
    "LEFT JOIN": "Une otra tabla: todas las de la izquierda, tengan pareja o no.",
    "RIGHT JOIN": "Une otra tabla: todas las de la derecha, tengan pareja o no.",
    "FULL JOIN": "Une otra tabla: todas las de los dos lados.",
    "CROSS JOIN": "Cada fila con cada fila (todas las combinaciones).",
    "UNION": "Suma dos resultados y quita las filas repetidas.",
    "UNION ALL": "Suma dos resultados tal cual, con repetidas (más rápido).",
    "INTERSECT": "Sólo las filas que están en los dos.",
    "EXCEPT": "Las del primero que no están en el segundo.",
    "DISTINCT": "Sin filas repetidas.",
    "EXISTS": "Verdadero si la subconsulta devuelve algo.",
    "IN": "Está en la lista o en la subconsulta.",
    "BETWEEN": "Entre dos valores, los dos incluidos.",
    "LIKE": "Se parece: % es cualquier texto, _ una sola letra.",
    "IS NULL": "No tiene valor.",
    "IS NOT NULL": "Tiene valor.",
    "CASE": "Elige un valor: CASE WHEN … THEN … ELSE … END.",
    "WITH": "Consultas con nombre para usar después (CTE).",
    "RETURNING": "Devuelve las filas que se tocaron.",
    "ON CONFLICT": "Qué hacer si la fila ya existe.",
    "OVER": "Calcula sobre una ventana de filas.",
    "PARTITION BY": "Dentro de la ventana, un grupo por cada valor.",
    "ASC": "De menor a mayor.",
    "DESC": "De mayor a menor.",
    "NULLS FIRST": "Los NULL, al principio.",
    "NULLS LAST": "Los NULL, al final.",
    "INSERT INTO": "Añade filas.",
    "UPDATE": "Cambia filas (con WHERE, sólo las que cumplen).",
    "DELETE FROM": "Borra filas (con WHERE, sólo las que cumplen).",
    "BEGIN": "Abre una transacción: nada es definitivo hasta COMMIT.",
    "COMMIT": "Hace definitivo lo cambiado.",
    "ROLLBACK": "Deshace lo cambiado desde BEGIN.",
    "EXPLAIN": "Cómo la haría la base, sin ejecutarla.",
    "PRAGMA": "Lee o cambia un ajuste de SQLite.",
    "VACUUM": "Rehace la base para que ocupe lo justo.",
    "ANALYZE": "Pone al día las estadísticas que usa el planificador.",
    "TRUNCATE": "Vacía la tabla entera de golpe.",
}
_TIPOS = {
    "sqlite": [("INTEGER", "entero (con PRIMARY KEY, el rowid)"), ("TEXT", "texto"),
               ("REAL", "número con decimales"), ("NUMERIC", "número exacto, fechas, sí/no"),
               ("BLOB", "bytes tal cual"), ("BOOLEAN", "se guarda como 0 o 1"),
               ("DATE", "fecha como texto AAAA-MM-DD"), ("DATETIME", "fecha y hora como texto")],
    "postgres": [("integer", "entero de 4 bytes"), ("bigint", "entero de 8 bytes"),
                 ("smallint", "entero de 2 bytes"), ("serial", "entero que se numera solo"),
                 ("bigserial", "bigint que se numera solo"), ("numeric(10, 2)", "decimal exacto: dígitos, decimales"),
                 ("real", "decimal de 4 bytes"), ("double precision", "decimal de 8 bytes"),
                 ("text", "texto sin límite"), ("varchar(255)", "texto con largo máximo"),
                 ("char(10)", "texto de largo fijo"), ("boolean", "verdadero o falso"), ("date", "fecha"),
                 ("time", "hora"), ("timestamp", "fecha y hora"), ("timestamptz", "fecha y hora con zona"),
                 ("interval", "una duración"), ("uuid", "identificador único"),
                 ("jsonb", "JSON binario (se puede indexar)"), ("json", "JSON como texto"), ("bytea", "bytes"),
                 ("inet", "dirección IP"), ("text[]", "lista de textos")],
    "mysql": [("INT", "entero de 4 bytes"), ("BIGINT", "entero de 8 bytes"), ("SMALLINT", "entero de 2 bytes"),
              ("TINYINT", "entero de 1 byte"), ("DECIMAL(10, 2)", "decimal exacto: dígitos, decimales"),
              ("DOUBLE", "decimal de 8 bytes"), ("FLOAT", "decimal de 4 bytes"),
              ("VARCHAR(255)", "texto con largo máximo"), ("CHAR(10)", "texto de largo fijo"),
              ("TEXT", "texto de hasta 64 KB"), ("MEDIUMTEXT", "texto de hasta 16 MB"),
              ("LONGTEXT", "texto de hasta 4 GB"), ("DATE", "fecha"), ("DATETIME", "fecha y hora"),
              ("TIMESTAMP", "fecha y hora (en la zona del servidor)"), ("TIME", "hora"), ("YEAR", "año"),
              ("BOOLEAN", "TINYINT(1): 0 o 1"), ("JSON", "JSON comprobado"), ("BLOB", "bytes, hasta 64 KB"),
              ("ENUM('a', 'b')", "uno de una lista de valores")],
}
_RESTRICCIONES = {
    "comun": [("PRIMARY KEY", "la clave primaria"), ("NOT NULL", "obligatoria"), ("UNIQUE", "sin repetidos"),
              ("DEFAULT", "el valor si no se da ninguno"), ("REFERENCES", "clave foránea a otra tabla"),
              ("CHECK (", "una condición que debe cumplir"), ("COLLATE", "cómo se comparan los textos")],
    "sqlite": [("AUTOINCREMENT", "no reutiliza los números borrados")],
    "postgres": [("GENERATED ALWAYS AS IDENTITY", "se numera sola"),
                 ("GENERATED ALWAYS AS (", "calculada a partir de otras columnas")],
    "mysql": [("AUTO_INCREMENT", "se numera sola"), ("UNSIGNED", "sin negativos")],
}
_RESTRICCIONES_TABLA = [("PRIMARY KEY (", "clave primaria de varias columnas"),
                        ("FOREIGN KEY (", "clave foránea: … REFERENCES tabla (columna)"),
                        ("UNIQUE (", "sin repetidos entre varias columnas"), ("CHECK (", "una condición"),
                        ("CONSTRAINT", "una restricción con nombre")]
_DEFECTOS = {
    "comun": [("NULL", "sin valor"), ("0", "cero"), ("''", "texto vacío"), ("TRUE", "verdadero"),
              ("FALSE", "falso")],
    "sqlite": [("(datetime('now', 'localtime'))", "fecha y hora local al insertar"),
               ("CURRENT_TIMESTAMP", "fecha y hora al insertar (en UTC)"),
               ("CURRENT_DATE", "fecha al insertar (en UTC)")],
    "postgres": [("now()", "fecha y hora al insertar"), ("CURRENT_DATE", "fecha al insertar"),
                 ("gen_random_uuid()", "un UUID nuevo")],
    "mysql": [("CURRENT_TIMESTAMP", "fecha y hora al insertar"), ("(UUID())", "un UUID nuevo")],
}
_ALTER = {
    "comun": [("ADD COLUMN", "añade una columna"), ("RENAME TO", "cambia el nombre de la tabla"),
              ("RENAME COLUMN", "cambia el nombre de una columna"), ("DROP COLUMN", "quita una columna")],
    "postgres": [("ALTER COLUMN", "cambia tipo, valor por defecto u obligatoria"),
                 ("ADD CONSTRAINT", "añade una restricción"), ("DROP CONSTRAINT", "quita una restricción")],
    "mysql": [("MODIFY COLUMN", "cambia la definición de una columna"), ("ADD INDEX", "añade un índice"),
              ("ADD CONSTRAINT", "añade una restricción")],
}
_DROP = [("TABLE", "una tabla"), ("VIEW", "una vista"), ("INDEX", "un índice"), ("TRIGGER", "un disparador"),
         ("TABLE IF EXISTS", "una tabla, si existe"), ("VIEW IF EXISTS", "una vista, si existe"),
         ("INDEX IF EXISTS", "un índice, si existe")]
# (nombre, qué dice, si va con una tabla entre paréntesis)
_PRAGMAS = [
    ("table_info", "las columnas de una tabla", True), ("table_xinfo", "las columnas, también las ocultas", True),
    ("index_list", "los índices de una tabla", True), ("foreign_key_list", "las claves foráneas de una tabla", True),
    ("foreign_keys", "si se hacen cumplir las claves foráneas", False),
    ("foreign_key_check", "las filas que incumplen sus claves foráneas", False),
    ("integrity_check", "revisa la base entera", False), ("quick_check", "revisión rápida de la base", False),
    ("journal_mode", "cómo se protege de los cortes: DELETE, WAL…", False),
    ("synchronous", "cuánto espera al disco: OFF, NORMAL, FULL", False),
    ("user_version", "un número libre para tus versiones", False),
    ("busy_timeout", "milisegundos que espera si la base está ocupada", False),
    ("table_list", "todas las tablas y vistas", False), ("database_list", "las bases adjuntas", False),
    ("page_size", "bytes por página", False), ("page_count", "cuántas páginas ocupa", False),
    ("cache_size", "páginas que guarda en memoria", False), ("compile_options", "con qué se compiló SQLite", False),
    ("optimize", "pone al día las estadísticas si hace falta", False),
    ("wal_checkpoint", "vuelca el WAL a la base", False),
]
_PRAGMA_VALORES = {"foreign_keys": "ON,OFF", "journal_mode": "WAL,DELETE,TRUNCATE,MEMORY,OFF",
                   "synchronous": "NORMAL,FULL,OFF,EXTRA", "recursive_triggers": "ON,OFF"}
_TRAS_ORDER = ["ASC", "DESC", "NULLS FIRST", "NULLS LAST", "LIMIT"]
_TRAS_GROUP = ["HAVING", "ORDER BY", "LIMIT"]
_PLANTILLAS = [
    ("sel*", "SELECT * FROM tabla", "SELECT *\nFROM ${tabla}\nLIMIT 100;"),
    ("selc", "SELECT count(*) …", "SELECT count(*)\nFROM ${tabla};"),
    ("selw", "SELECT … WHERE", "SELECT *\nFROM ${tabla}\nWHERE ${columna} = ;"),
    ("ins", "INSERT INTO … VALUES", "INSERT INTO ${tabla} (${columnas})\nVALUES (${valores});"),
    ("upd", "UPDATE … SET … WHERE", "UPDATE ${tabla}\nSET ${columna} = \nWHERE ;"),
    ("del", "DELETE FROM … WHERE", "DELETE FROM ${tabla}\nWHERE ;"),
    ("ct", "CREATE TABLE …", "CREATE TABLE nueva (\n    id INTEGER PRIMARY KEY,\n    nombre TEXT NOT NULL\n);"),
    ("idx", "CREATE INDEX …", "CREATE INDEX ${t}_${c}_idx\nON ${tabla} (${columna});"),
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
    indices: list[dict] = field(default_factory=list)
    #: Las que nacen en la sentencia (WITH, subconsultas): dónde se definen, en caracteres.
    rango: tuple[int, int] = (0, 0)


class Catalogo:
    """Las tablas de un esquema (ver `Esquema.a_dict`), preparadas para buscar rápido."""

    def __init__(self, esquema: dict):
        self.motor = esquema.get("motor", "sqlite")
        self.tablas: dict[str, _Tabla] = {}
        for t in esquema.get("tablas", []):
            tabla = _Tabla(t["nombre"], t.get("tipo", "tabla"), t.get("esquema", ""),
                           t.get("columnas", []), t.get("claves_foraneas", []), t.get("indices", []))
            self.tablas.setdefault(t["nombre"].lower(), tabla)
        self.esquemas = sorted({t.esquema for t in self.tablas.values() if t.esquema})
        # Con qué tablas se une cada una (en los dos sentidos), para la ayuda de la lista.
        self.vecinas: dict[str, list[str]] = {}
        for t in self.tablas.values():
            for fk in t.foraneas:
                madre = self.tabla(fk.get("tabla", ""))
                if madre is None or madre is t:
                    continue
                self.vecinas.setdefault(t.nombre.lower(), []).append(madre.nombre)
                self.vecinas.setdefault(madre.nombre.lower(), []).append(t.nombre)

    def tabla(self, nombre: str) -> _Tabla | None:
        clave = sin_comillas(nombre).lower()
        return self.tablas.get(clave) or self.tablas.get(clave.rsplit(".", 1)[-1])

    def nombre(self, texto: str) -> str:
        return citar(texto, self.motor)

    def sql(self, t: _Tabla) -> str:
        """El nombre de una tabla listo para escribirlo: comillas sólo si hacen falta, y su esquema."""
        if t.esquema and t.nombre.lower().startswith(t.esquema.lower() + "."):
            return citar(t.esquema, self.motor) + "." + citar(t.nombre[len(t.esquema) + 1:], self.motor)
        return citar(t.nombre, self.motor)


def citar(texto: str, motor: str = "sqlite") -> str:
    """Un nombre con comillas sólo si hace falta (en PostgreSQL, también con mayúsculas)."""
    simple = _SIMPLE.match(texto) and texto.upper() not in formato.PALABRAS
    if motor == "postgres" and texto != texto.lower():
        simple = False
    if simple:
        return texto
    c = "`" if motor == "mysql" else '"'
    return c + texto.replace(c, c * 2) + c


# ── casar lo escrito con una propuesta ───────────────────────────────────────
def _inicios(texto: str) -> list[int]:
    """Dónde empieza cada palabra de un nombre: tras «_», «.» o un espacio, o en una
    mayúscula tras minúscula (fechaCreacion)."""
    out = []
    for i, c in enumerate(texto):
        if c.isalnum() and (i == 0 or not texto[i - 1].isalnum() or (c.isupper() and texto[i - 1].islower())):
            out.append(i)
    return out


def _por_iniciales(b: str, t: str, inicios: list[int]) -> list[int] | None:
    """«fc» en «fecha_creacion»: lo escrito, a trozos, cada uno al principio de una palabra."""
    fallos: set[tuple[int, int]] = set()

    def desde(p: int, k: int) -> list[int] | None:
        if p == len(b):
            return []
        if (p, k) in fallos:
            return None
        for j in range(k, len(inicios)):
            s = inicios[j]
            largo = 0
            while p + largo < len(b) and s + largo < len(t) and t[s + largo] == b[p + largo]:
                largo += 1
            for n in range(largo, 0, -1):
                resto = desde(p + n, bisect.bisect_left(inicios, s + n))
                if resto is not None:
                    return list(range(s, s + n)) + resto
        fallos.add((p, k))
        return None

    return desde(0, 0)


def _en_orden(b: str, t: str, inicios: list[int]) -> list[int] | None:
    """Las letras de lo escrito en orden, empezando al principio de una palabra."""
    for s in inicios:
        if t[s] != b[0]:
            continue
        marcas, j = [s], s + 1
        for c in b[1:]:
            j = t.find(c, j)
            if j < 0:
                break
            marcas.append(j)
            j += 1
        else:
            return marcas
    return None


def _casar(buscado: str, texto: str) -> tuple[int, list[int]] | None:
    """Cómo casa lo escrito con una propuesta: (castigo, letras que casan) o None.
    0 si empieza igual; 30 por iniciales («fc» → fecha_creacion); 50 si lo contiene;
    70 si están sus letras en orden desde el principio de una palabra."""
    t = texto.lower()
    if t.startswith(buscado):
        return 0, list(range(len(buscado)))
    if buscado[0] not in t:
        return None
    inicios = _inicios(texto)
    marcas = _por_iniciales(buscado, t, inicios)
    if marcas:
        return 30, marcas
    if len(buscado) >= 2:
        i = t.find(buscado)
        if i >= 0:
            return 50, list(range(i, i + len(buscado)))
    if len(buscado) >= 3:
        marcas = _en_orden(buscado, t, inicios)
        if marcas:
            return 70, marcas
    return None


# ── lo que más se elige (HOME/db_completar.json) ─────────────────────────────
def _bono(veces: int) -> int:
    return min(12, round(4 * math.log2(1 + veces))) if veces > 0 else 0


def _archivo_usos() -> Path:
    from ..core.store import registry
    return registry.HOME / "db_completar.json"


def cargar_usos() -> dict[str, int]:
    """Cuántas veces se eligió cada propuesta («tipo:texto»)."""
    try:
        datos = json.loads(_archivo_usos().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(datos, dict):
        return {}
    return {k: v for k, v in datos.items() if isinstance(k, str) and isinstance(v, int) and v > 0}


def apuntar_uso(usos: dict[str, int], tipo: str, texto: str) -> None:
    """Una elección más; si se apuntan demasiadas, se olvidan las menos usadas."""
    clave = f"{tipo}:{texto.lower()}"
    usos[clave] = usos.get(clave, 0) + 1
    if len(usos) > _USOS_MAXIMO:
        for k, _ in sorted(usos.items(), key=lambda par: par[1])[:len(usos) - _USOS_MAXIMO * 3 // 4]:
            del usos[k]


def guardar_usos(usos: dict[str, int]) -> None:
    from ..core.store import registry
    ruta = _archivo_usos()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_suffix(".json.tmp")
    temporal.write_text(json.dumps(usos, ensure_ascii=False), encoding="utf-8")
    registry._con_reintentos(lambda: os.replace(temporal, ruta))


# ── leer la sentencia ────────────────────────────────────────────────────────
def _sentencia(texto: str, posicion: int) -> tuple[int, int]:
    """Dónde empieza y acaba la sentencia del cursor: del `;` anterior al siguiente. Tras
    una sin `;` (con espacios detrás) el cursor sigue en ella, no en una nueva vacía."""
    inicio = 0
    for s in dividir(texto):
        if s.inicio > posicion:
            break
        if s.inicio <= posicion <= s.fin and s.fin > s.inicio:
            inicio = s.inicio
            break
        inicio = s.fin if texto[s.inicio:s.fin].rstrip().endswith(";") else s.inicio
    fin = texto.find(";", posicion)
    return inicio, fin if fin != -1 else len(texto)


def _padres(fichas: list) -> list[int]:
    """Para cada ficha, el «(» que la encierra (su índice; -1 si ninguno)."""
    out: list[int] = []
    pila: list[int] = []
    for i, f in enumerate(fichas):
        if f.tipo == "signo" and f.valor == ")" and pila:
            pila.pop()
        out.append(pila[-1] if pila else -1)
        if f.tipo == "signo" and f.valor == "(":
            pila.append(i)
    return out


def _cadena(fichas: list, hasta: int) -> set[int]:
    """Los niveles que se ven desde la ficha `hasta`: los «(» que siguen abiertos y la raíz."""
    pila: list[int] = []
    for i, f in enumerate(fichas[:hasta]):
        if f.tipo == "signo" and f.valor == "(":
            pila.append(i)
        elif f.tipo == "signo" and f.valor == ")" and pila:
            pila.pop()
    return set(pila) | {-1}


def _parejas(fichas: list) -> dict[int, int]:
    """Cada «(» con su «)» (o con el final, si no se cerró)."""
    out: dict[int, int] = {}
    pila: list[int] = []
    for i, f in enumerate(fichas):
        if f.tipo == "signo" and f.valor == "(":
            pila.append(i)
        elif f.tipo == "signo" and f.valor == ")" and pila:
            out[pila.pop()] = i
    for i in pila:
        out[i] = len(fichas)
    return out


def _es_nombre(f) -> bool:
    return f.tipo == "nombre" or (f.tipo == "palabra" and f.valor.upper() not in formato.PALABRAS)


def _es_ref(fichas: list) -> bool:
    """«x», «t.x» o «e.t.x»: una columna tal cual, sin cálculo."""
    return len(fichas) % 2 == 1 and all(
        (f.tipo in ("palabra", "nombre")) if i % 2 == 0 else f.valor == "." for i, f in enumerate(fichas))


def _clausula(fichas: list, k: int) -> str:
    """La palabra clave que manda en la ficha k: la última antes, a su mismo nivel."""
    nivel = 0
    for j in range(k - 1, -1, -1):
        f = fichas[j]
        if f.tipo == "signo":
            if f.valor == ")":
                nivel += 1
            elif f.valor == "(":
                if nivel == 0:
                    return ""
                nivel -= 1
        elif nivel == 0 and f.tipo == "palabra" and f.valor.upper() in (
                "FROM", "JOIN", "SELECT", "WHERE", "ON", "GROUP", "ORDER", "HAVING", "SET", "VALUES", "USING"):
            return f.valor.upper()
    return ""


def _a_columnas(fk: dict) -> list[str]:
    return fk.get("a_columnas") or fk.get("referencias") or []


def _destino(fk: dict, madre: _Tabla) -> list[str]:
    """Las columnas de la madre a las que apunta: si no se escribieron, su clave primaria."""
    cols = _a_columnas(fk)
    if cols and all(cols):
        return cols
    pk = sorted((c for c in madre.columnas if c.get("pk")), key=lambda c: c.get("pk"))
    return [c["nombre"] for c in pk]


def _referencias(fichas: list, visibles: set[int] | None = None) -> dict[str, str]:
    """alias o nombre (en minúsculas) → tabla, de lo que hay tras FROM, JOIN, UPDATE, INTO.
    Con `visibles`, sólo lo escrito a esos niveles de paréntesis (ver `_cadena`)."""
    out: dict[str, str] = {}
    padres = _padres(fichas) if visibles is not None else None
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
        partes = [sin_comillas(fichas[j].valor)]
        while j + 2 < n and fichas[j + 1].valor == "." and fichas[j + 2].tipo in ("palabra", "nombre"):
            j += 2
            partes.append(sin_comillas(fichas[j].valor))
        nombre = ".".join(partes)
        se_ve = padres is None or padres[j] in visibles
        if se_ve:
            out[nombre.lower()] = nombre
            out.setdefault(partes[-1].lower(), nombre)
        k = j + 1
        if k < n and fichas[k].tipo == "palabra" and fichas[k].valor.upper() == "AS":
            k += 1
        if k < n and fichas[k].tipo in ("palabra", "nombre") and fichas[k].valor.upper() not in _DESPUES_DE_TABLA \
                and fichas[k].valor.upper() not in formato.PALABRAS and se_ve:
            out[sin_comillas(fichas[k].valor).lower()] = nombre
        i = j + 1
    return out


def _salidas(fichas: list, a: int, b: int, conocidas: dict, catalogo: Catalogo | None) -> list[dict]:
    """Las columnas que devuelve el SELECT de fichas[a:b], con su tipo si salen tal cual
    de una tabla. «*» se abre en las columnas de sus tablas."""
    nivel, k = 0, a
    while k < b:
        f = fichas[k]
        if f.tipo == "signo" and f.valor in "()":
            nivel += 1 if f.valor == "(" else -1
        elif nivel == 0 and f.tipo == "palabra" and f.valor.upper() == "SELECT":
            break
        k += 1
    else:
        return []
    items: list[list] = [[]]
    nivel, k, fin_lista = 0, k + 1, b
    while k < b:
        f = fichas[k]
        if f.tipo == "signo" and f.valor in "()":
            nivel += 1 if f.valor == "(" else -1
        elif nivel == 0 and f.tipo == "palabra" and f.valor.upper() in _FIN_LISTA:
            fin_lista = k
            break
        if nivel == 0 and f.tipo == "signo" and f.valor == ",":
            items.append([])
        else:
            items[-1].append(f)
        k += 1
    refs = _referencias(fichas[fin_lista:b])

    def buscar(nombre: str) -> _Tabla | None:
        return conocidas.get(nombre.lower()) or (catalogo.tabla(nombre) if catalogo else None)

    tablas = [t for t in (buscar(x) for x in dict.fromkeys(refs.values())) if t]
    out: list[dict] = []
    vistos: set[str] = set()

    def sumar(nombre: str, tipo: str = ""):
        if nombre and nombre.lower() not in vistos:
            vistos.add(nombre.lower())
            out.append({"nombre": nombre, "tipo": tipo})

    def tipo_de(ref: list) -> str:
        col = sin_comillas(ref[-1].valor).lower()
        donde = tablas
        if len(ref) >= 3:
            calif = sin_comillas(ref[-3].valor)
            t = buscar(refs.get(calif.lower(), calif))
            donde = [t] if t else []
        for t in donde:
            for c in t.columnas:
                if c["nombre"].lower() == col:
                    return c.get("tipo") or ""
        return ""

    for i, it in enumerate(items):
        while i == 0 and it and it[0].tipo == "palabra" and it[0].valor.upper() in ("DISTINCT", "ALL"):
            it = it[1:]
        if not it:
            continue
        ultimo = it[-1]
        if ultimo.valor == "*":
            fuentes = tablas
            if len(it) >= 3 and it[-2].valor == ".":
                calif = sin_comillas(it[-3].valor)
                t = buscar(refs.get(calif.lower(), calif))
                fuentes = [t] if t else []
            for t in fuentes:
                for c in t.columnas:
                    sumar(c["nombre"], c.get("tipo") or "")
        elif len(it) >= 2 and it[-2].tipo == "palabra" and it[-2].valor.upper() == "AS":
            sumar(sin_comillas(ultimo.valor), tipo_de(it[:-2]) if _es_ref(it[:-2]) else "")
        elif _es_ref(it):
            sumar(sin_comillas(ultimo.valor), tipo_de(it))
        elif _es_nombre(ultimo) and len(it) >= 2 and (it[-2].tipo != "signo" or it[-2].valor == ")"):
            sumar(sin_comillas(ultimo.valor))
    return out


def _virtuales(fichas: list, catalogo: Catalogo | None) -> tuple[dict[str, _Tabla], list[tuple[str, int]]]:
    """Las tablas que nacen en la sentencia: cada WITH nombre AS (…) y cada (SELECT …) alias
    del FROM, con las columnas que devuelven. De las segundas, también su alias y la ficha
    donde está (para saber desde dónde se ven)."""
    out: dict[str, _Tabla] = {}
    derivadas: list[tuple[str, int]] = []
    parejas = _parejas(fichas)
    n = len(fichas)

    def hasta(cierre: int) -> int:
        return fichas[cierre].inicio if cierre < n else 1 << 30

    i = 0
    while i < n:
        if not (fichas[i].tipo == "palabra" and fichas[i].valor.upper() == "WITH"):
            i += 1
            continue
        j = i + 1
        if j < n and fichas[j].valor.upper() == "RECURSIVE":
            j += 1
        while j < n and fichas[j].tipo in ("palabra", "nombre"):
            nombre = sin_comillas(fichas[j].valor)
            j += 1
            propias: list[str] = []
            if j < n and fichas[j].valor == "(":
                cierre = parejas.get(j, n)
                propias = [sin_comillas(x.valor) for x in fichas[j + 1:cierre] if x.tipo in ("palabra", "nombre")]
                j = cierre + 1
            if j < n and fichas[j].valor.upper() == "AS":
                j += 1
            while j < n and fichas[j].valor.upper() in ("NOT", "MATERIALIZED"):
                j += 1
            if j >= n or fichas[j].valor != "(":
                break
            cierre = parejas.get(j, n)
            cols = _salidas(fichas, j + 1, cierre, out, catalogo)
            if propias:
                tipos = [c["tipo"] for c in cols] if len(cols) == len(propias) else [""] * len(propias)
                cols = [{"nombre": p, "tipo": t} for p, t in zip(propias, tipos)]
            out[nombre.lower()] = _Tabla(nombre, "consulta", "", cols, [], rango=(fichas[j].inicio, hasta(cierre)))
            j = cierre + 1
            if j < n and fichas[j].valor == ",":
                j += 1
                continue
            break
        i = max(j, i + 1)

    for k, f in enumerate(fichas):
        if f.tipo != "signo" or f.valor != "(" or k + 1 >= n or k == 0:
            continue
        if not (fichas[k + 1].tipo == "palabra" and fichas[k + 1].valor.upper() in ("SELECT", "WITH")):
            continue
        previa = fichas[k - 1].valor.upper()
        if previa not in ("FROM", "JOIN", "LATERAL") and not (previa == "," and _clausula(fichas, k) == "FROM"):
            continue
        cierre = parejas.get(k, n)
        j = cierre + 1
        if j < n and fichas[j].tipo == "palabra" and fichas[j].valor.upper() == "AS":
            j += 1
        if j < n and _es_nombre(fichas[j]):
            alias = sin_comillas(fichas[j].valor)
            cols = _salidas(fichas, k + 1, cierre, out, catalogo)
            out.setdefault(alias.lower(), _Tabla(alias, "consulta", "", cols, [], rango=(f.inicio, hasta(cierre))))
            derivadas.append((alias, j))
    return out, derivadas


def _contexto(antes: list) -> tuple[str, str]:
    """(qué toca: tabla · columna · inicio · lista_insert…, la palabra clave que lo decide)."""
    nivel = 0
    for k in range(len(antes) - 1, -1, -1):
        f = antes[k]
        if f.tipo == "signo":
            if f.valor == ")":
                nivel += 1
            elif f.valor == "(":
                if nivel == 0:
                    # «INSERT INTO t (» → columnas de t; «REFERENCES t (», también.
                    if k >= 2 and antes[k - 2].valor.upper() == "INTO":
                        return "lista_insert", antes[k - 1].valor
                    if k >= 2 and antes[k - 2].valor.upper() == "REFERENCES":
                        return "columnas_de", antes[k - 1].valor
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


def _nombre_tras(fichas: list, j: int) -> tuple[str, int]:
    """El nombre (con su esquema) que empieza en la ficha j y la ficha siguiente a él."""
    partes = [sin_comillas(fichas[j].valor)]
    j += 1
    while j + 1 < len(fichas) and fichas[j].valor == "." and fichas[j + 1].tipo in ("palabra", "nombre"):
        partes.append(sin_comillas(fichas[j + 1].valor))
        j += 2
    return ".".join(partes), j


def _columna_nueva(trozo: list) -> tuple[str, str]:
    """Dentro de la definición de una columna (nombre, tipo, restricciones…): qué toca."""
    if len(trozo) == 1:
        return "tipo_columna", ""
    ultima = trozo[-1].valor.upper()
    if ultima == "REFERENCES":
        return "tabla", "REFERENCES"
    if ultima == "DEFAULT":
        return "defecto", ""
    if ultima == "NOT":
        return "palabras", "NULL"
    if ultima == "PRIMARY":
        return "palabras", "KEY"
    return "restriccion_columna", ""


def _contexto_ddl(antes: list) -> tuple[str, str] | None:
    """CREATE TABLE, CREATE INDEX, ALTER TABLE, DROP y PRAGMA: qué toca en cada sitio,
    o None para seguir con las reglas de siempre."""
    if not antes or antes[0].tipo != "palabra":
        return None
    p = [f.valor.upper() if f.tipo == "palabra" else f.valor for f in antes]
    n = len(antes)
    if p[0] == "PRAGMA":
        if n == 1:
            return "pragma", ""
        if p[-1] == "(":
            return "tabla", "PRAGMA"
        if p[-1] == "=" and n >= 3:
            valores = _PRAGMA_VALORES.get(antes[-2].valor.lower(), "")
            return ("palabras", valores) if valores else ("nada", "")
        return "nada", ""
    if p[0] == "DROP":
        if n == 1:
            return "drop", ""
        resto = p[2:]
        if resto[:2] == ["IF", "EXISTS"]:
            resto = resto[2:]
        if resto == ["IF"]:
            return "palabras", "EXISTS"
        if resto and resto[-1] != ",":
            return "nada", ""
        return {"TABLE": ("tabla", "TABLE"), "VIEW": ("tabla", "VIEW"), "INDEX": ("indice", "")}.get(p[1], ("nada", ""))
    if p[0] == "CREATE":
        i = 1
        while i < n and p[i] in ("TEMP", "TEMPORARY", "VIRTUAL", "UNIQUE", "OR", "REPLACE", "UNLOGGED"):
            i += 1
        if i >= n:
            return None
        if p[i] == "TABLE":
            j = i + 1
            if p[j:j + 3] == ["IF", "NOT", "EXISTS"]:
                j += 3
            if j >= n:
                return "nada", ""
            _, j = _nombre_tras(antes, j)
            if j >= n:
                return "palabras", "(,AS SELECT"
            if p[j] != "(":
                return None
            nivel, corte = 0, j
            for k in range(j + 1, n):
                if p[k] == "(":
                    nivel += 1
                elif p[k] == ")":
                    nivel -= 1
                    if nivel < 0:
                        return None
                elif p[k] == "," and nivel == 0:
                    corte = k
            if nivel > 0:
                return None
            trozo = antes[corte + 1:]
            if not trozo:
                return "definicion_tabla", ""
            if p[corte + 1] in ("PRIMARY", "FOREIGN", "UNIQUE", "CHECK", "CONSTRAINT"):
                return None
            return _columna_nueva(trozo)
        if p[i] == "INDEX":
            if "ON" not in p[i:]:
                return "nada", ""
            on = p.index("ON", i)
            if on + 1 >= n:
                return "tabla", "ON"
            tabla, j = _nombre_tras(antes, on + 1)
            if j >= n:
                return "palabras", "("
            if p[j] == "(" and ")" not in p[j:]:
                return "columnas_de", tabla
        return None
    if p[0] == "ALTER" and n >= 2 and p[1] == "TABLE":
        j = 2
        if p[j:j + 2] == ["IF", "EXISTS"]:
            j += 2
        if p[j:j + 1] == ["ONLY"]:
            j += 1
        if j >= n:
            return "tabla", "TABLE"
        tabla, j = _nombre_tras(antes, j)
        resto = p[j:]
        if not resto:
            return "alter", tabla
        accion, cola = resto[0], resto[1:]
        if accion == "ADD":
            if cola[:1] == ["COLUMN"]:
                cola = cola[1:]
            if cola[:3] == ["IF", "NOT", "EXISTS"]:
                cola = cola[3:]
            if not cola:
                return ("nada", "") if resto[1:] else ("palabras", "COLUMN,CONSTRAINT,PRIMARY KEY (,FOREIGN KEY (,UNIQUE (")
            if cola[0] in ("CONSTRAINT", "PRIMARY", "FOREIGN", "UNIQUE", "CHECK", "INDEX"):
                return None
            return _columna_nueva(antes[n - len(cola):])
        if accion in ("DROP", "RENAME", "ALTER", "MODIFY", "CHANGE"):
            if accion == "RENAME" and cola[:1] == ["TO"]:
                return "nada", ""
            if cola[:1] == ["COLUMN"]:
                cola = cola[1:]
            if cola[:2] == ["IF", "EXISTS"]:
                cola = cola[2:]
            if not cola:
                return ("palabras", "TO,COLUMN") if accion == "RENAME" and not resto[1:] else ("columnas_de", tabla)
            if accion == "RENAME" and len(cola) == 1:
                return "palabras", "TO"
            if accion == "ALTER" and len(cola) == 1:
                return "palabras", "TYPE,SET DEFAULT,DROP DEFAULT,SET NOT NULL,DROP NOT NULL"
            return "nada", ""
        return None
    return None


def _tras_operando(antes: list) -> bool:
    """La última ficha cierra un valor (una columna, un número, un paréntesis)."""
    if not antes:
        return False
    f = antes[-1]
    return f.tipo in ("nombre", "numero", "cadena") or (f.tipo == "signo" and f.valor == ")") or \
        (f.tipo == "palabra" and f.valor.upper() not in formato.PALABRAS)


def _antes_de_by(antes: list) -> str:
    """ORDER, GROUP o PARTITION: lo que va delante del último BY a este nivel."""
    nivel = 0
    for k in range(len(antes) - 1, 0, -1):
        f = antes[k]
        if f.tipo == "signo" and f.valor in "()":
            nivel += 1 if f.valor == ")" else -1
            if nivel < 0:
                return ""
        elif nivel == 0 and f.tipo == "palabra" and f.valor.upper() == "BY":
            return antes[k - 1].valor.upper()
    return ""


def _alias(nombre: str, ocupados: set[str]) -> str:
    """Un alias corto para una tabla: sus iniciales («detalle_pedido» → dp), sin repetir."""
    base = nombre.rsplit(".", 1)[-1]
    letras = "".join(base[i] for i in _inicios(base) if base[i].isascii()).lower()
    if not letras or not letras[0].isalpha():
        letras = "t" + letras
    alias, n = letras, 2
    while alias in ocupados or alias.upper() in formato.PALABRAS:
        alias, n = f"{letras}{n}", n + 1
    return alias


def _uniones(usadas: list[_Tabla], catalogo: Catalogo, nom, ocupados: set[str],
             con_alias: bool) -> list[tuple[_Tabla, str, str, str]]:
    """Las tablas que se unen por clave foránea con las ya escritas, con su ON:
    [(tabla, texto, lo que se escribe, de dónde sale)]."""
    m = catalogo.motor
    out = []
    reales = [u for u in usadas if u.tipo != "consulta"]
    for t in sorted(catalogo.tablas.values(), key=lambda t: t.nombre.lower()):
        ya = any(t is u for u in reales)    # ya escrita: sólo consigo misma (jefe → empleado)
        pares = []      # (columnas de t, columnas de la ya escrita, ésta, por qué)
        for u in reales:
            if ya and u is not t:
                continue
            for fk in t.foraneas:
                if catalogo.tabla(fk.get("tabla", "")) is u:
                    pares.append((fk.get("columnas", []), _destino(fk, u), u,
                                  f"{t.nombre}.{', '.join(fk.get('columnas', []))} → {u.nombre}"))
            if t is u:
                continue
            for fk in u.foraneas:
                if catalogo.tabla(fk.get("tabla", "")) is t:
                    pares.append((_destino(fk, t), fk.get("columnas", []), u,
                                  f"{u.nombre}.{', '.join(fk.get('columnas', []))} → {t.nombre}"))
        if not pares:
            continue
        propio = con_alias or any(u is t for _, _, u, _ in pares)
        alias = _alias(t.nombre, ocupados) if propio else ""
        ref = alias or catalogo.sql(t)
        for de_t, de_u, u, por in pares:
            if not de_t or len(de_t) != len(de_u):
                continue
            cond = " AND ".join(f"{ref}.{citar(a, m)} = {nom(u)}.{citar(b, m)}" for a, b in zip(de_t, de_u))
            cabeza = f"{t.nombre} {alias}" if alias else t.nombre
            escrita = f"{catalogo.sql(t)} {alias}" if alias else catalogo.sql(t)
            out.append((t, f"{cabeza} ON {cond}", f"{escrita} ON {cond}", f"Une por la clave foránea {por}."))
    return out


def _ayuda_tabla(t: _Tabla, catalogo: Catalogo) -> str:
    nombres = [c["nombre"] for c in t.columnas]
    texto = (f"{len(nombres)} columna" + ("" if len(nombres) == 1 else "s") + ": "
             + ", ".join(nombres[:8]) + ("…" if len(nombres) > 8 else ""))
    vecinas = list(dict.fromkeys(catalogo.vecinas.get(t.nombre.lower(), [])))
    if vecinas:
        texto += " · se une con " + ", ".join(vecinas[:5]) + ("…" if len(vecinas) > 5 else "")
    return texto


def _plantilla_union(catalogo: Catalogo) -> str:
    """Un SELECT con JOIN por la primera clave foránea de la base («» si no hay ninguna)."""
    for h in sorted(catalogo.tablas.values(), key=lambda t: t.nombre.lower()):
        for fk in h.foraneas:
            madre = catalogo.tabla(fk.get("tabla", ""))
            if madre is None or madre is h or not fk.get("columnas"):
                continue
            ah = _alias(h.nombre, set())
            am = _alias(madre.nombre, {ah})
            m = catalogo.motor
            cond = " AND ".join(f"{am}.{citar(a, m)} = {ah}.{citar(c, m)}"
                                for c, a in zip(fk["columnas"], _destino(fk, madre)))
            return (f"SELECT *\nFROM {catalogo.sql(h)} {ah}\nJOIN {catalogo.sql(madre)} {am} ON {cond}"
                    "\nLIMIT 100;")
    return ""


def completar(texto: str, posicion: int, catalogo: Catalogo | None, forzado: bool = False,
              usos: dict[str, int] | None = None) -> dict:
    """{lista: [{texto, insertar, tipo, detalle, ayuda, marcas}], largo}: lo que se propone y
    cuántos caracteres antes del cursor se sustituyen. `marcas`, qué letras de `texto` casan
    con lo escrito; `usos`, cuántas veces se eligió cada propuesta (ver `apuntar_uso`)."""
    posicion = max(0, min(posicion, len(texto)))
    m = re.search(r'(?:([A-Za-z_][A-Za-z0-9_$]*|"[^"]*"|`[^`]*`)\.)?("?[A-Za-z_À-￿][\w$]*|"?)$',
                  texto[max(0, posicion - 200):posicion])
    prefijo = m.group(2) if m else ""
    calificador = sin_comillas(m.group(1)) if m and m.group(1) else ""
    if not forzado and not calificador and len(prefijo.lstrip('"')) < 1:
        return {"lista": [], "largo": 0}
    buscado = prefijo.lstrip('"').lower()

    inicio, fin = _sentencia(texto, posicion)
    todas = [f for f in formato.fichas(texto[inicio:fin]) if f.tipo not in ("linea", "bloque")]
    corte = posicion - inicio - len(prefijo) - (len(m.group(1)) + 1 if m and m.group(1) else 0)
    antes = [f for f in todas if f.inicio < corte]
    motor = catalogo.motor if catalogo else "sqlite"
    salida: list[tuple[int, dict]] = []
    vistos: set[str] = set()

    def poner(rango: int, texto_: str, tipo: str, detalle: str = "", insertar: str | None = None,
              ayuda: str = "", casar: str | None = None):
        clave = (insertar or texto_).lower()
        if clave in vistos:
            return
        marcas: list[int] = []
        if buscado:
            casado = _casar(buscado, casar or texto_)
            if casado is None:
                return
            rango += casado[0]
            marcas = casado[1]
            if texto_.lower() == buscado and insertar is None:
                return
        if usos:
            rango -= _bono(usos.get(f"{tipo}:{texto_.lower()}", 0))
        vistos.add(clave)
        salida.append((rango, {"texto": texto_, "insertar": insertar if insertar is not None else texto_,
                               "tipo": tipo, "detalle": detalle, "ayuda": ayuda, "marcas": marcas}))

    def palabra(p: str) -> str:
        return p.lower() if buscado and prefijo.lstrip('"').islower() else p

    def clave_(rango: int, p: str, ayuda: str | None = None, tipo: str = "palabra", detalle: str = ""):
        poner(rango, p, tipo, detalle, palabra(p), _AYUDA.get(p, "") if ayuda is None else ayuda)

    def funciones(rango: int):
        for f in _FUNCIONES["comun"] + _FUNCIONES.get(motor, []):
            args, que_hace = _FIRMAS.get(f"{motor}:{f}") or _FIRMAS.get(f, ([], ""))
            if f in _SIN_PARENTESIS:
                poner(rango, f, "funcion", "función", palabra(f), que_hace)
                continue
            firma_ = f"{f}({', '.join(args)})"
            poner(rango, f + "()", "funcion", "función", palabra(f) + ("(" if args else "()"),
                  f"{firma_} — {que_hace}" if que_hace else firma_)

    def columnas_de(tabla: _Tabla, rango: int, alias: str = ""):
        foranea = {}
        for fk in tabla.foraneas:
            for c, a in zip(fk.get("columnas", []), _a_columnas(fk) or [""] * len(fk.get("columnas", []))):
                foranea[c.lower()] = fk.get("tabla", "") + (f" ({a})" if a else "")
        for c in tabla.columnas:
            tipo = (c.get("tipo") or "").lower()
            detalle = tipo
            if c.get("pk"):
                detalle = ("clave · " + detalle).strip(" ·")
            elif not c.get("nula", True):
                detalle = (detalle + " · obligatoria").strip(" ·")
            if tabla.tipo == "consulta":
                detalle = (detalle + " · de " + tabla.nombre).strip(" ·")
            partes = [f"{tabla.nombre}.{c['nombre']}"] + ([tipo] if tipo else [])
            if c.get("pk"):
                partes.append("clave primaria")
            elif not c.get("nula", True):
                partes.append("obligatoria")
            if c.get("generada"):
                partes.append("calculada")
            if c.get("defecto") not in (None, ""):
                partes.append(f"por defecto {c['defecto']}")
            if c["nombre"].lower() in foranea:
                partes.append("apunta a " + foranea[c["nombre"].lower()])
            poner(rango, c["nombre"], "columna", detalle,
                  (alias + "." if alias else "") + citar(c["nombre"], motor), " · ".join(partes))

    if catalogo is None:
        for p in _PALABRAS:
            clave_(30, p)
        return _final(salida, prefijo)

    virtuales, derivadas = _virtuales(todas, catalogo)
    visibles = _cadena(todas, len(antes))
    refs = _referencias(todas, visibles)
    padres = _padres(todas)
    for alias, j in derivadas:
        if padres[j] in visibles:
            refs[alias.lower()] = alias

    def buscar(nombre: str) -> _Tabla | None:
        return virtuales.get(sin_comillas(nombre).lower()) or catalogo.tabla(nombre)

    # «x.»: columnas de la tabla (o del alias, del WITH…); o tablas de un esquema de PostgreSQL.
    if calificador:
        tabla = buscar(refs.get(calificador.lower(), calificador))
        if tabla:
            columnas_de(tabla, 0)
            poner(5, "*", "columna", "todas las columnas")
        elif calificador in catalogo.esquemas:
            for t in catalogo.tablas.values():
                if t.esquema == calificador:
                    poner(0, t.nombre.rsplit(".", 1)[-1], "vista" if t.tipo == "vista" else "tabla", t.esquema,
                          citar(t.nombre.rsplit(".", 1)[-1], motor), _ayuda_tabla(t, catalogo))
        return _final(salida, prefijo)

    que, clave = _contexto_ddl(antes) or _contexto(antes)
    usadas: list[_Tabla] = []
    for nombre in dict.fromkeys(refs.values()):
        t = buscar(nombre)
        if t is None or any(t is u for u in usadas):
            continue
        if t.tipo == "consulta" and (not t.columnas or t.rango[0] <= corte < t.rango[1]):
            continue
        usadas.append(t)
    alias_de: dict[str, str] = {}
    for a, t in refs.items():
        if a not in (t.lower(), t.lower().rsplit(".", 1)[-1]):
            alias_de.setdefault(t.lower(), a)

    def nom(t: _Tabla) -> str:
        return alias_de.get(t.nombre.lower()) or catalogo.sql(t)

    if que == "nada":
        pass
    elif que == "tabla":
        if clave == "JOIN" and usadas:
            ocupados = set(refs)
            for t, texto_, escrita, ayuda in _uniones(usadas, catalogo, nom, ocupados, bool(alias_de)):
                poner(-10, texto_, "union", "por clave foránea", escrita, ayuda, casar=t.nombre)
        for t in sorted(catalogo.tablas.values(), key=lambda t: t.nombre.lower()):
            vista = t.tipo == "vista"
            if (clave == "VIEW" and not vista) or (clave == "REFERENCES" and vista):
                continue
            detalle = ("vista" if vista else "tabla") + f" · {len(t.columnas)} col."
            if t.esquema and motor == "postgres" and t.esquema != "public":
                detalle = t.esquema + " · " + detalle
            poner(0, t.nombre, "vista" if vista else "tabla", detalle, catalogo.sql(t), _ayuda_tabla(t, catalogo))
        if motor == "postgres" and clave != "VIEW":
            for e in catalogo.esquemas:
                poner(20, e, "esquema", "esquema", citar(e, motor) + ".")
    elif que == "tras_tabla" and clave == "JOIN" or (que == "columna" and clave == "ON" and usadas):
        # JOIN t |  o  JOIN t ON |: la condición que dicen las claves foráneas.
        for cond in _condiciones(usadas, nom, catalogo):
            if que == "columna":
                poner(0, cond, "union", "por la clave foránea", ayuda="La condición que dice la clave foránea.")
            else:
                poner(0, "ON " + cond, "union", "por la clave foránea", palabra("ON") + " " + cond,
                      "La condición que dice la clave foránea.")
        if que == "columna":
            for t in usadas:
                columnas_de(t, 10, alias_de.get(t.nombre.lower()) or (catalogo.sql(t) if len(usadas) > 1 else ""))
        else:
            for p in ("ON", "AS", "USING", "WHERE", "LEFT JOIN", "INNER JOIN"):
                clave_(20, p)
    elif que in ("lista_insert", "columnas_de"):
        tabla = buscar(clave)
        if tabla:
            libres = [c for c in tabla.columnas if not c.get("generada")]
            if que == "lista_insert" and not buscado and libres:
                poner(0, "todas las columnas", "plantilla", f"{len(libres)} columnas",
                      ", ".join(citar(c["nombre"], motor) for c in libres))
            columnas_de(tabla, 5)
    elif que == "columna" or que == "valores":
        # Tras «ORDER BY x» o «GROUP BY x» se sigue con ASC, DESC, HAVING…; si no, columnas.
        tras = clave == "BY" and _tras_operando(antes)
        if tras:
            por = _antes_de_by(antes)
            for p in _TRAS_ORDER if por == "ORDER" else _TRAS_GROUP if por == "GROUP" else []:
                clave_(0, p)
        base = 40 if tras else 0
        varias = len(usadas) > 1
        for t in usadas:
            columnas_de(t, base, nom(t) if varias else "")
        if clave == "SELECT" and usadas and not buscado:
            lista = ", ".join((nom(t) + "." if varias else "") + citar(c["nombre"], motor)
                              for t in usadas for c in t.columnas)
            poner(1, "todas las columnas, una a una", "plantilla", "", lista)
        funciones(base + 20)
        for p in _PALABRAS:
            clave_(30, p)
        if not usadas:
            # Aún no hay FROM: todas las columnas conocidas, con su tabla al lado.
            for t in catalogo.tablas.values():
                for c in t.columnas:
                    poner(25, c["nombre"], "columna", t.nombre, citar(c["nombre"], motor),
                          f"{t.nombre}.{c['nombre']}" + (f" · {c['tipo'].lower()}" if c.get("tipo") else ""))
    elif que == "tras_tabla":
        for p in ("WHERE", "AS", "JOIN", "LEFT JOIN", "INNER JOIN", "GROUP BY", "ORDER BY", "LIMIT", "SET",
                  "VALUES", "ON CONFLICT", "RETURNING", "(" if clave == "INTO" else ""):
            if p:
                clave_(0, p)
    elif que == "tipo_columna":
        for p, que_es in _TIPOS.get(motor, _TIPOS["sqlite"]):
            clave_(0, p, que_es, "tipo", que_es)
    elif que == "restriccion_columna":
        for p, que_es in _RESTRICCIONES["comun"] + _RESTRICCIONES.get(motor, []):
            clave_(0, p, que_es, detalle=que_es)
    elif que == "definicion_tabla":
        for p, que_es in _RESTRICCIONES_TABLA:
            clave_(10, p, que_es, detalle=que_es)
    elif que == "defecto":
        for p, que_es in _DEFECTOS["comun"] + _DEFECTOS.get(motor, []):
            clave_(0, p, que_es, detalle=que_es)
    elif que == "alter":
        for p, que_es in _ALTER["comun"] + _ALTER.get(motor, []):
            clave_(0, p, que_es, detalle=que_es)
    elif que == "drop":
        for p, que_es in _DROP:
            clave_(0, p, "Borra " + que_es + ".", detalle=que_es)
    elif que == "palabras":
        for p in clave.split(","):
            clave_(0, p)
    elif que == "indice":
        for t in sorted(catalogo.tablas.values(), key=lambda t: t.nombre.lower()):
            for i in t.indices:
                if not i.get("origen"):
                    poner(0, i["nombre"], "indice", "índice de " + t.nombre, citar(i["nombre"], motor),
                          f"{t.nombre} ({', '.join(i.get('columnas', []))})" + (" · único" if i.get("unico") else ""))
    elif que == "pragma":
        if motor == "sqlite":
            for p, que_es, con_tabla in _PRAGMAS:
                poner(0, p + ("()" if con_tabla else ""), "pragma", que_es, p + ("(" if con_tabla else ""),
                      f"PRAGMA {p}: {que_es}.")
    else:
        primera = next(iter(sorted(catalogo.tablas)), "")
        tabla = catalogo.tablas.get(primera) if primera else None
        cols = [c for c in (tabla.columnas if tabla else []) if not c.get("generada")]
        plantillas = list(_PLANTILLAS)
        union = _plantilla_union(catalogo)
        if union:
            plantillas.append(("join", "SELECT … JOIN … (por clave foránea)", union))
        for atajo, texto_, cuerpo in plantillas:
            if not buscado or atajo.startswith(buscado) or texto_.lower().startswith(buscado):
                rel = cuerpo.replace("${tabla}", catalogo.sql(tabla) if tabla else "tabla")
                rel = rel.replace("${columnas}", ", ".join(citar(c["nombre"], motor) for c in cols) or "columna")
                rel = rel.replace("${valores}", ", ".join("?" if motor == "sqlite" else "NULL" for _ in cols) or "")
                rel = rel.replace("${columna}", citar(cols[0]["nombre"], motor) if cols else "columna")
                rel = rel.replace("${t}", re.sub(r"\W", "_", tabla.nombre) if tabla else "tabla")
                rel = rel.replace("${c}", re.sub(r"\W", "_", cols[0]["nombre"]) if cols else "columna")
                resumen = " ".join(rel.split())
                salida.append((10, {"texto": texto_, "insertar": rel, "tipo": "plantilla", "detalle": atajo,
                                    "ayuda": resumen[:140] + ("…" if len(resumen) > 140 else ""), "marcas": []}))
        for p in _INICIO + _INICIO_MOTOR.get(motor, []):
            clave_(0, p)
        for p in _PALABRAS:
            clave_(30, p)
    return _final(salida, prefijo)


def _condiciones(usadas: list[_Tabla], nom, catalogo: Catalogo) -> list[str]:
    """«a.x = b.y» por cada clave foránea entre la última tabla unida y las anteriores."""
    reales = [t for t in usadas if t.tipo != "consulta"]
    if len(reales) < 2:
        return []
    nueva = reales[-1]
    out = []
    for vieja in reales[:-1]:
        for desde, hacia in ((nueva, vieja), (vieja, nueva)):
            for fk in desde.foraneas:
                if catalogo.tabla(fk.get("tabla", "")) is not hacia:
                    continue
                partes = [f"{nom(desde)}.{citar(c, catalogo.motor)} = {nom(hacia)}.{citar(a, catalogo.motor)}"
                          for c, a in zip(fk.get("columnas", []), _destino(fk, hacia))]
                if partes:
                    out.append(" AND ".join(partes))
    return out


def _final(salida: list[tuple[int, dict]], prefijo: str) -> dict:
    salida.sort(key=lambda par: par[0])
    return {"lista": [d for _, d in salida[:_MAXIMO]], "largo": len(prefijo)}


def firma(texto: str, posicion: int, motor: str = "sqlite") -> dict:
    """La función en cuyos paréntesis está el cursor: {nombre, texto, rico, actual,
    descripcion}, con el argumento que toca en negrita en `rico`; {} si no hay ninguna."""
    posicion = max(0, min(posicion, len(texto)))
    inicio, _ = _sentencia(texto, posicion)
    fichas = [f for f in formato.fichas(texto[inicio:posicion]) if f.tipo not in ("linea", "bloque")]
    nivel = comas = 0
    for k in range(len(fichas) - 1, -1, -1):
        f = fichas[k]
        if f.tipo != "signo":
            continue
        if f.valor == ")":
            nivel += 1
        elif f.valor == "(":
            if nivel > 0:
                nivel -= 1
                continue
            if k == 0 or fichas[k - 1].tipo != "palabra":
                return {}
            nombre = fichas[k - 1].valor.upper()
            datos = _FIRMAS.get(f"{motor}:{nombre}") or _FIRMAS.get(nombre)
            if datos is None:
                return {}
            argumentos, descripcion = datos
            actual = min(comas, len(argumentos) - 1) if argumentos else -1
            partes = [f"<b>{html.escape(a)}</b>" if i == actual else html.escape(a) for i, a in enumerate(argumentos)]
            return {"nombre": nombre, "texto": f"{nombre}({', '.join(argumentos)})",
                    "rico": f"{nombre}({', '.join(partes)})", "actual": actual, "descripcion": descripcion}
        elif f.valor == "," and nivel == 0:
            comas += 1
    return {}


def tabla_en(texto: str, posicion: int, catalogo: Catalogo | None) -> str:
    """La tabla (o vista) cuyo nombre o alias está bajo `posicion`; «» si no hay ninguna."""
    if catalogo is None:
        return ""
    posicion = max(0, min(posicion, len(texto)))
    inicio, fin = _sentencia(texto, posicion)
    todas = [f for f in formato.fichas(texto[inicio:fin]) if f.tipo not in ("linea", "bloque")]
    rel = posicion - inicio
    for k, f in enumerate(todas):
        if f.tipo in ("palabra", "nombre") and f.inicio <= rel <= f.inicio + len(f.valor):
            break
    else:
        return ""
    nombre = sin_comillas(f.valor)
    t = None
    if k >= 2 and todas[k - 1].valor == "." and todas[k - 2].tipo in ("palabra", "nombre"):
        t = catalogo.tablas.get((sin_comillas(todas[k - 2].valor) + "." + nombre).lower())
    if t is None:
        t = catalogo.tablas.get(nombre.lower())
    if t is None:
        destino = _referencias(todas).get(nombre.lower())
        t = catalogo.tabla(destino) if destino else None
    return t.nombre if t else ""
