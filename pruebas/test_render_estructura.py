"""
test_render_estructura.py — la ESTRUCTURA con un proyecto grande, medida sin abrir la ventana.

Un árbol de mentira de 3000 archivos y 12 niveles (con una cadena «src/main/java/…», una carpeta
enorme y una copia en una carpeta oculta, como TradingTuff): que cada archivo y cada carpeta tenga
su nodo para que el buscador vuele hasta él, que nada se pise, que las ramas vayan en codo, que el
dibujo no salga como una tira y que se construya y se pinte en un tiempo razonable.
"""
from __future__ import annotations

import os
import random
import time
import unittest
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from . import util  # noqa: E402,F401  (pone la carpeta de chimera en el camino)

from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter  # noqa: E402

from chimera.core.analysis.hierarchy import build_tree  # noqa: E402
from chimera.core.model import ROLE_ORDER  # noqa: E402
from chimera.render.estructura import estructura  # noqa: E402
from chimera.render.painter import ScenePainter  # noqa: E402
from chimera.render.scene import Emphasis, NodeShape  # noqa: E402
from chimera.render.theme import ROLE_COLORS, THEME  # noqa: E402

_app = QGuiApplication.instance() or QGuiApplication([])

TOTAL = 3000
NIVELES = 12
CADENA = "src/main/java/com/empresa"
ENORME = "src/main/java/com/empresa/datos/historico"
#: Lo que se le consiente a un proyecto así (segundos): construir la escena y pintar un fotograma.
TIEMPO_ESCENA = 4.0
TIEMPO_FOTOGRAMA = 2.0
#: El lienzo de pantalla con el que se prueba.
LIENZO = (1600.0, 900.0)


def _proyecto() -> SimpleNamespace:
    """La vista mínima que pide `estructura`: nombre, archivos, por ruta, entrada y árbol."""
    azar = random.Random(24)
    carpetas = [CADENA]
    # Dos hijas por carpeta hasta el nivel 12: la cadena tiene 5 y se bajan 7 más.
    frente = [CADENA]
    for nivel in range(CADENA.count("/") + 2, NIVELES + 1):
        siguiente = []
        for padre in frente:
            for i in range(2):
                hija = f"{padre}/n{nivel}_{i}"
                siguiente.append(hija)
        carpetas += siguiente
        frente = siguiente
    carpetas += [ENORME, ".copia/core", ".copia/ui/paneles", "docs"]

    rutas = [f"suelto_{i}.md" for i in range(5)]
    rutas += [f"{ENORME}/h{i:03d}.py" for i in range(600)]
    i = 0
    while len(rutas) < TOTAL:
        carpeta = carpetas[azar.randrange(len(carpetas))]
        if carpeta == CADENA:
            continue        # sin archivos propios: la cadena se compacta hasta sus hijas
        rutas.append(f"{carpeta}/archivo_{i}.py")
        i += 1

    filas = []
    for ruta in rutas:
        carpeta, _, nombre = ruta.rpartition("/")
        filas.append(SimpleNamespace(path=ruta, folder=carpeta, name=nombre, lines=azar.randint(1, 900),
                                     role=azar.choice(ROLE_ORDER), lang="Python"))
    por_ruta = {f.path: f for f in filas}
    return SimpleNamespace(name="Gigante", files=filas, by_path=por_ruta, entry=None,
                           tree=build_tree(filas), nombre=lambda p: p.rsplit("/", 1)[-1])


class _Colores:
    """El `ColorScheme` por papel, sin el índice que pide el de verdad."""

    def __init__(self, vista):
        self.vista = vista

    def of(self, ruta: str) -> str:
        fila = self.vista.by_path.get(ruta)
        return ROLE_COLORS.get(fila.role, THEME.palette.ink_faint) if fila else THEME.palette.ink_faint


def _caja(n) -> tuple[float, float, float, float]:
    return (n.left, n.top, n.left + n.width, n.top + n.height)


def _pisan(a, b) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _solapes(cajas: list[tuple]) -> list[tuple[int, int]]:
    """Pares que se pisan, por celdas: comparar todos con todos eran millones de pares."""
    celda = 400.0
    rejilla: dict[tuple[int, int], list[int]] = {}
    malos = set()
    for i, c in enumerate(cajas):
        for cx in range(int(c[0] // celda), int(c[2] // celda) + 1):
            for cy in range(int(c[1] // celda), int(c[3] // celda) + 1):
                vecinos = rejilla.setdefault((cx, cy), [])
                for j in vecinos:
                    if _pisan(c, cajas[j]):
                        malos.add((j, i))
                vecinos.append(i)
    return sorted(malos)


class EstructuraGrande(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.vista = _proyecto()
        cls.colores = _Colores(cls.vista)
        inicio = time.perf_counter()
        cls.scene = estructura(cls.vista, cls.colores, LIENZO)
        cls.tiempo = time.perf_counter() - inicio
        cls.visibles = [n for n in cls.scene.nodes if not n.fantasma]

    def test_el_proyecto_es_grande_de_verdad(self):
        self.assertEqual(len(self.vista.files), TOTAL)
        self.assertEqual(max(f.path.count("/") for f in self.vista.files), NIVELES)

    def test_cada_archivo_tiene_su_nodo_con_ruta_y_nombre(self):
        archivos = {n.path: n for n in self.scene.nodes if n.shape is NodeShape.CARD}
        self.assertEqual(set(archivos), {f.path for f in self.vista.files})
        for ruta, nodo in archivos.items():
            self.assertEqual(nodo.label, ruta.rsplit("/", 1)[-1])
            self.assertIs(self.scene.node(ruta), nodo)

    def test_cada_carpeta_tiene_su_nodo(self):
        for carpeta in self.vista.tree.walk():
            if not carpeta.path or not carpeta.total_files:
                continue
            nodo = self.scene.node(carpeta.path + "/")
            self.assertIsNotNone(nodo, carpeta.path)
            self.assertEqual(nodo.shape, NodeShape.MODULE)
            self.assertIn(f"{carpeta.total_files} archivo", nodo.detail)

    def test_la_cadena_de_una_sola_hija_va_en_un_paso(self):
        visible = self.scene.node(CADENA + "/")
        self.assertEqual(visible.fantasma, "")
        self.assertEqual(visible.label, CADENA)
        for paso in ("src/", "src/main/", "src/main/java/", "src/main/java/com/"):
            nodo = self.scene.node(paso)
            self.assertIsNotNone(nodo, paso)
            self.assertEqual(nodo.fantasma, CADENA + "/")
            # La misma caja: el buscador vuela a la cabecera que la representa.
            self.assertEqual(_caja(nodo), _caja(visible))
            # El ratón toca la que se ve, y encenderla enciende la que la tapa.
            self.assertIs(self.scene.at(nodo.x, nodo.y), visible)
        self.scene.spotlight("src/")
        try:
            self.assertIs(visible.emphasis, Emphasis.FOCUS)
        finally:
            self.scene.clear_emphasis()

    def test_nada_se_pisa(self):
        cajas = [_caja(n) for n in self.visibles]
        malos = _solapes(cajas)
        self.assertEqual([f"«{self.visibles[i].path}» pisa «{self.visibles[j].path}»"
                          for i, j in malos[:10]], [])
        # Los marcos de carpeta tampoco: las subcarpetas cuelgan fuera, a la derecha.
        marcos = [(f.x, f.y, f.x + f.width, f.y + f.height) for f in self.scene.frames]
        self.assertEqual(_solapes(marcos)[:10], [])

    def test_cada_archivo_dentro_del_marco_de_su_carpeta(self):
        marcos = {f.label: (f.x, f.y, f.x + f.width, f.y + f.height) for f in self.scene.frames}
        for nodo in self.visibles:
            if nodo.shape is not NodeShape.CARD:
                continue
            marco = marcos[nodo.group]
            caja = _caja(nodo)
            self.assertTrue(marco[0] <= caja[0] and caja[2] <= marco[2]
                            and marco[1] <= caja[1] and caja[3] <= marco[3], nodo.path)

    def test_las_hijas_a_la_derecha_de_su_madre(self):
        for nodo in self.visibles:
            if nodo.shape is not NodeShape.MODULE or not nodo.group:
                continue
            madre = self.scene.node(nodo.group + "/")
            self.assertLess(madre.left + madre.width, nodo.left, nodo.path)

    def test_ramas_en_codo(self):
        ramas = [link for link in self.scene.links if link.adelgaza]
        self.assertTrue(ramas)
        for link in ramas:
            x0, y0, x1, y1 = link.points[0], link.points[1], link.points[6], link.points[7]
            self.assertTrue(abs(x0 - x1) < 1e-6 or abs(y0 - y1) < 1e-6, link.dst)

    def test_no_sale_como_una_tira(self):
        _, _, ancho, alto = self.scene.bounds()
        self.assertLess(ancho / alto, 6.0)
        self.assertGreater(ancho / alto, 1 / 3)

    def test_la_carpeta_enorme_se_ordena_por_papel(self):
        orden = {papel.value: i for i, papel in enumerate(ROLE_ORDER)}
        nodos = sorted((n for n in self.visibles if n.group == ENORME and n.shape is NodeShape.CARD),
                       key=lambda n: (n.x, n.y))       # por columnas, de arriba abajo
        papeles = [orden[n.role] for n in nodos]
        self.assertEqual(papeles, sorted(papeles))

    def test_se_construye_pronto(self):
        self.assertLess(self.tiempo, TIEMPO_ESCENA)

    def _pintar(self, zoom: float, centro: tuple[float, float]) -> float:
        """Un fotograma de pantalla a ese zoom, como el lienzo: sólo lo que cae en la ventana."""
        imagen = QImage(int(LIENZO[0]), int(LIENZO[1]), QImage.Format_ARGB32_Premultiplied)
        imagen.fill(QColor(THEME.palette.canvas))
        x0, y0 = centro[0] - LIENZO[0] / 2 / zoom, centro[1] - LIENZO[1] / 2 / zoom
        ventana = (x0, y0, x0 + LIENZO[0] / zoom, y0 + LIENZO[1] / zoom)
        pintor = QPainter(imagen)
        inicio = time.perf_counter()
        try:
            pintor.scale(zoom, zoom)
            pintor.translate(-x0, -y0)
            ScenePainter().paint(pintor, self.scene, zoom, clip=ventana)
        finally:
            pintor.end()
        return time.perf_counter() - inicio

    def test_se_pinta_pronto_de_lejos_y_de_cerca(self):
        x, y, ancho, alto = self.scene.bounds()
        entero = min(LIENZO[0] / ancho, LIENZO[1] / alto)
        enorme = self.scene.node(ENORME + "/")
        for zoom, centro in ((entero, (x + ancho / 2, y + alto / 2)),
                             (0.3, (enorme.x, enorme.y + 300.0)),
                             (1.0, (enorme.x, enorme.y + 200.0))):
            self.assertLess(self._pintar(zoom, centro), TIEMPO_FOTOGRAMA, f"zoom {zoom:.3f}")

    def test_de_lejos_carpetas_con_nombre_y_archivos_sin_rotulo(self):
        x, y, ancho, alto = self.scene.bounds()
        zoom = min(LIENZO[0] / ancho, LIENZO[1] / alto)
        colocados = ScenePainter()._colocar(self.scene, zoom, False)
        titulos = [(caja, texto) for tipo, _, caja, texto, _ in colocados if tipo == "titulo"]
        self.assertTrue(any("archivos" in texto for _, texto in titulos), "ninguna carpeta con título")
        self.assertFalse([c for c in colocados if c[0] == "nombre"], "nombres de archivo de lejos")
        self.assertEqual(_solapes([caja for caja, _ in titulos]), [])

    def test_de_cerca_la_cabecera_basta(self):
        colocados = ScenePainter()._colocar(self.scene, 1.0, False)
        # La cabecera del dibujo (rótulos de la escena) también dice «archivos»: aquí cuentan las carpetas.
        cabecera = {id(l) for l in self.scene.labels}
        self.assertFalse([c for c in colocados if c[0] == "titulo" and "archivo" in c[3]
                          and id(c[1]) not in cabecera])

    def test_el_que_se_mira_saca_su_nombre(self):
        ruta = f"{ENORME}/h000.py"
        x, y, ancho, alto = self.scene.bounds()
        zoom = min(LIENZO[0] / ancho, LIENZO[1] / alto)
        self.scene.spotlight(ruta)
        try:
            colocados = ScenePainter()._colocar(self.scene, zoom, False)
            self.assertIn(ruta, [obj.path for tipo, obj, *_ in colocados if tipo == "nombre"])
        finally:
            self.scene.clear_emphasis()


class OtrasVistasIgual(unittest.TestCase):
    """Lo nuevo del pintor sólo actúa con lo que la Estructura pone: los demás nodos se miden igual."""

    def test_por_omision_nada_cambia(self):
        from chimera.render.scene import Link, Node, Scene
        self.assertTrue(Scene().nombres_fuera)
        nodo = Node(path="a.py", label="a.py", x=0.0, y=0.0, color="#FFFFFF")
        self.assertEqual((nodo.fantasma, nodo.titulo_lejos), ("", False))
        self.assertFalse(Link(src="a", dst="b", points=(0.0,) * 8, color="#FFFFFF").adelgaza)


if __name__ == "__main__":
    unittest.main()
