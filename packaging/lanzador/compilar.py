"""
compilar.py — los lanzadores de `bin/`, uno por app de `apps.py` (con su icono).

Se ejecuta a mano y SÓLO cuando hace falta (app nueva, icono nuevo, cambio en
`lanzador.c`): la gracia es que `bin/*.exe` no cambie entre versiones, así que Defender
no tiene un .exe nuevo que juzgar en cada actualización. Necesita Visual Studio (C++).

    python packaging\\lanzador\\compilar.py
"""
from __future__ import annotations

import importlib.util
import subprocess
import sys
import tempfile
from pathlib import Path

AQUI = Path(__file__).resolve().parent
ROOT = AQUI.parents[1]
BIN = AQUI / "bin"
VSWHERE = Path(r"C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe")

#: Fija a propósito: con el número de versión de Chimera, cada versión cambiaría el .exe.
RC = """\
#include <winver.h>
1 ICON "{icono}"
1 24 "{manifiesto}"
VS_VERSION_INFO VERSIONINFO
FILEVERSION 1,0,0,0
PRODUCTVERSION 1,0,0,0
FILEOS VOS_NT_WINDOWS32
FILETYPE VFT_APP
BEGIN
  BLOCK "StringFileInfo"
  BEGIN
    BLOCK "0C0A04B0"
    BEGIN
      VALUE "CompanyName", "Losif24"
      VALUE "FileDescription", "{titulo}"
      VALUE "FileVersion", "1.0.0.0"
      VALUE "InternalName", "{exe}"
      VALUE "OriginalFilename", "{exe}.exe"
      VALUE "ProductName", "{titulo}"
      VALUE "ProductVersion", "1.0.0.0"
      VALUE "LegalCopyright", "© Losif24"
    END
  END
  BLOCK "VarFileInfo"
  BEGIN
    VALUE "Translation", 0x0C0A, 1200
  END
END
"""


def _apps():
    spec = importlib.util.spec_from_file_location("chimera_apps", ROOT / "apps.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo.APPS


def _vcvars() -> Path:
    if not VSWHERE.is_file():
        raise SystemExit("Hace falta Visual Studio con C++ (no encuentro vswhere.exe).")
    salida = subprocess.run([str(VSWHERE), "-all", "-prerelease", "-products", "*", "-sort",
                             "-property", "installationPath"], capture_output=True, text=True).stdout
    for vs in salida.splitlines():
        bat = Path(vs.strip()) / "VC" / "Auxiliary" / "Build" / "vcvars64.bat"
        if bat.is_file():
            return bat
    raise SystemExit("Ningún Visual Studio tiene C++: instala «Desarrollo para el escritorio con C++».")


def main() -> int:
    vcvars = _vcvars()
    BIN.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="chimera_lanzador_") as tmp:
        tmp = Path(tmp)
        obj = tmp / "lanzador.obj"
        pasos = [f'cl /nologo /c /O1 /MT /GS /W4 /WX /Brepro /Fo"{obj}" "{AQUI / "lanzador.c"}"']
        for app in _apps():
            rc, res = tmp / f"{app.exe}.rc", tmp / f"{app.exe}.res"
            rc.write_text(RC.format(icono=str(ROOT / "icon" / app.icono).replace("\\", "\\\\"),
                                    manifiesto=str(AQUI / "lanzador.manifest").replace("\\", "\\\\"),
                                    titulo=app.titulo, exe=app.exe), encoding="utf-16")
            pasos.append(f'rc /nologo /fo"{res}" "{rc}"')
            pasos.append(f'link /nologo /Brepro /SUBSYSTEM:WINDOWS /MANIFEST:NO /OUT:"{BIN / (app.exe + ".exe")}" '
                         f'"{obj}" "{res}" user32.lib kernel32.lib')
        script = tmp / "compilar.bat"
        script.write_text("@echo off\r\n" + f'call "{vcvars}" >nul || exit /b 1\r\n'
                          + "".join(p + " || exit /b 1\r\n" for p in pasos), encoding="mbcs")
        r = subprocess.run(["cmd", "/c", str(script)], cwd=tmp)
        if r.returncode:
            print("ERROR: no se compilaron los lanzadores.")
            return 1
    for app in _apps():
        print("  ✓", (BIN / (app.exe + ".exe")).relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
