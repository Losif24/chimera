"""
test_varios_proyectos.py — CODE con pestañas de más de un proyecto.

Al cambiar de proyecto con pestañas del anterior abiertas, F12, referencias y
renombrar preguntaban al índice del ACTIVO con la ruta relativa de otro: salían
vacíos o, si la ruta coincidía, apuntaban al archivo equivocado.
"""
from __future__ import annotations

import contextlib
import io
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QGuiApplication                     # noqa: E402

from chimera.cli.main import main as cli                      # noqa: E402
from chimera.core.store import registry                       # noqa: E402
from chimera.ui import bridge as puente                       # noqa: E402

from .util import escribir                                    # noqa: E402

# La misma ruta relativa en los dos, con otra cosa dentro.
CARTAS = {
    "servidor.py": "from juego.baraja import Baraja\n\nmesa = Baraja()\n",
    "juego/__init__.py": "",
    "juego/baraja.py": "class Baraja:\n    def repartir(self):\n        return []\n",
}
TALLER = {
    "juego/__init__.py": "",
    "juego/baraja.py": "class Mazo:\n    pass\n",
    "main.py": "from juego.baraja import Mazo\n",
}


class VariosProyectos(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QGuiApplication.instance() or QGuiApplication([])

    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="chimera_varios_"))
        home = self.base / "home"
        self._parches = [mock.patch.object(registry, "HOME", home),
                         mock.patch.object(registry, "STORE", home / "proyectos"),
                         mock.patch.object(registry, "REGISTRY_FILE", home / "proyectos.json")]
        for p in self._parches:
            p.start()
        self.raices = {}
        for nombre, archivos in (("Cartas", CARTAS), ("Taller", TALLER), ("Tres", TALLER), ("Cuatro", TALLER)):
            raiz = escribir(self.base / nombre.lower(), archivos)
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                cli(["index", str(raiz), nombre])
            self.raices[nombre] = Path(registry.get(nombre).root_path)
        self.sesion = puente.Session()
        self.assertTrue(self.sesion.open("Taller"))
        falso = SimpleNamespace(session=self.sesion)
        falso._en_indice = lambda p: puente.Bridge._en_indice(falso, p)
        self.puente = falso

    def tearDown(self) -> None:
        self.sesion.close()
        for p in self._parches:
            p.stop()
        shutil.rmtree(self.base, ignore_errors=True)

    def _de(self, proyecto: str, rel: str) -> str:
        return str(self.raices[proyecto] / rel).replace("\\", "/")

    def test_una_ruta_de_otro_proyecto_pregunta_a_su_indice(self):
        vista, rel, propia = self.sesion.vista_de(self._de("Cartas", "juego/baraja.py"))
        self.assertEqual((vista.name, rel, propia), ("Cartas", "juego/baraja.py", False))
        self.assertEqual(self.sesion.name, "Taller")          # abrirlo de fondo no cambia el activo
        vista, rel, propia = self.sesion.vista_de("juego/baraja.py")
        self.assertEqual((vista.name, propia), ("Taller", True))
        vista, _, propia = self.sesion.vista_de(self._de("Taller", "main.py"))
        self.assertEqual((vista.name, propia), ("Taller", True))
        self.assertIsNone(self.sesion.vista_de(str(self.base / "suelto.py")))

    def test_f12_y_renombrar_devuelven_rutas_del_otro_proyecto_enteras(self):
        definiciones = puente.Bridge.definitionsOf(self.puente, self._de("Cartas", "servidor.py"), "Baraja")
        self.assertEqual([d["path"] for d in definiciones], [self._de("Cartas", "juego/baraja.py")])
        # Con la ruta relativa es el activo, donde no hay ninguna Baraja.
        self.assertEqual(puente.Bridge.definitionsOf(self.puente, "servidor.py", "Baraja"), [])
        plan = puente.Bridge.renamePreview(self.puente, self._de("Cartas", "juego/baraja.py"), "Baraja", "Naipes")
        self.assertTrue(plan["ok"], plan)
        self.assertEqual(plan["project"], "Cartas")
        self.assertEqual(sorted(f["path"] for f in plan["files"]),
                         [self._de("Cartas", "juego/baraja.py"), self._de("Cartas", "servidor.py")])

    def test_ejecutar_usa_la_raiz_de_su_proyecto(self):
        self.assertEqual(puente.Bridge.raizProyectoDe(None, self._de("Cartas", "juego/baraja.py")),
                         str(self.raices["Cartas"]).replace("\\", "/"))
        self.assertEqual(puente.Bridge.raizProyectoDe(None, str(self.base / "suelto.py")), "")

    def test_los_de_fondo_no_echan_al_activo(self):
        for nombre in ("Cartas", "Tres", "Cuatro"):
            self.assertIsNotNone(self.sesion.vista_de(self._de(nombre, "juego/baraja.py")), nombre)
        self.assertEqual(self.sesion.name, "Taller")
        self.assertIsNotNone(self.sesion.view)
        self.assertLessEqual(len(self.sesion._open), puente.OPEN_PROJECTS)


if __name__ == "__main__":
    unittest.main()
