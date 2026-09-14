"""
depuracion.py — CODE corre y depura un archivo de Python.

El programa se ejecuta en una pestaña de la terminal (así `input()` funciona
como en cualquier consola) a través de `resources/depurador/chimera_depurar.py`,
con el Python del usuario. Ese archivo se conecta aquí por un socket local y
cuenta dónde se para, qué valen las variables y cómo terminó; desde aquí se le
manda seguir, avanzar paso a paso o parar.

`buscar_python` elige el intérprete: el entorno virtual de la carpeta si lo hay,
si no el `python` del PATH (saltándose el acceso directo de la Microsoft Store,
que abre la tienda en vez de ejecutar nada) y, por último, el lanzador `py`.
"""
from __future__ import annotations

import json
import os
import secrets
import shutil
import sys
from pathlib import Path

from PySide6.QtCore import Property, QObject, Signal, Slot
from PySide6.QtNetwork import QHostAddress, QTcpServer
from PySide6.QtQml import QmlElement

QML_IMPORT_NAME = "chimera"
QML_IMPORT_MAJOR_VERSION = 1

RUNNER = Path(__file__).resolve().parents[1] / "resources" / "depurador" / "chimera_depurar.py"
MODOS = ("depurar", "paso", "seguido")


def buscar_python(carpeta: str | Path | None = None, path: str | None = None) -> list[str] | None:
    """El intérprete para `carpeta`, como lista de argumentos, o `None`."""
    if carpeta:
        base = Path(carpeta)
        for directorio in [base, *base.parents][:4]:
            for entorno in (".venv", "venv", "env"):
                for partes in (("Scripts", "python.exe"), ("bin", "python")):
                    exe = directorio.joinpath(entorno, *partes)
                    if exe.is_file():
                        return [str(exe)]
    nombres = ("python.exe", "python3.exe") if os.name == "nt" else ("python3", "python")
    for directorio in (path if path is not None else os.environ.get("PATH", "")).split(os.pathsep):
        if not directorio or "windowsapps" in directorio.lower():
            continue
        for nombre in nombres:
            exe = Path(directorio) / nombre
            if exe.is_file():
                return [str(exe)]
    lanzador = shutil.which("py") if path is None else None
    if lanzador:
        return [lanzador, "-3"]
    if not getattr(sys, "frozen", False) and path is None:
        return [sys.executable]
    return None


@QmlElement
class Depuracion(QObject):
    """El otro extremo de `chimera_depurar.py` (ver arriba)."""

    cambio = Signal()
    pausado = Signal()
    terminado = Signal()

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._servidor = QTcpServer(self)
        self._servidor.newConnection.connect(self._nueva_conexion)
        self._cliente = None
        self._pendiente = b""
        self._token = ""
        self._puntos: dict = {}
        self._estado = ""
        self._datos: dict = {}
        self._resultado: dict = {}
        self._archivo = ""
        self._modo = ""

    # ── lo que ve QML ───────────────────────────────────────────────────────
    def _get(self, clave, defecto):
        return self._datos.get(clave, defecto)

    estado = Property(str, lambda self: self._estado, notify=cambio)
    archivo = Property(str, lambda self: self._archivo, notify=cambio)
    modo = Property(str, lambda self: self._modo, notify=cambio)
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
    @Slot(str, str, result="QVariantMap")
    def preparar(self, archivo: str, modo: str) -> dict:
        """La orden para la terminal: {ok, argv, cwd, error}."""
        ruta = Path(archivo)
        if not ruta.is_file():
            return {"ok": False, "error": "Guarda el archivo antes de ejecutarlo."}
        if not RUNNER.is_file():
            return {"ok": False, "error": "Falta el ejecutor de Chimera; reinstala el programa."}
        interprete = buscar_python(ruta.parent)
        if interprete is None:
            return {"ok": False, "error": "No encuentro Python. Instálalo desde python.org marcando «Add python.exe "
                                          "to PATH» y vuelve a abrir CODE."}
        if not self._servidor.isListening() and not self._servidor.listen(QHostAddress.SpecialAddress.LocalHost, 0):
            return {"ok": False, "error": "No se pudo preparar la depuración: " + self._servidor.errorString()}
        self._cerrar_cliente()
        self._token = secrets.token_hex(8)
        self._archivo = ruta.as_posix()
        self._modo = modo if modo in MODOS else "depurar"
        self._resultado = {}
        self._poner("corriendo", {})
        argv = interprete + ["-u", "-X", "utf8", str(RUNNER), "--puerto", str(self._servidor.serverPort()),
                             "--token", self._token, "--modo", self._modo, str(ruta)]
        return {"ok": True, "argv": argv, "cwd": ruta.parent.as_posix(), "error": "",
                "python": interprete[0]}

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
        """La terminal avisa de que el proceso acabó; si no llegó «fin» (se mató
        o se cayó), se da por terminado aquí."""
        if self._estado in ("corriendo", "pausa"):
            self._resultado = {"codigo": codigo, "segundos": 0, "error": None, "detenido": True}
            self._cerrar_cliente()
            self._poner("terminado", {})
            self.terminado.emit()

    @Slot()
    def olvidar(self) -> None:
        self._cerrar_cliente()
        self._resultado = {}
        self._poner("", {})

    # ── el socket ───────────────────────────────────────────────────────────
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
        if tipo == "pausa":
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
        return True

    def _desconectado(self, socket) -> None:
        if socket is self._cliente:
            self._cliente = None
            # El proceso murió sin decir «fin» (se cerró su pestaña, se cayó).
            if self._estado in ("corriendo", "pausa"):
                self._resultado = {"codigo": -1, "segundos": 0, "error": None, "detenido": True}
                self._poner("terminado", {})
                self.terminado.emit()
        try:
            socket.deleteLater()
        except RuntimeError:
            pass                      # abortado y ya borrado (cierre de la ventana)

    def _enviar(self, mensaje: dict) -> None:
        if self._cliente is not None:
            self._cliente.write((json.dumps(mensaje, ensure_ascii=False) + "\n").encode("utf-8"))
            self._cliente.flush()

    def _cerrar_cliente(self) -> None:
        cliente, self._cliente = self._cliente, None
        if cliente is not None:
            cliente.abort()
