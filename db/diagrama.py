"""
diagrama.py — las tablas y sus claves foráneas, colocadas para leerse de izquierda a
derecha, y todo centrado.

Cada grupo de tablas relacionadas entre sí (una «isla») se coloca aparte, en capas: una
tabla va a la derecha de todas las que referencia, así que las «madres» (clientes,
productos) quedan a la izquierda. Dentro de cada capa se ordena por la posición media de
sus vecinas (baricentro, en pasadas de ida y vuelta: es lo que más cruces quita por lo
que cuesta) y cada capa se centra en vertical. Las islas van en filas centradas, la mayor
primero; debajo, las tablas sin relaciones, en un muro (cada una a la columna más corta),
también centrado.

Salen las tarjetas en píxeles y las flechas como «de qué fila de qué tarjeta a cuál»: la
ventana las traza desde donde estén las tarjetas, que se pueden arrastrar (y lo movido se
recuerda por base: `posiciones`). La colocación sirve también al modelo entidad-relación
(`diagrama_er.py`): los nodos sólo tienen que tener `nombre` y decir quiénes son sus madres.
"""
from __future__ import annotations

import json
import math
import os
import re
from pathlib import Path

from ..core.store import registry
from .esquema import Esquema, Tabla

ANCHO = 240
CABECERA = 32
FILA = 22
MAX_COLUMNAS = 14
HUECO_X = 88
HUECO_Y = 24
HUECO_ISLAS = 100
ALTO_MAX = 2400            # una capa más alta que esto se parte en varias columnas
MARGEN = 40
#: Lo ancho que se busca que salga el conjunto: una pantalla (16:10), no una tira.
PROPORCION = 1.7
#: Bases de las que se recuerda dónde se dejaron las tarjetas.
MAX_BASES = 60
#: Qué columnas lleva cada tarjeta: todas, sólo las de las claves o ninguna (sólo el nombre).
COLUMNAS = ("todas", "claves", "ninguna")

_EFECTO = {
    "CASCADE": "se borran también sus filas que apunten allí",
    "SET NULL": "{cols} se queda en NULL",
    "SET DEFAULT": "{cols} vuelve a su valor por defecto",
}


def _madres(esquema: Esquema, t: Tabla) -> list[Tabla]:
    salida = []
    for fk in t.claves_foraneas:
        m = esquema.tabla(fk.tabla)
        if m is not None and m is not t and m not in salida:
            salida.append(m)
    return salida


def _capas(nodos: list, madres) -> dict[str, int]:
    """Camino más largo desde un nodo sin madres; un ciclo se corta donde se detecta."""
    capa: dict[str, int] = {}
    visitando: set[str] = set()

    def de(t) -> int:
        clave = t.nombre.lower()
        if clave in capa:
            return capa[clave]
        if clave in visitando:
            return 0
        visitando.add(clave)
        valor = max((de(m) + 1 for m in madres(t)), default=0)
        visitando.discard(clave)
        capa[clave] = valor
        return valor

    for t in nodos:
        de(t)
    return capa


def agrupar(nodos: list, madres) -> list[list]:
    """Los grupos de nodos unidos (en cualquier sentido); la mayor primero."""
    vecinas: dict[str, set[str]] = {t.nombre.lower(): set() for t in nodos}
    for t in nodos:
        for m in madres(t):
            if m.nombre.lower() in vecinas:
                vecinas[t.nombre.lower()].add(m.nombre.lower())
                vecinas[m.nombre.lower()].add(t.nombre.lower())
    por_nombre = {t.nombre.lower(): t for t in nodos}
    vistas: set[str] = set()
    islas = []
    for t in nodos:
        if t.nombre.lower() in vistas:
            continue
        isla, pendientes = [], [t.nombre.lower()]
        vistas.add(t.nombre.lower())
        while pendientes:
            n = pendientes.pop()
            isla.append(por_nombre[n])
            for v in sorted(vecinas[n] - vistas):
                vistas.add(v)
                pendientes.append(v)
        islas.append(sorted(isla, key=lambda x: x.nombre.lower()))
    return sorted(islas, key=lambda i: (-len(i), i[0].nombre.lower()))


def _ordenar(capas: list[list], madres) -> None:
    """Pasadas de ida (por la posición media de las madres) y de vuelta (de las hijas)."""
    hijas: dict[str, list] = {}
    for capa in capas:
        for t in capa:
            for m in madres(t):
                hijas.setdefault(m.nombre.lower(), []).append(t)
    for pasada in range(4):
        ida = pasada % 2 == 0
        for n in (range(1, len(capas)) if ida else range(len(capas) - 2, -1, -1)):
            pos = {t.nombre.lower(): (i + 0.5) / len(c) for c in capas for i, t in enumerate(c)}

            def clave(par, ida=ida, pos=pos):
                i, t = par
                vecinas = madres(t) if ida else hijas.get(t.nombre.lower(), [])
                ps = [pos[v.nombre.lower()] for v in vecinas if v is not t and v.nombre.lower() in pos]
                return (sum(ps) / len(ps) if ps else pos[t.nombre.lower()], i)

            capas[n] = [t for _, t in sorted(enumerate(capas[n]), key=clave)]


def unicas(t: Tabla) -> list[set[str]]:
    """Los grupos de columnas que no se repiten (la clave primaria y cada índice único), en minúsculas."""
    grupos = [{c.lower() for c in t.pk()}] if t.pk() else []
    return grupos + [{c.lower() for c in i.columnas} for i in t.indices if i.unico]


def _columnas_vistas(t: Tabla, columnas: str = "todas") -> tuple[list[dict], int]:
    """Clave primaria, luego claves foráneas, luego el resto: lo que explica las flechas, arriba."""
    foraneas = {c.lower() for fk in t.claves_foraneas for c in fk.columnas}
    sueltas = {next(iter(g)) for g in unicas(t) if len(g) == 1}
    orden = sorted(t.columnas, key=lambda c: (0 if c.pk else 1 if c.nombre.lower() in foraneas else 2))
    if columnas == "claves":
        orden = [c for c in orden if c.pk or c.nombre.lower() in foraneas]
    elif columnas == "ninguna":
        orden = []
    vistas = [{"nombre": c.nombre, "tipo": c.tipo, "pk": bool(c.pk), "fk": c.nombre.lower() in foraneas,
               "unica": not c.pk and c.nombre.lower() in sueltas, "nula": c.nula} for c in orden[:MAX_COLUMNAS]]
    return vistas, max(0, len(t.columnas) - len(vistas))


def _alto(vistas: list, mas: int) -> int:
    return CABECERA + FILA * (len(vistas) + (1 if mas else 0)) + (6 if vistas or mas else 0)


def _fila(caja: dict, columna: str) -> int:
    """En qué fila de la tarjeta está la columna; -1 si no cabe (la flecha va a la cabecera)."""
    for i, c in enumerate(caja["columnas"]):
        if c["nombre"].lower() == columna.lower():
            return i
    return -1


def colocar_isla(isla: list, madres, caja, hueco_x: int = HUECO_X,
                 hueco_y: int = HUECO_Y) -> tuple[list[dict], int, int]:
    """Las cajas de una isla, con x/y relativos a ella; y su ancho y su alto. Cada capa va en
    una columna tan ancha como su caja más ancha, con las demás centradas en ella."""
    capa = _capas(isla, madres)
    capas = [[t for t in isla if capa[t.nombre.lower()] == n] for n in range(max(capa.values()) + 1)]
    capas = [c for c in capas if c]
    _ordenar(capas, madres)
    # Cada capa en una columna (o varias, si no cabe): (cajas, hueco antes de la columna).
    columnas: list[tuple[list[dict], int]] = []
    for n, grupo in enumerate(capas):
        actual, alto, hueco = [], 0, hueco_x if n else 0
        for t in grupo:
            c = caja(t)
            if actual and alto + c["alto"] > ALTO_MAX:
                columnas.append((actual, hueco))
                actual, alto, hueco = [], 0, hueco_x // 2
            actual.append(c)
            alto += c["alto"] + hueco_y
        columnas.append((actual, hueco))
    altos = [sum(c["alto"] for c in col) + hueco_y * (len(col) - 1) for col, _ in columnas]
    alto_isla = max(altos)
    x, cajas = 0, []
    for (col, hueco), alto in zip(columnas, altos):
        x += hueco
        ancho_col = max(c["ancho"] for c in col)
        y = (alto_isla - alto) // 2
        for c in col:
            c["x"], c["y"] = x + (ancho_col - c["ancho"]) // 2, y
            y += c["alto"] + hueco_y
            cajas.append(c)
        x += ancho_col
    return cajas, x, alto_isla


def componer(islas: list[tuple[list[dict], int, int]], muro: list[dict], hueco_y: int = HUECO_Y,
             hueco_islas: int = HUECO_ISLAS) -> dict:
    """Las islas en filas centradas (la mayor primero) y, debajo, las sueltas en un muro
    centrado (cada una a la columna más corta). Devuelve las cajas ya con el margen puesto."""
    for n, (cajas_isla, _, _) in enumerate(islas):
        for c in cajas_isla:
            c["isla"] = n
    paso = max((c["ancho"] for c in muro), default=0) + hueco_y
    # El ancho del conjunto: el de la isla más ancha, o el que dé una pantalla (PROPORCION).
    area = sum((c["ancho"] + hueco_y) * (c["alto"] + hueco_y) for i in islas for c in i[0]) \
        + sum(paso * (c["alto"] + hueco_y) for c in muro)
    ancho = max([w for _, w, _ in islas]
                + [min(len(muro), 3) * paso - hueco_y if muro else 0, int(math.sqrt(area * PROPORCION))])

    # ── las islas, en filas centradas (cada una centrada en el alto de su fila) ──
    cajas: list[dict] = []
    fila_actual: list[tuple[list[dict], int, int]] = []

    def cerrar_fila(y0: int) -> int:
        if not fila_actual:
            return y0
        largo = sum(w for _, w, _ in fila_actual) + hueco_islas * (len(fila_actual) - 1)
        alto_fila = max(h for _, _, h in fila_actual)
        x = (ancho - largo) // 2
        for cajas_isla, w, h in fila_actual:
            dy = y0 + (alto_fila - h) // 2
            for c in cajas_isla:
                c["x"] += x
                c["y"] += dy
                cajas.append(c)
            x += w + hueco_islas
        fila_actual.clear()
        return y0 + alto_fila + hueco_islas

    y = 0
    for isla in islas:
        largo = sum(w for _, w, _ in fila_actual) + hueco_islas * len(fila_actual) + isla[1]
        if fila_actual and largo > ancho:
            y = cerrar_fila(y)
        fila_actual.append(isla)
    y = cerrar_fila(y)
    if islas:
        y -= hueco_islas

    # ── las sueltas: un muro centrado, cada una a la columna más corta ──
    y_sueltas, x_sueltas = -1, 0
    if muro:
        y_sueltas = y + (70 if islas else 0)
        n_col = max(1, min(len(muro), (ancho + hueco_y) // paso))
        x_sueltas = (ancho - (n_col * paso - hueco_y)) // 2
        fondos = [y_sueltas + 30] * n_col
        for c in muro:
            k = fondos.index(min(fondos))
            c["x"] = x_sueltas + k * paso + (paso - hueco_y - c["ancho"]) // 2
            c["y"], c["suelta"] = fondos[k], True
            fondos[k] += c["alto"] + hueco_y
            cajas.append(c)
        y = max(fondos) - hueco_y

    for c in cajas:
        c["x"] += MARGEN
        c["y"] += MARGEN
    return {"cajas": cajas, "ancho": ancho + 2 * MARGEN, "alto": max(y, 0) + 2 * MARGEN,
            "ySueltas": y_sueltas + MARGEN if muro else -1, "xSueltas": x_sueltas + MARGEN}


def diagrama(esquema: Esquema, filas: dict[str, int] | None = None, columnas: str = "todas") -> dict:
    filas = filas or {}
    tablas = [t for t in esquema.tablas if t.tipo == "tabla"]
    relacionadas = set()
    for t in tablas:
        for fk in t.claves_foraneas:            # incluida la que se referencia a sí misma
            m = esquema.tabla(fk.tabla)
            if m is not None:
                relacionadas.add(t.nombre.lower())
                relacionadas.add(m.nombre.lower())
    conectadas = [t for t in tablas if t.nombre.lower() in relacionadas]
    sueltas = [t for t in tablas if t.nombre.lower() not in relacionadas]

    def madres(t: Tabla) -> list[Tabla]:
        return _madres(esquema, t)

    def caja(t: Tabla) -> dict:
        vistas, mas = _columnas_vistas(t, columnas)
        return {"nombre": t.nombre, "columnas": vistas, "mas": mas, "x": 0, "y": 0, "ancho": ANCHO,
                "alto": _alto(vistas, mas), "filas": filas.get(t.nombre), "suelta": False, "isla": -1}

    islas = [colocar_isla(isla, madres, caja) for isla in agrupar(conectadas, madres)]
    puesto = componer(islas, [caja(t) for t in sueltas])
    cajas = puesto["cajas"]
    por_nombre = {c["nombre"].lower(): c for c in cajas}

    # ── las flechas: de la columna referenciada (madre) a la que referencia (hija) ──
    aristas = []
    for t in conectadas:
        hija = por_nombre[t.nombre.lower()]
        nulas = {c.nombre.lower() for c in t.columnas if c.nula and not c.pk}
        grupos = unicas(t)
        for fk in t.claves_foraneas:
            m = esquema.tabla(fk.tabla)
            if m is None or m.nombre.lower() not in por_nombre:
                continue
            madre = por_nombre[m.nombre.lower()]
            propias = {c.lower() for c in fk.columnas}
            # Para los extremos de pata de gallo: ¿toda fila apunta a una? ¿y a una distinta cada vez (1:1)?
            aristas.append({"desde": m.nombre, "hasta": t.nombre, "columnas": fk.columnas,
                            "aColumnas": fk.a_columnas, "alBorrar": fk.al_borrar or "NO ACTION",
                            "alCambiar": fk.al_cambiar or "NO ACTION",
                            "obligatoria": not (propias & nulas), "unica": propias in grupos,
                            "filaDesde": _fila(madre, fk.a_columnas[0] if fk.a_columnas else ""),
                            "filaHasta": _fila(hija, fk.columnas[0])})

    return {"notacion": "tablas", "tablas": cajas, "aristas": aristas, "ancho": puesto["ancho"],
            "alto": puesto["alto"], "ySueltas": puesto["ySueltas"], "xSueltas": puesto["xSueltas"],
            "sueltas": len(sueltas), "conectadas": len(conectadas), "islas": len(islas),
            "cabecera": CABECERA, "fila": FILA, "columnasVistas": columnas,
            "vistas": sum(1 for t in esquema.tablas if t.tipo == "vista"),
            "aproximadas": esquema.motor != "sqlite"}


# ── lo movido a mano, por base ──────────────────────────────────────────────
def _archivo_posiciones() -> Path:
    return registry.HOME / "db_diagramas.json"


def _todas_las_posiciones() -> dict:
    try:
        datos = json.loads(registry._con_reintentos(lambda: _archivo_posiciones().read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {}
    return datos if isinstance(datos, dict) else {}


def posiciones(clave: str) -> dict:
    """{tabla: [x, y]} de las tarjetas que se movieron a mano en el diagrama de esa base."""
    guardadas = _todas_las_posiciones().get(clave)
    if not isinstance(guardadas, dict):
        return {}
    return {t: [float(p[0]), float(p[1])] for t, p in guardadas.items()
            if isinstance(p, list) and len(p) == 2 and all(isinstance(v, (int, float)) for v in p)}


def guardar_posiciones(clave: str, pos: dict) -> None:
    """Vacío = volver a la colocación automática. Se recuerdan las `MAX_BASES` últimas."""
    todas = _todas_las_posiciones()
    todas.pop(clave, None)
    if pos:
        todas[clave] = {t: [round(float(p[0]), 1), round(float(p[1]), 1)] for t, p in pos.items()}
    todas = dict(list(todas.items())[-MAX_BASES:])
    ruta = _archivo_posiciones()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_suffix(".json.tmp")
    temporal.write_text(json.dumps(todas, ensure_ascii=False), encoding="utf-8")
    registry._con_reintentos(lambda: os.replace(temporal, ruta))


# ── qué arrastra borrar ─────────────────────────────────────────────────────
def dependientes(esquema: Esquema, nombre: str) -> dict:
    """Si se borran filas de `nombre`: qué hacen las tablas que la referencian (según su
    ON DELETE), siguiendo las cascadas; y qué vistas dejarían de funcionar si se borra la tabla."""
    origen = esquema.tabla(nombre)
    if origen is None:
        return {"tabla": nombre, "efectos": [], "vistas": [], "bloquea": False}
    efectos = []
    vistos = {origen.nombre.lower()}
    pendientes = [(origen, 1)]
    while pendientes:
        madre, nivel = pendientes.pop(0)
        for t in esquema.tablas:
            for fk in t.claves_foraneas:
                if esquema.tabla(fk.tabla) is not madre:
                    continue
                regla = (fk.al_borrar or "NO ACTION").upper()
                cols = ", ".join(fk.columnas)
                efecto = _EFECTO.get(regla, "impide borrar las filas a las que apunte").format(cols=cols)
                efectos.append({"tabla": t.nombre, "desde": madre.nombre, "columnas": fk.columnas,
                                "regla": regla, "efecto": efecto, "nivel": nivel,
                                "bloquea": regla not in _EFECTO})
                if regla == "CASCADE" and t.nombre.lower() not in vistos:
                    vistos.add(t.nombre.lower())
                    pendientes.append((t, nivel + 1))
    patron = re.compile(r"(?<![\w$])[\"`\[]?" + re.escape(origen.nombre.split(".")[-1]) + r"[\"`\]]?(?![\w$])", re.I)
    vistas = [t.nombre for t in esquema.tablas if t.tipo == "vista" and patron.search(t.sql or "")]
    return {"tabla": origen.nombre, "efectos": efectos, "vistas": vistas,
            "bloquea": any(e["bloquea"] for e in efectos)}
