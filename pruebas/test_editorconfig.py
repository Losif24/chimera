"""
test_editorconfig.py — las reglas de `.editorconfig` que CODE respeta.
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from chimera.ui import editorconfig as ec


class Reglas(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.raiz = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def config(self, carpeta: str, texto: str) -> None:
        destino = self.raiz / carpeta
        destino.mkdir(parents=True, exist_ok=True)
        (destino / ".editorconfig").write_text(texto, encoding="utf-8")

    def de(self, ruta: str) -> dict:
        return ec.para_el_editor(self.raiz / ruta)

    def test_sin_archivo_no_hay_reglas(self):
        self.assertEqual(self.de("a/b.py"), {})

    def test_secciones_y_orden(self):
        self.config(".", "root = true\n[*]\nindent_style = space\nindent_size = 2\n"
                         "[*.py]\nindent_size = 4\n[Makefile]\nindent_style = tab\n")
        self.assertEqual(self.de("x.js"), {"estilo": "espacios", "ancho": 2})
        self.assertEqual(self.de("sub/dir/x.py"), {"estilo": "espacios", "ancho": 4})
        self.assertEqual(self.de("Makefile")["estilo"], "tabs")

    def test_llaves_y_rangos(self):
        self.config(".", "root = true\n[*.{js,ts}]\nindent_size = 2\n[{1..3}.txt]\nend_of_line = crlf\n"
                         "[{package.json,.travis.yml}]\nindent_size = 3\n")
        self.assertEqual(self.de("a/b.ts"), {"ancho": 2})
        self.assertEqual(self.de("2.txt"), {"saltos": "CRLF"})
        self.assertEqual(self.de("4.txt"), {})
        self.assertEqual(self.de("package.json"), {"ancho": 3})
        self.assertEqual(self.de("a/b.py"), {})

    def test_rutas_relativas_y_doble_asterisco(self):
        self.config(".", "root = true\n[src/*.c]\nindent_style = tab\n[lib/**.js]\nindent_size = 8\n")
        self.assertEqual(self.de("src/a.c"), {"estilo": "tabs"})
        self.assertEqual(self.de("otro/src/a.c"), {})
        self.assertEqual(self.de("src/hondo/a.c"), {})
        self.assertEqual(self.de("lib/a/b/c.js"), {"ancho": 8})

    def test_la_carpeta_mas_cercana_manda_y_root_corta(self):
        self.config(".", "[*]\nindent_size = 8\ncharset = latin1\n")
        self.config("app", "[*]\nindent_size = 2\n")
        self.assertEqual(self.de("app/x.py"), {"ancho": 2, "codificacion": "Latin-1"})
        self.config("app", "root = true\n[*]\nindent_size = 2\n")
        self.assertEqual(self.de("app/x.py"), {"ancho": 2})

    def test_unset_borra(self):
        self.config(".", "root = true\n[*]\nindent_style = tab\n[*.md]\nindent_style = unset\n")
        self.assertEqual(self.de("a.md"), {})
        self.assertEqual(self.de("a.txt"), {"estilo": "tabs"})

    def test_tabulacion_toma_su_ancho_de_tab_width(self):
        self.config(".", "root = true\n[*]\nindent_style = tab\ntab_width = 8\n")
        self.assertEqual(self.de("a.c"), {"estilo": "tabs", "ancho": 8})
        self.config(".", "root = true\n[*]\nindent_size = tab\ntab_width = 3\n")
        self.assertEqual(self.de("a.c"), {"ancho": 3})

    def test_espacios_finales_y_salto_final(self):
        self.config(".", "root = true\n[*]\ntrim_trailing_whitespace = true\ninsert_final_newline = false\n"
                         "charset = utf-8-bom\n")
        self.assertEqual(self.de("a.c"), {"recortar": True, "saltoFinal": False, "codificacion": "UTF-8 con BOM"})

    def test_comentarios_valores_en_mayusculas_y_basura(self):
        self.config(".", "# hola\n; adiós\nroot = TRUE\n[*]\nIndent_Style = SPACE\nindent_size = 99\nlinea sin igual\n")
        self.assertEqual(self.de("a.c"), {"estilo": "espacios"})

    def test_cambia_el_archivo_y_la_cache_lo_nota(self):
        self.config(".", "root = true\n[*]\nindent_size = 2\n")
        self.assertEqual(self.de("a.c"), {"ancho": 2})
        import os
        import time
        time.sleep(0.02)
        self.config(".", "root = true\n[*]\nindent_size = 6\n")
        os.utime(self.raiz / ".editorconfig", None)
        self.assertEqual(self.de("a.c"), {"ancho": 6})

    def test_corchetes(self):
        self.config(".", "root = true\n[file[0-9].txt]\nindent_size = 5\n[x[!a].c]\nindent_size = 7\n")
        self.assertEqual(self.de("file3.txt"), {"ancho": 5})
        self.assertEqual(self.de("xb.c"), {"ancho": 7})
        self.assertEqual(self.de("xa.c"), {})


if __name__ == "__main__":
    unittest.main()
