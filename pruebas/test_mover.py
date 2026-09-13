"""
test_mover.py — mover un archivo a otra capa, reescribiendo sólo lo que se
puede reescribir con confianza.

La aritmética (`_climb_and_segments`/`_new_dotted`/`_new_pathlike`) es el
inverso exacto de `ImportResolver._relative_route`/el paso 2 de `resolve()`
—ver `test_resolve.py`—, así que cada caso de aquí se comprueba contra un
caso ya existente allí: si `.model` desde `chimera/core/build.py` resuelve
a `chimera/core/model.py` (ya probado), entonces reconstruirlo al revés
—desde `chimera/core` hacia `chimera/core/model`— tiene que devolver
exactamente `.model`, letra por letra.
"""
from __future__ import annotations

import unittest

from chimera.core.analysis.mover import (
    _climb_and_segments, _new_dotted, _new_pathlike, _route)

from .util import ProyectoTemporal


class Aritmetica(unittest.TestCase):
    """Los mismos casos que `test_resolve.py`, invertidos."""

    def test_mismo_directorio_no_sube_nada(self):
        self.assertEqual(_climb_and_segments("chimera/core", "chimera/core/model"),
                         (0, ["model"]))

    def test_un_nivel_de_diferencia(self):
        self.assertEqual(
            _climb_and_segments("chimera/core/scan", "chimera/core/model"),
            (1, ["model"]))

    def test_sin_nada_en_comun_sube_todo_lo_de_origen(self):
        self.assertEqual(_climb_and_segments("a/b/c", "x/y"), (3, ["x", "y"]))

    # ── el mismo caso, para `.model` / `..model` de verdad ──────────────────
    def test_new_dotted_es_el_inverso_de_un_punto(self):
        """`.model` desde `chimera/core/build.py` resuelve a
        `chimera/core/model.py` (`test_resolve.py`); al revés:"""
        self.assertEqual(_new_dotted("chimera/core", "chimera/core/model"), ".model")

    def test_new_dotted_es_el_inverso_de_dos_puntos(self):
        """`..model` desde `chimera/core/scan/scanner.py` resuelve igual —
        `test_resolve.py::test_relativo_de_dos_puntos_sube_uno`—."""
        self.assertEqual(
            _new_dotted("chimera/core/scan", "chimera/core/model"), "..model")

    def test_new_dotted_con_dos_segmentos_de_resto(self):
        self.assertEqual(_new_dotted("app/ui", "app/core/util"), "..core.util")

    def test_new_dotted_subiendo_dos_niveles(self):
        self.assertEqual(_new_dotted("a/b/c", "a/x"), "...x")

    def test_new_pathlike_mismo_directorio_lleva_punto_barra(self):
        self.assertEqual(_new_pathlike("ui", "ui/utils"), "./utils")

    def test_new_pathlike_sube_un_nivel(self):
        self.assertEqual(_new_pathlike("ui/paneles", "ui/lib/x"), "../lib/x")

    def test_route_quita_la_extension(self):
        self.assertEqual(_route("core/util.py"), "core/util")

    def test_route_deja_igual_lo_que_no_tiene_extension(self):
        self.assertEqual(_route("core/Makefile"), "core/Makefile")


class PlanDeMover(ProyectoTemporal):

    archivos = {
        "core/__init__.py": "",
        "ui/__init__.py": "",
        "core/helper.py": "def h():\n    return 1\n",
        "core/util.py": (
            "from .helper import h\n"
            "\n"
            "def ayudar():\n"
            "    return h() + 1\n"
        ),
        "core/usa_relativo.py": (
            "from .util import ayudar\n"
            "\n"
            "def x():\n"
            "    return ayudar()\n"
        ),
        "ui/usa_absoluto.py": (
            "from core.util import ayudar\n"
            "\n"
            "def y():\n"
            "    return ayudar()\n"
        ),
    }

    def test_rechaza_archivo_desconocido(self):
        plan = self.vista.move_plan("no/existe.py", "otra")
        self.assertFalse(plan.ok)

    def test_rechaza_capa_vacia(self):
        plan = self.vista.move_plan("core/util.py", "  ")
        self.assertFalse(plan.ok)

    def test_rechaza_la_misma_capa(self):
        plan = self.vista.move_plan("core/util.py", "core")
        self.assertFalse(plan.ok)

    def test_calcula_la_ruta_nueva(self):
        plan = self.vista.move_plan("core/util.py", "otra")
        self.assertTrue(plan.ok, plan.error)
        self.assertEqual(plan.new_path, "otra/util.py")

    def test_reescribe_el_import_relativo_de_quien_lo_usa(self):
        plan = self.vista.move_plan("core/util.py", "otra")
        rewrite = next((r for r in plan.rewrites
                        if r.path == "core/usa_relativo.py"), None)
        self.assertIsNotNone(rewrite)
        self.assertEqual(rewrite.before, "from .util import ayudar")
        self.assertEqual(rewrite.after, "from ..otra.util import ayudar")

    def test_reescribe_el_propio_import_del_archivo_que_se_mueve(self):
        """`core/util.py` importaba `.helper` como vecino; al mudarse a
        `otra/`, `helper.py` deja de ser el vecino y el import tiene que
        subir un nivel más."""
        plan = self.vista.move_plan("core/util.py", "otra")
        rewrite = next((r for r in plan.rewrites if r.path == "core/util.py"), None)
        self.assertIsNotNone(rewrite)
        self.assertEqual(rewrite.before, "from .helper import h")
        self.assertEqual(rewrite.after, "from ..core.helper import h")

    def test_el_import_absoluto_no_se_toca_solo(self):
        """`from core.util import ayudar` no empieza por un punto ni por
        `./` — no es de los dos estilos que se reescriben con confianza—:
        tiene que salir en `manual`, no en `rewrites`."""
        plan = self.vista.move_plan("core/util.py", "otra")
        self.assertIn("ui/usa_absoluto.py", plan.manual)
        self.assertNotIn("ui/usa_absoluto.py",
                         {r.path for r in plan.rewrites})

    def test_no_escribe_nada_en_disco(self):
        antes = (self.vista.root / "core/usa_relativo.py").read_text(encoding="utf-8")
        self.vista.move_plan("core/util.py", "otra")
        despues = (self.vista.root / "core/usa_relativo.py").read_text(encoding="utf-8")
        self.assertEqual(antes, despues)
        self.assertTrue((self.vista.root / "core/util.py").exists())


class MoverAplicado(ProyectoTemporal):
    """Aparte, con su propio proyecto: `apply_move` SÍ escribe y borra de
    verdad —mismo motivo que `RenombradoAplicado` en `test_referencias.py`—.
    """

    archivos = {
        "core/__init__.py": "",
        "ui/__init__.py": "",
        "core/util.py": "def ayudar():\n    return 1\n",
        "core/usa_relativo.py": (
            "from .util import ayudar\n"
            "\n"
            "def x():\n"
            "    return ayudar()\n"
        ),
    }

    def test_apply_move_mueve_el_archivo_y_reescribe_a_quien_lo_usa(self):
        resultado = self.vista.apply_move("core/util.py", "otra")
        self.assertTrue(resultado.ok, resultado.error)
        self.assertEqual(resultado.new_path, "otra/util.py")
        self.assertIn("otra/util.py", resultado.changed_paths)
        self.assertIn("core/usa_relativo.py", resultado.changed_paths)

        self.assertFalse((self.vista.root / "core/util.py").exists())
        self.assertTrue((self.vista.root / "otra/util.py").exists())

        nuevo_uso = (self.vista.root / "core/usa_relativo.py").read_text(encoding="utf-8")
        primera_linea = nuevo_uso.splitlines()[0]
        self.assertEqual(primera_linea, "from ..otra.util import ayudar")


if __name__ == "__main__":
    unittest.main()
