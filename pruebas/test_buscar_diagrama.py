"""
test_buscar_diagrama.py — el buscador del lienzo: qué encuentra, en qué orden y cómo vuela.

La búsqueda va sin tildes ni mayúsculas y premia el nombre exacto sobre un trozo de la ruta; el
vuelo (van Wijk y Nuij) tiene que salir del sitio actual, llegar al destino y, lejos, alejarse lo
justo para ver los dos extremos. Que se vea bien es cosa de mirar; esto sólo comprueba las cuentas.
"""
from __future__ import annotations

import math
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QGuiApplication                   # noqa: E402

from chimera.render.scene import Node, NodeShape, Scene     # noqa: E402

_app = QGuiApplication.instance() or QGuiApplication([])

from chimera.ui.graphitem import (BUSCAR_TOPE, GraphItem, camino_de_vuelo,  # noqa: E402
                                  nota_busqueda)
from chimera.ui.paleta_code import plano                    # noqa: E402


def escena(extra: int = 0) -> Scene:
    scene = Scene(mode="prueba")
    for path, x in (("core/analysis/flujo.py", 0.0), ("render/flujo.py", 400.0),
                    ("ui/graphitem.py", 800.0), ("ui/qml/Señales.qml", 1200.0)):
        scene.add_node(Node(path=path, label=path.rsplit("/", 1)[-1], x=x, y=0.0,
                            color="#4C9AFF", width=160.0, height=30.0))
    scene.add_node(Node(path="main.py::arrancar", label="arrancar", x=0.0, y=300.0,
                        color="#FFFFFF", pie="main.py:12", detail="entrada del programa"))
    for i in range(extra):
        scene.add_node(Node(path=f"gen/modulo_{i}.py", label=f"modulo_{i}.py", x=i * 10.0, y=5000.0,
                            color="#888888", shape=NodeShape.DOT, radius=4.0))
    return scene.index()


class Nota(unittest.TestCase):
    def nota(self, consulta: str, path: str, label: str, **kw) -> int | None:
        return nota_busqueda(plano(consulta), Node(path=path, label=label, x=0.0, y=0.0, color="#fff", **kw))

    def test_orden_de_las_notas(self):
        self.assertEqual(self.nota("flujo.py", "render/flujo.py", "flujo.py"), 0)
        self.assertEqual(self.nota("flu", "render/flujo.py", "flujo.py"), 1)
        self.assertEqual(self.nota("item", "ui/graph_item.py", "graph_item.py"), 2)
        self.assertEqual(self.nota("phit", "ui/graphitem.py", "graphitem.py"), 3)
        self.assertEqual(self.nota("render", "render/flujo.py", "flujo.py"), 4)
        self.assertEqual(self.nota("entrada", "main.py::arrancar", "arrancar", detail="entrada"), 5)
        self.assertEqual(self.nota("render flujo", "render/x/flujo.py", "flujo.py"), 6)
        self.assertIsNone(self.nota("nada", "render/flujo.py", "flujo.py"))

    def test_sin_tildes_ni_mayusculas(self):
        self.assertEqual(self.nota("SENALES", "ui/qml/Señales.qml", "Señales.qml"), 1)


class Buscar(unittest.TestCase):
    def setUp(self):
        self.item = GraphItem()
        self.item.setWidth(900)
        self.item.setHeight(600)

    def test_lo_exacto_va_primero_y_marca_el_trozo(self):
        self.item.set_scene(escena())
        r = self.item.buscar("flujo")
        self.assertEqual(r["total"], 2)
        self.assertEqual({f["path"] for f in r["filas"]}, {"core/analysis/flujo.py", "render/flujo.py"})
        self.assertEqual(r["filas"][0]["marcas"], [0, 1, 2, 3, 4])

    def test_un_paso_del_flujo_se_encuentra_y_ensena_su_pie(self):
        self.item.set_scene(escena())
        fila = self.item.buscar("arranc")["filas"][0]
        self.assertEqual((fila["path"], fila["ruta"]), ("main.py::arrancar", "main.py:12"))

    def test_vacio_o_sin_escena(self):
        self.assertEqual(self.item.buscar("flujo"), {"filas": [], "total": 0})
        self.item.set_scene(escena())
        self.assertEqual(self.item.buscar("   "), {"filas": [], "total": 0})

    def test_tope_de_filas_con_el_total(self):
        self.item.set_scene(escena(extra=BUSCAR_TOPE + 30))
        r = self.item.buscar("modulo")
        self.assertEqual(len(r["filas"]), BUSCAR_TOPE)
        self.assertEqual(r["total"], BUSCAR_TOPE + 30)

    def test_cambiar_de_escena_avisa_y_suelta_la_vista_guardada(self):
        self.item.set_scene(escena())
        avisos = []
        self.item.escenaCambiada.connect(lambda: avisos.append(1))
        self.item.guardarVista()
        self.item.set_scene(escena())
        self.assertEqual(avisos, [1])
        self.assertIsNone(self.item._vista_guardada)

    def test_volar_a_lo_que_no_existe_no_hace_nada(self):
        self.item.set_scene(escena())
        antes = (self.item._zoom, self.item._pan)
        self.item.volarA("no/existe.py")
        self.assertEqual((self.item._zoom, self.item._pan), antes)


class Vuelo(unittest.TestCase):
    def test_sale_de_origen_y_llega_al_destino(self):
        punto, largo = camino_de_vuelo((0.0, 0.0), 600.0, (5000.0, 3000.0), 400.0)
        self.assertGreater(largo, 0.0)
        for t, esperado in ((0.0, (0.0, 0.0, 600.0)), (1.0, (5000.0, 3000.0, 400.0))):
            for a, b in zip(punto(t), esperado):
                self.assertAlmostEqual(a, b, delta=1e-6 * max(1.0, abs(b)))

    def test_lejos_se_aleja_para_ver_los_dos_extremos(self):
        punto, _ = camino_de_vuelo((0.0, 0.0), 600.0, (5000.0, 3000.0), 600.0)
        mayor = max(punto(i / 50)[2] for i in range(51))
        self.assertGreater(mayor, math.dist((0.0, 0.0), (5000.0, 3000.0)) * 0.9)

    def test_sin_moverse_solo_cambia_el_zoom(self):
        punto, largo = camino_de_vuelo((10.0, 10.0), 600.0, (10.0, 10.0), 300.0)
        self.assertAlmostEqual(largo, math.log(2.0) / math.sqrt(2.0))
        self.assertEqual(punto(0.5)[:2], (10.0, 10.0))
        self.assertAlmostEqual(punto(1.0)[2], 300.0)


if __name__ == "__main__":
    unittest.main()
