"""
test_explorar.py — BUSCAR de CODE (`core/analysis/explorar.py`): qué nombres y comentarios lee de
cada lenguaje, cómo puntúa, y «todo lo relacionado» con un nombre sobre una carpeta de verdad.
"""
from __future__ import annotations

import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path

from chimera.core.analysis import explorar as ex

ARCHIVOS = {
    "motor.py": '''"""Motor de cálculo."""

LIMITE = 10


class Calculadora:
    """Suma y resta."""

    def sumar(self, a, b):
        # TODO: validar que sean números
        texto = "# esto no es un comentario"
        return a + b

    def doble(self, x):
        return self.sumar(x, x)


def ayudante():
    return Calculadora().doble(2)
''',
    "app.py": "from motor import Calculadora\n\ncalc = Calculadora()\nprint(calc.sumar(1, 2))  # usa sumar\n",
    "pruebas/test_motor.py": "from motor import Calculadora\n\n\ndef test_sumar():\n"
                             "    assert Calculadora().sumar(1, 1) == 2\n",
    "grafico/lienzo.h": "#pragma once\n#define LADO_MAXIMO 4096\n\nclass Lienzo {\npublic:\n"
                        "    void pintar(int x) const;\n    int ancho() const { return m_ancho; }\nprivate:\n"
                        "    int m_ancho = 0;\n};\n",
    "grafico/lienzo.cpp": '#include "lienzo.h"\n\n/* FIXME: recortar\n * al borde */\nstatic int recorte(int v)\n{\n'
                          "    return v > LADO_MAXIMO ? LADO_MAXIMO : v;\n}\n\nvoid Lienzo::pintar(int x) const\n{\n"
                          "    // pinta la línea\n    recorte(x);\n}\n",
    "ui/Boton.qml": "import QtQuick\n\n// Un botón pequeño.\nRectangle {\n    id: boton\n"
                    "    property string texto: \"\"\n    function pulsar() {\n        boton.visible = true\n    }\n}\n",
    "web/util.js": "export const formatear = (n) => n.toFixed(2);\n\nclass Cliente {\n"
                   "    saludar(nombre) {\n        return formatear(1) + nombre;\n    }\n}\n",
    "datos/esquema.sql": "-- Tablas de la tienda\nCREATE TABLE clientes (id INTEGER PRIMARY KEY);\n"
                         "CREATE VIEW vista_clientes AS SELECT * FROM clientes;\n",
    "LEEME.md": "# Proyecto\n\nUsa `Calculadora`.\n\n```\n# no es un título\n```\n\n## Instalar\n",
}


def escribir(raiz: Path, archivos: dict[str, str]) -> None:
    for rel, texto in archivos.items():
        ruta = raiz / rel
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(texto, encoding="utf-8")


class ConCarpeta(unittest.TestCase):
    def setUp(self):
        self.raiz = Path(tempfile.mkdtemp(prefix="explorar_"))
        escribir(self.raiz, ARCHIVOS)
        self.cat = ex.Catalogo(self.raiz)
        self.cat.actualizar()

    def tearDown(self):
        shutil.rmtree(self.raiz, ignore_errors=True)

    def simbolos(self, rel):
        return {s.nombre: s for s in self.cat.archivos[os.path.normpath(str(self.raiz / rel))].simbolos}

    def archivo(self, rel):
        return self.cat.archivos[os.path.normpath(str(self.raiz / rel))]


class LoQueLee(ConCarpeta):
    def test_python_clases_metodos_y_variables(self):
        s = self.simbolos("motor.py")
        self.assertEqual(s["Calculadora"].tipo, "clase")
        self.assertEqual(s["Calculadora.sumar"].tipo, "método")
        self.assertEqual(s["LIMITE"].tipo, "variable")
        # El cuerpo de la clase llega hasta su último método; el de `sumar`, hasta su return.
        self.assertEqual(s["Calculadora"].fin, 15)
        self.assertEqual(s["Calculadora.sumar"].fin, 12)

    def test_c_funciones_sueltas_metodos_de_fuera_y_macros(self):
        s = self.simbolos("grafico/lienzo.cpp")
        self.assertEqual(s["recorte"].tipo, "función")
        self.assertEqual((s["recorte"].linea, s["recorte"].fin), (5, 8))
        self.assertEqual(s["Lienzo::pintar"].tipo, "método")
        h = self.simbolos("grafico/lienzo.h")
        self.assertEqual(h["LADO_MAXIMO"].tipo, "macro")
        self.assertIn("ancho", h)                      # definida dentro de la clase
        self.assertNotIn("pintar", h)                  # sólo declarada: no es una definición

    def test_qml_componente_propiedades_e_ids(self):
        s = self.simbolos("ui/Boton.qml")
        self.assertEqual(s["Boton"].tipo, "componente")
        self.assertEqual(s["texto"].tipo, "propiedad")
        self.assertEqual(s["boton"].tipo, "id")
        self.assertEqual(s["pulsar"].tipo, "función")

    def test_js_flechas_y_metodos(self):
        s = self.simbolos("web/util.js")
        self.assertEqual(s["formatear"].tipo, "función")
        self.assertEqual(s["saludar"].tipo, "método")

    def test_sql_y_markdown(self):
        self.assertEqual(self.simbolos("datos/esquema.sql")["clientes"].tipo, "tabla")
        self.assertEqual(self.simbolos("datos/esquema.sql")["vista_clientes"].tipo, "vista")
        titulos = [n for n, s in self.simbolos("LEEME.md").items() if s.tipo == "título"]
        self.assertEqual(titulos, ["Proyecto", "Instalar"])      # lo de dentro de ``` no

    def test_comentarios_sin_marcas_con_etiqueta_y_sin_cadenas(self):
        comentarios = {c.linea: c for c in self.archivo("motor.py").comentarios}
        self.assertEqual(comentarios[10].texto, "TODO: validar que sean números")
        self.assertEqual(comentarios[10].etiqueta, "TODO")
        self.assertEqual(comentarios[1].texto, "Motor de cálculo.")          # el docstring sí
        self.assertNotIn(11, comentarios)                                      # una cadena con «#», no
        bloque = {c.linea: c.texto for c in self.archivo("grafico/lienzo.cpp").comentarios}
        self.assertEqual(bloque[3], "FIXME: recortar")
        self.assertEqual(bloque[4], "al borde")
        self.assertEqual(self.archivo("datos/esquema.sql").comentarios[0].texto, "Tablas de la tienda")

    def test_todo_en_mayusculas_de_enfasis_no_es_un_pendiente(self):
        ruta = self.raiz / "enfasis.py"
        ruta.write_text("# Lee TODO el proyecto\n# TODO lo demás, igual\n# encima de TODO\n# OJO: esto sí\n"
                        "x = 1  # FIXME(josé) revisar\n", encoding="utf-8")
        self.cat.tocar(str(ruta))
        etiquetas = [c.etiqueta for c in self.archivo("enfasis.py").comentarios]
        self.assertEqual(etiquetas, ["", "", "", "OJO", "FIXME"])

    def test_dentro_de(self):
        a = self.archivo("motor.py")
        self.assertEqual(a.dentro_de(15).nombre, "Calculadora.doble")
        self.assertEqual(a.dentro_de(9).nombre, "Calculadora.sumar")
        self.assertIsNone(a.dentro_de(3))


class Puntuar(unittest.TestCase):
    def test_orden_exacto_prefijo_contiene_iniciales(self):
        exacto, _ = ex.puntuar("sumar", "sumar")
        prefijo, _ = ex.puntuar("sum", "sumar")
        contiene, _ = ex.puntuar("mar", "sumar")
        letras, _ = ex.puntuar("spw", "syncPanelWidths")
        self.assertGreater(exacto, prefijo)
        self.assertGreater(prefijo, contiene)
        self.assertGreater(contiene, letras)
        self.assertGreater(letras, 0)

    def test_las_iniciales_marcan_las_fronteras(self):
        _, marcas = ex.puntuar("spw", "syncPanelWidths")
        self.assertEqual(marcas, [[0, 1], [4, 5], [9, 10]])

    def test_letras_sueltas_sin_orden_no_casan(self):
        self.assertEqual(ex.puntuar("zq", "sumar")[0], 0)


class Buscar(ConCarpeta):
    def grupos(self, datos):
        return {f["g"]: f["total"] for f in datos["filas"] if f["t"] == "grupo"}

    def test_todo_reparte_en_grupos(self):
        datos = ex.buscar(self.cat, "calcula")
        self.assertEqual(self.grupos(datos)["clases"], 1)
        self.assertIn("texto", self.grupos(datos))
        primera = next(f for f in datos["filas"] if f["t"] == "sim")
        self.assertEqual((primera["nombre"], primera["rel"], primera["linea"]), ("Calculadora", "motor.py", 6))

    def test_funciones_y_clases(self):
        funciones = ex.buscar(self.cat, "su", "funciones")["filas"]
        self.assertIn("Calculadora.sumar", [f["nombre"] for f in funciones if f["t"] == "sim"])
        clases = ex.buscar(self.cat, "lienzo", "clases")["filas"]
        self.assertEqual([f["nombre"] for f in clases if f["t"] == "sim"], ["Lienzo"])

    def test_comentarios_y_pendientes(self):
        filas = ex.buscar(self.cat, "borde", "comentarios")["filas"]
        self.assertEqual([(f["rel"], f["linea"]) for f in filas if f["t"] == "com"], [("grafico/lienzo.cpp", 4)])
        pendientes = [f["etiqueta"] for f in ex.buscar(self.cat, "", "comentarios")["filas"] if f["t"] == "com"]
        self.assertEqual(pendientes, ["FIXME", "TODO"])       # lo más grave, primero

    def test_texto_literal_palabra_y_regex(self):
        # `def sumar(`, `self.sumar(`, `calc.sumar(`, `def test_sumar(` y `.sumar(` de la prueba.
        self.assertEqual(ex.buscar(self.cat, "sumar(", "texto")["resumen"]["texto"], 5)
        regex = ex.buscar(self.cat, r"def \w+\(self", "texto", {"regex": True})
        self.assertEqual(regex["resumen"]["texto"], 2)
        roto = ex.buscar(self.cat, "(sumar", "texto", {"regex": True})
        self.assertTrue(roto["error"])

    def test_las_pruebas_van_detras(self):
        filas = [f for f in ex.buscar(self.cat, "sumar", "texto")["filas"] if f["t"] == "txt"]
        self.assertTrue(filas[-1]["prueba"])
        self.assertFalse(filas[0]["prueba"])


class Relacionado(ConCarpeta):
    def grupo(self, datos, g):
        return [f for f in datos["filas"] if f.get("g") == g and f["t"] != "grupo"]

    def test_un_metodo(self):
        datos = ex.relacionado(self.cat, "sumar")
        self.assertEqual(datos["cabecera"]["nombre"], "Calculadora.sumar")
        usan = {f["nombre"] for f in self.grupo(datos, "loUsan")}
        self.assertEqual(usan, {"Calculadora.doble", "test_sumar"})
        self.assertEqual(datos["resumen"]["pruebas"], 1)
        self.assertEqual(datos["resumen"]["comentarios"], 1)          # «# usa sumar»
        apariciones = {(f["rel"], f["clase"]) for f in self.grupo(datos, "usos")}
        self.assertIn(("app.py", "llamada"), apariciones)

    def test_una_clase_sus_miembros_y_quien_la_importa(self):
        datos = ex.relacionado(self.cat, "Calculadora")
        miembros = {f["corto"] for f in self.grupo(datos, "miembros")}
        self.assertEqual(miembros, {"sumar", "doble"})
        clases = {f["clase"] for f in self.grupo(datos, "usos")}
        self.assertIn("import", clases)

    def test_a_quien_usa(self):
        datos = ex.relacionado(self.cat, "pintar", str(self.raiz / "grafico/lienzo.cpp"), 10)
        self.assertEqual([f["nombre"] for f in self.grupo(datos, "usa")], ["recorte"])
        # Los métodos de C++ definidos fuera de la clase cuentan como sus miembros.
        lienzo = ex.relacionado(self.cat, "Lienzo")
        self.assertIn("Lienzo::pintar", {f["nombre"] for f in self.grupo(lienzo, "miembros")})

    def test_sin_definicion_enseña_donde_aparece(self):
        datos = ex.relacionado(self.cat, "toFixed")
        self.assertEqual(datos["cabecera"], {})
        self.assertEqual(datos["resumen"]["usos"], 1)


class ParaElEditor(ConCarpeta):
    def test_completar_uno_por_nombre_lo_propio_delante(self):
        lista = ex.completar(self.cat, "su", str(self.raiz / "motor.py"))
        self.assertEqual(lista[0]["texto"], "sumar")
        self.assertEqual((lista[0]["rel"], lista[0]["tipo"], lista[0]["letra"]), ("motor.py", "método", "m"))
        self.assertEqual(len([c for c in lista if c["texto"] == "sumar"]), 1)
        por_iniciales = [c["texto"] for c in ex.completar(self.cat, "cal")]
        self.assertIn("Calculadora", por_iniciales)

    def test_esquema_de_un_archivo(self):
        esquema = ex.simbolos_de(self.cat, str(self.raiz / "motor.py"))
        self.assertEqual([s["name"] for s in esquema],
                         ["Calculadora", "Calculadora.sumar", "Calculadora.doble", "ayudante"])
        suelto = ex.simbolos_de(None, str(self.raiz / "grafico" / "lienzo.cpp"))
        self.assertIn("recorte", [s["name"] for s in suelto])


class ProcesoAparte(ConCarpeta):
    """El `Motor` del proceso aparte, sin proceso: pedidos en una cola, respuestas en una lista."""

    def setUp(self):
        super().setUp()
        import queue

        from chimera.core.analysis import motor
        self.motor_mod = motor
        self.cola = queue.Queue()
        self.salida = []
        self.cache = Path(tempfile.mkdtemp(prefix="motor_cache_"))
        self.m = motor.Motor(self.salida.append, self.cola, str(self.cache), "prueba")

    def tearDown(self):
        shutil.rmtree(self.cache, ignore_errors=True)
        super().tearDown()

    def atender(self, *pedidos):
        self.salida.clear()
        self.m._pendientes.extend(pedidos)
        for p in self.m._lote():
            self.m._atender(p)
        return [s for s in self.salida if s["tipo"] != "avance"]

    def test_de_cada_ventana_solo_lo_ultimo(self):
        raiz = str(self.raiz)
        r = self.atender({"tipo": "buscar", "raiz": raiz, "cliente": 1, "numero": 1, "consulta": "su", "modo": "todo"},
                         {"tipo": "buscar", "raiz": raiz, "cliente": 1, "numero": 2, "consulta": "sumar", "modo": "todo"},
                         {"tipo": "completar", "raiz": raiz, "cliente": 2, "numero": 3, "prefijo": "dob", "ruta": ""})
        self.assertEqual([x["numero"] for x in r], [3, 2])            # lo urgente primero; el 1 no se atiende
        self.assertIn("Calculadora.sumar", [f.get("nombre") for f in r[1]["datos"]["filas"]])

    def test_completar_no_espera_a_leer_la_carpeta(self):
        r = self.atender({"tipo": "completar", "raiz": str(self.raiz), "cliente": 1, "numero": 1,
                          "prefijo": "su", "ruta": ""})
        self.assertEqual(r[0]["datos"]["lista"], [])                  # aún sin leer: contesta ya
        self.assertEqual(self.m._pendientes[0]["tipo"], "preparar")   # y se pone a leer detrás
        self.atender()
        r = self.atender({"tipo": "completar", "raiz": str(self.raiz), "cliente": 1, "numero": 2,
                          "prefijo": "su", "ruta": ""})
        self.assertEqual(r[0]["datos"]["lista"][0]["texto"], "sumar")

    def test_lentes_y_terminal(self):
        texto = (self.raiz / "motor.py").read_text(encoding="utf-8")
        r = self.atender({"tipo": "simbolosTexto", "raiz": "", "cliente": 1, "numero": 1,
                          "ruta": str(self.raiz / "motor.py"), "texto": texto})
        nombres = {s["name"]: s for s in r[0]["datos"]["lista"]}
        self.assertEqual(nombres["Calculadora.sumar"]["line"], 9)
        r = self.atender({"tipo": "terminal", "raiz": "", "cliente": 1, "numero": 2, "ruta": "t1",
                          "linea": "cd graf", "cwd": str(self.raiz), "raizTerminal": str(self.raiz),
                          "shell": "pwsh", "carpetaEditor": ""})
        self.assertTrue(any("grafico" in s["command"] for s in r[0]["datos"]["lista"]))

    def test_guarda_al_quedarse_quieto(self):
        self.atender({"tipo": "preparar", "raiz": str(self.raiz), "cliente": 1, "numero": 1})
        self.m._guardar()
        self.assertEqual(len(list(self.cache.glob("*.cat"))), 1)


class Disco(ConCarpeta):
    def test_solo_relee_lo_que_cambia_y_olvida_lo_borrado(self):
        self.assertFalse(self.cat.actualizar())
        ruta = self.raiz / "app.py"
        time.sleep(0.01)
        ruta.write_text("def nueva():\n    pass\n", encoding="utf-8")
        os.utime(ruta, ns=(time.time_ns(), time.time_ns() + 10_000_000))
        (self.raiz / "web" / "util.js").unlink()
        self.assertTrue(self.cat.actualizar())
        self.assertIn("nueva", self.simbolos("app.py"))
        self.assertNotIn(os.path.normpath(str(self.raiz / "web/util.js")), self.cat.archivos)

    def test_tocar_relee_al_momento(self):
        ruta = self.raiz / "motor.py"
        ruta.write_text("def otra():\n    pass\n", encoding="utf-8")
        self.assertTrue(self.cat.tocar(str(ruta)))
        self.assertIn("otra", self.simbolos("motor.py"))
        self.assertFalse(self.cat.tocar(str(Path(tempfile.gettempdir()) / "fuera.py")))

    def test_guardar_y_cargar(self):
        destino = self.raiz.parent / (self.raiz.name + ".cat")
        try:
            ex.guardar(self.cat, destino, "1.0")
            otro = ex.cargar(self.raiz, destino, "1.0")
            self.assertEqual(otro.cifras(), self.cat.cifras())
            self.assertFalse(otro.actualizar())                  # nada cambió en disco
            self.assertIsNone(ex.cargar(self.raiz, destino, "2.0"))
            self.assertIsNone(ex.cargar(self.raiz / "otra", destino, "1.0"))
        finally:
            destino.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
