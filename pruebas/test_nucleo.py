"""
test_nucleo.py — el blanqueado, el grafo y los ciclos.

Tres cosas que no se ven nunca y de las que depende todo lo demás:

**Blanquear** es cambiar comentarios y cadenas por espacios sin mover una sola
posición.  Si se descuadra, el número de línea de cada símbolo miente y la
descripción que se le pega es la de otro.

**El grafo** contesta «¿a quién le importa esto?», y lo hace por anillos porque
el primer anillo se rompe seguro y el tercero probablemente ni se entere.

**Los ciclos** son componentes fuertemente conexos, no parejas: un enredo de
tres archivos es igual de venenoso que uno de dos, y mientras sólo se buscaban
parejas un proyecto podía tener la arquitectura anudada y salir limpio.
"""
from __future__ import annotations

import unittest

from chimera.core.langs import of as lenguaje_de
from chimera.core.model import Edge, EdgeKind
from chimera.core.analysis.graph import DependencyGraph

from .util import RAIZ  # noqa: F401  (pone el proyecto en el camino)


class Blanqueado(unittest.TestCase):

    def blanquear(self, ext: str, texto: str) -> str:
        return lenguaje_de(ext).blank(texto)

    def test_no_mueve_ni_una_posicion(self):
        texto = '// hola\nint x = 3;  /* medio */ int y = 4;\n'
        limpio = self.blanquear(".cpp", texto)
        self.assertEqual(len(limpio), len(texto))
        self.assertEqual(limpio.count("\n"), texto.count("\n"))

    def test_el_comentario_desaparece_pero_el_codigo_no(self):
        limpio = self.blanquear(".cpp", '// clase Falsa\nclass Real {};\n')
        self.assertNotIn("Falsa", limpio)
        self.assertIn("Real", limpio)

    def test_una_cadena_no_se_come_el_resto_del_archivo(self):
        """Un apóstrofo suelto se comía medio archivo cuando podía cruzar líneas."""
        limpio = self.blanquear(".cpp", "char c = 'x;\nclass Real {};\n")
        self.assertIn("Real", limpio)

    def test_las_comillas_triples_van_antes_que_las_simples(self):
        limpio = self.blanquear(".py", '"""doc\nclase Falsa\n"""\nclass Real: pass\n')
        self.assertNotIn("Falsa", limpio)
        self.assertIn("Real", limpio)

    def test_un_comentario_sin_cerrar_se_traga_el_resto(self):
        """Es lo que hace el compilador, y por tanto la verdad."""
        limpio = self.blanquear(".cpp", "int x;\n/* sin cerrar\nclass Falsa {};\n")
        self.assertNotIn("Falsa", limpio)
        self.assertIn("int x;", limpio)


def grafo(*pares: tuple[str, str]) -> DependencyGraph:
    nodos = sorted({n for par in pares for n in par})
    aristas = [Edge(a, b, EdgeKind.INCLUDE) for a, b in pares]
    return DependencyGraph.of(nodos, aristas)


def grafo_con_tipo(*pares: tuple[str, str, EdgeKind]) -> DependencyGraph:
    nodos = sorted({n for a, b, _ in pares for n in (a, b)})
    aristas = [Edge(a, b, tipo) for a, b, tipo in pares]
    return DependencyGraph.of(nodos, aristas)


class Grafo(unittest.TestCase):

    def setUp(self) -> None:
        #  a → b → c → d,  y  e → c
        self.g = grafo(("a", "b"), ("b", "c"), ("c", "d"), ("e", "c"))

    def test_quien_depende_de_mi_por_anillos(self):
        anillos = self.g.rings("c")
        self.assertEqual(anillos[1], ["b", "e"])
        self.assertEqual(anillos[2], ["a"])

    def test_de_quien_dependo_yo(self):
        self.assertEqual(self.g.rings("a", upstream=False)[1], ["b"])

    def test_el_alcance_completo_no_se_incluye_a_si_mismo(self):
        self.assertEqual(self.g.reach("d"), frozenset({"a", "b", "c", "e"}))

    def test_el_camino_mas_corto_entre_dos(self):
        self.assertEqual(self.g.path_between("a", "d"), ["a", "b", "c", "d"])

    def test_no_hay_camino_donde_no_lo_hay(self):
        self.assertEqual(self.g.path_between("d", "a"), [])

    def test_la_profundidad_ordena_la_lectura(self):
        hondo = self.g.depths(["a"])
        self.assertEqual(hondo["a"], 0)
        self.assertEqual(hondo["d"], 3)
        self.assertNotIn("e", hondo)   # no se llega: es información, no un fallo


class Ciclos(unittest.TestCase):

    def test_una_pareja(self):
        ciclos = grafo(("a", "b"), ("b", "a")).cycles
        self.assertEqual(len(ciclos), 1)
        self.assertEqual(ciclos[0].members, ("a", "b"))
        self.assertTrue(ciclos[0].is_pair)

    def test_un_enredo_de_tres(self):
        """Lo que el diseño de parejas no veía y salía en el informe como limpio."""
        ciclos = grafo(("a", "b"), ("b", "c"), ("c", "a")).cycles
        self.assertEqual(len(ciclos), 1)
        self.assertEqual(ciclos[0].members, ("a", "b", "c"))

    def test_una_cadena_recta_no_es_un_ciclo(self):
        self.assertEqual(grafo(("a", "b"), ("b", "c")).cycles, [])

    def test_dos_enredos_separados_son_dos(self):
        ciclos = grafo(("a", "b"), ("b", "a"), ("c", "d"), ("d", "c")).cycles
        self.assertEqual(len(ciclos), 2)

    def test_una_cadena_muy_larga_no_revienta_el_interprete(self):
        """Tarjan con pila propia: el límite es la memoria, no la recursión."""
        pares = [(f"n{i}", f"n{i + 1}") for i in range(3000)]
        g = grafo(*pares)
        self.assertEqual(g.cycles, [])
        self.assertEqual(len(g.reach("n3000")), 3000)

    def test_un_circulo_de_includes_se_categoriza_como_tal(self):
        g = grafo_con_tipo(("a", "b", EdgeKind.INCLUDE),
                           ("b", "a", EdgeKind.INCLUDE))
        self.assertEqual(g.cycles[0].category, "circular de #include")

    def test_un_circulo_solo_por_simbolos_no_se_confunde_con_uno_de_include(self):
        """Lo que un Tarjan sobre `#include` a secas no puede ver: A usa un
        símbolo de B y B usa uno de A, sin que ninguno incluya al otro."""
        g = grafo_con_tipo(("a", "b", EdgeKind.SYMBOL),
                           ("b", "a", EdgeKind.SYMBOL))
        self.assertEqual(g.cycles[0].category, "acoplado por símbolos")

    def test_un_solo_include_de_vuelta_basta_para_que_sea_circular(self):
        """Mezclado —una arista por símbolo, otra por include— pesa como el
        más grave de los dos: si hay un solo `#include` de vuelta, rompe la
        compilación igual, tenga o no además acoplamiento por símbolos."""
        g = grafo_con_tipo(("a", "b", EdgeKind.SYMBOL),
                           ("b", "a", EdgeKind.INCLUDE))
        self.assertEqual(g.cycles[0].category, "circular de #include")

    def test_un_include_suelto_en_un_enredo_de_tres_no_basta(self):
        """Con una PAREJA, un `#include` de vuelta ya pesa como el peor caso
        (arriba). Con tres archivos —o más— eso deja de valer: que el grupo
        tenga UNA arista `#include` en algún sitio no significa que el
        `#include` cierre él solo un ciclo.  Aquí a→b es `#include`, pero
        vuelve por símbolos (b→c→a): el compilador nunca ve esto, así que no
        es «circular de #include» aunque un `#include` ande de por medio."""
        g = grafo_con_tipo(("a", "b", EdgeKind.INCLUDE),
                           ("b", "c", EdgeKind.SYMBOL),
                           ("c", "a", EdgeKind.SYMBOL))
        self.assertEqual(g.cycles[0].category, "acoplado por símbolos")

    def test_un_enredo_de_tres_que_si_cierra_por_include_se_categoriza_bien(self):
        """El mismo tamaño de grupo, pero esta vez el `#include` sí da la
        vuelta entera —a→b→c→a, los tres tramos por `#include`—: aquí sí
        rompe la compilación, y debe seguir diciéndolo."""
        g = grafo_con_tipo(("a", "b", EdgeKind.INCLUDE),
                           ("b", "c", EdgeKind.INCLUDE),
                           ("c", "a", EdgeKind.INCLUDE))
        self.assertEqual(g.cycles[0].category, "circular de #include")


if __name__ == "__main__":
    unittest.main()
