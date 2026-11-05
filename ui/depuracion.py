"""
depuracion.py — CODE corre y depura un archivo de Python.

El programa se ejecuta en una pestaña de la terminal (así `input()` funciona
como en cualquier consola) a través de `resources/depurador/chimera_depurar.py`,
con el Python del usuario. Ese archivo se conecta aquí por un socket local y
cuenta dónde se para, qué valen las variables y cómo terminó; desde aquí se le
manda seguir, avanzar paso a paso o parar.

**El intérprete** (`elegir_python`): si hay un Python instalado, se usa. Se
buscan todos —el `.venv` del proyecto, el entorno activo, el PATH, el lanzador
`py`, el registro de Windows (donde se apunta cada instalación, esté o no en el
PATH), las carpetas de siempre y Anaconda— y cada uno se PRUEBA antes de
usarlo: el `python.exe` de la Microsoft Store es un acceso directo que, sin
Python de la tienda, sólo avisa y sale con error, y así se descarta solo.

**Las librerías**: se leen los `import` del archivo. Si alguna no es de la
biblioteca estándar ni del propio proyecto, se elige el Python que ya las tenga
instaladas; si ninguno las tiene, CODE ofrece instalarlas (`pip install`) con
ese mismo Python antes de ejecutar.
"""
from __future__ import annotations

import ast
import glob
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot
from PySide6.QtNetwork import QHostAddress, QTcpServer
from PySide6.QtQml import QmlElement

QML_IMPORT_NAME = "chimera"
QML_IMPORT_MAJOR_VERSION = 1

RUNNER = Path(__file__).resolve().parents[1] / "resources" / "depurador" / "chimera_depurar.py"
MODOS = ("depurar", "paso", "seguido")

#: Módulos cuyo paquete de pip se llama distinto.
PAQUETES = {
    "cv2": "opencv-python", "PIL": "pillow", "sklearn": "scikit-learn", "skimage": "scikit-image",
    "bs4": "beautifulsoup4", "yaml": "pyyaml", "dotenv": "python-dotenv", "docx": "python-docx",
    "pptx": "python-pptx", "dateutil": "python-dateutil", "Crypto": "pycryptodome", "serial": "pyserial",
    "win32api": "pywin32", "win32con": "pywin32", "win32gui": "pywin32", "win32com": "pywin32",
    "telegram": "python-telegram-bot", "jwt": "PyJWT", "fitz": "PyMuPDF", "attr": "attrs",
    "OpenSSL": "pyOpenSSL", "googleapiclient": "google-api-python-client", "usb": "pyusb",
    "magic": "python-magic", "Levenshtein": "python-Levenshtein", "gi": "PyGObject",
    "MySQLdb": "mysqlclient", "psycopg2": "psycopg2-binary", "speech_recognition": "SpeechRecognition",
    "mysql": "mysql-connector-python", "wx": "wxPython", "kivy": "kivy", "pygame": "pygame",
    "sounddevice": "sounddevice", "pyttsx3": "pyttsx3", "openpyxl": "openpyxl", "xlrd": "xlrd",
    "Bio": "biopython", "tensorflow": "tensorflow", "torch": "torch", "google.generativeai": "google-generativeai",
}

_SIN_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_VERSIONES: dict[str, str | None] = {}
_TIENE: dict[tuple[str, str], bool] = {}


def paquete_de(modulo: str) -> str:
    return PAQUETES.get(modulo, modulo)


# ── dónde puede haber un Python ─────────────────────────────────────────────
def _registro() -> list[str]:
    """Las instalaciones apuntadas en el registro (PEP 514), estén o no en el PATH."""
    try:
        import winreg
    except ImportError:
        return []
    salida = []
    for raiz in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for vista in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                clave = winreg.OpenKey(raiz, r"Software\Python", 0, winreg.KEY_READ | vista)
            except OSError:
                continue
            with clave:
                for empresa in _subclaves(winreg, clave):
                    try:
                        clave_empresa = winreg.OpenKey(clave, empresa)
                    except OSError:
                        continue
                    with clave_empresa:
                        for etiqueta in sorted(_subclaves(winreg, clave_empresa), key=_orden_version, reverse=True):
                            try:
                                with winreg.OpenKey(clave_empresa, etiqueta + r"\InstallPath") as ruta:
                                    try:
                                        exe = winreg.QueryValueEx(ruta, "ExecutablePath")[0]
                                    except OSError:
                                        exe = os.path.join(winreg.QueryValue(ruta, None), "python.exe")
                                salida.append(exe)
                            except OSError:
                                continue
    return salida


def _subclaves(winreg, clave) -> list[str]:
    nombres, i = [], 0
    while True:
        try:
            nombres.append(winreg.EnumKey(clave, i))
        except OSError:
            return nombres
        i += 1


def _orden_version(texto: str) -> tuple:
    return tuple(int(n) for n in re.findall(r"\d+", texto)[:3])


def _carpetas_habituales(entorno) -> list[str]:
    patrones = []
    local, usuario = entorno.get("LOCALAPPDATA", ""), entorno.get("USERPROFILE", "")
    for base in (entorno.get("ProgramFiles", ""), entorno.get("ProgramFiles(x86)", "")):
        if base:
            patrones.append(os.path.join(base, "Python3*", "python.exe"))
    if local:
        patrones.append(os.path.join(local, "Programs", "Python", "Python3*", "python.exe"))
        # Python instalado DESDE la Microsoft Store (el de verdad, no el acceso directo).
        patrones.append(os.path.join(local, "Microsoft", "WindowsApps", "PythonSoftwareFoundation.Python.3*", "python.exe"))
    patrones.append(os.path.join(os.environ.get("SystemDrive", "C:") + os.sep, "Python3*", "python.exe"))
    salida = []
    for patron in patrones:
        salida.extend(sorted(glob.glob(patron), key=_orden_version, reverse=True))
    if usuario:
        for nombre in ("anaconda3", "miniconda3", "Anaconda3", "Miniconda3"):
            salida.append(os.path.join(usuario, nombre, "python.exe"))
    return salida


def candidatos(carpeta: str | Path | None = None, path: str | None = None, entorno=None) -> list[list[str]]:
    """Todos los intérpretes posibles, del más apropiado al menos (sin probarlos)."""
    entorno = os.environ if entorno is None else entorno
    salida: list[list[str]] = []
    vistos: set[str] = set()

    def agregar(argv):
        clave = os.path.normcase(os.path.abspath(argv[0])) + "|" + " ".join(argv[1:])
        if clave not in vistos:
            vistos.add(clave)
            salida.append(list(argv))

    if carpeta:
        base = Path(carpeta)
        for directorio in [base, *base.parents][:5]:
            for nombre in (".venv", "venv", "env", ".env"):
                for partes in (("Scripts", "python.exe"), ("bin", "python")):
                    exe = directorio.joinpath(nombre, *partes)
                    if exe.is_file():
                        agregar([str(exe)])
    for variable in ("VIRTUAL_ENV", "CONDA_PREFIX"):
        if entorno.get(variable):
            for partes in (("Scripts", "python.exe"), ("python.exe",), ("bin", "python")):
                exe = Path(entorno[variable]).joinpath(*partes)
                if exe.is_file():
                    agregar([str(exe)])
                    break
    nombres = ("python.exe", "python3.exe") if os.name == "nt" else ("python3", "python")
    for directorio in (path if path is not None else entorno.get("PATH", "")).split(os.pathsep):
        for nombre in nombres:
            exe = Path(directorio) / nombre if directorio else None
            if exe is not None and exe.is_file():
                agregar([str(exe)])
    if path is None:
        lanzador = shutil.which("py")
        if lanzador:
            agregar([lanzador, "-3"])
        for exe in _registro() + _carpetas_habituales(entorno):
            if os.path.isfile(exe):
                agregar([exe])
        if not getattr(sys, "frozen", False):
            agregar([sys.executable])
    return salida


def version_de(argv: list[str]) -> str | None:
    """La versión si ese Python ARRANCA de verdad (3.8 o más), o `None`."""
    clave = "\0".join(argv)
    if clave in _VERSIONES:
        return _VERSIONES[clave]
    version = None
    try:
        r = subprocess.run(argv + ["-c", "import sys; print('%d.%d.%d' % sys.version_info[:3])"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15,
                           creationflags=_SIN_VENTANA)
        texto = r.stdout.strip()
        if r.returncode == 0 and re.fullmatch(r"\d+\.\d+\.\d+", texto) and _orden_version(texto) >= (3, 8):
            version = texto
    except (OSError, subprocess.SubprocessError):
        pass
    _VERSIONES[clave] = version
    return version


# ── qué librerías usa el archivo ────────────────────────────────────────────
def modulos_de(fuente: str) -> list[str]:
    """Los módulos de primer nivel que importa el código (sin relativos)."""
    try:
        arbol = ast.parse(fuente)
    except (SyntaxError, ValueError):
        return []
    salida: list[str] = []
    for nodo in ast.walk(arbol):
        nombres = []
        if isinstance(nodo, ast.Import):
            nombres = [alias.name for alias in nodo.names]
        elif isinstance(nodo, ast.ImportFrom) and not nodo.level and nodo.module:
            nombres = [nodo.module]
        for nombre in nombres:
            primero = nombre.split(".")[0]
            if primero and primero not in salida:
                salida.append(primero)
    return salida


def terceros(archivo: str | Path, raiz: str | Path | None = None) -> list[str]:
    """Los módulos del archivo que no son de Python ni del proyecto."""
    ruta = Path(archivo)
    try:
        fuente = ruta.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    estandar = set(getattr(sys, "stdlib_module_names", ())) | set(sys.builtin_module_names) | {"__future__"}
    carpetas = [ruta.parent] + ([Path(raiz)] if raiz else [])
    salida = []
    for modulo in modulos_de(fuente):
        if modulo in estandar:
            continue
        if any((c / (modulo + ".py")).is_file() or (c / modulo).is_dir() for c in carpetas):
            continue
        salida.append(modulo)
    return salida


def faltan(argv: list[str], modulos: list[str]) -> list[str]:
    """Los módulos que ese Python no encuentra."""
    pendientes = [m for m in modulos if not _TIENE.get(("\0".join(argv), m))]
    if not pendientes:
        return []
    codigo = ("import importlib.util, json, sys\n"
              "print(json.dumps([m for m in sys.argv[1:] if importlib.util.find_spec(m) is None]))")
    try:
        r = subprocess.run(argv + ["-c", codigo] + pendientes, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=30, creationflags=_SIN_VENTANA)
        ausentes = json.loads(r.stdout.strip().splitlines()[-1]) if r.returncode == 0 else list(pendientes)
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        ausentes = list(pendientes)
    for modulo in pendientes:
        if modulo not in ausentes:
            _TIENE[("\0".join(argv), modulo)] = True
    return [m for m in modulos if m in ausentes]


def elegir_python(archivo: str | Path, raiz: str | Path | None = None, lista=None) -> dict:
    """{argv, version, faltan, paquetes}: el primer Python que arranca y tiene lo
    que importa el archivo; si ninguno lo tiene todo, el que menos le falte.
    Vacío si no hay ningún Python que arranque."""
    modulos = terceros(archivo, raiz)
    mejor = None
    for argv in (lista if lista is not None else candidatos(Path(archivo).parent)):
        version = version_de(argv)
        if version is None:
            continue
        ausentes = faltan(argv, modulos) if modulos else []
        if not ausentes:
            return {"argv": argv, "version": version, "faltan": [], "paquetes": []}
        if mejor is None or len(ausentes) < len(mejor["faltan"]):
            mejor = {"argv": argv, "version": version, "faltan": ausentes,
                     "paquetes": sorted({paquete_de(m) for m in ausentes})}
    return mejor or {}


def buscar_python(carpeta: str | Path | None = None, path: str | None = None) -> list[str] | None:
    """El primer Python que arranca (sin mirar librerías)."""
    for argv in candidatos(carpeta, path):
        if version_de(argv):
            return argv
    return None


# ── el objeto de QML ────────────────────────────────────────────────────────
@QmlElement
class Depuracion(QObject):
    """El otro extremo de `chimera_depurar.py` (ver arriba)."""

    cambio = Signal()
    pausado = Signal()
    terminado = Signal()
    #: Listo para lanzar: {argv, cwd, version}.
    preparado = Signal("QVariantMap")
    #: No se puede ejecutar (sin Python, sin archivo…): el porqué.
    fallo = Signal(str)
    #: Faltan librerías: `faltan` y `paquetes` dicen cuáles.
    faltanLibrerias = Signal()
    _eleccion = Signal("QVariantMap")

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._servidor = QTcpServer(self)
        self._servidor.newConnection.connect(self._nueva_conexion)
        self._eleccion.connect(self._al_elegir)
        self._cliente = None
        self._pendiente = b""
        self._token = ""
        self._puntos: dict = {}
        self._estado = ""
        self._datos: dict = {}
        self._resultado: dict = {}
        self._archivo = ""
        self._raiz = ""
        self._modo = ""
        self._version = ""
        self._interprete: list[str] = []
        self._faltan: list[str] = []
        self._paquetes: list[str] = []
        self._trazado = False

    # ── lo que ve QML ───────────────────────────────────────────────────────
    def _get(self, clave, defecto):
        return self._datos.get(clave, defecto)

    estado = Property(str, lambda self: self._estado, notify=cambio)
    archivo = Property(str, lambda self: self._archivo, notify=cambio)
    modo = Property(str, lambda self: self._modo, notify=cambio)
    version = Property(str, lambda self: self._version, notify=cambio)
    interprete = Property(str, lambda self: self._interprete[0] if self._interprete else "", notify=cambio)
    faltan = Property("QVariantList", lambda self: self._faltan, notify=cambio)
    paquetes = Property("QVariantList", lambda self: self._paquetes, notify=cambio)
    trazado = Property(bool, lambda self: self._trazado, notify=cambio)
    linea = Property(int, lambda self: int(self._get("linea", 0) or 0), notify=cambio)
    motivo = Property(str, lambda self: self._get("motivo", ""), notify=cambio)
    archivoPausa = Property(str, lambda self: self._get("archivo", ""), notify=cambio)
    funcion = Property(str, lambda self: self._get("funcion", ""), notify=cambio)
    variables = Property("QVariantList", lambda self: self._get("variables", []), notify=cambio)
    pila = Property("QVariantList", lambda self: self._get("pila", []), notify=cambio)
    error = Property("QVariantMap", lambda self: self._get("error", None) or {}, notify=cambio)
    resultado = Property("QVariantMap", lambda self: self._resultado, notify=cambio)

    def _poner(self, estado: str, datos: dict | None = None) -> None:
        self._estado = estado
        if datos is not None:
            self._datos = datos
        self.cambio.emit()

    # ── arrancar ────────────────────────────────────────────────────────────
    @Slot(str, str, str)
    def ejecutar(self, archivo: str, modo: str, raiz: str) -> None:
        """Busca el Python (en un hilo: probar intérpretes lleva un momento) y
        avisa con `preparado`, `faltanLibrerias` o `fallo`."""
        ruta = Path(archivo)
        if not ruta.is_file():
            self.fallo.emit("Guarda el archivo antes de ejecutarlo.")
            return
        if not RUNNER.is_file():
            self.fallo.emit("Falta el ejecutor de Chimera; reinstala el programa.")
            return
        self._cerrar_cliente()
        self._archivo = ruta.as_posix()
        self._raiz = raiz or ruta.parent.as_posix()
        self._modo = modo if modo in MODOS else "depurar"
        self._resultado = {}
        self._faltan, self._paquetes = [], []
        self._trazado = False
        self._poner("preparando", {})

        def trabajo() -> None:
            try:
                eleccion = elegir_python(ruta, self._raiz)
            except Exception as error:  # noqa: BLE001 — un fallo buscando Python no tumba CODE
                eleccion = {"error": str(error)}
            try:
                self._eleccion.emit(eleccion)
            except RuntimeError:
                pass

        threading.Thread(target=trabajo, name="elegir-python", daemon=True).start()

    @Slot("QVariantMap")
    def _al_elegir(self, eleccion: dict) -> None:
        if self._estado != "preparando":
            return                                     # se detuvo mientras se buscaba
        if not eleccion.get("argv"):
            self._poner("", {})
            self.fallo.emit("No encuentro ningún Python que funcione. Instálalo desde python.org y vuelve a "
                            "pulsar F5." + (" (" + eleccion["error"] + ")" if eleccion.get("error") else ""))
            return
        self._interprete = list(eleccion["argv"])
        self._version = eleccion.get("version", "")
        if eleccion.get("faltan"):
            self._faltan = list(eleccion["faltan"])
            self._paquetes = list(eleccion["paquetes"])
            self._poner("faltan", {})
            self.faltanLibrerias.emit()
            return
        self._lanzar()

    @Slot()
    def ejecutarIgual(self) -> None:
        """Ejecutar aunque falten librerías (el error lo explicará)."""
        if self._estado == "faltan" and self._interprete:
            self._faltan, self._paquetes = [], []
            self._lanzar()

    @Slot(result="QVariantMap")
    def ordenInstalar(self) -> dict:
        """{argv, cwd, texto}: `python -m pip install …` con el MISMO Python."""
        if not self._interprete or not self._paquetes:
            return {}
        argv = self._interprete + ["-m", "pip", "install"] + self._paquetes
        return {"argv": argv, "cwd": Path(self._archivo).parent.as_posix(),
                "texto": "pip install " + " ".join(self._paquetes)}

    def _lanzar(self) -> None:
        if not self._servidor.isListening() and not self._servidor.listen(QHostAddress.SpecialAddress.LocalHost, 0):
            self._poner("", {})
            self.fallo.emit("No se pudo preparar la depuración: " + self._servidor.errorString())
            return
        self._token = secrets.token_hex(8)
        self._poner("corriendo", {})
        argv = self._interprete + ["-u", "-X", "utf8", str(RUNNER), "--puerto", str(self._servidor.serverPort()),
                                   "--token", self._token, "--modo", self._modo, "--raiz", self._raiz, self._archivo]
        self.preparado.emit({"argv": argv, "cwd": Path(self._archivo).parent.as_posix(), "version": self._version})

    @Slot("QVariantMap")
    def ponerPuntos(self, puntos) -> None:
        """{archivo: [líneas]}: los de ahora, también con el programa en marcha."""
        self._puntos = {str(k): [int(n) for n in v] for k, v in dict(puntos).items() if v}
        self._enviar({"c": "puntos", "puntos": self._puntos})

    @Slot(str)
    def orden(self, orden: str) -> None:
        """seguir · sobre · entrar · salir · pausar · parar."""
        if self._cliente is None:
            return
        self._enviar({"c": orden})
        if orden in ("seguir", "sobre", "entrar", "salir") and self._estado == "pausa":
            self._poner("corriendo")

    @Slot(int)
    def procesoTerminado(self, codigo: int) -> None:
        """La terminal avisa de que el proceso acabó. Su «fin» (con el error)
        puede venir aún por el socket: se le da un momento antes de concluir
        que se mató o se cayó."""
        if self._estado in ("corriendo", "pausa"):
            if self._cliente is not None:
                QTimer.singleShot(600, lambda: self._concluir(codigo))
            else:
                self._concluir(codigo)
        elif self._estado in ("preparando", "faltan"):
            self._poner("", {})

    def _concluir(self, codigo: int) -> None:
        try:
            if self._cliente is not None and self._cliente.bytesAvailable():
                self._leer(self._cliente)
            if self._estado in ("corriendo", "pausa"):
                self._resultado = {"codigo": codigo, "segundos": 0, "error": None, "detenido": True}
                self._cerrar_cliente()
                self._poner("terminado", {})
                self.terminado.emit()
        except RuntimeError:
            pass                                       # la ventana ya se cerró

    @Slot()
    def olvidar(self) -> None:
        self._cerrar_cliente()
        self._resultado = {}
        self._faltan, self._paquetes = [], []
        self._poner("", {})

    # ── el socket ───────────────────────────────────────────────────────────
    @Slot()
    def _nueva_conexion(self) -> None:
        while self._servidor.hasPendingConnections():
            socket = self._servidor.nextPendingConnection()
            socket.readyRead.connect(lambda s=socket: self._leer(s))
            socket.disconnected.connect(lambda s=socket: self._desconectado(s))

    def _leer(self, socket) -> None:
        if socket is not self._cliente and self._cliente is not None and socket.property("aceptado"):
            return
        datos = bytes(socket.readAll().data())
        buffer = (self._pendiente if socket is self._cliente else b"") + datos
        *lineas, resto = buffer.split(b"\n")
        for crudo in lineas:
            try:
                mensaje = json.loads(crudo.decode("utf-8"))
            except ValueError:
                continue
            if not self._atender(socket, mensaje):
                socket.abort()
                return
        if socket is self._cliente:
            self._pendiente = resto

    def _atender(self, socket, mensaje: dict) -> bool:
        tipo = mensaje.get("t")
        if socket is not self._cliente:
            if tipo != "hola" or mensaje.get("token") != self._token or not self._token:
                return False
            self._cerrar_cliente()
            self._cliente = socket
            socket.setProperty("aceptado", True)
            self._pendiente = b""
            self._enviar({"c": "inicio", "puntos": self._puntos})
            return True
        if tipo == "arranque":
            self._trazado = bool(mensaje.get("trazado"))
            self.cambio.emit()
        elif tipo == "pausa":
            self._poner("pausa", mensaje)
            self.pausado.emit()
        elif tipo == "fin":
            self._resultado = {"codigo": mensaje.get("codigo", 0), "segundos": mensaje.get("segundos", 0),
                               "error": mensaje.get("error"), "detenido": mensaje.get("codigo") == 130}
            error = mensaje.get("error") or None
            # Tras la pausa del error, sus variables siguen a la vista.
            anterior = self._datos if self._datos.get("motivo") == "error" else {}
            self._poner("terminado", {"error": error, "linea": (error or {}).get("linea", 0),
                                      "archivo": (error or {}).get("archivo", ""),
                                      "variables": anterior.get("variables", []), "pila": anterior.get("pila", [])})
            self.terminado.emit()
            QTimer.singleShot(0, self._soltar_cliente)     # el ejecutor espera este cierre para salir
        return True

    def _desconectado(self, socket) -> None:
        # Al cerrar la ventana el socket avisa cuando este objeto ya no existe.
        try:
            if socket is self._cliente:
                self._cliente = None
                # El proceso murió sin decir «fin» (se cerró su pestaña, se cayó).
                if self._estado in ("corriendo", "pausa"):
                    self._resultado = {"codigo": -1, "segundos": 0, "error": None, "detenido": True}
                    self._poner("terminado", {})
                    self.terminado.emit()
            socket.deleteLater()
        except RuntimeError:
            pass

    def _enviar(self, mensaje: dict) -> None:
        if self._cliente is not None:
            self._cliente.write((json.dumps(mensaje, ensure_ascii=False) + "\n").encode("utf-8"))
            self._cliente.flush()

    def _soltar_cliente(self) -> None:
        cliente, self._cliente = self._cliente, None
        if cliente is not None:
            try:
                cliente.disconnectFromHost()
            except RuntimeError:
                pass

    def _cerrar_cliente(self) -> None:
        cliente, self._cliente = self._cliente, None
        if cliente is not None:
            cliente.abort()
