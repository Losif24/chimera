"""
test_atajos.py — los atajos de CODE: de fábrica, cambiados y guardados.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt                                 # noqa: E402
from PySide6.QtGui import QGuiApplication                     # noqa: E402

_app = QGuiApplication.instance() or QGuiApplication([])

from chimera.core.store import registry                       # noqa: E402
from chimera.ui import atajos                                 # noqa: E402


class Atajos(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="chimera_atajos_"))
        self._parche = mock.patch.object(registry, "HOME", self.home)
        self._parche.start()

    def tearDown(self) -> None:
        self._parche.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def test_la_terminal_con_ctrl_mayus_enye(self):
        self.assertEqual(atajos.vigentes()["terminal.alternar"], ["Ctrl+Shift+Ñ"])

    def test_el_arbol_con_ctrl_b_sin_chocar_con_otro(self):
        vigentes = atajos.vigentes()
        self.assertEqual(vigentes["vista.arbol"], ["Ctrl+B"])
        self.assertEqual([accion for accion, secuencias in vigentes.items() if "Ctrl+B" in secuencias], ["vista.arbol"])

    def test_ninguna_combinacion_de_fabrica_esta_en_dos_acciones(self):
        dueno = {}
        for accion, (_grupo, _texto, secuencias) in atajos.FABRICA.items():
            for secuencia in secuencias:
                self.assertNotIn(secuencia, dueno, f"{secuencia}: {accion} y {dueno.get(secuencia)}")
                dueno[secuencia] = accion

    def test_la_llave_pareja_y_la_siguiente_aparicion(self):
        vigentes = atajos.vigentes()
        self.assertEqual(vigentes["codigo.parejaLlave"], ["Ctrl+Shift+\\"])
        self.assertEqual(vigentes["cursor.siguiente"], ["Ctrl+Alt+D"])

    def test_normalizar(self):
        self.assertEqual(atajos.normalizar(" ctrl+shift+ñ "), "Ctrl+Shift+Ñ")
        self.assertEqual(atajos.normalizar("ctrl+k, ctrl+o"), "Ctrl+K, Ctrl+O")

    def test_la_pulsacion_como_texto(self):
        modificadores = (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier).value
        self.assertEqual(atajos.texto_tecla(Qt.Key.Key_Ntilde.value, modificadores), "Ctrl+Shift+Ñ")

    def test_cambiar_se_guarda_solo_la_diferencia(self):
        self.assertEqual(atajos.cambiar("terminal.alternar", "ctrl+alt+t"), "")
        self.assertEqual(atajos.vigentes()["terminal.alternar"], ["Ctrl+Alt+T"])
        guardado = json.loads(atajos.archivo().read_text(encoding="utf-8"))
        self.assertEqual(guardado, {"terminal.alternar": ["Ctrl+Alt+T"]})
        self.assertTrue(next(a for a in atajos.lista() if a["id"] == "terminal.alternar")["cambiado"])

    def test_una_combinacion_ocupada_se_le_quita_a_la_otra(self):
        quitada = atajos.cambiar("terminal.alternar", "Ctrl+S")
        self.assertEqual(quitada, atajos.FABRICA["archivo.guardar"][1])
        self.assertEqual(atajos.vigentes()["archivo.guardar"], [])
        self.assertEqual(atajos.vigentes()["terminal.alternar"], ["Ctrl+S"])

    def test_restablecer_una_o_todas(self):
        atajos.cambiar("terminal.alternar", "Ctrl+Alt+T")
        atajos.cambiar("archivo.guardar", "F5")
        atajos.restablecer("archivo.guardar")
        self.assertEqual(atajos.vigentes()["archivo.guardar"], ["Ctrl+S"])
        self.assertEqual(atajos.vigentes()["terminal.alternar"], ["Ctrl+Alt+T"])
        atajos.restablecer()
        self.assertEqual(atajos.vigentes(), {k: v[2] for k, v in atajos.FABRICA.items()})

    def test_un_archivo_roto_o_ajeno_no_rompe_nada(self):
        atajos.archivo().write_text('{"no.existe": ["F1"], "archivo.guardar": "F5"', encoding="utf-8")
        self.assertEqual(atajos.vigentes()["archivo.guardar"], ["Ctrl+S"])
        atajos.archivo().write_text('{"no.existe": ["F1"], "archivo.guardar": "F5"}', encoding="utf-8")
        self.assertEqual(atajos.vigentes()["archivo.guardar"], ["Ctrl+S"])
        self.assertNotIn("no.existe", atajos.vigentes())


if __name__ == "__main__":
    unittest.main()
