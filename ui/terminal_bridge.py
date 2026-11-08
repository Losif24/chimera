"""
terminal_bridge.py — lo que ve `TerminalApp.qml` (Chimera Terminal, «ch-t»).

La terminal es la misma de CODE (`TerminalDock` + `TerminalPanel`): aquí van los
slots que ella pide a `app`, iguales que en `Bridge`, más lo propio de la ventana:
carpetas recientes y favoritas, comandos de todas las carpetas (`terminal_lugares`)
y abrir una carpeta o un archivo en las otras apps de Chimera.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QGuiApplication

from ..core.store import registry
from ..render.theme import tema_code
from . import enlaces, ipc, terminal_lugares
from .bridge import _local_path, para_qml
from .db_bridge import DENSIDADES


class _Proyectos(QObject):
    """`app.projects.details` de `TerminalDock`: {root, name} de los proyectos conocidos."""
    cambio = Signal()

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._lista = self._leer()

    @staticmethod
    def _leer() -> list:
        try:
            return [{"root": p.root, "name": p.name} for p in registry.all_projects()]
        except Exception:
            return []

    @Slot()
    def recargar(self) -> None:
        self._lista = self._leer()
        self.cambio.emit()

    details = Property("QVariantList", lambda self: self._lista, notify=cambio)


class TerminalBridge(QObject):
    #: Las recientes, favoritas o comandos cambiaron: el panel lateral se vuelve a leer.
    lugaresCambio = Signal()

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._proyectos = _Proyectos(self)

    projects = Property(QObject, lambda self: self._proyectos, constant=True)

    # ── lo que pide la terminal de la casa (igual que `Bridge`) ─────────────
    @Slot(str, str, result="QVariantList")
    def terminalSuggestions(self, root: str, shell: str) -> list:
        from . import terminal_suggest
        return terminal_suggest.suggestions(root, shell)

    @Slot(str, str, str, str, str, result="QVariantList")
    def terminalCompletions(self, line: str, cwd: str, root: str, shell: str, editor_dir: str) -> list:
        from . import terminal_complete
        try:
            return terminal_complete.completar(line, cwd, root, shell, editor_dir)
        except Exception:        # completar nunca debe romper la terminal
            return []

    @Slot(str, str, str, str, result="QVariantMap")
    def terminalProblems(self, line: str, cwd: str, root: str, shell: str) -> dict:
        from . import terminal_revisar
        try:
            return terminal_revisar.revisar(line, shell, cwd, root)
        except Exception:
            return {"problemas": [], "tokens": []}

    @Slot(str, str, str, str, result="QVariantMap")
    def terminalErrorDe(self, text: str, cwd: str, command: str, shell: str) -> dict:
        from . import terminal_comandos, terminal_errores
        try:
            hallado = terminal_errores.analizar(text, cwd, command)
        except Exception:
            return {}
        if not hallado:
            return {}
        if hallado.get("ruta"):
            hallado["visible"] = terminal_errores.ruta_visible(hallado["ruta"], cwd)
        if hallado.get("tipo") == "comando desconocido":
            try:
                nombres = {d[0] for k, d in terminal_comandos.catalogo(shell).items() if d[1] != "programa" or "." not in k}
                hallado["parecidos"] = terminal_comandos.parecidos(hallado.get("nombre", ""), nombres, 3)
            except Exception:
                hallado["parecidos"] = []
        return hallado

    @Slot(str, str)
    def recordTerminalDir(self, root: str, folder: str) -> None:
        # Las de CODE (por proyecto, para `cd`) y las de esta ventana (todas juntas, con fecha).
        from . import terminal_complete
        terminal_complete.apuntar_carpeta(root, folder)
        terminal_lugares.apuntar(folder)
        self.lugaresCambio.emit()

    @Slot(str, str, str)
    def recordTerminalCommand(self, root: str, command: str, folder: str) -> None:
        from . import terminal_suggest
        terminal_suggest.record(root, command, folder)
        self.lugaresCambio.emit()

    @Slot(str, result="QVariantList")
    def terminalHistory(self, root: str) -> list:
        from . import terminal_suggest
        return terminal_suggest.history_log(root)

    @Slot(str, str)
    def forgetTerminalCommand(self, root: str, command: str) -> None:
        from . import terminal_suggest
        terminal_suggest.forget(root, command)
        self.lugaresCambio.emit()

    @Slot("QVariantList")
    def saveTerminalSessions(self, items: list) -> None:
        from . import terminal_suggest
        terminal_suggest.save_sessions(items)

    @Slot(str, result="QVariantMap")
    def takeTerminalSession(self, folder: str) -> dict:
        from . import terminal_suggest
        return terminal_suggest.take_session(folder)

    @Slot(result="QVariantList")
    def terminalShells(self) -> list:
        from .terminal import available_shells
        return available_shells()

    @Slot(result=str)
    def terminalFontFamily(self) -> str:
        from .terminal import terminal_font_family
        return terminal_font_family()

    @Slot(str)
    def copyText(self, texto: str) -> None:
        QGuiApplication.clipboard().setText(texto)

    @Slot(result=str)
    def clipboardText(self) -> str:
        return QGuiApplication.clipboard().text()

    @Slot(str, result=bool)
    def abrirUrl(self, url: str) -> bool:
        listo = enlaces.normalizar(url)
        return bool(listo) and QDesktopServices.openUrl(QUrl(listo))

    # ── carpetas y comandos recordados ──────────────────────────────────────
    @Slot(result="QVariantList")
    def carpetasRecientes(self) -> list:
        return terminal_lugares.carpetas()

    @Slot(result="QVariantList")
    def favoritas(self) -> list:
        return terminal_lugares.favoritas()

    @Slot(result="QVariantList")
    def comandosRecientes(self) -> list:
        return terminal_lugares.comandos()

    @Slot(str, bool)
    def fijarFavorita(self, carpeta: str, fijada: bool) -> None:
        terminal_lugares.fijar(carpeta, fijada)
        self.lugaresCambio.emit()

    @Slot(str)
    def olvidarCarpeta(self, carpeta: str) -> None:
        terminal_lugares.olvidar(carpeta)
        self.lugaresCambio.emit()

    @Slot(result=str)
    def carpetaInicial(self) -> str:
        return terminal_lugares.inicial()

    @Slot(str, result=str)
    def raizDe(self, carpeta: str) -> str:
        """La raíz del proyecto de Chimera que contiene `carpeta`, o ella misma: con eso
        la terminal comparte historial y sugerencias con la de CODE en ese proyecto."""
        if not carpeta:
            return ""
        dentro = registry.project_for_path(Path(carpeta))
        return dentro[0].root if dentro is not None else carpeta

    @Slot(str, result=str)
    def carpetaDe(self, ruta: str) -> str:
        """Una carpeta tal cual; un archivo, la suya; lo que no existe, ""."""
        camino = Path(ruta) if ruta else None
        if camino is None or not camino.exists():
            return ""
        return str(camino if camino.is_dir() else camino.parent)

    @Slot(str, result=str)
    def ramaGit(self, carpeta: str) -> str:
        """La rama de git de la carpeta, leída de `.git/HEAD` (sin lanzar git)."""
        camino = Path(carpeta) if carpeta else None
        while camino is not None:
            git = camino / ".git"
            if git.is_file():          # carpeta enlazada o submódulo: «gitdir: …»
                try:
                    destino = git.read_text(encoding="utf-8").split("gitdir:", 1)[1].strip()
                    git = (camino / destino).resolve()
                except (OSError, IndexError):
                    return ""
            if git.is_dir():
                try:
                    cabeza = (git / "HEAD").read_text(encoding="utf-8").strip()
                except OSError:
                    return ""
                return cabeza.rsplit("/", 1)[-1] if cabeza.startswith("ref:") else cabeza[:7]
            camino = camino.parent if camino.parent != camino else None
        return ""

    # ── las otras apps, el Explorador y las rutas ───────────────────────────
    @Slot(str, int)
    def abrirEnCode(self, ruta: str, linea: int) -> None:
        """Un archivo (Ctrl+clic en `ruta:línea`) o una carpeta, en CODE."""
        camino = Path(ruta)
        if camino.is_dir():
            ipc.send("code", {"cmd": "openFolder", "folder": str(camino)})
            return
        dentro = registry.project_for_path(camino)
        if dentro is not None:
            mensaje = {"cmd": "openFile", "project": dentro[0].name, "path": dentro[1], "line": linea}
        else:
            mensaje = {"cmd": "soloArchivo", "path": str(camino), "line": linea}
        ipc.send("code", mensaje)

    @Slot(str)
    def abrirEnAnalisis(self, carpeta: str) -> None:
        ipc.send("analysis", {"cmd": "openPath", "path": str(Path(carpeta))})

    @Slot(str)
    def abrirEnR(self, carpeta: str) -> None:
        ipc.send("r", {"cmd": "abrirCarpeta", "folder": str(Path(carpeta))})

    @Slot(str)
    def mostrarEnCarpeta(self, ruta: str) -> None:
        if sys.platform == "win32":
            subprocess.Popen(["explorer", "/select,", str(Path(ruta))])
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(ruta).parent)))

    @Slot(str)
    def abrirCarpeta(self, carpeta: str) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(carpeta))

    @Slot(str, result=str)
    def localPath(self, url: str) -> str:
        path = _local_path(url)
        return str(path) if path is not None else ""

    @Slot(str, result=str)
    def rutaNativa(self, ruta: str) -> str:
        return str(Path(ruta)) if ruta else ""

    @Slot(str, result=str)
    def urlDeArchivo(self, ruta: str) -> str:
        return QUrl.fromLocalFile(ruta).toString() if ruta else ""

    # ── el aspecto ──────────────────────────────────────────────────────────
    def attach_context(self, contexto) -> None:
        self._contexto = contexto

    def poner_tema(self) -> None:
        """Los colores de CODE, como su terminal, con las medidas compactas de DB y R."""
        tema = para_qml(tema_code())
        tema.update(DENSIDADES["compacta"])
        if getattr(self, "_contexto", None) is not None:
            self._contexto.setContextProperty("theme", tema)
