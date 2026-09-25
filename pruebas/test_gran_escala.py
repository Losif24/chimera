"""
test_gran_escala.py — lo que salió al pasar ANÁLISIS por Django, FastAPI, CPython y Qt Creator.

Un proyecto de tres mil archivos no enseña nada nuevo por ser grande: enseña lo
que ya estaba mal y en uno pequeño no se notaba.  Veinte tarjetas llamadas
«tests», un arranque sacado de un ejemplo de la documentación, un mapa de calor
en una sola columna porque el clon tenía un único commit, o el 3 % de
dependencias hacia atrás pintado encima del 97 % sano.
"""
from __future__ import annotations

import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QGuiApplication                   # noqa: E402

from chimera.core.analysis.metrics import es_accesorio, es_ajeno  # noqa: E402
from chimera.render import layout                           # noqa: E402
from chimera.render.charts import hotspot_map               # noqa: E402
from chimera.render.layout import ColorScheme, concept_map  # noqa: E402
from chimera.render.painter import ScenePainter             # noqa: E402

from .util import ProyectoTemporal                          # noqa: E402

_app = QGuiApplication.instance() or QGuiApplication([])


class ComoDjango(ProyectoTemporal):
    """Un paquete, sus pruebas por aplicación y ejemplos con su propio `main`."""

    archivos = {
        "django/__init__.py": "",
        "django/__main__.py": "from django.core import management\n\nif __name__ == '__main__':\n    management.run()\n",
        "django/core/__init__.py": "",
        "django/core/management.py": "def run():\n    pass\n",
        "django/contrib/admin/models.py": "from django.db.models import Model\n\nclass LogEntry(Model):\n    pass\n",
        "django/contrib/auth/models.py": "from django.db.models import Model\n\nclass User(Model):\n    pass\n",
        "django/db/__init__.py": "",
        "django/db/models.py": "class Model:\n    pass\n",
        "tests/auth_tests/tests.py": "from django.contrib.auth.models import User\n",
        "tests/admin_tests/tests.py": "from django.contrib.admin.models import LogEntry\n",
        "docs/examples/main.py": "from django.core import management\n\nif __name__ == '__main__':\n    management.run()\n",
    }

    def test_los_nombres_repetidos_llevan_su_carpeta(self):
        self.assertEqual(self.vista.nombre("tests/auth_tests/tests.py"), "auth_tests/tests.py")
        self.assertEqual(self.vista.nombre("django/contrib/admin/models.py"), "admin/models.py")
        self.assertEqual(self.vista.nombre("django/db/models.py"), "db/models.py")
        # El que no se repite, a secas.
        self.assertEqual(self.vista.nombre("django/core/management.py"), "management.py")

    def test_el_arranque_no_sale_de_un_ejemplo(self):
        self.assertEqual(self.vista.entry.path, "django/__main__.py")

    def test_la_vista_enfocada_es_el_producto(self):
        enfocada = self.vista.enfocada
        self.assertEqual(self.vista.accesorios,
                         {"tests/auth_tests/tests.py", "tests/admin_tests/tests.py", "docs/examples/main.py"})
        self.assertEqual({f.path for f in enfocada.files}, {f.path for f in self.vista.files} - self.vista.accesorios)
        # Sus dependencias tampoco: nadie de dentro apunta a una prueba ni viene de ella.
        for src, dst in enfocada.simple_edges:
            self.assertFalse(es_accesorio(src) or es_accesorio(dst), (src, dst))
        self.assertIn("django/db/models.py", enfocada.graph.depends_on("django/contrib/auth/models.py"))

    def test_sin_nada_que_quitar_no_hay_enfoque(self):
        self.assertIsNone(self.vista.enfocada.enfocada)

    def test_el_calor_sin_historial_util_mira_a_los_dependientes(self):
        vista = self.vista
        with mock.patch.dict(vista.__dict__, {"churn": {f.path: 1 for f in vista.files}}):
            textos = [l.text for l in hotspot_map(vista, ColorScheme(vista)).labels]
        self.assertTrue(any("no los distingue" in t for t in textos), textos)


class Rutas(unittest.TestCase):
    def test_accesorios_y_terceros(self):
        for ruta in ("tests/x.py", "docs_src/body/tutorial001.py", "examples/app/main.cpp",
                     "src/app/test_algo.py", "benchmarks/b.py"):
            self.assertTrue(es_accesorio(ruta), ruta)
        for ruta in ("src/flask/app.py", "django/db/models.py", "src/plugins/debugger/gdb.cpp"):
            self.assertFalse(es_accesorio(ruta), ruta)
        self.assertTrue(es_ajeno("src/libs/3rdparty/sol2/sol.hpp"))
        self.assertFalse(es_ajeno("src/libs/utils/filepath.h"))

    def test_una_ruta_larga_pierde_el_medio_y_no_el_final(self):
        pintor = ScenePainter()
        ruta = "TESTS/TEST_TUTORIAL/TEST_BODY_FIELDS"
        ancho = pintor.width("TESTS/…/TEST_BODY_FIELDS", 12, True) + 2
        self.assertEqual(pintor.elided_path(ruta, 12, True, ancho), "TESTS/…/TEST_BODY_FIELDS")
        corto = pintor.elided_path(ruta, 12, True, pintor.width("…/TEST_BODY_FIELDS", 12, True) + 2)
        self.assertEqual(corto, "…/TEST_BODY_FIELDS")

    def test_un_nombre_con_carpeta_conserva_el_archivo(self):
        pintor = ScenePainter()
        nombre = pintor.elided_nombre("dependencies/models", 11, False, pintor.width("depen…/models", 11) + 1)
        self.assertTrue(nombre.endswith("/models") and nombre.startswith("dep"), nombre)


class HacesEnLaRama(ProyectoTemporal):
    """Con muchas dependencias entre carpetas, en reposo va un haz por par y las del archivo esperan."""

    archivos = {
        "main.py": "import a.uno\n",
        **{f"a/m{i}.py": f"import b.n{i}\nimport b.n{(i + 1) % 6}\n" for i in range(6)},
        "a/__init__.py": "",
        "a/uno.py": "import b.n0\n",
        "b/__init__.py": "",
        **{f"b/n{i}.py": "x = 1\n" for i in range(6)},
    }

    def test_por_debajo_del_umbral_no_cambia_nada(self):
        escena = concept_map(self.vista, ColorScheme(self.vista))
        self.assertFalse(any(l.oculta for l in escena.links))
        self.assertFalse(any(not l.src for l in escena.links if not l.decorative))

    def test_por_encima_hay_haces_y_las_de_archivo_se_ocultan(self):
        with mock.patch.object(layout, "AGRUPAR_DESDE", 3):
            escena = concept_map(self.vista, ColorScheme(self.vista))
        haces = [l for l in escena.links if not l.src and not l.decorative]
        self.assertEqual(len(haces), 1)                      # a → b, uno solo
        self.assertGreater(haces[0].width, 1.0)              # y gordo: lleva trece
        ocultas = [l for l in escena.links if l.oculta]
        self.assertTrue(ocultas)
        # Al encender un archivo, sus aristas ocultas se encienden con él.
        escena.spotlight("a/m0.py")
        encendidas = [l for l in ocultas if l.src == "a/m0.py"]
        self.assertTrue(encendidas and all(l.emphasis.value != "muted" for l in encendidas))


class ExportarVectorial(ProyectoTemporal):
    """SVG y PDF con el mismo pintor: sin tope de píxeles y con el texto una sola vez."""

    archivos = ComoDjango.archivos

    def test_svg_y_pdf_se_escriben_con_el_texto_limpio(self):
        import tempfile
        from pathlib import Path

        from chimera.render.painter import render_to_vector

        escena = concept_map(self.vista, ColorScheme(self.vista))
        with tempfile.TemporaryDirectory() as carpeta:
            svg, pdf = Path(carpeta) / "rama.svg", Path(carpeta) / "rama.pdf"
            self.assertTrue(render_to_vector(escena, svg, "svg", titulo="prueba · rama"))
            self.assertTrue(render_to_vector(escena, pdf, "pdf", titulo="prueba · rama"))
            texto = svg.read_text(encoding="utf-8")
            self.assertTrue(pdf.read_bytes().startswith(b"%PDF"))
        self.assertIn("<svg", texto)
        # El halo es un contorno, no ocho copias del rótulo: cada carpeta sale escrita una vez.
        self.assertEqual(texto.count(">db<"), 1, "el título de la carpeta, repetido")


if __name__ == "__main__":
    unittest.main()
