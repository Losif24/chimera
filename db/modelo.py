"""
modelo.py — la base contada como texto: el modelo relacional (como se escribe en clase: la
clave subrayada, las foráneas en cursiva), el diccionario de datos, el SQL que la crea y los
formatos de las herramientas de diagramas (Mermaid, DBML, PlantUML).

Todo sale de `Esquema`, sin tocar la base. Las fechas, en la hora local del equipo.
"""
from __future__ import annotations

import datetime
import html
import re
import unicodedata

from . import diagrama as D
from . import panorama
from .completar import citar
from .esquema import ClaveForanea, Esquema, Tabla

#: formato → (lo que se lee en el menú, extensión del archivo).
FORMATOS = {
    "relacional": ("Modelo relacional (texto)", "txt"),
    "relacional_md": ("Modelo relacional (Markdown)", "md"),
    "relacional_html": ("Modelo relacional (HTML)", "html"),
    "diccionario_md": ("Diccionario de datos (Markdown)", "md"),
    "diccionario_html": ("Diccionario de datos (HTML)", "html"),
    "sql": ("SQL que la crea (CREATE TABLE)", "sql"),
    "mermaid": ("Mermaid (erDiagram)", "mmd"),
    "dbml": ("DBML (dbdiagram.io)", "dbml"),
    "plantuml": ("PlantUML", "puml"),
}
_MOTORES = {"sqlite": "SQLite", "postgres": "PostgreSQL", "mysql": "MySQL"}
_SIMPLE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*$")


def _ahora() -> str:
    return datetime.datetime.now().strftime("%d/%m/%Y %H:%M")


def _miles(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def ordenadas(esquema: Esquema) -> list[Tabla]:
    """Las tablas con las madres antes que las hijas (un ciclo se corta donde se detecta)."""
    tablas = [t for t in esquema.tablas if t.tipo == "tabla"]
    capa = D._capas(tablas, lambda t: D._madres(esquema, t))
    return sorted(tablas, key=lambda t: (capa[t.nombre.lower()], t.nombre.lower()))


def _destino(esquema: Esquema, fk: ClaveForanea) -> tuple[str, list[str]]:
    """A qué tabla y columnas apunta la foránea (sin columnas escritas: a la clave de la madre)."""
    m = esquema.tabla(fk.tabla)
    columnas = [c for c in fk.a_columnas if c] or (m.pk() if m else [])
    return (m.nombre if m else fk.tabla), columnas


def _unicas(t: Tabla) -> list[list[str]]:
    """Los UNIQUE de la tabla (índices únicos que no son la clave), con sus columnas en orden."""
    pk = {c.lower() for c in t.pk()}
    vistas, salida = [], []
    for i in t.indices:
        grupo = {c.lower() for c in i.columnas}
        if i.unico and grupo != pk and grupo not in vistas:
            vistas.append(grupo)
            salida.append(list(i.columnas))
    return salida


def _identifica(t: Tabla, fk: ClaveForanea) -> bool:
    """La foránea es parte de la clave de la hija (relación identificadora)."""
    pk = {c.lower() for c in t.pk()}
    return bool(pk) and {c.lower() for c in fk.columnas} <= pk


def relaciones(esquema: Esquema, deducidas: bool = False) -> list[dict]:
    """Cada tabla como relación: sus atributos (clave, foránea, única, nula), a quién apunta y
    quién la apunta. Es lo que enseña la vista «Modelo relacional». Con `deducidas`, también
    las que no se declaran pero el nombre delata («id_cliente» → cliente), marcadas así."""
    entrantes: dict[str, list[dict]] = {}
    for t in esquema.tablas:
        for fk in t.claves_foraneas:
            nombre, _ = _destino(esquema, fk)
            entrantes.setdefault(nombre.lower(), []).append({"tabla": t.nombre, "columnas": fk.columnas})
    salida = []
    for t in ordenadas(esquema):
        destino_de = {}
        for fk in t.claves_foraneas:
            nombre, cols = _destino(esquema, fk)
            for k, c in enumerate(fk.columnas):
                destino_de.setdefault(c.lower(), nombre + (f".{cols[k]}" if k < len(cols) else ""))
        unicas = _unicas(t)
        sueltas = {g[0].lower() for g in unicas if len(g) == 1}
        atributos = [{"nombre": c.nombre, "tipo": c.tipo, "pk": bool(c.pk), "fk": c.nombre.lower() in destino_de,
                      "destino": destino_de.get(c.nombre.lower(), ""), "unica": c.nombre.lower() in sueltas,
                      "nula": c.nula, "defecto": c.defecto, "generada": c.generada} for c in t.columnas]
        foraneas = []
        for fk in t.claves_foraneas:
            nombre, cols = _destino(esquema, fk)
            foraneas.append({"columnas": fk.columnas, "tabla": nombre, "aColumnas": cols,
                             "alBorrar": fk.al_borrar or "NO ACTION", "alCambiar": fk.al_cambiar or "NO ACTION",
                             "existe": esquema.tabla(fk.tabla) is not None})
        salida.append({"nombre": t.nombre, "atributos": atributos, "clave": t.pk(), "foraneas": foraneas,
                       "unicas": unicas, "referenciadaPor": entrantes.get(t.nombre.lower(), []),
                       "indices": [{"nombre": i.nombre, "columnas": i.columnas, "unico": i.unico}
                                   for i in t.indices if not i.origen]})
    if deducidas:
        _sumar_deducidas(esquema, salida)
    return salida


def _sumar_deducidas(esquema: Esquema, salida: list[dict]) -> None:
    por = {r["nombre"].lower(): r for r in salida}
    for d in panorama.relaciones(esquema):
        hija, madre = por.get(d["desde"].lower()), por.get(d["hacia"].lower())
        if d["tipo"] != "deducida" or hija is None or madre is None:
            continue
        hija["foraneas"].append({"columnas": d["columnas"], "tabla": madre["nombre"], "aColumnas": d["a_columnas"],
                                 "alBorrar": "", "alCambiar": "", "existe": True, "deducida": True,
                                 "motivo": d["motivo"]})
        for a in hija["atributos"]:
            if a["nombre"].lower() == d["columnas"][0].lower():
                a["deducida"] = f"{madre['nombre']}.{d['a_columnas'][0]}"
        madre["referenciadaPor"].append({"tabla": hija["nombre"], "columnas": d["columnas"], "deducida": True})


# ── el modelo relacional ────────────────────────────────────────────────────
def _lista(t: Tabla, marcar) -> str:
    foraneas = {c.lower() for fk in t.claves_foraneas for c in fk.columnas}
    return ", ".join(marcar(c.nombre, bool(c.pk), c.nombre.lower() in foraneas) for c in t.columnas)


def texto(esquema: Esquema, titulo: str = "") -> str:
    lineas = [f"Modelo relacional{' — ' + titulo if titulo else ''}", ""]
    for t in ordenadas(esquema):
        lineas.append(f"{t.nombre} ({_lista(t, lambda n, pk, fk: n)})")
        lineas.append(f"    Clave primaria: {', '.join(t.pk())}" if t.pk() else "    (sin clave primaria)")
        for fk in t.claves_foraneas:
            nombre, cols = _destino(esquema, fk)
            lineas.append(f"    Clave foránea: {', '.join(fk.columnas)} → {nombre} ({', '.join(cols)})")
        for g in _unicas(t):
            lineas.append(f"    Única: {', '.join(g)}")
        lineas.append("")
    return "\n".join(lineas).rstrip() + "\n"


def markdown(esquema: Esquema, titulo: str = "") -> str:
    def md(n: str) -> str:
        return n.replace("*", r"\*").replace("_", r"\_")

    def marcar(n: str, pk: bool, fk: bool) -> str:
        n = f"*{md(n)}*" if fk else md(n)
        return f"<u>{n}</u>" if pk else n

    lineas = [f"# Modelo relacional{' — ' + titulo if titulo else ''}", ""]
    for t in ordenadas(esquema):
        lineas.append(f"**{md(t.nombre)}** ({_lista(t, marcar)})")
        lineas.append("")
        for fk in t.claves_foraneas:
            nombre, cols = _destino(esquema, fk)
            lineas.append(f"- *{md(', '.join(fk.columnas))}* → **{md(nombre)}** ({md(', '.join(cols))})")
        for g in _unicas(t):
            lineas.append(f"- Única: {md(', '.join(g))}")
        if t.claves_foraneas or _unicas(t):
            lineas.append("")
    lineas.append("_Subrayado: clave primaria · cursiva: clave foránea._")
    return "\n".join(lineas) + "\n"


def html_relacional(esquema: Esquema, titulo: str = "", documento: bool = True) -> str:
    """En HTML (para pegar en Word o Docs con el formato: subrayados y cursivas)."""
    e = html.escape

    def marcar(n: str, pk: bool, fk: bool) -> str:
        n = f"<i>{e(n)}</i>" if fk else e(n)
        return f"<u>{n}</u>" if pk else n

    partes = [f"<h2>Modelo relacional{' — ' + e(titulo) if titulo else ''}</h2>"]
    for t in ordenadas(esquema):
        partes.append(f"<p style=\"margin:10px 0 2px\"><b>{e(t.nombre)}</b> ({_lista(t, marcar)})</p>")
        for fk in t.claves_foraneas:
            nombre, cols = _destino(esquema, fk)
            partes.append(f"<p style=\"margin:0 0 0 24px\"><i>{e(', '.join(fk.columnas))}</i> → "
                          f"<b>{e(nombre)}</b> ({e(', '.join(cols))})</p>")
        for g in _unicas(t):
            partes.append(f"<p style=\"margin:0 0 0 24px\">Única: {e(', '.join(g))}</p>")
    partes.append("<p style=\"margin-top:14px\"><small>Subrayado: clave primaria · cursiva: clave foránea.</small></p>")
    return _documento("\n".join(partes), "Modelo relacional", titulo) if documento else "\n".join(partes)


def _documento(cuerpo: str, que: str, titulo: str) -> str:
    return ("<!doctype html>\n<html lang=\"es\"><head><meta charset=\"utf-8\">"
            f"<title>{html.escape(que + (' — ' + titulo if titulo else ''))}</title>"
            "<style>body{font:14px/1.5 system-ui,sans-serif;color:#111;max-width:980px;margin:32px auto;"
            "padding:0 20px}table{border-collapse:collapse;width:100%;margin:6px 0 4px;font-size:13px}"
            "th,td{border:1px solid #999;padding:3px 8px;text-align:left;vertical-align:top}"
            "th{background:#eee}code{font:12px ui-monospace,Consolas,monospace}"
            "h2{margin:28px 0 4px;font-size:17px}p.n{color:#555;margin:2px 0}</style>"
            f"</head><body>\n{cuerpo}\n</body></html>\n")


# ── el diccionario de datos ─────────────────────────────────────────────────
def _claves(t: Tabla) -> dict[str, list[str]]:
    """Por columna: PK, FK, UQ (lo que va en la columna «Clave» del diccionario)."""
    marcas: dict[str, list[str]] = {}
    for c in t.pk():
        marcas.setdefault(c.lower(), []).append("PK")
    for fk in t.claves_foraneas:
        for c in fk.columnas:
            if "FK" not in marcas.get(c.lower(), []):
                marcas.setdefault(c.lower(), []).append("FK")
    for g in _unicas(t):
        if len(g) == 1:
            marcas.setdefault(g[0].lower(), []).append("UQ")
    return marcas


def _filas_diccionario(esquema: Esquema, t: Tabla) -> list[list[str]]:
    marcas = _claves(t)
    destino_de = {}
    for fk in t.claves_foraneas:
        nombre, cols = _destino(esquema, fk)
        for k, c in enumerate(fk.columnas):
            destino_de[c.lower()] = nombre + (f" ({cols[k]})" if k < len(cols) else "")
    return [[str(i), c.nombre, c.tipo or "—", "Sí" if c.nula and not c.pk else "No",
             c.defecto if c.defecto is not None else "", ", ".join(marcas.get(c.nombre.lower(), [])),
             destino_de.get(c.nombre.lower(), ""), ""] for i, c in enumerate(t.columnas, 1)]


_CABECERA = ["#", "Columna", "Tipo", "Nula", "Por defecto", "Clave", "Referencia", "Descripción"]


def _resumen(esquema: Esquema) -> str:
    tablas = sum(1 for t in esquema.tablas if t.tipo == "tabla")
    vistas = sum(1 for t in esquema.tablas if t.tipo == "vista")
    partes = [_MOTORES.get(esquema.motor, esquema.motor), f"{tablas} tabla{'s' if tablas != 1 else ''}"]
    if vistas:
        partes.append(f"{vistas} vista{'s' if vistas != 1 else ''}")
    return " · ".join(partes + [_ahora()])


def _notas(esquema: Esquema, t: Tabla, filas: dict | None) -> list[str]:
    notas = []
    n = (filas or {}).get(t.nombre)
    if isinstance(n, int) and n >= 0:
        notas.append(f"Filas: {_miles(n)}" + (" (aprox.)" if esquema.motor != "sqlite" else ""))
    for i in t.indices:
        if not i.origen:
            notas.append(f"Índice{' único' if i.unico else ''} {i.nombre}: {', '.join(i.columnas)}")
    multiples = [g for g in _unicas(t) if len(g) > 1]
    for g in multiples:
        notas.append(f"Única (juntas): {', '.join(g)}")
    entrantes = [f"{o.nombre} ({', '.join(fk.columnas)})" for o in esquema.tablas for fk in o.claves_foraneas
                 if esquema.tabla(fk.tabla) is t]
    if entrantes:
        notas.append("La referencian: " + "; ".join(entrantes))
    if t.disparadores:
        notas.append("Disparadores: " + ", ".join(t.disparadores))
    return notas


def diccionario_md(esquema: Esquema, titulo: str = "", filas: dict | None = None) -> str:
    def celda(v: str) -> str:
        return v.replace("|", r"\|").replace("\n", " ")

    lineas = [f"# Diccionario de datos{' — ' + titulo if titulo else ''}", "", _resumen(esquema), ""]
    for t in ordenadas(esquema) + [t for t in esquema.tablas if t.tipo == "vista"]:
        lineas += [f"## {t.nombre}" + (" (vista)" if t.tipo == "vista" else ""), ""]
        lineas.append("| " + " | ".join(_CABECERA) + " |")
        lineas.append("|" + "---|" * len(_CABECERA))
        for f in _filas_diccionario(esquema, t):
            lineas.append("| " + " | ".join(celda(v) for v in f) + " |")
        notas = _notas(esquema, t, filas)
        if notas:
            lineas += [""] + [f"- {n}" for n in notas]
        lineas.append("")
    return "\n".join(lineas)


def diccionario_html(esquema: Esquema, titulo: str = "", filas: dict | None = None, documento: bool = True) -> str:
    e = html.escape
    partes = [f"<h1 style=\"font-size:22px\">Diccionario de datos{' — ' + e(titulo) if titulo else ''}</h1>",
              f"<p class=\"n\">{e(_resumen(esquema))}</p>"]
    for t in ordenadas(esquema) + [t for t in esquema.tablas if t.tipo == "vista"]:
        partes.append(f"<h2>{e(t.nombre)}{' <small>(vista)</small>' if t.tipo == 'vista' else ''}</h2>")
        partes.append("<table><tr>" + "".join(f"<th>{e(c)}</th>" for c in _CABECERA) + "</tr>")
        for f in _filas_diccionario(esquema, t):
            celdas = [e(v) for v in f]
            celdas[2] = f"<code>{celdas[2]}</code>"
            if f[4]:
                celdas[4] = f"<code>{celdas[4]}</code>"
            partes.append("<tr>" + "".join(f"<td>{v}</td>" for v in celdas) + "</tr>")
        partes.append("</table>")
        partes += [f"<p class=\"n\">{e(n)}</p>" for n in _notas(esquema, t, filas)]
    cuerpo = "\n".join(partes)
    return _documento(cuerpo, "Diccionario de datos", titulo) if documento else cuerpo


# ── el SQL que la crea ──────────────────────────────────────────────────────
def _crear(esquema: Esquema, t: Tabla) -> str:
    """CREATE TABLE reconstruido de la estructura (cuando la base no da el original)."""
    q = lambda n: citar(n, esquema.motor)      # noqa: E731
    lineas = []
    for c in t.columnas:
        partes = [q(c.nombre)] + ([c.tipo] if c.tipo else []) + ([] if c.nula else ["NOT NULL"])
        if c.defecto is not None:
            partes.append("DEFAULT " + c.defecto)
        lineas.append(" ".join(partes))
    if t.pk():
        lineas.append(f"PRIMARY KEY ({', '.join(q(c) for c in t.pk())})")
    for i in t.indices:
        if i.unico and i.origen == "unique":
            lineas.append(f"UNIQUE ({', '.join(q(c) for c in i.columnas)})")
    for fk in t.claves_foraneas:
        m = esquema.tabla(fk.tabla)
        nombre, cols = _destino(esquema, fk)
        s = (f"FOREIGN KEY ({', '.join(q(c) for c in fk.columnas)}) REFERENCES "
             f"{m.nombre_sql if m is not None and m.nombre_sql else q(nombre)}")
        if cols:
            s += f" ({', '.join(q(c) for c in cols)})"
        for regla, valor in (("ON DELETE", fk.al_borrar), ("ON UPDATE", fk.al_cambiar)):
            if valor and valor.upper() != "NO ACTION":
                s += f" {regla} {valor.upper()}"
        lineas.append(s)
    return f"CREATE TABLE {t.nombre_sql or q(t.nombre)} (\n    " + ",\n    ".join(lineas) + "\n);"


def sql(esquema: Esquema, titulo: str = "") -> str:
    """Las tablas en orden de creación (madres primero), sus índices y las vistas."""
    partes = [f"-- {titulo + ' · ' if titulo else ''}{_resumen(esquema)}"]
    reconstruidas = False
    for t in ordenadas(esquema):
        original = (t.sql or "").strip()
        if original.upper().startswith("CREATE"):
            partes.append(original.rstrip(";") + ";")
        else:
            partes.append(_crear(esquema, t))
            reconstruidas = True
        for i in t.indices:
            if not i.origen and "(expresión)" not in i.columnas:
                partes.append(f"CREATE {'UNIQUE ' if i.unico else ''}INDEX {citar(i.nombre, esquema.motor)} "
                              f"ON {t.nombre_sql or citar(t.nombre, esquema.motor)} "
                              f"({', '.join(citar(c, esquema.motor) for c in i.columnas)});")
    for t in esquema.tablas:
        if t.tipo == "vista" and (t.sql or "").strip():
            partes.append(t.sql.strip().rstrip(";") + ";")
    if reconstruidas:
        partes.insert(1, "-- Reconstruido de la estructura: sin CHECK, secuencias ni disparadores.")
    return "\n\n".join(partes) + "\n"


# ── Mermaid, DBML y PlantUML ────────────────────────────────────────────────
def _ascii(texto: str) -> str:
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")


def _ident(texto: str) -> str:
    """Un nombre que esos formatos aceptan sin comillas: letras sin tilde, cifras y _."""
    limpio = re.sub(r"[^A-Za-z0-9_]", "_", _ascii(texto)) or "t"
    return "t_" + limpio if limpio[0].isdigit() else limpio


def _extremos(t: Tabla, fk: ClaveForanea) -> tuple[str, str]:
    """Pata de gallo: el lado de la madre (|| siempre una, |o quizá ninguna) y el de la hija
    (o{ varias, o| a lo sumo una)."""
    propias = {c.lower() for c in fk.columnas}
    nulas = {c.nombre.lower() for c in t.columnas if c.nula and not c.pk}
    madre = "|o" if propias & nulas else "||"
    hija = "o|" if propias in D.unicas(t) else "o{"
    return madre, hija


def mermaid(esquema: Esquema, titulo: str = "") -> str:
    def tipo(t: str) -> str:
        t = re.sub(r"\s*\([^)]*,[^)]*\)", "", _ascii(t or ""))
        t = re.sub(r"[^A-Za-z0-9_()\[\]-]", "_", t.strip())
        return t if t and t[0].isalpha() else "ANY"

    lineas = ["erDiagram"] if not titulo else ["---", f"title: {titulo}", "---", "erDiagram"]
    for t in ordenadas(esquema):
        for fk in t.claves_foraneas:
            m = esquema.tabla(fk.tabla)
            if m is None:
                continue
            izq, der = _extremos(t, fk)
            raya = "--" if _identifica(t, fk) else ".."
            lineas.append(f"    {_ident(m.nombre)} {izq}{raya}{der} {_ident(t.nombre)} : \"{', '.join(fk.columnas)}\"")
    for t in ordenadas(esquema):
        marcas = _claves(t)
        lineas.append(f"    {_ident(t.nombre)} {{")
        for c in t.columnas:
            claves = ", ".join("UK" if m == "UQ" else m for m in marcas.get(c.nombre.lower(), []))
            lineas.append(f"        {tipo(c.tipo)} {_ident(c.nombre)}{' ' + claves if claves else ''}")
        lineas.append("    }")
    return "\n".join(lineas) + "\n"


def _dbml_nombre(texto: str) -> str:
    return texto if _SIMPLE.match(texto) else '"' + texto.replace('"', '\\"') + '"'


def _dbml_tabla(t: Tabla) -> str:
    if t.esquema and t.nombre.lower().startswith(t.esquema.lower() + "."):
        return _dbml_nombre(t.esquema) + "." + _dbml_nombre(t.nombre[len(t.esquema) + 1:])
    return _dbml_nombre(t.nombre)


def _dbml_defecto(d: str) -> str:
    d = d.strip()
    m = re.match(r"^('(?:[^']|'')*')::[\w\s\"]+$", d)       # 'activo'::character varying
    if m:
        d = m.group(1)
    if re.fullmatch(r"-?\d+(\.\d+)?", d) or d.startswith("'") and d.endswith("'"):
        return d
    if d.upper() in ("TRUE", "FALSE", "NULL"):
        return d.lower()
    return "`" + d.replace("`", "'") + "`"


def dbml(esquema: Esquema, titulo: str = "") -> str:
    reglas = {"CASCADE": "cascade", "SET NULL": "set null", "SET DEFAULT": "set default", "RESTRICT": "restrict"}
    partes = [f"// {titulo + ' · ' if titulo else ''}{_resumen(esquema)}"]
    refs = []
    for t in ordenadas(esquema):
        pk = t.pk()
        sueltas = {g[0].lower() for g in _unicas(t) if len(g) == 1}
        filas = [f"Table {_dbml_tabla(t)} {{"]
        for c in t.columnas:
            ajustes = []
            if len(pk) == 1 and c.pk:
                ajustes.append("pk")
            elif not c.nula:
                ajustes.append("not null")
            if c.nombre.lower() in sueltas:
                ajustes.append("unique")
            if c.defecto is not None:
                ajustes.append("default: " + _dbml_defecto(c.defecto))
            tipo = c.tipo or "any"
            tipo = tipo if re.fullmatch(r"[A-Za-z_]\w*(\([\d, ]*\))?(\[\])?", tipo) else f'"{tipo}"'
            filas.append(f"  {_dbml_nombre(c.nombre)} {tipo}" + (f" [{', '.join(ajustes)}]" if ajustes else ""))
        indices = []
        if len(pk) > 1:
            indices.append(f"    ({', '.join(_dbml_nombre(c) for c in pk)}) [pk]")
        for g in _unicas(t):
            if len(g) > 1:
                indices.append(f"    ({', '.join(_dbml_nombre(c) for c in g)}) [unique]")
        for i in t.indices:
            if not i.origen and not i.unico and "(expresión)" not in i.columnas:
                indices.append(f"    ({', '.join(_dbml_nombre(c) for c in i.columnas)}) [name: '{i.nombre}']")
        if indices:
            filas += ["", "  indexes {"] + indices + ["  }"]
        partes.append("\n".join(filas + ["}"]))
        for fk in t.claves_foraneas:
            m = esquema.tabla(fk.tabla)
            if m is None:
                continue
            _, cols = _destino(esquema, fk)
            de = ", ".join(_dbml_nombre(c) for c in fk.columnas)
            a = ", ".join(_dbml_nombre(c) for c in cols)
            de, a = (de, a) if len(fk.columnas) == 1 else (f"({de})", f"({a})")
            signo = "-" if _extremos(t, fk)[1] == "o|" else ">"
            ajustes = [f"{k}: {reglas[v.upper()]}" for k, v in (("delete", fk.al_borrar), ("update", fk.al_cambiar))
                       if v and v.upper() in reglas]
            refs.append(f"Ref: {_dbml_tabla(t)}.{de} {signo} {_dbml_tabla(m)}.{a}"
                        + (f" [{', '.join(ajustes)}]" if ajustes else ""))
    return "\n\n".join(partes + (["\n".join(refs)] if refs else [])) + "\n"


def plantuml(esquema: Esquema, titulo: str = "") -> str:
    lineas = ["@startuml", f"' {titulo + ' · ' if titulo else ''}{_resumen(esquema)}",
              "hide circle", "skinparam linetype ortho", ""]
    if titulo:
        lineas.insert(1, f"title {titulo}")
    for t in ordenadas(esquema):
        marcas = _claves(t)
        pk = {c.lower() for c in t.pk()}
        lineas.append(f"entity \"{t.nombre}\" as {_ident(t.nombre)} {{")
        cabeza = [c for c in t.columnas if c.nombre.lower() in pk]
        resto = [c for c in t.columnas if c.nombre.lower() not in pk]
        for grupo, separar in ((cabeza, bool(cabeza)), (resto, False)):
            for c in grupo:
                obligatoria = "* " if not c.nula or c.pk else "  "
                etiquetas = "".join(f" <<{m}>>" for m in marcas.get(c.nombre.lower(), []))
                lineas.append(f"  {obligatoria}{c.nombre} : {c.tipo or '—'}{etiquetas}")
            if separar:
                lineas.append("  --")
        lineas += ["}", ""]
    for t in ordenadas(esquema):
        for fk in t.claves_foraneas:
            m = esquema.tabla(fk.tabla)
            if m is None:
                continue
            izq, der = _extremos(t, fk)
            raya = "--" if _identifica(t, fk) else ".."
            lineas.append(f"{_ident(m.nombre)} {izq}{raya}{der} {_ident(t.nombre)} : {', '.join(fk.columnas)}")
    return "\n".join(lineas + ["@enduml"]) + "\n"


def exportar(esquema: Esquema, formato: str, titulo: str = "", filas: dict | None = None) -> tuple[str, str]:
    """(texto, extensión) del formato pedido; ValueError si no existe."""
    if formato not in FORMATOS:
        raise ValueError(f"Formato desconocido: {formato}")
    hacer = {"relacional": lambda: texto(esquema, titulo), "relacional_md": lambda: markdown(esquema, titulo),
             "relacional_html": lambda: html_relacional(esquema, titulo),
             "diccionario_md": lambda: diccionario_md(esquema, titulo, filas),
             "diccionario_html": lambda: diccionario_html(esquema, titulo, filas),
             "sql": lambda: sql(esquema, titulo), "mermaid": lambda: mermaid(esquema, titulo),
             "dbml": lambda: dbml(esquema, titulo), "plantuml": lambda: plantuml(esquema, titulo)}
    return hacer[formato](), FORMATOS[formato][1]
