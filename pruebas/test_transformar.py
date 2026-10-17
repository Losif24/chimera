"""
test_transformar.py — los cambios de texto de una orden (ordenar, unir, JSON, sangría…)
y su aplicación al documento del editor en UN solo paso de deshacer.
"""
from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QGuiApplication, QTextDocument          # noqa: E402

_app = QGuiApplication.instance() or QGuiApplication([])

from chimera.ui import transformar as t                            # noqa: E402
from chimera.ui.edicion import EditorTools                         # noqa: E402


class Lineas(unittest.TestCase):
    def test_ordenar_sin_mayusculas_y_con_numeros_por_valor(self):
        self.assertEqual(t.ordenar("b\nA\nc\n")[0], "A\nb\nc\n")
        self.assertEqual(t.ordenar("item10\nitem2\nitem1")[0], "item1\nitem2\nitem10")
        self.assertEqual(t.ordenar("a\nb\nc", descendente=True)[0], "c\nb\na")

    def test_ordenar_no_mueve_el_salto_final(self):
        self.assertEqual(t.ordenar("z\na\n")[0], "a\nz\n")

    def test_ordenar_lo_ordenado_lo_dice(self):
        texto, mensaje = t.ordenar("a\nb\n")
        self.assertEqual((texto, mensaje), ("a\nb\n", "Ya estaban en orden"))

    def test_ordenar_mezcla_de_tipos_no_revienta(self):
        self.assertEqual(t.ordenar("a1\na\n1\nb")[0], "1\na\na1\nb")

    def test_quitar_repetidas_deja_la_primera_y_respeta_las_vacias(self):
        self.assertEqual(t.quitar_repetidas("a\nb\na\n\n\nb\nc\n")[0], "a\nb\n\n\nc\n")
        self.assertEqual(t.quitar_repetidas("a\nb\n"), ("a\nb\n", "No hay líneas repetidas"))

    def test_unir(self):
        self.assertEqual(t.unir("    foo(a,\n        b,\n        c)")[0], "    foo(a, b, c)")
        self.assertEqual(t.unir("a\n\nb\n")[0], "a b\n")
        with self.assertRaises(t.Imposible):
            t.unir("sola")


class Letras(unittest.TestCase):
    def test_mayusculas_y_minusculas(self):
        self.assertEqual(t.mayusculas("canción")[0], "CANCIÓN")
        self.assertEqual(t.minusculas("CANCIÓN")[0], "canción")
        self.assertIn("Ya estaba", t.mayusculas("ABC")[1])


class Blancos(unittest.TestCase):
    def test_recortar_espacios_finales(self):
        self.assertEqual(t.recortar_espacios("a  \nb\t\n  \nc \n")[0], "a\nb\n\nc\n")
        self.assertEqual(t.recortar_espacios("a  ")[0], "a")
        self.assertEqual(t.recortar_espacios("a\nb\n")[1], "No sobra ningún espacio al final de las líneas")

    def test_recortar_cuenta_las_lineas(self):
        self.assertEqual(t.recortar_espacios("a \nb \nc\n")[1], "Quitados los espacios de 2 líneas")

    def test_salto_final(self):
        self.assertEqual(t.salto_final_poner("a")[0], "a\n")
        self.assertEqual(t.salto_final_poner("a\n")[0], "a\n")
        self.assertEqual(t.salto_final_poner("")[0], "")
        self.assertEqual(t.salto_final_quitar("a\n")[0], "a")
        self.assertEqual(t.salto_final_quitar("a")[0], "a")


class Json(unittest.TestCase):
    def test_formatear(self):
        crudo = '{"a":1,"b":[1,2,{"c":null}],"d":{},"e":[],"f":"x,y: z"}'
        esperado = ('{\n    "a": 1,\n    "b": [\n        1,\n        2,\n        {\n            "c": null\n'
                    '        }\n    ],\n    "d": {},\n    "e": [],\n    "f": "x,y: z"\n}')
        self.assertEqual(t.json_formatear(crudo)[0], esperado)

    def test_formatear_con_dos_espacios_y_con_tabulaciones(self):
        self.assertEqual(t.json_formatear('{"a":[1]}', 2)[0], '{\n  "a": [\n    1\n  ]\n}')
        self.assertEqual(t.json_formatear('{"a":1}', 4, tabs=True)[0], '{\n\t"a": 1\n}')

    def test_no_toca_numeros_ni_orden_ni_escapes(self):
        crudo = '{"z":1.0,"a":1e5,"n":12345678901234567890,"s":"\\"q\\" \\u00e9"}'
        compacto = t.json_compactar('{ "z" : 1.0 , "a" : 1e5 ,\n "n":12345678901234567890, "s":"\\"q\\" \\u00e9" }')[0]
        self.assertEqual(compacto, crudo)
        self.assertEqual(t.json_compactar(t.json_formatear(crudo)[0])[0], crudo)

    def test_compactar_y_salto_final(self):
        self.assertEqual(t.json_compactar('[\n  1,\n  2\n]\n')[0], "[1,2]\n")

    def test_json_roto_dice_donde(self):
        with self.assertRaises(t.Imposible) as c:
            t.json_formatear('{"a": 1,\n "b": }')
        self.assertIn("línea 2", str(c.exception))
        with self.assertRaises(t.Imposible):
            t.json_compactar("{'a': 1}")

    def test_json_demasiado_anidado_no_revienta(self):
        with self.assertRaises(t.Imposible):
            t.json_compactar("[" * 100000 + "]" * 100000)


class Sangria(unittest.TestCase):
    def test_conversiones(self):
        self.assertEqual(t.sangria_a_espacios("\tx\n\t\ty\n", 4)[0], "    x\n        y\n")
        self.assertEqual(t.sangria_a_tabulaciones("    x\n        y\n", 4)[0], "\tx\n\t\ty\n")
        self.assertEqual(t.sangria_a_espacios("x\n", 4)[1], "La sangría ya era de espacios")


class Reparto(unittest.TestCase):
    def test_todas_las_ordenes_del_menu_se_aplican(self):
        for nombre in t.ORDENES:
            with self.subTest(nombre=nombre):
                texto, mensaje = t.aplicar(nombre, '{"a": 1,\n "b": 2}\n', 4)
                self.assertIsInstance(texto, str)
                self.assertTrue(mensaje)

    def test_una_que_no_existe(self):
        with self.assertRaises(KeyError):
            t.aplicar("inventada", "x")


class EnElDocumento(unittest.TestCase):
    """`EditorTools.transformar` sobre un `QTextDocument` de verdad."""

    def montar(self, texto: str):
        doc = QTextDocument()
        doc.setPlainText(texto)
        doc.documentLayout()
        tools = EditorTools()
        tools.usar_documento(doc)
        return doc, tools

    def test_ordenar_el_archivo_entero_se_deshace_de_una_vez(self):
        doc, tools = self.montar("c\nb\na\n")
        doc.clearUndoRedoStacks()
        r = tools.transformar("ordenarAsc", 0, 0, 4)
        self.assertTrue(r["ok"] and r["cambiado"], r)
        self.assertEqual(doc.toPlainText(), "a\nb\nc\n")
        doc.undo()
        self.assertEqual(doc.toPlainText(), "c\nb\na\n")

    def test_con_seleccion_solo_toca_esas_lineas_completas(self):
        doc, tools = self.montar("z\nc\nb\na\ny\n")
        r = tools.transformar("ordenarAsc", 3, 6, 4)             # de mitad de «c» a mitad de «b»
        self.assertEqual(doc.toPlainText(), "z\nb\nc\na\ny\n")
        self.assertEqual((r["inicio"], r["fin"]), (2, 5))        # las dos líneas, seleccionadas

    def test_sin_cambio_no_toca_el_documento(self):
        doc, tools = self.montar("a\nb\n")
        doc.clearUndoRedoStacks()
        r = tools.transformar("ordenarAsc", 0, 0, 4)
        self.assertTrue(r["ok"])
        self.assertFalse(r["cambiado"])
        self.assertFalse(doc.isUndoAvailable())

    def test_unir_sin_seleccion_une_con_la_de_abajo(self):
        doc, tools = self.montar("a\n  b\nc\n")
        tools.transformar("unirLineas", 0, 0, 4)
        self.assertEqual(doc.toPlainText(), "a b\nc\n")

    def test_unir_en_la_ultima_linea_avisa(self):
        doc, tools = self.montar("a\nb")
        r = tools.transformar("unirLineas", 3, 3, 4)
        self.assertFalse(r["ok"])
        self.assertEqual(doc.toPlainText(), "a\nb")

    def test_mayusculas_de_la_palabra_del_cursor(self):
        doc, tools = self.montar("hola mundo\n")
        r = tools.transformar("mayusculas", 7, 7, 4)
        self.assertEqual(doc.toPlainText(), "hola MUNDO\n")
        self.assertEqual((r["inicio"], r["fin"]), (5, 10))

    def test_mayusculas_sin_nada_que_tocar(self):
        doc, tools = self.montar("a  b\n")
        r = tools.transformar("mayusculas", 2, 2, 4)
        self.assertFalse(r["cambiado"])
        self.assertEqual(doc.toPlainText(), "a  b\n")

    def test_recortar_toca_solo_las_lineas_con_espacios(self):
        doc, tools = self.montar("a  \nb\nc\t\n")
        doc.clearUndoRedoStacks()
        tools.transformar("recortarEspacios", 0, 0, 4)
        self.assertEqual(doc.toPlainText(), "a\nb\nc\n")
        doc.undo()
        self.assertEqual(doc.toPlainText(), "a  \nb\nc\t\n")

    def test_json_de_la_seleccion_y_del_archivo(self):
        doc, tools = self.montar('{"a":1}')
        tools.transformar("jsonFormatear", 0, 0, 2)
        self.assertEqual(doc.toPlainText(), '{\n  "a": 1\n}')

        doc, tools = self.montar('x = {"a":1}\n')
        tools.transformar("jsonCompactar", 4, 11, 2)
        self.assertEqual(doc.toPlainText(), 'x = {"a":1}\n')

    def test_json_roto_no_toca_nada(self):
        doc, tools = self.montar("{no es json}")
        r = tools.transformar("jsonFormatear", 0, 0, 4)
        self.assertFalse(r["ok"])
        self.assertIn("JSON", r["mensaje"])
        self.assertEqual(doc.toPlainText(), "{no es json}")

    def test_con_emojis_las_posiciones_siguen_bien(self):
        doc, tools = self.montar("😀 b\n😀 a\n")                  # el emoji ocupa dos unidades
        r = tools.transformar("ordenarAsc", 0, 0, 4)
        self.assertEqual(doc.toPlainText(), "😀 a\n😀 b\n")
        self.assertTrue(r["cambiado"])

    def test_sangria_a_tabulaciones_con_el_ancho_pedido(self):
        doc, tools = self.montar("a\n  b\n    c\n")
        tools.transformar("sangriaTabs", 0, 0, 2)
        self.assertEqual(doc.toPlainText(), "a\n\tb\n\t\tc\n")

    def test_lo_que_toca_todo_el_archivo_no_deja_el_archivo_elegido(self):
        doc, tools = self.montar("a  \nb\n")
        r = tools.transformar("recortarEspacios", 0, 3, 4)       # con algo elegido
        self.assertEqual(doc.toPlainText(), "a\nb\n")
        self.assertEqual((r["inicio"], r["fin"]), (-1, -1))

    def test_detectar_sangria_en_un_texto_que_aun_no_esta_puesto(self):
        _, tools = self.montar("")
        self.assertEqual(dict(tools.detectarSangriaEn("a\n\tb\n\t\tc\n")), {"estilo": "tabs", "ancho": 4})
        self.assertEqual(dict(tools.detectarSangriaEn("")), {})

    def test_salto_final_y_orden_desconocida(self):
        doc, tools = self.montar("a")
        tools.transformar("saltoFinalPoner", 0, 0, 4)
        self.assertEqual(doc.toPlainText(), "a\n")
        self.assertFalse(tools.transformar("inventada", 0, 0, 4)["ok"])

    def test_detectar_sangria(self):
        _, tools = self.montar("def f():\n  x = 1\n  if x:\n    y = 2\n")
        self.assertEqual(dict(tools.detectarSangria()), {"estilo": "espacios", "ancho": 2})
        _, tools = self.montar("a = 1\n")
        self.assertEqual(dict(tools.detectarSangria()), {})


if __name__ == "__main__":
    unittest.main()
