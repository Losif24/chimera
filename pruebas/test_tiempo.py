"""
test_tiempo.py — la arquitectura en otro commit: comprobar (CI), comparar, historia y reglas.

Un repositorio git de verdad, de mentira: dos commits, y el segundo mete un ciclo y rompe una
regla.  `git archive` lo lee sin tocarlo, así que la prueba también vigila eso.
"""
from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from chimera.cli.main import main
from chimera.core import tiempo as T
from chimera.core.analysis import reglas as R
from chimera.core.analysis.churn import tendencia

from .util import escribir

GIT = shutil.which("git")


def _git(raiz: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(raiz), *args], check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "p", "GIT_AUTHOR_EMAIL": "p@p",
                        "GIT_COMMITTER_NAME": "p", "GIT_COMMITTER_EMAIL": "p@p"})


class Reglas(unittest.TestCase):
    def test_se_leen_las_dos_formas_y_se_avisa_de_lo_que_no_se_entiende(self):
        reglas, malas = R.analizar("core !-> ui, cli   # nota\nmodel => model\nesto no es una regla\n")
        self.assertEqual([(r.origen, r.prohibe, r.destinos) for r in reglas],
                         [("core", True, ("ui", "cli")), ("model", False, ("model",))])
        self.assertEqual(len(malas), 1)

    def test_prohibido_y_solo_esto(self):
        reglas, _ = R.analizar("core !-> ui\nmodel => util\n")
        pares = [("core/a.py", "ui/b.py"), ("core/a.py", "core/c.py"),
                 ("model/m.py", "util/u.py"), ("model/m.py", "core/a.py")]
        rotas = {(i.src, i.dst) for i in R.infracciones(reglas, pares, {("model/m.py", "core/a.py")})}
        self.assertEqual(rotas, {("core/a.py", "ui/b.py"), ("model/m.py", "core/a.py")})
        seguro = {(i.src, i.dst): i.seguro for i in R.infracciones(reglas, pares, {("model/m.py", "core/a.py")})}
        self.assertFalse(seguro[("model/m.py", "core/a.py")])     # deducida: avisa, no rompe

    def test_comodines(self):
        self.assertTrue(R.casa("**/tests", "src/app/tests/t.py"))
        self.assertTrue(R.casa("core", "core/sub/x.py"))
        self.assertFalse(R.casa("core", "corebis/x.py"))


class Tendencia(unittest.TestCase):
    def test_se_calienta_se_enfria_o_va_a_su_ritmo(self):
        self.assertEqual(tendencia(4, 3, 100, 10), 1)        # esperaba 0,4 y lleva 3
        self.assertEqual(tendencia(30, 0, 100, 10), -1)      # esperaba 3 y lleva 0
        self.assertEqual(tendencia(10, 1, 100, 10), 0)
        self.assertEqual(tendencia(10, 10, 10, 10), 0)       # todo el historial es «reciente»


class BalanceDeCiclos(unittest.TestCase):
    def test_un_ciclo_que_crece_dice_quien_entra(self):
        antes = T.Problemas(ciclos={frozenset({"a", "b"}): True})
        ahora = T.Problemas(ciclos={frozenset({"a", "b", "c"}): True, frozenset({"x", "y"}): False})
        b = T.balance(antes, ahora)
        self.assertEqual(b.ciclos_nuevos, [(("a", "b", "c"), ("c",), 2, True),
                                           (("x", "y"), ("x", "y"), 0, False)])
        self.assertEqual((b.rompe, b.avisos), (1, 1))          # el deducido avisa, no rompe

    def test_uno_que_encoge_no_es_nuevo(self):
        b = T.balance(T.Problemas(ciclos={frozenset("abc"): True}), T.Problemas(ciclos={frozenset("ab"): True}))
        self.assertEqual(b.ciclos_nuevos, [])
        self.assertEqual(b.ciclos_resueltos, [(("a", "b", "c"), ("c",))])


@unittest.skipIf(GIT is None, "sin git")
class EnOtroCommit(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.raiz = Path(tempfile.mkdtemp(prefix="chimera_tiempo_prueba_")).resolve()
        _git(cls.raiz, "init", "-q")
        escribir(cls.raiz, {
            "chimera.reglas": "core !-> ui\n",
            "core/__init__.py": "",
            "core/modelo.py": "X = 1\n",
            "core/reglas.py": "from core import modelo\n",
            "ui/__init__.py": "",
            "ui/vista.py": "from core import modelo\n",
        })
        _git(cls.raiz, "add", "-A")
        _git(cls.raiz, "commit", "-q", "-m", "primero")
        # El segundo: core tira de ui (regla rota) y modelo ↔ reglas se enredan (ciclo).
        escribir(cls.raiz, {
            "core/modelo.py": "from core import reglas\nX = 1\n",
            "core/reglas.py": "from core import modelo\nfrom ui import vista\n",
        })
        _git(cls.raiz, "add", "-A")
        _git(cls.raiz, "commit", "-q", "-m", "segundo")

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.raiz, ignore_errors=True)

    def orden(self, *args: str) -> tuple[int, str]:
        salida = io.StringIO()
        with redirect_stdout(salida), redirect_stderr(io.StringIO()):
            codigo = main(list(args))
        return codigo, salida.getvalue()

    def test_indexar_otro_commit_no_toca_el_repositorio(self):
        estado = subprocess.run(["git", "-C", str(self.raiz), "status", "--porcelain"],
                                capture_output=True, text=True).stdout
        with T.indexado(self.raiz, "HEAD~1") as vista:
            self.assertIn("core/reglas.py", vista.by_path)
            self.assertEqual(vista.graph.cycles, [])
        self.assertEqual(subprocess.run(["git", "-C", str(self.raiz), "status", "--porcelain"],
                                        capture_output=True, text=True).stdout, estado)

    def test_comprobar_contra_el_commit_anterior_falla(self):
        codigo, texto = self.orden("comprobar", str(self.raiz), "--contra", "HEAD~1")
        self.assertEqual(codigo, 1)
        self.assertIn("ciclo nuevo", texto)
        self.assertIn("regla «core !-> ui»", texto)

    def test_la_linea_base_acepta_lo_que_hay(self):
        base = self.raiz / ".chimera" / "linea_base.json"
        try:
            self.assertEqual(self.orden("comprobar", str(self.raiz))[0], 1)       # sin base: cuenta todo
            self.assertEqual(self.orden("comprobar", str(self.raiz), "--linea-base")[0], 0)
            datos = json.loads(base.read_text(encoding="utf-8"))
            self.assertEqual(datos["reglas"], [["core !-> ui", "core/reglas.py", "ui/vista.py"]])
            self.assertEqual(self.orden("comprobar", str(self.raiz))[0], 0)       # nada nuevo
        finally:
            shutil.rmtree(self.raiz / ".chimera", ignore_errors=True)

    def test_historia_una_foto_por_commit_y_guardada(self):
        cache = self.raiz.parent / (self.raiz.name + "_cache")
        try:
            fotos = T.historia(self.raiz, 5, cache, "prueba")
            self.assertEqual([f.asunto for f in fotos], ["primero", "segundo"])
            self.assertEqual([f.ciclos for f in fotos], [0, 1])
            self.assertEqual(len(list(cache.glob("*.json"))), 2)
            # La segunda vez sale de la caché: el mismo resultado sin indexar.
            self.assertEqual(T.historia(self.raiz, 5, cache, "prueba"), fotos)
        finally:
            shutil.rmtree(cache, ignore_errors=True)

    def test_la_grafica_de_la_historia(self):
        from chimera.render.charts import MEDIDAS, evolucion
        fotos = [T.Foto("a" * 40, 1_750_000_000, "primero", archivos=5, ciclos=0),
                 T.Foto("b" * 40, 1_750_086_400, "segundo", archivos=5, ciclos=1)]
        escena = evolucion(fotos, "prueba")
        self.assertEqual(len(escena.links), len(MEDIDAS))             # un tramo por medida
        textos = {l.text for l in escena.labels}
        self.assertIn("segundo", textos)
        self.assertIn("+1", textos)
        # Sin fotos, el esqueleto: las mismas filas, vacías, y el aviso en medio.
        vacia = evolucion([], "prueba", aviso="Sin historial de git.")
        self.assertIn("Sin historial de git.", {l.text for l in vacia.labels})
        self.assertEqual(len(vacia.frames), len(MEDIDAS))
        self.assertEqual(len(vacia.links), 0)


if __name__ == "__main__":
    unittest.main()
