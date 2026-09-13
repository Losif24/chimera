"""
test_riesgo.py — cruzar el grafo con el historial de git.

`git_churn()` en sí —parsear la salida real de `git log`— ya se comprobó a
mano contra el propio repositorio de chimera y contra un proyecto externo
de verdad; lo que se prueba aquí es lo que no depende de tener un
repositorio git de mentira a mano: que una carpeta que no lo es no revienta,
y que la fórmula del riesgo —`risk_hotspots()`, una función pura sobre un
grafo y un diccionario de commits— hace lo que dice.  El grafo y los
`FileRow` salen del mismo camino de siempre (`ProyectoTemporal`, indexado de
verdad): fabricarlos a mano habría significado adivinar los nombres de
columna de `sqlite3.Row`, que es justo el acoplamiento que `FileRow` existe
para esconder.
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from chimera.core.analysis.churn import git_churn
from chimera.core.analysis.metrics import risk_hotspots

from .util import ProyectoTemporal


class SinGit(unittest.TestCase):
    """Una carpeta cualquiera, sin `.git`: la respuesta es «no se sabe»,
    nunca un reventón."""

    def test_una_carpeta_sin_git_no_revienta(self):
        with tempfile.TemporaryDirectory(prefix="chimera_sin_git_") as carpeta:
            self.assertEqual(git_churn(Path(carpeta)), {})

    def test_una_carpeta_que_no_existe_tampoco(self):
        self.assertEqual(git_churn(Path("Z:/esto/no/existe/de/verdad")), {})


class FormulaDelRiesgo(ProyectoTemporal):
    """`risk_hotspots()` es una función pura: grafo real + churn inventado
    adentro, lista ordenada afuera.  No hace falta un `.git` de verdad para
    probar la fórmula, sólo un proyecto indexado —eso ya lo da
    `ProyectoTemporal`— y un diccionario de commits que sí se controla.

    `nucleo.py`: de él dependen los tres `uso*.py` y apenas cambia -> un
    cimiento.  `medio.py`: nadie más depende de él, pero cambia muchísimo ->
    ruido de un rincón.  Entre los dos no hay cruce que valga la pena vigilar
    —y eso también es parte de lo que se comprueba.
    """

    archivos = {
        "app/__init__.py": "",
        "app/nucleo.py": '"""Núcleo."""\ndef algo():\n    return 1\n',
        "app/medio.py": '"""Medio."""\nfrom .nucleo import algo\n',
        "app/uso1.py": "from .nucleo import algo\n",
        "app/uso2.py": "from .nucleo import algo\n",
        "app/uso3.py": "from .nucleo import algo\n",
    }

    def test_el_que_mas_fan_in_y_mas_commits_tiene_gana(self):
        churn = {"app/nucleo.py": 1, "app/medio.py": 20}
        salida = risk_hotspots(self.vista.files, self.vista.graph, churn)
        self.assertEqual(salida[0].path, "app/nucleo.py")
        fan_in = self.vista.graph.fan_in.get("app/nucleo.py", 0)
        self.assertEqual(salida[0].risk, fan_in * 1)
        self.assertGreater(salida[0].risk, salida[1].risk)

    def test_lo_que_no_tiene_historial_no_sale(self):
        """Sin commits no hay señal que cruzar: no es riesgo, es silencio."""
        churn = {"app/nucleo.py": 3}
        salida = risk_hotspots(self.vista.files, self.vista.graph, churn)
        rutas = {r.path for r in salida}
        self.assertEqual(rutas, {"app/nucleo.py"})

    def test_sin_historial_de_nadie_la_lista_sale_vacia(self):
        self.assertEqual(risk_hotspots(self.vista.files, self.vista.graph, {}), [])


if __name__ == "__main__":
    unittest.main()
