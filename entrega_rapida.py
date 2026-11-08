"""
entrega_rapida.py — pasarle un encargo a Chimera ya abierto sin cargar Qt.

`ch-code archivo` (o «Abrir con Chimera CODE») con CODE abierto, o con su
reserva preparada, sólo tiene que escribir una línea en su tubería. Hacerlo
desde `ui/ipc.py` obligaba a importar PySide6 antes: ~1,5 s de un proceso que
ni siquiera enseña ventana. Aquí sólo hay biblioteca estándar; si algo no
cuadra se devuelve `False` y el camino de siempre lo hace todo.
"""
from __future__ import annotations

import json
import os
import re
import sys
import threading
from pathlib import Path

from .apps import APPS

#: Una app preparada de fondo por el launcher (ver `ui/ipc.py`): oculta y sin
#: el candado de su rol, que toma al primer encargo.
def reserva_de(rol: str) -> str:
    return rol + "-reserva"


RESERVA = reserva_de("code")
#: Comando de `chimera.py` → rol.
ROLES = {app.comando: app.rol for app in APPS}


def _usuario() -> str:
    """Lo mismo que `getpass.getuser()` (las mismas variables, en el mismo orden) sin importarlo:
    este archivo es la vía rápida de «Abrir con» y cada import se nota (~30 ms ése)."""
    for nombre in ("LOGNAME", "USER", "LNAME", "USERNAME"):
        if os.environ.get(nombre):
            return os.environ[nombre]
    import getpass
    return getpass.getuser()


def _sha1(texto: str) -> str:
    import hashlib                       # sólo con `CHIMERA_HOME` (las pruebas)
    return hashlib.sha1(texto.encode("utf-8")).hexdigest()


def nombre_tuberia(rol: str) -> str:
    """Por usuario, para no cruzarse con otra sesión de Windows; y con
    `CHIMERA_HOME` (las pruebas) aparte, para no hablar con la app real.
    Lo que corre desde el código fuente lleva «-fuente»: `ch-code` de la
    terminal sólo habla con la Chimera instalada, nunca con una de desarrollo."""
    user = re.sub(r"[^A-Za-z0-9_-]", "", _usuario()) or "user"
    home = os.environ.get("CHIMERA_HOME", "")
    suffix = "-" + _sha1(home)[:8] if home else ""
    fuente = "" if getattr(sys, "frozen", False) else "-fuente"
    return f"chimera-{rol}-{user}{fuente}{suffix}"


def encargo_por_ruta(rol: str, texto: str, cwd: Path) -> dict | None:
    """El mensaje para una carpeta o archivo que existe (relativo a `cwd`, así
    vale `ch-code .`); `None` si lo escrito no es una ruta."""
    texto = texto.strip().strip('"')
    # El Explorador en la raíz de una unidad manda `"C:\"`, y la barra se come
    # la comilla: llega `C:`, que a secas sería «la carpeta actual de C:».
    if len(texto) == 2 and texto[1] == ":" and texto[0].isalpha():
        texto += "\\"
    if not texto:
        return None
    ruta = Path(texto).expanduser()
    if not ruta.is_absolute():
        ruta = cwd / ruta
    if not ruta.exists():
        return None
    ruta = ruta.resolve()
    if rol == "code":
        if ruta.is_file():
            return {"cmd": "soloArchivo", "path": str(ruta)}
        return {"cmd": "openFolder", "folder": str(ruta)}
    if rol == "analysis":
        return {"cmd": "openPath", "path": str(ruta)}
    if rol == "db":
        if ruta.is_file():
            return {"cmd": "abrirBase", "path": str(ruta)}
        return {"cmd": "focus", "aviso": f"«{ruta.name or ruta}» es una carpeta: DB abre el archivo de la base."}
    if rol == "r":
        # Un script se abre en el editor; una carpeta pasa a ser la de trabajo de R.
        if ruta.is_file():
            return {"cmd": "abrirScript", "path": str(ruta)}
        return {"cmd": "abrirCarpeta", "folder": str(ruta)}
    if rol == "terminal":
        # Una pestaña en la carpeta; con un archivo, en la suya.
        return {"cmd": "abrirCarpeta", "folder": str(ruta if ruta.is_dir() else ruta.parent)}
    return {"cmd": "abrirRuta", "path": str(ruta)}


def _abierto(rol: str) -> bool:
    """Si el rol tiene su candado (el mutex con nombre de `ui/ipc.py`)."""
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenMutexW.restype = wintypes.HANDLE
    kernel32.OpenMutexW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel32.OpenMutexW(0x00100000, False, "Local\\" + nombre_tuberia(rol))
    if handle:
        kernel32.CloseHandle(handle)
        return True
    return False


def entregar(rol: str, mensaje: dict, paciencia_s: float = 15.0) -> bool:
    """`True` si el mensaje llegó a la tubería. Se espera el «ok» antes de
    salir (cerrar antes de que lo lea puede perderlo), pero una vez escrito
    cuenta como entregado: repetirlo abriría la ventana dos veces."""
    ruta = "\\\\.\\pipe\\" + nombre_tuberia(rol)
    escrito = threading.Event()
    contestado = threading.Event()

    def hablar():
        try:
            with open(ruta, "r+b", buffering=0) as tubo:
                tubo.write(json.dumps(mensaje, ensure_ascii=False).encode("utf-8") + b"\n")
                escrito.set()
                respuesta = b""
                while b"\n" not in respuesta:
                    trozo = tubo.read(64)
                    if not trozo:
                        break
                    respuesta += trozo
        except OSError:
            pass
        contestado.set()

    threading.Thread(target=hablar, daemon=True).start()
    contestado.wait(paciencia_s)
    return escrito.is_set()


def intentar(argv: list[str]) -> bool:
    """`argv` = [comando, argumentos…] de `chimera.py`. `True` si el encargo
    ya está en manos de una ventana abierta (y este proceso puede salir)."""
    if sys.platform != "win32" or not argv or argv[0] not in ROLES:
        return False
    rol, args = ROLES[argv[0]], argv[1:]
    if args[:1] == ["--mensaje"] and len(args) == 2:
        try:
            mensaje = json.loads(args[1])
        except ValueError:
            return False
    elif not args:
        # Abrir CODE otra vez (Inicio, Mayús+clic en la barra de tareas, `ch-code`) con CODE ya
        # abierto es una ventana más, como en cualquier editor. Las demás apps, al frente.
        mensaje = {"cmd": "newWindow" if rol == "code" and _abierto(rol) else "focus"}
    elif len(args) == 1:
        mensaje = encargo_por_ruta(rol, args[0], Path.cwd())
    else:
        return False
    if not isinstance(mensaje, dict) or not mensaje.get("cmd") or mensaje.get("cmd") == "reserva":
        return False
    if _abierto(rol):
        return entregar(rol, mensaje)
    if rol != "launcher" and _abierto(reserva_de(rol)):
        return entregar(reserva_de(rol), mensaje)
    return False
