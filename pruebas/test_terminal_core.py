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
        self.assertEqual((link["path"], link["line"]), ("C:\\p\\app.py", 12))

    def test_seleccion_une_lineas_partidas(self):
        self.js.evaluate("emu = create(5, 3);")
        self.feed("abcdefgh\r\nxy")
        text = self.ev("emu.selectionText({line: 0, col: 0}, {line: 2, col: 4})")
        self.assertEqual(text, "abcdefgh\r\nxy")


class Redimensionar(Core):
    """Estrechar el panel (se abre DEPURACIÓN) cortaba cada fila: lo que no cabía se perdía y el
    cursor quedaba en otra fila que la de conhost, que sí recoloca su búfer."""

    def pantalla(self) -> list[str]:
        filas = int(self.ev("emu.rows"))
        return [self.line(r) for r in range(filas)]

    def todo(self) -> list[str]:
        total = int(self.ev("emu.lineCount()"))
        return [self.ev(f"emu.lineText({i})").rstrip() for i in range(total)]

    def test_estrechar_y_volver_no_pierde_nada(self):
        self.feed("abcdefghijklmnopqrstuvwxyz\r\n$ ")
        self.ev("emu.resize(10, 5)")
        self.assertEqual(self.pantalla()[:4], ["abcdefghij", "klmnopqrst", "uvwxyz", "$"])
        self.assertEqual((self.ev("emu.cx"), self.ev("emu.cy")), (2, 3))
        self.ev("emu.resize(20, 5)")
        self.assertEqual(self.pantalla()[:3], ["abcdefghijklmnopqrst", "uvwxyz", "$"])
        self.assertEqual((self.ev("emu.cx"), self.ev("emu.cy")), (2, 2))
        self.feed("ls")                                     # lo siguiente cae donde toca
        self.assertEqual(self.line(2), "$ ls")

    def test_lo_que_no_cabe_sube_al_historial(self):
        self.feed("x" * 60 + "\r\n$ ")
        self.ev("emu.resize(5, 5)")
        self.assertEqual(self.todo()[-5:], ["xxxxx"] * 4 + ["$"])
        self.assertEqual(self.ev("emu.cy"), 4)
        self.assertEqual("".join(self.todo()[:12]), "x" * 60)

    def test_ajuste_pendiente_sigue_en_la_fila_siguiente(self):
        self.feed("y" * 20)                                 # el cursor espera en la última columna
        self.ev("emu.resize(10, 5)")
        self.assertEqual((self.ev("emu.cx"), self.ev("emu.cy")), (0, 2))
        self.feed("Z")
        self.assertEqual(self.pantalla()[:3], ["y" * 10, "y" * 10, "Z"])

    def test_un_caracter_ancho_no_se_parte(self):
        self.feed("abcd\U0001F600e")
        self.ev("emu.resize(5, 5)")
        self.assertEqual(self.pantalla()[:2], ["abcd", "\U0001F600e"])

    def test_el_inicio_de_lo_tecleado_va_con_el_texto(self):
        self.feed("x" * 15 + "\r\nPS C:\\> ")
        marca = "{line: emu.trimmed + emu.scrollback.length + 1, col: 8}"
        self.ev(f"var m = {marca}; emu.resize(4, 5, [m]);")
        self.assertEqual((self.ev("m.line - emu.trimmed - emu.scrollback.length"), self.ev("m.col")),
                         (self.ev("emu.cy"), self.ev("emu.cx")))
        self.assertEqual((self.ev("emu.cx"), self.ev("emu.cy")), (0, 4))

    def test_el_historial_largo_tambien_se_recoloca(self):
        self.js.evaluate("emu = create(10, 2);")
        self.feed("0123456789abcde\r\nfin\r\n\r\n$ ")
        self.ev("emu.resize(20, 2)")
        self.assertIn("0123456789abcde", self.todo())

    def test_ir_y_venir_de_ancho_no_inventa_espacios(self):
        # La línea que cruza del historial a la pantalla se corta ahí (conhost sólo tiene la
        # pantalla): su trozo corto no puede rellenarse hasta el ancho entero al volver a unirla.
        self.js.evaluate("emu = create(10, 4);")
        lineas = [f"L{i} " + "x" * (14 if i % 3 == 0 else 3) for i in range(6)]
        self.feed("\r\n".join(lineas) + "\r\n")
        for ancho in (6, 10, 4, 10, 7):
            self.ev(f"emu.resize({ancho}, 4)")
            self.assertEqual(self.ev("emu.plainText(100)"), lineas, ancho)

    def test_la_pantalla_alternativa_solo_se_recorta(self):
        self.feed("\x1b[?1049h" + "q" * 20)
        self.ev("emu.resize(10, 5)")
        self.assertEqual(self.ev("emu.lineText(0)").rstrip(), "q" * 10)

    # ── los comandos que marca la shell (OSC 133) ──────────────────────────
    def prompt(self, code: str | None = None) -> None:
        fin = "" if code is None else f"\x1b]133;D{';' + code if code else ''}\x07"
        self.feed(fin + "\x1b]133;A\x07PS> \x1b]133;B\x07")

    def test_un_comando_con_su_codigo_y_su_salida(self):
        self.prompt()
        self.assertTrue(self.ev("emu.atPrompt"))
        self.assertEqual(self.ev("emu.inputStart.col"), 4)
        self.feed("python x.py")
        self.ev("emu.markCommand('python x.py')")
        self.assertFalse(self.ev("emu.atPrompt"))
        self.feed("\r\nTraceback\r\nNameError: x\r\n")
        self.prompt("1")
        hecho = self.ev("emu.takeFinished()")
        self.assertEqual(len(hecho), 1)
        self.assertEqual((hecho[0]["command"], hecho[0]["code"], hecho[0]["done"]), ("python x.py", 1, True))
        self.assertEqual(self.ev("emu.commandOutput(emu.commands[0], 50)"), "Traceback\r\nNameError: x")
        self.assertEqual(self.ev("emu.takeFinished()"), [])

    def test_fin_sin_comando_no_cuenta_y_cmd_sin_codigo(self):
        self.prompt("0")                         # el primer prompt: nada que cerrar
        self.assertEqual(self.ev("emu.commands.length"), 0)
        self.ev("emu.markCommand('dir')")
        self.prompt("")                          # cmd: 133;D sin código
        self.assertIsNone(self.ev("emu.commands[0].code"))
        self.ev("emu.markCommand('nosuchcmd')")
        self.feed("\x1b]9001;CmdNotFound;nosuchcmd\x1b\\no se reconoce\r\n")
        self.prompt("")
        self.assertEqual(self.ev("emu.commands[1].notFound"), "nosuchcmd")
        self.assertEqual(self.ev("emu.commands[1].code"), 1)

    def test_los_comandos_se_recolocan_al_cambiar_el_ancho_y_se_van_con_cls(self):
        self.ev("emu = create(20, 6);")
        for i in range(3):
            self.prompt(None if i == 0 else "0")
            self.feed("x" * 14)                  # «PS> » + 14 = 18 de 20
            self.ev("emu.markCommand('x')")
            self.feed("\r\n")
        self.prompt("0")
        antes = self.ev("emu.commands.map(function(c){return c.line})")
        self.ev("emu.resize(10, 6)")             # cada prompt ocupa ahora dos filas
        despues = self.ev("emu.commands.map(function(c){return c.line})")
        self.assertEqual(len(despues), 3)
        self.assertEqual([despues[k + 1] - despues[k] for k in range(2)], [2, 2])
        self.assertNotEqual(antes, despues)
        self.assertEqual(self.ev("emu.commands[1].inputCol"), 4)
        self.feed("\x1b[2J\x1b[3J\x1b[H")
        self.assertEqual(self.ev("emu.commands.length"), 0)

    def test_limpiar_no_olvida_el_comando_que_corre(self):
        # `nest start --watch` limpia la pantalla en cada compilación: Reiniciar seguía sin ver nada.
        self.prompt(None)
        self.ev("emu.markCommand('nest start --watch')")
        self.feed("\r\nviejo\r\n")
        for limpieza in ("\x1b[2J\x1b[3J\x1b[H", "\x1bc"):
            self.feed(limpieza + "Found 0 errors\r\n")
            self.assertEqual(self.ev("emu.commands.length"), 1)
            self.assertFalse(self.ev("emu.commands[0].done"))
            self.assertEqual(self.ev("emu.commandsBetween(0, 10).length"), 0)
            self.assertIn("Found 0 errors", self.ev("emu.commandOutput(emu.commands[0], 50)"))
        self.prompt("0")
        self.assertTrue(self.ev("emu.commands[0].done"))

    def test_el_prompt_transitorio_no_acaba_el_comando(self):
        # oh-my-posh repinta el prompt al pulsar Intro (133;A/B otra vez); el comando empieza en 133;C.
        self.prompt(None)
        self.ev("emu.markCommand('npm run dev')")
        self.feed("\x1b]133;A\x1b\\> \x1b]133;B\x1b\\\x1b]133;C\x1b\\\r\nReady\r\n")
        self.assertFalse(self.ev("emu.atPrompt"))
        self.assertFalse(self.ev("emu.commands[0].done"))

    def test_forma_del_cursor(self):
        self.feed("\x1b[5 q")
        self.assertEqual(self.ev("emu.cursorShape"), "bar")
        self.feed("\x1b[4 q")
        self.assertEqual(self.ev("emu.cursorShape"), "underline")
        self.feed("\x1b[0 q")
        self.assertEqual(self.ev("emu.cursorShape"), "block")

    def test_enlace_con_sus_columnas(self):
        self.ev("emu = create(60, 4);")
        self.feed('  File "C:\\p\\main.py", line 12, in <module>')
        enlace = self.ev("emu.linkAt(emu.scrollback.length, 10)")
        self.assertEqual((enlace["path"], enlace["line"]), ("C:\\p\\main.py", 12))
        self.assertEqual((enlace["from"], enlace["to"]), (2, 29))

    def enlace_en(self, linea: str, marca: str, cols: int = 80, desplazo: int = 1):
        """El enlace bajo la letra `desplazo` de `marca`, tras escribir `linea` en una terminal de `cols`."""
        self.ev(f"emu = create({cols}, 4);")
        self.feed(linea)
        return self.ev(f"emu.linkAt(emu.scrollback.length, {linea.index(marca) + desplazo})")

    def test_direccion_web_con_ip_no_es_una_ruta(self):
        # Antes `//127.0.0.1` con la «línea» 5000: Ctrl+clic abría un archivo que no existe.
        linea = " * Running on http://127.0.0.1:5000/ (Press CTRL+C to quit)"
        enlace = self.enlace_en(linea, "127.0")
        self.assertEqual((enlace["url"], enlace["path"], enlace["line"]), ("http://127.0.0.1:5000/", "", 0))
        self.assertEqual((enlace["from"], enlace["to"]), (linea.index("http"), linea.index("5000/") + 4))
        self.assertIsNone(self.enlace_en(linea, "Running"))
        self.assertIsNone(self.enlace_en(linea, "CTRL"))

    def test_lo_que_imprimen_los_servidores(self):
        for linea, marca, url in (
            ("  ➜  Local:   http://localhost:5173/", "localhost", "http://localhost:5173/"),
            ("  ➜  Network: http://192.168.1.20:5173/", "192.168", "http://192.168.1.20:5173/"),
            (" * Running on http://0.0.0.0:8000", "0.0.0.0", "http://0.0.0.0:8000"),
            ("Listening on 127.0.0.1:8080", "127.0.0.1", "127.0.0.1:8080"),
            ("Server running at localhost:3000.", "localhost", "localhost:3000"),
        ):
            with self.subTest(linea=linea):
                self.assertEqual(self.enlace_en(linea, marca)["url"], url)

    def test_la_puntuacion_de_la_frase_no_es_del_enlace(self):
        linea = "abre (http://localhost:3000/ok)."
        self.assertEqual(self.enlace_en(linea, "localhost")["url"], "http://localhost:3000/ok")
        self.assertIsNone(self.enlace_en(linea, ").", desplazo=0))     # el «)» final ya no es suyo

    def test_enlace_partido_en_dos_filas(self):
        self.ev("emu = create(20, 5);")
        self.feed("http://localhost:5173/algo/largo")
        base = "emu.scrollback.length"
        segunda = self.ev(f"emu.linkAt({base} + 1, 3)")
        self.assertEqual(segunda["url"], "http://localhost:5173/algo/largo")
        self.assertEqual((segunda["from"], segunda["to"]), (0, 11))
        self.assertEqual(self.ev(f"emu.linkAt({base}, 5)")["url"], segunda["url"])

    def test_direcciones_rotas_no_se_subrayan(self):
        for linea, marca in (("999.1.1.1:80 ahora", "999"), ("http://host:99999/ ahora", "host"),
                             ("ws://localhost:3000", "localhost")):
            with self.subTest(linea=linea):
                self.assertFalse((self.enlace_en(linea, marca) or {}).get("url"))

    def test_las_rutas_siguen_siendo_rutas(self):
        enlace = self.enlace_en("src/app.py:10:5 y en http://localhost:3000", "app.py")
        self.assertEqual((enlace["path"], enlace["line"], enlace["url"]), ("src/app.py", 10, ""))
        enlace = self.enlace_en("src/app.py:10:5 y en http://localhost:3000", "localhost")
        self.assertEqual((enlace["url"], enlace["path"]), ("http://localhost:3000", ""))

    def test_una_linea_enorme_no_congela_el_enlace(self):
        # 20 000 letras seguidas: la expresión de rutas probaba cada inicio contra todo lo demás.
        import time
        self.ev("emu = create(80, 5);")
        self.feed("a" * 20000)
        antes = time.perf_counter()
        self.assertIsNone(self.ev("emu.linkAt(emu.scrollback.length + 2, 10)"))
        self.assertLess(time.perf_counter() - antes, 1.0)


if __name__ == "__main__":
    unittest.main()
