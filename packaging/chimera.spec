# -*- mode: python ; coding: utf-8 -*-
# chimera.spec — un .exe por app sobre una sola carpeta (dist\Chimera).
#
#   Chimera.exe          el launcher
#   ChimeraCode.exe      CODE
#   ChimeraAnalisis.exe  ANÁLISIS
#   ChimeraDB.exe        DB
#   ChimeraR.exe         R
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
        + [f"chimera-portada-{rol}.png" for rol in ("analysis", "db", "r")]:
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
pyz = PYZ(a.pure)


def _version_info(product, description, exe_name):
    numbers = tuple(int(n) for n in re.findall(r"\d+", VERSION)[:3]) + (0,)
    numbers = (numbers + (0, 0, 0, 0))[:4]
    return VSVersionInfo(
        ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
        kids=[
            StringFileInfo([StringTable("040A04B0", [
                StringStruct("CompanyName", "Losif24"),
                StringStruct("FileDescription", description),
                StringStruct("FileVersion", VERSION),
                StringStruct("InternalName", exe_name),
                StringStruct("OriginalFilename", exe_name + ".exe"),
                StringStruct("ProductName", product),
                StringStruct("ProductVersion", VERSION),
                StringStruct("LegalCopyright", "© Losif24"),
            ])]),
            VarFileInfo([VarStruct("Translation", [0x040A, 1200])]),
        ],
    )


def _exe(name, icon, product, description):
    return EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name=name,
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=False,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
        icon=[os.path.join(ICON, icon)],
        version=_version_info(product, description, name),
    )


exes = [_exe(app.exe, app.icono, app.titulo, app.descripcion) for app in APPS]

coll = COLLECT(
    *exes,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Chimera",
)
