"""
test_depurar.py — el ejecutor de ejercicios de Python (`resources/depurador`).

Las explicaciones con errores de verdad, y el programa corriendo en otro
proceso contra un «CODE» de mentira: un socket que recibe las pausas y manda
seguir, paso a paso o parar.
"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

RUNNER = Path(__file__).resolve().parents[1] / "resources" / "depurador" / "chimera_depurar.py"
_spec = importlib.util.spec_from_file_location("chimera_depurar", RUNNER)
dep = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dep)


def _error_de(codigo: str, globales=None):
    globales = {} if globales is None else globales
    try:
        exec(compile(codigo, "<ejercicio>", "exec"), globales)
    except BaseException as error:  # noqa: BLE001
        return error
    raise AssertionError("no falló")


class Explicaciones(unittest.TestCase):
    def test_errores_de_quien_empieza(self):
        casos = [
            ("total = 5\nprint(totl)", "¿Quisiste decir «total»?"),
            ("x = 10 / 0", "dividiendo entre cero"),
            ("edad = '20'\nprint(edad + 1)", "uniendo texto con un número"),
            ("print(1 + '2')", "input()"),
            ("int('hola')", "int() no puede convertir"),
            ("nums = [1, 2, 3]\nnums[5]", "«nums» tiene 3 elementos"),
            ("d = {'a': 1}\nd['b']", "Claves de «d»: 'a'"),
            ("import modulo_que_no_existe_xyz", "pip install modulo_que_no_existe_xyz"),
            ("def f(a, b):\n    return a\nf(1)", "le faltan datos"),
            ("x = None\nx.upper()", "vale None"),
        ]
        for codigo, esperado in casos:
            with self.subTest(codigo=codigo):
                globales = {}
                error = _error_de(codigo, globales)
                frame = error.__traceback__
                while frame.tb_next is not None:
                    frame = frame.tb_next
                ultima = codigo.splitlines()[-1]
                self.assertIn(esperado, dep.explicar(error, frame.tb_frame, ultima))

    def test_sintaxis_y_sangria(self):
        self.assertIn("Falta «:»", dep.explicar(_error_de("if True\n    pass")))
        self.assertIn("sangrada", dep.explicar(_error_de("def f():\nreturn 1")))
        self.assertIn("comillas", dep.explicar(_error_de("print('hola)")))
        self.assertIn("antes de darle un valor", dep.explicar(_error_de("x = 1\ndef f():\n    x += 1\nf()")))

    def test_valores_legibles(self):
        class Punto:
            def __init__(self):
                self.x, self.y = 1, 2
        self.assertEqual(dep.corto(Punto()), "Punto(x=1, y=2)")
        self.assertEqual(dep.tipo_de([1, 2]), "list · 2")


class CodeFalso:
    """Escucha como CODE, guarda lo que llega y contesta con órdenes."""

    def __init__(self, ordenes=(), puntos=None):
        self.servidor = socket.socket()
        self.servidor.bind(("127.0.0.1", 0))
        self.servidor.listen(1)
        self.puerto = self.servidor.getsockname()[1]
        self.mensajes: list[dict] = []
        self.ordenes = list(ordenes)
        self.puntos = puntos or {}
        self.hilo = threading.Thread(target=self._atender, daemon=True)
        self.hilo.start()

    def _atender(self):
        conexion, _ = self.servidor.accept()
        fichero = conexion.makefile("r", encoding="utf-8")
        for linea in fichero:
            mensaje = json.loads(linea)
            self.mensajes.append(mensaje)
            if mensaje["t"] == "hola":
                conexion.sendall((json.dumps({"c": "inicio", "puntos": self.puntos}) + "\n").encode())
            elif mensaje["t"] == "pausa":
                orden = self.ordenes.pop(0) if self.ordenes else "seguir"
                conexion.sendall((json.dumps({"c": orden}) + "\n").encode())
            elif mensaje["t"] == "fin":
                break
        conexion.close()
        self.servidor.close()

    def de_tipo(self, tipo):
        return [m for m in self.mensajes if m["t"] == tipo]


@unittest.skipUnless(sys.executable, "necesita Python")
class Ejecucion(unittest.TestCase):
    def setUp(self) -> None:
        self.carpeta = Path(tempfile.mkdtemp(prefix="chimera_ejercicio_"))

    def tearDown(self) -> None:
        shutil.rmtree(self.carpeta, ignore_errors=True)

    def correr(self, codigo: str, modo="depurar", code: CodeFalso | None = None, entrada=""):
        archivo = self.carpeta / "ejercicio.py"
        archivo.write_text(codigo, encoding="utf-8")
        orden = [sys.executable, "-u", "-X", "utf8", str(RUNNER), "--modo", modo, str(archivo)]
        if code is not None:
            orden[5:5] = ["--puerto", str(code.puerto), "--token", "t"]
        r = subprocess.run(orden, input=entrada, capture_output=True, text=True, encoding="utf-8",
                           timeout=60, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        if code is not None:
            code.hilo.join(10)
        return r, archivo

    def test_bien_con_input(self):
        r, _ = self.correr("nombre = input('¿Nombre? ')\nprint('Hola', nombre)\n", modo="seguido", entrada="Ana\n")
        self.assertIn("Hola Ana", r.stdout)
        self.assertIn("terminó sin errores", r.stderr)
        self.assertEqual(r.returncode, 0)

    def test_error_pausa_con_variables_y_explicacion(self):
        code = CodeFalso()
        r, archivo = self.correr("total = 10\ncantidad = 0\nmedia = total / cantidad\nprint(media)\n", code=code)
        pausa = code.de_tipo("pausa")[0]
        self.assertEqual((pausa["motivo"], pausa["linea"]), ("error", 3))
        self.assertEqual({v["nombre"]: v["valor"] for v in pausa["variables"]}, {"total": "10", "cantidad": "0"})
        self.assertIn("dividiendo entre cero", pausa["error"]["explicacion"])
        fin = code.de_tipo("fin")[0]
        self.assertEqual((fin["codigo"], fin["error"]["tipo"]), (1, "ZeroDivisionError"))
        self.assertIn("✗ Error en la línea 3", r.stderr)

    def test_punto_de_parada_y_paso_a_paso(self):
        codigo = "def doble(x):\n    y = x * 2\n    return y\n\na = 3\nb = doble(a)\nprint(b)\n"
        archivo = str(self.carpeta / "ejercicio.py")
        code = CodeFalso(ordenes=["entrar", "sobre", "seguir"], puntos={archivo: [6]})
        r, _ = self.correr(codigo, code=code)
        pausas = [(p["motivo"], p["linea"], p["funcion"]) for p in code.de_tipo("pausa")]
        self.assertEqual(pausas[0], ("punto", 6, "<module>"))
        self.assertEqual(pausas[1], ("paso", 2, "doble"))                 # entrar en doble()
        self.assertEqual(pausas[2], ("paso", 3, "doble"))                 # sobre: la siguiente línea
        self.assertEqual(code.de_tipo("pausa")[2]["variables"][-1], {"nombre": "y", "tipo": "int", "valor": "6"})
        self.assertEqual([p["funcion"] for p in code.de_tipo("pausa")[1]["pila"]], ["doble", "<module>"])
        self.assertIn("6", r.stdout)
        self.assertEqual(code.de_tipo("fin")[0]["codigo"], 0)

    def test_paso_empieza_en_la_primera_linea_y_parar(self):
        code = CodeFalso(ordenes=["sobre", "parar"])
        r, _ = self.correr("a = 1\nb = 2\nprint('no llega')\n", modo="paso", code=code)
        self.assertEqual([p["linea"] for p in code.de_tipo("pausa")], [1, 2])
        self.assertNotIn("no llega", r.stdout)
        self.assertEqual(code.de_tipo("fin")[0]["codigo"], 130)

    def test_error_de_sintaxis(self):
        code = CodeFalso()
        self.correr("for i in range(3)\n    print(i)\n", code=code)
        pausa = code.de_tipo("pausa")[0]
        self.assertEqual((pausa["linea"], pausa["error"]["tipo"]), (1, "SyntaxError"))
        self.assertIn("Falta «:»", pausa["error"]["explicacion"])

    def test_sin_code_corre_igual(self):
        r, _ = self.correr("print(sum([1, 2, 3]))\nx = [1][4]\n", modo="depurar")
        self.assertIn("6", r.stdout)
        self.assertIn("IndexError", r.stderr)
        self.assertEqual(r.returncode, 1)


class Interprete(unittest.TestCase):
    def setUp(self) -> None:
        self.raiz = Path(tempfile.mkdtemp(prefix="chimera_python_"))

    def tearDown(self) -> None:
        shutil.rmtree(self.raiz, ignore_errors=True)

    def test_orden_de_candidatos_entorno_primero(self):
        from chimera.ui.depuracion import candidatos
        proyecto = self.raiz / "proyecto" / "ejercicios"
        proyecto.mkdir(parents=True)
        otra = self.raiz / "Python313"
        otra.mkdir()
        (otra / "python.exe").write_text("", encoding="utf-8")
        venv = self.raiz / "proyecto" / ".venv" / "Scripts"
        venv.mkdir(parents=True)
        (venv / "python.exe").write_text("", encoding="utf-8")
        lista = candidatos(proyecto, str(otra), entorno={})
        self.assertEqual(lista, [[str(venv / "python.exe")], [str(otra / "python.exe")]])

    def test_solo_vale_un_python_que_arranca(self):
        from chimera.ui.depuracion import buscar_python, version_de
        falso = self.raiz / "python.exe"
        falso.write_text("", encoding="utf-8")
        self.assertIsNone(version_de([str(falso)]))                 # como el acceso directo de la tienda
        self.assertRegex(version_de([sys.executable]), r"^3\.\d+\.\d+$")
        self.assertIsNone(buscar_python(None, str(self.raiz)))

    def test_librerias_del_archivo(self):
        from chimera.ui.depuracion import modulos_de, paquete_de, terceros
        codigo = "import os, json\nimport numpy as np\nfrom PIL import Image\nfrom . import x\nimport utilidades\n"
        self.assertEqual(modulos_de(codigo), ["os", "json", "numpy", "PIL", "utilidades"])
        archivo = self.raiz / "ej.py"
        archivo.write_text(codigo, encoding="utf-8")
        (self.raiz / "utilidades.py").write_text("", encoding="utf-8")          # del propio proyecto
        self.assertEqual(terceros(archivo), ["numpy", "PIL"])
        self.assertEqual(paquete_de("PIL"), "pillow")

    def test_elige_el_python_que_tiene_las_librerias(self):
        from chimera.ui.depuracion import elegir_python
        archivo = self.raiz / "ej.py"
        archivo.write_text("import modulo_que_no_existe_abc\nimport json\n", encoding="utf-8")
        falso = self.raiz / "roto" / "python.exe"
        falso.parent.mkdir()
        falso.write_text("", encoding="utf-8")
        eleccion = elegir_python(archivo, None, lista=[[str(falso)], [sys.executable]])
        self.assertEqual(eleccion["argv"], [sys.executable])
        self.assertEqual(eleccion["faltan"], ["modulo_que_no_existe_abc"])
        archivo.write_text("import json\n", encoding="utf-8")
        self.assertEqual(elegir_python(archivo, None, lista=[[str(falso)], [sys.executable]])["faltan"], [])
        self.assertEqual(elegir_python(archivo, None, lista=[[str(falso)]]), {})


class ArchivosDeVerdad(Ejecucion):
    """Lo que un ejercicio suele hacer y antes podía fallar."""

    def test_importa_desde_la_raiz_del_proyecto(self):
        (self.carpeta / "util").mkdir()
        (self.carpeta / "util" / "__init__.py").write_text("", encoding="utf-8")
        (self.carpeta / "util" / "dinero.py").write_text("def doble(x):\n    return 2 * x\n", encoding="utf-8")
        (self.carpeta / "ejercicios").mkdir()
        archivo = self.carpeta / "ejercicios" / "uso.py"
        archivo.write_text("from util.dinero import doble\nprint('doble', doble(21))\n", encoding="utf-8")
        r = subprocess.run([sys.executable, "-u", "-X", "utf8", str(RUNNER), "--modo", "seguido", "--raiz",
                            str(self.carpeta), str(archivo)], capture_output=True, text=True, encoding="utf-8",
                           timeout=60, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        self.assertIn("doble 42", r.stdout, r.stderr)

    def test_pickle_y_multiprocessing_con_clases_del_ejercicio(self):
        codigo = ("import pickle, multiprocessing\n"
                  "class Punto:\n    def __init__(self, x):\n        self.x = x\n"
                  "def cuadrado(n):\n    return n * n\n"
                  "if __name__ == '__main__':\n"
                  "    print('pickle', pickle.loads(pickle.dumps(Punto(3))).x)\n"
                  "    with multiprocessing.Pool(2) as pool:\n"
                  "        print('pool', pool.map(cuadrado, [1, 2, 3]))\n")
        r, _ = self.correr(codigo, modo="seguido")
        self.assertIn("pickle 3", r.stdout, r.stderr)
        self.assertIn("pool [1, 4, 9]", r.stdout, r.stderr)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_libreria_que_falta_dice_como_instalarla(self):
        error = ModuleNotFoundError("No module named 'skimage'", name="skimage")
        self.assertIn("-m pip install scikit-image", dep.explicar(error))


if __name__ == "__main__":
    unittest.main()
