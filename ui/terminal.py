"""
terminal.py — una consola real, dentro del editor.

`pywinpty` habla con ConPTY —el pseudo-terminal de Windows de verdad, el
mismo que usa Windows Terminal—, así que lo que corre aquí dentro es una
PowerShell (con el perfil del usuario: oh-my-posh, Terminal-Icons…), un
`cmd.exe` o un Git Bash de verdad. El otro lado, el que entiende las
secuencias VT y pinta, es `TerminalPanel.qml`.

**Por qué un hilo aparte.**  `PtyProcess.read()` bloquea hasta que hay algo
que leer; bloquear el hilo de la ventana sería congelarla mientras la shell
no diga nada.

**Por qué la salida se junta.**  Un `build.bat` de PyInstaller escupe miles
de líneas en ráfagas de 4 KB: una señal por trozo eran cientos de viajes al
intérprete de QML por segundo y la ventana dejaba de responder. El hilo lector
acumula y el hilo de la ventana recoge lo que haya como mucho cada 15 ms.

**Por qué el `import winpty` va dentro de `start()`.**  Si faltara en el .exe,
un fallo al importar arriba se llevaría por delante el registro del tipo en
QML y con él la ventana entera; aquí dentro sólo falla la terminal.
"""
from __future__ import annotations

import base64
import contextlib
import ctypes
import os
import shutil
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot
from PySide6.QtGui import QFontDatabase
from PySide6.QtQml import QmlElement

QML_IMPORT_NAME = "chimera"
QML_IMPORT_MAJOR_VERSION = 1

#: Las fuentes con los glifos de oh-my-posh / Terminal-Icons (Nerd Fonts), en
#: orden de preferencia. Sin ninguna, el prompt sale con cuadraditos.
_NERD_FONTS = ("Hack Nerd Font Mono", "CaskaydiaMono Nerd Font Mono",
               "CaskaydiaCove Nerd Font Mono", "JetBrainsMono Nerd Font Mono",
               "MesloLGS Nerd Font Mono", "MesloLGS NF", "FiraCode Nerd Font Mono",
               "Hack Nerd Font", "CaskaydiaCove Nerd Font")
_PLAIN_FONTS = ("Cascadia Mono", "Consolas", "Courier New")


def terminal_font_family() -> str:
    families = set(QFontDatabase.families())
    for name in _NERD_FONTS + _PLAIN_FONTS:
        if name in families:
            return name
    return "Consolas"


def _git_bash() -> str | None:
    for candidate in (shutil.which("bash.exe"),
                      r"C:\Program Files\Git\bin\bash.exe",
                      r"C:\Program Files (x86)\Git\bin\bash.exe"):
        # El `bash.exe` de System32 es el de WSL, no Git Bash.
        if candidate and Path(candidate).is_file() and "system32" not in candidate.lower():
            return candidate
    return None


def available_shells() -> list[dict]:
    """Las shells que hay en esta máquina, para el desplegable de «+»."""
    out = []
    pwsh = shutil.which("pwsh.exe")
    if pwsh:
        out.append({"id": "pwsh", "label": "PowerShell 7"})
    if shutil.which("powershell.exe"):
        out.append({"id": "powershell", "label": "Windows PowerShell"})
    out.append({"id": "cmd", "label": "Símbolo del sistema"})
    if _git_bash():
        out.append({"id": "bash", "label": "Git Bash"})
    return out


# ── la carpeta actual: cada shell la avisa con OSC 9;9 ─────────────────────
# El autocompletado necesita saber dónde está la shell DE VERDAD, no dónde se
# abrió. `TerminalCore.js` ya lee el aviso; aquí se le enseña a cada shell a
# mandarlo. En PowerShell 7 con `LocationChangedAction`, sin tocar el prompt
# (oh-my-posh sigue leyendo bien el código de salida del último comando).
_PWSH_CARPETA = r"""
function global:__ChimeraCarpeta {
    $l = $ExecutionContext.SessionState.Path.CurrentLocation
    if ($l.Provider.Name -eq 'FileSystem') { [Console]::Write("$([char]27)]9;9;`"$($l.ProviderPath)`"$([char]27)\") }
}
if ($ExecutionContext.InvokeCommand.PSObject.Properties['LocationChangedAction']) {
    $global:__ChimeraAntes = $ExecutionContext.InvokeCommand.LocationChangedAction
    $ExecutionContext.InvokeCommand.LocationChangedAction = {
        param($origen, $cambio)
        if ($global:__ChimeraAntes) { & $global:__ChimeraAntes $origen $cambio }
        __ChimeraCarpeta
    }
} else {
    $global:__ChimeraPrompt = $function:prompt
    function global:prompt { $texto = & $global:__ChimeraPrompt; __ChimeraCarpeta; $texto }
}
__ChimeraCarpeta
"""


def _entorno_carpeta(shell_argv: list[str], env: dict) -> list[str]:
    """El argv y el entorno con el aviso de carpeta de cada shell."""
    nombre = Path(shell_argv[0]).name.lower()
    if nombre in ("pwsh.exe", "powershell.exe"):
        codificado = base64.b64encode(_PWSH_CARPETA.encode("utf-16-le")).decode("ascii")
        return shell_argv + ["-NoExit", "-EncodedCommand", codificado]
    if nombre == "bash.exe":
        anterior = env.get("PROMPT_COMMAND", "")
        env["PROMPT_COMMAND"] = ("printf '\\033]9;9;%s\\033\\\\' \"$(pwd -W)\""
                                 + (f"; {anterior}" if anterior else ""))
        return shell_argv
    # cmd.exe: `$E]9;9;$P$E\` delante de su prompt de siempre.
    env["PROMPT"] = "$E]9;9;$P$E\\" + env.get("PROMPT", "$P$G")
    return shell_argv


def _shell_command(shell: str, load_profile: bool) -> tuple[list[str], str]:
    """El argv de la shell y su nombre legible. PowerShell carga el perfil del
    usuario salvo que se pida lo contrario: el emulador ya entiende colores de
    24 bits y glifos Nerd Font, así que el prompt de oh-my-posh se ve igual
    que en Windows Terminal."""
    if shell in ("pwsh", "powershell", ""):
        for exe, label in (("pwsh.exe", "PowerShell 7"), ("powershell.exe", "Windows PowerShell")):
            if shell == "powershell" and exe == "pwsh.exe":
                continue
            found = shutil.which(exe)
            if found:
                args = [found, "-NoLogo"]
                if not load_profile:
                    args.append("-NoProfile")
                return args, label
    if shell == "bash":
        bash = _git_bash()
        if bash:
            return [bash, "--login", "-i"], "Git Bash"
    return [os.environ.get("COMSPEC", "cmd.exe")], "Símbolo del sistema"


@QmlElement
class TerminalSession(QObject):
    """Una consola.  `start()` la abre, `write()` le manda teclas,
    `output` trae lo que responde.  Una instancia por terminal: el editor
    puede tener varias abiertas a la vez (ver `TerminalDock.qml`)."""

    output = Signal(str)
    finished = Signal()
    _pending = Signal()
    shellNameChanged = Signal()

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._pty = None
        self._alive = False
        self._lock = threading.Lock()
        self._buffer: list[str] = []
        self._flush_armed = False
        self._shell_name = ""
        self._exit_code = -1
        #: Cuándo llegó lo último que escribió la consola (ver `_vigilar`).
        self._ultimo_dato = 0.0
        self._program: list[str] = []
        self._program_label = ""
        self._entorno: dict[str, str | None] = {}
        self._pending.connect(self._arm_flush)

    def _get_shell_name(self) -> str:
        return self._shell_name

    shellName = Property(str, _get_shell_name, notify=shellNameChanged)

    def _get_program(self) -> list:
        return self._program

    def _set_program(self, argv) -> None:
        self._program = [str(a) for a in (argv or [])]

    #: Un programa en vez de una shell (la pestaña «▶ ejercicio.py»): se lanza
    #: tal cual en la consola, sin prompt ni aviso de carpeta.
    program = Property("QVariantList", _get_program, _set_program)
    programLabel = Property(str, lambda self: self._program_label,
                            lambda self, valor: setattr(self, "_program_label", valor))

    def _set_entorno(self, valores) -> None:
        self._entorno = {str(k): (None if v is None else str(v)) for k, v in dict(valores or {}).items()}

    #: Variables que se añaden al entorno del programa; `null` quita la que hubiera (Chimera R).
    environment = Property("QVariantMap", lambda self: dict(self._entorno), _set_entorno)

    @Slot(result=int)
    def exitCode(self) -> int:
        return self._exit_code

    @Slot(str, int, int)
    @Slot(str, int, int, str)
    @Slot(str, int, int, str, bool)
    def start(self, cwd: str, cols: int, rows: int, shell: str = "",
              load_profile: bool = True) -> None:
        if self._alive:
            return
        try:
            import winpty
        except ImportError:
            self.output.emit("No se encuentra pywinpty: la terminal no puede abrirse.\r\n")
            self.finished.emit()
            return

        env = dict(os.environ)
        env.update({"TERM": "xterm-256color", "COLORTERM": "truecolor",
                    "TERM_PROGRAM": "Chimera"})
        if self._program:
            argv, label = list(self._program), self._program_label or Path(self._program[0]).stem
            env["PYTHONUNBUFFERED"] = "1"
        else:
            argv, label = _shell_command(shell, load_profile)
            argv = _entorno_carpeta(argv, env)
        for clave, valor in self._entorno.items():
            if valor is None:
                env.pop(clave, None)
            else:
                env[clave] = valor
        try:
            with _ctrl_c_heredable():
                self._pty = winpty.PtyProcess.spawn(
                    argv, cwd=cwd or None, env=env,
                    dimensions=(max(4, rows), max(10, cols)))
        except (OSError, ValueError) as error:
            self.output.emit(f"No se ha podido abrir la terminal: {error}\r\n")
            self.finished.emit()
            return

        self._shell_name = label
        self.shellNameChanged.emit()
        self._exit_code = -1
        self._alive = True
        self._ultimo_dato = time.monotonic()
        threading.Thread(target=self._read_loop, args=(self._pty,), daemon=True).start()
        threading.Thread(target=self._vigilar, args=(self._pty,), daemon=True).start()

    #: Tras morir el proceso, ConPTY sigue soltando lo que tenía pintado —con 3.000 líneas, casi
    #: 4 s más, en trozos seguidos—: se cierra cuando la consola lleva este rato callada (el EOF
    #: propio llega ~1,2 s después del último trozo, y en un «echo», a los 5 s). Con techo.
    CALLADA_S = 0.8
    ESPERA_MAX_S = 30.0

    def _vigilar(self, pty) -> None:
        """ConPTY no cierra su tubería cuando el proceso termina: el EOF llegaba 5-8 s después
        (un «echo» tardaba eso en decir «terminó», y una compilación, lo mismo de más). Se mira
        si el proceso sigue vivo; cuando no, se deja escurrir la salida y se cierra la consola,
        con lo que `_read_loop` acaba al momento con su código de salida."""
        try:
            while self._pty is pty and pty.isalive():
                time.sleep(0.1)
            muerto = time.monotonic()
            while self._pty is pty and time.monotonic() - muerto < self.ESPERA_MAX_S \
                    and time.monotonic() - self._ultimo_dato < self.CALLADA_S:
                time.sleep(0.05)
            if self._pty is pty and self._alive:
                try:
                    self._exit_code = int(pty.exitstatus) if pty.exitstatus is not None else -1
                except (TypeError, ValueError):
                    pass
                # El socket de pywinpty a mano: `close()` no hace nada si `isalive()` ya lo marcó
                # como cerrado, y la lectura seguía bloqueada hasta el EOF tardío.
                for recurso in (getattr(pty, "fileobj", None), getattr(pty, "_server", None)):
                    try:
                        if recurso is not None:
                            recurso.close()
                    except OSError:
                        pass
        except (OSError, RuntimeError, AttributeError):
            pass

    def _read_loop(self, pty) -> None:
        # `self._pty is pty`: tras `stop()` —o un stop+start seguido— este hilo
        # sigue leyendo la consola VIEJA; sin la guarda apagaba `_alive` de la
        # nueva y le soltaba «[proceso terminado]» encima.
        try:
            while True:
                try:
                    chunk = pty.read(8192)
                except (EOFError, OSError):
                    break
                if not chunk or self._pty is not pty:
                    break
                self._ultimo_dato = time.monotonic()
                with self._lock:
                    self._buffer.append(chunk)
                    arm = not self._flush_armed
                    self._flush_armed = True
                if arm:
                    self._pending.emit()
            if self._pty is pty:
                try:
                    if pty.exitstatus is not None:
                        self._exit_code = int(pty.exitstatus)
                except (TypeError, ValueError):
                    pass
                self._alive = False
                self._pending.emit()
        except RuntimeError:
            # Se cerró la pestaña de esta terminal y QML ya destruyó el objeto.
            pass

    @Slot()
    def _arm_flush(self) -> None:
        QTimer.singleShot(15, self._flush)

    def _flush(self) -> None:
        with self._lock:
            data = "".join(self._buffer)
            self._buffer.clear()
            self._flush_armed = False
        if data:
            self.output.emit(data)
        if not self._alive and self._pty is not None:
            self._pty = None
            self.finished.emit()

    @Slot(str)
    def write(self, data: str) -> None:
        if self._alive and self._pty is not None:
            try:
                self._pty.write(data)
            except (OSError, ValueError, EOFError):
                pass

    @Slot(int, int)
    def resize(self, cols: int, rows: int) -> None:
        if self._alive and self._pty is not None:
            try:
                self._pty.setwinsize(max(4, rows), max(10, cols))
            except OSError:
                pass

    @Slot()
    def stop(self) -> None:
        pty, self._pty = self._pty, None
        self._alive = False
        if pty is not None:
            # En otro hilo: `terminate()` duerme 0,1-0,2 s esperando al
            # proceso, y cerrar varias terminales congelaba la ventana.
            threading.Thread(target=_terminate, args=(pty,), daemon=True).start()


@contextlib.contextmanager
def _ctrl_c_heredable():
    """El programa nuevo hereda si hace caso a Ctrl+C. Chimera abierto desde el launcher (o al
    reabrir DB, con CREATE_NEW_PROCESS_GROUP) lo ignora, y así ni R ni un .py se cortaban con
    Ctrl+C: se activa sólo mientras se lanza, y la ventana vuelve a ignorarlo."""
    kernel32 = ctypes.windll.kernel32 if sys.platform == "win32" else None
    if kernel32 is not None:
        kernel32.SetConsoleCtrlHandler(None, False)
    try:
        yield
    finally:
        if kernel32 is not None:
            kernel32.SetConsoleCtrlHandler(None, True)


def _terminate(pty) -> None:
    try:
        pty.terminate(force=True)
    except OSError:
        pass
