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

import gc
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
from . import ipc, logs, reservas, sesion_code
from .bridge import ESCALA_ARRANQUE, Bridge, _load_launcher_prefs, escala_guardada, para_qml
from .iconprovider import PROVIDER_ID, IconProvider
from .pantallas import pantallas
from .ventana_nativa import ventana_nativa
from .updater import Updater

# Importar el módulo es lo que REGISTRA sus tipos de QML.  Sin esta línea el
# `import chimera 1.0` de la ventana falla con un mensaje que habla de un
# módulo que no existe, y no de un import que falta. Éstos los usa CODE; los
# de una sola app, en `_registrar_tipos`.
from . import depuracion  # noqa: F401
from . import edicion  # noqa: F401
from . import explorar  # noqa: F401
from . import highlighter  # noqa: F401
from . import historia  # noqa: F401
from . import sql_en_db  # noqa: F401
from . import terminal  # noqa: F401
from . import tuneles  # noqa: F401


#: CODE cerrado se queda caliente este rato sin launcher (ver `AnfitrionCode._quedarse_caliente`).
RESIDENTE_MAX_S = 30 * 60


def _al_instante() -> bool:
    """La opción del launcher «Abrir las apps al instante» (de fábrica, encendida)."""
    return str(_load_launcher_prefs().get("launcher.codeAlInstante", "true")) == "true"


def _registrar_tipos(role: str) -> None:
    """Lo que sólo usa una app, al montarla: importarlo todo en cada arranque le costaba a
    CODE ~0,2 s (medido: `db_bridge` trae servidores, credenciales y urllib)."""
    if role == "db":
        from . import db_grafica  # noqa: F401 — `GraficaDb`
    elif role == "analysis":
        from . import graphitem  # noqa: F401 — `GraphItem`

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
#: Cada app su lámina fija (ver `packaging/identidad/portadas.py`); CODE, el bucle animado.
HERO_COVERS = {rol: ICON_DIR / f"chimera-portada-{rol}.png" for rol in ("analysis", "db", "r", "terminal")}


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
    #: La ventana dueña de esa sesión la dejó: ésta (en el mismo proyecto) pasa a guardarla.
    sesionLibre = Signal(str)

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
        reabrirlas aquí daría dos documentos del mismo archivo pisándose al guardar. Cuenta sólo
        la dueña: las demás del mismo proyecto no guardan nada."""
        for otra in self._anfitrion.ventanas:
            if otra is not self.ventana and _visible(otra) and _propiedad(otra, "sesionPropia") \
                    and sesion_code.misma(_propiedad(otra, "claveSesion"), clave):
                return True
        return False

    @Slot(result="QVariantMap")
    def cercaDe(self) -> dict:
        """El centro de la última ventana de CODE usada ({} si no hay): ahí sale una nueva."""
        for otra in reversed(self._anfitrion._orden):
            if otra is not self.ventana and _visible(otra):
                return {"x": otra.root.x() + otra.root.width() // 2, "y": otra.root.y() + otra.root.height() // 2}
        return {}

    @Slot(str)
    def sesionSoltada(self, clave: str) -> None:
        """Esta ventana dejó de guardar esa sesión (cambió de proyecto o cerró la carpeta)."""
        QTimer.singleShot(0, lambda v=self.ventana: self._anfitrion.ofrecer_sesion(clave, v))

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
        #: Desde cuándo es reserva por haberse cerrado CODE (None: la preparó el launcher).
        self._residente_desde: float | None = None
        #: Arrancada con Windows («CODE listo al encender el equipo»): sin caducar, sólo la memoria.
        self.persistente = False
        self._vigia: QTimer | None = None
        if hub is not None:
            hub.messageReceived.connect(self.recibir)
        if reserva:
            # Sin launcher no hay a quién servir: la reserva se va sola.
            self._vigilar_desde_ya()

    # ── crear y repartir ────────────────────────────────────────────────────
    def crear(self, mensaje: dict | None, project_name: str | None = None,
              oculta: bool = False, con_proyecto: bool = False) -> Ventana | None:
        if self._componente is None:
            self._componente = QQmlComponent(self.engine, QUrl.fromLocalFile(str(ROLE_QML["code"])))
        # Sin padre: si fuera hijo del motor, éste lo destruiría DESPUÉS de su
        # propio contexto raíz y revienta al salir. Se borra en `_desmontar_ventana`.
        contexto = QQmlContext(self.engine.rootContext())
        bridge = Bridge()
        bridge.solo_editor()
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
        """Una ventana creada y oculta, lista para el primer encargo. Con el
        último proyecto de CODE ya abierto: leer su índice es lo que más tarda."""
        prefs = _load_launcher_prefs()
        ultimo = prefs.get("lastCodeValue") if prefs.get("lastCodeKind") == "project" else None
        self._preparada = self.crear({"cmd": "reserva"}, ultimo, oculta=True, con_proyecto=bool(ultimo))
        return self._preparada is not None

    @Slot("QVariantMap")
    def recibir(self, mensaje: dict) -> None:
        # Después del «ok» al que lo mandó: crear una ventana tarda.
        QTimer.singleShot(0, lambda m=dict(mensaje): self.atender(m))

    def atender(self, mensaje: dict) -> None:
        cmd = mensaje.get("cmd")
        if cmd in ("rutaMovida", "proyectoMovido", "proyectoNuevo"):
            # Un aviso de otra app (renombrados, un proyecto añadido): no abre ni despierta
            # nada, sólo lo oyen las ventanas que ya hay.
            for ventana in list(self.ventanas):
                ventana.canal.messageReceived.emit(mensaje)
            return
        if self.en_reserva:
            self._despertar(mensaje)
            return
        if cmd == "quit":
            # De la menos usada a la última: la que se cierra al final es la que se recuerda.
            for ventana in list(self._orden):
                ventana.canal.messageReceived.emit(mensaje)
            return
        destino = self._destino(mensaje)
        if destino is not None:
            destino.canal.messageReceived.emit(mensaje)
        else:
            self.abrir(mensaje)

    def _destino(self, mensaje: dict) -> Ventana | None:
        """A qué ventana va un encargo (None: a una nueva). Lo que ya está abierto en una, a
        ésa; otro proyecto o carpeta, a la principal sólo si está vacía: si no, ventana nueva y
        la de antes sigue con lo suyo (como `code carpeta` en VS Code)."""
        if mensaje.get("cmd") in ("soloArchivo", "newWindow"):
            return None
        principal = self._principal()
        clave = sesion_code.clave_de_encargo(mensaje)
        if not clave or principal is None:
            return principal
        for ventana in reversed(self._orden):
            if not ventana.aparte and ventana is not self._preparada and _visible(ventana) \
                    and sesion_code.misma(_propiedad(ventana, "claveVentana"), clave):
                return ventana
        return None if _propiedad(principal, "ocupada") else principal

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
        self._residente_desde = None
        ipc.prioridad_baja(False)
        principal.messageReceived.connect(self.recibir)
        if self._vigia is not None:
            self._vigia.stop()
        for ventana in self.ventanas:
            ventana.hub = principal
            # Lo añadido en la biblioteca mientras dormía (a la reserva no le llegan avisos).
            ventana.bridge.projects.recargar()
        self.atender(mensaje)

    def _vigilar_desde_ya(self) -> None:
        if self._vigia is None:
            self._vigia = QTimer(self)
            self._vigia.setInterval(4000)
            self._vigia.timeout.connect(self._vigilar_reserva)
        self._vigia.start()

    @Slot()
    def _vigilar_reserva(self) -> None:
        """La del launcher se va con él. La que se quedó al cerrar CODE, al pasar
        `RESIDENTE_MAX_S` sin usarse o si la memoria se pone justa (con launcher, decide él)."""
        if not self.en_reserva or ipc.is_running("launcher"):
            return
        caducada = not self.persistente and time.monotonic() - (self._residente_desde or 0) > RESIDENTE_MAX_S
        if self._residente_desde is None or caducada:
            QCoreApplication.quit()
            return
        disponible, total = reservas.memoria()
        if not reservas.planear(["code"], disponible, total, {"code"}):
            QCoreApplication.quit()

    # ── cerrar ──────────────────────────────────────────────────────────────
    def quitar(self, ventana: Ventana) -> None:
        if ventana not in self.ventanas:
            return
        self.ventanas.remove(ventana)
        if ventana in self._orden:
            self._orden.remove(ventana)
        clave = _propiedad(ventana, "claveSesion") if _propiedad(ventana, "sesionPropia") else ""
        sesion = ventana.bridge.session
        _desmontar_ventana(ventana)
        # La sesión, cuando la ventana ya no exista y no quede un enlace leyéndola.
        QTimer.singleShot(500, sesion.close)
        if clave:
            self.ofrecer_sesion(clave)
        if not any(v.root is not None and v.root.isVisible() for v in self.ventanas) \
                and not self._quedarse_caliente():
            QCoreApplication.quit()

    def ofrecer_sesion(self, clave: str, excepto: Ventana | None = None) -> None:
        """La dueña de una sesión la dejó: la toma la última usada de las que siguen en ese
        proyecto, y desde ahí guarda ella. Así lo que queda es lo de la última en cerrarse."""
        if any(v is not excepto and _visible(v) and _propiedad(v, "sesionPropia")
               and sesion_code.misma(_propiedad(v, "claveSesion"), clave) for v in self.ventanas):
            return                                     # ya la tomó otra entretanto
        for ventana in reversed(self._orden):
            suya = _propiedad(ventana, "claveSesion")
            if ventana is not excepto and _visible(ventana) and not _propiedad(ventana, "sesionPropia") \
                    and sesion_code.misma(suya, clave):
                ventana.canal.sesionLibre.emit(suya)
                return

    def _quedarse_caliente(self) -> bool:
        """Cerrada la última ventana, el proceso no se va: pasa a reserva oculta con el último
        proyecto montado, y el próximo «Abrir con CODE» (o `ch-code`) enseña una ventana ya
        hecha en vez de arrancar en frío (~3 s medidos). Sólo con «al instante» encendido y
        memoria de sobra (`reservas.py`); sin usarse, se va a los `RESIDENTE_MAX_S`."""
        if os.environ.get("CHIMERA_SIN_RESERVA") or self.hub is None or not (self.persistente or _al_instante()):
            return False
        disponible, total = reservas.memoria()
        if not reservas.planear(["code"], disponible, total):
            return False
        reserva = ipc.Hub(ipc.RESERVA)
        if not reserva.listen():                       # ya hay otra reserva de CODE
            return False
        self.hub.messageReceived.disconnect(self.recibir)
        self.hub.close()
        self.hub, self.en_reserva = reserva, True
        reserva.messageReceived.connect(self.recibir)
        self._residente_desde = time.monotonic()
        self._vigilar_desde_ya()
        # Si mientras se montaba se abrió otro CODE, éste sobra.
        return self.preparar() and reserva.reserva_montada()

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


def _propiedad(ventana: Ventana, nombre: str):
    """Una propiedad de la raíz de QML de una ventana de CODE; None si ya no existe."""
    try:
        return ventana.root.property(nombre) if ventana.root is not None else None
    except RuntimeError:                         # cerrándose: Qt ya la borró
        return None


def _visible(ventana: Ventana) -> bool:
    try:
        return ventana.root is not None and ventana.root.isVisible()
    except RuntimeError:
        return False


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
    context.setContextProperty("heroCovers", {r: _file_url(path) for r, path in HERO_COVERS.items()})
    context.setContextProperty("appIcons", {r: _file_url(path) for r, path in APP_IMAGES.items()})
    context.setContextProperty("pantallas", pantallas())
    context.setContextProperty("ventanaNativa", ventana_nativa())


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
    _registrar_tipos(role)
    engine = QQmlApplicationEngine()
    engine.addImageProvider(PROVIDER_ID, IconProvider())
    context = engine.rootContext()
    # Cada puente se importa sólo en su app (ver `_registrar_tipos`).
    if role == "launcher":
        from .launcher_bridge import LauncherBridge
        bridge = LauncherBridge(hub)
        opened = False
    elif role == "db":
        from .db_bridge import DbBridge
        bridge = DbBridge()
        opened = False
    elif role == "r":
        from .r_bridge import RBridge
        bridge = RBridge()
        opened = False
    elif role == "terminal":
        from .terminal_bridge import TerminalBridge
        bridge = TerminalBridge()
        opened = False
    else:
        bridge = Bridge()
        # El reindexado automático lo lleva ANÁLISIS: dos procesos
        # reescribiendo el mismo índice a la vez se pisan. En reserva espera a despertar.
        en_reserva = hub is not None and hub.enReserva
        bridge.set_auto_reindex(role == "analysis" and not en_reserva)
        if role == "analysis" and en_reserva:
            # Y la biblioteca al día: lo añadido mientras dormía no le llegó (ver `proyectoNuevo`).
            hub.despertada.connect(lambda: (bridge.set_auto_reindex(True), bridge.projects.recargar()))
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
        context.setContextProperty("empresa", bridge.empresa)
    if role in ("r", "terminal"):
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


def _recolector_en_hilo_principal(app: QGuiApplication) -> None:
    """El recolector de ciclos sólo en el hilo de la ventana: si salta en un hilo de fondo (maqueta,
    flujo, pintado) destruye objetos de Qt ajenos a ese hilo y la aplicación se cuelga y se cierra."""
    gc.disable()
    vueltas = [0]

    def recoger() -> None:
        # Cada segundo lo joven; cada medio minuto, todo.
        vueltas[0] += 1
        gc.collect() if vueltas[0] % 30 == 0 else gc.collect(0)

    temporizador = QTimer(app)
    temporizador.setInterval(1000)
    temporizador.timeout.connect(recoger)
    temporizador.start()


def run(project_name: str | None = None, role: str = "analysis",
        message: dict | None = None) -> int:
    """Abre la ventana de un rol.  Devuelve el código de salida."""
    QCoreApplication.setOrganizationName("Chimera")
    QCoreApplication.setApplicationName(ROLE_TITLES[role])
    QQuickWindow.setTextRenderType(QQuickWindow.NativeTextRendering)
    _set_app_user_model_id(role)

    # El tamaño de ANÁLISIS y el de DB: Qt sólo lo lee al crear la aplicación, y no se hereda a CODE.
    escala = ""
    if "QT_SCALE_FACTOR" not in os.environ and role == "analysis":
        escala = escala_guardada()
    elif "QT_SCALE_FACTOR" not in os.environ and role == "db":
        from .db_bridge import escala_guardada as escala_db
        escala = escala_db()
    if escala and escala != "1":
        os.environ["QT_SCALE_FACTOR"] = escala
    app = QGuiApplication(sys.argv)
    _recolector_en_hilo_principal(app)
    if escala and escala != "1":
        del os.environ["QT_SCALE_FACTOR"]
        ESCALA_ARRANQUE[0] = escala
    if role == "code":
        return _run_code(app, project_name, message)
    reabriendo = bool(os.environ.pop("CHIMERA_REABRIENDO", None))
    if reabriendo:
        # La ventana de antes se está cerrando (se reabre con otro tamaño): se espera a que
        # suelte su candado; si no, ésta le pasaría el encargo a ella y se cerraría.
        limite = time.monotonic() + 15
        while ipc.is_running(role) and time.monotonic() < limite:
            time.sleep(0.1)
        # Una reserva de este rol nació con el tamaño viejo: fuera.
        reserva = ipc.RESERVAS.get(role)
        if reserva and ipc.is_running(reserva):
            ipc.deliver(reserva, {"cmd": "quit"})
    en_reserva = (message or {}).get("cmd") == "reserva"
    if en_reserva:
        # Preparada de fondo por el launcher (ver `ipc.Hub._despertar`).
        hub = ipc.Hub(ipc.RESERVAS[role])
        if ipc.is_running(role) or not hub.listen():
            return 0
    else:
        encargo = message or {"cmd": "focus"}
        # A la reserva, si la hay: ya está cargada. Al reabrir no, que tiene el tamaño viejo.
        if not reabriendo and ipc.deliver_a_reserva(role, encargo):
            return 0
        # Una sola copia por rol: la segunda le pasa su encargo a la primera.
        hub = ipc.Hub(role, message)
        if not hub.listen():
            ipc.deliver(role, encargo, patience_ms=15000)
            return 0
    logs.install(role)
    app.setWindowIcon(_window_icon(role))

    ventana = montar(role, hub, Updater(app), project_name)
    if ventana is None:
        print("No se ha podido cargar la ventana.  Revisa los mensajes de QML "
              "de aquí arriba: casi siempre es una errata en un archivo .qml.",
              file=sys.stderr)
        return 3
    if en_reserva and not hub.reserva_montada():
        ventana.cerrar()
        return 0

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
        if ipc.deliver_a_reserva("code", encargo):
            return 0
        hub = ipc.Hub("code", message)
        if not hub.listen():
            # Abierto otra vez sin nada que abrir, con CODE ya abierto: una ventana más.
            if message is None:
                message = encargo = {"cmd": "newWindow"}
                cmd = "newWindow"
            if ipc.deliver("code", encargo, patience_ms=15000):
                return 0
            if cmd not in ("soloArchivo", "newWindow"):
                return 0
            # El otro CODE no contesta: esta ventana va aparte, sin candado.
    logs.install("code")
    app.setWindowIcon(_window_icon("code"))
    app.setQuitOnLastWindowClosed(False)
    anfitrion = AnfitrionCode(hub, Updater(app), reserva=cmd == "reserva")
    if cmd == "reserva" and message.get("persistente"):
        # Arrancada con Windows: se queda aunque no haya launcher (ver `inicio_windows.py`).
        anfitrion.persistente = True
        anfitrion._residente_desde = time.monotonic()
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
    # La reserva ya montada empieza a aceptar encargos; si CODE se abrió entretanto, sobra.
    if cmd == "reserva" and not hub.reserva_montada():
        anfitrion.cerrar_todo()
        return 0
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
