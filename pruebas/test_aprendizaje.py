"""
test_aprendizaje.py — el patrón de aprendizaje sólo confirma lo que demuestra una línea real.

Tres frentes: las preguntas de `Patrones` (externa y puente) con reglas de juguete, el JSON que viaja
con el programa (cada regla con su ejemplo y su regex reconociendo su propia línea) y el entrenador,
que deduce de dónde sale cada llamada sin inventar nada cuando la prueba no está escrita.
"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

from .util import ProyectoTemporal
from chimera.core.analysis import aprendizaje as A

_RAIZ = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("chimera_entrenar", _RAIZ / "commands" / "entrenar.py")
E = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = E
_spec.loader.exec_module(E)

_EJ = {"ejemplo": "Demo/app.py:1", "literal": "import x"}
DATOS = {
    "version": 1,
    "externas": [
        {"id": "py:PySide6", "lenguaje": "Python", "modulo": "PySide6", "libreria": "PySide6", **_EJ},
        {"id": "py:re", "lenguaje": "Python", "modulo": "re", "libreria": "stdlib", **_EJ},
        {"id": "py:http", "lenguaje": "Python", "modulo": "http", "libreria": "stdlib", **_EJ},
        {"id": "js:http", "lenguaje": "JavaScript/TypeScript", "modulo": "http", "libreria": "Node", **_EJ},
        {"id": "js:electron", "lenguaje": "JavaScript/TypeScript", "modulo": "electron", "libreria": "Electron", **_EJ},
        {"id": "kt:androidx", "lenguaje": "Java/Kotlin", "modulo": "androidx", "libreria": "AndroidX", **_EJ},
        {"id": "kt:androidx.compose", "lenguaje": "Java/Kotlin", "modulo": "androidx.compose",
         "libreria": "Compose", **_EJ},
        {"id": "cpp:Qt", "lenguaje": "C/C++", "patron": r"Q[A-Z]\w*|Qt\w*/\w+", "libreria": "Qt", **_EJ},
        {"id": "sin:prueba", "lenguaje": "Python", "modulo": "inventado", "libreria": "X"},
    ],
    "globales": [{"id": "js:global:console", "lenguaje": "JavaScript/TypeScript", "nombre": "console",
                  "libreria": "JavaScript", **_EJ},
                 {"id": "js:global:Array", "lenguaje": "JavaScript/TypeScript", "nombre": "Array",
                  "libreria": "JavaScript", **_EJ}],
    "puentes": [
        {"id": "py:senal_slot", "lenguaje": "Python", "tipo": "senal_slot", **_EJ,
         "regex": r"(?<![\w.])(?:self\.)?\w+(?:\.\w+)*\.\w+\.connect\(\s*(?P<destino>(?:self\.)?[A-Za-z_][\w.]*)\s*[,)]"},
        {"id": "py:ruta_http", "lenguaje": "Python", "tipo": "ruta_http", **_EJ,
         "regex": r"^\s*@\w+\.(?P<metodo>get|post)\(\s*f?[\"'](?P<destino>[^\"']*)[\"']"},
        {"id": "js:ipc_cliente", "lenguaje": "JavaScript/TypeScript", "tipo": "ipc_cliente", **_EJ,
         "regex": r"\bipcRenderer\.(?:invoke|send)\(\s*['\"`](?P<destino>[^'\"`]+)"},
        {"id": "cpp:senal_slot", "lenguaje": "C/C++", "tipo": "senal_slot", **_EJ,
         "regex": r"\bconnect\(\s*[^,;]+,\s*&[\w:]+\s*,\s*[^,;]+,\s*&(?P<destino>\w+(?:::\w+)+)"},
        {"id": "py:sin_destino", "lenguaje": "Python", "tipo": "x", "regex": r"connect", **_EJ},
    ],
}


class Preguntas(unittest.TestCase):
    """`externa` y `puente` con reglas de juguete."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.p = A.Patrones(DATOS)

    def test_modulo_y_submodulo(self):
        self.assertEqual(self.p.externa("QTimer.singleShot", "PySide6.QtCore"), "PySide6")
        self.assertEqual(self.p.externa("m.group", "re"), "stdlib")
        self.assertIsNone(self.p.externa("m.group", "regex"))          # «re» no es prefijo de «regex»

    def test_gana_el_modulo_mas_largo(self):
        self.assertEqual(self.p.externa("Text", "androidx.compose.material3.Text"), "Compose")
        self.assertEqual(self.p.externa("x", "androidx.lifecycle.ViewModel"), "AndroidX")

    def test_relativo_es_del_proyecto(self):
        for origen in (".motor", "./ipc", "../a/b", "@/lib/api"):
            self.assertIsNone(self.p.externa("x.y", origen), origen)

    def test_familia_qt_con_include(self):
        self.assertEqual(self.p.externa("QDialog::accept", "QDialog"), "Qt")
        self.assertEqual(self.p.externa("x", "<QtCore/QObject>"), "Qt")
        self.assertIsNone(self.p.externa("x", "Quote"))

    def test_globales_sin_import(self):
        self.assertEqual(self.p.externa("console.log", ""), "JavaScript")
        self.assertEqual(self.p.externa("t.push", "Array"), "JavaScript")
        self.assertIsNone(self.p.externa("engine.analyse", ""))

    def test_mismo_modulo_en_dos_lenguajes_no_se_elige(self):
        self.assertIsNone(self.p.externa("request", "http"))
        self.assertEqual(self.p.externa("request", "http", "Python"), "stdlib")
        self.assertEqual(self.p.externa("request", "http", "js"), "Node")
        self.assertEqual(self.p.externa("x", "node:http", "JavaScript/TypeScript"), "Node")

    def test_regla_sin_ejemplo_no_existe(self):
        self.assertIsNone(self.p.externa("x", "inventado"))
        self.assertNotIn("sin:prueba", {r.id for r in self.p.reglas})
        self.assertNotIn("py:sin_destino", {r.id for r in self.p.reglas})

    def test_puentes(self):
        self.assertEqual(self.p.puente("Python", "        self.boton.clicked.connect(self.guardar)"),
                         ("senal_slot", "self.guardar"))
        self.assertEqual(self.p.puente("Python", '@app.get("/api/signals")'), ("ruta_http", "GET /api/signals"))
        self.assertEqual(self.p.puente("js", "  const r = await ipcRenderer.invoke('get-sessions', id)"),
                         ("ipc_cliente", "get-sessions"))
        self.assertEqual(self.p.puente("C/C++", "connect(m_timer, &QTimer::timeout, this, &Motor::tick);"),
                         ("senal_slot", "Motor::tick"))

    def test_puente_no_inventa(self):
        self.assertIsNone(self.p.puente("Python", "con = sqlite3.connect(ruta)"))
        self.assertIsNone(self.p.puente("Python", "ipcRenderer.invoke('x')"))   # otro lenguaje
        self.assertIsNone(self.p.puente("Python", ""))
        regla, destino = self.p.regla_puente("Python", "a.b.connect(self.f)")
        self.assertEqual((regla.id, regla.ejemplo, destino), ("py:senal_slot", "Demo/app.py:1", "self.f"))

    def test_vacio(self):
        p = A.Patrones()
        self.assertIsNone(p.externa("x", "re"))
        self.assertIsNone(p.puente("Python", "a.b.connect(f)"))
        self.assertEqual(len(p), 0)


class Carga(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="chimera_aprendizaje_"))
        self.ruta = self.dir / "p.json"
        self.ruta.write_text(json.dumps(DATOS), encoding="utf-8")

    def tearDown(self) -> None:
        os.environ.pop("CHIMERA_SIN_APRENDIZAJE", None)
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_cache_y_recarga(self):
        a, b = A.cargar(self.ruta), A.cargar(self.ruta)
        self.assertIs(a, b)
        time.sleep(0.02)
        self.ruta.write_text(json.dumps({"externas": []}), encoding="utf-8")
        os.utime(self.ruta, None)
        c = A.cargar(self.ruta)
        self.assertIsNot(a, c)
        self.assertIsNone(c.externa("x", "re"))

    def test_sin_archivo_o_roto(self):
        self.assertEqual(len(A.cargar(self.dir / "no.json")), 0)
        roto = self.dir / "roto.json"
        roto.write_text("{", encoding="utf-8")
        self.assertEqual(len(A.cargar(roto)), 0)

    def test_desactivado_para_medir_el_antes(self):
        os.environ["CHIMERA_SIN_APRENDIZAJE"] = "1"
        self.assertEqual(len(A.cargar(self.ruta)), 0)


class JsonQueViaja(unittest.TestCase):
    """Lo aprendido de sus proyectos: cada regla con prueba, y cada regex reconoce su propio ejemplo."""

    @classmethod
    def setUpClass(cls) -> None:
        if not A.ARCHIVO.is_file():
            raise unittest.SkipTest("todavía no se ha entrenado")
        cls.datos = json.loads(A.ARCHIVO.read_text(encoding="utf-8"))
        cls.p = A.cargar()

    def test_toda_regla_lleva_ejemplo_real(self):
        for clase in ("externas", "globales", "puentes"):
            for r in self.datos[clase]:
                self.assertRegex(r["ejemplo"], r"^[^/]+/.+:\d+$", r["id"])
                self.assertTrue(r["literal"].strip(), r["id"])
        self.assertEqual(len(self.p), sum(len(self.datos[k]) for k in ("externas", "globales", "puentes")))

    def test_cada_puente_reconoce_su_ejemplo(self):
        for r in self.datos["puentes"]:
            hallado = self.p.regla_puente(r["lenguaje"], r["literal"])
            self.assertIsNotNone(hallado, r["id"])
            self.assertEqual(hallado[0].libreria, r["tipo"], r["id"])

    def test_cada_externa_sale_de_su_ejemplo(self):
        # El ejemplo de una regla de módulo es su import, o la línea que liga la llamada a él.
        for r in self.datos["externas"]:
            if "modulo" in r and r["modulo"] not in ("builtins", "std", "kotlin", "Qt"):
                self.assertIn(r["modulo"].split(".")[-1].split("/")[-1].lower(), r["literal"].lower(), r["id"])

    def test_varios_proyectos(self):
        self.assertGreaterEqual(len(self.datos["proyectos"]), 5)


class Deduccion(unittest.TestCase):
    """De dónde sale la cabeza de una llamada: sólo con la línea escrita delante."""

    PY = (
        "import re\n"                                      # 1
        "import tkinter as tk\n"                           # 2
        "from PySide6.QtWidgets import QWidget\n"          # 3
        "try:\n"                                           # 4
        "    import mss\n"                                 # 5
        "except ImportError:\n"                            # 6
        "    mss = None\n"                                 # 7
        "\n"                                               # 8
        "def f(texto, motor):\n"                           # 9
        "    m = re.match('a', texto)\n"                   # 10
        "    m.group(0)\n"                                 # 11
        "    for x in re.finditer('a', texto):\n"          # 12
        "        x.start()\n"                              # 13
        "    for y in sorted(motor.todo()):\n"             # 14
        "        y.correr()\n"                             # 15
        "    motor.analyse()\n"                            # 16
        "    d = {}\n"                                     # 17
        "    d.get('a')\n"                                 # 18
        "\n"                                               # 19
        "class Vista(QWidget):\n"                          # 20
        "    def __init__(self):\n"                        # 21
        "        self.lienzo = None\n"                     # 22
        "        self.lienzo = tk.Canvas()\n"              # 23
        "        self._sct = mss.mss()\n"                  # 24
        "    def pinta(self):\n"                           # 25
        "        self.lienzo.configure()\n"                # 26
        "        self._sct.grab()\n"                       # 27
        "        self.show()\n"                            # 28
        "        self.pinta()\n"                           # 29
        "\n"                                               # 30
        "class Mezcla:\n"                                  # 31
        "    def t(self):\n"                               # 32
        "        self.assertEqual(1, 1)\n")                # 33

    def _py(self, destino: str, linea: int):
        lector = E._LectorPy(self.PY, "demo.py")
        o = lector.origen(E._partes(destino)[0], linea)
        return o.origen if o else None

    def test_python(self):
        self.assertEqual(self._py("?m.group", 11), "re")
        self.assertEqual(self._py("?x.start", 13), "re")
        self.assertEqual(self._py("?d.get", 18), "builtins")
        self.assertEqual(self._py("?self.lienzo.configure", 26), "tkinter")
        self.assertEqual(self._py("?self._sct.grab", 27), "mss")
        self.assertEqual(self._py("?self.show", 28), "PySide6.QtWidgets")

    def test_python_no_inventa(self):
        self.assertIsNone(self._py("?y.correr", 15))           # sorted() reparte lo que recibe
        self.assertIsNone(self._py("?motor.analyse", 16))      # parámetro sin tipo escrito
        self.assertIsNone(self._py("?self.pinta", 29))         # lo define la propia clase
        self.assertIsNone(self._py("?self.assertEqual", 33))   # una mezcla sin bases: no se sabe

    def test_javascript(self):
        js = ("import { ipcRenderer } from 'electron'\n"
              "const t = []\n"
              "t.push(1)\n"
              "function f(lista) { lista.push(2) }\n"
              "const api = { cargar() {} }\n"
              "api.cargar()\n")
        lector = E._LectorTexto(js, E._JS)
        o = lambda d, n: (lector.origen(*E._partes(d), n, set()) or E.Origen("-", 0, "")).origen
        self.assertEqual(o("?ipcRenderer.invoke", 1), "electron")
        self.assertEqual(o("?t.push", 3), "Array")
        self.assertEqual(o("?lista.push", 4), "-")
        self.assertEqual(o("?api.cargar", 6), "-")

    def test_javascript_ventana_y_require(self):
        js = ("const datos = require(path.join(__dirname, 'datos'))\n"
              "datos.cargar()\n"
              "window.api.sesiones()\n"
              "window.addEventListener('x', f)\n")
        lector = E._LectorTexto(js, E._JS)
        o = lambda d, n: (lector.origen(*E._partes(d), n, set()) or E.Origen("-", 0, "")).origen
        self.assertEqual(o("?datos.cargar", 2), "-")             # require de una ruta: del proyecto
        self.assertEqual(o("?window.api.sesiones", 3), "-")      # el preload de Electron
        self.assertEqual(o("?window.addEventListener", 4), "window")
        p = A.Patrones(DATOS | {"globales": [{"id": "g", "lenguaje": "js", "nombre": "window",
                                              "libreria": "DOM", **_EJ}]})
        self.assertIsNone(p.externa("window.api.sesiones", ""))
        self.assertEqual(p.externa("window.addEventListener", ""), "DOM")

    def test_csharp(self):
        cs = ("using System.Windows;\n"
              "using System.Windows.Controls;\n"
              "using Consistent.Core;\n"
              "namespace Consistent.UI {\n"
              "public partial class Ventana : Window {\n"
              "    void A() {\n"
              "        var panel = new StackPanel();\n"
              "        panel.Children.Add(x);\n"
              "        MessageBox.Show(\"hola\");\n"
              "        base.OnClosed(e);\n"
              "        Motor motor = new Motor();\n"
              "        motor.Correr();\n"
              "    }\n"
              "}}\n")
        lector = E._LectorTexto(cs, E._CS, espacios=frozenset({"Consistent.UI", "Consistent.Core"}))
        o = lambda d, n: (lector.origen(*E._partes(d), n, {"Ventana", "Motor"}) or E.Origen("-", 0, "")).origen
        self.assertEqual(o("?panel.Children.Add", 8), "System")
        self.assertEqual(o("?MessageBox.Show", 9), "System")
        self.assertEqual(o("?base.OnClosed", 10), "System")
        self.assertEqual(o("?motor.Correr", 12), "proyecto:Motor")
        # Con un `using` de fuera que no es .NET ya no se puede saber de dónde sale el tipo.
        otro = E._LectorTexto("using Newtonsoft.Json;\nusing System;\n" + cs, E._CS,
                              espacios=frozenset({"Consistent.UI", "Consistent.Core"}))
        self.assertIsNone(otro.origen(*E._partes("?MessageBox.Show"), 11, {"Ventana"}))

    def test_kotlin(self):
        kt = ("package com.demo\n"
              "import androidx.activity.ComponentActivity\n"
              "class Main : ComponentActivity() {\n"
              "    override fun onCreate(b: Bundle?) {\n"
              "        super.onCreate(b)\n"
              "    }\n"
              "}\n")
        lector = E._LectorTexto(kt, E._KT)
        o = lector.origen(*E._partes("?super.onCreate"), 5, set())
        self.assertEqual((o.origen, o.linea), ("androidx.activity.ComponentActivity", 3))

    def test_cpp(self):
        h = ("#include <QTimer>\n"
             "#include <vector>\n"
             "class Motor {\n"
             "    QTimer *m_timer = nullptr;\n"
             "    std::vector<int> m_v;\n"
             "    Vela *m_vela;\n"
             "};\n")
        lector = E._LectorTexto("", E._CPP, compania=h)
        o = lambda d: (lector.origen(*E._partes(d), 1, {"Motor", "Vela"}) or E.Origen("-", 0, "")).origen
        self.assertEqual(o("?m_timer->start"), "QTimer")
        self.assertEqual(o("?m_v.size"), "std")
        self.assertEqual(o("?m_vela->cierre"), "proyecto:Vela")     # del proyecto: no es de una librería
        self.assertEqual(o("?&QDialog::accept"), "QDialog")
        self.assertEqual(o("?tt::Design::hx"), "-")


class Entrenamiento(ProyectoTemporal):
    """Un proyecto de juguete entero: indexado, con su flujo y aprendido sin tocar el JSON real."""

    archivos = {
        "requirements.txt": "PySide6>=6.5\n",
        "app/__init__.py": "",
        "app/main.py": (
            "import re\n"
            "from PySide6.QtWidgets import QPushButton\n"
            "from .motor import Motor\n"
            "\n"
            "\n"
            "def group():\n"
            "    return 1\n"
            "\n"
            "\n"
            "def main(texto):\n"
            "    m = re.match('a', texto)\n"
            "    m.group(0)\n"
            "    b = QPushButton()\n"
            "    b.clicked.connect(group)\n"
            "    Motor().correr()\n"
            "\n"
            "\n"
            "if __name__ == '__main__':\n"
            "    main('a')\n"),
        "app/motor.py": "class Motor:\n    def correr(self):\n        pass\n",
    }

    def test_aprende_con_prueba(self):
        from chimera.core.analysis import flujo as F
        p = E.Proyecto("Juguete", self.carpeta)
        p.view = self.vista
        p.preparar()
        ent = E.Entrenamiento()
        ent.leer_imports(p)
        ent.leer_puentes(p)
        g = F.construir(self.vista)
        ent.aprender_de(p, list(g.sin), {f.path: f.lang for f in self.vista.files})
        datos = ent.json(["Juguete"], {})
        externas = {r["id"]: r for r in datos["externas"]}
        self.assertEqual(externas["py:re"]["libreria"], "stdlib")
        self.assertEqual(externas["py:PySide6"]["ejemplo"], "Juguete/app/main.py:2")
        self.assertIn("requirements.txt:1", externas["py:PySide6"]["prueba"])
        self.assertNotIn("py:app", externas)                  # el propio paquete nunca es externo
        puentes = {r["id"]: r for r in datos["puentes"]}
        self.assertEqual(puentes["py:senal_slot"]["ejemplo"], "Juguete/app/main.py:14")
        patrones = A.Patrones(datos)
        self.assertEqual(patrones.externa("m.group", "re", "Python"), "stdlib")


if __name__ == "__main__":
    unittest.main()
