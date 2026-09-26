"""
db_trabajo.py — cada base abierta, con su propio hilo.

Una consulta lenta no puede congelar la ventana, y la conexión de SQLite es de
UN hilo: por eso cada base tiene el suyo, que abre la conexión, hace los
encargos de uno en uno y la cierra al final. La ventana pide con `pedir` y se
entera con una llamada de vuelta en SU hilo.

Por la señal sólo viaja el número del encargo: el resultado se deja en un dict.
Así lo aprendió HISTORIA (ver memoria): una señal de PySide conectada a una
lambda corre en el hilo que la emite; conectada a un método de un QObject que
vive en la ventana, llega a la ventana.
"""
from __future__ import annotations

import queue
import threading
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, Signal, Slot

from ..db.motores.base import ErrorDeBase, Motor


class Conexion(QObject):
    """Una base abierta. `pedir(trabajo, al_terminar)`: `trabajo(motor)` corre en el
    hilo de la base y `al_terminar(resultado, error)` en el de la ventana."""

    _hecho = Signal(int)

    def __init__(self, motor: Motor, parent: QObject | None = None,
                 antes: Callable[[], None] | None = None):
        """`antes`: lo que se hace en el hilo antes de conectar (arrancar el MySQL de
        XAMPP, ver `db/servidores_locales.py`); si lanza ErrorDeBase, no se conecta."""
        super().__init__(parent)
        self.motor = motor
        self._antes = antes
        self._cola: queue.Queue = queue.Queue()
        self._resultados: dict[int, tuple[Any, ErrorDeBase | None]] = {}
        self._avisos: dict[int, Callable[[Any, ErrorDeBase | None], None]] = {}
        self._cerrojo = threading.Lock()
        self._siguiente = 1
        self.ocupada = False
        self._hecho.connect(self._entregar)
        self._hilo = threading.Thread(target=self._bucle, name=f"db:{getattr(motor, 'ruta', '')}", daemon=True)
        self._hilo.start()

    def pedir(self, trabajo: Callable[[Motor], Any],
              al_terminar: Callable[[Any, ErrorDeBase | None], None] | None = None) -> int:
        numero = self._siguiente
        self._siguiente += 1
        if al_terminar is not None:
            self._avisos[numero] = al_terminar
        self._cola.put((numero, trabajo))
        return numero

    def cancelar(self) -> None:
        """Corta lo que esté ejecutando AHORA (lo encolado detrás sigue)."""
        if self.ocupada:
            self.motor.cancelar()

    def cerrar(self, espera: float = 3.0) -> None:
        self.cancelar()
        self._cola.put((0, None))
        self._hilo.join(espera)
        self._avisos.clear()

    # ── en el hilo de la base ───────────────────────────────────────────────
    def _bucle(self) -> None:
        conectada: ErrorDeBase | None = None
        try:
            if self._antes is not None:
                self._antes()
            self.motor.conectar()
        except ErrorDeBase as e:
            conectada = e
        while True:
            numero, trabajo = self._cola.get()
            if trabajo is None:
                break
            resultado, error = None, conectada
            if conectada is None:
                self.ocupada = True
                try:
                    resultado = trabajo(self.motor)
                except ErrorDeBase as e:
                    error = e
                except Exception as e:      # un fallo del programa no deja la base colgada
                    error = ErrorDeBase(f"{type(e).__name__}: {e}")
                finally:
                    self.ocupada = False
            with self._cerrojo:
                self._resultados[numero] = (resultado, error)
            self._hecho.emit(numero)
        try:
            self.motor.cerrar()
        except Exception:
            pass

    # ── en el hilo de la ventana ────────────────────────────────────────────
    @Slot(int)
    def _entregar(self, numero: int) -> None:
        with self._cerrojo:
            resultado, error = self._resultados.pop(numero, (None, None))
        aviso = self._avisos.pop(numero, None)
        if aviso is not None:
            aviso(resultado, error)


class Tareas(QObject):
    """Encargos que no son de una base (buscar una tabla en el código): cada uno en su
    hilo, con la misma vuelta que `Conexion` —`al_terminar(resultado, error)` en el de la
    ventana, y por la señal sólo el número—."""

    _hecho = Signal(int)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._resultados: dict[int, tuple[Any, Exception | None]] = {}
        self._avisos: dict[int, Callable[[Any, Exception | None], None]] = {}
        self._cerrojo = threading.Lock()
        self._siguiente = 1
        self._hecho.connect(self._entregar)

    def lanzar(self, trabajo: Callable[[], Any],
               al_terminar: Callable[[Any, Exception | None], None]) -> int:
        numero = self._siguiente
        self._siguiente += 1
        self._avisos[numero] = al_terminar

        def correr():
            resultado, error = None, None
            try:
                resultado = trabajo()
            except Exception as e:          # se entrega como error: la ventana no se queda esperando
                error = e
            with self._cerrojo:
                self._resultados[numero] = (resultado, error)
            self._hecho.emit(numero)

        threading.Thread(target=correr, name=f"tarea:{numero}", daemon=True).start()
        return numero

    @Slot(int)
    def _entregar(self, numero: int) -> None:
        with self._cerrojo:
            resultado, error = self._resultados.pop(numero, (None, None))
        aviso = self._avisos.pop(numero, None)
        if aviso is not None:
            aviso(resultado, error)
