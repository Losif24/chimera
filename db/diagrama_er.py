"""
diagrama_er.py — el modelo entidad-relación (notación de Chen) que se deduce de las tablas.

Cada tabla es una entidad y cada clave foránea, una relación 1:N (1:1 si sus columnas no se
repiten). Una tabla puente (sólo claves foráneas, que juntas son su clave, y nadie la
referencia) no es una entidad sino una relación N:M —o de grado 3 o más— con sus demás
columnas como atributos. Si la clave de una tabla incluye una foránea y algo más, es una
entidad débil: doble rectángulo, rombo doble y la clave parcial subrayada a trazos.

Se coloca como `diagrama.py` (capas de izquierda a derecha), con los rombos como un nodo más
entre las entidades; los atributos van en arco encima y debajo de su figura.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from . import diagrama as D
from .esquema import ClaveForanea, Esquema, Tabla
from .panorama import _desnudo, _formas, _raices_de

#: Qué atributos lleva cada figura: todos, sólo los de la clave o ninguno.
ATRIBUTOS = ("todos", "clave", "ninguno")
#: Atributos que se dibujan por figura; los que pasen van en una elipse «+N».
MAX_ATRIBUTOS = 12
ENTIDAD_ALTO = 40
ROMBO_ALTO = 52
ATRIBUTO_ALTO = 26
HUECO_X = 46
HUECO_Y = 22
HUECO_ISLAS = 90
#: Las letras de los lados «muchos» de una relación N:M (o ternaria): N, M, P…
_LETRAS = "NMPQRS"


@dataclass(eq=False)
class _Nodo:
    nombre: str                 # único: «e:cliente», «r:pedido>cliente:cliente_id», «nm:matricula»
    clase: str                  # entidad · relacion
    texto: str
    tabla: str                  # la que se abre al pulsarlo (la entidad, el puente o la hija)
    debil: bool = False         # entidad débil, o la relación que la identifica
    detalle: str = ""
    atributos: list[dict] = field(default_factory=list)
    madres: list[_Nodo] = field(default_factory=list)


def ancho_texto(texto: str, px: float = 11, negrita: bool = False) -> float:
    """Lo que ocupa un texto, estimado letra a letra: basta para que nada se pise."""
    em = 0.0
    for ch in texto:
        if ch in "ijlI.,:;'|!ft1() ":
            em += 0.3
        elif ch in "mwMW":
            em += 0.85
        elif ch.isupper() or ch.isdigit():
            em += 0.68
        else:
            em += 0.55
    return em * px * (1.06 if negrita else 1.0)


def _otra(esquema: Esquema, t: Tabla, fk: ClaveForanea) -> Tabla | None:
    """La tabla a la que apunta la foránea, si está en la base y no es la misma."""
    m = esquema.tabla(fk.tabla)
    return m if m is not None and m is not t else None


def _rol(fk: ClaveForanea, madre: Tabla) -> str:
    """El papel de la columna si no es sólo el nombre de la madre: «jefe_id» → «jefe»."""
    if len(fk.columnas) != 1:
        return ""
    columna = fk.columnas[0]
    raiz = (_raices_de(columna) or [columna.lower()])[0]
    if raiz in ("id", "codigo", "cod", "fk") or _desnudo(madre.nombre) in _formas(raiz):
        return ""
    return raiz


def _puente(t: Tabla, esquema: Esquema, referenciadas: set[str]) -> list[ClaveForanea]:
    """Las foráneas de una tabla puente (una relación N:M o de grado mayor); [] si es entidad."""
    fks = t.claves_foraneas
    if t.nombre.lower() in referenciadas or len(fks) < 2 or any(_otra(esquema, t, fk) is None for fk in fks):
        return []
    juntas = {c.lower() for fk in fks for c in fk.columnas}
    if juntas in D.unicas(t):
        return list(fks)
    # Sin clave que lo diga: vale si no tiene nada más que las foráneas (y quizá un id propio).
    pk = t.pk()
    if all(c.pk and len(pk) == 1 for c in t.columnas if c.nombre.lower() not in juntas):
        return list(fks)
    return []


def _identificadoras(t: Tabla, esquema: Esquema) -> list[ClaveForanea]:
    """Las foráneas que forman la clave junto a algo más: las que hacen débil a la entidad."""
    pk = {c.lower() for c in t.pk()}
    dentro = [fk for fk in t.claves_foraneas
              if _otra(esquema, t, fk) is not None and {c.lower() for c in fk.columnas} <= pk]
    juntas = {c.lower() for fk in dentro for c in fk.columnas}
    return dentro if dentro and pk - juntas else []


def _referencia(fk: ClaveForanea, madre: Tabla) -> str:
    destino = [c for c in fk.a_columnas if c] or madre.pk()
    return f"({', '.join(fk.columnas)}) → {madre.nombre} ({', '.join(destino)})"


def deducir(esquema: Esquema) -> tuple[list[_Nodo], list[_Nodo], list[dict]]:
    """Las entidades, las relaciones y las líneas que las unen, con su cardinalidad: `card`
    es la de Chen («1», «N»: cuántas de esa entidad) y `min`/`max`, su participación."""
    tablas = [t for t in esquema.tablas if t.tipo == "tabla"]
    referenciadas = {m.nombre.lower() for t in tablas for fk in t.claves_foraneas
                     if (m := _otra(esquema, t, fk)) is not None}
    puentes = {t.nombre.lower(): fks for t in tablas if (fks := _puente(t, esquema, referenciadas))}
    entidades = {t.nombre.lower(): _Nodo("e:" + t.nombre, "entidad", t.nombre, t.nombre,
                                         debil=bool(_identificadoras(t, esquema)))
                 for t in tablas if t.nombre.lower() not in puentes}
    relaciones: list[_Nodo] = []
    lineas: list[dict] = []
    ids: set[str] = set()

    def relacion(nombre: str, texto: str, tabla: str, debil: bool, detalle: str) -> _Nodo:
        base, n = nombre, 2
        while nombre in ids:                    # dos foráneas iguales: no se pisan
            nombre, n = f"{base}#{n}", n + 1
        ids.add(nombre)
        r = _Nodo(nombre, "relacion", texto, tabla, debil, detalle)
        relaciones.append(r)
        return r

    def linea(e: _Nodo, r: _Nodo, card: str, minimo: str, maximo: str, total: bool = False, rol: str = ""):
        lineas.append({"entidad": e.nombre, "relacion": r.nombre, "card": card, "min": minimo,
                       "max": maximo, "total": total, "lado": 0, "rol": rol})

    # ── 1:N y 1:1: una por cada foránea de una entidad (la madre, a la izquierda) ──
    for t in tablas:
        hija = entidades.get(t.nombre.lower())
        if hija is None:
            continue
        nulas = {c.nombre.lower() for c in t.columnas if c.nula and not c.pk}
        grupos = D.unicas(t)
        identifican = _identificadoras(t, esquema)
        for fk in t.claves_foraneas:
            m = esquema.tabla(fk.tabla)
            madre = entidades.get(m.nombre.lower()) if m is not None else None
            if madre is None:
                continue
            propias = {c.lower() for c in fk.columnas}
            uno = propias in grupos             # cada fila de la madre, con una a lo sumo
            debil = fk in identifican
            total = debil or not (propias & nulas)
            rol = _rol(fk, m)
            propia = madre is hija
            r = relacion(f"r:{t.nombre}>{m.nombre}:{','.join(fk.columnas)}",
                         rol if rol and not propia else "tiene", t.nombre, debil,
                         f"{t.nombre} {_referencia(fk, m)}" + (f" · al borrar {fk.al_borrar}"
                                                               if fk.al_borrar and fk.al_borrar != "NO ACTION" else ""))
            r.madres = [madre]
            if not propia:
                hija.madres.append(r)
            linea(madre, r, "1", "0", "1" if uno else "N", rol=rol if propia else "")
            linea(hija, r, "1" if uno else "N", "1" if total else "0", "1", total=total)

    # ── N:M (o de grado mayor): las tablas puente; el rombo, tras la entidad más a la izquierda ──
    capa = D._capas(list(entidades.values()) + relaciones, lambda n: n.madres)
    for clave, fks in puentes.items():
        t = esquema.tabla(clave)
        ps = [entidades[esquema.tabla(fk.tabla).nombre.lower()] for fk in fks]
        juntas = {c.lower() for fk in fks for c in fk.columnas}
        r = relacion("nm:" + t.nombre, t.nombre, t.nombre, False,
                     f"tabla puente {t.nombre} ({', '.join(c for fk in fks for c in fk.columnas)})")
        primera = min(ps, key=lambda p: capa.get(p.nombre.lower(), 0))
        r.madres = [primera]
        for p in ps:
            if p is not primera and r not in p.madres:
                p.madres.append(r)
        for k, (fk, p) in enumerate(zip(fks, ps)):
            rol = _rol(fk, esquema.tabla(fk.tabla)) if ps.count(p) > 1 else ""
            linea(p, r, _LETRAS[min(k, len(_LETRAS) - 1)], "0", "N", rol=rol)
        sola = len(t.pk()) == 1
        r.atributos = [_atributo(c, "") for c in t.columnas
                       if c.nombre.lower() not in juntas and not (c.pk and sola)]

    # ── los atributos de cada entidad: sus columnas menos las foráneas ya dibujadas ──
    for clave, e in entidades.items():
        t = esquema.tabla(clave)
        dibujadas = {c.lower() for fk in t.claves_foraneas
                     if (m := esquema.tabla(fk.tabla)) is not None and m.nombre.lower() in entidades
                     for c in fk.columnas}
        pk = {c.lower() for c in t.pk()}
        for c in sorted(t.columnas, key=lambda c: 0 if c.pk else 1):
            if c.nombre.lower() not in dibujadas:
                marca = ("parcial" if e.debil else "clave") if c.nombre.lower() in pk else ""
                e.atributos.append(_atributo(c, marca))

    # Varias líneas entre la misma pareja (relación consigo misma): cada una, combada a un lado.
    juntas_por_par: dict[tuple, list[dict]] = {}
    for li in lineas:
        juntas_por_par.setdefault((li["entidad"], li["relacion"]), []).append(li)
    for grupo in juntas_por_par.values():
        if len(grupo) > 1:
            for k, li in enumerate(grupo):
                li["lado"] = k - (len(grupo) - 1) / 2
    return list(entidades.values()), relaciones, lineas


def _atributo(c, marca: str) -> dict:
    return {"nombre": c.nombre, "tipo": c.tipo, "nula": c.nula, "clave": marca == "clave",
            "parcial": marca == "parcial", "mas": False}


def _filtrar(atributos: list[dict], modo: str) -> list[dict]:
    if modo == "ninguno":
        return []
    lista = [dict(a) for a in atributos if modo != "clave" or a["clave"] or a["parcial"]]
    if len(lista) > MAX_ATRIBUTOS:
        resto = len(lista) - MAX_ATRIBUTOS
        lista = lista[:MAX_ATRIBUTOS] + [{"nombre": f"+{resto}", "tipo": "", "nula": True,
                                          "clave": False, "parcial": False, "mas": True}]
    for a in lista:
        a["w"] = 44 if a["mas"] else round(min(200, max(56, 1.22 * ancho_texto(a["nombre"], 12) + 18)))
        a["h"] = ATRIBUTO_ALTO
    return lista


def _abanico(atributos: list[dict], w: float, h: float) -> None:
    """El centro (cx, cy) de cada atributo, relativo al de su figura: la mitad en un arco por
    encima y el resto por debajo, sin pisarse ni tocarla, y con los lados libres (por ahí
    llegan las líneas de las relaciones)."""
    mitad = (len(atributos) + 1) // 2
    for signo, fila in ((-1, atributos[:mitad]), (1, atributos[mitad:])):
        n = len(fila)
        if not n:
            continue
        paso = min(math.radians(120) / (n - 1), math.radians(40)) if n > 1 else 0.0
        angulos = [(i - (n - 1) / 2) * paso for i in range(n)]
        rx, ry = w / 2 + 24, h / 2 + 24
        pos: list[tuple[float, float]] = []
        for _ in range(400):
            pos = [(rx * math.sin(a), signo * ry * math.cos(a)) for a in angulos]
            pisan = any(abs(pos[i][0] - pos[i + 1][0]) < (fila[i]["w"] + fila[i + 1]["w"]) / 2 + 6
                        and abs(pos[i][1] - pos[i + 1][1]) < ATRIBUTO_ALTO + 6 for i in range(n - 1))
            tocan = any(abs(x) < (w + a["w"]) / 2 + 8 and abs(y) < (h + a["h"]) / 2 + 12
                        for (x, y), a in zip(pos, fila))
            if not pisan and not tocan:
                break
            rx += 8 if pisan else 0
            ry += 4
        for (x, y), a in zip(pos, fila):
            a["cx"], a["cy"] = x, y


def _caja(n: _Nodo, modo: str) -> dict:
    """La figura con sus atributos alrededor, en una caja centrada en ella (así las líneas
    entre figuras de la misma altura salen rectas)."""
    if n.clase == "entidad":
        w = min(300, max(110, ancho_texto(n.texto, 15, True) + 32)) + (8 if n.debil else 0)
        h = ENTIDAD_ALTO + (6 if n.debil else 0)
    else:
        w = min(280, max(86, 1.5 * ancho_texto(n.texto, 13) + 18)) + (12 if n.debil else 0)
        h = ROMBO_ALTO + (8 if n.debil else 0)
    w = round(w)
    lista = _filtrar(n.atributos, modo)
    _abanico(lista, w, h)
    ext_x = max([w / 2] + [abs(a["cx"]) + a["w"] / 2 for a in lista])
    ext_y = max([h / 2] + [abs(a["cy"]) + a["h"] / 2 for a in lista])
    for a in lista:
        a["x"] = round(ext_x + a.pop("cx") - a["w"] / 2, 1)
        a["y"] = round(ext_y + a.pop("cy") - a["h"] / 2, 1)
    return {"nombre": n.nombre, "clase": n.clase, "texto": n.texto, "tabla": n.tabla, "debil": n.debil,
            "detalle": n.detalle, "w": w, "h": h, "cx": round(ext_x, 1), "cy": round(ext_y, 1),
            "ancho": math.ceil(2 * ext_x), "alto": math.ceil(2 * ext_y), "atributos": lista,
            "x": 0, "y": 0, "suelta": False, "isla": -1}


def diagrama_er(esquema: Esquema, atributos: str = "todos") -> dict:
    """Las figuras colocadas (`nodos`, con x/y de su caja y cx/cy del centro de la figura en
    ella) y las `lineas` entre entidades y relaciones, como `diagrama.diagrama` las tarjetas."""
    entidades, relaciones, lineas = deducir(esquema)
    unidos = {li["entidad"] for li in lineas} | {li["relacion"] for li in lineas}
    nodos = entidades + relaciones
    conectados = [n for n in nodos if n.nombre in unidos]
    sueltos = [n for n in nodos if n.nombre not in unidos]

    def madres(n: _Nodo) -> list[_Nodo]:
        return n.madres

    def caja(n: _Nodo) -> dict:
        return _caja(n, atributos)

    islas = [D.colocar_isla(isla, madres, caja, HUECO_X, HUECO_Y) for isla in D.agrupar(conectados, madres)]
    puesto = D.componer(islas, [caja(n) for n in sueltos], HUECO_Y, HUECO_ISLAS)
    return {"notacion": "er", "nodos": puesto["cajas"], "lineas": lineas, "ancho": puesto["ancho"],
            "alto": puesto["alto"], "ySueltas": puesto["ySueltas"], "xSueltas": puesto["xSueltas"],
            "entidades": len(entidades), "relaciones": len(relaciones),
            "nm": sum(1 for r in relaciones if r.nombre.startswith("nm:")),
            "debiles": sum(1 for e in entidades if e.debil), "sueltas": len(sueltos), "islas": len(islas),
            "atributosVistos": atributos, "vistas": sum(1 for t in esquema.tablas if t.tipo == "vista"),
            "aproximadas": esquema.motor != "sqlite"}
