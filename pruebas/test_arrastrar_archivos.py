"""
test_arrastrar_archivos.py — los archivos del árbol de CODE como archivos de verdad
(`Bridge.mime_de_archivos`): lo que se suelta o se pega en otra aplicación.
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from PySide6.QtGui import QGuiApplication

from chimera.ui.bridge import Bridge

_app = QGuiApplication.instance() or QGuiApplication([])


class MimeDeArchivos(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.a = self.base / "a.py"
        self.b = self.base / "b c.txt"
        self.a.write_text("x")
        self.b.write_text("y")

    def test_varios_van_como_urls_de_archivo(self):
        mime = Bridge.mime_de_archivos([str(self.a), str(self.b).replace("\\", "/")])
        self.assertIsNotNone(mime)
        self.assertTrue(mime.hasUrls())
        rutas = [Path(u.toLocalFile()) for u in mime.urls()]
        self.assertEqual(rutas, [self.a, self.b])

    def test_los_que_no_existen_o_son_relativos_se_quedan_fuera(self):
        mime = Bridge.mime_de_archivos([str(self.base / "no.py"), "rel/a.py", "", str(self.a)])
        self.assertEqual([Path(u.toLocalFile()) for u in mime.urls()], [self.a])

    def test_ninguno_valido_es_none(self):
        self.assertIsNone(Bridge.mime_de_archivos([]))
        self.assertIsNone(Bridge.mime_de_archivos(None))
        self.assertIsNone(Bridge.mime_de_archivos([str(self.base / "no.py")]))


if __name__ == "__main__":
    unittest.main()
