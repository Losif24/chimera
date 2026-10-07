"""
test_modulos.py — la rama de un proyecto grande, por módulos, y entrar en ellos.
"""
from __future__ import annotations

import unittest
from unittest import mock

from chimera.render import modulos as M
from chimera.render.layout import ColorScheme, concept_map

from .util import ProyectoTemporal


class Modulos(ProyectoTemporal):
    """Un envoltorio (`app/src`) con tres módulos que se usan en cadena: api → ui → core."""

    archivos = {
        "app/src/__init__.py": "",
        "app/src/main.py": "import app.src.api.h1\n",
        "app/src/core/__init__.py": "",
        "app/src/core/a.py": "x = 1\n",
        "app/src/core/b.py": "y = 2\n",
        "app/src/ui/__init__.py": "",
        "app/src/ui/v1.py": "import app.src.core.a\n",
        "app/src/ui/v2.py": "import app.src.core.b\nimport app.src.core.a\n",
        "app/src/api/__init__.py": "",
        "app/src/api/h1.py": "import app.src.ui.v1\nimport app.src.core.b\n",
        "LEEME.py": "",
    }

    def escena(self, raiz):
        return M.modulos(self.vista, ColorScheme(self.vista), raiz)

    def test_al_abrir_se_salta_el_envoltorio(self):
        with mock.patch.object(M, "HOJA_MAX", 2):
            self.assertEqual(M.raiz_efectiva(self.vista, None), "app/src")
        self.assertEqual(M.raiz_efectiva(self.vista, ""), "")        # pedida a mano, se respeta

    def test_por_niveles_lo_usado_va_debajo(self):
        escena = self.escena("app/src")
        y = {n.path: n.y for n in escena.nodes}
        self.assertLess(y["app/src/api/"], y["app/src/ui/"])
        self.assertLess(y["app/src/ui/"], y["app/src/core/"])
        self.assertTrue(all(n.shape.value == "module" for n in escena.nodes))

    def test_los_hilos_suman_las_dependencias(self):
        hilos = {(l.src, l.dst): l for l in self.escena("app/src").links}
        self.assertIn(("app/src/ui/", "app/src/core/"), hilos)
        self.assertIn(("app/src/api/", "app/src/core/"), hilos)
        # ui/v2 usa a y b, ui/v1 usa a: tres dependencias en un hilo, más grueso que el de una.
        self.assertGreater(hilos[("app/src/ui/", "app/src/core/")].width,
                           hilos[("app/src/main.py", "app/src/api/")].width)

    def test_lo_de_fuera_arriba_y_abajo(self):
        escena = self.escena("app/src/ui")
        y = {n.path: n.y for n in escena.nodes}
        self.assertIn("fuera:app/src/core", y)                 # lo que ui usa
        self.assertIn("fuera:app/src/api", y)                  # quien usa ui
        self.assertLess(y["fuera:app/src/api"], min(y["app/src/ui/v1.py"], y["app/src/ui/v2.py"]))
        self.assertGreater(y["fuera:app/src/core"], max(y["app/src/ui/v1.py"], y["app/src/ui/v2.py"]))

    def test_muchos_sueltos_van_juntos(self):
        with mock.patch.object(M, "SUELTOS_MAX", 1):
            escena = self.escena("app/src")
        nodo = escena.node("app/src/*/")
        self.assertIsNotNone(nodo)
        self.assertEqual(nodo.label, "archivos de src")
        self.assertIsNone(escena.node("app/src/main.py"))
        # Entrar en «sus archivos» es la rama de siempre con sólo esos.
        hoja = M.rama_de(self.vista, ColorScheme(self.vista), "app/src/*",
                         lambda v: concept_map(v, ColorScheme(v)), por_modulos=True)
        self.assertEqual({n.path for n in hoja.nodes} | {hoja.hub.path},
                         {"app/src/__init__.py", "app/src/main.py"})

    def test_el_proyecto_entero_salvo_que_se_pidan_modulos(self):
        clasica = lambda v: concept_map(v, ColorScheme(v))
        with mock.patch.object(M, "HOJA_MAX", 2):
            # Sea del tamaño que sea, sin pedirlo no se parte: todos los archivos de una vez.
            entero = M.rama_de(self.vista, ColorScheme(self.vista), None, clasica)
            self.assertFalse(getattr(entero, "_modulos", False))
            self.assertEqual(len(entero.nodes) + 1, len(self.vista.files))
            partido = M.rama_de(self.vista, ColorScheme(self.vista), None, clasica, por_modulos=True)
            self.assertTrue(partido._modulos)
            self.assertEqual(partido._raiz, "app/src")
            hoja = M.rama_de(self.vista, ColorScheme(self.vista), "app/src/core", clasica, por_modulos=True)
        self.assertFalse(hoja._modulos)                         # sin subcarpetas: sus archivos
        self.assertEqual(hoja._raiz, "app/src/core")


if __name__ == "__main__":
    unittest.main()
