"""
servidor_propio.py — el servidor de Chimera: un MariaDB propio, sin XAMPP.

Se descarga UNA vez el MariaDB oficial (el zip de mariadb.org, con su SHA-256
fijada aquí) a `HOME/servidor/motor`; sus datos viven en `HOME/servidor/datos`.
Escucha sólo en 127.0.0.1 y en su puerto (3307: XAMPP puede seguir en el 3306);
root lleva una contraseña aleatoria guardada en el Administrador de credenciales.
Cada base del servidor sale en DB como una conexión más (`perfiles`).

Sin Qt: lo usan los hilos de `ui/db_servidor.py` y el de cada conexión.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import shutil
import socket
import string
import subprocess
import threading
import time
import urllib.parse
import urllib.request
import zipfile
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from ..core.store import registry
from . import credenciales
from .motores.base import ErrorDeBase
from .servidores_locales import arrancar as _lanzar
from .servidores_locales import escucha, pid_de, servidor_vivo

VERSION = "11.4.13"
ZIP = f"mariadb-{VERSION}-winx64.zip"
#: El archivo histórico primero (no caduca); la API de descargas de mariadb.org si falla.
URLS = (f"https://archive.mariadb.org/mariadb-{VERSION}/winx64-packages/{ZIP}",
        f"https://downloads.mariadb.org/rest-api/mariadb/{VERSION}/{ZIP}")
#: La que publica MariaDB en su sha256sums.txt: una descarga que no coincida se tira.
SHA256 = "d62986d433eeebfde218560b276103831604a61e929e87f1a17f5aebd80257e2"
TAMANO = 95_024_126

HOST = "127.0.0.1"
PUERTO = 3307
USUARIO = "root"
CREDENCIAL = "servidor-chimera"
#: El id de la conexión de cada base del servidor (ver `perfiles`).
PREFIJO = "chimera-"
SISTEMA = frozenset({"information_schema", "mysql", "performance_schema", "sys"})
#: Copias que se guardan de cada base antes de reemplazarla o borrarla.
COPIAS = 5
#: Las opciones de todo volcado: lo que hay en ese instante, con rutinas, disparadores y
#: eventos, y los binarios en hexadecimal (nada crudo en el texto).
VOLCADO = ("--single-transaction", "--routines", "--triggers", "--events", "--hex-blob",
           "--default-character-set=utf8mb4", "--max-allowed-packet=256M", "--skip-dump-date")
CARGA = ("--default-character-set=utf8mb4", "--binary-mode", "--max-allowed-packet=256M")

#: Del zip sólo sale esto (el resto son pruebas y utilidades que no se usan).
_PROGRAMAS = {"servidor": ("mariadbd.exe", "mysqld.exe"),
              "crear": ("mariadb-install-db.exe", "mysql_install_db.exe"),
              "volcar": ("mariadb-dump.exe", "mysqldump.exe"),
              "cliente": ("mariadb.exe", "mysql.exe")}
_EXES = frozenset(n for nombres in _PROGRAMAS.values() for n in nombres)
SIN_VENTANA = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

Avance = Callable[[str, str, float, float], None]
_cerrojo = threading.Lock()


def nada(*_args) -> None:
    pass


def nunca() -> bool:
    return False


# ── dónde vive ──────────────────────────────────────────────────────────────
def carpeta() -> Path:
    return registry.HOME / "servidor"


def _motor() -> Path:
    return carpeta() / "motor"


def datos() -> Path:
    return carpeta() / "datos"


def _ini() -> Path:
    return carpeta() / "chimera.ini"


def _pid() -> Path:
    return carpeta() / "servidor.pid"


def registro() -> Path:
    return carpeta() / "servidor.log"


def copias() -> Path:
    return carpeta() / "copias"


def programa(que: str) -> Path | None:
    for nombre in _PROGRAMAS[que]:
        ruta = _motor() / "bin" / nombre
        if ruta.is_file():
            return ruta
    return None


def comillas(nombre: str) -> str:
    return "`" + nombre.replace("`", "``") + "`"


# ── lo que se recuerda (HOME/servidor/servidor.json) ────────────────────────
def _archivo() -> Path:
    return carpeta() / "servidor.json"


def _leido() -> dict:
    try:
        valor = json.loads(registry._con_reintentos(lambda: _archivo().read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {}
    return valor if isinstance(valor, dict) else {}


def _guardar(**cambios) -> dict:
    with _cerrojo:
        nuevo = {**_leido(), **cambios}
        ruta = _archivo()
        ruta.parent.mkdir(parents=True, exist_ok=True)
        temporal = ruta.with_suffix(".json.tmp")
        temporal.write_text(json.dumps(nuevo, ensure_ascii=False, indent=1), encoding="utf-8")
        registry._con_reintentos(lambda: os.replace(temporal, ruta))
        return nuevo


def puerto() -> int:
    return int(_leido().get("puerto") or PUERTO)


def clave() -> str:
    return credenciales.leer(CREDENCIAL) or ""


def tiene_motor() -> bool:
    return programa("servidor") is not None and programa("crear") is not None


def creado() -> bool:
    return programa("servidor") is not None and (datos() / "mysql").is_dir()


def en_marcha() -> bool:
    return creado() and escucha(HOST, puerto(), 0.3)


def estado() -> dict:
    """Todo lo que enseña el panel del servidor, sin hablar con él (sólo mira si escucha)."""
    guardado = _leido()
    hecho = creado()
    return {"windows": os.name == "nt", "motor": tiene_motor(), "creado": hecho,
            "enMarcha": hecho and escucha(HOST, puerto(), 0.3), "version": guardado.get("version") or VERSION,
            "host": HOST, "puerto": puerto(), "usuario": USUARIO, "carpeta": str(carpeta()),
            "descarga": TAMANO, "bases": guardado.get("bases", []), "importadas": guardado.get("importadas", {}),
            "apagarAlSalir": bool(guardado.get("apagar_al_salir", True)), "creadoEl": guardado.get("creado", "")}


def poner_apagar_al_salir(valor: bool) -> None:
    _guardar(apagar_al_salir=bool(valor))


def perfiles() -> list[dict]:
    """Cada base del servidor como una conexión más (no se guarda: sale de aquí). Con el
    servidor apagado salen las de la última vez que se miró; al abrir una, se arranca."""
    if not creado():
        return []
    p = puerto()
    return [{"id": PREFIJO + b["nombre"], "nombre": b["nombre"], "motor": "mysql", "host": HOST, "puerto": p,
             "base": b["nombre"], "usuario": USUARIO, "ssl": "no", "produccion": False, "sin_clave": False,
             "arrancar_local": False, "propio": True}
            for b in _leido().get("bases", [])]


def es_propio(id_: str) -> bool:
    return (id_ or "").startswith(PREFIJO)


# ── puertos ─────────────────────────────────────────────────────────────────
def se_puede_usar(numero: int) -> bool:
    """Nadie lo tiene: ni escuchando ni reservado (Windows reserva rangos para Hyper-V)."""
    if escucha(HOST, numero, 0.1):
        return False
    with socket.socket() as s:
        try:
            s.bind((HOST, numero))
            return True
        except OSError:
            return False


def libre(desde: int = PUERTO) -> int:
    return next((n for n in range(desde, desde + 200) if se_puede_usar(n)), 0)


def cambiar_puerto(numero: int) -> None:
    if en_marcha():
        raise ErrorDeBase("Apaga el servidor antes de cambiarle el puerto.")
    if not 1024 <= int(numero) <= 65535:
        raise ErrorDeBase("El puerto tiene que estar entre 1024 y 65535.")
    if int(numero) != puerto() and not se_puede_usar(int(numero)):
        raise ErrorDeBase(f"El puerto {numero} ya lo usa otro programa.")
    _guardar(puerto=int(numero))


# ── instalar el motor ───────────────────────────────────────────────────────
def _huella(ruta: Path) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for trozo in iter(lambda: f.read(1 << 20), b""):
            h.update(trozo)
    return h.hexdigest()


def descargar(avance: Avance = nada, cancelado=nunca) -> Path:
    """El zip oficial, comprobado contra `SHA256`. Si ya estaba bajado y cuadra, no se baja otra vez."""
    destino = carpeta() / ZIP
    if destino.is_file() and _huella(destino) == SHA256:
        return destino
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_name(ZIP + ".part")
    fallos = []
    for url in URLS:
        sitio = urllib.parse.urlsplit(url).netloc
        try:
            huella, hecho = hashlib.sha256(), 0
            peticion = urllib.request.Request(url, headers={"User-Agent": "Chimera DB"})
            with urllib.request.urlopen(peticion, timeout=30) as r, open(parcial, "wb") as f:
                total = int(r.headers.get("Content-Length") or TAMANO)
                while True:
                    if cancelado():
                        raise ErrorDeBase("Cancelada.", cancelada=True)
                    trozo = r.read(1 << 20)
                    if not trozo:
                        break
                    f.write(trozo)
                    huella.update(trozo)
                    hecho += len(trozo)
                    avance("descargar", f"Descargando MariaDB {VERSION} de {sitio} · {hecho >> 20} de {total >> 20} MB",
                           hecho, total)
            if huella.hexdigest() != SHA256:
                fallos.append(f"{sitio}: lo bajado no coincide con la huella que publica MariaDB")
                continue
            os.replace(parcial, destino)
            return destino
        except (OSError, ValueError) as e:
            fallos.append(f"{sitio}: {getattr(e, 'reason', None) or e}")
        finally:
            parcial.unlink(missing_ok=True)
    raise ErrorDeBase("No se pudo descargar MariaDB (" + "; ".join(fallos) + ").")


def comprobar_zip(ruta: Path) -> None:
    """Uno ya descargado (sin internet): sólo vale el mismo, byte a byte."""
    if not ruta.is_file():
        raise ErrorDeBase("Ese archivo no existe.")
    if _huella(ruta) != SHA256:
        raise ErrorDeBase(f"Ese zip no es {ZIP} tal cual lo publica MariaDB (su huella no coincide).")


def _se_queda(relativa: str) -> bool:
    if relativa.lower().endswith(".pdb"):
        return False
    partes = relativa.split("/")
    if partes[0] == "bin":
        nombre = partes[-1].lower()
        return len(partes) == 2 and (nombre.endswith(".dll") or nombre in _EXES)
    return partes[0] == "share" or relativa.startswith("lib/plugin/")


def extraer(zip_: Path, avance: Avance = nada, cancelado=nunca) -> None:
    """Saca del zip el servidor, las herramientas que se usan, sus DLL y `share`, en una
    carpeta aparte que luego sustituye a la de antes (a medias no se queda nada)."""
    if escucha(HOST, puerto(), 0.2) and creado():
        raise ErrorDeBase("Apaga el servidor antes de cambiar su motor.")
    nuevo = carpeta() / "motor.nuevo"
    shutil.rmtree(nuevo, ignore_errors=True)
    try:
        with zipfile.ZipFile(zip_) as z:
            miembros = z.infolist()
            raiz = next((m.filename[: -len("bin/mariadbd.exe")] for m in miembros
                         if m.filename.lower().endswith("bin/mariadbd.exe")), None)
            if raiz is None:
                raise ErrorDeBase("Ese zip no trae el servidor de MariaDB.")
            base = nuevo.resolve()
            # Cada uno con su destino; una ruta del zip que saldría de la carpeta no se escribe.
            elegidos = [(m, (nuevo / m.filename[len(raiz):]).resolve()) for m in miembros
                        if m.filename.startswith(raiz) and not m.is_dir() and _se_queda(m.filename[len(raiz):])]
            elegidos = [(m, destino) for m, destino in elegidos if base in destino.parents]
            total, hecho = sum(m.file_size for m, _ in elegidos) or 1, 0
            for m, destino in elegidos:
                if cancelado():
                    raise ErrorDeBase("Cancelada.", cancelada=True)
                destino.parent.mkdir(parents=True, exist_ok=True)
                with z.open(m) as origen, open(destino, "wb") as salida:
                    shutil.copyfileobj(origen, salida, 1 << 20)
                hecho += m.file_size
                avance("extraer", "Descomprimiendo el motor", hecho, total)
    except zipfile.BadZipFile:
        shutil.rmtree(nuevo, ignore_errors=True)
        raise ErrorDeBase("El zip está dañado: vuelve a descargarlo.") from None
    except BaseException:
        shutil.rmtree(nuevo, ignore_errors=True)
        raise
    shutil.rmtree(_motor(), ignore_errors=True)
    os.replace(nuevo, _motor())
    _guardar(version=VERSION)


# ── crear, arrancar y apagar ────────────────────────────────────────────────
def crear(numero: int = 0, avance: Avance = nada) -> None:
    """Los datos del servidor, con root y una contraseña nueva. Nunca pisa datos: si hay
    restos de un intento anterior, se apartan a `datos.fallido-<fecha>`."""
    exe = programa("crear")
    if exe is None:
        raise ErrorDeBase("Falta el motor de MariaDB: descárgalo antes.")
    if creado():
        return
    if datos().exists() and any(datos().iterdir()):
        datos().rename(carpeta() / f"datos.fallido-{datetime.now():%Y%m%d-%H%M%S}")
    elegido = int(numero) or libre(PUERTO)
    if not elegido or not se_puede_usar(elegido):
        raise ErrorDeBase(f"El puerto {elegido or PUERTO} ya lo usa otro programa: elige otro.")
    contrasena = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(24))
    try:
        credenciales.guardar(CREDENCIAL, USUARIO, contrasena)
    except OSError as e:
        raise ErrorDeBase(f"No se pudo guardar la contraseña del servidor en Windows: {e}") from None
    avance("crear", "Creando las tablas del sistema", 0, 1)
    carpeta().mkdir(parents=True, exist_ok=True)
    try:
        # La contraseña va en la orden sólo aquí, en un programa de unos segundos (como el instalador de MariaDB).
        r = subprocess.run([str(exe), f"--datadir={datos()}", f"--password={contrasena}", f"--port={elegido}"],
                           cwd=str(exe.parent), stdin=subprocess.DEVNULL, capture_output=True,
                           creationflags=SIN_VENTANA, timeout=300)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ErrorDeBase(f"MariaDB no pudo crear sus datos: {e}") from None
    if r.returncode != 0 or not (datos() / "mysql").is_dir():
        texto = (r.stderr or r.stdout or b"").decode("utf-8", "replace").strip().splitlines()[-3:]
        raise ErrorDeBase("MariaDB no pudo crear sus datos: " + (" · ".join(texto) or f"código {r.returncode}"))
    _guardar(puerto=elegido, creado=datetime.now().isoformat(timespec="seconds"), version=VERSION, bases=[])
    avance("crear", "Creando las tablas del sistema", 1, 1)


def _escribir_ini() -> None:
    def c(ruta: Path) -> str:
        return str(ruta).replace("\\", "/")

    _ini().write_text(
        "# El servidor de Chimera DB. Lo reescribe Chimera en cada arranque.\n"
        "[mysqld]\n"
        f'datadir="{c(datos())}"\n'
        f"port={puerto()}\n"
        f"bind-address={HOST}\n"
        f'pid-file="{c(_pid())}"\n'
        "character-set-server=utf8mb4\n"
        "collation-server=utf8mb4_general_ci\n"
        # El modo de XAMPP: lo importado de allí (fechas 0000-00-00…) se sigue pudiendo editar.
        "sql_mode=NO_ZERO_IN_DATE,NO_ZERO_DATE,NO_ENGINE_SUBSTITUTION\n"
        "max_allowed_packet=256M\n"
        "innodb_buffer_pool_size=128M\n"
        "[client]\n"
        f"port={puerto()}\n",
        encoding="utf-8")


def _recortar(ruta: Path, tope: int = 2 << 20) -> None:
    """El registro guarda su historia, pero no crece sin fin: se queda con lo último."""
    try:
        if ruta.stat().st_size > tope:
            with open(ruta, "rb") as f:
                f.seek(-tope // 4, os.SEEK_END)
                cola = f.read()
            ruta.write_bytes(cola[cola.find(b"\n") + 1:])
    except OSError:
        pass


def arrancar() -> None:
    """En segundo plano y sin consola; sigue en marcha aunque se cierre Chimera DB
    (salvo «apagarlo al salir»). Lo que escribe va a `servidor.log`."""
    if not creado():
        raise ErrorDeBase("El servidor de Chimera no está instalado: instálalo desde su panel (menú Servidor).")
    if escucha(HOST, puerto()):
        return
    _escribir_ini()
    _recortar(registro())
    _lanzar([str(programa("servidor")), f"--defaults-file={_ini()}", "--console"], str(carpeta()), HOST, puerto(),
            espera=90, salida=registro(), consejo="mira su registro en el panel del servidor")


def asegurar() -> None:
    """Antes de conectar a una de sus bases (en el hilo de la conexión)."""
    arrancar()


def conectar(base: str | None = None, espera: int = 10):
    import pymysql
    try:
        return pymysql.connect(host=HOST, port=puerto(), user=USUARIO, password=clave(), database=base or None,
                               charset="utf8mb4", connect_timeout=espera, autocommit=True,
                               program_name="Chimera DB")
    except pymysql.err.MySQLError as e:
        raise ErrorDeBase(texto_de(e)) from None


def texto_de(e: Exception) -> str:
    argumentos = getattr(e, "args", ())
    if len(argumentos) >= 2:
        return f"{argumentos[1]} ({argumentos[0]})"
    return str(e)


def apagar(espera: float = 60.0) -> None:
    """Como lo apaga el propio MariaDB (`SHUTDOWN`): termina lo que tiene a medias y
    cierra sus archivos. Espera a que suelte el .pid (el último paso del apagado)."""
    if not escucha(HOST, puerto(), 0.3):
        return
    con = conectar()
    try:
        with con.cursor() as c:
            c.execute("SHUTDOWN")
    except Exception:
        pass                    # la conexión se corta al apagarse: es lo esperado
    finally:
        try:
            con.close()
        except Exception:
            pass
    proceso = pid_de(_pid())
    limite = time.monotonic() + espera
    while escucha(HOST, puerto(), 0.2) or (proceso and servidor_vivo(proceso)):
        if time.monotonic() > limite:
            raise ErrorDeBase("El servidor no terminó de apagarse: mira su registro.")
        time.sleep(0.25)


def apagar_sin_esperar() -> None:
    """Al cerrar Chimera DB: pide el apagado y no se queda esperando a que termine."""
    try:
        con = conectar(espera=3)
    except ErrorDeBase:
        return
    try:
        with con.cursor() as c:
            c.execute("SHUTDOWN")
    except Exception:
        pass
    finally:
        try:
            con.close()
        except Exception:
            pass


def ultimas_lineas(cuantas: int = 60) -> list[str]:
    """El final del registro, para verlo en el panel sin abrir el archivo."""
    try:
        with open(registro(), "rb") as f:
            f.seek(max(0, registro().stat().st_size - 64_000))
            return f.read().decode("utf-8", errors="replace").strip().splitlines()[-cuantas:]
    except OSError:
        return []


# ── sus bases ───────────────────────────────────────────────────────────────
def bases() -> list[dict]:
    """Las bases del servidor, con cuántas tablas tienen y lo que ocupan. Se guardan para
    enseñarlas (y poder abrirlas) con el servidor apagado."""
    con = conectar()
    try:
        with con.cursor() as c:
            c.execute("SELECT s.SCHEMA_NAME, COUNT(t.TABLE_NAME), "
                      "COALESCE(SUM(COALESCE(t.DATA_LENGTH, 0) + COALESCE(t.INDEX_LENGTH, 0)), 0) "
                      "FROM information_schema.SCHEMATA s "
                      "LEFT JOIN information_schema.TABLES t ON t.TABLE_SCHEMA = s.SCHEMA_NAME "
                      "GROUP BY s.SCHEMA_NAME ORDER BY s.SCHEMA_NAME")
            filas = c.fetchall()
    finally:
        con.close()
    lista = [{"nombre": n, "tablas": int(t), "tamano": int(b)} for n, t, b in filas if n.lower() not in SISTEMA]
    nombres = {b["nombre"] for b in lista}
    importadas = {k: v for k, v in _leido().get("importadas", {}).items() if k in nombres}
    _guardar(bases=lista, importadas=importadas)
    return lista


def anotar_importada(nombre: str, origen: str, tablas: int) -> None:
    importadas = dict(_leido().get("importadas", {}))
    importadas[nombre] = {"origen": origen, "fecha": datetime.now().isoformat(timespec="seconds"), "tablas": tablas}
    _guardar(importadas=importadas)


def _valida(nombre: str) -> str:
    nombre = (nombre or "").strip()
    if not nombre or len(nombre) > 64 or nombre.lower() in SISTEMA or nombre.endswith((" ", ".")) \
            or any(c in nombre for c in "/\\\x00"):
        raise ErrorDeBase("Ese nombre no vale para una base (hasta 64 letras, sin / ni \\).")
    return nombre


def crear_base(nombre: str) -> None:
    nombre = _valida(nombre)
    con = conectar()
    try:
        with con.cursor() as c:
            c.execute(f"CREATE DATABASE {comillas(nombre)} CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci")
    except Exception as e:
        raise ErrorDeBase(texto_de(e)) from None
    finally:
        con.close()
    bases()


def borrar_base(nombre: str) -> str:
    """Se copia antes (ver `copia`) y se borra. Devuelve dónde quedó la copia."""
    nombre = _valida(nombre)
    guardada = copia(nombre)
    con = conectar()
    try:
        with con.cursor() as c:
            c.execute(f"DROP DATABASE {comillas(nombre)}")
    except Exception as e:
        raise ErrorDeBase(texto_de(e)) from None
    finally:
        con.close()
    bases()
    return str(guardada)


# ── volcados: copias de seguridad y cargas ──────────────────────────────────
def opciones(host: str, numero: int, usuario: str, contrasena: str) -> Path:
    """Un archivo de opciones de un solo uso para mariadb-dump y mariadb: así la contraseña
    no va en la línea de órdenes, que cualquier programa del equipo puede leer. Va PRIMERO
    (`--defaults-file`): tampoco se lee ningún my.ini del sistema (el de XAMPP, por ejemplo)."""
    carpeta_tmp = carpeta() / "tmp"
    carpeta_tmp.mkdir(parents=True, exist_ok=True)
    ruta = carpeta_tmp / f"{secrets.token_hex(8)}.cnf"
    escapada = (contrasena or "").replace("\\", "\\\\").replace('"', '\\"')
    # Sin TLS: todo va por 127.0.0.1, y el cliente 11.4 lo exige verificado por defecto (un
    # MariaDB 10.4 de XAMPP no lo ofrece y la conexión fallaba).
    ruta.write_text(f'[client]\nhost={host}\nport={numero}\nuser={usuario}\npassword="{escapada}"\n'
                    "protocol=TCP\nskip-ssl\nskip-ssl-verify-server-cert\n", encoding="utf-8")
    return ruta


def _propias() -> Path:
    return opciones(HOST, puerto(), USUARIO, clave())


def copia(nombre: str) -> Path:
    """La base entera a `copias/<base>-<fecha>.sql` (se guardan las últimas `COPIAS`)."""
    exe = programa("volcar")
    if exe is None:
        raise ErrorDeBase("Al motor le falta mariadb-dump: vuelve a instalarlo.")
    copias().mkdir(parents=True, exist_ok=True)
    seguro = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in nombre)
    destino = copias() / f"{seguro}-{datetime.now():%Y%m%d-%H%M%S}.sql"
    cnf = _propias()
    try:
        with open(destino, "wb") as salida:
            r = subprocess.run([str(exe), f"--defaults-file={cnf}", *VOLCADO, nombre], stdin=subprocess.DEVNULL,
                               stdout=salida, stderr=subprocess.PIPE, creationflags=SIN_VENTANA)
    finally:
        cnf.unlink(missing_ok=True)
    if r.returncode != 0:
        destino.unlink(missing_ok=True)
        texto = r.stderr.decode("utf-8", "replace").strip().splitlines()[-2:]
        raise ErrorDeBase(f"No se pudo copiar «{nombre}»: " + " · ".join(texto))
    for vieja in sorted(copias().glob(f"{seguro}-*.sql"), reverse=True)[COPIAS:]:
        vieja.unlink(missing_ok=True)
    return destino


def identificador(valor: str) -> str:
    """Un juego de caracteres o una colación que va escrito en la sentencia (no admite parámetros)."""
    if not valor or not all(ch.isalnum() or ch == "_" for ch in valor):
        raise ErrorDeBase(f"«{valor}» no es un juego de caracteres válido.")
    return valor


def restaurar(nombre: str, archivo: Path, juego: str = "utf8mb4", orden: str = "utf8mb4_general_ci") -> None:
    """Vuelve a crear la base desde una copia (lo que se hace si una importación falla)."""
    juego, orden = identificador(juego), identificador(orden)
    con = conectar()
    try:
        with con.cursor() as c:
            c.execute(f"DROP DATABASE IF EXISTS {comillas(nombre)}")
            c.execute(f"CREATE DATABASE {comillas(nombre)} CHARACTER SET {juego} COLLATE {orden}")
    finally:
        con.close()
    cnf = _propias()
    try:
        with open(archivo, "rb") as entrada:
            r = subprocess.run([str(programa("cliente")), f"--defaults-file={cnf}", f"--database={nombre}", *CARGA],
                               stdin=entrada, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                               creationflags=SIN_VENTANA)
    finally:
        cnf.unlink(missing_ok=True)
    if r.returncode != 0:
        texto = r.stderr.decode("utf-8", "replace").strip().splitlines()[-2:]
        raise ErrorDeBase(f"No se pudo restaurar «{nombre}» desde {archivo.name}: " + " · ".join(texto))
