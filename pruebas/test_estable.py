"""
test_estable.py — dos veces lo mismo tiene que dar lo mismo.

Un mapa se copia, se pega en un tíquet y se discute; dentro de una semana se
vuelve a generar para ver qué ha cambiado.  Si entre las dos veces el programa
reordena las filas por su cuenta, esa comparación no vale nada — y lo peor es
que no se nota: las dos salidas son ciertas, sólo que distintas.

De dónde venía: **recorrer un conjunto**.  El orden de un `set` depende de las
huellas de sus elementos, y esas huellas cambian de una ejecución del intérprete
a otra.  Pasaba en cinco sitios, y en cada uno se veía distinto — el camino más
corto entre dos archivos, la tabla de capas, las carpetas vecinas y el orden de
las aristas de la rama y de las capas, que hacía que exportar la misma imagen
dos veces diera dos imágenes distintas.

La mayoría de estas pruebas no comprueban «que no cambie entre ejecuciones»
—dentro de un mismo proceso la semilla no cambia y no se vería— sino la
propiedad que lo garantiza: que lo que sale de ahí está ordenado.  La última sí
arranca dos intérpretes, porque es la única forma de verlo de verdad.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from chimera.core.analysis import analyse

from .util import RAIZ, ProyectoTemporal, escribir


def _modulo(nombre: str, importa: list[str]) -> str:
    lineas = [f'"""El módulo {nombre}."""']
    lineas += [f"from {otro} import cosa_{otro.replace('.', '_')}"
               for otro in importa]
    lineas.append(f"def cosa_{nombre}():\n    return 1\n")
    return "\n".join(lineas)


class Orden(ProyectoTemporal):
    """Un proyecto con empates a propósito: capas con las mismas flechas."""

    archivos = {
        "base/__init__.py": "",
        "base/uno.py": _modulo("uno", []),
        "base/dos.py": _modulo("dos", []),
        "base/tres.py": _modulo("tres", []),
        "medio/__init__.py": "",
        "medio/alfa.py": _modulo("alfa", ["base.uno"]),
        "medio/beta.py": _modulo("beta", ["base.dos"]),
        "cima/__init__.py": "",
        "cima/uno.py": _modulo("cima_uno", ["medio.alfa", "base.tres"]),
        "cima/dos.py": _modulo("cima_dos", ["medio.beta"]),
    }

    def test_las_aristas_del_dibujo_salen_ordenadas(self):
        """Es la fuente de la rama y de las capas: si baila, bailan las dos."""
        aristas = self.vista.simple_edges
        self.assertEqual(aristas, sorted(aristas))

    def test_la_tabla_de_capas_desempata_por_nombre(self):
        """Con las mismas flechas, manda el nombre y no el azar."""
        enlaces = self.vista.architecture.links
        claves = [(-e.weight, e.src) for e in enlaces]
        self.assertEqual(claves, sorted(claves))

    def test_el_camino_mas_corto_es_siempre_el_mismo(self):
        grafo = self.vista.graph
        primero = grafo.path_between("cima/uno.py", "base/uno.py")
        for _ in range(20):
            self.assertEqual(grafo.path_between("cima/uno.py", "base/uno.py"),
                             primero)

    def test_el_camino_empieza_y_acaba_donde_debe(self):
        camino = self.vista.graph.path_between("cima/uno.py", "base/uno.py")
        self.assertTrue(camino)
        self.assertEqual(camino[0], "cima/uno.py")
        self.assertEqual(camino[-1], "base/uno.py")

    def test_las_carpetas_vecinas_salen_ordenadas(self):
        for nodo in self.vista.folders:
            detalle = self.vista.folder_insight(nodo)
            for lista in (detalle.uses, detalle.used_by):
                claves = [(-peso, nombre) for nombre, peso in lista]
                self.assertEqual(claves, sorted(claves))

    def test_los_ciclos_salen_ordenados(self):
        claves = [(-c.size, c.members) for c in self.vista.graph.cycles]
        self.assertEqual(claves, sorted(claves))

    def test_las_violaciones_salen_ordenadas(self):
        claves = [(-v.distance, v.src, v.dst)
                  for v in self.vista.architecture.violations]
        self.assertEqual(claves, sorted(claves))

    def test_dos_analisis_del_mismo_indice_dan_lo_mismo(self):
        a = analyse(self.vista.files, self.vista.graph)
        b = analyse(self.vista.files, self.vista.graph)
        self.assertEqual([(l.src, l.dst, l.weight) for l in a.links],
                         [(l.src, l.dst, l.weight) for l in b.links])
        self.assertEqual(a.order, b.order)


class DibujoEstable(ProyectoTemporal):
    archivos = Orden.archivos

    def escenas(self):
        from chimera.render import ColorScheme
        from chimera.render.layout import (concept_map, layers, neighbourhood,
                                          weight_map)
        pintor = ColorScheme(self.vista)
        return {
            "rama": lambda: concept_map(self.vista, pintor),
            "capas": lambda: layers(self.vista, pintor),
            "peso": lambda: weight_map(self.vista, pintor),
            "vecindario": lambda: neighbourhood(self.vista, pintor,
                                                "base/uno.py", 2),
        }

    def test_dibujar_dos_veces_da_el_mismo_dibujo(self):
        for nombre, hacer in self.escenas().items():
            una, otra = hacer(), hacer()
            with self.subTest(vista=nombre):
                self.assertEqual([(n.path, n.x, n.y) for n in una.nodes],
                                 [(n.path, n.x, n.y) for n in otra.nodes])
                self.assertEqual([(l.src, l.dst, l.points) for l in una.links],
                                 [(l.src, l.dst, l.points) for l in otra.links])


class IndiceReproducible(unittest.TestCase):
    """Indexar el mismo proyecto en dos intérpretes distintos.

    Es la comprobación de verdad, y la única que no se puede hacer dentro de un
    proceso: la semilla que decide el orden de los conjuntos se fija al arrancar
    Python, así que dos indexados seguidos en la misma ejecución salen iguales
    aunque el código dependa del azar.  Hay que arrancar dos, con semillas
    distintas puestas a mano.
    """

    ARBOL = {
        "app/__init__.py": "",
        "app/uno.py": '"""Uno."""\nclass Alfa:\n    pass\n',
        "app/dos.py": '"""Dos."""\nfrom .uno import Alfa\n'
                      'class Beta(Alfa):\n    pass\n',
        "app/tres.py": '"""Tres."""\nfrom .uno import Alfa\n'
                       'from .dos import Beta\n',
    }

    GUION = ("import sys\n"
             "sys.path.insert(0, {raiz!r})\n"
             "from pathlib import Path\n"
             "from chimera.core.build import build\n"
             "if __name__ == '__main__':\n"
             "    build(Path({proyecto!r}), Path({db!r}))\n")

    def huella(self, db: Path) -> str:
        """Todo el índice, en el orden en que se escribió.

        Sin `order by` a propósito: ordenar al leer taparía justo el desorden
        que se está buscando.
        """
        con = sqlite3.connect(db)
        try:
            digest = hashlib.blake2b(digest_size=8)
            for tabla in ("files", "symbols", "edges"):
                for fila in con.execute(f"SELECT * FROM {tabla}"):
                    digest.update(repr(fila).encode("utf-8"))
            return digest.hexdigest()
        finally:
            con.close()

    def test_dos_indexados_dan_la_misma_base(self):
        taller = Path(tempfile.mkdtemp(prefix="chimera_repro_"))
        # El proyecto va en una carpeta APARTE de los guiones y de las bases:
        # escribiéndolo todo junto, el segundo indexado encuentra el guión del
        # primero y compara dos proyectos distintos.
        carpeta = taller / "proyecto"
        try:
            escribir(carpeta, self.ARBOL)
            huellas = set()
            for semilla in ("0", "31337"):
                db = taller / f"indice_{semilla}.db"
                guion = taller / f"g{semilla}.py"
                guion.write_text(
                    self.GUION.format(raiz=str(RAIZ), proyecto=str(carpeta),
                                      db=str(db)),
                    encoding="utf-8")
                hecho = subprocess.run(
                    [sys.executable, str(guion)],
                    env=dict(os.environ, PYTHONHASHSEED=semilla),
                    capture_output=True, text=True)
                self.assertEqual(hecho.returncode, 0, hecho.stderr[-400:])
                huellas.add(self.huella(db))
            self.assertEqual(len(huellas), 1,
                             "el índice sale distinto en cada ejecución")
        finally:
            shutil.rmtree(taller, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
