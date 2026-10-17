"""
plan.py — cómo resolvió la base una sentencia, paso a paso, en una forma común a los tres motores.

El resultado es una lista plana de pasos (cada uno con su `nivel` de sangría) que la
vista pinta como árbol con barras de tiempo. Con `ejecutar=True` la sentencia se
ejecuta de verdad para medirla, SIEMPRE dentro de una transacción que se deshace:
un INSERT o UPDATE analizado no deja nada escrito.
"""
from __future__ import annotations

import json
import re
import time

from .motores.base import ErrorDeBase
from .sql import ESCRITURA, LECTURA, clasificar, verbo

BLOQUE = 8192       # tamaño de página de PostgreSQL salvo compilaciones raras


def analizar(motor, sql: str, ejecutar: bool = True) -> dict:
    """{motor, pasos, total_ms, planificacion_ms, ejecucion_ms, filas, avisos, texto, medido}."""
    sql = sql.strip().rstrip(";").strip()
    if not sql:
        raise ErrorDeBase("No hay ninguna sentencia que analizar.")
    clase = clasificar(sql)
    if clase not in (LECTURA, ESCRITURA) or verbo(sql) in ("EXPLAIN", "SHOW", "DESCRIBE", "PRAGMA"):
        raise ErrorDeBase("Sólo se puede ver el plan de consultas (SELECT, WITH…) y de INSERT, UPDATE o DELETE.")
    nombre = getattr(motor, "nombre", "")
    if nombre == "sqlite":
        salida = _sqlite(motor, sql, ejecutar)
    elif nombre == "postgres":
        salida = _postgres(motor, sql, ejecutar)
    elif nombre == "mysql":
        salida = _mysql(motor, sql, ejecutar)
    else:
        raise ErrorDeBase("Esta base no sabe enseñar su plan.")
    salida["motor"] = nombre
    _pesos(salida)
    return salida


# ── piezas comunes ──────────────────────────────────────────────────────────
def _paso(nivel: int, titulo: str, **extra) -> dict:
    paso = {"nivel": nivel, "titulo": titulo, "objeto": "", "detalle": [], "avisos": [],
            "tiempo_ms": None, "propio_ms": None, "filas": None, "estimadas": None,
            "bucles": None, "coste": None, "peso": 0.0, "clase": "otro"}
    paso.update(extra)
    return paso


def _dato(paso: dict, nombre: str, valor) -> None:
    if valor is None or valor == "" or valor == []:
        return
    if isinstance(valor, list):
        valor = ", ".join(str(v) for v in valor)
    paso["detalle"].append({"nombre": nombre, "valor": str(valor)})


def _clase(titulo: str) -> str:
    """Una palabra para el icono: recorrido · indice · mapa · union · orden · agrupa · escribe · otro."""
    t = titulo.lower()
    if "bitmap" in t:
        return "mapa"
    if "index" in t or "search" in t or "lookup" in t:
        return "indice"
    if "seq scan" in t or t.startswith("scan") or "table scan" in t:
        return "recorrido"
    if "join" in t or "nested loop" in t or "hash" in t and "join" in t:
        return "union"
    if "sort" in t or "order by" in t:
        return "orden"
    if "aggregate" in t or "group" in t:
        return "agrupa"
    if any(p in t for p in ("insert", "update", "delete", "modify")):
        return "escribe"
    return "otro"


def _bytes(n: float) -> str:
    for unidad in ("B", "KB", "MB", "GB"):
        if abs(n) < 1024 or unidad == "GB":
            return f"{n:.0f} {unidad}" if unidad == "B" else f"{n:.1f} {unidad}"
        n /= 1024
    return f"{n:.1f} GB"


def _pesos(salida: dict) -> None:
    """La barra de cada paso: su tiempo propio sobre el del paso más caro."""
    tiempos = [p["propio_ms"] for p in salida["pasos"] if p["propio_ms"] is not None]
    tope = max(tiempos, default=0) or 0
    for p in salida["pasos"]:
        if tope and p["propio_ms"] is not None:
            p["peso"] = round(p["propio_ms"] / tope, 4)
    if not tope:
        # Sin tiempos por paso (SQLite, EXPLAIN sin ANALYZE): la barra es el coste estimado.
        costes = [p["coste"] for p in salida["pasos"] if p["coste"]]
        tope = max(costes, default=0)
        for p in salida["pasos"]:
            if tope and p["coste"]:
                p["peso"] = round(p["coste"] / tope, 4)


def _salida(**extra) -> dict:
    s = {"pasos": [], "total_ms": None, "planificacion_ms": None, "ejecucion_ms": None,
         "filas": None, "avisos": [], "texto": "", "medido": False}
    s.update(extra)
    return s


# ── SQLite ──────────────────────────────────────────────────────────────────
def _sqlite(motor, sql: str, ejecutar: bool) -> dict:
    import sqlite3
    con = motor._con
    try:
        filas = con.execute("EXPLAIN QUERY PLAN " + sql).fetchall()
        instrucciones = len(con.execute("EXPLAIN " + sql).fetchall())
    except sqlite3.Error as e:
        raise ErrorDeBase(str(e)) from None
    salida = _salida()
    niveles: dict[int, int] = {0: -1}
    lineas = []
    for id_, padre, _x, detalle in filas:
        nivel = niveles.get(padre, -1) + 1
        niveles[id_] = nivel
        lineas.append("  " * nivel + detalle)
        paso = _paso(nivel, detalle, clase=_clase(detalle))
        m = re.match(r"(SCAN|SEARCH)\s+(?:TABLE\s+)?(\S+)", detalle)
        if m:
            paso["objeto"] = m.group(2)
        m = re.search(r"USING (?:COVERING )?INDEX (\S+)", detalle)
        if m:
            _dato(paso, "Índice", m.group(1))
        m = re.search(r"\((.+)\)\s*$", detalle)
        if m and "INDEX" in detalle:
            _dato(paso, "Condición del índice", m.group(1))
        if detalle.startswith("SCAN") and "INDEX" not in detalle and "CONSTANT ROW" not in detalle:
            paso["avisos"].append("Recorre la tabla entera: con un WHERE sobre ella, un índice en esas "
                                  "columnas evitaría leerla toda.")
        if "TEMP B-TREE" in detalle:
            paso["avisos"].append("Ordena o agrupa en una estructura temporal: un índice con ese "
                                  "orden se la ahorraría.")
        if "AUTOMATIC" in detalle:
            paso["avisos"].append("SQLite crea un índice provisional en cada ejecución: créalo tú y se ahorra.")
        salida["pasos"].append(paso)
    salida["texto"] = "\n".join(lineas)
    salida["avisos"].append(f"Programa de {instrucciones} instrucciones de la máquina virtual de SQLite.")
    if ejecutar:
        _sqlite_medir(motor, sql, salida)
    return salida


def _sqlite_medir(motor, sql: str, salida: dict) -> None:
    import sqlite3
    con = motor._con
    # Un SAVEPOINT vale dentro y fuera de una transacción; deshacerlo deja todo como estaba.
    con.execute("SAVEPOINT chimera_plan")
    try:
        inicio = time.perf_counter()
        cursor = con.execute(sql)
        filas = 0
        if cursor.description is not None:
            while lote := cursor.fetchmany(5000):
                filas += len(lote)
        else:
            filas = max(cursor.rowcount, 0)
        cursor.close()
        salida["total_ms"] = salida["ejecucion_ms"] = round((time.perf_counter() - inicio) * 1000, 3)
        salida["filas"] = filas
        salida["medido"] = True
    except sqlite3.Error as e:
        raise ErrorDeBase(str(e)) from None
    finally:
        con.execute("ROLLBACK TO chimera_plan")
        con.execute("RELEASE chimera_plan")


# ── PostgreSQL ──────────────────────────────────────────────────────────────
def _postgres(motor, sql: str, ejecutar: bool) -> dict:
    opciones = "ANALYZE, BUFFERS, VERBOSE, FORMAT JSON" if ejecutar else "VERBOSE, FORMAT JSON"
    dentro = motor.en_transaccion
    try:
        with motor._cursor() as c:
            c.execute("SAVEPOINT chimera_plan" if dentro else "BEGIN")
            try:
                c.execute(f"EXPLAIN ({opciones}) {sql}")
                crudo = c.fetchone()[0]
            finally:
                if dentro:
                    c.execute("ROLLBACK TO SAVEPOINT chimera_plan")
                    c.execute("RELEASE SAVEPOINT chimera_plan")
                else:
                    c.execute("ROLLBACK")
    except Exception as e:
        raise motor._error(e) from None
    datos = json.loads(crudo) if isinstance(crudo, str) else crudo
    raiz = datos[0] if isinstance(datos, list) else datos
    salida = _salida(medido=ejecutar, texto=json.dumps(datos, indent=2, ensure_ascii=False))
    salida["planificacion_ms"] = raiz.get("Planning Time")
    salida["ejecucion_ms"] = raiz.get("Execution Time")
    if salida["ejecucion_ms"] is not None:
        salida["total_ms"] = round(salida["ejecucion_ms"] + (salida["planificacion_ms"] or 0), 3)
    _pg_nodo(raiz["Plan"], 0, salida["pasos"])
    if salida["pasos"]:
        salida["filas"] = salida["pasos"][0]["filas"]
    for t in raiz.get("Triggers", []) or []:
        salida["avisos"].append(f"Disparador «{t.get('Trigger Name')}»: {t.get('Time', 0):.3f} ms "
                                f"en {t.get('Calls', 0)} llamadas.")
    jit = raiz.get("JIT")
    if jit:
        total = (jit.get("Timing") or {}).get("Total")
        if total:
            salida["avisos"].append(f"Compilación JIT: {total:.1f} ms de {jit.get('Functions', 0)} funciones.")
    return salida


def _pg_nodo(nodo: dict, nivel: int, pasos: list) -> float:
    """Añade el paso y sus hijos; devuelve su tiempo total (ms, todos los bucles)."""
    tipo = nodo.get("Node Type", "?")
    titulo = tipo
    if nodo.get("Join Type") and "Join" in tipo or tipo == "Nested Loop":
        titulo = f"{tipo} ({nodo.get('Join Type', '')})" if nodo.get("Join Type") else tipo
    if nodo.get("Strategy") and tipo == "Aggregate":
        titulo = f"Aggregate ({nodo['Strategy']})"
    objeto = nodo.get("Relation Name") or nodo.get("CTE Name") or nodo.get("Function Name") or ""
    if objeto and nodo.get("Alias") and nodo["Alias"] != objeto:
        objeto = f"{objeto} AS {nodo['Alias']}"
    paso = _paso(nivel, titulo, objeto=objeto, clase=_clase(tipo))
    pasos.append(paso)

    bucles = nodo.get("Actual Loops")
    total = nodo.get("Actual Total Time")
    paso["bucles"] = bucles
    paso["estimadas"] = nodo.get("Plan Rows")
    paso["coste"] = nodo.get("Total Cost")
    if total is not None and bucles is not None:
        paso["filas"] = round(nodo.get("Actual Rows", 0) * bucles)
        paso["tiempo_ms"] = round(total * bucles, 3)

    _dato(paso, "Índice", nodo.get("Index Name"))
    _dato(paso, "Condición del índice", nodo.get("Index Cond"))
    _dato(paso, "Condición recomprobada", nodo.get("Recheck Cond"))
    _dato(paso, "Filtro", nodo.get("Filter"))
    _dato(paso, "Condición de unión", nodo.get("Hash Cond") or nodo.get("Merge Cond") or nodo.get("Join Filter"))
    _dato(paso, "Ordena por", nodo.get("Sort Key"))
    _dato(paso, "Agrupa por", nodo.get("Group Key"))
    _dato(paso, "Columnas que devuelve", nodo.get("Output"))
    _dato(paso, "Coste estimado", f"{nodo.get('Startup Cost', 0)} … {nodo.get('Total Cost', 0)}")
    _dato(paso, "Filas estimadas", nodo.get("Plan Rows"))
    _dato(paso, "Ancho estimado de fila", f"{nodo['Plan Width']} bytes" if "Plan Width" in nodo else None)
    if total is not None:
        _dato(paso, "Tiempo real (primera … última fila)",
              f"{nodo.get('Actual Startup Time', 0):.3f} … {total:.3f} ms × {bucles} bucles")
        _dato(paso, "Filas reales", f"{nodo.get('Actual Rows', 0)} por bucle")

    # Los bitmaps: cuántos bloques de la tabla marcó el índice y si cupieron exactos.
    exactos, perdida = nodo.get("Exact Heap Blocks"), nodo.get("Lossy Heap Blocks")
    _dato(paso, "Bloques del mapa de bits exactos", exactos)
    _dato(paso, "Bloques del mapa de bits aproximados", perdida)
    _dato(paso, "Filas descartadas al recomprobar", nodo.get("Rows Removed by Index Recheck"))
    if perdida:
        paso["avisos"].append(f"El mapa de bits no cupo en work_mem y se volvió aproximado en {perdida} "
                              "bloques: hubo que recomprobar cada fila. Subir work_mem lo evita.")
    if tipo == "BitmapAnd" or tipo == "BitmapOr":
        paso["avisos"].append("Combina varios índices en un mapa de bits: un índice compuesto podría "
                              "resolverlo de una vez.")

    _dato(paso, "Filas descartadas por el filtro", nodo.get("Rows Removed by Filter"))
    _dato(paso, "Filas descartadas por la unión", nodo.get("Rows Removed by Join Filter"))
    _dato(paso, "Lecturas a la tabla en un Index Only Scan", nodo.get("Heap Fetches"))

    # Memoria de ordenación y de hash.
    if nodo.get("Sort Method"):
        espacio = nodo.get("Sort Space Used")
        donde = "en disco" if nodo.get("Sort Space Type") == "Disk" else "en memoria"
        _dato(paso, "Ordenación", f"{nodo['Sort Method']}, {_bytes((espacio or 0) * 1024)} {donde}")
        if nodo.get("Sort Space Type") == "Disk":
            paso["avisos"].append("La ordenación no cupo en work_mem y se hizo en disco.")
    if nodo.get("Peak Memory Usage") is not None:
        _dato(paso, "Memoria del hash (pico)", _bytes(nodo["Peak Memory Usage"] * 1024))
        _dato(paso, "Cubos del hash", nodo.get("Hash Buckets"))
        tandas = nodo.get("Hash Batches") or 1
        _dato(paso, "Tandas del hash", tandas)
        if tandas > 1:
            paso["avisos"].append(f"La tabla hash no cupo en memoria y se partió en {tandas} tandas en disco.")

    # Búferes: páginas de 8 KB leídas de la caché compartida o del disco.
    for prefijo, que in (("Shared", "compartidos"), ("Local", "locales"), ("Temp", "temporales")):
        hit = nodo.get(f"{prefijo} Hit Blocks") or 0
        leido = nodo.get(f"{prefijo} Read Blocks") or 0
        escrito = nodo.get(f"{prefijo} Written Blocks") or 0
        sucio = nodo.get(f"{prefijo} Dirtied Blocks") or 0
        partes = []
        if hit:
            partes.append(f"{hit} en caché ({_bytes(hit * BLOQUE)})")
        if leido:
            partes.append(f"{leido} leídos de disco ({_bytes(leido * BLOQUE)})")
        if sucio:
            partes.append(f"{sucio} modificados")
        if escrito:
            partes.append(f"{escrito} escritos ({_bytes(escrito * BLOQUE)})")
        if partes:
            _dato(paso, f"Búferes {que}", " · ".join(partes))
    if (nodo.get("Temp Written Blocks") or 0) > 0:
        paso["avisos"].append("Usó archivos temporales en disco.")
    if nodo.get("Workers Planned"):
        _dato(paso, "Procesos en paralelo", f"{nodo.get('Workers Launched', 0)} de {nodo['Workers Planned']}")

    # Lo que se puede mejorar.
    if tipo == "Seq Scan" and (nodo.get("Rows Removed by Filter") or 0) > 1000 \
            and (nodo.get("Rows Removed by Filter") or 0) > 10 * max(nodo.get("Actual Rows") or 0, 1):
        paso["avisos"].append(f"Lee toda la tabla y tira {nodo['Rows Removed by Filter']} filas por cada "
                              "bucle: un índice en las columnas del filtro lo ahorraría.")
    real, estimada = nodo.get("Actual Rows"), nodo.get("Plan Rows")
    if real is not None and estimada and bucles:
        razon = max(real, 1) / max(estimada, 1)
        if razon >= 10 or razon <= 0.1:
            paso["avisos"].append(f"Esperaba {estimada} filas y salieron {real}: las estadísticas no "
                                  f"se corresponden (prueba ANALYZE{' ' + nodo['Relation Name'] if nodo.get('Relation Name') else ''}).")
    if total is not None and bucles == 0:
        paso["avisos"].append("Nunca se ejecutó.")

    hijos = 0.0
    for hijo in nodo.get("Plans", []) or []:
        hijos += _pg_nodo(hijo, nivel + 1, pasos)
    if paso["tiempo_ms"] is not None:
        paso["propio_ms"] = round(max(paso["tiempo_ms"] - hijos, 0.0), 3)
        return paso["tiempo_ms"]
    return hijos


# ── MySQL ───────────────────────────────────────────────────────────────────
_LINEA_MYSQL = re.compile(
    r"^(?P<sangria>\s*)-> (?P<titulo>.*?)"
    r"(?:\s+\(cost=(?P<coste>[\d.e+]+)(?:\.\.(?P<coste2>[\d.e+]+))?\s+rows=(?P<estimadas>[\d.e+]+)\))?"
    r"(?:\s+\(actual time=(?P<t1>[\d.]+)\.\.(?P<t2>[\d.]+)\s+rows=(?P<filas>[\d.e+]+)\s+loops=(?P<bucles>\d+)\))?"
    r"(?P<nunca>\s+\(never executed\))?\s*$")


def _mysql(motor, sql: str, ejecutar: bool) -> dict:
    dentro = motor.en_transaccion
    escribe = clasificar(sql) == ESCRITURA
    try:
        with motor._cursor() as c:
            # EXPLAIN ANALYZE ejecuta: una escritura va dentro de una transacción que se deshace.
            if ejecutar and escribe:
                c.execute("SAVEPOINT chimera_plan" if dentro else "START TRANSACTION")
            try:
                texto = None
                for forma in (("EXPLAIN ANALYZE ",) if ejecutar else ()) + ("EXPLAIN FORMAT=TREE ",):
                    try:
                        c.execute(forma + sql)
                        texto = "\n".join(str(f[0]) for f in c.fetchall())
                        medido = forma.startswith("EXPLAIN ANALYZE")
                        break
                    except Exception:
                        continue
                if texto is None:
                    c.execute("EXPLAIN " + sql)
                    columnas = [d[0] for d in c.description]
                    return _mysql_tabla(columnas, c.fetchall())
            finally:
                if ejecutar and escribe:
                    c.execute("ROLLBACK TO SAVEPOINT chimera_plan" if dentro else "ROLLBACK")
    except ErrorDeBase:
        raise
    except Exception as e:
        raise motor._error(e) from None
    salida = _salida(texto=texto, medido=medido)
    pila: list[dict] = []
    for linea in texto.splitlines():
        m = _LINEA_MYSQL.match(linea)
        if not m:
            if salida["pasos"] and linea.strip():
                salida["pasos"][-1]["titulo"] += " " + linea.strip()
            continue
        nivel = len(m["sangria"]) // 4
        titulo = m["titulo"]
        paso = _paso(nivel, titulo, clase=_clase(titulo))
        m2 = re.search(r"\bon (\S+)", titulo)
        if m2:
            paso["objeto"] = m2.group(1)
        if m["coste"]:
            paso["coste"] = float(m["coste2"] or m["coste"])
            paso["estimadas"] = float(m["estimadas"])
            _dato(paso, "Coste estimado", m["coste2"] or m["coste"])
            _dato(paso, "Filas estimadas", m["estimadas"])
        if m["t2"]:
            bucles = int(m["bucles"])
            paso["bucles"] = bucles
            paso["filas"] = round(float(m["filas"]) * bucles)
            paso["tiempo_ms"] = round(float(m["t2"]) * bucles, 3)
            _dato(paso, "Tiempo real (primera … última fila)", f"{m['t1']} … {m['t2']} ms × {bucles} bucles")
            _dato(paso, "Filas reales", f"{m['filas']} por bucle")
        if m["nunca"]:
            paso["avisos"].append("Nunca se ejecutó.")
        if titulo.startswith("Table scan"):
            paso["avisos"].append("Recorre la tabla entera: un índice en las columnas del filtro lo evitaría.")
        if "temporary" in titulo.lower():
            paso["avisos"].append("Usa una tabla temporal.")
        while pila and pila[-1]["nivel"] >= nivel:
            pila.pop()
        paso["_padre"] = pila[-1] if pila else None
        pila.append(paso)
        salida["pasos"].append(paso)
    # Tiempo propio = el suyo menos el de sus hijos directos.
    for paso in salida["pasos"]:
        padre = paso.pop("_padre", None)
        if padre is not None and paso["tiempo_ms"] is not None:
            padre["_hijos"] = padre.get("_hijos", 0.0) + paso["tiempo_ms"]
    for paso in salida["pasos"]:
        hijos = paso.pop("_hijos", 0.0)
        if paso["tiempo_ms"] is not None:
            paso["propio_ms"] = round(max(paso["tiempo_ms"] - hijos, 0.0), 3)
    if salida["pasos"] and salida["pasos"][0]["tiempo_ms"] is not None:
        salida["total_ms"] = salida["ejecucion_ms"] = salida["pasos"][0]["tiempo_ms"]
        salida["filas"] = salida["pasos"][0]["filas"]
    return salida


def _mysql_tabla(columnas: list[str], filas: list) -> dict:
    """El EXPLAIN de siempre (MySQL viejo o MariaDB): una fila por tabla."""
    salida = _salida(texto="\n".join("\t".join(str(v) for v in f) for f in filas))
    for fila in filas:
        d = dict(zip(columnas, fila))
        acceso = str(d.get("type") or "")
        paso = _paso(0, f"{d.get('select_type', '')} · acceso {acceso}", objeto=str(d.get("table") or ""),
                     clase="recorrido" if acceso == "ALL" else "indice")
        for clave, nombre in (("possible_keys", "Índices posibles"), ("key", "Índice usado"),
                              ("key_len", "Bytes del índice"), ("ref", "Compara con"),
                              ("rows", "Filas estimadas"), ("filtered", "% que pasa el filtro"),
                              ("Extra", "Extra")):
            _dato(paso, nombre, d.get(clave))
        try:
            paso["estimadas"] = paso["coste"] = float(d.get("rows") or 0)
        except (TypeError, ValueError):
            pass
        if acceso == "ALL":
            paso["avisos"].append("Recorre la tabla entera.")
        if "filesort" in str(d.get("Extra") or ""):
            paso["avisos"].append("Ordena aparte (filesort): un índice con ese orden lo evitaría.")
        salida["pasos"].append(paso)
    return salida
