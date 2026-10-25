"""
test_db_empresa_puente.py — la pestaña ADMINISTRAR por dentro (`ui/db_empresa.py`), sin ventana.

Con una base SQLite: copia con su propia conexión, la lista con su ficha, probarla,
la vista previa antes de restaurar, restaurar (con copia de lo de antes y apunte en
la bitácora), comparar dos bases abiertas y las copias programadas.
"""
from __future__ import annotations

import os
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QGuiApplication                         # noqa: E402

_app = QGuiApplication.instance() or QGuiApplication([])

from chimera.core.store import registry                           # noqa: E402
from chimera.db import auditoria, copias, credenciales            # noqa: E402
from chimera.ui.db_bridge import DbBridge                         # noqa: E402

from .test_db_puente import esperar                               # noqa: E402

TIENDA = """
CREATE TABLE clientes (id INTEGER PRIMARY KEY, nombre TEXT NOT NULL);
CREATE TABLE pedidos (id INTEGER PRIMARY KEY, cliente_id INTEGER REFERENCES clientes(id), total REAL);
INSERT INTO clientes (nombre) VALUES ('Ana'), ('Luis');
INSERT INTO pedidos (cliente_id, total) VALUES (1, 5), (1, 20), (2, 30);
"""


class Administrar(unittest.TestCase):
    def setUp(self) -> None:
        self.carpeta = Path(tempfile.mkdtemp(prefix="chimera_dba_"))
        self._home = mock.patch.object(registry, "HOME", self.carpeta / "home")
        self._home.start()
        credenciales.usar_memoria()
        self.ruta = str(self.carpeta / "tienda.db")
        con = sqlite3.connect(self.ruta)
        con.executescript(TIENDA)
        con.close()
        self.puente = DbBridge()
        self.empresa = self.puente.empresa
        self.esquemas, self.listos = {}, []
        self.puente.esquemaListo.connect(lambda r, d: self.esquemas.__setitem__(r, d))
        self.empresa.listo.connect(lambda r, q, d: self.listos.append((q, d)))
        self.assertTrue(self.puente.abrirBase(self.ruta)["ok"])
        self.assertTrue(esperar(lambda: self.esquemas))

    def tearDown(self) -> None:
        self.puente.cerrar_todo()
        self._home.stop()
        shutil.rmtree(self.carpeta, ignore_errors=True)

    def llega(self, que: str) -> dict:
        self.assertTrue(esperar(lambda: any(q == que for q, _ in self.listos), 20), f"no llegó «{que}»")
        datos = next(d for q, d in self.listos if q == que)
        self.listos = [(q, d) for q, d in self.listos if q != que]
        return datos

    def test_copia_prueba_vista_y_restaura(self):
        self.empresa.hacerCopia(self.ruta)
        hecha = self.llega("copia")
        self.assertNotIn("error", hecha)
        self.assertEqual((hecha["tablas"], hecha["filas"]), (2, 5))
        lista = self.empresa.copias(self.ruta)["copias"]
        self.assertEqual(len(lista), 1)
        self.assertFalse(lista[0]["probada"])

        self.empresa.probarCopia(self.ruta, lista[0]["ruta"])
        self.assertTrue(self.llega("prueba")["ok"])
        self.assertTrue(self.empresa.copias(self.ruta)["copias"][0]["bien"])

        con = sqlite3.connect(self.ruta)
        con.execute("DELETE FROM pedidos WHERE id > 1")
        con.commit()
        con.close()
        self.empresa.vistaRestaurar(self.ruta, lista[0]["ruta"])
        vista = self.llega("vista")
        pedidos = next(t for t in vista["tablas"] if t["tabla"] == "pedidos")
        self.assertEqual((pedidos["copia"], pedidos["ahora"]), (3, 1))

        self.empresa.restaurar(self.ruta, lista[0]["ruta"])
        hecho = self.llega("restaurada")
        self.assertNotIn("error", hecho)
        self.assertTrue(Path(hecho["previa"]).is_file())          # lo de antes, guardado
        con = sqlite3.connect(self.ruta)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM pedidos").fetchone()[0], 3)
        con.close()
        self.assertIn("RESTAURAR", auditoria.buscar()[0]["sql"])
        self.assertEqual(len(self.empresa.copias(self.ruta)["copias"]), 2)

    def test_comparar_dos_abiertas(self):
        otra = str(self.carpeta / "otra.db")
        con = sqlite3.connect(otra)
        con.execute("CREATE TABLE clientes (id INTEGER PRIMARY KEY, nombre TEXT NOT NULL)")
        con.close()
        self.assertTrue(self.puente.abrirBase(otra)["ok"])
        self.assertTrue(esperar(lambda: len(self.esquemas) == 2))
        datos = self.empresa.comparar(self.ruta, otra)
        self.assertNotIn("error", datos)
        self.assertEqual([c["tabla"] for c in datos["cambios"]], ["pedidos"])
        self.assertIn("CREATE TABLE", datos["script"])
        self.assertIn("error", self.empresa.comparar(self.ruta, self.ruta))

    def test_programada_se_hace_sola(self):
        self.empresa.programar(self.ruta, {"cada": 1, "guardar": 2, "probar": True})
        self.empresa._programadas()
        hecha = self.llega("copia")
        self.assertTrue(hecha["programada"])
        self.assertTrue(hecha["prueba"]["ok"])
        programa = copias.programas()[self.ruta]
        self.assertTrue(programa["ok"])
        self.assertEqual(copias.tocan(), [])

    def test_usuarios_solo_en_servidores(self):
        self.empresa.usuarios(self.ruta)
        self.assertIn("error", self.llega("usuarios"))

    def test_la_bitacora_filtra(self):
        auditoria.anotar(self.ruta, "DELETE FROM pedidos", 3)
        auditoria.anotar(self.ruta, "UPDATE pedidos SET total = 1 WHERE id = 1", 1, error="falló")
        self.assertEqual(len(self.empresa.bitacora({})), 2)
        self.assertEqual(len(self.empresa.bitacora({"errores": True})), 1)
        self.assertEqual(self.empresa.bitacora({"texto": "delete"})[0]["filas"], 3)
        self.assertTrue(self.empresa.verificarBitacora()["ok"])


if __name__ == "__main__":
    unittest.main()
