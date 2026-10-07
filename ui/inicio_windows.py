"""
inicio_windows.py — «CODE listo al encender el equipo»: la entrada de CODE en el inicio de sesión.

Una sola entrada en `HKCU\\...\\Run` (la del usuario, sin permisos de administrador) que arranca
CODE oculto y persistente (ver `AnfitrionCode.persistente`). El desinstalador la quita
(`installer/chimera.iss`). Con `CHIMERA_HOME` (las pruebas) usa otro nombre, como las tuberías.
"""
from __future__ import annotations

import os
import sys

_CLAVE = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _nombre() -> str:
    home = os.environ.get("CHIMERA_HOME", "")
    if not home:
        return "ChimeraCode"
    from ..entrega_rapida import _sha1
    return "ChimeraCode-" + _sha1(home)[:8]


def leer() -> str | None:
    """La orden registrada, o None si CODE no arranca con Windows."""
    if sys.platform != "win32":
        return None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _CLAVE) as clave:
            return str(winreg.QueryValueEx(clave, _nombre())[0])
    except OSError:
        return None


def poner(orden: str | None) -> bool:
    """Con `orden`, la registra; con None, la quita. `False` si Windows no deja."""
    if sys.platform != "win32":
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _CLAVE, 0, winreg.KEY_SET_VALUE) as clave:
            if orden is None:
                try:
                    winreg.DeleteValue(clave, _nombre())
                except FileNotFoundError:
                    pass
            else:
                winreg.SetValueEx(clave, _nombre(), 0, winreg.REG_SZ, orden)
        return True
    except OSError:
        return False
