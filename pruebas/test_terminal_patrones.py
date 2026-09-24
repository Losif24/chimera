"""
test_terminal_patrones.py — la historia de la terminal: secuencias, rutinas,
patrones entre comillas, el registro y la sesión anterior.
"""
from __future__ import annotations

import json
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from chimera.ui import terminal_suggest as ts


class Patrones(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="chimera_patrones_"))
        self.root = self.home / "proyecto"
        self.root.mkdir()
        self._parches = [mock.patch.object(ts, "_HISTORY_FILE", self.home / "terminal_history.json"),
                         mock.patch.object(ts, "_SESSIONS_FILE", self.home / "terminal_sesiones.json")]
        for p in self._parches:
            p.start()

    def tearDown(self) -> None:
        for p in self._parches:
            p.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def _escribir(self, comandos, desde, paso=20):
        for i, cmd in enumerate(comandos):
            ts.record(str(self.root), cmd, now=desde + i * paso)

    def test_lo_que_sueles_escribir_despues(self):
        ahora = time.time() - 600
        for vuelta in range(3):
            self._escribir(["git add .", "git status"], ahora + vuelta * 100)
        ts.record(str(self.root), "git add .", now=time.time())
        siguiente = [s for s in ts.suggestions(str(self.root)) if s["kind"] == "next"]
        self.assertEqual(siguiente[0]["command"], "git status")

    def test_rutina_de_tres_pasos(self):
        ahora = time.time() - 3600
        for vuelta in range(3):
            self._escribir(["git add .", "git commit -am x", "git push"], ahora + vuelta * 200)
        rutinas = [s for s in ts.suggestions(str(self.root), "pwsh") if s["kind"] == "routine"]
        self.assertEqual(rutinas[0]["command"], "git add . && git commit -am x && git push")

    def test_patron_entre_comillas_deja_el_cursor_dentro(self):
        self._escribir(['git commit -m "uno"', 'git commit -m "dos"'], time.time() - 100)
        patron = [s for s in ts.suggestions(str(self.root)) if s["kind"] == "pattern"][0]
        self.assertEqual(patron["command"], 'git commit -m ""')
        self.assertEqual(patron["back"], 1)
        self.assertEqual(patron["label"], 'git commit -m "…"')

    def test_formato_viejo_se_conserva(self):
        viejo = {ts._key(str(self.root)): {"npm test": [4, time.time()]}}
        ts._HISTORY_FILE.write_text(json.dumps(viejo), encoding="utf-8")
        usados = [s for s in ts.suggestions(str(self.root)) if s["kind"] == "history"]
        self.assertEqual((usados[0]["command"], usados[0]["uses"]), ("npm test", 4))

    def test_registro_y_olvidar(self):
        self._escribir(["dir", "cls"], time.time() - 50)
        self.assertEqual([r["command"] for r in ts.history_log(str(self.root))], ["cls", "dir"])
        ts.forget(str(self.root), "cls")
        self.assertEqual([r["command"] for r in ts.history_log(str(self.root))], ["dir"])

    def test_sesion_anterior_se_toma_una_vez(self):
        ts.save_session(str(self.root), ["PS> dir", "archivo.txt"])
        self.assertEqual(ts.take_session(str(self.root))["lines"], ["PS> dir", "archivo.txt"])
        self.assertEqual(ts.take_session(str(self.root)), {})

    def test_dos_terminales_de_la_misma_carpeta_guardan_las_dos(self):
        ts.save_sessions([{"folder": str(self.root), "lines": ["PS> git status"]},
                          {"folder": str(self.root), "lines": ["PS> npm run dev"]},
                          {"folder": str(self.root), "lines": ["   "]}])
        self.assertEqual(ts.take_session(str(self.root))["lines"], ["PS> git status"])
        self.assertEqual(ts.take_session(str(self.root))["lines"], ["PS> npm run dev"])
        self.assertEqual(ts.take_session(str(self.root)), {})

    def test_lee_la_sesion_guardada_por_la_version_anterior(self):
        viejo = {ts._key(str(self.root)): {"when": time.time(), "lines": ["PS> dir"]}}
        ts._SESSIONS_FILE.write_text(json.dumps(viejo), encoding="utf-8")
        self.assertEqual(ts.take_session(str(self.root))["lines"], ["PS> dir"])
        self.assertEqual(ts.take_session(str(self.root)), {})


if __name__ == "__main__":
    unittest.main()
