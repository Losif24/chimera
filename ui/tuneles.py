"""
tuneles.py — compartir un puerto de este equipo con Microsoft Dev Tunnels (los «Puertos» de VS Code).

`Tuneles` lanza `devtunnel`, la CLI de Microsoft (si no está, se baja a la carpeta de datos de
Chimera y se comprueba su firma), y la deja trabajar en segundo plano; QML sólo ve el estado.
Se entra con GitHub, y «quien tenga acceso al repositorio» usa el GitHub del proyecto.

Lo compartido es temporal: acaba al detenerlo, al cerrar CODE y, si CODE se cae, lo mata un Job
de Windows (un puerto abierto a internet no puede quedarse sin que nadie lo vea).
"""
from __future__ import annotations

import ctypes
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

from PySide6.QtCore import Property, QCoreApplication, QObject, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtQml import QmlElement

from ..core.store import registry
from . import tuneles_cli as cli

QML_IMPORT_NAME = "chimera"
QML_IMPORT_MAJOR_VERSION = 1

_SIN_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0)
#: Las últimas líneas de cada túnel que se guardan: con ellas se explica por qué se cayó.
_REGISTRO = 12


# ── la CLI: dónde está y cómo se baja ───────────────────────────────────────
def carpeta_cli() -> Path:
    return registry.HOME / "herramientas"


def _en_el_path(nombre: str) -> str:
    """Primer `nombre` exacto en las carpetas del PATH. `shutil.which` prueba cada extensión del
    sistema en cada carpeta: ~30 ms medidos aquí contra ~3 ms, y se llama desde el hilo de la ventana."""
    for carpeta in os.environ.get("PATH", "").split(os.pathsep):
        candidato = os.path.join(carpeta.strip('"'), nombre) if carpeta.strip() else ""
        if candidato and os.path.isfile(candidato):
            return candidato
    return ""


def ruta_cli() -> str:
    """La CLI que ya tenga el usuario en el PATH o la que bajó Chimera ('' si ninguna)."""
    nombre = "devtunnel.exe" if sys.platform == "win32" else "devtunnel"
    propia = carpeta_cli() / nombre
    return _en_el_path(nombre) or (str(propia) if propia.is_file() else "")


def _firmada_por_microsoft(ruta: Path) -> bool:
    """¿Es un ejecutable con firma válida de Microsoft? (Authenticode, con PowerShell)."""
    guion = ("$s = Get-AuthenticodeSignature -LiteralPath $env:CHIMERA_EXE; "
             "if ($s.Status -eq 'Valid' -and $s.SignerCertificate.Subject -match 'O=Microsoft Corporation') "
             "{ 'FIRMA_OK' } else { 'FIRMA_MAL ' + $s.Status }")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", guion], capture_output=True,
                           text=True, timeout=90, creationflags=_SIN_VENTANA, env={**os.environ, "CHIMERA_EXE": str(ruta)})
    except (OSError, subprocess.TimeoutExpired):
        return False
    return "FIRMA_OK" in r.stdout


def bajar_cli(destino: Path, avance=None, url: str = cli.URL_DESCARGA) -> None:
    """Baja la CLI de Microsoft a `destino`. Si no es un ejecutable de Windows con firma de Microsoft
    se borra y falla: no se deja correr nada que no lo sea."""
    if sys.platform != "win32":
        raise OSError("Dev Tunnels sólo se instala desde Chimera en Windows.")
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_name("devtunnel.descarga.exe")      # termina en .exe: Authenticode lo mira por la extensión
    peticion = urllib.request.Request(url, headers={"User-Agent": "Chimera"})
    try:
        with urllib.request.urlopen(peticion, timeout=30) as r, open(parcial, "wb") as f:
            total, hecho, ultimo = int(r.headers.get("Content-Length") or 0), 0, -1
            while True:
                trozo = r.read(256 * 1024)
                if not trozo:
                    break
                f.write(trozo)
                hecho += len(trozo)
                if avance and total and hecho * 100 // total != ultimo:
                    ultimo = hecho * 100 // total
                    avance(ultimo)
        with open(parcial, "rb") as f:
            cabecera = f.read(2)
        if parcial.stat().st_size < 5_000_000 or cabecera != b"MZ":
            raise OSError("Lo descargado no es la CLI de Dev Tunnels.")
        if not _firmada_por_microsoft(parcial):
            raise OSError("Lo descargado no tiene una firma válida de Microsoft.")
        os.replace(parcial, destino)
    finally:
        parcial.unlink(missing_ok=True)


# ── procesos ────────────────────────────────────────────────────────────────
class _Trabajo:
    """Un Job de Windows que mata a sus procesos cuando CODE termina, aunque sea por una caída."""

    def __init__(self) -> None:
        self._k32 = None
        self._job = None

    def _crear(self) -> None:
        from ctypes import wintypes

        class Basica(ctypes.Structure):
            _fields_ = [("TiempoPorProceso", ctypes.c_int64), ("TiempoDelJob", ctypes.c_int64),
                        ("LimitFlags", wintypes.DWORD), ("MemMin", ctypes.c_size_t), ("MemMax", ctypes.c_size_t),
                        ("ProcesosMax", wintypes.DWORD), ("Afinidad", ctypes.c_size_t),
                        ("Prioridad", wintypes.DWORD), ("Planificacion", wintypes.DWORD)]

        class Extendida(ctypes.Structure):
            _fields_ = [("Basica", Basica), ("Io", ctypes.c_uint64 * 6), ("MemProceso", ctypes.c_size_t),
                        ("MemJob", ctypes.c_size_t), ("PicoProceso", ctypes.c_size_t), ("PicoJob", ctypes.c_size_t)]

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateJobObjectW.restype = wintypes.HANDLE
        k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        job = k32.CreateJobObjectW(None, None)
        info = Extendida()
        info.Basica.LimitFlags = 0x2000                       # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
        self._k32, self._job = k32, job

    def adoptar(self, proceso) -> None:
        if sys.platform != "win32":
            return
        try:
            from ctypes import wintypes
            if self._job is None:
                self._crear()
            self._k32.AssignProcessToJobObject(self._job, wintypes.HANDLE(int(proceso._handle)))
        except (OSError, AttributeError, ValueError):
            pass                                              # sin Job sigue funcionando; sólo falta la red de seguridad


_TRABAJO = _Trabajo()


def _lanzar(argv: list[str]) -> subprocess.Popen:
    """Lanza la CLI sin ventana, con lo que imprime (errores incluidos) en una tubería."""
    proceso = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, encoding="utf-8", errors="replace", bufsize=1, creationflags=_SIN_VENTANA)
    _TRABAJO.adoptar(proceso)
    return proceso


def _correr(argv: list[str], espera: float = 20.0) -> str:
    """Una orden corta de la CLI: lo que imprime, o '' si no pudo (sin ella, sin red, tardó)."""
    try:
        r = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=espera, stdin=subprocess.DEVNULL, creationflags=_SIN_VENTANA)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return (r.stdout or "") + (r.stderr or "")


def _borrar_tunel(exe: str, id_tunel: str) -> None:
    """Borra el túnel del servicio (matar la CLI de golpe no siempre lo deja hecho)."""
    if exe and id_tunel:
        _correr([exe, *cli.argumentos_borrar(id_tunel)], 25.0)


def _escucha(puerto: int) -> bool:
    """¿Contesta algo en `localhost:puerto`? Prueba IPv4 e IPv6: Vite y Node suelen abrir sólo `::1`."""
    try:
        with socket.create_connection(("localhost", puerto), timeout=0.4):
            return True
    except OSError:
        return False


# ── el objeto de QML ────────────────────────────────────────────────────────
@QmlElement
class Tuneles(QObject):
    """Los puertos compartidos de una ventana de CODE (ver `PuertosPanel.qml`)."""

    cambiado = Signal()
    #: Algo que escuchaba en este puerto lo dijo en la terminal y de verdad contesta.
    escuchando = Signal(int, str)
    #: Resultado de `sondear`: el puerto contesta o ya no.
    sondeado = Signal(int, bool)
    _evento = Signal(int, str, str)
    _sonda = Signal(int, bool, str)

    #: Cuántas veces (cada 0,5 s) se mira si un puerto anunciado ya contesta: Django lo anuncia antes de abrirlo.
    INTENTOS_PUERTO = 12

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._cli = ruta_cli()
        self._instalando = False
        self._progreso = 0
        self._sesion = "desconocida"                  # desconocida · cerrada · entrando · abierta
        self._usuario = ""
        self._proveedor = ""
        self._codigo = ""
        self._url_login = ""
        self._registro_login: list[str] = []
        self._login = None
        self._login_cancelado = False
        self._carpeta = ""
        self._repo = ""
        self._mensaje = ""
        self._tuneles: dict[int, dict] = {}
        self._procesos: dict[int, subprocess.Popen] = {}
        self._siguiente = 1
        self._vigilados: set[int] = set()
        self._evento.connect(self._al_evento)
        self._sonda.connect(self._al_sonda)
        aplicacion = QCoreApplication.instance()
        if aplicacion is not None:
            aplicacion.aboutToQuit.connect(self._al_salir)

    # ── lo que ve QML ───────────────────────────────────────────────────────
    def _tuneles_qml(self) -> list:
        return [dict(e, clave=c) for c, e in sorted(self._tuneles.items())]

    def _poner_carpeta(self, carpeta: str) -> None:
        if carpeta != self._carpeta:
            self._carpeta = carpeta
            self._repo = cli.repo_de_carpeta(carpeta)
            self.cambiado.emit()

    cliLista = Property(bool, lambda self: bool(self._cli), notify=cambiado)
    instalando = Property(bool, lambda self: self._instalando, notify=cambiado)
    progreso = Property(int, lambda self: self._progreso, notify=cambiado)
    sesion = Property(str, lambda self: self._sesion, notify=cambiado)
    usuario = Property(str, lambda self: self._usuario, notify=cambiado)
    proveedor = Property(str, lambda self: self._proveedor, notify=cambiado)
    codigoLogin = Property(str, lambda self: self._codigo, notify=cambiado)
    urlLogin = Property(str, lambda self: self._url_login, notify=cambiado)
    registroLogin = Property("QVariantList", lambda self: list(self._registro_login), notify=cambiado)
    #: La carpeta del proyecto: de su `.git/config` sale el repositorio de GitHub.
    carpeta = Property(str, lambda self: self._carpeta, _poner_carpeta, notify=cambiado)
    repo = Property(str, lambda self: self._repo, notify=cambiado)
    mensaje = Property(str, lambda self: self._mensaje, notify=cambiado)
    lista = Property("QVariantList", _tuneles_qml, notify=cambiado)
    #: Cuántos puertos se están abriendo o ya están compartidos (el contador de la pestaña PUERTOS).
    activos = Property(int, lambda self: sum(e["estado"] in ("iniciando", "activo") for e in self._tuneles.values()),
                       notify=cambiado)

    def _decir(self, texto: str) -> None:
        self._mensaje = texto
        self.cambiado.emit()

    @Slot()
    def olvidarMensaje(self) -> None:
        if self._mensaje:
            self._decir("")

    def _enviar(self, clave: int, tipo: str, texto: str = "") -> None:
        try:
            self._evento.emit(clave, tipo, texto)
        except RuntimeError:
            pass                                      # se destruyó el objeto: se cerró la ventana

    # ── la CLI y la sesión ──────────────────────────────────────────────────
    @Slot()
    def refrescar(self) -> None:
        """Mira si está la CLI y si hay sesión abierta (en un hilo: lanzar la CLI tarda un momento)."""
        self._cli = ruta_cli()
        self.cambiado.emit()
        if self._cli and self._login is None:
            threading.Thread(target=self._mirar_sesion, args=(self._cli,), name="tunel-sesion", daemon=True).start()

    def _mirar_sesion(self, exe: str) -> None:
        salida = _correr([exe, *cli.argumentos_sesion()], 20.0)
        self._enviar(0, "sesion" if salida else "sesion_nada", salida)

    @Slot()
    def instalar(self) -> None:
        if self._instalando:
            return
        self._instalando, self._progreso, self._mensaje = True, 0, ""
        self.cambiado.emit()
        threading.Thread(target=self._bajar, name="tunel-bajar", daemon=True).start()

    def _bajar(self) -> None:
        try:
            bajar_cli(carpeta_cli() / "devtunnel.exe", lambda n: self._enviar(0, "progreso", str(n)))
        except Exception as error:  # noqa: BLE001 — sin red, sin sitio, firma mala…: se le cuenta al usuario
            self._enviar(0, "instalacion_fallo", str(error))
        else:
            self._enviar(0, "instalada")

    @Slot()
    def iniciarSesion(self) -> None:
        """Entra con GitHub: la CLI da un código y una página; aquí se abre la página y se copia el código."""
        if not self._cli:
            self._decir("Primero hay que instalar Dev Tunnels.")
            return
        if self._login is not None:
            return
        try:
            proceso = _lanzar([self._cli, *cli.argumentos_login()])
        except OSError as error:
            self._decir(f"No se pudo abrir Dev Tunnels: {error}")
            return
        self._login, self._login_cancelado = proceso, False
        self._sesion, self._codigo, self._url_login, self._mensaje = "entrando", "", "", ""
        self._registro_login = []
        threading.Thread(target=self._leer, args=(0, proceso), name="tunel-login", daemon=True).start()
        self.cambiado.emit()

    @Slot()
    def cancelarSesion(self) -> None:
        if self._login is not None:
            self._login_cancelado = True
            self._matar(self._login)

    @Slot()
    def cerrarSesion(self) -> None:
        if not self._cli:
            return
        self.detenerTodo()

        def trabajo(exe: str) -> None:
            _correr([exe, *cli.argumentos_salir()], 20.0)
            self._mirar_sesion(exe)

        threading.Thread(target=trabajo, args=(self._cli,), name="tunel-salir", daemon=True).start()

    # ── compartir ───────────────────────────────────────────────────────────
    @Slot(int, str)
    def compartir(self, puerto: int, visibilidad: str) -> None:
        """Saca `puerto` a internet. `visibilidad`: «privado» (sólo yo), «repo» (quien tenga acceso al
        repositorio de GitHub del proyecto) o «publico» (cualquiera con el enlace)."""
        if not self._cli:
            self._decir("Primero hay que instalar Dev Tunnels.")
            return
        if self._sesion != "abierta":
            self._decir("Entra primero con tu cuenta de GitHub.")
            return
        if visibilidad == "repo":
            if not self._repo:
                self._decir("Este proyecto no tiene un remoto de GitHub: elige otra opción.")
                return
            if self._proveedor and self._proveedor.lower() != "github":
                self._decir("Para compartir con quien tenga acceso al repositorio hay que entrar con GitHub.")
                return
        for clave, entrada in list(self._tuneles.items()):
            if entrada["puerto"] == puerto and entrada["estado"] != "deteniendo":
                if entrada["visibilidad"] == visibilidad and entrada["estado"] in ("iniciando", "activo"):
                    return
                self.detener(clave)                   # otra visibilidad = otro túnel, con otro enlace
        descripcion = f"Chimera · {self._repo}" if self._repo else "Chimera"
        try:
            argv = [self._cli, *cli.argumentos_host(puerto, visibilidad, self._repo, descripcion)]
            proceso = _lanzar(argv)
        except ValueError as error:
            self._decir(str(error))
            return
        except OSError as error:
            self._decir(f"No se pudo abrir Dev Tunnels: {error}")
            return
        clave = self._siguiente
        self._siguiente += 1
        self._procesos[clave] = proceso
        self._tuneles[clave] = {"puerto": int(puerto), "visibilidad": visibilidad, "estado": "iniciando", "url": "",
                                "id": "", "error": "", "registro": [], "repo": self._repo if visibilidad == "repo" else ""}
        self._mensaje = ""
        threading.Thread(target=self._leer, args=(clave, proceso), name=f"tunel-{clave}", daemon=True).start()
        threading.Thread(target=self._mirar_si_escucha, args=(clave, int(puerto)), name="tunel-escucha", daemon=True).start()
        self.cambiado.emit()

    def _mirar_si_escucha(self, clave: int, puerto: int) -> None:
        """Compartir un puerto vacío no falla, pero el enlace daría error: se avisa (en un hilo: conectar tarda)."""
        if not _escucha(puerto):
            self._enviar(clave, "vacio")

    def _leer(self, clave: int, proceso) -> None:
        """Pasa a la ventana cada línea que imprime la CLI y, al acabar, su código de salida."""
        try:
            for linea in proceso.stdout:
                self._enviar(clave, "linea", linea.rstrip("\r\n"))
        except (ValueError, OSError):
            pass                                      # la tubería se cerró al matar el proceso
        try:
            codigo = proceso.wait()
        except OSError:
            codigo = -1
        self._enviar(clave, "fin", str(codigo))

    @staticmethod
    def _matar(proceso) -> None:
        try:
            proceso.kill()
        except OSError:
            pass

    @Slot(int)
    def detener(self, clave: int) -> None:
        """Deja de compartir: mata la CLI y borra el túnel del servicio (en un hilo)."""
        entrada = self._tuneles.get(clave)
        if entrada is None or entrada["estado"] == "deteniendo":
            return
        entrada["estado"] = "deteniendo"
        proceso = self._procesos.pop(clave, None)
        self.cambiado.emit()

        def trabajo(exe: str, id_tunel: str) -> None:
            if proceso is not None:
                self._matar(proceso)
            _borrar_tunel(exe, id_tunel)
            self._enviar(clave, "quitado")

        threading.Thread(target=trabajo, args=(self._cli, entrada["id"]), name=f"tunel-parar-{clave}", daemon=True).start()

    @Slot()
    def detenerTodo(self) -> None:
        for clave in list(self._tuneles):
            self.detener(clave)

    @Slot()
    def _al_salir(self) -> None:
        """CODE se cierra: se mata lo que se comparte ya, y el borrado en el servicio sigue solo (aparte)."""
        for clave, proceso in list(self._procesos.items()):
            self._matar(proceso)
            id_tunel = self._tuneles.get(clave, {}).get("id", "")
            if self._cli and id_tunel:
                try:
                    subprocess.Popen([self._cli, *cli.argumentos_borrar(id_tunel)], stdin=subprocess.DEVNULL,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     creationflags=_SIN_VENTANA | getattr(subprocess, "DETACHED_PROCESS", 0))
                except OSError:
                    pass
        self._procesos.clear()
        if self._login is not None:
            self._matar(self._login)

    # ── lo que llega de los hilos ───────────────────────────────────────────
    @Slot(int, str, str)
    def _al_evento(self, clave: int, tipo: str, texto: str) -> None:
        if clave == 0:
            self._evento_general(tipo, texto)
        else:
            self._evento_tunel(clave, tipo, texto)
        self.cambiado.emit()

    def _evento_general(self, tipo: str, texto: str) -> None:
        if tipo == "progreso":
            self._progreso = int(texto or 0)
        elif tipo == "instalada":
            self._instalando = False
            self.refrescar()
        elif tipo == "instalacion_fallo":
            self._instalando = False
            self._mensaje = f"No se pudo instalar Dev Tunnels: {texto}"
        elif tipo == "sesion":
            datos = cli.sesion_de(texto)
            self._sesion = "abierta" if datos["abierta"] else "cerrada"
            self._usuario, self._proveedor = datos["usuario"], datos["proveedor"]
        elif tipo == "sesion_nada":
            if self._sesion == "desconocida":
                self._mensaje = "No se pudo comprobar la sesión de Dev Tunnels."
        elif self._login is not None and tipo == "linea":
            self._linea_de_login(texto)
        elif tipo == "fin":
            self._fin_de_login(int(texto or -1))

    def _linea_de_login(self, linea: str) -> None:
        limpia = cli.sin_color(linea).strip()
        if limpia:
            self._registro_login = (self._registro_login + [limpia])[-6:]
        datos = cli.datos_de_login(limpia)
        nuevo = "codigo" in datos and datos["codigo"] != self._codigo
        self._url_login = datos.get("url", self._url_login)
        self._codigo = datos.get("codigo", self._codigo)
        if nuevo:
            QGuiApplication.clipboard().setText(self._codigo)
            if self._url_login:
                QDesktopServices.openUrl(QUrl(self._url_login))

    def _fin_de_login(self, codigo: int) -> None:
        ultima = self._registro_login[-1] if self._registro_login else ""
        self._login = None
        self._codigo, self._url_login = "", ""
        if codigo == 0 and not self._login_cancelado:
            self._sesion = "desconocida"
            self.refrescar()
            return
        self._sesion = "cerrada"
        if not self._login_cancelado:
            self._mensaje = "No se pudo entrar con GitHub." + (f" {ultima}" if ultima else "")

    def _evento_tunel(self, clave: int, tipo: str, texto: str) -> None:
        entrada = self._tuneles.get(clave)
        if entrada is None:
            return
        if tipo == "quitado":
            del self._tuneles[clave]
        elif tipo == "vacio":
            self._mensaje = (f"Aún no hay nada escuchando en el puerto {entrada['puerto']}: "
                             "el enlace funcionará cuando arranques el servidor.")
        elif entrada["estado"] == "deteniendo":
            return                                    # sus últimas líneas y su fin ya no importan
        elif tipo == "linea":
            self._linea_de_tunel(entrada, texto)
        elif tipo == "fin":
            self._procesos.pop(clave, None)
            entrada["estado"] = "error"
            entrada["error"] = self._explicar_caida(entrada, int(texto or -1))
            if "login" in entrada["error"].lower() or "logged in" in entrada["error"].lower():
                self._sesion = "cerrada"

    def _linea_de_tunel(self, entrada: dict, linea: str) -> None:
        limpia = cli.sin_color(linea).strip()
        if limpia:
            entrada["registro"] = (entrada["registro"] + [limpia])[-_REGISTRO:]
        datos = cli.datos_de_host(limpia)
        if datos.get("id"):
            entrada["id"] = datos["id"]
        if datos.get("url"):
            entrada["url"] = datos["url"]
        if datos.get("listo"):
            entrada["estado"] = "activo"
            if not entrada["url"]:
                entrada["url"] = cli.url_publica(entrada["id"], entrada["puerto"])

    @staticmethod
    def _explicar_caida(entrada: dict, codigo: int) -> str:
        """Por qué se cerró la CLI: la última línea que parecía un error, o la última que dijo."""
        registro = entrada["registro"]
        for linea in reversed(registro):
            if cli.datos_de_host(linea).get("error"):
                return linea
        return registro[-1] if registro else f"Dev Tunnels se cerró (código {codigo})."

    # ── los puertos que se ven en la terminal ───────────────────────────────
    @Slot(int, str)
    def vigilar(self, puerto: int, url: str) -> None:
        """Un servidor dijo que escucha en `puerto`: si de verdad contesta, avisa con `escuchando`."""
        if puerto in self._vigilados:
            return
        self._vigilados.add(puerto)
        threading.Thread(target=self._esperar_puerto, args=(puerto, url), name="tunel-puerto", daemon=True).start()

    def _esperar_puerto(self, puerto: int, url: str) -> None:
        activo = False
        for intento in range(self.INTENTOS_PUERTO):
            if _escucha(puerto):
                activo = True
                break
            if intento + 1 < self.INTENTOS_PUERTO:
                time.sleep(0.5)
        try:
            self._sonda.emit(puerto, activo, url)
        except RuntimeError:
            pass

    @Slot("QVariantList")
    def sondear(self, puertos) -> None:
        """Mira si cada puerto sigue contestando; responde con `sondeado` (puerto, contesta)."""
        lista = [int(p) for p in puertos]

        def trabajo() -> None:
            for puerto in lista:
                try:
                    self._sonda.emit(puerto, _escucha(puerto), "")
                except RuntimeError:
                    return

        threading.Thread(target=trabajo, name="tunel-sondear", daemon=True).start()

    @Slot(int, bool, str)
    def _al_sonda(self, puerto: int, activo: bool, url: str) -> None:
        if url:                                       # venía de `vigilar`
            self._vigilados.discard(puerto)
            if activo:
                self.escuchando.emit(puerto, url)
        else:
            self.sondeado.emit(puerto, activo)
