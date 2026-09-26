"""
servidores_locales.py — arrancar el MySQL de XAMPP sin abrir su panel.

Con XAMPP, el MySQL (MariaDB) sólo está en marcha si se pulsa «Start» en su panel;
si no, conectar daba «Can't connect to MySQL server». Si la conexión es a esta
máquina y en ese puerto no escucha nadie, se busca la instalación de XAMPP y se
arranca su servidor como lo hace XAMPP (`mysql_start.bat`): desde su carpeta,
`mysql\\bin\\mysqld --defaults-file=mysql\\bin\\my.ini --standalone`, pero en segundo
plano y sin consola. Queda en marcha como si se hubiera arrancado en XAMPP.

Lo de aquí (encontrar XAMPP, arrancar y esperar a un servidor) lo usan también el
servidor propio de Chimera (`servidor_propio.py`) y la importación (`importar.py`).

Sin Qt: lo llama el hilo de la conexión (`ui/db_trabajo.py:Conexion`, `antes`).
"""
from __future__ import annotations

import os
import re
import socket
import subprocess
import time
from pathlib import Path

from ..core.store import registry
from .motores.base import ErrorDeBase

#: Dónde suele estar XAMPP (su instalador propone C:\xampp).
RAICES = tuple(f"{letra}:\\xampp" for letra in "CDEF")
_LOCALES = ("localhost", "127.0.0.1", "::1", "")


def es_local(host: str) -> bool:
    return (host or "").strip().lower() in _LOCALES


def escucha(host: str, puerto: int, espera: float = 0.4) -> bool:
    """Si hay alguien aceptando conexiones en ese puerto (un servidor en marcha)."""
    for destino in ("127.0.0.1", "::1") if es_local(host) else (host,):
        try:
            with socket.create_connection((destino, int(puerto)), timeout=espera):
                return True
        except OSError:
            continue
    return False


def servidor_vivo(pid: int) -> bool:
    """Si ese proceso sigue en marcha y es un servidor de MySQL/MariaDB (un .pid viejo
    puede apuntar a un número que ya usa otro programa)."""
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.OpenProcess.restype = wintypes.HANDLE
    k.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                             ctypes.POINTER(wintypes.DWORD)]
    k.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    manejador = k.OpenProcess(0x1000, False, int(pid))          # PROCESS_QUERY_LIMITED_INFORMATION
    if not manejador:
        return False
    try:
        codigo, largo = wintypes.DWORD(), wintypes.DWORD(1024)
        nombre = ctypes.create_unicode_buffer(1024)
        if not k.GetExitCodeProcess(manejador, ctypes.byref(codigo)) or codigo.value != 259:   # STILL_ACTIVE
            return False
        if not k.QueryFullProcessImageNameW(manejador, 0, nombre, ctypes.byref(largo)):
            return False
        return Path(nombre.value).name.lower() in ("mysqld.exe", "mariadbd.exe")
    finally:
        k.CloseHandle(manejador)


def pid_de(archivo: Path) -> int:
    try:
        return int(archivo.read_text(encoding="ascii", errors="replace").strip())
    except (OSError, ValueError):
        return 0


def _valor_de(my_ini: Path, clave: str) -> str:
    """Un valor de la sección [mysqld] (la de [client] repite el puerto, y puede no coincidir)."""
    try:
        texto = my_ini.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    seccion = re.search(r"^\[mysqld\](.*?)(?=^\[|\Z)", texto, re.S | re.M)
    hallado = re.search(rf"^\s*{clave}\s*=\s*(.+?)\s*$", seccion.group(1) if seccion else texto, re.M)
    return hallado.group(1).strip().strip("\"'") if hallado else ""


def _puerto_de(my_ini: Path) -> int:
    valor = _valor_de(my_ini, "port")
    return int(valor) if valor.isdigit() else 3306


def instalaciones(raices=None) -> list[dict]:
    """Los XAMPP de este equipo: {nombre, carpeta, ejecutable, config, puerto, datos}.
    `datos` es su carpeta de datos (el `datadir` de su my.ini)."""
    salida = []
    for raiz in RAICES if raices is None else raices:
        carpeta = Path(raiz)
        ejecutable = carpeta / "mysql" / "bin" / "mysqld.exe"
        config = carpeta / "mysql" / "bin" / "my.ini"
        if ejecutable.is_file() and config.is_file():
            datos = _valor_de(config, "datadir")
            salida.append({"nombre": "XAMPP", "carpeta": str(carpeta), "ejecutable": str(ejecutable),
                           "config": str(config), "puerto": _puerto_de(config),
                           "datos": str(Path(datos)) if datos else str(carpeta / "mysql" / "data")})
    return salida


def encontrar(motor: str, puerto: int, raices=None) -> dict | None:
    """El MySQL de XAMPP que sirve ESE puerto (ver `instalaciones`), o None (otra
    instalación, otro puerto, o PostgreSQL: XAMPP no lo trae)."""
    if motor != "mysql":
        return None
    return next((x for x in instalaciones(raices) if x["puerto"] == int(puerto)), None)


def orden_de(instalacion: dict) -> list[str]:
    """La misma orden que `mysql_start.bat` de XAMPP (rutas relativas a su carpeta)."""
    return [instalacion["ejecutable"], "--defaults-file=" + os.path.join("mysql", "bin", "my.ini"), "--standalone"]


def lo_escrito(registro: Path, desde: int = 0, cuantas: int = 3) -> list[str]:
    """Las últimas líneas escritas en un registro a partir de `desde` (bytes): primero
    las de [ERROR], que dicen por qué se cerró; si no hay, las últimas."""
    try:
        with open(registro, "rb") as f:
            f.seek(desde)
            lineas = f.read().decode("utf-8", errors="replace").strip().splitlines()
    except OSError:
        return []
    errores = [l for l in lineas if "[ERROR]" in l and "Aborting" not in l]
    return (errores or lineas)[-cuantas:]


def arrancar(orden: list[str], carpeta: str, host: str, puerto: int, espera: float = 30.0,
             salida: Path | None = None, consejo: str = "mira el panel de XAMPP",
             aparte: bool = True) -> subprocess.Popen:
    """Lo arranca y espera a que escuche; devuelve el proceso. `aparte`: sigue en marcha
    aunque se cierre Chimera, como el de XAMPP. Si se cierra antes (el puerto lo tiene
    otro programa, datos dañados…), lo dice con lo que escribió. Con `salida`, lo que
    escribe se AÑADE a ese registro (el del servidor de Chimera guarda su historia)."""
    banderas = 0
    if os.name == "nt":
        banderas = subprocess.CREATE_NO_WINDOW
        if aparte:
            banderas |= subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    # Lo que escriba al arrancar, en los registros de Chimera (nada en la carpeta de XAMPP).
    modo = "ab" if salida is not None else "wb"
    salida = salida or registry.HOME / "logs" / "servidor_local.log"
    salida.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(salida, modo) as registro:
            desde = registro.tell()
            proceso = subprocess.Popen(orden, cwd=carpeta, stdin=subprocess.DEVNULL, stdout=registro,
                                       stderr=subprocess.STDOUT, creationflags=banderas)
    except OSError as e:
        raise ErrorDeBase(f"No se pudo arrancar el servidor: {e.strerror or e}") from None
    limite = time.monotonic() + espera
    while time.monotonic() < limite:
        if escucha(host, puerto, 0.3):
            return proceso
        if proceso.poll() is not None:
            ultimas = lo_escrito(salida, desde)
            detalle = (": " + " · ".join(ultimas)) if ultimas else ""
            raise ErrorDeBase(f"El servidor se cerró al arrancar (código {proceso.returncode}){detalle}")
        time.sleep(0.25)
    if not aparte:
        proceso.kill()          # uno de paso (el lector de una copia) no se queda colgado
    raise ErrorDeBase(f"El servidor no contestó en {int(espera)} s: {consejo}.")


def apagado(perfil: dict) -> str:
    """Si el servidor de un perfil local está apagado, un texto que lo diga claro (en vez
    del error del controlador); "" si está en marcha o no es de esta máquina."""
    host, puerto = perfil.get("host") or "", int(perfil.get("puerto") or 0)
    if not es_local(host) or not puerto or escucha(host, puerto):
        return ""
    nombre = {"mysql": "MySQL", "postgres": "PostgreSQL"}.get(perfil.get("motor"), "El servidor")
    return f"{nombre} no está en marcha en {host or 'localhost'}:{puerto}."


def asegurar(perfil: dict, raices=None) -> None:
    """Antes de conectar: si es de esta máquina, está apagado y hay un XAMPP que lo sirve,
    lo arranca. Si no hay a quién arrancar, deja que la conexión falle y lo diga."""
    host, puerto = perfil.get("host") or "", int(perfil.get("puerto") or 0)
    if not es_local(host) or not puerto or escucha(host, puerto):
        return
    instalacion = encontrar(perfil.get("motor", ""), puerto, raices)
    if instalacion is not None:
        arrancar(orden_de(instalacion), instalacion["carpeta"], host, puerto)
