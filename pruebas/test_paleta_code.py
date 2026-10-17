"""
test_paleta_code.py — la paleta de CODE (Ctrl+P, Ctrl+Mayús+P, F1): filas, prefijos, tildes, y que
cada orden que ofrece la sepa hacer la ventana (`CodeEditor.orden`).
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

from ..ui import atajos
from ..ui import paleta_code as P

RUTAS = ["ui/qml/components/CodeEditor.qml", "ui/bridge.py", "core/analysis/explorar.py", "ui/explorar.py",
         "docs/guía.md", "pruebas/test_explorar.py", "README.md"]
ORDENES = P.ordenes_de(atajos.FABRICA, atajos.vigentes())


def textos(filas):
    return [f["tipo"] + ":" + f["texto"] for f in filas]


class Plano(unittest.TestCase):
    def test_sin_tildes_ni_mayusculas_y_mismas_posiciones(self):
        self.assertEqual(P.plano("Función Ñandú"), "funcion nandu")
        self.assertEqual(len(P.plano("İstanbul")), len("İstanbul"))

    def test_tecla_bonita(self):
        self.assertEqual(P.tecla_bonita("Ctrl+Shift+P"), "Ctrl+Mayús+P")
        self.assertEqual(P.tecla_bonita("Ctrl+K, S"), "Ctrl+K S")
        self.assertEqual(P.tecla_bonita("Alt+Up"), "Alt+↑")


class Archivos(unittest.TestCase):
    def setUp(self):
        self.a = P.Archivos(RUTAS)

    def test_por_nombre_sin_tildes(self):
        self.assertEqual(textos(P.buscar("guia", archivos=self.a))[:1], ["archivo:guía.md"])

    def test_el_nombre_exacto_gana_y_las_marcas_van_sobre_el_nombre(self):
        filas = P.buscar("explorar", archivos=self.a)
        self.assertEqual(filas[0]["texto"], "explorar.py")
        self.assertEqual(filas[0]["marcas"], list(range(8)))
        self.assertIn(filas[0]["detalle"], ("ui", "core/analysis"))

    def test_una_letra_solo_lo_que_empieza_por_ella(self):
        self.assertEqual({f["texto"] for f in P.buscar("r", archivos=self.a)}, {"README.md"})

    def test_lo_abierto_se_marca_y_sube(self):
        filas = P.buscar("explorar.py", archivos=self.a, abiertos=["core/analysis/explorar.py"])
        self.assertEqual((filas[0]["clave"], filas[0]["pista"]), ("core/analysis/explorar.py", "abierto"))

    def test_carpeta_suelta_rutas_desde_la_base(self):
        base = "C:/proyecto"
        a = P.Archivos([base + "/src/main.py", base + "/README.md"])
        filas = P.buscar("main", archivos=a, base=base)
        self.assertEqual((filas[0]["texto"], filas[0]["detalle"], filas[0]["clave"]),
                         ("main.py", "src", base + "/src/main.py"))


class Ordenes(unittest.TestCase):
    def test_todas_con_mayor_que_y_con_su_tecla(self):
        filas = P.buscar(">", ordenes=ORDENES)
        self.assertEqual(len(filas), P.MAX_FILAS)
        self.assertTrue(all(f["tipo"] == "orden" for f in filas))
        guardar = next(f for f in P.buscar(">guardar", ordenes=ORDENES) if f["clave"] == "archivo.guardar")
        self.assertEqual(guardar["pista"], "Ctrl+S")

    def test_por_palabras_en_cualquier_orden_y_por_el_grupo(self):
        self.assertEqual(P.buscar(">term nueva", ordenes=ORDENES)[0]["clave"], "terminal.nueva")
        self.assertEqual(P.buscar(">gdt", ordenes=ORDENES)[0]["clave"], "archivo.guardarTodo")

    def test_las_que_no_aplican_no_salen(self):
        claves = [f["clave"] for f in P.buscar(">sql", ordenes=ORDENES, ocultas=["sql.actual", "sql.todo"])]
        self.assertNotIn("sql.actual", claves)

    def test_la_ultima_usada_primero(self):
        self.assertEqual(P.buscar(">", ordenes=ORDENES, usadas=["menu.minimapa"])[0]["clave"], "menu.minimapa")

    def test_sin_prefijo_solo_si_cada_palabra_esta_tal_cual(self):
        a = P.Archivos(RUTAS)
        self.assertEqual(textos(P.buscar("brid", archivos=a, ordenes=ORDENES)), ["archivo:bridge.py"])
        self.assertEqual(P.buscar("guardar todo", archivos=a, ordenes=ORDENES)[0]["clave"], "archivo.guardarTodo")

    def test_cada_orden_la_sabe_hacer_la_ventana(self):
        qml = (Path(__file__).resolve().parents[1] / "ui" / "qml" / "components" / "CodeEditor.qml").read_text(encoding="utf-8")
        cuerpo = qml[qml.index("    function orden(id) {"):qml.index("    function _ordenesOcultas()")]
        casos = set(re.findall(r'case "([\w.]+)":', cuerpo))
        faltan = sorted(o["id"] for o in ORDENES if o["id"] not in casos)
        self.assertEqual(faltan, [], "órdenes de la paleta sin `case` en CodeEditor.orden")

    def test_las_de_texto_estan_en_la_paleta_y_en_el_menu_editar(self):
        from ..ui import transformar
        ids = {o["id"] for o in ORDENES}
        menu = (Path(__file__).resolve().parents[1] / "ui" / "qml" / "components" / "MenusCode.qml").read_text(encoding="utf-8")
        for nombre, orden in transformar.ORDENES.items():
            with self.subTest(nombre=nombre):
                self.assertEqual("texto." + nombre in ids, orden.menu)
                self.assertEqual('root.orden("texto.' + nombre + '")' in menu, orden.menu)

    def test_sin_archivo_abierto_las_de_texto_se_ocultan_con_un_comodin(self):
        todas = P.buscar_ordenes("ordenar", ORDENES)
        self.assertTrue(any(f["clave"].startswith("texto.") for f in todas))
        self.assertEqual([f for f in P.buscar_ordenes("ordenar", ORDENES, ocultas=["texto.*"])
                          if f["clave"].startswith("texto.")], [])
        # el comodín sólo quita lo que empieza así: lo demás sigue
        self.assertTrue(any(f["clave"] == "archivo.guardar" for f in P.buscar_ordenes("guardar", ORDENES, ocultas=["texto.*"])))

    def test_la_sangria_y_la_codificacion_se_encuentran_por_su_nombre(self):
        claves = lambda q: [f["clave"] for f in P.buscar_ordenes(q, ORDENES)][:3]      # noqa: E731
        self.assertIn("sangria.cambiar", claves("sangria"))
        self.assertIn("archivo.codificacion", claves("codificacion"))
        self.assertIn("archivo.saltos", claves("saltos de linea"))
        self.assertIn("codigo.parejaLlave", claves("llave pareja"))


class Prefijos(unittest.TestCase):
    SIMBOLOS = [{"name": "iniciar", "kind": "función", "line": 3}, {"name": "Calculadora.doble", "kind": "método", "line": 9}]

    def test_vacia_lo_ultimo_visto_y_las_pistas(self):
        filas = P.buscar("", vistos=["ui/bridge.py", "README.md"], abiertos=["ui/bridge.py"], actual="ui/bridge.py")
        self.assertEqual(textos(filas)[0], "archivo:README.md")
        self.assertEqual([f["clave"] for f in filas if f["tipo"] == "pista"], [">", "@", "#", ":"])

    def test_simbolos_del_archivo(self):
        self.assertEqual(textos(P.buscar("@", simbolos=self.SIMBOLOS)), ["símbolo:iniciar", "símbolo:Calculadora.doble"])
        filas = P.buscar("@dob", simbolos=self.SIMBOLOS)
        self.assertEqual((filas[0]["texto"], filas[0]["linea"]), ("Calculadora.doble", 9))

    def test_linea(self):
        self.assertEqual(P.buscar(":12", total_lineas=80)[0]["linea"], 12)
        self.assertEqual(P.buscar(":500", total_lineas=80)[0]["linea"], 80)
        self.assertEqual(P.buscar(":abc")[0]["tipo"], "aviso")

    def test_almohadilla_la_trae_el_motor(self):
        self.assertEqual(P.buscar("#doble"), [])


class Ficha(unittest.TestCase):
    def test_definicion_documentacion_y_usos(self):
        import tempfile
        from ..core.analysis import explorar as ex
        with tempfile.TemporaryDirectory() as carpeta:
            Path(carpeta, "motor.py").write_text('class Calculadora:\n    def sumar(self, a, b):\n'
                                                 '        """Suma dos números."""\n        return a + b\n',
                                                 encoding="utf-8")
            Path(carpeta, "app.py").write_text("from motor import Calculadora\n\nCalculadora().sumar(1, 2)\n"
                                               "Calculadora().sumar(3, 4)\n", encoding="utf-8")
            cat = ex.Catalogo(carpeta)
            cat.actualizar()
            f = ex.ficha(cat, "sumar")
            self.assertEqual((f["corto"], f["rel"], f["linea"], f["defs"], f["usos"], f["archivos"]),
                             ("sumar", "motor.py", 2, 1, 2, 2))
            self.assertEqual(f["doc"], "Suma dos números.")
            self.assertEqual(ex.ficha(cat, "nadaxyz")["defs"], 0)


if __name__ == "__main__":
    unittest.main()
