"""
flujo.py — cómo funciona DE VERDAD un programa: dónde arranca, a quién llama y por dónde se conecta.

El grafo del índice dice qué archivo depende de cuál; esto baja un piso más: qué FUNCIÓN llama a
cuál, qué proceso se lanza, qué tubería se abre, qué señal despierta a qué ranura, qué método de
Python llama una vista QML y qué base de datos o archivo se toca.  Se lee del código fuente tal
como está en el disco en el momento de pedirlo.

La regla que manda sobre todo lo demás: **sólo cuenta lo que demuestra una línea literal**.  Una
llamada se da por resuelta si su destino sale sin dudas del texto —un import exacto, una función
del mismo archivo, `self.metodo` de su propia clase o de una base del proyecto, `Clase::metodo`,
una variable cuyo tipo está escrito (`x = Clase()`, `x: Clase`, `Clase *x`)—.  Si hay varias
posibilidades escritas, salen todas; si además hay alguna que no se puede leer, la llamada va
TAMBIÉN a `sin_resolver`.  Nada se elige por parecido.

Ni Qt ni la ventana: como el resto de `analysis`, esto se ejecuta y se prueba desde una terminal.
"""
from __future__ import annotations

import ast
import builtins
import gc
import hashlib
import json
import os
import pickle
import re
import zlib
from bisect import bisect_left, bisect_right
from dataclasses import asdict, dataclass, field
from itertools import accumulate, chain
from pathlib import Path
from posixpath import dirname, normpath

from ..langs import of as language_of
from ..model import FileFacts, Kind
from ..raices import leer as leer_raices
from ..resolve import EXACTA, ImportResolver
from .recorrer import leer

__all__ = ["Paso", "Llamada", "Flujo", "Grafo", "construir", "entradas", "flujo", "detalle_archivo",
           "TIPOS", "CLASES"]

#: Qué es cada paso del diagrama.
TIPOS = ("entrada", "funcion", "metodo", "proceso", "ipc", "senal", "qml", "datos", "externo")
#: Cómo se llega de un paso a otro.
CLASES = ("llamada", "import", "proceso", "ipc", "senal_slot", "qml_bridge", "datos")

#: Lo más que devuelve un flujo: en TradingTuff ocho saltos desde `main` son miles de funciones.
LIMITE_PASOS = 1500


# ── el contrato (lo usan el dibujo y la ventana) ────────────────────────────
@dataclass(frozen=True, slots=True)
class Paso:
    id: str
    archivo: str
    simbolo: str
    linea: int
    linea_fin: int
    tipo: str
    prueba: str


@dataclass(frozen=True, slots=True)
class Llamada:
    origen: str
    destino: str
    archivo: str
    linea: int
    clase: str
    literal: str
    resuelta: bool


@dataclass(frozen=True)
class Flujo:
    entrada: Paso | None
    pasos: dict[str, Paso]
    llamadas: tuple[Llamada, ...]
    orden: tuple[str, ...]
    archivos: tuple[str, ...]
    sin_resolver: tuple[Llamada, ...]
    #: Se paró en `LIMITE_PASOS`: hay más camino del que se devuelve.
    recortado: bool = False


# ── el grafo entero de un proyecto ─────────────────────────────────────────
class Grafo:
    """Todos los pasos y llamadas del proyecto; `flujo()` recorre un trozo desde una entrada."""

    def __init__(self) -> None:
        self.pasos: dict[str, Paso] = {}
        self.salidas: dict[str, list[Llamada]] = {}
        self.sin: list[Llamada] = []
        self.entradas: list[str] = []
        #: Nombres de función o método que existen en el proyecto: sólo esos van a `sin_resolver`.
        self.nombres: set[str] = set()
        self._vistas: set[tuple] = set()

    def paso(self, pid: str, archivo: str, simbolo: str, linea: int, linea_fin: int, tipo: str,
             prueba: str) -> str:
        if pid not in self.pasos:
            self.pasos[pid] = Paso(pid, archivo, simbolo, linea, max(linea, linea_fin), tipo,
                                   prueba.strip()[:240])
        return pid

    def llamar(self, origen: str, destino: str, archivo: str, linea: int, clase: str, literal: str) -> None:
        clave = (origen, destino, archivo, linea, clase)
        if origen == destino and clase != "senal_slot" or clave in self._vistas:
            return
        self._vistas.add(clave)
        self.salidas.setdefault(origen, []).append(
            Llamada(origen, destino, archivo, linea, clase, literal.strip()[:240], True))

    def no_resuelta(self, origen: str, texto: str, archivo: str, linea: int, clase: str, literal: str) -> None:
        clave = (origen, "?" + texto, archivo, linea, clase)
        if clave in self._vistas:
            return
        self._vistas.add(clave)
        self.sin.append(Llamada(origen, "?" + texto, archivo, linea, clase, literal.strip()[:240], False))

    def __getstate__(self) -> dict:
        # El registro de repetidas sólo sirve mientras se construye: no viaja a la caché.
        estado = dict(self.__dict__)
        estado["_vistas"] = set()
        estado.pop("_ejecuta", None)
        return estado

    def ejecuta_al_importar(self, pid: str, _en_curso: set | None = None) -> bool:
        """Un módulo que al importarse hace algo: él mismo o alguno de los que importa (como Python)."""
        memo = self.__dict__.setdefault("_ejecuta", {})
        if pid in memo:
            return memo[pid]
        en_curso = _en_curso if _en_curso is not None else set()
        if pid in en_curso:
            return False
        en_curso.add(pid)
        salidas = self.salidas.get(pid, ())
        si = any(ll.clase != "import" for ll in salidas) or any(
            self.ejecuta_al_importar(ll.destino, en_curso) for ll in salidas if ll.clase == "import")
        en_curso.discard(pid)
        if _en_curso is None or si:
            memo[pid] = si
        return si


class _Texto:
    """Un archivo leído: el texto y de qué línea es cada posición."""

    def __init__(self, texto: str):
        self.texto = texto
        self.lineas = texto.split("\n")
        self.inicios = list(accumulate((len(x) + 1 for x in self.lineas[:-1]), initial=0))

    def linea(self, pos: int) -> int:
        return bisect_right(self.inicios, pos)

    def renglon(self, n: int) -> str:
        return self.lineas[n - 1].strip() if 0 < n <= len(self.lineas) else ""


def _contiene(patrones, d: str) -> bool:
    """`d` es uno de los patrones o acaba en «.patrón» (`PySide6.QtCore.QProcess.start`)."""
    partes = d.split(".")
    return any(".".join(partes[-k:]) in patrones for k in range(1, min(4, len(partes)) + 1))


def _espacios(m: re.Match) -> str:
    s = m.group()
    if "\n" not in s:
        return " " * len(s)
    return "\n".join(" " * len(x) for x in s.split("\n"))


def _en_blanco(spec, texto: str) -> str:
    """Lo mismo que `spec.blank` (comentarios y cadenas a espacios, saltos intactos), sin lanzar otra
    expresión por cada comentario: en TradingTuff eran 160 000 y dos segundos."""
    return spec.mask.sub(_espacios, texto)


def _norm_literal(s: str) -> str:
    s = s.strip().replace("\\", "/")
    for prefijo in ("qrc:///", "qrc:/", "qrc:", ":/", "file:///"):
        if s.startswith(prefijo):
            s = s[len(prefijo):]
    return s.lstrip("/")


# ── el constructor común ───────────────────────────────────────────────────
class _Proyecto:
    """Lo que comparten los lectores de cada lenguaje: archivos, textos y resolución de rutas."""

    def __init__(self, view, g: Grafo, lecturas: dict | None = None):
        self.view = view
        self.g = g
        self.root = Path(view.root)
        self.files = list(view.files)
        self.rutas = {f.path for f in self.files}
        self.por_nombre: dict[str, list[str]] = {}
        for f in self.files:
            self.por_nombre.setdefault(f.path.rsplit("/", 1)[-1].lower(), []).append(f.path)
        self._textos: dict[str, _Texto | None] = {}
        self._resolver: ImportResolver | None = None
        self._declaradas: set[str] = set()
        #: Qué clase lleva cada nombre de contexto QML: (archivo, origen, nombre, [(motor, clase)], dudoso).
        self.contextos: list[tuple[str, str, str, list, bool]] = []
        #: Literales «x.qml» en código que no es QML: (origen, archivo, línea, literal, renglón).
        self.qml_literales: list[tuple[str, str, int, str, str]] = []
        #: Tipos QML registrados desde el código: nombre → [(motor, clase)].
        self.tipos_qml: dict[str, list] = {}
        #: Extremos de tuberías con nombre literal: (nombre, papel, paso).
        self.ipc: list[tuple[str, str, str]] = []
        #: Caché por archivo: las lecturas guardadas y las que usa esta vuelta (las que se guardarán).
        self.lecturas: dict = lecturas if lecturas is not None else {}
        self.usadas: dict = {}

    def lectura(self, lang: str, texto: str, nueva):
        """La lectura guardada de este mismo texto o, si no la hay, `nueva()`."""
        clave = (lang, hashlib.blake2b(texto.encode("utf-8", "surrogatepass"), digest_size=16).digest())
        hallada = self.usadas.get(clave) or self.lecturas.get(clave)
        if hallada is None:
            hallada = nueva()
        self.usadas[clave] = hallada
        return hallada

    def texto(self, path: str) -> _Texto | None:
        if path not in self._textos:
            leido = leer(self.root / path)
            self._textos[path] = _Texto(leido[0]) if leido else None
        return self._textos[path]

    @property
    def resolver(self) -> ImportResolver:
        if self._resolver is None:
            todos = list(self.view.repo.files(None)) if hasattr(self.view.repo, "files") else self.files
            hechos = [FileFacts(path=f.path, ext=f.ext, kind=f.kind, stem=f.stem) for f in todos]
            raices = None
            if self.root.is_dir():
                try:
                    raices = leer_raices(self.root, [self.root / f.path for f in todos])
                    self._declaradas = set(raices.carpetas)
                except OSError:
                    raices = None
            self._resolver = ImportResolver([h for h in hechos if h.kind is Kind.SOURCE], raices)
        return self._resolver

    def resolver_import(self, raw: str, src: str, ext: str) -> list[str]:
        """Los archivos a los que apunta un import, sólo si se encontraron como el intérprete."""
        hit, via = self.resolver.resolve_con_via(raw, src, ext)
        if not hit:
            return []
        if via == EXACTA or via.startswith("raiz:") and (via[5:] == "" or via[5:] in self._declaradas):
            return [h for h in hit if h != src]
        return []

    def archivo_literal(self, literal: str, desde: str, exts: tuple[str, ...] = ()) -> list[str]:
        """El archivo del proyecto que nombra una cadena: junto a quien la escribe o por su ruta completa."""
        s = _norm_literal(literal)
        if not s or (exts and not s.lower().endswith(exts)):
            return []
        junto = normpath(f"{dirname(desde)}/{s}") if dirname(desde) else normpath(s)
        if junto in self.rutas:
            return [junto]
        if s in self.rutas:
            return [s]
        nombre = s.rsplit("/", 1)[-1].lower()
        candidatos = [p for p in self.por_nombre.get(nombre, ()) if p.lower().endswith(s.lower())]
        return candidatos

    def contexto(self, archivo: str, origen: str, nombre: str, clases: list, dudoso: bool) -> None:
        self.contextos.append((archivo, origen, nombre, clases, dudoso))


# ════════════════════════════════════════════════════════════════════════════
#  Python — con `ast`
# ════════════════════════════════════════════════════════════════════════════
_BUILTINS = frozenset(dir(builtins))

PROCESO_PY = frozenset(("subprocess.run", "subprocess.Popen", "subprocess.call", "subprocess.check_call",
              "subprocess.check_output", "os.system", "os.startfile", "os.popen", "os.execv", "os.execvp",
              "os.execl", "os.execlp", "os.spawnv", "os.spawnl", "QProcess.startDetached", "QProcess.start",
              "QProcess.execute", "asyncio.create_subprocess_exec", "asyncio.create_subprocess_shell",
              "multiprocessing.Process", "webbrowser.open"))
IPC_SERVIDOR_PY = frozenset(("QLocalServer.listen", "QTcpServer.listen", "multiprocessing.connection.Listener",
                   "socket.create_server", "win32pipe.CreateNamedPipe", "QSharedMemory.create"))
IPC_CLIENTE_PY = frozenset(("QLocalSocket.connectToServer", "QTcpSocket.connectToHost",
                            "multiprocessing.connection.Client",
                  "socket.create_connection", "QSharedMemory.attach", "win32pipe.CallNamedPipe"))
DATOS_PY = frozenset(("sqlite3.connect", "io.open", "Path.read_text", "Path.write_text", "Path.read_bytes",
            "Path.write_bytes", "Path.open", "shelve.open", "QSqlDatabase.addDatabase",
            "QSqlDatabase.setDatabaseName", "QSettings", "QFile", "psycopg.connect", "psycopg2.connect",
            "pymysql.connect", "sqlalchemy.create_engine", "duckdb.connect"))
EXTERNO_PY = frozenset(("requests.get", "requests.post", "requests.put", "requests.delete", "requests.request",
              "requests.Session", "httpx.get", "httpx.post", "httpx.Client", "httpx.AsyncClient",
              "urllib.request.urlopen", "urllib.request.Request", "aiohttp.ClientSession",
              "websocket.WebSocketApp", "websockets.connect", "QNetworkAccessManager.get",
              "QNetworkAccessManager.post", "http.client.HTTPSConnection", "http.client.HTTPConnection",
              "smtplib.SMTP", "QWebSocket.open"))
_SEÑAL_PY = ("Signal", "pyqtSignal", "SignalInstance")
#: Como `_ULTIMOS_C`: si la última palabra no es de ninguna pieza conocida, no hace falta mirar más.
_ULTIMOS_PY = frozenset(x.rsplit(".", 1)[-1] for x in PROCESO_PY | IPC_SERVIDOR_PY | IPC_CLIENTE_PY | DATOS_PY
                        | EXTERNO_PY)
_PROPIEDAD_PY = ("Property", "pyqtProperty")
_GETTERS = ("property", "cached_property", "functools.cached_property", "functools.property")


@dataclass(eq=False)
class _ClasePy:
    id: str
    archivo: str
    nombre: str
    nodo: ast.ClassDef
    mod: "_ModPy"
    metodos: dict[str, str] = field(default_factory=dict)
    senales: dict[str, str] = field(default_factory=dict)
    props: dict[str, str] = field(default_factory=dict)
    #: attr → [(expresión, nodo de la función donde se asigna o None = cuerpo de la clase, anotada)]
    attrs: dict[str, list] = field(default_factory=dict)


@dataclass(eq=False)
class _ModPy:
    archivo: str
    arbol: ast.Module
    texto: _Texto
    funcs: dict[str, str] = field(default_factory=dict)
    clases: dict[str, _ClasePy] = field(default_factory=dict)
    #: nombre local → [("mod", ruta) | ("sym", ruta, nombre) | ("ext", "a.b") | ("nores", raw)]
    imports: dict[str, list] = field(default_factory=dict)
    #: `import a.b.c` → {"a.b.c": ruta, "a.b": ruta, "a": ruta}
    punteados: dict[str, str] = field(default_factory=dict)
    estrella: list[str] = field(default_factory=list)
    es_main: bool = False
    #: Usa `:=` en algún sitio (si no, no hace falta buscarlo nodo a nodo).
    morsa: bool = False
    #: Las líneas donde aparece `:=`: una sentencia que no abarca ninguna no lleva ninguno.
    lineas_morsa: list[int] = field(default_factory=list)


@dataclass(eq=False)
class _Ctx:
    mod: _ModPy
    clase: _ClasePy | None
    locales: dict[str, list]
    anot: dict[str, ast.expr]
    anidadas: dict[str, str]
    padre: "_Ctx | None"
    yo: str | None = None
    es_cls: bool = False
    #: «mod», «clase» o «fn»: una función anidada sólo ve los nombres de otra FUNCIÓN, no los de su clase.
    tipo: str = "mod"


_DEFINICIONES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
#: Qué listas de sentencias puede llevar cada tipo de nodo (casi todos, ninguna).
_SUBCUERPOS: dict[type, tuple[str, ...]] = {}


def _subcuerpos(nodo) -> list:
    tipo = type(nodo)
    nombres = _SUBCUERPOS.get(tipo)
    if nombres is None:
        nombres = _SUBCUERPOS[tipo] = tuple(n for n in ("body", "orelse", "finalbody", "handlers", "cases")
                                             if n in tipo._fields)
    return [sub for n in nombres if isinstance(sub := getattr(nodo, n, None), list)]


def _hijos(cuerpo, entrar_en_definiciones: bool = False):
    """Las sentencias de un cuerpo, entrando en if/for/try/with pero no en funciones ni clases.

    En profundidad y en el orden del texto, con una pila en vez de generadores anidados."""
    pila = [iter(cuerpo)]
    while pila:
        for nodo in pila[-1]:
            yield nodo
            if not entrar_en_definiciones and isinstance(nodo, _DEFINICIONES):
                continue
            subs = _subcuerpos(nodo)
            if subs:
                pila.append(chain.from_iterable(subs))
                break
        else:
            pila.pop()


def _sentencias(cuerpo):
    """Todas las sentencias, también las de dentro de funciones y clases (para los imports)."""
    return _hijos(cuerpo, entrar_en_definiciones=True)


def _nombre_llamado(f: ast.expr) -> str:
    return f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""


def _punteado(e: ast.expr) -> str | None:
    partes = []
    while isinstance(e, ast.Attribute):
        partes.append(e.attr)
        e = e.value
    if isinstance(e, ast.Name):
        partes.append(e.id)
        return ".".join(reversed(partes))
    return None


def _texto_corto(nodo: ast.AST, tope: int = 60) -> str:
    try:
        s = ast.unparse(nodo)
    except Exception:            # pragma: no cover - ast raro
        s = "…"
    s = " ".join(s.split())
    return s if len(s) <= tope else s[:tope - 1] + "…"


class _Python:
    def __init__(self, p: _Proyecto):
        self.p = p
        self.g = p.g
        self.mods: dict[str, _ModPy] = {}
        self._ctx: dict[int, _Ctx] = {}
        self._clase_de_nodo: dict[int, _ClasePy] = {}
        self._id_de_nodo: dict[int, str] = {}
        self._retornos: dict[str, tuple[ast.expr, _ModPy]] = {}
        self.getters: set[str] = set()
        self.nombres_getter: set[str] = set()
        self._propiedades: list[tuple[ast.Call, _ClasePy, str]] = []
        self._en_curso: set[tuple[int, int]] = set()
        self._saltar: set[int] = set()
        #: Métodos sin cuerpo propio (`@abstractmethod`, `...`, `pass`, `raise NotImplementedError`).
        self.abstractos: set[str] = set()
        self._todas: list[_ClasePy] = []

    # ── fase 1: definiciones e imports ──────────────────────────────────────
    def leer(self, f) -> None:
        t = self.p.texto(f.path)
        if t is None:
            return
        try:
            arbol = ast.parse(t.texto, filename=f.path)
        except (SyntaxError, ValueError):
            return
        mod = _ModPy(f.path, arbol, t, morsa=":=" in t.texto)
        if mod.morsa:
            mod.lineas_morsa = [i for i, x in enumerate(t.lineas, 1) if ":=" in x]
        self.mods[f.path] = mod
        mod.es_main = f.path.rsplit("/", 1)[-1] == "__main__.py" or any(
            _es_bloque_main(n) for n in arbol.body)
        self.g.paso(f.path, f.path, "<módulo>", 1, len(t.lineas), "entrada" if mod.es_main else "funcion",
                    t.renglon(1) or f.path)
        if mod.es_main:
            self.g.entradas.append(f.path)
        self._definir(mod, arbol.body, "", None, arriba=True)
        for nodo in _sentencias(arbol.body):
            if isinstance(nodo, (ast.Import, ast.ImportFrom)):
                self._importar(mod, nodo)

    def _definir(self, mod: _ModPy, cuerpo, prefijo: str, clase: _ClasePy | None, arriba: bool) -> None:
        for nodo in _hijos(cuerpo):
            if isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qual = prefijo + nodo.name
                pid = self.g.paso(f"{mod.archivo}::{qual}", mod.archivo, qual, nodo.lineno,
                                  nodo.end_lineno or nodo.lineno, "metodo" if clase else "funcion",
                                  mod.texto.renglon(nodo.lineno))
                self._id_de_nodo[id(nodo)] = pid
                self.g.nombres.add(nodo.name)
                if clase is not None:
                    clase.metodos.setdefault(nodo.name, pid)
                    self._clase_de_nodo[id(nodo)] = clase
                    for d in nodo.decorator_list:
                        nombre_d = _punteado(d.func if isinstance(d, ast.Call) else d) or ""
                        if nombre_d in _GETTERS:
                            self.getters.add(pid)
                            self.nombres_getter.add(nodo.name)
                        elif nombre_d.rsplit(".", 1)[-1] in _PROPIEDAD_PY:
                            clase.props.setdefault(nodo.name, pid)
                            self.getters.add(pid)
                            self.nombres_getter.add(nodo.name)
                    self._attrs_de_metodo(clase, nodo)
                elif arriba:
                    mod.funcs.setdefault(nodo.name, pid)
                if clase is not None and _es_abstracto(nodo):
                    self.abstractos.add(pid)
                if nodo.returns is not None:
                    self._retornos[pid] = (nodo.returns, mod)
                self._definir(mod, nodo.body, qual + ".", None, arriba=False)
            elif isinstance(nodo, ast.ClassDef):
                qual = prefijo + nodo.name
                pid = self.g.paso(f"{mod.archivo}::{qual}", mod.archivo, qual, nodo.lineno,
                                  nodo.end_lineno or nodo.lineno, "funcion", mod.texto.renglon(nodo.lineno))
                c = _ClasePy(pid, mod.archivo, nodo.name, nodo, mod)
                self._todas.append(c)
                self._clase_de_nodo[id(nodo)] = c
                if arriba:
                    mod.clases.setdefault(nodo.name, c)
                self._cuerpo_de_clase(c)
                self._definir(mod, nodo.body, qual + ".", c, arriba=False)

    def _cuerpo_de_clase(self, c: _ClasePy) -> None:
        for nodo in _hijos(c.nodo.body):
            if isinstance(nodo, ast.Assign) and len(nodo.targets) == 1 and isinstance(nodo.targets[0], ast.Name):
                nombre, valor = nodo.targets[0].id, nodo.value
            elif isinstance(nodo, ast.AnnAssign) and isinstance(nodo.target, ast.Name):
                c.attrs.setdefault(nodo.target.id, []).append((nodo.annotation, None, True))
                continue
            else:
                continue
            llamada = _nombre_llamado(valor.func) if isinstance(valor, ast.Call) else ""
            sid = f"{c.id}.{nombre}"
            if llamada in _SEÑAL_PY:
                c.senales[nombre] = self.g.paso(sid, c.archivo, f"{c.nombre}.{nombre}", nodo.lineno,
                                                nodo.end_lineno or nodo.lineno, "senal",
                                                c.mod.texto.renglon(nodo.lineno))
            elif llamada in _PROPIEDAD_PY:
                c.props[nombre] = self.g.paso(sid, c.archivo, f"{c.nombre}.{nombre}", nodo.lineno,
                                              nodo.end_lineno or nodo.lineno, "metodo",
                                              c.mod.texto.renglon(nodo.lineno))
                self._propiedades.append((valor, c, c.props[nombre]))
            else:
                c.attrs.setdefault(nombre, []).append((valor, None, False))

    def _attrs_de_metodo(self, c: _ClasePy, fn) -> None:
        """`self.x = …` en cualquier método: de qué es `x` según lo que se le asigna."""
        args = fn.args.posonlyargs + fn.args.args
        if not args:
            return
        yo = args[0].arg
        for nodo in _hijos(fn.body):
            if isinstance(nodo, ast.Assign):
                objetivos, valor, anotada = nodo.targets, nodo.value, False
            elif isinstance(nodo, ast.AnnAssign):
                objetivos, valor, anotada = [nodo.target], nodo.annotation, True
            else:
                continue
            for o in objetivos:
                if isinstance(o, ast.Attribute) and isinstance(o.value, ast.Name) and o.value.id == yo:
                    c.attrs.setdefault(o.attr, []).append((valor, fn, anotada))

    def _importar(self, mod: _ModPy, nodo) -> None:
        if isinstance(nodo, ast.Import):
            for a in nodo.names:
                destino = self.p.resolver_import(a.name, mod.archivo, ".py")
                if a.asname:
                    mod.imports.setdefault(a.asname, []).append(
                        ("mod", destino[0]) if len(destino) == 1 else ("ext", a.name))
                    continue
                partes = a.name.split(".")
                for i in range(len(partes), 0, -1):
                    prefijo = ".".join(partes[:i])
                    d = self.p.resolver_import(prefijo, mod.archivo, ".py") if i < len(partes) else destino
                    if len(d) == 1:
                        mod.punteados.setdefault(prefijo, d[0])
                cabeza = mod.punteados.get(partes[0])
                mod.imports.setdefault(partes[0], []).append(("mod", cabeza) if cabeza else ("ext", partes[0]))
            return
        base = "." * nodo.level + (nodo.module or "")
        for a in nodo.names:
            local = a.asname or a.name
            if a.name == "*":
                destino = self.p.resolver_import(base, mod.archivo, ".py")
                if len(destino) == 1:
                    mod.estrella.append(destino[0])
                continue
            junto = base + a.name if base.endswith(".") else f"{base}.{a.name}"
            como_modulo = self.p.resolver_import(junto, mod.archivo, ".py")
            destino = self.p.resolver_import(base, mod.archivo, ".py") if base.strip(".") or nodo.level else []
            if len(como_modulo) == 1 and len(destino) == 1 and destino[0].endswith("__init__.py"):
                # Como Python: primero lo que el paquete ya tiene con ese nombre; si no, el submódulo.
                mod.imports.setdefault(local, []).append(("desde", destino[0], a.name, como_modulo[0]))
                continue
            if len(como_modulo) == 1 and not self.p.resolver.es_puerta(como_modulo[0]):
                mod.imports.setdefault(local, []).append(("mod", como_modulo[0]))
                continue
            if len(destino) == 1:
                mod.imports.setdefault(local, []).append(("sym", destino[0], a.name))
            elif nodo.level:
                mod.imports.setdefault(local, []).append(("nores", junto))
            else:
                mod.imports.setdefault(local, []).append(("ext", junto))

    # ── contextos ───────────────────────────────────────────────────────────
    def ctx_mod(self, mod: _ModPy) -> _Ctx:
        clave = id(mod.arbol)
        if clave not in self._ctx:
            locales, anot = _asignaciones(mod.arbol.body, mod)
            self._ctx[clave] = _Ctx(mod, None, locales, anot, {}, None)
        return self._ctx[clave]

    def ctx_clase(self, c: _ClasePy) -> _Ctx:
        clave = id(c.nodo)
        if clave not in self._ctx:
            locales, anot = _asignaciones(c.nodo.body, c.mod)
            self._ctx[clave] = _Ctx(c.mod, c, locales, anot, dict(c.metodos), self.ctx_mod(c.mod), tipo="clase")
        return self._ctx[clave]

    def ctx_fn(self, fn, mod: _ModPy, padre: _Ctx | None = None) -> _Ctx:
        clave = id(fn)
        if clave in self._ctx:
            return self._ctx[clave]
        locales, anot = _asignaciones(fn.body, mod)
        a = fn.args
        for arg in a.posonlyargs + a.args + a.kwonlyargs:
            if arg.annotation is not None:
                anot[arg.arg] = arg.annotation
        for arg in (a.vararg, a.kwarg):
            if arg is not None:
                locales.setdefault(arg.arg, []).append(None)
        anidadas = {n.name: self._id_de_nodo[id(n)] for n in _hijos(fn.body)
                    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and id(n) in self._id_de_nodo}
        clase = self._clase_de_nodo.get(id(fn))
        ctx = _Ctx(mod, clase, locales, anot, anidadas, padre or self.ctx_mod(mod), tipo="fn")
        posicionales = a.posonlyargs + a.args
        if clase is not None and posicionales:
            decos = {_punteado(d) for d in fn.decorator_list}
            if "staticmethod" not in decos:
                ctx.yo = posicionales[0].arg
                ctx.es_cls = "classmethod" in decos
                ctx.anot.pop(ctx.yo, None)
        self._ctx[clave] = ctx
        return ctx

    # ── evaluar una expresión: qué puede ser, según el texto ────────────────
    def eval(self, e: ast.expr | None, ctx: _Ctx) -> tuple[list, bool]:
        if e is None:
            return [], True
        clave = (id(e), id(ctx))
        if clave in self._en_curso or len(self._en_curso) > 60:
            return [], True
        self._en_curso.add(clave)
        try:
            return self._eval(e, ctx)
        finally:
            self._en_curso.discard(clave)

    def _eval(self, e: ast.expr, ctx: _Ctx) -> tuple[list, bool]:
        if isinstance(e, ast.Name):
            return self._nombre(e.id, ctx)
        if isinstance(e, ast.Attribute):
            punteado = _punteado(e)
            if punteado and ctx.mod.punteados:
                partes = punteado.split(".")
                for i in range(len(partes), 1, -1):
                    ruta = ctx.mod.punteados.get(".".join(partes[:i]))
                    if ruta is not None and partes[0] not in ctx.locales:
                        vals, dudoso = [("mod", ruta)], False
                        for attr in partes[i:]:
                            vals, d2 = self._attrs(vals, attr)
                            dudoso = dudoso or d2
                        return vals, dudoso
            vals, dudoso = self.eval(e.value, ctx)
            out, d2 = self._attrs(vals, e.attr)
            return out, dudoso or d2
        if isinstance(e, ast.Call):
            return self._valor_de_llamada(e, ctx)
        if isinstance(e, ast.IfExp):
            a, da = self.eval(e.body, ctx)
            b, db = self.eval(e.orelse, ctx)
            return a + b, da or db
        if isinstance(e, ast.BoolOp):
            out, dudoso = [], False
            for v in e.values:
                a, d = self.eval(v, ctx)
                out += a
                dudoso = dudoso or d
            return out, dudoso
        if isinstance(e, ast.NamedExpr):
            return self.eval(e.value, ctx)
        if isinstance(e, ast.Constant):
            return ([("ext", type(e.value).__name__)] if e.value is not None else []), False
        if isinstance(e, (ast.JoinedStr, ast.Dict, ast.DictComp, ast.List, ast.ListComp, ast.Set, ast.SetComp,
                          ast.Tuple)):
            # Un literal dice su tipo: `{}.get` o `"x".join` no son llamadas del proyecto.
            return [("ext", _LITERALES[type(e)])], False
        return [], True

    def _union(self, exprs: list, ctx: _Ctx) -> tuple[list, bool]:
        out, dudoso = [], False
        for x in exprs:
            if x is None:
                dudoso = True
                continue
            a, d = self.eval(x, ctx)
            out += a
            dudoso = dudoso or d
        return _sin_repetir(out), dudoso

    def _nombre(self, n: str, ctx: _Ctx) -> tuple[list, bool]:
        c = ctx
        while c is not None:
            if c.yo and n == c.yo and c.clase is not None:
                return [("clase" if c.es_cls else "inst", c.clase)], False
            if n in c.anidadas:
                return [("func", c.anidadas[n])], False
            if n in c.anot:
                return self.anotacion(c.anot[n], c.mod)
            if n in c.locales:
                return self._union(c.locales[n], c)
            c = c.padre
        mod = ctx.mod
        if n in mod.funcs:
            return [("func", mod.funcs[n])], False
        if n in mod.clases:
            return [("clase", mod.clases[n])], False
        if n in mod.imports:
            return self._de_imports(mod.imports[n])
        for ruta in mod.estrella:
            otro = self.mods.get(ruta)
            if otro is not None and (n in otro.funcs or n in otro.clases or n in otro.imports):
                return self.miembro_mod(ruta, n)
        if n in _BUILTINS:
            return [("ext", n)], False
        return [], True

    def _de_imports(self, opciones: list, saltos: int = 0) -> tuple[list, bool]:
        out, dudoso = [], False
        for o in opciones:
            if o[0] == "mod":
                out.append(("mod", o[1]))
            elif o[0] == "sym":
                a, d = self.miembro_mod(o[1], o[2], saltos + 1)
                out += a
                dudoso = dudoso or d
            elif o[0] == "desde":
                a, d = self.miembro_mod(o[1], o[2], saltos + 1, submodulos=False)
                if a:
                    out += a
                    dudoso = dudoso or d
                else:
                    out.append(("mod", o[3]))
            elif o[0] == "ext":
                out.append(("ext", o[1]))
            else:
                dudoso = True
        return _sin_repetir(out), dudoso

    def miembro_mod(self, ruta: str, n: str, saltos: int = 0, submodulos: bool = True) -> tuple[list, bool]:
        mod = self.mods.get(ruta)
        if mod is None or saltos > 6:
            return [], True
        if n in mod.funcs:
            return [("func", mod.funcs[n])], False
        if n in mod.clases:
            return [("clase", mod.clases[n])], False
        mctx = self.ctx_mod(mod)
        if n in mctx.anot:
            return self.anotacion(mctx.anot[n], mod)
        if n in mctx.locales:
            return self._union(mctx.locales[n], mctx)
        if n in mod.imports:
            return self._de_imports(mod.imports[n], saltos)
        for otra in mod.estrella:
            a, d = self.miembro_mod(otra, n, saltos + 1)
            if a:
                return a, d
        # `pkg.sub` cuando `pkg/sub.py` existe: el import de Python lo carga como atributo.
        if submodulos and ruta.endswith("__init__.py"):
            carpeta = dirname(ruta)
            for candidato in (f"{carpeta}/{n}.py", f"{carpeta}/{n}/__init__.py"):
                if candidato.lstrip("/") in self.p.rutas:
                    return [("mod", candidato.lstrip("/"))], False
        return [], True

    def _attrs(self, vals: list, attr: str) -> tuple[list, bool]:
        out, dudoso = [], not vals
        for v in vals:
            a, d = self._attr(v, attr)
            out += a
            dudoso = dudoso or d
        return _sin_repetir(out), dudoso

    def _attr(self, v: tuple, attr: str) -> tuple[list, bool]:
        k = v[0]
        if k == "mod":
            return self.miembro_mod(v[1], attr)
        if k in ("clase", "inst", "super"):
            hallado = self.buscar(v[1], attr, solo_bases=k == "super", instancia=k != "clase")
            if hallado is None:
                return [], True
            return hallado
        if k == "ext":
            return [("ext", f"{v[1]}.{attr}")], False
        if k == "senal":
            if attr == "emit":
                return [("emit", v[1])], False
            if attr == "connect":
                return [("connect", v[1])], False
            return [], True
        return [], True

    def buscar(self, c: _ClasePy, attr: str, solo_bases: bool = False, instancia: bool = True,
               vistos: set | None = None) -> tuple[list, bool] | None:
        """Un miembro de la clase o, si no, de sus bases del proyecto (de izquierda a derecha)."""
        vistos = vistos if vistos is not None else set()
        if id(c) in vistos:
            return None
        vistos.add(id(c))
        if not solo_bases:
            if attr in c.metodos:
                pid = c.metodos[attr]
                if instancia and pid in self.getters and attr not in c.props:
                    return self._retorno(pid)
                return [("func", pid)], False
            if attr in c.senales:
                return [("senal", c.senales[attr])], False
            if attr in c.props:
                return [("prop", c.props[attr])], False
            if attr in c.attrs:
                return self._valor_attr(c, attr)
        externa = False
        for b in c.nodo.bases:
            vals, _ = self.eval(b, self.ctx_mod(c.mod))
            for v in vals:
                if v[0] == "clase":
                    r = self.buscar(v[1], attr, False, instancia, vistos)
                    if r is not None:
                        return r
                elif v[0] == "ext":
                    externa = True
        if externa:
            nombre_base = next((_punteado(b) for b in c.nodo.bases if _punteado(b)), "")
            vals, _ = self.eval(c.nodo.bases[0], self.ctx_mod(c.mod)) if c.nodo.bases else ([], True)
            base = next((v[1] for v in vals if v[0] == "ext"), nombre_base)
            return [("ext", f"{base}.{attr}")], False
        return None

    def _valor_attr(self, c: _ClasePy, attr: str) -> tuple[list, bool]:
        out, dudoso, anotadas = [], False, []
        for expr, fn, anotada in c.attrs[attr]:
            ctx = self.ctx_fn(fn, c.mod) if fn is not None else self.ctx_clase(c)
            if anotada:
                anotadas.append((expr, ctx))
        if anotadas:
            for expr, ctx in anotadas:
                a, d = self.anotacion(expr, ctx.mod)
                out += a
                dudoso = dudoso or d
            return _sin_repetir(out), dudoso
        for expr, fn, _ in c.attrs[attr]:
            ctx = self.ctx_fn(fn, c.mod) if fn is not None else self.ctx_clase(c)
            a, d = self.eval(expr, ctx)
            out += a
            dudoso = dudoso or d
        return _sin_repetir(out), dudoso

    def _retorno(self, pid: str) -> tuple[list, bool]:
        if pid not in self._retornos:
            return [], True
        expr, mod = self._retornos[pid]
        return self.anotacion(expr, mod)

    def anotacion(self, e: ast.expr, mod: _ModPy) -> tuple[list, bool]:
        """Lo que declara una anotación: instancias de esa clase (`X | None` y `Optional[X]` también)."""
        if isinstance(e, ast.Constant) and isinstance(e.value, str):
            try:
                e = ast.parse(e.value, mode="eval").body
            except SyntaxError:
                return [], True
        if isinstance(e, ast.Constant) and e.value is None:
            return [], False
        if isinstance(e, ast.BinOp) and isinstance(e.op, ast.BitOr):
            a, da = self.anotacion(e.left, mod)
            b, db = self.anotacion(e.right, mod)
            return a + b, da or db
        if isinstance(e, ast.Subscript) and _punteado(e.value) in ("Optional", "typing.Optional"):
            return self.anotacion(e.slice, mod)
        if isinstance(e, ast.Subscript):
            # `dict[str, int]`, `list[Paso]`, `Sequence[X]`: el contenedor, no lo de dentro.
            return self.anotacion(e.value, mod)
        if isinstance(e, (ast.Name, ast.Attribute)):
            vals, d = self.eval(e, self.ctx_mod(mod))
            out = []
            for v in vals:
                if v[0] == "clase":
                    out.append(("inst", v[1]))
                elif v[0] == "ext":
                    out.append(v)
            return out, d or not out
        return [], True

    def _valor_de_llamada(self, e: ast.Call, ctx: _Ctx) -> tuple[list, bool]:
        vals, dudoso = self.eval(e.func, ctx)
        out = []
        for v in vals:
            if v[0] == "clase":
                out.append(("inst", v[1]))
            elif v[0] == "func":
                a, d = self._retorno(v[1])
                out += a
                dudoso = dudoso or d
            elif v[0] == "ext":
                d = v[1]
                if d in ("importlib.import_module", "__import__"):
                    m = self._modulo_literal(e, ctx)
                    if m is None:
                        dudoso = True
                    else:
                        out.append(m)
                elif d == "super":
                    if ctx.clase is not None:
                        out.append(("super", ctx.clase))
                    else:
                        c = ctx
                        while c is not None and c.clase is None:
                            c = c.padre
                        if c is not None:
                            out.append(("super", c.clase))
                        else:
                            dudoso = True
                else:
                    out.append(("ext", d))
            else:
                dudoso = True
        return _sin_repetir(out), dudoso

    def _modulo_literal(self, e: ast.Call, ctx: _Ctx):
        if not e.args or not isinstance(e.args[0], ast.Constant) or not isinstance(e.args[0].value, str):
            return None
        nombre = e.args[0].value
        destino = self.p.resolver_import(nombre, ctx.mod.archivo, ".py")
        return ("mod", destino[0]) if len(destino) == 1 else ("ext", nombre)

    # ── fase 2: las llamadas de cada cuerpo ─────────────────────────────────
    def recorrer(self) -> None:
        for mod in self.mods.values():
            _Visita(self, self.ctx_mod(mod), mod.archivo).cuerpo(mod.arbol.body)
        self._sobrescrituras()
        for valor, c, pid in self._propiedades:
            fget = valor.args[1] if len(valor.args) > 1 else next(
                (k.value for k in valor.keywords if k.arg == "fget"), None)
            if fget is not None:
                vals, _ = self.eval(fget, self.ctx_clase(c))
                for v in vals:
                    if v[0] == "func":
                        self.g.llamar(pid, v[1], c.archivo, valor.lineno, "llamada",
                                      c.mod.texto.renglon(valor.lineno))

    def _sobrescrituras(self) -> None:
        """Un método abstracto sólo puede acabar en las subclases que lo escriben: el salto va a cada una.

        `command.run(ctx)` llega a `Command.run`, que es `...`; lo que de verdad corre es el `run` de
        cada `class X(Command)` del proyecto."""
        for c in self._todas:
            for nombre, pid in c.metodos.items():
                for base in self._bases_proyecto(c):
                    hallado = self.buscar(base, nombre, instancia=False)
                    if hallado is None:
                        continue
                    for v in hallado[0]:
                        if v[0] == "func" and v[1] in self.abstractos and v[1] != pid:
                            paso = self.g.pasos[pid]
                            self.g.llamar(v[1], pid, c.archivo, paso.linea, "llamada", paso.prueba)

    def _bases_proyecto(self, c: _ClasePy) -> list[_ClasePy]:
        out = []
        for b in c.nodo.bases:
            vals, _ = self.eval(b, self.ctx_mod(c.mod))
            out += [v[1] for v in vals if v[0] == "clase" and v[1] is not c]
        return out

    def clase(self, nodo: ast.ClassDef, mod: _ModPy, origen: str) -> None:
        c = self._clase_de_nodo.get(id(nodo))
        if c is None:
            return
        # El cuerpo de la clase corre al importar (en el paso de quien la define); sus métodos, al llamarlos.
        _Visita(self, self.ctx_clase(c), origen).cuerpo(nodo.body)

    def funcion(self, fn, mod: _ModPy, padre: _Ctx | None) -> None:
        pid = self._id_de_nodo.get(id(fn))
        if pid is None:
            return
        ctx = self.ctx_fn(fn, mod, padre)
        _Visita(self, ctx, pid).cuerpo(fn.body)

    def llamada(self, call: ast.Call, ctx: _Ctx, origen: str) -> None:
        mod, f = ctx.mod, call.func
        nombre = _nombre_llamado(f)
        linea = call.lineno
        literal = mod.texto.renglon(linea)
        if isinstance(f, ast.Attribute) and nombre == "connect" and call.args and _parece_ranura(call.args[0]):
            # `x.señal.connect(ranura)`; `sqlite3.connect("a.db")` o `sock.connect(addr)` no lo son:
            # o la señal es del proyecto, o la ranura es algo que se puede llamar.
            vals, _ = self.eval(f.value, ctx)
            if any(v[0] == "senal" for v in vals) or isinstance(f.value, ast.Attribute) and (
                    isinstance(call.args[0], ast.Lambda) or self._ranura(call.args[0], ctx, mirar=True)[0]):
                self._conectar(call, ctx, origen)
                return
        if nombre == "setContextProperty" and len(call.args) >= 2 and _cadena(call.args[0]):
            vals, dudoso = self.eval(call.args[1], ctx)
            self.p.contexto(mod.archivo, origen, call.args[0].value,
                            [(self, v[1]) for v in vals if v[0] == "inst"], dudoso)
        elif nombre == "setInitialProperties" and call.args and isinstance(call.args[0], ast.Dict):
            for k, v in zip(call.args[0].keys, call.args[0].values):
                if _cadena(k):
                    vals, dudoso = self.eval(v, ctx)
                    self.p.contexto(mod.archivo, origen, k.value,
                                    [(self, x[1]) for x in vals if x[0] == "inst"], dudoso)
        elif nombre.startswith("qmlRegister"):
            cadenas = [a.value for a in call.args if _cadena(a)]
            if cadenas:
                clases = []
                for a in call.args:
                    vals, _ = self.eval(a, ctx)
                    clases += [(self, v[1]) for v in vals if v[0] in ("clase", "inst")]
                if clases:
                    self.p.tipos_qml.setdefault(cadenas[-1], []).extend(clases)
        vals, dudoso = self.eval(f, ctx)
        hecho = False
        for v in vals:
            if v[0] == "func":
                self.g.llamar(origen, v[1], mod.archivo, linea, "llamada", literal)
                hecho = True
            elif v[0] == "clase":
                hallado = self.buscar(v[1], "__init__", instancia=False)
                destino = next((x[1] for x in (hallado or ([], False))[0] if x[0] == "func"), v[1].id)
                self.g.llamar(origen, destino, mod.archivo, linea, "llamada", literal)
                hecho = True
            elif v[0] == "emit":
                self.g.llamar(origen, v[1], mod.archivo, linea, "senal_slot", literal)
                hecho = True
            elif v[0] == "ext":
                hecho = self._especial(v[1], call, ctx, origen) or hecho
        if (dudoso or not vals) and not hecho and (nombre in self.g.nombres or self._receptor_propio(f, ctx)):
            self.g.no_resuelta(origen, _texto_corto(f), mod.archivo, linea, "llamada", literal)
        elif dudoso and hecho and nombre in self.g.nombres and any(v[0] == "func" for v in vals):
            # Una rama escrita y otra que no se puede leer: las dos cosas son verdad.
            self.g.no_resuelta(origen, _texto_corto(f), mod.archivo, linea, "llamada", literal)

    def _receptor_propio(self, f: ast.expr, ctx: _Ctx) -> bool:
        """`self.fn(…)` o `modulo.algo(…)` sobre algo del proyecto: el salto existe aunque su destino no se lea."""
        if not isinstance(f, ast.Attribute):
            return False
        vals, _ = self.eval(f.value, ctx)
        return any(v[0] in ("inst", "clase", "mod") for v in vals)

    def _conectar(self, call: ast.Call, ctx: _Ctx, origen: str) -> None:
        mod = ctx.mod
        linea = call.lineno
        literal = mod.texto.renglon(linea)
        señal_expr = call.func.value
        vals, dudoso = self.eval(señal_expr, ctx)
        señales = [v[1] for v in vals if v[0] == "senal"]
        if not señales:
            texto = _texto_corto(señal_expr, 50)
            sid = self.g.paso(f"{mod.archivo}::señal:{texto}", mod.archivo, texto, linea, linea, "senal", literal)
            señales = [sid]
        ranura = call.args[0]
        destinos, dudoso_r = self._ranura(ranura, ctx)
        for sid in señales:
            self.g.llamar(origen, sid, mod.archivo, linea, "senal_slot", literal)
            for d in destinos:
                self.g.llamar(sid, d, mod.archivo, linea, "senal_slot", literal)
            if dudoso_r or not destinos:
                self.g.no_resuelta(sid, _texto_corto(ranura, 50), mod.archivo, linea, "senal_slot", literal)

    def _ranura(self, e: ast.expr, ctx: _Ctx, mirar: bool = False) -> tuple[list[str], bool]:
        if isinstance(e, ast.Lambda):
            if not mirar:
                self._saltar.add(id(e))
            destinos, dudoso = [], False
            for sub in ast.walk(e.body):
                if isinstance(sub, ast.Call):
                    vals, d = self.eval(sub.func, ctx)
                    destinos += [v[1] for v in vals if v[0] in ("func", "senal", "emit")]
                    dudoso = dudoso or (d and _nombre_llamado(sub.func) in self.g.nombres)
            return _sin_repetir(destinos), dudoso
        if isinstance(e, ast.Call) and _punteado(e.func) in ("partial", "functools.partial") and e.args:
            return self._ranura(e.args[0], ctx, mirar)
        vals, dudoso = self.eval(e, ctx)
        destinos = [v[1] for v in vals if v[0] in ("func", "senal")]
        if mirar and not destinos and isinstance(e, ast.Attribute) and isinstance(e.value, ast.Name) \
                and e.value.id == ctx_yo(ctx):
            # `self._algo` que no se encuentra sigue pareciendo una ranura (heredada de Qt).
            return ["?"], True
        return destinos, dudoso or len(destinos) < len(vals)

    def _especial(self, d: str, call: ast.Call, ctx: _Ctx, origen: str) -> bool:
        """Procesos, tuberías, datos y red: la pieza suelta que deja la llamada."""
        if d in ("importlib.import_module", "__import__"):
            m = self._modulo_literal(call, ctx)
            if m is not None and m[0] == "mod":
                self.g.llamar(origen, m[1], ctx.mod.archivo, call.lineno, "import",
                              ctx.mod.texto.renglon(call.lineno))
                return True
            return False
        if d == "open":
            tipo, clase = "datos", "datos"
        elif d.rsplit(".", 1)[-1] not in _ULTIMOS_PY:
            return False
        elif _contiene(PROCESO_PY, d):
            tipo, clase = "proceso", "proceso"
        elif _contiene(IPC_SERVIDOR_PY, d) or _contiene(IPC_CLIENTE_PY, d):
            tipo, clase = "ipc", "ipc"
        elif _contiene(DATOS_PY, d):
            tipo, clase = "datos", "datos"
        elif _contiene(EXTERNO_PY, d):
            tipo, clase = "externo", "datos"
        else:
            return False
        mod, linea = ctx.mod, call.lineno
        literal = mod.texto.renglon(linea)
        cadenas = [n.value for a in list(call.args) + [k.value for k in call.keywords]
                   for n in ast.walk(a) if _cadena(n)]
        corto = ".".join(d.split(".")[-2:])
        detalle = cadenas[0] if cadenas else ", ".join(_texto_corto(a, 30) for a in call.args[:2])
        pid = self.g.paso(f"{mod.archivo}::{tipo}@L{linea}", mod.archivo, f"{corto}({detalle})"[:90],
                          linea, call.end_lineno or linea, tipo, literal)
        self.g.llamar(origen, pid, mod.archivo, linea, clase, literal)
        if tipo == "proceso":
            self._lanzado(pid, cadenas, mod, linea, literal)
        elif tipo == "ipc" and cadenas:
            papel = "servidor" if _contiene(IPC_SERVIDOR_PY, d) else "cliente"
            self.p.ipc.append((cadenas[0], papel, pid))
        return True

    def _lanzado(self, pid: str, cadenas: list[str], mod: _ModPy, linea: int, literal: str) -> None:
        """Si el proceso nombra por literal un archivo del proyecto, la flecha llega a él."""
        for i, s in enumerate(cadenas):
            if s == "-m" and i + 1 < len(cadenas):
                destino = self.p.resolver_import(cadenas[i + 1], mod.archivo, ".py")
            else:
                destino = self.p.archivo_literal(s, mod.archivo, (".py", ".pyw"))
            if len(destino) == 1:
                self.g.llamar(pid, destino[0], mod.archivo, linea, "proceso", literal)


class _Visita(ast.NodeVisitor):
    """Recorre un cuerpo apuntando cada llamada en su paso, sin bajar a las funciones de dentro."""

    def __init__(self, py: _Python, ctx: _Ctx, origen: str):
        self.py, self.ctx, self.origen = py, ctx, origen

    def cuerpo(self, sentencias) -> None:
        for s in sentencias:
            self.visit(s)

    # `visit` y `generic_visit` de `ast.NodeVisitor`, en el mismo orden, con el método de cada tipo
    # apuntado una vez: buscarlo por nombre en cada nodo era la mitad de leer chimera.
    def visit(self, nodo) -> None:
        tipo = type(nodo)
        (_VISITA.get(tipo) or _visitador(tipo))(self, nodo)

    def generic_visit(self, nodo) -> None:
        for campo in nodo._fields:
            valor = getattr(nodo, campo, None)
            if isinstance(valor, list):
                for x in valor:
                    if isinstance(x, ast.AST):
                        tipo = type(x)
                        (_VISITA.get(tipo) or _visitador(tipo))(self, x)
            elif isinstance(valor, ast.AST):
                tipo = type(valor)
                (_VISITA.get(tipo) or _visitador(tipo))(self, valor)

    def visit_FunctionDef(self, nodo) -> None:
        for d in nodo.decorator_list:
            self.visit(d)
        self.py.funcion(nodo, self.ctx.mod, self.ctx if self.ctx.tipo == "fn" else None)

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ClassDef(self, nodo) -> None:
        for b in nodo.bases:
            self.visit(b)
        self.py.clase(nodo, self.ctx.mod, self.origen)

    def visit_Lambda(self, nodo) -> None:
        if id(nodo) not in self.py._saltar:
            self.generic_visit(nodo)

    def visit_Call(self, nodo: ast.Call) -> None:
        self.py.llamada(nodo, self.ctx, self.origen)
        self.generic_visit(nodo)

    def visit_Attribute(self, nodo: ast.Attribute) -> None:
        # Leer una `@property` o `@cached_property` ejecuta su función.
        if nodo.attr in self.py.nombres_getter and isinstance(nodo.ctx, ast.Load):
            vals, _ = self.py.eval(nodo.value, self.ctx)
            for v in vals:
                if v[0] in ("inst", "clase"):
                    pid = v[1].metodos.get(nodo.attr)
                    if pid is None:
                        r = self.py.buscar(v[1], nodo.attr, instancia=False)
                        pid = next((x[1] for x in (r or ([], False))[0] if x[0] in ("func", "prop")), None)
                    if pid in self.py.getters:
                        self.py.g.llamar(self.origen, pid, self.ctx.mod.archivo, nodo.lineno, "llamada",
                                         self.ctx.mod.texto.renglon(nodo.lineno))
        self.generic_visit(nodo)

    def visit_Import(self, nodo) -> None:
        mod = self.ctx.mod
        for a in nodo.names:
            for destino in self.py.p.resolver_import(a.name, mod.archivo, ".py")[:1]:
                self.py.g.llamar(self.origen, destino, mod.archivo, nodo.lineno, "import",
                                 mod.texto.renglon(nodo.lineno))

    def visit_ImportFrom(self, nodo) -> None:
        mod = self.ctx.mod
        destinos = set()
        for a in nodo.names:
            opciones = mod.imports.get(a.asname or a.name, [])
            for o in opciones:
                if o[0] in ("mod", "sym", "desde"):
                    destinos.add(o[1])
                if o[0] == "desde":
                    vals, _ = self.py._de_imports([o])
                    destinos.update(v[1] for v in vals if v[0] == "mod")
        if any(a.name == "*" for a in nodo.names):
            destinos.update(mod.estrella)
        for d in sorted(destinos):
            self.py.g.llamar(self.origen, d, mod.archivo, nodo.lineno, "import", mod.texto.renglon(nodo.lineno))

    def visit_Constant(self, nodo: ast.Constant) -> None:
        if isinstance(nodo.value, str) and nodo.value.lower().endswith(".qml") and len(nodo.value) < 300 \
                and not any(ch.isspace() for ch in nodo.value):
            mod = self.ctx.mod
            self.py.p.qml_literales.append((self.origen, mod.archivo, nodo.lineno, nodo.value,
                                            mod.texto.renglon(nodo.lineno)))


#: Lo que `_Visita` hace con cada tipo de nodo.  Un nombre suelto (`x`, con su `Load`) o un operador no
#: pueden llevar dentro nada que apuntar: ni se baja a ellos.
_VISITA: dict[type, object] = {}
_HOJAS = (ast.Name, ast.expr_context, ast.operator, ast.unaryop, ast.cmpop, ast.boolop)


def _nada(_visita, _nodo) -> None:
    pass


def _visitador(tipo: type):
    f = getattr(_Visita, "visit_" + tipo.__name__, None)
    if f is None:
        f = _nada if issubclass(tipo, _HOJAS) else _Visita.generic_visit
    _VISITA[tipo] = f
    return f


def _es_abstracto(fn) -> bool:
    if any((_punteado(d) or "").endswith("abstractmethod") for d in fn.decorator_list):
        return True
    cuerpo = list(fn.body)
    if cuerpo and isinstance(cuerpo[0], ast.Expr) and isinstance(cuerpo[0].value, ast.Constant) \
            and isinstance(cuerpo[0].value.value, str):
        cuerpo = cuerpo[1:]
    if len(cuerpo) != 1:
        return False
    s = cuerpo[0]
    if isinstance(s, ast.Pass) or isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant) \
            and s.value.value is Ellipsis:
        return True
    if isinstance(s, ast.Raise) and s.exc is not None:
        objetivo = s.exc.func if isinstance(s.exc, ast.Call) else s.exc
        return _punteado(objetivo) == "NotImplementedError"
    return False


def _es_bloque_main(n: ast.stmt) -> bool:
    if not isinstance(n, ast.If) or not isinstance(n.test, ast.Compare):
        return False
    lados = [n.test.left] + list(n.test.comparators)
    return any(isinstance(x, ast.Name) and x.id == "__name__" for x in lados) and any(
        isinstance(x, ast.Constant) and x.value == "__main__" for x in lados)


def _asignaciones(cuerpo, mod: _ModPy) -> tuple[dict[str, list], dict[str, ast.expr]]:
    """Qué se asigna a cada nombre en un cuerpo (None = algo que no se sabe leer)."""
    locales: dict[str, list] = {}
    anot: dict[str, ast.expr] = {}

    def objetivo(t, valor):
        if isinstance(t, ast.Name):
            locales.setdefault(t.id, []).append(valor)
        elif isinstance(t, (ast.Tuple, ast.List)):
            for elt in t.elts:
                objetivo(elt, None)
        elif isinstance(t, ast.Starred):
            objetivo(t.value, None)

    for n in _hijos(cuerpo):
        if isinstance(n, ast.Assign):
            for t in n.targets:
                objetivo(t, n.value)
        elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name):
            anot[n.target.id] = n.annotation
        elif isinstance(n, ast.AugAssign):
            objetivo(n.target, None)
        elif isinstance(n, (ast.For, ast.AsyncFor)):
            objetivo(n.target, None)
        elif isinstance(n, (ast.With, ast.AsyncWith)):
            for item in n.items:
                if item.optional_vars is not None:
                    objetivo(item.optional_vars, None)
        elif isinstance(n, ast.ExceptHandler) and n.name:
            locales.setdefault(n.name, []).append(None)
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            # Un import dentro de la función ata el nombre: lo lee la tabla de imports del módulo.
            for a in n.names:
                nombre = (a.asname or a.name).split(".")[0]
                locales.pop(nombre, None)
    if mod.morsa:
        for sentencia in _hijos(cuerpo):
            if isinstance(sentencia, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            k = bisect_left(mod.lineas_morsa, sentencia.lineno)
            if sentencia.end_lineno is not None and (k == len(mod.lineas_morsa)
                                                     or mod.lineas_morsa[k] > sentencia.end_lineno):
                continue
            for n in ast.walk(sentencia):
                if isinstance(n, ast.NamedExpr) and isinstance(n.target, ast.Name):
                    locales.setdefault(n.target.id, []).append(n.value)
    return locales, anot


_LITERALES = {ast.JoinedStr: "str", ast.Dict: "dict", ast.DictComp: "dict", ast.List: "list", ast.ListComp: "list",
              ast.Set: "set", ast.SetComp: "set", ast.Tuple: "tuple"}


def ctx_yo(ctx: _Ctx | None) -> str | None:
    """El nombre de `self` en este cuerpo o en la función que lo envuelve."""
    while ctx is not None:
        if ctx.yo:
            return ctx.yo
        ctx = ctx.padre
    return None


def _cadena(n) -> bool:
    return isinstance(n, ast.Constant) and isinstance(n.value, str)


def _parece_ranura(a: ast.expr) -> bool:
    return not isinstance(a, (ast.Constant, ast.JoinedStr, ast.Tuple, ast.List, ast.Dict, ast.BinOp))


def _sin_repetir(vals: list) -> list:
    out, vistos = [], set()
    for v in vals:
        clave = (v[0], id(v[1]) if not isinstance(v[1], str) else v[1])
        if clave not in vistos:
            vistos.add(clave)
            out.append(v)
    return out


# ════════════════════════════════════════════════════════════════════════════
#  C, C++ y la familia de llaves (C#, Java, JS/TS, Go, Rust, Kotlin, Dart, Swift, PHP)
# ════════════════════════════════════════════════════════════════════════════
_CLAVE = frozenset("""if for while switch catch return sizeof alignof decltype typeid static_assert defined do else
new delete throw case foreach using lock fixed unchecked checked synchronized typeof await yield func function fn
fun match when guard elif assert __attribute__ __declspec alignas noexcept requires template static_cast
dynamic_cast const_cast reinterpret_cast super this async constexpr operator co_await co_return co_yield
Q_FOREACH foreach emit Q_EMIT SIGNAL SLOT nameof default void int bool char long short unsigned signed float
double auto var let const struct class enum union namespace public private protected static virtual inline
extern sizeof volatile""".split())
_JS = "JavaScript/TypeScript"
_LENGUAJES_C = frozenset({"C/C++"})
_ENTRADAS_C = {"C/C++": {"main", "wmain", "WinMain", "wWinMain", "_tmain", "_tWinMain", "DllMain"},
               "C#": {"Main"}, "Java/Kotlin": {"main"}, "Go": {"main"}, "Rust": {"main"},
               "Dart": {"main"}, "Swift": set(), "PHP": set(), _JS: set()}
_INTELIGENTES = frozenset({"unique_ptr", "shared_ptr", "weak_ptr", "QPointer", "QSharedPointer",
                           "QScopedPointer", "QWeakPointer", "observer_ptr", "Ptr", "ComPtr"})

PROCESO_C = frozenset(("CreateProcess", "CreateProcessA", "CreateProcessW", "ShellExecute", "ShellExecuteA",
             "ShellExecuteW", "ShellExecuteEx", "ShellExecuteExA", "ShellExecuteExW", "system", "_wsystem",
             "_popen", "popen", "_wpopen", "WinExec", "execv", "execvp", "execl", "execlp", "posix_spawn",
             "QProcess.startDetached", "QProcess.start", "QProcess.execute", "Process.Start", "Runtime.exec",
             "ProcessBuilder.start", "exec.Command", "child_process.spawn", "child_process.exec", "spawn",
             "execFile", "Command.new"))
IPC_SERVIDOR_C = frozenset(("CreateNamedPipe", "CreateNamedPipeA", "CreateNamedPipeW", "ConnectNamedPipe",
                  "QLocalServer.listen", "QTcpServer.listen", "QSharedMemory.create", "QUdpSocket.bind",
                  "NamedPipeServerStream", "net.Listen", "createServer"))
IPC_CLIENTE_C = frozenset(("CallNamedPipe", "CallNamedPipeA", "CallNamedPipeW", "WaitNamedPipe", "WaitNamedPipeA",
                 "WaitNamedPipeW", "QLocalSocket.connectToServer", "QTcpSocket.connectToHost",
                 "QSharedMemory.attach", "NamedPipeClientStream", "net.Dial"))
DATOS_C = frozenset(("sqlite3_open", "sqlite3_open_v2", "sqlite3_open16", "QSqlDatabase.addDatabase",
           "QSqlDatabase.setDatabaseName", "fopen", "_wfopen", "fopen_s", "_wfopen_s", "CreateFile",
           "CreateFileA", "CreateFileW", "QFile.open", "File.ReadAllText", "File.WriteAllText",
           "File.ReadAllLines", "File.WriteAllLines", "File.Open", "fs.readFile", "fs.writeFile",
           "fs.readFileSync", "fs.writeFileSync", "os.Open", "os.Create", "os.ReadFile", "os.WriteFile",
           "File.open", "localStorage.setItem", "localStorage.getItem"))
_DATOS_TIPOS_C = frozenset({"QFile", "QSettings", "ifstream", "ofstream", "fstream", "wifstream", "wofstream",
                            "QSaveFile", "FileStream", "StreamReader", "StreamWriter", "SqliteConnection",
                            "SQLiteConnection"})
EXTERNO_C = frozenset(("QNetworkAccessManager.get", "QNetworkAccessManager.post", "QNetworkAccessManager.put",
             "QNetworkAccessManager.deleteResource", "QNetworkAccessManager.sendCustomRequest",
             "QWebSocket.open", "curl_easy_perform", "WinHttpSendRequest", "InternetOpenUrl",
             "InternetOpenUrlA", "InternetOpenUrlW", "URLDownloadToFile", "URLDownloadToFileA",
             "URLDownloadToFileW", "HttpClient.GetAsync", "HttpClient.PostAsync", "HttpClient.SendAsync",
             "fetch", "axios.get", "axios.post", "http.Get", "http.Post", "reqwest.get"))

#: La última palabra de todo lo que se reconoce: descarta de un vistazo casi todas las llamadas.
_ULTIMOS_C = frozenset(x.rsplit(".", 1)[-1] for x in PROCESO_C | IPC_SERVIDOR_C | IPC_CLIENTE_C | DATOS_C | EXTERNO_C)

_ACCESO = re.compile(r'\b(public|protected|private|internal|signals|Q_SIGNALS|slots|Q_SLOTS)\b'
                     r'(?:\s+(?:slots|Q_SLOTS))?\s*:(?!:)')
_CLASE_KW = re.compile(r'\b(class|struct|union|enum|interface|record|impl|trait|object|protocol|extension)\b')
#: Si ninguna de estas palabras está en el texto, `_CLASE_KW` no puede casar: se mira antes con `in`.
_CLASE_PALABRAS = ("class", "struct", "union", "enum", "interface", "record", "impl", "trait", "object",
                   "protocol", "extension")
_NOMBRE_CLASE = re.compile(r'\s*(?:(?:[A-Z_][A-Z0-9_]*(?:\s*\([^)]*\))?|__declspec\s*\([^)]*\)|'
                           r'alignas\s*\([^)]*\)|\[\[[^\]]*\]\])\s+)*((?:\w+::)*\w+)')
_TOPE_CABECERA = 1500
_COLA_PALABRAS = frozenset({"const", "volatile", "noexcept", "override", "final", "mutable", "constexpr", "try",
                            "&"})
_CAND = re.compile(r'((?:~?\w+\s*::\s*)*~?\w+|operator\s*(?:\(\)|[^\s(]+))\s*\(')
_FLECHA = re.compile(r'(?:^|[\s;,{(])(?:(?:export|const|let|var|static|public|private|protected|readonly|'
                     r'async|override)\s+)*(\w+)\s*(?::[^=;]+)?=\s*(?:async\s+)?(?:\([^()]*\)|\w+)\s*'
                     r'(?::[^=;]+)?=>\s*$')
_FUNC_ASIG = re.compile(r'(\w+)\s*[:=]\s*(?:async\s+)?function\b[^(]*\([^)]*\)\s*$')
_GO_RECEPTOR = re.compile(r'\bfunc\s*\(\s*\w*\s*\*?\s*(\w+)(?:\[[^\]]*\])?\s*\)\s*(\w+)\s*\(')
_RUST_IMPL = re.compile(r'\bimpl(?:\s*<[^>]*>)?\s+(?:[\w:]+(?:<[^>]*>)?\s+for\s+)?([\w:]+)')
#: `a.b->c(`, `Clase::f<T>(`, leído AL REVÉS desde cada `(` sobre el texto dado la vuelta.  Hacia
#: delante era `(?<![\w~])((?:\w+\s*(?:::|->|\.|\?\.)\s*)*)(~?[A-Za-z_]\w*)\s*(?:<…>)?\s*\(` y se
#: probaba en cada letra del archivo; así sólo se prueba en los paréntesis.  Ninguna coincidencia
#: puede contener otro `(`, de modo que cada una sale del suyo; el `(?!~)` y el `(?![\w~])` del final
#: son el `(?<![\w~])` del principio.  Ver `_llamadas_en`.
_LLAMADA_AL_REVES = re.compile(r'\(\s*+(?:>(?:[^<>;{}()]*+>[^<>;{}()]*+<)*+[^<>;{}()]*+<\s*+)?(\w++)(?<=[A-Za-z_])'
                               r'(~?+)(?:\s*+(?:::|>-|\.\??+)\s*+\w++(?!~))*+(?![\w~])')
_EMIT = re.compile(r'\b(?:emit|Q_EMIT)\s+((?:\w+\s*(?:->|\.)\s*)*)(\w+)\s*\(')
_CONNECT = re.compile(r'\b(?:QObject\s*::\s*)?connect\s*\(')
#: `Tipo x`, `Tipo *x`, `const Tipo& x`, `unique_ptr<Tipo> x`.  Sin espacios opcionales seguidos: con la
#: sangría de un archivo grande, `\s*\s\s*` retrocedía en cada renglón (52 s en TradingTuff).
#: Como en `_LLAMADA_C`: primero una letra y luego `(?<![\w:].)`, que es «lo de antes no es [\w:]».
_DECL = re.compile(r'([A-Za-z_](?<![\w:].)\w*+(?:::[A-Za-z_]\w*+)*+)(?:\s*+<\s*+((?:\w+::)*\w+)[^<>;{}()]*+>)?'
                   r'(?:\s*+(?:\*++|&&?+)\s*+|\s++)(?:const\s++)?([A-Za-z_]\w*+)\s*+(?=[;=({,)\[]|$)')
#: `Tipo nombre;`, `Tipo nombre(…)` o `Tipo nombre{…}`: un objeto construido en el sitio.
_OBJETO = re.compile(r'([A-Za-z_](?<![\w:.>&*].)\w*+)[ \t]++([A-Za-z_]\w*+)[ \t]*+(?=[({;])')
_NEW = re.compile(r'(\w(?<!\w.)\w*+)\s*+=\s*+(?:new\s++((?:\w+::)*\w+)'
                  r'|(?:std::)?make_(?:unique|shared)\s*<\s*((?:\w+::)*\w+)|((?:\w+::)*\w+)\s*::\s*create\b)')
_QML_LIT = re.compile(r'["\']((?:qrc:)?[\w/.:-]*\.qml)["\']')
_CTX_C = re.compile(r'setContextProperty\s*\(\s*(?:QStringLiteral\s*\(|QLatin1String\s*\(|u)?\s*"(\w+)"\s*\)?\s*,'
                    r'\s*(?:&\s*)?(new\s+(\w+)|this|[\w.>-]+)')
_REG_C = re.compile(r'qmlRegister\w*\s*<\s*((?:\w+::)*\w+)\s*>\s*\(([^;]*)\)')
_QML_ELEM = re.compile(r'\bQML_(?:NAMED_)?ELEMENT\b(?:\s*\(\s*(\w+)\s*\))?')
_CABECERA_ANTES = re.compile(r'\b(?:function|def|fun|fn|func|signal)\s*$')
#: `_previo` ya quita los espacios del final: `_CABECERA_ANTES` sólo casa si acaba en una de estas.
_CABECERA_FINALES = ("function", "def", "fun", "fn", "func", "signal")
_NUEVO = re.compile(r'\bnew$')
_SEPARADOR = re.compile(r'\s*(?:::|->|\?\.|\.)\s*')
_SEPARADORES = re.compile(r'::|->|\?\.|\.')
_JS_IMPORT = re.compile(r'^\s*import\s+(?:(\w+)\s*,?\s*)?(?:\{([^}]*)\})?\s*(?:\*\s+as\s+(\w+))?\s*from\s*'
                        r'["\']([^"\']+)["\']', re.M)


class _Perezoso:
    """Un diccionario que se calcula la primera vez que alguien pregunta (los tipos de un cuerpo)."""

    __slots__ = ("_f", "_d")

    def __init__(self, f):
        self._f, self._d = f, None

    def _datos(self) -> dict:
        if self._d is None:
            self._d = self._f()
        return self._d

    def __contains__(self, k) -> bool:
        return k in self._datos()

    def __getitem__(self, k):
        return self._datos()[k]


@dataclass(eq=False)
class _FnC:
    id: str
    archivo: str
    lang: str
    nombre: str
    quals: list[str]
    clase_ctx: "_ClaseC | None"
    cuerpo: tuple[int, int]
    cabecera: str
    clase: "_ClaseC | None" = None
    linea: int = 0
    #: Tramos que no cuentan como suyos: las lambdas que se conectan a una señal.
    huecos: list[tuple[int, int]] = field(default_factory=list)


@dataclass(eq=False)
class _ClaseC:
    """Una declaración de clase: la misma clase copiada en otra carpeta es OTRA (`visible` elige)."""
    nombre: str
    archivo: str
    id: str = ""
    linea: int = 0
    bases: list[str] = field(default_factory=list)
    metodos: dict[str, list[str]] = field(default_factory=dict)
    senales: dict[str, str] = field(default_factory=dict)
    miembros: dict[str, str] = field(default_factory=dict)


@dataclass(eq=False)
class _ArchivoC:
    path: str
    lang: str
    texto: _Texto
    limpio: str
    fns: list[_FnC] = field(default_factory=list)
    arriba: list[tuple[int, int]] = field(default_factory=list)
    js_imports: dict[str, tuple[str, str]] = field(default_factory=dict)
    #: Lo leído de cada tramo del texto (`_LecturaC.memo`).
    memo: dict = field(default_factory=dict)


@dataclass
class _PlanC:
    """Lo que `_escanear` saca de un archivo: eventos de clase en orden, funciones y código suelto."""
    eventos: list
    fns: list
    arriba: list


@dataclass
class _LecturaC:
    """Todo lo que sale SÓLO del texto de un archivo de llaves; va a la caché por archivo.

    Se guarda por contenido (lenguaje + huella del texto): un archivo que no cambió no se vuelve a
    limpiar, escanear ni pasar por las expresiones de sus cuerpos, aunque haya cambiado otro."""
    limpio: str
    plan: _PlanC | None = None
    #: (qué, desde, hasta) → resultado: llamadas candidatas, tipos locales y objetos de cada cuerpo.
    memo: dict = field(default_factory=dict)
    #: Vueltas seguidas sin que la use ningún archivo (`construir`).
    edad: int = 0

    # El texto limpio es casi todo espacios: comprimido ocupa la quinta parte (y se comprime una vez).
    def __getstate__(self) -> tuple:
        comprimido = self.__dict__.get("_comprimido")
        if comprimido is None:
            comprimido = zlib.compress(self.limpio.encode("utf-8", "surrogatepass"), 1)
            self.__dict__["_comprimido"] = comprimido
        return comprimido, self.plan, self.memo, self.edad

    def __setstate__(self, estado: tuple) -> None:
        comprimido, self.plan, self.memo, self.edad = estado
        self.limpio = zlib.decompress(comprimido).decode("utf-8", "surrogatepass")
        self._comprimido = comprimido


class _Llaves:
    def __init__(self, p: _Proyecto):
        self.p, self.g = p, p.g
        self.archivos: dict[str, _ArchivoC] = {}
        self.clases: dict[str, list[_ClaseC]] = {}
        self._decl: dict[tuple[str, str], _ClaseC] = {}
        self._visible: dict[tuple[str, str], _ClaseC | None] = {}
        self.libres: dict[str, list[tuple[str, str, tuple[str, ...]]]] = {}
        self.por_archivo_libres: dict[str, dict[str, str]] = {}
        self._cierre: dict[str, frozenset[str]] = {}
        self._raices_cierre: dict[str, frozenset[str]] = {}
        self._incluye: dict[str, set[str]] | None = None

    # ── fase 1 ──────────────────────────────────────────────────────────────
    def leer(self, f) -> None:
        spec = language_of(f.ext)
        t = self.p.texto(f.path)
        if spec is None or t is None:
            return
        lectura = self.p.lectura(spec.name, t.texto, lambda: _LecturaC(_en_blanco(spec, t.texto)))
        a = _ArchivoC(f.path, spec.name, t, lectura.limpio, memo=lectura.memo)
        self.archivos[f.path] = a
        if lectura.plan is None:
            lectura.plan = self._escanear(a)
        self._aplicar(a, lectura.plan)
        if spec.name == _JS:
            self._imports_js(a)

    def _escanear(self, a: _ArchivoC) -> _PlanC:
        """Clases, funciones y miembros de un archivo, sin tocar nada de fuera: sólo depende del texto."""
        plan = _PlanC([], [], [])
        texto, cpp = a.limpio, a.lang in _LENGUAJES_C
        pila: list[dict] = []
        trozo, en_func = 0, 0
        inicio_func = 0
        for m in re.finditer(r"[{};]", texto):
            c, pos = m.group(), m.start()
            if en_func:
                if c == "{":
                    pila.append({"k": "otro"})
                elif c == "}" and pila:
                    marco = pila.pop()
                    if marco["k"] == "func":
                        en_func -= 1
                        marco["fn"][7] = pos
                        if not en_func:
                            plan.arriba.append((inicio_func, pos + 1))
                            trozo = pos + 1
                continue
            arriba = pila[-1] if pila else None
            if c == ";":
                if arriba is not None and arriba["k"] == "clase":
                    self._miembro(plan, arriba, texto[max(trozo, pos - _TOPE_CABECERA):pos],
                                  max(trozo, pos - _TOPE_CABECERA))
                trozo = pos + 1
                continue
            if c == "}":
                marco = pila.pop() if pila else {"k": "otro"}
                if marco["k"] != "otro":
                    trozo = pos + 1
                continue
            if arriba is not None and arriba["k"] == "otro":
                # Dentro de una tabla o de un cuerpo que no se reconoció no nace ninguna función.
                pila.append({"k": "otro"})
                continue
            # Ninguna cabecera mide más que esto: sin tope, una tabla de miles de `{…},` se releía entera
            # en cada llave (I18nDiccionario.hpp de TradingTuff, 12 000 líneas, no terminaba).
            desde = max(trozo, pos - _TOPE_CABECERA)
            cabecera = texto[desde:pos]
            resto = self._etiquetas(arriba, cabecera)
            marco = self._clasificar(plan, a, resto, pila, cpp, desde + (len(cabecera) - len(resto)))
            pila.append(marco)
            if marco["k"] == "func":
                en_func += 1
                inicio_func = trozo
                marco["fn"][6] = marco["fn"][7] = pos + 1
            elif marco["k"] != "otro":
                trozo = pos + 1
        return plan

    def _aplicar(self, a: _ArchivoC, plan: _PlanC) -> None:
        """Lo escaneado, a los registros del proyecto y en el mismo orden en que se encontró."""
        for ev in plan.eventos:
            if ev[0] == "clase":
                _, nombre, bases, pos, simbolo = ev
                clave = (a.path, nombre)
                c = self._decl.get(clave)
                if c is None:
                    linea = a.texto.linea(pos)
                    c = _ClaseC(nombre, a.path, f"{a.path}::{simbolo}", linea)
                    self._decl[clave] = c
                    self.clases.setdefault(nombre, []).append(c)
                    self.g.paso(c.id, a.path, simbolo, linea, linea, "funcion", a.texto.renglon(linea))
                for b in bases:
                    if b not in c.bases and b != nombre:
                        c.bases.append(b)
                continue
            c = self._decl[(a.path, ev[1])]
            if ev[0] == "qml":
                self.p.tipos_qml.setdefault(ev[2], []).append((self, c))
            elif ev[0] == "senal":
                linea = a.texto.linea(ev[3])
                sid = f"{a.path}::{c.nombre}.{ev[2]}"
                c.senales.setdefault(ev[2], self.g.paso(sid, a.path, f"{c.nombre}.{ev[2]}", linea, linea, "senal",
                                                        a.texto.renglon(linea)))
            else:
                c.miembros.setdefault(ev[2], ev[3])
        for nombre, quals, clase, desde, hasta, pos, i, j in plan.fns:
            ctx = self._decl[(a.path, clase)] if clase is not None else None
            a.fns.append(_FnC("", a.path, a.lang, nombre, list(quals), ctx, (i, j), a.limpio[desde:hasta],
                              linea=a.texto.linea(pos)))
        a.arriba = list(plan.arriba)

    def _etiquetas(self, arriba, cabecera: str) -> str:
        """Quita `public:`/`signals:` del principio y apunta en qué sección de la clase se está."""
        ultimo = None
        for m in _ACCESO.finditer(cabecera):
            ultimo = m
        if ultimo is None:
            return cabecera
        if arriba is not None and arriba["k"] == "clase":
            arriba["seccion"] = "senales" if "ignal" in ultimo.group(0) or "SIGNAL" in ultimo.group(0) else ""
        return cabecera[ultimo.end():]

    def _clasificar(self, plan: _PlanC, a: _ArchivoC, texto: str, pila, cpp: bool, desplazado: int) -> dict:
        llano = texto.strip()
        # `llano` no tiene espacios al final: sin la palabra (o sin acabar en ella) la expresión no casa.
        if "namespace" in llano and re.search(r'\bnamespace\b(?:\s+[\w:.]+)?\s*$', llano) or \
                llano.endswith("extern") and re.search(r'\bextern\s*$', llano):
            nombre = re.search(r'namespace\s+([\w:.]+)', llano)
            return {"k": "ns", "nombre": nombre.group(1) if nombre else ""}
        if a.lang == "Rust":
            m = _RUST_IMPL.search(llano)
            if m and not re.search(r'\bfn\b', llano):
                return self._abrir_clase(plan, m.group(1).split("::")[-1], [], desplazado, pila)
        kws = list(_CLASE_KW.finditer(texto)) if any(k in texto for k in _CLASE_PALABRAS) else ()
        if kws:
            kw = kws[-1]
            antes = texto[:kw.start()].rstrip()
            if kw.group(1) == "enum" or antes.endswith("enum"):
                return {"k": "otro"}
            nm = _NOMBRE_CLASE.match(texto, kw.end())
            if nm:
                nombre = nm.group(1).split("::")[-1]
                cola = texto[nm.end():]
                ok = re.fullmatch(r'\s*(?:final\s*)?(?::([\s\S]*))?', cola) if cpp else \
                    (";" not in cola and not re.search(r'(?<![=!<>-])=(?![=>])', cola))
                if ok and nombre not in _CLAVE:
                    return self._abrir_clase(plan, nombre, _bases(cola), desplazado + kw.start(), pila)
        if a.lang == "Go":
            m = _GO_RECEPTOR.search(texto)
            if m:
                return self._abrir_fn(plan, m.group(2), [m.group(1)], None, texto, desplazado,
                                      desplazado + m.start(2))
        if a.lang == _JS:
            m = _FLECHA.search(texto) or _FUNC_ASIG.search(texto)
            if m:
                return self._abrir_fn(plan, m.group(1), [], self._clase_de(pila), texto, desplazado,
                                      desplazado + m.start(1))
        cab = _cabecera(texto, cpp)
        if cab is not None:
            nombre, inicio = cab
            partes = [x for x in re.split(r'\s*::\s*', nombre.replace(" ", "")) if x]
            return self._abrir_fn(plan, partes[-1], partes[:-1], self._clase_de(pila), texto, desplazado,
                                  desplazado + inicio)
        return {"k": "otro"}

    @staticmethod
    def _clase_de(pila) -> str | None:
        for marco in reversed(pila):
            if marco["k"] == "clase":
                return marco["clase"]
        return None

    # Mientras se escanea, una clase es su nombre: en un archivo, dos con el mismo son la misma (`_decl`).
    @staticmethod
    def _abrir_clase(plan: _PlanC, nombre: str, bases: list[str], pos: int, pila) -> dict:
        cadena = [m["clase"] for m in pila if m["k"] == "clase"] + [nombre]
        plan.eventos.append(("clase", nombre, tuple(bases), pos, ".".join(cadena)))
        return {"k": "clase", "clase": nombre, "seccion": ""}

    @staticmethod
    def _abrir_fn(plan: _PlanC, nombre: str, quals: list[str], clase_ctx: str | None, cabecera: str, desde: int,
                  pos: int) -> dict:
        # [nombre, quals, clase, cabecera (desde, hasta), pos, cuerpo (desde, hasta)]
        fn = [nombre, tuple(quals), clase_ctx, desde, desde + len(cabecera), pos, 0, 0]
        plan.fns.append(fn)
        return {"k": "func", "fn": fn}

    def _miembro(self, plan: _PlanC, marco: dict, decl: str, base: int) -> None:
        """Una declaración `;` dentro de una clase: una señal Qt, un miembro con su tipo o QML_ELEMENT."""
        clase: str = marco["clase"]
        for m in _QML_ELEM.finditer(decl):
            plan.eventos.append(("qml", clase, m.group(1) or clase))
        completo, decl = decl, self._etiquetas(marco, decl)
        if marco.get("seccion") == "senales":
            m = re.search(r'(\w+)\s*\([^()]*\)\s*(?:const\s*)?\s*$', completo)
            if m:
                plan.eventos.append(("senal", clase, m.group(1), base + m.start(1)))
            return
        if "(" in decl and "=" not in decl and "<" not in decl:
            return
        m = None
        for m in _DECL.finditer(decl):
            pass
        if m is not None and m.group(3) and m.group(1) not in _CLAVE:
            tipo = (m.group(2) if m.group(1).split("::")[-1] in _INTELIGENTES and m.group(2) else m.group(1))
            plan.eventos.append(("miembro", clase, m.group(3), tipo.split("::")[-1]))

    def _imports_js(self, a: _ArchivoC) -> None:
        for m in _JS_IMPORT.finditer(a.texto.texto):
            destino = self.p.resolver_import(m.group(4), a.path, ".js" if a.path.endswith("js") else ".ts")
            if len(destino) != 1:
                continue
            if m.group(1):
                a.js_imports[m.group(1)] = (destino[0], "default")
            if m.group(3):
                a.js_imports[m.group(3)] = (destino[0], "*")
            for nombre in (m.group(2) or "").split(","):
                partes = nombre.strip().split(" as ")
                if partes[0].strip():
                    a.js_imports[partes[-1].strip()] = (destino[0], partes[0].strip())

    # ── qué clase ve un archivo con un nombre ───────────────────────────────
    def _incluidos(self, path: str) -> frozenset[str]:
        """Lo que `path` incluye, directa o indirectamente (flechas seguras del índice)."""
        if path not in self._cierre:
            if self._incluye is None:
                from ..model import EdgeKind
                self._incluye = {}
                for e in self.p.view.repo.edges((EdgeKind.INCLUDE,)):
                    if e.resolved and e.seguro:
                        self._incluye.setdefault(e.src, set()).add(e.dst)
            vistos, pila = set(), [path]
            while pila and len(vistos) < 4000:
                x = pila.pop()
                for d in self._incluye.get(x, ()):
                    if d not in vistos:
                        vistos.add(d)
                        pila.append(d)
            self._cierre[path] = frozenset(vistos)
            self._raices_cierre[path] = frozenset(x.rsplit(".", 1)[0] for x in vistos)
        return self._cierre[path]

    def visible(self, desde: str, nombre: str | None) -> _ClaseC | None:
        """La clase `nombre` tal como la ve `desde`: como el compilador, la de una cabecera que incluye.

        TradingTuff guarda una copia entera del proyecto en una carpeta oculta: juntar las clases
        por nombre daba dos `BinanceWS` y ningún método resolvía."""
        if not nombre:
            return None
        candidatas = self.clases.get(nombre)
        if not candidatas:
            return None
        if len(candidatas) == 1:
            return candidatas[0]
        clave = (desde, nombre)
        if clave not in self._visible:
            propias = [c for c in candidatas if c.archivo == desde]
            if len(propias) == 1:
                elegida = propias[0]
            else:
                incluidos = self._incluidos(desde)
                vistas = [c for c in candidatas if c.archivo in incluidos]
                elegida = vistas[0] if len(vistas) == 1 else None
            self._visible[clave] = elegida
        return self._visible[clave]

    def _bases_de(self, c: _ClaseC) -> list[_ClaseC]:
        return [b for b in (self.visible(c.archivo, x) for x in c.bases) if b is not None and b is not c]

    # ── entre las dos fases: a qué clase pertenece cada función ─────────────
    def repartir(self) -> None:
        for a in self.archivos.values():
            for fn in a.fns:
                fn.clase = fn.clase_ctx or (self.visible(a.path, fn.quals[-1]) if fn.quals else None)
                if fn.clase is not None:
                    fn.id = f"{a.path}::{fn.clase.nombre}.{fn.nombre}"
                    lista = fn.clase.metodos.setdefault(fn.nombre, [])
                    if fn.id not in lista:
                        lista.append(fn.id)
                    tipo, simbolo = "metodo", f"{fn.clase.nombre}.{fn.nombre}"
                else:
                    ns = tuple(fn.quals)
                    simbolo = "::".join(ns + (fn.nombre,)) if ns else fn.nombre
                    fn.id = f"{a.path}::{simbolo.replace('::', '.')}"
                    lista = self.libres.setdefault(fn.nombre, [])
                    if all(x[0] != fn.id for x in lista):
                        lista.append((fn.id, a.path, ns))
                    self.por_archivo_libres.setdefault(a.path, {}).setdefault(fn.nombre, fn.id)
                    tipo = "entrada" if fn.nombre in _ENTRADAS_C.get(a.lang, ()) and not ns else "funcion"
                nuevo = fn.id not in self.g.pasos
                self.g.paso(fn.id, a.path, simbolo, fn.linea, a.texto.linea(fn.cuerpo[1]), tipo,
                            a.texto.renglon(fn.linea))
                self.g.nombres.add(fn.nombre)
                if nuevo and tipo == "entrada":
                    self.g.entradas.append(fn.id)

    # ── fase 2 ──────────────────────────────────────────────────────────────
    def recorrer(self) -> None:
        for a in self.archivos.values():
            for fn in a.fns:
                if fn.id:
                    self._cuerpo(a, fn)
            if a.lang not in _LENGUAJES_C:
                self._de_arriba(a)
            for m in _QML_LIT.finditer(a.texto.texto):
                origen = self._dueño(a, m.start()) or self._paso_archivo(a)
                linea = a.texto.linea(m.start())
                self.p.qml_literales.append((origen, a.path, linea, m.group(1), a.texto.renglon(linea)))

    def _paso_archivo(self, a: _ArchivoC) -> str:
        return self.g.paso(a.path, a.path, "<archivo>", 1, len(a.texto.lineas), "funcion", a.texto.renglon(1))

    def _dueño(self, a: _ArchivoC, pos: int) -> str | None:
        for fn in a.fns:
            if fn.id and fn.cuerpo[0] <= pos <= fn.cuerpo[1]:
                return fn.id
        return None

    def _de_arriba(self, a: _ArchivoC) -> None:
        """El código suelto fuera de funciones (JS y compañía): lo ejecuta el propio archivo al cargarse."""
        texto = list(a.limpio)
        for i, j in a.arriba:
            texto[i:j] = " " * (j - i)
        suelto = "".join(texto)
        if not suelto.strip():
            return
        origen = self._paso_archivo(a)
        fn = _FnC(origen, a.path, a.lang, "<archivo>", [], None, (0, len(suelto)), "")
        self._llamadas(a, fn, suelto, 0, origen, {}, set(), clave=("suelto",))

    def _cuerpo(self, a: _ArchivoC, fn: _FnC) -> None:
        i, j = fn.cuerpo
        cuerpo = a.limpio[i:j]
        tipos = _Perezoso(lambda: _memo(a, ("tipos", i, j),
                                        lambda: self._tipos_locales(fn.cabecera + "\n" + cuerpo)))
        saltar: set[int] = set()
        if a.lang in _LENGUAJES_C:
            if "emit" in cuerpo:
                self._emits(a, fn, cuerpo, i, tipos, saltar)
            if "connect" in cuerpo:
                self._connects(a, fn, cuerpo, i, tipos, saltar)
            self._contextos_c(a, fn, i, j, tipos)
            if any(t in cuerpo for t in _DATOS_TIPOS_C):
                self._declaraciones_datos(a, fn, cuerpo, i)
            self._objetos(a, fn, cuerpo, i)
        self._llamadas(a, fn, cuerpo, i, fn.id, tipos, saltar)

    def _objetos(self, a: _ArchivoC, fn: _FnC, cuerpo: str, base: int) -> None:
        """`MainWindow w;` o `Motor m(args);`: declarar un objeto de una clase del proyecto llama a su constructor."""
        objetos = _memo(a, ("objetos", base, base + len(cuerpo)),
                        lambda: [(m.start(), m.group(1)) for m in _OBJETO.finditer(cuerpo) if m.group(1) not in _CLAVE])
        for inicio, tipo in objetos:
            if tipo not in self.clases:
                continue
            c = self.visible(a.path, tipo)
            if c is None:
                continue
            linea = a.texto.linea(base + inicio)
            self.g.llamar(fn.id, self._constructor(c)[0], a.path, linea, "llamada", a.texto.renglon(linea))

    @staticmethod
    def _tipos_locales(texto: str) -> dict[str, str]:
        tipos: dict[str, str] = {}
        for m in _DECL.finditer(texto):
            base = m.group(1).split("::")[-1]
            if base in _CLAVE or m.group(3) in _CLAVE:
                continue
            tipo = m.group(2) if base in _INTELIGENTES and m.group(2) else m.group(1)
            tipos.setdefault(m.group(3), tipo.split("::")[-1])
        if "new" not in texto and "make_" not in texto and "create" not in texto:
            return tipos
        for m in _NEW.finditer(texto):
            tipo = m.group(2) or m.group(3) or m.group(4)
            if tipo:
                tipos[m.group(1)] = tipo.split("::")[-1]
        return tipos

    def _tipo_de(self, nombre: str, fn: _FnC, tipos: dict[str, str], desde: str
                 ) -> tuple[_ClaseC | None, str | None]:
        """(clase del proyecto o None, nombre del tipo escrito) de una variable, un miembro o `this`."""
        if nombre in ("this", "self") and fn.clase is not None:
            return fn.clase, fn.clase.nombre
        if nombre in tipos:
            return self.visible(desde, tipos[nombre]), tipos[nombre]
        if fn.clase is not None:
            return self._miembro_de(fn.clase, nombre, desde, set())
        return None, None

    def _miembro_de(self, c: _ClaseC, nombre: str, desde: str, vistos: set) -> tuple[_ClaseC | None, str | None]:
        if id(c) in vistos:
            return None, None
        vistos.add(id(c))
        if nombre in c.miembros:
            t = c.miembros[nombre]
            return self.visible(desde, t) or self.visible(c.archivo, t), t
        for b in self._bases_de(c):
            r = self._miembro_de(b, nombre, desde, vistos)
            if r[1]:
                return r
        return None, None

    def metodos(self, c: _ClaseC | None, nombre: str, vistos: set | None = None) -> list[str]:
        """Las definiciones de `clase::nombre`, subiendo por sus bases del proyecto."""
        vistos = vistos if vistos is not None else set()
        if c is None or id(c) in vistos:
            return []
        vistos.add(id(c))
        if nombre in c.metodos:
            return c.metodos[nombre]
        for b in self._bases_de(c):
            hallado = self.metodos(b, nombre, vistos)
            if hallado:
                return hallado
        return []

    def señal(self, c: _ClaseC | None, nombre: str, vistos: set | None = None) -> str | None:
        vistos = vistos if vistos is not None else set()
        if c is None or id(c) in vistos:
            return None
        vistos.add(id(c))
        if nombre in c.senales:
            return c.senales[nombre]
        for b in self._bases_de(c):
            s = self.señal(b, nombre, vistos)
            if s:
                return s
        return None

    def miembro(self, c: _ClaseC, nombre: str) -> list[tuple[str, str]]:
        """Para QML: método o señal de una clase C++ expuesta."""
        defs = self.metodos(c, nombre)
        if len(defs) == 1:
            return [("func", defs[0])]
        s = self.señal(c, nombre)
        return [("senal", s)] if s else []

    def _constructor(self, c: _ClaseC) -> list[str]:
        defs = c.metodos.get(c.nombre, [])
        return defs[:1] if len(defs) == 1 else [c.id]

    def _libre_visible(self, a: _ArchivoC, nombre: str, ns: str | None = None) -> tuple[list[str], bool]:
        """Una función libre: la del propio archivo, o la única del proyecto si su cabecera está incluida."""
        propias = self.por_archivo_libres.get(a.path, {})
        if nombre in propias and ns is None:
            return [propias[nombre]], False
        candidatos = self.libres.get(nombre, [])
        if ns is not None:
            candidatos = [c for c in candidatos if c[2] and c[2][-1] == ns]
        if a.lang in _LENGUAJES_C and len(candidatos) > 1:
            incluidos = self._incluidos(a.path)
            raices = self._raices_cierre[a.path]
            candidatos = [c for c in candidatos if c[1] in incluidos or c[1].rsplit(".", 1)[0] in raices]
        if len(candidatos) != 1:
            return [], bool(candidatos)
        pid, ruta, _ = candidatos[0]
        if a.lang not in _LENGUAJES_C or ns is not None:
            return [pid], False
        incluidos = self._incluidos(a.path)
        if ruta in incluidos or ruta.rsplit(".", 1)[0] in self._raices_cierre[a.path]:
            return [pid], False
        return [], True

    def _llamadas(self, a: _ArchivoC, fn: _FnC, cuerpo: str, base: int, origen: str, tipos: dict[str, str],
                  saltar: set[int], clave: tuple | None = None) -> None:
        candidatas = _memo(a, clave or ("llamadas", base, base + len(cuerpo)), lambda: _candidatas(cuerpo, base))
        for pos, nombre, cadena, seps, nuevo in candidatas:
            if pos in saltar or fn.huecos and any(i <= pos < j for i, j in fn.huecos):
                continue
            destinos, dudoso, hecho = self._resolver(a, fn, cadena, seps, nombre, tipos, nuevo, origen, pos)
            if not destinos and (hecho or not dudoso or nombre not in self.g.nombres):
                continue
            # La línea sólo hace falta si algo se apunta (casi todos los candidatos se quedan en nada).
            linea = a.texto.linea(pos)
            literal = a.texto.renglon(linea)
            for d in destinos:
                self.g.llamar(origen, d, a.path, linea, "llamada", literal)
            if not destinos and not hecho and dudoso and nombre in self.g.nombres:
                texto = "".join(x + s for x, s in zip(cadena, seps + [""] * len(cadena))) + nombre
                self.g.no_resuelta(origen, texto, a.path, linea, "llamada", literal)

    def _resolver(self, a: _ArchivoC, fn: _FnC, cadena: list[str], seps: list[str], nombre: str,
                  tipos: dict[str, str], nuevo: bool, origen: str, pos: int):
        """(destinos, dudoso, pieza_especial): a qué definición va `cadena…nombre(`."""
        if not cadena:
            clase_n = self.visible(a.path, nombre)
            if nuevo or (clase_n is not None and nombre not in self.g.nombres):
                if clase_n is not None:
                    return self._constructor(clase_n), False, False
                return [], False, self._especial(a, nombre, origen, pos)
            if fn.clase is not None:
                defs = self.metodos(fn.clase, nombre)
                if len(defs) == 1:
                    return defs, False, False
                if defs:
                    return [], True, False
            if a.lang == _JS and nombre in a.js_imports:
                ruta, simbolo = a.js_imports[nombre]
                pid = self.por_archivo_libres.get(ruta, {}).get(simbolo if simbolo not in ("default", "*") else nombre)
                if pid:
                    return [pid], False, False
            defs, dudoso = self._libre_visible(a, nombre)
            if defs:
                return defs, False, False
            if clase_n is not None:
                return self._constructor(clase_n), False, False
            return [], dudoso, self._especial(a, nombre, origen, pos)
        primero = cadena[0]
        if len(cadena) == 1 and seps and seps[0] == "::":
            c = self.visible(a.path, primero)
            if c is not None:
                defs = self.metodos(c, nombre)
                if len(defs) == 1:
                    return defs, False, False
                return [], bool(defs), False
            defs, dudoso = self._libre_visible(a, nombre, primero)
            if defs:
                return defs, False, False
            return [], dudoso, self._especial(a, f"{primero}.{nombre}", origen, pos)
        if a.lang == _JS and primero in a.js_imports and len(cadena) == 1:
            pid = self.por_archivo_libres.get(a.js_imports[primero][0], {}).get(nombre)
            if pid:
                return [pid], False, False
        if primero in ("this", "self") and fn.clase is not None:
            c, tipo = fn.clase, fn.clase.nombre
        else:
            c, tipo = self._tipo_de(primero, fn, tipos, a.path)
        if c is None and tipo is None:
            c = self.visible(a.path, primero)
            tipo = primero if c is not None else None
        for miembro in cadena[1:]:
            if c is None:
                tipo = None
                break
            c, tipo = self._miembro_de(c, miembro, a.path, set())
        if c is not None:
            defs = self.metodos(c, nombre)
            if len(defs) == 1:
                return defs, False, False
            # Varias definiciones (sobrecargas en archivos distintos) o una base de fuera que no se ve.
            return [], bool(defs), False
        if tipo is None:
            return [], True, self._especial(a, f"{primero}.{nombre}", origen, pos)
        return [], False, self._especial(a, f"{tipo}.{nombre}", origen, pos)

    def _especial(self, a: _ArchivoC, d: str, origen: str, pos: int) -> bool:
        if d.rsplit(".", 1)[-1] not in _ULTIMOS_C:
            return False
        linea = a.texto.linea(pos)
        literal = a.texto.renglon(linea)
        if _contiene(PROCESO_C, d):
            tipo, clase = "proceso", "proceso"
        elif _contiene(IPC_SERVIDOR_C, d) or _contiene(IPC_CLIENTE_C, d):
            tipo, clase = "ipc", "ipc"
        elif _contiene(DATOS_C, d):
            tipo, clase = "datos", "datos"
        elif _contiene(EXTERNO_C, d):
            tipo, clase = "externo", "datos"
        else:
            return False
        cadenas = re.findall(r'"((?:\\.|[^"\\])*)"', literal)
        detalle = cadenas[0] if cadenas else ""
        pid = self.g.paso(f"{a.path}::{tipo}@L{linea}", a.path, f"{d}({detalle})"[:90], linea, linea, tipo, literal)
        self.g.llamar(origen, pid, a.path, linea, clase, literal)
        if tipo == "ipc" and cadenas:
            papel = "servidor" if _contiene(IPC_SERVIDOR_C, d) else "cliente"
            self.p.ipc.append((cadenas[0], papel, pid))
        return True

    def _declaraciones_datos(self, a: _ArchivoC, fn: _FnC, cuerpo: str, base: int) -> None:
        """`QFile f("x")`, `std::ifstream in(path)`, `QSettings s(...)`: tocar un archivo al declararlo."""
        for m in _DECL.finditer(cuerpo):
            tipo = m.group(1).split("::")[-1]
            if tipo in _DATOS_TIPOS_C:
                linea = a.texto.linea(base + m.start())
                literal = a.texto.renglon(linea)
                cadenas = re.findall(r'"((?:\\.|[^"\\])*)"', literal)
                pid = self.g.paso(f"{a.path}::datos@L{linea}", a.path,
                                  f"{tipo}({cadenas[0] if cadenas else m.group(3)})"[:90], linea, linea, "datos",
                                  literal)
                self.g.llamar(fn.id, pid, a.path, linea, "datos", literal)

    def _emits(self, a: _ArchivoC, fn: _FnC, cuerpo: str, base: int, tipos, saltar: set[int]) -> None:
        for m in _EMIT.finditer(cuerpo):
            saltar.add(base + m.start(2))
            cadena = [x for x in re.split(r'\s*(?:->|\.)\s*', m.group(1).strip()) if x]
            if not cadena or cadena == ["this"]:
                c = fn.clase
            else:
                c, _ = self._tipo_de(cadena[0], fn, tipos, a.path)
                for miembro in cadena[1:]:
                    c = self._miembro_de(c, miembro, a.path, set())[0] if c is not None else None
            linea = a.texto.linea(base + m.start())
            literal = a.texto.renglon(linea)
            sid = self.señal(c, m.group(2))
            if sid:
                self.g.llamar(fn.id, sid, a.path, linea, "senal_slot", literal)
            else:
                self.g.no_resuelta(fn.id, f"emit {m.group(2)}", a.path, linea, "senal_slot", literal)

    def _connects(self, a: _ArchivoC, fn: _FnC, cuerpo: str, base: int, tipos, saltar: set[int]) -> None:
        for m in _CONNECT.finditer(cuerpo):
            if _previo(cuerpo, m.start()).endswith((".", "->")):
                continue
            fin = _cierre(cuerpo, m.end() - 1)
            if fin < 0:
                continue
            args = _partir(cuerpo, m.end(), fin)
            if len(args) < 3:
                continue
            linea = a.texto.linea(base + m.start())
            literal = a.texto.renglon(linea)
            emisor, señal_txt = cuerpo[args[0][0]:args[0][1]].strip(), cuerpo[args[1][0]:args[1][1]].strip()
            if len(args) == 3:
                receptor, ranura = "this", args[2]
            else:
                receptor, ranura = cuerpo[args[2][0]:args[2][1]].strip(), args[3]
            sid = self._señal_de(a, fn, emisor, señal_txt, tipos, linea, literal)
            self.g.llamar(fn.id, sid, a.path, linea, "senal_slot", literal)
            texto_r = cuerpo[ranura[0]:ranura[1]].strip()
            if texto_r.startswith("["):
                # Una lambda: lo que llama se ejecuta al saltar la señal, no al conectar.
                fn.huecos.append((base + ranura[0], base + ranura[1]))
                sub = _FnC(fn.id, a.path, a.lang, fn.nombre, fn.quals, fn.clase_ctx, fn.cuerpo, fn.cabecera,
                           fn.clase)
                self._llamadas(a, sub, cuerpo[ranura[0]:ranura[1]], base + ranura[0], sid, tipos, saltar)
                continue
            destinos = self._ranura_c(a, fn, receptor, texto_r, tipos)
            for d in destinos:
                self.g.llamar(sid, d, a.path, linea, "senal_slot", literal)
            if not destinos:
                self.g.no_resuelta(sid, texto_r[:60], a.path, linea, "senal_slot", literal)

    def _señal_de(self, a: _ArchivoC, fn: _FnC, emisor: str, texto: str, tipos, linea: int, literal: str) -> str:
        m = re.match(r'&\s*((?:\w+::)*)(\w+)\s*::\s*(\w+)$', texto)
        if m:
            tipo, nombre = m.group(2), m.group(3)
            c = self.visible(a.path, tipo)
        else:
            m = re.match(r'SIGNAL\s*\(\s*(\w+)', texto)
            nombre = m.group(1) if m else texto
            c, tipo = self._tipo_de(emisor.lstrip("&*").strip(), fn, tipos, a.path) if m else (None, None)
        sid = self.señal(c, nombre)
        if sid:
            return sid
        texto_s = f"{tipo}.{nombre}" if tipo else f"{emisor}.{nombre}"
        return self.g.paso(f"{a.path}::señal:{texto_s}", a.path, texto_s, linea, linea, "senal", literal)

    def _ranura_c(self, a: _ArchivoC, fn: _FnC, receptor: str, texto: str, tipos) -> list[str]:
        m = re.match(r'&\s*((?:\w+::)*)(\w+)\s*::\s*(~?\w+)$', texto)
        if m:
            c = self.visible(a.path, m.group(2))
            defs = self.metodos(c, m.group(3))
            if len(defs) == 1:
                return defs
            s = self.señal(c, m.group(3))
            return [s] if s else []
        m = re.match(r'SLOT\s*\(\s*(\w+)', texto)
        if m:
            c, _ = self._tipo_de(receptor.lstrip("&*").strip(), fn, tipos, a.path)
            defs = self.metodos(c, m.group(1))
            return defs if len(defs) == 1 else []
        m = re.match(r'&?\s*(\w+)$', texto)
        if m:
            defs, _ = self._libre_visible(a, m.group(1))
            return defs
        return []

    def _contextos_c(self, a: _ArchivoC, fn: _FnC, i: int, j: int, tipos) -> None:
        original = a.texto.texto[i:j]
        if "setContextProperty" in original:
            for m in _CTX_C.finditer(original):
                valor = m.group(2)
                if m.group(3):
                    c = self.visible(a.path, m.group(3))
                elif valor == "this":
                    c = fn.clase
                else:
                    c, _ = self._tipo_de(re.split(r'\.|->', valor)[0], fn, tipos, a.path)
                self.p.contexto(a.path, fn.id, m.group(1), [(self, c)] if c else [], c is None)
        if "qmlRegister" in original:
            for m in _REG_C.finditer(original):
                nombres = re.findall(r'"(\w+)"', m.group(2))
                c = self.visible(a.path, m.group(1).split("::")[-1])
                if nombres and c:
                    self.p.tipos_qml.setdefault(nombres[-1], []).append((self, c))


def _bases(cola: str) -> list[str]:
    """Las bases escritas tras `:`, `extends` o `implements` (sin plantillas ni argumentos)."""
    m = re.search(r'(?<!:):(?!:)|\bextends\b|\bimplements\b', cola)
    if not m:
        return []
    resto = re.sub(r'\b(?:extends|implements)\b', ",", cola[m.end():])
    out = []
    for parte in _trozos_nivel0(resto):
        parte = re.sub(r'\b(?:public|protected|private|virtual|internal|open)\b', " ", parte)
        parte = re.sub(r'[<(][\s\S]*', "", parte).strip()
        if parte:
            nombre = parte.split("::")[-1].split(".")[-1].split()[-1]
            if re.fullmatch(r'[A-Za-z_]\w*', nombre):
                out.append(nombre)
    return out


def _trozos_nivel0(texto: str) -> list[str]:
    out, nivel, actual = [], 0, []
    for ch in texto:
        if ch in "<([":
            nivel += 1
        elif ch in ">)]":
            nivel -= 1
        if ch == "," and nivel == 0:
            out.append("".join(actual))
            actual = []
        else:
            actual.append(ch)
    out.append("".join(actual))
    return out


def _memo(a: _ArchivoC, clave: tuple, calcular):
    """Lo que sale de un tramo del texto de `a` (`clave` = qué y dónde), calculado una sola vez.

    Sólo para lo que depende del texto y de nada más: va a la caché por archivo."""
    hallado = a.memo.get(clave)
    if hallado is None:
        hallado = a.memo[clave] = calcular()
    return hallado


def _candidatas(cuerpo: str, base: int) -> list[tuple[int, str, list[str], list[str], bool]]:
    """Las llamadas de un cuerpo que pueden ir a alguna parte: (posición, nombre, cadena, separadores,
    tras `new`).  Fuera palabras clave, MACROS, `x.f(` a medias y cabeceras (`function f(`)."""
    out = []
    for inicio, previa, nombre, en in _llamadas_en(cuerpo):
        if nombre in _CLAVE or (nombre.isupper() and len(nombre) > 1 and "_" in nombre):
            continue
        antes = _previo(cuerpo, inicio)
        if antes.endswith((".", "->", "::", "?.")) or antes.endswith(_CABECERA_FINALES) \
                and _CABECERA_ANTES.search(antes):
            continue
        nuevo = antes.endswith("new") and _NUEVO.search(antes) is not None
        cadena = [x for x in _SEPARADOR.split(previa.strip()) if x] if previa else []
        seps = _SEPARADORES.findall(previa) if previa else []
        out.append((base + en, nombre, cadena, seps, nuevo))
    return out


def _llamadas_en(texto: str):
    """(inicio, cadena, nombre, posición del nombre) de cada `a.b->nombre(`, en el orden del texto.

    En el texto al revés el grupo 1 es el nombre sin `~` y el 2 la `~`; lo que queda hasta el final de
    la coincidencia es la cadena (`a.b->`)."""
    n = len(texto)
    halladas = []
    for m in _LLAMADA_AL_REVES.finditer(texto[::-1]):
        inicio, nombre = n - m.end(), n - m.end(2)
        halladas.append((inicio, texto[inicio:nombre], texto[nombre:n - m.start(1)], nombre))
    halladas.reverse()
    return halladas


def _previo(texto: str, pos: int) -> str:
    """Lo que hay justo antes de `pos`, sin espacios al final (sin copiar el archivo entero)."""
    return texto[max(0, pos - 48):pos].rstrip()


def _cierre(texto: str, abre: int) -> int:
    """La posición del paréntesis que cierra al de `abre` (-1 si no cierra)."""
    nivel = 0
    for k in range(abre, len(texto)):
        ch = texto[k]
        if ch == "(":
            nivel += 1
        elif ch == ")":
            nivel -= 1
            if nivel == 0:
                return k
    return -1


def _partir(texto: str, i: int, j: int) -> list[tuple[int, int]]:
    """Los argumentos de una llamada como tramos (sin cruzar paréntesis, llaves ni corchetes)."""
    out, nivel, desde = [], 0, i
    for k in range(i, j):
        ch = texto[k]
        if ch in "([{":
            nivel += 1
        elif ch in ")]}":
            nivel -= 1
        elif ch == "," and nivel == 0:
            out.append((desde, k))
            desde = k + 1
    out.append((desde, j))
    return out


def _cola_cpp(cola: str) -> bool:
    """Lo que puede ir entre `)` y `{` de una función C++: `const`, `override`, `-> T`, `: m(x)`…

    A mano y no con una expresión: la que había, con `\\s*` repetidos dentro de un `*`, se iba a
    tiempo exponencial con una cola larga que no casaba."""
    m = re.search(r'(?<!:):(?!:)', cola)
    if m:
        cola = cola[:m.start()]
    flecha = cola.find("->")
    if flecha >= 0:
        cola = cola[:flecha]
    cola = re.sub(r'\b(?:noexcept|throw)\s*\([^()]*\)', " ", cola)
    cola = re.sub(r'\[\[[^\]]*\]\]', " ", cola)
    return all(tok in _COLA_PALABRAS or re.fullmatch(r'[A-Z][A-Z0-9_]+', tok)
               for tok in re.findall(r'\w+|\S', cola))


def _cabecera(texto: str, cpp: bool) -> tuple[str, int] | None:
    """El nombre de la función que abre esta llave, si lo que la precede es una cabecera."""
    for m in _CAND.finditer(texto):
        nombre = m.group(1)
        ultimo = re.split(r'\s*::\s*', nombre)[-1].lstrip("~")
        if ultimo in _CLAVE or (ultimo.isupper() and len(ultimo) > 2):
            continue
        fin = _cierre(texto, m.end() - 1)
        if fin < 0:
            return None
        cola = texto[fin + 1:]
        if cpp:
            if not _cola_cpp(cola):
                continue
        else:
            limpia = cola.replace("->", " ").replace("=>", " ")
            if ";" in limpia or "=" in limpia:
                continue
        antes = _previo(texto, m.start())
        if antes.endswith(("=", ".", "->", ",", "(", "return", "!", "&&", "||", "?")):
            continue
        return nombre, m.start()
    return None


# ════════════════════════════════════════════════════════════════════════════
#  QML
# ════════════════════════════════════════════════════════════════════════════
_QML_EVENTO = re.compile(r'[{};]|\bid\s*:\s*(\w+)|\bon([A-Z]\w*)\s*:|\bsignal\s+(\w+)')
_QML_TIPO = re.compile(r'(?:^|[\s:;}\]),])((?:[A-Z]\w*\.)?[A-Z]\w*)\s*$')
_QML_FUNC = re.compile(r'\bfunction\s+(\w+)\s*\([^)]*\)\s*(?::\s*[\w.<>]+)?\s*$')
_QML_IMPORT = re.compile(r'^[ \t]*import\s+"([^"]+)"(?:\s+as\s+(\w+))?', re.M)
_QML_ACCESO = re.compile(r'\b(\w+)\s*\.\s*(\w+)\b(?!\s*[\(:])')


@dataclass(eq=False)
class _ArchivoQml:
    path: str
    texto: _Texto
    limpio: str
    funcs: dict[str, str] = field(default_factory=dict)
    tramos: list[tuple[int, int, str]] = field(default_factory=list)
    señales: dict[str, str] = field(default_factory=dict)
    ids: dict[str, str] = field(default_factory=dict)
    raiz_id: str = ""
    tipos: list[tuple[str, int]] = field(default_factory=list)
    manejadores: list[tuple[str, str, int]] = field(default_factory=list)
    conexiones: list[tuple[str, str, str, int]] = field(default_factory=list)
    carpetas: list[str] = field(default_factory=list)
    alias: dict[str, str] = field(default_factory=dict)
    js_alias: dict[str, str] = field(default_factory=dict)


class _Qml:
    def __init__(self, p: _Proyecto, llaves: _Llaves):
        self.p, self.g, self.llaves = p, p.g, llaves
        self.archivos: dict[str, _ArchivoQml] = {}
        self.instancia: dict[str, set[str]] = {}
        #: (origen, archivo, vista) de cada vista que el código nombra por literal.
        self.raices: list[tuple[str, str, str]] = []

    def leer(self, f) -> None:
        spec = language_of(f.ext)
        t = self.p.texto(f.path)
        if spec is None or t is None:
            return
        q = _ArchivoQml(f.path, t, _en_blanco(spec, t.texto))
        self.archivos[f.path] = q
        stem = f.path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        self.g.paso(f.path, f.path, stem, 1, len(t.lineas), "qml", t.renglon(1))
        carpeta = dirname(f.path)
        for m in _QML_IMPORT.finditer(t.texto):
            ruta = m.group(1)
            destino = normpath(f"{carpeta}/{ruta}") if carpeta else normpath(ruta)
            if ruta.lower().endswith((".js", ".mjs")):
                if m.group(2) and destino in self.p.rutas:
                    q.js_alias[m.group(2)] = destino
            elif m.group(2):
                q.alias[m.group(2)] = destino
            else:
                q.carpetas.append(destino)
        self._escanear(q, stem)

    def _escanear(self, q: _ArchivoQml, stem: str) -> None:
        texto = q.limpio
        pila: list[dict] = []
        trozo = 0
        for m in _QML_EVENTO.finditer(texto):
            c = m.group(0)
            pos = m.start()
            if m.group(1):
                tipo = next((x for x in reversed(pila) if x["k"] == "tipo"), None)
                if tipo is not None:
                    q.ids.setdefault(m.group(1), tipo["tipo"])
                    if tipo is next((x for x in pila if x["k"] == "tipo"), None):
                        q.raiz_id = q.raiz_id or m.group(1)
                continue
            if m.group(2):
                tipo = next((x for x in reversed(pila) if x["k"] == "tipo"), None)
                if tipo is not None and not any(x["k"] == "func" for x in pila):
                    q.manejadores.append((tipo["tipo"], m.group(2)[0].lower() + m.group(2)[1:], pos))
                continue
            if m.group(3):
                linea = q.texto.linea(pos)
                q.señales[m.group(3)] = self.g.paso(f"{q.path}::{m.group(3)}", q.path, f"{stem}.{m.group(3)}",
                                                    linea, linea, "senal", q.texto.renglon(linea))
                continue
            if c == ";":
                trozo = pos + 1
                continue
            if c == "}":
                if pila:
                    marco = pila.pop()
                    if marco["k"] == "func":
                        q.tramos.append((marco["inicio"], pos, marco["id"]))
                trozo = pos + 1
                continue
            cab = texto[trozo:pos]
            en_func = any(x["k"] == "func" for x in pila)
            mf = _QML_FUNC.search(cab)
            mt = None if en_func else _QML_TIPO.search(cab)
            if mf:
                linea = q.texto.linea(trozo + mf.start())
                fid = self.g.paso(f"{q.path}::{mf.group(1)}", q.path, f"{stem}.{mf.group(1)}", linea, linea,
                                  "funcion", q.texto.renglon(linea))
                q.funcs.setdefault(mf.group(1), fid)
                self.g.nombres.add(mf.group(1))
                pila.append({"k": "func", "inicio": pos, "id": fid})
            elif mt and not re.search(r'\b(?:if|else|for|while|switch|try|catch|finally|do)\s*(?:\([^)]*\))?\s*$', cab):
                q.tipos.append((mt.group(1), trozo + mt.start(1)))
                pila.append({"k": "tipo", "tipo": mt.group(1), "inicio": pos})
            else:
                pila.append({"k": "otro"})
            trozo = pos + 1
        # El cierre de cada función pone su línea final.
        for i, j, fid in q.tramos:
            paso = self.g.pasos[fid]
            self.g.pasos[fid] = Paso(paso.id, paso.archivo, paso.simbolo, paso.linea,
                                     max(paso.linea, q.texto.linea(j)), paso.tipo, paso.prueba)
        self._conexiones_de(q, texto)

    def _conexiones_de(self, q: _ArchivoQml, texto: str) -> None:
        """`Connections { target: x; function onAlgo() {} }`: se relee para no cargar el bucle principal."""
        pila: list[dict] = []
        trozo = 0
        for m in re.finditer(r'[{}]|\btarget\s*:\s*(\w+)|\bfunction\s+(on[A-Z]\w*)\s*\(', texto):
            c = m.group(0)
            if m.group(1):
                if pila and pila[-1].get("conn"):
                    pila[-1]["target"] = m.group(1)
                continue
            if m.group(2):
                if pila and pila[-1].get("conn"):
                    pila[-1].setdefault("fs", []).append((m.group(2), m.start()))
                continue
            if c == "{":
                cab = texto[trozo:m.start()]
                pila.append({"conn": bool(re.search(r'\bConnections\s*$', cab))})
            elif pila:
                marco = pila.pop()
                if marco.get("conn") and marco.get("target"):
                    for nombre, pos in marco.get("fs", []):
                        fid = q.funcs.get(nombre)
                        if fid:
                            señal = nombre[2].lower() + nombre[3:]
                            q.conexiones.append((marco["target"], señal, fid, pos))
            trozo = m.end()

    # ── tipos: `Boton { }` es `Boton.qml` de la carpeta o de un import ─────
    def tipo(self, q: _ArchivoQml, nombre: str) -> tuple[list[str], bool]:
        if "." in nombre:
            alias, corto = nombre.split(".", 1)
            carpetas = [q.alias[alias]] if alias in q.alias else []
            nombre = corto
            if not carpetas:
                return [], False
        else:
            carpetas = [dirname(q.path)] + q.carpetas
        hallados = []
        for carpeta in carpetas:
            ruta = f"{carpeta}/{nombre}.qml" if carpeta else f"{nombre}.qml"
            if ruta in self.p.rutas and ruta not in hallados:
                hallados.append(ruta)
        if hallados:
            return hallados[:1], False
        otros = [p for p in self.p.por_nombre.get(f"{nombre.lower()}.qml", ())]
        return [], bool(otros)

    def recorrer(self) -> None:
        for q in self.archivos.values():
            for nombre, pos in q.tipos:
                linea = q.texto.linea(pos)
                literal = q.texto.renglon(linea)
                destinos, dudoso = self.tipo(q, nombre)
                for d in destinos:
                    if d != q.path:
                        self.g.llamar(self._dueño(q, pos), d, q.path, linea, "import", literal)
                        self.instancia.setdefault(q.path, set()).add(d)
                if not destinos and nombre in self.p.tipos_qml:
                    for motor, c in self.p.tipos_qml[nombre]:
                        self.g.llamar(self._dueño(q, pos), _id_clase(motor, c), q.path, linea, "qml_bridge", literal)
                elif dudoso:
                    self.g.no_resuelta(self._dueño(q, pos), nombre, q.path, linea, "import", literal)
            for m in _QML_LIT.finditer(q.texto.texto):
                destino = self.p.archivo_literal(m.group(1), q.path, (".qml",))
                if len(destino) == 1:
                    linea = q.texto.linea(m.start())
                    self.g.llamar(self._dueño(q, m.start()), destino[0], q.path, linea, "import",
                                  q.texto.renglon(linea))
                    self.instancia.setdefault(q.path, set()).add(destino[0])

    def puentes(self, contextos: dict[str, dict[str, tuple[list, bool]]]) -> None:
        """Las llamadas de cada vista: a sus funciones, a otras vistas y a los objetos de Python o C++."""
        for q in self.archivos.values():
            ctx = contextos.get(q.path, {})
            for inicio, previa, nombre, en in _llamadas_en(q.limpio):
                if nombre in _CLAVE:
                    continue
                antes = _previo(q.limpio, inicio)
                if antes.endswith((".", "?.")) or re.search(r'\b(?:function|signal)\s*$', antes):
                    continue
                cadena = [x for x in re.split(r'\s*\??\.\s*', previa.strip()) if x]
                self._llamada(q, cadena, nombre, en, ctx)
            for m in _QML_ACCESO.finditer(q.limpio):
                if m.group(1) in ctx and not _previo(q.limpio, m.start()).endswith("."):
                    self._propiedad(q, m.group(1), m.group(2), m.start(), ctx)
            for tipo, señal, pos in q.manejadores:
                destinos, _ = self.tipo(q, tipo)
                for d in destinos:
                    sid = self.archivos[d].señales.get(señal) if d in self.archivos else None
                    if sid:
                        linea = q.texto.linea(pos)
                        # La vista se engancha a la señal (como un `connect`) y la señal vuelve a su manejador.
                        self.g.llamar(self._dueño(q, pos), sid, q.path, linea, "senal_slot", q.texto.renglon(linea))
                        self.g.llamar(sid, self._dueño(q, pos), q.path, linea, "senal_slot", q.texto.renglon(linea))
            for objetivo, señal, fid, pos in q.conexiones:
                linea = q.texto.linea(pos)
                literal = q.texto.renglon(linea)
                for sid in self._señales_de(q, objetivo, señal, ctx):
                    self.g.llamar(q.path, sid, q.path, linea, "senal_slot", literal)
                    self.g.llamar(sid, fid, q.path, linea, "senal_slot", literal)

    def _señales_de(self, q: _ArchivoQml, objetivo: str, señal: str, ctx) -> list[str]:
        if objetivo in ctx:
            return [d for k, d in _del_contexto(ctx[objetivo], señal)[0] if k == "senal"]
        if objetivo in q.ids:
            destinos, _ = self.tipo(q, q.ids[objetivo])
            return [self.archivos[d].señales[señal] for d in destinos
                    if d in self.archivos and señal in self.archivos[d].señales]
        return []

    def _dueño(self, q: _ArchivoQml, pos: int) -> str:
        for i, j, fid in q.tramos:
            if i <= pos <= j:
                return fid
        return q.path

    def _llamada(self, q: _ArchivoQml, cadena: list[str], nombre: str, pos: int, ctx) -> None:
        linea = q.texto.linea(pos)
        literal = q.texto.renglon(linea)
        origen = self._dueño(q, pos)
        if not cadena:
            if nombre in q.funcs:
                self.g.llamar(origen, q.funcs[nombre], q.path, linea, "llamada", literal)
            elif nombre in q.señales:
                self.g.llamar(origen, q.señales[nombre], q.path, linea, "senal_slot", literal)
            elif nombre in self.g.nombres and not nombre[0].isupper():
                self.g.no_resuelta(origen, nombre, q.path, linea, "llamada", literal)
            return
        primero = cadena[0]
        if len(cadena) == 1 and primero in ctx:
            miembros, dudoso = _del_contexto(ctx[primero], nombre)
            for k, d in miembros:
                self.g.llamar(origen, d, q.path, linea, "qml_bridge", literal)
            if dudoso or not miembros:
                self.g.no_resuelta(origen, f"{primero}.{nombre}", q.path, linea, "qml_bridge", literal)
            return
        if len(cadena) == 2 and cadena[0] in ctx and nombre == "connect":
            return
        if len(cadena) == 1 and (primero == q.raiz_id or primero == "root") and nombre in q.funcs:
            self.g.llamar(origen, q.funcs[nombre], q.path, linea, "llamada", literal)
            return
        if len(cadena) == 1 and primero in q.ids:
            destinos, _ = self.tipo(q, q.ids[primero])
            for d in destinos:
                otro = self.archivos.get(d)
                if otro is not None and nombre in otro.funcs:
                    self.g.llamar(origen, otro.funcs[nombre], q.path, linea, "llamada", literal)
                    return
                if otro is not None and nombre in otro.señales:
                    self.g.llamar(origen, otro.señales[nombre], q.path, linea, "senal_slot", literal)
                    return
        if len(cadena) == 1 and primero in q.js_alias:
            pid = self.llaves.por_archivo_libres.get(q.js_alias[primero], {}).get(nombre)
            if pid:
                self.g.llamar(origen, pid, q.path, linea, "llamada", literal)
                return
        if nombre in self.g.nombres and primero not in ("Qt", "console", "Math", "JSON", "Object", "Array",
                                                        "String", "Number", "Date"):
            self.g.no_resuelta(origen, ".".join(cadena + [nombre]), q.path, linea, "llamada", literal)

    def _propiedad(self, q: _ArchivoQml, objeto: str, nombre: str, pos: int, ctx) -> None:
        linea = q.texto.linea(pos)
        for k, d in _del_contexto(ctx[objeto], nombre)[0]:
            if k == "prop":
                self.g.llamar(self._dueño(q, pos), d, q.path, linea, "qml_bridge", q.texto.renglon(linea))


def _del_contexto(entrada: tuple[list, bool, bool], nombre: str) -> tuple[list[tuple[str, str]], bool]:
    """(miembros, dudoso) de `objeto.nombre` en una vista QML.

    Si el código ata la vista con su objeto, valen todas las clases que le pasa; si no (la vista se
    carga con una ruta calculada), sólo se resuelve cuando UNA sola de las clases expuestas con ese
    nombre tiene ese miembro: «app.rutaNativa» no es de las tres apps a la vez."""
    clases, dudoso, atado = entrada
    miembros: list[tuple[str, str]] = []
    for motor, c in clases:
        for m in _miembro(motor, c, nombre):
            if m not in miembros:
                miembros.append(m)
    if not atado and len({d for _, d in miembros}) > 1:
        return [], True
    return miembros, dudoso


def _miembro(motor, c, nombre: str) -> list[tuple[str, str]]:
    """Método, señal o propiedad de una clase de Python o C++ que ve una vista QML."""
    if isinstance(motor, _Python):
        hallado = motor.buscar(c, nombre, instancia=False)
        if hallado is None:
            return []
        return [(v[0], v[1]) for v in hallado[0] if v[0] in ("func", "senal", "prop")]
    return motor.miembro(c, nombre)


def _id_clase(motor, c) -> str:
    return c.id


# ════════════════════════════════════════════════════════════════════════════
#  Entradas declaradas en los archivos de proyecto
# ════════════════════════════════════════════════════════════════════════════
def _entradas_declaradas(p: _Proyecto, py: _Python) -> None:
    construccion = [f.path for f in p.view.build_files] if hasattr(p.view, "build_files") else []
    if p.root.is_dir():
        for patron in ("*.spec", "*/*.spec"):
            for x in sorted(p.root.glob(patron)):
                construccion.append(x.relative_to(p.root).as_posix())
    for ruta in sorted(set(construccion)):
        t = p.texto(ruta)
        if t is None:
            continue
        nombre = ruta.rsplit("/", 1)[-1].lower()
        if nombre == "pyproject.toml":
            _de_pyproject(p, py, ruta, t)
        elif nombre == "setup.py":
            for m in re.finditer(r'["\']\s*([\w.-]+)\s*=\s*([\w.]+)\s*:\s*(\w+)', t.texto):
                _entrada_python(p, py, ruta, t, m.group(1), m.group(2), m.group(3), t.linea(m.start()))
        elif nombre.endswith(".spec"):
            _de_spec(p, ruta, t)
        elif nombre == "package.json":
            _de_package(p, ruta, t)


def _de_pyproject(p: _Proyecto, py: _Python, ruta: str, t: _Texto) -> None:
    try:
        import tomllib
        datos = tomllib.loads(t.texto)
    except Exception:
        return
    tablas = [datos.get("project", {}).get("scripts", {}), datos.get("project", {}).get("gui-scripts", {}),
              datos.get("tool", {}).get("poetry", {}).get("scripts", {})]
    for tabla in tablas:
        for nombre, objetivo in (tabla or {}).items():
            if isinstance(objetivo, str) and ":" in objetivo:
                modulo, func = objetivo.split(":", 1)
                linea = next((i + 1 for i, x in enumerate(t.lineas) if nombre in x and objetivo in x), 1)
                _entrada_python(p, py, ruta, t, nombre, modulo.strip(), func.strip().split(".")[0], linea)


def _entrada_python(p: _Proyecto, py: _Python, ruta: str, t: _Texto, nombre: str, modulo: str, func: str,
                    linea: int) -> None:
    eid = p.g.paso(f"{ruta}::{nombre}", ruta, nombre, linea, linea, "entrada", t.renglon(linea))
    if eid not in p.g.entradas:
        p.g.entradas.append(eid)
    destino = p.resolver_import(modulo, ruta, ".py")
    if len(destino) != 1:
        p.g.no_resuelta(eid, f"{modulo}:{func}", ruta, linea, "llamada", t.renglon(linea))
        return
    mod = py.mods.get(destino[0])
    objetivo = mod.funcs.get(func) if mod is not None else None
    p.g.llamar(eid, destino[0], ruta, linea, "import", t.renglon(linea))
    if objetivo:
        p.g.llamar(eid, objetivo, ruta, linea, "llamada", t.renglon(linea))


def _de_spec(p: _Proyecto, ruta: str, t: _Texto) -> None:
    """PyInstaller: `Analysis(['chimera.py'])` dice qué script hace de arranque del .exe."""
    try:
        arbol = ast.parse(t.texto)
    except SyntaxError:
        return
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.Call) and _punteado(nodo.func) == "Analysis" and nodo.args:
            for elt in getattr(nodo.args[0], "elts", []):
                cadenas = [n.value for n in ast.walk(elt) if _cadena(n) and n.value.endswith((".py", ".pyw"))]
                if not cadenas:
                    continue
                linea = elt.lineno
                eid = p.g.paso(f"{ruta}::Analysis:{cadenas[-1]}", ruta, f"Analysis → {cadenas[-1]}", linea, linea,
                               "entrada", t.renglon(linea))
                if eid not in p.g.entradas:
                    p.g.entradas.append(eid)
                destino = p.archivo_literal(cadenas[-1], ruta, (".py", ".pyw"))
                if len(destino) != 1:
                    destino = [x for x in p.por_nombre.get(cadenas[-1].rsplit("/", 1)[-1].lower(), ())
                               if "/" not in x] or destino
                if len(destino) == 1:
                    p.g.llamar(eid, destino[0], ruta, linea, "llamada", t.renglon(linea))
                else:
                    p.g.no_resuelta(eid, cadenas[-1], ruta, linea, "llamada", t.renglon(linea))


def _de_package(p: _Proyecto, ruta: str, t: _Texto) -> None:
    try:
        datos = json.loads(t.texto)
    except ValueError:
        return
    objetivos = []
    if isinstance(datos.get("main"), str):
        objetivos.append(("main", datos["main"]))
    binarios = datos.get("bin")
    if isinstance(binarios, str):
        objetivos.append((datos.get("name", "bin"), binarios))
    elif isinstance(binarios, dict):
        objetivos += [(k, v) for k, v in binarios.items() if isinstance(v, str)]
    for nombre, archivo in objetivos:
        linea = next((i + 1 for i, x in enumerate(t.lineas) if archivo in x), 1)
        eid = p.g.paso(f"{ruta}::{nombre}", ruta, nombre, linea, linea, "entrada", t.renglon(linea))
        if eid not in p.g.entradas:
            p.g.entradas.append(eid)
        destino = p.archivo_literal(archivo, ruta)
        if len(destino) == 1:
            p.g.llamar(eid, destino[0], ruta, linea, "llamada", t.renglon(linea))


# ════════════════════════════════════════════════════════════════════════════
#  Montaje
# ════════════════════════════════════════════════════════════════════════════
#: Sube cuando cambia lo que se extrae: invalida las cachés guardadas.
VERSION_CACHE = 1


def construir(view) -> Grafo:
    """El grafo de pasos del proyecto; si ningún archivo cambió desde la última vez, el guardado.

    Leer TradingTuff entero lleva más de diez segundos; volver a abrirlo sin tocar nada no debe costar
    eso.  La caché va junto al índice y se compara archivo a archivo (fecha y tamaño)."""
    ruta, firma = _cache(view)
    if ruta is not None and ruta.is_file():
        try:
            with ruta.open("rb") as fh:
                guardado = pickle.load(fh)
            if guardado.get("firma") == firma:
                if firma_guardada(ruta) != firma:
                    _guardar_firma(ruta, firma)
                return guardado["grafo"]
        except Exception:
            pass
    # Si algo cambió se vuelve a montar el grafo, pero lo leído de cada archivo que sigue igual (texto
    # limpio, clases y funciones, candidatos de cada cuerpo) sale de la caché por archivo.
    ruta_lecturas = ruta.with_name(ruta.name.rsplit(".flujo-", 1)[0] + ".flujo-lecturas.pickle") if ruta else None
    guardadas = _cargar(ruta_lecturas, (VERSION_CACHE, _VERSION_LECTURAS)) or {}
    antes = {k: (len(x.memo), x.edad) for k, x in guardadas.items()}
    usadas: dict = {}
    g = _construir(view, guardadas, usadas)
    if ruta is not None and g.pasos:
        if _guardar(ruta, {"firma": firma, "grafo": g}):
            _guardar_firma(ruta, firma)
        # Lo que no se usó aguanta unas vueltas (la vista sin pruebas comparte esta caché con la entera);
        # lo de archivos borrados o de versiones viejas acaba cayéndose solo.
        quedan = dict(usadas)
        for x in usadas.values():
            x.edad = 0
        for k, x in guardadas.items():
            if k not in usadas and x.edad < _EDAD_LECTURAS:
                x.edad += 1
                quedan[k] = x
        if quedan.keys() != guardadas.keys() or any((len(x.memo), x.edad) != antes[k] for k, x in quedan.items()):
            _guardar(ruta_lecturas, {"version": (VERSION_CACHE, _VERSION_LECTURAS), "lecturas": quedan})
    return g


#: Sube si cambia lo que se guarda de cada archivo en la caché por archivo (`_LecturaC`).
_VERSION_LECTURAS = 1
#: Vueltas seguidas que una lectura se guarda sin que ningún archivo la use.
_EDAD_LECTURAS = 2


def _cargar(ruta: Path | None, version) -> dict | None:
    """Las lecturas guardadas en `ruta` si son de esta versión."""
    if ruta is None or not ruta.is_file():
        return None
    try:
        with ruta.open("rb") as fh:
            guardado = pickle.load(fh)
        return guardado["lecturas"] if guardado.get("version") == version else None
    except Exception:
        return None


def _guardar(ruta: Path, datos: dict) -> bool:
    try:
        temporal = ruta.with_name(ruta.name + ".tmp")
        with temporal.open("wb") as fh:
            pickle.dump(datos, fh, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(temporal, ruta)
        return True
    except OSError:
        return False


def firma_guardada(ruta: Path) -> str:
    """La firma del grafo guardado en `ruta`, leída de su archivo `.firma` sin abrir el pickle
    ("" si no hay): así se sabe barato si la caché vale (`flujo_aparte.al_dia`)."""
    try:
        return ruta.with_suffix(".firma").read_text("ascii").strip()
    except (OSError, ValueError):
        return ""


def _guardar_firma(ruta: Path, firma: str) -> None:
    try:
        temporal = ruta.with_name(ruta.stem + ".firma.tmp")
        temporal.write_text(firma, "ascii")
        os.replace(temporal, ruta.with_suffix(".firma"))
    except OSError:
        pass


def _cache(view) -> tuple[Path | None, str]:
    """Dónde se guarda el grafo de esta vista y la huella de los archivos de los que sale."""
    db = getattr(view.repo, "db", None)
    raiz = Path(view.root)
    if db is None or not raiz.is_dir():
        return None, ""
    todos = sorted(f.path for f in view.repo.files(None))
    huella = hashlib.sha1()
    huella.update(f"{VERSION_CACHE}|{raiz}".encode("utf-8", "replace"))
    for ruta in todos + sorted(x.relative_to(raiz).as_posix() for patron in ("*.spec", "*/*.spec")
                               for x in raiz.glob(patron)):
        try:
            st = os.stat(raiz / ruta)
        except OSError:
            continue
        huella.update(f"\n{ruta}|{st.st_mtime_ns}|{st.st_size}".encode("utf-8", "replace"))
    marca = hashlib.sha1("\n".join(todos).encode("utf-8", "replace")).hexdigest()[:8]
    return Path(db).with_name(f"{Path(db).stem}.flujo-{marca}.pickle"), huella.hexdigest()


def _construir(view, guardadas: dict | None = None, usadas: dict | None = None) -> Grafo:
    """El grafo desde el código; `guardadas` son lecturas por archivo de otra vez y en `usadas` quedan
    las de ésta (las que se guardarán)."""
    # Leer crea cientos de miles de objetos que viven hasta el final: el recolector los repasaba una y
    # otra vez sin soltar nada (casi un segundo en chimera).  No cambia el resultado.
    activo = gc.isenabled()
    gc.disable()
    try:
        return _construir_todo(view, guardadas, usadas)
    finally:
        if activo:
            gc.enable()


def _construir_todo(view, guardadas: dict | None, usadas: dict | None) -> Grafo:
    g = Grafo()
    p = _Proyecto(view, g, guardadas)
    if usadas is not None:
        p.usadas = usadas
    if not p.root.is_dir():
        return g
    py, llaves = _Python(p), _Llaves(p)
    qml = _Qml(p, llaves)
    for f in p.files:
        if f.kind is not Kind.SOURCE:
            continue
        lang = f.lang or (language_of(f.ext).name if language_of(f.ext) else "")
        if lang == "Python":
            py.leer(f)
        elif lang == "QML":
            qml.leer(f)
        elif lang in ("C/C++", "C#", "Java/Kotlin", _JS, "Go", "Rust", "Dart", "Swift", "PHP"):
            llaves.leer(f)
    llaves.repartir()
    py.recorrer()
    llaves.recorrer()
    qml.recorrer()
    _raices_qml(p, qml)
    qml.puentes(_contextos_qml(p, qml))
    _tuberias(p)
    _entradas_declaradas(p, py)
    for salidas in g.salidas.values():
        salidas.sort(key=lambda ll: (ll.archivo, ll.linea, ll.destino))
    return g


def _raices_qml(p: _Proyecto, qml: _Qml) -> None:
    """Un «Main.qml» escrito en el código que no es QML: esa vista la carga el programa."""
    for origen, archivo, linea, literal, renglon in p.qml_literales:
        destino = p.archivo_literal(literal, archivo, (".qml",))
        if len(destino) == 1:
            p.g.llamar(origen, destino[0], archivo, linea, "qml_bridge", renglon)
            qml.raices.append((origen, archivo, destino[0]))
        elif destino:
            p.g.no_resuelta(origen, literal, archivo, linea, "qml_bridge", renglon)


def _contextos_qml(p: _Proyecto, qml: _Qml) -> dict[str, dict[str, tuple[list, bool, bool]]]:
    """Qué objetos de Python/C++ ve cada vista por nombre (`app`, `ipc`…).

    Se ata primero por la función que pone el contexto y nombra la vista, luego por el archivo; si la
    vista se carga con una ruta que no está escrita, valen todos los `setContextProperty` del
    proyecto con ese nombre (cada uno es una línea literal que expone esa clase con ese nombre)."""
    raices = qml.raices
    por_raiz: dict[str, list] = {}
    for origen, archivo, destino in raices:
        mismos = [c for c in p.contextos if c[1] == origen] or [c for c in p.contextos if c[0] == archivo]
        por_raiz.setdefault(destino, []).extend(mismos)
    resultado: dict[str, dict[str, tuple[list, bool, bool]]] = {}

    def añadir(vista: str, contextos: list, atado: bool) -> None:
        tabla = resultado.setdefault(vista, {})
        for _archivo, _origen, nombre, clases, dudoso in contextos:
            previas, d, a = tabla.get(nombre, ([], False, atado))
            nuevas = previas + [c for c in clases if all(c[1] is not x[1] for x in previas)]
            tabla[nombre] = (nuevas, d or dudoso, a)

    for raiz, contextos in por_raiz.items():
        vistos, pila = {raiz}, [raiz]
        while pila:
            x = pila.pop()
            añadir(x, contextos, True)
            for hijo in qml.instancia.get(x, ()):
                if hijo not in vistos:
                    vistos.add(hijo)
                    pila.append(hijo)
    for vista in qml.archivos:
        tabla = resultado.setdefault(vista, {})
        for c in p.contextos:
            if c[2] not in tabla:
                añadir(vista, [x for x in p.contextos if x[2] == c[2]], False)
    return resultado


def _tuberias(p: _Proyecto) -> None:
    """El cliente que se conecta a la tubería «x» llega al servidor que escucha en «x»."""
    servidores: dict[str, list[str]] = {}
    for nombre, papel, pid in p.ipc:
        if papel == "servidor":
            servidores.setdefault(nombre, []).append(pid)
    for nombre, papel, pid in p.ipc:
        if papel == "cliente":
            for s in servidores.get(nombre, ()):
                paso = p.g.pasos[pid]
                p.g.llamar(pid, s, paso.archivo, paso.linea, "ipc", paso.prueba)


# ── lo público ──────────────────────────────────────────────────────────────
def _grafo(view) -> Grafo:
    g = getattr(view, "grafo_flujo", None)
    return g if isinstance(g, Grafo) else construir(view)


def entradas(view) -> list[Paso]:
    """Los arranques demostrados: los declarados (.spec, pyproject…), el del proyecto, el resto y las vistas raíz."""
    g = _grafo(view)
    principal = getattr(getattr(view, "entry", None), "path", None)
    accesorios = getattr(view, "accesorios", frozenset())
    ids = list(dict.fromkeys(g.entradas))
    raices = sorted({ll.destino for salidas in g.salidas.values() for ll in salidas
                     if ll.clase == "qml_bridge" and g.pasos.get(ll.destino) is not None
                     and g.pasos[ll.destino].tipo == "qml"})
    instanciadas = {ll.destino for salidas in g.salidas.values() for ll in salidas
                    if ll.clase == "import" and g.pasos.get(ll.origen, None) is not None
                    and g.pasos[ll.origen].archivo.endswith(".qml")}

    codigo = getattr(view, "by_path", {})

    def orden(pid: str) -> tuple:
        # Primero lo que el proyecto declara como su ejecutable (.spec, pyproject, package.json), luego su
        # arranque principal, luego el resto; pruebas y ejemplos al final.
        paso = g.pasos[pid]
        declarada = paso.archivo not in codigo
        return (not declarada, paso.archivo != principal, paso.archivo in accesorios, paso.archivo, paso.linea)

    salida = [g.pasos[i] for i in sorted((i for i in ids if i in g.pasos), key=orden)]
    salida += [g.pasos[r] for r in raices if r not in instanciadas and r not in ids]
    return salida


def flujo(view, entrada: str | None = None, profundidad: int = 8, limite: int = LIMITE_PASOS) -> Flujo:
    """El camino real desde `entrada` (id de paso o ruta de archivo), en el orden de las líneas."""
    g = _grafo(view)
    if entrada is None:
        todas = entradas(view)
        inicio = todas[0] if todas else None
    else:
        inicio = g.pasos.get(entrada)
        if inicio is None:
            candidatos = sorted((x for x in g.pasos.values() if x.archivo == entrada),
                                key=lambda x: (x.tipo != "entrada", x.id != entrada, x.linea))
            inicio = candidatos[0] if candidatos else None
    if inicio is None:
        return Flujo(None, {}, (), (), (), ())
    orden: list[str] = []
    vistos: set[str] = set()
    recortado = False
    pila: list[tuple[str, int]] = [(inicio.id, 0)]
    while pila:
        pid, nivel = pila.pop()
        if pid in vistos or pid not in g.pasos:
            continue
        if len(orden) >= limite:
            recortado = True
            break
        vistos.add(pid)
        orden.append(pid)
        if nivel >= profundidad:
            continue
        siguientes = []
        for ll in g.salidas.get(pid, ()):
            if ll.destino in vistos:
                continue
            if ll.clase == "import" and not g.ejecuta_al_importar(ll.destino) \
                    and not g.pasos.get(ll.destino, inicio).archivo.endswith(".qml"):
                continue
            if ll.clase == "qml_bridge" and g.pasos[pid].simbolo in ("<módulo>", "<archivo>") \
                    and g.pasos.get(ll.destino, inicio).tipo == "qml":
                # Un módulo que NOMBRA una vista en un dato (`qml="Main.qml"`) no la carga al importarse.
                continue
            siguientes.append(ll.destino)
        for d in reversed(list(dict.fromkeys(siguientes))):
            pila.append((d, nivel + 1))
    pasos = {pid: g.pasos[pid] for pid in orden}
    llamadas = tuple(ll for pid in orden for ll in g.salidas.get(pid, ()) if ll.destino in pasos)
    sin = tuple(ll for ll in g.sin if ll.origen in pasos)
    archivos = tuple(dict.fromkeys(g.pasos[pid].archivo for pid in orden))
    return Flujo(inicio, pasos, llamadas, tuple(orden), archivos, sin, recortado)


def detalle_archivo(view, ruta: str) -> dict:
    """Las funciones de un archivo, a quién llaman, quién les llama y lo que no se pudo resolver."""
    g = _grafo(view)
    propios = {pid for pid, paso in g.pasos.items() if paso.archivo == ruta}
    funciones = sorted((g.pasos[pid] for pid in propios), key=lambda x: (x.linea, x.id))
    llama_a = [ll for pid in sorted(propios) for ll in g.salidas.get(pid, ())]
    le_llaman = [ll for origen, salidas in g.salidas.items() if origen not in propios
                 for ll in salidas if ll.destino in propios]
    sin = [ll for ll in g.sin if ll.origen in propios]
    return {"archivo": ruta,
            "funciones": [asdict(x) for x in funciones],
            "llama_a": [asdict(x) for x in sorted(llama_a, key=lambda x: (x.linea, x.destino))],
            "le_llaman": [asdict(x) for x in sorted(le_llaman, key=lambda x: (x.archivo, x.linea))],
            "sin_resolver": [asdict(x) for x in sorted(sin, key=lambda x: x.linea)]}
