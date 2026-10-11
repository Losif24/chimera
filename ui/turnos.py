"""turnos.py — turnos cortos del GIL mientras un hilo de fondo trabaja en Python puro.

Con el turno de siempre (5 ms) un hilo que maqueta o pinta retiene el GIL, y cada llamada de la
ventana o del hilo de render a Python espera su vez: de ahí los tirones. Mientras haya trabajo de
fondo el turno baja a 1 ms; el último en salir deja el de antes."""
from __future__ import annotations

import sys
import threading
from contextlib import contextmanager

TURNO_S = 0.001

_candado = threading.Lock()
_activos = 0
_previo: float | None = None


@contextmanager
def cediendo():
    """Envuelve un trabajo de fondo: mientras dure, la ventana recupera el GIL cada milisegundo."""
    global _activos, _previo
    with _candado:
        if _activos == 0:
            _previo = sys.getswitchinterval()
            sys.setswitchinterval(min(_previo, TURNO_S))
        _activos += 1
    try:
        yield
    finally:
        with _candado:
            _activos -= 1
            if _activos == 0 and _previo is not None:
                sys.setswitchinterval(_previo)
                _previo = None
