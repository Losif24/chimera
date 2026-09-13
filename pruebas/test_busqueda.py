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


if __name__ == "__main__":
    unittest.main()
