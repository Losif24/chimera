"""
paleta_code.py — la paleta de CODE: Ctrl+P va a un archivo, Ctrl+Mayús+P (o F1) ejecuta
cualquier orden, «@» salta a un símbolo del archivo, «:» a una línea, «#» busca nombres en
todo el proyecto (eso lo trae el motor de BUSCAR) y «?» enseña los prefijos.

Sin Qt: arma y puntúa filas; la ventana las enseña y hace lo elegido.
"""
from __future__ import annotations

import re
import unicodedata

from . import transformar

#: Cuántas filas se enseñan: más no se leen, se desplazan.
MAX_FILAS = 50

PREFIJOS = (">", "@", "#", ":", "?")

#: Las órdenes que sólo están en los menús: (id, grupo, texto). Las de `atajos.FABRICA` van
#: aparte, con su tecla; la ventana sabe qué hace cada id (`CodeEditor.orden`).
EXTRAS: tuple[tuple[str, str, str], ...] = (
    ("menu.nuevaCarpeta", "Archivo", "Nueva carpeta…"),
    ("menu.revertir", "Archivo", "Revertir archivo (volver a lo guardado)"),
    ("menu.autoguardado", "Archivo", "Autoguardado (encender / apagar)"),
    ("menu.copiarRuta", "Archivo", "Copiar la ruta del archivo"),
    ("menu.copiarRelativa", "Archivo", "Copiar la ruta relativa"),
    ("menu.revelarArbol", "Archivo", "Mostrar el archivo en el árbol"),
    ("menu.revelarSistema", "Archivo", "Mostrar el archivo en el Explorador de Windows"),
    ("menu.esquema", "Vista", "Esquema del archivo (mostrar / ocultar)"),
    ("menu.minimapa", "Vista", "Minimapa (mostrar / ocultar)"),
    ("menu.apariencia", "Preferencias", "Apariencia del editor: colores y letra…"),
    ("menu.atajos", "Preferencias", "Atajos de teclado: verlos y cambiarlos…"),
    ("menu.comandosTerminal", "Preferencias", "Comandos rápidos de la terminal…"),
    ("menu.carpetaDatos", "Preferencias", "Abrir la carpeta de datos de Chimera"),
    ("puertos.ver", "Terminal", "Puertos: compartir un puerto con un enlace de internet…"),
    ("menu.launcher", "Ventana", "Ir al launcher"),
    ("menu.cerrarVentana", "Ventana", "Cerrar esta ventana"),
    # La sangría, la codificación y los saltos de línea del archivo (también en el pie).
    ("sangria.cambiar", "Editar", "Sangría: espacios o tabulaciones, y su ancho…"),
    ("sangria.detectar", "Editar", "Sangría: mirar otra vez cómo está sangrado el archivo"),
    ("archivo.codificacion", "Archivo", "Codificación del archivo: reabrir o guardar con otra…"),
    ("archivo.saltos", "Archivo", "Saltos de línea del archivo: LF, CRLF o CR…"),
    # Editar → Transformar: ordenar, unir, mayúsculas, JSON… (ver `transformar.py`).
) + tuple(("texto." + k, "Editar", o.texto) for k, o in transformar.ORDENES.items() if o.menu)

#: Lo que se ve con la paleta vacía debajo de lo abierto: cada prefijo, elegible con Intro.
AYUDA: tuple[tuple[str, str, str], ...] = (
    (">", "Órdenes", "todo lo que CODE sabe hacer, con su tecla"),
    ("@", "Símbolos de este archivo", "funciones, clases, métodos…"),
    ("#", "Nombres de todo el proyecto", "dónde está definida cada cosa"),
    (":", "Ir a una línea", "«:120» salta a la 120"),
)


# ── comparar sin tildes ni mayúsculas ───────────────────────────────────────
def _tabla_plana() -> dict[int, str]:
    tabla = {}
    for codigo in range(0xC0, 0x250):
        base = unicodedata.normalize("NFD", chr(codigo))[0].lower()
        if len(base) == 1 and base != chr(codigo).lower():
            tabla[codigo] = base
    return tabla


_TABLA = _tabla_plana()


def plano(texto: str) -> str:
    """Minúsculas y sin tildes, letra a letra (las posiciones no se mueven): «Función» → «funcion»."""
    bajo = texto.lower()
    if len(bajo) != len(texto):                 # «İ» y compañía: una letra se volvía dos
        bajo = "".join(c.lower()[:1] for c in texto)
    return bajo.translate(_TABLA)


def puntuar(q: str, texto: str, bajo: str) -> tuple[float, list[int]] | None:
    """Nota y posiciones si `q` (ya plano, sin espacios) está en `texto` como subsecuencia.

    Premia un trozo seguido, empezar palabra (tras «/ _ - . » o una mayúscula) y casar en el
    nombre y no en la carpeta. None si falta alguna letra."""
    if not q:
        return 0.0, []
    nombre = bajo.rfind("/") + 1
    seguido = bajo.rfind(q)
    if seguido >= 0:
        inicio = seguido == 0 or not bajo[seguido - 1].isalnum() or texto[seguido].isupper()
        nota = 100.0 + len(q) * 4 + (30 if inicio else 0) + (15 if seguido >= nombre else 0) - len(texto) * 0.2
        return nota, list(range(seguido, seguido + len(q)))
    indices: list[int] = []
    nota, pos, anterior = 0.0, 0, -2
    for letra in q:
        hallado = bajo.find(letra, pos)
        if hallado < 0:
            return None
        previo = texto[hallado - 1] if hallado > 0 else "/"
        if not previo.isalnum() or (texto[hallado].isupper() and previo.islower()):
            nota += 8
        if hallado == anterior + 1:
            nota += 5
        nota -= (hallado - pos) * 0.3
        indices.append(hallado)
        anterior, pos = hallado, hallado + 1
    nota += sum(4 for i in indices if i >= nombre)
    return nota - len(texto) * 0.2, indices


def _patron(q: str) -> re.Pattern:
    """Filtro previo en C: las letras de `q` en orden, con lo que sea entre medias."""
    return re.compile(".*?".join(map(re.escape, q)))


def _fila(tipo: str, texto: str, clave: str, detalle: str = "", pista: str = "",
          marcas=(), nota: float = 0.0, linea: int = 0) -> dict:
    return {"tipo": tipo, "texto": texto, "clave": clave, "detalle": detalle, "pista": pista,
            "marcas": list(marcas), "nota": nota, "linea": linea}


def tecla_bonita(secuencia: str) -> str:
    """«Ctrl+Shift+P» → «Ctrl+Mayús+P», como la enseñan los menús de CODE."""
    texto = secuencia.replace("Shift", "Mayús").replace(", ", " ").replace(",", " ")
    for de, a in (("Up", "↑"), ("Down", "↓"), ("Left", "←"), ("Right", "→"), ("Return", "Intro")):
        texto = re.sub(rf"\b{de}\b", a, texto)
    return texto


# ── archivos ────────────────────────────────────────────────────────────────
class Archivos:
    """Las rutas del árbol, ya planas: se preparan una vez por lectura del árbol, no por tecla."""

    def __init__(self, rutas=()):
        self.rutas = [r for r in rutas if r]
        self.planas = [plano(r) for r in self.rutas]
        #: Con una sola letra casa casi todo: entonces sólo los nombres que empiezan por ella.
        self.iniciales = [b[b.rfind("/") + 1:][:1] for b in self.planas]


def _nombre(ruta: str) -> str:
    return ruta.rsplit("/", 1)[-1]


def _carpeta(ruta: str, base: str = "") -> str:
    carpeta = ruta.rsplit("/", 1)[0] if "/" in ruta else ""
    if base and carpeta.startswith(base):
        carpeta = carpeta[len(base):].lstrip("/")
    return carpeta


def buscar_archivos(consulta: str, archivos: Archivos, abiertos=(), vistos=(), base: str = "",
                    tope: int = MAX_FILAS) -> list[dict]:
    q = plano(consulta.replace(" ", "")).replace("\\", "/")
    if not q:
        return []
    patron = _patron(q)
    abiertos, vistos = set(abiertos), list(vistos)
    filas = []
    for ruta, bajo, inicial in zip(archivos.rutas, archivos.planas, archivos.iniciales):
        if (inicial != q) if len(q) == 1 else not patron.search(bajo):
            continue
        # Sobre la ruta desde la carpeta abierta: la absoluta de C:/… no dice nada.
        corta = ruta[len(base):].lstrip("/") if base and ruta.startswith(base) else ruta
        desfase = len(ruta) - len(corta)
        hecho = puntuar(q, corta, bajo[desfase:])
        if hecho is None:
            continue
        nota, indices = hecho
        nombre = _nombre(corta)
        inicio_nombre = len(corta) - len(nombre)
        exacto = plano(nombre.rsplit(".", 1)[0]) == q
        nota += 6 + (25 if exacto else 0) + (12 if ruta in abiertos else 0)
        if ruta in vistos:
            nota += max(0, 10 - vistos.index(ruta))
        marcas = [i - inicio_nombre for i in indices if i >= inicio_nombre]
        filas.append(_fila("archivo", nombre, ruta, _carpeta(corta), "abierto" if ruta in abiertos else "",
                           marcas, nota))
    filas.sort(key=lambda f: (-f["nota"], len(f["clave"])))
    return filas[:tope]


# ── órdenes ─────────────────────────────────────────────────────────────────
def ordenes_de(fabrica: dict, vigentes: dict) -> list[dict]:
    """Las de los atajos (con su tecla de ahora) y las de los menús."""
    salida = [{"id": k, "grupo": g, "texto": e, "pista": tecla_bonita((vigentes.get(k) or [""])[0])}
              for k, (g, e, _f) in fabrica.items()]
    salida += [{"id": k, "grupo": g, "texto": e, "pista": ""} for k, g, e in EXTRAS]
    return salida


def _por_palabras(palabras: list[str], texto: str, bajo: str, grupo: str) -> tuple[float, list[int]] | None:
    """Cada palabra escrita, tal cual, en el texto o en el grupo («term nueva» → «Nueva terminal»)."""
    entero = bajo + " " + plano(grupo)
    if not palabras or any(p not in entero for p in palabras):
        return None
    nota, marcas = 100.0, []
    for p in palabras:
        i = bajo.find(p)
        if i < 0:
            nota -= 6                            # sólo en el grupo
            continue
        nota += len(p) * 3 + (12 if i == 0 or not bajo[i - 1].isalnum() else 0)
        marcas.extend(range(i, i + len(p)))
    return nota - len(texto) * 0.2, sorted(set(marcas))


def buscar_ordenes(consulta: str, ordenes, ocultas=(), usadas=(), castigo: float = 0.0,
                   estricto: bool = False) -> list[dict]:
    """`estricto` (mezcladas con archivos): sólo si cada palabra está tal cual; si no, también
    letras sueltas en orden («gdt» → «Guardar todo»)."""
    palabras = plano(consulta).split()
    q = "".join(palabras)
    usadas = list(usadas)
    # «texto.*» oculta todas las que empiezan por «texto.»
    prefijos = tuple(o[:-1] for o in ocultas if o.endswith("*"))
    ocultas = set(ocultas)
    filas = []
    for i, o in enumerate(ordenes):
        if o["id"] in ocultas or (prefijos and o["id"].startswith(prefijos)):
            continue
        texto = o["texto"]
        bajo = plano(texto)
        hecho = _por_palabras(palabras, texto, bajo, o["grupo"]) if q else (0.0, [])
        if hecho is None and not estricto:
            hecho = puntuar(q, texto, bajo)
        if hecho is None:
            continue
        nota, marcas = hecho
        if o["id"] in usadas:
            nota += 40 - usadas.index(o["id"]) if not q else 8
        nota -= i * 0.01 if not q else 0         # sin escribir nada: en el orden de los menús
        filas.append(_fila("orden", texto, o["id"], o["grupo"], o["pista"], marcas, nota - castigo))
    filas.sort(key=lambda f: -f["nota"])
    return filas


# ── símbolos del archivo y líneas ───────────────────────────────────────────
def buscar_simbolos(consulta: str, simbolos) -> list[dict]:
    q = plano(consulta.replace(" ", ""))
    filas = []
    for s in simbolos:
        nombre = str(s.get("name", ""))
        linea = int(s.get("line", 0) or 0)
        hecho = puntuar(q, nombre, plano(nombre))
        if hecho is None:
            continue
        nota, marcas = hecho
        detalle = f"{s.get('kind', '')} · línea {linea}".strip(" ·")
        filas.append(_fila("símbolo", nombre, str(linea), detalle, "", marcas, nota - linea * 1e-6, linea))
    if q:
        filas.sort(key=lambda f: -f["nota"])
    return filas[:200]


def ir_a_linea(consulta: str, total: int = 0) -> list[dict]:
    m = re.fullmatch(r"\s*(\d+)\s*(?:[:,]\s*(\d+))?\s*", consulta)
    if not m:
        return [_fila("aviso", "Escribe el número de la línea", ":",
                      f"el archivo tiene {total} líneas" if total else "")]
    linea = int(m.group(1))
    if total:
        linea = max(1, min(linea, total))
    detalle = f"de {total}" if total else ""
    return [_fila("línea", f"Ir a la línea {linea}", str(linea), detalle, "Intro", linea=linea)]


def ayuda() -> list[dict]:
    return [_fila("pista", f"{p}  {titulo}", p, detalle) for p, titulo, detalle in AYUDA]


# ── todo junto ──────────────────────────────────────────────────────────────
def buscar(consulta: str, *, archivos: Archivos | None = None, abiertos=(), vistos=(), actual: str = "",
           ordenes=(), ocultas=(), usadas=(), simbolos=(), total_lineas: int = 0, base: str = "") -> list[dict]:
    """Las filas para lo escrito, de mejor a peor. «#» devuelve [] (lo pide la ventana al motor)."""
    archivos = archivos or Archivos()
    texto = consulta.lstrip()
    prefijo = texto[:1] if texto[:1] in PREFIJOS else ""
    resto = texto[1:].strip() if prefijo else texto.strip()
    if prefijo == ">":
        filas = buscar_ordenes(resto, ordenes, ocultas, usadas)
    elif prefijo == "@":
        filas = buscar_simbolos(resto, simbolos)
    elif prefijo == ":":
        filas = ir_a_linea(resto, total_lineas)
    elif prefijo == "#":
        filas = []
    elif prefijo == "?" or not resto:
        filas = _inicio(abiertos, vistos, actual, base) + ayuda()
    else:
        filas = buscar_archivos(resto, archivos, abiertos, vistos, base)
        if len(resto) >= 3:                      # «guardar todo» escrito sin «>» también vale
            filas += buscar_ordenes(resto, ordenes, ocultas, usadas, castigo=25, estricto=True)[:5]
            filas.sort(key=lambda f: -f["nota"])
    for f in filas:
        f.pop("nota", None)
    return filas[:MAX_FILAS] if prefijo != "@" else filas


def _inicio(abiertos, vistos, actual: str, base: str) -> list[dict]:
    """Sin escribir nada: lo último que se miró y lo abierto, sin el que ya se ve."""
    filas, puestos = [], {actual}
    for ruta in list(vistos) + list(abiertos):
        if not ruta or ruta in puestos:
            continue
        puestos.add(ruta)
        corta = ruta[len(base):].lstrip("/") if base and ruta.startswith(base) else ruta
        filas.append(_fila("archivo", _nombre(corta), ruta, _carpeta(corta),
                           "abierto" if ruta in abiertos else "reciente"))
        if len(filas) >= 12:
            break
    return filas
