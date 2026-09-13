"""
launcher_bridge.py — lo que ve `LauncherApp.qml`.

El launcher no abre ninguna sesión ni índice: sólo lee el registro de
proyectos y las preferencias, arranca CODE/ANÁLISIS por `ipc` y vigila si
siguen vivos. Por eso arranca rápido y no compite con ellos por las bases.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import Property, QByteArray, QMimeData, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QCursor, QDesktopServices, QGuiApplication

from .. import __version__
from ..core.store import registry
from . import archivos_proyecto as archivos
from . import ipc, logs
from .bridge import _load_launcher_prefs, _local_path, _save_launcher_prefs

APPS = ("analysis", "code")

#: Preferencias del launcher y su valor de fábrica (texto, como el resto).
PREF_DEFAULTS = {
    "afterOpen": "minimize",        # minimize · keep · close
    "autoUpdate": "true",
    "backgroundDownload": "true",
    "selectedApp": "code",
    "codeAlInstante": "true",       # CODE preparado de fondo (ver `ipc.RESERVA`)
    "minimizarAlAbrirArchivo": "true",
}

#: Si una app no dice «lista» en este tiempo, se deja de esperar.
LAUNCH_TIMEOUT_S = 40


class LauncherBridge(QObject):
    appsChanged = Signal()
    prefsChanged = Signal()
    libraryChanged = Signal()
    #: Algo que contar en la barra: «No se pudo abrir CODE», etc.
    notice = Signal(str)
    #: Una carpeta de un proyecto cambió por algo que terminó en segundo plano.
    carpetaCambiada = Signal(str)

    def __init__(self, hub: ipc.Hub, parent=None):
        super().__init__(parent)
        self._hub = hub
        self._running = {role: False for role in APPS}
        self._launching: dict[str, float] = {}
        self._inicio = time.monotonic()
        self._ultima_reserva = -1e9
        self._poll = QTimer(self)
        self._poll.setInterval(1500)
        self._poll.timeout.connect(self.refreshRunning)
        self._poll.start()
        QTimer.singleShot(0, self.refreshRunning)

    # ── estado de las apps ──────────────────────────────────────────────────
    version = Property(str, lambda self: __version__, constant=True)
    frozen = Property(bool, lambda self: bool(getattr(sys, "frozen", False)), constant=True)
    running = Property("QVariantMap", lambda self: dict(self._running), notify=appsChanged)
    launching = Property("QVariantMap",
                         lambda self: {r: r in self._launching for r in APPS}, notify=appsChanged)

    @Slot()
    def refreshRunning(self) -> None:
        changed = False
        for role in APPS:
            alive = ipc.is_running(role)
            if alive != self._running[role]:
                self._running[role] = alive
                changed = True
        now = time.monotonic()
        for role, started in list(self._launching.items()):
            if now - started > LAUNCH_TIMEOUT_S:
                del self._launching[role]
                changed = True
                if not self._running[role]:
                    self.notice.emit(f"{_label(role)} no llegó a abrirse. Mira los registros.")
        if changed:
            self.appsChanged.emit()
        self._mantener_reserva()

    def _mantener_reserva(self) -> None:
        """Con el launcher abierto y CODE cerrado, deja un CODE preparado de
        fondo: abrir un archivo pasa de ~5 s a lo que tarda en enseñarse."""
        if os.environ.get("CHIMERA_SIN_RESERVA") or self.pref("codeAlInstante") != "true":
            return
        ahora = time.monotonic()
        if (self._running["code"] or "code" in self._launching or ahora - self._inicio < 3
                or ahora - self._ultima_reserva < 45 or ipc.is_running(ipc.RESERVA)):
            return
        self._ultima_reserva = ahora
        ipc.launch("code", {"cmd": "reserva"})

    @Slot(str, "QVariantMap", result=bool)
    def open(self, role: str, message: dict) -> bool:
        """Abre (o trae al frente) una app, con lo que tenga que abrir dentro."""
        if role not in APPS:
            return False
        message = dict(message) if message else {"cmd": "focus"}
        alive = ipc.is_running(role)
        if ipc.deliver(role, message):
            self.markReady(role)
            return True
        if role == "code" and not alive and ipc.deliver(ipc.RESERVA, message):
            self._launching[role] = time.monotonic()
            self.appsChanged.emit()
            return True
        # Abierta pero ocupada: la copia que se arranca le entrega el
        # encargo con paciencia y se va (ver `app.run`); no es un arranque.
        if not ipc.launch(role, message):
            self.notice.emit(f"No se encontró el ejecutable de {_label(role)}.")
            return False
        if not alive:
            self._launching[role] = time.monotonic()
        self.appsChanged.emit()
        return True

    @Slot(str)
    def markReady(self, role: str) -> None:
        self._launching.pop(role, None)
        if role in self._running:
            self._running[role] = True
        self.appsChanged.emit()

    @Slot(result="QVariantList")
    def closeApps(self) -> list:
        """Pide a CODE y ANÁLISIS que se cierren (CODE pregunta si hay cambios
        sin guardar). Devuelve los que estaban abiertos."""
        asked = [role for role in APPS if ipc.deliver(role, {"cmd": "quit"})]
        ipc.deliver(ipc.RESERVA, {"cmd": "quit"})
        return asked

    @Slot(result=bool)
    def anyAppRunning(self) -> bool:
        return any(ipc.is_running(role) for role in APPS)

    # ── biblioteca ──────────────────────────────────────────────────────────
    @Slot(result="QVariantList")
    def projects(self) -> list:
        out = []
        for p in registry.all_projects():
            out.append({
                "name": p.name, "root": p.root, "files": p.files, "lines": p.lines,
                "languages": list(p.languages or []), "when": p.when,
                "exists": p.root_ok, "indexed": p.indexed_ok,
            })
        return out

    @Slot(result="QVariantList")
    def recentCode(self) -> list:
        """Lo último abierto en CODE, el más reciente primero (hasta 8)."""
        names = {p.name for p in registry.all_projects()}
        out = []
        for entry in _load_launcher_prefs().get("recentCode", []):
            if not isinstance(entry, dict):
                continue
            kind, value = entry.get("kind", ""), entry.get("value", "")
            if kind == "project" and value in names:
                out.append({"kind": kind, "value": value, "title": value, "subtitle": "Proyecto"})
            elif kind == "folder" and value and Path(value).is_dir():
                out.append({"kind": kind, "value": value, "title": Path(value).name or value,
                            "subtitle": value})
        return out[:8]

    @Slot()
    def reloadLibrary(self) -> None:
        self.libraryChanged.emit()

    @Slot(str, result="QVariantMap")
    def projectForPath(self, ruta: str) -> dict:
        """{name, carpeta}: el proyecto que contiene la ruta y la carpeta (relativa)
        que hay que enseñar; la del archivo, si es un archivo."""
        destino = _local_path(ruta) or Path(ruta)
        hallado = registry.project_for_path(destino)
        if hallado is None:
            return {"name": "", "carpeta": ""}
        proyecto, rel = hallado
        if rel and not destino.is_dir():
            rel = rel.rpartition("/")[0]
        return {"name": proyecto.name, "carpeta": rel}

    @Slot(str, result=str)
    def localPath(self, url: str) -> str:
        path = _local_path(url)
        return str(path) if path is not None else ""

    # ── preferencias ────────────────────────────────────────────────────────
    @Slot(str, result=str)
    def pref(self, key: str) -> str:
        return str(_load_launcher_prefs().get("launcher." + key, PREF_DEFAULTS.get(key, "")))

    @Slot(str, str)
    def setPref(self, key: str, value: str) -> None:
        prefs = _load_launcher_prefs()
        if prefs.get("launcher." + key) == value:
            return
        prefs["launcher." + key] = value
        try:
            _save_launcher_prefs(prefs)
        except OSError:
            return
        if key == "codeAlInstante" and value != "true":
            ipc.deliver(ipc.RESERVA, {"cmd": "quit"})
        self.prefsChanged.emit()

    # ── un proyecto por dentro (ver `archivos_proyecto.py`) ─────────────────
    @Slot(str, str, result="QVariantList")
    def listDir(self, raiz: str, rel: str) -> list:
        try:
            return archivos.listar(raiz, rel)
        except (OSError, ValueError):
            return []

    @Slot(str, str, str, result="QVariantMap")
    def renameEntry(self, raiz: str, rel: str, nuevo: str) -> dict:
        return self._intentar(lambda: {"rel": archivos.renombrar(raiz, rel, nuevo)})

    @Slot(str, str, str, bool, result="QVariantMap")
    def createEntry(self, raiz: str, rel_carpeta: str, nombre: str, carpeta: bool) -> dict:
        return self._intentar(lambda: {"rel": archivos.crear(raiz, rel_carpeta, nombre, carpeta)})

    @Slot(str, str)
    def trashEntry(self, raiz: str, rel: str) -> None:
        """En segundo plano: una carpeta grande tarda en ir a la Papelera."""
        nombre = rel.rpartition("/")[2]
        ventana = self._hwnd()
        self._en_segundo_plano(lambda: archivos.a_papelera(raiz, rel, ventana),
                               lambda _r: f"«{nombre}» está en la Papelera.", raiz)

    @staticmethod
    def _hwnd() -> int:
        """La ventana del launcher, para que el aviso de Windows salga encima."""
        ventana = QGuiApplication.focusWindow() or next(iter(QGuiApplication.topLevelWindows()), None)
        return int(ventana.winId()) if ventana is not None else 0

    @staticmethod
    def _intentar(accion) -> dict:
        try:
            resultado = accion() or {}
            return {"ok": True, "error": "", **resultado}
        except (OSError, ValueError) as error:
            return {"ok": False, "error": str(error)}

    @Slot("QVariantList")
    def copyPaths(self, rutas: list) -> None:
        """Al portapapeles como archivos: se pegan en el Explorador tal cual."""
        datos = QMimeData()
        datos.setUrls([QUrl.fromLocalFile(str(r)) for r in rutas])
        datos.setText("\n".join(str(r) for r in rutas))
        datos.setData("Preferred DropEffect", QByteArray(b"\x01\x00\x00\x00"))
        QGuiApplication.clipboard().setMimeData(datos)

    @Slot(str)
    def copyText(self, texto: str) -> None:
        QGuiApplication.clipboard().setText(texto)

    @Slot(result=bool)
    def clipboardHasFiles(self) -> bool:
        datos = QGuiApplication.clipboard().mimeData()
        return bool(datos and any(u.isLocalFile() for u in datos.urls()))

    @Slot(str, str)
    def pasteInto(self, raiz: str, rel_carpeta: str) -> None:
        """Pega lo copiado (desde aquí o desde el Explorador) en segundo plano."""
        datos = QGuiApplication.clipboard().mimeData()
        origenes = [Path(u.toLocalFile()) for u in (datos.urls() if datos else []) if u.isLocalFile()]
        if not origenes:
            self.notice.emit("No hay archivos copiados para pegar.")
            return
        try:
            destino = archivos.dentro(raiz, rel_carpeta)
        except ValueError as error:
            self.notice.emit(str(error))
            return
        self._en_segundo_plano(lambda: archivos.copiar_a(origenes, destino),
                               lambda hechos: f"Pegado: {len(hechos)} elemento(s).", raiz)

    @Slot(str)
    def revealInExplorer(self, ruta: str) -> None:
        if sys.platform == "win32":
            subprocess.Popen(["explorer", "/select,", str(Path(ruta))])
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(ruta).parent)))

    def _en_segundo_plano(self, trabajo, texto_ok, raiz: str) -> None:
        def correr():
            try:
                resultado = trabajo()
                self.notice.emit(texto_ok(resultado))
            except (OSError, ValueError, shutil.Error) as error:
                self.notice.emit(f"No se pudo terminar: {error}")
            self.carpetaCambiada.emit(raiz)
        threading.Thread(target=correr, daemon=True).start()

    # ── gestionar proyectos ─────────────────────────────────────────────────
    @Slot(str, str, result=str)
    def renameProject(self, viejo: str, nuevo: str) -> str:
        """`""` si todo fue bien; si no, por qué."""
        try:
            if registry.rename(viejo, nuevo) is None:
                return "Ese proyecto ya no está en la biblioteca."
        except ValueError as error:
            return str(error)
        prefs = _load_launcher_prefs()
        nuevo = nuevo.strip()
        for entrada in prefs.get("recentCode", []):
            if isinstance(entrada, dict) and entrada.get("kind") == "project" and entrada.get("value") == viejo:
                entrada["value"] = nuevo
        if prefs.get("lastCodeKind") == "project" and prefs.get("lastCodeValue") == viejo:
            prefs["lastCodeValue"] = nuevo
        try:
            _save_launcher_prefs(prefs)
        except OSError:
            pass
        self.libraryChanged.emit()
        return ""

    @Slot(str)
    def deleteProject(self, nombre: str) -> None:
        """La carpeta del proyecto a la Papelera y fuera de la biblioteca."""
        proyecto = registry.get(nombre)
        if proyecto is None:
            self.notice.emit("Ese proyecto ya no está en la biblioteca.")
            return
        raiz, ventana = proyecto.root_path, self._hwnd()
        self.notice.emit(f"Mandando «{nombre}» a la Papelera…")

        def trabajo():
            archivos.eliminar_proyecto(raiz, ventana)
            registry.forget(nombre)
            self.libraryChanged.emit()

        self._en_segundo_plano(trabajo, lambda _r: f"«{nombre}» está en la Papelera y fuera de la biblioteca.",
                               str(raiz))

    @Slot(str, result=bool)
    def forgetProject(self, nombre: str) -> bool:
        """Quita el proyecto de la biblioteca (y su índice). Sus archivos no se tocan."""
        hecho = registry.forget(nombre)
        self.libraryChanged.emit()
        return hecho

    @Slot(str, str, result=bool)
    def relocateProject(self, nombre: str, carpeta_url: str) -> bool:
        ruta = _local_path(carpeta_url)
        hecho = ruta is not None and registry.relocate(nombre, ruta) is not None
        self.libraryChanged.emit()
        return hecho

    @Slot(str, str)
    def saveProjectCopy(self, nombre: str, destino_url: str) -> None:
        proyecto = registry.get(nombre)
        destino = _local_path(destino_url)
        if proyecto is None or destino is None or not destino.is_dir():
            self.notice.emit("Elige una carpeta de destino que exista.")
            return
        raiz = proyecto.root_path
        self.notice.emit(f"Copiando «{nombre}» a {destino}…")
        self._en_segundo_plano(lambda: archivos.copiar_a([raiz], destino),
                               lambda hechos: f"Copia guardada en {hechos[0]}" if hechos else "No había nada que copiar.",
                               str(raiz))

    # ── ventana ─────────────────────────────────────────────────────────────
    @Slot(result="QVariantMap")
    def workArea(self) -> dict:
        """El área útil de la pantalla donde está el ratón (la del icono que
        se pulsó), o de la principal: donde se centra el launcher."""
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        return {"x": area.x(), "y": area.y(), "width": area.width(), "height": area.height()}

    # ── carpetas y enlaces ──────────────────────────────────────────────────
    @Slot()
    def openDataFolder(self) -> None:
        _reveal(registry.HOME)

    @Slot()
    def openLogsFolder(self) -> None:
        _reveal(logs.folder())

    @Slot(str)
    def openUrl(self, url: str) -> None:
        QDesktopServices.openUrl(QUrl(url))


def _label(role: str) -> str:
    return {"code": "CODE", "analysis": "ANÁLISIS", "launcher": "el launcher"}.get(role, role)


def _reveal(folder: Path) -> None:
    try:
        folder.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            subprocess.Popen(["explorer", str(folder)])
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
    except OSError:
        pass
