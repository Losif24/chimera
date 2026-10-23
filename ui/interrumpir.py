"""
interrumpir.py — que un solo Ctrl+C baste para cortar lo que corre en una terminal.

Con un `.cmd` en marcha —el envoltorio de F5, `npm.cmd`, el `next.cmd` de `node_modules/.bin`—
el primer Ctrl+C no corta: `cmd.exe` pregunta «¿Desea terminar el trabajo por lotes (S/N)?» y
espera una tecla. Cada capa de `.cmd` hace su pregunta, y por eso había que pulsar Ctrl+C otra
vez, y otra. Aquí se reconoce la pregunta y se contesta «sí» (su primera letra —S, Y, O…— e Intro).

Sólo se contesta con las tres cosas a la vez, para no tocar nunca la pregunta de un programa
(un `del *.*`, un instalador): lo último que hizo la persona fue un Ctrl+C, la pregunta es lo
último que escribió la consola y lo único que sigue vivo bajo la shell es `cmd.exe`.
"""
from __future__ import annotations

import ctypes
import re
import sys
import threading
import time
from functools import lru_cache

from .enlaces import sin_ansi

#: Lo que pregunta `cmd.exe`, en cualquier idioma: «(S/N)?», «(Y/N)?», «(O/N) ?»… al final del texto.
_PREGUNTA = re.compile(r"\(([^\W\d_])/([^\W\d_])\)\s*\??\s*$")
#: Cuánto vale un Ctrl+C para contestar lo que venga (un servidor puede tardar en cerrarse) y cuánto
#: se alarga tras cada respuesta: la capa de fuera pregunta casi enseguida.
VENTANA_S = 20.0
REARME_S = 10.0
_COLA = 800
#: Si al ver la pregunta aún queda algo más vivo, se mira otra vez antes de rendirse.
_INTENTOS = 3
_PAUSA_S = 0.04
#: La consola se ayuda de estos procesos: no son «algo que corre».
_APOYO = frozenset({"conhost.exe", "openconsole.exe"})

_PROCESOS = 0x00000002           # TH32CS_SNAPPROCESS

if sys.platform == "win32":
    from ctypes import wintypes

    class _Entrada(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                    ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
                    ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
                    ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]

    @lru_cache(maxsize=1)
    def _kernel32():
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        k.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
        for nombre in ("Process32FirstW", "Process32NextW"):
            funcion = getattr(k, nombre)
            funcion.restype = wintypes.BOOL
            funcion.argtypes = (wintypes.HANDLE, ctypes.POINTER(_Entrada))
        k.CloseHandle.argtypes = (wintypes.HANDLE,)
        return k


def procesos() -> dict[int, tuple[int, str]]:
    """Los procesos vivos ahora: pid → (pid del padre, nombre del .exe en minúsculas)."""
    if sys.platform != "win32":
        return {}
    try:
        k = _kernel32()
        instantanea = k.CreateToolhelp32Snapshot(_PROCESOS, 0)
        if not instantanea or instantanea == ctypes.c_void_p(-1).value:
            return {}
        tabla: dict[int, tuple[int, str]] = {}
        try:
            entrada = _Entrada()
            entrada.dwSize = ctypes.sizeof(entrada)
            hay = k.Process32FirstW(instantanea, ctypes.byref(entrada))
            while hay:
                # Sin hilos es un proceso ya muerto que alguien aún tiene abierto.
                if entrada.cntThreads:
                    tabla[entrada.th32ProcessID] = (entrada.th32ParentProcessID, entrada.szExeFile.lower())
                hay = k.Process32NextW(instantanea, ctypes.byref(entrada))
        finally:
            k.CloseHandle(instantanea)
        return tabla
    except (OSError, AttributeError, ValueError):
        return {}


def hojas_del_arbol(raiz: int, tabla: dict | None = None) -> list[str] | None:
    """Los procesos que cuelgan de `raiz` y no tienen hijos (ella misma, si no tiene), por su nombre;
    None si `raiz` ya no existe. Con ellos se ve qué está de verdad corriendo bajo una shell."""
    tabla = procesos() if tabla is None else tabla
    if raiz not in tabla:
        return None
    hijos: dict[int, list[int]] = {}
    for pid, (padre, nombre) in tabla.items():
        if nombre not in _APOYO:
            hijos.setdefault(padre, []).append(pid)
    hojas, visto, pendientes = [], {raiz}, [raiz]
    while pendientes:
        pid = pendientes.pop()
        siguen = [h for h in hijos.get(pid, ()) if h not in visto]
        if not siguen:
            hojas.append(tabla[pid][1])
            continue
        visto.update(siguen)
        pendientes.extend(siguen)
    return hojas


class RespondeLotes:
    """Contesta «sí» a la pregunta de `cmd.exe` tras un Ctrl+C (ver el comienzo del módulo).

    `escrito()` lo llama quien manda teclas a la consola; `alimentar()`, quien lee lo que ella
    escribe (el hilo lector). `hojas` y `reloj` se pueden sustituir en las pruebas."""

    def __init__(self, hojas=hojas_del_arbol, reloj=time.monotonic) -> None:
        self._hojas = hojas
        self._reloj = reloj
        self._candado = threading.Lock()
        self._hasta = 0.0
        self._cola = ""

    def escrito(self, datos: str) -> None:
        """Lo que la persona manda a la consola: acabar en Ctrl+C abre la ventana de respuesta;
        teclear cualquier otra cosa la cierra. Las respuestas de la propia terminal (posición del
        cursor, foco) no cuentan."""
        limpio = sin_ansi(datos)
        if not limpio:
            return
        with self._candado:
            self._cola = ""
            self._hasta = self._reloj() + VENTANA_S if limpio.endswith("\x03") else 0.0

    def alimentar(self, trozo: str, pid: int) -> str:
        """Lo que escribe la consola; devuelve con qué contestar a la pregunta (la letra y Intro:
        cmd la lee como una línea), o ""."""
        if self._reloj() >= self._hasta:             # casi siempre: sin candado ni trabajo
            return ""
        with self._candado:
            if self._reloj() >= self._hasta:
                return ""
            self._cola = (self._cola + trozo)[-_COLA:]
            pregunta = _PREGUNTA.search(sin_ansi(self._cola))
        if pregunta is None or not self._solo_cmd(pid):
            return ""
        with self._candado:
            self._cola = ""
            self._hasta = self._reloj() + REARME_S
        return pregunta.group(1) + "\r"

    def _solo_cmd(self, pid: int) -> bool:
        for intento in range(_INTENTOS):
            hojas = self._hojas(pid)
            if hojas and all(h == "cmd.exe" for h in hojas):
                return True
            if intento + 1 < _INTENTOS:
                time.sleep(_PAUSA_S)
        return False
