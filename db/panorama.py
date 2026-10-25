"""
panorama.py — todas las tablas de una base de un vistazo: cuánto pesan, cuándo se
movieron por última vez y cómo se relacionan.

- Métricas por tabla (`metricas()` de cada motor): filas, tamaño y lo que el motor sepa
  de su actividad (MySQL: cuándo se modificó; PostgreSQL: cuántas escrituras). Las
  estimaciones pequeñas se cuentan de verdad (InnoDB puede decir 0 de una tabla con
  filas) y se mira la fecha más reciente de sus datos, todo con un presupuesto de tiempo.
- Relaciones: las declaradas (claves foráneas) y las DEDUCIDAS de los nombres
  (`cliente_id` → `clientes`, una columna que es la clave de otra tabla). Muchas bases
  —MyISAM, o hechas sin claves— no declaran ninguna; la base no comprueba las deducidas.
- Columnas en común: las que se repiten en varias tablas (`nombre_completo` en veinte
  tablas de exámenes dice cómo se relacionan aunque no haya claves).
- `repartir`: el mapa (treemap «squarified»): el área de cada tabla, por sus filas.
"""
from __future__ import annotations

import datetime
import re
import time

from . import estudio
from .dialectos import SQLITE
from .esquema import Esquema, Tabla
from .graficas import es_fecha
from .motores.base import ErrorDeBase

#: Segundos para contar de verdad y mirar fechas; lo que no quepa se queda estimado.
PRESUPUESTO = 5.0
#: Por debajo de esta estimación se cuenta de verdad (count(*) es barato).
CONTAR_HASTA = 200_000
#: Columnas que se repiten en casi cualquier tabla sin decir nada de cómo se relacionan.
_GENERICAS = re.compile(r"^(id|nombre|name|titulo|title|tipo|type|estado|status|activo|active|descripcion|"
                        r"description|observaciones?|notas?|comentarios?|email|correo|telefono|direccion|"
                        # Texto libre que se repite en tablas de registros (exámenes, informes): no las une.
                        r"diagnosticos?|conclusion(es)?|recomendacion(es)?|resultados?|detalles?|motivo|valor|"
                        r"(fecha|date|hora|time|created|updated|deleted|creado|actualizado|modificado)\w*)$", re.I)
#: Columnas de fecha que dicen «cuándo se tocó»: primero las de actualizar, luego las de crear.
_FECHA_PREFERIDA = (re.compile(r"actualiz|modific|update", re.I),
                    re.compile(r"fecha|date|creat|registro|alta|momento|hora|time", re.I))
_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}")


def _desnudo(nombre: str) -> str:
    """«ventas.cupones» → «cupones» (para casar con los nombres de columnas)."""
    return nombre.rsplit(".", 1)[-1].lower()


# ── relaciones ──────────────────────────────────────────────────────────────
def _raices_de(columna: str) -> list[str]:
    """Lo que nombra una columna que apunta a otra tabla: «cliente_id», «id_cliente»,
    «clienteId», «idCliente» → «cliente»."""
    for patron, flags in ((r"^(\w+?)_id$", re.I), (r"^id_(\w+)$", re.I), (r"^([a-z]\w*?)Id$", 0),
                          (r"^id([A-Z]\w*)$", 0)):
        m = re.match(patron, columna, flags)
        if m:
            return [m.group(1).lower()]
    return []


def _formas(raiz: str) -> list[str]:
    """Singular y plural a la española y a la inglesa: cliente(s), pais(es), category/categories."""
    formas = [raiz, raiz + "s", raiz + "es"]
    if raiz.endswith("es"):
        formas.append(raiz[:-2])
    if raiz.endswith("s"):
        formas.append(raiz[:-1])
    if raiz.endswith("y"):
        formas.append(raiz[:-1] + "ies")
    return formas


def _clave_simple(t: Tabla) -> str:
    """Su clave de una columna; sin clave declarada (tablas copiadas con CREATE … SELECT),
    la que se llama «id», «id_<tabla>» o «<tabla>_id»."""
    pk = t.pk()
    if len(pk) == 1:
        return pk[0]
    if pk:
        return ""
    nombres = {c.nombre.lower(): c.nombre for c in t.columnas}
    if "id" in nombres:
        return nombres["id"]
    for forma in _formas(_desnudo(t.nombre)):
        for cand in (f"id_{forma}", f"{forma}_id"):
            if cand in nombres:
                return nombres[cand]
    # «causa_retiro (id_causa, …)»: la primera columna, si tiene pinta de identificador.
    primera = t.columnas[0].nombre if t.columnas else ""
    return primera if re.match(r"^(id_\w+|\w+_id)$", primera, re.I) else ""


def relaciones(esquema: Esquema) -> list[dict]:
    """[{desde, columnas, hacia, a_columnas, tipo: declarada|deducida, motivo}]."""
    tablas = [t for t in esquema.tablas if t.tipo == "tabla"]
    salida, vistas = [], set()
    for t in tablas:
        for fk in t.claves_foraneas:
            salida.append({"desde": t.nombre, "columnas": list(fk.columnas), "hacia": fk.tabla,
                           "a_columnas": list(fk.a_columnas), "tipo": "declarada", "motivo": "clave foránea"})
            vistas.update((t.nombre, c) for c in fk.columnas)
    por_nombre = {_desnudo(t.nombre): t for t in tablas}
    # Columnas que SON la clave de una tabla (y no se llaman «id»): quien las tenga, apunta a ella.
    claves = {}
    for t in tablas:
        clave = _clave_simple(t)
        if clave and clave.lower() != "id":
            claves.setdefault(clave.lower(), []).append(t)
    for t in tablas:
        propia = _clave_simple(t).lower()
        for c in t.columnas:
            if (t.nombre, c.nombre) in vistas or c.nombre.lower() == propia:
                continue
            destino, motivo = None, ""
            for raiz in _raices_de(c.nombre):
                destino = next((por_nombre[f] for f in _formas(raiz) if f in por_nombre and por_nombre[f] is not t), None)
                if destino is not None:
                    motivo = f"«{c.nombre}» nombra a «{destino.nombre}»"
                    break
            if destino is None:
                duenas = [d for d in claves.get(c.nombre.lower(), []) if d is not t]
                if len(duenas) == 1:
                    destino, motivo = duenas[0], f"«{c.nombre}» es la clave de «{duenas[0].nombre}»"
            if destino is None or not _clave_simple(destino):
                continue
            vistas.add((t.nombre, c.nombre))
            salida.append({"desde": t.nombre, "columnas": [c.nombre], "hacia": destino.nombre,
                           "a_columnas": [_clave_simple(destino)], "tipo": "deducida", "motivo": motivo})
    return salida


def compartidas(esquema: Esquema, rels: list[dict]) -> list[dict]:
    """[{columna, tablas}] de las columnas (no genéricas, no de una relación) que están en
    dos tablas o más, las más repetidas primero."""
    en_relacion = {(r["desde"], c.lower()) for r in rels for c in r["columnas"]}
    en_relacion |= {(r["hacia"], c.lower()) for r in rels for c in r["a_columnas"]}
    por_columna: dict[str, list[str]] = {}
    for t in esquema.tablas:
        if t.tipo != "tabla":
            continue
        for c in t.columnas:
            nombre = c.nombre.lower()
            if _GENERICAS.match(nombre) or (t.nombre, nombre) in en_relacion or _raices_de(c.nombre):
                continue
            por_columna.setdefault(nombre, []).append(t.nombre)
    lista = [{"columna": c, "tablas": sorted(ts)} for c, ts in por_columna.items() if len(ts) >= 2]
    return sorted(lista, key=lambda x: (-len(x["tablas"]), x["columna"]))


# ── actividad ───────────────────────────────────────────────────────────────
def columna_de_fecha(t: Tabla) -> str:
    """La columna que mejor dice cuándo se tocó la tabla por última vez, o ""."""
    # Las de tipo fecha y, en SQLite (fechas como texto), las de texto con nombre de fecha.
    candidatas = [c.nombre for c in t.columnas
                  if es_fecha(c.tipo) or (not c.tipo.strip() or "text" in c.tipo.lower() or "char" in c.tipo.lower())
                  and any(p.search(c.nombre) for p in _FECHA_PREFERIDA)]
    for patron in _FECHA_PREFERIDA:
        for nombre in candidatas:
            if patron.search(nombre):
                return nombre
    return next((c.nombre for c in t.columnas if es_fecha(c.tipo)), "")


def _texto_fecha(valor) -> str | None:
    if isinstance(valor, datetime.datetime):
        return valor.isoformat(sep=" ", timespec="seconds")
    if isinstance(valor, datetime.date):
        return valor.isoformat()
    if isinstance(valor, str) and _ISO.match(valor):
        return valor[:19]
    return None


# ── todo junto ──────────────────────────────────────────────────────────────
def panorama(motor, esquema: Esquema, presupuesto: float = PRESUPUESTO) -> dict:
    """{tablas: [...], relaciones, compartidas, resumen}; ver el comienzo del módulo."""
    estudio._sin_transaccion(motor)
    inicio = time.perf_counter()
    try:
        metricas = motor.metricas() if hasattr(motor, "metricas") else \
            {t: {"filas": n} for t, n in motor.filas_aproximadas().items()}
    except ErrorDeBase as e:
        estudio.si_cancelada(motor, e)
        metricas = {}
    exactas = getattr(motor, "nombre", "") == "sqlite"
    tablas = [t for t in esquema.tablas if t.tipo == "tabla"]
    filas = {t.nombre: (metricas.get(t.nombre) or {}).get("filas") for t in tablas}
    contadas = {t.nombre: exactas for t in tablas}
    # Las pequeñas se cuentan de verdad, de menor a mayor, mientras quede tiempo.
    if not exactas:
        for t in sorted(tablas, key=lambda t: filas[t.nombre] if filas[t.nombre] is not None else -1):
            if time.perf_counter() - inicio > presupuesto * 0.5:
                break
            if filas[t.nombre] is not None and filas[t.nombre] >= CONTAR_HASTA:
                continue
            try:
                filas[t.nombre], contadas[t.nombre] = motor.contar(t.nombre), True
            except ErrorDeBase as e:
                estudio.si_cancelada(motor, e)
    # La fecha más reciente de sus datos, también con el reloj.
    fechas = {}
    for t in sorted(tablas, key=lambda t: filas[t.nombre] or 0):
        columna = columna_de_fecha(t)
        if not columna or not filas[t.nombre] or time.perf_counter() - inicio > presupuesto:
            continue
        d = getattr(motor, "dialecto", None) or SQLITE
        try:
            r = motor.leer_solo(f"SELECT max({d.comillas(columna)}) FROM {t.nombre_sql or d.comillas(t.nombre)}", 1)
            valor = _texto_fecha(r.filas[0][0]) if r.filas else None
        except ErrorDeBase as e:
            estudio.si_cancelada(motor, e)
            valor = None
        if valor:
            fechas[t.nombre] = {"columna": columna, "valor": valor}
    rels = relaciones(esquema)
    salientes, entrantes = {}, {}
    for r in rels:
        salientes[r["desde"]] = salientes.get(r["desde"], 0) + 1
        entrantes[r["hacia"]] = entrantes.get(r["hacia"], 0) + 1
    salida = []
    for t in esquema.tablas:
        m = metricas.get(t.nombre) or {}
        salida.append({
            "nombre": t.nombre, "tipo": t.tipo, "filas": filas.get(t.nombre), "exactas": bool(contadas.get(t.nombre)),
            "bytes": m.get("bytes"), "columnas": len(t.columnas), "indices": len(t.indices), "clave": t.pk(),
            "fecha": fechas.get(t.nombre), "modificada": m.get("modificada"), "escrituras": m.get("escrituras"),
            "motor": m.get("motor"), "salientes": salientes.get(t.nombre, 0), "entrantes": entrantes.get(t.nombre, 0)})
    con_datos = [x for x in salida if x["tipo"] == "tabla"]
    resumen = {
        "tablas": len(con_datos), "vistas": sum(1 for x in salida if x["tipo"] == "vista"),
        "filas": sum(x["filas"] or 0 for x in con_datos),
        "aproximadas": any(not x["exactas"] for x in con_datos),
        "bytes": sum(x["bytes"] or 0 for x in con_datos) if any(x["bytes"] for x in con_datos) else None,
        "declaradas": sum(1 for r in rels if r["tipo"] == "declarada"),
        "deducidas": sum(1 for r in rels if r["tipo"] == "deducida"),
        "sueltas": sum(1 for x in con_datos if not x["salientes"] and not x["entrantes"]),
        "vacias": sum(1 for x in con_datos if x["filas"] == 0),
        "sin_clave": sum(1 for x in con_datos if not x["clave"]),
        "ms": int((time.perf_counter() - inicio) * 1000)}
    return {"tablas": salida, "relaciones": rels, "compartidas": compartidas(esquema, rels), "resumen": resumen}


# ── el mapa ─────────────────────────────────────────────────────────────────
def pesos(filas: list, minimo: float = 0.006) -> list[float]:
    """El área de cada tabla: sus filas, con un mínimo (una parte del total) para que las
    pequeñas y las vacías se vean y se puedan pulsar."""
    total = sum(f or 0 for f in filas)
    piso = max(1.0, total * minimo)
    return [max(float(f or 0), piso) for f in filas]


def repartir(valores: list[float], ancho: float, alto: float) -> list[list[float]]:
    """[x, y, ancho, alto] de cada valor (en el mismo orden), con rectángulos lo más
    cuadrados posible («squarified», Bruls, Huizing y van Wijk, 2000)."""
    n = len(valores)
    if n == 0 or ancho <= 0 or alto <= 0:
        return [[0.0, 0.0, 0.0, 0.0] for _ in range(n)]
    total = sum(valores) or 1.0
    orden = sorted(range(n), key=lambda i: -valores[i])
    areas = {i: valores[i] / total * ancho * alto for i in orden}
    salida: list = [None] * n
    x, y, w, h = 0.0, 0.0, float(ancho), float(alto)

    def peor(fila: list[int], lado: float) -> float:
        suma = sum(areas[i] for i in fila)
        mayor, menor = max(areas[i] for i in fila), min(areas[i] for i in fila)
        return max(lado * lado * mayor / (suma * suma), (suma * suma) / (lado * lado * menor))

    pendientes = list(orden)
    while pendientes:
        lado = min(w, h)
        fila = [pendientes.pop(0)]
        while pendientes and peor(fila + [pendientes[0]], lado) <= peor(fila, lado):
            fila.append(pendientes.pop(0))
        suma = sum(areas[i] for i in fila)
        if w >= h:                      # una columna a la izquierda
            grosor = suma / h if h else 0
            yy = y
            for i in fila:
                alto_i = areas[i] / grosor if grosor else 0
                salida[i] = [x, yy, grosor, alto_i]
                yy += alto_i
            x, w = x + grosor, w - grosor
        else:                           # una fila arriba
            grosor = suma / w if w else 0
            xx = x
            for i in fila:
                ancho_i = areas[i] / grosor if grosor else 0
                salida[i] = [xx, y, ancho_i, grosor]
                xx += ancho_i
            y, h = y + grosor, h - grosor
    return salida
