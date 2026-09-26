"""
test_iconos.py — los iconos que pide la interfaz existen, y el de la quimera (una
imagen, no trazos) se tiñe del color que se pida como todos los demás.
"""
from __future__ import annotations

import os
import re
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QColor, QGuiApplication                 # noqa: E402

_app = QGuiApplication.instance() or QGuiApplication([])

from chimera.render import icons                                  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]


class Iconos(unittest.TestCase):
    def test_la_quimera_se_tine(self):
        imagen = icons.render("quimera", 16, "#E8B339", 2.0)
        opacos = [imagen.pixelColor(x, y) for x in range(imagen.width()) for y in range(imagen.height())
                  if imagen.pixelColor(x, y).alpha() > 200]
        self.assertGreater(len(opacos), 40)
        # Con alfa parcial, desmultiplicar redondea: un punto arriba o abajo.
        tinta = QColor("#E8B339")
        self.assertTrue(all(abs(c.red() - tinta.red()) <= 3 and abs(c.green() - tinta.green()) <= 3
                            and abs(c.blue() - tinta.blue()) <= 3 for c in opacos))

    def test_todo_icono_que_se_pide_existe(self):
        existentes = set(icons.names())
        pedidos = set()
        for qml in (RAIZ / "ui" / "qml").rglob("*.qml"):
            texto = qml.read_text(encoding="utf-8")
            pedidos |= {(qml.name, n) for n in re.findall(r'iconName:\s*"([\w-]+)"', texto)}
            pedidos |= {(qml.name, n) for n in re.findall(r'\bIcon\s*\{[^{}]*?\bname:\s*"([\w-]+)"', texto)}
        for py in (RAIZ / "ui" / "bridge.py",):
            pedidos |= {(py.name, n) for n in re.findall(r'"icon":\s*"([\w-]+)"', py.read_text(encoding="utf-8"))}
        faltan = sorted(p for p in pedidos if p[1] not in existentes)
        self.assertEqual(faltan, [])
        self.assertNotIn("graph", existentes)          # el genérico se cambió por la quimera


if __name__ == "__main__":
    unittest.main()
