"""
test_edicion.py — plegar bloques y varios cursores, sobre un `QTextDocument`.

Sin ventana: el mismo documento que maqueta el `TextEdit` de CODE, con el
`EditorTools` que usa `EditorPane.qml`.
"""
from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QGuiApplication, QTextCursor, QTextDocument     # noqa: E402

_app = QGuiApplication.instance() or QGuiApplication([])

from chimera.ui.edicion import EditorTools, sangria          # noqa: E402

CODIGO = """class Motor:
    def __init__(self):
        self.velas = []

    def senales(self):
        for vela in self.velas:
            if vela:
                print(vela)
        return 1


def main():
    pass
"""


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.doc = QTextDocument()
        self.doc.setPlainText(CODIGO)
        self.doc.documentLayout()          # como en CODE: sin maquetación no hay contentsChange
        self.tools = EditorTools()
        self.tools.usar_documento(self.doc)

    def visibles(self) -> list[int]:
        return [self.doc.findBlockByNumber(n).isVisible() for n in range(self.doc.blockCount())]

    def texto(self) -> str:
        return self.doc.toPlainText()


class Plegar(Base):
    def test_sangria(self):
        self.assertEqual(sangria("    x"), 4)
        self.assertEqual(sangria("\tx"), 4)
        self.assertIsNone(sangria("   "))

    def test_que_lineas_se_pueden_plegar(self):
        filas = {f["line"]: f["foldable"] for f in self.tools.rows(1, 20)}
        self.assertTrue(filas[1])       # class
        self.assertTrue(filas[2])       # def __init__
        self.assertFalse(filas[3])
        self.assertTrue(filas[6])       # for
        self.assertFalse(filas[9])      # return
        self.assertTrue(filas[12])      # def main

    def test_plegar_esconde_el_cuerpo_sin_tocar_el_texto(self):
        antes = self.texto()
        self.assertEqual(self.tools.fold(5), 5)
        self.assertEqual(self.visibles()[5:9], [False] * 4)
        self.assertTrue(self.visibles()[9])           # la línea en blanco de después no
        self.assertEqual(self.tools.hiddenCount(), 4)
        self.assertEqual(self.texto(), antes)
        fila = next(f for f in self.tools.rows(1, 20) if f["line"] == 5)
        self.assertTrue(fila["folded"])
        self.assertEqual(fila["hidden"], 4)

    def test_filas_y_lineas_se_traducen(self):
        self.tools.fold(5)
        self.assertEqual(self.tools.lineOfRow(5), 5)
        self.assertEqual(self.tools.lineOfRow(6), 10)
        self.assertEqual(self.tools.rowOfLine(10), 6)
        self.assertEqual(self.tools.rowOfLine(7), 5)        # oculta: la fila de su cabecera

    def test_dentro_de_un_bloque_pliega_el_que_lo_contiene(self):
        self.assertEqual(self.tools.fold(8), 7)             # print → su if
        self.assertFalse(self.visibles()[7])

    def test_desplegar_por_cabecera_o_por_el_cursor(self):
        self.tools.fold(1)
        self.assertFalse(self.visibles()[4])
        self.assertTrue(self.tools.unfoldAt(self.doc.findBlockByNumber(6).position()))
        self.assertTrue(all(self.visibles()))
        self.assertEqual(self.tools.hiddenCount(), 0)
        self.assertTrue(self.tools.toggle(12))
        self.assertTrue(self.tools.toggle(12))
        self.assertTrue(all(self.visibles()))

    def test_plegar_y_desplegar_todo(self):
        self.tools.foldAll()
        filas = [f["line"] for f in self.tools.rows(1, 50)]
        self.assertIn(1, filas)
        self.assertIn(12, filas)
        self.assertNotIn(3, filas)
        self.tools.unfoldAll()
        self.assertTrue(all(self.visibles()))

    def test_rango_y_cabeceras_que_contienen(self):
        self.assertEqual(self.tools.foldRange(5), [5, 9])
        self.assertEqual(self.tools.foldRange(3), [])
        self.assertEqual(self.tools.enclosing(8), [1, 5, 6, 7])
        self.assertEqual(self.tools.enclosing(3), [1, 2])
        self.assertEqual(self.tools.enclosing(13), [12])
        self.assertEqual(self.tools.enclosing(5), [1, 5])

    def test_flechas_saltan_lo_plegado(self):
        self.tools.fold(5)
        cabecera = self.doc.findBlockByNumber(4)
        fin = cabecera.position() + len(cabecera.text())
        despues = self.doc.findBlockByNumber(9).position()
        self.assertEqual(self.tools.skipFold(fin, "right"), despues)
        self.assertEqual(self.tools.skipFold(despues, "left"), fin)
        self.assertEqual(self.doc.findBlock(self.tools.skipFold(cabecera.position() + 4, "down")).blockNumber(), 9)
        self.assertEqual(self.tools.skipFold(fin - 1, "right"), -1)
        self.assertTrue(all(self.visibles()[n] for n in (4, 9)))

    def test_intro_en_cabecera_plegada_va_detras(self):
        self.tools.fold(5)
        cabecera = self.doc.findBlockByNumber(4)
        cursor = self.tools.newlineAfterFold(cabecera.position() + len(cabecera.text()))
        nuevo = self.doc.findBlock(cursor)
        self.assertEqual(nuevo.blockNumber(), 9)              # tras el return 1 (línea 9)
        self.assertTrue(nuevo.isVisible())
        self.assertEqual(nuevo.text(), "    ")
        self.assertEqual(self.tools.hiddenCount(), 4)          # lo plegado sigue plegado
        self.assertEqual(self.tools.newlineAfterFold(cabecera.position()), -1)

    def test_escribir_con_lineas_plegadas_actualiza_el_mapa(self):
        self.tools.fold(5)
        cursor = self.doc.find("class")
        cursor.insertText("clase\n")
        # Una línea más arriba: la cabecera pasa a la 6, lo oculto a 7-10 y la 11 se ve en la fila 7.
        self.assertEqual(self.tools.rowOfLine(11), 7)
        self.assertEqual(self.tools.rowOfLine(8), 6)


class LineasMovidas(Base):
    def test_avisa_de_lineas_insertadas_y_borradas(self):
        avisos = []
        self.tools.lineasMovidas.connect(lambda linea, delta, inicio: avisos.append((linea, delta, inicio)))
        cursor = QTextCursor(self.doc)
        cursor.setPosition(self.doc.findBlockByNumber(2).position())      # principio de la línea 3
        cursor.insertText("x = 1\ny = 2\n")
        cursor.setPosition(self.doc.findBlockByNumber(0).position() + 3)   # dentro de la línea 1
        cursor.insertText("a")
        cursor.setPosition(self.doc.findBlockByNumber(3).position())
        cursor.setPosition(self.doc.findBlockByNumber(5).position(), QTextCursor.MoveMode.KeepAnchor)
        cursor.removeSelectedText()
        self.assertEqual(avisos, [(3, 2, True), (4, -2, True)])


class Cursores(Base):
    def posiciones(self, *lineas_columnas):
        return [{"a": self.doc.findBlockByNumber(l - 1).position() + c,
                 "p": self.doc.findBlockByNumber(l - 1).position() + c} for l, c in lineas_columnas]

    def test_escribir_en_varios_cursores_y_deshacer_de_una_vez(self):
        cursores = self.posiciones((3, 18), (8, 26))
        salida = self.tools.insertAll(cursores, "_x")
        self.assertIn("self.velas_x = []", self.texto())
        self.assertIn("print(vela_x)", self.texto())
        self.assertEqual(salida[0]["p"], cursores[0]["p"] + 2)
        self.assertEqual(salida[1]["p"], cursores[1]["p"] + 4)   # se corrió 2 por el de arriba
        self.doc.undo()
        self.assertEqual(self.texto(), CODIGO)

    def test_retroceso_supr_y_seleccion(self):
        cursores = self.posiciones((3, 18), (8, 26))
        self.tools.deleteAt(cursores, False)
        self.assertIn("self.vela = []", self.texto())
        self.assertIn("print(vel)", self.texto())
        base = self.doc.findBlockByNumber(11).position()
        self.tools.insertEach([{"a": base, "p": base + 3}], ["async def"])
        self.assertIn("async def main", self.texto())

    def test_cursores_en_el_mismo_sitio_se_funden(self):
        cursores = self.posiciones((1, 0), (1, 0))
        salida = self.tools.insertAll(cursores, "#")
        self.assertTrue(self.texto().startswith("#class"))
        self.assertTrue(salida[1]["dup"])

    def test_intro_con_sangria_y_movimientos(self):
        cursores = self.posiciones((3, 23))
        salida = self.tools.newlineEach(cursores)
        self.assertIn("self.velas = []\n        ", self.texto())
        pos = self.doc.findBlockByNumber(1).position() + 8
        self.assertEqual(self.tools.vertical(pos, 1), self.doc.findBlockByNumber(2).position() + 8)
        movidos = self.tools.moveAll([{"a": pos, "p": pos}], "home", False)
        self.assertEqual(movidos[0]["p"], self.doc.findBlockByNumber(1).position() + 4)
        self.assertTrue(salida)

    def test_apariciones(self):
        self.assertEqual(len(self.tools.occurrences("vela", True)), 5)
        self.assertEqual(len(self.tools.occurrences("VELA", False)), 5)
        self.assertEqual(self.tools.occurrences("VELA", True), [])

    def test_visible_y_fin_de_cabecera(self):
        self.tools.fold(5)
        dentro = self.doc.findBlockByNumber(6).position() + 3
        cabecera = self.doc.findBlockByNumber(4)
        self.assertEqual(self.tools.visibleAt(dentro), cabecera.position() + len(cabecera.text()))
        fila = next(f for f in self.tools.rows(1, 20) if f["line"] == 5)
        self.assertEqual(fila["end"], cabecera.position() + len(cabecera.text()))

    def test_vertical_se_salta_lo_plegado(self):
        self.tools.fold(5)
        pos = self.doc.findBlockByNumber(4).position() + 4
        destino = self.tools.vertical(pos, 1)
        self.assertEqual(self.doc.findBlock(destino).blockNumber(), 9)


class LeerSinElDocumento(Base):
    """Lo que el editor pregunta en cada tecla, contestado leyendo un bloque (no `editor.text`)."""

    def posicion(self, trozo: str, extra: int = 0) -> int:
        return self.texto().index(trozo) + extra

    def test_columna(self):
        self.assertEqual(self.tools.columnOf(self.posicion("self.velas = []")), 9)

    def test_llave_y_su_pareja(self):
        abre = self.posicion("__init__(") + len("__init__")
        self.assertEqual(self.tools.bracketNear(abre + 1, "([{)]}"), abre)
        self.assertEqual(self.tools.matchBracket(abre, "([{", ")]}"), abre + 5)
        cierra = self.posicion("[]") + 1
        self.assertEqual(self.tools.matchBracket(cierra, "([{", ")]}"), cierra - 1)

    def test_trozo_y_palabra(self):
        p = self.posicion("senales", 3)
        inicio, fin = self.tools.wordStart(p), self.tools.wordEnd(p)
        self.assertEqual(self.tools.texto(inicio, fin), "senales")
        self.assertEqual(self.tools.texto(0, 13), "class Motor:\n")

    def test_emoji_cuenta_como_dos(self):
        """Las posiciones del editor son UTF-16: tras un emoji, todo va dos por delante."""
        self.doc.setPlainText("x = '😀(a)'\n")
        abre = 7                                    # x = '😀 → 4 + 1 + 2
        self.assertEqual(self.tools.texto(abre, abre + 1), "(")
        self.assertEqual(self.tools.matchBracket(abre, "([{", ")]}"), abre + 2)

    def test_palabras_para_sugerir(self):
        self.tools.refrescarPalabras()
        self.assertEqual(self.tools.palabras("vel", 8), ["velas", "vela"])
        self.assertEqual(self.tools.palabras("senales", 8), [])          # la misma no se sugiere

    def test_seleccionar_no_es_editar(self):
        """El editor pregunta esto en `textChanged`, que Qt emite también al seleccionar."""
        antes = self.tools.ediciones()
        cursor = QTextCursor(self.doc)
        cursor.setPosition(3)
        cursor.setPosition(8, QTextCursor.MoveMode.KeepAnchor)
        self.assertEqual(self.tools.ediciones(), antes)
        cursor.insertText("x")
        self.assertGreater(self.tools.ediciones(), antes)


class SinCopiarElDocumento(Base):
    """Intro, Retroceso, pares, pausas al escribir y abrir por tramos: sin `editor.text` entero."""

    def posicion(self, trozo: str) -> int:
        return self.texto().index(trozo)

    def test_limites_de_linea_y_de_tramo(self):
        p = self.posicion("self.velas = []")
        linea = self.tools.limitesDeLinea(p + 3)
        self.assertEqual(self.tools.texto(linea["start"], linea["end"]), "        self.velas = []")
        fin_linea2 = self.posicion("        self.velas")              # el principio de la 3.ª: no cuenta
        tramo = self.tools.lineasDeTramo(self.posicion("    def __init__"), fin_linea2)
        self.assertEqual(self.tools.texto(tramo["start"], tramo["end"]), "    def __init__(self):")
        self.assertEqual(self.tools.inicioDeLinea(2), self.posicion("    def __init__"))
        self.assertEqual(self.tools.lineas(), self.doc.blockCount())

    def test_buscar_en_el_archivo(self):
        self.assertEqual(self.tools.posicionesDe("VELA", False),
                         [i for i in range(len(self.texto())) if self.texto().lower().startswith("vela", i)])
        self.assertEqual(self.tools.posicionesDe("VELA", True), [])
        self.doc.setPlainText("😀 vela vela")
        self.assertEqual(self.tools.posicionesDe("vela", False), [3, 8])     # el emoji ocupa dos

    def test_tras_escribir_solo_lo_tocado(self):
        self.tools.refrescarPalabras()
        ancho = self.tools.anchoMaximo(8.0, 80.0)
        self.assertEqual(ancho, max(len(linea) for linea in CODIGO.split("\n")) * 8.0)
        cursor = QTextCursor(self.doc)
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText("\n" + "palabraNuevaMuyLarga " * 6)
        nuevo = self.tools.trasEscribir(8.0, 80.0)
        self.assertGreater(nuevo, ancho)
        self.assertIn("palabraNuevaMuyLarga", self.tools.palabras("palabraN", 5))
        self.assertEqual(self.tools.anchoDeTexto("a\n\tbb\nccc", 8.0, 80.0), 80.0 + 16.0)
        # Y cuántas líneas tiene: el canal de números nace con sus dígitos (EditorPane).
        self.assertEqual(self.tools.lineasMedidas(), 3)

    def test_sugerencias_por_iniciales(self):
        self.doc.setPlainText("velas_totales = 1\nvalorTemporal = 2\nverMas = 3\n")
        self.tools.refrescarPalabras()
        textos = [p["texto"] for p in self.tools.palabrasParecidas("vt", 5)]
        self.assertEqual(textos[:2], ["valorTemporal", "velas_totales"])
        primera = self.tools.palabrasParecidas("vt", 5)[0]
        self.assertEqual(primera["marcas"], [[0, 1], [5, 6]])
        self.assertEqual([p["texto"] for p in self.tools.palabrasParecidas("verma", 5)], ["verMas"])

    def test_abrir_por_tramos(self):
        texto = "\n".join(f"linea {n}" for n in range(1, 11))
        trozos = [self.tools.primerTramo(texto, 4)]
        while self.tools.quedaResto():
            trozos.append(self.tools.siguienteTramo(3))
        self.assertEqual("".join(trozos), texto)
        self.assertEqual(trozos[0], "linea 1\nlinea 2\nlinea 3\nlinea 4")
        self.assertTrue(all(t.startswith("\n") for t in trozos[1:]))
        self.assertEqual(self.tools.primerTramo("corto", 4), "corto")
        self.assertFalse(self.tools.quedaResto())


class RevertirGit(unittest.TestCase):
    """`revertChange` con las marcas reales de `git_lineas.comparar`."""

    def revertir(self, base: str, actual: str) -> str:
        from chimera.ui.git_lineas import comparar
        doc = QTextDocument()
        doc.setPlainText(actual)
        tools = EditorTools()
        tools.usar_documento(doc)
        marcas = comparar(base, actual)
        self.assertTrue(marcas)
        for marca in reversed(marcas):          # de abajo arriba: las líneas de encima no se mueven
            self.assertGreaterEqual(tools.revertChange(marca), 0)
        return doc.toPlainText()

    def test_cada_tipo_vuelve_al_commit(self):
        casos = [
            ("a\nb\nc\n", "a\nB\nc\n"),            # cambiada
            ("a\nb\nc\n", "a\nb\nx\ny\nc\n"),      # nuevas en medio
            ("a\nb\nc\n", "a\nc\n"),               # borrada en medio
            ("a\nb", "a\nb\nc"),                   # nueva al final, sin salto final
            ("a\nb\nc", "a"),                      # borradas al final
            ("a\nb", "a\nz"),                      # cambiada la última, sin salto
            ("uno\ndos\ntres\n", "cero\nuno\ntres\ncuatro\n"),
        ]
        for base, actual in casos:
            with self.subTest(actual=actual):
                self.assertEqual(self.revertir(base, actual), base)


if __name__ == "__main__":
    unittest.main()
