"""
test_db_sql.py — lo que Chimera DB sabe de un texto SQL sin preguntarle a la base (`db/sql.py`).

Partir un script sin romper cadenas, comentarios ni disparadores; la sentencia
bajo el cursor; qué hace cada una; cuáles hay que confirmar escribiendo el
nombre; y comillas y literales que no se dejan inyectar.
"""
from __future__ import annotations

import sqlite3
import unittest

from chimera.db import sql as S


class Dividir(unittest.TestCase):
    def textos(self, script):
        return [s.texto for s in S.dividir(script)]

    def test_por_punto_y_coma(self):
        self.assertEqual(self.textos("SELECT 1; SELECT 2;\nSELECT 3"), ["SELECT 1;", "SELECT 2;", "SELECT 3"])

    def test_el_punto_y_coma_de_dentro_no_parte(self):
        script = ("INSERT INTO t VALUES ('a;b', \"c;d\", `e;f`, [g;h]); -- uno; dos\n"
                  "/* tres; cuatro */ SELECT 'O''Brien;';")
        self.assertEqual(self.textos(script), ["INSERT INTO t VALUES ('a;b', \"c;d\", `e;f`, [g;h]);",
                                               "SELECT 'O''Brien;';"])

    def test_el_cuerpo_de_un_disparador_va_entero(self):
        disparador = ("CREATE TRIGGER t_ai AFTER INSERT ON t BEGIN\n"
                      "  UPDATE t SET n = CASE WHEN n > 0 THEN n ELSE 0 END;\n"
                      "  INSERT INTO log VALUES (new.id);\n"
                      "END;")
        textos = self.textos(disparador + "\nSELECT 1;")
        self.assertEqual(textos, [disparador, "SELECT 1;"])
        # Y coincide con lo que la propia SQLite considera una sentencia completa.
        self.assertTrue(sqlite3.complete_statement(textos[0]))
        self.assertFalse(sqlite3.complete_statement(textos[0][:-5]))

    def test_procedimiento_mysql_sin_delimiter(self):
        proc = ("CREATE DEFINER=`root`@`localhost` PROCEDURE p(IN n INT)\nBEGIN\n"
                "  DECLARE i INT DEFAULT 0;\n"
                "  bucle: WHILE i < n DO\n    SET i = i + 1;\n  END WHILE bucle;\n"
                "  IF i > 3 THEN SELECT 'muchos'; ELSE SELECT CASE WHEN i = 0 THEN 'ninguno' END; END IF;\n"
                "  CASE i WHEN 1 THEN SELECT 1; ELSE BEGIN END; END CASE;\n"
                "  REPEAT SET i = i - 1; UNTIL i = 0 END REPEAT;\n"
                "END;")
        self.assertEqual(self.textos(proc + "\nCALL p(2);"), [proc, "CALL p(2);"])

    def test_funcion_y_evento(self):
        funcion = "CREATE OR REPLACE FUNCTION f() RETURNS INT DETERMINISTIC BEGIN RETURN 1; END;"
        evento = "CREATE EVENT e ON SCHEDULE EVERY 1 DAY DO BEGIN DELETE FROM log; END;"
        corta = "CREATE FUNCTION g() RETURNS INT RETURN 2;"
        self.assertEqual(self.textos(f"{funcion}\n{evento}\n{corta}\nSELECT g();"),
                         [funcion, evento, corta, "SELECT g();"])

    def test_bloque_anonimo_de_mariadb(self):
        bloque = "BEGIN NOT ATOMIC DECLARE x INT; SET x = 1; SELECT x; END;"
        self.assertEqual(self.textos(bloque + " BEGIN; SELECT 1;"), [bloque, "BEGIN;", "SELECT 1;"])

    def test_delimiter_como_el_cliente_de_mysql(self):
        script = ("DELIMITER //\n"
                  "CREATE PROCEDURE p()\nBEGIN\n  SELECT 1;\nEND //\n"
                  "DELIMITER ;\n"
                  "CALL p();\n"
                  "DELIMITER $$\n"
                  "CREATE TRIGGER t BEFORE INSERT ON x FOR EACH ROW BEGIN SET NEW.a = '$$'; END$$\n"
                  "DELIMITER ;\n"
                  "SELECT 2;")
        sentencias = S.dividir(script)
        self.assertEqual([s.texto for s in sentencias],
                         ["CREATE PROCEDURE p()\nBEGIN\n  SELECT 1;\nEND", "CALL p();",
                          "CREATE TRIGGER t BEFORE INSERT ON x FOR EACH ROW BEGIN SET NEW.a = '$$'; END",
                          "SELECT 2;"])
        # El editor marca hasta el separador incluido.
        self.assertEqual(script[sentencias[0].inicio:sentencias[0].fin][-2:], "//")

    def test_cuerpos_con_dolar_de_postgresql(self):
        funcion = ("CREATE FUNCTION f() RETURNS trigger AS $cuerpo$\nBEGIN\n  NEW.a := 'x;y';\n  RETURN NEW;\n"
                   "END;\n$cuerpo$ LANGUAGE plpgsql;")
        bloque = "DO $$ BEGIN RAISE NOTICE 'hola;'; END $$;"
        self.assertEqual(self.textos(f"{funcion}\n{bloque}\nSELECT 1;"), [funcion, bloque, "SELECT 1;"])

    def test_sin_sentencias(self):
        self.assertEqual(S.dividir("  -- sólo un comentario\n /* y otro */ ;; "), [])

    def test_posiciones(self):
        script = "SELECT 1;\n\n  UPDATE t SET a = 1;"
        segunda = S.dividir(script)[1]
        self.assertEqual(script[segunda.inicio:segunda.fin], "UPDATE t SET a = 1;")


class BajoElCursor(unittest.TestCase):
    SCRIPT = "SELECT 1;\n\nSELECT 2;   \n\nSELECT 3"

    def test_la_que_lo_contiene(self):
        self.assertEqual(S.sentencia_en(self.SCRIPT, self.SCRIPT.index("2")).texto, "SELECT 2;")

    def test_justo_detras_de_su_punto_y_coma(self):
        # Escribir y pulsar Ctrl+Intro al final de la línea ejecuta ésa, no la siguiente.
        self.assertEqual(S.sentencia_en(self.SCRIPT, self.SCRIPT.index("2;") + 5).texto, "SELECT 2;")

    def test_en_una_linea_vacia_va_a_la_siguiente(self):
        self.assertEqual(S.sentencia_en(self.SCRIPT, self.SCRIPT.index("\n\nSELECT 3") + 1).texto, "SELECT 3")

    def test_antes_de_la_primera_y_script_vacio(self):
        self.assertEqual(S.sentencia_en("\n\nSELECT 1", 0).texto, "SELECT 1")
        self.assertIsNone(S.sentencia_en("  ", 1))


class Clasificar(unittest.TestCase):
    def test_verbos(self):
        casos = {"select * from t": S.LECTURA, "  -- hola\n SELECT 1": S.LECTURA, "VALUES (1)": S.LECTURA,
                 "EXPLAIN QUERY PLAN SELECT 1": S.LECTURA, "PRAGMA table_info(t)": S.LECTURA,
                 "PRAGMA foreign_keys = ON": S.ESTRUCTURA, "insert into t values (1)": S.ESCRITURA,
                 "UPDATE t SET a=1": S.ESCRITURA, "DELETE FROM t": S.ESCRITURA,
                 "CREATE TABLE x (a)": S.ESTRUCTURA, "drop view v": S.ESTRUCTURA, "BEGIN": S.TRANSACCION,
                 "COMMIT": S.TRANSACCION, "ATTACH 'x.db' AS x": S.OTRA, "": S.OTRA}
        for texto, esperado in casos.items():
            with self.subTest(texto=texto):
                self.assertEqual(S.clasificar(texto), esperado)

    def test_with_mira_el_verbo_de_verdad(self):
        self.assertEqual(S.clasificar("WITH x AS (SELECT 1) SELECT * FROM x"), S.LECTURA)
        self.assertEqual(S.clasificar("WITH x AS (SELECT id FROM t) DELETE FROM t WHERE id IN x"), S.ESCRITURA)

    def test_devuelve_filas(self):
        self.assertTrue(S.devuelve_filas("SELECT 1"))
        self.assertTrue(S.devuelve_filas("DELETE FROM t WHERE a = 1 RETURNING *"))
        self.assertFalse(S.devuelve_filas("UPDATE t SET a = 1"))


class Riesgo(unittest.TestCase):
    def test_lo_que_hay_que_confirmar(self):
        casos = {
            "DELETE FROM clientes": ("Borra TODAS las filas de «clientes».", "clientes"),
            "delete from main.\"Pedidos Viejos\"": ("Borra TODAS las filas de «Pedidos Viejos».", "Pedidos Viejos"),
            "UPDATE OR IGNORE precios SET iva = 0": ("Cambia TODAS las filas de «precios».", "precios"),
            "UPDATE t SET a = (SELECT b FROM u WHERE u.id = 1)": ("Cambia TODAS las filas de «t».", "t"),
            "DROP TABLE IF EXISTS [ventas]": ("Elimina la tabla «ventas».", "ventas"),
            "DROP INDEX idx_fecha": ("Elimina el índice «idx_fecha».", "idx_fecha"),
            "ALTER TABLE t DROP COLUMN notas": ("Quita la columna «notas» de «t».", "t"),
        }
        for texto, (motivo, nombre) in casos.items():
            with self.subTest(texto=texto):
                self.assertEqual(S.riesgo(texto), {"motivo": motivo, "nombre": nombre})

    def test_usuarios_permisos_y_claves(self):
        casos = {
            "DROP USER IF EXISTS 'coordinador'@'localhost';": ("Elimina el usuario «coordinador».", "coordinador"),
            "DROP PROCEDURE IF EXISTS cerrar_mes": ("Elimina el procedimiento «cerrar_mes».", "cerrar_mes"),
            "DELETE FROM t WHERE 1 = 1": ("Borra TODAS las filas (su WHERE no filtra nada) de «t».", "t"),
            "UPDATE t SET a = 0 WHERE (id = 4 OR TRUE)": ("Cambia TODAS las filas (su WHERE no filtra nada) de «t».", "t"),
            "ALTER TABLE nota DROP FOREIGN KEY fk_nota_matricula":
                ("Quita la clave foránea «fk_nota_matricula» de «nota».", "nota"),
            "ALTER TABLE nota DROP PRIMARY KEY": ("Quita la clave primaria de «nota».", "nota"),
            "GRANT ALL PRIVILEGES ON escuela.* TO 'ana'@'%'": ("Da todos los permisos a «ana».", "ana"),
            "GRANT SELECT ON *.* TO ana": ("Da a «ana» permisos sobre todas las bases del servidor.", "ana"),
            "GRANT SELECT ON escuela.nota TO 'ana'@'%' WITH GRANT OPTION":
                ("Deja que «ana» reparta sus permisos a otros.", "ana"),
            "REVOKE ALL PRIVILEGES, GRANT OPTION FROM 'ana'@'%'": ("Quita todos los permisos a «ana».", "ana"),
            "ALTER USER 'ana'@'%' IDENTIFIED BY 'nueva'": ("Cambia la contraseña de «ana».", "ana"),
            "ALTER ROLE ana WITH SUPERUSER": ("Convierte a «ana» en superusuario.", "ana"),
        }
        for texto, (motivo, nombre) in casos.items():
            with self.subTest(texto=texto):
                self.assertEqual(S.riesgo(texto), {"motivo": motivo, "nombre": nombre})

    def test_lo_que_no(self):
        for texto in ("DELETE FROM t WHERE id = 3", "UPDATE t SET a = 1 WHERE b IS NULL", "SELECT * FROM t",
                      "ALTER TABLE t ADD COLUMN n", "INSERT INTO t VALUES (1)", "",
                      "DELETE FROM t WHERE id = 1 AND 1 = 1", "UPDATE t SET a = 1 WHERE a = 1",
                      "GRANT SELECT ON escuela.nota TO 'ana'@'%'", "REVOKE INSERT ON escuela.* FROM ana",
                      "SET @x = 1", "DELETE FROM matricula WHERE estado = 'RETIRADO'"):
            with self.subTest(texto=texto):
                self.assertIsNone(S.riesgo(texto))


class Comillas(unittest.TestCase):
    def test_nombres_y_literales(self):
        self.assertEqual(S.comillas('raro"nombre'), '"raro""nombre"')
        self.assertEqual(S.sin_comillas('"raro""nombre"'), 'raro"nombre')
        self.assertEqual(S.sin_comillas("[a b]"), "a b")
        valores = [None, True, 12, 1.5, "O'Brien", b"\x00\xff", float("nan")]
        self.assertEqual([S.literal(v) for v in valores], ["NULL", "1", "12", "1.5", "'O''Brien'", "X'00FF'", "NULL"])

    def test_un_nombre_con_trampa_no_se_escapa(self):
        con = sqlite3.connect(":memory:")
        self.addCleanup(con.close)
        con.execute("CREATE TABLE t (a)")
        malo = 't"; DROP TABLE t; --'
        with self.assertRaises(sqlite3.OperationalError):
            con.execute(f"SELECT * FROM {S.comillas(malo)}")      # «no such table», no un DROP
        self.assertEqual(con.execute("SELECT count(*) FROM sqlite_master").fetchone()[0], 1)
        # Y el literal que se enseña se lee de vuelta tal cual.
        self.assertEqual(con.execute(f"SELECT {S.literal(malo)}").fetchone()[0], malo)


if __name__ == "__main__":
    unittest.main()
