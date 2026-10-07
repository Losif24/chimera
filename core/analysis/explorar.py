"""
explorar.py — el buscador de CODE: nombres, funciones, clases, comentarios y texto de una
carpeta, y «todo lo relacionado» con un nombre (definición, apariciones, quién lo usa, a quién
usa, miembros, comentarios que lo nombran y pruebas que lo tocan).

Sin índice ni Qt: lee la carpeta abierta y guarda cada archivo con su huella (mtime, tamaño),
así la siguiente búsqueda sólo relee lo que cambió. Lo usa `ui/explorar.py` desde un hilo.
"""
from __future__ import annotations

import os
import pickle
import re
import time
import zlib
from bisect import bisect_right
from dataclasses import dataclass, field
from pathlib import Path

from .. import langs
from ..langs import LanguageSpec
from ..scan.scanner import _symbols
from ..scan.source import SourceText
from . import recorrer
from .search import PatronInvalido, patron, tramos

MAX_ARCHIVOS = 25_000
#: Topes por grupo: más filas no se miran, sólo pesan al pasarlas a QML.
TOPE = {"nombres": 300, "comentarios": 300, "texto": 400}
TOPE_TODO = {"nombres": 30, "comentarios": 20, "texto": 40}
TOPE_USOS = 600

FUNCIONES = frozenset({"función", "método"})
CLASES = frozenset({"clase", "componente", "enum", "namespace", "tabla", "vista"})
#: Los que tienen cuerpo: sólo éstos «contienen» líneas (para «dentro de» y «usa a»).
CONTENEDORES = FUNCIONES | CLASES

LETRAS = {"función": "ƒ", "método": "m", "clase": "C", "componente": "Q", "enum": "E",
          "namespace": "N", "alias": "T", "señal": "S", "propiedad": "p", "id": "#",
          "variable": "v", "macro": "M", "tabla": "▦", "vista": "V", "título": "H", "etiqueta": ":"}
OTROS = frozenset(LETRAS) - CLASES - FUNCIONES

ETIQUETAS = ("FIXME", "BUG", "TODO", "PENDIENTE", "HACK", "XXX", "OJO", "NOTE", "NOTA", "REVIEW", "OPTIMIZE")
#: Sólo con «:», «(» pegado o «-» detrás: en español «TODO el proyecto», «encima de TODO» o
#: «TODO lo demás» son un énfasis, no un pendiente.
_ETIQUETA = re.compile(r"\b(" + "|".join(ETIQUETAS) + r")(?:\s*:|\(|\s+[-—])")
_PRIORIDAD = {e: i for i, e in enumerate(ETIQUETAS)}

#: Lo que sobra en las puntas de una línea de comentario.
_MARCAS = re.compile(r"^(?:/{2,}[!/]?|/\*+!?|\*+/?|<#|#+!?|--+|<!--|::|\"\"\"|''')[ \t]?")
_CIERRES = re.compile(r"[ \t]*(?:\*+/|-->|#>|\"\"\"|''')[ \t]*$")
_CAJA = " \t─═━┄┈·"
_RAYA = "-=*#~_+"

_PALABRAS_C = frozenset({"if", "for", "while", "switch", "catch", "return", "sizeof", "defined", "else",
                         "do", "case", "new", "delete", "throw", "decltype", "alignof", "static_assert",
                         "Q_ASSERT", "Q_UNUSED", "emit", "foreach", "Q_FOREACH", "function", "await"})

# ── lenguajes: lo del indexador más lo que sólo le sirve al buscador ─────────
# Al índice le bastan clases y `Clase::metodo`; para buscar hacen falta también las funciones
# sueltas de C/C++, los métodos de C#/Java/JS y las propiedades e ids de QML.
_EXTRA: dict[str, tuple[tuple[re.Pattern, str], ...]] = {
    "C/C++": (
        (re.compile(r"^[ \t]*(?:template[ \t]*<[^>\n]*>[ \t]*)?"
                    r"(?!(?:return|else|if|while|for|switch|case|throw|delete|new|do|goto|emit)\b)"
                    r"(?:[A-Za-z_][\w:<>,*& \t]*?[ \t*&])"
                    r"([A-Za-z_]\w*)[ \t]*\([^;{}\n]*\)[ \t]*(?:const[ \t]*)?(?:noexcept[ \t]*)?"
                    r"(?:override[ \t]*)?(?:final[ \t]*)?(?:->[ \t]*[\w:<>*& \t]+)?(?:\{|\r?$)", re.M), "función"),
        (re.compile(r"^[ \t]*#[ \t]*define[ \t]+([A-Za-z_]\w*)", re.M), "macro"),
    ),
    "Python": (
        (re.compile(r"^([A-Za-z_]\w*)[ \t]*(?::[^=\n]+)?=(?!=)", re.M), "variable"),
    ),
    "JavaScript/TypeScript": (
        (re.compile(r"^[ \t]*(?:export[ \t]+)?(?:const|let|var)[ \t]+([A-Za-z_$][\w$]*)[ \t]*=[ \t]*"
                    r"(?:async[ \t]*)?(?:function\b|\([^)\n]*\)[ \t]*=>|[A-Za-z_$][\w$]*[ \t]*=>)", re.M), "función"),
        (re.compile(r"^[ \t]+(?:(?:static|async|get|set|public|private|protected|readonly|override)[ \t]+)*"
                    r"([A-Za-z_$][\w$]*)[ \t]*\([^)\n]*\)[ \t]*(?::[ \t]*[^{=\n]+)?\{", re.M), "método"),
    ),
    "C#": (
        (re.compile(r"^[ \t]*(?:(?:public|private|protected|internal|static|virtual|override|async|abstract|"
                    r"sealed|partial|extern|unsafe|new|readonly)[ \t]+)+[\w<>\[\],.?]+(?:[ \t]+[\w<>\[\],.?]+)*?"
                    r"[ \t]+([A-Za-z_]\w*)[ \t]*(?:<[^>\n]*>)?[ \t]*\(", re.M), "método"),
    ),
    "Java/Kotlin": (
        (re.compile(r"^[ \t]*(?:(?:public|private|protected|static|final|abstract|synchronized|native|default)[ \t]+)+"
                    r"(?:<[^>\n]*>[ \t]+)?[\w<>\[\],.?]+[ \t]+([A-Za-z_]\w*)[ \t]*\([^;\n]*\)[ \t]*"
                    r"(?:throws[^{;\n]*)?\{?[ \t]*\r?$", re.M), "método"),
    ),
    "QML": (
        (re.compile(r"^[ \t]*(?:(?:readonly|required|default)[ \t]+)*property[ \t]+[\w.<>]+[ \t]+([A-Za-z_]\w*)", re.M),
         "propiedad"),
        (re.compile(r"^[ \t]*id[ \t]*:[ \t]*([A-Za-z_]\w*)", re.M), "id"),
    ),
}
_DEL_INDICE = frozenset(s.name for s in langs.REGISTRY)


def _spec(nombre: str, exts: set[str], **kw) -> LanguageSpec:
    return LanguageSpec(name=nombre, exts=frozenset(exts), **kw)


#: Texto que no es un lenguaje del índice: se leen sus comentarios y, si los tiene, sus nombres.
_TEXTOS: dict[str, LanguageSpec] = {}
for _s in (
    _spec("SQL", {".sql"}, line_comment="--", quotes=("'",),
          defines=((re.compile(r"\bcreate\s+(?:or\s+replace\s+)?(?:temp(?:orary)?\s+)?table\s+(?:if\s+not\s+exists\s+)?"
                               r"[`\"\[]?([\w.]+)", re.I), "tabla"),
                   (re.compile(r"\bcreate\s+(?:or\s+replace\s+)?view\s+(?:if\s+not\s+exists\s+)?[`\"\[]?([\w.]+)", re.I),
                    "vista"),
                   (re.compile(r"\bcreate\s+(?:or\s+replace\s+)?(?:function|procedure|trigger)\s+[`\"\[]?([\w.]+)", re.I),
                    "función"))),
    _spec("Shell", {".sh", ".bash", ".zsh"}, line_comment="#", block=None,
          defines=((re.compile(r"^[ \t]*(?:function[ \t]+)?([A-Za-z_][\w.-]*)[ \t]*\(\)[ \t]*\{?", re.M), "función"),)),
    _spec("PowerShell", {".ps1", ".psm1"}, line_comment="#", block=("<#", "#>"),
          defines=((re.compile(r"^[ \t]*function[ \t]+([A-Za-z_][\w-]*)", re.M | re.I), "función"),)),
    _spec("Batch", {".bat", ".cmd"}, line_comment="::", block=None, quotes=('"',),
          defines=((re.compile(r"^[ \t]*:([A-Za-z_][\w-]*)[ \t]*\r?$", re.M), "etiqueta"),)),
    _spec("Config", {".toml", ".ini", ".cfg", ".yml", ".yaml", ".cmake", ".pro", ".pri", ".txt"},
          line_comment="#", block=None, quotes=()),
    _spec("CSS", {".css", ".scss", ".less"}, line_comment="", quotes=('"', "'")),
    _spec("HTML", {".html", ".htm", ".xml", ".qrc", ".ui"}, line_comment="", block=("<!--", "-->"), quotes=()),
    _spec("Markdown", {".md", ".markdown"}, line_comment="", block=None, quotes=()),
    _spec("JSON", {".json"}, line_comment="", block=None, quotes=('"',)),
):
    for _e in _s.exts:
        _TEXTOS[_e] = _s

_MD_TITULO = re.compile(r"^[ \t]{0,3}(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*\r?$", re.M)
_MD_VALLA = re.compile(r"^[ \t]{0,3}(`{3,}|~{3,})", re.M)
_REM = re.compile(r"^[ \t]*@?rem\b(.*)$", re.I | re.M)


def lenguaje_de(ruta: str | Path) -> LanguageSpec | None:
    ext = Path(ruta).suffix.lower()
    return langs.of(ext) or _TEXTOS.get(ext)


# ── lo leído de cada archivo ────────────────────────────────────────────────
@dataclass(slots=True)
class Simbolo:
    nombre: str
    corto: str
    tipo: str
    linea: int
    fin: int
    firma: str
    doc: str
    bajo: str = ""                   # `corto` en minúsculas, calculado una vez


@dataclass(slots=True)
class Comentario:
    linea: int
    texto: str
    etiqueta: str
    bajo: str = ""


@dataclass(slots=True)
class Archivo:
    rel: str
    texto: str
    codigo: str                      # comentarios y cadenas en blanco, misma longitud
    inicios: list[int]
    simbolos: list[Simbolo]
    comentarios: list[Comentario]
    lenguaje: str
    es_prueba: bool
    _contenedores: list[Simbolo] = field(default_factory=list)
    _lineas_cont: list[int] = field(default_factory=list)
    _bajo: str | None = None

    def bajo(self) -> str | None:
        """El texto en minúsculas (para buscar con `find`), o None si cambia de largo al bajarlo."""
        if self._bajo is None:
            bajo = self.texto.lower()
            self._bajo = bajo if len(bajo) == len(self.texto) else ""
        return self._bajo or None

    def linea_de(self, posicion: int) -> int:
        return bisect_right(self.inicios, posicion)

    def texto_de_linea(self, numero: int) -> str:
        if not 1 <= numero <= len(self.inicios):
            return ""
        fin = self.texto.find("\n", self.inicios[numero - 1])
        return self.texto[self.inicios[numero - 1]:fin if fin >= 0 else len(self.texto)].rstrip("\r")

    def dentro_de(self, linea: int, salvo: Simbolo | None = None) -> Simbolo | None:
        """El contenedor más interior que abarca `linea` (sin contar `salvo`)."""
        i = bisect_right(self._lineas_cont, linea)
        while i > 0:
            i -= 1
            s = self._contenedores[i]
            if s.fin >= linea and not (salvo is not None and s.linea == salvo.linea):
                return s
        return None


_PRUEBA = re.compile(r"(?:^|/)(?:tests?|pruebas|spec|__tests__)/|(?:^|/)test_[^/]*$|_test\.\w+$|"
                     r"\.(?:test|spec)\.\w+$|Tests?\.\w+$")


def es_prueba(rel: str) -> bool:
    return bool(_PRUEBA.search(rel))


def _limpiar_comentario(linea: str) -> str:
    """El texto de una línea de comentario, sin marcas ni reglas de adorno («// ─── x ───»)."""
    texto = _MARCAS.sub("", linea.strip(), count=1)
    if texto.endswith(("/", ">", '"', "'")):
        texto = _CIERRES.sub("", texto)
    texto = texto.strip(_CAJA)
    sin = texto.lstrip(_RAYA)
    if len(texto) - len(sin) >= 3:
        texto = sin.lstrip()
    sin = texto.rstrip(_RAYA)
    if len(texto) - len(sin) >= 3:
        texto = sin.rstrip()
    return texto.strip(_CAJA)


def _comentario(linea: int, crudo: str) -> Comentario | None:
    limpio = _limpiar_comentario(crudo)
    if not limpio:
        return None
    etiqueta = _ETIQUETA.search(limpio)
    return Comentario(linea, limpio[:400], etiqueta.group(1) if etiqueta else "",
                      limpio[:400].lower())


def _comentarios(texto: str, spec: LanguageSpec, archivo: "Archivo") -> list[Comentario]:
    out: list[Comentario] = []
    lc = spec.line_comment
    bloque = spec.block[0] if spec.block else None
    for m in spec.mask.finditer(texto):
        trozo = m.group(0)
        if (lc and trozo.startswith(lc)) or (bloque and trozo.startswith(bloque)):
            pass
        elif any(trozo.startswith(t) for t in spec.triple_quotes):
            # Sólo el docstring (una cadena que ES la sentencia), no cualquier cadena larga.
            if texto[texto.rfind("\n", 0, m.start()) + 1:m.start()].strip():
                continue
        else:
            continue
        primera = archivo.linea_de(m.start())
        for i, crudo in enumerate(trozo.split("\n")):
            c = _comentario(primera + i, crudo)
            if c is not None:
                out.append(c)
    if spec.name == "Batch":
        for m in _REM.finditer(texto):
            c = _comentario(archivo.linea_de(m.start()), m.group(1))
            if c is not None:
                out.append(c)
        out.sort(key=lambda c: c.linea)
    return out


def _pares_de_llaves(codigo: str) -> dict[int, int]:
    pila, pares = [], {}
    for m in re.finditer(r"[{}]", codigo):
        if m.group(0) == "{":
            pila.append(m.start())
        elif pila:
            pares[pila.pop()] = m.start()
    return pares


_TOKEN_CUERPO = re.compile(r"[{};()]")


def _fin_por_llaves(archivo: Archivo, linea: int, hasta_linea: int, pares: dict[int, int]) -> int:
    """La línea de la llave que cierra el cuerpo que empieza en `linea` (la misma si es una
    declaración sin cuerpo). No pasa de `hasta_linea` buscando la llave que abre."""
    inicios = archivo.inicios
    inicio = inicios[linea - 1]
    tope = inicios[hasta_linea] if hasta_linea < len(inicios) else len(archivo.codigo)
    profundidad = 0
    for m in _TOKEN_CUERPO.finditer(archivo.codigo, inicio, max(tope, inicio + 1)):
        c = m.group(0)
        if c == "(":
            profundidad += 1
        elif c == ")":
            profundidad = max(0, profundidad - 1)
        elif profundidad == 0:
            if c != "{":
                return linea
            cierre = pares.get(m.start())
            return archivo.linea_de(cierre) if cierre is not None else linea
    return linea


def _fin_por_sangria(lineas_codigo: list[str], linea: int) -> int:
    if linea > len(lineas_codigo):
        return linea
    base = len(lineas_codigo[linea - 1]) - len(lineas_codigo[linea - 1].lstrip())
    ultima = linea
    for n in range(linea, len(lineas_codigo)):
        visible = lineas_codigo[n]
        if not visible.strip():
            continue
        if len(visible) - len(visible.lstrip()) <= base:
            break
        ultima = n + 1
    return ultima


def leer_archivo(raiz: Path, ruta: Path, texto: str | None = None) -> Archivo | None:
    spec = lenguaje_de(ruta)
    if texto is None:
        leido = recorrer.leer(ruta)
        if leido is None:
            return None
        texto = leido[0]
    # Como lo lee el índice (`read_text`): los patrones de los lenguajes cuentan con «\n» a secas.
    if "\r" in texto:
        texto = texto.replace("\r\n", "\n").replace("\r", "\n")
    if spec is not None and spec.name in _DEL_INDICE and texto.lstrip("﻿ \t\r\n")[:5].lower() == "<?xml":
        spec = _TEXTOS[".xml"]                   # un `.ts` de Qt Linguist es XML, no TypeScript
    try:
        rel = ruta.relative_to(raiz).as_posix()
    except ValueError:
        rel = ruta.name
    if spec is None:
        spec = _spec("Texto", {ruta.suffix.lower()}, line_comment="", block=None, quotes=())
    fuente = SourceText(raw=texto, spec=spec)
    # Sin comentarios ni cadenas que blanquear la máscara es vacía: el código es el texto.
    codigo = fuente.code if spec.mask.pattern else texto
    if not spec.mask.pattern:
        fuente.__dict__["code"] = texto
    archivo = Archivo(rel=rel, texto=texto, codigo=codigo, inicios=fuente.line_starts, simbolos=[],
                      comentarios=[], lenguaje=spec.name, es_prueba=es_prueba(rel))

    simbolos: list[Simbolo] = []
    vistos: dict[tuple[int, str], Simbolo] = {}

    def anotar(nombre: str, tipo: str, linea: int, doc: str = "") -> None:
        corto = re.split(r"::|\.|\$", nombre)[-1] or nombre
        if tipo == "función" and corto in _PALABRAS_C:
            return
        previo = vistos.get((linea, corto))
        if previo is not None:
            if tipo in FUNCIONES and previo.tipo in ("alias", "variable"):
                previo.tipo = tipo
            return
        s = vistos[(linea, corto)] = Simbolo(nombre, corto, tipo, linea, linea,
                                             fuente.line_text(linea).strip()[:160], doc, corto.lower())
        simbolos.append(s)

    if spec.name == "Markdown":
        vallas = [m.start() for m in _MD_VALLA.finditer(texto)]
        for m in _MD_TITULO.finditer(texto):
            if sum(1 for v in vallas if v < m.start()) % 2 == 0:
                anotar(m.group(2).strip(), "título", archivo.linea_de(m.start()))
    elif spec.name in _DEL_INDICE:
        for s in _symbols(fuente, spec):
            anotar(s.name, s.kind, s.line, s.doc)
    else:
        for rx, tipo in spec.defines:
            for m in rx.finditer(texto if spec.name == "SQL" else codigo):
                if m.lastindex:
                    anotar(m.group(m.lastindex), tipo, archivo.linea_de(m.start(m.lastindex)))
    for rx, tipo in _EXTRA.get(spec.name, ()):
        for m in rx.finditer(codigo):
            linea = archivo.linea_de(m.start(1))
            if tipo == "variable" and any(s.linea == linea for s in simbolos[-3:]):
                continue
            anotar(m.group(1), tipo, linea, fuente.doc_above(linea) if tipo in FUNCIONES else "")
    if spec.name == "QML" and ruta.stem[:1].isupper():
        anotar(ruta.stem, "componente", 1, fuente.file_doc())

    # Dónde acaba cada cuerpo: por sangría en Python/Ruby, por llaves en el resto.
    simbolos.sort(key=lambda s: s.linea)
    pares = None
    lineas_codigo = codigo.split("\n") if spec.indent_is_structure else None
    total_lineas = len(archivo.inicios)
    for i, s in enumerate(simbolos):
        if s.tipo not in CONTENEDORES:
            continue
        if lineas_codigo is not None:
            s.fin = _fin_por_sangria(lineas_codigo, s.linea)
        elif spec.name == "QML" and s.tipo == "componente" and s.linea == 1 and s.corto == ruta.stem:
            s.fin = total_lineas
        else:
            if pares is None:
                pares = _pares_de_llaves(codigo)
            siguiente = next((o.linea for o in simbolos[i + 1:] if o.linea > s.linea), total_lineas + 1)
            s.fin = _fin_por_llaves(archivo, s.linea, min(s.linea + 30, siguiente), pares)
    simbolos.sort(key=lambda s: (s.linea, -s.fin))
    archivo.simbolos = simbolos
    archivo._contenedores = [s for s in simbolos if s.tipo in CONTENEDORES]
    archivo._lineas_cont = [s.linea for s in archivo._contenedores]
    archivo.comentarios = _comentarios(texto, spec, archivo) if spec.mask.pattern else []
    return archivo


# ── el catálogo de una carpeta ──────────────────────────────────────────────
def _acepta(nombre: str) -> bool:
    ext = os.path.splitext(nombre)[1].lower()
    return bool(langs.of(ext)) or ext in _TEXTOS


def _recorrer(raiz: str):
    """(ruta, huella) de cada archivo legible; `os.scandir` trae la fecha sin otra llamada."""
    pendientes = [raiz]
    while pendientes:
        carpeta = pendientes.pop()
        try:
            entradas = sorted(os.scandir(carpeta), key=lambda e: e.name.lower())
        except OSError:
            continue
        subcarpetas = []
        for e in entradas:
            try:
                if e.is_dir(follow_symlinks=False):
                    if e.name not in recorrer.IGNORADAS and not e.name.startswith("."):
                        subcarpetas.append(e.path)
                elif _acepta(e.name):
                    st = e.stat()
                    if st.st_size <= recorrer.MAX_BYTES:
                        yield os.path.normpath(e.path), (st.st_mtime_ns, st.st_size)
            except OSError:
                continue
        pendientes.extend(reversed(subcarpetas))


class Catalogo:
    """Lo leído de una carpeta. No es seguro entre hilos: lo usa un solo hilo a la vez."""

    def __init__(self, raiz: str | Path):
        self.raiz = Path(raiz)
        self.archivos: dict[str, Archivo] = {}
        self._huellas: dict[str, tuple[int, int]] = {}
        self._por_corto: dict[str, list[tuple[Archivo, Simbolo]]] | None = None
        self.mirado = 0.0
        self.recortado = False

    def actualizar(self, avance=None, cancelar=None) -> bool:
        """Relee lo que cambió en disco. `avance(hechos, total)`; devuelve si cambió algo."""
        lista = []
        for ruta, huella in _recorrer(str(self.raiz)):
            lista.append((ruta, huella))
            if len(lista) >= MAX_ARCHIVOS:
                break
        self.recortado = len(lista) >= MAX_ARCHIVOS
        cambiado = False
        pendientes = [(r, h) for r, h in lista if self._huellas.get(r) != h]
        for i, (ruta, huella) in enumerate(pendientes):
            if cancelar is not None and cancelar():
                if cambiado:
                    self._por_corto = None
                return cambiado
            archivo = leer_archivo(self.raiz, Path(ruta))
            if archivo is not None:
                self.archivos[ruta] = archivo
            else:
                self.archivos.pop(ruta, None)
            self._huellas[ruta] = huella
            cambiado = True
            if avance is not None and (i % 20 == 0 or i == len(pendientes) - 1):
                avance(i + 1, len(pendientes))
        vivos = {r for r, _h in lista}
        for ruta in [r for r in self._huellas if r not in vivos]:
            self.archivos.pop(ruta, None)
            self._huellas.pop(ruta, None)
            cambiado = True
        if cambiado:
            self._por_corto = None
        self.mirado = time.monotonic()
        return cambiado

    def tocar(self, ruta: str, texto: str | None = None) -> bool:
        """Relee un archivo ya (al guardar desde CODE), sin esperar a la próxima vuelta."""
        clave = os.path.normpath(ruta)
        if not _acepta(clave):
            return False
        try:
            Path(clave).resolve().relative_to(self.raiz.resolve())
        except (ValueError, OSError):
            return False
        archivo = leer_archivo(self.raiz, Path(clave), texto)
        if archivo is None:
            return False
        self.archivos[clave] = archivo
        try:
            st = os.stat(clave)
            self._huellas[clave] = (st.st_mtime_ns, st.st_size)
        except OSError:
            self._huellas.pop(clave, None)
        self._por_corto = None
        return True

    @property
    def por_corto(self) -> dict[str, list[tuple[Archivo, Simbolo]]]:
        if self._por_corto is None:
            indice: dict[str, list[tuple[Archivo, Simbolo]]] = {}
            for a in self.archivos.values():
                for s in a.simbolos:
                    indice.setdefault(s.corto, []).append((a, s))
            self._por_corto = indice
        return self._por_corto

    def cifras(self) -> dict:
        return {"archivos": len(self.archivos),
                "simbolos": sum(len(a.simbolos) for a in self.archivos.values()),
                "comentarios": sum(len(a.comentarios) for a in self.archivos.values()),
                "recortado": self.recortado}

    def ruta_entera(self, archivo: Archivo) -> str:
        return (self.raiz / archivo.rel).as_posix()


# ── puntuar nombres ─────────────────────────────────────────────────────────
def _frontera(nombre: str, i: int) -> bool:
    if i == 0:
        return True
    a, b = nombre[i - 1], nombre[i]
    return not a.isalnum() or (b.isupper() and a.islower()) or (b.isdigit() != a.isdigit())


def puntuar(consulta: str, nombre: str, bajo: str | None = None) -> tuple[int, list[list[int]]]:
    """Cuánto casa `consulta` (en minúsculas) con `nombre` y qué tramos casan: exacto > empieza
    por > contiene (mejor en frontera de palabra) > sus letras en orden («spw» → syncPanelWidths)."""
    n = bajo if bajo is not None else nombre.lower()
    if not consulta:
        return 0, []
    if n == consulta:
        return 10_000, [[0, len(nombre)]]
    if n.startswith(consulta):
        return 8_000 - len(n), [[0, len(consulta)]]
    i = n.find(consulta)
    if i >= 0:
        return (6_500 if _frontera(nombre, i) else 5_000) - i - len(n), [[i, i + len(consulta)]]
    if len(consulta) < 2:
        return 0, []
    posiciones, desde, saltos, fronteras = [], 0, 0, 0
    for c in consulta:
        j = n.find(c, desde)
        if j < 0:
            return 0, []
        # Mejor una letra de frontera (camelCase, tras «_») que la primera que aparezca.
        k = j
        while k >= 0:
            if _frontera(nombre, k):
                j = k
                break
            k = n.find(c, k + 1)
        saltos += j - desde
        fronteras += _frontera(nombre, j)
        posiciones.append(j)
        desde = j + 1
    if fronteras * 2 < len(consulta) and saltos > len(nombre) // 2:
        return 0, []
    marcas: list[list[int]] = []
    for p in posiciones:
        if marcas and marcas[-1][1] == p:
            marcas[-1][1] = p + 1
        else:
            marcas.append([p, p + 1])
    return 3_000 + fronteras * 60 - saltos * 4 - len(n), marcas


# ── buscar ──────────────────────────────────────────────────────────────────
_ORDEN_TIPO = {"clase": 0, "componente": 0, "función": 1, "método": 1, "enum": 2, "tabla": 2, "vista": 2,
               "alias": 3, "señal": 3, "namespace": 4, "macro": 4, "propiedad": 5, "variable": 6, "id": 7}


def _fila_simbolo(cat: Catalogo, a: Archivo, s: Simbolo, marcas=None) -> dict:
    dentro = a.dentro_de(s.linea, salvo=s)
    return {"t": "sim", "g": "", "nombre": s.nombre, "corto": s.corto, "tipo": s.tipo,
            "letra": LETRAS.get(s.tipo, "·"), "ruta": cat.ruta_entera(a), "rel": a.rel, "linea": s.linea,
            "firma": s.firma, "doc": s.doc[:240], "marcas": marcas or [],
            "dentro": dentro.nombre if dentro is not None else "", "prueba": a.es_prueba}


def _nombres_que_casan(cat: Catalogo, consulta: str, tipos: frozenset[str] | None = None) -> list[tuple]:
    """(orden…, archivo, símbolo, marcas) de cada nombre que casa, del mejor al peor. Una pasada."""
    q = consulta.strip().lower()
    if not q:
        return []
    completo = any(sep in q for sep in (".", "::", "$"))
    q_norm = q.replace("::", ".").replace("$", ".")
    # Filtro previo en C: sus letras en orden. Sin él, cada nombre que NO casa costaba un bucle.
    previo = re.compile(".*?".join(re.escape(c) for c in (q_norm if completo else q)))
    hallados = []
    for a in cat.archivos.values():
        for s in a.simbolos:
            if tipos is not None and s.tipo not in tipos:
                continue
            if completo:
                entero = s.nombre.replace("::", ".").replace("$", ".")
                if not previo.search(entero.lower()):
                    continue
                puntos, _m = puntuar(q_norm, entero)
                marcas = []
            else:
                if not previo.search(s.bajo):
                    continue
                puntos, marcas = puntuar(q, s.corto, s.bajo)
            if puntos > 0:
                hallados.append((-puntos, a.es_prueba, _ORDEN_TIPO.get(s.tipo, 9), a.rel, s.linea, a, s, marcas))
    hallados.sort(key=lambda h: h[:5])
    return hallados


def buscar_nombres(cat: Catalogo, consulta: str, tipos: frozenset[str] | None = None,
                   tope: int = TOPE["nombres"]) -> tuple[list[dict], int]:
    hallados = _nombres_que_casan(cat, consulta, tipos)
    return [_fila_simbolo(cat, h[5], h[6], h[7]) for h in hallados[:tope]], len(hallados)


def buscar_comentarios(cat: Catalogo, consulta: str, tope: int = TOPE["comentarios"]) -> tuple[list[dict], int]:
    """Comentarios que dicen `consulta`; sin consulta, los pendientes (TODO, FIXME…)."""
    q = consulta.strip().lower()
    hallados = []
    for a in cat.archivos.values():
        for c in a.comentarios:
            if q:
                i = c.bajo.find(q)
                if i < 0:
                    continue
                marcas = []
                while i >= 0 and len(marcas) < 8:
                    marcas.append([i, i + len(q)])
                    i = c.bajo.find(q, i + len(q))
                hallados.append(((0 if c.etiqueta else 1), a.es_prueba, a.rel, c.linea, a, c, marcas))
            elif c.etiqueta:
                e = c.texto.find(c.etiqueta)
                hallados.append((_PRIORIDAD.get(c.etiqueta, 99), a.es_prueba, a.rel, c.linea, a, c,
                                 [[e, e + len(c.etiqueta)]] if e >= 0 else []))
    hallados.sort(key=lambda h: h[:4])
    filas = []
    for *_orden, a, c, marcas in hallados[:tope]:
        dentro = a.dentro_de(c.linea)
        filas.append({"t": "com", "g": "", "texto": c.texto[:300], "etiqueta": c.etiqueta,
                      "ruta": cat.ruta_entera(a), "rel": a.rel, "linea": c.linea, "marcas": marcas,
                      "dentro": dentro.nombre if dentro is not None else "", "prueba": a.es_prueba})
    return filas, len(hallados)


def _lineas_literal(a: Archivo, q: str, mayusculas: bool):
    """Las líneas donde aparece `q` tal cual, con `find` (diez veces más rápido que la regex)."""
    pajar = a.texto if mayusculas else a.bajo()
    if pajar is None:
        return None
    lineas, i = [], pajar.find(q)
    while i >= 0:
        n = a.linea_de(i)
        lineas.append(n)
        i = pajar.find(q, a.inicios[n] if n < len(a.inicios) else len(pajar))
    return lineas


def buscar_texto(cat: Catalogo, consulta: str, mayusculas: bool = False, palabra: bool = False,
                 regex: bool = False, tope: int = TOPE["texto"]) -> tuple[list[dict], int]:
    if not regex:
        consulta = consulta.strip()
    if len(consulta.strip()) < 2:
        return [], 0
    expresion = patron(consulta, mayusculas, palabra, regex)
    literal = None if (regex or palabra) else (consulta if mayusculas else consulta.lower())
    filas, total = [], 0
    for a in sorted(cat.archivos.values(), key=lambda x: (x.es_prueba, x.rel)):
        lineas = _lineas_literal(a, literal, mayusculas) if literal is not None else None
        if lineas is None:
            if not expresion.search(a.texto):
                continue
            lineas = sorted({n for n, *_r in recorrer.coincidencias(a.texto, expresion)})
        total += len(lineas)
        for n in lineas[:max(0, tope - len(filas))]:
            contenido = a.texto_de_linea(n)
            dentro = a.dentro_de(n)
            filas.append({"t": "txt", "g": "", "texto": contenido.strip()[:300],
                          "ruta": cat.ruta_entera(a), "rel": a.rel, "linea": n,
                          "marcas": [list(t) for t in tramos(expresion, contenido)][:8],
                          "dentro": dentro.nombre if dentro is not None else "", "prueba": a.es_prueba})
    return filas, total


_TITULOS = {"nombres": "NOMBRES", "funciones": "FUNCIONES", "clases": "CLASES Y TIPOS", "otros": "OTROS NOMBRES",
            "comentarios": "COMENTARIOS", "pendientes": "PENDIENTES", "texto": "TEXTO"}


def buscar(cat: Catalogo, consulta: str, modo: str = "todo", opciones: dict | None = None) -> dict:
    """Las filas para el panel —cabeceras de grupo y resultados, ya en orden— y sus cifras."""
    opciones = opciones or {}
    inicio = time.perf_counter()
    grupos: list[tuple[str, list[dict], int, str]] = []
    error = ""
    try:
        if modo == "todo":
            hallados = _nombres_que_casan(cat, consulta)
            for clave, tipos in (("clases", CLASES), ("funciones", FUNCIONES), ("otros", OTROS)):
                suyos = [h for h in hallados if h[6].tipo in tipos]
                grupos.append((clave, [_fila_simbolo(cat, h[5], h[6], h[7]) for h in suyos[:TOPE_TODO["nombres"]]],
                               len(suyos), "nombres" if clave == "otros" else clave))
            filas, total = buscar_comentarios(cat, consulta, TOPE_TODO["comentarios"])
            grupos.append(("comentarios", filas, total, "comentarios"))
            filas, total = buscar_texto(cat, consulta, tope=TOPE_TODO["texto"])
            grupos.append(("texto", filas, total, "texto"))
        elif modo in ("nombres", "funciones", "clases"):
            tipos = {"nombres": None, "funciones": FUNCIONES, "clases": CLASES}[modo]
            filas, total = buscar_nombres(cat, consulta, tipos)
            grupos.append((modo, filas, total, ""))
        elif modo == "comentarios":
            filas, total = buscar_comentarios(cat, consulta)
            grupos.append(("comentarios" if consulta.strip() else "pendientes", filas, total, ""))
        elif modo == "texto":
            filas, total = buscar_texto(cat, consulta, bool(opciones.get("mayusculas")),
                                        bool(opciones.get("palabra")), bool(opciones.get("regex")))
            grupos.append(("texto", filas, total, ""))
    except PatronInvalido as e:
        error = str(e)
    filas: list[dict] = []
    resumen = {}
    for clave, contenido, total, ver_mas in grupos:
        resumen[clave] = total
        if not contenido:
            continue
        for f in contenido:
            f["g"] = clave
        filas.append({"t": "grupo", "g": clave, "titulo": _TITULOS[clave], "total": total,
                      "mas": ver_mas if total > len(contenido) else ""})
        filas.extend(contenido)
    return {"filas": filas, "resumen": resumen, "error": error, "consulta": consulta, "modo": modo,
            "ms": round((time.perf_counter() - inicio) * 1000), **cat.cifras()}


# ── todo lo relacionado con un nombre ───────────────────────────────────────
_LLAMADA = re.compile(r"([A-Za-z_$][\w$]*)\s*\(")
#: `algo.size()` o `p->clear()`: un método de un objeto cuyo tipo no se sabe. Con estos nombres,
#: que tiene media biblioteca estándar, casarlos con el de una clase del proyecto sería inventar.
_GENERICOS = frozenset({
    "size", "empty", "clear", "push_back", "pop_back", "emplace_back", "append", "reserve", "resize", "insert",
    "erase", "remove", "removeAt", "begin", "end", "first", "last", "front", "back", "at", "value", "values",
    "keys", "contains", "count", "length", "isEmpty", "isNull", "isValid", "data", "get", "set", "find", "update",
    "show", "hide", "close", "open", "read", "write", "start", "stop", "run", "toString", "toInt", "toDouble",
    "arg", "red", "green", "blue", "alpha", "x", "y", "width", "height", "left", "right", "top", "bottom",
    "min", "max", "abs", "join", "split", "strip", "lower", "upper", "replace", "format", "items", "add",
    "copy", "next", "reset", "load", "save", "draw", "paint", "send", "emit", "connect", "map", "filter"})
_IMPORTA = re.compile(r"^\s*(?:import\b|from\b|#\s*include\b|using\b|require\b|use\b|library\(|source\()")
_NO_LLAMADAS = _PALABRAS_C | {"print", "len", "range", "str", "int", "list", "dict", "set", "tuple", "isinstance",
                              "super", "self", "this", "lambda", "elif", "not", "and", "or", "in", "is", "def",
                              "class", "with", "assert", "typeof", "require"}


def _clase_de_uso(a: Archivo, linea_txt: str, fin: int, corto: str) -> str:
    """import · herencia · llamada · uso (crear un tipo de QML) · referencia."""
    if _IMPORTA.match(linea_txt):
        return "import"
    palabra = r"\b" + re.escape(corto) + r"\b"
    if re.search(r"\b(?:class|struct|interface)\b[^{;]*[:(,][^{;]*" + palabra, linea_txt) \
            or re.search(r"\b(?:extends|implements)\b[^{]*" + palabra, linea_txt):
        return "herencia"
    resto = a.codigo[fin:fin + 40].lstrip()
    if resto.startswith("("):
        return "llamada"
    if resto.startswith("{") and corto[:1].isupper():
        return "uso"
    return "referencia"


def _elegir_definicion(cat: Catalogo, defs: list[tuple[Archivo, Simbolo]], nombre: str,
                       ruta: str, linea: int) -> tuple[Archivo, Simbolo] | None:
    """La definición de la que se habla: el nombre completo si casa, la del archivo desde el que
    se pide (la más cercana a `linea`) y, si no, la del código antes que la de las pruebas."""
    if not defs:
        return None
    exactas = [d for d in defs if d[1].nombre == nombre]
    if exactas:
        defs = exactas
    if ruta:
        propia = os.path.normcase(os.path.normpath(ruta))
        del_archivo = [d for d in defs if os.path.normcase(os.path.normpath(cat.ruta_entera(d[0]))) == propia]
        if del_archivo:
            return min(del_archivo, key=lambda d: abs(d[1].linea - linea)) if linea else del_archivo[0]
    return sorted(defs, key=lambda d: (d[0].es_prueba, _ORDEN_TIPO.get(d[1].tipo, 9), d[0].rel))[0]


def relacionado(cat: Catalogo, nombre: str, ruta: str = "", linea: int = 0) -> dict:
    """Todo lo que el catálogo sabe de `nombre`, en grupos listos para el panel."""
    inicio = time.perf_counter()
    nombre = nombre.strip()
    corto = re.split(r"::|\.|\$", nombre)[-1] or nombre
    if len(corto) < 2:
        return {"filas": [], "nombre": nombre, "corto": corto, "cabecera": {}, "resumen": {}, "archivos": [],
                "error": "Escribe al menos dos letras.", "ms": 0}
    defs = cat.por_corto.get(corto, [])
    principal = _elegir_definicion(cat, defs, nombre, ruta, linea)
    duenos = {re.split(r"::|\.|\$", s.nombre)[-2] for _a, s in defs if re.search(r"::|\.|\$", s.nombre)}
    palabra = re.compile(r"(?<![\w$])" + re.escape(corto) + r"(?![\w$])")
    lineas_def = {(a.rel, s.linea) for a, s in defs}

    usos: list[tuple[Archivo, int, str, str, Simbolo | None]] = []
    lo_usan: dict[tuple[str, int], dict] = {}
    menciones: list[tuple[Archivo, Comentario]] = []
    por_archivo: dict[str, dict] = {}
    total_usos = 0
    for a in sorted(cat.archivos.values(), key=lambda x: (x.es_prueba, x.rel)):
        if corto not in a.texto:
            continue
        cuenta, ultima = 0, -1
        for m in palabra.finditer(a.codigo):
            n = a.linea_de(m.start())
            if n == ultima or (a.rel, n) in lineas_def:
                continue
            ultima = n
            texto_linea = a.texto_de_linea(n)
            clase = _clase_de_uso(a, texto_linea, m.end(), corto)
            dentro = a.dentro_de(n)
            if dentro is not None and dentro.tipo in CLASES and dentro.corto in duenos:
                clase = "declaración"
            cuenta += 1
            total_usos += 1
            if len(usos) < TOPE_USOS:
                usos.append((a, n, texto_linea.strip()[:300], clase, dentro))
            if dentro is not None and clase not in ("import", "declaración"):
                fila = lo_usan.setdefault((a.rel, dentro.linea), {"a": a, "s": dentro, "veces": 0, "llama": False})
                fila["veces"] += 1
                fila["llama"] = fila["llama"] or clase == "llamada"
        nombrado = False
        for c in a.comentarios:
            if corto in c.texto and palabra.search(c.texto):
                menciones.append((a, c))
                nombrado = True
        if cuenta or nombrado:
            por_archivo[a.rel] = {"a": a, "usos": cuenta}

    # A quién usa: lo que se llama dentro de su cuerpo y el catálogo conoce.
    usa: list[tuple[Archivo, Simbolo, int, int]] = []
    miembros: list[tuple[Archivo, Simbolo]] = []
    if principal is not None:
        a, s = principal
        if s.fin > s.linea:
            desde = a.inicios[s.linea - 1]
            hasta = a.inicios[s.fin] if s.fin < len(a.inicios) else len(a.codigo)
            vistos: set[str] = set()
            for m in _LLAMADA.finditer(a.codigo, desde, hasta):
                otro = m.group(1)
                if otro == corto or otro in vistos or otro in _NO_LLAMADAS:
                    continue
                candidatos = cat.por_corto.get(otro)
                if not candidatos:
                    continue
                antes = a.codigo[max(desde, m.start() - 8):m.start()].rstrip()
                de_otro = antes.endswith((".", "->")) and not antes.endswith(("this->", "self.", "this."))
                if de_otro and (otro in _GENERICOS or len(candidatos) > 1):
                    continue
                vistos.add(otro)
                con_cuerpo = [c for c in candidatos if c[1].tipo in CONTENEDORES | {"señal", "macro"}]
                elegido = _elegir_definicion(cat, con_cuerpo or candidatos, otro, cat.ruta_entera(a), 0)
                if elegido is not None:
                    usa.append((elegido[0], elegido[1], a.linea_de(m.start()), len(con_cuerpo or candidatos)))
                if len(usa) >= 80:
                    break
        if s.tipo in CLASES:
            miembros = [(a, o) for o in a.simbolos
                        if o is not s and s.linea < o.linea <= s.fin and a.dentro_de(o.linea, salvo=o) is s]
            # Lo definido fuera: `Clase::metodo` en el .cpp, `Clase.metodo` en Python.
            prefijos = (s.corto + "::", s.corto + ".")
            for b in cat.archivos.values():
                if b is not a and s.corto in b.texto:
                    miembros.extend((b, o) for o in b.simbolos if o.nombre.startswith(prefijos))

    filas: list[dict] = []

    def grupo(clave: str, titulo: str, total: int, contenido: list[dict]) -> None:
        if not contenido:
            return
        for f in contenido:
            f["g"] = clave
        filas.append({"t": "grupo", "g": clave, "titulo": titulo, "total": total, "mas": ""})
        filas.extend(contenido)

    grupo("definicion", "DEFINICIÓN" if len(defs) <= 1 else "DEFINICIONES", len(defs),
          [_fila_simbolo(cat, a, s) for a, s in sorted(defs, key=lambda d: (d[0].es_prueba, d[0].rel, d[1].linea))[:40]])
    grupo("miembros", "MIEMBROS", len(miembros),
          [_fila_simbolo(cat, a, s) for a, s in sorted(miembros, key=lambda d: (d[0].rel, d[1].linea))[:200]])
    quienes = sorted(lo_usan.values(), key=lambda f: (not f["llama"], f["a"].es_prueba, -f["veces"], f["a"].rel))
    grupo("loUsan", "LO USAN", len(quienes),
          [{**_fila_simbolo(cat, f["a"], f["s"]), "veces": f["veces"], "llama": f["llama"]} for f in quienes[:150]])
    grupo("usa", "USA A", len(usa),
          [{**_fila_simbolo(cat, a, s), "desde": n, "posibles": p} for a, s, n, p in usa])
    grupo("usos", "APARICIONES", total_usos,
          [{"t": "uso", "texto": t, "clase": clase, "ruta": cat.ruta_entera(a), "rel": a.rel, "linea": n,
            "dentro": d.nombre if d is not None else "", "prueba": a.es_prueba,
            "marcas": [list(x) for x in tramos(palabra, t)][:6]} for a, n, t, clase, d in usos])
    grupo("comentarios", "EN COMENTARIOS", len(menciones),
          [{"t": "com", "texto": c.texto[:300], "etiqueta": c.etiqueta, "ruta": cat.ruta_entera(a), "rel": a.rel,
            "linea": c.linea, "marcas": [list(x) for x in tramos(palabra, c.texto)][:6],
            "dentro": "", "prueba": a.es_prueba} for a, c in menciones[:200]])
    pruebas = sorted((f for f in por_archivo.values() if f["a"].es_prueba), key=lambda f: (-f["usos"], f["a"].rel))
    grupo("pruebas", "PRUEBAS", len(pruebas),
          [{"t": "arch", "rel": f["a"].rel, "ruta": cat.ruta_entera(f["a"]), "linea": 0, "usos": f["usos"],
            "prueba": True} for f in pruebas[:60]])

    cabecera = {}
    if principal is not None:
        cabecera = {**_fila_simbolo(cat, *principal), "fin": principal[1].fin}
    archivos = sorted(por_archivo.values(), key=lambda f: (-f["usos"], f["a"].rel))
    return {"filas": filas, "nombre": nombre, "corto": corto, "cabecera": cabecera, "error": "",
            "resumen": {"definiciones": len(defs), "usos": total_usos, "archivos": len(archivos),
                        "loUsan": len(quienes), "usa": len(usa), "comentarios": len(menciones),
                        "pruebas": len(pruebas), "miembros": len(miembros)},
            "archivos": [{"rel": f["a"].rel, "ruta": cat.ruta_entera(f["a"]), "usos": f["usos"]} for f in archivos[:40]],
            "ms": round((time.perf_counter() - inicio) * 1000)}


def ficha(cat: Catalogo, nombre: str, ruta: str = "", linea: int = 0) -> dict:
    """Lo que enseña la tarjeta al pasar el ratón por un nombre: su definición (la que toca desde
    `ruta`), cuántas hay, y en cuántos sitios y archivos aparece. Ligera: no clasifica usos."""
    corto = re.split(r"::|\.|\$", nombre.strip())[-1]
    defs = cat.por_corto.get(corto, []) if len(corto) >= 2 else []
    principal = _elegir_definicion(cat, defs, nombre, ruta, linea)
    if principal is None:
        return {"nombre": nombre, "corto": corto, "defs": 0}
    palabra = re.compile(r"(?<![\w$])" + re.escape(corto) + r"(?![\w$])")
    usos = archivos = 0
    for a in cat.archivos.values():
        if corto in a.texto:
            n = sum(1 for _ in palabra.finditer(a.codigo))
            if n:
                usos, archivos = usos + n, archivos + 1
    return {**_fila_simbolo(cat, *principal), "corto": corto, "defs": len(defs),
            "usos": max(0, usos - len(defs)), "archivos": archivos}


# ── para el editor: autocompletado y esquema ────────────────────────────────
#: Lo que el esquema enseña: lo que declara el archivo, sin propiedades, ids ni variables sueltas.
_DEL_ESQUEMA = FUNCIONES | CLASES | {"alias", "señal"}


def _clave(ruta: str) -> str:
    return os.path.normcase(os.path.normpath(ruta))


def completar(cat: Catalogo, prefijo: str, ruta: str = "", tope: int = 30) -> list[dict]:
    """Nombres del proyecto para lo que se está escribiendo: uno por nombre (el mejor sitio), con
    lo del propio archivo y lo que empieza igual delante, y las pruebas detrás."""
    q = prefijo.strip().lower()
    if not q:
        return []
    previo = re.compile(".*?".join(re.escape(c) for c in q))
    propio = _clave(ruta) if ruta else ""
    mejores: dict[str, list] = {}
    for clave, a in cat.archivos.items():
        mismo = bool(propio) and os.path.normcase(clave) == propio
        for s in a.simbolos:
            if s.tipo == "título" or not previo.search(s.bajo):
                continue
            puntos, marcas = puntuar(q, s.corto, s.bajo)
            if puntos <= 0:
                continue
            puntos += (400 if mismo else 0) - (300 if a.es_prueba else 0)
            hallado = mejores.get(s.corto)
            if hallado is None:
                mejores[s.corto] = [puntos, a, s, marcas, 1]
            else:
                hallado[4] += 1
                if puntos > hallado[0]:
                    hallado[:4] = [puntos, a, s, marcas]
    orden = sorted(mejores.values(), key=lambda m: (-m[0], len(m[2].corto), m[2].corto))[:tope]
    return [{"texto": s.corto, "tipo": s.tipo, "letra": LETRAS.get(s.tipo, "·"), "rel": a.rel, "linea": s.linea,
             "firma": s.firma, "doc": s.doc[:200], "marcas": marcas, "veces": veces}
            for _p, a, s, marcas, veces in orden]


def simbolos_de(cat: Catalogo | None, ruta: str) -> list[dict]:
    """El esquema de un archivo (como `Bridge.fileSymbols`): del catálogo si ya lo tiene al día y,
    si no, leyéndolo sólo a él."""
    archivo = None
    if cat is not None:
        archivo = cat.archivos.get(os.path.normpath(ruta))
        try:
            st = os.stat(ruta)
            if archivo is not None and cat._huellas.get(os.path.normpath(ruta)) != (st.st_mtime_ns, st.st_size):
                archivo = None
        except OSError:
            return []
    if archivo is None:
        archivo = leer_archivo(Path(ruta).parent, Path(ruta))
    if archivo is None:
        return []
    return [{"name": s.nombre, "kind": s.tipo, "line": s.linea, "sig": s.firma}
            for s in archivo.simbolos if s.tipo in _DEL_ESQUEMA]


# ── guardado en disco ───────────────────────────────────────────────────────
#: Súbelo al cambiar `Archivo`, `Simbolo` o `Comentario`: un catálogo viejo no se carga.
FORMATO = 1


def guardar(cat: Catalogo, destino: Path, version: str = "") -> None:
    """El catálogo a disco (comprimido): al abrir CODE otra vez, buscar es instantáneo."""
    for a in cat.archivos.values():
        a._bajo = None                      # se rehace al buscar; guardarlo doblaría el archivo
    datos = pickle.dumps({"formato": FORMATO, "version": version, "raiz": os.path.normcase(str(cat.raiz)),
                          "archivos": cat.archivos, "huellas": cat._huellas}, protocol=pickle.HIGHEST_PROTOCOL)
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporal = destino.with_suffix(".tmp")
    temporal.write_bytes(zlib.compress(datos, 1))
    os.replace(temporal, destino)


def cargar(raiz: str | Path, origen: Path, version: str = "") -> Catalogo | None:
    """Lo guardado por `guardar` para esta carpeta, o None si no vale (otra versión, roto)."""
    try:
        datos = pickle.loads(zlib.decompress(origen.read_bytes()))
    except Exception:  # noqa: BLE001 — un archivo roto o de otra versión: se vuelve a leer la carpeta
        return None
    if not isinstance(datos, dict) or datos.get("formato") != FORMATO or datos.get("version") != version:
        return None
    if datos.get("raiz") != os.path.normcase(str(Path(raiz))):
        return None
    cat = Catalogo(raiz)
    cat.archivos, cat._huellas = datos["archivos"], datos["huellas"]
    return cat
