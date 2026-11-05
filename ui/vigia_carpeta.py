"""
vigia_carpeta.py — avisa cuando en la carpeta abierta en CODE aparece, desaparece o cambia de nombre
algo, también desde fuera (el Explorador, git, otro programa): el árbol y Ctrl+P se ponen al día solos.
Y cuando cambia lo escrito en un archivo (`tocados`): la pestaña abierta sin cambios propios se recarga.

Windows: `ReadDirectoryChangesW` sobre la raíz y sus subcarpetas, en un hilo que duerme hasta que
pasa algo (un solo identificador, sin sondear). Lo de dentro de `SKIP_DIRS` (build, .git,
node_modules…) no cuenta: ahí no mira el árbol. Una ráfaga (un `git checkout`) avisa una vez.
"""
from __future__ import annotations

import os
import struct
import sys
import threading

from PySide6.QtCore import QFileSystemWatcher, QObject, QTimer, Signal, Slot

from ..core.scan.walker import SKIP_DIRS

#: FILE_NOTIFY_CHANGE_FILE_NAME | DIR_NAME (crear, borrar, renombrar) | LAST_WRITE (lo escrito).
_NOMBRES = 0x1 | 0x2 | 0x10
#: La acción de FILE_NOTIFY_INFORMATION que es «cambió lo de dentro»; el resto, nombres.
_ESCRITO = 3
#: Cuánto se espera a que acabe una ráfaga antes de avisar.
ESPERA_MS = 250


def cuenta(rel: str) -> bool:
    """Si un cambio en `rel` (relativa a la raíz) puede tocar lo que enseña el árbol."""
    partes = [p for p in rel.replace("\\", "/").split("/") if p]
    if not partes or any(p.lower() in SKIP_DIRS for p in partes):
        return False
    nombre = partes[-1]
    return not (nombre.startswith("~$") or nombre.endswith((".tmp", ".swp", "~")))


def nombres(datos: bytes):
    """(acción, ruta) de un búfer de FILE_NOTIFY_INFORMATION (desplazamiento, acción, largo, nombre)."""
    pos = 0
    while pos + 12 <= len(datos):
        siguiente, accion, largo = struct.unpack_from("<III", datos, pos)
        yield accion, datos[pos + 12:pos + 12 + largo].decode("utf-16-le", "replace")
        if not siguiente:
            break
        pos += siguiente


class Vigia(QObject):
    """`vigilar(raiz)` cambia de carpeta (y deja la anterior); `cambio(raiz)` y `tocados(rutas)`,
    ya agrupados."""

    cambio = Signal(str)
    tocados = Signal(list)
    _crudo = Signal(str, bool, list)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._raiz = ""
        #: Lo del hilo de ahora: {"parar": Event, "h": identificador de la carpeta o None}.
        self._hilo: dict | None = None
        self._qt: QFileSystemWatcher | None = None
        self._espera = QTimer(self)
        self._espera.setSingleShot(True)
        self._espera.setInterval(ESPERA_MS)
        self._espera.timeout.connect(self._avisar)
        self._nombres = False
        self._escritos: set[str] = set()
        self._crudo.connect(self._al_cambiar)

    @property
    def raiz(self) -> str:
        return self._raiz

    def vigilar(self, raiz: str) -> None:
        raiz = os.path.normpath(raiz) if raiz else ""
        if raiz == self._raiz:
            return
        self.parar()
        self._raiz = raiz
        if not raiz or not os.path.isdir(raiz):
            return
        if sys.platform == "win32":
            self._hilo = {"parar": threading.Event(), "h": None}
            threading.Thread(target=self._bucle, args=(raiz, self._hilo), name="vigia-carpeta",
                             daemon=True).start()
        else:
            self._vigilar_con_qt(raiz)

    def parar(self) -> None:
        # Primero la señal y después el identificador (el hilo, al revés): uno de los dos ve al otro.
        if self._hilo is not None:
            self._hilo["parar"].set()
            if self._hilo["h"] is not None:
                import ctypes
                ctypes.windll.kernel32.CancelIoEx(ctypes.c_void_p(self._hilo["h"]), None)   # lo despierta
            self._hilo = None
        if self._qt is not None:
            self._qt.deleteLater()
            self._qt = None
        self._espera.stop()
        self._nombres, self._escritos = False, set()
        self._raiz = ""

    @Slot(str, bool, list)
    def _al_cambiar(self, raiz: str, nombres_: bool = True, escritos: list | None = None) -> None:
        if raiz != self._raiz:
            return
        self._nombres = self._nombres or nombres_
        self._escritos.update(escritos or [])
        self._espera.start()

    @Slot()
    def _avisar(self) -> None:
        nombres_, escritos = self._nombres, sorted(self._escritos)
        self._nombres, self._escritos = False, set()
        if nombres_:
            self.cambio.emit(self._raiz)
        if escritos:
            self.tocados.emit(escritos)

    # ── Windows ─────────────────────────────────────────────────────────────
    def _bucle(self, raiz: str, estado: dict) -> None:
        import ctypes
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateFileW.restype = wintypes.HANDLE
        k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                    wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        k32.ReadDirectoryChangesW.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, wintypes.BOOL,
                                              wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p,
                                              ctypes.c_void_p]
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        # FILE_LIST_DIRECTORY, compartido del todo (no impide borrar ni renombrar), y
        # FILE_FLAG_BACKUP_SEMANTICS, que es lo que deja abrir una carpeta.
        h = k32.CreateFileW(raiz, 0x0001, 0x1 | 0x2 | 0x4, None, 3, 0x02000000, None)
        if not h or h == wintypes.HANDLE(-1).value:
            return
        parar = estado["parar"]
        estado["h"] = h
        if parar.is_set():
            k32.CloseHandle(h)
            return
        bufer = ctypes.create_string_buffer(64 * 1024)
        devuelto = wintypes.DWORD()
        try:
            while not parar.is_set():
                if not k32.ReadDirectoryChangesW(h, bufer, len(bufer), True, _NOMBRES,
                                                 ctypes.byref(devuelto), None, None):
                    break                                   # cancelado, o la carpeta ya no está
                if parar.is_set():
                    break
                n = devuelto.value
                # 0 bytes = el búfer se desbordó: pasó mucho; mejor releer que perderse algo.
                hay_nombres, escritos = n == 0, []
                for accion, rel in (nombres(bufer.raw[:n]) if n else ()):
                    if not cuenta(rel):
                        continue
                    if accion == _ESCRITO:
                        ruta = os.path.join(raiz, rel)
                        if os.path.isfile(ruta):            # la carpeta de encima también «cambia»
                            escritos.append(ruta)
                    else:
                        hay_nombres = True
                if hay_nombres or escritos:
                    try:
                        self._crudo.emit(raiz, hay_nombres, escritos)
                    except RuntimeError:
                        break                               # la ventana se cerró
        finally:
            estado["h"] = None                              # que nadie cancele un identificador ajeno
            k32.CloseHandle(h)

    # ── otros sistemas: QFileSystemWatcher sobre cada carpeta que enseña el árbol ──
    def _vigilar_con_qt(self, raiz: str) -> None:
        self._qt = QFileSystemWatcher(self)
        carpetas = [raiz]
        for actual, dirs, _files in os.walk(raiz):
            dirs[:] = [d for d in dirs if d.lower() not in SKIP_DIRS]
            carpetas.extend(os.path.join(actual, d) for d in dirs)
            if len(carpetas) > 2000:
                break
        self._qt.addPaths(carpetas)
        self._qt.directoryChanged.connect(lambda _p: self._al_cambiar(raiz, True, []))
