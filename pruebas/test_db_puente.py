"""
test_db_puente.py — el puente de Chimera DB con su hilo por base (`ui/db_bridge.py`,
`ui/db_modelo.py`, `ui/db_trabajo.py`), sin ventana.

Lo que la ventana hace con él: abrir una base y recibir su esquema, bajar por
una tabla página a página, editar sin escribir, revisar el SQL, guardar con
copia de seguridad, ejecutar un script sentencia a sentencia, cancelar una
consulta eterna sin congelar nada y exportar la tabla entera.
"""
from __future__ import annotations

import os
import shutil
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QEventLoop, Qt       # noqa: E402
from PySide6.QtGui import QGuiApplication                         # noqa: E402

_app = QGuiApplication.instance() or QGuiApplication([])

from chimera.core.store import registry                           # noqa: E402
from chimera.db import copias, historial                          # noqa: E402
from chimera.ui.db_bridge import DbBridge                         # noqa: E402
from chimera.ui.db_modelo import PAGINA, ROL_ESTADO, ROL_TIPO     # noqa: E402

from .test_db_sqlite import base_de_ejemplo                       # noqa: E402


def esperar(condicion, segundos: float = 10.0) -> bool:
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 20)
        if condicion():
            return True
        time.sleep(0.005)
    return condicion()


class Puente(unittest.TestCase):
    def setUp(self) -> None:
        self.carpeta = Path(tempfile.mkdtemp(prefix="chimera_dbp_"))
        self._home = mock.patch.object(registry, "HOME", self.carpeta / "home")
        self._home.start()
        self.ruta = base_de_ejemplo(self.carpeta / "tienda.db")
        con = sqlite3.connect(self.ruta)
        con.executemany("INSERT INTO log VALUES (?)", [(f"línea {i}",) for i in range(PAGINA * 2 + 50)])
        con.commit()
        # Más las que ya dejó el disparador de los pedidos de ejemplo.
        self.en_log = con.execute("SELECT count(*) FROM log").fetchone()[0]
        con.close()
        self.puente = DbBridge()
        self.esquemas, self.ejecuciones, self.avisos = {}, {}, []
        self.puente.esquemaListo.connect(lambda r, d: self.esquemas.__setitem__(r, d))
        self.puente.ejecutado.connect(lambda n, lista: self.ejecuciones.__setitem__(n, lista))
        self.puente.aviso.connect(self.avisos.append)
        self.assertTrue(self.puente.abrirBase(str(self.ruta))["ok"])
        self.assertTrue(esperar(lambda: self.esquemas), "no llegó el esquema")

    def tearDown(self) -> None:
        self.puente.cerrar_todo()
        self._home.stop()
        shutil.rmtree(self.carpeta, ignore_errors=True)

    def modelo(self, tabla: str):
        m = self.puente.modeloTabla(str(self.ruta), tabla)
        self.assertIsNotNone(m)
        self.assertTrue(esperar(lambda: m.rowCount() > 0 and not m.cargando and m.total >= 0))
        return m

    def celda(self, m, fila, col, rol=Qt.ItemDataRole.DisplayRole):
        return m.data(m.index(fila, col), rol)

    def test_el_esquema_llega_sin_esperar_en_la_ventana(self):
        tablas = {t["nombre"]: t for t in next(iter(self.esquemas.values()))["tablas"]}
        self.assertEqual(tablas["clientes"]["clave"], ["rowid"])
        self.assertFalse(tablas["resumen"]["editable"])
        self.assertIn({"texto": "correo", "tipo": "columna", "de": "clientes"}, self.puente.nombres(str(self.ruta)))

    def test_bajar_por_una_tabla_grande(self):
        m = self.modelo("log")
        self.assertEqual((m.rowCount(), m.total, m.hayMas), (PAGINA, self.en_log, True))
        m.traerMas()
        self.assertTrue(esperar(lambda: m.rowCount() == PAGINA * 2 and not m.cargando))
        m.traerMas()
        self.assertTrue(esperar(lambda: m.rowCount() == self.en_log and not m.hayMas))
        m.filtrar("línea 1", "")
        self.assertTrue(esperar(lambda: m.total == 111 and not m.cargando))     # 1, 10–19, 100–199

    def test_editar_sin_escribir_y_guardar_con_copia(self):
        m = self.modelo("clientes")
        self.assertTrue(m.editable)
        self.assertTrue(m.editar(0, 3, "99.5"))
        self.assertTrue(m.ponerNulo(1, 2))
        m.borrarFilas([2])
        nueva = m.nuevaFila()
        m.editar(nueva, 1, "Fulana Nueva")
        self.assertEqual(m.pendientes, 4)
        self.assertEqual((self.celda(m, 0, 3), self.celda(m, 0, 3, ROL_ESTADO)), ("99.5", "editada"))
        self.assertEqual(self.celda(m, 2, 0, ROL_ESTADO), "borrada")
        self.assertEqual(self.celda(m, nueva, 0, ROL_TIPO), "defecto")
        # Nada ha tocado la base todavía.
        con = sqlite3.connect(self.ruta)
        self.assertEqual(con.execute("SELECT saldo FROM clientes WHERE id = 1").fetchone(), (10.5,))
        self.assertEqual(m.revisar(), [
            'DELETE FROM "clientes" WHERE "rowid" = 3;',
            'UPDATE "clientes" SET "saldo" = 99.5 WHERE "rowid" = 1;',
            'UPDATE "clientes" SET "correo" = NULL WHERE "rowid" = 2;',
            'INSERT INTO "clientes" ("nombre") VALUES (\'Fulana Nueva\');'])
        resultados = []
        m.guardado.connect(lambda ok, texto, i: resultados.append((ok, texto, i)))
        m.aplicar(True)
        self.assertTrue(esperar(lambda: resultados and not m.cargando and m.rowCount() == 4))
        self.assertEqual(resultados[0][0], True, resultados)
        self.assertIn("con copia de seguridad", resultados[0][1])
        self.assertEqual(m.pendientes, 0)
        self.assertEqual(con.execute("SELECT id, nombre, correo, saldo FROM clientes ORDER BY id").fetchall(), [
            (1, "Fulano de Tal", "fulano@example.com", 99.5), (2, "Mengana de Cual", None, 0.0),
            (4, "Perengano 50%", "p@example.com", 500.0), (5, "Fulana Nueva", None, 0.0)])
        con.close()
        self.assertEqual(len(copias.listar(str(self.ruta))), 1)
        self.assertIn("Fulana Nueva", historial.leer(str(self.ruta))[0]["sql"])

    def test_un_error_al_guardar_no_deja_nada_a_medias(self):
        m = self.modelo("clientes")
        m.editar(0, 3, "1")
        m.ponerNulo(1, 1)       # «nombre» es NOT NULL
        resultados = []
        m.guardado.connect(lambda ok, texto, i: resultados.append((ok, texto, i)))
        m.aplicar(False)
        self.assertTrue(esperar(lambda: resultados))
        ok, texto, indice = resultados[0]
        self.assertFalse(ok)
        self.assertIn("NOT NULL", texto)
        self.assertEqual(indice, 1)
        self.assertEqual(m.pendientes, 2)           # se quedan, para corregir y reintentar
        con = sqlite3.connect(self.ruta)
        self.assertEqual(con.execute("SELECT saldo FROM clientes WHERE id = 1").fetchone(), (10.5,))
        con.close()

    def test_una_vista_no_se_edita(self):
        m = self.modelo("resumen")
        self.assertFalse(m.editable)
        self.assertFalse(m.editar(0, 0, "x"))
        self.assertEqual(m.nuevaFila(), -1)
        # Sin ItemIsEditable el TableView no abre el editor: así se ve en la ventana.
        self.assertFalse(m.flags(m.index(0, 0)) & Qt.ItemFlag.ItemIsEditable)
        clientes = self.modelo("clientes")
        self.assertTrue(clientes.flags(clientes.index(0, 0)) & Qt.ItemFlag.ItemIsEditable)

    def test_ejecutar_un_script(self):
        texto = "SELECT id, nombre FROM clientes ORDER BY id; UPDATE clientes SET saldo = 1 WHERE id > 2; SELEC mal; SELECT 1"
        peticion = self.puente.ejecutar(str(self.ruta), self.puente.analizar(texto))
        self.assertTrue(esperar(lambda: peticion in self.ejecuciones))
        filas, hecho, error = self.ejecuciones[peticion]
        self.assertEqual((filas["tipo"], filas["filas"], filas["modelo"].rowCount()), ("filas", 4, 4))
        self.assertEqual((hecho["tipo"], hecho["afectadas"]), ("hecho", 2))
        self.assertEqual(error["tipo"], "error")
        self.assertEqual(texto[error["inicio"]:error["fin"]], "SELEC mal;")
        self.assertEqual(len(self.ejecuciones[peticion]), 3)        # se para en el error

    def test_el_editor_ve_el_cambio_de_estructura(self):
        antes = len(next(iter(self.esquemas.values()))["tablas"])
        self.esquemas.clear()
        peticion = self.puente.ejecutar(str(self.ruta), self.puente.analizar("CREATE TABLE nueva (a)"))
        self.assertTrue(esperar(lambda: peticion in self.ejecuciones and self.esquemas))
        self.assertEqual(len(next(iter(self.esquemas.values()))["tablas"]), antes + 1)

    def test_cancelar_no_congela_la_ventana(self):
        eterna = ("WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n) "
                  "SELECT count(*) FROM n WHERE i < 0")
        peticion = self.puente.ejecutar(str(self.ruta), self.puente.analizar(eterna))
        inicio = time.monotonic()
        esperar(lambda: False, 0.3)          # la ventana sigue atendiendo mientras tanto
        self.assertLess(time.monotonic() - inicio, 1)
        self.puente.cancelar(str(self.ruta))
        self.assertTrue(esperar(lambda: peticion in self.ejecuciones, 3))
        self.assertEqual(self.ejecuciones[peticion][0]["mensaje"], "Cancelada.")

    def test_exportar_la_tabla_entera(self):
        m = self.modelo("log")
        destino = self.carpeta / "log.csv"
        avisos = []
        m.aviso.connect(avisos.append)
        m.exportar("csv", str(destino))
        self.assertTrue(esperar(lambda: avisos))
        self.assertIn(f"Exportadas {self.en_log}", avisos[0])
        self.assertEqual(len(destino.read_text(encoding="utf-8-sig").splitlines()), self.en_log + 1)

    def test_copiar_para_una_hoja(self):
        m = self.modelo("clientes")
        m.copiar(0, 1, 1, 2, True)
        self.assertEqual(QGuiApplication.clipboard().text(),
                         "nombre\tcorreo\nFulano de Tal\tfulano@example.com\nMengana de Cual\tmengana@example.com")

    def test_lo_que_no_es_una_base(self):
        otra = self.carpeta / "notas.db"
        otra.write_text("hola", encoding="utf-8")
        self.assertFalse(self.puente.abrirBase(str(otra))["ok"])
        self.assertIsNone(self.puente.modeloTabla(str(otra), "clientes"))


if __name__ == "__main__":
    unittest.main()
