"""
test_db_sqlite.py — el motor de SQLite de Chimera DB contra bases de verdad.

Una base de ejemplo con todo lo que complica la vida: clave foránea, vista,
disparador, una tabla WITHOUT ROWID, otra con una columna llamada «rowid»,
binarios y un entero que no cabe en un double. También lo que protege los
datos: cambios en UNA transacción, filas cambiadas por detrás, claves foráneas,
sólo lectura, cancelar, y que abrir una ruta que no existe no cree nada.
"""
from __future__ import annotations

import json
import shutil
import sqlite3
import tempfile
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from chimera.core.store import registry
from chimera.db import cambios, copias, exportar, historial
from chimera.db.motores.base import ErrorDeBase, Filtro
from chimera.db.motores.sqlite import Sqlite

ESQUEMA = """
CREATE TABLE clientes (id INTEGER PRIMARY KEY, nombre TEXT NOT NULL, correo TEXT UNIQUE, saldo REAL DEFAULT 0);
CREATE TABLE pedidos (id INTEGER PRIMARY KEY, cliente INTEGER NOT NULL REFERENCES clientes(id) ON DELETE RESTRICT,
                      total NUMERIC, nota TEXT);
CREATE INDEX idx_pedidos_cliente ON pedidos(cliente);
CREATE TABLE etiquetas (codigo TEXT PRIMARY KEY, color TEXT) WITHOUT ROWID;
CREATE TABLE raro (rowid TEXT, dato BLOB);
CREATE VIEW resumen AS SELECT c.nombre, count(p.id) AS pedidos FROM clientes c LEFT JOIN pedidos p ON p.cliente = c.id
                       GROUP BY c.id;
CREATE TABLE log (que TEXT);
CREATE TRIGGER pedidos_ai AFTER INSERT ON pedidos BEGIN INSERT INTO log VALUES ('pedido ' || new.id); END;
"""


def base_de_ejemplo(ruta: Path) -> Path:
    con = sqlite3.connect(ruta)
    con.executescript(ESQUEMA)
    con.executemany("INSERT INTO clientes (nombre, correo, saldo) VALUES (?, ?, ?)",
                    [("Fulano de Tal", "fulano@example.com", 10.5), ("Mengana de Cual", "mengana@example.com", 0),
                     ("Zutano Pérez", None, 50), ("Perengano 50%", "p@example.com", 500)])
    con.executemany("INSERT INTO pedidos (cliente, total, nota) VALUES (?, ?, ?)",
                    [(1, 120, "primero"), (1, 80, None), (2, 9_007_199_254_740_993, "entero enorme")])
    con.executemany("INSERT INTO etiquetas VALUES (?, ?)", [("VIP", "negro"), ("NUEVO", "blanco")])
    con.execute("INSERT INTO raro VALUES ('no soy el rowid', X'00FF10')")
    con.commit()
    con.close()
    return ruta


class ConBase(unittest.TestCase):
    def setUp(self) -> None:
        self.carpeta = Path(tempfile.mkdtemp(prefix="chimera_dbm_"))
        self.home = self.carpeta / "home"
        self._home = mock.patch.object(registry, "HOME", self.home)
        self._home.start()
        self.ruta = base_de_ejemplo(self.carpeta / "tienda.db")
        self.m = Sqlite(str(self.ruta))
        self.m.conectar()

    def tearDown(self) -> None:
        self.m.cerrar()
        self._home.stop()
        shutil.rmtree(self.carpeta, ignore_errors=True)

    def valores(self, consulta: str) -> list:
        con = sqlite3.connect(self.ruta)
        try:
            return con.execute(consulta).fetchall()
        finally:
            con.close()


class Esquema(ConBase):
    def test_tablas_vistas_y_lo_de_dentro(self):
        e = self.m.esquema()
        self.assertEqual([t.nombre for t in e.tablas], ["clientes", "etiquetas", "log", "pedidos", "raro", "resumen"])
        clientes = e.tabla("CLIENTES")
        self.assertEqual([(c.nombre, c.tipo, c.nula, c.pk) for c in clientes.columnas],
                         [("id", "INTEGER", True, 1), ("nombre", "TEXT", False, 0),
                          ("correo", "TEXT", True, 0), ("saldo", "REAL", True, 0)])
        self.assertEqual(clientes.columnas[3].defecto, "0")
        pedidos = e.tabla("pedidos")
        fk = pedidos.claves_foraneas[0]
        self.assertEqual((fk.columnas, fk.tabla, fk.a_columnas, fk.al_borrar), (["cliente"], "clientes", ["id"], "RESTRICT"))
        self.assertIn(("idx_pedidos_cliente", ["cliente"], False, ""),
                      [(i.nombre, i.columnas, i.unico, i.origen) for i in pedidos.indices])
        self.assertEqual(pedidos.disparadores, ["pedidos_ai"])
        self.assertIn("unique", [i.origen for i in clientes.indices])     # el UNIQUE de «correo»
        self.assertEqual(e.tabla("resumen").tipo, "vista")
        self.assertTrue(e.tabla("etiquetas").sin_rowid)

    def test_como_se_senala_cada_fila(self):
        e = self.m.esquema()
        self.assertEqual(e.tabla("clientes").clave, ["rowid"])
        self.assertEqual(e.tabla("raro").clave, ["oid"])            # «rowid» es una columna suya
        self.assertEqual(e.tabla("etiquetas").clave, ["codigo"])    # WITHOUT ROWID: su clave primaria
        self.assertEqual(e.tabla("resumen").clave, [])
        self.assertFalse(e.tabla("resumen").editable)
        self.assertTrue(e.a_dict()["tablas"][0]["editable"])


class Leer(ConBase):
    def test_paginas_en_orden_y_con_su_clave(self):
        p = self.m.pagina("clientes", 0, 2)
        self.assertEqual(p.columnas, ["id", "nombre", "correo", "saldo"])
        self.assertEqual([f[0] for f in p.filas], [[1], [2]])
        self.assertTrue(p.mas)
        ultima = self.m.pagina("clientes", 2, 2)
        self.assertEqual([f[2] for f in ultima.filas], ["Zutano Pérez", "Perengano 50%"])
        self.assertTrue(ultima.mas)
        self.assertEqual(self.m.pagina("clientes", 4, 2).filas, [])

    def test_ordenar_y_filtrar(self):
        p = self.m.pagina("clientes", 0, 10, orden=[("saldo", True)])
        self.assertEqual([f[4] for f in p.filas], [500, 50, 10.5, 0])
        self.assertEqual(self.m.contar("clientes", Filtro(texto="example")), 3)
        # «%» y «_» se buscan tal cual, no como comodines.
        self.assertEqual([f[2] for f in self.m.pagina("clientes", 0, 10, filtro=Filtro(texto="50%")).filas],
                         ["Perengano 50%"])
        self.assertEqual(self.m.contar("clientes", Filtro(donde="saldo > 20 -- un comentario")), 2)
        with self.assertRaises(ErrorDeBase):
            self.m.contar("clientes", Filtro(donde="columna_que_no_existe = 1"))

    def test_clave_de_varias_formas(self):
        self.assertEqual([f[0] for f in self.m.pagina("etiquetas", 0, 10).filas], [["NUEVO"], ["VIP"]])
        raro = self.m.pagina("raro", 0, 10)
        self.assertEqual(raro.columnas, ["rowid", "dato"])
        self.assertEqual(raro.filas[0], [[1], "no soy el rowid", b"\x00\xff\x10"])
        self.assertEqual(self.m.pagina("pedidos", 2, 1).filas[0][3], 9_007_199_254_740_993)
        self.assertEqual(len(self.m.pagina("resumen", 0, 10).filas[0]), 3)    # clave vacía + 2 columnas


class EditorSql(ConBase):
    def test_consulta_por_trozos(self):
        r = self.m.ejecutar("SELECT id FROM clientes ORDER BY id", 3)
        self.assertEqual((r.filas, r.mas), ([[1], [2], [3]], True))
        self.assertTrue(r.cursor)
        resto = self.m.seguir(r.cursor, 3)
        self.assertEqual((resto.filas, resto.mas, resto.cursor), ([[4]], False, 0))

    def test_escribir_estructura_y_errores(self):
        self.assertEqual(self.m.ejecutar("UPDATE clientes SET saldo = saldo + 1 WHERE saldo < 20", 100).afectadas, 2)
        self.assertIsNone(self.m.ejecutar("CREATE TABLE nueva (a)", 100).afectadas)
        with self.assertRaises(ErrorDeBase) as fallo:
            self.m.ejecutar("SELEC 1", 100)
        self.assertIn("syntax error", fallo.exception.mensaje)
        with self.assertRaises(Exception):
            self.m.ejecutar("SELECT 1; SELECT 2", 100)       # de una en una: el editor las parte

    def test_una_transaccion_abierta_se_dice(self):
        self.assertTrue(self.m.ejecutar("BEGIN", 10).transaccion)
        with self.assertRaises(ErrorDeBase) as fallo:
            self.m.aplicar([("DELETE FROM log", [])])
        self.assertIn("transacción abierta", fallo.exception.mensaje)
        self.assertFalse(self.m.ejecutar("ROLLBACK", 10).transaccion)

    def test_cancelar_desde_otro_hilo(self):
        eterna = ("WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n) "
                  "SELECT count(*) FROM n WHERE i < 0")
        errores = []

        def correr():
            try:
                self.m.ejecutar(eterna, 10)
            except ErrorDeBase as e:
                errores.append(e)

        hilo = threading.Thread(target=correr)
        hilo.start()
        time.sleep(0.3)
        inicio = time.monotonic()
        self.m.cancelar()
        hilo.join(5)
        self.assertFalse(hilo.is_alive())
        self.assertLess(time.monotonic() - inicio, 1)
        self.assertTrue(errores and errores[0].cancelada, errores)
        self.assertEqual(self.m.ejecutar("SELECT 1", 1).filas, [[1]])     # y la conexión sigue viva


class Guardar(ConBase):
    def test_los_cambios_de_la_rejilla(self):
        clave = self.m.esquema().tabla("clientes").clave
        sentencias = cambios.sentencias("clientes", clave, ediciones=[([2], {"saldo": 99, "correo": None})],
                                        borradas=[[3]], nuevas=[{"nombre": "Nuevo O'Hara"}, {}][:1])
        self.assertEqual([s.legible for s in sentencias], [
            'DELETE FROM "clientes" WHERE "rowid" = 3;',
            'UPDATE "clientes" SET "saldo" = 99, "correo" = NULL WHERE "rowid" = 2;',
            'INSERT INTO "clientes" ("nombre") VALUES (\'Nuevo O\'\'Hara\');'])
        self.assertEqual(self.m.aplicar([(s.sql, s.params) for s in sentencias]), 3)
        self.assertEqual(self.valores("SELECT id, nombre, correo, saldo FROM clientes ORDER BY id"), [
            (1, "Fulano de Tal", "fulano@example.com", 10.5), (2, "Mengana de Cual", None, 99.0),
            (4, "Perengano 50%", "p@example.com", 500.0), (5, "Nuevo O'Hara", None, 0.0)])

    def test_o_todo_o_nada(self):
        antes = self.valores("SELECT * FROM clientes")
        buenas = cambios.sentencias("clientes", ["rowid"], [([1], {"saldo": 1})], [], [])
        mala = cambios.sentencias("clientes", ["rowid"], [([2], {"nombre": None})], [], [])   # NOT NULL
        with self.assertRaises(ErrorDeBase) as fallo:
            self.m.aplicar([(s.sql, s.params) for s in buenas + mala])
        self.assertEqual(fallo.exception.indice, 1)
        self.assertEqual(self.valores("SELECT * FROM clientes"), antes)

    def test_una_fila_cambiada_por_detras_no_se_pisa(self):
        con = sqlite3.connect(self.ruta)
        con.execute("DELETE FROM clientes WHERE id = 3")
        con.commit()
        con.close()
        sentencias = cambios.sentencias("clientes", ["rowid"], [([1], {"saldo": 7}), ([3], {"saldo": 8})], [], [])
        with self.assertRaises(ErrorDeBase) as fallo:
            self.m.aplicar([(s.sql, s.params) for s in sentencias])
        self.assertIn("ya no está", fallo.exception.mensaje)
        self.assertEqual(self.valores("SELECT saldo FROM clientes WHERE id = 1"), [(10.5,)])

    def test_las_claves_foraneas_se_respetan(self):
        with self.assertRaises(ErrorDeBase) as fallo:
            self.m.aplicar([("DELETE FROM clientes WHERE rowid = ?", [1])])       # tiene pedidos
        self.assertIn("FOREIGN KEY", fallo.exception.mensaje)

    def test_convertir_lo_escrito(self):
        casos = [("12", "INTEGER", 12), ("12.0", "int", 12), ("12.5", "REAL", 12.5), ("7", "REAL", 7.0),
                 ("1e3", "NUMERIC", 1000.0), ("12,5", "REAL", "12,5"), ("007", "TEXT", "007"),
                 ("abc", "INTEGER", "abc"), (" 3 ", "BIGINT", 3), ("x", "", "x")]
        for texto, tipo, esperado in casos:
            with self.subTest(texto=texto, tipo=tipo):
                valor = cambios.convertir(texto, tipo)
                self.assertEqual((valor, type(valor)), (esperado, type(esperado)))


class Proteger(ConBase):
    def test_solo_lectura(self):
        m = Sqlite(str(self.ruta), solo_lectura=True)
        m.conectar()
        try:
            self.assertEqual(m.contar("clientes"), 4)
            with self.assertRaises(ErrorDeBase):
                m.ejecutar("DELETE FROM log", 10)
        finally:
            m.cerrar()

    def test_una_ruta_que_no_existe_no_crea_nada(self):
        falta = self.carpeta / "no_existe.db"
        with self.assertRaises(ErrorDeBase):
            Sqlite(str(falta)).conectar()
        self.assertFalse(falta.exists())

    def test_copia_de_seguridad(self):
        destino = copias.nueva(str(self.ruta), datetime(2026, 9, 25, 15, 30, 0))
        self.m.copia(str(destino))
        self.assertTrue(destino.is_file())
        self.assertTrue(str(destino).startswith(str(self.home)))
        con = sqlite3.connect(destino)
        self.assertEqual(con.execute("SELECT count(*) FROM clientes").fetchone()[0], 4)
        con.close()
        # `nueva` deja sitio para la que se va a hacer: después de hacerla, quedan GUARDADAS.
        for minuto in range(8):
            copias.nueva(str(self.ruta), datetime(2026, 9, 25, 16, minuto)).write_bytes(b"x")
        guardadas = copias.listar(str(self.ruta))
        self.assertEqual(len(guardadas), copias.GUARDADAS)
        self.assertTrue(guardadas[0].name.endswith("16" + "0700.db"))


class Exportar(ConBase):
    def test_los_cuatro_formatos(self):
        columnas, filas = self.m.recorrer_tabla("raro")
        self.assertEqual(columnas, ["rowid", "dato"])
        filas = list(filas)
        destino = self.carpeta / "salida"
        for formato in exportar.FORMATOS:
            columnas, filas_it = self.m.recorrer_tabla("clientes", filtro=Filtro(texto="de"))
            n = exportar.escribir(formato, str(destino / f"c{exportar.FORMATOS[formato]}"), columnas, filas_it,
                                  tabla="clientes")
            self.assertEqual(n, 2, formato)
        csv_ = (destino / "c.csv").read_bytes()
        self.assertTrue(csv_.startswith(b"\xef\xbb\xbfid,nombre,correo,saldo\r\n"))
        datos = json.loads((destino / "c.json").read_text(encoding="utf-8"))
        self.assertEqual(datos[0]["nombre"], "Fulano de Tal")
        # Las sentencias INSERT se pueden volver a cargar tal cual.
        con = sqlite3.connect(":memory:")
        self.addCleanup(con.close)
        con.execute("CREATE TABLE clientes (id, nombre, correo, saldo)")
        con.executescript((destino / "c.sql").read_text(encoding="utf-8"))
        self.assertEqual(con.execute("SELECT count(*) FROM clientes").fetchone()[0], 2)
        self.assertIn("| Mengana de Cual |", (destino / "c.md").read_text(encoding="utf-8"))
        n = exportar.escribir("json", str(destino / "raro.json"), ["rowid", "dato"], filas)
        self.assertEqual(json.loads((destino / "raro.json").read_text(encoding="utf-8"))[0]["dato"], {"base64": "AP8Q"})
        self.assertEqual(n, 1)

    def test_para_pegar_en_una_hoja(self):
        self.assertEqual(exportar.tsv(["a", "b"], [[1, None], ["x\ty", 'di "hola"']]),
                         'a\tb\n1\t\n"x\ty"\t"di ""hola"""')


class Historial(ConBase):
    def test_lo_ultimo_primero_sin_repetir_seguido(self):
        base = str(self.ruta)
        historial.anotar(base, "SELECT 1", 3, 1)
        historial.anotar(base, "SELECT 2", 4, 1)
        historial.anotar(base, "SELECT 2", 5, 1)
        historial.anotar(base, "   ", 1)
        self.assertEqual([(d["sql"], d["ms"]) for d in historial.leer(base)], [("SELECT 2", 5), ("SELECT 1", 3)])
        self.assertEqual(historial.leer(str(self.carpeta / "otra.db")), [])


if __name__ == "__main__":
    unittest.main()
