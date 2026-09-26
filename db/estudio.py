"""
estudio.py — estudiar una base: cómo son los datos de cada columna y qué tiene mal.

`perfil(motor, tabla)`: por columna, nulos, distintos, mínimo, máximo, media (si es
un número) y los valores que más se repiten, sobre las primeras `LIMITE` filas: en
una tabla de cien millones, leerla entera para esto no compensa.

`salud(motor, esquema)`: lo que conviene arreglar, de más a menos grave. Lo común
sale del esquema (tablas sin clave, claves foráneas sin índice, índices que sobran);
lo de cada motor lo añade él con `revisar_salud()` si lo tiene (SQLite: integridad y
filas huérfanas; PostgreSQL: índices sin usar; MySQL: tablas que no son InnoDB).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

from .dialectos import POR_MOTOR, SQLITE
from .esquema import Esquema, Tabla
from .motores.base import ErrorDeBase

LIMITE = 200_000
MAS_REPETIDOS = 5

GRAVE, AVISO, NOTA = "grave", "aviso", "nota"
_ORDEN = {GRAVE: 0, AVISO: 1, NOTA: 2}

_NUMERICOS = ("int", "real", "floa", "doub", "numeric", "decimal", "money", "serial")


def es_numerico(tipo: str) -> bool:
    t = tipo.lower()
    return any(p in t for p in _NUMERICOS) and "interval" not in t and "point" not in t


@dataclass
class Hallazgo:
    nivel: str          # grave · aviso · nota
    tabla: str
    titulo: str
    detalle: str = ""
    vista: str = "estructura"      # dónde se mira: «estructura» o «datos»


# ── perfil de columnas ──────────────────────────────────────────────────────
def _una(motor, sql: str) -> list:
    return motor.ejecutar(sql, 10).filas


def si_cancelada(motor, e: Exception) -> None:
    """Cancelar corta el estudio entero: no es un fallo que se pueda saltar y seguir."""
    error = e if isinstance(e, ErrorDeBase) or not hasattr(motor, "_error") else motor._error(e)
    if getattr(error, "cancelada", False):
        raise error from None


def _sin_transaccion(motor) -> None:
    """El perfil prueba y, si un tipo no se deja comparar, reintenta: en PostgreSQL ese
    error abortaría la transacción que el usuario tenga a medias en el editor."""
    if getattr(motor, "en_transaccion", False):
        raise ErrorDeBase("Hay una transacción abierta en el editor: termínala (COMMIT o ROLLBACK) "
                          "antes de estudiar la base.")


def perfil(motor, info: Tabla, limite: int = LIMITE) -> dict:
    """{filas, muestra, columnas: [{nombre, tipo, nulos, distintos, minimo, maximo, media,
    repetidos: [{valor, veces, filtro}]}]}. `filtro` es la condición para ver esas filas."""
    _sin_transaccion(motor)
    d = POR_MOTOR.get(getattr(motor, "nombre", "sqlite"), SQLITE)
    origen =f"(SELECT * FROM {info.nombre_sql or d.comillas(info.nombre)} LIMIT {int(limite)}) muestra"
    filas = int(_una(motor, f"SELECT count(*) FROM {origen}")[0][0])
    salida = {"filas": filas, "muestra": filas >= limite, "limite": limite, "columnas": []}
    for c in info.columnas:
        col = d.comillas(c.nombre)
        numerica = es_numerico(c.tipo)
        texto = f"CAST({col} AS {'CHAR' if d.nombre == 'mysql' else 'TEXT'})"
        datos = {"nombre": c.nombre, "tipo": c.tipo, "nulos": 0, "distintos": None, "minimo": None,
                 "maximo": None, "media": None, "repetidos": [], "error": ""}
        # Algunos tipos (json de PostgreSQL, binarios) no se comparan: entonces, como texto.
        for expresion in (col, texto):
            try:
                media = f", avg({expresion})" if numerica and expresion == col else ""
                fila = _una(motor, f"SELECT count({expresion}), count(DISTINCT {expresion}), "
                                   f"min({expresion}), max({expresion}){media} FROM {origen}")[0]
                datos.update(nulos=filas - int(fila[0]), distintos=int(fila[1]), minimo=fila[2], maximo=fila[3],
                             media=fila[4] if media else None)
                repetidos = _una(motor, f"SELECT {expresion}, count(*) FROM {origen} GROUP BY {expresion} "
                                        f"ORDER BY count(*) DESC, {expresion} LIMIT {MAS_REPETIDOS}")
                datos["repetidos"] = [{"valor": v, "veces": int(n),
                                       "filtro": f"{col} IS NULL" if v is None else f"{col} = {d.literal(v)}"}
                                      for v, n in repetidos]
                datos["error"] = ""
                break
            except ErrorDeBase as e:
                if e.cancelada:
                    raise
                datos["error"] = e.mensaje
        salida["columnas"].append(datos)
    return salida


# ── salud ───────────────────────────────────────────────────────────────────
def _cubierta(columnas: list[str], indices) -> bool:
    """¿Hay un índice (o la clave primaria) que empiece por estas columnas?"""
    buscadas = [c.lower() for c in columnas]
    return any([c.lower() for c in i.columnas[:len(buscadas)]] == buscadas for i in indices)


def sostiene_foranea(esquema: Esquema, tabla: str, indice: str) -> bool:
    """¿Es el índice de una clave foránea? Aunque ninguna consulta lo use, se usa al borrar en
    la tabla madre: proponer quitarlo contradiría el aviso de «clave foránea sin índice»."""
    t = esquema.tabla(tabla)
    i = next((i for i in t.indices if i.nombre == indice), None) if t else None
    return i is not None and any(_cubierta(fk.columnas, [i]) for fk in t.claves_foraneas)


def _vacia(motor, esquema: Esquema, t: Tabla, filas: dict) -> bool:
    """En SQLite el recuento es exacto. En un servidor, un 0 (o nada) de las estadísticas
    puede ser una tabla recién llenada que aún no se ha analizado: se mira de verdad."""
    n = filas.get(t.nombre)
    if esquema.motor == "sqlite" or n not in (0, None):
        return n == 0
    try:
        return not _una(motor, f"SELECT 1 FROM {t.nombre_sql} LIMIT 1")
    except ErrorDeBase as e:
        si_cancelada(motor, e)
        return False


def salud(motor, esquema: Esquema) -> dict:
    _sin_transaccion(motor)
    hallazgos: list[Hallazgo] = []
    tablas =[t for t in esquema.tablas if t.tipo == "tabla" and not t.virtual]
    # Lo de cada motor va aparte: sin permiso para leer estadísticas, el resto del informe sigue valiendo.
    try:
        filas = motor.filas_aproximadas()
    except Exception as e:
        si_cancelada(motor, e)
        filas = {}
    for t in tablas:
        if not t.pk() and not t.sin_rowid:
            hallazgos.append(Hallazgo(AVISO, t.nombre, "Sin clave primaria",
                                      "Nada distingue una fila de otra idéntica: se cuelan duplicados, y en un "
                                      "servidor DB no la deja editar." if esquema.motor != "sqlite" else
                                      "Nada distingue una fila de otra idéntica: se cuelan duplicados (DB la "
                                      "edita por su rowid, que puede cambiar con un VACUUM)."))
        for fk in t.claves_foraneas:
            if not _cubierta(fk.columnas, t.indices):
                hallazgos.append(Hallazgo(AVISO, t.nombre, f"Clave foránea sin índice: {', '.join(fk.columnas)}",
                                          f"Borrar o cambiar una fila de «{fk.tabla}» obliga a recorrer «{t.nombre}» "
                                          f"entera, y los JOIN por esa columna son lentos."))
        normales = [i for i in t.indices if i.origen != "pk"]
        for i in normales:
            for otro in t.indices:
                if otro is i or i.unico:
                    continue
                if len(otro.columnas) > len(i.columnas) and \
                        [c.lower() for c in otro.columnas[:len(i.columnas)]] == [c.lower() for c in i.columnas]:
                    hallazgos.append(Hallazgo(NOTA, t.nombre, f"Índice que sobra: {i.nombre}",
                                              f"«{otro.nombre}» ({', '.join(otro.columnas)}) ya empieza por las "
                                              f"mismas columnas: ocupa sitio y frena cada escritura."))
                    break
        if _vacia(motor, esquema, t, filas):
            hallazgos.append(Hallazgo(NOTA, t.nombre, "Tabla vacía", "", "datos"))
    revisar = getattr(motor, "revisar_salud", None)
    if revisar is not None:
        try:
            hallazgos += revisar(esquema)
        except Exception as e:
            si_cancelada(motor, e)
            hallazgos.append(Hallazgo(NOTA, "", "Comprobaciones del motor sin hacer",
                                      getattr(e, "mensaje", "") or str(e) or type(e).__name__, ""))
    hallazgos.sort(key=lambda h: (_ORDEN[h.nivel], h.tabla.lower(), h.titulo))
    vistas = sum(1 for t in esquema.tablas if t.tipo == "vista")
    return {
        "resumen": {"tablas": len(tablas), "vistas": vistas,
                    "filas": sum(n for n in filas.values() if n and n > 0),
                    "indices": sum(len([i for i in t.indices if i.origen != "pk"]) for t in tablas),
                    "foraneas": sum(len(t.claves_foraneas) for t in tablas),
                    "aproximadas": esquema.motor != "sqlite"},
        "hallazgos": [asdict(h) for h in hallazgos],
        "tamanos": sorted(({"tabla": k, "filas": v} for k, v in filas.items() if v is not None and v >= 0),
                          key=lambda x: -x["filas"])[:12],
    }
