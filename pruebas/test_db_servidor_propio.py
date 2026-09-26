"""
test_db_servidor_propio.py — el servidor de Chimera, sin XAMPP (`db/servidor_propio.py`,
`db/importar.py`, `ui/db_servidor.py`). Nada se descarga ni se arranca de verdad.

El zip de MariaDB es uno de mentira con su misma forma; la descarga, un `urlopen`
falso; mariadb-install-db, mariadb-dump y mariadb, procesos falsos. Se comprueba lo
que decide Chimera: qué sale del zip, que una descarga que no cuadra se tira, que
nunca se pisan datos, cómo se describe y se lee XAMPP, qué se le quita al volcado y
qué ve la ventana.
"""
from __future__ import annotations

import hashlib
import io
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.error
import zipfile
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QGuiApplication                         # noqa: E402

_app = QGuiApplication.instance() or QGuiApplication([])

from chimera.core.store import registry                           # noqa: E402
from chimera.db import conexiones, credenciales, destinos, importar, servidores_locales  # noqa: E402
from chimera.db import servidor_propio as propio                  # noqa: E402
from chimera.db.motores.base import ErrorDeBase                   # noqa: E402
from chimera.ui.db_bridge import DbBridge                         # noqa: E402
from chimera.ui.db_servidor import ServidorPuente                 # noqa: E402

from .test_db_puente import esperar                               # noqa: E402
from .test_db_servidores_locales import NO_ES_UN_PROGRAMA, puerto_libre, xampp_falso  # noqa: E402

RAIZ = f"mariadb-{propio.VERSION}-winx64/"


class ConHome(unittest.TestCase):
    def setUp(self) -> None:
        self.carpeta = Path(tempfile.mkdtemp(prefix="chimera_propio_"))
        self._home = mock.patch.object(registry, "HOME", self.carpeta / "home")
        self._home.start()
        credenciales.usar_memoria()

    def tearDown(self) -> None:
        self._home.stop()
        shutil.rmtree(self.carpeta, ignore_errors=True)

    def instalado(self, bases=(), puerto: int | None = None) -> None:
        """Como si ya estuviera instalado y creado (los .exe son de mentira: no se ejecutan)."""
        (propio.carpeta() / "motor" / "bin").mkdir(parents=True, exist_ok=True)
        for nombre in ("mariadbd.exe", "mariadb-install-db.exe", "mariadb-dump.exe", "mariadb.exe"):
            (propio.carpeta() / "motor" / "bin" / nombre).write_bytes(b"MZ")
        (propio.datos() / "mysql").mkdir(parents=True, exist_ok=True)
        propio._guardar(puerto=puerto or puerto_libre(), creado="2026-09-25T10:00:00",
                        bases=[{"nombre": b, "tablas": 2, "tamano": 4096} for b in bases])


def zip_de_mentira(ruta: Path, con_servidor: bool = True) -> Path:
    with zipfile.ZipFile(ruta, "w") as z:
        nombres = ["bin/mariadb-install-db.exe", "bin/mariadb-dump.exe", "bin/mariadb.exe", "bin/server.dll",
                   "bin/mariadb-test.exe", "bin/mariadbd.pdb", "share/english/errmsg.sys",
                   "lib/plugin/auth_ed25519.dll", "include/mysql.h", "README.md",
                   "share/../../../fuera.txt"]
        if con_servidor:
            nombres.append("bin/mariadbd.exe")
        for nombre in nombres:
            z.writestr(RAIZ + nombre, f"contenido de {nombre}")
    return ruta


# ── el motor ────────────────────────────────────────────────────────────────
class Motor(ConHome):
    def test_del_zip_sale_solo_lo_que_se_usa(self):
        avances = []
        propio.extraer(zip_de_mentira(self.carpeta / "m.zip"), lambda *a: avances.append(a))
        bin_ = propio.carpeta() / "motor" / "bin"
        self.assertEqual(sorted(p.name for p in bin_.iterdir()),
                         ["mariadb-dump.exe", "mariadb-install-db.exe", "mariadb.exe", "mariadbd.exe", "server.dll"])
        self.assertTrue((propio.carpeta() / "motor" / "share" / "english" / "errmsg.sys").is_file())
        self.assertTrue((propio.carpeta() / "motor" / "lib" / "plugin" / "auth_ed25519.dll").is_file())
        self.assertFalse((propio.carpeta() / "motor" / "include").exists())
        # Una ruta del zip que se saldría de la carpeta no se escribe en ningún sitio.
        self.assertEqual([p for p in self.carpeta.rglob("fuera.txt")], [])
        self.assertFalse((propio.carpeta() / "motor.nuevo").exists())
        self.assertTrue(propio.tiene_motor())
        self.assertEqual(avances[-1][2], avances[-1][3])

    def test_un_zip_sin_servidor_no_deja_nada(self):
        with self.assertRaises(ErrorDeBase):
            propio.extraer(zip_de_mentira(self.carpeta / "m.zip", con_servidor=False))
        self.assertFalse((propio.carpeta() / "motor").exists())
        self.assertFalse((propio.carpeta() / "motor.nuevo").exists())

    def test_un_zip_que_no_es_el_oficial_se_rechaza(self):
        with self.assertRaises(ErrorDeBase) as e:
            propio.comprobar_zip(zip_de_mentira(self.carpeta / "m.zip"))
        self.assertIn("huella", e.exception.mensaje)


class Respuesta(io.BytesIO):
    def __init__(self, datos: bytes):
        super().__init__(datos)
        self.headers = {"Content-Length": str(len(datos))}


class Descarga(ConHome):
    def test_lo_que_no_cuadra_con_la_huella_se_tira(self):
        with mock.patch("urllib.request.urlopen", side_effect=lambda *a, **k: Respuesta(b"otra cosa")):
            with self.assertRaises(ErrorDeBase) as e:
                propio.descargar()
        self.assertIn("archive.mariadb.org", e.exception.mensaje)
        self.assertIn("downloads.mariadb.org", e.exception.mensaje)
        self.assertEqual(list(propio.carpeta().glob("*.zip*")), [])

    def test_la_buena_se_guarda_y_no_se_baja_dos_veces(self):
        contenido = b"el zip" * 1000
        avances = []
        with mock.patch.object(propio, "SHA256", hashlib.sha256(contenido).hexdigest()), \
                mock.patch("urllib.request.urlopen", side_effect=lambda *a, **k: Respuesta(contenido)) as abrir:
            ruta = propio.descargar(lambda *a: avances.append(a))
            self.assertEqual(ruta.read_bytes(), contenido)
            propio.descargar()
            self.assertEqual(abrir.call_count, 1)
        self.assertIn("MB", avances[-1][1])
        self.assertEqual(avances[-1][2], len(contenido))

    def test_si_un_sitio_falla_prueba_el_otro(self):
        contenido = b"el zip"
        respuestas = [urllib.error.URLError("sin red"), Respuesta(contenido)]

        def abrir(*_a, **_k):
            r = respuestas.pop(0)
            if isinstance(r, Exception):
                raise r
            return r

        with mock.patch.object(propio, "SHA256", hashlib.sha256(contenido).hexdigest()), \
                mock.patch("urllib.request.urlopen", side_effect=abrir):
            self.assertEqual(propio.descargar().read_bytes(), contenido)

    def test_cancelar_no_deja_restos(self):
        with mock.patch("urllib.request.urlopen", side_effect=lambda *a, **k: Respuesta(b"x" * 10)):
            with self.assertRaises(ErrorDeBase) as e:
                propio.descargar(cancelado=lambda: True)
        self.assertTrue(e.exception.cancelada)
        self.assertEqual(list(propio.carpeta().glob("*.part")), [])


# ── crear ───────────────────────────────────────────────────────────────────
class Crear(ConHome):
    def setUp(self) -> None:
        super().setUp()
        (propio.carpeta() / "motor" / "bin").mkdir(parents=True)
        for nombre in ("mariadbd.exe", "mariadb-install-db.exe"):
            (propio.carpeta() / "motor" / "bin" / nombre).write_bytes(b"MZ")
        self.ordenes = []

    def _crea(self, orden, **_kw):
        self.ordenes.append(orden)
        (propio.datos() / "mysql").mkdir(parents=True)
        return subprocess.CompletedProcess(orden, 0, b"", b"")

    def test_nunca_pisa_datos_y_guarda_la_clave_en_windows(self):
        propio.datos().mkdir(parents=True)
        (propio.datos() / "de_antes.txt").write_text("no se toca", encoding="utf-8")
        puerto = puerto_libre()
        with mock.patch.object(propio.subprocess, "run", side_effect=self._crea):
            propio.crear(puerto)
        apartadas = list(propio.carpeta().glob("datos.fallido-*"))
        self.assertEqual(len(apartadas), 1)
        self.assertEqual((apartadas[0] / "de_antes.txt").read_text(encoding="utf-8"), "no se toca")
        self.assertTrue(propio.creado())
        self.assertEqual(propio.puerto(), puerto)
        clave = propio.clave()
        self.assertEqual(len(clave), 24)
        self.assertIn(f"--password={clave}", self.ordenes[0])
        self.assertIn(f"--port={puerto}", self.ordenes[0])
        self.assertEqual(propio.perfiles(), [])

    def test_si_mariadb_falla_dice_por_que(self):
        falla = subprocess.CompletedProcess([], 1, b"", b"[ERROR] el disco no deja\n")
        with mock.patch.object(propio.subprocess, "run", return_value=falla):
            with self.assertRaises(ErrorDeBase) as e:
                propio.crear(puerto_libre())
        self.assertIn("[ERROR] el disco no deja", e.exception.mensaje)
        self.assertFalse(propio.creado())

    def test_un_puerto_ocupado_se_dice_antes(self):
        with socket.socket() as ocupado:
            ocupado.bind(("127.0.0.1", 0))
            ocupado.listen(1)
            with mock.patch.object(propio.subprocess, "run", side_effect=self._crea):
                with self.assertRaises(ErrorDeBase) as e:
                    propio.crear(ocupado.getsockname()[1])
        self.assertIn("ya lo usa otro programa", e.exception.mensaje)
        self.assertEqual(self.ordenes, [])


class Configuracion(ConHome):
    def test_solo_escucha_en_este_equipo(self):
        propio._guardar(puerto=3399)
        propio.carpeta().mkdir(parents=True, exist_ok=True)
        propio._escribir_ini()
        texto = (propio.carpeta() / "chimera.ini").read_text(encoding="utf-8")
        self.assertIn("bind-address=127.0.0.1", texto)
        self.assertIn("port=3399", texto)
        self.assertIn(f'datadir="{str(propio.datos()).replace(chr(92), "/")}"', texto)

    def test_la_contrasena_va_en_un_archivo_y_escapada(self):
        ruta = propio.opciones("127.0.0.1", 3307, "root", 'a"b\\c')
        texto = ruta.read_text(encoding="utf-8")
        self.assertIn('password="a\\"b\\\\c"', texto)
        self.assertIn("skip-ssl", texto)
        self.assertIn("protocol=TCP", texto)

    def test_cambiar_el_puerto(self):
        self.instalado()
        with socket.socket() as ocupado:
            ocupado.bind(("127.0.0.1", 0))
            ocupado.listen(1)
            with self.assertRaises(ErrorDeBase):
                propio.cambiar_puerto(ocupado.getsockname()[1])
        libre = puerto_libre()
        propio.cambiar_puerto(libre)
        self.assertEqual(propio.puerto(), libre)


# ── sus bases, como conexiones ──────────────────────────────────────────────
class ComoConexiones(ConHome):
    def test_cada_base_es_una_conexion_que_no_se_guarda(self):
        self.instalado(["examenes"], puerto=3307)
        perfil = conexiones.perfil("chimera-examenes")
        self.assertIsNotNone(perfil)
        self.assertTrue(perfil["propio"] and perfil["recordada"])
        self.assertEqual(perfil["ruta"], "mysql://root@127.0.0.1:3307/examenes#chimera-examenes")
        self.assertEqual(conexiones.nombre_motor(perfil), "Chimera")
        self.assertFalse((registry.HOME / "db_conexiones.json").exists())
        r = conexiones.guardar({**{k: perfil[k] for k in ("id", "motor", "host", "puerto", "base", "usuario")}})
        self.assertFalse(r["ok"])
        # CODE también puede ejecutar un .sql contra ella.
        self.assertIn("chimera-examenes", [d.get("id") for d in destinos.listar("")])

    def test_sin_servidor_creado_no_hay_ninguna(self):
        propio._guardar(bases=[{"nombre": "examenes", "tablas": 1, "tamano": 1}])
        self.assertEqual([p for p in conexiones.leer() if p["propio"]], [])


# ── leer XAMPP ──────────────────────────────────────────────────────────────
def datos_de_xampp(ruta: Path) -> Path:
    (ruta / "mysql").mkdir(parents=True)
    (ruta / "ibdata1").write_bytes(b"\0" * 64)
    for carpeta, archivos in {"phpmyadmin": {"db.opt": 5}, "#innodb_temp": {"t.ibt": 5}, "vacia": {},
                              "tienda": {"db.opt": 10, "clientes.frm": 20, "clientes.ibd": 100, "pedidos.frm": 20},
                              "mi@002dbase": {"db.opt": 10}}.items():
        (ruta / carpeta).mkdir()
        for nombre, tamano in archivos.items():
            (ruta / carpeta / nombre).write_bytes(b"x" * tamano)
    return ruta


class Xampp(ConHome):
    def test_nombre_de_su_carpeta(self):
        self.assertEqual(importar.nombre_de_carpeta("mi@002dbase"), "mi-base")
        self.assertEqual(importar.nombre_de_carpeta("tienda"), "tienda")

    def test_describe_sus_bases(self):
        d = importar.describir(str(datos_de_xampp(self.carpeta / "data")))
        self.assertTrue(d["ok"])
        self.assertEqual([(b["nombre"], b["carpeta"], b["tablas"]) for b in d["bases"]],
                         [("mi-base", "mi@002dbase", 0), ("tienda", "tienda", 2)])
        self.assertEqual(d["bases"][1]["tamano"], 150)
        self.assertFalse(d["enMarcha"])
        self.assertIn("copia", d["lectura"])

    def test_una_carpeta_que_no_es_de_datos(self):
        self.assertFalse(importar.describir(str(self.carpeta))["ok"])

    def test_en_marcha_por_su_pid(self):
        datos = datos_de_xampp(self.carpeta / "data")
        self.assertFalse(importar.en_marcha(datos, 0))
        # Un .pid de un proceso que no es un mysqld (este Python): no cuenta…
        (datos / "mysql.pid").write_text(str(os.getpid()), encoding="ascii")
        self.assertFalse(importar.en_marcha(datos, 0))
        # …salvo que su puerto escuche (XAMPP como servicio: Windows no deja mirar el proceso).
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            s.listen(1)
            self.assertTrue(importar.en_marcha(datos, s.getsockname()[1]))

    def test_xampp_encontrado_con_su_carpeta_de_datos(self):
        raiz = xampp_falso(self.carpeta / "xampp", 3306)
        with open(raiz / "mysql" / "bin" / "my.ini", "a", encoding="utf-8") as f:
            f.write(f'datadir="{(self.carpeta / "d").as_posix()}"\n')
        hallado = servidores_locales.instalaciones([str(raiz)])[0]
        self.assertEqual(Path(hallado["datos"]), self.carpeta / "d")
        self.assertEqual(hallado["puerto"], 3306)

    def test_lo_que_no_se_copia_para_leer(self):
        for nombre in ("mysql.pid", "mysql_error.log", "ibtmp1", "my.ini", "mysql-bin.000001", "PC.err"):
            self.assertTrue(importar._NO_SE_COPIA.match(nombre), nombre)
        for nombre in ("ibdata1", "ib_logfile0", "aria_log.00000001", "aria_log_control", "ib_buffer_pool"):
            self.assertFalse(importar._NO_SE_COPIA.match(nombre), nombre)


class SinDefiner(unittest.TestCase):
    def test_vistas_disparadores_rutinas_y_eventos(self):
        casos = {
            b"/*!50013 DEFINER=`root`@`localhost` SQL SECURITY DEFINER */\n": b"/*!50013 SQL SECURITY DEFINER */\n",
            b"/*!50017 DEFINER=`app`@`%`*/ /*!50003 TRIGGER t\n": b"/*!50017*/ /*!50003 TRIGGER t\n",
            b"CREATE DEFINER=`root`@`localhost` PROCEDURE `p`()\n": b"CREATE PROCEDURE `p`()\n",
            b"/*!50106 CREATE*/ /*!50117 DEFINER='pma'@'localhost'*/ /*!50106 EVENT e\n":
                b"/*!50106 CREATE*/ /*!50117*/ /*!50106 EVENT e\n",
        }
        for antes, despues in casos.items():
            self.assertEqual(importar._sin_definer(antes), despues)

    def test_los_datos_no_se_tocan(self):
        fila = b"INSERT INTO `t` VALUES (1,'DEFINER=`x`@`y`');\n"
        self.assertEqual(importar._sin_definer(fila), fila)


class Proceso:
    """Un mariadb-dump o un mariadb de mentira (ver `Tuberia`)."""

    def __init__(self, salida: bytes = b"", error: bytes = b"", codigo: int = 0, stderr=None, rota: bool = False):
        self.stdout = io.BytesIO(salida)
        self.recibido = b""
        self.matado = False
        self._codigo = codigo
        if stderr is not None and error:
            stderr.write(error)
        proceso = self

        class Entrada(io.BytesIO):
            def write(self, datos):
                if rota:
                    raise BrokenPipeError()
                proceso.recibido += datos
                return len(datos)

        self.stdin = Entrada()

    def wait(self, *_a):
        return self._codigo

    def kill(self):
        self.matado = True


class Tuberia(ConHome):
    VOLCADO = (b"-- Table structure for table `clientes`\n", b"CREATE TABLE `clientes` (id int);\n",
               b"-- Dumping data for table `clientes`\n", b"INSERT INTO `clientes` VALUES (1,'DEFINER=`x`@`y`');\n",
               b"/*!50013 DEFINER=`root`@`localhost` SQL SECURITY DEFINER */\n",
               b"-- Dumping data for table `pedidos`\n")

    def correr(self, carga_rota=False, cancelado=propio.nunca):
        self.procesos = {}

        def popen(orden, **kw):
            if orden[0].endswith("dump"):
                p = Proceso(b"".join(self.VOLCADO), b"mariadb-dump: Couldn't execute 'SHOW FIELDS FROM `v`'\n",
                            2, kw.get("stderr"))
            else:
                p = Proceso(error=b"ERROR 1146 (42S02) at line 9: Table 'x' doesn't exist\n", codigo=1,
                            stderr=kw.get("stderr"), rota=carga_rota)
            self.procesos["volcado" if orden[0].endswith("dump") else "carga"] = p
            return p

        avances = []
        cnf = propio.opciones("127.0.0.1", 1, "root", "")
        with mock.patch.object(propio, "programa", side_effect=lambda que: Path("mariadb-dump" if que == "volcar" else "mariadb")), \
                mock.patch.object(importar.subprocess, "Popen", side_effect=popen):
            avisos = importar._tuberia(cnf, cnf, "tienda", "tienda", 2, lambda *a: avances.append(a), cancelado, 0, 1)
        return avisos, avances

    def test_carga_lo_volcado_sin_definer_y_junta_los_avisos(self):
        avisos, avances = self.correr()
        recibido = self.procesos["carga"].recibido
        self.assertIn(b"INSERT INTO `clientes` VALUES (1,'DEFINER=`x`@`y`');", recibido)
        self.assertIn(b"/*!50013 SQL SECURITY DEFINER */", recibido)
        self.assertNotIn(b"`root`@`localhost`", recibido)
        self.assertEqual([a[1] for a in avances], ["tienda · clientes (1 de 2)", "tienda · pedidos (2 de 2)"])
        self.assertEqual(avisos, ["mariadb-dump: Couldn't execute 'SHOW FIELDS FROM `v`'",
                                  "ERROR 1146 (42S02) at line 9: Table 'x' doesn't exist"])
        self.assertEqual(list((propio.carpeta() / "tmp").glob("*.txt")), [])

    def test_si_la_carga_se_cae_se_dice(self):
        with self.assertRaises(ErrorDeBase) as e:
            self.correr(carga_rota=True)
        self.assertIn("se cortó", e.exception.mensaje)

    def test_cancelar_corta_los_dos(self):
        with self.assertRaises(ErrorDeBase) as e:
            self.correr(cancelado=lambda: True)
        self.assertTrue(e.exception.cancelada)
        self.assertTrue(self.procesos["volcado"].matado and self.procesos["carga"].matado)


# ── lo que ve la ventana ────────────────────────────────────────────────────
class Puente(ConHome):
    def setUp(self) -> None:
        super().setUp()
        self.puente = ServidorPuente()
        self.terminados, self.avances = [], []
        self.puente.terminado.connect(lambda q, r: self.terminados.append((q, dict(r))))
        self.puente.avance.connect(lambda *a: self.avances.append(a))

    def test_una_tarea_a_la_vez_y_su_error_tal_cual(self):
        def arrancar():
            time.sleep(0.3)
            raise ErrorDeBase("no arranca: el puerto está ocupado")

        with mock.patch.object(propio, "arrancar", side_effect=arrancar):
            self.assertTrue(self.puente.arrancar())
            self.assertFalse(self.puente.apagar())
            self.assertEqual(self.puente.ocupado(), "arrancar")
            self.assertTrue(esperar(lambda: self.terminados, 10))
        que, r = self.terminados[0]
        self.assertEqual((que, r["ok"], r["error"]), ("arrancar", False, "no arranca: el puerto está ocupado"))
        self.assertEqual(self.puente.ocupado(), "")

    def test_el_avance_llega_y_pide_la_clave_de_xampp(self):
        def importa(origen, carpetas, reemplazar, clave, avance, cancelado):
            for i in range(3):
                avance("importar", f"tienda · tabla {i}", i + 1, 3)
                time.sleep(0.1)
            raise importar.PideClave("XAMPP pide contraseña")

        with mock.patch.object(importar, "importar", side_effect=importa):
            self.assertTrue(self.puente.importar({"datos": "x"}, ["tienda"], False, "", False))
            self.assertTrue(esperar(lambda: self.terminados, 10))
        self.assertTrue(self.avances)
        self.assertTrue(self.avances[-1][1].startswith("tienda · tabla"))
        self.assertTrue(self.terminados[0][1]["pideClave"])

    def test_al_cerrar_se_corta_lo_que_haya_en_marcha(self):
        vio_cancelar = threading.Event()

        def importa(origen, carpetas, reemplazar, clave, avance, cancelado):
            while not cancelado():
                time.sleep(0.05)
            vio_cancelar.set()
            raise ErrorDeBase("Cancelada.", cancelada=True)

        with mock.patch.object(importar, "importar", side_effect=importa):
            self.puente.importar({"datos": "x"}, ["tienda"], False, "", False)
            inicio = time.monotonic()
            self.puente.al_cerrar()
        self.assertTrue(vio_cancelar.is_set())
        self.assertLess(time.monotonic() - inicio, 5)


class ConElPuenteDeDb(ConHome):
    def setUp(self) -> None:
        super().setUp()
        self.puente = DbBridge()
        self.llegado = {}
        self.puente.servidorApagado.connect(lambda r, i, d: self.llegado.__setitem__("apagado", (i, dict(d))))
        self.puente.conexionFallida.connect(lambda r, m: self.llegado.__setitem__("fallo", m))

    def tearDown(self) -> None:
        self.puente.cerrar_todo()
        super().tearDown()

    def test_una_base_propia_arranca_su_servidor_y_si_no_puede_lo_dice(self):
        self.instalado(["examenes"])
        info = self.puente.conectar("chimera-examenes", "")
        self.assertTrue(info["ok"] and info["propio"])
        self.assertEqual(info["motorNombre"], "Chimera")
        # Su «mariadbd.exe» es de mentira: el arranque falla y se dice (nada de «el panel de XAMPP»).
        with mock.patch.object(servidores_locales.subprocess, "Popen", side_effect=NO_ES_UN_PROGRAMA):
            self.assertTrue(esperar(lambda: self.llegado, 20))
        self.assertNotIn("apagado", self.llegado)
        self.assertIn("No se pudo arrancar el servidor", self.llegado["fallo"])

    def test_xampp_apagado_ofrece_abrirla_con_chimera(self):
        puerto = puerto_libre()
        raiz = xampp_falso(self.carpeta / "xampp", puerto)
        self.instalado(["examenes"])
        perfil = conexiones.guardar({"motor": "mysql", "nombre": "SIGI", "host": "localhost", "puerto": puerto,
                                     "base": "Examenes", "usuario": "root", "sin_clave": True})
        with mock.patch.object(servidores_locales, "RAICES", (str(raiz),)):
            self.puente.conectar(perfil["id"], "")
            self.assertTrue(esperar(lambda: self.llegado, 15))
        ident, datos = self.llegado["apagado"]
        self.assertEqual((ident, datos["base"], datos["copia"]), (perfil["id"], "Examenes", "examenes"))
        self.assertTrue(datos["chimeraCreado"])
        self.assertEqual(Path(datos["datos"]), raiz / "mysql" / "data")
        # De dónde se importa: la instalación de XAMPP, no la conexión (que se llama «SIGI»).
        self.assertEqual((datos["origen"]["nombre"], Path(datos["origen"]["datos"])), ("XAMPP", raiz / "mysql" / "data"))


if __name__ == "__main__":
    unittest.main()
