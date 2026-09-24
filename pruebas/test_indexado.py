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

    # ── lo que enseña el editor junto a cada declaración ────────────────────
    def test_quien_usa_cada_simbolo_de_un_archivo(self):
        usos = self.vista.symbol_users["app/modelo.py"]
        self.assertEqual(usos["Partida"], {"app/almacen.py", "app/interfaz/ventana.py"})

    def test_las_declaraciones_salen_del_texto_sin_guardar(self):
        """El editor pregunta con lo que hay escrito: tres líneas más arriba, la clase baja tres."""
        from chimera.core.scan.scanner import symbols_of_text
        texto = self.archivos["app/modelo.py"]
        antes = {s.name: s.line for s in symbols_of_text(texto, ".py")}
        despues = {s.name: s.line for s in symbols_of_text("\n\n\n" + texto, ".py")}
        self.assertEqual(despues["Partida"], antes["Partida"] + 3)


class PruebasYTipos(ProyectoTemporal):
    """Lo que no corre al cargar no es un arranque ni cierra un círculo."""

    archivos = {
        "main.py": (
            "from app.plano import dibujar\n"
            "\n"
            "if __name__ == '__main__':\n"
            "    dibujar()\n"),
        "app/__init__.py": "",
        "app/plano.py": (
            "from .lienzo import Lienzo\n"
            "\n"
            "def dibujar():\n"
            "    Lienzo().pintar()\n"),
        "app/lienzo.py": (
            "from __future__ import annotations\n"
            "from typing import TYPE_CHECKING\n"
            "\n"
            "if TYPE_CHECKING:\n"
            "    from .plano import dibujar\n"
            "else:\n"
            "    import json\n"
            "\n"
            "class Lienzo:\n"
            "    def pintar(self, quien: dibujar | None = None):\n"
            "        return json.dumps({})\n"),
        "tests/test_lienzo.py": (
            "import unittest\n"
            "from app.lienzo import Lienzo\n"
            "\n"
            "class Prueba(unittest.TestCase):\n"
            "    def test_pinta(self):\n"
            "        Lienzo().pintar()\n"
            "\n"
            "if __name__ == '__main__':\n"
            "    unittest.main()\n"),
    }

    def test_el_import_de_type_checking_no_es_una_dependencia_al_cargar(self):
        self.assertNotIn("app/plano.py", self.destinos("app/lienzo.py"))
        self.assertIn("json", self.externos("app/lienzo.py"))

    def test_sin_el_import_de_tipos_no_hay_circulo(self):
        self.assertEqual(self.vista.graph.cycles, [])

    def test_un_main_que_lanza_pruebas_no_es_el_arranque(self):
        self.assertIsNot(self.repo.file("tests/test_lienzo.py").role, Role.ENTRY)
        self.assertEqual(self.vista.entry.path, "main.py")

    def test_las_pruebas_no_son_archivos_sueltos(self):
        self.assertNotIn("tests/test_lienzo.py", self.vista.orphans)

    def test_el_init_de_un_paquete_no_es_un_archivo_suelto(self):
        """Corre en cuanto se importa `app.plano`, aunque nadie lo nombre."""
        self.assertNotIn("app/__init__.py", self.vista.orphans)


class ProyectoQml(ProyectoTemporal):
    """Una interfaz en QML: el archivo es el tipo, y Python la carga por su nombre."""

    archivos = {
        "main.py": (
            "from pathlib import Path\n"
            "\n"
            'VISTA = Path(__file__).parent / "ui" / "Main.qml"\n'
            "\n"
            "if __name__ == '__main__':\n"
            "    print(VISTA)\n"),
        "logica.py": "def calcular_total():\n    return 1\n",
        "ui/Main.qml": (
            "import QtQuick\n"
            'import "util.js" as Util\n'
            "\n"
            "Item {\n"
            "    Boton {\n"
            "        onPulsado: Util.sumar(1, 2)\n"
            "    }\n"
            "}\n"),
        "ui/Boton.qml": (
            "// Un botón que avisa al pulsarlo.\n"
            "import QtQuick\n"
            "\n"
            "Rectangle {\n"
            "    signal pulsado()\n"
            "    function recargar() {}\n"
            "}\n"),
        "ui/Otra.qml": (
            "import QtQuick\n"
            "\n"
            "Item {\n"
            "    function hacer() { recargar(); calcular_total(); }\n"
            "}\n"),
        "ui/util.js": "function sumar(a, b) { return a + b; }\n",
    }

    def test_qml_es_un_lenguaje_del_proyecto(self):
        self.assertIn("QML", self.informe.languages)

    def test_python_depende_de_la_vista_que_carga(self):
        self.assertIn("ui/Main.qml", self.destinos("main.py"))

    def test_el_import_de_un_js_es_una_dependencia(self):
        self.assertIn("ui/util.js", self.destinos("ui/Main.qml"))

    def test_usar_un_tipo_es_depender_de_su_archivo(self):
        self.assertIn("ui/Boton.qml", self.destinos("ui/Main.qml", EdgeKind.SYMBOL))

    def test_una_funcion_de_otra_vista_no_es_una_dependencia(self):
        """Llamar a `recargar()` no dice nada de `Boton.qml`, ni `calcular_total()` de Python."""
        self.assertEqual(self.destinos("ui/Otra.qml", EdgeKind.SYMBOL), set())

    def test_el_archivo_define_su_tipo_y_sus_senales(self):
        simbolos = {s.name: s.kind for s in self.repo.symbols("ui/Boton.qml")}
        self.assertEqual(simbolos.get("Boton"), "componente")
        self.assertEqual(simbolos.get("pulsado"), "señal")

    def test_qml_es_interfaz(self):
        self.assertIs(self.repo.file("ui/Boton.qml").role, Role.GRAPHIC)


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
        # Un namespace de un .cpp se llama como una variable cualquiera de otro archivo.
        "App/Nucleo/Colores.cpp": "namespace col {\nint bajo() { return 1; }\n}\n",
        "App/Nucleo/Tinta.hpp": "#pragma once\nnamespace tinta {\ninline int negro() { return 0; }\n}\n",
        "App/UI/Pinta.cpp": (
            '#include "../Nucleo/Tinta.hpp"\n'
            "int pinta(int col) { return col + tinta::negro(); }\n"),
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

    def test_un_namespace_cuenta_solo_si_se_usa_con_dos_puntos(self):
        """`tinta::negro()` depende de Tinta.hpp; la variable `col` no depende de `namespace col`."""
        simbolos = self.destinos("App/UI/Pinta.cpp", EdgeKind.SYMBOL)
        self.assertIn("App/Nucleo/Tinta.hpp", simbolos)
        self.assertNotIn("App/Nucleo/Colores.cpp", simbolos)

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


class SimbolosAGranEscala(ProyectoTemporal):
    """Lo que salió en Qt Creator: símbolos de otro lenguaje, de una prueba y de terceros."""

    archivos = {
        "src/core/lista.h": "#pragma once\nclass Lista {\npublic:\n    bool isEmpty() const;\n};\n",
        "src/core/uso.cpp": (
            '#include "lista.h"\n'
            "int cuenta(Lista l) { QString s; emit cambiado(); start(); return l.isEmpty() ? state : 1; }\n"),
        "share/qml/SearchBox.qml": "import QtQuick\nItem {\n    function isEmpty() { return true }\n}\n",
        "tests/driver.py": "def emit(x):\n    return x\n",
        "tools/watcher.go": "package main\n\nfunc start() {}\n",
        "tests/ast/templ01.cpp": "class QString {};\nclass QList {};\n",
        "tests/ast/usa_templ.cpp": "QString dentro_de_las_pruebas;\n",
        "src/3rdparty/sol/sol.hpp": "#pragma once\nstruct state {};\n",
        "src/lua/motor.cpp": '#include "../3rdparty/sol/sol.hpp"\nstate s;\n',
        "share/translations/qtcreator_ja.ts": (
            '<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE TS>\n<TS version="2.1" language="ja">\n'
            "<context><name>Core</name></context>\n</TS>\n"),
        "web/app.ts": "export function arranca(): void {}\n",
    }

    def test_una_traduccion_de_qt_no_es_typescript(self):
        self.assertIsNone(self.repo.file("share/translations/qtcreator_ja.ts"))
        self.assertIsNotNone(self.repo.file("web/app.ts"))

    def test_un_simbolo_de_otro_lenguaje_no_es_dependencia(self):
        simbolos = self.destinos("src/core/uso.cpp", EdgeKind.SYMBOL)
        self.assertIn("src/core/lista.h", simbolos)
        for otro in ("share/qml/SearchBox.qml", "tests/driver.py", "tools/watcher.go"):
            self.assertNotIn(otro, simbolos)

    def test_el_producto_no_depende_de_una_prueba_por_un_nombre(self):
        self.assertNotIn("tests/ast/templ01.cpp", self.destinos("src/core/uso.cpp", EdgeKind.SYMBOL))
        self.assertIn("tests/ast/templ01.cpp", self.destinos("tests/ast/usa_templ.cpp", EdgeKind.SYMBOL))

    def test_lo_de_terceros_solo_cuenta_si_se_incluye(self):
        self.assertNotIn("src/3rdparty/sol/sol.hpp", self.destinos("src/core/uso.cpp", EdgeKind.SYMBOL))
        self.assertIn("src/3rdparty/sol/sol.hpp", self.destinos("src/lua/motor.cpp"))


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
