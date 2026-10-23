"""
test_publicar.py — la decisión de `commands/publicar.py`: qué versión toca.

Sólo la parte pura (sin git, red ni PyInstaller): es la que decide si se
publica, si se sube código sin versión o si no se hace nada.
"""
from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

_RUTA = Path(__file__).resolve().parents[1] / "commands" / "publicar.py"
_spec = importlib.util.spec_from_file_location("publicar", _RUTA)
publicar = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(publicar)


class Decision(unittest.TestCase):
    def test_sin_cambios_no_hace_nada(self):
        plan = publicar.decidir("1.0.0", "1.0.0", set(), set(), [])
        self.assertEqual(plan["accion"], "nada")

    def test_solo_documentacion_sube_codigo_sin_version(self):
        plan = publicar.decidir("1.0.0", "1.0.0", {"README.md", "pruebas/test_x.py"}, set(), ["Mejora el README"])
        self.assertEqual(plan["accion"], "codigo")

    def test_cambio_en_el_programa_es_parche(self):
        plan = publicar.decidir("1.0.0", "1.0.0", {"ui/qml/LauncherApp.qml"}, set(), ["Vuelve la fuente"])
        self.assertEqual((plan["accion"], plan["version"]), ("publicar", "1.0.1"))

    def test_archivo_nuevo_del_programa_es_menor(self):
        plan = publicar.decidir("1.0.3", "1.0.3", {"ui/nuevo.py", "ui/app.py"}, {"ui/nuevo.py"}, [])
        self.assertEqual(plan["version"], "1.1.0")

    def test_icono_nuevo_no_cuenta_como_funcion(self):
        plan = publicar.decidir("1.0.3", "1.0.3", {"icon/otro.png"}, {"icon/otro.png"}, [])
        self.assertEqual(plan["version"], "1.0.4")

    def test_commit_de_funcion_nueva_es_menor(self):
        plan = publicar.decidir("1.2.0", "1.2.0", {"core/build.py"}, set(), ["Añade exportar a PDF"])
        self.assertEqual(plan["version"], "1.3.0")

    def test_version_ya_subida_a_mano_se_respeta(self):
        plan = publicar.decidir("1.0.0", "2.0.0", {"ui/app.py"}, set(), [])
        self.assertEqual(plan["version"], "2.0.0")

    def test_salto_y_version_forzados(self):
        self.assertEqual(publicar.decidir("1.4.2", "1.4.2", {"ui/app.py"}, set(), [], salto="mayor")["version"],
                         "2.0.0")
        self.assertEqual(publicar.decidir("1.4.2", "1.4.2", set(), set(), [], forzada="9.9.9")["version"], "9.9.9")

    def test_primera_publicacion(self):
        plan = publicar.decidir(None, "1.0.0", {"ui/app.py"}, set(), [])
        self.assertEqual((plan["accion"], plan["version"]), ("publicar", "1.0.0"))


class Textos(unittest.TestCase):
    def test_areas_de_lo_concreto_a_lo_general(self):
        self.assertEqual(publicar.area_de("ui/qml/LauncherApp.qml"), "el launcher")
        self.assertEqual(publicar.area_de("ui/qml/components/TerminalDock.qml"), "CODE")
        self.assertEqual(publicar.area_de("ui/qml/components/GraphCanvas.qml"), "ANÁLISIS")
        self.assertEqual(publicar.area_de("core/analysis/graph.py"), "ANÁLISIS")
        self.assertEqual(publicar.area_de("core/scan/walker.py"), "el indexado de proyectos")
        self.assertEqual(publicar.area_de("README.md"), "la documentación")

    def test_mensaje_se_lee_como_una_frase(self):
        plan = {"accion": "publicar", "version": "1.0.1"}
        self.assertEqual(publicar.mensaje_automatico(plan, {"ui/qml/LauncherApp.qml"}),
                         "Chimera 1.0.1: cambios en el launcher")
        self.assertEqual(publicar.mensaje_automatico(plan, {"ui/updater.py", "ui/terminal.py", "cli/main.py"}),
                         "Chimera 1.0.1: cambios en el launcher, CODE y la línea de órdenes")

    def test_notas_automaticas_sin_areas_internas(self):
        notas = publicar.notas_release("1.0.1", [], {"ui/qml/LauncherApp.qml", "pruebas/test_x.py"},
                                       ["Vuelve la fuente", "Chimera 1.0.0: cambios en CODE"])
        self.assertIn("- Mejoras en el launcher", notas)
        self.assertNotIn("pruebas", notas)
        self.assertIn("- Vuelve la fuente", notas)
        self.assertNotIn("Chimera 1.0.0: cambios", notas)

    def test_notas_con_cambios_a_mano_banner_capturas_y_huella(self):
        notas = publicar.notas_release("1.3.0", ["Pestañas fijas en CODE"], {"ui/app.py"}, [],
                                       "ChimeraSetup-1.3.0.exe", "ab" * 32)
        self.assertIn("- Pestañas fijas en CODE", notas)
        self.assertNotIn("Mejoras en", notas)
        self.assertIn("## Cambios", notas)
        self.assertIn("## Visualización", notas)
        self.assertIn(f"{publicar.ESCAPARATE}/banner.png", notas)
        for nombre, _ in publicar.CAPTURAS:
            self.assertIn(f"{publicar.ESCAPARATE}/{nombre}.png", notas)
        self.assertIn("versi%C3%B3n-1.3.0", notas)
        self.assertIn("ab" * 32, notas)

    def test_texto_pegado_con_parrafos_no_se_corta(self):
        # Pegado: tras cada línea queda más texto en la cola, también tras los huecos.
        lineas = ["Cambios de la 1.3.0", "", "• Plegar bloques en CODE", "  2) **Git** en el margen", "",
                  "- Reemplazar en el proyecto", ""]
        pendientes = [True] * 6 + [False]
        respuestas, quedan = iter(lineas), iter(pendientes)
        cambios = publicar.pedir_cambios(lambda _prompt: next(respuestas), lambda *_: None, lambda: next(quedan))
        self.assertEqual(cambios, ["Cambios de la 1.3.0", "Plegar bloques en CODE", "Git en el margen",
                                   "Reemplazar en el proyecto"])

    def test_cambios_escritos_en_la_terminal(self):
        respuestas = iter(["- arregla el cursor", "  nueva vista de capas ", ""])
        cambios = publicar.pedir_cambios(lambda _prompt: next(respuestas), lambda *_: None, lambda: False)
        self.assertEqual(cambios, ["Arregla el cursor", "Nueva vista de capas"])
        self.assertEqual(publicar.pedir_cambios(lambda _prompt: "", lambda *_: None, lambda: False), [])
        plan = {"accion": "publicar", "version": "1.3.0"}
        self.assertEqual(publicar.mensaje_con_cambios(plan, cambios),
                         "Chimera 1.3.0: arregla el cursor (y 1 cambio más)")
        self.assertEqual(publicar.mensaje_con_cambios({"accion": "codigo"}, ["Mejora el README."]),
                         "Mejora el README")

    def test_frases_pegadas_al_copiar_se_separan(self):
        # Lo que llegó a las notas de la 1.4.1 y la 1.5.0.
        self.assertEqual(publicar.separar_pegadas("Desfases corregidosLínea activa: la banda salía 8 px más abajo."),
                         ["Desfases corregidos", "Línea activa: la banda salía 8 px más abajo."])
        self.assertEqual(publicar.separar_pegadas("Los escribes ahí.Si todo va bien, lo dice."),
                         ["Los escribes ahí.", "Si todo va bien, lo dice."])
        self.assertEqual(publicar.separar_pegadas("Ya no salen.Bloques plegados"), ["Ya no salen.", "Bloques plegados"])
        self.assertEqual(publicar.normalizar_cambios(["los mismos botones.Panel DEPURACIÓN a la derecha"]),
                         ["Los mismos botones.", "Panel DEPURACIÓN a la derecha"])
        # Nombres y versiones no son dos frases.
        for texto in ("Usa QtQuick.Controls en el menú", "Versión 1.5.0 lista", "Abre notas.py y config.Ajustes",
                      "Cambios de la 1.3.0", "F5 continúa, Mayús+F5 detiene"):
            self.assertEqual(publicar.separar_pegadas(texto), [texto])
        respuestas = iter(["Plegar bloquesAhora con Ctrl+Mayús+[ y el margen.", ""])
        self.assertEqual(publicar.pedir_cambios(lambda _p: next(respuestas), lambda *_: None, lambda: False),
                         ["Plegar bloques", "Ahora con Ctrl+Mayús+[ y el margen."])

    def test_escaparate_con_cada_version_y_capturas_si_cambia_lo_que_se_ve(self):
        plan = publicar.plan_escaparate({"core/scan/walker.py"}, "publicar")
        self.assertEqual(plan, {"capturas": False, "subir": True, "notas": False})
        plan = publicar.plan_escaparate({"ui/qml/components/CodeEditor.qml"}, "publicar")
        self.assertTrue(plan["capturas"] and plan["subir"])
        self.assertEqual(publicar.plan_escaparate({"README.md", "pruebas/test_x.py"}, "codigo"),
                         {"capturas": False, "subir": False, "notas": False})
        plan = publicar.plan_escaparate({"commands/escaparate.py"}, "codigo")
        self.assertTrue(plan["subir"] and plan["notas"] and not plan["capturas"])
        self.assertTrue(publicar.plan_escaparate({"packaging/escaparate/code.png"}, "codigo")["subir"])


class Repetir(unittest.TestCase):
    def test_saca_de_la_salida_las_que_fallaron_una_vez_cada_una(self):
        salida = ("..FF\n======\nFAIL: test_db_x (chimera.pruebas.test_ventanas.Ventanas.test_db_x)\n---\n"
                  "Traceback ...\nERROR: test_y (chimera.pruebas.test_otro.Clase.test_y) (caso=1)\n"
                  "FAIL: test_db_x (chimera.pruebas.test_ventanas.Ventanas.test_db_x)\n"
                  "  AssertionError: FAIL: no (es parte de un mensaje)\n")
        self.assertEqual(publicar.fallidas(salida), ["chimera.pruebas.test_ventanas.Ventanas.test_db_x",
                                                     "chimera.pruebas.test_otro.Clase.test_y"])

    def test_sin_fallos_reconocibles_no_hay_nada_que_repetir(self):
        self.assertEqual(publicar.fallidas("Ran 3 tests\nFAILED (errors=1)\n"), [])


if __name__ == "__main__":
    unittest.main()
