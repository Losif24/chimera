"""
test_busqueda.py — buscar texto de verdad dentro de los archivos, no sólo
en sus rutas.
"""
from __future__ import annotations

import unittest

from .util import ProyectoTemporal


class Busqueda(ProyectoTemporal):

    archivos = {
        "app/__init__.py": "",
        "app/uno.py": (
            "def hola():\n"
            '    """Saluda."""\n'
            "    return 'hola mundo'\n"
        ),
        "app/dos.py": (
            "def adios():\n"
            "    return 'hasta luego'\n"
        ),
    }

    def test_encuentra_las_dos_apariciones_del_mismo_archivo(self):
        hits, total = self.vista.search_text("hola")
        self.assertEqual(total, 2)
        self.assertEqual(len(hits), 2)
        self.assertTrue(all(h.path == "app/uno.py" for h in hits))

    def test_no_encuentra_lo_que_no_esta(self):
        hits, total = self.vista.search_text("esto_no_aparece_en_ningun_sitio")
        self.assertEqual(hits, [])
        self.assertEqual(total, 0)

    def test_busqueda_de_una_letra_no_busca_nada(self):
        """Con una letra, cualquier archivo del proyecto encaja: no filtra,
        sólo tarda — el mismo freno que `findSymbols`."""
        hits, total = self.vista.search_text("a")
        self.assertEqual(hits, [])
        self.assertEqual(total, 0)

    def test_case_insensitive_por_defecto(self):
        hits, _total = self.vista.search_text("HOLA")
        self.assertEqual(len(hits), 2)

    def test_case_sensitive_cuando_se_pide(self):
        hits, total = self.vista.search_text("HOLA", case_sensitive=True)
        self.assertEqual(hits, [])
        self.assertEqual(total, 0)

    def test_la_linea_que_devuelve_esta_recortada(self):
        hits, _total = self.vista.search_text("adios")
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].text, "def adios():")
        self.assertEqual(hits[0].line, 1)

    def test_los_tramos_marcan_lo_que_caso_sin_contar_la_sangria(self):
        [hit] = [h for h in self.vista.search_text("hola")[0] if h.line == 3]
        self.assertEqual(hit.text, "return 'hola mundo'")
        self.assertEqual([hit.text[a:b] for a, b in hit.spans], ["hola"])

    def test_expresion_regular(self):
        hits, total = self.vista.search_text(r"def \w+\(\)", regex=True)
        self.assertEqual(total, 2)
        self.assertEqual({h.text[a:b] for h in hits for a, b in h.spans}, {"def hola()", "def adios()"})
        # `^` es de cada línea: sólo las definiciones sin sangría.
        self.assertEqual(self.vista.search_text("^def", regex=True)[1], 2)

    def test_palabra_completa(self):
        self.assertEqual(self.vista.search_text("hol")[1], 2)
        self.assertEqual(self.vista.search_text("hol", whole_word=True)[1], 0)

    def test_una_regex_mal_escrita_dice_que_le_pasa(self):
        from chimera.core.analysis.search import PatronInvalido
        with self.assertRaises(PatronInvalido) as error:
            self.vista.search_text("def (hola", regex=True)
        self.assertIn("posición", str(error.exception))


if __name__ == "__main__":
    unittest.main()
