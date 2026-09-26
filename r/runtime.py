"""
runtime.py — el R de Chimera: dónde está y con qué entorno se arranca.

Va dentro del instalador, en `{app}\\r` (ver `packaging/r_runtime.py`); en
desarrollo, en `build/r_runtime/R`; `CHIMERA_R` manda sobre los dos. No se mira
ningún otro R del equipo: así todo el mundo tiene el mismo, con los mismos
paquetes de serie, y nadie tiene que instalar nada.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
from pathlib import Path

from ..core.store import registry

MARCA = "chimera-runtime.json"
#: Lo que Chimera pone en cada sesión (llega como R_PROFILE_USER).
SESION_R = Path(__file__).resolve().parent / "sesion.R"
_RAIZ = Path(__file__).resolve().parents[1]
#: Variables de otro R instalado que confundirían al nuestro.
_AJENAS = ("R_HOME", "R_LIBS", "R_LIBS_SITE", "R_PROFILE", "R_ENVIRON", "R_ARCH")


def candidatas() -> list[Path]:
    salida = []
    if os.environ.get("CHIMERA_R"):
        salida.append(Path(os.environ["CHIMERA_R"]))
    if getattr(sys, "frozen", False):
        salida.append(Path(sys.executable).resolve().parent / "r")
    salida.append(_RAIZ / "build" / "r_runtime" / "R")
    return salida


def carpeta() -> Path | None:
    """La carpeta del R de Chimera, o `None` si esta instalación no lo trae."""
    for c in candidatas():
        if (c / "bin" / "x64" / "Rterm.exe").is_file():
            return c
    return None


def marca(base: Path | None = None) -> dict:
    """Lo que dice el runtime de sí mismo (`packaging/r_runtime.py` lo escribe)."""
    base = base or carpeta()
    if base is None:
        return {}
    try:
        datos = json.loads((base / MARCA).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return datos if isinstance(datos, dict) else {}


def version(base: Path | None = None) -> str:
    return str(marca(base).get("r") or "")


def rterm(base: Path) -> Path:
    return base / "bin" / "x64" / "Rterm.exe"


def rscript(base: Path) -> Path:
    return base / "bin" / "x64" / "Rscript.exe"


def programa(base: Path) -> list[str]:
    """La consola: sin guardar ni cargar el espacio de trabajo (el historial sí se carga);
    sin el saludo de R, que lo pone Chimera (ver `sesion.R`)."""
    return [str(rterm(base)), "--no-save", "--no-restore-data", "--quiet"]


def biblioteca_usuario(ver: str) -> Path:
    """Donde van los paquetes que instale el usuario: fuera de `{app}` (sobrevive a las
    actualizaciones y no pide permisos) y una por versión menor de R (4.6, 4.7…), porque
    los paquetes compilados no sirven de una a otra."""
    menor = ".".join(ver.split(".")[:2]) or "R"
    return registry.HOME / "r" / "paquetes" / menor


def historial() -> Path:
    return registry.HOME / "r" / "historial.Rhistory"


def carpeta_sesiones() -> Path:
    return registry.HOME / "r" / "sesiones"


def _kernel32():
    """kernel32 con los tipos puestos: sin ellos un HANDLE de 64 bits se recorta a int."""
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    k.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                             ctypes.POINTER(wintypes.DWORD)]
    k.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    return k


def _vivo(pid: int) -> bool:
    if pid == os.getpid():
        return True
    if sys.platform != "win32":
        try:
            os.kill(pid, 0)
        except OSError:
            return False
        return True
    import ctypes
    from ctypes import wintypes
    kernel32 = _kernel32()
    proceso = kernel32.OpenProcess(0x1000, False, pid)          # PROCESS_QUERY_LIMITED_INFORMATION
    if not proceso:
        return False
    codigo = wintypes.DWORD()
    try:
        return bool(kernel32.GetExitCodeProcess(proceso, ctypes.byref(codigo))) and codigo.value == 259
    finally:
        kernel32.CloseHandle(proceso)


def terminar(pid: int) -> None:
    """Cierra el R de una sesión (al salir o reiniciar): uno a mitad de un cálculo no se
    quedaría gastando memoria sin ventana. Sólo si ese pid sigue siendo un Rterm."""
    if not pid or sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes
    kernel32 = _kernel32()
    proceso = kernel32.OpenProcess(0x1000 | 0x0001, False, pid)   # QUERY_LIMITED_INFORMATION | TERMINATE
    if not proceso:
        return
    try:
        nombre = ctypes.create_unicode_buffer(1024)
        largo = wintypes.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(proceso, 0, nombre, ctypes.byref(largo)) \
                and nombre.value.lower().endswith("rterm.exe"):
            kernel32.TerminateProcess(proceso, 1)
    finally:
        kernel32.CloseHandle(proceso)


def limpiar_sesiones() -> None:
    """Las carpetas de sesiones de una ventana que ya no existe (se cerró mal)."""
    raiz = carpeta_sesiones()
    if not raiz.is_dir():
        return
    for sesion in raiz.iterdir():
        try:
            pid = int(sesion.name.split("-", 1)[0])
        except ValueError:
            continue
        if not _vivo(pid):
            shutil.rmtree(sesion, ignore_errors=True)


def nueva_sesion() -> Path:
    """Una carpeta por sesión de R: ahí escribe `sesion.R` (estado, gráficas) y la ventana lee.
    Lleva el pid de ESTA ventana para saber, al arrancar otra, cuáles quedaron huérfanas."""
    limpiar_sesiones()
    sesion = carpeta_sesiones() / f"{os.getpid()}-{int(time.time() * 1000)}"
    sesion.mkdir(parents=True, exist_ok=True)
    return sesion


def entorno(sesion: Path, ver: str) -> dict[str, str | None]:
    """Lo que se añade al entorno de la consola (`None` quita la variable)."""
    biblioteca = biblioteca_usuario(ver)
    biblioteca.mkdir(parents=True, exist_ok=True)       # si no existe, R pregunta si la crea
    historial().parent.mkdir(parents=True, exist_ok=True)
    salida: dict[str, str | None] = {clave: None for clave in _AJENAS}
    salida.update({
        "R_PROFILE_USER": str(SESION_R),
        "CHIMERA_R_SESION": str(sesion),
        "R_LIBS_USER": str(biblioteca),
        "R_HISTFILE": str(historial()),
        "R_HISTSIZE": "2000",
    })
    # Los mensajes de R en español (vienen con el runtime), salvo que se pida otro idioma.
    if not os.environ.get("LANGUAGE"):
        salida["LANGUAGE"] = "es"
    return salida
