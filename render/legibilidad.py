"""Que cada carpeta del mapa se lea desde lejos: letra según su población y un nombre por carpeta primero.

Sin Qt: lo usan `layout` (al maquetar) y `painter` (al colocar rótulos)."""
from __future__ import annotations

import math
from collections.abc import Callable, Iterable
from typing import TypeVar

T = TypeVar("T")

#: Píxeles extra de letra que gana la carpeta más poblada sobre la mínima de pantalla.
EXTRA_MAX_PX = 5


def extra_px(archivos: float) -> int:
    """Más archivos, más letra: 1 archivo no suma nada, ~60 suman el tope."""
    if archivos <= 1:
        return 0
    return min(EXTRA_MAX_PX, round(1.2 * math.log2(archivos)))


def primeros_por_carpeta(nodos: Iterable[T], grupo: Callable[[T], str], peso: Callable[[T], float]) -> list[T]:
    """Los nodos por turnos entre carpetas: el mejor de cada una, luego el segundo de cada una…

    Con peso global, la carpeta más conectada se llevaba todo el sitio y las demás quedaban sin un
    solo nombre. Dentro de cada ronda manda el peso."""
    por: dict[str, list[T]] = {}
    for n in nodos:
        por.setdefault(grupo(n), []).append(n)
    rondas: list[tuple[int, float, T]] = []
    for lista in por.values():
        lista.sort(key=peso, reverse=True)
        rondas.extend((i, -peso(n), n) for i, n in enumerate(lista))
    rondas.sort(key=lambda r: (r[0], r[1]))
    return [r[2] for r in rondas]
