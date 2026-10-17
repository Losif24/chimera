"""
test_terminal_errores.py — el error que se lee en la salida de un comando (la ficha roja) y el
catálogo de comandos de cada shell (`terminal_comandos`).
"""
from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from chimera.ui import terminal_comandos as tcmd, terminal_errores as te

from .util import escribir


class LeerElError(unittest.TestCase):
    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="chimera_errores_"))
        self.raiz = escribir(self.base / "app", {"main.py": "def f():\n    return 1 / 0\nf()\n",
                                                  "src/index.js": "", "src/main.rs": "", "build.ps1": ""})

    def tearDown(self) -> None:
        shutil.rmtree(self.base, ignore_errors=True)

    def test_traceback_de_python(self):
        salida = ("Traceback (most recent call last):\n"
                  f'  File "{self.raiz / "main.py"}", line 3, in <module>\n    f()\n'
                  f'  File "{self.raiz / "main.py"}", line 2, in f\n    return 1 / 0\n           ~~^~~\n'
                  "ZeroDivisionError: division by zero\n")
        info = te.analizar(salida, str(self.raiz), "python main.py")
        self.assertEqual((info["herramienta"], info["tipo"], info["linea"]), ("Python", "ZeroDivisionError", 2))
        self.assertEqual(Path(info["ruta"]), self.raiz / "main.py")
        self.assertGreater(info["columna"], 0)
        self.assertEqual(info["comando"], "python main.py")
        self.assertEqual(te.ruta_visible(info["ruta"], str(self.raiz)), "main.py")

    def test_un_error_cualquiera_sin_traceback_no_es_de_python(self):
        self.assertIsNone(te.analizar("ValueError: algo\n", str(self.raiz)))

    def test_compiladores(self):
        info = te.analizar(" --> src/main.rs:2:5\n", str(self.raiz))
        self.assertIsNone(info)
        info = te.analizar("error[E0425]: cannot find value `x`\n --> src/main.rs:2:5\n", str(self.raiz))
        self.assertEqual((info["tipo"], info["linea"], info["columna"]), ("E0425", 2, 5))
        info = te.analizar("src/index.js(4,7): error TS2304: Cannot find name 'y'.\n", str(self.raiz))
        self.assertEqual((info["tipo"], info["linea"], info["columna"]), ("TS2304", 4, 7))

    def test_node(self):
        salida = (f"TypeError: x is not a function\n    at f ({self.raiz / 'src' / 'index.js'}:3:9)\n"
                  "    at node:internal/main:1:1\n")
        info = te.analizar(salida, str(self.raiz))
        self.assertEqual((info["herramienta"], info["tipo"], info["linea"], info["columna"]), ("Node", "TypeError", 3, 9))
        self.assertTrue(info["explicacion"])

    def test_powershell_con_su_script(self):
        salida = f"At {self.raiz / 'build.ps1'}:12 char:5\n+     Foo-Bar\n+     ~~~~~~~\nNo se encontró Foo-Bar\n"
        info = te.analizar(salida, str(self.raiz))
        self.assertEqual((info["herramienta"], info["linea"], info["columna"]), ("PowerShell", 12, 5))
        self.assertEqual(info["mensaje"], "No se encontró Foo-Bar")

    def test_comando_desconocido_en_cada_shell(self):
        for salida, nombre in (("gti : The term 'gti' is not recognized as a name of a cmdlet", "gti"),
                               ("'dirr' no se reconoce como un comando interno o externo,", "dirr"),
                               ('"gti" no se reconoce como un comando interno o externo,', "gti"),
                               ("bash: pyhton: command not found", "pyhton")):
            info = te.analizar(salida, str(self.raiz))
            self.assertEqual((info["tipo"], info["nombre"]), ("comando desconocido", nombre), salida)

    def test_sin_error(self):
        self.assertIsNone(te.analizar("", str(self.raiz)))
        self.assertIsNone(te.analizar("todo bien\n3 archivos\n", str(self.raiz)))


class Catalogo(unittest.TestCase):
    def setUp(self) -> None:
        self._parches = [mock.patch.object(tcmd, "programas", lambda estilo: {"git": ("git", r"C:\Git\cmd")}),
                         mock.patch.object(tcmd, "sondeados", lambda sid: None)]
        for p in self._parches:
            p.start()
        tcmd._CATALOGOS.clear()

    def tearDown(self) -> None:
        for p in self._parches:
            p.stop()
        tcmd._CATALOGOS.clear()

    def test_id_de_la_shell(self):
        self.assertEqual(tcmd.id_shell("Símbolo del sistema"), "cmd")
        self.assertEqual(tcmd.id_shell("Git Bash"), "bash")
        self.assertEqual(tcmd.id_shell("Windows PowerShell"), "powershell")
        self.assertEqual(tcmd.id_shell(""), "pwsh")

    def test_lo_que_trae_cada_shell(self):
        pwsh, cmd = tcmd.catalogo("pwsh"), tcmd.catalogo("cmd")
        self.assertEqual(pwsh["get-childitem"][1], "cmdlet")
        self.assertEqual(pwsh["git"][1], "programa")
        self.assertEqual(cmd["dir"][1], "interno")
        self.assertNotIn("get-childitem", cmd)
        self.assertTrue(tcmd.fiable("cmd"))
        self.assertFalse(tcmd.fiable("pwsh"))

    def test_parecidos(self):
        self.assertEqual(tcmd.parecidos("gti", ["gi", "git", "got"])[0], "git")
        self.assertEqual(tcmd.parecidos("pyhton", ["python", "pip"]), ["python"])
        self.assertEqual(tcmd.parecidos("zzzz", ["git"]), [])
        self.assertEqual(tcmd.distancia("status", "sttaus"), 1)

    def test_opciones_de_cada_comando(self):
        self.assertTrue(any(o == "--amend" for o, _ in tcmd.opciones("git", "commit", "pwsh")))
        self.assertEqual(tcmd.opciones("ls", "", "pwsh"), ())
        self.assertTrue(tcmd.opciones("ls", "", "bash"))


if __name__ == "__main__":
    unittest.main()
