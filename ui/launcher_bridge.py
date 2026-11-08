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
from PySide6.QtGui import QDesktopServices, QGuiApplication

from .. import __version__
from ..apps import POR_ROL, VENTANAS
from ..core.store import registry
from ..db import archivo as db_archivo
from ..db import recientes as db_recientes
from ..r import recientes as r_recientes
from . import archivos_proyecto as archivos
from . import inicio_windows, ipc, logs, reservas
from .bridge import _IndexWorker, _lang_icon_url, _load_launcher_prefs, _local_path, _save_launcher_prefs

#: Las apps que abre el launcher, en el orden de sus pestañas (ver `apps.py`).
APPS = VENTANAS

#: Preferencias del launcher y su valor de fábrica (texto, como el resto).
PREF_DEFAULTS = {
    "afterOpen": "minimize",        # minimize · keep · close
    "autoUpdate": "true",
    "backgroundDownload": "true",
    "selectedApp": "code",
    "codeAlInstante": "true",       # apps preparadas de fondo (ver `reservas.py`); el nombre es de cuando sólo era CODE
    "minimizarAlAbrirArchivo": "true",
}

#: Si una app no dice «lista» en este tiempo, se deja de esperar.
LAUNCH_TIMEOUT_S = 40
#: Entre arrancar una reserva y la siguiente: que no compitan entre sí ni con el launcher.
RESERVA_ESPACIO_S = 8
#: Una reserva de la misma app no se vuelve a arrancar antes (si murió, algo le pasa).
RESERVA_REINTENTO_S = 45
#: El encargo con que Windows arranca CODE al iniciar sesión (ver «CODE listo al encender el equipo»).
RESERVA_PERSISTENTE = {"cmd": "reserva", "persistente": True}
#: Tras abrir una app, las reservas esperan: la recién abierta tiene el equipo para ella.
RESERVA_TRAS_ABRIR_S = 30

#: Lenguaje sin logo propio, carpeta y base: iconos vectoriales en el gris de las tarjetas.
ICONO_SIN_LOGO = "image://icono/code/9A9080"
ICONO_CARPETA = "image://icono/folder/9A9080"


def _iconos(lenguajes) -> list:
    """Los logos de los lenguajes de un proyecto, en su orden (de más líneas a menos).
    Las tarjetas del launcher los pintan en vez de los nombres: el texto no cabía."""
    return [{"src": _lang_icon_url(l) or ICONO_SIN_LOGO, "nombre": l} for l in lenguajes or []]


class LauncherBridge(QObject):
    appsChanged = Signal()
    prefsChanged = Signal()
    libraryChanged = Signal()
    #: Algo que contar en la barra: «No se pudo abrir CODE», etc.
    notice = Signal(str)
    #: Una carpeta de un proyecto cambió por algo que terminó en segundo plano.
    carpetaCambiada = Signal(str)
    indexandoChanged = Signal()

    def __init__(self, hub: ipc.Hub, parent=None):
        super().__init__(parent)
        self._hub = hub
        #: La carpeta que «Añadir proyecto…» está indexando ("" si ninguna) y su trabajo.
        self._indexando = ""
        self._trabajo: _IndexWorker | None = None
        self._running = {role: False for role in APPS}
        self._launching: dict[str, float] = {}
        #: Proyectos sin carpeta ya buscados en esta sesión (nombre, ruta): una vez cada uno.
        self._buscadas: set[tuple[str, str]] = set()
        self._inicio = time.monotonic()
        #: Cuándo se arrancó por última vez la reserva de cada app, y cualquiera.
        self._reserva_arrancada: dict[str, float] = {}
        self._ultima_reserva = -1e9
        self._ultima_apertura = -1e9
        #: Hay una actualización en marcha: ni reservas nuevas ni nada que bloquee `_internal`.
        self._actualizando = False
        self._poll = QTimer(self)
        self._poll.setInterval(1500)
        self._poll.timeout.connect(self.refreshRunning)
        self._poll.start()
        QTimer.singleShot(0, self.refreshRunning)

    # ── estado de las apps ──────────────────────────────────────────────────
    version = Property(str, lambda self: __version__, constant=True)
    frozen = Property(bool, lambda self: bool(getattr(sys, "frozen", False)), constant=True)
    #: Las pestañas de apps del inicio; cada una necesita su ficha en `LauncherApp.qml`.
    apps = Property("QVariantList", lambda self: list(APPS), constant=True)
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
        self._mantener_reservas()

    def _mantener_reservas(self) -> None:
        """Con el launcher abierto, cada app cerrada que quepa en memoria queda
        preparada de fondo: abrirla pasa de segundos a enseñar una ventana.
        Arranca una cada vez y suelta las que sobren si la RAM se acaba."""
        if os.environ.get("CHIMERA_SIN_RESERVA") or self._actualizando or self.pref("codeAlInstante") != "true":
            return
        ahora = time.monotonic()
        activas = {rol for rol in APPS if ipc.is_running(ipc.RESERVAS[rol])}
        disponible, total = reservas.memoria()
        if total <= 0:
            return
        elegidas = reservas.planear(self._prioridad_reservas(), disponible, total, activas)
        listas = {rol for rol in activas if ipc.reserva_lista(rol)}
        # A medio montar no escucha: se suelta en la vuelta siguiente, ya montada.
        for rol in listas - set(elegidas):
            ipc.deliver(ipc.RESERVAS[rol], {"cmd": "quit"})
        # Una a la vez, y nunca justo después de abrir algo: montar una reserva es
        # disco y CPU que en ese momento necesita la app que se acaba de abrir.
        if (activas - listas or ahora - self._inicio < 3 or ahora - self._ultima_reserva < RESERVA_ESPACIO_S
                or ahora - self._ultima_apertura < RESERVA_TRAS_ABRIR_S):
            return
        for rol in elegidas:
            if (rol in activas or self._running[rol] or rol in self._launching
                    or ahora - self._reserva_arrancada.get(rol, -1e9) < RESERVA_REINTENTO_S):
                continue
            self._ultima_reserva = self._reserva_arrancada[rol] = ahora
            ipc.launch(rol, {"cmd": "reserva"})
            return

    def _prioridad_reservas(self) -> list[str]:
        """La app elegida en el inicio primero (la que se va a abrir), luego CODE
        y el resto en el orden de sus pestañas. Las abiertas no necesitan reserva."""
        orden = [self.pref("selectedApp"), "code", *APPS]
        return [rol for rol in dict.fromkeys(orden) if rol in APPS and not self._running[rol]]

    @Slot(str, "QVariantMap", result=bool)
    def open(self, role: str, message: dict) -> bool:
        """Abre (o trae al frente) una app, con lo que tenga que abrir dentro."""
        if role not in APPS:
            return False
        if self._actualizando:
            self.notice.emit("Se está preparando una actualización: espera a que termine.")
            return False
        message = dict(message) if message else {"cmd": "focus"}
        self._ultima_apertura = time.monotonic()
        alive = ipc.is_running(role)
        if ipc.deliver(role, message):
            self.markReady(role)
            return True
        if not alive and ipc.deliver_a_reserva(role, message):
            # Se ve en cuanto despierta; el «lista» llega por `ready`.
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
        """Pide a las apps abiertas que se cierren (CODE pregunta si hay cambios
        sin guardar). Devuelve los que estaban abiertos."""
        asked = [role for role in APPS if ipc.deliver(role, {"cmd": "quit"})]
        self._soltar_reservas()
        return asked

    @staticmethod
    def _soltar_reservas() -> None:
        # Sin esperar respuesta: se repite cada 700 ms al actualizar (ver `ipc.despedir`).
        for reserva in ipc.RESERVAS.values():
            ipc.despedir(reserva)

    @Slot(result=bool)
    def anyAppRunning(self) -> bool:
        return any(ipc.is_running(role) for role in APPS)

    @Slot(result=bool)
    def anyProcessRunning(self) -> bool:
        """Apps abiertas Y reservas de fondo (ventana oculta, pero con `_internal` en uso):
        el instalador sólo debe arrancar cuando no queda ninguna."""
        return self.anyAppRunning() or any(ipc.is_running(r) for r in ipc.RESERVAS.values())

    @Slot(bool)
    def pausarReservas(self, pausa: bool) -> None:
        """Mientras se prepara una actualización no se arranca ninguna reserva nueva."""
        self._actualizando = bool(pausa)
        if pausa:
            self._soltar_reservas()

    @Slot()
    def soltarReservas(self) -> None:
        # Una reserva a medio montar no escucha: se repite hasta que todas se van.
        self._soltar_reservas()

    # ── biblioteca ──────────────────────────────────────────────────────────
    @Slot(result="QVariantList")
    def projects(self) -> list:
        self._reubicar_perdidos()
        out = []
        for p in registry.all_projects():
            out.append({
                "name": p.name, "root": p.root, "files": p.files, "lines": p.lines,
                "languages": list(p.languages or []), "iconos": _iconos(p.languages), "when": p.when,
                "exists": p.root_ok, "indexed": p.indexed_ok,
            })
        return out

    @Slot(result="QVariantList")
    def recentCode(self) -> list:
        """Lo último abierto en CODE, el más reciente primero (hasta 8)."""
        lenguajes = {p.name: p.languages for p in registry.all_projects()}
        out = []
        for entry in _load_launcher_prefs().get("recentCode", []):
            if not isinstance(entry, dict):
                continue
            kind, value = entry.get("kind", ""), entry.get("value", "")
            if kind == "project" and value in lenguajes:
                out.append({"kind": kind, "value": value, "title": value, "subtitle": "Proyecto",
                            "iconos": _iconos(lenguajes[value])})
            elif kind == "folder" and value and Path(value).is_dir():
                out.append({"kind": kind, "value": value, "title": Path(value).name or value,
                            "subtitle": value, "iconos": [{"src": ICONO_CARPETA, "nombre": "Carpeta"}]})
        return out[:8]

    @Slot(result="QVariantList")
    def recentDb(self) -> list:
        """Las últimas bases abiertas en DB que siguen ahí (hasta 8): archivos que están en
        disco y conexiones que no se han borrado (ver `db/recientes.py`)."""
        sql = _lang_icon_url("SQL")
        return [dict(d, iconos=[{"src": sql, "nombre": d.get("motorNombre") or d.get("motor", "")}])
                for d in db_recientes.leer() if d["existe"]][:8]

    @Slot(result="QVariantList")
    def extensionesDb(self) -> list:
        """Para el filtro de «Abrir base de datos…»: «*.db *.sqlite …» (ver `db/archivo.py`)."""
        return ["*" + e for e in db_archivo.EXTENSIONES]

    @Slot(result="QVariantList")
    def recentR(self) -> list:
        """Los últimos scripts y carpetas de trabajo de Chimera R que siguen ahí (hasta 8)."""
        r = _lang_icon_url("R")
        return [dict(d, iconos=[{"src": ICONO_CARPETA if d.get("tipo") == "carpeta" else r,
                                 "nombre": "Carpeta" if d.get("tipo") == "carpeta" else "Script de R"}])
                for d in r_recientes.leer() if d["existe"]][:8]

    @Slot(result="QVariantList")
    def recentTerminal(self) -> list:
        """Las últimas carpetas de Chimera Terminal que siguen ahí (hasta 8), las
        favoritas antes (ver `ui/terminal_lugares.py`)."""
        from . import terminal_lugares
        fichas = terminal_lugares.favoritas() + terminal_lugares.carpetas()
        vistas, out = set(), []
        for d in fichas:
            clave = os.path.normcase(d["ruta"])
            if d["existe"] and clave not in vistas:
                vistas.add(clave)
                out.append(dict(d, iconos=[{"src": ICONO_CARPETA, "nombre": "Carpeta"}]))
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

    # ── CODE con Windows (ver `AnfitrionCode.persistente`) ──────────────────
    @Slot(result=bool)
    def codeConWindows(self) -> bool:
        return inicio_windows.leer() is not None

    @Slot(bool)
    def ponerCodeConWindows(self, encender: bool) -> None:
        """Al encender: una reserva de CODE persistente al iniciar sesión (y una ya, si no
        la hay). Al apagar se quita la entrada; la reserva de ahora se queda hasta que se cierre."""
        programa, args = ipc.launch_command("code", RESERVA_PERSISTENTE)
        if not inicio_windows.poner(subprocess.list2cmdline([programa, *args]) if encender else None):
            self.notice.emit("Windows no dejó cambiar el inicio de sesión.")
            return
        if encender and not ipc.is_running("code") and not ipc.is_running(ipc.RESERVA):
            ipc.launch("code", RESERVA_PERSISTENTE)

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
            self._soltar_reservas()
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
        resultado = self._intentar(lambda: {"rel": archivos.renombrar(raiz, rel, nuevo)})
        if resultado["ok"]:
            # CODE con ese archivo (o algo de esa carpeta) abierto sigue en su sitio nuevo.
            base = Path(raiz)
            self._avisar_apps({"cmd": "rutaMovida", "de": str(base / rel), "a": str(base / resultado["rel"])},
                              ("code",))
        return resultado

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

    # ── añadir un proyecto ──────────────────────────────────────────────────
    indexando = Property(str, lambda self: self._indexando, notify=indexandoChanged)

    @Slot(str)
    def addProject(self, carpeta: str) -> None:
        """«Añadir proyecto…»: se indexa aquí, en otro hilo, sin abrir ANÁLISIS (antes se le
        pedía a él y se enseñaba). Al acabar, las apps abiertas lo ven en su lista."""
        ruta = _local_path(carpeta)
        if ruta is None or not ruta.is_dir():
            self.notice.emit("Esa carpeta no existe.")
            return
        if self._indexando:
            return
        hallado = registry.project_for_path(ruta)
        if hallado is not None and not hallado[1]:
            self.notice.emit(f"«{hallado[0].name}» ya está en la biblioteca.")
            return
        self._indexando = ruta.name or str(ruta)
        self.indexandoChanged.emit()
        self.notice.emit(f"Indexando {ruta} …")
        trabajo = _IndexWorker(ruta, None)
        trabajo.finished.connect(self._indexado)
        trabajo.failed.connect(self._indexado_mal)
        self._trabajo = trabajo
        # Un hilo de Python, como `_en_segundo_plano`: si el launcher se cierra a medias, no
        # queda un QThread vivo que tumbe el proceso al salir.
        threading.Thread(target=trabajo.run, daemon=True).start()

    @Slot(str, object)
    def _indexado(self, nombre: str, informe) -> None:
        self._acabar_indexado()
        self.libraryChanged.emit()
        self._avisar_apps({"cmd": "proyectoNuevo", "name": nombre}, roles=("code", "analysis"))
        n_archivos, n_lineas = (f"{n:,}".replace(",", ".") for n in (informe.files, informe.lines))
        self.notice.emit(f"«{nombre}» está en la biblioteca: {n_archivos} archivos, {n_lineas} líneas.")

    @Slot(str)
    def _indexado_mal(self, error: str) -> None:
        self._acabar_indexado()
        self.notice.emit(f"No se pudo indexar: {error}")

    def _acabar_indexado(self) -> None:
        # `_trabajo` se queda hasta el próximo: soltado aquí, su hilo podía ser el último en
        # tenerlo y Qt lo borraría desde ese hilo, que no es el suyo.
        self._indexando = ""
        self.indexandoChanged.emit()

    # ── gestionar proyectos ─────────────────────────────────────────────────
    @Slot(str, str, bool, result="QVariantMap")
    def renameProject(self, viejo: str, nuevo: str, carpeta: bool) -> dict:
        """El nombre en la biblioteca y, con `carpeta`, también el de la carpeta
        en disco (Explorador, Propiedades, terminal: en todas partes).

        Primero el disco: si Windows no deja, no se ha tocado nada. Si después
        fallara el registro, la carpeta vuelve a su nombre."""
        nuevo = nuevo.strip()
        proyecto = registry.get(viejo)
        if proyecto is None:
            return {"ok": False, "error": "Ese proyecto ya no está en la biblioteca."}
        if nuevo != viejo and any(p.name.lower() == nuevo.lower() for p in registry.all_projects() if p.name != viejo):
            return {"ok": False, "error": f"Ya hay un proyecto llamado «{nuevo}»."}
        raiz_vieja = proyecto.root_path
        raiz_nueva = raiz_vieja
        if carpeta and raiz_vieja.is_dir() and raiz_vieja.name != nuevo:
            try:
                raiz_nueva = archivos.renombrar_raiz(raiz_vieja, nuevo)
            except (OSError, ValueError) as error:
                return {"ok": False, "error": str(error)}
        movida = raiz_nueva != raiz_vieja
        try:
            if registry.rename(viejo, nuevo, raiz_nueva if movida else None) is None:
                raise ValueError("Ese proyecto ya no está en la biblioteca.")
        except (OSError, ValueError) as error:
            if movida:
                try:
                    raiz_nueva.rename(raiz_vieja)
                except OSError:
                    pass
            return {"ok": False, "error": str(error)}
        self._proyecto_movido(viejo, nuevo, raiz_vieja, raiz_nueva)
        aviso = ""
        venv = archivos.entorno_virtual(raiz_nueva) if movida else ""
        if venv:
            aviso = (f"Tiene un entorno virtual ({venv}): python sigue funcionando, pero pip.exe y activate "
                     "guardan la ruta vieja; si fallan, vuelve a crearlo.")
        return {"ok": True, "error": "", "name": nuevo, "root": str(raiz_nueva), "carpeta": movida, "aviso": aviso}

    def _proyecto_movido(self, viejo: str, nuevo: str, raiz_vieja: Path, raiz_nueva: Path) -> None:
        """Lo que recuerda rutas o nombres (recientes de CODE, última sesión) y
        las apps abiertas, al día con el nombre y la carpeta nuevos."""
        prefs = _load_launcher_prefs()
        vieja = os.path.normcase(str(raiz_vieja))

        def mover(ruta: str) -> str:
            normal = os.path.normcase(str(Path(ruta)))
            if normal == vieja or normal.startswith(vieja + os.sep):
                return str(raiz_nueva) + str(Path(ruta))[len(str(raiz_vieja)):]
            return ruta

        for entrada in prefs.get("recentCode", []):
            if not isinstance(entrada, dict):
                continue
            if entrada.get("kind") == "project" and entrada.get("value") == viejo:
                entrada["value"] = nuevo
            elif entrada.get("kind") == "folder" and entrada.get("value"):
                entrada["value"] = mover(entrada["value"])
        if prefs.get("lastCodeKind") == "project" and prefs.get("lastCodeValue") == viejo:
            prefs["lastCodeValue"] = nuevo
        elif prefs.get("lastCodeKind") == "folder" and prefs.get("lastCodeValue"):
            prefs["lastCodeValue"] = mover(prefs["lastCodeValue"])
        try:
            _save_launcher_prefs(prefs)
        except OSError:
            pass
        self._avisar_apps({"cmd": "proyectoMovido", "viejo": viejo, "nuevo": nuevo,
                           "raizVieja": str(raiz_vieja), "raizNueva": str(raiz_nueva)})
        self.libraryChanged.emit()

    @staticmethod
    def _avisar_apps(mensaje: dict, roles=APPS) -> None:
        for rol in roles:
            if ipc.is_running(rol):
                ipc.deliver(rol, mensaje)

    def _reubicar_perdidos(self) -> None:
        """Un proyecto cuya carpeta se renombró fuera de Chimera (en el
        Explorador) se vuelve a encontrar solo, si su hermana tiene sus archivos."""
        for proyecto in registry.all_projects():
            clave = (proyecto.name, proyecto.root)
            if proyecto.root_ok or clave in self._buscadas:
                continue
            self._buscadas.add(clave)
            nueva = registry.buscar_carpeta_movida(proyecto)
            if nueva is None or registry.relocate(proyecto.name, nueva) is None:
                continue
            vieja = proyecto.root_path
            texto = f"«{proyecto.name}» estaba en {nueva}: la biblioteca ya apunta ahí."
            # Fuera de esta llamada: `libraryChanged` vuelve a pedir la lista.
            QTimer.singleShot(0, lambda n=proyecto.name, v=vieja, r=nueva, t=texto: (
                self._proyecto_movido(n, n, v, r), self.notice.emit(t)))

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
        anterior = registry.get(nombre)
        hecho = ruta is not None and anterior is not None and registry.relocate(nombre, ruta) is not None
        if hecho:
            self._proyecto_movido(nombre, nombre, anterior.root_path, Path(ruta).resolve())
        else:
            self.libraryChanged.emit()
        return hecho

    @Slot(str, result=str)
    def rutaNativa(self, ruta: str) -> str:
        """La ruta como la escribe Windows (barras invertidas), para copiarla."""
        return str(Path(ruta)) if ruta else ""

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
    return POR_ROL[role].nombre if role in POR_ROL else role


def _reveal(folder: Path) -> None:
    try:
        folder.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            subprocess.Popen(["explorer", str(folder)])
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
    except OSError:
        pass
