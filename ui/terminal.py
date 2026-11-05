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

from ..core.store import registry
from . import enlaces, interrumpir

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
# mandarlo. En PowerShell 7 con `LocationChangedAction` (avisa también a mitad de
# un script); en la 5.1, desde el prompt (ver `_PWSH_MARCAS`).
_PWSH_CARPETA = r"""
function global:__ChimeraCarpeta {
    $l = $ExecutionContext.SessionState.Path.CurrentLocation
    if ($l.Provider.Name -eq 'FileSystem') { [Console]::Write("$([char]27)]9;9;`"$($l.ProviderPath)`"$([char]27)\") }
}
$global:__ChimeraConAviso = [bool]$ExecutionContext.InvokeCommand.PSObject.Properties['LocationChangedAction']
if ($global:__ChimeraConAviso) {
    $global:__ChimeraAntes = $ExecutionContext.InvokeCommand.LocationChangedAction
    $ExecutionContext.InvokeCommand.LocationChangedAction = {
        param($origen, $cambio)
        if ($global:__ChimeraAntes) { & $global:__ChimeraAntes $origen $cambio }
        __ChimeraCarpeta
    }
}
__ChimeraCarpeta
"""

# Dónde empieza y acaba cada comando, con su código (OSC 133, como VS Code): la terminal pone
# un punto por comando y, si falla, busca el error en su salida. `$?` se lee lo primero y se
# repone antes del prompt de siempre, así oh-my-posh sigue viendo el fallo del último comando.
_PWSH_MARCAS = r"""
$global:__ChimeraPrompt = $function:prompt
$global:__ChimeraHistoria = -1
$global:__ChimeraSalida = $global:LASTEXITCODE
function global:prompt {
    $fallo = [int]!$global:?
    $e = [char]27
    $ultimo = Get-History -Count 1
    $id = if ($ultimo) { $ultimo.Id } else { 0 }
    $texto = ""
    if ($global:__ChimeraHistoria -ge 0 -and $id -ne $global:__ChimeraHistoria) {
        $codigo = $fallo
        if ($fallo -and $global:LASTEXITCODE -and $global:LASTEXITCODE -ne $global:__ChimeraSalida) { $codigo = $global:LASTEXITCODE }
        $texto += "$e]133;D;$codigo$e\"
    }
    $global:__ChimeraHistoria = $id
    $global:__ChimeraSalida = $global:LASTEXITCODE
    $texto += "$e]133;A$e\"
    if (-not $global:__ChimeraConAviso) { __ChimeraCarpeta }
    if ($fallo) { Write-Error "fallo" -ErrorAction Ignore }
    $texto + (& $global:__ChimeraPrompt) + "$e]133;B$e\"
}
# El comando empieza (133;C) cuando PSReadLine devuelve la línea: el prompt transitorio de oh-my-posh
# repinta el prompt al pulsar Intro, y sin esto parecía que el comando ya había acabado.
if (Test-Path Function:\PSConsoleHostReadLine) {
    $global:__ChimeraLeer = $function:PSConsoleHostReadLine
    function global:PSConsoleHostReadLine {
        $linea = & $global:__ChimeraLeer
        [Console]::Write("$([char]27)]133;C$([char]27)\")
        $linea
    }
}
"""

# Los colores de lo que se escribe, los del editor (Dark+), sólo si siguen los de fábrica de
# PSReadLine: el comando en amarillo chillón (93) no se leía sobre el gris. Uno propio se respeta.
_PWSH_COLORES = r"""
if (Get-Module PSReadLine) {
    $e = [char]27
    $o = Get-PSReadLineOption
    if ($o.CommandColor -eq "$e[93m") {
        try {
            Set-PSReadLineOption -Colors @{
                Command = "$e[38;2;220;220;170m"; Keyword = "$e[38;2;197;134;192m"; String = "$e[38;2;206;145;120m"
                Number = "$e[38;2;181;206;168m"; Variable = "$e[38;2;156;220;254m"; Comment = "$e[38;2;106;153;85m"
                Operator = "$e[38;2;212;212;212m"; Parameter = "$e[38;2;170;170;170m"; Type = "$e[38;2;78;201;176m"
                Member = "$e[38;2;204;204;204m"; Default = "$e[38;2;204;204;204m"; Error = "$e[38;2;248;81;73m"
            }
        } catch {}
        try { Set-PSReadLineOption -Colors @{ ListPrediction = "$e[38;2;170;170;170m" } } catch {}
    }
}
"""

# PowerShell no ejecuta lo que hay en la carpeta actual sin `.\` delante: `run_release.bat` a
# secas da «no se reconoce». Cuando un comando escrito en la línea no existe en ningún otro
# sitio y aquí hay un .bat/.exe/.ps1… con ese nombre (con o sin extensión), se ejecuta ése,
# como en cmd. Nunca tapa un comando que sí existe, y los scripts siguen como fuera de Chimera.
_PWSH_DESDE_AQUI = r"""
$global:__ChimeraSinComando = $ExecutionContext.InvokeCommand.CommandNotFoundAction
$ExecutionContext.InvokeCommand.CommandNotFoundAction = {
    param($nombre, $busqueda)
    $l = $ExecutionContext.SessionState.Path.CurrentLocation
    if ($busqueda.CommandOrigin -eq 'Runspace' -and $l.Provider.Name -eq 'FileSystem' -and $nombre -notmatch '[\\/:*?]') {
        $exts = @('.PS1') + ($env:PATHEXT -split ';' | Where-Object { $_ })
        $candidatos = if ([IO.Path]::GetExtension($nombre) -in $exts) { @($nombre) } else { $exts | ForEach-Object { $nombre + $_ } }
        foreach ($c in $candidatos) {
            $ruta = Join-Path $l.ProviderPath $c
            if ([IO.File]::Exists($ruta)) {
                $busqueda.Command = $ExecutionContext.InvokeCommand.GetCommand($ruta, 'Application, ExternalScript')
                $busqueda.StopSearch = $true
                return
            }
        }
    }
    if ($global:__ChimeraSinComando) { & $global:__ChimeraSinComando $nombre $busqueda }
}
"""


def _carpeta_scripts() -> Path:
    return registry.HOME / "terminal"


def _script_pwsh() -> Path | None:
    """El script de arriba como `.ps1` en los datos de Chimera; None si no se puede escribir.
    Va en archivo y no con `-EncodedCommand`: Defender toma un .exe que lanza PowerShell
    con base64 por un troyano (Trojan:Win32/Bearfoos.A!ml) y lo pone en cuarentena."""
    script = _PWSH_CARPETA + _PWSH_MARCAS + _PWSH_COLORES + _PWSH_DESDE_AQUI
    ruta = _carpeta_scripts() / "integracion.ps1"
    try:
        if not ruta.exists() or ruta.read_text(encoding="utf-8-sig") != script:
            ruta.parent.mkdir(parents=True, exist_ok=True)
            temporal = ruta.with_name(f"integracion.{os.getpid()}.tmp")
            temporal.write_text(script, encoding="utf-8-sig")  # con BOM: la 5.1 lee bien las tildes
            os.replace(temporal, ruta)
        return ruta
    except OSError:
        return None


def _entorno_carpeta(shell_argv: list[str], env: dict) -> list[str]:
    """El argv y el entorno con el aviso de carpeta de cada shell, y que lo que hay en la
    carpeta se pueda ejecutar por su nombre."""
    # Hay herramientas que ponen NoDefaultCurrentDirectoryInExePath; heredada, cmd (y los .bat
    # que llaman a otro .bat por su nombre) tampoco buscarían en la carpeta. Ver `tareas.py`.
    env.pop("NoDefaultCurrentDirectoryInExePath", None)
    nombre = Path(shell_argv[0]).name.lower()
    if nombre in ("pwsh.exe", "powershell.exe"):
        ruta = _script_pwsh()
        if ruta is None:
            return shell_argv
        # RemoteSigned sólo en este proceso: con la 5.1 en Restricted (la de fábrica) el
        # script no cargaría. Es lo que la 7 ya trae por omisión.
        return shell_argv + ["-NoExit", "-ExecutionPolicy", "RemoteSigned",
                             "-Command", ". '" + str(ruta).replace("'", "''") + "'"]
    if nombre == "bash.exe":
        # `$?` lo primero; el fin de la entrada (133;B) se pega al PS1 que dejó el perfil.
        anterior = env.get("PROMPT_COMMAND", "")
        env["PROMPT_COMMAND"] = ("__ch_s=$?; printf '\\033]133;D;%s\\007\\033]133;A\\007' \"$__ch_s\"; "
                                 "[[ \"$PS1\" == *'133;B'* ]] || PS1=\"$PS1\"'\\[\\033]133;B\\007\\]'; "
                                 "printf '\\033]9;9;%s\\033\\\\' \"$(pwd -W)\""
                                 + (f"; {anterior}" if anterior else ""))
        return shell_argv
    # cmd.exe: fin del anterior e inicio del prompt, la carpeta, su prompt de siempre y el
    # inicio de la entrada. cmd no da el código de salida: el comando queda sin veredicto.
    env["PROMPT"] = "$E]133;D$E\\$E]133;A$E\\$E]9;9;$P$E\\" + env.get("PROMPT", "$P$G") + "$E]133;B$E\\"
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
    #: Un servidor ha dicho en qué puerto escucha (`Local: http://localhost:5173/`).
    puertoVisto = Signal(int, str)
    finished = Signal()
    _pending = Signal()
    shellNameChanged = Signal()
    _arrancada = Signal(int)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._pty = None
        self._alive = False
        self._lock = threading.Lock()
        self._buffer: list[str] = []
        self._flush_armed = False
        self._puertos = enlaces.VigilaPuertos()
        self._lotes = interrumpir.RespondeLotes()
        #: El hilo que mata la consola anterior: la nueva espera a que acabe (ver `start`).
        self._muriendo: threading.Thread | None = None
        self._shell_name = ""
        self._exit_code = -1
        #: Cuándo llegó lo último que escribió la consola (ver `_vigilar`).
        self._ultimo_dato = 0.0
        self._program: list[str] = []
        self._program_label = ""
        self._entorno: dict[str, str | None] = {}
        self._pending.connect(self._arm_flush)
        # Arrancar va en un hilo (buscar la shell, crear ConPTY y conectarse: ~200 ms que la
        # ventana se quedaba quieta). Lo que se escribe mientras, espera aquí.
        self._arrancando = False
        self._cancelada = False
        self._en_espera: list[str] = []
        self._tam_pendiente: tuple[int, int] | None = None
        self._arranque = 0
        self._nuevos: dict[int, tuple] = {}
        self._arrancada.connect(self._al_arrancar)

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
        if self._alive or (self._arrancando and not self._cancelada):
            return
        self._arrancando, self._cancelada = True, False
        self._arranque += 1
        datos = (self._arranque, cwd, cols, rows, shell, load_profile, list(self._program),
                 self._program_label, dict(self._entorno), self._muriendo)
        threading.Thread(target=self._hilo_arranque, args=datos, name="terminal-arranque", daemon=True).start()

    def _hilo_arranque(self, numero, cwd, cols, rows, shell, load_profile, programa, etiqueta, entorno,
                       muriendo=None) -> None:
        # Reiniciar un servidor: la consola vieja aún se está cerrando y tiene el puerto; la nueva espera.
        if muriendo is not None:
            muriendo.join(3.0)
        try:
            import winpty
        except ImportError:
            self._nuevos[numero] = (None, "No se encuentra pywinpty: la terminal no puede abrirse.\r\n")
        else:
            env = dict(os.environ)
            env.update({"TERM": "xterm-256color", "COLORTERM": "truecolor",
                        "TERM_PROGRAM": "Chimera"})
            if programa:
                argv, label = programa, etiqueta or Path(programa[0]).stem
                env["PYTHONUNBUFFERED"] = "1"
            else:
                argv, label = _shell_command(shell, load_profile)
                argv = _entorno_carpeta(argv, env)
            for clave, valor in entorno.items():
                if valor is None:
                    env.pop(clave, None)
                else:
                    env[clave] = valor
            try:
                with _CANDADO_ARRANQUE, _ctrl_c_heredable():
                    pty = winpty.PtyProcess.spawn(argv, cwd=cwd or None, env=env,
                                                  dimensions=(max(4, rows), max(10, cols)))
                self._nuevos[numero] = (pty, label)
            except (OSError, ValueError) as error:
                self._nuevos[numero] = (None, f"No se ha podido abrir la terminal: {error}\r\n")
        try:
            self._arrancada.emit(numero)
        except RuntimeError:
            pty = self._nuevos.pop(numero, (None, ""))[0]
            if pty is not None:
                _terminate(pty)                  # se cerró la pestaña mientras arrancaba

    @Slot(int)
    def _al_arrancar(self, numero: int) -> None:
        pty, dato = self._nuevos.pop(numero, (None, ""))
        if numero != self._arranque:             # otro arranque (reiniciar) llegó después
            if pty is not None:
                threading.Thread(target=_terminate, args=(pty,), daemon=True).start()
            return
        self._arrancando = False
        if self._cancelada:
            if pty is not None:
                threading.Thread(target=_terminate, args=(pty,), daemon=True).start()
            return
        if pty is None:
            self.output.emit(dato)
            self.finished.emit()
            return
        self._pty = pty
        self._shell_name = dato
        self.shellNameChanged.emit()
        self._exit_code = -1
        self._alive = True
        self._ultimo_dato = time.monotonic()
        self._puertos.olvidar()
        self._lotes = interrumpir.RespondeLotes()
        threading.Thread(target=self._read_loop, args=(self._pty,), daemon=True).start()
        threading.Thread(target=self._vigilar, args=(self._pty,), daemon=True).start()
        if self._tam_pendiente is not None:
            self.resize(*self._tam_pendiente)
            self._tam_pendiente = None
        pendiente, self._en_espera = self._en_espera, []
        if pendiente:
            self.write("".join(pendiente))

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
                self._ver_puertos(chunk)
                self._ver_lotes(pty, chunk)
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

    def _ver_puertos(self, chunk: str) -> None:
        """Avisa de los puertos que estrena un servidor, desde el hilo de lectura (no frena la
        ventana). Un fallo del detector no puede matar la lectura de la consola."""
        try:
            nuevos = self._puertos.alimentar(chunk)
        except Exception:
            return
        for puerto, url in nuevos:
            self.puertoVisto.emit(puerto, url)

    def _ver_lotes(self, pty, chunk: str) -> None:
        """Tras un Ctrl+C, contesta a la pregunta de `cmd.exe` «¿terminar el trabajo por lotes?» (ver
        `interrumpir.py`): así basta una pulsación. Un fallo aquí no puede matar la lectura."""
        try:
            respuesta = self._lotes.alimentar(chunk, getattr(pty, "pid", 0))
            if respuesta and self._pty is pty:
                pty.write(respuesta)
        except Exception:
            return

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
        if self._arrancando:
            self._en_espera.append(data)
            return
        if self._alive and self._pty is not None:
            self._lotes.escrito(data)
            try:
                self._pty.write(data)
            except (OSError, ValueError, EOFError):
                pass

    @Slot(int, int)
    def resize(self, cols: int, rows: int) -> None:
        if self._arrancando:
            self._tam_pendiente = (cols, rows)
            return
        if self._alive and self._pty is not None:
            try:
                self._pty.setwinsize(max(4, rows), max(10, cols))
            except OSError:
                pass

    @Slot()
    def stop(self) -> None:
        if self._arrancando:
            self._cancelada = True
            self._en_espera = []
        pty, self._pty = self._pty, None
        self._alive = False
        if pty is not None:
            # En otro hilo: `terminate()` duerme 0,1-0,2 s esperando al
            # proceso, y cerrar varias terminales congelaba la ventana.
            self._muriendo = threading.Thread(target=_terminate, args=(pty,), daemon=True)
            self._muriendo.start()


#: Dos terminales arrancando a la vez no deben pisarse el manejador de Ctrl+C.
_CANDADO_ARRANQUE = threading.Lock()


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
