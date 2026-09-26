"""
test_db_servidores_locales.py — el MySQL de XAMPP apagado: encontrarlo, arrancarlo y
decirlo claro en vez del error del controlador.

Nunca el XAMPP de verdad: uno falso en una carpeta temporal, y como «servidor» un
Python que escucha en un puerto libre de esta máquina.
"""
from __future__ import annotations

import os
import shutil
import socket
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QGuiApplication                         # noqa: E402

_app = QGuiApplication.instance() or QGuiApplication([])

from chimera.core.store import registry                           # noqa: E402
from chimera.db import conexiones, credenciales, servidores_locales  # noqa: E402
from chimera.db.motores.base import ErrorDeBase                   # noqa: E402
from chimera.ui.db_bridge import DbBridge                         # noqa: E402

from .test_db_puente import esperar                               # noqa: E402

SERVIDOR = """import socket, sys, time
s = socket.socket(); s.bind(("127.0.0.1", int(sys.argv[1]))); s.listen(5)
print("escuchando", flush=True)
while True:
    time.sleep(1)
"""
FALLA = 'import sys; print("[ERROR] Do you already have another mysqld server running on port: 3306 ?"); sys.exit(1)\n'
#: Lo que da Windows al lanzar un .exe que no es un programa. Se simula: lanzarlo de verdad
#: abría la ventana de «aplicación de 16 bits» en la pantalla de quien pasa las pruebas.
NO_ES_UN_PROGRAMA = OSError(193, "no es una aplicación Win32 válida")


def puerto_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def xampp_falso(raiz: Path, puerto: int) -> Path:
    (raiz / "mysql" / "bin").mkdir(parents=True)
    (raiz / "mysql" / "bin" / "mysqld.exe").write_bytes(b"MZ no es un programa de verdad")
    (raiz / "mysql" / "bin" / "my.ini").write_text(
        f"[client]\nport=3306\n\n[mysqld]\nport={puerto}\nbasedir=\"{raiz.as_posix()}/mysql\"\n", encoding="utf-8")
    return raiz


class ConHome(unittest.TestCase):
    def setUp(self) -> None:
        self.carpeta = Path(tempfile.mkdtemp(prefix="chimera_local_"))
        self._home = mock.patch.object(registry, "HOME", self.carpeta / "home")
        self._home.start()
        credenciales.usar_memoria()
        self.procesos = []

    def tearDown(self) -> None:
        for p in self.procesos:
            p.kill()
            p.wait(5)
        self._home.stop()
        shutil.rmtree(self.carpeta, ignore_errors=True)


class Encontrar(ConHome):
    def test_es_de_esta_maquina(self):
        for host in ("localhost", "127.0.0.1", "::1", "LocalHost "):
            self.assertTrue(servidores_locales.es_local(host), host)
        self.assertFalse(servidores_locales.es_local("db.example.com"))

    def test_el_xampp_que_sirve_ese_puerto(self):
        raiz = xampp_falso(self.carpeta / "xampp", 3307)
        hallado = servidores_locales.encontrar("mysql", 3307, [str(raiz)])
        self.assertEqual((hallado["nombre"], hallado["carpeta"], hallado["puerto"]), ("XAMPP", str(raiz), 3307))
        # El puerto de [mysqld], no el de [client]; y XAMPP no trae PostgreSQL.
        self.assertIsNone(servidores_locales.encontrar("mysql", 3306, [str(raiz)]))
        self.assertIsNone(servidores_locales.encontrar("postgres", 3307, [str(raiz)]))
        self.assertIsNone(servidores_locales.encontrar("mysql", 3307, [str(self.carpeta / "no")]))

    def test_la_misma_orden_que_su_mysql_start_bat(self):
        raiz = xampp_falso(self.carpeta / "xampp", 3306)
        orden = servidores_locales.orden_de(servidores_locales.encontrar("mysql", 3306, [str(raiz)]))
        self.assertEqual(orden[1:], ["--defaults-file=" + os.path.join("mysql", "bin", "my.ini"), "--standalone"])


class Arrancar(ConHome):
    def test_arranca_y_espera_a_que_escuche(self):
        puerto = puerto_libre()
        guion = self.carpeta / "servidor.py"
        guion.write_text(SERVIDOR, encoding="utf-8")
        self.assertFalse(servidores_locales.escucha("localhost", puerto))
        proceso = servidores_locales.arrancar([sys.executable, str(guion), str(puerto)], str(self.carpeta),
                                              "localhost", puerto, espera=20)
        self.procesos.append(proceso)
        self.assertTrue(servidores_locales.escucha("localhost", puerto))

    def test_si_se_cierra_al_arrancar_dice_por_que(self):
        guion = self.carpeta / "falla.py"
        guion.write_text(FALLA, encoding="utf-8")
        with self.assertRaises(ErrorDeBase) as e:
            servidores_locales.arrancar([sys.executable, str(guion)], str(self.carpeta), "localhost",
                                        puerto_libre(), espera=20)
        self.assertIn("another mysqld server running", e.exception.mensaje)

    def test_asegurar_no_hace_nada_si_ya_escucha_o_no_es_local(self):
        with mock.patch.object(servidores_locales, "arrancar") as arrancar:
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                s.listen(1)
                raiz = xampp_falso(self.carpeta / "xampp", s.getsockname()[1])
                servidores_locales.asegurar({"motor": "mysql", "host": "localhost", "puerto": s.getsockname()[1]},
                                            [str(raiz)])
            servidores_locales.asegurar({"motor": "mysql", "host": "db.example.com", "puerto": 3306}, [str(raiz)])
        arrancar.assert_not_called()

    def test_apagado_lo_dice_claro(self):
        puerto = puerto_libre()
        self.assertEqual(servidores_locales.apagado({"motor": "mysql", "host": "localhost", "puerto": puerto}),
                         f"MySQL no está en marcha en localhost:{puerto}.")
        self.assertEqual(servidores_locales.apagado({"motor": "mysql", "host": "db.example.com", "puerto": 3306}), "")


class Puente(ConHome):
    """La conexión de la captura: MySQL en esta máquina, con XAMPP apagado."""

    def setUp(self) -> None:
        super().setUp()
        self.puerto = puerto_libre()
        self.raiz = xampp_falso(self.carpeta / "xampp", self.puerto)
        self._raices = mock.patch.object(servidores_locales, "RAICES", (str(self.raiz),))
        self._raices.start()
        self.perfil = conexiones.guardar({"motor": "mysql", "nombre": "SIGI", "host": "localhost",
                                          "puerto": self.puerto, "base": "examenes", "usuario": "root",
                                          "sin_clave": True})
        self.puente = DbBridge()
        self.llegado = {}
        self.puente.servidorApagado.connect(lambda r, i, d: self.llegado.__setitem__("apagado", (i, dict(d))))
        self.puente.conexionFallida.connect(lambda r, m: self.llegado.__setitem__("fallo", m))

    def tearDown(self) -> None:
        self.puente.cerrar_todo()
        self._raices.stop()
        super().tearDown()

    def test_apagado_ofrece_arrancarlo_en_vez_del_error(self):
        self.assertTrue(self.puente.conectar(self.perfil["id"], "")["ok"])
        self.assertTrue(esperar(lambda: self.llegado, 15))
        self.assertNotIn("fallo", self.llegado)
        ident, datos = self.llegado["apagado"]
        self.assertEqual((ident, datos["nombre"], datos["carpeta"]), (self.perfil["id"], "SIGI", str(self.raiz)))
        self.assertEqual(datos["texto"], f"MySQL no está en marcha en localhost:{self.puerto}.")

    def test_arrancar_y_recordarlo(self):
        self.puente.prepararArranque(self.perfil["id"], True)
        self.assertTrue(conexiones.perfil(self.perfil["id"])["arrancar_local"])
        # El «mysqld.exe» del XAMPP falso no es un programa: el arranque falla y se dice por qué
        # (no se vuelve a ofrecer arrancarlo, que sería un bucle).
        with mock.patch.object(servidores_locales.subprocess, "Popen", side_effect=NO_ES_UN_PROGRAMA):
            self.puente.conectar(self.perfil["id"], "")
            self.assertTrue(esperar(lambda: self.llegado, 20))
        self.assertNotIn("apagado", self.llegado)
        self.assertIn("No se pudo arrancar el servidor", self.llegado["fallo"])

    def test_sin_xampp_lo_dice_claro(self):
        with mock.patch.object(servidores_locales, "RAICES", (str(self.carpeta / "no"),)):
            self.puente.conectar(self.perfil["id"], "")
            self.assertTrue(esperar(lambda: self.llegado, 15))
        self.assertTrue(self.llegado["fallo"].startswith(f"MySQL no está en marcha en localhost:{self.puerto}."))
        self.assertIn("XAMPP", self.llegado["fallo"])

    def test_editar_la_conexion_no_olvida_que_se_arranca_sola(self):
        conexiones.marcar_arranque(self.perfil["id"], True)
        conexiones.guardar({**{k: v for k, v in self.perfil.items() if k not in ("ok", "ruta", "arrancar_local")},
                            "nombre": "SIGI local"})
        self.assertTrue(conexiones.perfil(self.perfil["id"])["arrancar_local"])


class ArrancaDeVerdad(ConHome):
    """Con un «mysqld» que sí arranca (un Python que escucha): la conexión espera a que
    esté en marcha y sigue (aquí falla después porque no es un MySQL de verdad)."""

    def test_arranca_antes_de_conectar(self):
        puerto = puerto_libre()
        guion = self.carpeta / "servidor.py"
        guion.write_text(SERVIDOR, encoding="utf-8")
        raiz = xampp_falso(self.carpeta / "xampp", puerto)
        perfil = {"motor": "mysql", "host": "localhost", "puerto": puerto}
        arrancados = []

        def orden_de(instalacion):
            return [sys.executable, str(guion), str(puerto)]

        original = servidores_locales.arrancar

        def arrancar(*args, **kw):
            proceso = original(*args, **kw)
            arrancados.append(proceso)
            return proceso

        with mock.patch.object(servidores_locales, "orden_de", orden_de), \
                mock.patch.object(servidores_locales, "arrancar", arrancar):
            inicio = time.monotonic()
            servidores_locales.asegurar(perfil, [str(raiz)])
        self.procesos.extend(arrancados)
        self.assertEqual(len(arrancados), 1)
        self.assertTrue(servidores_locales.escucha("localhost", puerto))
        self.assertLess(time.monotonic() - inicio, 20)


if __name__ == "__main__":
    unittest.main()
