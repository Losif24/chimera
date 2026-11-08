"""
reservas.py — cuántas apps deja preparadas el launcher, según la memoria del equipo.

Una reserva es la app ya cargada y oculta (ver `ipc.Hub` y `AnfitrionCode`):
abrirla es enseñar una ventana. Cuesta memoria, así que se reparten por
prioridad mientras quepan sin bajar del suelo de RAM libre; en un equipo
justo no se prepara ninguna y en uno holgado, todas.

Sin Qt: la decisión (`planear`) es pura y se prueba en `pruebas/test_reservas.py`.
"""
from __future__ import annotations

import os
import sys

#: Lo que ocupa cada reserva, en MB (aprox., con su ventana creada; la de
#: CODE lleva además el último proyecto montado: índice, árbol y pestañas).
COSTE_MB = {"code": 380, "analysis": 280, "db": 200, "r": 220, "terminal": 160}

#: Lo que se deja siempre libre: lo mayor de un mínimo fijo y una fracción de la RAM.
SUELO_MB = 1536
SUELO_FRACCION = 0.20
#: Margen extra para ARRANCAR una reserva nueva; las que ya están sólo se
#: quitan al bajar del suelo. Así no se arranca y se cierra la misma en bucle.
HOLGURA_MB = 384


def planear(prioridad: list[str], disponible_mb: float, total_mb: float,
            activas: set[str] | frozenset[str] = frozenset()) -> list[str]:
    """Las reservas que caben, en orden de `prioridad`.

    `disponible_mb` es la RAM libre de ahora, que ya descuenta las `activas`:
    se suman de vuelta para decidir como si no estuvieran."""
    suelo = max(SUELO_MB, total_mb * SUELO_FRACCION)
    libre = disponible_mb + sum(COSTE_MB.get(rol, 0) for rol in activas) - suelo
    elegidas = []
    for rol in prioridad:
        coste = COSTE_MB.get(rol)
        if coste is None or rol in elegidas:
            continue
        necesita = coste if rol in activas else coste + HOLGURA_MB
        if necesita <= libre:
            elegidas.append(rol)
            libre -= coste
    return elegidas


def memoria() -> tuple[float, float]:
    """(disponible, total) en MB; (0, 0) si el sistema no lo dice."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class _Estado(ctypes.Structure):
            _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD),
                        ("ullTotalPhys", ctypes.c_uint64), ("ullAvailPhys", ctypes.c_uint64),
                        ("ullTotalPageFile", ctypes.c_uint64), ("ullAvailPageFile", ctypes.c_uint64),
                        ("ullTotalVirtual", ctypes.c_uint64), ("ullAvailVirtual", ctypes.c_uint64),
                        ("ullAvailExtendedVirtual", ctypes.c_uint64)]

        estado = _Estado()
        estado.dwLength = ctypes.sizeof(_Estado)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(estado)):
            return 0.0, 0.0
        return estado.ullAvailPhys / 2**20, estado.ullTotalPhys / 2**20
    try:
        pagina = os.sysconf("SC_PAGE_SIZE")
        return (os.sysconf("SC_AVPHYS_PAGES") * pagina / 2**20,
                os.sysconf("SC_PHYS_PAGES") * pagina / 2**20)
    except (AttributeError, ValueError, OSError):
        return 0.0, 0.0
