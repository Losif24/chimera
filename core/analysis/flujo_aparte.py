"""flujo_aparte.py — leer el código del diagrama de flujo en un proceso aparte.

La primera lectura de un proyecto grande son 7-13 s de Python puro: en un hilo de la ventana se
quedaba con el GIL y todo iba a tirones. El hijo deja la caché en disco (`flujo.construir`) y la
ventana sólo la carga (~0,2 s). Si el proceso falla, se lee en el hilo como siempre."""
from __future__ import annotations

import os
import sys
from pathlib import Path

#: Más que esto esperando al hijo y se le deja: el hilo lee por su cuenta.
ESPERA_MAX_S = 300.0


def al_dia(view) -> bool:
    """Si la caché del grafo de flujo de esta vista vale tal cual (sin abrirla: por su `.firma`)."""
    from . import flujo

    try:
        ruta, firma = flujo._cache(view)
    except Exception:  # noqa: BLE001 — sin poder mirarla, se tiene por vieja
        return False
    return ruta is not None and bool(firma) and flujo.firma_guardada(ruta) == firma


def preparar(view, enfocada: bool) -> bool:
    """Deja la caché al día desde un proceso hijo; True si quedó al día. Bloquea: llamar desde un hilo.

    `enfocada`: la vista es la que va sin pruebas ni ejemplos (`ProjectView.enfocada`)."""
    if "grafo_flujo" in view.__dict__ or al_dia(view):
        return True
    db = getattr(view.repo, "db", None)
    if db is None:
        return False
    try:
        import multiprocessing

        contexto = multiprocessing.get_context("spawn")
        proc = contexto.Process(target=_hijo, name="chimera-flujo", daemon=True,
                                args=(str(db), view.name, str(view.root), enfocada))
        proc.start()
    except Exception:  # noqa: BLE001 — sin proceso, el hilo lee como antes
        return False
    proc.join(ESPERA_MAX_S)
    if proc.is_alive():
        proc.terminate()
        return False
    return proc.exitcode == 0 and al_dia(view)


def _hijo(db: str, nombre: str, raiz: str, enfocada: bool) -> None:
    """En el proceso hijo: abre el índice, lee el código y deja la caché (y su firma) en disco."""
    _bajar_prioridad()
    from ..store import Repository
    from . import ProjectView, flujo

    vista = ProjectView(Repository(Path(db)), nombre, Path(raiz))
    if enfocada and vista.enfocada is not None:
        vista = vista.enfocada
    flujo.construir(vista)


def _bajar_prioridad() -> None:
    """Por debajo de la ventana: aunque lea a tope, el ratón y el teclado van primero."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)
        except Exception:  # noqa: BLE001
            pass
    else:
        try:
            os.nice(5)
        except OSError:
            pass
