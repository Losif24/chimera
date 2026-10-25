"""
comparar.py — en qué se diferencian dos bases y el script que deja la de destino como la de origen.

Se comparan los `Esquema` (lo que la ventana ya leyó): tablas, vistas, columnas
(tipo, nula, valor por defecto), clave primaria, índices y claves foráneas. El
script sale en el dialecto del DESTINO y en orden seguro: primero se quitan
claves foráneas, luego tablas y columnas, y al final se crean índices y claves.

Lo que borra datos (DROP TABLE, DROP COLUMN) va marcado: Chimera pide escribir
el nombre antes de ejecutarlo, como con cualquier otro borrado.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .dialectos import POR_MOTOR, Dialecto
from .esquema import Columna, Esquema, Tabla


@dataclass
class Cambio:
    #: tabla · vista · columna · clave · indice · foranea
    que: str
    #: falta (sólo en el origen: se crea) · sobra (sólo en el destino: se quita) · distinta
    como: str
    tabla: str
    nombre: str = ""
    detalle: str = ""
    sql: list[str] = field(default_factory=list)
    #: Borra datos: se avisa antes.
    peligro: bool = False


def _bajo(nombre: str) -> str:
    return nombre.lower()


def _tipo(texto: str) -> str:
    """El tipo para comparar: sin espacios ni mayúsculas, y los sinónimos de siempre juntos."""
    t = " ".join((texto or "").lower().split()).replace(" (", "(")
    for largo, corto in (("character varying", "varchar"), ("integer", "int"), ("int4", "int"),
                         ("int8", "bigint"), ("bool", "boolean"), ("double precision", "double"),
                         ("timestamp without time zone", "timestamp")):
        if t.startswith(largo):
            t = corto + t[len(largo):]
    # MySQL enseña «int(11)»: el ancho de pantalla no cambia el tipo.
    for entero in ("tinyint", "smallint", "mediumint", "int", "bigint"):
        if t.startswith(entero + "(") and entero != "tinyint":
            t = entero + t[t.index(")") + 1:]
    return t


def _defecto(texto: str | None) -> str:
    if texto is None:
        return ""
    t = texto.strip()
    if t.upper() == "NULL":
        return ""
    # PostgreSQL: «'x'::character varying» es «'x'».
    if "::" in t and t.startswith("'"):
        t = t.split("::", 1)[0]
    return t.lower()


def _columna_sql(d: Dialecto, c: Columna, con_defecto: bool = True) -> str:
    partes = [d.comillas(c.nombre), c.tipo or ("TEXT" if d.nombre != "mysql" else "LONGTEXT")]
    if not c.nula:
        partes.append("NOT NULL")
    if con_defecto and c.defecto is not None and c.defecto.upper() != "NULL" and "nextval(" not in c.defecto:
        partes.append(f"DEFAULT {c.defecto}")
    return " ".join(partes)


def _cuerpo_vista(texto: str) -> str:
    """El SELECT de una vista, venga como «CREATE VIEW v AS SELECT…» o ya sólo el SELECT."""
    m = re.match(r"\s*CREATE\b.*?\bVIEW\b.*?\bAS\b\s*(.*)$", texto or "", re.S | re.I)
    if m:
        return m.group(1).strip().rstrip(";")
    return texto.strip().rstrip(";") if re.match(r"\s*(SELECT|WITH|VALUES)\b", texto or "", re.I) else ""


def _nombre_tabla(d: Dialecto, t: Tabla) -> str:
    if t.esquema and d.nombre == "postgres" and t.esquema != "public":
        return d.cualificado(t.esquema, t.nombre.split(".", 1)[-1])
    return d.comillas(t.nombre.split(".", 1)[-1] if "." in t.nombre and d.nombre != "postgres" else t.nombre)


def _foranea_sql(d: Dialecto, tabla: str, fk, nombre: str) -> str:
    texto = (f"ALTER TABLE {tabla} ADD CONSTRAINT {d.comillas(nombre)} FOREIGN KEY "
             f"({', '.join(d.comillas(c) for c in fk.columnas)}) REFERENCES {d.comillas(fk.tabla)} "
             f"({', '.join(d.comillas(c) for c in fk.a_columnas)})")
    if fk.al_borrar and fk.al_borrar.upper() not in ("NO ACTION", "RESTRICT", ""):
        texto += f" ON DELETE {fk.al_borrar.upper()}"
    if fk.al_cambiar and fk.al_cambiar.upper() not in ("NO ACTION", "RESTRICT", ""):
        texto += f" ON UPDATE {fk.al_cambiar.upper()}"
    return texto


def _nombre_fk(tabla: Tabla, fk) -> str:
    return f"fk_{tabla.nombre.split('.')[-1]}_{'_'.join(fk.columnas)}"[:60]


def _clave_fk(fk) -> tuple:
    return (tuple(_bajo(c) for c in fk.columnas), _bajo(fk.tabla.split(".")[-1]),
            tuple(_bajo(c) for c in fk.a_columnas))


def _crear_tabla(d: Dialecto, t: Tabla) -> list[str]:
    lineas = [_columna_sql(d, c) for c in t.columnas]
    pk = t.pk()
    if pk:
        lineas.append(f"PRIMARY KEY ({', '.join(d.comillas(c) for c in pk)})")
    if d.nombre == "sqlite":
        # SQLite no añade claves foráneas después: van dentro.
        for fk in t.claves_foraneas:
            lineas.append(_foranea_sql(d, "", fk, _nombre_fk(t, fk)).split(" ADD ", 1)[1])
    sentencias = [f"CREATE TABLE {_nombre_tabla(d, t)} (\n    " + ",\n    ".join(lineas) + "\n)"]
    for ind in t.indices:
        if not ind.origen:
            sentencias.append(_indice_sql(d, t, ind))
    return sentencias


def _indice_sql(d: Dialecto, t: Tabla, ind) -> str:
    return (f"CREATE {'UNIQUE ' if ind.unico else ''}INDEX {d.comillas(ind.nombre)} ON {_nombre_tabla(d, t)} "
            f"({', '.join(d.comillas(c) for c in ind.columnas)})")


def _quitar_indice(d: Dialecto, t: Tabla, nombre: str) -> str:
    if d.nombre == "mysql":
        return f"DROP INDEX {d.comillas(nombre)} ON {_nombre_tabla(d, t)}"
    if d.nombre == "postgres" and t.esquema and t.esquema != "public":
        return f"DROP INDEX {d.cualificado(t.esquema, nombre)}"
    return f"DROP INDEX {d.comillas(nombre)}"


def _cambiar_columna(d: Dialecto, t: Tabla, c: Columna, antes: Columna) -> list[str]:
    tabla = _nombre_tabla(d, t)
    if d.nombre == "mysql":
        return [f"ALTER TABLE {tabla} MODIFY COLUMN {_columna_sql(d, c)}"]
    if d.nombre == "postgres":
        col = d.comillas(c.nombre)
        salida = []
        if _tipo(c.tipo) != _tipo(antes.tipo):
            salida.append(f"ALTER TABLE {tabla} ALTER COLUMN {col} TYPE {c.tipo} USING {col}::{c.tipo}")
        if c.nula != antes.nula:
            salida.append(f"ALTER TABLE {tabla} ALTER COLUMN {col} {'DROP' if c.nula else 'SET'} NOT NULL")
        if _defecto(c.defecto) != _defecto(antes.defecto):
            salida.append(f"ALTER TABLE {tabla} ALTER COLUMN {col} DROP DEFAULT" if not _defecto(c.defecto)
                          else f"ALTER TABLE {tabla} ALTER COLUMN {col} SET DEFAULT {c.defecto}")
        return salida
    # SQLite no cambia columnas: hay que rehacer la tabla (se avisa, no se inventa).
    return [f"-- SQLite no cambia una columna en su sitio: rehaz «{t.nombre}» para cambiar «{c.nombre}»."]


def _diferencias_columna(c: Columna, antes: Columna) -> list[str]:
    cosas = []
    if _tipo(c.tipo) != _tipo(antes.tipo):
        cosas.append(f"tipo {antes.tipo or '—'} → {c.tipo or '—'}")
    if c.nula != antes.nula:
        cosas.append("admite vacíos" if c.nula else "obligatoria")
    if _defecto(c.defecto) != _defecto(antes.defecto):
        cosas.append(f"por defecto {antes.defecto or '—'} → {c.defecto or '—'}")
    return cosas


def comparar(origen: Esquema, destino: Esquema, motor_destino: str = "") -> list[Cambio]:
    """Lo que hay que hacerle a `destino` para que quede como `origen`, en orden de ejecución."""
    d = POR_MOTOR.get(motor_destino or destino.motor, POR_MOTOR["sqlite"])
    en_o = {_bajo(t.nombre): t for t in origen.tablas}
    en_d = {_bajo(t.nombre): t for t in destino.tablas}
    quitar_fk, quitar, crear, columnas, indices, poner_fk, vistas = [], [], [], [], [], [], []

    for clave, t in en_d.items():
        if clave in en_o and en_o[clave].tipo == t.tipo:
            continue
        if t.tipo == "vista":
            vistas.append(Cambio("vista", "sobra", t.nombre, sql=[f"DROP VIEW {_nombre_tabla(d, t)}"]))
        else:
            quitar.append(Cambio("tabla", "sobra", t.nombre, detalle="se borra con todas sus filas", peligro=True,
                                 sql=[f"DROP TABLE {_nombre_tabla(d, t)}"]))

    for clave, t in en_o.items():
        otra = en_d.get(clave)
        if otra is None or otra.tipo != t.tipo:
            if t.tipo == "vista":
                cuerpo = _cuerpo_vista(t.sql)
                sql_vista = (f"CREATE VIEW {_nombre_tabla(d, t)} AS {cuerpo}" if cuerpo
                             else f"-- La vista «{t.nombre}» no trae su definición: créala a mano.")
                vistas.append(Cambio("vista", "falta", t.nombre, sql=[sql_vista]))
            else:
                crear.append(Cambio("tabla", "falta", t.nombre, detalle=f"{len(t.columnas)} columnas",
                                    sql=_crear_tabla(d, t)))
                if d.nombre != "sqlite":
                    for fk in t.claves_foraneas:
                        poner_fk.append(Cambio("foranea", "falta", t.nombre, ", ".join(fk.columnas),
                                               f"→ {fk.tabla}", [_foranea_sql(d, _nombre_tabla(d, t), fk,
                                                                              _nombre_fk(t, fk))]))
            continue
        if t.tipo == "vista":
            cuerpo = _cuerpo_vista(t.sql)
            if cuerpo and " ".join(cuerpo.lower().split()) != " ".join(_cuerpo_vista(otra.sql).lower().split()):
                if cuerpo:
                    sentencia = (f"CREATE OR REPLACE VIEW {_nombre_tabla(d, t)} AS {cuerpo}" if d.nombre != "sqlite"
                                 else f"DROP VIEW {_nombre_tabla(d, t)};\nCREATE VIEW {_nombre_tabla(d, t)} AS {cuerpo}")
                    vistas.append(Cambio("vista", "distinta", t.nombre, detalle="otra definición", sql=[sentencia]))
            continue
        tabla_sql = _nombre_tabla(d, otra)
        # Columnas
        c_o = {_bajo(c.nombre): c for c in t.columnas}
        c_d = {_bajo(c.nombre): c for c in otra.columnas}
        for k, c in c_d.items():
            if k not in c_o:
                columnas.append(Cambio("columna", "sobra", t.nombre, c.nombre, "se borra con sus datos", peligro=True,
                                       sql=[f"ALTER TABLE {tabla_sql} DROP COLUMN {d.comillas(c.nombre)}"]))
        for k, c in c_o.items():
            antes = c_d.get(k)
            if antes is None:
                nueva = c
                if not c.nula and c.defecto is None:
                    # Una columna obligatoria sin valor por defecto no entra en una tabla con filas.
                    nueva = Columna(c.nombre, c.tipo, True, None, c.pk, c.generada)
                columnas.append(Cambio("columna", "falta", t.nombre, c.nombre, c.tipo or "",
                                       sql=[f"ALTER TABLE {tabla_sql} ADD COLUMN {_columna_sql(d, nueva)}"]
                                       + ([f"-- «{c.nombre}» es obligatoria en el origen: rellénala y "
                                           f"luego ponle NOT NULL."] if nueva is not c else [])))
                continue
            cosas = _diferencias_columna(c, antes)
            if cosas:
                columnas.append(Cambio("columna", "distinta", t.nombre, c.nombre, "; ".join(cosas),
                                       sql=_cambiar_columna(d, otra, c, antes)))
        # Clave primaria
        pk_o, pk_d = [_bajo(c) for c in t.pk()], [_bajo(c) for c in otra.pk()]
        if pk_o != pk_d:
            sql_pk = []
            if d.nombre == "sqlite":
                sql_pk = [f"-- SQLite no cambia la clave primaria: rehaz «{t.nombre}»."]
            else:
                if pk_d:
                    sql_pk.append(f"ALTER TABLE {tabla_sql} DROP PRIMARY KEY" if d.nombre == "mysql" else
                                  f"ALTER TABLE {tabla_sql} DROP CONSTRAINT {d.comillas(otra.nombre.split('.')[-1] + '_pkey')}")
                if pk_o:
                    sql_pk.append(f"ALTER TABLE {tabla_sql} ADD PRIMARY KEY ({', '.join(d.comillas(c) for c in t.pk())})")
            columnas.append(Cambio("clave", "distinta", t.nombre, detalle=f"({', '.join(otra.pk()) or '—'}) → "
                                                                           f"({', '.join(t.pk()) or '—'})",
                                   sql=sql_pk, peligro=bool(pk_d)))
        # Índices (los que se crearon a mano; los de claves y UNIQUE van con su tabla)
        i_o = {_bajo(i.nombre): i for i in t.indices if not i.origen}
        i_d = {_bajo(i.nombre): i for i in otra.indices if not i.origen}
        for k, i in i_d.items():
            if k not in i_o:
                indices.append(Cambio("indice", "sobra", t.nombre, i.nombre, sql=[_quitar_indice(d, otra, i.nombre)]))
        for k, i in i_o.items():
            antes = i_d.get(k)
            if antes is None:
                indices.append(Cambio("indice", "falta", t.nombre, i.nombre, ", ".join(i.columnas),
                                      sql=[_indice_sql(d, otra, i)]))
            elif [_bajo(c) for c in antes.columnas] != [_bajo(c) for c in i.columnas] or antes.unico != i.unico:
                indices.append(Cambio("indice", "distinta", t.nombre, i.nombre,
                                      f"({', '.join(antes.columnas)}) → ({', '.join(i.columnas)})",
                                      sql=[_quitar_indice(d, otra, i.nombre), _indice_sql(d, otra, i)]))
        # Claves foráneas
        f_o = {_clave_fk(f): f for f in t.claves_foraneas}
        f_d = {_clave_fk(f): f for f in otra.claves_foraneas}
        for k, f in f_d.items():
            if k not in f_o:
                sql_fk = ([f"-- SQLite no quita una clave foránea: rehaz «{t.nombre}»."] if d.nombre == "sqlite" else
                          [f"-- Quita la clave foránea ({', '.join(f.columnas)}) → {f.tabla}: búscale el nombre "
                           f"en la pestaña de estructura de «{t.nombre}» y usa "
                           + ("ALTER TABLE … DROP FOREIGN KEY nombre." if d.nombre == "mysql"
                              else "ALTER TABLE … DROP CONSTRAINT nombre.")])
                quitar_fk.append(Cambio("foranea", "sobra", t.nombre, ", ".join(f.columnas), f"→ {f.tabla}", sql_fk))
        for k, f in f_o.items():
            if k not in f_d:
                sql_fk = ([f"-- SQLite no añade una clave foránea: rehaz «{t.nombre}»."] if d.nombre == "sqlite" else
                          [_foranea_sql(d, tabla_sql, f, _nombre_fk(t, f))])
                poner_fk.append(Cambio("foranea", "falta", t.nombre, ", ".join(f.columnas), f"→ {f.tabla}", sql_fk))

    return quitar_fk + [v for v in vistas if v.como == "sobra"] + quitar + crear + columnas + indices + poner_fk \
        + [v for v in vistas if v.como != "sobra"]


def script(cambios: list[Cambio], origen: str = "", destino: str = "") -> str:
    """Todo junto, listo para abrir en una consulta (con lo que borra datos avisado)."""
    if not cambios:
        return "-- Las dos bases tienen la misma estructura: no hay nada que cambiar.\n"
    lineas = [f"-- Deja «{destino}» con la estructura de «{origen}»." if origen or destino else
              "-- Migración de estructura.",
              f"-- {len(cambios)} {'cambio' if len(cambios) == 1 else 'cambios'}"
              f"{'; ' + str(sum(c.peligro for c in cambios)) + ' borran datos (Chimera pedirá confirmarlo)' if any(c.peligro for c in cambios) else ''}.",
              "-- Haz una copia de seguridad del destino antes de ejecutarlo.", ""]
    for c in cambios:
        lineas.append(f"-- {texto(c)}")
        for s in c.sql:
            lineas.append(s if s.startswith("--") else s.rstrip(";") + ";")
        lineas.append("")
    return "\n".join(lineas)


_QUE = {"tabla": "Tabla", "vista": "Vista", "columna": "Columna", "clave": "Clave primaria",
        "indice": "Índice", "foranea": "Clave foránea"}
_COMO = {"falta": "falta en el destino", "sobra": "sobra en el destino", "distinta": "es distinta"}


def texto(c: Cambio) -> str:
    sujeto = f"{_QUE[c.que]} «{c.tabla}{'.' + c.nombre if c.nombre and c.que == 'columna' else ''}»"
    if c.que in ("indice", "foranea") and c.nombre:
        sujeto = f"{_QUE[c.que]} «{c.nombre}» de «{c.tabla}»"
    return f"{sujeto} {_COMO[c.como]}" + (f": {c.detalle}" if c.detalle else "")


def para_qml(cambios: list[Cambio]) -> list[dict]:
    return [{"que": c.que, "como": c.como, "tabla": c.tabla, "nombre": c.nombre, "detalle": c.detalle,
             "texto": texto(c), "sql": ";\n".join(s.rstrip(";") for s in c.sql), "peligro": c.peligro}
            for c in cambios]
