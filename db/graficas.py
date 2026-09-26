"""
graficas.py — de «qué quiero ver» a una consulta que agrupa, y de su resultado a lo que se dibuja.

Se eligen columnas (eje, medida, serie) y cómo agrupar; el SQL se genera a la vista y
se puede editar. Tres reglas:

- Los nombres salen SÓLO del esquema de la tabla y van con las comillas de su motor:
  lo que llega de la ventana no se pega en el SQL (sin inyección).
- Una gráfica nunca escribe: una sola sentencia, de lectura, y se ejecuta con
  `leer_solo` (el propio motor rechaza cualquier escritura escondida).
- Cada barra (o punto) trae su `filtro`: la condición WHERE que enseña sus filas en
  la tabla, que es donde se edita.
"""
from __future__ import annotations

import datetime
import decimal
import math
import re
from dataclasses import asdict, dataclass, field

from . import sql as dbsql
from .dialectos import POR_MOTOR, SQLITE, Dialecto
from .esquema import Tabla
from .estudio import es_numerico
from .motores.base import ErrorDeBase

TIPOS = ("barras", "lineas", "puntos")
#: Cómo se agrupa el eje X: tal cual, por fecha o en intervalos (un histograma).
AGRUPAR = ("", "dia", "semana", "mes", "anio", "intervalos")
MEDIDAS = {"cuenta": "count", "distintos": "count", "suma": "sum", "media": "avg", "minimo": "min", "maximo": "max"}
NOMBRE_MEDIDA = {"cuenta": "filas", "distintos": "distintos de", "suma": "suma de", "media": "media de",
                 "minimo": "mínimo de", "maximo": "máximo de"}
NOMBRE_PASO = {"dia": "día", "semana": "semana", "mes": "mes", "anio": "año", "intervalos": "intervalos"}

#: Series (una trama cada una): más no se distinguen en blanco y negro.
MAX_SERIES = 6
#: Lo que se suma al dividir en intervalos de ancho con decimales (ver `planear`).
_MARGEN = 1e-9
#: Lo que se lee como mucho: agrupado ya es poco; en puntos, una muestra.
MAX_FILAS = 5000
MAX_PUNTOS = 5000

_FECHA = {
    "sqlite": {"dia": "date({c})", "semana": "strftime('%Y-W%W', {c})", "mes": "strftime('%Y-%m', {c})",
               "anio": "strftime('%Y', {c})"},
    "postgres": {"dia": "to_char(CAST({c} AS timestamp), 'YYYY-MM-DD')",
                 "semana": "to_char(CAST({c} AS timestamp), 'IYYY-\"W\"IW')",
                 "mes": "to_char(CAST({c} AS timestamp), 'YYYY-MM')", "anio": "to_char(CAST({c} AS timestamp), 'YYYY')"},
    "mysql": {"dia": "DATE_FORMAT({c}, '%Y-%m-%d')", "semana": "DATE_FORMAT({c}, '%x-W%v')",
              "mes": "DATE_FORMAT({c}, '%Y-%m')", "anio": "DATE_FORMAT({c}, '%Y')"},
}


def es_fecha(tipo: str) -> bool:
    t = tipo.lower()
    return ("date" in t or "time" in t) and "update" not in t


_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}")
#: Filas que se miran para saber qué guarda una columna sin tipo claro (SQLite).
MUESTRA = 200


def clases(motor, info: Tabla) -> dict[str, str]:
    """«numero», «fecha» o «texto» por columna. El tipo declarado manda; si no dice nada
    (en SQLite una fecha suele ser TEXT), se mira una muestra de valores."""
    salida, dudosas = {}, []
    for c in info.columnas:
        if es_numerico(c.tipo):
            salida[c.nombre] = "numero"
        elif es_fecha(c.tipo):
            salida[c.nombre] = "fecha"
        else:
            salida[c.nombre] = "texto"
            dudosas.append(c.nombre)
    if dudosas and getattr(motor, "nombre", "") == "sqlite":
        d = SQLITE
        tabla = info.nombre_sql or d.comillas(info.nombre)
        r = motor.leer_solo(f"SELECT {', '.join(d.comillas(n) for n in dudosas)} FROM {tabla} LIMIT {MUESTRA}", MUESTRA)
        for i, nombre in enumerate(dudosas):
            valores = [f[i] for f in r.filas if f[i] is not None]
            if not valores:
                continue
            if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in valores):
                salida[nombre] = "numero"
            elif sum(1 for v in valores if isinstance(v, str) and _ISO.match(v)) >= 0.8 * len(valores):
                salida[nombre] = "fecha"
    return salida


def sugerir(info: Tabla, clase: dict[str, str]) -> Pedido:
    """Lo primero que se dibuja: filas por mes si hay una fecha; si no, por la primera
    columna de texto que no sea la clave; si no, un histograma de la primera numérica."""
    clave = set(info.pk())
    fechas = [c.nombre for c in info.columnas if clase.get(c.nombre) == "fecha"]
    textos = [c.nombre for c in info.columnas if clase.get(c.nombre) == "texto" and c.nombre not in clave]
    numeros = [c.nombre for c in info.columnas if clase.get(c.nombre) == "numero" and c.nombre not in clave]
    if fechas:
        return Pedido(x=fechas[0], agrupar="mes")
    if textos:
        return Pedido(x=textos[0], orden="valor")
    if numeros:
        return Pedido(x=numeros[0], agrupar="intervalos")
    return Pedido(x=info.columnas[0].nombre if info.columnas else "")


@dataclass
class Pedido:
    """Lo que se elige en la ventana (llega como dict: ver `desde_dict`)."""
    x: str
    tipo: str = "barras"
    agrupar: str = ""
    medida: str = "cuenta"
    columna: str = ""           # la que se suma, promedia… (no para «cuenta»)
    serie: str = ""             # una barra por cada valor de esta columna, con su trama
    orden: str = "eje"          # «eje» (el eje X de menor a mayor) o «valor» (de mayor a menor)
    limite: int = 30
    intervalos: int = 20
    donde: str = ""             # el filtro de la tabla, que la gráfica respeta

    @classmethod
    def desde_dict(cls, d: dict) -> Pedido:
        return cls(x=str(d.get("x") or ""), tipo=str(d.get("tipo") or "barras"), agrupar=str(d.get("agrupar") or ""),
                   medida=str(d.get("medida") or "cuenta"), columna=str(d.get("columna") or ""),
                   serie=str(d.get("serie") or ""), orden=str(d.get("orden") or "eje"),
                   limite=int(d.get("limite") or 30), intervalos=int(d.get("intervalos") or 20),
                   donde=str(d.get("donde") or ""))


@dataclass
class Plan:
    """La consulta y lo necesario para leer su resultado (y armar el filtro de cada barra)."""
    sql: str
    pedido: Pedido
    dialecto: Dialecto
    x_sql: str = ""             # la columna del eje, con comillas
    x_expr: str = ""            # lo que se agrupa (la columna, o su fecha recortada)
    serie_sql: str = ""
    #: JSON: MySQL lo da como texto y `= 'texto'` no casa con un JSON; esas barras no filtran.
    x_json: bool = False
    serie_json: bool = False
    y_sql: str = ""             # puntos: la columna del eje Y
    desde: float = 0.0          # intervalos: dónde empieza el primero y su ancho
    paso: float = 0.0
    n: int = 0
    eje_x: str = ""
    eje_y: str = ""
    avisos: list[str] = field(default_factory=list)


# ── de la ventana al SQL ────────────────────────────────────────────────────
def _columna(info: Tabla, nombre: str, para: str) -> str:
    """El nombre tal como está en el esquema: lo que no esté, no entra en el SQL."""
    for c in info.columnas:
        if c.nombre == nombre:
            return c.nombre
    raise ErrorDeBase(f"«{nombre}» no es una columna de «{info.nombre}» ({para}).")


def _tipo(info: Tabla, nombre: str) -> str:
    return next((c.tipo for c in info.columnas if c.nombre == nombre), "")


def _num(v: float) -> str:
    """Un número para escribir en el SQL: sin «.0» de más ni colas de coma flotante."""
    if float(v).is_integer():
        return str(int(v))
    return f"{v:.10g}"


def _rotulo(v: float) -> str:
    """Un número para LEER, como el eje de la gráfica: 1.000 y 0,05."""
    return f"{int(v):,}".replace(",", ".") if float(v).is_integer() else _num(v).replace(".", ",")


def _paso(bruto: float, entero: bool) -> float:
    """El ancho «redondo» (1, 2, 2,5, 5 × 10ⁿ) más cercano por arriba."""
    if bruto <= 0:
        return 1.0
    base = 10 ** math.floor(math.log10(bruto))
    for m in ((1, 2, 5, 10) if entero else (1, 2, 2.5, 5, 10)):
        if bruto <= m * base * (1 + 1e-9):
            paso = m * base
            return max(1.0, round(paso)) if entero else paso
    return 10 * base


def _donde(pedido: Pedido, extra: str = "") -> str:
    partes = [extra] if extra else []
    if pedido.donde.strip():
        # El filtro de la tabla, en su propio renglón: un `--` al final no se come lo de detrás.
        partes.append(f"(\n{pedido.donde.strip()}\n)")
    return ("\nWHERE " + " AND ".join(partes)) if partes else ""


def planear(motor, info: Tabla, pedido: Pedido) -> Plan:
    """El SQL de la gráfica. Los intervalos piden antes el mínimo y el máximo (una consulta)."""
    if pedido.tipo not in TIPOS:
        raise ErrorDeBase(f"No conozco el tipo de gráfica «{pedido.tipo}».")
    if pedido.agrupar not in AGRUPAR or pedido.medida not in MEDIDAS:
        raise ErrorDeBase("Esa forma de agrupar o de medir no existe.")
    d = POR_MOTOR.get(getattr(motor, "nombre", "sqlite"), SQLITE)
    tabla = info.nombre_sql or d.comillas(info.nombre)
    x = _columna(info, pedido.x, "eje X")
    x_sql = d.comillas(x)
    plan = Plan("", pedido, d, x_sql=x_sql, x_expr=x_sql, x_json="json" in _tipo(info, x).lower())
    limite = max(1, min(int(pedido.limite), 500))

    if pedido.tipo == "puntos":
        y = _columna(info, pedido.columna or pedido.x, "eje Y")
        y_sql = plan.y_sql = d.comillas(y)
        plan.eje_x, plan.eje_y = x, y
        plan.sql = (f"SELECT {x_sql} AS x, {y_sql} AS y\nFROM {tabla}"
                    f"{_donde(pedido, f'{x_sql} IS NOT NULL AND {y_sql} IS NOT NULL')}\nLIMIT {MAX_PUNTOS}")
        return plan

    medida = MEDIDAS[pedido.medida]
    if pedido.medida == "cuenta":
        m_sql = "count(*)"
        plan.eje_y = "filas"
    else:
        col = _columna(info, pedido.columna, "medida")
        interior = f"DISTINCT {d.comillas(col)}" if pedido.medida == "distintos" else d.comillas(col)
        m_sql = f"{medida}({interior})"
        plan.eje_y = f"{NOMBRE_MEDIDA[pedido.medida]} {col}"
    plan.eje_x = x + (f" ({NOMBRE_PASO[pedido.agrupar]})" if pedido.agrupar else "")

    extra = ""
    if pedido.agrupar in ("dia", "semana", "mes", "anio"):
        plan.x_expr = _FECHA[d.nombre][pedido.agrupar].format(c=x_sql)
    elif pedido.agrupar == "intervalos":
        minimo, maximo = _extremos(motor, tabla, x_sql, pedido)
        if minimo is None:
            raise ErrorDeBase(f"«{x}» no tiene números con los que hacer intervalos.")
        entero = "int" in _tipo(info, x).lower() or (float(minimo).is_integer() and float(maximo).is_integer()
                                                     and not es_numerico(_tipo(info, x)))
        n = max(1, min(int(pedido.intervalos), 100))
        plan.paso = _paso((maximo - minimo) / n, entero) if maximo > minimo else 1.0
        plan.desde = math.floor(minimo / plan.paso) * plan.paso
        # Con decimales, 0,3 / 0,05 da 5,999… en coma flotante y el 0,3 caía en «0,25 – 0,3»:
        # un margen mínimo lo pone en su intervalo (y Python cuenta igual que el motor).
        margen = 0.0 if float(plan.desde).is_integer() and float(plan.paso).is_integer() else _MARGEN
        plan.n = int((maximo - plan.desde) / plan.paso + margen) + 1
        division = f"({x_sql} - {_num(plan.desde)}) / {_num(plan.paso)}" + (f" + {margen!r}" if margen else "")
        # SQLite no siempre trae floor(): con valores ≥ «desde», truncar es lo mismo.
        plan.x_expr = f"CAST({division} AS INTEGER)" if d.nombre == "sqlite" else f"floor({division})"
        extra = f"{x_sql} IS NOT NULL"

    serie = ""
    if pedido.serie and pedido.tipo != "puntos":
        serie = _columna(info, pedido.serie, "serie")
        plan.serie_sql = d.comillas(serie)
        plan.serie_json = "json" in _tipo(info, serie).lower()
    columnas = f"{plan.x_expr} AS x" + (f", {plan.serie_sql} AS serie" if serie else "") + f", {m_sql} AS valor"
    grupo = "1, 2" if serie else "1"
    if serie or pedido.agrupar == "intervalos" or pedido.tipo == "lineas":
        # Con series se eligen las categorías en Python (por su total); los intervalos y las
        # líneas van siempre en el orden del eje.
        orden, tope = grupo, MAX_FILAS
    else:
        orden = "2 DESC, 1" if pedido.orden == "valor" else "1"
        tope = limite + 1
    plan.sql = f"SELECT {columnas}\nFROM {tabla}{_donde(pedido, extra)}\nGROUP BY {grupo}\nORDER BY {orden}\nLIMIT {tope}"
    return plan


def _extremos(motor, tabla: str, x_sql: str, pedido: Pedido) -> tuple:
    r = motor.leer_solo(f"SELECT min({x_sql}), max({x_sql}) FROM {tabla}{_donde(pedido)}", 1)
    minimo, maximo = r.filas[0] if r.filas else (None, None)
    try:
        return (None, None) if minimo is None else (float(minimo), float(maximo))
    except (TypeError, ValueError):
        raise ErrorDeBase(f"Los intervalos son para números: «{minimo}» no lo es.") from None


#: Con lo que empieza una consulta que da filas que dibujar (PRAGMA, EXPLAIN o SHOW no).
_VERBOS_GRAFICA = ("SELECT", "WITH", "VALUES")


def comprobar(sql: str) -> str:
    """Una sola sentencia y que sólo lea. Devuelve el SQL sin el «;» del final."""
    sentencias = dbsql.dividir(sql)
    if len(sentencias) != 1:
        raise ErrorDeBase("Una gráfica es UNA consulta: quita las demás sentencias.")
    texto = sentencias[0].texto.strip().rstrip(";").strip()
    if dbsql.clasificar(texto) != dbsql.LECTURA:
        raise ErrorDeBase("Una gráfica sólo lee: para cambiar datos, edítalos en la tabla.")
    if dbsql.verbo(texto) not in _VERBOS_GRAFICA:
        raise ErrorDeBase("Una gráfica se dibuja con un SELECT (o WITH … SELECT).")
    return texto


# ── del resultado a lo que se dibuja ────────────────────────────────────────
def _numero(v) -> float | None:
    if v is None or isinstance(v, bool):
        return None if v is None else float(v)
    if isinstance(v, (int, float, decimal.Decimal)):
        return float(v)
    if isinstance(v, datetime.datetime):
        return v.timestamp()
    if isinstance(v, datetime.date):
        return datetime.datetime(v.year, v.month, v.day).timestamp()
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _texto(v) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, (bytes, bytearray, memoryview)):
        # Con su contenido: sólo con el tamaño, dos BLOB distintos eran la misma barra.
        v = bytes(v)
        return f"0x{v[:12].hex().upper()}{'…' if len(v) > 12 else ''} · {len(v)} B"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if isinstance(v, (datetime.date, datetime.time)):
        return v.isoformat(sep=" ") if isinstance(v, datetime.datetime) else v.isoformat()
    return str(v)


def _igual(d: Dialecto, expr: str, v) -> str:
    """La condición que da las filas con ese valor, o "" si no se puede escribir (esa barra
    no filtra: mejor eso que un filtro que falla o que enseña otras filas)."""
    if v is None:
        return f"{expr} IS NULL"
    if isinstance(v, (bytes, bytearray, memoryview, dict, list)):
        return ""               # un BLOB, o JSON (PostgreSQL lo da ya leído): no hay literal fiable
    if isinstance(v, bool):
        return f"{expr} = {'TRUE' if v else 'FALSE'}"   # PostgreSQL no compara un booleano con 1
    return f"{expr} = {d.literal(v)}"


def _y(plan: Plan, filtro: str) -> str:
    """El filtro de una barra, junto al que ya tenía la tabla (se ven SUS filas, no otras)."""
    donde = plan.pedido.donde.strip()
    if not filtro or not donde:
        return filtro
    # Con un `--` dentro, el paréntesis va en otro renglón (si no, el comentario se lo come).
    return f"(\n{donde}\n)\nAND {filtro}" if "--" in donde else f"({donde}) AND {filtro}"


def interpretar(plan: Plan, columnas: list[str], filas: list[list]) -> dict:
    p, d = plan.pedido, plan.dialecto
    salida = {"tipo": p.tipo, "sql": plan.sql, "ejeX": plan.eje_x, "ejeY": plan.eje_y,
              "categorias": [], "series": [], "valores": [], "filtros": [], "puntos": [], "cortada": ""}
    if p.tipo == "puntos":
        return _puntos(plan, filas, salida)
    con_serie = bool(plan.serie_sql)
    # {categoría: {serie: valor}}, con el valor original de cada una para su filtro.
    tabla: dict = {}
    crudo_x: dict = {}
    crudo_s: dict = {}
    for fila in filas:
        x, valor = fila[0], fila[-1]
        s = fila[1] if con_serie else None
        kx, ks = _texto(x), (_texto(s) if con_serie else "")
        crudo_x.setdefault(kx, x)
        crudo_s.setdefault(ks, s)
        y = _numero(valor)
        if y is None and valor is not None:
            raise ErrorDeBase(f"La medida no da números («{_texto(valor)}»): elige otra columna o «filas».")
        tabla.setdefault(kx, {})[ks] = y
    categorias = list(tabla)
    limite = max(1, min(int(p.limite), 500))

    if p.agrupar == "intervalos":
        # Todos los intervalos, también los vacíos: un histograma con huecos engaña.
        por_indice = {}
        for kx in categorias:
            try:
                por_indice[int(float(crudo_x[kx]))] = kx
            except (TypeError, ValueError):
                pass
        # La división de SQL puede redondear el máximo un intervalo más allá: no se pierde.
        plan.n = max([plan.n] + [i + 1 for i in por_indice])
        categorias, crudo = [], {}
        for i in range(plan.n):
            a, b = plan.desde + i * plan.paso, plan.desde + (i + 1) * plan.paso
            etiqueta = f"{_rotulo(a)} – {_rotulo(b)}"
            categorias.append(etiqueta)
            crudo[etiqueta] = (a, b, i)
            fuente = tabla.get(por_indice.get(i), {})
            tabla[etiqueta] = fuente
        crudo_x = crudo
    elif con_serie or p.tipo == "lineas":
        if p.orden == "valor" and p.tipo != "lineas":
            categorias.sort(key=lambda k: -sum(v or 0 for v in tabla[k].values()))
        if len(categorias) > limite:
            salida["cortada"] = f"Se ven {limite} de {len(categorias)} categorías."
            categorias = categorias[:limite]
    elif len(categorias) > limite:
        salida["cortada"] = f"Se ven las {limite} primeras: hay más."
        categorias = categorias[:limite]

    series = [""]
    if con_serie:
        totales: dict = {}
        for k in categorias:
            for s, v in tabla[k].items():
                totales[s] = totales.get(s, 0) + (v or 0)
        series = sorted(totales, key=lambda s: -totales[s])
        if len(series) > MAX_SERIES:
            salida["cortada"] = (salida["cortada"] + " " if salida["cortada"] else "") + \
                f"Se ven las {MAX_SERIES} series más grandes de {len(series)}."
            series = series[:MAX_SERIES]

    salida["categorias"] = categorias
    salida["series"] = series
    for s in series:
        valores, filtros = [], []
        for k in categorias:
            # Sin filas, una cuenta o una suma valen 0; una media, un mínimo o un máximo no existen (hueco).
            valores.append(tabla[k].get(s, 0 if p.agrupar == "intervalos" or p.medida in ("cuenta", "distintos", "suma")
                                        else None))
            if p.agrupar == "intervalos":
                a, b, i = crudo_x[k]
                if float(plan.desde).is_integer() and float(plan.paso).is_integer():
                    condicion = f"{plan.x_sql} >= {_num(a)} AND {plan.x_sql} < {_num(b)}"
                else:
                    # Con decimales (0,1 no es exacto en binario) el rango y la división pueden
                    # no coincidir en el borde: la misma expresión que agrupa da las mismas filas.
                    condicion = f"{plan.x_expr} = {i}"
            else:
                condicion = "" if plan.x_json else _igual(d, plan.x_expr, crudo_x.get(k))
            if con_serie and condicion:
                extra = "" if plan.serie_json else _igual(d, plan.serie_sql, crudo_s.get(s))
                condicion = f"{condicion} AND {extra}" if extra else ""
            filtros.append(_y(plan, condicion))
        salida["valores"].append(valores)
        salida["filtros"].append(filtros)
    return salida


def _puntos(plan: Plan, filas: list[list], salida: dict) -> dict:
    d, y_sql = plan.dialecto, plan.y_sql
    for x, y in ((f[0], f[1]) for f in filas):
        nx, ny = _numero(x), _numero(y)
        if nx is None or ny is None:
            raise ErrorDeBase("Para puntos, los dos ejes tienen que ser números o fechas.")
        condicion = " AND ".join(c for c in (_igual(d, plan.x_sql, x), _igual(d, y_sql, y)) if c)
        salida["puntos"].append({"x": nx, "y": ny, "etiqueta": f"{_texto(x)} · {_texto(y)}",
                                 "filtro": _y(plan, condicion)})
    if len(filas) >= MAX_PUNTOS:
        salida["cortada"] = f"Se ven los {MAX_PUNTOS} primeros puntos."
    salida["fechaX"] = bool(filas) and isinstance(filas[0][0], (datetime.date, datetime.datetime))
    return salida


def interpretar_libre(tipo: str, columnas: list[str], filas: list[list]) -> dict:
    """El SQL escrito a mano: x y valor (o x, serie y valor; en puntos, x e y). Sin filtros:
    no se sabe qué filas de la tabla son las de cada barra."""
    salida = {"tipo": tipo, "ejeX": columnas[0] if columnas else "", "ejeY": columnas[-1] if columnas else "",
              "categorias": [], "series": [], "valores": [], "filtros": [], "puntos": [], "cortada": ""}
    if len(columnas) < 2:
        raise ErrorDeBase("La consulta tiene que devolver al menos dos columnas: el eje X y el valor.")
    if tipo == "puntos":
        for f in filas:
            nx, ny = _numero(f[0]), _numero(f[1])
            if nx is not None and ny is not None:
                salida["puntos"].append({"x": nx, "y": ny, "etiqueta": f"{_texto(f[0])} · {_texto(f[1])}",
                                         "filtro": ""})
        return salida
    con_serie = len(columnas) >= 3
    tabla: dict = {}
    for f in filas:
        kx, ks = _texto(f[0]), (_texto(f[1]) if con_serie else "")
        y = _numero(f[-1])
        if y is None and f[-1] is not None:
            raise ErrorDeBase(f"La última columna tiene que ser un número («{_texto(f[-1])}» no lo es).")
        tabla.setdefault(kx, {})[ks] = y
    series: list[str] = []
    for fila in tabla.values():
        for s in fila:
            if s not in series:
                series.append(s)
    if len(series) > MAX_SERIES:
        salida["cortada"] = f"Se ven {MAX_SERIES} series de {len(series)}."
        series = series[:MAX_SERIES]
    salida["categorias"] = list(tabla)[:500]
    salida["series"] = series
    salida["valores"] = [[tabla[k].get(s) for k in salida["categorias"]] for s in series]
    salida["filtros"] = [["" for _ in salida["categorias"]] for _ in series]
    return salida


# ── todo junto ──────────────────────────────────────────────────────────────
def graficar(motor, info: Tabla, pedido: Pedido, sql_libre: str = "", conocer: bool = False) -> dict:
    """Lo que se dibuja. Con `sql_libre` (el SQL editado a mano) se usa ése tal cual.
    Con `conocer` (la primera vez) también dice qué es cada columna y, si el pedido no
    trae eje, elige uno; la ventana pone sus controles con lo que vuelve en «pedido»."""
    columnas = None
    if conocer or not pedido.x:
        clase = clases(motor, info)
        columnas = [{"nombre": c.nombre, "tipo": c.tipo, "clase": clase[c.nombre]} for c in info.columnas]
        if not pedido.x:
            pedido = Pedido(**{**asdict(sugerir(info, clase)), "donde": pedido.donde, "tipo": pedido.tipo})
    salida = _graficar(motor, info, pedido, sql_libre)
    if columnas is not None:
        salida["columnas"] = columnas
    salida["pedido"] = asdict(pedido)
    return salida


def _graficar(motor, info: Tabla, pedido: Pedido, sql_libre: str) -> dict:
    if sql_libre.strip():
        texto = comprobar(sql_libre)
        r = motor.leer_solo(texto, MAX_FILAS + 1)
        salida = interpretar_libre(pedido.tipo, r.columnas, r.filas[:MAX_FILAS])
        salida["sql"], salida["libre"] = sql_libre, True
    else:
        plan = planear(motor, info, pedido)
        r = motor.leer_solo(comprobar(plan.sql), MAX_FILAS + 1)
        salida = interpretar(plan, r.columnas, r.filas)
        salida["libre"] = False
    salida["ms"] = int(r.duracion * 1000)
    return salida
