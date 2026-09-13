"""
test_diagnosticos.py — violaciones de capas y ciclos en su línea, y las
líneas que cambiaron según git.

Para lo de git: igual que `test_riesgo.py` no monta un repositorio de
mentira para probar `risk_hotspots()` —le basta un diccionario de commits a
mano—, aquí no se monta uno para probar `_parse_hunks()`: es una función
pura sobre el texto que ya devuelve `git diff --unified=0`, y ese texto se
puede escribir a mano tal cual sale, sin `git init` de por medio.
"""
from __future__ import annotations

import unittest
from pathlib import Path

from chimera.core.analysis.churn import _parse_hunks, git_line_changes

from .util import ProyectoTemporal


class Diagnosticos(ProyectoTemporal):

    # `core` acaba por debajo de `ui` en el orden de capas: dos archivos de
    # `ui` importan de `core` (tráfico hacia dentro) y sólo uno de `core`
    # importa de `ui` —ese uno, `roto.py`, es la violación—. `a.py`/`b.py`
    # se importan entre sí dentro de la MISMA capa: un ciclo sin violación,
    # para comprobar que las dos cosas no se confunden entre sí.
    archivos = {
        "core/__init__.py": "",
        "ui/__init__.py": "",
        "core/util.py": "def ayudar():\n    return 1\n",
        "core/motor.py": "class Motor:\n    def arrancar(self):\n        return 1\n",
        "ui/pantalla.py": (
            "from core.util import ayudar\n"
            "from core.motor import Motor\n"
            "\n"
            "class Pantalla:\n"
            "    def mostrar(self):\n"
            "        return ayudar() + Motor().arrancar()\n"
        ),
        "core/roto.py": (
            "from ui.pantalla import Pantalla\n"
            "\n"
            "def usar_pantalla():\n"
            "    return Pantalla()\n"
        ),
        "core/a.py": (
            "from core.b import cosa_b\n"
            "\n"
            "def cosa_a():\n"
            "    return cosa_b()\n"
        ),
        "core/b.py": (
            "from core.a import cosa_a\n"
            "\n"
            "def cosa_b():\n"
            "    return 1\n"
        ),
    }

    def test_violacion_de_capas_se_marca_en_la_linea_del_import(self):
        diags = self.vista.file_diagnostics("core/roto.py")
        self.assertEqual(len(diags), 1)
        self.assertEqual(diags[0].line, 1)
        self.assertEqual(diags[0].kinds, ("capa",))
        self.assertIn("core", diags[0].message)
        self.assertIn("ui", diags[0].message)

    def test_el_lado_que_no_rompe_nada_no_sale(self):
        """`ui/pantalla.py` es a quien apunta la violación, no quien la
        comete: sus propios imports —hacia `core`— van en el sentido
        correcto."""
        self.assertEqual(self.vista.file_diagnostics("ui/pantalla.py"), [])

    def test_ciclo_se_marca_en_las_dos_puntas_sin_violacion_de_capas(self):
        for path in ("core/a.py", "core/b.py"):
            diags = self.vista.file_diagnostics(path)
            self.assertEqual(len(diags), 1, path)
            self.assertEqual(diags[0].kinds, ("ciclo",), path)
            self.assertEqual(diags[0].line, 1, path)

    def test_sin_violaciones_ni_ciclos_sale_vacio(self):
        self.assertEqual(self.vista.file_diagnostics("core/util.py"), [])

    def test_archivo_fuera_del_indice_sale_vacio_sin_reventar(self):
        self.assertEqual(self.vista.file_diagnostics("no/existe.py"), [])

    def test_project_diagnostics_junta_todo_el_proyecto(self):
        proyecto = self.vista.project_diagnostics()
        paths = {d.path for d in proyecto}
        self.assertEqual(paths, {"core/roto.py", "core/a.py", "core/b.py"})
        violacion = next(d for d in proyecto if d.path == "core/roto.py")
        self.assertEqual(violacion.kinds, ("capa",))

    def test_project_diagnostics_coincide_con_file_diagnostics(self):
        """Lo que junta `project_diagnostics` no puede decir algo distinto
        de lo que ya dice `file_diagnostics` archivo a archivo — son el
        mismo cálculo, uno recorre y el otro no."""
        proyecto = {d.path for d in self.vista.project_diagnostics()}
        con_avisos = {p for p in self.vista.by_path
                     if self.vista.file_diagnostics(p)}
        self.assertEqual(proyecto, con_avisos)


class CambiosDeGit(unittest.TestCase):

    def test_una_carpeta_sin_git_no_revienta(self):
        self.assertEqual(git_line_changes(Path("Z:/esto/no/existe"), "x.py"), {})

    def test_insercion_pura_marca_added(self):
        # `-10,0` — nada se borró — `+11,3` — tres líneas nuevas desde la 11.
        diff = "@@ -10,0 +11,3 @@\n+a\n+b\n+c\n"
        self.assertEqual(_parse_hunks(diff), {11: "added", 12: "added", 13: "added"})

    def test_modificacion_marca_modified(self):
        diff = "@@ -5,2 +5,2 @@\n-vieja\n-otra\n+nueva\n+otra2\n"
        self.assertEqual(_parse_hunks(diff), {5: "modified", 6: "modified"})

    def test_borrado_puro_marca_removed_sobre_la_linea_de_encima(self):
        # `+7,0` — nada queda en el archivo nuevo en ese punto.
        diff = "@@ -8,2 +7,0 @@\n-fuera1\n-fuera2\n"
        self.assertEqual(_parse_hunks(diff), {7: "removed"})

    def test_una_sola_linea_sin_coma_cuenta_como_una(self):
        # Sin `,cuenta`, git da por hecho que es exactamente una línea.
        diff = "@@ -3 +3 @@\n-x\n+y\n"
        self.assertEqual(_parse_hunks(diff), {3: "modified"})

    def test_varios_tramos_se_acumulan(self):
        diff = "@@ -1,0 +1,1 @@\n+nueva\n@@ -10,1 +11,1 @@\n-vieja\n+nueva2\n"
        self.assertEqual(_parse_hunks(diff), {1: "added", 11: "modified"})

    def test_texto_sin_cabeceras_no_encuentra_nada(self):
        self.assertEqual(_parse_hunks("diff --git a/x.py b/x.py\nindex 111..222\n"), {})


if __name__ == "__main__":
    unittest.main()
