"""
test_codificacion.py — abrir y guardar archivos que no son UTF-8 sin cambiarles ni un byte.
"""
from __future__ import annotations

import unittest

from chimera.ui import codificacion as cod

TEXTO = "canción ñandú: año 2026\n"


class Detectar(unittest.TestCase):
    def test_utf8_y_ascii(self):
        self.assertEqual(cod.leer(b"hola\n"), ("hola\n", "UTF-8"))
        self.assertEqual(cod.leer(TEXTO.encode("utf-8")), (TEXTO, "UTF-8"))
        self.assertEqual(cod.leer(b""), ("", "UTF-8"))

    def test_utf8_con_marca_se_quita_del_texto(self):
        crudo = b"\xef\xbb\xbf" + TEXTO.encode("utf-8")
        self.assertEqual(cod.leer(crudo), (TEXTO, "UTF-8 con BOM"))

    def test_ansi_de_windows(self):
        crudo = (TEXTO + "precio: 5 €\n").encode("cp1252")
        self.assertEqual(cod.leer(crudo), (TEXTO + "precio: 5 €\n", "Windows 1252"))

    def test_byte_sin_definir_en_cp1252_cae_a_latin1(self):
        texto, nombre = cod.leer(b"a\x81b")
        self.assertEqual((texto, nombre), ("a\x81b", "Latin-1"))

    def test_utf16_con_marca(self):
        for nombre, codec, marca in (("UTF-16 LE", "utf-16-le", b"\xff\xfe"), ("UTF-16 BE", "utf-16-be", b"\xfe\xff")):
            self.assertEqual(cod.leer(marca + TEXTO.encode(codec)), (TEXTO, nombre))

    def test_utf16_sin_marca(self):
        self.assertEqual(cod.leer("select * from tabla;\n".encode("utf-16-le")), ("select * from tabla;\n", "UTF-16 LE"))
        self.assertEqual(cod.leer("select * from tabla;\n".encode("utf-16-be")), ("select * from tabla;\n", "UTF-16 BE"))

    def test_utf32_con_marca(self):
        self.assertEqual(cod.leer(b"\xff\xfe\x00\x00" + TEXTO.encode("utf-32-le")), (TEXTO, "UTF-32 LE"))

    def test_binario_no_es_texto(self):
        self.assertIsNone(cod.leer(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x01\x00\x80\x81"))
        self.assertIsNone(cod.leer(bytes(range(256)) * 4))

    def test_utf8_valido_con_ceros_sigue_abriendose(self):
        self.assertEqual(cod.leer(b"a\x00b\n"), ("a\x00b\n", "UTF-8"))

    def test_un_cero_tardio_tambien_delata_al_binario(self):
        # Más allá de la muestra de 8 KB: texto ANSI normal al principio y un cero al final.
        crudo = ("canción\n" * 2000).encode("cp1252") + b"\x00\x01"
        self.assertIsNone(cod.leer(crudo))


class Guardar(unittest.TestCase):
    def test_ida_y_vuelta_exacta(self):
        casos = (
            b"hola\n",
            b"\xef\xbb\xbf" + TEXTO.encode("utf-8"),
            b"\xff\xfe" + TEXTO.encode("utf-16-le"),
            b"\xfe\xff" + TEXTO.encode("utf-16-be"),
            TEXTO.encode("cp1252"),
        )
        for crudo in casos:
            texto, nombre = cod.leer(crudo)
            self.assertEqual(cod.codificar(texto, nombre), crudo, nombre)

    def test_un_caracter_que_no_cabe_avisa_cual(self):
        with self.assertRaises(cod.NoCabe) as contexto:
            cod.codificar("a → b", "Windows 1252")
        self.assertEqual(contexto.exception.caracter, "→")
        self.assertIn("Windows 1252", str(contexto.exception))

    def test_el_euro_cabe_en_1252_pero_no_en_latin1(self):
        self.assertEqual(cod.codificar("5 €", "Windows 1252"), b"5 \x80")
        with self.assertRaises(cod.NoCabe):
            cod.codificar("5 €", "Latin-1")

    def test_utf8_cabe_todo(self):
        self.assertEqual(cod.codificar("a → 😀", "UTF-8"), "a → 😀".encode("utf-8"))


class Reabrir(unittest.TestCase):
    def test_leer_como_cambia_la_lectura(self):
        crudo = "canción".encode("cp850")
        self.assertEqual(cod.leer_como(crudo, "DOS 850"), "canción")
        self.assertNotEqual(cod.leer_como(crudo, "Latin-1"), "canción")

    def test_leer_como_quita_la_marca_que_toca(self):
        self.assertEqual(cod.leer_como(b"\xef\xbb\xbfhola", "UTF-8 con BOM"), "hola")
        self.assertEqual(cod.leer_como(b"\xff\xfeh\x00i\x00", "UTF-16 LE"), "hi")

    def test_leer_como_falla_si_no_cuadra(self):
        with self.assertRaises(UnicodeDecodeError):
            cod.leer_como("canción".encode("cp1252"), "UTF-8")

    def test_nombre_desconocido(self):
        with self.assertRaises(ValueError):
            cod.por_nombre("KOI8-Z")
        self.assertEqual(cod.por_nombre("  windows 1252 ").codec, "cp1252")

    def test_menu_trae_frase_llana_de_cada_una(self):
        for opcion in cod.opciones():
            self.assertTrue(opcion["nombre"] and len(opcion["detalle"]) > 10)


if __name__ == "__main__":
    unittest.main()
