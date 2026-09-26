"""
test_db_estudio.py — estudiar una base: perfil de columnas, salud y diagrama.

Una base de ejemplo con lo que un informe de salud tiene que ver: una clave
foránea sin índice, un índice que sobra, una tabla sin clave primaria, otra
vacía y filas huérfanas (SQLite no comprueba las claves si no se le pide). Y
para el diagrama: una cadena clientes → pedidos → líneas, una tabla que se
referencia a sí misma, un ciclo y tablas sin relación.

Contra PostgreSQL y MySQL, con las mismas variables que `test_db_servidores.py`.
"""
from __future__ import annotations

import os
import shutil
import sqlite3
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QGuiApplication                         # noqa: E402

_app = QGuiApplication.instance() or QGuiApplication([])

from chimera.core.store import registry                           # noqa: E402
from chimera.db import credenciales, diagrama, estudio            # noqa: E402
from chimera.db.esquema import Esquema                            # noqa: E402
from chimera.db.motores.base import ErrorDeBase, Filtro           # noqa: E402
from chimera.db.motores.sqlite import Sqlite                      # noqa: E402
from chimera.ui.db_bridge import DbBridge                         # noqa: E402

from .test_db_puente import esperar                               # noqa: E402
from .test_db_servidores import _servidor                         # noqa: E402

ESQUEMA = """
CREATE TABLE clientes (id INTEGER PRIMARY KEY, nombre TEXT NOT NULL, ciudad TEXT, saldo REAL);
CREATE TABLE pedidos (id INTEGER PRIMARY KEY, cliente INTEGER REFERENCES clientes(id) ON DELETE CASCADE,
                      total NUMERIC);
CREATE TABLE lineas (id INTEGER PRIMARY KEY, pedido INTEGER REFERENCES pedidos(id) ON DELETE CASCADE,
                     producto INTEGER REFERENCES productos(id) ON DELETE RESTRICT, cantidad INTEGER);
CREATE INDEX idx_lineas_pedido ON lineas(pedido);
CREATE TABLE productos (id INTEGER PRIMARY KEY, nombre TEXT);
CREATE TABLE notas (id INTEGER PRIMARY KEY, cliente INTEGER REFERENCES clientes(id) ON DELETE SET NULL, texto TEXT);
CREATE INDEX idx_notas_cliente ON notas(cliente);
CREATE INDEX idx_notas_cliente_texto ON notas(cliente, texto);
CREATE TABLE empleados (id INTEGER PRIMARY KEY, jefe INTEGER REFERENCES empleados(id), nombre TEXT);
CREATE INDEX idx_empleados_jefe ON empleados(jefe);
CREATE TABLE huevo (id INTEGER PRIMARY KEY, gallina INTEGER REFERENCES gallina(id));
CREATE TABLE gallina (id INTEGER PRIMARY KEY, huevo INTEGER REFERENCES huevo(id));
CREATE TABLE registro (momento TEXT, que TEXT);
CREATE TABLE vacia (id INTEGER PRIMARY KEY);
CREATE VIEW ventas AS SELECT c.nombre, sum(p.total) AS total FROM clientes c JOIN pedidos p ON p.cliente = c.id
                      GROUP BY c.id;
"""


def base_de_ejemplo(ruta: Path) -> Path:
    con = sqlite3.connect(ruta)
    con.executescript(ESQUEMA)
    ciudades = ["Ciudad Ejemplo", "Villa Ficticia", None]
    con.executemany("INSERT INTO clientes (nombre, ciudad, saldo) VALUES (?, ?, ?)",
                    [(f"Cliente {i}", ciudades[i % 3] if i % 7 else "Ciudad Ejemplo", float(i))
                     for i in range(1, 31)])
    con.executemany("INSERT INTO pedidos (cliente, total) VALUES (?, ?)", [(1 + i % 30, 10 * i) for i in range(40)])
    con.executemany("INSERT INTO productos (nombre) VALUES (?)", [("Tornillo",), ("Tuerca",)])
    con.executemany("INSERT INTO lineas (pedido, producto, cantidad) VALUES (?, ?, ?)",
                    [(1 + i % 40, 1 + i % 2, i) for i in range(60)])
    # Huérfanas: con las claves foráneas sin comprobar (como las deja SQLite por defecto).
    con.executemany("INSERT INTO pedidos (cliente, total) VALUES (?, ?)", [(999, 1), (998, 2)])
    con.executemany("INSERT INTO registro VALUES (?, ?)", [("2026-09-25", "algo"), ("2026-09-25", "algo")])
    con.execute("INSERT INTO empleados (id, jefe, nombre) VALUES (1, NULL, 'Fulano de Tal'), (2, 1, 'Mengana de Cual')")
    con.commit()
    con.close()
    return ruta


class ConBase(unittest.TestCase):
    def setUp(self) -> None:
        self.carpeta = Path(tempfile.mkdtemp(prefix="chimera_dbe_"))
        self.ruta = base_de_ejemplo(self.carpeta / "tienda.db")
        self.m = Sqlite(str(self.ruta))
        self.m.conectar()
        self.e = self.m.esquema()

    def tearDown(self) -> None:
        self.m.cerrar()
        shutil.rmtree(self.carpeta, ignore_errors=True)


class Perfil(ConBase):
    def columna(self, datos, nombre):
        return next(c for c in datos["columnas"] if c["nombre"] == nombre)

    def test_cada_columna(self):
        p = estudio.perfil(self.m, self.e.tabla("clientes"))
        self.assertEqual((p["filas"], p["muestra"]), (30, False))
        ciudad = self.columna(p, "ciudad")
        self.assertEqual(ciudad["distintos"], 2)
        self.assertGreater(ciudad["nulos"], 0)
        self.assertEqual(ciudad["repetidos"][0]["valor"], "Ciudad Ejemplo")
        saldo = self.columna(p, "saldo")
        self.assertEqual((saldo["minimo"], saldo["maximo"], saldo["media"]), (1.0, 30.0, 15.5))
        self.assertEqual(self.columna(p, "id")["distintos"], 30)

    def test_el_filtro_de_cada_valor_da_sus_filas(self):
        # Pulsar un valor repetido filtra la rejilla por él: tiene que contar lo mismo.
        p = estudio.perfil(self.m, self.e.tabla("clientes"))
        for r in self.columna(p, "ciudad")["repetidos"]:
            with self.subTest(valor=r["valor"]):
                self.assertEqual(self.m.contar("clientes", Filtro(donde=r["filtro"])), r["veces"])

    def test_una_tabla_grande_se_mira_por_muestra(self):
        p = estudio.perfil(self.m, self.e.tabla("lineas"), limite=25)
        self.assertEqual((p["filas"], p["muestra"]), (25, True))

    def test_con_una_transaccion_abierta_no_se_estudia(self):
        self.m.ejecutar("BEGIN", 1)
        with self.assertRaises(ErrorDeBase):
            estudio.perfil(self.m, self.e.tabla("clientes"))
        self.m.ejecutar("ROLLBACK", 1)


class Salud(ConBase):
    def test_lo_que_encuentra(self):
        s = estudio.salud(self.m, self.e)
        vistos = {(h["nivel"], h["tabla"], h["titulo"]) for h in s["hallazgos"]}
        esperados = {
            ("grave", "pedidos", "Filas huérfanas: 2"),
            ("aviso", "registro", "Sin clave primaria"),
            ("aviso", "pedidos", "Clave foránea sin índice: cliente"),
            ("aviso", "lineas", "Clave foránea sin índice: producto"),
            ("aviso", "huevo", "Clave foránea sin índice: gallina"),
            ("nota", "notas", "Índice que sobra: idx_notas_cliente"),
            ("nota", "vacia", "Tabla vacía"),
        }
        self.assertTrue(esperados <= vistos, esperados - vistos)
        # Lo que está bien no sale: esa clave foránea sí tiene índice.
        self.assertNotIn(("aviso", "lineas", "Clave foránea sin índice: pedido"), vistos)
        self.assertEqual(s["hallazgos"][0]["nivel"], "grave")        # lo grave, primero
        self.assertEqual(s["resumen"]["tablas"], 10)
        self.assertEqual(s["resumen"]["vistas"], 1)
        self.assertFalse(s["resumen"]["aproximadas"])
        self.assertEqual(s["tamanos"][0], {"tabla": "lineas", "filas": 60})

    def test_una_base_danada_se_dice(self):
        with mock.patch.object(Sqlite, "revisar_salud", lambda _m, _e: [estudio.Hallazgo(
                estudio.GRAVE, "", "La base está dañada", "página 3")]):
            s = estudio.salud(self.m, self.e)
        self.assertEqual(s["hallazgos"][0]["titulo"], "La base está dañada")

    def test_cancelar_corta_el_estudio(self):
        # Lo que falla se salta y el informe sigue; lo cancelado no: corta entero.
        cortada = ErrorDeBase("Cancelada.", cancelada=True)
        for que in ("filas_aproximadas", "revisar_salud"):
            with self.subTest(que=que), mock.patch.object(Sqlite, que, side_effect=cortada):
                with self.assertRaises(ErrorDeBase) as fallo:
                    estudio.salud(self.m, self.e)
                self.assertTrue(fallo.exception.cancelada)

    def test_una_comprobacion_interrumpida_no_es_una_base_danada(self):
        real = self.m._con

        class Interrumpida:
            def execute(self, sql, *args):
                if sql.startswith("PRAGMA quick_check"):
                    raise sqlite3.OperationalError("interrupted")
                return real.execute(sql, *args)

        self.m._con = Interrumpida()
        try:
            with self.assertRaises(ErrorDeBase) as fallo:
                self.m.revisar_salud(self.e)
        finally:
            self.m._con = real
        self.assertTrue(fallo.exception.cancelada)

    def test_si_falla_lo_del_motor_el_resto_sigue(self):
        with mock.patch.object(Sqlite, "revisar_salud", side_effect=RuntimeError("sin permiso")):
            s = estudio.salud(self.m, self.e)
        titulos = [h["titulo"] for h in s["hallazgos"]]
        self.assertIn("Comprobaciones del motor sin hacer", titulos)
        self.assertIn("Sin clave primaria", titulos)


class Diagrama(ConBase):
    def setUp(self) -> None:
        super().setUp()
        self.d = diagrama.diagrama(self.e, self.m.filas_aproximadas())
        self.cajas = {c["nombre"]: c for c in self.d["tablas"]}

    def test_las_madres_a_la_izquierda(self):
        x = {n: c["x"] for n, c in self.cajas.items()}
        self.assertLess(x["clientes"], x["pedidos"])
        self.assertLess(x["pedidos"], x["lineas"])
        self.assertLess(x["productos"], x["lineas"])
        self.assertEqual(self.cajas["lineas"]["filas"], 60)
        # Sin relaciones: aparte, debajo de todo.
        self.assertTrue(self.cajas["registro"]["suelta"])
        self.assertGreater(self.cajas["registro"]["y"], self.d["ySueltas"])
        self.assertFalse(self.cajas["clientes"]["suelta"])
        self.assertNotIn("ventas", self.cajas)              # las vistas no son cajas

    def test_nada_se_pisa(self):
        cajas = self.d["tablas"]
        for i, a in enumerate(cajas):
            for b in cajas[i + 1:]:
                solapan = a["x"] < b["x"] + b["ancho"] and b["x"] < a["x"] + a["ancho"] and \
                    a["y"] < b["y"] + b["alto"] and b["y"] < a["y"] + a["alto"]
                self.assertFalse(solapan, (a["nombre"], b["nombre"]))
            self.assertLessEqual(a["x"] + a["ancho"], self.d["ancho"])
            self.assertLessEqual(a["y"] + a["alto"], self.d["alto"])

    def test_las_flechas_salen_de_su_columna(self):
        # La ventana las traza desde donde estén las tarjetas: aquí, de qué fila a qué fila.
        a = next(a for a in self.d["aristas"] if a["hasta"] == "lineas" and a["desde"] == "pedidos")
        madre, hija = self.cajas["pedidos"], self.cajas["lineas"]
        self.assertEqual(a["filaHasta"], [c["nombre"] for c in hija["columnas"]].index("pedido"))
        self.assertEqual(a["filaDesde"], [c["nombre"] for c in madre["columnas"]].index("id"))
        self.assertEqual((self.d["cabecera"], self.d["fila"]), (diagrama.CABECERA, diagrama.FILA))
        # La clave primaria y las foráneas, arriba de la tarjeta.
        self.assertEqual([c["nombre"] for c in hija["columnas"]][:3], ["id", "pedido", "producto"])
        self.assertTrue(any(a["desde"] == a["hasta"] == "empleados" for a in self.d["aristas"]))
        self.assertEqual(len(self.d["aristas"]), 7)

    def test_cada_grupo_relacionado_aparte(self):
        isla = {n: c["isla"] for n, c in self.cajas.items()}
        self.assertEqual(self.d["islas"], 3)
        self.assertEqual(len({isla[n] for n in ("clientes", "pedidos", "lineas", "productos", "notas")}), 1)
        self.assertNotEqual(isla["huevo"], isla["clientes"])
        self.assertEqual(isla["huevo"], isla["gallina"])
        self.assertNotIn(isla["empleados"], (isla["clientes"], isla["huevo"]))
        self.assertEqual(isla["registro"], -1)
        # La mayor, primero (arriba).
        self.assertEqual(isla["clientes"], 0)

    def test_todo_centrado(self):
        # Las islas (en una fila, aquí) y el muro de sueltas: centrados a lo ancho (a un píxel, por redondeo).
        centro = self.d["ancho"] / 2
        for grupo in ([c for c in self.d["tablas"] if c["suelta"]], [c for c in self.d["tablas"] if c["isla"] >= 0]):
            izquierda, derecha = min(c["x"] for c in grupo), max(c["x"] + c["ancho"] for c in grupo)
            self.assertLessEqual(abs((izquierda + derecha) / 2 - centro), 1)
        # Cada capa, centrada en el alto de su isla: clientes y productos (capa 0) a la altura media de lineas.
        medio = lambda cs: (min(c["y"] for c in cs) + max(c["y"] + c["alto"] for c in cs)) / 2     # noqa: E731
        self.assertLessEqual(abs(medio([self.cajas["clientes"], self.cajas["productos"]]) - medio([self.cajas["lineas"]])), 1)

    def test_lo_movido_se_recuerda_por_base(self):
        with mock.patch.object(registry, "HOME", self.carpeta / "home"):
            self.assertEqual(diagrama.posiciones("a"), {})
            diagrama.guardar_posiciones("a", {"clientes": [10, 20.26]})
            diagrama.guardar_posiciones("b", {"pedidos": [1, 2]})
            self.assertEqual(diagrama.posiciones("a"), {"clientes": [10.0, 20.3]})
            diagrama.guardar_posiciones("a", {})                      # «Reordenar»: se olvida
            self.assertEqual(diagrama.posiciones("a"), {})
            self.assertEqual(diagrama.posiciones("b"), {"pedidos": [1.0, 2.0]})
            for i in range(diagrama.MAX_BASES + 5):
                diagrama.guardar_posiciones(f"base{i}", {"t": [0, 0]})
            self.assertEqual(diagrama.posiciones("b"), {})            # la más vieja se olvida
            (self.carpeta / "home" / "db_diagramas.json").write_text("{roto", encoding="utf-8")
            self.assertEqual(diagrama.posiciones("base70"), {})

    def test_un_ciclo_no_cuelga(self):
        self.assertIn("huevo", self.cajas)
        self.assertIn("gallina", self.cajas)

    def test_tarjetas_con_muchas_columnas(self):
        columnas = ", ".join(f"c{i} TEXT" for i in range(30))
        self.m.ejecutar(f"CREATE TABLE ancha (id INTEGER PRIMARY KEY, {columnas})", 1)
        d = diagrama.diagrama(self.m.esquema())
        ancha = next(c for c in d["tablas"] if c["nombre"] == "ancha")
        self.assertEqual((len(ancha["columnas"]), ancha["mas"]), (diagrama.MAX_COLUMNAS, 31 - diagrama.MAX_COLUMNAS))


class Dependientes(ConBase):
    def test_lo_que_arrastra_borrar(self):
        d = diagrama.dependientes(self.e, "clientes")
        efectos = {(e["tabla"], e["regla"], e["nivel"]) for e in d["efectos"]}
        self.assertEqual(efectos, {("pedidos", "CASCADE", 1), ("notas", "SET NULL", 1),
                                   ("lineas", "CASCADE", 2)})
        self.assertEqual(d["vistas"], ["ventas"])
        self.assertFalse(d["bloquea"])
        productos = diagrama.dependientes(self.e, "productos")
        self.assertTrue(productos["bloquea"])                       # RESTRICT: no deja borrar
        self.assertEqual(productos["vistas"], [])
        self.assertEqual(diagrama.dependientes(self.e, "no_existe")["efectos"], [])


class IdaYVuelta(ConBase):
    def test_el_esquema_vuelve_igual(self):
        self.assertEqual(Esquema.desde_dict(self.e.a_dict()), self.e)


class Puente(unittest.TestCase):
    def setUp(self) -> None:
        self.carpeta = Path(tempfile.mkdtemp(prefix="chimera_dbep_"))
        self._home = mock.patch.object(registry, "HOME", self.carpeta / "home")
        self._home.start()
        self.ruta = str(base_de_ejemplo(self.carpeta / "tienda.db"))
        self.puente = DbBridge()
        self.llegado = {}
        self.puente.esquemaListo.connect(lambda r, d: self.llegado.__setitem__("esquema", d))
        self.puente.perfilListo.connect(lambda r, t, d: self.llegado.__setitem__("perfil", (t, d)))
        self.puente.saludLista.connect(lambda r, d: self.llegado.__setitem__("salud", d))
        self.puente.diagramaListo.connect(lambda r, d: self.llegado.__setitem__("diagrama", d))
        self.puente.abrirBase(self.ruta)
        self.assertTrue(esperar(lambda: "esquema" in self.llegado))

    def tearDown(self) -> None:
        self.puente.cerrar_todo()
        self._home.stop()
        shutil.rmtree(self.carpeta, ignore_errors=True)

    def test_llega_todo_sin_esperar_en_la_ventana(self):
        self.puente.perfil(self.ruta, "clientes")
        self.puente.salud(self.ruta)
        self.puente.diagrama(self.ruta)
        self.assertTrue(esperar(lambda: {"perfil", "salud", "diagrama"} <= set(self.llegado)))
        tabla, perfil = self.llegado["perfil"]
        saldo = next(c for c in perfil["columnas"] if c["nombre"] == "saldo")
        self.assertEqual((tabla, saldo["minimo"], saldo["media"]), ("clientes", "1.0", "15.5"))  # ya como texto
        self.assertTrue(self.llegado["salud"]["hallazgos"])
        self.assertTrue(self.llegado["diagrama"]["aristas"])
        self.assertEqual(self.puente.dependientes(self.ruta, "clientes")["vistas"], ["ventas"])

    def test_una_tabla_que_ya_no_esta(self):
        self.puente.perfil(self.ruta, "no_existe")
        self.assertTrue(esperar(lambda: "perfil" in self.llegado))
        self.assertIn("ya no está", self.llegado["perfil"][1]["error"])


# ── contra servidores de verdad ─────────────────────────────────────────────
ESQUEMAS = {
    "postgres": [
        "CREATE TABLE clientes (id serial PRIMARY KEY, nombre text NOT NULL, datos jsonb, saldo numeric(12,2))",
        "CREATE TABLE pedidos (id serial PRIMARY KEY, cliente int REFERENCES clientes(id) ON DELETE CASCADE, "
        "total numeric(12,2))",
        "CREATE INDEX idx_total ON pedidos (total)",
        "CREATE TABLE registro (que text)",
        "CREATE VIEW ventas AS SELECT c.nombre, sum(p.total) FROM clientes c JOIN pedidos p ON p.cliente = c.id "
        "GROUP BY c.id",
    ],
    "mysql": [
        "CREATE TABLE clientes (id int AUTO_INCREMENT PRIMARY KEY, nombre varchar(80) NOT NULL, datos json, "
        "saldo decimal(12,2))",
        "CREATE TABLE pedidos (id int AUTO_INCREMENT PRIMARY KEY, cliente int, total decimal(12,2), "
        "FOREIGN KEY (cliente) REFERENCES clientes(id) ON DELETE CASCADE)",
        "CREATE INDEX idx_total ON pedidos (total)",
        "CREATE TABLE registro (que text) ENGINE=MyISAM",
        "CREATE VIEW ventas AS SELECT c.nombre, sum(p.total) AS total FROM clientes c JOIN pedidos p "
        "ON p.cliente = c.id GROUP BY c.id",
    ],
}
DATOS = [
    "INSERT INTO clientes (nombre, datos, saldo) VALUES ('Fulano de Tal', '{\"a\": 1}', 10.5), "
    "('Mengana de Cual', NULL, 20), ('Zutano 50%', '{\"a\": 1}', 30.25)",
    "INSERT INTO pedidos (cliente, total) VALUES (1, 5), (1, 7), (2, 9)",
]


class _EstudioServidor:
    motor = ""
    variable = ""

    @classmethod
    def setUpClass(cls):
        credenciales.usar_memoria()
        cls.datos = _servidor(cls.variable)
        if cls.datos is None:
            raise unittest.SkipTest(f"sin {cls.variable}")
        cls.base = "chimera_prueba_" + uuid.uuid4().hex[:8]
        admin = cls._motor(base="postgres" if cls.motor == "postgres" else "")
        admin.conectar()
        admin.ejecutar(f"CREATE DATABASE {cls.base}", 1)
        admin.cerrar()
        m = cls._motor()
        m.conectar()
        for s in ESQUEMAS[cls.motor] + DATOS:
            m.ejecutar(s, 1)
        m.cerrar()

    @classmethod
    def tearDownClass(cls):
        admin = cls._motor(base="postgres" if cls.motor == "postgres" else "")
        admin.conectar()
        admin.ejecutar(f"DROP DATABASE IF EXISTS {cls.base}", 1)
        admin.cerrar()

    @classmethod
    def _motor(cls, base=None):
        perfil = {"motor": cls.motor, "host": cls.datos["host"], "puerto": cls.datos["puerto"],
                  "usuario": cls.datos["usuario"], "base": cls.base if base is None else base, "ssl": "no"}
        if cls.motor == "postgres":
            from chimera.db.motores.postgres import Postgres
            return Postgres(perfil, cls.datos["clave"])
        from chimera.db.motores.mysql import MySql
        return MySql(perfil, cls.datos["clave"])

    def setUp(self):
        self.m = self._motor()
        self.m.conectar()
        self.e = self.m.esquema()

    def tearDown(self):
        self.m.cerrar()

    def test_perfil_con_json_y_decimales(self):
        p = estudio.perfil(self.m, self.e.tabla("clientes"))
        col = {c["nombre"]: c for c in p["columnas"]}
        self.assertEqual(p["filas"], 3)
        self.assertEqual(col["datos"]["error"], "")                     # json: se compara como texto
        self.assertEqual((col["datos"]["nulos"], col["datos"]["distintos"]), (1, 1))
        self.assertEqual(float(col["saldo"]["media"]), 20.25)
        # El filtro de un valor con % cuenta bien (con parámetros «%s» el % es especial).
        zutano = next(r for r in col["nombre"]["repetidos"] if r["valor"] == "Zutano 50%")
        self.assertEqual(self.m.contar("clientes", Filtro(donde=zutano["filtro"])), 1)

    def salud_y_diagrama(self) -> set:
        s = estudio.salud(self.m, self.e)
        vistos = {(h["tabla"], h["titulo"]) for h in s["hallazgos"]}
        self.assertIn(("registro", "Sin clave primaria"), vistos)
        self.assertTrue(s["resumen"]["aproximadas"])
        d = diagrama.diagrama(self.e, self.m.filas_aproximadas())
        cajas = {c["nombre"]: c for c in d["tablas"]}
        self.assertLess(cajas["clientes"]["x"], cajas["pedidos"]["x"])
        self.assertEqual(diagrama.dependientes(self.e, "clientes")["vistas"], ["ventas"])
        return vistos

    def test_con_una_transaccion_abierta_no_se_estudia(self):
        self.m.ejecutar("BEGIN", 1)
        with self.assertRaises(ErrorDeBase):
            estudio.salud(self.m, self.e)
        self.m.ejecutar("ROLLBACK", 1)


class EstudioPostgres(_EstudioServidor, unittest.TestCase):
    motor, variable = "postgres", "CHIMERA_PRUEBA_PG"

    def test_salud_y_diagrama(self):
        vistos = self.salud_y_diagrama()
        self.assertIn(("pedidos", "Clave foránea sin índice: cliente"), vistos)
        self.assertIn(("pedidos", "Índice sin usar: idx_total"), vistos)


class EstudioMySql(_EstudioServidor, unittest.TestCase):
    motor, variable = "mysql", "CHIMERA_PRUEBA_MYSQL"

    def test_salud_y_diagrama(self):
        vistos = self.salud_y_diagrama()
        self.assertIn(("registro", "Tabla MyISAM"), vistos)
        # InnoDB crea él mismo el índice de cada clave foránea: no hay nada que avisar,
        # y aunque nadie lo haya usado tampoco se propone quitarlo (no se puede).
        self.assertNotIn(("pedidos", "Clave foránea sin índice: cliente"), vistos)
        self.assertNotIn(("pedidos", "Índice sin usar: cliente"), vistos)
        self.assertIn(("pedidos", "Índice sin usar: idx_total"), vistos)


if __name__ == "__main__":
    unittest.main()
