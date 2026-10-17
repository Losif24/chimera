"""
test_render_flujo.py — el DIAGRAMA DE FLUJO y la ESTRUCTURA, medidos sin abrir la ventana.

El flujo se prueba con pasos y llamadas hechos a mano con las clases del núcleo: lo que se mira
aquí es el dibujo (orden, calles, flechas, rótulos), que nada sin confirmar salga en la imagen ni
en el informe, y que la copia para pegar se lea; cómo se saca del código lo prueba `test_flujo`.
"""
from __future__ import annotations

import os
import unittest
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QGuiApplication  # noqa: E402

from chimera.core.analysis import flujo as F  # noqa: E402
from chimera.render import ColorScheme  # noqa: E402
from chimera.render.estructura import estructura  # noqa: E402
from chimera.render.flujo import (ALFA_CAMINO, ALFA_CORRIENTE, ESTILOS, FASE_GAP,  # noqa: E402
                                  MARCA_CORRIENTE, ROW, STEP_H, TIPO_COLOR, diagrama_flujo,
                                  libreria_de, librerias, pendientes)
from chimera.render.painter import (CLIPBOARD_BUDGET, CLIPBOARD_MAX_SIDE, PEGAR_ESCALA,  # noqa: E402
                                    PEGAR_MARGEN, imagen_para_pegar, svg_para_pegar)
from chimera.render.theme import THEME  # noqa: E402
from chimera.report import reports  # noqa: E402
from chimera.report import as_text  # noqa: E402
from chimera.render.layout import LAYOUTS, RESPONSIVE
from chimera.render.scene import NodeShape

from .test_layout_labels import _sin_solapes, _sin_solapes_entre_titulos  # noqa: E402
from .util import ProyectoTemporal  # noqa: E402

_app = QGuiApplication.instance() or QGuiApplication([])


def Paso(id: str, archivo: str, simbolo: str, linea: int, linea_fin: int, tipo: str) -> F.Paso:
    return F.Paso(id, archivo, simbolo, linea, linea_fin, tipo, prueba="")


def Llamada(origen: str, destino: str, archivo: str, linea: int, clase: str = "llamada",
            literal: str = "", resuelta: bool = True) -> F.Llamada:
    return F.Llamada(origen, destino, archivo, linea, clase, literal, resuelta)


def Flujo(entrada: F.Paso, pasos: list, llamadas: list, orden: list, archivos: list,
          sin_resolver: list, recortado: bool = False) -> F.Flujo:
    """El `Flujo` del núcleo tal cual: la entrada es un `Paso` y los pasos van por id."""
    return F.Flujo(entrada, {p.id: p for p in pasos}, tuple(llamadas), tuple(orden),
                   tuple(archivos), tuple(sin_resolver), recortado)


ARCHIVOS = {
    "lanzador.py": "from app import main\nmain.App().run()\n",
    "app/__init__.py": "",
    "app/main.py": "class App:\n    def run(self):\n        pass\n",
    "app/ui/ventana.py": "class Ventana:\n    def mostrar(self):\n        pass\n",
    "app/core/motor.py": "class Motor:\n    def calcular(self):\n        pass\n",
    "app/core/datos.py": "def guardar():\n    pass\n",
}


def _paso(archivo: str, simbolo: str, linea: int, tipo: str = "metodo") -> Paso:
    return Paso(f"{archivo}::{simbolo}", archivo, simbolo, linea, linea + 6, tipo)


def _flujo_corto() -> Flujo:
    e = _paso("lanzador.py", "main", 3, "entrada")
    a = _paso("app/main.py", "App.run", 10)
    b = _paso("app/ui/ventana.py", "Ventana.mostrar", 5, "qml")
    c = _paso("app/core/motor.py", "Motor.calcular", 20)
    d = _paso("app/core/datos.py", "guardar", 8, "datos")
    f = _paso("app/ui/ventana.py", "Ventana.on_click", 30, "senal")
    g = _paso("app/main.py", "App.cerrar", 40, "proceso")
    pasos = [g, f, d, c, b, a, e]                   # desordenados: manda `orden`
    llamadas = [
        Llamada(e.id, a.id, "lanzador.py", 4),
        Llamada(a.id, b.id, "app/main.py", 11, "qml_bridge"),
        Llamada(b.id, c.id, "app/ui/ventana.py", 6, "senal_slot"),
        Llamada(c.id, d.id, "app/core/motor.py", 21, "datos"),
        Llamada(a.id, f.id, "app/main.py", 12, "ipc"),
        Llamada(f.id, c.id, "app/ui/ventana.py", 31, "senal_slot", resuelta=False),
        Llamada(a.id, g.id, "app/main.py", 13, "proceso"),
        Llamada(c.id, a.id, "app/core/motor.py", 22),           # vuelve hacia arriba
        Llamada(e.id, c.id, "lanzador.py", 1, "import"),
    ]
    sin_resolver = [
        Llamada(c.id, "?plugin.cargar", "app/core/motor.py", 25, literal="plugin.cargar()", resuelta=False),
        Llamada("", "?cursor.execute", "app/core/datos.py", 9, literal="cursor.execute(sql)",
                resuelta=False),
    ]
    orden = [e.id, a.id, b.id, c.id, d.id, f.id, g.id]
    return Flujo(e, pasos, llamadas, orden,
                 ["lanzador.py", "app/main.py", "app/ui/ventana.py", "app/core/motor.py",
                  "app/core/datos.py"], sin_resolver)


def _con_externas(flujo: F.Flujo) -> SimpleNamespace:
    """El contrato nuevo del núcleo (`Flujo.externas`, `Llamada.motivo`) sin depender de que ya esté:
    la salida lo lee con getattr, así que un objeto con esos campos basta."""
    ext = [SimpleNamespace(origen=flujo.orden[1], destino="?requests.get", archivo="app/main.py",
                           linea=14, clase="llamada", literal="requests.get(url)", resuelta=False,
                           motivo=""),
           SimpleNamespace(origen=flujo.orden[1], destino="?requests.post", archivo="app/main.py",
                           linea=15, clase="llamada", literal="requests.post(url)", resuelta=False,
                           motivo=""),
           SimpleNamespace(origen=flujo.orden[3], destino="?np.zeros", archivo="app/core/motor.py",
                           linea=23, clase="llamada", literal="np.zeros(3)", resuelta=False,
                           motivo="externa: numpy")]
    sin = [SimpleNamespace(**{c: getattr(l, c) for c in ("origen", "destino", "archivo", "linea", "clase",
                                                          "literal", "resuelta")},
                           motivo="el nombre se decide al ejecutar") for l in flujo.sin_resolver]
    campos = {c: getattr(flujo, c) for c in ("entrada", "pasos", "llamadas", "orden", "archivos",
                                             "recortado")}
    return SimpleNamespace(**campos, sin_resolver=tuple(sin) + tuple(ext[:1]), externas=tuple(ext))


def _textos(scene) -> str:
    """Todo lo escrito en una escena: nodos, pies, rótulos y marcos."""
    partes = [n.label for n in scene.nodes] + [n.pie or "" for n in scene.nodes]
    partes += [n.detail or "" for n in scene.nodes] + [lb.text for lb in scene.labels]
    partes += [f.label or "" for f in scene.frames]
    return "\n".join(partes)


def _flujo_largo(n: int = 40) -> Flujo:
    """Muchos pasos repartidos en todos los archivos, con saltos de ida y vuelta entre calles."""
    archivos = [a for a in ARCHIVOS if a.endswith(".py") and a != "app/__init__.py"]
    pasos = [_paso(archivos[i % len(archivos)], f"paso_con_nombre_largo_{i}", 10 * i + 1,
                   "entrada" if i == 0 else "funcion") for i in range(n)]
    llamadas = []
    for i in range(1, n):
        clase = F.CLASES[i % len(F.CLASES)]
        llamadas.append(Llamada(pasos[i // 2].id, pasos[i].id, pasos[i // 2].archivo, 10 * i, clase))
        if i % 7 == 0:
            llamadas.append(Llamada(pasos[i].id, pasos[i - 5].id, pasos[i].archivo, 10 * i + 2,
                                    resuelta=False))
    return Flujo(pasos[0], pasos, llamadas, [p.id for p in pasos], archivos, [], recortado=True)


def _cruces(scene) -> list[str]:
    """Tramos de flecha que atraviesan una tarjeta que no es ni su origen ni su destino."""
    malos = []
    for link in scene.links:
        x0, y0, x1, y1 = link.points[0], link.points[1], link.points[6], link.points[7]
        for node in scene.nodes:
            if node.path in (link.src, link.dst):
                continue
            izq, der = node.left + 1, node.left + node.width - 1
            arr, aba = node.top + 1, node.top + node.height - 1
            if (max(x0, x1) >= izq and min(x0, x1) <= der
                    and max(y0, y1) >= arr and min(y0, y1) <= aba):
                malos.append(f"{link.src} → {link.dst} cruza «{node.label}»")
    return malos


def _solapes_tarjetas(scene) -> list[str]:
    malos = []
    nodos = scene.nodes
    for i, a in enumerate(nodos):
        for b in nodos[i + 1:]:
            if (a.left < b.left + b.width and b.left < a.left + a.width
                    and a.top < b.top + b.height and b.top < a.top + a.height):
                malos.append(f"«{a.label}» pisa «{b.label}»")
    return malos


class DiagramaDeFlujo(ProyectoTemporal):
    archivos = ARCHIVOS

    def setUp(self) -> None:
        self.esquema = ColorScheme(self.vista, True)
        self.flujo = _flujo_corto()

    def test_registrado_en_las_vistas(self):
        for modo in ("flujo", "estructura"):
            self.assertIn(modo, LAYOUTS)
            self.assertIn(modo, RESPONSIVE)

    def test_los_pasos_van_de_arriba_abajo_en_el_orden_del_flujo(self):
        scene = diagrama_flujo(self.vista, self.esquema, flujo=self.flujo)
        pasos = set(self.flujo.pasos)
        de_arriba_abajo = [n.path for n in sorted(scene.nodes, key=lambda n: n.y) if n.path in pasos]
        self.assertEqual(de_arriba_abajo, list(self.flujo.orden))
        self.assertEqual(scene.nodes[0].path, self.flujo.entrada.id, "la entrada no va arriba")

    def test_cada_paso_dice_su_archivo_y_linea(self):
        scene = diagrama_flujo(self.vista, self.esquema, flujo=self.flujo)
        for n, clave in enumerate(self.flujo.orden, start=1):
            paso = self.flujo.pasos[clave]
            nodo = scene.node(paso.id)
            self.assertIsNotNone(nodo, paso.id)
            self.assertEqual(nodo.detail, f"#{n} · {paso.archivo}:{paso.linea}")
            self.assertEqual(nodo.pie, f"{paso.archivo}:{paso.linea}")
            self.assertEqual(nodo.label, paso.simbolo)

    def test_tarjeta_con_nombre_en_negrita_y_la_raya_de_su_tipo(self):
        """Tarjeta de bloque (nombre en negrita, detalle debajo) con la raya del color de su tipo;
        las funciones corrientes, en gris."""
        scene = diagrama_flujo(self.vista, self.esquema, flujo=self.flujo)
        for paso in self.flujo.pasos.values():
            nodo = scene.node(paso.id)
            self.assertIs(nodo.shape, NodeShape.MODULE)
            self.assertFalse(nodo.path.endswith("/"), "un paso no es una carpeta en la que entrar")
            esperado = TIPO_COLOR.get(paso.tipo, MARCA_CORRIENTE)
            self.assertEqual(nodo.reparto, ((esperado, 1.0),), paso.id)

    def test_el_camino_desde_la_entrada_va_intenso_y_lo_demas_tenue(self):
        scene = diagrama_flujo(self.vista, self.esquema, flujo=self.flujo)
        e, a, _, c = self.flujo.orden[:4]

        def alfas(src, dst):
            return {l.alfa for l in scene.links if (l.src, l.dst) == (src, dst)}

        self.assertEqual(alfas(e, a), {ALFA_CAMINO})
        # Motor.calcular vuelve a App.run, que ya salió: llamada corriente, de fondo.
        self.assertEqual(alfas(c, a), {ALFA_CORRIENTE})
        # Al motor se llega por la señal de la ventana; el import de la entrada es otra forma de llegar.
        self.assertEqual(alfas(e, c), {ALFA_CORRIENTE})

    def test_fases_por_las_ramas_del_recorrido(self):
        """Tras el arranque (la entrada y App.run), cada rama es una fase; las de un paso, juntas."""
        scene = diagrama_flujo(self.vista, self.esquema, flujo=self.flujo)
        rotulos = [lb.text for lb in scene.labels]
        for texto in ("Arranque", "Ventana.mostrar", "Ventana.on_click y 1 más",
                      "Fase 1 · 2 pasos", "Fase 2 · 3 pasos", "Fase 3 · 2 pasos"):
            self.assertIn(texto, rotulos)
        # Entre dos fases, un hueco de más; dentro de una, filas seguidas.
        o = self.flujo.orden
        self.assertAlmostEqual(scene.node(o[2]).y - scene.node(o[1]).y, ROW + FASE_GAP)
        self.assertAlmostEqual(scene.node(o[3]).y - scene.node(o[2]).y, ROW)

    def test_un_recorrido_sin_ramas_no_se_parte(self):
        pasos = [_paso("app/main.py", f"paso_{i}", 10 * i + 1, "entrada" if i == 0 else "funcion")
                 for i in range(8)]
        llamadas = [Llamada(pasos[i].id, pasos[i + 1].id, "app/main.py", 10 * i + 2) for i in range(7)]
        flujo = Flujo(pasos[0], pasos, llamadas, [p.id for p in pasos], ["app/main.py"], [])
        scene = diagrama_flujo(self.vista, self.esquema, flujo=flujo)
        self.assertFalse([lb for lb in scene.labels if lb.text.startswith("Fase ")])
        self.assertEqual(scene.node(pasos[1].id).y - scene.node(pasos[0].id).y, ROW)

    def test_una_calle_por_archivo_y_cada_paso_en_la_suya(self):
        scene = diagrama_flujo(self.vista, self.esquema, flujo=self.flujo)
        calles = {f.label: f for f in scene.frames}
        for archivo in self.flujo.archivos:
            self.assertIn(archivo, calles, f"falta la calle de {archivo}")
        for paso in self.flujo.pasos.values():
            nodo, calle = scene.node(paso.id), calles[paso.archivo]
            self.assertTrue(calle.x <= nodo.left and nodo.left + nodo.width <= calle.x + calle.width)
        self.assertNotIn("Sin confirmar", calles)

    def test_nada_sin_confirmar_en_el_dibujo(self):
        """Ni calle «Sin confirmar», ni tarjetas fantasma, ni flechas a trazos, ni el rótulo."""
        for flujo in (self.flujo, _con_externas(self.flujo), _flujo_largo()):
            scene = diagrama_flujo(self.vista, self.esquema, flujo=flujo)
            pasos = set(flujo.pasos)
            self.assertEqual({n.path for n in scene.nodes}, pasos)
            self.assertFalse([l for l in scene.links if l.probable])
            self.assertTrue(all(l.dst in pasos for l in scene.links if l.src))
            texto = _textos(scene).lower()
            for prohibido in ("sin confirmar", "plugin.cargar", "cursor.execute", "?"):
                self.assertNotIn(prohibido, texto)
        # La señal no demostrada de Ventana.on_click a Motor.calcular tampoco es una flecha.
        scene = diagrama_flujo(self.vista, self.esquema, flujo=self.flujo)
        self.assertFalse([l for l in scene.links if (l.src, l.dst) == (self.flujo.orden[5], self.flujo.orden[3])])

    def test_pendientes_aparte_con_su_motivo(self):
        flujo = _con_externas(self.flujo)
        fuera = pendientes(flujo)
        literales = {getattr(l, "literal", "") for l in fuera}
        self.assertIn("plugin.cargar()", literales)
        self.assertIn("cursor.execute(sql)", literales)
        # La llamada del recorrido no demostrada también es pendiente; las de fuera, no.
        self.assertTrue(any(getattr(l, "destino", "") == self.flujo.orden[3] for l in fuera))
        self.assertFalse(any("requests" in getattr(l, "destino", "") for l in fuera))
        self.assertIn("el nombre se decide al ejecutar", {getattr(l, "motivo", "") for l in fuera})
        # Con el núcleo de antes (sin `externas` ni `motivo`) funciona igual.
        self.assertEqual(len(pendientes(self.flujo)), 3)

    def test_externas_resumidas_por_libreria_y_no_como_pasos(self):
        flujo = _con_externas(self.flujo)
        self.assertEqual(librerias(flujo), [("requests", 2), ("numpy", 1)])
        self.assertEqual(libreria_de(SimpleNamespace(destino="?std::vector::push_back")), "std")
        scene = diagrama_flujo(self.vista, self.esquema, flujo=flujo)
        self.assertEqual(len(scene.nodes), len(flujo.pasos))
        rotulos = [lb.text for lb in scene.labels]
        self.assertIn("Librerías de fuera que usa", rotulos)
        self.assertIn("requests · 2 llamadas", rotulos)
        self.assertIn("numpy · 1 llamada", rotulos)
        self.assertEqual(_sin_solapes(scene), [])

    def test_cada_clase_de_flecha_con_su_estilo(self):
        scene = diagrama_flujo(self.vista, self.esquema, flujo=self.flujo)
        estilos = {(l.color, l.width, l.patron) for l in scene.links if l.src and not l.probable}
        for clase in ("llamada", "import", "proceso", "ipc", "senal", "qml", "datos"):
            color, grosor, patron, _ = ESTILOS[clase]
            self.assertIn((color, grosor, patron), estilos, f"no hay flecha de la clase {clase}")
        self.assertEqual(len({(c, g, p) for c, g, p, _ in ESTILOS.values()}), len(ESTILOS))

    def test_cada_flecha_lleva_una_sola_punta(self):
        scene = diagrama_flujo(self.vista, self.esquema, flujo=self.flujo)
        puntas: dict[tuple[str, str], int] = {}
        for link in scene.links:
            if link.src:
                puntas[(link.src, link.dst)] = puntas.get((link.src, link.dst), 0) + link.arrow
        self.assertTrue(puntas)
        self.assertTrue(all(n >= 1 for n in puntas.values()), puntas)

    def test_sin_solapes_al_tamano_mas_grande(self):
        for flujo, medida in ((self.flujo, None), (_flujo_largo(), None), (_flujo_largo(), (1600.0, 900.0))):
            scene = diagrama_flujo(self.vista, self.esquema, medida, flujo=flujo)
            self.assertEqual(_solapes_tarjetas(scene), [])
            self.assertEqual(_sin_solapes(scene), [])
            self.assertEqual(_sin_solapes_entre_titulos(scene), [])

    def test_ninguna_flecha_atraviesa_una_tarjeta(self):
        for flujo in (self.flujo, _flujo_largo()):
            scene = diagrama_flujo(self.vista, self.esquema, flujo=flujo)
            self.assertEqual(_cruces(scene), [])

    def test_filas_de_una_tarjeta(self):
        scene = diagrama_flujo(self.vista, self.esquema, flujo=_flujo_largo())
        filas = [round(n.y / STEP_H, 3) for n in scene.nodes]
        self.assertEqual(len(filas), len(set(filas)))

    def test_sin_flujo_o_si_el_nucleo_falla_lo_dice_y_no_rompe(self):
        class SinFlujo:
            name = "prueba"

        class Falla:
            def flujo(self, entrada, profundidad):
                raise ValueError("no hay entrada")

        for vista in (SinFlujo(), Falla()):
            scene = diagrama_flujo(vista, self.esquema)
            self.assertEqual(scene.nodes, [])
            self.assertTrue(scene.labels)

    def test_con_el_flujo_real_del_nucleo(self):
        """De punta a punta: el núcleo lee el proyecto de prueba y el dibujo sale sin solapes."""
        flujo = self.vista.flujo("lanzador.py", 8)
        scene = diagrama_flujo(self.vista, self.esquema, (1600.0, 900.0), flujo=flujo)
        self.assertTrue(flujo.pasos)
        self.assertEqual(sorted(n.y for n in scene.nodes)[0], scene.node(flujo.orden[0]).y)
        for clave in flujo.orden:
            self.assertIsNotNone(scene.node(clave), clave)
        self.assertEqual(_solapes_tarjetas(scene), [])
        self.assertEqual(_sin_solapes(scene), [])
        self.assertEqual(_sin_solapes_entre_titulos(scene), [])
        self.assertEqual(_cruces(scene), [])

    def test_usa_el_flujo_de_la_vista_si_no_le_llega(self):
        pedido = []

        class Vista:
            def __getattr__(_, nombre):
                return getattr(self.vista, nombre)

            def flujo(_, entrada, profundidad):
                pedido.append((entrada, profundidad))
                return self.flujo

        scene = diagrama_flujo(Vista(), self.esquema, None, "lanzador.py::main", 3)
        self.assertEqual(pedido, [("lanzador.py::main", 3)])
        self.assertIsNotNone(scene.node(self.flujo.entrada.id))


class InformeDelRecorrido(ProyectoTemporal):
    archivos = ARCHIVOS

    def test_el_informe_no_lleva_nada_sin_confirmar(self):
        flujo = _con_externas(_flujo_corto())
        texto = as_text(reports.recorrido_report(flujo, "prueba"))
        for paso in flujo.pasos.values():
            self.assertIn(f"{paso.archivo}:{paso.linea}", texto)
        self.assertIn("requests", texto)
        for prohibido in ("plugin.cargar", "cursor.execute", "?"):
            self.assertNotIn(prohibido, texto)
        self.assertNotIn("Sin confirmar", texto)


class PanelDelFlujo(unittest.TestCase):
    """Lo que el panel enseña aparte: cada pendiente con su motivo y lo de fuera por librería."""

    def test_pendiente_con_su_motivo(self):
        from chimera.ui.bridge import _sin_confirmar_qml
        flujo = _con_externas(_flujo_corto())
        fila = _sin_confirmar_qml(flujo.sin_resolver[0])
        self.assertEqual(fila["texto"], "plugin.cargar()")
        self.assertEqual(fila["motivo"], "el nombre se decide al ejecutar")
        self.assertEqual((fila["archivo"], fila["linea"]), ("app/core/motor.py", 25))
        # Una `Llamada` del núcleo de antes, sin `motivo`: motivo vacío, sin romper.
        self.assertEqual(_sin_confirmar_qml(_flujo_corto().sin_resolver[0])["motivo"], "")

    def test_externas_por_libreria(self):
        from chimera.ui.bridge import _librerias_qml
        filas = _librerias_qml(_con_externas(_flujo_corto()))
        self.assertEqual([(f["libreria"], f["llamadas"]) for f in filas], [("requests", 2), ("numpy", 1)])
        self.assertEqual((filas[0]["archivo"], filas[0]["linea"]), ("app/main.py", 14))
        self.assertEqual(_librerias_qml(_flujo_corto()), [])


class CopiarParaPegar(ProyectoTemporal):
    """La imagen que se copia: nítida, recortada a lo dibujado, con márgenes iguales y sin pasarse."""
    archivos = ARCHIVOS

    def setUp(self) -> None:
        self.esquema = ColorScheme(self.vista, True)

    def _bordes(self, imagen) -> tuple[int, int, int, int]:
        """El aire de cada lado: píxeles de fondo hasta lo primero pintado."""
        import numpy as np
        filas = np.frombuffer(imagen.constBits(), dtype=np.uint32,
                              count=imagen.bytesPerLine() // 4 * imagen.height()).reshape(imagen.height(), -1)
        filas = filas[:, :imagen.width()]
        fondo = filas[0, 0]
        ys = np.flatnonzero((filas != fondo).any(axis=1))
        xs = np.flatnonzero((filas != fondo).any(axis=0))
        return (int(xs[0]), int(ys[0]), imagen.width() - 1 - int(xs[-1]), imagen.height() - 1 - int(ys[-1]))

    def test_un_flujo_corto_sale_a_2x_con_margenes_iguales(self):
        for scene in (diagrama_flujo(self.vista, self.esquema, flujo=_flujo_corto()),
                      estructura(self.vista, self.esquema)):
            copia = imagen_para_pegar(scene)
            self.assertFalse(copia.imagen.isNull())
            self.assertEqual(copia.escala, PEGAR_ESCALA)
            self.assertTrue(copia.legible)
            self.assertEqual(self._bordes(copia.imagen), (PEGAR_MARGEN,) * 4)
            self.assertAlmostEqual(copia.imagen.dotsPerMeterX() * 0.0254, 96 * PEGAR_ESCALA, delta=1)
            # Recortada a lo pintado: nunca más grande que la escena entera a esa escala.
            _, _, ancho, alto = scene.bounds()
            self.assertLessEqual(copia.imagen.width(), ancho * PEGAR_ESCALA + 2 * PEGAR_MARGEN + 2)
            self.assertLessEqual(copia.imagen.height(), alto * PEGAR_ESCALA + 2 * PEGAR_MARGEN + 2)

    def test_uno_enorme_no_se_pasa_y_dice_que_no_se_lee(self):
        scene = diagrama_flujo(self.vista, self.esquema, flujo=_flujo_largo(900))
        copia = imagen_para_pegar(scene)
        self.assertLessEqual(copia.imagen.width() * copia.imagen.height(), CLIPBOARD_BUDGET)
        self.assertLessEqual(max(copia.imagen.width(), copia.imagen.height()), CLIPBOARD_MAX_SIDE)
        self.assertFalse(copia.legible)

    def test_la_parte_visible_se_lee_aunque_la_entera_no(self):
        scene = diagrama_flujo(self.vista, self.esquema, flujo=_flujo_largo(900))
        x, y, _, _ = scene.bounds()
        visible = (x, y, x + 1600.0, y + 900.0)
        copia = imagen_para_pegar(scene, visible)
        self.assertTrue(copia.legible)
        self.assertEqual(copia.escala, PEGAR_ESCALA)
        self.assertLessEqual(copia.imagen.width(), 1600 * PEGAR_ESCALA + 2 * PEGAR_MARGEN + 2)
        self.assertLessEqual(copia.imagen.height(), 900 * PEGAR_ESCALA + 2 * PEGAR_MARGEN + 2)

    def test_svg_para_el_portapapeles(self):
        flujo = _con_externas(_flujo_corto())
        svg = svg_para_pegar(diagrama_flujo(self.vista, self.esquema, flujo=flujo), titulo="prueba")
        self.assertTrue(svg.startswith(b"<?xml"))
        self.assertIn(b"<svg", svg)
        self.assertNotIn("plugin.cargar".encode(), svg)
        self.assertIn(THEME.palette.canvas.lower().encode(), svg.lower())


class Estructura(ProyectoTemporal):
    archivos = {**ARCHIVOS,
                **{f"app/ui/widgets/w{i}.py": "x = 1\n" * (i + 1) for i in range(30)},
                "README.md": "# prueba\n"}

    def setUp(self) -> None:
        self.esquema = ColorScheme(self.vista, True)

    def test_cada_archivo_es_su_ruta_relativa(self):
        scene = estructura(self.vista, self.esquema)
        archivos = {n.path for n in scene.nodes if n.shape is NodeShape.CARD}
        self.assertEqual(archivos, {f.path for f in self.vista.files})

    def test_carpetas_con_archivos_y_lineas(self):
        scene = estructura(self.vista, self.esquema)
        # La ruta de carpeta es la de `FileRow.folder` (la del índice), terminada en «/».
        widgets = self.vista.by_path["app/ui/widgets/w0.py"].folder
        carpeta = scene.node(widgets + "/")
        self.assertIsNotNone(carpeta)
        self.assertEqual(carpeta.shape, NodeShape.MODULE)
        self.assertIn("30 archivos", carpeta.detail)
        self.assertIn("líneas", carpeta.detail)
        self.assertTrue(carpeta.reparto)
        # Las hijas, a la derecha de su madre.
        self.assertGreater(carpeta.x, scene.node(widgets.rsplit("/", 1)[0] + "/").x)

    def test_lenguaje_en_cada_archivo(self):
        scene = estructura(self.vista, self.esquema)
        self.assertEqual(scene.node("app/main.py").lang, self.vista.by_path["app/main.py"].lang)

    def test_sin_solapes_al_tamano_mas_grande(self):
        for medida in (None, (1600.0, 900.0), (700.0, 1200.0)):
            scene = estructura(self.vista, self.esquema, medida)
            self.assertEqual(_solapes_tarjetas(scene), [])
            self.assertEqual(_sin_solapes(scene), [])
            # En el lienzo la cabecera va a tamaño de pantalla: el pintor la coloca sin pisarse
            # (la descarta si no cabe), así que su tamaño de escena no dice nada.
            scene.labels = [l for l in scene.labels if not l.pantalla]
            self.assertEqual(_sin_solapes_entre_titulos(scene), [])


class Iconos(unittest.TestCase):
    def test_flujo_y_arbol(self):
        from chimera.render import icons
        self.assertIn("flujo", icons.names())
        self.assertIn("arbol", icons.names())


if __name__ == "__main__":
    unittest.main()
