"""
test_db_editor.py — las ayudas del editor SQL de Chimera DB: formatear, autocompletar,
pruebas escritas en SQL y el plan de una sentencia (`db/formato.py`, `db/completar.py`,
`db/pruebas.py`, `db/plan.py`). Las pruebas y el plan van contra una SQLite de verdad.
"""
from __future__ import annotations

import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

from chimera.db import completar as C
from chimera.db import formato as F
from chimera.db import plan as P
from chimera.db import pruebas as T
from chimera.db.motores.base import ErrorDeBase
from chimera.db.motores.sqlite import Sqlite


class Formatear(unittest.TestCase):
    def test_no_cambia_lo_que_se_ejecuta(self):
        sql = "select a, b from t where a = 'x;y' and b > 2 order by a"
        salida = F.formatear(sql)
        self.assertEqual([f.valor.upper() for f in F.fichas(sql)],
                         [f.valor.upper() for f in F.fichas(salida)])
        self.assertIn("'x;y'", salida)

    def test_palabras_clave_en_mayusculas_y_lineas(self):
        salida = F.formatear("select a from t where a = 1")
        self.assertIn("SELECT", salida)
        self.assertIn("FROM", salida)
        self.assertGreater(salida.count("\n"), 0)

    def test_los_nombres_no_se_tocan(self):
        salida = F.formatear("select user from t", nombres={"user"})
        self.assertIn("user", salida)

    def test_vacio_y_solo_comentarios(self):
        self.assertEqual(F.formatear(""), "")
        self.assertIn("-- nada", F.formatear("-- nada"))


class Completar(unittest.TestCase):
    def setUp(self):
        self.cat = C.Catalogo({"motor": "sqlite", "tablas": [
            {"nombre": "cliente", "columnas": [{"nombre": "id", "tipo": "INTEGER", "pk": True},
                                               {"nombre": "nombre", "tipo": "TEXT", "nula": False}]},
            {"nombre": "pedido", "columnas": [{"nombre": "id", "tipo": "INTEGER", "pk": True},
                                              {"nombre": "cliente_id", "tipo": "INTEGER"}],
             "claves_foraneas": [{"columnas": ["cliente_id"], "tabla": "cliente", "referencias": ["id"]}]},
        ]})

    def textos(self, sql, forzado=False):
        return [d["texto"] for d in C.completar(sql, len(sql), self.cat, forzado)["lista"]]

    def test_tablas_tras_from(self):
        self.assertIn("cliente", self.textos("SELECT * FROM cli"))

    def test_columnas_tras_alias(self):
        # El cursor va justo tras «c.», con el FROM ya escrito detrás.
        sql = "SELECT c."
        lista = C.completar(sql + " FROM cliente c", len(sql), self.cat, True)["lista"]
        self.assertIn("nombre", [d["texto"] for d in lista])

    def test_sin_prefijo_no_propone_salvo_forzado(self):
        self.assertEqual(self.textos("SELECT "), [])
        self.assertTrue(self.textos("SELECT ", forzado=True))

    def test_largo_es_el_prefijo(self):
        r = C.completar("SELECT * FROM cli", 17, self.cat)
        self.assertEqual(r["largo"], 3)

    def test_nombre_con_comillas_si_hace_falta(self):
        self.assertEqual(self.cat.nombre("cliente"), "cliente")
        self.assertEqual(self.cat.nombre("mi tabla"), '"mi tabla"')
        self.assertEqual(C.Catalogo({"motor": "mysql"}).nombre("mi tabla"), "`mi tabla`")


class CompletarSegunElSitio(unittest.TestCase):
    """Uniones por clave foránea, WITH y subconsultas, ORDER BY, CREATE TABLE, firmas…"""

    def setUp(self):
        self.cat = C.Catalogo({"motor": "sqlite", "tablas": [
            {"nombre": "cliente", "columnas": [{"nombre": "id", "tipo": "INTEGER", "pk": 1},
                                               {"nombre": "fecha_creacion", "tipo": "TEXT"}]},
            {"nombre": "pedido", "columnas": [{"nombre": "id", "tipo": "INTEGER", "pk": 1},
                                              {"nombre": "cliente_id", "tipo": "INTEGER"}],
             "claves_foraneas": [{"columnas": ["cliente_id"], "tabla": "cliente", "a_columnas": ["id"]}]},
        ]})

    def lista(self, sql, posicion=None):
        return C.completar(sql, len(sql) if posicion is None else posicion, self.cat, True)["lista"]

    def textos(self, sql, posicion=None):
        return [d["texto"] for d in self.lista(sql, posicion)]

    def test_tras_join_primero_la_union_por_clave_foranea(self):
        self.assertEqual(self.lista("SELECT * FROM pedido p JOIN ")[0]["insertar"], "cliente c ON c.id = p.cliente_id")
        self.assertEqual(self.lista("SELECT * FROM pedido p JOIN cliente c ")[0]["insertar"], "ON p.cliente_id = c.id")

    def test_tras_un_espacio_sigue_la_misma_sentencia(self):
        self.assertIn("cliente", self.textos("SELECT * FROM "))

    def test_columnas_de_un_with_y_de_una_subconsulta(self):
        sql = "WITH d AS (SELECT id, fecha_creacion AS alta FROM cliente) SELECT d."
        self.assertEqual(self.textos(sql + " FROM d", len(sql))[:2], ["id", "alta"])
        sql = "SELECT x."
        self.assertIn("cliente_id", self.textos(sql + " FROM (SELECT * FROM pedido) x", len(sql)))

    def test_casa_por_iniciales_y_dice_que_letras(self):
        d = C.completar("SELECT fc FROM cliente", 9, self.cat)["lista"][0]
        self.assertEqual((d["texto"], d["marcas"]), ("fecha_creacion", [0, 6]))

    def test_order_by_tras_una_columna(self):
        self.assertEqual(self.textos("SELECT * FROM cliente ORDER BY id ")[:2], ["ASC", "DESC"])

    def test_create_table_tipos_y_restricciones(self):
        self.assertIn("INTEGER", self.textos("CREATE TABLE t (id "))
        self.assertIn("PRIMARY KEY", self.textos("CREATE TABLE t (id INTEGER "))

    def test_lo_mas_elegido_sube(self):
        usos = {}
        C.apuntar_uso(usos, "tabla", "pedido")
        C.apuntar_uso(usos, "tabla", "pedido")
        self.assertEqual(C.completar("SELECT * FROM ", 14, self.cat, True, usos)["lista"][0]["texto"], "pedido")

    def test_firma_con_el_argumento_que_toca(self):
        f = C.firma("SELECT round(total, ", 20)
        self.assertEqual((f["nombre"], f["actual"]), ("ROUND", 1))
        self.assertIn("<b>[decimales]</b>", f["rico"])
        self.assertEqual(C.firma("SELECT x IN (", 13), {})

    def test_tabla_bajo_el_cursor_por_nombre_o_alias(self):
        sql = "SELECT * FROM pedido p WHERE p.id = 1"
        self.assertEqual(C.tabla_en(sql, 16, self.cat), "pedido")
        self.assertEqual(C.tabla_en(sql, 29, self.cat), "pedido")
        self.assertEqual(C.tabla_en("SELECT 1", 3, self.cat), "")


class CopiarComo(unittest.TestCase):
    def test_formatos_a_texto(self):
        from chimera.db import exportar as E
        cols, filas = ["id", "nota"], [[1, "a|b"], [2, None]]
        self.assertEqual(E.texto("csv", cols, filas), "id,nota\n1,a|b\n2,")
        self.assertIn("a\\|b", E.texto("markdown", cols, filas))
        self.assertTrue(E.texto("insert", cols, filas, tabla="t").startswith('INSERT INTO "t"'))
        with self.assertRaises(ValueError):
            E.texto("xml", cols, filas)


class _ConBase(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.ruta = self.dir / "prueba.db"
        con = sqlite3.connect(self.ruta)
        con.executescript("CREATE TABLE cliente (id INTEGER PRIMARY KEY, nombre TEXT NOT NULL);"
                          "INSERT INTO cliente (nombre) VALUES ('Ana'), ('Luis');")
        con.commit()
        con.close()
        self.m = Sqlite(str(self.ruta))
        self.m.conectar()

    def tearDown(self):
        self.m.cerrar()
        shutil.rmtree(self.dir, ignore_errors=True)

    def filas(self):
        con = sqlite3.connect(self.ruta)
        try:
            return con.execute("SELECT count(*) FROM cliente").fetchone()[0]
        finally:
            con.close()


class Pruebas(_ConBase):
    TEXTO = ("INSERT INTO cliente (nombre) VALUES ('Eva');\n"
             "-- @prueba hay tres\n"
             "-- @espera filas 3\n"
             "SELECT * FROM cliente;\n"
             "-- @prueba nombre obligatorio\n"
             "-- @espera error NOT NULL\n"
             "INSERT INTO cliente (nombre) VALUES (NULL);\n"
             "-- @prueba valor\n"
             "-- @espera valor 3\n"
             "SELECT count(*) FROM cliente;\n"
             "-- @prueba esta falla\n"
             "-- @espera vacio\n"
             "SELECT * FROM cliente;\n")

    def test_leer(self):
        prep, pruebas = T.leer(self.TEXTO)
        self.assertEqual(len(prep), 1)
        self.assertEqual([p.nombre for p in pruebas], ["hay tres", "nombre obligatorio", "valor", "esta falla"])
        self.assertEqual(pruebas[0].esperas, ["filas 3"])
        self.assertEqual(pruebas[0].linea, 2)

    def test_ejecutar_y_deshacer(self):
        avances = []
        r = T.ejecutar(self.m, self.TEXTO, lambda h, t: avances.append((h, t)))
        self.assertEqual((r["bien"], r["mal"]), (3, 1))
        self.assertEqual([p["ok"] for p in r["pruebas"]], [True, True, True, False])
        self.assertIn("ninguna fila", r["pruebas"][3]["mensaje"])
        self.assertEqual(avances[-1], (4, 4))
        # Nada queda: la preparación también se deshizo.
        self.assertFalse(self.m.en_transaccion)
        self.assertEqual(self.filas(), 2)

    def test_cada_prueba_empieza_limpia(self):
        texto = ("-- @prueba borra\nDELETE FROM cliente;\n"
                 "-- @prueba siguen ahí\n-- @espera filas 2\nSELECT * FROM cliente;\n")
        r = T.ejecutar(self.m, texto)
        self.assertEqual(r["mal"], 0)

    def test_sin_pruebas_o_con_begin(self):
        with self.assertRaises(ErrorDeBase):
            T.ejecutar(self.m, "SELECT 1;")
        with self.assertRaises(ErrorDeBase):
            T.ejecutar(self.m, "-- @prueba x\nBEGIN;\nSELECT 1;")

    def test_prueba_en_el_cursor(self):
        posicion = self.TEXTO.index("SELECT count")
        solo = T.prueba_en(self.TEXTO, posicion)
        self.assertIn("INSERT INTO cliente (nombre) VALUES ('Eva')", solo)
        self.assertIn("@prueba valor", solo)
        self.assertNotIn("@prueba hay tres", solo)

    def test_comprobar(self):
        self.assertIsNone(T._comprobar("error", None, ErrorDeBase("boom")))
        self.assertIsNotNone(T._comprobar("error", None, None))
        self.assertIsNotNone(T._comprobar("filas x", None, None))
        self.assertIsNotNone(T._comprobar("raro", None, None))


class Plan(_ConBase):
    def test_sqlite_tiene_pasos(self):
        r = P.analizar(self.m, "SELECT * FROM cliente WHERE nombre = 'Ana'", False)
        self.assertEqual(r["motor"], "sqlite")
        self.assertTrue(r["pasos"])
        for paso in r["pasos"]:
            self.assertIn("titulo", paso)
            self.assertIn("nivel", paso)

    def test_medir_no_cambia_la_base(self):
        P.analizar(self.m, "SELECT * FROM cliente", True)
        self.assertEqual(self.filas(), 2)


if __name__ == "__main__":
    unittest.main()
