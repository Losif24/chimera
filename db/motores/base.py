"""
base.py — lo que todo motor sabe hacer, y lo que devuelve.

Un motor vive entero en UN hilo (el suyo, ver `ui/db_trabajo.py`): conectar,
leer y escribir pasan allí. La única excepción es `cancelar()`, que se llama
desde la ventana mientras el hilo está ocupado.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from ..esquema import Esquema


class ErrorDeBase(Exception):
    """Un fallo que se enseña tal cual (con la sentencia que lo causó, si se sabe)."""

    def __init__(self, mensaje: str, indice: int | None = None, cancelada: bool = False):
        super().__init__(mensaje)
        self.mensaje, self.indice, self.cancelada = mensaje, indice, cancelada


@dataclass
class Resultado:
    columnas: list[str] = field(default_factory=list)
    filas: list[list] = field(default_factory=list)
    afectadas: int | None = None    # INSERT/UPDATE/DELETE
    duracion: float = 0.0           # segundos
    mas: bool = False               # quedan filas por traer (ver `seguir`)
    cursor: int = 0                 # con qué pedir las siguientes (0 = ninguna)
    transaccion: bool = False       # quedó una transacción abierta (un BEGIN sin COMMIT)


#: Un filtro de la rejilla: buscar un texto en cualquier columna o una condición
#: escrita a mano (lo de detrás del WHERE).
@dataclass
class Filtro:
    texto: str = ""
    donde: str = ""

    def vacio(self) -> bool:
        return not self.texto.strip() and not self.donde.strip()


class Motor(ABC):
    nombre = ""

    @abstractmethod
    def conectar(self) -> None: ...

    @abstractmethod
    def cerrar(self) -> None: ...

    @abstractmethod
    def cancelar(self) -> None:
        """Corta lo que se esté ejecutando. Se llama desde OTRO hilo."""

    @abstractmethod
    def esquema(self) -> Esquema: ...

    @abstractmethod
    def contar(self, tabla: str, filtro: Filtro | None = None) -> int: ...

    @abstractmethod
    def pagina(self, tabla: str, desde: int, cuantas: int, orden: list[tuple[str, bool]] | None = None,
               filtro: Filtro | None = None) -> Resultado:
        """Filas [desde, desde+cuantas) de una tabla; la primera columna es la clave de cada fila."""

    @abstractmethod
    def ejecutar(self, sql: str, cuantas: int) -> Resultado:
        """Una sentencia; si devuelve filas, las `cuantas` primeras y un cursor para seguir."""

    @abstractmethod
    def leer_solo(self, sql: str, cuantas: int) -> Resultado:
        """Una lectura en la que el motor rechaza cualquier escritura (las gráficas)."""

    @abstractmethod
    def seguir(self, cursor: int, cuantas: int) -> Resultado: ...

    @abstractmethod
    def soltar(self, cursor: int) -> None: ...

    @abstractmethod
    def aplicar(self, sentencias: list[tuple[str, list]]) -> int:
        """Todas en UNA transacción: o entran todas o ninguna. Devuelve las filas tocadas."""
