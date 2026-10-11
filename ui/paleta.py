"""
paleta.py — Ctrl+K en ANÁLISIS: un solo sitio para ir a cualquier archivo, símbolo, carpeta, vista,
informe u orden escribiendo un trozo, y los enlaces `chimera://` que guardan una vista entera.

Sin Qt: puntúa y arma filas; la ventana sólo las enseña y ejecuta la elegida.
"""
from __future__ import annotations

from urllib.parse import parse_qs, quote, unquote, urlencode, urlsplit

#: Cuántas filas enseña la paleta: más no se leen, se desplazan.
MAX_FILAS = 40

#: Las órdenes: (clave, texto, atajo). La ventana sabe qué hace cada clave.
ORDENES = (
    ("reindexar", "Reindexar el proyecto", "Ctrl+R"),
    ("exportar-png", "Guardar el dibujo como PNG", ""),
    ("exportar-svg", "Guardar el dibujo como SVG (vectorial)", ""),
    ("exportar-pdf", "Guardar el dibujo como PDF (vectorial)", ""),
    ("exportar-ia", "Guardar el flujo o la estructura en hojas para una IA", ""),
    ("copiar-imagen", "Copiar el dibujo como imagen", "Ctrl+Shift+C"),
    ("copiar-enlace", "Copiar el enlace a esta vista", ""),
    ("abrir-enlace", "Abrir el enlace del portapapeles", ""),
    ("pantalla-completa", "Pantalla completa", "F11"),
    ("encajar", "Encajar todo el dibujo", "F"),
    ("leyenda", "Cómo se lee esta vista", "L"),
    ("enfoque", "Sin pruebas ni ejemplos (alternar)", ""),
    ("por-papel", "Colorear por papel (alternar)", ""),
    ("anclar", "Anclar las conexiones del elegido", "Ctrl+P"),
    ("atras", "Atrás en el historial", "Alt+←"),
    ("adelante", "Adelante en el historial", "Alt+→"),
    ("subir", "Subir un nivel (módulos)", "Retroceso"),
    ("abrir-code", "Abrir el elegido en CODE", "Ctrl+E"),
    ("lanzador", "Volver al lanzador", ""),
    ("teclas", "Todas las teclas", "F1"),
)


# ── puntuar ─────────────────────────────────────────────────────────────────
def puntuar(consulta: str, texto: str) -> tuple[float, list[int]] | None:
    """Si `consulta` está en `texto` como subsecuencia (sin mayúsculas), su nota y dónde casa.

    Premia lo que se lee como un acierto: empezar una palabra (tras «/ _ - . » o una mayúscula),
    letras seguidas y casar en el nombre y no en la carpeta. None si falta alguna letra."""
    if not consulta:
        return 0.0, []
    bajo = texto.lower()
    q = consulta.lower().replace(" ", "")
    # Un trozo seguido pesa más que letras sueltas: se prueba primero.
    seguido = bajo.rfind(q)
    if seguido >= 0:
        inicio_palabra = seguido == 0 or not bajo[seguido - 1].isalnum()
        tras_barra = seguido > bajo.rfind("/", 0, max(1, seguido))
        nota = 100.0 + len(q) * 4 + (30 if inicio_palabra else 0) + (15 if tras_barra else 0) - len(texto) * 0.2
        return nota, list(range(seguido, seguido + len(q)))
    indices: list[int] = []
    nota = 0.0
    pos = 0
    anterior = -2
    for letra in q:
        hallado = bajo.find(letra, pos)
        if hallado < 0:
            return None
        previo = texto[hallado - 1] if hallado > 0 else "/"
        if not previo.isalnum() or (texto[hallado].isupper() and previo.islower()):
            nota += 8                          # empieza palabra
        if hallado == anterior + 1:
            nota += 5                          # seguida de la anterior
        nota -= (hallado - pos) * 0.3          # letras saltadas
        indices.append(hallado)
        anterior = hallado
        pos = hallado + 1
    # En el nombre y no en la carpeta: lo que se busca casi siempre es el archivo.
    nombre = texto.rfind("/") + 1
    nota += sum(4 for i in indices if i >= nombre)
    return nota - len(texto) * 0.2, indices


def _fila(tipo: str, texto: str, clave: str, detalle: str, pista: str, nota: float,
          indices: list[int]) -> dict:
    return {"tipo": tipo, "texto": texto, "clave": clave, "detalle": detalle, "pista": pista,
            "nota": nota, "marcas": indices}


# ── buscar ──────────────────────────────────────────────────────────────────
def buscar(consulta: str, *, archivos=(), simbolos=None, carpetas=(), vistas=(), informes=(),
           nombre_de=lambda p: p.rsplit("/", 1)[-1]) -> list[dict]:
    """Las filas de la paleta para `consulta`, de mejor a peor.

    `>` delante = sólo órdenes; `@` = sólo símbolos; `/` = sólo carpetas. Vacía: órdenes y vistas,
    que es lo que se quiere tener a mano sin escribir nada. `simbolos(consulta)` da (ruta, Symbol)."""
    consulta = consulta.strip()
    solo = ""
    if consulta[:1] in (">", "@", "/"):
        solo, consulta = consulta[0], consulta[1:].strip()
    filas: list[dict] = []

    def probar(tipo, texto, clave, detalle, pista, sobre="", extra=0.0):
        hecho = puntuar(consulta, sobre or texto)
        if hecho is None:
            return
        nota, indices = hecho
        if sobre:                               # las marcas van sobre lo que se enseña
            desfase = len(sobre) - len(texto)
            indices = [i - desfase for i in indices if i >= desfase]
        filas.append(_fila(tipo, texto, clave, detalle, pista, nota + extra, indices))

    if solo in ("", ">"):
        for clave, texto, atajo in ORDENES:
            probar("orden", texto, clave, "orden", atajo, extra=-6 if consulta else 0)
    if solo == "":
        for vista in vistas:
            probar("vista", vista["label"], vista["id"], "vista", "", extra=-4 if consulta else 5)
        for informe in informes:
            probar("informe", "Informe: " + informe["label"], informe["id"], "informe", "",
                   extra=-8 if consulta else -20)
    if consulta and solo in ("", "/"):
        for carpeta in carpetas:
            probar("carpeta", carpeta, carpeta, "carpeta", "", extra=-2)
    if consulta and solo == "":
        for ruta in archivos:
            nombre = nombre_de(ruta)
            carpeta = ruta[:-len(nombre)].rstrip("/") if ruta.endswith(nombre) else ruta.rsplit("/", 1)[0]
            # Se llama exactamente así: «model» es model.py antes que models.py.
            exacto = nombre.rsplit("/", 1)[-1].rsplit(".", 1)[0].lower() == consulta.lower()
            probar("archivo", nombre, ruta, carpeta, "", sobre=ruta, extra=6 + (25 if exacto else 0))
    if consulta and solo in ("", "@") and simbolos is not None and len(consulta) >= 2:
        for ruta, simbolo in simbolos(consulta):
            probar("símbolo", simbolo.name, f"{ruta}:{simbolo.line}", f"{simbolo.kind} · {ruta}", "",
                   extra=-3)

    filas.sort(key=lambda f: (-f["nota"], f["texto"]))
    for fila in filas:
        del fila["nota"]
    return filas[:MAX_FILAS]


# ── enlaces ─────────────────────────────────────────────────────────────────
ESQUEMA = "chimera"


def enlace(proyecto: str, estado: dict) -> str:
    """`chimera://analisis/<proyecto>?vista=…&archivo=…&enfoque=1&zoom=…&x=…&y=…`: pegado en la
    paleta, pasado a `ch-an` o compartido, abre la misma vista con el mismo encuadre."""
    datos = {k: v for k, v in estado.items() if v not in ("", None, False)}
    for clave in ("zoom", "x", "y"):
        if clave in datos:
            datos[clave] = f"{float(datos[clave]):.4g}"
    for clave in ("enfoque", "porPapel"):
        if clave in datos:
            datos[clave] = "1" if datos[clave] else "0"
    return f"{ESQUEMA}://analisis/{quote(proyecto)}?{urlencode(datos)}"


def leer_enlace(texto: str) -> dict | None:
    """Lo que dice un enlace de `enlace()`, o None si no lo es."""
    texto = texto.strip().strip('"')
    partes = urlsplit(texto)
    if partes.scheme != ESQUEMA or partes.netloc != "analisis":
        return None
    proyecto = unquote(partes.path.strip("/"))
    if not proyecto:
        return None
    datos = {k: v[0] for k, v in parse_qs(partes.query).items()}
    salida: dict = {"proyecto": proyecto}
    for clave in ("vista", "archivo", "carpeta"):
        if datos.get(clave):
            salida[clave] = datos[clave]
    for clave in ("zoom", "x", "y"):
        try:
            salida[clave] = float(datos[clave])
        except (KeyError, ValueError):
            pass
    for clave in ("enfoque", "porPapel"):
        if clave in datos:
            salida[clave] = datos[clave] == "1"
    if datos.get("saltos", "").isdigit():
        salida["saltos"] = int(datos["saltos"])
    return salida
