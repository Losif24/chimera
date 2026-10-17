"""
test_sangria_archivo.py — detectar si un archivo va con espacios o tabulaciones y pasarlo de uno a otro.
"""
from __future__ import annotations

import unittest

from chimera.ui import sangria_archivo as sa

PY4 = """class A:
    def f(self):
        if self.x:
            return 1
        return 2

    def g(self):
        pass
"""

JS2 = """function f() {
  if (x) {
    return 1;
  }
  return 2;
}
"""

GO = "package main\n\nfunc main() {\n\tif x {\n\t\treturn\n\t}\n}\n"

JAVA_TABS = """/**
 * Hace algo.
 * Y algo más.
 */
public class A {
\tvoid f() {
\t\treturn;
\t}
}
"""


class Detectar(unittest.TestCase):
    def test_cuatro_espacios(self):
        self.assertEqual(sa.detectar(PY4), ("espacios", 4))

    def test_dos_espacios(self):
        self.assertEqual(sa.detectar(JS2), ("espacios", 2))

    def test_tabulaciones(self):
        self.assertEqual(sa.detectar(GO), ("tabs", 4))

    def test_el_asterisco_de_javadoc_no_cuenta(self):
        self.assertEqual(sa.detectar(JAVA_TABS), ("tabs", 4))

    def test_sin_sangria_no_dice_nada(self):
        self.assertIsNone(sa.detectar("a = 1\nb = 2\n"))
        self.assertIsNone(sa.detectar(""))

    def test_gana_la_mayoria_si_hay_mezcla(self):
        mezcla = PY4 + "\tx = 1\n"
        self.assertEqual(sa.detectar(mezcla), ("espacios", 4))

    def test_ocho_espacios(self):
        texto = "def f():\n        return 1\n\n\ndef g():\n        return 2\n"
        self.assertEqual(sa.detectar(texto), ("espacios", 8))

    def test_una_sola_linea_sangrada(self):
        self.assertEqual(sa.detectar("x:\n    y\n"), ("espacios", 4))
        self.assertEqual(sa.detectar("x:\n  y\n"), ("espacios", 2))

    def test_continuacion_alineada_no_manda(self):
        texto = "foo(a,\n    b,\n    c)\nbar(d,\n    e)\n"
        self.assertEqual(sa.detectar(texto), ("espacios", 4))


class Convertir(unittest.TestCase):
    def test_a_espacios_solo_toca_la_sangria(self):
        self.assertEqual(sa.a_espacios("\tif x:\n\t\ty = '\t'\n", 4), "    if x:\n        y = '\t'\n")

    def test_a_espacios_respeta_las_paradas(self):
        self.assertEqual(sa.a_espacios("  \tx\n", 4), "    x\n")      # dos espacios y una tabulación = columna 4

    def test_a_tabulaciones(self):
        self.assertEqual(sa.a_tabulaciones("    if x:\n        y\n      z\n", 4), "\tif x:\n\t\ty\n\t  z\n")

    def test_dos_espacios_a_tabulaciones(self):
        self.assertEqual(sa.a_tabulaciones(JS2, 2), "function f() {\n\tif (x) {\n\t\treturn 1;\n\t}\n\treturn 2;\n}\n")

    def test_ida_y_vuelta(self):
        self.assertEqual(sa.a_espacios(sa.a_tabulaciones(PY4, 4), 4), PY4)

    def test_las_lineas_en_blanco_se_dejan(self):
        self.assertEqual(sa.a_tabulaciones("a\n    \nb\n", 4), "a\n    \nb\n")
        self.assertEqual(sa.a_espacios("a\n\t\nb\n", 4), "a\n\t\nb\n")

    def test_unidad(self):
        self.assertEqual(sa.unidad("tabs", 4), "\t")
        self.assertEqual(sa.unidad("espacios", 2), "  ")


if __name__ == "__main__":
    unittest.main()
