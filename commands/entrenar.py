"""
entrenar.py — enseña a Chimera, con proyectos reales, qué llamadas son de una librería y qué líneas
son puentes de framework, para que el diagrama de flujo no deje nada «Sin confirmar».

    python commands\\entrenar.py                     todos (registrados + los demás que haya)
    python commands\\entrenar.py ChessLab "C:\\x\\y"   sólo esos (nombre registrado o carpeta)
    python commands\\entrenar.py --sin-escribir       mide sin tocar patrones_aprendidos.json

Sólo lee los proyectos.  Los indexa en una carpeta temporal (CHIMERA_HOME) para no tocar la lista de
proyectos de la app.  De cada llamada sin confirmar busca, en líneas literales, de dónde sale su
cabeza (import, include, clase base o declaración); si sale de una librería con prueba (stdlib,
dependencia declarada o instalada, plataforma), propone la regla con su ejemplo archivo:línea.
"""
from __future__ import annotations

import ast
import builtins
import json
import os
import re
import shutil
import sys
import tempfile
import time
from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

RAIZ_CHIMERA = Path(__file__).resolve().parents[1]
JSON_SALIDA = RAIZ_CHIMERA / "core" / "analysis" / "patrones_aprendidos.json"

#: Los registrados en la app se leen de su registro; éstos son los demás suyos (si existen).
OTROS = [r"C:\Users\Pc\Desktop\Trading Bot", r"C:\Users\Pc\source\repos\AsistenciaQR",
         r"C:\Users\Pc\AndroidStudioProjects\Finance", r"C:\Users\Pc\AndroidStudioProjects\GymForce",
         r"C:\Users\Pc\AndroidStudioProjects\LockedInPro", r"C:\Users\Pc\AndroidStudioProjects\TuffAthlete",
         r"C:\Users\Pc\Desktop\NetMonitor", r"C:\Users\Pc\Desktop\analytics", r"C:\Users\Pc\Desktop\Dcm viewer",
         r"C:\Users\Pc\Desktop\CONSISTENT", r"C:\Users\Pc\Desktop\JMGlam", r"C:\Users\Pc\Desktop\CRYPTO BOT",
         r"C:\Users\Pc\Desktop\convertidor mp3", r"C:\Users\Pc\Desktop\LOCKEDIN", r"C:\Users\Pc\Desktop\SIGNAL",
         r"C:\Users\Pc\Desktop\Stoic", r"C:\Users\Pc\AndroidStudioProjects\Tuff",
         r"C:\Users\Pc\AndroidStudioProjects\PowerLifting"]

_PY, _JS, _KT, _CPP, _QML, _CS = "Python", "JavaScript/TypeScript", "Java/Kotlin", "C/C++", "QML", "C#"

#: Cómo se llama de cara al usuario cada librería conocida; el resto, con el nombre de su paquete.
NOMBRES = {"PySide6": "PySide6", "PySide2": "PySide2", "PyQt5": "Qt", "PyQt6": "Qt", "shiboken6": "PySide6",
           "fastapi": "FastAPI", "starlette": "FastAPI", "pydantic": "Pydantic", "sqlalchemy": "SQLAlchemy",
           "flet": "Flet", "numpy": "NumPy", "pandas": "pandas", "cv2": "OpenCV", "PIL": "Pillow",
           "chess": "python-chess", "electron": "Electron", "react": "React", "react-dom": "React",
           "react-router-dom": "React Router", "@tanstack/react-query": "TanStack Query", "axios": "axios",
           "express": "Express", "zustand": "Zustand", "vite": "Vite", "androidx.compose": "Compose",
           "androidx": "AndroidX", "android": "Android", "kotlinx.coroutines": "Coroutines",
           "kotlinx.serialization": "kotlinx.serialization", "io.github.jan": "Supabase",
           "io.ktor": "Ktor", "coil": "Coil", "org.junit": "JUnit", "com.google.firebase": "Firebase"}
#: Lo que viene con la plataforma: no hace falta declararlo en ningún manifiesto.
PLATAFORMA_KT = {"kotlin": "stdlib", "java": "stdlib", "javax": "stdlib", "android": "Android",
                 "androidx.compose": "Compose", "androidx": "AndroidX"}
NODE = frozenset("assert async_hooks buffer child_process cluster console constants crypto dgram dns domain "
                 "events fs fs/promises http http2 https inspector module net os path path/posix path/win32 "
                 "perf_hooks process punycode querystring readline repl stream stream/promises "
                 "string_decoder sys timers tls trace_events tty url util v8 vm wasi worker_threads "
                 "zlib".split())
CPP_STD = frozenset("algorithm any array atomic bitset cassert cctype cerrno cfloat charconv chrono cinttypes "
                    "climits clocale cmath codecvt compare complex concepts condition_variable csignal cstdarg "
                    "cstddef cstdint cstdio cstdlib cstring ctime cwchar deque exception execution filesystem "
                    "format forward_list fstream functional future initializer_list iomanip ios iosfwd "
                    "iostream istream iterator limits list locale map memory mutex new numbers numeric "
                    "optional ostream queue random ranges ratio regex scoped_allocator set shared_mutex "
                    "source_location span sstream stack stdexcept stop_token streambuf string string_view "
                    "system_error thread tuple type_traits typeindex typeinfo unordered_map unordered_set "
                    "utility valarray variant vector version math.h stdio.h stdlib.h string.h stdint.h "
                    "assert.h time.h".split())
WIN32 = frozenset("windows.h winsock2.h ws2tcpip.h shellapi.h shlobj.h dwmapi.h winuser.h tlhelp32.h psapi.h "
                  "wincrypt.h bcrypt.h winhttp.h wininet.h iphlpapi.h dbghelp.h objbase.h comdef.h".split())
#: Objetos globales del lenguaje: se usan sin import.  Sólo cuentan si el archivo no los redefine.
GLOBALES_JS = {**{n: "JavaScript" for n in "console JSON Math Object Array Promise Number String Date Map Set "
                  "WeakMap WeakSet RegExp Error Intl Reflect Symbol Proxy BigInt URL URLSearchParams "
                  "AbortController TextEncoder TextDecoder structuredClone setTimeout setInterval "
                  "clearTimeout clearInterval queueMicrotask globalThis fetch Blob FormData".split()},
               **{n: "DOM" for n in "document window localStorage sessionStorage navigator location history "
                  "requestAnimationFrame alert confirm WebSocket FileReader Image".split()},
               **{n: "Node" for n in "process Buffer require module __dirname".split()}}
#: Raíces de espacios de nombres que trae .NET.
DOTNET = frozenset(("System", "Microsoft", "Windows"))
#: Globales que devuelven lo que se les da o un módulo cualquiera (`require`, `Promise.race`, `Object.assign`).
PASA_JS = frozenset("require module JSON Promise Object Reflect structuredClone".split())
#: Donde el propio programa cuelga lo suyo (`window.api`, el preload de Electron).
VENTANA_JS = frozenset("window globalThis self".split())
GLOBALES_QML = {"console": "JavaScript", "JSON": "JavaScript", "Math": "JavaScript", "Qt": "Qt"}
#: Funciones que devuelven lo que se les da (o algo del propio proyecto): su resultado no prueba nada.
PASA_PY = frozenset("getattr next max min vars iter super type pickle.load pickle.loads copy.copy copy.deepcopy "
                    "random.choice random.choices random.sample functools.partial functools.reduce "
                    "operator.attrgetter operator.itemgetter typing.cast cast dataclasses.replace "
                    "importlib.import_module weakref.ref queue.Queue.get asyncio.gather".split())
SACA_PY = frozenset("get pop popitem setdefault popleft result load loads safe_load".split())
#: Módulos que sólo ordenan, combinan o guardan lo que reciben: recorrer su resultado no prueba nada.
GENERICOS_PY = frozenset("builtins itertools functools operator heapq bisect collections copy random typing "
                         "dataclasses queue weakref contextlib asyncio concurrent".split())
CONSTRUCTORES_PY = frozenset("open list dict set frozenset tuple str bytes bytearray sorted reversed enumerate "
                             "zip range int float bool memoryview".split())
TIPOS_PY = frozenset("list dict set frozenset tuple str bytes bytearray int float bool".split())
TIPOS_KT = frozenset("String Int Long Double Float Boolean Char Byte Short List MutableList Map MutableMap Set "
                     "MutableSet Array IntArray StringBuilder Pair Triple Sequence Regex".split())
FUNCIONES_KT = frozenset("listOf mutableListOf mapOf mutableMapOf setOf mutableSetOf arrayOf emptyList emptyMap "
                         "emptySet buildList buildMap StringBuilder Regex Pair arrayListOf hashMapOf "
                         "linkedMapOf".split())

# ── los puentes candidatos: sólo pasan al JSON los que aparecen en una línea real ──
_CAD = r"""['"`]"""
CANDIDATOS = [
    # Python · Qt
    ("py:senal_slot", _PY, "senal_slot", r"(?<![\w.])(?:self\.)?\w+(?:\.\w+)*\.\w+\.connect\(\s*(?P<destino>(?:self\.)?[A-Za-z_][\w.]*)\s*[,)]"),
    ("py:senal", _PY, "senal", r"^\s*(?P<destino>\w+)\s*=\s*(?:QtCore\.)?(?:Signal|pyqtSignal)\("),
    ("py:ranura", _PY, "ranura", r"^\s*@(?P<destino>(?:QtCore\.)?(?:Slot|pyqtSlot)\([^)]*\))"),
    ("py:emision", _PY, "emision", r"(?P<destino>(?:self\.)?\w+(?:\.\w+)*)\.emit\("),
    ("py:contexto_qml", _PY, "contexto_qml", r"setContextProperty\(\s*[\"'](?P<destino>\w+)[\"']"),
    ("py:propiedades_qml", _PY, "contexto_qml", r"setInitialProperties\(\s*\{\s*[\"'](?P<destino>\w+)[\"']"),
    ("py:tipo_qml", _PY, "tipo_qml", r"qmlRegister(?:Singleton)?Type\(.*[\"'](?P<destino>[A-Z]\w*)[\"']\s*(?:,[^,()]*)?\)"),
    ("py:modulo_qml", _PY, "tipo_qml", r"^\s*QML_IMPORT_NAME\s*=\s*[\"'](?P<destino>[^\"']+)"),
    ("py:vista_qml", _PY, "vista_qml", r"\.(?:load|loadFromModule|setSource)\(.*?[\"'](?P<destino>[\w/.\-]+\.qml)[\"']"),
    ("py:propiedad_qml", _PY, "propiedad_qml", r"^\s*(?P<destino>\w+)\s*=\s*(?:QtCore\.)?(?:Property|pyqtProperty)\("),
    # Python · web, procesos, datos
    ("py:ruta_http", _PY, "ruta_http", r"^\s*@\w+\.(?P<metodo>get|post|put|delete|patch|websocket)\(\s*f?[\"'](?P<destino>[^\"']*)[\"']"),
    ("py:ruta_flask", _PY, "ruta_http", r"^\s*@\w+\.route\(\s*f?[\"'](?P<destino>[^\"']+)[\"']"),
    ("py:prefijo_http", _PY, "ruta_http", r"APIRouter\([^)]*prefix\s*=\s*[\"'](?P<destino>[^\"']+)"),
    ("py:incluye_router", _PY, "ruta_http", r"\.include_router\(\s*(?P<destino>[\w.]+)"),
    ("py:http_cliente", _PY, "http_cliente", r"\b(?:requests|httpx)\.(?P<metodo>get|post|put|delete|patch)\(\s*f?[\"'](?P<destino>[^\"'{]+)"),
    ("py:urlopen", _PY, "http_cliente", r"urlopen\(\s*f?[\"'](?P<destino>[^\"'{]+)"),
    ("py:websocket", _PY, "websocket", r"(?:websockets\.connect|WebSocketApp)\(\s*f?[\"'](?P<destino>[^\"'{]+)"),
    ("py:proceso", _PY, "proceso", r"\bsubprocess\.(?:run|Popen|call|check_call|check_output)\(\s*\[?\s*(?P<destino>sys\.executable|[\"'][^\"']+[\"'])"),
    ("py:qprocess", _PY, "proceso", r"QProcess\.(?:startDetached|execute)\(\s*(?P<destino>sys\.executable|[\"'][^\"']+[\"'])"),
    ("py:startfile", _PY, "proceso", r"\bos\.(?:startfile|system)\(\s*(?P<destino>[\"'][^\"']+[\"'])"),
    ("py:sqlite", _PY, "datos", r"\bsqlite3\.connect\(\s*f?[\"'](?P<destino>[^\"']+)"),
    ("py:ipc_servidor", _PY, "ipc_servidor", r"QLocalServer\(\)\.listen\(\s*[\"'](?P<destino>[^\"']+)[\"']"),
    ("py:ipc_cliente", _PY, "ipc_cliente", r"\.connectToServer\(\s*[\"'](?P<destino>[^\"']+)[\"']"),
    # JavaScript / TypeScript · Electron, web
    ("js:ipc_servidor", _JS, "ipc_servidor", r"\bipcMain\.(?:handle|handleOnce|on|once)\(\s*" + _CAD + r"(?P<destino>[^'\"`]+)"),
    ("js:ipc_cliente", _JS, "ipc_cliente", r"\bipcRenderer\.(?:invoke|send|sendSync|on|once|postMessage)\(\s*" + _CAD + r"(?P<destino>[^'\"`]+)"),
    ("js:ipc_envio", _JS, "ipc_envio", r"\bwebContents\.send\(\s*" + _CAD + r"(?P<destino>[^'\"`]+)"),
    ("js:puente_contexto", _JS, "puente_contexto", r"\bcontextBridge\.exposeInMainWorld\(\s*" + _CAD + r"(?P<destino>[^'\"`]+)"),
    ("js:ventana", _JS, "ventana", r"\bnew\s+(?P<destino>BrowserWindow|BrowserView|WebContentsView)\("),
    ("js:vista", _JS, "vista", r"\.(?:loadFile|loadURL)\(.*?" + _CAD + r"(?P<destino>[^'\"`]+\.html|https?://[^'\"`$]+)"),
    ("js:fetch", _JS, "http_cliente", r"(?<![\w$.])fetch\(\s*" + _CAD + r"(?P<destino>[^'\"`$]+)"),
    ("js:axios", _JS, "http_cliente", r"\baxios\.(?P<metodo>get|post|put|delete|patch)\(\s*" + _CAD + r"(?P<destino>[^'\"`$]+)"),
    ("js:ruta_http", _JS, "ruta_http", r"\b(?:app|router|server|\w+Router)\.(?P<metodo>get|post|put|delete|patch|all)\(\s*" + _CAD + r"(?P<destino>/[^'\"`]*)" + _CAD + r"\s*,"),
    ("js:proceso", _JS, "proceso", r"(?:^|[^.\w$]|child_process\.)(?:spawn|spawnSync|execFile|execFileSync|exec|execSync|fork)\(\s*" + _CAD + r"(?P<destino>[^'\"`]+)"),
    ("js:websocket", _JS, "websocket", r"\bnew\s+WebSocket(?:Server)?\(\s*" + _CAD + r"(?P<destino>[^'\"`$]+)"),
    ("js:socket_io", _JS, "websocket", r"(?<![\w$.])io\(\s*" + _CAD + r"(?P<destino>[^'\"`]+)"),
    ("js:evento_socket", _JS, "evento_socket", r"\b(?:socket|io|ws)\.(?:on|emit|once)\(\s*" + _CAD + r"(?P<destino>[^'\"`]+)"),
    ("js:ruta_ui", _JS, "ruta_ui", r"<Route\b[^>]*\bpath=[{'\"`]+(?P<destino>[^'\"`}]+)"),
    ("js:sqlite", _JS, "datos", r"\bnew\s+(?:sqlite3\.)?Database\(\s*" + _CAD + r"(?P<destino>[^'\"`]+)"),
    # QML
    ("qml:senal", _QML, "senal", r"^\s*signal\s+(?P<destino>\w+)"),
    ("qml:manejador", _QML, "ranura", r"^\s*function\s+(?P<destino>on[A-Z]\w*)\s*\("),
    ("qml:vista", _QML, "vista_qml", r"\bsource:\s*[\"'](?P<destino>[\w/.\-]+\.qml)[\"']"),
    # C/C++ · Qt y Win32
    ("cpp:senal_slot", _CPP, "senal_slot", r"\bconnect\(\s*[^,;]+,\s*&[\w:]+\s*,\s*[^,;]+,\s*&(?P<destino>\w+(?:::\w+)+)"),
    ("cpp:senal_lambda", _CPP, "senal_slot", r"\bconnect\(\s*[^,;]+,\s*&(?P<destino>\w+(?:::\w+)+)\s*,\s*(?:[\w&>*-]+\s*,\s*)?\["),
    ("cpp:slot_antiguo", _CPP, "senal_slot", r"\bSLOT\(\s*(?P<destino>\w+)"),
    ("cpp:emision", _CPP, "emision", r"\bemit\s+(?P<destino>(?:[\w]+(?:->|\.))*\w+)\s*\("),
    ("cpp:temporizador", _CPP, "senal_slot", r"QTimer::singleShot\(\s*[^,]+,\s*(?:this\s*,\s*)?&(?P<destino>\w+(?:::\w+)+)"),
    ("cpp:invocable_qml", _CPP, "invocable_qml", r"\bQ_INVOKABLE\s+[\w:<>*&,\s]+?\b(?P<destino>\w+)\s*\("),
    ("cpp:propiedad_qml", _CPP, "propiedad_qml", r"\bQ_PROPERTY\(\s*[\w:<>*]+\s+(?P<destino>\w+)"),
    ("cpp:contexto_qml", _CPP, "contexto_qml", r"setContextProperty\(\s*(?:QStringLiteral\()?\s*\"(?P<destino>\w+)\""),
    ("cpp:http_cliente", _CPP, "http_cliente", r"QUrl\(\s*(?:QStringLiteral\(|u)?\s*\"(?P<destino>https?://[^\"]+)\""),
    ("cpp:websocket", _CPP, "websocket", r"\"(?P<destino>wss?://[^\"]+)\""),
    ("cpp:ipc_servidor", _CPP, "ipc_servidor", r"QLocalServer::removeServer\(\s*(?:QStringLiteral\()?\s*\"(?P<destino>[^\"]+)\""),
    ("cpp:ipc_cliente", _CPP, "ipc_cliente", r"connectToServer\(\s*(?:QStringLiteral\()?\s*\"(?P<destino>[^\"]+)\""),
    ("cpp:tuberia", _CPP, "ipc_servidor", r"CreateNamedPipe\w*\(\s*L?\"(?P<destino>[^\"]+)\""),
    ("cpp:datos", _CPP, "datos", r"QSqlDatabase::addDatabase\(\s*(?:QStringLiteral\()?\s*\"(?P<destino>[^\"]+)\""),
    ("cpp:proceso", _CPP, "proceso", r"QProcess::(?:startDetached|execute)\(\s*(?:QStringLiteral\()?\s*(?P<destino>\"[^\"]+\"|\w+)"),
    ("cpp:shell", _CPP, "proceso", r"ShellExecute\w*\([^,]*,\s*L?\"\w+\"\s*,\s*(?P<destino>L?\"[^\"]+\"|\w+)"),
    # Kotlin · Android, Compose
    ("kt:ruta_http", _KT, "http_cliente", r"@(?P<metodo>GET|POST|PUT|DELETE|PATCH)\(\s*\"(?P<destino>[^\"]*)\""),
    ("kt:ruta_ui", _KT, "ruta_ui", r"\bcomposable\(\s*(?:route\s*=\s*)?\"(?P<destino>[^\"$]+)"),
    ("kt:navegar", _KT, "ruta_ui", r"\.navigate\(\s*\"(?P<destino>[^\"$]+)"),
    ("kt:actividad", _KT, "actividad", r"\bIntent\(\s*[\w@.]+\s*,\s*(?P<destino>\w+)::class\.java"),
    ("kt:viewmodel", _KT, "viewmodel", r"(?:viewModel|hiltViewModel|viewModels)<\s*(?P<destino>\w+)\s*>"),
    ("kt:viewmodel_tipo", _KT, "viewmodel", r"\b\w+\s*:\s*(?P<destino>\w+ViewModel)\s*=\s*viewModel\("),
    ("kt:supabase", _KT, "datos", r"\.from\(\s*\"(?P<destino>[^\"]+)\"\s*\)"),
    ("kt:firestore", _KT, "datos", r"\.collection\(\s*\"(?P<destino>[^\"]+)\""),
    ("kt:room", _KT, "datos", r"@Query\(\s*\"(?P<destino>[^\"]+)\""),
    ("kt:url", _KT, "http_cliente", r"\.url\(\s*\"(?P<destino>https?://[^\"$]+)"),
    # C#
    ("cs:proceso", _CS, "proceso", r"\bProcess\.Start\(\s*(?:new\s+ProcessStartInfo\(\s*)?@?\"(?P<destino>[^\"]+)\""),
    ("cs:http_cliente", _CS, "http_cliente", r"\.(?P<metodo>Get|Post|Put|Delete)(?:Async|StringAsync|FromJsonAsync)\(\s*\$?@?\"(?P<destino>[^\"{]+)"),
    ("cs:tuberia", _CS, "ipc", r"NamedPipe(?:Server|Client)Stream\(\s*(?:\"\.\"\s*,\s*)?\"(?P<destino>[^\"]+)\""),
    ("cs:evento", _CS, "senal_slot", r"\.\w+\s*\+=\s*(?P<destino>[A-Za-z_]\w*)\s*;"),
]


# ════════════════════════════════════════════════════════════════════════════
#  Pruebas literales: de dónde sale la cabeza de una llamada
# ════════════════════════════════════════════════════════════════════════════
@dataclass
class Origen:
    """De dónde sale la cabeza de una llamada y la línea que lo demuestra."""
    origen: str
    linea: int
    literal: str
    archivo: str = ""


def _partes(destino: str) -> tuple[list[str], str] | None:
    """«?self.canvas.configure» → (["self", "canvas", "configure"], «.»); None si no es una cadena simple."""
    d = destino.lstrip("?").strip()
    if d.startswith("emit ") or "->" in d and re.search(r"\w->[A-Z]", d) or " " in d:
        return None
    d = d.lstrip("&").replace("?.", ".")
    sep = "::" if "::" in d and "." not in d and "->" not in d else "."
    d = d.replace("->", ".")
    if re.search(r"[\[\](){}<>,:]", d.replace("::", "")):
        return None
    partes = [p for p in d.split(sep)]
    if not all(re.fullmatch(r"[A-Za-z_$][\w$]*", p) for p in partes):
        return None
    return partes, sep


class _LectorPy:
    """Python con `ast`: imports, clases, ámbitos y lo que se asigna a cada nombre."""

    def __init__(self, texto: str, ruta: str = "", buscar=None):
        self.ruta = ruta
        #: (lector, nombre de clase) → (lector de su archivo, ClassDef): sigue una base del proyecto.
        self.buscar = buscar
        self.lineas = texto.splitlines()
        self.arbol = ast.parse(texto)
        self.imports: dict[str, list[tuple[str, int]]] = defaultdict(list)
        self.ambitos: list[ast.AST] = []
        for n in ast.walk(self.arbol):
            if isinstance(n, ast.Import):
                for a in n.names:
                    self.imports[a.asname or a.name.split(".")[0]].append((a.name if a.asname else a.name.split(".")[0], n.lineno))
            elif isinstance(n, ast.ImportFrom):
                base = "." * n.level + (n.module or "")
                for a in n.names:
                    self.imports[a.asname or a.name].append((base, n.lineno))
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
                self.ambitos.append(n)

    def renglon(self, linea: int) -> str:
        return self.lineas[linea - 1].strip() if 0 < linea <= len(self.lineas) else ""

    def _dentro(self, linea: int, tipos) -> list[ast.AST]:
        return sorted((n for n in self.ambitos if isinstance(n, tipos)
                       and n.lineno <= linea <= (n.end_lineno or n.lineno)), key=lambda n: -n.lineno)

    def origen(self, partes: list[str], linea: int) -> Origen | None:
        cabeza = partes[0]
        if cabeza in ("self", "cls"):
            clases = self._dentro(linea, ast.ClassDef)
            return self._de_clase(clases[0], partes[1:], 0) if clases and len(partes) >= 2 else None
        if len(partes) == 1:
            # Llamar a un nombre a secas sólo es externo si el nombre se importó tal cual.
            return self._import(cabeza)
        ambitos = self._dentro(linea, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda))
        return self._nombre(cabeza, ambitos, 0)

    def _import(self, nombre: str) -> Origen | None:
        vistos = {m for m, _ in self.imports.get(nombre, ())}
        if len(vistos) != 1:
            return None
        modulo, linea = self.imports[nombre][0]
        return None if modulo.startswith(".") else Origen(modulo, linea, self.renglon(linea))

    def _nombre(self, nombre: str, ambitos: list, prof: int) -> Origen | None:
        """Todas las veces que el ámbito liga `nombre` deben decir el mismo origen."""
        if prof > 4:
            return None
        for i, ambito in enumerate(ambitos + [self.arbol]):
            ligas = list(self._ligaduras(ambito, nombre))
            if not ligas:
                continue
            hallados = [self._valor(tipo, v, linea, ambitos[i:] if ambito is not self.arbol else [], prof)
                        for tipo, v, linea in ligas]
            if any(h is None for h in hallados) or len({h.origen for h in hallados}) != 1:
                return None
            return hallados[0]
        return None

    def _ligaduras(self, ambito, nombre: str):
        if isinstance(ambito, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            a = ambito.args
            for arg in a.posonlyargs + a.args + a.kwonlyargs + [x for x in (a.vararg, a.kwarg) if x]:
                if arg.arg == nombre:
                    yield ("anot", arg.annotation, arg.lineno)
        cuerpo = ambito.body if isinstance(ambito.body, list) else [ambito.body]
        pila = list(cuerpo)
        while pila:
            n = pila.pop()
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
                if getattr(n, "name", None) == nombre:
                    yield ("?", None, n.lineno)
                continue
            if isinstance(n, ast.Assign):
                for t, v in _pares(n):
                    if isinstance(t, ast.Name) and t.id == nombre:
                        yield ("valor", v, n.lineno) if v is not None else ("?", None, n.lineno)
            elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and n.target.id == nombre:
                yield ("anot", n.annotation, n.lineno)
            elif isinstance(n, ast.NamedExpr) and n.target.id == nombre:
                yield ("valor", n.value, n.lineno)
            elif isinstance(n, (ast.With, ast.AsyncWith)):
                for it in n.items:
                    if isinstance(it.optional_vars, ast.Name) and it.optional_vars.id == nombre:
                        yield ("valor", it.context_expr, n.lineno)
            elif isinstance(n, (ast.For, ast.AsyncFor, ast.comprehension)) and any(
                    isinstance(x, ast.Name) and x.id == nombre for x in ast.walk(n.target)):
                simple = isinstance(n.target, ast.Name)
                yield ("iter", n.iter, getattr(n, "lineno", n.iter.lineno)) if simple else ("?", None, 0)
            elif isinstance(n, ast.ExceptHandler) and n.name == nombre:
                yield ("anot", n.type, n.lineno)
            elif isinstance(n, (ast.Global, ast.Nonlocal)) and nombre in n.names:
                yield ("?", None, n.lineno)
            elif isinstance(n, (ast.Import, ast.ImportFrom)):
                for a in n.names:
                    local = a.asname or (a.name.split(".")[0] if isinstance(n, ast.Import) else a.name)
                    if local == nombre:
                        base = ("." * n.level + (n.module or "")) if isinstance(n, ast.ImportFrom) else \
                            (a.name if a.asname else a.name.split(".")[0])
                        yield ("modulo", base, n.lineno)
            pila.extend(ast.iter_child_nodes(n))

    def _valor(self, tipo: str, v, linea: int, ambitos: list, prof: int) -> Origen | None:
        if tipo == "?":
            return None
        if tipo == "modulo":
            return None if v.startswith(".") else Origen(v, linea, self.renglon(linea))
        if tipo == "anot":
            return self._anotacion(v, linea, ambitos, prof) if v is not None else None
        if tipo == "iter":
            # `for m in re.finditer(…)`: lo que da una librería al recorrerla es suyo, salvo las que
            # sólo reparten lo que se les pasa (sorted, itertools, random…).
            nombre = _punteado(v.func) if isinstance(v, ast.Call) else None
            if not nombre or "." not in nombre or nombre.split(".")[0] in GENERICOS_PY:
                return None
            o = self._expr(v, linea, ambitos, prof)
            return o if o is not None and o.origen.split(".")[0] not in GENERICOS_PY else None
        return self._expr(v, linea, ambitos, prof)

    def _anotacion(self, a, linea: int, ambitos: list, prof: int) -> Origen | None:
        if isinstance(a, ast.Subscript):
            return self._anotacion(a.value, linea, ambitos, prof)
        if isinstance(a, ast.BinOp):
            lados = [x for x in (a.left, a.right) if not (isinstance(x, ast.Constant) and x.value is None)]
            hallados = [self._anotacion(x, linea, ambitos, prof) for x in lados]
            if hallados and all(hallados) and len({h.origen for h in hallados}) == 1:
                return hallados[0]
            return None
        nombre = _punteado(a)
        if not nombre:
            return None
        if nombre in TIPOS_PY and not self.imports.get(nombre):
            return Origen("builtins", linea, self.renglon(linea))
        return self._nombre(nombre.split(".")[0], ambitos, prof + 1) or self._import(nombre.split(".")[0])

    def _expr(self, e, linea: int, ambitos: list, prof: int) -> Origen | None:
        if isinstance(e, ast.Await):
            e = e.value
        if isinstance(e, (ast.List, ast.ListComp, ast.Dict, ast.DictComp, ast.Set, ast.SetComp, ast.JoinedStr,
                          ast.Tuple)) or isinstance(e, ast.Constant) and isinstance(e.value, (str, bytes)):
            return Origen("builtins", linea, self.renglon(linea))
        if isinstance(e, ast.IfExp):
            a, b = self._expr(e.body, linea, ambitos, prof), self._expr(e.orelse, linea, ambitos, prof)
            return a if a and b and a.origen == b.origen else None
        if isinstance(e, ast.Call):
            nombre = _punteado(e.func)
            # Lo que se saca de un contenedor o se deserializa es lo que se metió: no prueba el tipo.
            if not nombre or nombre in PASA_PY or nombre.split(".")[-1] in SACA_PY:
                return None
            cabeza = nombre.split(".")[0]
            if "." not in nombre and nombre in CONSTRUCTORES_PY and not self._ligado(nombre, ambitos):
                return Origen("builtins", linea, self.renglon(linea))
            o = self._nombre(cabeza, ambitos, prof + 1) if self._ligado(cabeza, ambitos) else self._import(cabeza)
            return Origen(o.origen, linea, self.renglon(linea)) if o else None
        if isinstance(e, (ast.Name, ast.Attribute)):
            nombre = _punteado(e)
            if not nombre:
                return None
            o = self._nombre(nombre.split(".")[0], ambitos, prof + 1) or self._import(nombre.split(".")[0])
            return Origen(o.origen, linea, self.renglon(linea)) if o else None
        return None

    def _ligado(self, nombre: str, ambitos: list) -> bool:
        return any(any(True for _ in self._ligaduras(a, nombre)) for a in ambitos + [self.arbol])

    def _de_clase(self, clase: ast.ClassDef, resto: list[str], prof: int) -> Origen | None:
        propios = {n.name for n in clase.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
        propios |= {t.id for n in clase.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
        propios |= {n.target.id for n in clase.body if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name)}
        if len(resto) == 1:
            # `self.metodo()` que la clase no define: viene de su base, y la base debe ser externa.
            if resto[0] in propios or not clase.bases:
                return None
            hallados = [self._base(b, resto, prof) for b in clase.bases]
            if any(h is None for h in hallados) or len({h.origen for h in hallados}) != 1:
                return None
            return hallados[0]
        attr = resto[0]
        valores = []
        for n in ast.walk(clase):
            if isinstance(n, ast.Assign):
                for t, v in _pares(n):
                    if isinstance(t, ast.Attribute) and t.attr == attr and isinstance(t.value, ast.Name) \
                            and t.value.id == "self":
                        valores.append(("valor", v, n.lineno) if v is not None else ("?", None, n.lineno))
            elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Attribute) and n.target.attr == attr \
                    and isinstance(n.target.value, ast.Name) and n.target.value.id == "self":
                valores.append(("anot", n.annotation, n.lineno))
        if not valores or len(resto) > 2:
            return None
        hallados = [self._valor(t, v, l, self._dentro(l, (ast.FunctionDef, ast.AsyncFunctionDef)), prof)
                    for t, v, l in valores]
        if any(h is None for h in hallados) or len({h.origen for h in hallados}) != 1:
            return None
        return hallados[0]

    def _base(self, b, resto: list[str] | None = None, prof: int = 0) -> Origen | None:
        """La base es externa (su import lo dice) o del proyecto: entonces se sigue en su archivo."""
        nombre = _punteado(b)
        if not nombre or prof > 6:
            return None
        hallada = self.buscar(self, nombre) if resto is not None and self.buscar and "." not in nombre else None
        if hallada:
            return hallada[0]._de_clase(hallada[1], resto, prof + 1)
        o = self._import(nombre.split(".")[0])
        return Origen(o.origen, b.lineno, self.renglon(b.lineno), self.ruta) if o else None


def _pares(n: ast.Assign):
    """(destino, valor) de una asignación; `a, b = x, y` se reparte, `a, b = f()` da valor None.

    `x = None` no se cuenta: sobre None no se llama a ningún método, así que no cambia el tipo."""
    for t in n.targets:
        if isinstance(t, (ast.Tuple, ast.List)):
            if isinstance(n.value, (ast.Tuple, ast.List)) and len(n.value.elts) == len(t.elts):
                for a, b in zip(t.elts, n.value.elts):
                    if not (isinstance(b, ast.Constant) and b.value is None):
                        yield a, b
            else:
                for a in ast.walk(t):
                    yield a, None
        elif not (isinstance(n.value, ast.Constant) and n.value.value is None):
            yield t, n.value


def _punteado(e) -> str | None:
    partes = []
    while isinstance(e, ast.Attribute):
        partes.append(e.attr)
        e = e.value
    if isinstance(e, ast.Name):
        partes.append(e.id)
        return ".".join(reversed(partes))
    return None


class _LectorTexto:
    """JavaScript/TypeScript, Kotlin y C/C++: imports e includes, y declaraciones literales."""

    def __init__(self, texto: str, lang: str, compania: str = "", espacios: frozenset = frozenset()):
        self.texto, self.lang = texto, lang
        self.lineas = texto.splitlines()
        self.compania = compania           # la cabecera de un .cpp: sus miembros se declaran allí
        self.espacios = espacios           # C#: los `namespace` del propio proyecto
        self.imports: dict[str, list[tuple[str, int]]] = defaultdict(list)
        self._cache: dict[str, Origen | None] = {}
        self._lineas_de: dict[int, list[int]] = {}
        self.sentencias: dict[int, str] = {}      # un import de varias líneas, en una
        if lang == _JS:
            self._imports_js()
        elif lang == _KT:
            for m in re.finditer(r"^\s*import\s+([\w.]+)(?:\s+as\s+(\w+))?", texto, re.M):
                if not m.group(1).endswith("*"):
                    self.imports[m.group(2) or m.group(1).rsplit(".", 1)[-1]].append((m.group(1), self._n(m.start())))
        self.usings = [(m.group(1), self._n(m.start())) for m in
                       re.finditer(r"^\s*using\s+(?:static\s+)?([\w.]+)\s*;", texto, re.M)] if lang == _CS else []

    def _n(self, pos: int) -> int:
        return bisect_right(self._saltos(self.texto), pos) + 1

    def _saltos(self, texto: str) -> list[int]:
        clave = id(texto)
        if clave not in self._lineas_de:
            self._lineas_de[clave] = [m.start() for m in re.finditer("\n", texto)]
        return self._lineas_de[clave]

    def renglon(self, linea: int) -> str:
        return self.lineas[linea - 1].strip() if 0 < linea <= len(self.lineas) else ""

    def _imports_js(self) -> None:
        for m in re.finditer(r"^\s*import\s+(?:type\s+)?(?:([\w$]+)\s*,?\s*)?(?:\{([^}]*)\})?\s*(?:\*\s*as\s+([\w$]+))?"
                             r"\s*from\s*['\"]([^'\"]+)['\"]", self.texto, re.M):
            n = self._n(m.start())
            self.sentencias[n] = " ".join(m.group(0).split())
            for local in [m.group(1), m.group(3)] + _llaves(m.group(2), " as "):
                if local:
                    self.imports[local].append((m.group(4), n))
        for m in re.finditer(r"(?:const|let|var)\s+(?:([\w$]+)|\{([^}]*)\})\s*=\s*require\(\s*['\"]([^'\"]+)['\"]\s*\)",
                             self.texto):
            n = self._n(m.start())
            self.sentencias[n] = " ".join(m.group(0).split())
            for local in [m.group(1)] + _llaves(m.group(2), ":"):
                if local:
                    self.imports[local].append((m.group(3), n))

    def _import(self, nombre: str) -> Origen | None:
        vistos = {m for m, _ in self.imports.get(nombre, ())}
        if len(vistos) != 1:
            return None
        modulo, linea = self.imports[nombre][0]
        return Origen(modulo, linea, self.renglon(linea))

    def origen(self, partes: list[str], sep: str, linea: int, clases_proyecto: set[str]) -> Origen | None:
        clave = f"{'.'.join(partes[:-1])}|{linea if partes[0] in ('super', 'base') else ''}"
        if clave not in self._cache:
            self._cache[clave] = self._origen(partes, sep, linea, clases_proyecto)
        return self._cache[clave]

    def _origen(self, partes: list[str], sep: str, linea: int, clases: set[str]) -> Origen | None:
        cabeza = partes[0]
        if len(partes) == 1:
            return self._import(cabeza)
        if self.lang == _JS:
            if cabeza == "this":
                return self._js_valores(rf"\bthis\.{re.escape(partes[1])}", "", clases) if len(partes) == 3 else None
            # `window.api.x()` es el puente del preload: del proyecto, no del navegador.
            directo = len(partes) == 2 or cabeza not in VENTANA_JS
            return self._import(cabeza) or (self._js_global(cabeza) if directo else None) or self._js_valores(
                rf"(?<![\w$.]){re.escape(cabeza)}", cabeza, clases)
        if self.lang == _KT:
            if cabeza == "super" and len(partes) == 2:
                return self._kt_super(linea)
            return self._import(cabeza) or self._kt_tipo(cabeza, clases)
        if self.lang == _CPP:
            if sep == "::":
                return self._cpp_tipo_nombre(cabeza, clases, 0, "")
            return self._cpp_decl(cabeza, clases) if len(partes) == 2 else None
        if self.lang == _CS:
            return self._cs(partes, linea, clases)
        return None

    # ── C# ──────────────────────────────────────────────────────────────────
    def _cs(self, partes: list[str], linea: int, clases: set[str]) -> Origen | None:
        """`MessageBox.Show`, `base.OnClosed`, `panel.Children.Add`: el tipo escrito, del proyecto o no."""
        cabeza, n = partes[0], re.escape(partes[0])
        if cabeza == "this":
            return None              # campos de XAML (x:Name) o heredados: no se sabe cuál
        if cabeza == "base":
            previas = list(re.finditer(r"\bclass\s+\w+(?:<[^>]*>)?\s*:\s*([\w.]+)", "\n".join(self.lineas[:linea])))
            return self._cs_tipo(previas[-1].group(1), clases) if previas else None
        tipos = []
        for m in re.finditer(rf"(?<![\w.])(var|[A-Z][\w.]*(?:<[^;=()]*?>)?\??)\s+{n}\s*(?=[=;,)])", self.texto):
            tipo = m.group(1)
            if tipo == "var":
                nuevo = re.match(r"\s*=\s*new\s+([\w.]+)", self.texto[m.end():m.end() + 120])
                if not nuevo:
                    return None
                tipo = nuevo.group(1)
            tipos.append(tipo.split("<")[0].rstrip("?"))
        if not tipos:
            # Sin variable con ese nombre: `MessageBox.Show`, un tipo usado tal cual.
            return self._cs_tipo(cabeza, clases) if cabeza[:1].isupper() else None
        hallados = [self._cs_tipo(t, clases) for t in tipos]
        if any(h is None for h in hallados) or len({h.origen for h in hallados}) != 1:
            return None
        return hallados[0]

    def _cs_tipo(self, tipo: str, clases: set[str]) -> Origen | None:
        """Un tipo que el proyecto no define, en un archivo cuyos `using` de fuera son todos de .NET."""
        corto = tipo.split(".")[-1]
        if corto in clases:
            return Origen("proyecto:" + corto, 0, "")
        if "." in tipo:
            return Origen(tipo.rsplit(".", 1)[0], 0, tipo) if tipo.split(".")[0] in DOTNET else None
        fuera = [(ns, ln) for ns, ln in self.usings
                 if not any(ns == e or ns.startswith(e + ".") for e in self.espacios)]
        if not fuera or any(ns.split(".")[0] not in DOTNET for ns, _ in fuera):
            return None
        # Se sabe que es de .NET, no de cuál de sus `using`: el origen es sólo la raíz.
        ns, ln = min(fuera, key=lambda x: x[0].split(".")[0] != "System")
        return Origen(ns.split(".")[0], ln, self.renglon(ln))

    # ── JavaScript / TypeScript ─────────────────────────────────────────────
    def _js_global(self, nombre: str) -> Origen | None:
        if nombre not in GLOBALES_JS or re.search(rf"(?:const|let|var|function|class)\s+{re.escape(nombre)}\b|"
                                                  rf"[(,]\s*{re.escape(nombre)}\s*[,)=:]", self.texto):
            return None
        m = re.search(rf"(?<![\w$.]){re.escape(nombre)}\s*[.(]", self.texto)
        return Origen(nombre, self._n(m.start()), self.renglon(self._n(m.start()))) if m else None

    def _js_valores(self, izquierda: str, nombre: str, clases: set[str]) -> Origen | None:
        if nombre:
            # Un parámetro, un `for…of` o una desestructuración: su tipo no está escrito.
            n = re.escape(nombre)
            if re.search(rf"(?:function\s*[\w$]*\s*\(|\()[^()]*?(?<![\w$.]){n}\b[^()]*\)\s*(?:=>|\{{|:)|"
                         rf"(?<![\w$.]){n}\s*=>|for\s*\(\s*(?:const|let|var)\s+{n}\s+(?:of|in)\b|"
                         rf"[\[{{][^\]}}=]*(?<![\w$.:]){n}\b[^\]}}=]*[\]}}]\s*=(?!=)", self.texto):
                return None
        hallados = []
        for m in re.finditer(rf"(?:(?:const|let|var)\s+)?{izquierda}\s*(?::\s*(?P<tipo>[\w$.<>\[\]| ]+?))?\s*=(?![=>])\s*"
                             rf"(?P<expr>[^;\n]+)", self.texto):
            n = self._n(m.start())
            h = self._js_expr(m.group("expr").strip(), m.group("tipo"), clases)
            if h is None:
                return None
            hallados.append(Origen(h, n, self.renglon(n)))
        if not hallados or len({h.origen for h in hallados}) != 1:
            return None
        return hallados[0]

    def _js_expr(self, expr: str, tipo: str | None, clases: set[str]) -> str | None:
        if tipo:
            t = tipo.strip().split("<")[0].split("|")[0].strip()
            o = self._import(t.split(".")[0])
            if o:
                return o.origen
            return t if t in GLOBALES_JS else None
        expr = re.sub(r"^await\s+", "", expr)
        if expr.startswith("["):
            return "Array"
        if expr[:1] in "'\"`":
            return "String"
        m = re.match(r"new\s+([\w$]+)", expr)
        if m:
            o = self._import(m.group(1))
            return o.origen if o else (m.group(1) if m.group(1) in GLOBALES_JS and m.group(1) not in clases else None)
        m = re.match(r"([\w$]+)(?:\??\.[\w$]+)*\s*\(", expr)
        if m:
            o = self._import(m.group(1))
            if o:
                return o.origen
            cabeza = m.group(1)
            if cabeza not in GLOBALES_JS or cabeza in PASA_JS or not self._js_global(cabeza):
                return None
            return None if cabeza in VENTANA_JS and expr.count(".", 0, m.end()) > 1 else cabeza
        return None

    # ── Kotlin ──────────────────────────────────────────────────────────────
    def _kt_super(self, linea: int) -> Origen | None:
        previo = "\n".join(self.lineas[:linea])
        clases = list(re.finditer(r"\bclass\s+\w+[^{]*?:\s*([^{]+?)\s*\{", previo, re.S))
        if not clases:
            return None
        m = clases[-1]
        llamadas = re.findall(r"([A-Z]\w*)\s*\(", m.group(1))
        if len(llamadas) != 1:
            return None
        o = self._import(llamadas[0])
        n = self._n(m.start())
        return Origen(o.origen, n, self.renglon(n)) if o else None

    def _kt_tipo(self, nombre: str, clases: set[str]) -> Origen | None:
        n = re.escape(nombre)
        hallados = []
        patrones = (rf"\b(?:val|var)\s+{n}\s*(?::\s*(?P<tipo>[\w.]+)[^=\n]*)?(?:=\s*(?P<expr>[^\n]+)|by\s+(?P<por>[^\n]+))?",
                    rf"[(,]\s*(?:(?:private|override|internal)\s+)?(?:val\s+|var\s+)?{n}\s*:\s*(?P<tipo>[\w.]+)")
        for patron in patrones:
            for m in re.finditer(patron, self.texto):
                if m.groupdict().get("por"):
                    return None
                linea = self._n(m.start())
                tipo, expr = m.group("tipo"), (m.groupdict().get("expr") or "").strip()
                h = self._kt_nombre_tipo(tipo, clases) if tipo else self._kt_expr(expr, clases)
                if h is None:
                    return None
                hallados.append(Origen(h, linea, self.renglon(linea)))
        if re.search(rf"\{{\s*(?:[\w, ]+,\s*)?{n}\s*(?:,[\w ,]+)?->|\bfor\s*\(\s*{n}\s+in\b", self.texto):
            return None
        if not hallados or len({h.origen for h in hallados}) != 1:
            return None
        return hallados[0]

    def _kt_nombre_tipo(self, tipo: str, clases: set[str]) -> str | None:
        t = tipo.split(".")[0]
        if t in clases:
            return None
        o = self._import(t)
        if o:
            return o.origen
        return "kotlin" if t in TIPOS_KT else None

    def _kt_expr(self, expr: str, clases: set[str]) -> str | None:
        if expr[:1] == '"':
            return "kotlin"
        m = re.match(r"([A-Za-z_]\w*)(?:<[^>]*>)?\s*[.(]", expr)
        if not m:
            return None
        nombre = m.group(1)
        if nombre in FUNCIONES_KT and not re.search(rf"\bfun\s+{nombre}\b", self.texto):
            return "kotlin.collections"
        return self._kt_nombre_tipo(nombre, clases) if nombre[:1].isupper() else (
            self._import(nombre).origen if self._import(nombre) else None)

    # ── C/C++ ───────────────────────────────────────────────────────────────
    _NO_TIPO = frozenset("return else new delete case goto throw sizeof typedef using emit operator const static "
                         "inline virtual explicit friend co_return co_await co_yield if while for switch do "
                         "public private protected signals slots template typename class struct enum".split())

    def _cpp_decl(self, nombre: str, clases: set[str]) -> Origen | None:
        # Primero dónde aparece el nombre seguido de `;`, `=`, `{`…; luego, sólo en lo que lo precede,
        # si delante hay un tipo.  Buscarlo todo de una vez en un .cpp de 20 000 líneas no acaba.
        tipos: list[tuple[str, int, str]] = []
        for texto, signo in ((self.texto, 1), (self.compania, -1)):
            if not texto:
                continue
            saltos = self._saltos(texto)
            for m in re.finditer(rf"(?<![\w.>:]){re.escape(nombre)}(?=\s*(?:[;=,{{\[)]|:(?!:)))", texto):
                d = _DECL_CPP.search(texto, max(0, m.start() - 160), m.start())
                if d is None or d.group(1) in self._NO_TIPO:
                    continue
                tipo = d.group(1)
                linea = bisect_right(saltos, m.start()) + 1
                renglon = texto[saltos[linea - 2] + 1 if linea > 1 else 0:
                                saltos[linea - 1] if linea - 1 < len(saltos) else len(texto)].strip()
                if tipo == "auto":
                    nuevo = re.match(r"\s*=\s*(?:new\s+)?((?:\w+::)*[A-Za-z_]\w*)\s*[({<]",
                                     texto[m.end():m.end() + 200].split("\n")[0])
                    if not nuevo:
                        return None
                    tipo = nuevo.group(1)
                tipos.append((tipo, signo * linea, renglon))
        if not tipos:
            return None
        hallados = [self._cpp_tipo_nombre(t, clases, l, r) for t, l, r in tipos]
        if any(h is None for h in hallados) or len({h.origen for h in hallados}) != 1:
            return None
        return hallados[0]

    def _cpp_tipo_nombre(self, tipo: str, clases: set[str], linea: int, renglon: str) -> Origen | None:
        if tipo.startswith("std::"):
            return Origen("std", linea, renglon or tipo)
        if tipo in clases:
            return Origen("proyecto:" + tipo, linea, renglon or tipo)
        if "::" in tipo:
            return None
        if re.fullmatch(r"Q[A-Z]\w*", tipo):
            return Origen(tipo, linea, renglon or tipo)
        return None


#: Un tipo justo antes del nombre: `QTimer *`, `std::vector<int>`, `const QPointF&`, `auto`.
_DECL_CPP = re.compile(r"(?<![\w.>:])((?:[A-Za-z_]\w*::)*[A-Za-z_]\w*)\s*(?:<[^;(){}]*?>)?\s*(?:const\s*)?[*&]*\s*\Z")


def _llaves(texto: str | None, sep: str) -> list[str]:
    salida = []
    for trozo in (texto or "").split(","):
        trozo = trozo.strip()
        if trozo.startswith("type "):
            trozo = trozo[5:]
        if trozo:
            salida.append(trozo.split(sep)[-1].strip())
    return salida


# ════════════════════════════════════════════════════════════════════════════
#  Un proyecto: indexarlo, leerlo y buscar las pruebas
# ════════════════════════════════════════════════════════════════════════════
@dataclass
class Prueba:
    """La primera línea real que demuestra algo: «Proyecto/ruta:línea» y la línea."""
    ejemplo: str
    literal: str
    usos: int = 0
    proyectos: set = field(default_factory=set)


class Proyecto:
    def __init__(self, nombre: str, raiz: Path):
        self.nombre, self.raiz = nombre, raiz
        self.view = None
        self.textos: dict[str, str] = {}
        self.manifiestos: dict[str, tuple[str, int, str]] = {}   # dependencia → (archivo, línea, renglón)
        self.paquetes_kt: set[str] = set()
        self.clases_cpp: set[str] = set()
        self.clases_cs: set[str] = set()
        self.espacios_cs: set[str] = set()
        self.carpetas_py: set[str] = set()
        self._lectores: dict[str, object] = {}

    def ejemplo(self, ruta: str, linea: int) -> str:
        return f"{self.nombre}/{ruta}:{linea}"

    def texto(self, ruta: str) -> str:
        if ruta not in self.textos:
            try:
                self.textos[ruta] = (self.raiz / ruta).read_text(encoding="utf-8", errors="replace")
            except OSError:
                self.textos[ruta] = ""
        return self.textos[ruta]

    def fuentes(self):
        for f in self.view.files:
            if getattr(f.kind, "name", "") == "SOURCE" and f.lang:
                yield f.path, f.lang

    def preparar(self) -> None:
        """Manifiestos (requirements, package.json, gradle, Qt), paquetes y clases del proyecto."""
        for f in self.view.files:
            partes = f.path.split("/")
            if f.lang == _PY:
                self.carpetas_py.add(partes[0] if len(partes) > 1 else partes[0][:-3])
                self.carpetas_py.update(p for p in partes[:-1])
                self.carpetas_py.add(partes[-1][:-3])
            elif f.lang == _KT:
                m = re.search(r"^\s*package\s+([\w.]+)", self.texto(f.path), re.M)
                if m:
                    self.paquetes_kt.add(m.group(1))
            elif f.lang == _CPP:
                for m in re.finditer(r"\b(?:class|struct|union)\s+(?:\w+\s+)?(\w+)\s*(?:final\s*)?(?::[^;{]*)?\{|"
                                     r"\busing\s+(\w+)\s*=|\btypedef\s+[^;]*?\b(\w+)\s*;|\benum\s+(?:class\s+)?(\w+)",
                                     self.texto(f.path)):
                    self.clases_cpp.add(next(g for g in m.groups() if g))
            elif f.lang == _CS:
                texto = self.texto(f.path)
                self.clases_cs.update(re.findall(r"\b(?:class|struct|interface|enum|record)\s+(\w+)", texto))
                self.espacios_cs.update(re.findall(r"^\s*namespace\s+([\w.]+)", texto, re.M))
        patrones = [("requirements*.txt", r"^\s*([A-Za-z0-9_.\-\[\]]+)\s*(?:[<>=!~;#]|$)"),
                    ("pyproject.toml", r"^\s*[\"']([A-Za-z0-9_.\-]+)\s*(?:[<>=!~\[;]|[\"'])"),
                    ("package.json", r"^\s*\"(@?[\w.\-/]+)\"\s*:\s*\"[\^~><=*\d]"),
                    ("libs.versions.toml", r"group\s*=\s*\"([\w.\-]+)\""),
                    ("build.gradle*", r"[\"']([\w.\-]+):[\w.\-]+:[^\"']+[\"']"),
                    ("*.props", r"(Qt\d?)\w*\.lib"), ("*.vcxproj", r"(Qt\d?)\w*\.lib"),
                    ("CMakeLists.txt", r"find_package\(\s*(\w+)"), ("*.pro", r"^\s*QT\s*\+?=\s*(\w+)"),
                    ("*.csproj", r"PackageReference\s+Include=\"([\w.\-]+)\"")]
        for patron, regex in patrones:
            for ruta in list(self.raiz.glob(patron)) + list(self.raiz.glob(f"*/{patron}")) + \
                    list(self.raiz.glob(f"*/*/{patron}")):
                if any(p in ("node_modules", "build", "dist", ".git") for p in ruta.parts):
                    continue
                try:
                    lineas = ruta.read_text(encoding="utf-8", errors="replace").splitlines()
                except OSError:
                    continue
                for i, linea in enumerate(lineas, 1):
                    for m in re.finditer(regex, linea):
                        dep = m.group(1).split("[")[0].lower().replace("_", "-")
                        self.manifiestos.setdefault(dep, (ruta.relative_to(self.raiz).as_posix(), i, linea.strip()))

    def modulo_py(self, desde: str, modulo: str) -> str | None:
        """El archivo de un import de Python, sólo si sale uno exacto («.util» → «pruebas/util.py»)."""
        rutas = {f.path for f in self.view.files}
        nivel = len(modulo) - len(modulo.lstrip("."))
        partes = [x for x in modulo.lstrip(".").split(".") if x]
        if nivel:
            base = desde.split("/")[:-1]
            base = base[:len(base) - (nivel - 1)] if nivel > 1 else base
            cola = "/".join(base + partes)
            hallados = [c for c in (f"{cola}.py", f"{cola}/__init__.py") if c in rutas]
            return hallados[0] if len(hallados) == 1 else None
        for k in range(len(partes)):
            cola = "/".join(partes[k:])
            hallados = [r for r in rutas if r == f"{cola}.py" or r.endswith(f"/{cola}.py")
                        or r == f"{cola}/__init__.py" or r.endswith(f"/{cola}/__init__.py")]
            if hallados:
                return hallados[0] if len(hallados) == 1 else None
        return None

    def clase_py(self, lector: "_LectorPy", nombre: str, prof: int = 0):
        """La clase `nombre` tal como la ve `lector`: definida allí o importada del proyecto."""
        for n in lector.arbol.body:
            if isinstance(n, ast.ClassDef) and n.name == nombre:
                return lector, n
        vistos = {m for m, _ in lector.imports.get(nombre, ())}
        if len(vistos) != 1 or prof > 4:
            return None
        ruta = self.modulo_py(lector.ruta, next(iter(vistos)))
        otro = self.lector(ruta, _PY) if ruta else None
        return self.clase_py(otro, nombre, prof + 1) if otro is not None else None

    def lector(self, ruta: str, lang: str):
        if ruta not in self._lectores:
            texto = self.texto(ruta)
            lector = None
            try:
                if lang == _PY:
                    lector = _LectorPy(texto, ruta, self.clase_py)
                elif lang == _CS:
                    lector = _LectorTexto(texto, lang, espacios=frozenset(self.espacios_cs))
                elif lang in (_JS, _KT, _CPP):
                    compania = ""
                    if lang == _CPP and ruta.endswith((".cpp", ".cc", ".cxx")):
                        base = ruta.rsplit(".", 1)[0]
                        for ext in (".h", ".hpp", ".hh"):
                            if (self.raiz / (base + ext)).is_file():
                                compania = self.texto(base + ext)
                                break
                    lector = _LectorTexto(texto, lang, compania)
            except (SyntaxError, ValueError, RecursionError):
                lector = None
            self._lectores[ruta] = lector
        return self._lectores[ruta]


# ════════════════════════════════════════════════════════════════════════════
#  De un origen a una regla con prueba
# ════════════════════════════════════════════════════════════════════════════
_DISTRIBUCIONES: dict[str, list[str]] | None = None


def _distribuciones() -> dict[str, list[str]]:
    global _DISTRIBUCIONES
    if _DISTRIBUCIONES is None:
        try:
            from importlib.metadata import packages_distributions
            _DISTRIBUCIONES = {k: v for k, v in packages_distributions().items()}
        except Exception:
            _DISTRIBUCIONES = {}
    return _DISTRIBUCIONES


def _regla_modulo(p: Proyecto, lang: str, origen: str) -> tuple[str, str, str, str] | None:
    """(módulo de la regla, librería, tipo de prueba, prueba) si `origen` es externo y demostrable."""
    if lang == _PY:
        top = origen.split(".")[0]
        if not top or origen.startswith(".") or top in p.carpetas_py:
            return None
        if top == "builtins":
            return "builtins", "stdlib", "stdlib", "tipos incorporados de Python"
        if top in sys.stdlib_module_names:
            return top, "stdlib", "stdlib", "sys.stdlib_module_names"
        dists = _distribuciones().get(top, [])
        for d in dists + [top]:
            dep = d.lower().replace("_", "-")
            if dep in p.manifiestos:
                a, n, r = p.manifiestos[dep]
                return top, NOMBRES.get(top, d), "declarada", f"{a}:{n} {r}"
        if dists:
            return top, NOMBRES.get(top, dists[0]), "instalada", f"importlib.metadata: {dists[0]}"
        return None
    if lang == _JS:
        if origen.startswith((".", "/", "@/", "~")):
            return None
        o = origen[5:] if origen.startswith("node:") else origen
        if o in GLOBALES_JS:
            return None
        paquete = "/".join(o.split("/")[:2]) if o.startswith("@") else o.split("/")[0]
        if o in NODE or paquete in NODE:
            return paquete, "Node", "plataforma", "módulo incorporado de Node"
        if paquete.lower() in p.manifiestos:
            a, n, r = p.manifiestos[paquete.lower()]
            return paquete, NOMBRES.get(paquete, paquete), "declarada", f"{a}:{n} {r}"
        if (p.raiz / "node_modules" / paquete / "package.json").is_file():
            return paquete, NOMBRES.get(paquete, paquete), "instalada", f"node_modules/{paquete}"
        return None
    if lang == _KT:
        if any(origen == k or origen.startswith(k + ".") for k in p.paquetes_kt):
            return None
        for pref in sorted(PLATAFORMA_KT, key=len, reverse=True):
            if origen == pref or origen.startswith(pref + "."):
                return pref, PLATAFORMA_KT[pref], "plataforma", "paquete de la plataforma"
        if origen.startswith("kotlinx."):
            pref = ".".join(origen.split(".")[:2])
            return pref, NOMBRES.get(pref, pref), "plataforma", "paquete de la plataforma"
        partes = origen.split(".")
        pref = ".".join(partes[:3] if partes[0] in ("com", "org", "io", "net") else partes[:1])
        for dep, (a, n, r) in p.manifiestos.items():
            grupo = dep.split(":")[0]
            if pref.lower().replace("-", "") in grupo.replace("-", "") or grupo.startswith(pref.lower()):
                return pref, NOMBRES.get(pref, pref), "declarada", f"{a}:{n} {r}"
        return None
    if lang == _CPP:
        if origen == "std":
            return "std", "stdlib", "plataforma", "biblioteca estándar de C++"
        if re.fullmatch(r"Q[A-Z]\w*", origen) and origen not in p.clases_cpp:
            qt = next((v for k, v in p.manifiestos.items() if k.startswith("qt")), None)
            return ("Qt", "Qt", "declarada", f"{qt[0]}:{qt[1]} {qt[2]}") if qt else None
        h = origen.lower()
        if h in WIN32:
            return h, "Win32", "plataforma", "cabecera del SDK de Windows"
        if h in CPP_STD:
            return "std", "stdlib", "plataforma", "biblioteca estándar de C++"
        return None
    if lang == _CS:
        raiz = origen.split(".")[0]
        if raiz in DOTNET and not any(origen == e or origen.startswith(e + ".") for e in p.espacios_cs):
            return raiz, ".NET", "plataforma", "espacio de nombres de .NET"
        return None
    return None


class Entrenamiento:
    """Junta las pruebas de todos los proyectos y las convierte en reglas."""

    def __init__(self):
        self.externas: dict[tuple[str, str], dict] = {}
        self.globales: dict[tuple[str, str], dict] = {}
        self.puentes: dict[str, dict] = {}
        self.rechazadas: Counter = Counter()
        self._candidatos = [(i, l, t, re.compile(r)) for i, l, t, r in CANDIDATOS]

    def _externa(self, p: Proyecto, lang: str, origen: str, ruta: str, linea: int, literal: str,
                 explica: int = 0) -> str | None:
        hallado = _regla_modulo(p, lang, origen)
        if hallado is None:
            if explica and not _interna(p, lang, origen):
                self.rechazadas[(lang, origen.split(".")[0])] += explica
            return None
        modulo, libreria, tipo, prueba = hallado
        clave = (lang, modulo)
        r = self.externas.get(clave)
        if r is None:
            corto = {_PY: "py", _JS: "js", _KT: "kt", _CPP: "cpp", _CS: "cs"}[lang]
            r = self.externas[clave] = {
                "id": f"{corto}:{modulo}", "lenguaje": lang, "libreria": libreria,
                **({"patron": r"Q[A-Z]\w*|Qt\w*/\w+"} if modulo == "Qt" else {"modulo": modulo}),
                "ejemplo": p.ejemplo(ruta, linea), "literal": _corto(literal), "prueba": f"{tipo}: {prueba}",
                "usos": 0, "proyectos": []}
        elif _oculto(r["ejemplo"]) and not _oculto(p.ejemplo(ruta, linea)):
            r["ejemplo"], r["literal"] = p.ejemplo(ruta, linea), _corto(literal)
        r["usos"] += explica
        if p.nombre not in r["proyectos"]:
            r["proyectos"].append(p.nombre)
        return libreria

    def _global(self, lang: str, nombre: str, libreria: str, p: Proyecto, ruta: str, linea: int,
                literal: str, explica: int) -> None:
        r = self.globales.setdefault((lang, nombre), {
            "id": f"{'js' if lang == _JS else 'qml'}:global:{nombre}", "lenguaje": lang, "nombre": nombre,
            "libreria": libreria, "ejemplo": p.ejemplo(ruta, linea), "literal": _corto(literal), "usos": 0,
            "proyectos": []})
        r["usos"] += explica
        if p.nombre not in r["proyectos"]:
            r["proyectos"].append(p.nombre)

    # ── 1. imports e includes: lo que cada proyecto usa de fuera ────────────
    def leer_imports(self, p: Proyecto) -> None:
        for ruta, lang in p.fuentes():
            texto = p.texto(ruta)
            if lang == _PY:
                for i, linea in enumerate(texto.splitlines(), 1):
                    m = re.match(r"\s*(?:from\s+([\w.]+)\s+import\b|import\s+([\w.]+))", linea)
                    if m and not (m.group(1) or "").startswith("."):
                        self._externa(p, lang, m.group(1) or m.group(2), ruta, i, linea.strip())
            elif lang == _JS:
                lector = p.lector(ruta, lang)
                for nombre, lista in (lector.imports.items() if lector else ()):
                    for modulo, n in lista:
                        self._externa(p, lang, modulo, ruta, n, lector.sentencias.get(n) or lector.renglon(n))
                for nombre, lib in GLOBALES_JS.items():
                    o = lector._js_global(nombre) if lector else None
                    if o is not None:
                        self._global(lang, nombre, lib, p, ruta, o.linea, o.literal, 0)
            elif lang == _KT:
                for m in re.finditer(r"^\s*import\s+([\w.]+)", texto, re.M):
                    n = texto.count("\n", 0, m.start()) + 1
                    self._externa(p, lang, m.group(1), ruta, n, m.group(0).strip())
            elif lang == _CPP:
                for m in re.finditer(r"^\s*#\s*include\s*<([\w./]+)>", texto, re.M):
                    n = texto.count("\n", 0, m.start()) + 1
                    h = m.group(1)
                    origen = h if re.fullmatch(r"Q[A-Z]\w*", h) else (h.split("/")[-1] if h.startswith("Qt") else h)
                    self._externa(p, lang, origen, ruta, n, m.group(0).strip())
            elif lang == _CS:
                for m in re.finditer(r"^\s*using\s+(?:static\s+)?([\w.]+)\s*;", texto, re.M):
                    n = texto.count("\n", 0, m.start()) + 1
                    self._externa(p, lang, m.group(1), ruta, n, m.group(0).strip())
            elif lang == _QML:
                for nombre, lib in GLOBALES_QML.items():
                    m = re.search(rf"(?<![\w.]){nombre}\.\w+\(", texto)
                    if m:
                        n = texto.count("\n", 0, m.start()) + 1
                        self._global(lang, nombre, lib, p, ruta, n, texto.splitlines()[n - 1].strip(), 0)

    # ── 2. puentes: candidatos que aparecen en líneas reales ───────────────
    def leer_puentes(self, p: Proyecto) -> Counter:
        por_tipo: Counter = Counter()
        for ruta, lang in p.fuentes():
            candidatos = [c for c in self._candidatos if c[1] == lang]
            if not candidatos:
                continue
            for i, linea in enumerate(p.texto(ruta).splitlines(), 1):
                s = linea.strip()
                if not s or s.startswith(("#", "//", "*", "/*")):
                    continue
                for ident, l, tipo, patron in candidatos:
                    m = patron.search(linea)
                    if not m or not m.group("destino"):
                        continue
                    r = self.puentes.get(ident)
                    if r is None:
                        r = self.puentes[ident] = {"id": ident, "lenguaje": l, "tipo": tipo, "regex": patron.pattern,
                                                   "ejemplo": p.ejemplo(ruta, i), "literal": s[:200], "usos": 0,
                                                   "proyectos": []}
                    elif _oculto(r["ejemplo"]) and not _oculto(p.ejemplo(ruta, i)):
                        r["ejemplo"], r["literal"] = p.ejemplo(ruta, i), s[:200]
                    r["usos"] += 1
                    if p.nombre not in r["proyectos"]:
                        r["proyectos"].append(p.nombre)
                    por_tipo[tipo] += 1
                    break
        return por_tipo

    # ── 3. las llamadas sin confirmar: de dónde sale cada una ──────────────
    def origen_de(self, p: Proyecto, ll, lang: str) -> Origen | None:
        partes = _partes(ll.destino)
        if partes is None:
            return None
        lector = p.lector(ll.archivo, lang)
        if lector is None:
            return None
        if lang == _PY:
            return lector.origen(partes[0], ll.linea)
        if lang in (_JS, _KT, _CPP, _CS):
            return lector.origen(partes[0], partes[1], ll.linea, p.clases_cs if lang == _CS else p.clases_cpp)
        if lang == _QML and partes[0][0] in GLOBALES_QML:
            return Origen("", ll.linea, ll.literal)
        return None

    def aprender_de(self, p: Proyecto, sin: list, langs: dict[str, str]) -> None:
        for ll in sin:
            lang = langs.get(ll.archivo, "")
            o = self.origen_de(p, ll, lang)
            if o is None:
                continue
            ruta_prueba = o.archivo or ll.archivo
            if lang == _CPP and o.linea < 0:
                base = ll.archivo.rsplit(".", 1)[0]
                ruta_prueba = next((base + e for e in (".h", ".hpp", ".hh") if (p.raiz / (base + e)).is_file()),
                                   ll.archivo)
            linea = abs(o.linea) or ll.linea
            literal = o.literal or ll.literal
            if lang == _JS and o.origen in GLOBALES_JS:
                self._global(lang, o.origen, GLOBALES_JS[o.origen], p, ruta_prueba, linea, literal, 1)
            elif lang in (_PY, _JS, _KT, _CPP, _CS) and o.origen:
                self._externa(p, lang, o.origen, ruta_prueba, linea, literal, explica=1)

    def json(self, proyectos: list[str], previo: dict) -> dict:
        """Las reglas nuevas más las de proyectos que no se entrenaron esta vez."""
        def limpiar(lista):
            return sorted(({k: v for k, v in r.items()} for r in lista), key=lambda r: r["id"])

        entrenados = set(proyectos)
        guardar = {"externas": limpiar(self.externas.values()), "globales": limpiar(self.globales.values()),
                   "puentes": [self.puentes[i] for i, *_ in CANDIDATOS if i in self.puentes]}
        for clave in guardar:
            ids = {r["id"] for r in guardar[clave]}
            for r in previo.get(clave, ()):
                if r.get("id") not in ids and not set(r.get("proyectos", ())) & entrenados:
                    guardar[clave].append(r)
        todos = sorted(set(proyectos) | set(previo.get("proyectos", ())))
        return {"version": 1, "generado": time.strftime("%Y-%m-%d %H:%M"), "proyectos": todos, **guardar}


def _corto(literal: str, tope: int = 200) -> str:
    """Una línea larga sin perder el final: en `const { …veinte nombres… } = require('docx')` lo que
    prueba algo es el `require('docx')`."""
    return literal if len(literal) <= tope else literal[:tope // 2 - 2] + " … " + literal[-(tope // 2 - 2):]


def _interna(p: Proyecto, lang: str, origen: str) -> bool:
    """El origen es del propio proyecto: la llamada la tiene que unir el extractor, no una regla."""
    if origen.startswith((".", "proyecto:", "@/", "~/", "/")):
        return True
    if lang == _PY:
        return origen.split(".")[0] in p.carpetas_py
    if lang == _KT:
        return any(origen == k or origen.startswith(k + ".") for k in p.paquetes_kt)
    if lang == _CS:
        return any(origen == k or origen.startswith(k + ".") for k in p.espacios_cs)
    return False


def _oculto(ejemplo: str) -> bool:
    """Un ejemplo dentro de una carpeta oculta (`.copia/…`) es una copia: mejor otro."""
    return "/." in ejemplo


# ════════════════════════════════════════════════════════════════════════════
#  El recorrido
# ════════════════════════════════════════════════════════════════════════════
def proyectos_por_defecto() -> list[tuple[str, Path]]:
    salida: list[tuple[str, Path]] = []
    registro = Path(os.environ.get("APPDATA", "")) / "Chimera" / "proyectos.json"
    try:
        for nombre, d in json.loads(registro.read_text(encoding="utf-8")).items():
            salida.append((nombre, Path(d["root"])))
    except (OSError, ValueError, KeyError):
        pass
    vistos = {str(r).lower() for _, r in salida}
    for ruta in OTROS:
        if Path(ruta).is_dir() and ruta.lower() not in vistos:
            salida.append((Path(ruta).name.replace(" ", ""), Path(ruta)))
    return [(n, r) for n, r in salida if r.is_dir()]


def _elegir(args: list[str]) -> list[tuple[str, Path]]:
    todos = proyectos_por_defecto()
    if not args:
        return todos
    salida = []
    for a in args:
        hallado = next(((n, r) for n, r in todos if n.lower() == a.lower()), None)
        if hallado is None and Path(a).is_dir():
            hallado = (Path(a).name.replace(" ", ""), Path(a))
        if hallado is None:
            print(f"  ? «{a}» no es un proyecto registrado ni una carpeta")
            continue
        salida.append(hallado)
    return salida


def _construir(F, view, home: Path):
    for viejo in home.glob("*.flujo-*.pickle"):
        viejo.unlink(missing_ok=True)
    return F.construir(view)


def main(argv: list[str]) -> int:
    escribir = "--sin-escribir" not in argv
    args = [a for a in argv if not a.startswith("--")]
    home = Path(tempfile.mkdtemp(prefix="chimera_entrenar_"))
    os.environ["CHIMERA_HOME"] = str(home)
    sys.path.insert(0, str(RAIZ_CHIMERA.parent))
    from chimera.core.build import build
    from chimera.core.store import Repository
    from chimera.core.analysis import ProjectView
    from chimera.core.analysis import flujo as F
    from chimera.core.analysis import aprendizaje as A

    elegidos = _elegir(args)
    print(f"Entrenando con {len(elegidos)} proyectos (índices en {home})")
    ent = Entrenamiento()
    vivos: list[tuple[Proyecto, object, dict, int, Counter]] = []
    for nombre, raiz in elegidos:
        t = time.time()
        p = Proyecto(nombre, raiz)
        try:
            build(raiz, home / f"{nombre}.db")
        except Exception as e:                       # un proyecto roto no para a los demás
            print(f"  {nombre}: no se pudo indexar ({e})")
            continue
        repo = Repository(home / f"{nombre}.db")
        p.view = ProjectView(repo, nombre, raiz)
        p.preparar()
        os.environ["CHIMERA_SIN_APRENDIZAJE"] = "1"
        g0 = _construir(F, p.view, home)
        os.environ.pop("CHIMERA_SIN_APRENDIZAJE", None)
        langs = {f.path: f.lang for f in p.view.files}
        ent.leer_imports(p)
        puentes = ent.leer_puentes(p)
        ent.aprender_de(p, list(g0.sin), langs)
        antes = len(g0.sin) + len(getattr(g0, "externas", ()))
        vivos.append((p, repo, langs, antes, puentes))
        print(f"  {nombre}: {len(p.view.files)} archivos, {antes} sin confirmar ({time.time() - t:.1f} s)")

    previo = {}
    if JSON_SALIDA.is_file():
        try:
            previo = json.loads(JSON_SALIDA.read_text(encoding="utf-8"))
        except ValueError:
            previo = {}
    datos = ent.json([p.nombre for p, *_ in vivos], previo)
    destino = JSON_SALIDA if escribir else home / "patrones_aprendidos.json"
    destino.write_text(json.dumps(datos, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    viejos = {r.get("id") for k in ("externas", "globales", "puentes") for r in previo.get(k, ())}
    patrones = A.cargar(destino)

    informe = [f"# Entrenamiento — {time.strftime('%Y-%m-%d %H:%M')}", "",
               f"Reglas: {len(datos['externas'])} externas, {len(datos['globales'])} globales, "
               f"{len(datos['puentes'])} puentes ({sum(1 for k in ('externas', 'globales', 'puentes') for r in datos[k] if r['id'] not in viejos)} nuevas)",
               f"Escrito en: {destino}", ""]
    total_a = total_d = 0
    for p, repo, langs, antes, puentes in vivos:
        g1 = _construir(F, p.view, home)
        usadas: Counter = Counter()
        quedan = internas = 0
        for ll in g1.sin:
            lang = langs.get(ll.archivo, "")
            o = ent.origen_de(p, ll, lang)
            r = patrones.regla_externa(ll.destino.lstrip("?"), o.origen, lang) if o is not None else None
            if r is None:
                quedan += 1
                internas += o is not None and _interna(p, lang, o.origen)
            else:
                usadas[r.id] += 1
        for ruta, lang in p.fuentes():
            for linea in p.texto(ruta).splitlines():
                hallado = patrones.regla_puente(lang, linea)
                if hallado:
                    usadas[hallado[0].id] += 1
        total_a += antes
        total_d += quedan
        informe.append(f"## {p.nombre}  ({p.raiz})")
        informe.append(f"- Sin confirmar: {antes} antes → {quedan} después "
                       f"({antes - quedan} confirmadas: {antes - len(g1.sin)} ya en el extractor, "
                       f"{len(g1.sin) - quedan} por las reglas aprendidas)")
        informe.append(f"- De las que quedan, {internas} son del propio proyecto con el tipo escrito "
                       f"(las tiene que unir el extractor, no una regla)")
        informe.append(f"- Puentes reconocidos: " + (", ".join(f"{t} {n}" for t, n in puentes.most_common()) or "ninguno"))
        informe.append(f"- Reglas usadas: " + (", ".join(f"{i} ×{n}" for i, n in usadas.most_common(12)) or "ninguna"))
        informe.append("")
        repo.close()
    informe.insert(4, f"Total: {total_a} sin confirmar antes → {total_d} después")
    informe.insert(5, "")
    if ent.rechazadas:
        informe.append("## Sin prueba (no se aprendieron)")
        informe.append(", ".join(f"{l}:{m} ×{n}" for (l, m), n in ent.rechazadas.most_common(25)))
    texto = "\n".join(informe)
    (home / "informe_entrenamiento.md").write_text(texto + "\n", encoding="utf-8")
    print()
    print(texto)
    print(f"\nInforme guardado en {home / 'informe_entrenamiento.md'}")
    shutil.rmtree(home / "proyectos", ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
