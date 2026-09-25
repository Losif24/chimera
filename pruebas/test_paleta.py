"""
test_paleta.py — Ctrl+K de ANÁLISIS: qué sale primero al escribir un trozo, y los enlaces a una vista.
"""
from __future__ import annotations

import unittest
from types import SimpleNamespace

from chimera.ui import paleta

ARCHIVOS = ("src/libs/utils/filepath.h", "src/libs/utils/filepath.cpp", "src/plugins/debugger/gdb/gdbengine.cpp",
            "src/app/main.cpp", "tests/auto/utils/tst_filepath.cpp", "src/libs/utils/fileutils.h")
VISTAS = ({"id": "rama", "label": "Rama completa"}, {"id": "capas", "label": "Capas"})


class Puntuar(unittest.TestCase):
    def test_faltan_letras_no_casa(self):
        self.assertIsNone(paleta.puntuar("xyz", "filepath.h"))

    def test_seguido_gana_a_suelto(self):
        seguido, _ = paleta.puntuar("path", "filepath.h")
        suelto, _ = paleta.puntuar("fph", "filepath.h")
        self.assertGreater(seguido, suelto)

    def test_las_marcas_senalan_las_letras(self):
        _, marcas = paleta.puntuar("fp", "filepath.h")
        self.assertEqual(marcas, [0, 4])


class Buscar(unittest.TestCase):
    def filas(self, consulta, **extra):
        return paleta.buscar(consulta, archivos=ARCHIVOS, vistas=VISTAS, **extra)

    def test_el_archivo_por_su_nombre_va_primero(self):
        primera = self.filas("filepath")[0]
        self.assertEqual((primera["tipo"], primera["texto"]), ("archivo", "filepath.h"))
        # Las marcas van sobre el nombre que se enseña, no sobre la ruta entera.
        self.assertEqual(primera["marcas"], list(range(8)))

    def test_sin_escribir_salen_ordenes_y_vistas(self):
        tipos = {f["tipo"] for f in self.filas("", informes=({"id": "resumen", "label": "Resumen"},))}
        self.assertEqual(tipos, {"orden", "vista", "informe"})

    def test_prefijos(self):
        self.assertTrue(all(f["tipo"] == "orden" for f in self.filas(">export")))
        simbolo = SimpleNamespace(name="FilePath", kind="clase", line=42)
        filas = self.filas("@FilePath", simbolos=lambda q: [("src/libs/utils/filepath.h", simbolo)])
        self.assertEqual([(f["tipo"], f["clave"]) for f in filas], [("símbolo", "src/libs/utils/filepath.h:42")])
        carpetas = self.filas("/deb", carpetas=["src/plugins/debugger", "src/app"])
        self.assertEqual([f["clave"] for f in carpetas], ["src/plugins/debugger"])

    def test_una_orden_por_su_nombre(self):
        self.assertEqual(self.filas("svg")[0]["clave"], "exportar-svg")


class Enlaces(unittest.TestCase):
    def test_ida_y_vuelta(self):
        url = paleta.enlace("Trading tuff", {"vista": "capas", "archivo": "src/app/main.cpp", "enfoque": True,
                                             "porPapel": False, "zoom": 0.52345, "x": 10.0, "y": -3.5})
        self.assertTrue(url.startswith("chimera://analisis/Trading%20tuff?"))
        datos = paleta.leer_enlace(url)
        self.assertEqual(datos["proyecto"], "Trading tuff")
        self.assertEqual((datos["vista"], datos["archivo"], datos["enfoque"]), ("capas", "src/app/main.cpp", True))
        self.assertAlmostEqual(datos["zoom"], 0.5234, places=3)
        self.assertNotIn("porPapel", datos)            # lo falso no viaja: queda el ajuste de quien lo abre

    def test_lo_que_no_es_un_enlace(self):
        for texto in ("", "https://x.com", "chimera://code/x", "C:/proyectos/app"):
            self.assertIsNone(paleta.leer_enlace(texto), texto)


if __name__ == "__main__":
    unittest.main()
