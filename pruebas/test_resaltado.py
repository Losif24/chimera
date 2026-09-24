"""
test_resaltado.py — el color del editor: la carga y el arcoíris de sangría.

Dos cosas que se rompieron de verdad y que no se ven mirando una captura.

La primera es de velocidad, pero se puede comprobar sin cronómetro: abrir un
archivo tiene que dejar el texto Y el interlineado puestos EN LA MISMA pasada.
Cuando eran dos —meter el texto y después recorrer el documento aplicando el
formato de párrafo— el editor maquetaba las diecisiete mil líneas dos veces, y
la segunda no añadía una sola letra.  Aquí no se mide el tiempo (una prueba que
mide milisegundos falla sola en cuanto la máquina está ocupada): se comprueba
que la carga en una pasada deja EXACTAMENTE el mismo documento que dejaba la de
dos, que es lo que hace que la de dos sobre.

La segunda es de vista: que los niveles de sangría contiguos se distingan.
"""
from __future__ import annotations

import colorsys
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import (QGuiApplication, QTextDocument,  # noqa: E402
                           QTextFormat)

_app = QGuiApplication.instance() or QGuiApplication([])

from chimera.render.theme import ARCOIRIS_CODE, RAINBOW, tema_code  # noqa: E402
from chimera.ui.highlighter import CodeHighlighter         # noqa: E402

CODIGO = "\n".join([
    "def afuera():",
    "    if condicion:",
    "        for i in rango:",
    "            hacer(i)",
    "    return 1",
])


def _tiene_fondo(fmt) -> bool:
    return fmt.hasProperty(QTextFormat.Property.BackgroundBrush)


def _resaltador(texto: str = "") -> tuple[CodeHighlighter, QTextDocument]:
    doc = QTextDocument()
    hl = CodeHighlighter()
    hl.setDocument(doc)
    hl.language = "Python"
    if texto:
        hl.loadText(texto)
        # `QSyntaxHighlighter` colorea desde la cola de eventos, y aquí no
        # hay ninguna girando: sin esto los formatos se quedan pendientes y
        # las comprobaciones de color no verían nada.  En la ventana esto no
        # hace falta — lo hace el bucle de eventos.
        hl.rehighlight()
    return hl, doc


class Carga(unittest.TestCase):
    """`loadText()` = poner el texto + poner el interlineado, de una vez."""

    def test_el_texto_llega_entero(self):
        _hl, doc = _resaltador(CODIGO)
        self.assertEqual(doc.toPlainText(), CODIGO)
        self.assertEqual(doc.blockCount(), CODIGO.count("\n") + 1)

    def test_todas_las_lineas_salen_con_el_interlineado(self):
        """Lo que hace que la segunda pasada sobre.

        El bloque nuevo hereda el formato de párrafo del sitio donde está el
        cursor, así que ponérselo al documento vacío ANTES de escribir vale
        para todos los que nacen detrás — incluido el último, que es el que
        se rompería si la herencia no se propagara hasta el final.
        """
        _hl, doc = _resaltador(CODIGO)
        for i in range(doc.blockCount()):
            fmt = doc.findBlockByNumber(i).blockFormat()
            self.assertEqual(fmt.lineHeight(), CodeHighlighter._LINE_HEIGHT,
                             f"la línea {i + 1} se quedó sin interlineado")

    def test_da_lo_mismo_que_las_dos_pasadas_de_antes(self):
        """La de una pasada y la de dos tienen que ser indistinguibles."""
        _a, doc_una = _resaltador(CODIGO)
        hl_dos, doc_dos = _resaltador()
        doc_dos.setPlainText(CODIGO)
        hl_dos.applyLineSpacing()
        self.assertEqual(doc_una.toPlainText(), doc_dos.toPlainText())
        for i in range(doc_una.blockCount()):
            self.assertEqual(
                doc_una.findBlockByNumber(i).blockFormat().lineHeight(),
                doc_dos.findBlockByNumber(i).blockFormat().lineHeight())

    def test_abrir_un_archivo_no_se_puede_deshacer(self):
        """Ctrl+Z nada más abrir deshacía la carga, no la primera edición."""
        _hl, doc = _resaltador(CODIGO)
        self.assertFalse(doc.isUndoAvailable())

    def test_cargar_encima_sustituye_y_no_acumula(self):
        hl, doc = _resaltador(CODIGO)
        hl.loadText("otro\n")
        self.assertEqual(doc.toPlainText(), "otro\n")


class Arcoiris(unittest.TestCase):
    """Un color por nivel de sangría, y que dos niveles pegados se distingan."""

    def test_estan_los_ocho_colores_del_programa_y_ninguno_repetido(self):
        """Los ocho de la paleta de CODE, cada uno una vez."""
        self.assertEqual(sorted(RAINBOW), sorted(ARCOIRIS_CODE))
        self.assertEqual(len(set(RAINBOW)), len(ARCOIRIS_CODE))

    def test_dos_niveles_seguidos_no_se_parecen(self):
        """El defecto que tenía: ordenados por tono, los tres primeros niveles
        —los que tiene casi todo el código— salían coral, naranja y oliva, y
        los tres juntos se leían como una mancha marrón.

        Un cuarto de vuelta del círculo de tono es el listón: por debajo de
        eso dos columnas contiguas no se separan de un vistazo.
        """
        def tono(hexa: str) -> float:
            r = int(hexa[1:3], 16) / 255
            g = int(hexa[3:5], 16) / 255
            b = int(hexa[5:7], 16) / 255
            return colorsys.rgb_to_hls(r, g, b)[0]

        for a, b in zip(RAINBOW, RAINBOW[1:]):
            distancia = abs(tono(a) - tono(b))
            distancia = min(distancia, 1.0 - distancia)   # es un círculo
            self.assertGreater(distancia, 0.25,
                               f"{a} y {b} son vecinos y se parecen demasiado")

    @staticmethod
    def _tramos(hl, primera=1, cuantas=100):
        """{nivel: [(línea, filas)]}, con el nivel sacado del orden de la x."""
        tramos = hl.indentGuides(primera, cuantas)
        xs = sorted({round(t["x"], 1) for t in tramos})
        out = {}
        for t in tramos:
            out.setdefault(xs.index(round(t["x"], 1)), []).append((t["line"], t["rows"]))
        return out

    def test_cada_nivel_es_una_columna_continua(self):
        """El defecto: como fondo de carácter, el interlineado dejaba una raya
        negra entre fila y fila.  Ahora cada nivel es UN tramo que abarca
        todas las filas seguidas que lo tienen."""
        hl, _doc = _resaltador(CODIGO)
        self.assertEqual(self._tramos(hl), {
            0: [(2, 4)],      # de «if condicion» a «return 1»
            1: [(3, 2)],      # «for» y «hacer(i)»
            2: [(4, 1)],      # «hacer(i)»
        })

    def test_cada_nivel_con_su_color_y_su_alfa(self):
        hl, _doc = _resaltador(CODIGO)
        tramos = sorted(hl.indentGuides(1, 100), key=lambda t: t["x"])
        colores = [t["color"] for t in tramos]
        self.assertEqual(len(set(colores)), 3)
        for color in colores:
            self.assertEqual(int(color[1:3], 16), CodeHighlighter._INDENT_ALPHA)

    def test_una_linea_en_blanco_no_corta_la_columna(self):
        """Toma los niveles comunes a la de arriba y la de abajo: la columna
        sigue entre dos bloques del mismo nivel y no deja cola al salir."""
        hl, _doc = _resaltador("def f():\n    a = 1\n\n    b = 2\n\nc = 3")
        self.assertEqual(self._tramos(hl), {0: [(2, 3)]})

    def test_apagarlo_no_pinta_nada(self):
        hl, _doc = _resaltador(CODIGO)
        hl.indentRainbow = False
        self.assertEqual(hl.indentGuides(1, 100), [])

    def test_sin_fondos_de_caracter(self):
        """El arcoíris ya no se mete en el documento: ningún rango con fondo."""
        _hl, doc = _resaltador(CODIGO)
        for i in range(doc.blockCount()):
            for rango in doc.findBlockByNumber(i).layout().formats():
                self.assertFalse(_tiene_fondo(rango.format))



class CromoCode(unittest.TestCase):
    """CODE es Chimera, no VS Code: lo activo va en blanco (bloque invertido) y los grises sin tinte."""

    @staticmethod
    def _rgb(hexa: str) -> tuple[int, int, int]:
        return int(hexa[1:3], 16), int(hexa[3:5], 16), int(hexa[5:7], 16)

    def test_lo_activo_es_blanco_con_tinta_oscura_encima(self):
        tema = tema_code()
        self.assertEqual((tema["accent"], tema["accent_alt"]), ("#FFFFFF", "#FFFFFF"))
        self.assertIs(tema["invert"], True)
        self.assertLess(max(self._rgb(tema["ink_inverse"])), 60)

    def test_el_cromo_es_gris_sin_azul(self):
        tema = tema_code()
        for clave in ("canvas", "background", "surface", "raised", "overlay", "border", "border_strong",
                      "ink", "ink_dim", "ink_faint", "accent_soft", "selection"):
            r, g, b = self._rgb(tema[clave])
            self.assertLessEqual(max(r, g, b) - min(r, g, b), 2, f"{clave} = {tema[clave]}")


class Shell(unittest.TestCase):
    """Los `.sh`: comentarios, cadenas y variables, sin tomar `$#` por un comentario."""

    def _color_en(self, linea: str, trozo: str, desde: int = 0) -> str:
        hl, doc = _resaltador()
        hl.language = "Shell"
        hl.loadText(linea)
        hl.rehighlight()
        pos = linea.index(trozo, desde)
        for rango in doc.firstBlock().layout().formats():
            if rango.start <= pos < rango.start + rango.length:
                return rango.format.foreground().color().name()
        return ""

    def _hex(self, hl_attr: str) -> str:
        from PySide6.QtGui import QColor
        return QColor(getattr(CodeHighlighter(), hl_attr)).name()

    def test_comentario_cadena_y_variable_dentro_de_comillas_dobles(self):
        linea = 'echo "Hola $USER" # saludo'
        self.assertEqual(self._color_en(linea, "Hola"), self._hex("_string_hex"))
        self.assertEqual(self._color_en(linea, "$USER"), self._hex("_decorator_hex"))
        self.assertEqual(self._color_en(linea, "# saludo"), self._hex("_comment_hex"))
        self.assertEqual(self._color_en(linea, "echo"), self._hex("_keyword_hex"))

    def test_almohadilla_que_no_es_comentario(self):
        self.assertEqual(self._color_en("n=${#lista[@]} && echo $#", "#"), self._hex("_decorator_hex"))
        self.assertEqual(self._color_en("if [ $# -gt 0 ]; then", "if"), self._hex("_conditional_hex"))

    def test_las_comillas_simples_no_expanden(self):
        self.assertEqual(self._color_en("echo 'sin $expandir'", "$expandir"), self._hex("_string_hex"))

    def test_el_editor_lo_reconoce(self):
        import shutil
        import tempfile
        from pathlib import Path
        from chimera.ui import bridge as puente
        carpeta = Path(tempfile.mkdtemp(prefix="chimera_sh_"))
        self.addCleanup(shutil.rmtree, carpeta, ignore_errors=True)
        (carpeta / "desplegar.sh").write_text("#!/bin/bash\ninstalar() {\n  echo hola\n}\n"
                                              "function limpiar {\n  rm -rf build\n}\n", encoding="utf-8")
        objeto = puente.Bridge.__new__(puente.Bridge)
        objeto._resolve_editable_path = lambda ruta: carpeta / ruta
        self.assertEqual(objeto.languageForPath("desplegar.sh"), "Shell")
        self.assertEqual(objeto.languageForPath("x.bash"), "Shell")
        self.assertEqual(objeto.lineCommentFor("Shell"), "#")
        self.assertTrue(puente._lang_icon_url("Shell").startswith("image://icono/terminal"))
        self.assertEqual([(s["name"], s["line"]) for s in objeto.fileSymbols("desplegar.sh")],
                         [("instalar", 2), ("limpiar", 5)])


if __name__ == "__main__":
    unittest.main()
