"""hojas.py — el Diagrama de flujo y la Estructura en hojas para enseñárselas a una IA.

El dibujo entero de cientos de pasos no se lee al pegarlo en un chat: la IA lo reduce a unos
1500 px de lado y la letra desaparece (y pasado de 8000 px ni lo acepta). Aquí cada hoja es un
árbol sangrado de 1200 × 900 px, blanco sobre negro y con letra de 15 px: entra sin reducirse y
se lee entera. La sangría y sus rayas dicen quién cuelga de quién; arriba de cada columna, de
dónde viene lo que sigue, para que cada hoja se entienda sola.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter, QPen

from .flujo import _confirmadas, _orden, _padres, _pasos, _sitio, clase_de, librerias, tipo_de
from .painter import FUENTE_LIENZO
from .theme import THEME

#: La hoja: dentro de lo que una IA mira sin reducir (~1,15 megapíxeles), con aire alrededor.
HOJA_W, HOJA_H = 1200, 900
MARGEN = 28
#: Cabecera (título y dos renglones) y pie de cada hoja.
CABECERA_H = 86
PIE_H = 28
#: Cada fila del árbol y lo que se sangra por nivel.
FILA_H = 24
SANGRIA = 18
LETRA, LETRA_TITULO, LETRA_NOTA = 15, 19, 13
COLUMNA_AIRE = 28
#: Blanco sobre negro, sin color y sea cual sea el tema: lo que mejor lee una IA.
FONDO, TINTA, TINTA_TENUE, RAYA = "#000000", "#FFFFFF", "#A8A8A8", "#5C5C5C"
#: Clases de llamada que se dicen con palabra en la fila (la corriente no dice nada).
CLASE_TEXTO = {"import": "importa", "proceso": "lanza un proceso", "ipc": "mensaje entre procesos",
               "senal": "señal → slot", "qml": "QML ↔ Python", "datos": "lee o escribe datos"}
TIPO_TEXTO = {"entrada": "entrada", "proceso": "proceso", "ipc": "IPC", "senal": "señal",
              "qml": "QML", "datos": "datos"}
#: Cuántos destinos de más se nombran en una fila antes de resumir.
ADEMAS_MAX = 4


@dataclass
class _Rama:
    """Una fila del árbol con lo que cuelga de ella."""
    texto: str
    detalle: str = ""
    negrita: bool = False
    #: Cómo se nombra arriba de una columna lo que sigue dentro de ella («↳ dentro de …»).
    nombre: str = ""
    hijos: list["_Rama"] = field(default_factory=list)


@dataclass
class _Fila:
    nivel: int
    texto: str
    detalle: str
    negrita: bool
    #: Por cada nivel de arriba, si su raya sigue bajando; y si es la última de sus hermanas.
    sigue: tuple[bool, ...]
    ultima: bool
    #: Los nombres de sus antepasados, del más alto al más cercano.
    migas: tuple[str, ...]


# ── los árboles ──────────────────────────────────────────────────────────────
def arbol_flujo(flujo) -> tuple[list[_Rama], int]:
    """Los pasos del recorrido colgados del que los trae (el mismo padre que el diagrama), cada uno
    con su número del diagrama, su archivo y línea y, si llama a más pasos, a cuáles. (raíces, pasos)."""
    pasos = _pasos(flujo)
    if not pasos:
        return [], 0
    filas = _orden(flujo, pasos)
    numero = {clave: i + 1 for i, clave in enumerate(filas)}
    sueltas = _confirmadas(flujo, pasos)
    padre = _padres(filas, sueltas)
    clase_padre = {d: c for o, d, c in sueltas if padre.get(d) == o}
    ademas: dict[str, list[int]] = {}
    for origen, destino, _ in sueltas:
        if padre.get(destino) != origen and destino in numero and numero[destino] not in ademas.get(origen, ()):
            ademas.setdefault(origen, []).append(numero[destino])

    ramas: dict[str, _Rama] = {}
    for clave in filas:
        paso = pasos[clave]
        simbolo = str(getattr(paso, "simbolo", "") or clave)
        partes = [_sitio(paso.archivo, getattr(paso, "linea", None))]
        tipo = TIPO_TEXTO.get(tipo_de(paso))
        if tipo and tipo != "entrada":
            partes.append(tipo)
        clase = CLASE_TEXTO.get(clase_de(clase_padre.get(clave, "")))
        if clase:
            partes.append(f"llega por: {clase}")
        otros = sorted(ademas.get(clave, ()))
        if otros:
            lista = ", ".join(f"#{n}" for n in otros[:ADEMAS_MAX])
            resto = len(otros) - ADEMAS_MAX
            partes.append(f"también llama a {lista}" + (f" y {resto} más" if resto > 0 else ""))
        ramas[clave] = _Rama(f"#{numero[clave]}  {simbolo}", "  ·  ".join(partes),
                             negrita=clave == filas[0], nombre=f"#{numero[clave]} {simbolo}")
    raices: list[_Rama] = []
    for clave in filas:
        dueno = padre.get(clave)
        (ramas[dueno].hijos if dueno in ramas else raices).append(ramas[clave])
    return raices, len(filas)


def arbol_estructura(raiz, por_ruta: dict) -> list[_Rama]:
    """Las carpetas (en negrita, con cuántos archivos y líneas) y, dentro, primero sus archivos y
    luego sus subcarpetas; las cadenas de una sola carpeta sin archivos van en un paso («core/analysis»)."""
    def archivo(ruta: str) -> _Rama:
        fila = por_ruta.get(ruta)
        detalle = f"{fila.lines} líneas · {fila.role.value}" if fila is not None else ""
        return _Rama(ruta.rsplit("/", 1)[-1], detalle)

    def carpeta(nodo) -> _Rama:
        cadena = [nodo]
        while not cadena[-1].files:
            hijas = [c for c in cadena[-1].children if c.total_files]
            if len(hijas) != 1:
                break
            cadena.append(hijas[0])
        final = cadena[-1]
        nombre = "/".join(n.name for n in cadena) + "/"
        n = final.total_files
        rama = _Rama(nombre, f"{n} archivo{'s' if n != 1 else ''} · {final.total_lines} líneas",
                     negrita=True, nombre=final.path + "/")
        rama.hijos = [archivo(r) for r in sorted(final.files, key=str.lower)]
        rama.hijos += [carpeta(c) for c in final.children if c.total_files]
        return rama

    raices = [archivo(r) for r in sorted(raiz.files, key=str.lower)]
    return raices + [carpeta(c) for c in raiz.children if c.total_files]


def _aplanar(raices: list[_Rama]) -> list[_Fila]:
    """El árbol en filas, en profundidad, con lo que hace falta para dibujar sus rayas."""
    filas: list[_Fila] = []
    pila: list[tuple[_Rama, int, tuple[bool, ...], bool, tuple[str, ...]]] = [
        (r, 0, (), i == len(raices) - 1, ()) for i, r in reversed(list(enumerate(raices)))]
    while pila:
        rama, nivel, sigue, ultima, migas = pila.pop()
        filas.append(_Fila(nivel, rama.texto, rama.detalle, rama.negrita, sigue, ultima, migas))
        abajo = sigue + ((not ultima,) if nivel else ())
        nombre = migas + (rama.nombre or rama.texto,)
        for i in reversed(range(len(rama.hijos))):
            pila.append((rama.hijos[i], nivel + 1, abajo, i == len(rama.hijos) - 1, nombre))
    return filas


# ── las hojas ────────────────────────────────────────────────────────────────
def _fuente(talla: int, negrita: bool = False) -> QFont:
    fuente = QFont()
    fuente.setFamilies([FUENTE_LIENZO, THEME.typography.ui])
    fuente.setPixelSize(talla)
    fuente.setWeight(QFont.Weight.DemiBold if negrita else QFont.Weight.Normal)
    return fuente


def _repartir(filas: list[_Fila], columnas: int, migas: int) -> list[list[list[_Fila | str]]]:
    """Hojas → columnas → filas. Una columna que empieza dentro de algo lo dice arriba (una cadena
    con sus `migas` antepasados más cercanos)."""
    caben = (HOJA_H - 2 * MARGEN - CABECERA_H - PIE_H) // FILA_H
    hojas: list[list[list[_Fila | str]]] = []
    i = 0
    while i < len(filas):
        hoja: list[list[_Fila | str]] = []
        while i < len(filas) and len(hoja) < columnas:
            columna: list[_Fila | str] = []
            if filas[i].migas:
                columna.append("↳ dentro de " + " › ".join(filas[i].migas[-migas:]))
            while i < len(filas) and len(columna) < caben:
                columna.append(filas[i])
                i += 1
            hoja.append(columna)
        hojas.append(hoja)
    return hojas


def _pintar_fila(p: QPainter, fila: _Fila, x: float, y: float, ancho: float) -> None:
    """Las rayas del árbol a la izquierda y el texto: el nombre en blanco y el detalle, tenue."""
    medio = y + FILA_H / 2
    p.setPen(QPen(QColor(RAYA), 1.0))
    for nivel in range(fila.nivel):
        xr = x + nivel * SANGRIA + SANGRIA / 2
        if nivel < fila.nivel - 1:
            if fila.sigue[nivel]:
                p.drawLine(QPointF(xr, y), QPointF(xr, y + FILA_H))
            continue
        p.drawLine(QPointF(xr, y), QPointF(xr, y + FILA_H if not fila.ultima else medio))
        p.drawLine(QPointF(xr, medio), QPointF(xr + SANGRIA / 2 + 2, medio))
    xt = x + fila.nivel * SANGRIA + (4 if fila.nivel else 0)
    sitio = max(40.0, x + ancho - xt)
    fuerte = _fuente(LETRA, fila.negrita)
    medida = QFontMetricsF(fuerte)
    texto = medida.elidedText(fila.texto, Qt.ElideMiddle, sitio)
    p.setFont(fuerte)
    p.setPen(QColor(TINTA))
    p.drawText(QRectF(xt, y, sitio, FILA_H), Qt.AlignVCenter | Qt.AlignLeft, texto)
    resto = sitio - medida.horizontalAdvance(texto) - 12
    if fila.detalle and resto > 60:
        tenue = _fuente(LETRA_NOTA)
        p.setFont(tenue)
        p.setPen(QColor(TINTA_TENUE))
        p.drawText(QRectF(x + ancho - resto, y, resto, FILA_H), Qt.AlignVCenter | Qt.AlignLeft,
                   QFontMetricsF(tenue).elidedText(fila.detalle, Qt.ElideRight, resto))


def _hoja(titulo: str, resumen: str, como: str, columnas: list[list[_Fila | str]], n: int,
          total: int, ancho_columna: float) -> QImage:
    imagen = QImage(HOJA_W, HOJA_H, QImage.Format_RGB32)
    imagen.fill(QColor(FONDO))
    imagen.setDotsPerMeterX(3780)                    # 96 ppp: a su tamaño en cualquier visor
    imagen.setDotsPerMeterY(3780)
    p = QPainter(imagen)
    try:
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        ancho = HOJA_W - 2 * MARGEN
        p.setFont(_fuente(LETRA_TITULO, True))
        p.setPen(QColor(TINTA))
        cabeza = f"{titulo}   ·   hoja {n} de {total}"
        p.drawText(QRectF(MARGEN, MARGEN, ancho, 28), Qt.AlignVCenter | Qt.AlignLeft,
                   QFontMetricsF(p.font()).elidedText(cabeza, Qt.ElideMiddle, ancho))
        p.setFont(_fuente(LETRA_NOTA))
        p.setPen(QColor(TINTA_TENUE))
        for k, renglon in enumerate((resumen, como)):
            p.drawText(QRectF(MARGEN, MARGEN + 32 + k * 20, ancho, 20), Qt.AlignVCenter | Qt.AlignLeft,
                       QFontMetricsF(p.font()).elidedText(renglon, Qt.ElideRight, ancho))
        p.setPen(QPen(QColor(RAYA), 1.0))
        raya = MARGEN + CABECERA_H - 10
        p.drawLine(QPointF(MARGEN, raya), QPointF(HOJA_W - MARGEN, raya))

        arriba = MARGEN + CABECERA_H
        for c, columna in enumerate(columnas):
            x = MARGEN + c * (ancho_columna + COLUMNA_AIRE)
            for k, fila in enumerate(columna):
                y = arriba + k * FILA_H
                if isinstance(fila, str):
                    p.setFont(_fuente(LETRA_NOTA))
                    p.setPen(QColor(TINTA_TENUE))
                    p.drawText(QRectF(x, y, ancho_columna, FILA_H), Qt.AlignVCenter | Qt.AlignLeft,
                               QFontMetricsF(p.font()).elidedText(fila, Qt.ElideLeft, ancho_columna))
                else:
                    _pintar_fila(p, fila, x, y, ancho_columna)

        p.setFont(_fuente(LETRA_NOTA))
        p.setPen(QColor(TINTA_TENUE))
        pie = QRectF(MARGEN, HOJA_H - MARGEN - PIE_H + 6, ancho, PIE_H - 6)
        p.drawText(pie, Qt.AlignVCenter | Qt.AlignLeft, "Chimera · ANÁLISIS")
        if n < total:
            p.drawText(pie, Qt.AlignVCenter | Qt.AlignRight, f"sigue en la hoja {n + 1}")
    finally:
        p.end()
    return imagen


def _hojas(raices: list[_Rama], titulo: str, resumen: str, como: str, columnas: int,
           migas: int) -> list[QImage]:
    filas = _aplanar(raices)
    if not filas:
        return []
    ancho_columna = (HOJA_W - 2 * MARGEN - (columnas - 1) * COLUMNA_AIRE) / columnas
    repartidas = _repartir(filas, columnas, migas)
    return [_hoja(titulo, resumen, como, cols, n, len(repartidas), ancho_columna)
            for n, cols in enumerate(repartidas, start=1)]


def hojas_flujo(flujo, proyecto: str, profundidad: int) -> list[QImage]:
    """El recorrido en hojas: una fila por paso, colgada del paso que lo llama."""
    raices, pasos = arbol_flujo(flujo)
    if not raices:
        return []
    entrada = raices[0].nombre.split(" ", 1)[-1]
    archivos = len({str(p.archivo) for p in _pasos(flujo).values()})
    libs = librerias(flujo)
    resumen = (f"{pasos} paso{'s' if pasos != 1 else ''} en {archivos} archivo{'s' if archivos != 1 else ''}"
               f" · se siguen {profundidad} llamadas hacia dentro"
               + (" · recortado: el recorrido sigue más allá" if getattr(flujo, "recortado", False) else "")
               + (" · librerías de fuera: " + ", ".join(f"{lib} ({n})" for lib, n in libs[:6]) if libs else ""))
    como = ("Cada fila es un paso: #número (el orden en que se recorre), función, archivo:línea. "
            "La sangría dice quién llama a quién: un paso cuelga del que lo llama. Sólo lo demostrado en el código.")
    return _hojas(raices, f"Diagrama de flujo de {proyecto} · desde {entrada}", resumen, como,
                  columnas=1, migas=3)


def hojas_estructura(raiz, por_ruta: dict, proyecto: str) -> list[QImage]:
    """Las carpetas y archivos del proyecto en hojas de dos columnas."""
    raices = arbol_estructura(raiz, por_ruta)
    carpetas = sum(1 for n in raiz.walk() if n.path)
    resumen = (f"{carpetas} carpeta{'s' if carpetas != 1 else ''} · {raiz.total_files} archivos · "
               f"{raiz.total_lines} líneas")
    como = ("Las carpetas van en negrita con cuántos archivos y líneas tienen; debajo y sangrado, lo que "
            "hay dentro: primero sus archivos (líneas y papel) y luego sus subcarpetas.")
    # Cada carpeta se nombra con su ruta entera: la madre ya dice dónde se está.
    return _hojas(raices, f"Estructura de {proyecto}", resumen, como, columnas=2, migas=1)
