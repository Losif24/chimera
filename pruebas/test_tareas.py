"""
test_tareas.py — compilar y ejecutar un proyecto cualquiera desde CODE (`ui/tareas.py`).

Lo que se deduce del proyecto, lo que se guarda por proyecto, el `.cmd` que lanza la terminal
(ejecutado de verdad, con una ruta con espacios) y los errores que se leen de la salida.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from chimera.core.store import registry
from chimera.ui import tareas as T

from .util import escribir


class Tareas(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="chimera_tareas_home_"))
        self.raiz = Path(tempfile.mkdtemp(prefix="chimera tareas ")).resolve()     # con espacio, a propósito
        self._home = mock.patch.object(registry, "HOME", self.home)
        self._home.start()

    def tearDown(self) -> None:
        self._home.stop()
        shutil.rmtree(self.home, ignore_errors=True)
        shutil.rmtree(self.raiz, ignore_errors=True)

    # ── lo que se deduce ─────────────────────────────────────────────────────
    def test_los_scripts_del_proyecto_primero_y_el_de_release(self):
        escribir(self.raiz, {"Commands/build_debug.bat": "", "Commands/build_release.bat": "",
                             "Commands/run_release.bat": "", "App/App.vcxproj": "<Project/>"})
        sugerido = T.sugerir(self.raiz)
        self.assertIn("build_release.bat", sugerido["compilar"])
        self.assertIn("run_release.bat", sugerido["ejecutar"])
        self.assertTrue(sugerido["compilar"].startswith('call "'))

    def test_msbuild_si_no_hay_script(self):
        escribir(self.raiz, {"App/App.vcxproj": "<Project/>"})
        with mock.patch.object(T, "_msbuild", return_value="msbuild"):
            sugerido = T.sugerir(self.raiz)
        self.assertIn("msbuild", sugerido["compilar"])
        self.assertIn("App.vcxproj", sugerido["compilar"])
        self.assertIn(r"x64\Release\App.exe", sugerido["ejecutar"])

    def test_npm_cargo_y_cmake(self):
        escribir(self.raiz, {"package.json": '{"scripts": {"build": "vite build", "dev": "vite"}}'})
        self.assertEqual((T.sugerir(self.raiz)["compilar"], T.sugerir(self.raiz)["ejecutar"]),
                         ("npm run build", "npm run dev"))
        otra = self.raiz / "rust"
        escribir(otra, {"Cargo.toml": "[package]\n"})
        self.assertEqual(T.sugerir(otra)["ejecutar"], "cargo run")
        cmake = self.raiz / "c"
        escribir(cmake, {"CMakeLists.txt": "project(x)\n"})
        self.assertIn("cmake --build build", T.sugerir(cmake)["compilar"])

    # ── guardar y preparar ───────────────────────────────────────────────────
    def test_se_guarda_por_proyecto(self):
        T.guardar(self.raiz, {"compilar": "echo a", "ejecutar": "", "carpeta": "", "compilarAntes": True})
        self.assertEqual(T.leer(self.raiz)["compilar"], "echo a")
        self.assertEqual(T.leer(self.raiz / "otro"), {})
        T.guardar(self.raiz, {"compilar": "", "ejecutar": ""})                  # vacío: se olvida
        self.assertEqual(T.leer(self.raiz), {})

    def test_sin_configurar_no_se_prepara_nada(self):
        self.assertEqual(T.preparar(self.raiz, "compilar"), {"error": "sin configurar"})

    @unittest.skipUnless(sys.platform == "win32", "los .cmd son de Windows")
    def test_el_cmd_respeta_comillas_y_encadena_compilar_antes(self):
        escribir(self.raiz, {"Commands/build.bat": "@echo compilando\n@exit /b 0\n",
                             "Commands/fallo.bat": "@echo roto\n@exit /b 3\n"})
        # Una ruta con espacios entre comillas, como la de MSBuild en «Program Files».
        T.guardar(self.raiz, {"compilar": f'call "{self.raiz / "Commands" / "build.bat"}"',
                              "ejecutar": "echo ejecutando", "compilarAntes": True})
        tarea = T.preparar(self.raiz, "ejecutar")
        hecho = subprocess.run(tarea["argv"], cwd=tarea["cwd"], capture_output=True, text=True)
        self.assertEqual(hecho.returncode, 0)
        self.assertEqual(hecho.stdout.split(), ["compilando", "ejecutando"])
        # Si compilar falla, no se ejecuta y el código de salida es el del fallo.
        T.guardar(self.raiz, {"compilar": f'call "{self.raiz / "Commands" / "fallo.bat"}"',
                              "ejecutar": "echo ejecutando", "compilarAntes": True})
        tarea = T.preparar(self.raiz, "ejecutar")
        hecho = subprocess.run(tarea["argv"], cwd=tarea["cwd"], capture_output=True, text=True)
        self.assertEqual(hecho.returncode, 3)
        self.assertNotIn("ejecutando", hecho.stdout)

    @unittest.skipUnless(sys.platform == "win32", "los .cmd son de Windows")
    def test_un_bat_a_secas_se_encuentra_aunque_cmd_no_busque_en_la_carpeta(self):
        escribir(self.raiz, {"build.bat": "@echo dentro\n"})
        T.guardar(self.raiz, {"compilar": 'call "build.bat"', "ejecutar": ""})
        tarea = T.preparar(self.raiz, "compilar")
        self.assertNotIn(b"\r\r\n", Path(tarea["argv"][-1]).read_bytes())
        entorno = {**os.environ, "NoDefaultCurrentDirectoryInExePath": "1"}
        hecho = subprocess.run(tarea["argv"], cwd=tarea["cwd"], capture_output=True, text=True, env=entorno)
        self.assertEqual((hecho.returncode, hecho.stdout.strip()), (0, "dentro"), hecho.stderr)


class ErroresDeCompilacion(unittest.TestCase):
    SALIDA = "\n".join([
        r"  1>C:\p\UI\Chart.cpp(120,5): error C2065: 'foo': identificador no declarado [C:\p\App.vcxproj]",
        r"C:\p\a.cpp(7): warning C4244: 'argumento': conversión de 'double' a 'int' [C:\p\App.vcxproj]",
        r"  C:\p\UI\Chart.cpp(120,5): error C2065: 'foo': identificador no declarado [C:\p\App.vcxproj]",
        r"Main.obj : error LNK2019: símbolo externo sin resolver foo",
        "src/main.c:3:9: error: expected ';' before 'return'",
        "src/app.ts(4,10): error TS2304: Cannot find name 'x'.",
        "error[E0425]: cannot find value `x` in this scope",
        " --> src/main.rs:2:13",
        "Compilación correcta.",
    ])

    def test_cada_error_una_vez_con_su_sitio(self):
        errores = T.errores(self.SALIDA, r"C:\raiz")
        sitios = [(e["path"], e["line"], e["col"], e["tipo"], e["codigo"]) for e in errores]
        self.assertEqual(sitios, [
            ("C:/p/UI/Chart.cpp", 120, 5, "error", "C2065"),
            ("", 0, 0, "error", "LNK2019"),
            ("C:/raiz/src/main.c", 3, 9, "error", ""),
            ("C:/raiz/src/app.ts", 4, 10, "error", "TS2304"),
            ("C:/raiz/src/main.rs", 2, 13, "error", "E0425"),
            ("C:/p/a.cpp", 7, 0, "aviso", "C4244"),                       # los avisos, al final
        ])
        self.assertEqual(errores[0]["mensaje"], "'foo': identificador no declarado")   # sin el [App.vcxproj]
        # `rel` para la cabecera del grupo: relativa a la carpeta si está dentro; si no, entera.
        self.assertEqual([e["rel"] for e in errores[:3]], ["C:/p/UI/Chart.cpp", "", "src/main.c"])

    def test_sin_errores_lista_vacia(self):
        self.assertEqual(T.errores("Compilación correcta.\n0 Errores\n", "."), [])


if __name__ == "__main__":
    unittest.main()
