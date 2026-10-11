"""
test_graficas.py — las tres vistas que no son un grafo dicen la verdad.

Una gráfica se puede equivocar de dos maneras y las dos son silenciosas: puede
salir bonita y contar mal —una barra que no es proporcional a lo que dice
medir, una columna del histograma que se traga archivos y nadie los echa de
menos— o puede salir distinta cada vez que se pinta, y entonces dos capturas
del mismo proyecto no se pueden comparar.  Ninguna de las dos se ve mirando la
imagen; las dos se ven contando coordenadas, que es lo que hay aquí.

El motivo de que esto se pueda probar sin abrir una ventana es que
`render/charts.py` no importa Qt: devuelve rectángulos y textos con números
dentro, y quien los convierte en píxeles es otro archivo.
"""
from __future__ import annotations

from chimera.core.analysis import GIANT_LINES
from chimera.core.model import ZONE_ORDER
from chimera.render import ColorScheme
from chimera.render.charts import (BAR_MAX, COLUMN_MAX_H, DOT, PLOT_H,
                                    PLOT_W, hotspot_map, size_histogram,
                                    zone_bars)
from chimera.render.layout import LAYOUTS
from chimera.render.theme import THEME
from chimera.ui.bridge import MODES

from .util import ProyectoTemporal


class _Amontonada:
    """300 archivos casi todos con 1 o 2 commits, como TradingTuff: donde la espiral fallaba."""

    class _Fila:
        def __init__(self, path: str, lines: int):
            self.path, self.lines, self.layer, self.lang = path, lines, "capa", "Python"
            self.role = type("R", (), {"value": "lógica"})()

    def __init__(self):
        self.files = [self._Fila(f"a/f{i}.py", 10 + (i * 37) % 2000) for i in range(300)]
        self.churn = {f.path: 1 + (i % 7 == 0) + 20 * (i == 0) for i, f in enumerate(self.files)}
        self.graph = type("G", (), {"fan_in": {}, "cyclic_nodes": frozenset()})()
        self.architecture = type("A", (), {"violations": []})()
        self.repo = type("Repo", (), {"churn_reciente": {}})()
        self.ventana_dias = 0

    def nombre(self, path: str) -> str:
        return path

    def tendencia(self, _path: str) -> int:
        return 0


class _VistaVacia:
    """Lo justo para tocar la guarda de «no hay nada que dibujar».

    Un `ProjectView` de verdad sobre una carpeta vacía no se puede construir
    —el indexador necesita algo que indexar—, y el caso que hay que cubrir es
    precisamente el que no se puede montar con archivos: qué pasa cuando la
    lista llega vacía.
    """

    files: list = []
    churn: dict = {}


#: Un proyecto con de todo: archivos de tamaños muy distintos —para que el
#: histograma tenga más de una columna con algo dentro—, varias carpetas y una
#: pareja que se importa en círculo, que es lo que pinta de azul en el mapa de
#: calor.
def _proyecto() -> dict[str, str]:
    archivos: dict[str, str] = {
        "main.py": "import ui.pantalla\nimport nucleo.motor\n",
        # Dos que se llaman entre sí: un grupo enredado de verdad.
        "nucleo/motor.py": "from nucleo import ayuda\n" + "x = 1\n" * 40,
        "nucleo/ayuda.py": "from nucleo import motor\n" + "y = 2\n" * 30,
    }
    # Uno por cada franja del histograma, para que ninguna quede vacía por
    # casualidad y la suma se pueda comprobar de verdad.
    for i, largo in enumerate((10, 80, 200, 450, 800, 1200, 1800)):
        archivos[f"ui/pantalla{i}.py"] = "z = 3\n" * largo
    archivos["ui/pantalla.py"] = "w = 4\n" * 12
    for i in range(4):
        archivos[f"datos/tabla{i}.py"] = "d = 5\n" * (20 + i)
    return archivos


class Graficas(ProyectoTemporal):
    archivos = _proyecto()

    def setUp(self) -> None:
        self.esquema = ColorScheme(self.vista, True)

    # ── que existan y estén enchufadas ──────────────────────────────────────
    def test_las_tres_estan_en_la_tabla_de_vistas(self):
        for nombre in ("calor", "reparto", "lineas"):
            self.assertIn(nombre, LAYOUTS, f"«{nombre}» no está en LAYOUTS")

    def test_cada_modo_de_la_ventana_tiene_su_vista(self):
        """La barra de modos y la tabla de vistas no pueden desalinearse.

        Un identificador mal escrito en `MODES` no revienta: `_scene_for` cae
        en el `concept_map` de reserva y la pestaña nueva dibuja la rama.  Se
        ve raro y no se sabe por qué, así que se comprueba aquí.
        """
        for modo in MODES:
            self.assertIn(modo["id"], LAYOUTS,
                          f"el modo «{modo['id']}» no tiene vista que dibujar")

    def test_cada_modo_dice_a_que_familia_pertenece(self):
        """La barra de vistas pone UNA FILA POR FAMILIA (`GraphCanvas.qml`
        filtra `app.modes` por `group`), así que un modo sin `group` —o con el
        nombre mal escrito— no cae en ninguna fila y su pastilla simplemente no
        se dibuja.  Sin error, sin aviso: la vista existe, funciona y no hay
        forma de llegar a ella.  Es el mismo fallo mudo que ya tuvo la barra
        cuando las siete no cabían en una fila.
        """
        # «flujo»: el diagrama de flujo y la estructura, tras su raya en la misma barra.
        familias = {"grafo", "grafica", "flujo"}
        for modo in MODES:
            self.assertIn("group", modo, f"«{modo['id']}» no dice su familia")
            self.assertIn(modo["group"], familias,
                          f"«{modo['id']}» dice una familia que la barra no "
                          f"dibuja: «{modo['group']}»")
        for familia in familias:
            self.assertTrue([m for m in MODES if m["group"] == familia],
                            f"la fila «{familia}» saldría vacía")

    def test_ninguna_familia_desborda_la_barra(self):
        """Cuatro pastillas por fila es lo que cabe en la columna del grafo con
        los paneles laterales abiertos —medido: la fila de siete medía ~690 px
        contra los ~540 disponibles—.  Este número no es una preferencia: es el
        punto en el que las últimas se vuelven a esconder debajo del panel de
        informes.
        """
        for familia in ("grafo", "grafica"):
            cuantas = sum(1 for m in MODES if m["group"] == familia)
            self.assertLessEqual(cuantas, 4,
                                 f"la familia «{familia}» tiene {cuantas} "
                                 f"vistas: parte una en dos familias o la "
                                 f"barra volverá a salirse de la columna")

    # ── el mapa de calor ────────────────────────────────────────────────────
    def test_calor_pone_un_punto_por_archivo(self):
        escena = hotspot_map(self.vista, self.esquema)
        con_lineas = [f for f in self.vista.files if f.lines > 0]
        self.assertEqual(len(escena.nodes), len(con_lineas))
        self.assertEqual({n.path for n in escena.nodes},
                         {f.path for f in con_lineas})

    def test_calor_ningun_punto_se_sale_del_area_de_datos(self):
        """El que se saliera por abajo caería entre los números del eje: el
        temblor de los empatados está acotado al área."""
        escena = hotspot_map(self.vista, self.esquema)
        for nodo in escena.nodes:
            self.assertGreaterEqual(nodo.left, -0.01, nodo.path)
            self.assertGreaterEqual(nodo.top, -0.01, nodo.path)
            self.assertLessEqual(nodo.left + nodo.width, PLOT_W + 0.01, nodo.path)
            self.assertLessEqual(nodo.top + nodo.height, PLOT_H + 0.01, nodo.path)
            self.assertEqual((nodo.width, nodo.height), (DOT, DOT))

    def test_calor_cada_punto_esta_en_su_valor(self):
        """Con cientos de archivos en un lienzo pequeño, la espiral que apartaba a los empatados
        mandaba uno de 423 líneas a la fila de las diez mil.  Ahora el orden vertical respeta las
        líneas (salvo un temblor de unos píxeles) y nadie sale de la franja de su valor."""
        vista = _Amontonada()
        escena = hotspot_map(vista, self.esquema, size=(600.0, 560.0))
        punto = {n.path: n for n in escena.nodes}
        filas = sorted(vista.files, key=lambda f: f.lines)
        for chica, grande in zip(filas, filas[1:]):
            if grande.lines >= 2 * chica.lines:
                self.assertLess(punto[grande.path].y, punto[chica.path].y, (chica.lines, grande.lines))
        por_valor: dict[int, list[float]] = {}
        for f in vista.files:
            por_valor.setdefault(vista.churn[f.path], []).append(punto[f.path].x)
        for valor, xs in por_valor.items():
            self.assertLessEqual(max(xs) - min(xs), 28.0 + 0.01, valor)   # ±14 px dentro de su franja

    def test_calor_sale_igual_dos_veces(self):
        """Sin esto, dos exportaciones del mismo proyecto no se pueden
        comparar: es el motivo de que el temblor de los puntos empatados salga
        de la ruta (`_azar`) y no de un desplazamiento al azar."""
        una = hotspot_map(self.vista, self.esquema)
        otra = hotspot_map(self.vista, self.esquema)
        self.assertEqual([(n.path, n.x, n.y, n.color) for n in una.nodes],
                         [(n.path, n.x, n.y, n.color) for n in otra.nodes])

    def test_calor_el_color_dice_el_estado_y_nada_mas(self):
        """Tres colores y tres significados.  El papel del archivo NO entra:
        el azul de «gráfico» es el mismo `info` que marca un ciclo, así que
        colorear por papel dejaba la leyenda mintiendo."""
        escena = hotspot_map(self.vista, self.esquema)
        enredados = self.vista.graph.cyclic_nodes
        rompen = {v.src for v in self.vista.architecture.violations}
        self.assertTrue(enredados, "el proyecto de prueba ya no tiene ciclos: "
                                   "esta prueba no comprueba nada")
        permitidos = {THEME.palette.info, THEME.palette.danger,
                      THEME.palette.ink_faint}
        for nodo in escena.nodes:
            self.assertIn(nodo.color, permitidos, nodo.path)
            if nodo.path in enredados:
                self.assertEqual(nodo.color, THEME.palette.info, nodo.path)
            elif nodo.path in rompen:
                self.assertEqual(nodo.color, THEME.palette.danger, nodo.path)
            else:
                self.assertEqual(nodo.color, THEME.palette.ink_faint, nodo.path)

    def test_calor_dice_que_mide_cuando_no_hay_historial(self):
        """El proyecto de prueba no es un repositorio, así que no hay
        `git log`: el eje horizontal tiene que cambiar de magnitud Y decirlo,
        en vez de aplastar la nube contra el margen izquierdo con todos los
        archivos a cero cambios."""
        self.assertFalse(self.vista.churn, "el proyecto de prueba tiene "
                                           "historial: esta prueba no aplica")
        escena = hotspot_map(self.vista, self.esquema)
        self.assertTrue(any("dependen de él" in l.text for l in escena.labels),
                        "el eje no dice qué está midiendo en su lugar")

    def test_calor_avisa_del_umbral_de_gigante(self):
        escena = hotspot_map(self.vista, self.esquema)
        self.assertTrue(any(str(GIANT_LINES) in l.text for l in escena.labels))

    # ── el reparto ──────────────────────────────────────────────────────────
    def test_reparto_las_barras_son_proporcionales_a_las_lineas(self):
        """Una barra que no mide lo que dice medir es la única forma de que
        una gráfica mienta sin que se note."""
        escena = zone_bars(self.vista, self.esquema)
        total = sum(f.lines for f in self.vista.files)
        por_zona: dict[str, int] = {}
        for f in self.vista.files:
            por_zona[f.role.zone] = por_zona.get(f.role.zone, 0) + f.lines

        esperados = [BAR_MAX * por_zona[z] / total
                     for z in ZONE_ORDER if z in por_zona]
        anchos = [m.width for m in escena.frames if m.label != "pista"][:len(esperados)]
        self.assertEqual(len(anchos), len(esperados))
        for medido, esperado in zip(anchos, esperados):
            self.assertAlmostEqual(medido, esperado, places=6)

    def test_reparto_nombra_todas_las_zonas_y_todos_los_papeles(self):
        escena = zone_bars(self.vista, self.esquema)
        textos = {l.text for l in escena.labels}
        for zona in {f.role.zone for f in self.vista.files}:
            self.assertIn(zona, textos, f"falta la zona «{zona}»")
        for papel, cuantos in self.vista.overview.roles.items():
            if cuantos:
                self.assertIn(papel.value, textos, f"falta «{papel.value}»")

    def test_reparto_escribe_el_singular_cuando_hay_uno_solo(self):
        escena = zone_bars(self.vista, self.esquema)
        for etiqueta in escena.labels:
            self.assertNotIn("1 archivos", etiqueta.text)

    # ── el histograma ───────────────────────────────────────────────────────
    def _cuentas(self, escena) -> list[int]:
        """Las cifras de encima de cada columna, de izquierda a derecha.

        Se filtran por «es un número» y no por posición: en esta gráfica no
        hay marcas de eje numéricas —los rótulos de abajo son franjas («51–150»,
        «> 1500»)— así que las únicas etiquetas que son un número entero son
        justo esas cuentas.
        """
        return [int(l.text) for l in escena.labels if l.text.isdigit()]

    def test_histograma_no_pierde_ni_un_archivo(self):
        """Cada archivo cae en una franja y en una sola: si los cortes se
        solapan o dejan un hueco, la suma de las columnas deja de ser el
        número de archivos y el dibujo cuenta menos de los que hay."""
        escena = size_histogram(self.vista, self.esquema)
        self.assertEqual(sum(self._cuentas(escena)), len(self.vista.files))

    def test_histograma_la_ultima_franja_son_los_gigantes(self):
        escena = size_histogram(self.vista, self.esquema)
        gigantes = sum(1 for f in self.vista.files if f.lines > GIANT_LINES)
        self.assertTrue(gigantes, "el proyecto de prueba ya no tiene ningún "
                                  "gigante: esta prueba no comprueba nada")
        self.assertEqual(self._cuentas(escena)[-1], gigantes)

    def test_histograma_la_columna_mas_alta_llega_al_techo(self):
        """La escala se reparte sobre la columna mayor.  Si no llegara al
        techo, todas saldrían aplastadas y la comparación entre franjas —que
        es lo único que se le pide a un histograma— se perdería."""
        escena = size_histogram(self.vista, self.esquema)
        alturas: dict[float, float] = {}
        for marco in escena.frames:
            if marco.fill > 0:      # los de relleno cero son la rejilla
                alturas[marco.x] = alturas.get(marco.x, 0.0) + marco.height
        self.assertAlmostEqual(max(alturas.values()), COLUMN_MAX_H, places=6)

    # ── el proyecto vacío ───────────────────────────────────────────────────
    def test_ninguna_revienta_sin_archivos(self):
        vacia = _VistaVacia()
        for dibujar in (hotspot_map, zone_bars, size_histogram):
            escena = dibujar(vacia, self.esquema)
            self.assertEqual(escena.nodes, [])
            self.assertTrue(escena.labels, "ni siquiera dice que está vacío")
