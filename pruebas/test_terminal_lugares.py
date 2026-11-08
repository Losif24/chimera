"""
test_terminal_lugares.py — lo que recuerda Chimera Terminal: carpetas recientes,
favoritas y los comandos de todas las carpetas juntos.

Cada prueba con su HOME aparte (los archivos se parchean): nunca toca los de verdad.
"""
from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from chimera.ui import terminal_complete, terminal_lugares as tl, terminal_suggest


class Lugares(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="chimera_lugares_"))
        self.a = self.home / "a"
        self.b = self.home / "b"
        self.a.mkdir()
        self.b.mkdir()
        self._parches = [mock.patch.object(tl, "_ARCHIVO", self.home / "terminal_lugares.json"),
                         mock.patch.object(terminal_complete, "_DIRS_FILE", self.home / "terminal_dirs.json"),
                         mock.patch.object(terminal_suggest, "_HISTORY_FILE", self.home / "terminal_history.json")]
        for parche in self._parches:
            parche.start()

    def tearDown(self) -> None:
        for parche in self._parches:
            parche.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def test_la_ultima_carpeta_va_primero_y_cuenta_las_veces(self):
        tl.apuntar(str(self.a), ahora=100)
        tl.apuntar(str(self.b), ahora=200)
        tl.apuntar(str(self.a), ahora=300)
        fichas = tl.carpetas()
        self.assertEqual([f["nombre"] for f in fichas], ["a", "b"])
        self.assertEqual(fichas[0]["veces"], 2)
        self.assertTrue(fichas[0]["existe"])

    def test_lo_que_no_es_carpeta_no_se_apunta(self):
        tl.apuntar(str(self.home / "no_existe"))
        tl.apuntar("")
        self.assertEqual(tl.carpetas(), [])

    def test_favoritas_y_olvidar(self):
        tl.apuntar(str(self.a), ahora=100)
        tl.fijar(str(self.b), True)
        self.assertEqual([f["nombre"] for f in tl.favoritas()], ["b"])
        self.assertFalse(tl.carpetas()[0]["favorita"])
        tl.fijar(str(self.b), False)
        self.assertEqual(tl.favoritas(), [])
        tl.olvidar(str(self.a))
        self.assertEqual(tl.carpetas(), [])

    def test_inicial_salta_las_que_ya_no_existen(self):
        tl.apuntar(str(self.a), ahora=100)
        tl.apuntar(str(self.b), ahora=200)
        shutil.rmtree(self.b)
        self.assertEqual(Path(tl.inicial()), self.a)

    def test_la_primera_vez_siembra_con_las_de_code(self):
        (self.home / "terminal_dirs.json").write_text(json.dumps({"raiz": [str(self.a)]}), encoding="utf-8")
        self.assertEqual([Path(f["ruta"]) for f in tl.carpetas()], [self.a])

    def test_un_archivo_roto_no_rompe(self):
        (self.home / "terminal_lugares.json").write_text("{roto", encoding="utf-8")
        self.assertEqual(tl.carpetas(), [])
        tl.apuntar(str(self.a))
        self.assertEqual(len(tl.carpetas()), 1)

    def test_comandos_de_todas_las_raices_sin_repetir(self):
        terminal_suggest.record(str(self.a), "git status", str(self.a), now=100)
        terminal_suggest.record(str(self.b), "npm test", str(self.b), now=200)
        terminal_suggest.record(str(self.b), "git status", str(self.b), now=300)
        filas = tl.comandos()
        self.assertEqual([c["command"] for c in filas], ["git status", "npm test"])
        self.assertEqual(filas[0]["veces"], 2)
        self.assertEqual(Path(filas[0]["carpeta"]), self.b)
        self.assertEqual(filas[0]["nombreCarpeta"], "b")


if __name__ == "__main__":
    unittest.main()
