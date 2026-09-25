"""
test_pestanas_restauradas.py — las pestañas de CODE de cada proyecto (`ui/sesion_code.py`).

Lo que se guarda por proyecto o carpeta, lo que se descarta al volver (archivos borrados) y
que la pestaña activa y la de cada mitad sigan apuntando a la suya aunque falte alguna.
"""
from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from chimera.core.store import registry
from chimera.ui import sesion_code as S

from .util import escribir


class SesionDeCode(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="chimera_sesion_home_"))
        self.raiz = escribir(Path(tempfile.mkdtemp(prefix="chimera_sesion_")),
                             {"a.py": "a\n", "b.py": "b\n", "sub/c.py": "c\n"}).as_posix()
        self._home = mock.patch.object(registry, "HOME", self.home)
        self._home.start()

    def tearDown(self) -> None:
        self._home.stop()
        shutil.rmtree(self.home, ignore_errors=True)
        shutil.rmtree(self.raiz, ignore_errors=True)

    def pestana(self, nombre: str, grupo: int = 0, linea: int = 1) -> dict:
        return {"ruta": f"{self.raiz}/{nombre}", "grupo": grupo, "linea": linea, "col": 3, "arriba": 1}

    def test_guarda_y_devuelve_por_proyecto(self):
        S.guardar("project:X", {"pestanas": [self.pestana("a.py", linea=12), self.pestana("sub/c.py", 1)],
                                "activa": 1, "visibles": [0, 1], "division": 0.4})
        S.guardar("project:Y", {"pestanas": [self.pestana("b.py")], "activa": 0, "visibles": [0, -1]})
        x = S.leer("project:X")
        self.assertEqual([p["ruta"].rsplit("/", 1)[-1] for p in x["pestanas"]], ["a.py", "c.py"])
        self.assertEqual((x["pestanas"][0]["linea"], x["pestanas"][0]["col"]), (12, 3))
        self.assertEqual((x["activa"], x["visibles"], x["division"]), (1, [0, 1], 0.4))
        self.assertEqual(x["pestanas"][1]["grupo"], 1)
        self.assertEqual(len(S.leer("project:Y")["pestanas"]), 1)
        self.assertEqual(S.leer("project:Z")["pestanas"], [])

    def test_lo_borrado_se_omite_y_los_indices_siguen_a_su_pestana(self):
        S.guardar("folder:" + self.raiz, {"pestanas": [self.pestana("a.py"), self.pestana("b.py"),
                                                        self.pestana("sub/c.py", 1)],
                                          "activa": 2, "visibles": [1, 2]})
        Path(self.raiz, "a.py").unlink()
        s = S.leer("folder:" + self.raiz)
        self.assertEqual([p["ruta"].rsplit("/", 1)[-1] for p in s["pestanas"]], ["b.py", "c.py"])
        self.assertEqual((s["activa"], s["visibles"]), (1, [0, 1]))
        Path(self.raiz, "sub/c.py").unlink()
        s = S.leer("folder:" + self.raiz)
        self.assertEqual((s["activa"], s["visibles"]), (-1, [0, -1]))

    def test_la_misma_carpeta_escrita_de_otra_forma_es_la_misma_sesion(self):
        S.guardar("folder:" + self.raiz, {"pestanas": [self.pestana("a.py")], "activa": 0})
        otra = self.raiz.replace("/", "\\")
        otra = otra[0].swapcase() + otra[1:]
        self.assertEqual(len(S.leer("folder:" + otra)["pestanas"]), 1)

    def test_datos_raros_no_rompen_nada(self):
        S.guardar("project:X", {"pestanas": [{"ruta": ""}, "no", {"ruta": f"{self.raiz}/a.py", "linea": "x",
                                                                    "grupo": 7}],
                                "activa": "?", "visibles": None, "division": 9})
        s = S.leer("project:X")
        self.assertEqual(s["pestanas"], [{"ruta": f"{self.raiz}/a.py", "grupo": 0, "linea": 1, "col": 1,
                                          "arriba": 1}])
        self.assertEqual((s["activa"], s["visibles"], s["division"]), (-1, [-1, -1], 0.85))
        (self.home / "sesion_code.json").write_text("{roto", encoding="utf-8")
        self.assertEqual(S.leer("project:X")["pestanas"], [])

    def test_sin_cambios_no_se_reescribe_y_las_viejas_se_olvidan(self):
        datos = {"pestanas": [self.pestana("a.py")], "activa": 0, "visibles": [0, -1]}
        S.guardar("project:X", datos)
        hora = json.loads((self.home / "sesion_code.json").read_text(encoding="utf-8"))["project:X"]["hora"]
        S.guardar("project:X", datos)
        guardado = json.loads((self.home / "sesion_code.json").read_text(encoding="utf-8"))
        self.assertEqual(guardado["project:X"]["hora"], hora)
        with mock.patch.object(S, "MAX_SESIONES", 3):
            for n in range(5):
                S.guardar(f"project:P{n}", datos)
        guardado = json.loads((self.home / "sesion_code.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(guardado), ["project:P2", "project:P3", "project:P4"])

    def test_cerrar_todas_tambien_se_recuerda(self):
        S.guardar("project:X", {"pestanas": [self.pestana("a.py")], "activa": 0})
        S.guardar("project:X", {"pestanas": [], "activa": -1})
        self.assertEqual(S.leer("project:X")["pestanas"], [])


if __name__ == "__main__":
    unittest.main()
