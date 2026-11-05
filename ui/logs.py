"""
logs.py — un registro por ventana en `%APPDATA%\\Chimera\\logs`.

Empaquetado no hay consola: un aviso de QML o una excepción en un slot se
perdían sin rastro. Aquí quedan escritos (`launcher.log`, `code.log`,
`analysis.log`), rotando a `.1` al pasar de medio mega.
"""
from __future__ import annotations

import faulthandler
import sys
import traceback
from datetime import datetime

from PySide6.QtCore import QtMsgType, qInstallMessageHandler

from .. import __version__
from ..core.store import registry

_MAX_BYTES = 512_000
_LEVELS = {
    QtMsgType.QtDebugMsg: "debug",
    QtMsgType.QtInfoMsg: "info",
    QtMsgType.QtWarningMsg: "aviso",
    QtMsgType.QtCriticalMsg: "error",
    QtMsgType.QtFatalMsg: "fatal",
}
_handle = None


def folder():
    return registry.HOME / "logs"


def install(role: str) -> None:
    global _handle
    path = folder() / f"{role}.log"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size > _MAX_BYTES:
            path.replace(path.with_suffix(".log.1"))
        _handle = path.open("a", encoding="utf-8", buffering=1)
    except OSError:
        return
    _handle.write(f"\n── {datetime.now():%Y-%m-%d %H:%M:%S} · Chimera {__version__} · {role} ──\n")

    def on_qt(mode, _context, message):
        _write(_LEVELS.get(mode, "?"), message)
        if sys.stderr:
            print(message, file=sys.stderr)

    previous_hook = sys.excepthook

    def on_exception(kind, value, tb):
        _write("excepción", "".join(traceback.format_exception(kind, value, tb)).rstrip())
        previous_hook(kind, value, tb)

    qInstallMessageHandler(on_qt)
    sys.excepthook = on_exception

    # Un cierre en seco (acceso inválido dentro de Qt) no pasa por excepthook: la pila de Python de
    # todos los hilos queda en el mismo log, que es lo único que dice qué lo provocó.
    faulthandler.enable(_handle, all_threads=True)


def _write(level: str, message: str) -> None:
    if _handle is None:
        return
    try:
        _handle.write(f"{datetime.now():%H:%M:%S} {level:<9} {message}\n")
    except (OSError, ValueError):
        pass
