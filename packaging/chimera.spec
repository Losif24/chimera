# -*- mode: python ; coding: utf-8 -*-
# chimera.spec — un .exe por app sobre una sola carpeta (dist\Chimera).
#
#   Chimera.exe          el launcher
#   ChimeraCode.exe      CODE
#   ChimeraAnalisis.exe  ANÁLISIS
#   ChimeraDB.exe        DB
#   ChimeraR.exe         R
#   ChimeraTerminal.exe  Terminal
#
# Todos son el mismo programa: `chimera.py` mira el nombre del .exe y abre su
# ventana. Comparten `_internal` (Qt, Python, QML), así que cada uno más cuesta
# unos pocos MB y no otros 300. La lista sale de `apps.py`: una app nueva no
# se toca aquí. Se construye con `commands\build.bat`.
import importlib.util
import os
import re

from PyInstaller.utils.hooks import collect_submodules
from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct,
                                                 StringTable, VarFileInfo, VarStruct, VSVersionInfo)

import sys  # noqa: E402

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
ICON = os.path.join(ROOT, "icon")
# El paquete «chimera» es la carpeta del proyecto: su padre tiene que estar
# en el camino para que `collect_submodules` lo encuentre (si no, devuelve
# una lista vacía en silencio y el .exe sale sin el programa dentro).
sys.path.insert(0, os.path.dirname(ROOT))
os.environ["PYTHONPATH"] = os.pathsep.join(filter(None, [os.path.dirname(ROOT), os.environ.get("PYTHONPATH")]))

with open(os.path.join(ROOT, "__init__.py"), encoding="utf-8") as fh:
    VERSION = re.search(r'__version__\s*=\s*"([^"]+)"', fh.read()).group(1)

# El registro de apps, leído por su ruta (sólo biblioteca estándar).
_spec_apps = importlib.util.spec_from_file_location("chimera_apps", os.path.join(ROOT, "apps.py"))
_apps = importlib.util.module_from_spec(_spec_apps)
_spec_apps.loader.exec_module(_apps)
APPS = _apps.APPS

import PySide6  # noqa: E402
import winpty  # noqa: E402

PYSIDE = os.path.dirname(PySide6.__file__)
WINPTY = os.path.dirname(winpty.__file__)


def _glob(folder, pattern):
    import glob
    return glob.glob(os.path.join(folder, pattern))


binaries = [(dll, "PySide6/plugins/multimedia") for dll in _glob(os.path.join(PYSIDE, "plugins", "multimedia"), "*.dll")]
binaries += [(dll, "PySide6") for dll in _glob(PYSIDE, "av*.dll") + _glob(PYSIDE, "sw*.dll")]
binaries += [(os.path.join(WINPTY, name), "winpty")
             for name in ("conpty.dll", "OpenConsole.exe", "winpty-agent.exe", "winpty.dll")
             if os.path.exists(os.path.join(WINPTY, name))]

# Chimera DB: PostgreSQL (psycopg) y MySQL (PyMySQL). Sin ellos DB se abre pero no conecta a
# un servidor, así que la compilación se niega. psycopg busca su libpq (y OpenSSL) en
# «psycopg_binary.libs», al lado de su paquete: ahí se copian.
try:
    import psycopg  # noqa: E402,F401  (antes que psycopg_binary: si no, éste se niega a cargarse)
    import psycopg_binary  # noqa: E402
    import pymysql  # noqa: E402,F401
except ImportError as falta:
    raise SystemExit(f"Falta un driver de Chimera DB ({falta.name}): pip install \"psycopg[binary]\" PyMySQL")
PSYCOPG_LIBS = os.path.join(os.path.dirname(os.path.dirname(psycopg_binary.__file__)), "psycopg_binary.libs")
binaries += [(dll, "psycopg_binary.libs") for dll in _glob(PSYCOPG_LIBS, "*.dll")]
if not _glob(PSYCOPG_LIBS, "libpq*.dll"):
    raise SystemExit(f"No encuentro la libpq de psycopg en {PSYCOPG_LIBS}.")

datas = [
    (os.path.join(ROOT, "ui", "qml"), "chimera/ui/qml"),
    (os.path.join(ROOT, "resources", "icons"), "chimera/resources/icons"),
    # Se ejecuta con el Python del usuario: va como archivo, no dentro del .exe.
    (os.path.join(ROOT, "resources", "depurador"), "chimera/resources/depurador"),
    # Lo que carga cada sesión de Chimera R (R_PROFILE_USER). El R en sí no va aquí: lo copia
    # el instalador a {app}\r desde build\r_runtime (ver packaging/r_runtime.py).
    (os.path.join(ROOT, "r", "sesion.R"), "chimera/r"),
]
for name in [app.icono for app in APPS] + [app.imagen for app in APPS] + ["chimera-portada.mp4",
                                                                        "chimera-portada.png"] \
        + [f"chimera-portada-{rol}.png" for rol in ("analysis", "db", "r", "terminal")]:
    datas.append((os.path.join(ICON, name), "chimera/icon"))

# Módulos de Qt que el programa no usa y PyInstaller arrastra igual al copiar
# todo el QML de PySide6. Sólo WebEngine son ~200 MB (y pasan del límite de
# 100 MB por archivo de GitHub).
_DROP = (
    "webengine", "webchannel", "websockets", "webview", "qt63d", "/qt3d", "\\qt3d", "quick3d",
    "qt6charts", "qtcharts", "datavisualization", "qt6graphs", "qtgraphs", "qt6location", "qtlocation",
    "qt6pdf", "qtpdf", "positioning", "scxml", "statemachine", "sensors", "serialport", "serialbus",
    "spatialaudio", "texttospeech", "virtualkeyboard", "remoteobjects", "bluetooth", "qt6nfc", "qtnfc",
    "designer", "qt6help", "qthelp", "uitools", "httpserver", "quicktimeline", "wavefrontmesh",
)

HIDDEN = sorted(set(collect_submodules("chimera", filter=lambda name: ".pruebas" not in name)) | {
    "chimera.cli", "chimera.core", "chimera.render", "chimera.report", "chimera.ui",
    "chimera.ui.app", "chimera.ui.bridge", "chimera.ui.ipc", "chimera.ui.updater",
    "chimera.ui.launcher_bridge", "chimera.ui.terminal", "chimera.ui.terminal_suggest",
    "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtNetwork", "PySide6.QtMultimedia", "PySide6.QtSvg",
    # psycopg elige su parte en C al vuelo (import dinámico): hay que nombrarla.
    "psycopg_binary", "psycopg_binary.pq", "psycopg_binary._psycopg", "psycopg_binary._uuid",
    "psycopg_binary.version",
} | set(collect_submodules("psycopg")) | set(collect_submodules("pymysql")))
if len(HIDDEN) < 40:
    raise SystemExit(f"collect_submodules sólo vio {len(HIDDEN)} módulos: el paquete no está en el camino.")

a = Analysis(
    [os.path.join(ROOT, "chimera.py")],
    pathex=[os.path.dirname(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=HIDDEN,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineQuick", "PySide6.QtWebEngineWidgets",
              "PySide6.Qt3DCore", "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtPdf"],
    noarchive=False,
    optimize=0,
)


def _keep(entry):
    path = (entry[0] + "|" + entry[1]).replace("\\", "/").lower()
    return not any(word.replace("\\", "/") in path for word in _DROP)


a.binaries = [b for b in a.binaries if _keep(b)]
a.datas = [d for d in a.datas if _keep(d)]

# --- El reparto ya no lo arma PyInstaller -------------------------------------
#
# Antes cada app era un .exe de PyInstaller: sin firmar, distinto cada versión
# (el bootloader + el número de versión cambian los bytes), y Defender lo metía
# en cuarentena como «Trojan:Win32/Bearfoos.A!ml». Ahora el .exe es un lanzador
# nativo fijo (`packaging/lanzador/bin/`, se versiona y no cambia) que arranca el
# Python OFICIAL de `runtime\` (firmado por la Python Software Foundation). Aquí
# montamos ese `runtime\`: Chimera compilada a .pyc, la biblioteca estándar en
# `python313.zip` y el intérprete, todo al lado del .exe.
#
# Se conservan de arriba: `a.binaries` (Qt, drivers…), `a.datas` (QML, iconos…)
# y `a.pure` (los módulos de Python, ya filtrados y con los imports resueltos).
import importlib.util as _iu
import marshal
import shutil
import zipfile

DIST = os.path.join(DISTPATH, "Chimera")
RUNTIME = os.path.join(DIST, "runtime")
BASE = sys.base_prefix
LANZADORES = os.path.join(SPECPATH, "lanzador", "bin")
PYVER = "python%d%d" % sys.version_info[:2]
# Ni la UI (tkinter) ni carpetas de prueba/relleno de la biblioteca estándar.
_SIN_STDLIB = ("tkinter", "turtledemo", "idlelib", "ensurepip", "test",
               "lib2to3", "__phello__", "antigravity.py", "turtle.py")
_SIN_DLL = ("_tkinter", "tcl", "tk8", "tk9", "tkinter")


def _pyc(fuente: bytes, nombre: str) -> bytes:
    """Un .pyc sin fuente (sólo el código): magic + 12 ceros + el código."""
    codigo = compile(fuente, nombre, "exec", dont_inherit=True, optimize=0)
    return _iu.MAGIC_NUMBER + b"\0" * 12 + marshal.dumps(codigo)


def _compilar_a(origen: str, destino: str):
    with open(origen, "rb") as fh:
        datos = _pyc(fh.read(), os.path.basename(origen))
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    with open(destino, "wb") as fh:
        fh.write(datos)


def _copiar(origen: str, destino: str):
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    shutil.copy2(origen, destino)


if os.path.isdir(DIST):
    shutil.rmtree(DIST)
os.makedirs(RUNTIME)

# 1) Los lanzadores nativos (uno por app) y sus alias (ch, ch-code…), copias del
#    mismo .exe: el lanzador mira su propio nombre para saber qué ventana abrir.
for app in APPS:
    fuente = os.path.join(LANZADORES, app.exe + ".exe")
    if not os.path.isfile(fuente):
        raise SystemExit(f"Falta el lanzador {fuente}: córrelo con «python packaging/lanzador/compilar.py».")
    _copiar(fuente, os.path.join(DIST, app.exe + ".exe"))
    _copiar(fuente, os.path.join(DIST, app.alias + ".exe"))

# 2) El intérprete oficial y sus DLL, al lado de los módulos (como el Python
#    «embeddable»): `pythonw.exe` abre sin consola; el `._pth` aísla el runtime.
for nombre in ("pythonw.exe", PYVER + ".dll", "python3.dll",
               "vcruntime140.dll", "vcruntime140_1.dll"):
    ruta = os.path.join(BASE, nombre)
    if os.path.isfile(ruta):
        _copiar(ruta, os.path.join(RUNTIME, nombre))
for dll in os.listdir(os.path.join(BASE, "DLLs")):
    if dll.lower().endswith((".pyd", ".dll")) and not dll.lower().startswith(_SIN_DLL):
        _copiar(os.path.join(BASE, "DLLs", dll), os.path.join(RUNTIME, dll))
with open(os.path.join(RUNTIME, PYVER + "._pth"), "w", encoding="ascii") as fh:
    fh.write(PYVER + ".zip\n.\n")   # sin «import site»: nada del Python del sistema

# 3) La biblioteca estándar completa, compilada dentro de `python313.zip`. Entera
#    (no sólo lo que ve PyInstaller) porque la terminal y el depurador de Chimera
#    corren código del usuario, que puede importar cualquier módulo.
LIB = os.path.join(BASE, "Lib")
with zipfile.ZipFile(os.path.join(RUNTIME, PYVER + ".zip"), "w", zipfile.ZIP_DEFLATED) as zf:
    for raiz, dirs, archivos in os.walk(LIB):
        rel = os.path.relpath(raiz, LIB)
        partes = rel.replace("\\", "/").split("/")
        if partes[0] in ("site-packages", "__pycache__") or partes[0] in _SIN_STDLIB:
            dirs[:] = []
            continue
        for nombre in archivos:
            if not nombre.endswith(".py") or nombre in _SIN_STDLIB:
                continue
            arc = os.path.join(rel, nombre[:-3] + ".pyc") if rel != "." else nombre[:-3] + ".pyc"
            with open(os.path.join(raiz, nombre), "rb") as fh:
                zf.writestr(arc.replace("\\", "/"), _pyc(fh.read(), nombre))

# 4) Chimera y sus dependencias (lo que NO es biblioteca estándar: el paquete del
#    proyecto, PySide6, psycopg, pymysql…), como árbol de .pyc junto al runtime.
ROOT_N = os.path.normcase(ROOT + os.sep)
for nombre, origen, _tipo in a.pure:
    caso = os.path.normcase(origen)
    if "site-packages" not in caso and not caso.startswith(ROOT_N):
        continue   # un módulo de la estándar: ya va en el .zip
    partes = nombre.split(".")
    if os.path.basename(origen) == "__init__.py":
        destino = os.path.join(RUNTIME, *partes, "__init__.pyc")
    else:
        destino = os.path.join(RUNTIME, *partes[:-1], partes[-1] + ".pyc")
    _compilar_a(origen, destino)

# 5) La puerta (`chimera.py`) y el puente del lanzador (`chimera_arranque.py`),
#    en la raíz del runtime: el lanzador llama a `-m chimera_arranque`.
_compilar_a(os.path.join(ROOT, "chimera.py"), os.path.join(RUNTIME, "chimera.pyc"))
_compilar_a(os.path.join(ROOT, "chimera_arranque.py"), os.path.join(RUNTIME, "chimera_arranque.pyc"))

# 6) Lo binario (Qt, drivers, .pyd con sus DLL) y los datos (QML, iconos, sesión
#    de R), cada uno en la ruta que calculó PyInstaller, pero bajo `runtime\`.
for dest, origen, _tipo in a.binaries + a.datas:
    _copiar(origen, os.path.join(RUNTIME, dest))

print(f"Runtime de Chimera montado en {DIST}")
