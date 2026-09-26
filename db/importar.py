"""
importar.py — traer bases de XAMPP (o de cualquier carpeta de datos de MySQL o
MariaDB) al servidor de Chimera, sin abrir ni arrancar XAMPP.

- XAMPP apagado: sus archivos se COPIAN a `HOME/servidor/lectura` y los abre un
  MariaDB de Chimera de paso (sólo 127.0.0.1, sin usuarios: es una copia). Si no
  puede (XAMPP se cerró mal y un motor nuevo no recupera un registro viejo), la
  copia la abre el motor de esa misma instalación. Los originales no se tocan.
- XAMPP en marcha: sus archivos en disco no están al día (lo último está en su
  memoria), así que se lee de ese servidor, en una transacción.
- `mariadb-dump` → `mariadb` por una tubería, sin los DEFINER (usuarios que en
  Chimera no existen). Una base que se reemplaza se copia antes y, si la
  importación falla, se deja como estaba.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import time
from pathlib import Path

from . import servidor_propio as propio
from .archivo import tamano_legible
from .motores.base import ErrorDeBase
from .servidor_propio import HOST, SIN_VENTANA, Avance, comillas, nada, nunca
from .servidores_locales import arrancar as _lanzar
from .servidores_locales import escucha, instalaciones, pid_de, servidor_vivo

#: Carpetas de la carpeta de datos que no son bases del usuario (la de phpMyAdmin es su configuración).
_NO_SON_BASES = frozenset({"mysql", "performance_schema", "sys", "phpmyadmin"})
#: Lo que no se copia para leer: registros, el .pid, el espacio temporal y los binlogs.
_NO_SE_COPIA = re.compile(r"(?i)^(.*\.(pid|err|log|sock|index)|ibtmp\d*|my\.ini|multi-master\.info|.*-bin\.\d+)$")
#: El puerto del servidor de paso: lejos del 3306 de XAMPP y del 3307 de Chimera.
PUERTO_LECTOR = 33090
_DEFINER = re.compile(rb"\s*DEFINER\s*=\s*(?:`[^`]*`|'[^']*'|[^\s@]+)@(?:`[^`]*`|'[^']*'|[^\s*/]+)")


class PideClave(ErrorDeBase):
    """El MySQL de XAMPP está en marcha y su root tiene contraseña (no la de fábrica, vacía)."""


def nombre_de_carpeta(carpeta: str) -> str:
    """El nombre de la base, para enseñarlo: MariaDB guarda «mi-base» en la carpeta
    «mi@002dbase». Las letras con tilde usan otros códigos: al importar, el servidor
    dice cuál es cuál (ver `_nombres_reales`)."""
    return re.sub(r"@([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), carpeta)


def _nombres_reales(con) -> dict:
    """{nombre o carpeta en minúsculas: nombre de la base}. La carpeta la calcula el propio
    servidor (`CONVERT(… USING filename)`), así una «año_2024» se encuentra por su carpeta."""
    salida = {}
    try:
        filas = _uno(con, "SELECT SCHEMA_NAME, HEX(CONVERT(SCHEMA_NAME USING filename)) FROM information_schema.SCHEMATA")
    except Exception:           # un servidor que no conozca ese juego: sólo por el nombre
        filas = [(n, "") for (n,) in _uno(con, "SELECT SCHEMA_NAME FROM information_schema.SCHEMATA")]
    for nombre, hexadecimal in filas:
        salida[nombre.lower()] = nombre
        try:
            salida.setdefault(bytes.fromhex(hexadecimal or "").decode("ascii").lower(), nombre)
        except ValueError:
            pass
    return salida


def en_marcha(datos: Path, puerto: int = 0) -> bool:
    """Si un servidor tiene abierta esa carpeta: su .pid apunta a un mysqld vivo. Si
    Windows no deja mirar el proceso (XAMPP como servicio), basta el .pid y que el
    puerto escuche: al apagarse bien, el servidor borra su .pid."""
    for archivo in datos.glob("*.pid"):
        pid = pid_de(archivo)
        if pid and (servidor_vivo(pid) or (puerto and escucha(HOST, puerto, 0.3))):
            return True
    return False


def origenes() -> list[dict]:
    """Los XAMPP de este equipo que tienen carpeta de datos."""
    return [x for x in instalaciones() if (Path(x["datos"]) / "mysql").is_dir()]


def describir(datos: str, instalacion: dict | None = None) -> dict:
    """Lo que hay en una carpeta de datos: sus bases (con tablas y tamaño en disco), si
    su servidor está en marcha y cómo se va a leer."""
    ruta = Path(datos)
    if not (ruta / "mysql").is_dir():
        return {"ok": False, "error": "Esa carpeta no es la de datos de un MySQL o MariaDB (le falta «mysql»)."}
    puerto = int((instalacion or {}).get("puerto") or 0)
    bases = []
    for hija in sorted((h for h in ruta.iterdir() if h.is_dir()), key=lambda h: h.name.lower()):
        if hija.name.lower() in _NO_SON_BASES or hija.name.startswith("#"):
            continue
        archivos = [a for a in hija.iterdir() if a.is_file()]
        tablas = sum(1 for a in archivos if a.suffix.lower() == ".frm")
        if not tablas and not (hija / "db.opt").exists():
            continue                    # una carpeta suelta, no una base
        tamano = sum(a.stat().st_size for a in archivos)
        bases.append({"nombre": nombre_de_carpeta(hija.name), "carpeta": hija.name, "tablas": tablas,
                      "tamano": tamano, "tamanoTexto": tamano_legible(tamano)})
    vivo = en_marcha(ruta, puerto)
    return {"ok": True, "datos": str(ruta), "nombre": (instalacion or {}).get("nombre") or ruta.name,
            "carpeta": (instalacion or {}).get("carpeta") or str(ruta), "puerto": puerto,
            "ejecutable": (instalacion or {}).get("ejecutable") or "", "enMarcha": vivo,
            "lectura": ("se lee del MySQL de XAMPP, que está en marcha" if vivo and puerto
                        else "su servidor está en marcha: apágalo para leer sus archivos" if vivo
                        else "se leen sus archivos (una copia) sin arrancar XAMPP"),
            "bases": bases}


def _borrar(ruta: Path) -> None:
    """Windows suelta los archivos de un proceso un poco después de que termina."""
    for _ in range(20):
        if not ruta.exists():
            return
        try:
            shutil.rmtree(ruta)
            return
        except OSError:
            time.sleep(0.25)
    shutil.rmtree(ruta, ignore_errors=True)


class Lector:
    """De dónde se lee: el MySQL de XAMPP en marcha, o un servidor de paso sobre una
    copia de sus archivos (se apaga y se borra al salir del `with`)."""

    def __init__(self, origen: dict, clave: str | None = None, avance: Avance = nada, cancelado=nunca):
        self.origen, self.clave = origen, clave
        self.avance, self.cancelado = avance, cancelado
        self.puerto, self.usuario, self.contrasena = 0, "root", ""
        self.como = ""
        self._proceso: subprocess.Popen | None = None
        self._copia = propio.carpeta() / "lectura"

    # ── abrir ──
    def __enter__(self) -> "Lector":
        datos = Path(self.origen["datos"])
        puerto = int(self.origen.get("puerto") or 0)
        if en_marcha(datos, puerto):
            if not puerto or not escucha(HOST, puerto, 0.5):
                raise ErrorDeBase(f"El servidor de {datos} está en marcha: apágalo para leer sus archivos.")
            self.puerto = puerto
            self._entrar_en_el_vivo()
            self.como = f"leída del MySQL de {self.origen.get('nombre') or 'XAMPP'} en marcha"
        else:
            self._abrir_copia(datos)
        return self

    def _entrar_en_el_vivo(self) -> None:
        """root sin contraseña (la de fábrica de XAMPP), la escrita, o la de una conexión guardada a él."""
        import pymysql
        from . import conexiones, credenciales
        from .servidores_locales import es_local
        intentos = [("root", self.clave)] if self.clave is not None else [("root", "")]
        for p in conexiones.leer():
            if p["motor"] == "mysql" and es_local(p["host"]) and int(p["puerto"]) == self.puerto and not p.get("propio"):
                intentos.append((p["usuario"], "" if p.get("sin_clave") else credenciales.leer(p["id"]) or ""))
        for usuario, contrasena in dict.fromkeys(intentos):
            try:
                pymysql.connect(host=HOST, port=self.puerto, user=usuario, password=contrasena or "",
                                connect_timeout=5).close()
                self.usuario, self.contrasena = usuario, contrasena or ""
                return
            except pymysql.err.OperationalError as e:
                if e.args and e.args[0] == 1045:        # acceso denegado: probar lo siguiente
                    continue
                raise ErrorDeBase(propio.texto_de(e)) from None
        raise PideClave("El MySQL de XAMPP está en marcha y su usuario root pide contraseña: escríbela, "
                        "o apaga XAMPP y Chimera leerá sus archivos directamente.")

    def _copiar(self, desde: Path) -> None:
        _borrar(self._copia)
        archivos = []
        for a in desde.rglob("*"):
            relativa = a.relative_to(desde)
            if a.is_file() and not (len(relativa.parts) == 1 and _NO_SE_COPIA.match(a.name)):
                archivos.append((a, relativa, a.stat().st_size))
        total, hecho = sum(t for *_, t in archivos) or 1, 0
        for a, relativa, tamano in archivos:
            if self.cancelado():
                raise ErrorDeBase("Cancelada.", cancelada=True)
            destino = self._copia / relativa
            destino.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(a, destino)
            hecho += tamano
            self.avance("copiar", f"Copiando los archivos de {self.origen.get('nombre') or desde.name}", hecho, total)

    def _orden(self, exe: Path, de_xampp: bool) -> list[str]:
        ibdata = self._copia / "ibdata1"
        megas = max(1, ibdata.stat().st_size >> 20) if ibdata.exists() else 12
        orden = [str(exe), "--no-defaults", f"--datadir={self._copia}", f"--port={self.puerto}",
                 f"--bind-address={HOST}", "--skip-grant-tables", "--console",
                 # Lo mismo con lo que se crearon: el sistema en ibdata1 y el deshacer dentro de él.
                 f"--innodb-data-file-path=ibdata1:{megas}M:autoextend", "--innodb-undo-tablespaces=0",
                 "--innodb-buffer-pool-size=128M", "--max-allowed-packet=256M", "--event-scheduler=DISABLED",
                 "--character-set-server=utf8mb4", "--collation-server=utf8mb4_general_ci"]
        registro = self._copia / "ib_logfile0"
        if de_xampp and registro.exists():
            orden.append(f"--innodb-log-file-size={registro.stat().st_size}")   # su registro, tal cual
        return orden

    def _abrir_copia(self, datos: Path) -> None:
        intentos = [("Chimera", propio.programa("servidor"), False)]
        suyo = Path(self.origen.get("ejecutable") or "")
        if suyo.is_file():
            intentos.append((self.origen.get("nombre") or "XAMPP", suyo, True))
        fallos = []
        for quien, exe, de_xampp in intentos:
            if exe is None:
                continue
            self._copiar(datos)
            self.puerto = propio.libre(PUERTO_LECTOR)
            self.avance("abrir", f"Abriendo la copia con el motor de {quien}", 0, 1)
            try:
                self._proceso = _lanzar(self._orden(exe, de_xampp), str(exe.parent), HOST, self.puerto, espera=180,
                                        salida=propio.carpeta() / "lectura.log", consejo="mira lectura.log",
                                        aparte=False)
            except ErrorDeBase as e:
                fallos.append(f"con {quien}: {e.mensaje}")
                continue
            self.usuario, self.contrasena = "root", ""
            self.como = ("leída de una copia de sus archivos" if not de_xampp
                         else f"leída de una copia con el motor de {quien} (se había cerrado mal)")
            return
        _borrar(self._copia)
        raise ErrorDeBase("No se pudieron abrir sus archivos " + "; ".join(fallos or ["(falta el motor)"]))

    # ── leer ──
    def conectar(self):
        import pymysql
        try:
            return pymysql.connect(host=HOST, port=self.puerto, user=self.usuario, password=self.contrasena,
                                   charset="utf8mb4", connect_timeout=10, autocommit=True, program_name="Chimera DB")
        except pymysql.err.MySQLError as e:
            raise ErrorDeBase(propio.texto_de(e)) from None

    # ── cerrar ──
    def __exit__(self, *_):
        if self._proceso is not None:
            try:
                con = self.conectar()
                try:
                    with con.cursor() as c:
                        c.execute("SHUTDOWN")
                finally:
                    con.close()
            except Exception:
                pass
            try:
                self._proceso.wait(60)
            except subprocess.TimeoutExpired:
                self._proceso.kill()
                self._proceso.wait(10)
            self._proceso = None
            _borrar(self._copia)
        return False


def _sin_definer(linea: bytes) -> bytes:
    """Las vistas, rutinas y disparadores se crean con el usuario de Chimera. Las filas de
    datos (INSERT) no se miran: un texto con «DEFINER=» dentro se queda como está."""
    if linea.startswith(b"INSERT INTO") or b"DEFINER" not in linea:
        return linea
    return _DEFINER.sub(b"", linea)


def _errores(archivo: Path) -> list[str]:
    try:
        lineas = archivo.read_text(encoding="utf-8", errors="replace").strip().splitlines()
    except OSError:
        return []
    return list(dict.fromkeys(l.strip() for l in lineas if l.strip()))[:20]


def _tuberia(cnf_origen: Path, cnf_destino: Path, origen: str, destino: str, tablas: int,
             avance: Avance, cancelado, paso: float, pasos: int) -> list[str]:
    """Vuelca `origen` y lo carga en `destino` a la vez. Con --force en los dos: una vista
    rota (que nombra una tabla que ya no está, algo común) no para la importación; lo que
    falle vuelve como aviso. Devuelve esos avisos."""
    temporal = propio.carpeta() / "tmp"
    errores_volcado, errores_carga = temporal / f"{cnf_origen.stem}.volcado.txt", temporal / f"{cnf_origen.stem}.carga.txt"
    procesos = []
    try:
        with open(errores_volcado, "wb") as ev, open(errores_carga, "wb") as ec:
            try:
                volcado = subprocess.Popen([str(propio.programa("volcar")), f"--defaults-file={cnf_origen}",
                                            *propio.VOLCADO, "--force", origen], stdin=subprocess.DEVNULL,
                                           stdout=subprocess.PIPE, stderr=ev, creationflags=SIN_VENTANA)
                procesos.append(volcado)
                carga = subprocess.Popen([str(propio.programa("cliente")), f"--defaults-file={cnf_destino}",
                                          f"--database={destino}", *propio.CARGA, "--force"], stdin=subprocess.PIPE,
                                         stdout=subprocess.DEVNULL, stderr=ec, creationflags=SIN_VENTANA)
                procesos.append(carga)
            except OSError as e:
                for p in procesos:
                    p.kill()
                raise ErrorDeBase(f"No se pudieron lanzar las herramientas de MariaDB: {e}") from None
            hechas, cortada = 0, False
            try:
                for linea in volcado.stdout:
                    if cancelado():
                        raise ErrorDeBase("Cancelada.", cancelada=True)
                    if linea.startswith(b"-- Dumping data for table"):
                        hechas += 1
                        nombre = linea.split(b"`")[1].decode("utf-8", "replace") if b"`" in linea else ""
                        avance("importar", f"{origen} · {nombre} ({hechas} de {tablas})",
                               paso + min(hechas, tablas) / max(tablas, 1), pasos)
                    carga.stdin.write(_sin_definer(linea))
                carga.stdin.close()
            except OSError:
                cortada = True                  # la carga se cerró antes de tiempo: su error lo dice
            except BaseException:
                for p in procesos:
                    p.kill()
                    p.wait()
                raise
            finally:
                volcado.stdout.close()          # si la carga se cayó, el volcado se entera y termina
            codigo_volcado, codigo_carga = volcado.wait(), carga.wait()
        avisos = _errores(errores_volcado) + _errores(errores_carga)
    finally:
        errores_volcado.unlink(missing_ok=True)
        errores_carga.unlink(missing_ok=True)
    if cortada or (codigo_carga and not avisos) or (codigo_volcado and not avisos):
        raise ErrorDeBase("La importación se cortó: " + (" · ".join(avisos[-2:]) or
                                                         f"códigos {codigo_volcado}/{codigo_carga}"))
    return avisos


def _uno(consulta, sql: str, *parametros):
    with consulta.cursor() as c:
        c.execute(sql, parametros or None)
        return c.fetchall()


def _cuenta(con, base: str) -> dict:
    """Qué hay en una base: tablas, vistas, rutinas y disparadores (para comprobar la copia)."""
    tipos = dict(_uno(con, "SELECT TABLE_TYPE, COUNT(*) FROM information_schema.TABLES "
                           "WHERE TABLE_SCHEMA = %s GROUP BY TABLE_TYPE", base))
    return {"tablas": int(tipos.get("BASE TABLE", 0)) + int(tipos.get("SYSTEM VERSIONED", 0)),
            "vistas": int(tipos.get("VIEW", 0)),
            "rutinas": int(_uno(con, "SELECT COUNT(*) FROM information_schema.ROUTINES WHERE ROUTINE_SCHEMA = %s",
                                base)[0][0]),
            "disparadores": int(_uno(con, "SELECT COUNT(*) FROM information_schema.TRIGGERS "
                                          "WHERE TRIGGER_SCHEMA = %s", base)[0][0])}


_NOMBRES = {"tablas": ("tabla", "tablas"), "vistas": ("vista", "vistas"), "rutinas": ("rutina", "rutinas"),
            "disparadores": ("disparador", "disparadores")}


def importar(origen: dict, nombres: list[str], reemplazar: bool = False, clave: str | None = None,
             avance: Avance = nada, cancelado=nunca) -> dict:
    """Trae esas bases al servidor de Chimera (que se arranca si hace falta). Devuelve
    {como, resultados: [{origen, destino, ok, omitida, cuenta, avisos, error, copia}]}."""
    if not propio.creado():
        raise ErrorDeBase("Primero instala el servidor de Chimera.")
    if propio.programa("volcar") is None or propio.programa("cliente") is None:
        raise ErrorDeBase("Al motor le faltan mariadb-dump o mariadb: vuelve a instalarlo.")
    avance("arrancar", "Arrancando el servidor de Chimera", 0, 1)
    propio.arrancar()
    descripcion = f"{origen.get('nombre') or 'MySQL'} · {origen['datos']}"
    resultados = []
    with Lector(origen, clave, avance, cancelado) as lector:
        cnf_origen = propio.opciones(HOST, lector.puerto, lector.usuario, lector.contrasena)
        cnf_destino = propio.opciones(HOST, propio.puerto(), propio.USUARIO, propio.clave())
        fuente = lector.conectar()
        destino = propio.conectar()
        try:
            reales = _nombres_reales(fuente)
            aqui = {n.lower() for (n,) in _uno(destino, "SELECT SCHEMA_NAME FROM information_schema.SCHEMATA")}
            for paso, nombre in enumerate(nombres):
                if cancelado():
                    raise ErrorDeBase("Cancelada.", cancelada=True)
                resultados.append(_importar_una(fuente, destino, reales, aqui, nombre, reemplazar, cnf_origen,
                                                cnf_destino, descripcion, avance, cancelado, paso, len(nombres)))
        finally:
            fuente.close()
            destino.close()
            cnf_origen.unlink(missing_ok=True)
            cnf_destino.unlink(missing_ok=True)
            try:
                propio.bases()
            except ErrorDeBase:
                pass
    return {"como": lector.como, "resultados": resultados}


def _importar_una(fuente, destino, reales: dict, aqui: set, nombre: str, reemplazar: bool, cnf_origen: Path,
                  cnf_destino: Path, descripcion: str, avance: Avance, cancelado, paso: int, pasos: int) -> dict:
    r = {"origen": nombre, "destino": nombre, "ok": False, "omitida": False, "cuenta": {}, "avisos": [],
         "error": "", "copia": ""}
    real = reales.get(nombre.lower())
    if real is None:
        r["error"] = "No está en el origen."
        return r
    r["origen"] = r["destino"] = real
    if real.lower() in aqui and not reemplazar:
        r.update(omitida=True, error="Ya está en Chimera: marca «reemplazar» para traerla otra vez.")
        return r
    juego, orden = _uno(fuente, "SELECT DEFAULT_CHARACTER_SET_NAME, DEFAULT_COLLATION_NAME "
                                "FROM information_schema.SCHEMATA WHERE SCHEMA_NAME = %s", real)[0]
    juego, orden = propio.identificador(juego), propio.identificador(orden)
    esperado = _cuenta(fuente, real)
    anterior = None
    if real.lower() in aqui:
        avance("copiar", f"Guardando una copia de «{real}» antes de reemplazarla", paso, pasos)
        r["copia"] = str(propio.copia(real))
        anterior = _uno(destino, "SELECT DEFAULT_CHARACTER_SET_NAME, DEFAULT_COLLATION_NAME "
                                 "FROM information_schema.SCHEMATA WHERE SCHEMA_NAME = %s", real)[0]
        _uno(destino, f"DROP DATABASE {comillas(real)}")
    _uno(destino, f"CREATE DATABASE {comillas(real)} CHARACTER SET {juego} COLLATE {orden}")
    try:
        r["avisos"] = _tuberia(cnf_origen, cnf_destino, real, real, esperado["tablas"], avance, cancelado, paso, pasos)
    except BaseException as e:
        # Como estaba: sin la base a medias y, si se reemplazaba, con la de antes.
        _uno(destino, f"DROP DATABASE IF EXISTS {comillas(real)}")
        if anterior is not None:
            propio.restaurar(real, Path(r["copia"]), *anterior)
        if isinstance(e, ErrorDeBase) and not e.cancelada:
            r["error"] = e.mensaje
            return r
        raise
    aqui.add(real.lower())
    obtenido = _cuenta(destino, real)
    for clave_, (una, varias) in _NOMBRES.items():
        if obtenido[clave_] < esperado[clave_]:
            falta = esperado[clave_] - obtenido[clave_]
            r["avisos"].insert(0, f"Faltan {falta} {una if falta == 1 else varias} de {esperado[clave_]}.")
    r.update(ok=True, cuenta=obtenido)
    propio.anotar_importada(real, descripcion, obtenido["tablas"])
    return r
