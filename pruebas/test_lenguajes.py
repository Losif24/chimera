"""
test_lenguajes.py — en qué orden se nombran los lenguajes de un proyecto.

El lanzador enseña los primeros en cada tarjeta. Por orden alfabético, un proyecto
casi todo en Python salía como «JAVASCRIPT/TYPESCRIPT · PYTHON · QML» por un solo .js.
"""
from __future__ import annotations

import unittest

from chimera.core.analysis.metrics import lenguajes_por_peso

from .util import ProyectoTemporal

MUCHO_PYTHON = "".join(f"def f{i}():\n    return {i}\n\n\n" for i in range(60))


class DelQueMasPesaAlQueMenos(ProyectoTemporal):
    archivos = {
        "app/main.py": MUCHO_PYTHON,
        "app/datos.py": MUCHO_PYTHON,
        "ui/Ventana.qml": "import QtQuick\n\nItem {\n    width: 10\n    height: 10\n}\n",
        "ui/terminal.js": "function hola() {\n    return 1;\n}\n",
    }

    def test_al_indexar(self):
        self.assertEqual(self.informe.languages[0], "Python")
        self.assertEqual(set(self.informe.languages), {"Python", "QML", "JavaScript/TypeScript"})
        self.assertLess(self.informe.languages.index("QML"), self.informe.languages.index("JavaScript/TypeScript"))

    def test_en_el_resumen_del_proyecto(self):
        self.assertEqual(self.vista.overview.languages, self.informe.languages)


class APeso(unittest.TestCase):
    def test_a_igualdad_de_lineas_por_nombre(self):
        class F:
            def __init__(self, lang, lines):
                self.lang, self.lines = lang, lines
        self.assertEqual(lenguajes_por_peso([F("Go", 10), F("C/C++", 10), F("Python", 500), F("", 99)]),
                         ["Python", "C/C++", "Go"])


if __name__ == "__main__":
    unittest.main()
