"""
ipc.py — que el launcher, CODE y ANÁLISIS se hablen entre sí.

Son tres procesos (tres .exe empaquetados). Cada uno escucha en un
`QLocalServer` con nombre propio —una tubería con nombre en Windows— y un
mensaje es una línea JSON: `{"cmd": "openFile", "path": ..., "line": 12}`.

Si el destino no está abierto se arranca su ejecutable con el mensaje en la
línea de órdenes (`--mensaje <json>`) y lo atiende nada más cargar.

El candado de «una copia por rol» es un mutex con nombre de Windows, no el
servidor: una app ocupada (el hilo de la ventana bloqueado unos segundos) no
acepta conexiones, pero su mutex sigue ahí, así que nadie la da por cerrada.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import shiboken6
from PySide6.QtCore import Property, QObject, QProcess, Signal, Slot
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from ..entrega_rapida import RESERVA as _RESERVA
from ..entrega_rapida import nombre_tuberia

#: Un CODE preparado de fondo por el launcher, sin candado de «code»: se
#: queda con él (y enseña su ventana ya creada) al primer encargo.
RESERVA = _RESERVA
ROLES = ("launcher", "code", "analysis", RESERVA)

#: El .exe de cada rol dentro de la carpeta instalada.
EXE_NAMES = {
    "launcher": "Chimera.exe",
    "code": "ChimeraCode.exe",
    "analysis": "ChimeraAnalisis.exe",
}

#: El comando de `chimera.py` que abre cada rol en desarrollo.
COMMANDS = {"launcher": "gui", "code": "code", "analysis": "analisis"}

MESSAGE_FLAG = "--mensaje"

_CONNECT_MS = 250
#: Cuánto se espera, por defecto, a que el otro diga que lo recibió.
_ACK_MS = 1500
_ACK = b"ok"


def server_name(role: str) -> str:
    """El mismo nombre que usa `entrega_rapida.py` (sin Qt)."""
    return nombre_tuberia(role)


def split_message(args: list[str]) -> tuple[list[str], dict | None]:
    """Saca `--mensaje <json>` de los argumentos de un comando."""
    if MESSAGE_FLAG not in args:
        return args, None
    at = args.index(MESSAGE_FLAG)
    raw = args[at + 1] if at + 1 < len(args) else ""
    rest = args[:at] + args[at + 2:]
    try:
        message = json.loads(raw)
    except ValueError:
        return rest, None
    return rest, message if isinstance(message, dict) else None


# ── el candado ──────────────────────────────────────────────────────────────
if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.CreateMutexW.restype = wintypes.HANDLE
    _kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    _kernel32.OpenMutexW.restype = wintypes.HANDLE
    _kernel32.OpenMutexW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _SYNCHRONIZE = 0x00100000
    _ERROR_ALREADY_EXISTS = 183
else:
    _kernel32 = None

#: Los mutex tomados por este proceso: viven lo que viva él.
_HELD: dict[str, int] = {}
#: Los Hub cerrados (ver `Hub.close`).
_CERRADOS: list = []


def _mutex_name(role: str) -> str:
    return "Local\\" + server_name(role)


def _acquire(role: str) -> bool:
    if _kernel32 is None:
        return not _socket_alive(role)
    if role in _HELD:
        return True
    handle = _kernel32.CreateMutexW(None, False, _mutex_name(role))
    if not handle:
        return False
    if ctypes.get_last_error() == _ERROR_ALREADY_EXISTS:
        _kernel32.CloseHandle(handle)
        return False
    _HELD[role] = handle
    return True


def _release(role: str) -> None:
    handle = _HELD.pop(role, None)
    if handle and _kernel32 is not None:
        _kernel32.CloseHandle(handle)


def _socket_alive(role: str) -> bool:
    sock = QLocalSocket()
    sock.connectToServer(server_name(role))
    alive = sock.waitForConnected(_CONNECT_MS)
    if alive:
        sock.abort()
    return alive


def is_running(role: str) -> bool:
    if _kernel32 is None:
        return _socket_alive(role)
    if role in _HELD:
        return True
    handle = _kernel32.OpenMutexW(_SYNCHRONIZE, False, _mutex_name(role))
    if handle:
        _kernel32.CloseHandle(handle)
        return True
    return False


def deliver(role: str, message: dict, patience_ms: int = _ACK_MS) -> bool:
    """Entrega el mensaje sólo si el rol ya está abierto, y sólo da `True`
    cuando el otro contesta «ok»: cerrar antes de que lo lea puede perderlo.
    Con `patience_ms` largo espera a una app ocupada (el hilo de su ventana
    bloqueado) en vez de rendirse."""
    payload = json.dumps(message, ensure_ascii=False).encode("utf-8") + b"\n"
    deadline = time.monotonic() + max(patience_ms, _CONNECT_MS) / 1000
    while True:
        sock = QLocalSocket()
        sock.connectToServer(server_name(role))
        if sock.waitForConnected(_CONNECT_MS):
            sock.write(payload)
            reply = b""
            while b"\n" not in reply and time.monotonic() < deadline:
                if sock.waitForReadyRead(100):
                    reply += bytes(sock.readAll())
                elif sock.state() == QLocalSocket.LocalSocketState.UnconnectedState:
                    break
            sock.abort()
            if reply.startswith(_ACK):
                return True
        if time.monotonic() >= deadline or not is_running(role):
            return False
        time.sleep(0.1)


def launch_command(role: str, message: dict | None = None) -> tuple[str, list[str]]:
    """Programa y argumentos para arrancar un rol: el .exe hermano si está
    empaquetado; si no, `pythonw chimera.py <comando>` (sin consola)."""
    if getattr(sys, "frozen", False):
        program = str(Path(sys.executable).with_name(EXE_NAMES[role]))
        args: list[str] = []
    else:
        python = Path(sys.executable)
        windowless = python.with_name("pythonw.exe")
        program = str(windowless if windowless.is_file() else python)
        script = Path(__file__).resolve().parents[1] / "chimera.py"
        args = [str(script), COMMANDS[role]]
    if message:
        args += [MESSAGE_FLAG, json.dumps(message, ensure_ascii=False)]
    return program, args


def launch(role: str, message: dict | None = None) -> bool:
    program, args = launch_command(role, message)
    if not Path(program).is_file():
        print(f"No encuentro {program} para abrir {role}.", file=sys.stderr)
        return False
    ok, _pid = QProcess.startDetached(program, args)
    return bool(ok)


def send(role: str, message: dict) -> bool:
    """Al rol abierto; si no lo está, a la reserva de CODE o lo arranca."""
    return (deliver(role, message)
            or (role == "code" and not is_running("code") and deliver(RESERVA, message))
            or launch(role, message))


class Hub(QObject):
    """El extremo de un proceso: escucha lo suyo y manda a los demás."""

    messageReceived = Signal("QVariantMap")

    def __init__(self, role: str, initial: dict | None = None, parent=None):
        super().__init__(parent)
        assert role in ROLES, role
        self._role = role
        self._initial = initial or {}
        self._server = QLocalServer(self)
        self._server.newConnection.connect(self._accept)
        self._sockets: set = set()

    role = Property(str, lambda self: self._role, constant=True)
    #: El mensaje con el que se arrancó este proceso (vacío si ninguno).
    initialMessage = Property("QVariantMap", lambda self: self._initial, constant=True)

    def listen(self) -> bool:
        """`False` si ya hay otra copia de este rol abierta."""
        if not _acquire(self._role):
            return False
        name = server_name(self._role)
        self._server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        if not self._server.listen(name):
            QLocalServer.removeServer(name)
            if not self._server.listen(name):
                # El candado es nuestro: se abre igual, sólo que sorda.
                print(f"ipc: no se pudo escuchar en {name}: "
                      f"{self._server.errorString()}", file=sys.stderr)
        return True

    def close(self) -> None:
        # Un Hub que ya atendió conexiones NO se puede destruir a mitad de
        # programa: el recolector de Python lo borra cuando le toca y Qt
        # revienta en el siguiente `processEvents` (2 de cada 15 vueltas,
        # reproducido). Cerrado se queda vivo hasta salir: pesa nada.
        _CERRADOS.append(self)
        for sock in list(self._sockets):
            if shiboken6.isValid(sock):
                for signal in (sock.readyRead, sock.disconnected):
                    try:
                        signal.disconnect()
                    except (RuntimeError, TypeError):
                        pass
                sock.abort()
        self._sockets.clear()
        self._server.close()
        _release(self._role)

    @Slot()
    def _accept(self) -> None:
        while self._server.hasPendingConnections():
            sock = self._server.nextPendingConnection()
            buffer = bytearray()

            def read(sock=sock, buffer=buffer):
                # Un mensaje («quit») puede cerrar la app y llevarse el socket
                # antes de que llegue su `disconnected`.
                if not shiboken6.isValid(sock):
                    return
                buffer.extend(bytes(sock.readAll()))
                while b"\n" in buffer:
                    line, _, rest = bytes(buffer).partition(b"\n")
                    buffer[:] = rest
                    if sock.state() == QLocalSocket.LocalSocketState.ConnectedState:
                        sock.write(_ACK + b"\n")
                        sock.flush()
                    self._dispatch(line)

            def closed(sock=sock, read=read):
                read()
                self._sockets.discard(sock)
                if shiboken6.isValid(sock):
                    sock.deleteLater()

            self._sockets.add(sock)
            sock.readyRead.connect(read)
            sock.disconnected.connect(closed)
            read()

    def _dispatch(self, line: bytes) -> None:
        try:
            message = json.loads(line.decode("utf-8"))
        except ValueError:
            return
        if isinstance(message, dict) and message.get("cmd"):
            self.messageReceived.emit(message)

    # ── desde QML ───────────────────────────────────────────────────────────
    @Slot(str, "QVariantMap", result=bool)
    def send(self, role: str, message: dict) -> bool:
        if role == self._role:
            self.messageReceived.emit(message)
            return True
        return send(role, dict(message))

    @Slot(str, "QVariantMap", result=bool)
    def deliver(self, role: str, message: dict) -> bool:
        return deliver(role, dict(message))

    @Slot(str, result=bool)
    def isRunning(self, role: str) -> bool:
        return role == self._role or is_running(role)

    @Slot()
    def announceReady(self) -> None:
        """Avisa al launcher (si está abierto) de que esta ventana ya se ve."""
        if self._role != "launcher":
            deliver("launcher", {"cmd": "ready", "role": self._role})
