"""
test_arbol_cache.py — el árbol de CODE de la última vez (`ui/arbol_cache.py`).
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from chimera.ui import arbol_cache

FILAS = [{"path": "a.py", "name": "a.py", "folder": "(raíz)", "roleColor": "#5E5E66", "langIcon": ""}]


class ArbolCache(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        parches = (mock.patch.object(arbol_cache, "CARPETA", Path(self._tmp.name)),
                   mock.patch.dict(arbol_cache._memoria, clear=True))
        for parche in parches:
            parche.start()
            self.addCleanup(parche.stop)

    def test_sin_leer_nunca_no_hay_nada(self):
        self.assertIsNone(arbol_cache.leer(r"C:\nada"))

    def test_lo_guardado_vuelve_y_sobrevive_a_la_sesion(self):
        arbol_cache.guardar(r"C:\Proyecto", FILAS)
        arbol_cache._memoria.clear()                     # otra sesión: sólo queda el disco
        self.assertEqual(arbol_cache.leer(r"C:\Proyecto"), FILAS)

    def test_la_misma_carpeta_escrita_de_otra_forma(self):
        arbol_cache.guardar(r"C:\Proyecto\sub\..", FILAS)
        self.assertEqual(arbol_cache.leer(r"C:\Proyecto"), FILAS)

    def test_un_archivo_roto_es_como_no_tener_nada(self):
        arbol_cache.guardar(r"C:\Proyecto", FILAS)
        arbol_cache._memoria.clear()
        for archivo in Path(self._tmp.name).glob("*.json"):
            archivo.write_text("{roto", encoding="utf-8")
        self.assertIsNone(arbol_cache.leer(r"C:\Proyecto"))


if __name__ == "__main__":
    unittest.main()
