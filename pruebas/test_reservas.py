"""
test_reservas.py — cuántas apps deja preparadas el launcher según la memoria (`ui/reservas.py`).
"""
from __future__ import annotations

import unittest

from chimera import apps
from chimera.ui import reservas
from chimera.ui.reservas import COSTE_MB, HOLGURA_MB, SUELO_MB, planear

TODAS = ["code", "analysis", "db", "r"]


class Plan(unittest.TestCase):
    def test_cada_app_del_launcher_tiene_coste(self):
        self.assertEqual(set(COSTE_MB), set(apps.VENTANAS))

    def test_equipo_justo_no_prepara_ninguna(self):
        self.assertEqual(planear(TODAS, disponible_mb=1800, total_mb=4096), [])

    def test_equipo_holgado_las_prepara_todas_en_orden(self):
        self.assertEqual(planear(["db", *TODAS], disponible_mb=12000, total_mb=16384), ["db", "code", "analysis", "r"])

    def test_reparte_por_prioridad_mientras_quepan(self):
        disponible = SUELO_MB + COSTE_MB["code"] + HOLGURA_MB + 10
        self.assertEqual(planear(TODAS, disponible, total_mb=6000), ["code"])

    def test_una_activa_no_se_suelta_por_la_holgura(self):
        # Con CODE ya preparado, lo libre ya lo descuenta: se sigue quedando aunque
        # no quepa otra vez la holgura de arrancarlo.
        disponible = SUELO_MB + 50
        self.assertEqual(planear(["code"], disponible, total_mb=6000, activas={"code"}), ["code"])
        self.assertEqual(planear(["code"], disponible, total_mb=6000), [])

    def test_bajo_el_suelo_se_suelta(self):
        self.assertEqual(planear(["code"], SUELO_MB - COSTE_MB["code"] - 1, 6000, activas={"code"}), [])

    def test_roles_desconocidos_y_repetidos_no_cuentan(self):
        self.assertEqual(planear(["launcher", "code", "code"], 12000, 16384), ["code"])

    def test_memoria_del_sistema(self):
        disponible, total = reservas.memoria()
        self.assertGreater(total, 0)
        self.assertLessEqual(disponible, total)


if __name__ == "__main__":
    unittest.main()
