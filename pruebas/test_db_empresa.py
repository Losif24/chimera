"""
test_db_empresa.py — copias, bitácora, comparar esquemas, usuarios y límite por sentencia.

Lo que no necesita servidor: SQLite y las funciones que sólo escriben SQL. Lo de
MySQL/PostgreSQL de verdad (volcado propio, procesos, bloqueos) se prueba aparte
contra un servidor temporal.
"""
from __future__ import annotations

import csv
import json
import shutil
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from chimera.core.store import registry
from chimera.db import administrar, auditoria, comparar, conexiones, copias, credenciales
from chimera.db import sql as S
from chimera.db.motores.sqlite import Sqlite


class ConHome(unittest.TestCase):
    def setUp(self) -> None:
        self.carpeta = Path(tempfile.mkdtemp(prefix="chimera_dbe_"))
        self.home = self.carpeta / "home"
        self.home.mkdir()
        self._parches = [mock.patch.object(registry, "HOME", self.home)]
        for p in self._parches:
            p.start()
        credenciales.usar_memoria()

    def tearDown(self) -> None:
        for p in reversed(self._parches):
            p.stop()
        shutil.rmtree(self.carpeta, ignore_errors=True)

    def base(self, nombre: str, script: str) -> Path:
        ruta = self.carpeta / nombre
        con = sqlite3.connect(ruta)
        con.executescript(script)
        con.commit()
        con.close()
        return ruta


TIENDA = """
CREATE TABLE clientes (id INTEGER PRIMARY KEY, nombre TEXT NOT NULL);
CREATE TABLE pedidos (id INTEGER PRIMARY KEY, cliente_id INTEGER REFERENCES clientes(id), total REAL);
CREATE INDEX ix_total ON pedidos(total);
CREATE VIEW grandes AS SELECT * FROM pedidos WHERE total > 10;
INSERT INTO clientes (nombre) VALUES ('Ana'), ('O''Brien');
INSERT INTO pedidos (cliente_id, total) VALUES (1, 5), (1, 20), (2, 30);
"""


class Barra(unittest.TestCase):
    def test_mysql_escapa_con_barra(self):
        script = "INSERT INTO t VALUES ('O\\'B; x', 'a\\\\'); SELECT 1;"
        self.assertEqual([s.texto for s in S.dividir(script, barra=True)],
                         ["INSERT INTO t VALUES ('O\\'B; x', 'a\\\\');", "SELECT 1;"])

    def test_sin_barra_la_barra_es_letra(self):
        # SQLite/PostgreSQL: 'C:\' es una cadena entera.
        self.assertEqual(len(S.dividir("SELECT 'C:\\'; SELECT 2;")), 2)


class Bitacora(ConHome):
    def test_lecturas_no_entran(self):
        self.assertFalse(auditoria.anotar("b.db", "SELECT 1"))
        self.assertTrue(auditoria.anotar("b.db", "UPDATE t SET a = 1 WHERE id = 2", 1, 3))
        self.assertEqual(len(auditoria.buscar()), 1)

    def test_lo_nuevo_primero_y_sin_claves(self):
        auditoria.conocer("b.db", "tienda", "ana", "sqlite")
        auditoria.anotar("b.db", "DELETE FROM t", 4)
        auditoria.anotar("b.db", "CREATE USER 'z'@'%' IDENTIFIED BY 'secreta'")
        hechos = auditoria.buscar()
        self.assertIn("CREATE USER", hechos[0]["sql"])
        self.assertNotIn("secreta", hechos[0]["sql"])
        self.assertEqual(hechos[1]["usuario"], "ana")
        self.assertTrue(hechos[1]["riesgo"])
        self.assertEqual(auditoria.buscar(texto="delete")[0]["filas"], 4)
        self.assertEqual(auditoria.bases(), [{"ruta": "b.db", "base": "tienda"}])

    def test_un_cambio_a_mano_rompe_la_cadena(self):
        for i in range(3):
            auditoria.anotar("b.db", f"DELETE FROM t WHERE id = {i}")
        self.assertEqual(auditoria.verificar(), {"ok": True, "lineas": 3, "archivo": "", "linea": 0})
        archivo = next(auditoria.carpeta().glob("*.jsonl"))
        lineas = archivo.read_text(encoding="utf-8").splitlines()
        lineas[1] = lineas[1].replace("id = 1", "id = 7")
        archivo.write_text("\n".join(lineas) + "\n", encoding="utf-8")
        resultado = auditoria.verificar()
        self.assertFalse(resultado["ok"])
        self.assertEqual(resultado["linea"], 2)

    def test_podar_meses_no_rompe_la_cadena(self):
        mes = 31 * 86400
        inicio = time.time() - 30 * mes
        for i in range(30):
            auditoria.anotar("b.db", f"DELETE FROM t WHERE id = {i}", ahora=inicio + i * mes)
        self.assertEqual(len(list(auditoria.carpeta().glob("*.jsonl"))), auditoria.MESES)
        self.assertTrue(auditoria.verificar()["ok"])

    def test_exporta_csv_para_excel(self):
        auditoria.anotar("b.db", "DELETE FROM t", 2)
        destino = self.carpeta / "bitacora.csv"
        self.assertEqual(auditoria.exportar(str(destino), auditoria.buscar()), 1)
        texto = destino.read_text(encoding="utf-8-sig")
        filas = list(csv.reader(texto.splitlines(), delimiter=";"))
        self.assertEqual(filas[0][:2], ["hora", "base"])
        self.assertEqual(filas[1][7], "DELETE FROM t")


class Copias(ConHome):
    def test_copia_prueba_y_restaura(self):
        ruta = self.base("tienda.db", TIENDA)
        m = Sqlite(str(ruta))
        m.conectar()
        try:
            destino = copias.nueva(str(ruta))
            datos = copias.volcar(m, destino)
            self.assertEqual(datos["tablas"], {"clientes": 2, "pedidos": 3})
            self.assertEqual(copias.ficha(destino)["tablas"], datos["tablas"])
            prueba = copias.probar_sqlite(destino)
            self.assertTrue(prueba["ok"], prueba["mensaje"])
            m.ejecutar("DELETE FROM pedidos", 0)
            copias.restaurar(m, destino)
            self.assertEqual(m._con.execute("SELECT COUNT(*) FROM pedidos").fetchone()[0], 3)
        finally:
            m.cerrar()

    def test_prueba_ve_una_copia_que_no_cuadra(self):
        ruta = self.base("tienda.db", TIENDA)
        m = Sqlite(str(ruta))
        m.conectar()
        try:
            destino = copias.nueva(str(ruta))
            copias.volcar(m, destino)
        finally:
            m.cerrar()
        con = sqlite3.connect(destino)
        con.execute("DELETE FROM pedidos WHERE id = 1")
        con.commit()
        con.close()
        prueba = copias.probar_sqlite(destino)
        self.assertFalse(prueba["ok"])
        self.assertIn("pedidos", prueba["mensaje"])

    def test_analizar_un_volcado_de_mysql(self):
        sql = self.carpeta / "volcado.sql"
        sql.write_text("CREATE TABLE `t` (`a` TEXT);\n"
                       "INSERT INTO `t` VALUES ('O\\'B; x'),('dos');\n"
                       "INSERT INTO `t` VALUES ('tres');\n"
                       "CREATE VIEW `v` AS SELECT * FROM `t`;\n", encoding="utf-8")
        datos = copias.analizar(sql)
        self.assertEqual(datos["motor"], "mysql")
        self.assertEqual(datos["tablas"], {"t": 3})
        self.assertEqual(datos["vistas"], ["v"])

    def test_programadas(self):
        p = copias.programar("b.db", {"nombre": "tienda", "cada": 6, "guardar": 999})
        self.assertEqual((p["cada"], p["guardar"]), (6, 365))
        self.assertEqual(copias.tocan(), ["b.db"])
        copias.anotar_programa("b.db", True, "bien", ahora=1000)
        self.assertEqual(copias.tocan(1000 + 5 * 3600), [])
        self.assertEqual(copias.tocan(1000 + 6 * 3600), ["b.db"])
        copias.desprogramar("b.db")
        self.assertEqual(copias.programas(), {})


class Comparar(ConHome):
    def esquema(self, ruta: Path):
        m = Sqlite(str(ruta))
        m.conectar()
        try:
            return m.esquema()
        finally:
            m.cerrar()

    def test_falta_y_sobra_y_el_guion_lo_iguala(self):
        origen = self.base("origen.db", TIENDA + "ALTER TABLE clientes ADD COLUMN ciudad TEXT;")
        destino = self.base("destino.db", "CREATE TABLE clientes (id INTEGER PRIMARY KEY, nombre TEXT NOT NULL);"
                                          "CREATE TABLE vieja (id INTEGER);")
        cambios = comparar.comparar(self.esquema(origen), self.esquema(destino), "sqlite")
        vistos = {(c.que, c.como, c.tabla) for c in cambios}
        self.assertIn(("tabla", "falta", "pedidos"), vistos)
        self.assertIn(("tabla", "sobra", "vieja"), vistos)
        self.assertIn(("columna", "falta", "clientes"), vistos)
        self.assertTrue(next(c for c in cambios if c.tabla == "vieja").peligro)
        guion = comparar.script(cambios, "origen", "destino")
        con = sqlite3.connect(destino)
        con.executescript(guion)
        con.close()
        quedan = [c for c in comparar.comparar(self.esquema(origen), self.esquema(destino), "sqlite")
                  if c.que != "vista"]
        self.assertEqual(quedan, [])

    def test_iguales_sin_cambios(self):
        a = self.base("a.db", TIENDA)
        b = self.base("b.db", TIENDA)
        self.assertEqual(comparar.comparar(self.esquema(a), self.esquema(b), "sqlite"), [])
        self.assertEqual(comparar.para_qml([]), [])


class Usuarios(unittest.TestCase):
    def test_mysql_dobla_la_barra_de_la_clave(self):
        sql = administrar.sql_crear("mysql", "ana", "", "a\\b'c")
        self.assertEqual(sql, "CREATE USER 'ana'@'%' IDENTIFIED BY 'a\\\\b''c'")
        self.assertNotIn("a\\\\b", S.ocultar_claves(sql))

    def test_postgres(self):
        self.assertEqual(administrar.sql_crear("postgres", 'x"y', "", "k"),
                         "CREATE ROLE \"x\"\"y\" WITH LOGIN PASSWORD 'k'")
        self.assertEqual(administrar.sql_bloquear("postgres", "ana", "", True), 'ALTER ROLE "ana" WITH NOLOGIN')

    def test_permisos(self):
        self.assertEqual(administrar.sql_permisos("mysql", "ana", "localhost", ["select", "insert"],
                                                  "tienda", "pedidos", True),
                         "GRANT SELECT, INSERT ON `tienda`.`pedidos` TO 'ana'@'localhost'")
        self.assertTrue(administrar.sql_permisos("mysql", "ana", "", ["delete"], "tienda", "", False)
                        .startswith("REVOKE DELETE ON `tienda`.* FROM"))
        with self.assertRaises(Exception):
            administrar.sql_permisos("mysql", "ana", "", [], "tienda", "", True)

    def test_cortar(self):
        self.assertEqual(administrar.sql_cortar("mysql", 12, False), "KILL QUERY 12")
        self.assertIn("pg_terminate_backend(12)", administrar.sql_cortar("postgres", 12, True))


class Limite(ConHome):
    def test_se_guarda_acotado(self):
        datos = {"motor": "postgres", "nombre": "x", "host": "h", "puerto": 5432, "usuario": "u", "base": "b"}
        self.assertEqual(conexiones.guardar({**datos, "limite": 99999})["limite"], 86400)
        self.assertEqual(conexiones.guardar({**datos, "limite": 30})["limite"], 30)
        self.assertEqual(conexiones.guardar(datos)["limite"], 0)
        guardado = json.loads(conexiones._archivo().read_text(encoding="utf-8"))
        self.assertIn("limite", json.dumps(guardado))


if __name__ == "__main__":
    unittest.main()
