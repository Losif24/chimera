"""
diagrama_svg.py — el diagrama como imagen vectorial (SVG): se amplía sin pixelarse y se pega
en Word, Docs o una presentación. Sale de los mismos datos y posiciones que la ventana (lo
movido a mano incluido) y con su paleta: la oscura o la de «fondo blanco».

La geometría es la de `DbDiagrama.qml` (flechas y patas de gallo) y `DbDiagramaER.qml`
(líneas, cardinalidades y atributos): si cambia allí, cambia aquí.
"""
from __future__ import annotations

import math
from html import escape

from .diagrama_er import ancho_texto

PALETA = {"fondo": "#ffffff", "tarjeta": "#ffffff", "cabecera": "#efefef", "borde": "#d4d4d4",
          "bordeFuerte": "#8c8c8c", "tinta": "#111111", "tenue": "#4d4d4d", "debil": "#7a7a7a",
          "ui": "Segoe UI", "mono": "Consolas", "diminuto": 12, "chico": 13, "cuerpo": 15, "tipo": 11,
          "marca": 10, "radio": 7}
#: Cuánto se comban las líneas repetidas entre una entidad y una relación (consigo misma).
COMBA = 70


def _recortar(texto: str, ancho: float, px: float, negrita: bool = False) -> str:
    if ancho_texto(texto, px, negrita) <= ancho:
        return texto
    while texto and ancho_texto(texto + "…", px, negrita) > ancho:
        texto = texto[:-1]
    return texto + "…"


class _Lienzo:
    def __init__(self, p: dict):
        self.p = p
        self.partes: list[str] = []

    def texto(self, x: float, y: float, s: str, px: float, color: str, negrita: bool = False,
              mono: bool = False, ancla: str = "start", cursiva: bool = False, extra: str = "") -> None:
        """`y` es el centro de la línea (la base se calcula: no todos leen dominant-baseline)."""
        familia = escape(self.p["mono"]) + ", Consolas, monospace" if mono else escape(self.p["ui"]) + ", Segoe UI, sans-serif"
        estilo = (' font-weight="600"' if negrita else "") + (' font-style="italic"' if cursiva else "")
        self.partes.append(f'<text x="{x:.1f}" y="{y + px * 0.35:.1f}" font-family="{familia}" font-size="{px}" '
                           f'fill="{color}" text-anchor="{ancla}"{estilo}{extra}>{escape(s)}</text>')

    def camino(self, d: str, color: str, grosor: float = 1.0, relleno: str = "none", trazos: str = "") -> None:
        extra = f' stroke-dasharray="{trazos}"' if trazos else ""
        self.partes.append(f'<path d="{d}" fill="{relleno}" stroke="{color}" stroke-width="{grosor}"'
                           f' stroke-linecap="round" stroke-linejoin="round"{extra}/>')

    def circulo(self, x: float, y: float, r: float, color: str, relleno: str) -> None:
        self.partes.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{relleno}" stroke="{color}" stroke-width="1.1"/>')

    def elipse(self, x: float, y: float, rx: float, ry: float, color: str, relleno: str, trazos: str = "") -> None:
        extra = f' stroke-dasharray="{trazos}"' if trazos else ""
        self.partes.append(f'<ellipse cx="{x:.1f}" cy="{y:.1f}" rx="{rx:.1f}" ry="{ry:.1f}" fill="{relleno}" '
                           f'stroke="{color}" stroke-width="1"{extra}/>')

    def caja(self, x: float, y: float, w: float, h: float, r: float, color: str, relleno: str, grosor: float = 1) -> None:
        self.partes.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{r}" '
                           f'fill="{relleno}" stroke="{color}" stroke-width="{grosor}"/>')


def svg(datos: dict, posiciones: dict | None = None, paleta: dict | None = None) -> str:
    """El SVG de lo que devuelve `diagrama.diagrama` o `diagrama_er.diagrama_er`, con las
    tarjetas donde estén ahora ({nombre: [x, y]})."""
    p = {**PALETA, **{k: v for k, v in (paleta or {}).items() if v not in (None, "")}}
    pos = {k: (float(v[0]), float(v[1])) for k, v in (posiciones or {}).items()
           if isinstance(v, (list, tuple)) and len(v) == 2}
    lienzo = _Lienzo(p)
    er = datos.get("notacion") == "er"
    cajas = datos.get("nodos" if er else "tablas", []) or []
    ancho, alto = float(datos.get("ancho", 0)), float(datos.get("alto", 0))
    for c in cajas:
        x, y = pos.get(c["nombre"], (c["x"], c["y"]))
        ancho, alto = max(ancho, x + c["ancho"] + 40), max(alto, y + c["alto"] + 40)
    lienzo.partes.append(f'<rect width="{math.ceil(ancho)}" height="{math.ceil(alto)}" fill="{p["fondo"]}"/>')
    if datos.get("ySueltas", -1) >= 0:
        lienzo.texto(datos.get("xSueltas", 0), datos["ySueltas"] + 12, "SIN RELACIONES", p["diminuto"], p["debil"],
                     negrita=True, extra=' letter-spacing="1"')
    (_er if er else _tablas)(datos, pos, p, lienzo)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{math.ceil(ancho)}" height="{math.ceil(alto)}" '
            f'viewBox="0 0 {math.ceil(ancho)} {math.ceil(alto)}">\n' + "\n".join(lienzo.partes) + "\n</svg>\n")


# ── tablas y flechas (pata de gallo) ────────────────────────────────────────
def geometria(m: tuple, h: tuple, a: dict, cab: float, fila: float) -> dict:
    """Como `DbDiagrama._geometria`: de qué lado sale y entra la curva y cuánto se aleja."""
    (mx, my, mw), (hx, hy, hw) = m, h
    y1 = my + (cab + fila * (a["filaDesde"] + 0.5) if a.get("filaDesde", -1) >= 0 else cab / 2)
    y2 = hy + (cab + fila * (a["filaHasta"] + 0.5) if a.get("filaHasta", -1) >= 0 else cab / 2)
    mc, hc = mx + mw / 2, hx + hw / 2
    if a["desde"] == a["hasta"] or abs(mc - hc) < mw * 0.6:
        g = {"x1": mx + mw, "l1": 1, "x2": hx + hw, "l2": 1}
    elif mc < hc:
        g = {"x1": mx + mw, "l1": 1, "x2": hx, "l2": -1}
    else:
        g = {"x1": mx, "l1": -1, "x2": hx + hw, "l2": 1}
    g["y1"], g["y2"] = y1, y2
    g["c"] = (46 + min(80, abs(y2 - y1) * 0.12)) if g["l1"] == g["l2"] else max(40, abs(g["x2"] - g["x1"]) / 2)
    return g


def _marcas(L: _Lienzo, g: dict, a: dict, color: str, fondo: str) -> None:
    """Los extremos: en la madre, | (una) y | u o (seguro una, o quizá ninguna); en la hija, la
    pata (muchas) o | si cada madre tiene a lo sumo una, y o (pueden ser ninguna)."""
    x1, y1, s1, x2, y2, s2 = g["x1"], g["y1"], g["l1"], g["x2"], g["y2"], g["l2"]
    trazos = [f"M{x1 + s1 * 6:.1f} {y1 - 5:.1f}V{y1 + 5:.1f}"]
    if a.get("obligatoria"):
        trazos.append(f"M{x1 + s1 * 10:.1f} {y1 - 5:.1f}V{y1 + 5:.1f}")
    if a.get("unica"):
        trazos.append(f"M{x2 + s2 * 6:.1f} {y2 - 5:.1f}V{y2 + 5:.1f}")
    else:
        punta = x2 + s2 * 11
        trazos.append(f"M{punta:.1f} {y2:.1f}L{x2:.1f} {y2 - 5:.1f}M{punta:.1f} {y2:.1f}L{x2:.1f} {y2 + 5:.1f}")
    L.camino("".join(trazos), color, 1.4)
    if not a.get("obligatoria"):
        L.circulo(x1 + s1 * 14, y1, 3, color, fondo)
    L.circulo(x2 + s2 * (14 if a.get("unica") else 15), y2, 3, color, fondo)


def _tablas(d: dict, pos: dict, p: dict, L: _Lienzo) -> None:
    cab, fila = d.get("cabecera", 26), d.get("fila", 18)
    cajas = {t["nombre"]: (*pos.get(t["nombre"], (t["x"], t["y"])), t) for t in d.get("tablas", [])}
    for a in d.get("aristas", []):
        m, h = cajas.get(a["desde"]), cajas.get(a["hasta"])
        if not m or not h:
            continue
        g = geometria((m[0], m[1], m[2]["ancho"]), (h[0], h[1], h[2]["ancho"]), a, cab, fila)
        L.camino(f"M{g['x1']:.1f} {g['y1']:.1f}C{g['x1'] + g['l1'] * g['c']:.1f} {g['y1']:.1f} "
                 f"{g['x2'] + g['l2'] * g['c']:.1f} {g['y2']:.1f} {g['x2']:.1f} {g['y2']:.1f}", p["bordeFuerte"], 1.4)
        _marcas(L, g, a, p["bordeFuerte"], p["fondo"])
    r = p["radio"]
    for x, y, t in cajas.values():
        w, h = t["ancho"], t["alto"]
        L.caja(x, y, w, h, r, p["bordeFuerte"], p["tarjeta"])
        # La cabecera: arriba redondeada, abajo recta.
        L.camino(f"M{x + 0.5:.1f} {y + cab:.1f}V{y + r:.1f}Q{x + 0.5:.1f} {y + 0.5:.1f} {x + r:.1f} {y + 0.5:.1f}"
                 f"H{x + w - r:.1f}Q{x + w - 0.5:.1f} {y + 0.5:.1f} {x + w - 0.5:.1f} {y + r:.1f}V{y + cab:.1f}Z",
                 p["cabecera"], 0, relleno=p["cabecera"])
        filas = t.get("filas")
        cifra = "" if filas is None else ("≈" if d.get("aproximadas") else "") + f"{filas:,}".replace(",", ".")
        hueco = ancho_texto(cifra, p["diminuto"]) + 8 if cifra else 0
        L.texto(x + 10, y + cab / 2, _recortar(t["nombre"], w - 20 - hueco, p["chico"], True), p["chico"], p["tinta"], negrita=True)
        if cifra:
            L.texto(x + w - 10, y + cab / 2, cifra, p["diminuto"], p["debil"], mono=True, ancla="end")
        for i, c in enumerate(t.get("columnas", [])):
            cy = y + cab + fila * (i + 0.5)
            marca = "PK" if c.get("pk") else "FK" if c.get("fk") else "UQ" if c.get("unica") else ""
            if marca:
                L.texto(x + 8, cy, marca, p["marca"], p["tinta"] if c.get("pk") else p["debil"], negrita=True, mono=True)
            L.texto(x + 36, cy, _recortar(c["nombre"], w * 0.6 - 36, p["diminuto"]), p["diminuto"],
                    p["tinta"] if c.get("pk") or c.get("fk") else p["tenue"], negrita=bool(c.get("pk")))
            L.texto(x + w - 10, cy, _recortar(c.get("tipo") or "", w * 0.4 - 14, p["tipo"]), p["tipo"], p["debil"], mono=True, ancla="end")
        n = len(t.get("columnas", []))
        if t.get("mas"):
            texto = f"+{t['mas']} columna más" if t["mas"] == 1 else f"+{t['mas']} columnas más"
            if not n:
                texto = f"{t['mas']} columna" if t["mas"] == 1 else f"{t['mas']} columnas"
            L.texto(x + 36 if n else x + 10, y + cab + fila * (n + 0.5), texto, p["diminuto"], p["debil"], cursiva=True)


# ── entidad-relación (Chen) ─────────────────────────────────────────────────
def punto_er(e: tuple, r: tuple, lado: float, t: float) -> tuple[float, float]:
    """Un punto de la línea entre el centro de la entidad `e` y el de la relación `r`: recta,
    o combada a un lado si hay varias entre la misma pareja."""
    (ex, ey), (rx, ry) = e, r
    largo = math.hypot(rx - ex, ry - ey) or 1
    qx = (ex + rx) / 2 - (ry - ey) / largo * lado * COMBA
    qy = (ey + ry) / 2 + (rx - ex) / largo * lado * COMBA
    u = 1 - t
    return u * u * ex + 2 * u * t * qx + t * t * rx, u * u * ey + 2 * u * t * qy + t * t * ry


def rotulo_er(e: tuple, r: tuple, lado: float, w: float, h: float) -> tuple[float, float]:
    """Dónde va la cardinalidad: 12 px después de salir de la entidad (w × h), a un lado."""
    t = 0.0
    while t < 1:
        x, y = punto_er(e, r, lado, t)
        if abs(x - e[0]) > w / 2 or abs(y - e[1]) > h / 2:
            break
        t += 0.01
    salida = punto_er(e, r, lado, t)
    while t < 1:
        x, y = punto_er(e, r, lado, t)
        if math.hypot(x - salida[0], y - salida[1]) >= 12:
            break
        t += 0.01
    x, y = punto_er(e, r, lado, t)
    x2, y2 = punto_er(e, r, lado, min(1.0, t + 0.01))
    dx, dy = x2 - x, y2 - y
    largo = math.hypot(dx, dy) or 1
    nx, ny = -dy / largo, dx / largo
    signo = (1 if lado > 0 else -1) if lado else (1 if ny < 0 else -1)
    return x + nx * 9 * signo, y + ny * 9 * signo


def _er(d: dict, pos: dict, p: dict, L: _Lienzo) -> None:
    nodos = {n["nombre"]: (*pos.get(n["nombre"], (n["x"], n["y"])), n) for n in d.get("nodos", [])}
    centro = {k: (x + n["cx"], y + n["cy"]) for k, (x, y, n) in nodos.items()}
    minmax = bool(p.get("minmax"))
    for li in d.get("lineas", []):
        if li["entidad"] not in nodos or li["relacion"] not in nodos:
            continue
        e, r, lado = centro[li["entidad"]], centro[li["relacion"]], li.get("lado", 0)
        q = punto_er(e, r, lado, 0.5)
        qx, qy = 2 * q[0] - (e[0] + r[0]) / 2, 2 * q[1] - (e[1] + r[1]) / 2
        trazo = f"M{e[0]:.1f} {e[1]:.1f}Q{qx:.1f} {qy:.1f} {r[0]:.1f} {r[1]:.1f}"
        if li.get("total"):
            L.camino(trazo, p["tinta"], 4.2)
            L.camino(trazo, p["fondo"], 1.8)
        else:
            L.camino(trazo, p["tinta"], 1.2)
    for li in d.get("lineas", []):
        if li["entidad"] not in nodos or li["relacion"] not in nodos:
            continue
        n = nodos[li["entidad"]][2]
        x, y = rotulo_er(centro[li["entidad"]], centro[li["relacion"]], li.get("lado", 0), n["w"], n["h"])
        texto = f"({li['min']},{li['max']})" if minmax else li["card"]
        L.texto(x, y, texto, p["diminuto"], p["tinta"], negrita=True, ancla="middle")
        if li.get("rol"):
            mx, my = punto_er(centro[li["entidad"]], centro[li["relacion"]], li.get("lado", 0), 0.5)
            L.texto(mx, my - 9, li["rol"], p["diminuto"], p["tenue"], cursiva=True, ancla="middle")
    for x, y, n in nodos.values():
        cx, cy = x + n["cx"], y + n["cy"]
        for a in n.get("atributos", []):
            ax, ay = x + a["x"] + a["w"] / 2, y + a["y"] + a["h"] / 2
            L.camino(f"M{cx:.1f} {cy:.1f}L{ax:.1f} {ay:.1f}", p["bordeFuerte"], 1)
        for a in n.get("atributos", []):
            ax, ay = x + a["x"] + a["w"] / 2, y + a["y"] + a["h"] / 2
            L.elipse(ax, ay, a["w"] / 2, a["h"] / 2, p["borde"] if a.get("mas") else p["bordeFuerte"], p["tarjeta"])
            texto = _recortar(a["nombre"], a["w"] * 0.8 - 6, p["diminuto"])
            L.texto(ax, ay, texto, p["diminuto"], p["debil"] if a.get("mas") else p["tinta"], ancla="middle",
                    cursiva=bool(a.get("mas")))
            if a.get("clave") or a.get("parcial"):
                medio = ancho_texto(texto, p["diminuto"]) / 2
                L.camino(f"M{ax - medio:.1f} {ay + 6:.1f}H{ax + medio:.1f}", p["tinta"], 0.9,
                         trazos="2.5 2" if a.get("parcial") else "")
        w, h = n["w"], n["h"]
        if n["clase"] == "entidad":
            L.caja(cx - w / 2, cy - h / 2, w, h, 2, p["tinta"], p["tarjeta"], 1.2)
            if n.get("debil"):
                L.caja(cx - w / 2 + 3.5, cy - h / 2 + 3.5, w - 7, h - 7, 1, p["tinta"], "none", 1)
            L.texto(cx, cy, _recortar(n["texto"], w - 20, p["cuerpo"], True), p["cuerpo"], p["tinta"], negrita=True, ancla="middle")
        else:
            rombo = f"M{cx:.1f} {cy - h / 2:.1f}L{cx + w / 2:.1f} {cy:.1f}L{cx:.1f} {cy + h / 2:.1f}L{cx - w / 2:.1f} {cy:.1f}Z"
            L.camino(rombo, p["tinta"], 1.2, relleno=p["tarjeta"])
            if n.get("debil"):
                f = 1 - 10 / w
                L.camino(f"M{cx:.1f} {cy - h / 2 * f:.1f}L{cx + w / 2 * f:.1f} {cy:.1f}L{cx:.1f} {cy + h / 2 * f:.1f}"
                         f"L{cx - w / 2 * f:.1f} {cy:.1f}Z", p["tinta"], 1)
            L.texto(cx, cy, _recortar(n["texto"], w * 0.62, p["chico"]), p["chico"], p["tinta"], ancla="middle")


# ── modelo relacional (como en clase: celdas en fila y flechas de la foránea a su clave) ──
REL_MARGEN = 40
REL_NOMBRE = 26     # la línea del nombre, encima de las celdas
REL_CELDA = 32      # alto de una celda (con el tipo debajo, 14 más)
REL_CARRIL = 10     # separación entre flechas paralelas
REL_HUECO = 26      # hueco mínimo bajo cada fila


def _ortogonal(puntos: list[tuple[float, float]], r: float = 5) -> str:
    """Un camino en ángulo recto con las esquinas redondeadas (sin pasarse del tramo más corto)."""
    d = f"M{puntos[0][0]:.1f} {puntos[0][1]:.1f}"
    for k in range(1, len(puntos) - 1):
        (ax, ay), (bx, by), (cx, cy) = puntos[k - 1], puntos[k], puntos[k + 1]
        l1, l2 = math.hypot(bx - ax, by - ay), math.hypot(cx - bx, cy - by)
        if not l1 or not l2:
            continue
        rr = min(r, l1 / 2, l2 / 2)
        d += (f"L{bx - (bx - ax) / l1 * rr:.1f} {by - (by - ay) / l1 * rr:.1f}"
              f"Q{bx:.1f} {by:.1f} {bx + (cx - bx) / l2 * rr:.1f} {by + (cy - by) / l2 * rr:.1f}")
    return d + f"L{puntos[-1][0]:.1f} {puntos[-1][1]:.1f}"


def _vecinas(rels: list[dict], foco: str) -> set[str]:
    """La tabla `foco` y las que se tocan con ella por una clave foránea (en cualquier sentido)."""
    f = foco.lower()
    salida = {r["nombre"] for r in rels if r["nombre"].lower() == f}
    for r in rels:
        for fk in r.get("foraneas", []):
            madre = str(fk.get("tabla", ""))
            if r["nombre"].lower() == f:
                salida.add(madre)
            elif madre.lower() == f:
                salida.add(r["nombre"])
    bajas = {s.lower() for s in salida}
    return {r["nombre"] for r in rels if r["nombre"].lower() in bajas}


def _final(L: _Lienzo, x: float, y: float, regla: str, color: str, fondo: str) -> None:
    """Lo que pasa al borrar la fila de la que se depende, en el arranque de la flecha:
    ● se impide · ◆ se borran también · ○ se vacía la columna."""
    regla = (regla or "").upper()
    if regla == "CASCADE":
        L.camino(f"M{x:.1f} {y - 4:.1f}L{x + 4:.1f} {y:.1f}L{x:.1f} {y + 4:.1f}L{x - 4:.1f} {y:.1f}Z", color, 1, relleno=color)
    elif regla in ("SET NULL", "SET DEFAULT"):
        L.circulo(x, y, 3.2, color, fondo)
    else:
        L.circulo(x, y, 3, color, color)


def _leyenda(L: _Lienzo, p: dict, x0: float, y0: float, ancho: float, deducidas: bool = False) -> float:
    """Qué significa cada trazo, debajo del dibujo. Devuelve el alto que ocupa."""
    px, color, tenue = p["diminuto"], p["tinta"], p["tenue"]
    piezas = []         # (ancho de la muestra, cómo pintarla, texto)

    def subrayado(nombre: str, negrita: bool, trazos: str):
        def pintar(x, y):
            L.texto(x, y, nombre, px, color, negrita=negrita)
            L.camino(f"M{x:.1f} {y + px * 0.62:.1f}h{ancho_texto(nombre, px, negrita):.1f}", color, 1.1, trazos=trazos)
        return ancho_texto(nombre, px, negrita), pintar

    piezas.append((*subrayado("id", True, ""), "clave primaria"))
    piezas.append((ancho_texto("id_otra", px), lambda x, y: L.texto(x, y, "id_otra", px, color, cursiva=True), "clave foránea"))
    piezas.append((*subrayado("correo", False, "1.5 2.5"), "valor que no se repite"))

    def flecha(trazos: str, final: str, deducida: bool = False):
        def pintar(x, y):
            c = p["debil"] if deducida else tenue
            L.texto(x, y, "N", px, c)
            if not deducida:
                _final(L, x + 16, y, final, c, p["fondo"])
            L.camino(f"M{x + 20:.1f} {y:.1f}H{x + 58:.1f}", c, 1.2 if deducida else 1.4, trazos=trazos)
            L.camino(f"M{x + 66:.1f} {y:.1f}L{x + 56:.1f} {y - 5:.1f}L{x + 56:.1f} {y + 5:.1f}Z", c, 1,
                     relleno=p["fondo"] if deducida else c)
            L.texto(x + 70, y, "1", px, c)
        return 78, pintar

    piezas.append((*flecha("", ""), "cada fila apunta a una sola de la otra tabla"))
    piezas.append((*flecha("5 4", ""), "puede quedar sin apuntar a nada"))
    piezas.append((*flecha("", "CASCADE"), "al borrar la otra, se borra también"))
    piezas.append((*flecha("", "SET NULL"), "al borrar la otra, se vacía"))
    if deducidas:
        piezas.append((*flecha("1.5 3", "", True), "deducida por el nombre: la base no la declara"))
    x, y, fila = x0, y0 + 12, 24
    limite = x0 + max(ancho, 560)
    for w, pintar, texto in piezas:
        total = w + 8 + ancho_texto(texto, px) + 28
        if x > x0 and x + total > limite:
            x, y = x0, y + fila
        pintar(x, y)
        L.texto(x + w + 8, y, texto, px, p["debil"])
        x += total
    return y + 12 - y0


def relacional(rels: list[dict], paleta: dict | None = None, tipos: bool = False, filtro: str = "",
               foco: str = "", leyenda: bool = True) -> dict:
    """Lo que devuelve `modelo.relaciones`, dibujado: una fila de celdas por relación (la clave
    subrayada, las foráneas en cursiva) y una flecha por clave foránea hasta la columna a la que
    apunta, por carriles que no pisan ninguna fila, con su cardinalidad (N → 1), si es opcional
    (discontinua) y qué pasa al borrar (el arranque). Lo que no casa con `filtro`, o no toca a
    la tabla `foco`, sale apagado. Devuelve {svg, ancho, alto, cajas: [{nombre, x, y, w, h,
    celdas: [{nombre, x, w, …}], vecinas}]}."""
    p = {**PALETA, **{k: v for k, v in (paleta or {}).items() if v not in (None, "")}}
    px, pxt, pxc = p["chico"], p["tipo"], p["diminuto"]
    alto_celda = REL_CELDA + (14 if tipos else 0)
    f = filtro.strip().lower()
    vivas = {r["nombre"] for r in rels if not f or f in r["nombre"].lower()
             or any(f in a["nombre"].lower() for a in r["atributos"])}
    if foco:
        vivas = _vecinas(rels, foco)
    enfocada = foco.lower()
    celdas, largo = [], []
    for r in rels:
        xs, x = {}, 0.0
        for a in r["atributos"]:
            w = ancho_texto(a["nombre"], px, a["pk"]) + 26
            if tipos and a.get("tipo"):
                w = max(w, len(a["tipo"]) * pxt * 0.6 + 18)
            w = max(48.0, float(math.ceil(w)))
            xs.setdefault(a["nombre"].lower(), (x, w))
            x += w
        celdas.append(xs)
        largo.append(max(x, ancho_texto(r["nombre"], p["cuerpo"], True)))
    fila_de = {r["nombre"].lower(): i for i, r in enumerate(rels)}
    flechas = []
    for i, r in enumerate(rels):
        atr = {a["nombre"].lower(): a for a in r["atributos"]}
        for fk in r.get("foraneas", []):
            j = fila_de.get(str(fk.get("tabla", "")).lower())
            if j is None or not fk.get("columnas"):
                continue
            destino = list(fk.get("aColumnas") or [])[:1] or [a["nombre"] for a in rels[j]["atributos"] if a["pk"]][:1]
            de, a = fk["columnas"][0].lower(), (destino[0].lower() if destino else "")
            if de in celdas[i] and a in celdas[j]:
                origen = atr.get(de, {})
                toca = not enfocada or enfocada in (r["nombre"].lower(), rels[j]["nombre"].lower())
                flechas.append({"hija": i, "madre": j, "de": de, "a": a,
                                "viva": r["nombre"] in vivas and rels[j]["nombre"] in vivas and toca,
                                # una sola columna única (o la clave entera) → 1:1
                                "uno": len(fk["columnas"]) == 1 and bool(origen.get("unica") or
                                       (origen.get("pk") and sum(1 for b in r["atributos"] if b["pk"]) == 1)),
                                "opcional": not fk.get("deducida") and any(atr.get(c.lower(), {}).get("nula") for c in fk["columnas"]),
                                "alBorrar": fk.get("alBorrar", ""), "deducida": bool(fk.get("deducida"))})
    # Carriles a la izquierda: la flecha más larga, la más de fuera (cruzan menos).
    fuera = sorted((fl for fl in flechas if fl["hija"] != fl["madre"]), key=lambda fl: -abs(fl["hija"] - fl["madre"]))
    for k, fl in enumerate(fuera):
        fl["carril"] = REL_MARGEN + k * REL_CARRIL
    x0 = REL_MARGEN + (len(fuera) * REL_CARRIL + 14 if fuera else 0)
    # Llegadas y salidas que comparten celda: un poco separadas para que se distingan.
    for clave, fila, col in (("xa", "madre", "a"), ("xd", "hija", "de")):
        grupos: dict[tuple, list] = {}
        for fl in flechas:
            grupos.setdefault((fl[fila], fl[col]), []).append(fl)
        for (i, c), lista in grupos.items():
            cx, cw = celdas[i][c]
            paso = min(8.0, (cw - 16) / (len(lista) - 1)) if len(lista) > 1 else 0
            for k, fl in enumerate(lista):
                fl[clave] = x0 + cx + cw / 2 + (k - (len(lista) - 1) / 2) * paso
                fl["ultima_" + clave] = k == len(lista) - 1
                fl["juntas_" + clave] = len(lista)
    # En el hueco bajo cada fila, un carril por flecha que pasa; la de más a la izquierda, arriba.
    # Los primeros 18 px quedan libres para la cardinalidad.
    por_hueco: dict[int, list] = {}
    for fl in flechas:
        por_hueco.setdefault(fl["hija"], []).append((fl["xd"], fl, "yd"))
        if fl["madre"] != fl["hija"]:
            por_hueco.setdefault(fl["madre"], []).append((fl["xa"], fl, "ya"))
    ys, y = [], float(REL_MARGEN)
    for i in range(len(rels)):
        ys.append(y)
        fondo_celdas = y + REL_NOMBRE + alto_celda
        pasan = sorted(por_hueco.get(i, []), key=lambda t: t[0])
        for k, (_, fl, campo) in enumerate(pasan):
            fl[campo] = fondo_celdas + 20 + k * REL_CARRIL
        y = fondo_celdas + REL_HUECO + (len(pasan) * REL_CARRIL + 6 if pasan else 0)
    ancho = math.ceil(x0 + max(largo or [200]) + REL_MARGEN)
    alto_dibujo = max(y - REL_HUECO, REL_MARGEN)
    L = _Lienzo(p)
    L.partes.append("")         # el fondo, cuando se sepa el alto
    for fl in flechas:
        yh = ys[fl["hija"]] + REL_NOMBRE + alto_celda
        ym = ys[fl["madre"]] + REL_NOMBRE + alto_celda
        if fl["hija"] == fl["madre"]:
            puntos = [(fl["xd"], yh + 4), (fl["xd"], fl["yd"]), (fl["xa"], fl["yd"]), (fl["xa"], ym + 9)]
        else:
            puntos = [(fl["xd"], yh + 4), (fl["xd"], fl["yd"]), (fl["carril"], fl["yd"]),
                      (fl["carril"], fl["ya"]), (fl["xa"], fl["ya"]), (fl["xa"], ym + 9)]
        if not fl["viva"]:
            L.partes.append('<g opacity="0.2">')
        # La deducida (sin declarar): punteada, más fina y con la punta hueca.
        ded = fl["deducida"]
        trazo = p["tinta"] if enfocada and fl["viva"] else p["debil"] if ded else p["tenue"]
        grosor = (1.8 if enfocada and fl["viva"] else 1.4) - (0.2 if ded else 0)
        L.camino(_ortogonal(puntos), trazo, grosor, trazos="1.5 3" if ded else "5 4" if fl["opcional"] else "")
        L.camino(f"M{fl['xa']:.1f} {ym:.1f}L{fl['xa'] - 5:.1f} {ym + 10:.1f}L{fl['xa'] + 5:.1f} {ym + 10:.1f}Z",
                 trazo, 1, relleno=p["fondo"] if ded else trazo)
        if not ded:
            _final(L, fl["xd"], yh + 4, fl["alBorrar"], trazo, p["fondo"])
        # La cardinalidad, a la derecha de cada punta (una vez por celda compartida).
        if fl["ultima_xd"]:
            L.texto(fl["xd"] + 7, yh + 11, "1" if fl["uno"] else "N", pxc, p["debil"])
        if fl["ultima_xa"]:
            L.texto(fl["xa"] + 8, ym + 11, "0..1" if fl["opcional"] and fl["juntas_xa"] == 1 else "1", pxc, p["debil"])
        if not fl["viva"]:
            L.partes.append("</g>")
    cajas = []
    for i, r in enumerate(rels):
        y, w = ys[i], max(48.0, sum(cw for _, cw in celdas[i].values()))
        apagada = r["nombre"] not in vivas
        es_foco = r["nombre"].lower() == enfocada
        if apagada:
            L.partes.append('<g opacity="0.25">')
        L.texto(x0, y + REL_NOMBRE / 2 - 2, r["nombre"], p["cuerpo"], p["tinta"], negrita=True)
        top = y + REL_NOMBRE
        L.caja(x0, top, w, alto_celda, 4, p["tinta"] if es_foco else p["bordeFuerte"], p["tarjeta"], 2.2 if es_foco else 1.2)
        info = []
        foraneas = {c.lower(): fk for fk in r.get("foraneas", []) for c in fk.get("columnas", [])}
        for k, a in enumerate(r["atributos"]):
            if a["nombre"].lower() not in celdas[i]:
                continue
            cx, cw = celdas[i][a["nombre"].lower()]
            if k:
                L.camino(f"M{x0 + cx:.1f} {top:.1f}V{top + alto_celda:.1f}", p["bordeFuerte"], 1)
            cy = top + (REL_CELDA / 2 if not tipos else 16)
            L.texto(x0 + cx + cw / 2, cy, a["nombre"], px, p["tinta"], negrita=a["pk"], ancla="middle",
                    cursiva=a["fk"])
            if a["pk"] or a.get("unica"):
                medio = ancho_texto(a["nombre"], px, a["pk"]) / 2
                L.camino(f"M{x0 + cx + cw / 2 - medio:.1f} {cy + px * 0.62:.1f}H{x0 + cx + cw / 2 + medio:.1f}",
                         p["tinta"], 1.1, trazos="" if a["pk"] else "1.5 2.5")
            if tipos and a.get("tipo"):
                L.texto(x0 + cx + cw / 2, top + 34, a["tipo"], pxt, p["debil"], mono=True, ancla="middle")
            fk = foraneas.get(a["nombre"].lower(), {})
            info.append({"nombre": a["nombre"], "x": x0 + cx, "w": cw, "tipo": a.get("tipo", ""),
                         "pk": a["pk"], "fk": a["fk"], "unica": bool(a.get("unica")), "nula": bool(a.get("nula")),
                         "destino": a.get("destino", ""), "deducida": a.get("deducida", ""),
                         "alBorrar": fk.get("alBorrar", ""),
                         "alCambiar": fk.get("alCambiar", "")})
        if apagada:
            L.partes.append("</g>")
        cajas.append({"nombre": r["nombre"], "x": x0, "y": y, "w": max(w, largo[i]), "h": REL_NOMBRE + alto_celda,
                      "celdas": info, "referenciadaPor": len(r.get("referenciadaPor", [])),
                      "apunta": len(r.get("foraneas", []))})
    alto_leyenda = _leyenda(L, p, REL_MARGEN, alto_dibujo + 28, ancho - 2 * REL_MARGEN,
                            any(fl["deducida"] for fl in flechas)) + 28 if leyenda and rels else 0
    if alto_leyenda:
        L.partes.insert(1, f'<path d="M{REL_MARGEN} {alto_dibujo + 14:.1f}H{ancho - REL_MARGEN}" stroke="{p["borde"]}" stroke-width="1"/>')
    ancho = max(ancho, math.ceil(REL_MARGEN * 2 + 560)) if alto_leyenda else ancho
    alto = math.ceil(alto_dibujo + alto_leyenda + REL_MARGEN)
    L.partes[0] = f'<rect width="{ancho}" height="{alto}" fill="{p["fondo"]}"/>'
    texto = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{ancho}" height="{alto}" viewBox="0 0 {ancho} {alto}">\n'
             + "\n".join(L.partes) + "\n</svg>\n")
    return {"svg": texto, "ancho": ancho, "alto": alto, "cajas": cajas}
