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
from chimera.report.cuaderno import MAX_CELDA, MAX_COLUMNA, CuadernoRenderer  # noqa: E402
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


class Cuaderno(unittest.TestCase):
    """Como un .ipynb: Markdown, la celda con el comando real y las salidas numeradas como DataFrames."""

    def pintar(self, comando="!ch resumen -p Cartas", ancho=420):
        return CuadernoRenderer(para_qml(THEME.as_dict()), ancho, comando).render(documento())

    def test_la_celda_de_codigo_es_el_comando_y_las_salidas_van_numeradas(self):
        html = self.pintar()
        self.assertIn(">!ch</span>", html)
        self.assertIn(">resumen</span>", html)
        for prompt in ("[1]:", "[2]:"):
            self.assertIn(prompt, html)

    def test_sin_comando_no_se_inventa_codigo(self):
        html = self.pintar(comando="")
        self.assertNotIn(">!ch</span>", html)
        self.assertNotIn("[1]:", html.split("Qué es esto")[0])

    def test_las_cifras_del_subtitulo_son_la_fila_de_un_dataframe(self):
        html = self.pintar()
        self.assertIn(">Cartas</th>", html)              # el proyecto, de índice
        self.assertIn(">2.815</td>", html)

    def test_las_tablas_llevan_indice_filas_alternas_y_pie(self):
        html = self.pintar()
        self.assertIn(">0</th>", html)
        self.assertIn("1 fila × 3 columnas", html)
        self.assertIn(f"background-color:{THEME.palette.raised}", html)

    def test_cada_celda_mide_el_panel_y_en_uno_ancho_va_centrada(self):
        self.assertIn('width="386" align="center"', self.pintar(ancho=420))
        self.assertIn(f'width="{MAX_COLUMNA}" align="center"', self.pintar(ancho=1400))

    def test_sin_panel_lo_largo_se_recorta_como_en_pandas(self):
        doc = Document(title="x")
        doc.section("s").add(Table(["a"], [["y" * 200]]))
        html = CuadernoRenderer(para_qml(THEME.as_dict()), 0, "").render(doc)
        self.assertIn("y" * (MAX_CELDA - 1) + "…", html)
        self.assertNotIn("y" * MAX_CELDA, html)

    def test_si_no_cabe_el_texto_baja_de_renglon_con_ancho_repartido(self):
        doc = Document(title="x")
        frase = "una descripción larga de lo que hace este archivo por dentro " * 2
        doc.section("s").add(Table(["archivo", "líneas", "qué es"], [["TPOSweeper.hpp", "412", frase]],
                                   align=["left", "right", "left"]))
        html = CuadernoRenderer(para_qml(THEME.as_dict()), 420, "").render(doc)
        self.assertIn('<table width="342"', html)                     # la tabla mide la celda
        self.assertIn(">TPOSweeper.hpp</td>", html)                   # el nombre, entero
        self.assertIn("white-space:nowrap;background-color", html)    # nombres y cifras sin partir
        self.assertIn(frase.strip()[:40], html)


#: Lo que exige nbformat 4.5 a un cuaderno y a sus celdas (subconjunto del esquema oficial).
_NBFORMAT = {
    "type": "object", "required": ["cells", "metadata", "nbformat", "nbformat_minor"],
    "additionalProperties": False,
    "properties": {
        "nbformat": {"const": 4}, "nbformat_minor": {"const": 5},
        "metadata": {"type": "object", "properties": {
            "kernelspec": {"type": "object", "required": ["name", "display_name"]},
            "language_info": {"type": "object", "required": ["name"]}}},
        "cells": {"type": "array", "items": {"oneOf": [
            {"type": "object", "additionalProperties": False,
             "required": ["cell_type", "id", "metadata", "source"],
             "properties": {"cell_type": {"const": "markdown"}, "id": {"$ref": "#/$defs/id"},
                            "metadata": {"type": "object"}, "source": {"$ref": "#/$defs/texto"},
                            "attachments": {"type": "object"}}},
            {"type": "object", "additionalProperties": False,
             "required": ["cell_type", "id", "metadata", "source", "outputs", "execution_count"],
             "properties": {"cell_type": {"const": "code"}, "id": {"$ref": "#/$defs/id"},
                            "metadata": {"type": "object"}, "source": {"$ref": "#/$defs/texto"},
                            "outputs": {"type": "array"}, "execution_count": {"type": ["integer", "null"]}}}]}}},
    "$defs": {"id": {"type": "string", "pattern": "^[a-zA-Z0-9-_]+$", "minLength": 1, "maxLength": 64},
              "texto": {"oneOf": [{"type": "string"}, {"type": "array", "items": {"type": "string"}}]}},
}


class Ipynb(unittest.TestCase):
    """El informe como cuaderno de Jupyter: válido, con el comando real y sin salidas inventadas."""

    def cuaderno(self, comando="!ch resumen -p Cartas"):
        from chimera.report.ipynb import como_ipynb
        return como_ipynb(documento(), comando, "Cartas", "resumen")

    def test_es_un_nbformat_45_valido_y_sus_ids_no_se_repiten(self):
        import jsonschema
        nb = self.cuaderno()
        jsonschema.validate(nb, _NBFORMAT)
        ids = [c["id"] for c in nb["cells"]]
        self.assertEqual(len(ids), len(set(ids)))

    def test_la_unica_celda_de_codigo_es_el_comando_y_esta_sin_ejecutar(self):
        codigo = [c for c in self.cuaderno()["cells"] if c["cell_type"] == "code"]
        self.assertEqual([c["source"] for c in codigo], [["!ch resumen -p Cartas"]])
        self.assertEqual((codigo[0]["outputs"], codigo[0]["execution_count"]), ([], None))
        self.assertFalse([c for c in self.cuaderno("")["cells"] if c["cell_type"] == "code"])

    def test_portada_con_las_cifras_en_tabla_y_un_apartado_por_celda(self):
        nb = self.cuaderno()
        portada = "".join(nb["cells"][0]["source"])
        self.assertIn("# Cartas", portada)
        self.assertIn("| **Cartas** | 13 | 2.815 | 3 |", portada)
        self.assertIn("hora de Bogotá", portada)
        apartados = ["".join(c["source"]) for c in nb["cells"] if c["id"].startswith("apartado")]
        self.assertEqual(len(apartados), 1)
        self.assertTrue(apartados[0].startswith("## Qué es esto"))
        self.assertIn("| app/cards.py | 400 | lógica |", apartados[0])

    def test_markdown_no_se_come_los_guiones_bajos_ni_las_etiquetas(self):
        from chimera.report.markdown import escapar
        self.assertEqual(escapar("__init__.py <enum>"), "\\_\\_init\\_\\_.py &lt;enum&gt;")
        self.assertEqual(escapar("por `__init__` y a_b"), "por `__init__` y a\\_b")

    def test_nombre_de_archivo_sin_lo_que_windows_no_admite(self):
        from chimera.report.ipynb import nombre_archivo
        self.assertEqual(nombre_archivo("Trading tuff", "archivo", "Chart:Widget"),
                         "Trading_tuff_archivo_Chart_Widget.ipynb")


class Comandos(unittest.TestCase):
    def test_cada_informe_con_comando_existe_en_la_linea_de_ordenes(self):
        from chimera.cli import commands  # noqa: F401  (registra los comandos)
        from chimera.cli.command import REGISTRY
        for nombre in bridge.COMANDOS_CH.values():
            self.assertIn(nombre, REGISTRY.commands, nombre)

    def test_un_argumento_con_espacios_va_entre_comillas(self):
        self.assertEqual(bridge._arg("Trading tuff"), '"Trading tuff"')
        self.assertEqual(bridge._arg("chimera"), "chimera")


if __name__ == "__main__":
    unittest.main()
