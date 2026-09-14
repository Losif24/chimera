"""
test_terminal_core.py — el intérprete VT de la terminal, sin ventana.

`TerminalCore.js` es JavaScript puro: se carga en un `QJSEngine` y se le mete
texto como si viniera de ConPTY. Lo que se comprueba es lo que rompía la
terminal de antes: secuencias partidas entre dos trozos de salida (salían como
basura), colores de 24 bits de oh-my-posh, el ajuste diferido de línea (el
prompt de dos segmentos dejaba una línea en blanco), la pantalla alternativa,
el historial y las preguntas que la shell espera que se contesten.
"""
from __future__ import annotations

import json
import os
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QGuiApplication     # noqa: E402
from PySide6.QtQml import QJSEngine            # noqa: E402

_app = QGuiApplication.instance() or QGuiApplication([])

CORE = (Path(__file__).resolve().parent.parent / "ui" / "qml" / "components" / "TerminalCore.js")


class Core(unittest.TestCase):
    def setUp(self):
        self.js = QJSEngine()
        source = CORE.read_text(encoding="utf-8").replace(".pragma library", "", 1)
        result = self.js.evaluate(source, str(CORE))
        self.assertFalse(result.isError(), result.toString())
        self.js.evaluate("var emu = create(20, 5);")

    def feed(self, text: str) -> None:
        # Por JSON y no con `setProperty`: PySide no convierte a QJSValue un
        # texto con caracteres fuera del plano básico (emoji) y el trozo no
        # llegaba entero.
        result = self.js.evaluate(f"emu.feed(JSON.parse({json.dumps(json.dumps(text))}))")
        self.assertFalse(result.isError(), result.toString())

    def ev(self, expr: str):
        result = self.js.evaluate(expr)
        self.assertFalse(result.isError(), result.toString())
        return result.toVariant()

    def line(self, row: int) -> str:
        return self.ev(f"emu.lineText(emu.scrollback.length + {row})").rstrip()

    def test_texto_y_saltos(self):
        self.feed("hola\r\nmundo")
        self.assertEqual(self.line(0), "hola")
        self.assertEqual(self.line(1), "mundo")
        self.assertEqual(self.ev("emu.cx"), 5)

    def test_secuencia_partida_entre_dos_trozos(self):
        self.feed("a\x1b[3")
        self.feed("1mrojo\x1b[0m")
        self.assertEqual(self.line(0), "arojo")
        self.assertEqual(self.ev("emu.screen[0][1].f"), "#CD3131")
        self.assertEqual(self.ev("emu.screen[0][0].f"), "")

    def test_color_de_24_bits_y_256(self):
        self.feed("\x1b[38;2;10;20;30mX\x1b[48;5;196mY")
        self.assertEqual(self.ev("emu.screen[0][0].f"), "#0a141e")
        self.assertEqual(self.ev("emu.screen[0][1].b"), "#ff0000")

    def test_ajuste_diferido_sin_linea_en_blanco(self):
        self.feed("x" * 20)
        self.assertEqual(self.ev("emu.cy"), 0, "escribir justo hasta el borde no baja de línea")
        self.feed("\r\n")
        self.assertEqual(self.ev("emu.cy"), 1, "el salto real sólo baja una")
        self.feed("y" * 21)
        self.assertEqual(self.line(2), "y")

    def test_historial_y_region_de_scroll(self):
        for i in range(8):
            self.feed(f"linea{i}\r\n")
        self.assertEqual(self.ev("emu.scrollback.length"), 4)
        self.assertEqual(self.ev("emu.lineText(0)").rstrip(), "linea0")
        self.feed("\x1b[2;4r\x1b[4;1H\n")        # región 2-4: no va al historial
        self.assertEqual(self.ev("emu.scrollback.length"), 4)

    def test_pantalla_alternativa_restaura(self):
        self.feed("prompt> ")
        self.feed("\x1b[?1049h\x1b[Hvim")
        self.assertEqual(self.line(0), "vim")
        self.feed("\x1b[?1049l")
        self.assertEqual(self.line(0), "prompt>")
        self.assertEqual(self.ev("emu.cx"), 8)

    def test_contesta_da1_y_posicion(self):
        self.feed("ab\x1b[c\x1b[6n")
        self.assertEqual(self.ev("emu.takeReplies()"), "\x1b[?1;2c\x1b[1;3R")

    def test_emoji_ocupa_dos_y_nerd_font_uno(self):
        self.feed("\U0001F600a\ue0b0b")
        self.assertEqual(self.ev("emu.screen[0][0].w"), 2)
        self.assertEqual(self.ev("emu.screen[0][2].c"), "a")
        self.assertEqual(self.ev("emu.screen[0][3].w"), 1)
        self.assertEqual(self.ev("emu.cx"), 5)

    def test_borrar_insertar_y_titulo(self):
        self.feed("abcdef\x1b[1;3H\x1b[2P")
        self.assertEqual(self.line(0), "abef")
        self.feed("\x1b[1;2H\x1b[2@")
        self.assertEqual(self.line(0), "a  bef")
        self.feed("\x1b]0;mi titulo\x07")
        self.assertEqual(self.ev("emu.title"), "mi titulo")

    def test_ruta_de_error_bajo_el_cursor(self):
        self.feed('  File "C:\\p\\app.py", line 12, in <module>')
        link = self.ev("emu.linkAt(emu.scrollback.length, 12)")
        self.assertEqual(link, {"path": "C:\\p\\app.py", "line": 12})

    def test_seleccion_une_lineas_partidas(self):
        self.js.evaluate("emu = create(5, 3);")
        self.feed("abcdefgh\r\nxy")
        text = self.ev("emu.selectionText({line: 0, col: 0}, {line: 2, col: 4})")
        self.assertEqual(text, "abcdefgh\r\nxy")


if __name__ == "__main__":
    unittest.main()
