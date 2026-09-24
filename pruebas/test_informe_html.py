"""test_informe_html.py — el informe como documento, la letra fija de verdad y las descripciones sin comillas."""
from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QFontDatabase, QGuiApplication  # noqa: E402

from chimera.core import langs  # noqa: E402
from chimera.core.scan.source import SourceText  # noqa: E402
from chimera.render.theme import THEME  # noqa: E402
from chimera.report.blocks import Document, Fields, Note, Paragraph, Table  # noqa: E402
from chimera.report.html import HtmlRenderer  # noqa: E402

_app = QGuiApplication.instance() or QGuiApplication([])

from unittest import mock  # noqa: E402

from chimera.ui import bridge  # noqa: E402
from chimera.ui.bridge import DENSIDADES, escala_guardada, para_qml  # noqa: E402


def documento() -> Document:
    doc = Document(title="Cartas", subtitle="13 archivos · 2.815 líneas · 3 carpetas")
    s = doc.section("Qué es esto")
    s.add(Fields([("Arranca en", "main.py")]))
    s.add(Table(["archivo", "líneas", "papel"], [["app/cards.py", "400", "lógica"]],
                align=["left", "right", "left"]))
    s.add(Paragraph("Ordenado por `commits × dependientes` <sin etiquetas>."))
    s.add(Note("1 grupo de archivos enredados.", tone="danger"))
    return doc


class Documento(unittest.TestCase):
    def setUp(self):
        self.html = HtmlRenderer(para_qml(THEME.as_dict())).render(documento())

    def test_las_cifras_del_subtitulo_son_fichas(self):
        self.assertIn(">2.815</span>", self.html)
        self.assertIn(">LÍNEAS</span>", self.html)

    def test_en_un_panel_estrecho_las_fichas_van_en_dos_filas(self):
        salto = '</tr><tr><td style="padding:8px 14px'
        estrecho = HtmlRenderer(para_qml(THEME.as_dict()), 340).render(documento())
        self.assertIn(salto, estrecho)
        self.assertNotIn(salto, self.html)

    def test_la_tabla_tiene_columnas_y_la_cifra_no_choca_con_la_siguiente(self):
        self.assertIn('<th align="right"', self.html)
        self.assertIn("padding:5px 18px 5px 12px", self.html)     # «líneas», con aire a los dos lados

    def test_el_aviso_serio_va_en_bloque_invertido(self):
        tinta = THEME.palette.ink
        self.assertIn(f"background-color:{tinta};color:{THEME.palette.canvas}", self.html)

    def test_el_texto_se_escapa_y_el_codigo_va_en_letra_fija(self):
        self.assertIn("&lt;sin etiquetas&gt;", self.html)
        self.assertIn("commits × dependientes", self.html)
        self.assertNotIn("`", self.html)


class LetraFija(unittest.TestCase):
    """QML no reparte «A, B, C» como QFont: con la lista entera caía a Arial."""

    def test_la_lista_se_queda_en_una_fuente_instalada(self):
        tema = para_qml({"ui": "Segoe UI", "mono": "No Existe, Consolas, monospace"})
        self.assertNotIn(",", tema["mono"])
        self.assertIn(tema["mono"], set(QFontDatabase.families()))


class Descripcion(unittest.TestCase):
    def doc(self, texto: str) -> str:
        return SourceText(raw=texto, spec=langs.of(".py")).file_doc()

    def test_docstring_de_modulo_de_varias_lineas(self):
        texto = '"""\nmodel.py — el vocabulario.\n\nDetalle largo.\n"""\nclass Kind:\n    """Otra cosa."""\n'
        self.assertEqual(self.doc(texto), "model.py — el vocabulario.")

    def test_docstring_de_una_linea_sin_comillas(self):
        self.assertEqual(self.doc('#!/usr/bin/env python\n"""Hace una cosa."""\nimport os\n'), "Hace una cosa.")

    def test_sin_docstring_el_comentario_de_arriba(self):
        self.assertEqual(self.doc("# Un comentario.\nimport os\n"), "Un comentario.")


class Densidad(unittest.TestCase):
    """Compacta sólo en ANÁLISIS; CODE y el launcher se quedan con las medidas de siempre."""

    def test_de_fabrica_las_medidas_de_siempre(self):
        tema = para_qml(THEME.as_dict())
        self.assertEqual((tema["control_h"], tema["row_h"], tema["compacta"]), (30, 26, 0))

    def test_compacta_es_mas_baja_en_todo(self):
        for clave, valor in DENSIDADES["compacta"].items():
            if clave != "compacta":
                self.assertLess(valor, DENSIDADES["comoda"][clave], clave)

    def test_una_escala_que_no_esta_en_la_lista_vuelve_a_100(self):
        with mock.patch.object(bridge, "_load_analisis_prefs", return_value={"escala": "3"}):
            self.assertEqual(escala_guardada(), "1")
        with mock.patch.object(bridge, "_load_analisis_prefs", return_value={"escala": "0.9"}):
            self.assertEqual(escala_guardada(), "0.9")


if __name__ == "__main__":
    unittest.main()
