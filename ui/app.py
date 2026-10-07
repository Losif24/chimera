"""
app.py — arrancar la ventana.

Lo único que hace este archivo es montar las piezas: la aplicación, el motor de
QML, el puente con el programa y el proveedor de iconos.  Si aquí hubiera
lógica, sería lógica imposible de probar sin abrir una ventana.

**Los errores de QML no se pueden tragar.**  Un archivo `.qml` con una errata
carga «casi» y deja una ventana vacía o a medias, sin decir nada por la salida
estándar si nadie escucha.  Aquí se escucha: si el motor no consigue crear la
ventana, el programa dice por qué y se va con un código de error, en lugar de
quedarse abierto fingiendo que todo está bien.
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import shiboken6
from PySide6.QtCore import Property, QCoreApplication, QEvent, QObject, QSize, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent, QQmlContext
from PySide6.QtQuick import QQuickWindow

from .. import __version__
from ..apps import APPS, POR_ROL, VENTANAS
from ..render.theme import THEME, tema_code
from . import db_bridge, ipc, logs
from .bridge import ESCALA_ARRANQUE, Bridge, escala_guardada, para_qml
from .db_bridge import DbBridge
from .iconprovider import PROVIDER_ID, IconProvider
from .launcher_bridge import LauncherBridge
from .pantallas import pantallas
from .r_bridge import RBridge
from .updater import Updater

# Importar el módulo es lo que REGISTRA `GraphItem` como tipo de QML.  Sin esta
# línea el `import chimera 1.0` de la ventana falla con un mensaje que habla de
# un módulo que no existe, y no de un import que falta.
from . import db_grafica  # noqa: F401
from . import depuracion  # noqa: F401
from . import edicion  # noqa: F401
from . import explorar  # noqa: F401
from . import graphitem  # noqa: F401
from . import highlighter  # noqa: F401
from . import historia  # noqa: F401
from . import sql_en_db  # noqa: F401
from . import terminal  # noqa: F401

QML_DIR = Path(__file__).resolve().parent / "qml"

# Relativo a este archivo y no al directorio de trabajo: así se encuentra
# igual si se lanza como `python chimera.py gui` desde cualquier sitio o
# como el .exe empaquetado —en ese caso commands/build.bat lo copia a esta
# misma ruta relativa dentro del propio paquete, con --add-data.
ICON_DIR = Path(__file__).resolve().parent.parent / "icon"
ICON_PATH = ICON_DIR / POR_ROL["launcher"].icono
#: La identidad: sellos y portada hechos con grabados de dominio público
#: (ver `packaging/identidad/`).
BRAND_IMAGE = ICON_DIR / POR_ROL["launcher"].imagen
APP_IMAGES = {rol: ICON_DIR / POR_ROL[rol].imagen for rol in VENTANAS}
#: La portada animada del launcher: bucle de 8 s, color y alfa lado a lado
#: (ver `ui/qml/shaders/alpha_video.frag`); y la lámina fija de reserva.
HERO_VIDEO = ICON_DIR / "chimera-portada.mp4"
HERO_IMAGE = ICON_DIR / "chimera-portada.png"


#: La ventana raíz, el nombre y el icono de cada rol (ver `apps.py`).
ROLE_QML = {app.rol: QML_DIR / app.qml for app in APPS}
ROLE_TITLES = {app.rol: app.titulo for app in APPS}
ROLE_ICONS = {app.rol: ICON_DIR / app.icono for app in APPS}


class Ventana:
    """Lo montado para un rol: motor, raíz, puente, canal y actualizador.

    `run()` y las pruebas (`pruebas/_ventanas.py`) montan con lo MISMO: una
    prueba que armara su propio contexto se desincroniza del programa real
    en cuanto este gana una propiedad nueva."""

    def __init__(self, role, engine, root, bridge, hub, updater):
        self.role, self.engine, self.root = role, engine, root
        self.bridge, self.hub, self.updater = bridge, hub, updater

    def cerrar(self) -> None:
        anfitrion = getattr(self, "anfitrion", None)
        if anfitrion is not None:
            anfitrion.cerrar_todo()
            self.engine = self.root = None
            return
        # DB: cada base termina su hilo antes que nada, para que no llegue un
        # resultado a una ventana a medio desmontar. R: la sesión se cierra (y su R, con ella).
        cerrar_bases = getattr(self.bridge, "cerrar_todo", None)
        if cerrar_bases is not None:
            cerrar_bases()
        # El motor se desmonta ANTES que el puente: al revés, los enlaces de
        # QML se reevalúan contra un objeto muerto y llenan el registro de
        # «no puedo leer una propiedad de null». Y las ventanas, antes que el
        # motor, por lo mismo si se sale con una aún visible.
        for window in list(self.engine.rootObjects()) + ([self.root] if self.root is not None else []):
            if shiboken6.isValid(window):
                window.setProperty("visible", False)
                shiboken6.delete(window)
        self.root = None
        self.engine.deleteLater()
        self.engine.clearComponentCache()
        self.engine = None
        self.hub.close()
        # Sólo CODE y ANÁLISIS abren el índice de un proyecto (`Bridge.session`).
        sesion = getattr(self.bridge, "session", None)
        if sesion is not None:
            sesion.close()


class CanalVentana(QObject):
    """El `ipc` que ve UNA ventana de CODE: su mensaje de arranque y sólo los
    mensajes que el anfitrión le reparte a ella."""

    messageReceived = Signal("QVariantMap")
    #: Una ventana preparada de antemano (oculta) pasa a usarse con esto.
    activarPedido = Signal("QVariantMap")

    def __init__(self, anfitrion: "AnfitrionCode", inicial: dict | None):
        super().__init__(anfitrion)
        self._anfitrion = anfitrion
        self._inicial = dict(inicial or {})
        self.ventana: Ventana | None = None

    role = Property(str, lambda self: "code", constant=True)
    initialMessage = Property("QVariantMap", lambda self: self._inicial, constant=True)

    @Slot(str, "QVariantMap", result=bool)
    def send(self, role: str, message: dict) -> bool:
        if role == "code":
            self._anfitrion.recibir(dict(message))
            return True
        return ipc.send(role, dict(message))

    @Slot(str, "QVariantMap", result=bool)
    def deliver(self, role: str, message: dict) -> bool:
        return ipc.deliver(role, dict(message))

    @Slot(str, result=bool)
    def isRunning(self, role: str) -> bool:
        return role == "code" or ipc.is_running(role)

    @Slot()
    def announceReady(self) -> None:
        ipc.deliver("launcher", {"cmd": "ready", "role": "code"})

    @Slot()
    def cerrada(self) -> None:
        """La ventana se cerró de verdad (ya preguntó por lo no guardado)."""
        if self.ventana is not None:
            QTimer.singleShot(0, lambda v=self.ventana: self._anfitrion.quitar(v))

    @Slot(str, result=bool)
    def sesionEnOtra(self, clave: str) -> bool:
        """Si otra ventana de CODE ya está en ese proyecto o carpeta: las pestañas son suyas, y
        reabrirlas aquí daría dos documentos del mismo archivo pisándose al guardar."""
        for otra in self._anfitrion.ventanas:
            if otra is self.ventana or otra.root is None:
                continue
            try:
                if otra.root.isVisible() and otra.root.property("claveSesion") == clave:
                    return True
            except RuntimeError:                 # cerrándose: Qt ya la borró
                continue
        return False

    @Slot()
    def cerrarTodas(self) -> None:
        """«Salir»: las demás ventanas también se cierran (cada una pregunta)."""
        for otra in list(self._anfitrion.ventanas):
            if otra is not self.ventana:
                otra.canal.messageReceived.emit({"cmd": "quit"})


class AnfitrionCode(QObject):
    """Todas las ventanas de CODE de un proceso, sobre UN motor de QML.

    Abrir CODE en frío son ~5 s (Qt Quick, compilar `CodeEditor`, crear); una
    ventana más en el mismo motor, ~0,5 s. Por eso «un archivo solo», «nueva
    ventana» y los encargos que llegan por `ipc` se abren aquí dentro en vez de
    arrancar otro proceso. En modo reserva (el launcher lo deja listo) hay una
    ventana creada y oculta: el primer encargo la enseña al instante."""

    def __init__(self, hub: ipc.Hub | None, updater: Updater, reserva: bool = False):
        super().__init__()
        self.hub, self.updater, self.en_reserva = hub, updater, reserva
        self.engine = QQmlApplicationEngine()
        self.engine.addImageProvider(PROVIDER_ID, IconProvider())
        _contexto_comun(self.engine.rootContext(), "code", updater)
        self._componente: QQmlComponent | None = None
        self.ventanas: list[Ventana] = []
        self._orden: list[Ventana] = []
        self._preparada: Ventana | None = None
        if hub is not None:
            hub.messageReceived.connect(self.recibir)
        if reserva:
            # Sin launcher no hay a quién servir: la reserva se va sola.
            self._vigia = QTimer(self)
            self._vigia.setInterval(4000)
            self._vigia.timeout.connect(self._vigilar_reserva)
            self._vigia.start()

    # ── crear y repartir ────────────────────────────────────────────────────
    def crear(self, mensaje: dict | None, project_name: str | None = None,
              oculta: bool = False, con_proyecto: bool = False) -> Ventana | None:
        if self._componente is None:
            self._componente = QQmlComponent(self.engine, QUrl.fromLocalFile(str(ROLE_QML["code"])))
        # Sin padre: si fuera hijo del motor, éste lo destruiría DESPUÉS de su
        # propio contexto raíz y revienta al salir. Se borra en `_desmontar_ventana`.
        contexto = QQmlContext(self.engine.rootContext())
        bridge = Bridge()
        bridge.set_auto_reindex(False)
        opened = bridge.start(project_name) if con_proyecto else False
        bridge.attach_context(contexto)
        canal = CanalVentana(self, mensaje)
        contexto.setContextProperty("app", bridge)
        contexto.setContextProperty("ipc", canal)
        contexto.setContextProperty("hasProject", opened)
        # Los colores de un IDE (ver `TEMA_CODE`), no los presets de ANÁLISIS.
        bridge.usar_tema(tema_code())
        # La ventana de CODE nace oculta y sólo se enseña con `_present()`: la
        # reserva (y `oculta`) no necesitan `beginCreate`, que además dejaba el
        # componente imposible de destruir al salir.
        root = self._componente.create(contexto)
        if root is None:
            for error in self._componente.errors():
                print(error.toString(), file=sys.stderr)
            return None
        ventana = Ventana("code", self.engine, root, bridge, self.hub, self.updater)
        ventana.canal, ventana.contexto, ventana.anfitrion = canal, contexto, self
        ventana.aparte = (mensaje or {}).get("cmd") == "soloArchivo"
        canal.ventana = ventana
        root.activeChanged.connect(lambda v=ventana: self._activada(v))
        self.ventanas.append(ventana)
        self._orden.append(ventana)
        return ventana

    def preparar(self) -> bool:
        """Una ventana creada y oculta, lista para el primer encargo."""
        self._preparada = self.crear({"cmd": "reserva"}, oculta=True)
        return self._preparada is not None

    @Slot("QVariantMap")
    def recibir(self, mensaje: dict) -> None:
        # Después del «ok» al que lo mandó: crear una ventana tarda.
        QTimer.singleShot(0, lambda m=dict(mensaje): self.atender(m))

    def atender(self, mensaje: dict) -> None:
        cmd = mensaje.get("cmd")
        if cmd in ("rutaMovida", "proyectoMovido"):
            # Un aviso de otra app (renombrados): no abre ni despierta nada, sólo
            # lo oyen las ventanas que ya hay.
            for ventana in list(self.ventanas):
                ventana.canal.messageReceived.emit(mensaje)
            return
        if self.en_reserva:
            self._despertar(mensaje)
            return
        if cmd == "quit":
            for ventana in list(self.ventanas):
                ventana.canal.messageReceived.emit(mensaje)
            return
        destino = None if cmd in ("soloArchivo", "newWindow") else self._principal()
        if destino is not None:
            destino.canal.messageReceived.emit(mensaje)
        else:
            self.abrir(mensaje)

    def abrir(self, mensaje: dict) -> Ventana | None:
        preparada, self._preparada = self._preparada, None
        if preparada is not None:
            preparada.aparte = mensaje.get("cmd") == "soloArchivo"
            preparada.canal.activarPedido.emit(mensaje)
            return preparada
        return self.crear(mensaje)

    def _principal(self) -> Ventana | None:
        """La última ventana usada que no es de un archivo suelto."""
        for ventana in reversed(self._orden):
            if not ventana.aparte and ventana is not self._preparada and ventana.root.isVisible():
                return ventana
        return None

    def _activada(self, ventana: Ventana) -> None:
        if ventana.root is not None and ventana.root.isActive() and ventana in self._orden:
            self._orden.remove(ventana)
            self._orden.append(ventana)

    # ── reserva ─────────────────────────────────────────────────────────────
    def _despertar(self, mensaje: dict) -> None:
        if mensaje.get("cmd") == "quit":
            QCoreApplication.quit()
            return
        principal = ipc.Hub("code")
        if not principal.listen():
            # Otro CODE se abrió mientras tanto: el encargo es para él.
            ipc.deliver("code", mensaje, patience_ms=15000)
            QCoreApplication.quit()
            return
        if self.hub is not None:
            self.hub.messageReceived.disconnect(self.recibir)
            self.hub.close()
        self.hub, self.en_reserva = principal, False
        principal.messageReceived.connect(self.recibir)
        self._vigia.stop()
        for ventana in self.ventanas:
            ventana.hub = principal
        self.atender(mensaje)

    def _vigilar_reserva(self) -> None:
        if self.en_reserva and not ipc.is_running("launcher"):
            QCoreApplication.quit()

    # ── cerrar ──────────────────────────────────────────────────────────────
    def quitar(self, ventana: Ventana) -> None:
        if ventana not in self.ventanas:
            return
        self.ventanas.remove(ventana)
        if ventana in self._orden:
            self._orden.remove(ventana)
        sesion = ventana.bridge.session
        _desmontar_ventana(ventana)
        # La sesión, cuando la ventana ya no exista y no quede un enlace leyéndola.
        QTimer.singleShot(500, sesion.close)
        if not any(v.root is not None and v.root.isVisible() for v in self.ventanas):
            QCoreApplication.quit()

    def cerrar_todo(self) -> None:
        """Ventanas, contextos, componente y motor, en ese orden y con los
        eventos atendidos entre medias; al final, las sesiones.

        Todo con `deleteLater`: borrar de golpe (`shiboken6.delete`) una raíz
        creada por un `QQmlComponent` deja el componente —y con él el motor—
        imposible de destruir sin reventar (reproducido con una ventana QML
        de dos líneas; con `deleteLater` y una vuelta de eventos, no)."""
        ventanas, self.ventanas = list(self.ventanas), []
        self._orden.clear()
        self._preparada = None
        for ventana in ventanas:
            _desmontar_ventana(ventana)
        _vueltas_de_eventos()
        if self._componente is not None and shiboken6.isValid(self._componente):
            self._componente.deleteLater()
        self._componente = None
        _vueltas_de_eventos()
        if self.engine is not None:
            self.engine.deleteLater()
            self.engine = None
            _vueltas_de_eventos()
        for ventana in ventanas:
            ventana.engine = None
            ventana.canal.ventana = None
            ventana.bridge.session.close()
        if self.hub is not None:
            self.hub.close()


def _vueltas_de_eventos(veces: int = 5) -> None:
    for _ in range(veces):
        QCoreApplication.processEvents()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def _desmontar_ventana(ventana: Ventana) -> None:
    """La raíz y luego su contexto, con `deleteLater` (ver `cerrar_todo`)."""
    if ventana.root is not None and shiboken6.isValid(ventana.root):
        ventana.root.setProperty("visible", False)
        ventana.root.deleteLater()
    ventana.root = None
    contexto = getattr(ventana, "contexto", None)
    if contexto is not None and shiboken6.isValid(contexto):
        contexto.deleteLater()
    ventana.contexto = None


def _contexto_comun(context, role: str, updater: Updater) -> None:
    context.setContextProperty("updater", updater)
    context.setContextProperty("appRole", role)
    context.setContextProperty("appVersion", __version__)
    context.setContextProperty("theme", para_qml(THEME.as_dict()))
    context.setContextProperty("brandImage", _file_url(BRAND_IMAGE))
    context.setContextProperty("heroVideo", _file_url(HERO_VIDEO))
    context.setContextProperty("heroImage", _file_url(HERO_IMAGE))
    context.setContextProperty("appIcons", {r: _file_url(path) for r, path in APP_IMAGES.items()})
    context.setContextProperty("pantallas", pantallas())


def montar(role: str, hub: ipc.Hub, updater: Updater, project_name: str | None = None,
           oculta: bool = False) -> Ventana | None:
    """Crea el puente y la ventana de un rol. Con `oculta`, la ventana nace
    sin mostrarse (las pruebas la renderizan con `grabWindow`)."""
    if role == "code":
        anfitrion = AnfitrionCode(hub, updater)
        mensaje = hub.initialMessage if hub is not None else {}
        solo = (mensaje or {}).get("cmd") in ("soloArchivo", "newWindow")
        ventana = anfitrion.crear(mensaje, project_name, oculta=oculta, con_proyecto=not solo)
        if ventana is None:
            anfitrion.cerrar_todo()
        return ventana
    engine = QQmlApplicationEngine()
    engine.addImageProvider(PROVIDER_ID, IconProvider())
    context = engine.rootContext()
    if role == "launcher":
        bridge = LauncherBridge(hub)
        opened = False
    elif role == "db":
        bridge = DbBridge()
        opened = False
    elif role == "r":
        bridge = RBridge()
        opened = False
    else:
        bridge = Bridge()
        # El reindexado automático lo lleva ANÁLISIS: dos procesos
        # reescribiendo el mismo índice a la vez se pisan.
        bridge.set_auto_reindex(role == "analysis")
        opened = bridge.start(project_name)
        bridge.attach_context(context)
    _contexto_comun(context, role, updater)
    if role == "analysis":
        bridge.usar_densidad(bridge.uiPref("densidad") or "compacta")
    if role == "db":
        # Los colores de CODE (grises, acento blanco): DB es un banco de trabajo
        # como el editor, no un lienzo como ANÁLISIS; con las medidas de su densidad.
        bridge.attach_context(context)
        bridge.poner_tema()
        context.setContextProperty("servidor", bridge.servidor)
    if role == "r":
        # Como DB: los colores de CODE y las medidas compactas de su rejilla.
        bridge.attach_context(context)
        bridge.poner_tema()
    context.setContextProperty("app", bridge)
    context.setContextProperty("ipc", hub)
    context.setContextProperty("hasProject", opened)
    if role in ("code", "analysis"):
        # Si la última sesión dejó puesto un preset de color, se aplica AQUÍ,
        # antes de cargar: así el primer fotograma ya sale con esos colores en
        # vez de con el ámbar de fábrica un instante.
        bridge.apply_saved_theme()

    url = QUrl.fromLocalFile(str(ROLE_QML[role]))
    root = None
    if oculta:
        componente = QQmlComponent(engine, url)
        root = componente.beginCreate(context)
        if root is None:
            for error in componente.errors():
                print(error.toString(), file=sys.stderr)
            return None
        root.setProperty("visible", False)
        componente.completeCreate()
        engine._chimera_componente = componente        # noqa: SLF001
    else:
        engine.load(url)
        if not engine.rootObjects():
            return None
        root = engine.rootObjects()[0]
    return Ventana(role, engine, root, bridge, hub, updater)


def run(project_name: str | None = None, role: str = "analysis",
        message: dict | None = None) -> int:
    """Abre la ventana de un rol.  Devuelve el código de salida."""
    QCoreApplication.setOrganizationName("Chimera")
    QCoreApplication.setApplicationName(ROLE_TITLES[role])
    QQuickWindow.setTextRenderType(QQuickWindow.NativeTextRendering)
    _set_app_user_model_id(role)

    # El tamaño de ANÁLISIS y el de DB: Qt sólo lo lee al crear la aplicación, y no se hereda a CODE.
    escala = ""
    if "QT_SCALE_FACTOR" not in os.environ:
        escala = escala_guardada() if role == "analysis" else db_bridge.escala_guardada() if role == "db" else ""
    if escala and escala != "1":
        os.environ["QT_SCALE_FACTOR"] = escala
    app = QGuiApplication(sys.argv)
    if escala and escala != "1":
        del os.environ["QT_SCALE_FACTOR"]
        ESCALA_ARRANQUE[0] = escala
    if role == "code":
        return _run_code(app, project_name, message)
    if os.environ.pop("CHIMERA_REABRIENDO", None):
        # La ventana de antes se está cerrando (se reabre con otro tamaño): se espera a que
        # suelte su candado; si no, ésta le pasaría el encargo a ella y se cerraría.
        limite = time.monotonic() + 15
        while ipc.is_running(role) and time.monotonic() < limite:
            time.sleep(0.1)
    # Una sola copia por rol: la segunda le pasa su encargo a la primera.
    hub = ipc.Hub(role, message)
    if not hub.listen():
        ipc.deliver(role, message or {"cmd": "focus"}, patience_ms=15000)
        return 0
    logs.install(role)
    app.setWindowIcon(_window_icon(role))

    ventana = montar(role, hub, Updater(app), project_name)
    if ventana is None:
        print("No se ha podido cargar la ventana.  Revisa los mensajes de QML "
              "de aquí arriba: casi siempre es una errata en un archivo .qml.",
              file=sys.stderr)
        return 3

    # Para las pruebas del empaquetado: cargar, esperar y salir con 0.
    smoke = os.environ.get("CHIMERA_SMOKE_MS")
    if smoke:
        QTimer.singleShot(int(smoke), app.quit)

    # El puente vive mientras viva la aplicación; sin esta referencia el
    # recolector se lo lleva en cuanto `run` termina de montar todo y la ventana
    # se queda hablando con un objeto muerto.
    app._chimera_ventana = ventana        # noqa: SLF001
    code = app.exec()
    ventana.cerrar()
    return code


def _run_code(app: QGuiApplication, project_name: str | None, message: dict | None) -> int:
    """CODE: un proceso con todas sus ventanas (ver `AnfitrionCode`)."""
    cmd = (message or {}).get("cmd")
    if cmd == "reserva":
        hub = ipc.Hub(ipc.RESERVA)
        if ipc.is_running("code") or not hub.listen():
            return 0
    else:
        encargo = message or {"cmd": "focus"}
        # Antes de tomar el candado: la reserva lo necesita para despertar.
        if not ipc.is_running("code") and ipc.deliver(ipc.RESERVA, encargo):
            return 0
        hub = ipc.Hub("code", message)
        if not hub.listen():
            if ipc.deliver("code", encargo, patience_ms=15000):
                return 0
            if cmd not in ("soloArchivo", "newWindow"):
                return 0
            # El otro CODE no contesta: esta ventana va aparte, sin candado.
    logs.install("code")
    app.setWindowIcon(_window_icon("code"))
    app.setQuitOnLastWindowClosed(False)
    anfitrion = AnfitrionCode(hub, Updater(app), reserva=cmd == "reserva")
    if cmd == "reserva":
        ok = anfitrion.preparar()
    else:
        solo = cmd in ("soloArchivo", "newWindow")
        ok = anfitrion.crear(message, project_name, con_proyecto=not solo) is not None
    if not ok:
        print("No se ha podido cargar la ventana.  Revisa los mensajes de QML "
              "de aquí arriba: casi siempre es una errata en un archivo .qml.",
              file=sys.stderr)
        return 3
    smoke = os.environ.get("CHIMERA_SMOKE_MS")
    if smoke:
        QTimer.singleShot(int(smoke), app.quit)
    app._chimera_anfitrion = anfitrion        # noqa: SLF001
    code = app.exec()
    anfitrion.cerrar_todo()
    return code


def _set_app_user_model_id(role: str) -> None:
    """Cada rol con su propio botón en la barra de tareas (y su icono), en
    vez de agruparse todos bajo el mismo proceso. El mismo ID que lleva su
    acceso del menú Inicio en el instalador."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(POR_ROL[role].aumid)
    except (AttributeError, OSError):
        pass


def _file_url(path: Path) -> str:
    return QUrl.fromLocalFile(str(path)).toString() if path.is_file() else ""


def _window_icon(role: str = "launcher") -> QIcon:
    """El icono de la ventana y de la barra de tareas: el emblema propio.

    Los iconos de dentro de la interfaz se dibujan con trazos porque se
    tiñen del color del tema (ver `render/icons.py`); la ventana no se tiñe
    de nada, es la marca tal cual, así que aquí sí toca la imagen de verdad.
    """
    path = ROLE_ICONS.get(role, ICON_PATH)
    if not path.is_file():
        path = ICON_PATH
    icon = QIcon()
    for side in (16, 24, 32, 48, 64, 128, 256):
        icon.addFile(str(path), QSize(side, side))
    return icon
