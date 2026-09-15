"""
test_renombrar_proyecto.py — renombrar un proyecto de verdad (su carpeta en
disco), encontrarlo si se renombró en el Explorador y avisar a las apps.

Todo en carpetas temporales, con el registro y las preferencias desviados; los
avisos a CODE y ANÁLISIS se capturan en vez de mandarse (irían a las reales).
"""
from __future__ import annotations

import contextlib
import io
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QGuiApplication                     # noqa: E402

from chimera.cli.main import main as cli                      # noqa: E402
from chimera.core.store import Repository, registry           # noqa: E402
from chimera.ui import archivos_proyecto as archivos          # noqa: E402
from chimera.ui import bridge as puente                       # noqa: E402
from chimera.ui.launcher_bridge import LauncherBridge         # noqa: E402

from .util import escribir                                    # noqa: E402

CARTAS = {
    "servidor.py": "import socket\n\nfrom juego.baraja import Baraja\n",
    "cliente.py": "import socket\n",
    "juego/__init__.py": "",
    "juego/baraja.py": "class Baraja:\n    pass\n",
    "juego/reglas.py": "from juego.baraja import Baraja\n",
}


class Biblioteca(unittest.TestCase):
    """Un proyecto indexado en `Descargas/Eje3_Ajedrez_Sockets`, como en la captura."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QGuiApplication.instance() or QGuiApplication([])

    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="chimera_renombrar_"))
        self.home = self.base / "home"
        self.descargas = self.base / "Descargas"
        self.raiz = escribir(self.descargas / "Eje3_Ajedrez_Sockets", CARTAS)
        self._parches = [mock.patch.object(registry, "HOME", self.home),
                         mock.patch.object(registry, "STORE", self.home / "proyectos"),
                         mock.patch.object(registry, "REGISTRY_FILE", self.home / "proyectos.json"),
                         mock.patch.object(puente, "_LAUNCHER_PREFS_FILE", self.home / "launcher_prefs.json"),
                         mock.patch.object(LauncherBridge, "_avisar_apps", self._capturar)]
        for p in self._parches:
            p.start()
        self.mensajes: list[dict] = []
        with contextlib.redirect_stdout(io.StringIO()):          # el indexado cuenta lo que hace
            cli(["index", str(self.raiz), "Cartas"])
        self.lanzador = LauncherBridge(None)

    def tearDown(self) -> None:
        self.lanzador._poll.stop()
        for p in self._parches:
            p.stop()
        shutil.rmtree(self.base, ignore_errors=True)

    def _capturar(self, mensaje, roles=("analysis", "code")):
        self.mensajes.append(dict(mensaje, roles=list(roles)))


class RenombrarProyecto(Biblioteca):
    def test_la_carpeta_cambia_en_disco_y_todo_la_sigue(self):
        puente._save_launcher_prefs({"recentCode": [{"kind": "project", "value": "Cartas"},
                                                    {"kind": "folder", "value": str(self.raiz / "juego")}],
                                     "lastCodeKind": "folder", "lastCodeValue": str(self.raiz)})
        r = self.lanzador.renameProject("Cartas", "Cartas en red", True)
        nueva = self.descargas / "Cartas en red"
        self.assertTrue(r["ok"], r)
        self.assertTrue(r["carpeta"])
        self.assertFalse(self.raiz.exists())
        self.assertTrue((nueva / "juego" / "baraja.py").is_file())
        proyecto = registry.get("Cartas en red")
        self.assertIsNone(registry.get("Cartas"))
        self.assertEqual(Path(proyecto.root), nueva.resolve())
        # El índice guarda su raíz: CODE y ANÁLISIS buscaban los archivos en la vieja.
        with Repository(proyecto.db_path) as repo:
            self.assertEqual(Path(repo.root()), nueva.resolve())
        prefs = puente._load_launcher_prefs()
        self.assertEqual(prefs["recentCode"][0]["value"], "Cartas en red")
        self.assertEqual(Path(prefs["recentCode"][1]["value"]), nueva.resolve() / "juego")
        self.assertEqual(Path(prefs["lastCodeValue"]), nueva.resolve())
        self.assertEqual([(m["cmd"], m["viejo"], m["nuevo"]) for m in self.mensajes],
                         [("proyectoMovido", "Cartas", "Cartas en red")])
        self.assertEqual(Path(self.mensajes[0]["raizNueva"]), nueva.resolve())

    def test_sin_la_casilla_solo_cambia_el_nombre(self):
        r = self.lanzador.renameProject("Cartas", "Otro", False)
        self.assertTrue(r["ok"] and not r["carpeta"], r)
        self.assertTrue(self.raiz.is_dir())
        self.assertEqual(Path(registry.get("Otro").root), self.raiz.resolve())

    def test_mismo_nombre_pero_la_carpeta_se_llama_distinto(self):
        r = self.lanzador.renameProject("Cartas", "Cartas", True)
        self.assertTrue(r["ok"] and r["carpeta"], r)
        self.assertTrue((self.descargas / "Cartas").is_dir())

    def test_nombre_ocupado_o_no_valido_no_toca_el_disco(self):
        escribir(self.descargas / "otro", {"a.py": "x = 1\n"})
        with contextlib.redirect_stdout(io.StringIO()):
            cli(["index", str(self.descargas / "otro"), "Otro"])
        for nombre in ("otro", "con", "mal:nombre", "punto."):
            r = self.lanzador.renameProject("Cartas", nombre, True)
            self.assertFalse(r["ok"], nombre)
            self.assertTrue(self.raiz.is_dir(), nombre)
            self.assertIsNotNone(registry.get("Cartas"), nombre)
        self.assertEqual(self.mensajes, [])

    @unittest.skipUnless(sys.platform == "win32", "el bloqueo de carpetas es de Windows")
    def test_si_algo_la_usa_se_explica_y_no_cambia_nada(self):
        with open(self.raiz / "servidor.py", encoding="utf-8"):
            r = self.lanzador.renameProject("Cartas", "Cartas en red", True)
        self.assertFalse(r["ok"])
        self.assertIn("usando", r["error"])
        self.assertTrue(self.raiz.is_dir())
        self.assertIsNotNone(registry.get("Cartas"))
        self.assertEqual(self.mensajes, [])

    def test_avisa_de_un_entorno_virtual(self):
        escribir(self.raiz, {".venv/pyvenv.cfg": "home = C:\\Python313\n"})
        r = self.lanzador.renameProject("Cartas", "Cartas2", True)
        self.assertTrue(r["ok"])
        self.assertIn(".venv", r["aviso"])

    def test_la_sesion_abierta_se_reabre_con_la_raiz_nueva(self):
        proyectos = puente.ProjectsBridge(puente.Session())
        self.assertTrue(proyectos.open("Cartas"))
        self.lanzador.renameProject("Cartas", "Cartas en red", True)
        proyectos.movido("Cartas", "Cartas en red")
        self.assertEqual(proyectos.current, "Cartas en red")
        self.assertEqual(proyectos._session.view.root, (self.descargas / "Cartas en red").resolve())
        proyectos._session.close()


class RenombradaFuera(Biblioteca):
    def test_renombrada_en_el_explorador_se_encuentra_sola(self):
        escribir(self.descargas / "otra cosa", {"notas.txt": "hola\n"})
        movida = self.descargas / "Cartas"
        self.raiz.rename(movida)
        lista = self.lanzador.projects()
        self.assertTrue(lista[0]["exists"], lista)
        self.assertEqual(Path(lista[0]["root"]), movida.resolve())
        self.app.processEvents()                    # el aviso y las preferencias van un instante después
        self.assertEqual(self.mensajes[0]["cmd"], "proyectoMovido")

    def test_dos_copias_iguales_no_se_adivinan(self):
        shutil.copytree(self.raiz, self.descargas / "copia 1")
        self.raiz.rename(self.descargas / "copia 2")
        self.assertIsNone(registry.buscar_carpeta_movida(registry.get("Cartas")))
        self.assertFalse(self.lanzador.projects()[0]["exists"])

    def test_reubicar_a_mano_actualiza_el_indice_y_avisa(self):
        movida = self.base / "otra_unidad" / "Cartas"
        movida.parent.mkdir()
        self.raiz.rename(movida)
        self.assertTrue(self.lanzador.relocateProject("Cartas", movida.as_uri()))
        with Repository(registry.get("Cartas").db_path) as repo:
            self.assertEqual(Path(repo.root()), movida.resolve())
        self.assertEqual(self.mensajes[-1]["cmd"], "proyectoMovido")


class Archivos(Biblioteca):
    def test_renombrar_un_archivo_avisa_a_code_con_rutas_absolutas(self):
        r = self.lanzador.renameEntry(str(self.raiz), "juego/reglas.py", "normas.py")
        self.assertTrue(r["ok"], r)
        self.assertTrue((self.raiz / "juego" / "normas.py").is_file())
        mensaje = self.mensajes[-1]
        self.assertEqual((mensaje["cmd"], mensaje["roles"]), ("rutaMovida", ["code"]))
        self.assertEqual(Path(mensaje["de"]), self.raiz / "juego" / "reglas.py")
        self.assertEqual(Path(mensaje["a"]), self.raiz / "juego" / "normas.py")

    def test_la_ruta_se_copia_como_la_escribe_windows(self):
        self.assertEqual(self.lanzador.rutaNativa(self.raiz.as_posix() + "/juego/baraja.py"),
                         str(self.raiz / "juego" / "baraja.py"))
        self.assertEqual(self.lanzador.rutaNativa(""), "")

    def test_la_carpeta_raiz_con_nombres_de_windows(self):
        with self.assertRaises(ValueError):
            archivos.renombrar_raiz(self.raiz, "aux.txt")
        with self.assertRaises(ValueError):
            archivos.renombrar_raiz(self.base / "no_existe", "x")
        self.assertEqual(archivos.renombrar_raiz(self.raiz, "eje3_ajedrez_sockets").name, "eje3_ajedrez_sockets")


if __name__ == "__main__":
    unittest.main()
