"""
test_lienzo.py — el grafo se pinta por capas y guarda el fondo.

Lo que se comprueba no es cómo queda —eso es mirar— sino que la caché
decide bien CUÁNDO rasterizar: pasear el ratón y arrastrar dentro del
margen tienen que salir de la imagen ya hecha, y cambiar de escena, de
zoom o de ancla tienen que rehacerla.  Ahí es donde estaba la lentitud.
"""
from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF                          # noqa: E402
from PySide6.QtGui import QGuiApplication, QImage, QPainter  # noqa: E402

from chimera.render.painter import (CLIPBOARD_BUDGET, CLIPBOARD_MAX_SIDE, MIN_LABEL_PX,  # noqa: E402
                                    TITLE_MIN_PX, ScenePainter, render_to_image)
from chimera.render.scene import Emphasis, Label, Link, Node, NodeShape, Scene  # noqa: E402
from chimera.render.theme import THEME                      # noqa: E402

_app = QGuiApplication.instance() or QGuiApplication([])

from chimera.ui.graphitem import GraphItem                  # noqa: E402


#: Cuatro nodos en cuadro, encadenados f0→f1→f2→f3.  En cuadro y no en fila
#: para que quepan los cuatro en el lienzo de la prueba: uno que se saliera
#: contaría igual en las dos capas y la comparación no diría nada.
_SITIOS = ((-120.0, -60.0), (120.0, -60.0), (-120.0, 60.0), (120.0, 60.0))


def escena() -> Scene:
    scene = Scene(mode="prueba")
    for i, (x, y) in enumerate(_SITIOS):
        scene.add_node(Node(path=f"f{i}.py", label=f"f{i}.py", x=x, y=y,
                            color="#4C9AFF", width=100.0, height=28.0))
    for i in range(3):
        (x0, y0), (x1, y1) = _SITIOS[i], _SITIOS[i + 1]
        scene.add_link(Link(src=f"f{i}.py", dst=f"f{i+1}.py",
                            points=(x0, y0, x0 + 40, y0 + 20,
                                    x1 - 40, y1 - 20, x1, y1),
                            color="#4C9AFF", arrow=True))
    return scene.index()


class Capas(unittest.TestCase):
    """Fondo y capa encendida, en el pintor."""

    def setUp(self):
        self.scene = escena()
        self.painter = ScenePainter()
        self.image = QImage(400, 300, QImage.Format_ARGB32_Premultiplied)

    def pintar(self, **kwargs) -> int:
        """Pinta y devuelve cuántos píxeles han quedado escritos."""
        self.image.fill(0)
        p = QPainter(self.image)
        try:
            p.translate(200, 150)
            self.painter.paint(p, self.scene, 1.0, **kwargs)
        finally:
            p.end()
        return sum(1 for y in range(0, 300, 2) for x in range(0, 400, 2)
                   if self.image.pixel(x, y) >> 24)

    def test_sin_foco_la_capa_encendida_esta_vacia(self):
        self.scene.clear_emphasis()
        self.assertEqual(self.pintar(only_live=True), 0)

    def test_con_foco_la_capa_encendida_pinta_algo_pero_no_todo(self):
        self.scene.spotlight("f1.py")
        encendido = self.pintar(only_live=True)
        entero = self.pintar()
        self.assertGreater(encendido, 0)
        self.assertLess(encendido, entero)

    def test_el_recorte_deja_fuera_lo_que_no_se_ve(self):
        """Un recorte lejos de la escena no puede pintar nada."""
        self.scene.clear_emphasis()
        self.assertGreater(self.pintar(), 0)
        self.assertEqual(self.pintar(clip=(9e5, 9e5, 1e6, 1e6)), 0)

    def test_las_dos_mitades_suman_el_dibujo_entero(self):
        """`abajo` y `arriba` reparten el dibujo: ninguna lo tiene todo."""
        self.scene.clear_emphasis()
        entero = self.pintar()
        abajo = self.pintar(part="abajo")
        arriba = self.pintar(part="arriba")
        self.assertGreater(abajo, 0)
        self.assertGreater(arriba, 0)
        self.assertLess(abajo, entero)
        self.assertLess(arriba, entero)

    def test_apagado_a_la_fuerza_no_deja_nada_encendido(self):
        """El fondo se guarda apagado aunque la escena tenga foco: si no,
        pasear el ratón obligaría a rehacerlo en cada nodo."""
        self.scene.spotlight("f1.py")
        self.image.fill(0)
        p = QPainter(self.image)
        try:
            p.translate(200, 150)
            self.painter.paint(p, self.scene, 1.0, force=Emphasis.MUTED)
        finally:
            p.end()
        # Con todo apagado no puede aparecer el color del foco (hoy, blanco).
        vivos = {THEME.palette.accent.lower(), "#4ade9b"}
        pintados = {f"#{self.image.pixel(x, y) & 0xFFFFFF:06x}"
                    for y in range(0, 300, 2) for x in range(0, 400, 2)}
        self.assertFalse(pintados & vivos)


class Titulos(unittest.TestCase):
    """Un título no pierde letra por arriba o por abajo al crecer con el zoom.

    `drawText(QRectF, ...)` recorta lo que no cabe en el rect: con un alto
    fijo, una letra crecida por el suelo de legibilidad (`MIN_LABEL_PX /
    zoom`, hasta `MAX_LABEL_PX`) salía con los trazos de arriba y de abajo
    cortados. El alto del rect tiene que crecer con la letra."""

    def setUp(self):
        self.painter = ScenePainter()
        self.image = QImage(300, 300, QImage.Format_ARGB32_Premultiplied)

    def _altura_de_tinta(self, zoom: float) -> int:
        self.image.fill(0)
        p = QPainter(self.image)
        try:
            p.translate(150, 150)
            label = Label(text="ANALYSIS/MICRO", x=0.0, y=0.0,
                         color="#FFFFFF", size=11, bold=True,
                         align="center", max_width=280.0)
            self.painter._label(p, label, zoom)
        finally:
            p.end()
        filas = [y for y in range(300) if any(
            self.image.pixelColor(x, y).lightness() > 50
            for x in range(300))]
        return (max(filas) - min(filas) + 1) if filas else 0

    def test_al_crecer_por_el_zoom_la_letra_no_queda_recortada(self):
        """A `MAX_LABEL_PX` (26) la letra mide de verdad unos 21 de tinta.
        El rect viejo —16 fijos, sin importar el tamaño— la dejaba en 16
        como mucho: recortada por arriba y por abajo. Un techo bajo eso
        (17) sólo se explica si el recorte volvió."""
        lejos = self._altura_de_tinta(MIN_LABEL_PX / 26.0)   # empuja a MAX_LABEL_PX
        self.assertGreater(lejos, 17)


class Cache(unittest.TestCase):
    """Cuándo se rehace la imagen de fondo, que es de lo que iba todo."""

    def setUp(self):
        self.item = GraphItem()
        self.item.setWidth(600)
        self.item.setHeight(400)
        self.item.set_scene(escena())
        # Aquí se mira CUÁNDO se rehace el fondo, no dónde. Si un rasterizado tarda más
        # de FONDO_HILO_MS (el primero en frío, o el equipo cargado), los siguientes se
        # piden al hilo y `_build_base` no se entera: la prueba fallaba según el reloj.
        self.item._en_hilo = lambda: False
        self.image = QImage(600, 400, QImage.Format_ARGB32_Premultiplied)
        self.veces = 0
        original = self.item._build_base

        def contando(dimmed):
            self.veces += 1
            return original(dimmed)

        self.item._build_base = contando

    def pintar(self):
        p = QPainter(self.image)
        try:
            self.item.paint(p)
        finally:
            p.end()

    def test_el_primer_fotograma_rasteriza_y_el_segundo_no(self):
        self.pintar()
        self.assertEqual(self.veces, 1)
        self.pintar()
        self.assertEqual(self.veces, 1)

    def test_pasear_el_raton_no_rasteriza_de_nuevo(self):
        """Encender un nodo cambia la capa de encima, no el fondo."""
        self.item.select("f1.py")
        self.pintar()
        veces = self.veces
        for path in ("f2.py", "f3.py", "f0.py", "f2.py"):
            self.item.select(path)
            self.pintar()
        self.assertEqual(self.veces, veces)

    def test_arrastrar_dentro_del_margen_no_rasteriza_de_nuevo(self):
        self.pintar()
        veces = self.veces
        for paso in range(1, 12):
            self.item._apply_view(
                self.item._zoom,
                self.item._pan + QPointF(paso * 2.0, paso * 1.0))
            self.pintar()
        self.assertEqual(self.veces, veces)

    def test_cambiar_de_escena_si_rasteriza(self):
        self.pintar()
        veces = self.veces
        self.item.set_scene(escena())
        self.pintar()
        self.assertGreater(self.veces, veces)

    def test_cambiar_de_ancla_si_rasteriza(self):
        """El aro del ancla va dibujado dentro del fondo."""
        self.pintar()
        veces = self.veces
        self.item.set_anchor("f2.py")
        self.pintar()
        self.assertGreater(self.veces, veces)

    def test_el_zoom_no_rasteriza_en_cada_paso(self):
        """Una muesca de rueda NO puede costar un rasterizado.

        Era lo que pasaba, y era la lentitud que se notaba al acercar y
        alejar: el freno sólo miraba si se estaba arrastrando o si el
        temporizador de asentar corría, y con la rueda no pasaba ninguna de
        las dos, así que cada muesca rehacía el fondo entero —en un proyecto
        de trescientos archivos, doscientos milisegundos por muesca—.  Ahora
        cada paso estira el fondo que hay, que cuesta un par de
        milisegundos, y sólo se rehace de tanto en tanto.
        """
        self.pintar()
        veces = self.veces
        pasos = 12
        for _ in range(pasos):
            self.item.zoom_by(1.16)
            self.pintar()
        self.assertLess(self.veces - veces, pasos,
                        "se está rasterizando en cada paso de rueda")

    def test_al_soltar_la_rueda_si_rasteriza(self):
        """...y cuando la mano para, el fondo vuelve a quedar nítido.

        Parar el temporizador es lo mismo que dejarlo vencer: es la señal de
        «ya nadie está moviendo nada», y es cuando toca pagar el rasterizado.
        """
        self.pintar()
        veces = self.veces
        self.item.zoom_by(1.5)
        self.pintar()
        self.item._settle_timer.stop()
        self.pintar()
        self.assertGreater(self.veces, veces)

    def test_cambiar_el_zoom_de_golpe_si_rasteriza(self):
        """Un salto grande no se puede tapar estirando: pasado
        `MAX_STRETCH`, la imagen guardada ya no se parece a lo que toca."""
        self.pintar()
        veces = self.veces
        self.item.zoom_by(1.5)
        self.item._settle_timer.stop()
        self.pintar()
        self.assertGreater(self.veces, veces)


def rejilla_de_archivos(n: int = 36) -> Scene:
    """Seis por fila, apretadas como en un bloque de la rama; el primero conecta con todos."""
    scene = Scene(mode="prueba")
    for i in range(n):
        fila, col = divmod(i, 6)
        scene.add_node(Node(path=f"p/f{i:02d}.py", label=f"f{i:02d}.py", x=col * 180.0, y=fila * 40.0,
                            color="#4C9AFF", width=172.0, height=30.0))
    a = scene.node("p/f00.py")
    for i in range(1, n):
        b = scene.node(f"p/f{i:02d}.py")
        scene.add_link(Link(src=a.path, dst=b.path, points=(a.x, a.y, a.x, a.y, b.x, b.y, b.x, b.y),
                            color="#888888"))
    scene.labels.append(Label(text="PAQUETE", x=450.0, y=-400.0, color="#FFFFFF", size=12, bold=True,
                              align="center", max_width=1000.0, pantalla=True, prioridad=5.0))
    scene.hub = Node(path="main.py", label="main.py", x=450.0, y=-1500.0, color="#FFFFFF",
                     shape=NodeShape.HUB, radius=62.0)
    return scene.index()


class Rotulos(unittest.TestCase):
    """Los nombres se leen a cualquier zoom: dentro si caben, fuera y sin pisarse si no."""

    def setUp(self):
        self.painter = ScenePainter()
        self.scene = rejilla_de_archivos()

    def colocados(self, zoom: float, tipo: str, vivos: bool = False) -> list[tuple]:
        return [c for c in self.painter._colocar(self.scene, zoom, vivos) if c[0] == tipo]

    def test_de_cerca_los_nombres_van_dentro_de_la_tarjeta(self):
        self.assertEqual(self.colocados(1.0, "nombre"), [])
        self.assertIsNotNone(self.painter._dentro(self.scene.node("p/f00.py"), 1.0))

    def test_de_lejos_hay_nombres_y_ninguno_pisa_a_otro(self):
        nombres = self.colocados(0.08, "nombre")
        self.assertGreater(len(nombres), 1)
        self.assertLess(len(nombres), 36)
        cajas = [c[2] for c in nombres]
        for i, a in enumerate(cajas):
            for b in cajas[i + 1:]:
                self.assertFalse(a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3], (a, b))

    def test_de_lejos_se_queda_el_mas_conectado_y_sin_la_extension_de_todos(self):
        nombres = {c[1].path: c[3] for c in self.colocados(0.08, "nombre")}
        self.assertEqual(nombres.get("p/f00.py"), "f00")

    def test_el_que_se_mira_sale_siempre_y_con_foco_solo_compite_lo_encendido(self):
        self.scene.spotlight("p/f20.py")
        nombres = [c[1] for c in self.colocados(0.08, "nombre", vivos=True)]
        self.assertIn("p/f20.py", [n.path for n in nombres])
        self.assertTrue(all(n.emphasis is not Emphasis.MUTED for n in nombres))

    def test_los_titulos_y_el_arranque_no_se_encogen_al_alejarse(self):
        titulo = self.colocados(0.05, "titulo")
        self.assertEqual(len(titulo), 1)
        self.assertGreaterEqual(titulo[0][4], TITLE_MIN_PX)
        self.assertEqual([c[3] for c in self.colocados(0.1, "nudo")], ["main.py"])
        self.assertEqual(self.colocados(1.0, "nudo"), [])

    def test_de_lejos_se_pintan_letras(self):
        """A 0,08 las tarjetas son teselas: sin etiquetas no habría ni un píxel blanco."""
        imagen = QImage(400, 300, QImage.Format_ARGB32_Premultiplied)
        imagen.fill(0)
        p = QPainter(imagen)
        try:
            p.translate(160, 140)
            p.scale(0.08, 0.08)
            self.painter.paint(p, self.scene, 0.08)
        finally:
            p.end()
        blancos = sum(1 for y in range(300) for x in range(400) if imagen.pixelColor(x, y).lightness() > 200)
        self.assertGreater(blancos, 40)


class Copiar(unittest.TestCase):
    """La imagen del portapapeles: dentro de lo que Windows pega, opaca y con dibujo."""

    def test_opaca_dentro_del_presupuesto_y_no_vacia(self):
        imagen = render_to_image(rejilla_de_archivos(), alpha=False, budget=CLIPBOARD_BUDGET,
                                 max_side=CLIPBOARD_MAX_SIDE)
        self.assertFalse(imagen.isNull())
        self.assertFalse(imagen.hasAlphaChannel())
        self.assertLessEqual(imagen.width() * imagen.height(), CLIPBOARD_BUDGET)
        self.assertLessEqual(max(imagen.width(), imagen.height()), CLIPBOARD_MAX_SIDE)
        muestra = {imagen.pixel(x, y) for y in range(0, imagen.height(), 7) for x in range(0, imagen.width(), 7)}
        self.assertGreater(len(muestra), 8)


if __name__ == "__main__":
    unittest.main()
