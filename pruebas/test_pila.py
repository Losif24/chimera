"""
test_pila.py — qué clase de proyecto es esto, deducido de manifiestos
reales y, cuando no hay ninguno, de la mezcla de papeles por archivo.
"""
from __future__ import annotations

import unittest

from chimera.core.analysis.stack import BACKEND, BUILD, DATABASE, DESKTOP, FRONTEND

from .util import ProyectoTemporal


class PilaBackendPython(ProyectoTemporal):

    archivos = {
        "requirements.txt": (
            "Django==4.2\n"
            "psycopg2-binary==2.9.9\n"
            "# un comentario que no cuenta\n"
            "\n"
            "-e .\n"
        ),
        "app/models.py": "class User:\n    pass\n",
    }

    def test_shape_es_backend(self):
        self.assertEqual(self.vista.stack.shape, "backend")

    def test_encuentra_django_y_lo_marca_backend(self):
        nombres = {f.marker.name: f.marker.category for f in self.vista.stack.findings}
        self.assertEqual(nombres.get("Django"), BACKEND)

    def test_encuentra_psycopg_como_base_de_datos(self):
        nombres = {f.marker.name: f.marker.category for f in self.vista.stack.findings}
        self.assertEqual(nombres.get("psycopg (PostgreSQL)"), DATABASE)

    def test_ignora_la_linea_editable_y_el_comentario(self):
        # Si `-e .` o el comentario se colaran como nombre de paquete, no
        # encajarían con nada de la tabla y no aparecerían — pero tampoco
        # deben reventar la lectura del resto del archivo.
        nombres = [f.marker.name for f in self.vista.stack.findings]
        self.assertIn("Django", nombres)

    def test_la_razon_cita_el_manifiesto(self):
        django = next(f for f in self.vista.stack.findings if f.marker.name == "Django")
        self.assertIn("requirements.txt", django.why)


class PilaFrontendNpm(ProyectoTemporal):

    archivos = {
        "package.json": (
            '{"name": "app", "version": "1.0.0", '
            '"dependencies": {"react": "^18.0.0", "react-dom": "^18.0.0"}, '
            '"devDependencies": {"vite": "^5.0.0"}}'
        ),
        "src/App.jsx": "export function App() { return null; }\n",
    }

    def test_shape_es_frontend(self):
        self.assertEqual(self.vista.stack.shape, "frontend")

    def test_react_y_react_dom_no_se_duplican(self):
        reacts = [f for f in self.vista.stack.findings if f.marker.name == "React"]
        self.assertEqual(len(reacts), 1)
        self.assertEqual(reacts[0].marker.category, FRONTEND)

    def test_vite_sale_como_infraestructura_de_compilacion(self):
        nombres = {f.marker.name: f.marker.category for f in self.vista.stack.findings}
        self.assertEqual(nombres.get("Vite"), BUILD)


class PilaFullStack(ProyectoTemporal):

    archivos = {
        "package.json": (
            '{"dependencies": {"react": "^18.0.0", "express": "^4.18.0"}}'
        ),
    }

    def test_shape_es_full_stack(self):
        self.assertTrue(self.vista.stack.shape.startswith("full-stack"))

    def test_cita_frontend_y_backend_en_el_por_que(self):
        motivos = " ".join(self.vista.stack.shape_why)
        self.assertIn("React", motivos)
        self.assertIn("Express", motivos)


class PilaBajoNivel(ProyectoTemporal):

    archivos = {
        "CMakeLists.txt": "cmake_minimum_required(VERSION 3.16)\nproject(demo)\n",
        "src/util.cpp": "int add(int a, int b) {\n    return a + b;\n}\n",
        "src/util.h": "#pragma once\nint add(int a, int b);\n",
    }

    def test_shape_es_sistemas_bajo_nivel(self):
        self.assertEqual(self.vista.stack.shape, "sistemas / bajo nivel")

    def test_encuentra_cmake_como_infraestructura(self):
        nombres = {f.marker.name: f.marker.category for f in self.vista.stack.findings}
        self.assertEqual(nombres.get("CMake"), BUILD)

    def test_el_lenguaje_detectado_es_c_cpp(self):
        self.assertIn("C/C++", self.vista.stack.languages)


class PilaEscritorioPorPapeles(ProyectoTemporal):
    """Sin un solo manifiesto de paquetes: el veredicto sale de la mezcla
    de papeles que `roles.py` ya calculaba archivo a archivo."""

    archivos = {
        "app/window.py": (
            "from PySide6.QtWidgets import QMainWindow, QPushButton\n\n"
            "class MainWindow(QMainWindow):\n"
            "    def paintEvent(self, event):\n"
            "        pass\n"
        ),
    }

    def test_shape_es_escritorio_sin_manifiesto(self):
        self.assertEqual(self.vista.stack.shape, "aplicación de escritorio")

    def test_no_hay_marcadores_de_manifiesto(self):
        # Ningún package.json/requirements.txt de por medio: la lista de
        # hallazgos por manifiesto tiene que salir vacía y aun así acertar.
        self.assertEqual(self.vista.stack.findings, ())

    def test_el_motivo_cita_el_papel_grafico(self):
        motivo = " ".join(self.vista.stack.shape_why)
        self.assertIn("gráfico", motivo)


class PilaSinSenales(ProyectoTemporal):

    archivos = {
        "notas.txt": "esto no es código que este programa sepa leer",
    }

    def test_sin_archivos_de_codigo_no_inventa_una_forma(self):
        self.assertEqual(self.vista.stack.shape, "sin señales suficientes")


if __name__ == "__main__":
    unittest.main()
