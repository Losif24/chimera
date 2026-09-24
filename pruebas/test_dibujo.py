"""
test_dibujo.py — dónde cae cada cosa, sin abrir una ventana.

`render/layout.py` no importa Qt a propósito, y esto es lo que se compra con
esa disciplina: comprobar que dos tarjetas no se pisan es una aserción sobre dos
números, no mirar una captura de pantalla y opinar.

Lo que se comprueba del vecindario es justo lo que estaba mal: **que las
tarjetas no se solapen**.  Con anillos concéntricos se solapaban en cuanto un
archivo tenía más de veinte vecinos, que es lo normal en el archivo que a uno le
interesa mirar.
"""
from __future__ import annotations

import unittest

from chimera.core.model import EdgeKind
from chimera.render import ColorScheme
from chimera.render.layout import CARD_H, CARD_W, concept_map, layers, neighbourhood
from chimera.render.painter import (CLIPBOARD_BUDGET, CLIPBOARD_MAX_SIDE, MAX_SCALE,
                                   PIXEL_BUDGET, PNG_MAX_SIDE, best_scale)
from chimera.render.theme import THEME

from .util import ProyectoTemporal


def _cuerpo(nombre: str, importa: list[str]) -> str:
    lineas = [f'"""Módulo {nombre}."""']
    lineas += [f"from .{otro} import algo_{otro}" for otro in importa]
    lineas.append(f"def algo_{nombre}():\n    return {len(importa)}\n")
    return "\n".join(lineas)


class Vecindario(ProyectoTemporal):
    """Un archivo con muchos vecinos: el caso en que la vista se rompía."""

    #: Treinta archivos tirando del mismo, que es lo que pasa con cualquier
    #: módulo de tipos o de utilidades en un proyecto de verdad.
    archivos = {
        "app/__init__.py": "",
        "app/nucleo.py": _cuerpo("nucleo", []),
        **{f"app/uso{i:02}.py": _cuerpo(f"uso{i:02}", ["nucleo"])
           for i in range(30)},
    }

    def escena(self, hops: int = 1):
        return neighbourhood(self.vista, ColorScheme(self.vista),
                             "app/nucleo.py", hops)

    def test_los_treinta_vecinos_estan(self):
        escena = self.escena()
        rutas = {n.path for n in escena.nodes}
        self.assertEqual(len(rutas), 31)         # los treinta y el del centro
        self.assertIn("app/nucleo.py", rutas)

    def test_ninguna_tarjeta_se_pisa_con_otra(self):
        """La comprobación que la vista de anillos no pasaba ni de lejos."""
        nodos = self.escena().nodes
        for i, a in enumerate(nodos):
            for b in nodos[i + 1:]:
                encimadas = (abs(a.x - b.x) < CARD_W and
                             abs(a.y - b.y) < CARD_H)
                self.assertFalse(
                    encimadas,
                    f"{a.path} y {b.path} se pisan en ({a.x:.0f}, {a.y:.0f})")

    def test_quien_depende_de_el_queda_a_un_lado_y_lo_suyo_al_otro(self):
        escena = self.escena()
        centro = escena.node("app/nucleo.py")
        self.assertEqual(centro.x, 0.0)
        for nodo in escena.nodes:
            if nodo.path.startswith("app/uso"):
                self.assertLess(nodo.x, 0, "quien tira de él va a la izquierda")

    def test_la_columna_se_parte_en_vez_de_crecer_sin_fin(self):
        """Treinta tarjetas en una tira miden mil doscientos píxeles de alto."""
        escena = self.escena()
        columnas = {round(n.x) for n in escena.nodes if n.x < 0}
        self.assertGreater(len(columnas), 1)
        _x, _y, _w, alto = escena.bounds()
        self.assertLess(alto, 900)

    def test_la_vista_dice_de_que_lado_esta_cada_uno(self):
        textos = " ".join(l.text for l in self.escena().labels)
        self.assertIn("SE ROMPEN", textos)

    def test_sin_archivo_elegido_no_revienta(self):
        escena = neighbourhood(self.vista, ColorScheme(self.vista), None, 1)
        self.assertIsNotNone(escena.hub)

    def test_sin_archivo_elegido_el_hub_tiene_encuadre_sensato(self):
        """`bounds()` no miraba `scene.hub`: sin nodos ni arcos ni marcos, una
        escena de un solo nudo caía en el caso de escena vacía y se abría con
        un encuadre de un píxel en vez de encuadrar el círculo del arranque.
        """
        escena = neighbourhood(self.vista, ColorScheme(self.vista), None, 1)
        _x, _y, ancho, alto = escena.bounds()
        self.assertGreater(ancho, 50)
        self.assertGreater(alto, 50)

    def test_un_archivo_que_no_existe_tampoco(self):
        escena = neighbourhood(self.vista, ColorScheme(self.vista),
                               "no/existe.py", 2)
        self.assertIsNotNone(escena.hub)


class OtrasVistas(ProyectoTemporal):
    archivos = {
        "app/__init__.py": "",
        "app/base.py": _cuerpo("base", []),
        "app/medio.py": _cuerpo("medio", ["base"]),
        "ui/__init__.py": "",
        "ui/vista.py": '"""La vista."""\nfrom app.medio import algo_medio\n',
    }

    def test_la_rama_pone_a_todos(self):
        escena = concept_map(self.vista, ColorScheme(self.vista))
        # La raíz no se cuenta como tarjeta: es el nudo del centro.
        self.assertEqual(len({n.path for n in escena.nodes if n.path}) + 1,
                         len(self.vista.files))

    def test_las_capas_salen_ordenadas(self):
        escena = layers(self.vista, ColorScheme(self.vista))
        self.assertTrue(escena.nodes)

    def test_todas_las_vistas_tienen_tamaño(self):
        for escena in (concept_map(self.vista, ColorScheme(self.vista)),
                       layers(self.vista, ColorScheme(self.vista))):
            _x, _y, ancho, alto = escena.bounds()
            self.assertGreater(ancho, 0)
            self.assertGreater(alto, 0)


class MapaConceptual(ProyectoTemporal):
    """El mapa: la raíz al centro, un bloque compacto por carpeta.

    `main.py` gana la raíz por nombre canónico —no hace falta que el grafo lo
    favorezca— así que estos archivos no dependen de ninguna conjetura: se
    sabe de antemano qué va a ser el nudo y qué las tarjetas.
    """

    archivos = {
        "main.py": "from a.uno import algo_uno\nfrom b.dos import algo_dos\n",
        "a/__init__.py": "",
        "a/uno.py": _cuerpo("uno", ["otro"]),
        "a/otro.py": _cuerpo("otro", []),
        "b/__init__.py": "",
        "b/dos.py": "from a.otro import algo_otro\ndef algo_dos():\n    return 1\n",
    }

    def escena(self):
        return concept_map(self.vista, ColorScheme(self.vista))

    def test_la_raiz_es_el_nudo_y_no_una_tarjeta(self):
        escena = self.escena()
        self.assertIsNotNone(escena.hub)
        self.assertEqual(escena.hub.path, "main.py")
        self.assertNotIn("main.py", {n.path for n in escena.nodes})

    def test_ninguna_tarjeta_se_pisa_con_otra(self):
        nodos = self.escena().nodes
        for i, a in enumerate(nodos):
            for b in nodos[i + 1:]:
                encimadas = (abs(a.x - b.x) < CARD_W and
                             abs(a.y - b.y) < CARD_H)
                self.assertFalse(
                    encimadas,
                    f"{a.path} y {b.path} se pisan en ({a.x:.0f}, {a.y:.0f})")

    def test_quedarse_en_la_carpeta_es_casi_invisible(self):
        """`a/uno.py` depende de `a/otro.py`: mismo bloque, de fondo."""
        escena = self.escena()
        uno, otro = escena.node("a/uno.py"), escena.node("a/otro.py")
        self.assertEqual(uno.group, otro.group)
        enlace = next(l for l in escena.links
                     if l.src == "a/uno.py" and l.dst == "a/otro.py")
        self.assertTrue(enlace.decorative)

    def test_cruzar_de_carpeta_se_ve(self):
        """`b/dos.py` depende de `a/otro.py`: cruza de bloque, se enciende."""
        escena = self.escena()
        dos, otro = escena.node("b/dos.py"), escena.node("a/otro.py")
        self.assertNotEqual(dos.group, otro.group)
        enlace = next(l for l in escena.links
                     if l.src == "b/dos.py" and l.dst == "a/otro.py")
        self.assertFalse(enlace.decorative)
        self.assertEqual(enlace.color, THEME.palette.accent)

    def test_una_carpeta_vacia_es_un_bloque_donde_soltar(self):
        """Recién creada: marco discontinuo con su zona, y sin cambiar el color de las demás."""
        antes = {n.path: n.color for n in self.escena().nodes}
        escena = concept_map(self.vista, ColorScheme(self.vista), vacias=["a/modelos/usuarios", "a"])
        marco = next(f for f in escena.frames if f.label == "a/modelos/usuarios")
        self.assertTrue(marco.dashed)
        self.assertGreaterEqual(marco.width, CARD_W)
        self.assertIn("a/modelos/usuarios", [z[0] for z in escena.zones])
        self.assertEqual(sum(1 for z in escena.zones if z[0] == "a"), 1)
        self.assertEqual({n.path: n.color for n in escena.nodes}, antes)


class SinRaizClara(ProyectoTemporal):
    """Ningún archivo se llama `main`/`app`/`index`/etc: gana la conjetura.

    `portada.py` no depende de nadie, depende de los otros dos y nadie
    depende de él —el candidato más natural a "por aquí se empieza" que hay
    en este proyecto—.  Antes de esta prueba, esa conjetura (`view.entry or
    max(...)` en `concept_map()`) nunca se ejercitaba: las demás pruebas de
    esta vista siempre tenían un nombre canónico o un papel `entrada` de
    verdad decidiendo por ellas.
    """

    archivos = {
        "nucleo.py": _cuerpo("nucleo", []),
        "taller.py": _cuerpo("taller", []),
        "portada.py": "from nucleo import algo_nucleo\nfrom taller import algo_taller\n",
    }

    def test_gana_el_que_menos_depende_de_el_y_mas_arranca(self):
        escena = concept_map(self.vista, ColorScheme(self.vista))
        self.assertIsNotNone(escena.hub)
        self.assertEqual(escena.hub.path, "portada.py")


class Resolucion(unittest.TestCase):
    """Cuánto se amplía una imagen exportada."""

    def test_un_dibujo_pequeño_sale_al_maximo(self):
        self.assertEqual(best_scale(400, 200), MAX_SCALE)

    def test_un_dibujo_grande_baja_hasta_caber(self):
        # 8244×7990 mide la «rama completa» de TradingTuff: el PNG tiene que abrirse en cualquier visor.
        lado = 8244
        escala = best_scale(lado, lado)
        self.assertLess(escala, MAX_SCALE)
        self.assertLessEqual(((lado + 80) * escala) ** 2, PIXEL_BUDGET * 1.001)
        self.assertLessEqual((lado + 80) * escala, PNG_MAX_SIDE)

    def test_el_portapapeles_nunca_pasa_de_lo_que_windows_pega(self):
        """La rama de chimera (3166×3154) se copiaba a 12 982 px de lado, 640 MB: se pegaba vacía."""
        for ancho, alto in ((3166, 3154), (3360, 937), (20000, 400)):
            escala = best_scale(ancho, alto, budget=CLIPBOARD_BUDGET, max_side=CLIPBOARD_MAX_SIDE)
            lados = ((ancho + 80) * escala, (alto + 80) * escala)
            self.assertLessEqual(lados[0] * lados[1], CLIPBOARD_BUDGET * 1.001)
            self.assertLessEqual(max(lados), CLIPBOARD_MAX_SIDE + 1)
        self.assertGreater(best_scale(3166, 3154, budget=CLIPBOARD_BUDGET, max_side=CLIPBOARD_MAX_SIDE), 1.2)

    def test_un_dibujo_desmedido_baja_de_1x_sin_pasarse(self):
        """Por debajo de 1× el pintor dibuja como a ese zoom: teselas y nombres que no se pisan."""
        escala = best_scale(1e6, 1e6)
        self.assertLess(escala, 1.0)
        self.assertGreater(escala, 0.0)
        self.assertLessEqual(((1e6 + 80) * escala) ** 2, PIXEL_BUDGET * 1.001)


if __name__ == "__main__":
    unittest.main()
