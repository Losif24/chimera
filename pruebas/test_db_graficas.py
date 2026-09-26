"""
test_db_graficas.py — las gráficas de Chimera DB: del pedido al SQL, del resultado al dibujo.

La regla que más importa: el filtro de cada barra (lo que se aplica a la tabla al
pulsarla) da EXACTAMENTE las filas que la barra cuenta, también con fechas guardadas
como texto, con intervalos de decimales, con series y con el filtro que ya tenía la
tabla. Y una gráfica nunca escribe: ni por un nombre de columna con trampa, ni por
el SQL escrito a mano, ni por una escritura escondida que pasara la primera
comprobación (la frena el propio motor, en sólo lectura).

Contra PostgreSQL y MySQL, con las mismas variables que `test_db_servidores.py`.
"""
from __future__ import annotations

import datetime
import os
import shutil
import sqlite3
import tempfile
import time
import unittest
import uuid
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QGuiApplication                         # noqa: E402

_app = QGuiApplication.instance() or QGuiApplication([])

from chimera.core.store import registry                           # noqa: E402
from chimera.db import credenciales, graficas                     # noqa: E402
from chimera.db.graficas import Pedido                            # noqa: E402
from chimera.db.motores.base import ErrorDeBase, Filtro           # noqa: E402
from chimera.db.motores.sqlite import Sqlite                      # noqa: E402
from chimera.ui.db_bridge import DbBridge                         # noqa: E402

from .test_db_puente import esperar                               # noqa: E402
from .test_db_servidores import _servidor                         # noqa: E402

#: Estados con lo que suele romper un filtro escrito a mano: comillas, `--` y `%`.
ESTADOS = ["abierto", "pagado", "enviado", None, "O'Brien -- x", "50% menos"]


def base_de_ejemplo(ruta: Path, filas: int = 120) -> Path:
    """Pedidos inventados: la fecha es TEXT (como suele estar en SQLite), `peso` tiene
    decimales que no son exactos en binario y `archivo` es un BLOB."""
    con = sqlite3.connect(ruta)
    con.executescript("""
        CREATE TABLE pedidos (id INTEGER PRIMARY KEY, fecha TEXT, estado TEXT, total REAL,
                              cliente TEXT, peso REAL, archivo BLOB);
        CREATE TABLE vacia (id INTEGER PRIMARY KEY, valor REAL);
    """)
    inicio = datetime.date(2026, 1, 1)
    con.executemany(
        "INSERT INTO pedidos (fecha, estado, total, cliente, peso, archivo) VALUES (?, ?, ?, ?, ?, ?)",
        [((inicio + datetime.timedelta(days=i * 3 // 2)).isoformat(), ESTADOS[i % len(ESTADOS)],
          (i * 7) % 100 + 0.5 * (i % 2), f"C{i % 5}", round((i % 10) * 0.1, 1), bytes([i % 3]))
         for i in range(filas)])
    con.commit()
    con.close()
    return ruta


class ConBase(unittest.TestCase):
    def setUp(self) -> None:
        self.carpeta = Path(tempfile.mkdtemp(prefix="chimera_dbg_"))
        self.ruta = base_de_ejemplo(self.carpeta / "tienda.db")
        self.m = Sqlite(str(self.ruta))
        self.m.conectar()
        self.info = self.m.esquema().tabla("pedidos")

    def tearDown(self) -> None:
        self.m.cerrar()
        shutil.rmtree(self.carpeta, ignore_errors=True)

    def dibujo(self, **pedido) -> dict:
        return graficas.graficar(self.m, self.info, Pedido(**pedido))

    def filas_de(self, filtro: str) -> int:
        return self.m.contar("pedidos", Filtro(donde=filtro))

    def cada_barra_filtra_sus_filas(self, d: dict) -> None:
        """Para «filas (cuántas)»: pulsar la barra tiene que enseñar tantas filas como cuenta."""
        for s, serie in enumerate(d["series"]):
            for c, valor in enumerate(d["valores"][s]):
                filtro = d["filtros"][s][c]
                with self.subTest(serie=serie, categoria=d["categorias"][c]):
                    self.assertTrue(filtro, "sin filtro")
                    self.assertEqual(self.filas_de(filtro), valor or 0, filtro)


class QueEsCadaColumna(ConBase):
    def test_una_fecha_guardada_como_texto_es_una_fecha(self):
        clase = graficas.clases(self.m, self.info)
        self.assertEqual((clase["fecha"], clase["total"], clase["estado"], clase["archivo"]),
                         ("fecha", "numero", "texto", "texto"))

    def test_lo_primero_que_se_dibuja_es_por_mes(self):
        d = graficas.graficar(self.m, self.info, Pedido(x=""), conocer=True)
        self.assertEqual((d["pedido"]["x"], d["pedido"]["agrupar"]), ("fecha", "mes"))
        self.assertEqual(d["categorias"][:2], ["2026-01", "2026-02"])
        self.assertIn({"nombre": "fecha", "tipo": "TEXT", "clase": "fecha"}, d["columnas"])


class CadaBarraEsSuFiltro(ConBase):
    def test_por_valor_con_null_comillas_y_porcentaje(self):
        d = self.dibujo(x="estado")
        self.assertEqual(sorted(d["categorias"]), sorted(["NULL", "O'Brien -- x", "50% menos", "abierto",
                                                          "enviado", "pagado"]))
        self.assertEqual(sum(d["valores"][0]), 120)
        self.cada_barra_filtra_sus_filas(d)

    def test_por_mes_y_por_semana(self):
        for paso in ("dia", "semana", "mes", "anio"):
            with self.subTest(paso=paso):
                d = self.dibujo(x="fecha", agrupar=paso, limite=500)
                self.assertEqual(sum(d["valores"][0]), 120)
                self.cada_barra_filtra_sus_filas(d)

    def test_con_series(self):
        d = self.dibujo(x="fecha", agrupar="mes", serie="estado")
        self.assertEqual(len(d["series"]), 6)
        self.assertEqual(sum(sum(v or 0 for v in s) for s in d["valores"]), 120)
        self.cada_barra_filtra_sus_filas(d)

    def test_intervalos_enteros_sin_huecos(self):
        d = self.dibujo(x="total", agrupar="intervalos", intervalos=10)
        self.assertEqual(d["categorias"][0], "0 – 10")
        self.assertEqual(len(d["categorias"]), 10)
        self.assertEqual(sum(d["valores"][0]), 120)
        self.cada_barra_filtra_sus_filas(d)

    def test_intervalos_con_decimales_no_pierden_el_borde(self):
        # 0,9 / 0,05 da 17,999… en coma flotante: con «peso < 0,9» el 0,9 se quedaba fuera
        # del filtro aunque la barra lo contaba.
        d = self.dibujo(x="peso", agrupar="intervalos", intervalos=20)
        self.assertEqual(sum(d["valores"][0]), 120)
        self.cada_barra_filtra_sus_filas(d)

    def test_suma_y_media_coinciden_con_sus_filas(self):
        con = sqlite3.connect(self.ruta)
        try:
            for medida, funcion in (("suma", "sum"), ("media", "avg"), ("maximo", "max")):
                d = self.dibujo(x="cliente", medida=medida, columna="total")
                for c, valor in enumerate(d["valores"][0]):
                    with self.subTest(medida=medida, cliente=d["categorias"][c]):
                        real = con.execute(f"SELECT {funcion}(total) FROM pedidos WHERE {d['filtros'][0][c]}").fetchone()[0]
                        self.assertAlmostEqual(valor, real)
        finally:
            con.close()

    def test_un_dia_sin_filas_suma_cero_pero_su_media_no_existe(self):
        # Un pedido por día: cada estado falta casi todos los días. Sin filas, una suma es 0
        # y una media no existe (un hueco en la línea, no un cero que no es verdad).
        suma = self.dibujo(x="fecha", agrupar="dia", serie="estado", medida="suma", columna="total")
        media = self.dibujo(x="fecha", agrupar="dia", serie="estado", medida="media", columna="total")
        self.assertNotIn(None, [v for s in suma["valores"] for v in s])
        self.assertIn(None, [v for s in media["valores"] for v in s])

    def test_respeta_el_filtro_de_la_tabla_aunque_acabe_en_comentario(self):
        d = self.dibujo(x="estado", donde="total > 50 -- sólo los grandes")
        grandes = self.filas_de("total > 50")
        self.assertEqual(sum(d["valores"][0]), grandes)
        self.assertIn("-- sólo los grandes", d["sql"])
        self.cada_barra_filtra_sus_filas(d)

    def test_puntos(self):
        d = self.dibujo(x="total", tipo="puntos", columna="peso")
        self.assertEqual(len(d["puntos"]), 120)
        for p in d["puntos"][:20]:
            self.assertGreaterEqual(self.filas_de(p["filtro"]), 1, p["filtro"])

    def test_un_blob_no_filtra_y_cada_uno_es_su_barra(self):
        d = self.dibujo(x="archivo")
        self.assertEqual(d["categorias"], ["0x00 · 1 B", "0x01 · 1 B", "0x02 · 1 B"])
        self.assertEqual(d["valores"][0], [40, 40, 40])
        self.assertEqual(d["filtros"][0], ["", "", ""])      # sin filtro antes que uno que enseña otras filas

    def test_ordenar_por_valor_y_cortar(self):
        d = self.dibujo(x="cliente", orden="valor", limite=3)
        self.assertEqual(len(d["categorias"]), 3)
        self.assertIn("hay más", d["cortada"])
        self.assertEqual(d["valores"][0], sorted(d["valores"][0], reverse=True))

    def test_lineas_en_el_orden_del_eje(self):
        d = self.dibujo(x="fecha", agrupar="mes", tipo="lineas", orden="valor")
        self.assertEqual(d["categorias"], sorted(d["categorias"]))

    def test_una_tabla_vacia(self):
        info = self.m.esquema().tabla("vacia")
        self.assertEqual(graficas.graficar(self.m, info, Pedido(x="valor"))["categorias"], [])
        with self.assertRaises(ErrorDeBase):             # sin números no hay intervalos
            graficas.graficar(self.m, info, Pedido(x="valor", agrupar="intervalos"))


class SqlEscritoAMano(ConBase):
    def test_x_y_valor(self):
        d = graficas.graficar(self.m, self.info, Pedido(x="estado"),
                              "SELECT cliente, count(*) FROM pedidos GROUP BY 1;")
        self.assertTrue(d["libre"])
        self.assertEqual(d["categorias"], ["C0", "C1", "C2", "C3", "C4"])
        self.assertEqual(d["filtros"], [["", "", "", "", ""]])  # no se sabe qué filas son las de cada una

    def test_con_serie(self):
        d = graficas.graficar(self.m, self.info, Pedido(x="estado"),
                              "SELECT cliente, estado, count(*) FROM pedidos GROUP BY 1, 2")
        self.assertEqual(len(d["series"]), 6)

    def test_una_sola_columna_no_sirve(self):
        with self.assertRaises(ErrorDeBase):
            graficas.graficar(self.m, self.info, Pedido(x="estado"), "SELECT cliente FROM pedidos")


class NuncaEscribe(ConBase):
    def filas(self) -> int:
        con = sqlite3.connect(self.ruta)
        try:
            return con.execute("SELECT count(*) FROM pedidos").fetchone()[0]
        finally:
            con.close()

    def test_nombres_con_trampa(self):
        trampa = 'estado"; DROP TABLE pedidos; --'
        for pedido in (Pedido(x=trampa), Pedido(x="estado", serie=trampa),
                       Pedido(x="estado", medida="suma", columna=trampa),
                       Pedido(x="total", tipo="puntos", columna=trampa)):
            with self.subTest(pedido=pedido):
                with self.assertRaises(ErrorDeBase):
                    graficas.graficar(self.m, self.info, pedido)
        self.assertEqual(self.filas(), 120)

    def test_opciones_que_no_existen(self):
        for pedido in (Pedido(x="estado", tipo="tarta"), Pedido(x="estado", agrupar="1; DROP TABLE pedidos"),
                       Pedido(x="estado", medida="sum(1)); DROP TABLE pedidos; --")):
            with self.subTest(pedido=pedido):
                with self.assertRaises(ErrorDeBase):
                    graficas.graficar(self.m, self.info, pedido)

    def test_el_sql_a_mano_solo_lee(self):
        for sql in ("DELETE FROM pedidos",
                    "SELECT 1, 1; DELETE FROM pedidos",
                    "WITH x AS (SELECT 1) INSERT INTO pedidos (estado) SELECT 'x' FROM x",
                    "PRAGMA table_info(pedidos)",
                    "ATTACH 'otra.db' AS otra",
                    "UPDATE pedidos SET total = 0 -- SELECT"):
            with self.subTest(sql=sql):
                with self.assertRaises(ErrorDeBase):
                    graficas.graficar(self.m, self.info, Pedido(x="estado"), sql)
        self.assertEqual(self.filas(), 120)
        self.assertFalse((self.carpeta / "otra.db").exists())

    def test_el_filtro_de_la_tabla_no_cuela_otra_sentencia(self):
        with self.assertRaises(ErrorDeBase):
            self.dibujo(x="estado", donde="1 = 1; DROP TABLE pedidos")
        self.assertEqual(self.filas(), 120)

    def test_aunque_pasara_la_comprobacion_el_motor_no_deja_escribir(self):
        with self.assertRaises(ErrorDeBase):
            self.m.leer_solo("DELETE FROM pedidos", 10)
        self.assertEqual(self.filas(), 120)
        # Y la conexión vuelve a escribir después (el modo de sólo lectura no se queda puesto).
        self.m.aplicar([("DELETE FROM pedidos WHERE id = ?", [1])])
        self.assertEqual(self.filas(), 119)

    def test_con_una_transaccion_abierta_en_el_editor_no_se_dibuja(self):
        self.m.ejecutar("BEGIN", 1)
        try:
            with self.assertRaises(ErrorDeBase):
                self.dibujo(x="estado")
        finally:
            self.m.ejecutar("ROLLBACK", 1)


class Rapidez(unittest.TestCase):
    def test_cien_mil_filas_por_mes_e_intervalos(self):
        carpeta = Path(tempfile.mkdtemp(prefix="chimera_dbg_rapidez_"))
        try:
            ruta = base_de_ejemplo(carpeta / "grande.db", filas=100_000)
            m = Sqlite(str(ruta))
            m.conectar()
            try:
                info = m.esquema().tabla("pedidos")
                inicio = time.process_time()
                graficas.graficar(m, info, Pedido(x=""), conocer=True)
                graficas.graficar(m, info, Pedido(x="fecha", agrupar="mes", serie="estado"))
                graficas.graficar(m, info, Pedido(x="total", agrupar="intervalos"))
                cpu = time.process_time() - inicio
            finally:
                m.cerrar()
            # Lo agrupa el motor: aquí sólo llegan unas decenas de filas por gráfica.
            self.assertLess(cpu, 1.5, f"{cpu:.2f} s de CPU")
        finally:
            shutil.rmtree(carpeta, ignore_errors=True)


class Puente(unittest.TestCase):
    def setUp(self) -> None:
        self.carpeta = Path(tempfile.mkdtemp(prefix="chimera_dbgp_"))
        self._home = mock.patch.object(registry, "HOME", self.carpeta / "home")
        self._home.start()
        self.ruta = str(base_de_ejemplo(self.carpeta / "tienda.db"))
        self.puente = DbBridge()
        self.llegado = {}
        self.puente.esquemaListo.connect(lambda r, d: self.llegado.__setitem__("esquema", d))
        self.puente.graficaLista.connect(lambda n, d: self.llegado.__setitem__(n, d))
        self.puente.abrirBase(self.ruta)
        self.assertTrue(esperar(lambda: "esquema" in self.llegado))

    def tearDown(self) -> None:
        self.puente.cerrar_todo()
        self._home.stop()
        shutil.rmtree(self.carpeta, ignore_errors=True)

    def test_la_primera_vez_trae_las_columnas_y_lo_elegido(self):
        n = self.puente.graficar(self.ruta, "pedidos", {}, "", True)
        self.assertTrue(esperar(lambda: n in self.llegado))
        d = self.llegado[n]
        self.assertEqual(d["pedido"]["x"], "fecha")
        self.assertEqual(len(d["columnas"]), 7)
        n2 = self.puente.graficar(self.ruta, "pedidos", {"x": "estado"}, "", False)
        self.assertTrue(esperar(lambda: n2 in self.llegado))
        self.assertNotIn("columnas", self.llegado[n2])
        self.assertEqual(sum(self.llegado[n2]["valores"][0]), 120)

    def test_los_errores_llegan_como_error(self):
        n = self.puente.graficar(self.ruta, "no_existe", {"x": "a"}, "", False)
        self.assertIn("no está abierta", self.llegado[n]["error"])
        n = self.puente.graficar(self.ruta, "pedidos", {"x": "estado"}, "DELETE FROM pedidos", False)
        self.assertTrue(esperar(lambda: n in self.llegado))
        self.assertIn("sólo lee", self.llegado[n]["error"])


# ── contra servidores de verdad ─────────────────────────────────────────────
ESQUEMAS = {
    "postgres": [
        "CREATE TABLE pedidos (id serial PRIMARY KEY, fecha timestamptz, estado text, total numeric(12,2), "
        "pagado boolean, datos jsonb)",
    ],
    "mysql": [
        "CREATE TABLE pedidos (id int AUTO_INCREMENT PRIMARY KEY, fecha datetime, estado varchar(40), "
        "total decimal(12,2), pagado tinyint(1), datos json)",
    ],
}


def _datos() -> list[str]:
    valores = []
    for i in range(60):
        estado = ESTADOS[i % len(ESTADOS)]
        estado = "NULL" if estado is None else "'" + estado.replace("'", "''") + "'"
        fecha = datetime.datetime(2026, 1, 1, 10) + datetime.timedelta(days=i * 3)
        valores.append(f"('{fecha:%Y-%m-%d %H:%M:%S}', {estado}, {(i * 7) % 100}.5, "
                       f"{'TRUE' if i % 2 else 'FALSE'}, '{{\"a\": {i % 2}}}')")
    return ["INSERT INTO pedidos (fecha, estado, total, pagado, datos) VALUES " + ", ".join(valores)]


class _GraficasServidor:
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
        for s in ESQUEMAS[cls.motor] + _datos():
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
        self.info = self.m.esquema().tabla("pedidos")

    def tearDown(self):
        self.m.cerrar()

    def cada_barra_filtra_sus_filas(self, d: dict) -> None:
        for s in range(len(d["series"])):
            for c, valor in enumerate(d["valores"][s]):
                filtro = d["filtros"][s][c]
                with self.subTest(categoria=d["categorias"][c], serie=d["series"][s]):
                    self.assertTrue(filtro)
                    # Con parámetros «%s»: el `%` del DATE_FORMAT o de «50% menos» no puede romperlo.
                    self.assertEqual(self.m.contar("pedidos", Filtro(donde=filtro)), valor or 0, filtro)

    def test_por_mes_semana_y_con_series(self):
        for pedido in (Pedido(x="fecha", agrupar="mes"), Pedido(x="fecha", agrupar="semana", limite=500),
                       Pedido(x="fecha", agrupar="mes", serie="estado"), Pedido(x="estado"),
                       Pedido(x="total", agrupar="intervalos"), Pedido(x="pagado")):
            with self.subTest(pedido=pedido):
                d = graficas.graficar(self.m, self.info, pedido)
                self.assertEqual(sum(sum(v or 0 for v in s) for s in d["valores"]), 60)
                self.cada_barra_filtra_sus_filas(d)

    def test_la_suma_de_decimales_es_un_numero(self):
        d = graficas.graficar(self.m, self.info, Pedido(x="estado", medida="suma", columna="total"))
        self.assertTrue(all(isinstance(v, float) for v in d["valores"][0]))

    def test_una_escritura_escondida_la_frena_el_servidor(self):
        with self.assertRaises(ErrorDeBase):
            self.m.leer_solo("DELETE FROM pedidos", 10)
        self.assertEqual(self.m.contar("pedidos"), 60)
        # Y la conexión sigue escribiendo después (la transacción de sólo lectura se cerró).
        self.m.aplicar([(f"UPDATE pedidos SET estado = {self.m.dialecto.marcador} WHERE id = 1", ["abierto"])])

    def test_json_no_filtra_en_vez_de_fallar(self):
        d = graficas.graficar(self.m, self.info, Pedido(x="datos"))
        self.assertEqual((len(d["categorias"]), d["filtros"][0]), (2, ["", ""]))


class GraficasPostgres(_GraficasServidor, unittest.TestCase):
    motor, variable = "postgres", "CHIMERA_PRUEBA_PG"

    def test_un_cte_que_borra_pasa_la_comprobacion_pero_no_el_servidor(self):
        sql = "WITH d AS (DELETE FROM pedidos RETURNING estado) SELECT estado, count(*) FROM d GROUP BY 1"
        with self.assertRaises(ErrorDeBase):
            graficas.graficar(self.m, self.info, Pedido(x="estado"), sql)
        self.assertEqual(self.m.contar("pedidos"), 60)


class GraficasMySql(_GraficasServidor, unittest.TestCase):
    motor, variable = "mysql", "CHIMERA_PRUEBA_MYSQL"


if __name__ == "__main__":
    unittest.main()
