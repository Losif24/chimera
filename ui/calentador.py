"""El calentamiento de las vistas: maquetarlas de fondo antes de que se pidan.

Cambiar de gráfica debe ser mostrar una escena ya hecha. Aquí se decide qué se calienta y en qué
orden (las vecinas de la vista actual primero) y se corre en un solo hilo que cede la ventana."""
from __future__ import annotations

import threading
from collections.abc import Callable

from .turnos import cediendo

# Nunca se calientan: la historia y el vecindario no se guardan en la caché, y el flujo espera a su recorrido.
NO_CALENTAR = frozenset({"vecindario", "historia", "flujo"})


def orden(modos: list[str], actual: str) -> list[str]:
    """Los modos por cercanía a `actual` en la barra de gráficas (la siguiente y la anterior, antes que
    las lejanas): es lo más probable que se pulse."""
    if actual not in modos:
        return list(modos)
    i = modos.index(actual)
    return sorted((m for m in modos if m != actual), key=lambda m: (abs(modos.index(m) - i), modos.index(m) < i))


class Calentador:
    """Un hilo de fondo que maqueta una lista de estados y se para en cuanto deja de ser vigente."""

    def __init__(self) -> None:
        self._cerrojo = threading.Lock()
        self._turno = 0

    def calentar(self, estados: list[dict], maquetar: Callable[[dict], object],
                 vigente: Callable[[], bool]) -> None:
        """`maquetar(estado)` por cada uno, en orden; se corta si `vigente()` deja de ser verdad
        o si llega otra petición (la última manda)."""
        if not estados:
            return
        with self._cerrojo:
            self._turno += 1
            mio = self._turno

        def trabajo() -> None:
            with cediendo():
                for estado in estados:
                    if mio != self._turno or not vigente():
                        return
                    try:
                        maquetar(estado)
                    except Exception:  # noqa: BLE001 — una vista que no se maqueta no para las demás
                        continue

        threading.Thread(target=trabajo, name="calentador", daemon=True).start()

    def parar(self) -> None:
        with self._cerrojo:
            self._turno += 1
