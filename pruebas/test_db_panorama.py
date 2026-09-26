"""
test_db_panorama.py — todas las tablas de una base de un vistazo (`db/panorama.py`).

Una base como las de exámenes médicos de la captura: sin claves foráneas, con
`nombre_completo` en muchas tablas y alguna columna que nombra a otra tabla
(`jugador_id`, `cedula`). Y la de `test_db_estudio.py`, con sus claves declaradas.
Contra PostgreSQL y MySQL, con las mismas variables que `test_db_servidores.py`.
"""
from __future__ import annotations

import datetime
import shutil
import sqlite3
import tempfile
import time
import unittest
import uuid
from pathlib import Path

from chimera.db import credenciales, panorama
from chimera.db.esquema import Columna, Esquema, Tabla
from chimera.db.motores.sqlite import Sqlite

from .test_db_estudio import base_de_ejemplo
from .test_db_servidores import _servidor

HOY = datetime.date.today()


def base_sigi(ruta: Path, extra: int = 0) -> Path:
    """Jugadores y sus exámenes: unidos por el nombre (y alguna por cédula), sin claves foráneas."""
    con = sqlite3.connect(ruta)
    con.executescript("""
        CREATE TABLE jugadores (cedula TEXT PRIMARY KEY, nombre_completo TEXT, posicion TEXT);
        CREATE TABLE criterios_alta_medica (id INTEGER PRIMARY KEY, fecha_lesion DATE, nombre_completo TEXT,
                                            fecha_alta DATE, diagnostico TEXT, cedula TEXT);
        CREATE TABLE dinanometria (id INTEGER PRIMARY KEY, nombre_completo TEXT, fecha TEXT, fuerza REAL,
                                   observaciones TEXT);
        CREATE TABLE control_fatiga (id INTEGER PRIMARY KEY, jugador_id TEXT, nombre_completo TEXT, fecha TEXT);
        CREATE TABLE bienestar_jugador (id INTEGER PRIMARY KEY, nombre_completo TEXT, sueno INTEGER,
                                        actualizado TEXT, fecha TEXT);
        CREATE TABLE desparasitacion (id INTEGER PRIMARY KEY, nombre_completo TEXT, fecha TEXT);
    """)
    con.executemany("INSERT INTO jugadores VALUES (?, ?, 'Delantero')", [("101", "Fulano de Tal"), ("102", "Mengana de Cual")])
    con.executemany("INSERT INTO criterios_alta_medica (fecha_lesion, nombre_completo, fecha_alta) VALUES (?, ?, ?)",
                    [("2025-03-12", "Fulano de Tal", "2025-03-19"), ("2025-05-07", "Mengana de Cual", "2025-05-12")])
    con.executemany("INSERT INTO dinanometria (nombre_completo, fecha, fuerza) VALUES (?, ?, ?)",
                    [("Fulano de Tal", (HOY - datetime.timedelta(days=d)).isoformat(), 30.0) for d in (40, 3)])
    con.executemany("INSERT INTO bienestar_jugador (nombre_completo, sueno, actualizado, fecha) VALUES (?, 7, ?, ?)",
                    [("Fulano de Tal", "2026-01-02 10:00:00", "2020-01-01")])
    for i in range(extra):
        con.execute(f"CREATE TABLE extra_{i} (id INTEGER PRIMARY KEY, nombre_completo TEXT, fecha TEXT)")
        con.executemany(f"INSERT INTO extra_{i} (nombre_completo, fecha) VALUES ('X', '2024-01-01')", [()] * (i % 50))
    con.commit()
    con.close()
    return ruta


class ConBase(unittest.TestCase):
    def abrir(self, ruta: Path) -> Sqlite:
        m = Sqlite(str(ruta))
        m.conectar()
        self.addCleanup(m.cerrar)
        return m

    def setUp(self) -> None:
        self.carpeta = Path(tempfile.mkdtemp(prefix="chimera_pano_"))
        self.addCleanup(shutil.rmtree, self.carpeta, True)


class Relaciones(ConBase):
    def test_las_declaradas(self):
        m = self.abrir(base_de_ejemplo(self.carpeta / "t.db"))
        rels = panorama.relaciones(m.esquema())
        self.assertIn({"desde": "pedidos", "columnas": ["cliente"], "hacia": "clientes", "a_columnas": ["id"],
                       "tipo": "declarada", "motivo": "clave foránea"}, rels)
        self.assertFalse([r for r in rels if r["tipo"] == "deducida"])

    def test_deducidas_de_los_nombres(self):
        m = self.abrir(base_sigi(self.carpeta / "s.db"))
        rels = {(r["desde"], r["columnas"][0], r["hacia"], r["tipo"]) for r in panorama.relaciones(m.esquema())}
        self.assertEqual(rels, {("control_fatiga", "jugador_id", "jugadores", "deducida"),
                                ("criterios_alta_medica", "cedula", "jugadores", "deducida")})

    def test_formas_de_nombrar(self):
        def tabla(nombre, *columnas, pk="id"):
            return Tabla(nombre, columnas=[Columna(c, pk=1 if c == pk else 0) for c in (pk,) + columnas])
        e = Esquema(tablas=[tabla("clientes"), tabla("paises"), tabla("categories"),
                            tabla("pedidos", "clienteId", "id_pais", "category_id", "valid", "uuid"),
                            tabla("empleados", "empleado_id")])
        rels = {(r["desde"], r["columnas"][0], r["hacia"]) for r in panorama.relaciones(e)}
        self.assertEqual(rels, {("pedidos", "clienteId", "clientes"), ("pedidos", "id_pais", "paises"),
                                ("pedidos", "category_id", "categories")})


class Panorama(ConBase):
    def test_columnas_en_comun_sin_las_genericas(self):
        m = self.abrir(base_sigi(self.carpeta / "s.db"))
        p = panorama.panorama(m, m.esquema())
        self.assertEqual(p["compartidas"][0]["columna"], "nombre_completo")
        self.assertEqual(len(p["compartidas"][0]["tablas"]), 6)
        comunes = {c["columna"] for c in p["compartidas"]}
        self.assertFalse(comunes & {"id", "fecha", "observaciones", "cedula", "jugador_id"})

    def test_filas_y_la_fecha_mas_reciente(self):
        m = self.abrir(base_sigi(self.carpeta / "s.db"))
        p = panorama.panorama(m, m.esquema())
        t = {x["nombre"]: x for x in p["tablas"]}
        self.assertEqual((t["jugadores"]["filas"], t["jugadores"]["exactas"]), (2, True))
        self.assertEqual(t["criterios_alta_medica"]["fecha"], {"columna": "fecha_lesion", "valor": "2025-05-07"})
        self.assertEqual(t["dinanometria"]["fecha"]["valor"], (HOY - datetime.timedelta(days=3)).isoformat())
        # «actualizado» dice mejor cuándo se tocó que «fecha».
        self.assertEqual(t["bienestar_jugador"]["fecha"], {"columna": "actualizado", "valor": "2026-01-02 10:00:00"})
        self.assertIsNone(t["desparasitacion"]["fecha"])                   # vacía: no se mira

    def test_el_resumen(self):
        m = self.abrir(base_sigi(self.carpeta / "s.db"))
        r = panorama.panorama(m, m.esquema())["resumen"]
        self.assertEqual((r["tablas"], r["filas"], r["declaradas"], r["deducidas"], r["vacias"], r["sueltas"]),
                         (6, 7, 0, 2, 2, 3))

    def test_con_una_transaccion_abierta_no_se_mide(self):
        m = self.abrir(base_sigi(self.carpeta / "s.db"))
        m.ejecutar("BEGIN", 1)
        try:
            with self.assertRaises(Exception):
                panorama.panorama(m, m.esquema())
        finally:
            m.ejecutar("ROLLBACK", 1)

    def test_trescientas_tablas_en_poco_tiempo(self):
        m = self.abrir(base_sigi(self.carpeta / "g.db", extra=300))
        inicio = time.process_time()
        p = panorama.panorama(m, m.esquema())
        cpu = time.process_time() - inicio
        self.assertEqual(p["resumen"]["tablas"], 306)
        self.assertLess(cpu, 1.5, f"{cpu:.2f} s de CPU")


class Mapa(unittest.TestCase):
    def test_cada_una_su_area_sin_pisarse(self):
        valores = [120, 40, 40, 10, 5, 1]
        celdas = panorama.repartir(valores, 800, 500)
        total = sum(valores)
        for v, (x, y, w, h) in zip(valores, celdas):
            self.assertAlmostEqual(w * h, v / total * 800 * 500, delta=1)
            self.assertTrue(-0.01 <= x and x + w <= 800.01 and -0.01 <= y and y + h <= 500.01)
        for i, a in enumerate(celdas):
            for b in celdas[i + 1:]:
                solapa = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]) > 0.01 and \
                    min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]) > 0.01
                self.assertFalse(solapa, (a, b))

    def test_las_pequenas_y_vacias_se_ven(self):
        pesos = panorama.pesos([100_000, 0, 3])
        self.assertGreaterEqual(pesos[1], 100_000 * 0.006)
        self.assertEqual(panorama.repartir([], 100, 100), [])


class _PanoramaServidor:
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
        for s in ("CREATE TABLE jugadores (cedula varchar(20) PRIMARY KEY, nombre_completo varchar(80))",
                  "CREATE TABLE examenes (id int PRIMARY KEY, cedula varchar(20), nombre_completo varchar(80), fecha date)",
                  "INSERT INTO jugadores VALUES ('101', 'Fulano de Tal'), ('102', 'Mengana de Cual')",
                  "INSERT INTO examenes VALUES (1, '101', 'Fulano de Tal', '2025-05-07'), (2, '102', 'Mengana de Cual', '2025-05-12')"):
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

    def test_cuenta_de_verdad_lo_pequeno_y_mide(self):
        m = self._motor()
        m.conectar()
        try:
            p = panorama.panorama(m, m.esquema())
        finally:
            m.cerrar()
        t = {x["nombre"]: x for x in p["tablas"]}
        # La estimación de InnoDB (o reltuples sin ANALYZE) puede decir 0: se cuenta de verdad.
        self.assertEqual((t["examenes"]["filas"], t["examenes"]["exactas"]), (2, True))
        self.assertGreater(t["examenes"]["bytes"], 0)
        self.assertEqual(t["examenes"]["fecha"], {"columna": "fecha", "valor": "2025-05-12"})
        self.assertIn(("examenes", "jugadores"), {(r["desde"], r["hacia"]) for r in p["relaciones"]})


class PanoramaPostgres(_PanoramaServidor, unittest.TestCase):
    motor, variable = "postgres", "CHIMERA_PRUEBA_PG"


class PanoramaMySql(_PanoramaServidor, unittest.TestCase):
    motor, variable = "mysql", "CHIMERA_PRUEBA_MYSQL"


if __name__ == "__main__":
    unittest.main()
