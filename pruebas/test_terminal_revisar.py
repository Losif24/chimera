"""
test_terminal_revisar.py — los errores de la línea de la terminal ANTES de pulsar Intro.

Catálogo fijo (sin el PATH ni el perfil de esta máquina) y una carpeta temporal: lo que se
comprueba es lo que dice `revisar`, no lo que haya instalado aquí.
"""
from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from chimera.ui import terminal_comandos as tcmd, terminal_revisar as tr

from .util import escribir

PROGRAMAS = {"git": ("git", r"C:\Git\cmd"), "python": ("python", r"C:\Python"), "node": ("node", r"C:\node"),
             "npm": ("npm", r"C:\node"), "findstr": ("findstr", r"C:\Windows\System32")}
ARBOL = {"main.py": "print(1)\n", "app.js": "", "ui/qml/Main.qml": "", "Mi Carpeta/leeme.txt": "",
         "package.json": '{"scripts": {"dev": "vite", "build": "vite build"}}', "run.sh": ""}


class Revisar(unittest.TestCase):
    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="chimera_revisar_"))
        self.raiz = escribir(self.base / "web", ARBOL)
        self._parches = [mock.patch.object(tcmd, "programas", lambda estilo: PROGRAMAS),
                         mock.patch.object(tcmd, "sondeados", lambda sid: None),
                         mock.patch("chimera.ui.terminal_suggest.first_words", lambda raiz: {})]
        for p in self._parches:
            p.start()
        tcmd._CATALOGOS.clear()

    def tearDown(self) -> None:
        for p in self._parches:
            p.stop()
        tcmd._CATALOGOS.clear()
        shutil.rmtree(self.base, ignore_errors=True)

    def problemas(self, linea: str, shell: str = "pwsh") -> list[dict]:
        return tr.revisar(linea, shell, str(self.raiz), str(self.raiz))["problemas"]

    def primero(self, linea: str, shell: str = "pwsh") -> dict:
        hallados = self.problemas(linea, shell)
        self.assertTrue(hallados, f"sin problemas en {linea!r}")
        return hallados[0]

    # ── sintaxis ────────────────────────────────────────────────────────────
    def test_comillas_sin_cerrar(self):
        p = self.primero('echo "hola')
        self.assertEqual(p["nivel"], "error")
        self.assertEqual(p["a"], 5)
        self.assertEqual(self.primero("echo 'a", "bash")["nivel"], "error")

    def test_parentesis_que_faltan_o_sobran(self):
        self.assertEqual(self.primero("(1+2")["arreglo"], "(1+2)")
        self.assertEqual(self.primero("echo $(Get-Date")["nivel"], "error")
        self.assertEqual(self.problemas("Get-ChildItem -Recurse | Where-Object { $_.Length -gt 1 }"), [])

    def test_tuberias_y_redirecciones_colgando(self):
        for linea in ("ls | ", "| sort", "dir > "):
            self.assertEqual(self.primero(linea)["nivel"], "error", linea)
        self.assertIn("Get-Content", self.primero("sort < a.txt")["arreglo"])

    def test_y_logico_en_powershell_5(self):
        self.assertEqual(self.primero("git status && git log", "powershell")["arreglo"], "git status; git log")
        self.assertEqual(self.problemas("git status && git log", "pwsh"), [])

    # ── comandos ────────────────────────────────────────────────────────────
    def test_errata_en_el_comando(self):
        p = self.primero("gti status")
        self.assertIn("git", p["mensaje"])
        self.assertEqual(p["arreglo"], "git status")
        # cmd conoce TODO lo que existe: ahí es error; en PowerShell sin perfil, sólo aviso.
        self.assertEqual(self.primero("dirr", "cmd")["nivel"], "error")
        self.assertEqual(self.primero("pyhton main.py")["nivel"], "aviso")

    def test_errata_en_el_subcomando_de_git(self):
        p = self.primero("git sttaus")
        self.assertEqual(p["arreglo"], "git status")

    def test_lo_de_otra_shell(self):
        self.assertIn("-Recurse", self.primero("rm -rf build")["arreglo"])
        self.assertEqual(self.primero("export A=b")["arreglo"], '$env:A = "b"')
        self.assertIn("%PATH%", self.primero("echo $env:PATH", "cmd")["arreglo"])
        self.assertEqual(self.primero("run.sh", "bash")["arreglo"], "./run.sh")

    # ── carpetas y archivos ─────────────────────────────────────────────────
    def test_cd_a_lo_que_no_existe_propone_lo_parecido(self):
        p = self.primero(r"cd ui\qmll")
        self.assertIn("qml", p["arreglo"])
        self.assertIn('"Mi Carpeta"', self.primero("cd Mi Carpeta")["arreglo"])
        self.assertEqual(self.problemas("cd .."), [])

    def test_python_sin_el_archivo(self):
        self.assertIn("main.py", self.primero("python mian.py")["mensaje"] + self.primero("python mian.py")["arreglo"])
        self.assertEqual(self.problemas("python main.py"), [])

    def test_python_c_con_el_codigo_mal(self):
        p = self.primero('python -c "print(1"')
        self.assertEqual(p["nivel"], "error")
        self.assertGreaterEqual(p["a"], 10)

    def test_git_commit_sin_mensaje_o_con_espacios(self):
        p = self.primero("git commit -m")
        self.assertEqual((p["arreglo"], p["atras"]), ('git commit -m ""', 1))
        self.assertEqual(self.primero("git commit -m hola mundo")["arreglo"], 'git commit -m "hola mundo"')

    def test_npm_run_un_script_que_no_hay(self):
        self.assertEqual(self.primero("npm run buil")["arreglo"], "npm run build")

    def test_tras_un_cd_no_se_comprueban_rutas(self):
        self.assertEqual(self.problemas(r"cd ui; python nada.py"), [])

    # ── pintura ─────────────────────────────────────────────────────────────
    def test_trozos_para_pintar(self):
        linea = 'git status -s | sel $x "a" # c'
        tipos = {linea[a:b]: tipo for a, b, tipo in tr.revisar(linea, "pwsh", str(self.raiz))["tokens"]}
        self.assertEqual(tipos["git"], "comando")
        self.assertEqual(tipos["-s"], "parametro")
        self.assertEqual(tipos["|"], "operador")
        self.assertEqual(tipos["$x"], "variable")
        self.assertEqual(tipos['"a"'], "cadena")
        self.assertEqual(tipos["# c"], "comentario")

    def test_lo_vacio_o_enorme_no_se_revisa(self):
        self.assertEqual(tr.revisar("", "pwsh"), {"problemas": [], "tokens": []})
        self.assertEqual(tr.revisar("x" * 5000, "pwsh")["problemas"], [])


if __name__ == "__main__":
    unittest.main()
