"""indice_espacial.py — qué piezas de una escena pueden caer en una ventana, sin recorrerlas todas.

Cubetas fijas sobre los límites de la escena; cada pieza va en todas las que toca. Lo que toca
demasiadas (un tronco que cruza el dibujo) va aparte y sale siempre. Devuelve candidatos en su
orden original: el recorte fino lo sigue haciendo el pintor."""
from __future__ import annotations

import math

#: Cubetas por el lado largo de la escena.
LADO_CUBETAS = 64
#: Una pieza que toca más cubetas que esto va en la lista de las que salen siempre.
MAX_CUBETAS_PIEZA = 48
#: Si la ventana cubre más que esta fracción de la escena, recorrer todo sale más barato.
FRACCION_TODO = 0.45


def cubre_casi_todo(ventana: tuple, limites: tuple) -> bool:
    """Si la ventana tapa tanto de la escena que filtrar no ahorra nada (ni construir el índice)."""
    x0, y0, x1, y1 = limites
    ancho = max(0.0, min(x1, ventana[2]) - max(x0, ventana[0]))
    alto = max(0.0, min(y1, ventana[3]) - max(y0, ventana[1]))
    return ancho * alto >= FRACCION_TODO * max(1.0, (x1 - x0) * (y1 - y0))


class IndiceEspacial:
    """Cajas (x0, y0, x1, y1) repartidas en cubetas; `en(ventana)` da los índices que pueden tocarla."""

    __slots__ = ("_x0", "_y0", "_celda", "_nx", "_ny", "_cubetas", "_siempre")

    def __init__(self, cajas: list[tuple[float, float, float, float]],
                 limites: tuple[float, float, float, float]):
        x0, y0, x1, y1 = limites
        self._x0, self._y0 = x0, y0
        self._celda = max(x1 - x0, y1 - y0, 1.0) / LADO_CUBETAS
        self._nx = max(1, math.ceil((x1 - x0) / self._celda))
        self._ny = max(1, math.ceil((y1 - y0) / self._celda))
        cubetas: dict[int, list[int]] = {}
        siempre: list[int] = []
        for i, (a0, b0, a1, b1) in enumerate(cajas):
            c0, c1 = self._col(a0), self._col(a1)
            f0, f1 = self._fila(b0), self._fila(b1)
            if (c1 - c0 + 1) * (f1 - f0 + 1) > MAX_CUBETAS_PIEZA:
                siempre.append(i)
                continue
            for f in range(f0, f1 + 1):
                base = f * self._nx
                for c in range(c0, c1 + 1):
                    cubetas.setdefault(base + c, []).append(i)
        self._cubetas = cubetas
        self._siempre = siempre

    # Fuera de los límites cuenta la cubeta del borde: la correspondencia es monótona, así que una
    # caja que toca la ventana comparte siempre alguna cubeta con ella.
    def _col(self, x: float) -> int:
        return min(self._nx - 1, max(0, int((x - self._x0) // self._celda)))

    def _fila(self, y: float) -> int:
        return min(self._ny - 1, max(0, int((y - self._y0) // self._celda)))

    def en(self, ventana: tuple[float, float, float, float]) -> list[int] | None:
        """Los índices, en orden, de lo que puede tocar `ventana`; None si conviene recorrerlo todo."""
        c0, c1 = self._col(ventana[0]), self._col(ventana[2])
        f0, f1 = self._fila(ventana[1]), self._fila(ventana[3])
        if (c1 - c0 + 1) * (f1 - f0 + 1) > FRACCION_TODO * self._nx * self._ny:
            return None
        vistos = set(self._siempre)
        cubetas = self._cubetas
        for f in range(f0, f1 + 1):
            base = f * self._nx
            for c in range(c0, c1 + 1):
                lista = cubetas.get(base + c)
                if lista:
                    vistos.update(lista)
        return sorted(vistos)
