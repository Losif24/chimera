"""
test_indexado.py — de un montón de archivos a un mapa, de extremo a extremo.

Aquí se escribe un proyecto pequeño pero completo en una carpeta temporal y se
le pasa el indexador de verdad: el que recorre, lee, deduce capas, resuelve
dependencias y escribe la base.  Lo que se comprueba no es que cada pieza haga
lo suyo —de eso van las otras pruebas— sino que el resultado final diga la
verdad sobre un proyecto que sabemos cómo es porque lo acabamos de escribir.

Es la prueba que habría cazado el fallo que se estuvo arrastrando: cada pieza
funcionaba, y el mapa salía en blanco.
"""
from __future__ import annotations

import unittest

from chimera.core.model import EdgeKind, Kind, Role

from .util import ProyectoTemporal


class ProyectoPython(ProyectoTemporal):

    archivos = {
        "lanzador.py": (
            '"""El programa entero empieza aquí."""\n'
            "import app\n"
            "from app.interfaz import Ventana\n"
            "\n"
            "def main():\n"
            "    Ventana().abrir()\n"
            "\n"
            "if __name__ == '__main__':\n"
            "    main()\n"),
        "app/__init__.py": '"""La aplicación."""\n',
        "app/modelo.py": (
            '"""Los datos, sin comportamiento."""\n'
            "from dataclasses import dataclass\n"
            "\n"
            "@dataclass\n"
            "class Partida:\n"
            '    """Una partida guardada."""\n'
            "    nombre: str\n"),
        "app/almacen.py": (
            '"""Guardar y recuperar partidas."""\n'
            "import sqlite3\n"
            "from . import modelo\n"
            "from .modelo import Partida\n"
            "\n"
            "def guardar(partida: Partida) -> None:\n"
            '    """Escribe la partida en la base."""\n'
            "    sqlite3.connect('x')\n"),
        "app/interfaz/__init__.py": "from .ventana import Ventana\n",
        "app/interfaz/ventana.py": (
            '"""Lo que se ve."""\n'
            "from ..almacen import guardar\n"
            "from ..modelo import Partida\n"
            "\n"
            "class Ventana:\n"
            '    """La ventana principal."""\n'
            "    def abrir(self):\n"
            '        """La enseña."""\n'
            "        guardar(Partida('x'))\n"),
    }

    # ── lo que el índice tiene que saber ────────────────────────────────────
    def test_encuentra_todos_los_archivos(self):
        self.assertEqual(self.informe.files, 6)
        self.assertEqual(self.informe.languages, ["Python"])

    def test_el_import_relativo_resuelve_dentro_del_proyecto(self):
        self.assertIn("app/modelo.py", self.destinos("app/almacen.py"))

    def test_el_import_que_sube_un_nivel_resuelve(self):
        destinos = self.destinos("app/interfaz/ventana.py")
        self.assertIn("app/almacen.py", destinos)
        self.assertIn("app/modelo.py", destinos)

    def test_el_import_de_un_paquete_a_secas_es_su_init(self):
        self.assertIn("app/__init__.py", self.destinos("lanzador.py"))

    def test_el_import_de_un_nombre_apunta_a_donde_vive(self):
        """`from app.interfaz import Ventana` se dibuja hasta `ventana.py`.

        Es más preciso que pararse en el `__init__.py` que la reexporta: quien
        lee el mapa quiere saber dónde está la clase, no por qué puerta pasa.
        """
        self.assertIn("app/interfaz/ventana.py", self.destinos("lanzador.py"))

    def test_el_paquete_no_se_enreda_con_los_suyos(self):
        """`from . import modelo` no puede dibujar una flecha al `__init__.py`.

        Si la dibuja, el paquete depende de su miembro y el miembro del paquete:
        un ciclo por carpeta, en todas las carpetas, y ninguno existe.
        """
        self.assertNotIn("app/__init__.py", self.destinos("app/almacen.py"))
        self.assertIn("app/modelo.py", self.destinos("app/almacen.py"))

    def test_las_bibliotecas_se_quedan_fuera(self):
        self.assertEqual(self.externos("app/almacen.py"), {"sqlite3"})

    def test_ningun_import_de_dentro_cuenta_como_externo(self):
        """El síntoma exacto del fallo que motivó todo esto."""
        for archivo in self.archivos:
            if archivo.endswith(".py"):
                for fuera in self.externos(archivo):
                    self.assertNotIn(fuera.lstrip("."),
                                     ("modelo", "almacen", "interfaz", "app"),
                                     f"{archivo} manda fuera algo de casa")

    def test_el_grafo_estructural_no_esta_vacio(self):
        """Un mapa en blanco no es un mapa optimista."""
        self.assertGreater(self.vista.graph.edge_count, 3)

    # ── lo que se deduce ────────────────────────────────────────────────────
    def test_el_arranque_es_el_arranque(self):
        self.assertEqual(self.vista.entry.path, "lanzador.py")

    def test_quien_depende_de_quien(self):
        self.assertIn("app/interfaz/ventana.py",
                      self.vista.graph.used_by("app/modelo.py"))
        self.assertIn("app/modelo.py",
                      self.vista.graph.depends_on("app/almacen.py"))

    def test_las_capas_salen_del_uso_y_no_de_la_carpeta(self):
        orden = self.vista.layer_order
        self.assertIn("app", orden)
        self.assertLess(orden.index("app"), orden.index("(raíz)"))

    def test_la_descripcion_de_un_archivo_es_su_propio_comentario(self):
        fila = self.repo.file("app/modelo.py")
        self.assertIn("datos", fila.doc)

    def test_los_metodos_cuelgan_de_su_clase(self):
        nombres = {s.name for s in self.repo.symbols("app/interfaz/ventana.py")}
        self.assertIn("Ventana", nombres)
        self.assertIn("Ventana.abrir", nombres)

    def test_el_comentario_de_dentro_llega_al_simbolo(self):
        simbolos = {s.name: s for s in self.repo.symbols("app/almacen.py")}
        self.assertIn("Escribe", simbolos["guardar"].doc)

    def test_no_hay_ciclos_donde_no_los_hay(self):
        self.assertEqual(self.vista.graph.cycles, [])


class ProyectoCpp(ProyectoTemporal):
    """El camino de C++ entero: includes, símbolos y el `.vcxproj` que nombra."""

    archivos = {
        "App/Main.cpp": (
            "// El arranque del programa.\n"
            '#include "UI/Ventana.hpp"\n'
            "#include <vector>\n"
            "int main() { Ventana v; return 0; }\n"),
        "App/UI/Ventana.hpp": (
            "// La ventana principal.\n"
            "#pragma once\n"
            "class Ventana {\n"
            "public:\n"
            "    void abrir();\n"
            "};\n"),
        "App/UI/Ventana.cpp": (
            "// Lo que hace la ventana.\n"
            '#include "Ventana.hpp"\n'
            '#include "../Nucleo/Motor.hpp"\n'
            "void Ventana::abrir() { Motor m; m.arrancar(); }\n"),
        "App/Nucleo/Motor.hpp": (
            "// El motor de cálculo.\n"
            "#pragma once\n"
            "class Motor {\n"
            "public:\n"
            "    void arrancar();\n"
            "};\n"),
        "App/App.vcxproj": (
            "<Project>\n"
            '  <ClCompile Include="Main.cpp" />\n'
            '  <ClCompile Include="UI/Ventana.cpp" />\n'
            "</Project>\n"),
    }

    def test_el_include_con_carpeta_resuelve(self):
        self.assertIn("App/UI/Ventana.hpp", self.destinos("App/Main.cpp"))

    def test_el_include_relativo_hacia_arriba_resuelve(self):
        self.assertIn("App/Nucleo/Motor.hpp",
                      self.destinos("App/UI/Ventana.cpp"))

    def test_la_cabecera_del_sistema_no_es_del_proyecto(self):
        self.assertEqual(self.externos("App/Main.cpp"), {"vector"})

    def test_el_simbolo_ve_lo_que_el_include_no_dice(self):
        """En C++ un tipo llega sin que nadie lo pida, y ahí sirve el símbolo."""
        simbolos = {e.dst for e in self.aristas(EdgeKind.SYMBOL)
                    if e.src == "App/Main.cpp"}
        self.assertIn("App/UI/Ventana.hpp", simbolos)

    def test_el_archivo_de_registro_nombra_archivos(self):
        nombra = {e.dst for e in self.aristas(EdgeKind.NAME)
                  if e.src == "App/App.vcxproj"}
        self.assertIn("App/Main.cpp", nombra)
        self.assertIn("App/UI/Ventana.cpp", nombra)

    def test_el_registro_no_es_codigo(self):
        self.assertIs(self.repo.file("App/App.vcxproj").kind, Kind.BUILD)

    def test_el_codigo_no_nombra_por_nombre(self):
        """Las menciones son cosa del registro: en el código inventan flechas."""
        desde_codigo = [e for e in self.aristas(EdgeKind.NAME)
                        if self.repo.file(e.src).kind is not Kind.BUILD]
        self.assertEqual(desde_codigo, [])


class CapasReales(ProyectoTemporal):
    """La carpeta contenedora no es una capa, y descubrirlo es medio programa."""

    archivos = {
        "setup.py": "from paquete.nucleo import x\n",
        "paquete/__init__.py": "",
        "paquete/nucleo/__init__.py": "",
        "paquete/nucleo/datos.py": "class Dato: pass\n",
        "paquete/vista/__init__.py": "",
        "paquete/vista/panel.py": "from ..nucleo.datos import Dato\n",
        "paquete/servicio/__init__.py": "",
        "paquete/servicio/api.py": "from ..nucleo.datos import Dato\n",
    }

    def test_las_capas_se_buscan_dentro_del_contenedor(self):
        """Con `paquete/` como única capa, el proyecto no tiene capas."""
        self.assertEqual(self.informe.layer_prefix, "paquete")
        for capa in ("nucleo", "vista", "servicio"):
            self.assertIn(capa, self.vista.layer_order)

    def test_el_nucleo_queda_debajo(self):
        orden = self.vista.layer_order
        self.assertLess(orden.index("nucleo"), orden.index("vista"))
        self.assertLess(orden.index("nucleo"), orden.index("servicio"))


if __name__ == "__main__":
    unittest.main()
