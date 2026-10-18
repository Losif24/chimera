"""
test_renombrar_propiedades.py — renombrar por ruta absoluta y la ficha de propiedades de CODE.

El árbol de CODE trabaja con carpetas sueltas (sin proyecto), así que renombrar y
mirar propiedades van por ruta ABSOLUTA, no relativa a una raíz de proyecto.
"""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from chimera.ui import archivos_proyecto as archivos      # noqa: E402


class RenombrarPorRuta(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)

    def test_renombra_un_archivo_y_devuelve_la_ruta_nueva(self):
        a = self.dir / "a.txt"
        a.write_text("hola", encoding="utf-8")
        nueva = archivos.renombrar_ruta(a, "b.txt")
        self.assertEqual(nueva, self.dir / "b.txt")
        self.assertFalse(a.exists())
        self.assertEqual(nueva.read_text(encoding="utf-8"), "hola")

    def test_renombra_una_carpeta_con_contenido(self):
        (self.dir / "x").mkdir()
        (self.dir / "x" / "f.py").write_text("1", encoding="utf-8")
        archivos.renombrar_ruta(self.dir / "x", "y")
        self.assertTrue((self.dir / "y" / "f.py").exists())

    def test_no_pisa_a_otro(self):
        (self.dir / "a.txt").write_text("a", encoding="utf-8")
        (self.dir / "b.txt").write_text("b", encoding="utf-8")
        with self.assertRaises(ValueError):
            archivos.renombrar_ruta(self.dir / "a.txt", "b.txt")
        self.assertEqual((self.dir / "b.txt").read_text(encoding="utf-8"), "b")

    def test_cambiar_solo_mayusculas_vale(self):
        (self.dir / "a.txt").write_text("a", encoding="utf-8")
        archivos.renombrar_ruta(self.dir / "a.txt", "A.txt")
        self.assertIn("A.txt", os.listdir(self.dir))

    def test_rechaza_nombres_invalidos_y_lo_que_ya_no_existe(self):
        (self.dir / "a.txt").write_text("a", encoding="utf-8")
        for malo in ("", "  ", "a/b", "a:b", "con", "fin."):
            with self.assertRaises(ValueError, msg=repr(malo)):
                archivos.renombrar_ruta(self.dir / "a.txt", malo)
        with self.assertRaises(ValueError):
            archivos.renombrar_ruta(self.dir / "no_existe.txt", "z.txt")

    def test_mismo_nombre_no_hace_nada(self):
        (self.dir / "a.txt").write_text("a", encoding="utf-8")
        self.assertEqual(archivos.renombrar_ruta(self.dir / "a.txt", "a.txt"), self.dir / "a.txt")


class Propiedades(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)

    def test_archivo_de_texto_cuenta_lineas_codificacion_y_saltos(self):
        f = self.dir / "t.py"
        f.write_bytes(b"uno\r\ndos\r\ntres")
        p = archivos.propiedades(f)
        self.assertFalse(p["isFolder"])
        self.assertEqual((p["name"], p["ext"], p["lines"], p["newline"]), ("t.py", "py", 3, "CRLF"))
        self.assertEqual(p["size"], 14)
        self.assertEqual(p["encoding"], "UTF-8")
        self.assertEqual(Path(p["folder"]), self.dir)

    def test_binario_no_lleva_lineas(self):
        f = self.dir / "b.bin"
        f.write_bytes(b"\x00\x01\x02" * 50)
        p = archivos.propiedades(f)
        self.assertEqual((p["lines"], p["encoding"]), (-1, ""))

    def test_carpeta_cuenta_archivos_y_subcarpetas(self):
        (self.dir / "s").mkdir()
        (self.dir / "s" / "a.txt").write_text("x", encoding="utf-8")
        (self.dir / "b.txt").write_text("yy", encoding="utf-8")
        p = archivos.propiedades(self.dir)
        self.assertTrue(p["isFolder"])
        self.assertEqual((p["files"], p["folders"], p["truncated"]), (2, 1, False))

    def test_carpeta_enorme_se_corta_sin_colgarse(self):
        viejo = archivos._TOPE_CUENTA
        archivos._TOPE_CUENTA = 10
        self.addCleanup(setattr, archivos, "_TOPE_CUENTA", viejo)
        for i in range(30):
            (self.dir / f"{i}.txt").write_text("x", encoding="utf-8")
        p = archivos.propiedades(self.dir)
        self.assertTrue(p["truncated"])
        self.assertTrue(p["sizeText"].endswith("+"))


if __name__ == "__main__":
    unittest.main()
