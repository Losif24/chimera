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
from pathlib import Path

import shiboken6
from PySide6.QtCore import QCoreApplication, QSize, QTimer, QUrl
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent
from PySide6.QtQuick import QQuickWindow

from .. import __version__
from ..render.theme import THEME
from . import ipc, logs
from .bridge import Bridge
from .iconprovider import PROVIDER_ID, IconProvider
from .launcher_bridge import LauncherBridge
from .updater import Updater

# Importar el módulo es lo que REGISTRA `GraphItem` como tipo de QML.  Sin esta
# línea el `import chimera 1.0` de la ventana falla con un mensaje que habla de
# un módulo que no existe, y no de un import que falta.
from . import graphitem  # noqa: F401
from . import highlighter  # noqa: F401
from . import terminal  # noqa: F401

QML_DIR = Path(__file__).resolve().parent / "qml"
MAIN_QML = QML_DIR / "Main.qml"

# Relativo a este archivo y no al directorio de trabajo: así se encuentra
# igual si se lanza como `python chimera.py gui` desde cualquier sitio o
# como el .exe empaquetado —en ese caso commands/build.bat lo copia a esta
# misma ruta relativa dentro del propio paquete, con --add-data.
ICON_DIR = Path(__file__).resolve().parent.parent / "icon"
ICON_PATH = ICON_DIR / "Chimera.ico"
#: La identidad: sellos y portada hechos con grabados de dominio público
#: (ver `packaging/identidad/`).
BRAND_IMAGE = ICON_DIR / "chimera-sello.png"
APP_IMAGES = {"code": ICON_DIR / "chimera-code.png", "analysis": ICON_DIR / "chimera-analisis.png"}
#: La portada animada del launcher: bucle de 8 s, color y alfa lado a lado
#: (ver `ui/qml/shaders/alpha_video.frag`); y la lámina fija de reserva.
HERO_VIDEO = ICON_DIR / "chimera-portada.mp4"
HERO_IMAGE = ICON_DIR / "chimera-portada.png"


#: La ventana raíz de cada rol (un .exe por rol, ver `ipc.EXE_NAMES`).
ROLE_QML = {
    "launcher": QML_DIR / "LauncherApp.qml",
    "code": QML_DIR / "CodeApp.qml",
    "analysis": MAIN_QML,
}
ROLE_TITLES = {"launcher": "Chimera", "code": "Chimera CODE", "analysis": "Chimera ANÁLISIS"}
ROLE_ICONS = {"launcher": ICON_PATH, "code": ICON_DIR / "ChimeraCode.ico",
              "analysis": ICON_DIR / "ChimeraAnalisis.ico"}


class Ventana:
    """Lo montado para un rol: motor, raíz, puente, canal y actualizador.

    `run()` y las pruebas (`pruebas/_ventanas.py`) montan con lo MISMO: una
    prueba que armara su propio contexto se desincroniza del programa real
    en cuanto este gana una propiedad nueva."""

    def __init__(self, role, engine, root, bridge, hub, updater):
        self.role, self.engine, self.root = role, engine, root
        self.bridge, self.hub, self.updater = bridge, hub, updater

    def cerrar(self) -> None:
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
        if self.role != "launcher":
            self.bridge.session.close()


def montar(role: str, hub: ipc.Hub, updater: Updater, project_name: str | None = None,
           oculta: bool = False) -> Ventana | None:
    """Crea el puente y la ventana de un rol. Con `oculta`, la ventana nace
    sin mostrarse (las pruebas la renderizan con `grabWindow`)."""
    engine = QQmlApplicationEngine()
    engine.addImageProvider(PROVIDER_ID, IconProvider())
    context = engine.rootContext()
    if role == "launcher":
        bridge = LauncherBridge(hub)
        opened = False
    else:
        bridge = Bridge()
        # El reindexado automático lo lleva ANÁLISIS: dos procesos
        # reescribiendo el mismo índice a la vez se pisan.
        bridge.set_auto_reindex(role == "analysis")
        opened = bridge.start(project_name)
        bridge.attach_context(context)
    context.setContextProperty("app", bridge)
    context.setContextProperty("ipc", hub)
    context.setContextProperty("updater", updater)
    context.setContextProperty("appRole", role)
    context.setContextProperty("appVersion", __version__)
    context.setContextProperty("theme", THEME.as_dict())
    context.setContextProperty("hasProject", opened)
    context.setContextProperty("brandImage", _file_url(BRAND_IMAGE))
    context.setContextProperty("heroVideo", _file_url(HERO_VIDEO))
    context.setContextProperty("heroImage", _file_url(HERO_IMAGE))
    context.setContextProperty("appIcons", {r: _file_url(path) for r, path in APP_IMAGES.items()})
    if role != "launcher":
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

    app = QGuiApplication(sys.argv)
    # Una sola copia por rol: la segunda le pasa su encargo a la primera.
    hub = ipc.Hub(role, message)
    extra_window = role == "code" and (message or {}).get("cmd") in ("newWindow", "soloArchivo")
    if not extra_window and not hub.listen():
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


def _set_app_user_model_id(role: str) -> None:
    """Cada rol con su propio botón en la barra de tareas (y su icono), en
    vez de agruparse los tres bajo el mismo proceso."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            f"Losif24.Chimera.{role.capitalize()}")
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
