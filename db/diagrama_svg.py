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
          "ui": "Segoe UI", "mono": "Consolas", "diminuto": 10, "chico": 11, "cuerpo": 12, "radio": 7}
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
    lienzo.partes.append(f'<rect width="100%" height="100%" fill="{p["fondo"]}"/>')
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
    L.camino("".join(trazos), color, 1.1)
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
                 f"{g['x2'] + g['l2'] * g['c']:.1f} {g['y2']:.1f} {g['x2']:.1f} {g['y2']:.1f}", p["bordeFuerte"], 1.1)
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
                L.texto(x + 8, cy, marca, 9, p["tinta"] if c.get("pk") else p["debil"], negrita=True, mono=True)
            L.texto(x + 32, cy, _recortar(c["nombre"], w * 0.55 - 32, p["diminuto"]), p["diminuto"],
                    p["tinta"] if c.get("pk") or c.get("fk") else p["tenue"], negrita=bool(c.get("pk")))
            L.texto(x + w - 10, cy, _recortar(c.get("tipo") or "", w * 0.45 - 14, 9), 9, p["debil"], mono=True, ancla="end")
        n = len(t.get("columnas", []))
        if t.get("mas"):
            texto = f"+{t['mas']} columna más" if t["mas"] == 1 else f"+{t['mas']} columnas más"
            if not n:
                texto = f"{t['mas']} columna" if t["mas"] == 1 else f"{t['mas']} columnas"
            L.texto(x + 32 if n else x + 10, y + cab + fila * (n + 0.5), texto, p["diminuto"], p["debil"], cursiva=True)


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
