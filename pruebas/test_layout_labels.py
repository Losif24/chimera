"""
test_layout_labels.py — ningún título tapa una tarjeta ajena, ni a otro título.

`_label()` centra el texto en `label.y`, así que un título mal anclado —o
sin techo de tamaño ligado al hueco real que tiene— se mete en la tarjeta
de al lado.  Pasaba en «rama» (el título siempre apuntaba hacia arriba,
aunque el bloque estuviera en la mitad de abajo del anillo) y en «peso»
(el hueco reservado no coincidía con el umbral que decide si hay título).

Y pasaba también en «capas», de otra forma: el título de cada columna no
llevaba `max_width`, así que una carpeta con un nombre largo se dibujaba a
sus 320 px por omisión y se comía el título de la columna de al lado —dos
columnas de 172 px separadas apenas 130, así que sobraba de sobra para
taparlo. Eso no lo ve `_sin_solapes` (mide contra TARJETAS, no contra otros
títulos), de ahí el segundo chequeo de este archivo.

Las tres gráficas de `charts.py` se miden con la misma vara y por el mismo
motivo, sólo que ahí el riesgo es al revés: no son los títulos los que se
mueven, son los DATOS —la nube de puntos del mapa de calor se aparta sola
cuando dos archivos caen en el mismo sitio— y quien se puede meter entre los
números del eje es un punto, no un rótulo.
"""
from __future__ import annotations

from chimera.render import ColorScheme
from chimera.render.charts import hotspot_map, size_histogram, zone_bars
from chimera.render.layout import concept_map, layers, weight_map
from chimera.render.painter import MAX_LABEL_PX
from chimera.render.scene import Label, Node, NodeShape, Scene

from .util import ProyectoTemporal


def _label_box(label: Label) -> tuple[float, float, float, float]:
    """El rectángulo que puede llegar a ocupar, al tamaño MÁS GRANDE
    posible: eso es lo que hay que probar, no el tamaño de hoy."""
    size = label.max_size or MAX_LABEL_PX
    width = label.max_width or 320.0
    if label.grow and label.max_width:
        width *= max(1.0, size / label.size)     # crece con la letra, como en el pintor
    offset = {"left": 0.0, "center": -width / 2, "right": -width}[label.align]
    return (label.x + offset, label.y - size / 2,
            label.x + offset + width, label.y + size / 2)


def _overlaps(a: tuple[float, float, float, float],
             b: tuple[float, float, float, float]) -> bool:
    return not (a[2] < b[0] or a[0] > b[2] or a[3] < b[1] or a[1] > b[3])


def _card_box(node: Node) -> tuple[float, float, float, float]:
    return (node.left, node.top, node.left + node.width, node.top + node.height)


def _sin_solapes(scene: Scene) -> list[str]:
    """Cada título contra cada tarjeta, al tamaño más grande posible."""
    problemas = []
    for label in scene.labels:
        lb = _label_box(label)
        for node in scene.nodes:
            # La zona sensible de una barra no se pinta: abarca su fila, cifra incluida, a propósito.
            if node.shape is NodeShape.BARRA:
                continue
            if _overlaps(lb, _card_box(node)):
                problemas.append(f"«{label.text}» tapa «{node.label}»")
    return problemas


def _sin_solapes_entre_titulos(scene: Scene) -> list[str]:
    """Cada título contra cada otro título de una ANCLA distinta.

    Dos títulos que comparten ancla —el nombre de la columna y su «N
    archivos» debajo— van pegados a propósito y se excluyen: lo que hay que
    pillar es el título de UNA columna metiéndose en el de la columna de al
    lado, no la cercanía dentro de la misma.
    """
    problemas = []
    labels = scene.labels
    for i, a in enumerate(labels):
        for b in labels[i + 1:]:
            if a.x == b.x and a.align == b.align:
                continue
            if _overlaps(_label_box(a), _label_box(b)):
                problemas.append(f"«{a.text}» tapa «{b.text}»")
    return problemas


#: Suficientes carpetas —y suficientemente repartidas en tamaño— para que el
#: anillo de «rama» dé la vuelta entera: sin esto el bug del título que
#: apunta siempre hacia arriba no llega a probarse, porque ningún bloque cae
#: en la mitad de abajo.
def _proyecto_variado() -> dict[str, str]:
    archivos: dict[str, str] = {"main.py": "import a.uno\n"}
    nombres = ("uno", "dos", "tres", "cuatro", "cinco", "seis", "siete",
              "ocho", "nueve", "diez", "once", "doce")
    for i, nombre in enumerate(nombres):
        # Carpetas de tamaño desigual: alguna se queda justo en la franja
        # 27-46 de alto que en «peso» se dibujaba sin hueco reservado.
        for j in range(1 + (i % 3)):
            archivos[f"a/{nombre}/f{j}.py"] = "x = 1\n"
    return archivos


class TitulosSinSolape(ProyectoTemporal):
    archivos = _proyecto_variado()

    def test_rama_ningun_titulo_tapa_una_tarjeta_ajena(self):
        scene = concept_map(self.vista, ColorScheme(self.vista, True))
        # Con 12 carpetas alrededor del arranque, al menos una cae en la
        # mitad de abajo del anillo —si esto deja de cumplirse, la prueba ya
        # no comprueba lo que dice comprobar.
        self.assertTrue(any(n.y > 0 for n in scene.nodes if n.group),
                        "ninguna carpeta cayó bajo el arranque: la prueba "
                        "no está ejercitando el caso que falló")
        self.assertEqual(_sin_solapes(scene), [])

    def test_peso_ningun_titulo_tapa_una_tarjeta_ajena(self):
        scene = weight_map(self.vista, ColorScheme(self.vista, True))
        self.assertGreater(len(scene.labels), 0)
        self.assertEqual(_sin_solapes(scene), [])


#: Carpetas sin relación entre sí —sin imports cruzados— para que cada una
#: caiga en su propia capa y quede en su propia columna, una al lado de la
#: otra: si el título no lleva techo de ancho, es aquí donde se nota.
def _proyecto_capas_nombres_largos() -> dict[str, str]:
    archivos: dict[str, str] = {"main.py": "x = 1\n"}
    for i in range(6):
        nombre = f"un_nombre_de_carpeta_bastante_largo_para_forzar_el_solape_{i}"
        for j in range(1 + (i % 3)):
            archivos[f"a/{nombre}/f{j}.py"] = "x = 1\n"
    return archivos


class TitulosDeGraficaSinSolape(ProyectoTemporal):
    """Las tres gráficas, con el mismo proyecto variado de más arriba.

    Vale como caso apretado: con veinticuatro archivos casi todos del mismo
    tamaño, el mapa de calor tiene que apartar puntos empatados a mansalva, que
    es justo cuando uno se puede escapar del rectángulo de datos y aterrizar
    encima de un número del eje.
    """

    archivos = _proyecto_variado()

    def test_ninguna_grafica_se_pisa_un_rotulo(self):
        # Por omisión (PNG) y a la medida del lienzo: columna estrecha y pantalla completa.
        for medida in (None, (440.0, 456.0), (1300.0, 480.0)):
            for nombre, dibujar in (("calor", hotspot_map),
                                    ("reparto", zone_bars),
                                    ("tamaños", size_histogram)):
                with self.subTest(grafica=nombre, medida=medida):
                    scene = dibujar(self.vista, ColorScheme(self.vista, True), size=medida)
                    self.assertGreater(len(scene.labels), 0)
                    self.assertEqual(_sin_solapes(scene), [])
                    self.assertEqual(_sin_solapes_entre_titulos(scene), [])


class TitulosDeColumnaSinSolape(ProyectoTemporal):
    archivos = _proyecto_capas_nombres_largos()

    def test_capas_ningun_titulo_de_columna_tapa_el_de_al_lado(self):
        # En una fila (PNG) y partida en bandas a la medida de un lienzo estrecho.
        for medida in (None, (440.0, 456.0), (1300.0, 480.0)):
            with self.subTest(medida=medida):
                scene = layers(self.vista, ColorScheme(self.vista, True), size=medida)
                # Varias columnas de verdad, o la prueba no ejercita el caso que falló.
                self.assertGreater(len({label.x for label in scene.labels}), 1)
                self.assertEqual(_sin_solapes_entre_titulos(scene), [])
                self.assertEqual(_sin_solapes(scene), [])
