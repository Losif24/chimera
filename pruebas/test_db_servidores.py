"""
test_db_servidores.py — PostgreSQL y MySQL en Chimera DB.

Siempre: los dialectos (comillas, parámetros, literales), el SQL de guardar de
cada motor y las conexiones guardadas (la contraseña nunca en un archivo).

Contra servidores de verdad sólo si se dicen dónde, «host:puerto:usuario:clave»:
    CHIMERA_PRUEBA_PG=127.0.0.1:5432:postgres:…   CHIMERA_PRUEBA_MYSQL=127.0.0.1:3306:root:…
Cada prueba crea su propia base (chimera_prueba_<azar>) y la borra al terminar;
sin esas variables se saltan: publicar no depende de ningún servidor.
"""
from __future__ import annotations

import decimal
import json
import os
import shutil
import tempfile
import threading
import time
import unittest
import uuid
from pathlib import Path
from unittest import mock

from chimera.core.store import registry
from chimera.db import cambios, conexiones, credenciales
from chimera.db.dialectos import MYSQL, POSTGRES, SQLITE
from chimera.db.motores.base import ErrorDeBase, Filtro


def setUpModule():
    # Nada de estas pruebas toca el Administrador de credenciales de Windows.
    credenciales.usar_memoria()


class Dialectos(unittest.TestCase):
    def test_nombres_y_parametros(self):
        self.assertEqual(SQLITE.comillas('a"b'), '"a""b"')
        self.assertEqual(MYSQL.comillas("a`b"), "`a``b`")
        self.assertEqual(POSTGRES.cualificado("ventas", "cupones"), '"ventas"."cupones"')
        # Con parámetros «%s», un % en un nombre se dobla; con «?» no hace falta.
        self.assertEqual(POSTGRES.comillas_param("50%"), '"50%%"')
        self.assertEqual(SQLITE.comillas_param("50%"), '"50%"')

    def test_literales_de_cada_motor(self):
        self.assertEqual(MYSQL.literal("a\\b'c"), "'a\\\\b''c'")      # MySQL lee «\\» como escape
        self.assertEqual(POSTGRES.literal("a\\b'c"), "'a\\b''c'")
        self.assertEqual(POSTGRES.literal(decimal.Decimal("10.50")), "10.50")
        self.assertEqual(POSTGRES.literal(None), "NULL")

    def test_guardar_en_cada_dialecto(self):
        pg = cambios.sentencias("cupones", ["codigo"], [(["VERANO"], {"descuento": "20"})], [], [{}],
                                dialecto=POSTGRES, tabla_sql='"ventas"."cupones"')
        self.assertEqual([(s.sql, s.params) for s in pg], [
            ('UPDATE "ventas"."cupones" SET "descuento" = %s WHERE "codigo" = %s', ["20", "VERANO"]),
            ('INSERT INTO "ventas"."cupones" DEFAULT VALUES', [])])
        self.assertEqual(pg[0].legible, 'UPDATE "ventas"."cupones" SET "descuento" = \'20\' WHERE "codigo" = \'VERANO\';')
        my = cambios.sentencias("productos", ["id"], [], [[3]], [{}], dialecto=MYSQL)
        self.assertEqual([s.sql for s in my], ["DELETE FROM `productos` WHERE `id` = %s",
                                               "INSERT INTO `productos` () VALUES ()"])

    def test_en_un_servidor_el_texto_va_tal_cual(self):
        # El servidor sabe el tipo de cada columna y convierte él (fechas, booleanos, decimales).
        self.assertEqual(cambios.convertir("12", "integer", "postgres"), "12")
        self.assertEqual(cambios.convertir("12", "INTEGER"), 12)


class Conexiones(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="chimera_conexiones_"))
        self._home = mock.patch.object(registry, "HOME", self.home)
        self._home.start()

    def tearDown(self) -> None:
        self._home.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    DATOS = {"motor": "postgres", "host": "db.example.com", "puerto": "5432", "base": "tienda",
             "usuario": "fulano", "ssl": "exigir"}

    def test_la_contrasena_nunca_va_al_archivo(self):
        p = conexiones.guardar(dict(self.DATOS), "secreto-muy-secreto", recordar=True)
        self.assertTrue(p["ok"])
        self.assertNotIn("secreto", (self.home / "db_conexiones.json").read_text(encoding="utf-8"))
        self.assertEqual(credenciales.leer(p["id"]), "secreto-muy-secreto")
        self.assertTrue(conexiones.perfil(p["id"])["recordada"])
        # Sin «recordar», la que hubiera se olvida.
        conexiones.guardar({**self.DATOS, "id": p["id"]}, "", recordar=False)
        self.assertIsNone(credenciales.leer(p["id"]))

    def test_borrar_olvida_tambien_la_contrasena(self):
        p = conexiones.guardar(dict(self.DATOS), "x", recordar=True)
        conexiones.borrar(p["id"])
        self.assertEqual(conexiones.leer(), [])
        self.assertIsNone(credenciales.leer(p["id"]))

    def test_dos_perfiles_a_la_misma_base_son_dos_conexiones(self):
        # Uno normal y otro de producción (sólo lectura) no pueden compartir conexión.
        a = conexiones.guardar(dict(self.DATOS))
        b = conexiones.guardar({**self.DATOS, "produccion": True})
        self.assertNotEqual(a["ruta"], b["ruta"])
        self.assertTrue(a["ruta"].startswith("postgres://fulano@db.example.com:5432/tienda#"))

    def test_sin_contrasena_no_se_guarda_ninguna(self):
        p = conexiones.guardar({**self.DATOS, "sin_clave": True}, "sobra", recordar=True)
        self.assertTrue(conexiones.perfil(p["id"])["sin_clave"])
        self.assertIsNone(credenciales.leer(p["id"]))
        # Recordar una de verdad al conectar lo deshace; recordar «vacía» lo vuelve a poner.
        conexiones.marcar_sin_clave(p["id"], False)
        self.assertFalse(conexiones.perfil(p["id"])["sin_clave"])
        credenciales.guardar(p["id"], "fulano", "otra")
        conexiones.marcar_sin_clave(p["id"], True)
        self.assertTrue(conexiones.perfil(p["id"])["sin_clave"])
        self.assertIsNone(credenciales.leer(p["id"]))

    def test_conectar_sin_contrasena(self):
        """La conexión de la captura: un MySQL local sin contraseña. Antes, la ventanita no
        dejaba conectar con el campo vacío y volvía a preguntar siempre."""
        from PySide6.QtGui import QGuiApplication
        from chimera.ui.db_bridge import DbBridge
        QGuiApplication.instance() or QGuiApplication([])
        # Al puerto 1 de esta máquina, donde no escucha nadie (nunca a un servidor de verdad).
        p = conexiones.guardar({**self.DATOS, "motor": "mysql", "host": "127.0.0.1", "puerto": 1})
        puente = DbBridge()
        try:
            self.assertTrue(puente.conectar(p["id"], "")["pideClave"])
            # Lo escrito en la ventanita va tal cual, también vacío.
            self.assertTrue(puente.conectarCon(p["id"], "")["ok"])
            puente.cerrarBase(p["ruta"])
            # «Recordar» con el campo vacío: no se vuelve a preguntar.
            puente.recordarClave(p["id"], "")
            self.assertTrue(conexiones.perfil(p["id"])["sin_clave"])
            self.assertTrue(puente.conectar(p["id"], "")["ok"])
            puente.cerrarBase(p["ruta"])
            # Y si luego resulta que sí la pide y se escribe, se recuerda ésa.
            puente.recordarClave(p["id"], "secreta")
            self.assertEqual((conexiones.perfil(p["id"])["sin_clave"], credenciales.leer(p["id"])), (False, "secreta"))
        finally:
            puente.cerrar_todo()

    def test_lo_que_falta_se_dice(self):
        casos = {"Elige PostgreSQL o MySQL.": {**self.DATOS, "motor": "oracle"},
                 "Falta el servidor (localhost, una IP o un nombre).": {**self.DATOS, "host": " "},
                 "El puerto tiene que ser un número entre 1 y 65535.": {**self.DATOS, "puerto": "70000"},
                 "Falta el usuario.": {**self.DATOS, "usuario": ""},
                 "En MySQL hace falta el nombre de la base.": {**self.DATOS, "motor": "mysql", "base": ""}}
        for error, datos in casos.items():
            with self.subTest(error=error):
                self.assertEqual(conexiones.guardar(datos), {"ok": False, "error": error})


# ── contra servidores de verdad ─────────────────────────────────────────────
def _servidor(variable: str) -> dict | None:
    valor = os.environ.get(variable, "")
    if valor.count(":") < 3:
        return None
    host, puerto, usuario, clave = valor.split(":", 3)
    return {"host": host, "puerto": int(puerto), "usuario": usuario, "clave": clave}


ESQUEMAS = {
    "postgres": [
        "CREATE TABLE clientes (id serial PRIMARY KEY, nombre text NOT NULL, correo text UNIQUE, "
        "saldo numeric(12,2) DEFAULT 0, datos jsonb)",
        "CREATE TABLE pedidos (id serial PRIMARY KEY, cliente int NOT NULL REFERENCES clientes(id) ON DELETE RESTRICT, "
        "total numeric(20,2))",
        "CREATE SCHEMA ventas", "CREATE TABLE ventas.cupones (codigo text PRIMARY KEY, descuento int)",
        "CREATE TABLE sin_clave (a int)",
        "CREATE VIEW resumen AS SELECT c.nombre, count(p.id) AS pedidos FROM clientes c "
        "LEFT JOIN pedidos p ON p.cliente = c.id GROUP BY c.id",
    ],
    "mysql": [
        "CREATE TABLE clientes (id int AUTO_INCREMENT PRIMARY KEY, nombre varchar(80) NOT NULL, "
        "correo varchar(120) UNIQUE, saldo decimal(12,2) DEFAULT 0, datos json)",
        "CREATE TABLE pedidos (id int AUTO_INCREMENT PRIMARY KEY, cliente int NOT NULL, total decimal(20,2), "
        "FOREIGN KEY (cliente) REFERENCES clientes(id) ON DELETE RESTRICT)",
        "CREATE TABLE sin_clave (a int)",
        "CREATE VIEW resumen AS SELECT c.nombre, count(p.id) AS pedidos FROM clientes c "
        "LEFT JOIN pedidos p ON p.cliente = c.id GROUP BY c.id",
    ],
}
DATOS = [
    "INSERT INTO clientes (nombre, correo, saldo) VALUES ('Fulano de Tal', 'fulano@example.com', 10.5), "
    "('Mengana de Cual', 'mengana@example.com', 0), ('Zutano Pérez', NULL, 50), ('Perengano 50%', 'p@example.com', 500)",
    "INSERT INTO pedidos (cliente, total) VALUES (1, 120), (1, 80), (2, 9007199254740993)",
]
ETERNA = {"postgres": "SELECT pg_sleep(60)", "mysql": "SELECT BENCHMARK(10000000000, MD5('chimera'))"}


class _ContraServidor:
    motor = ""
    variable = ""

    @classmethod
    def setUpClass(cls):
        cls.datos = _servidor(cls.variable)
        if cls.datos is None:
            raise unittest.SkipTest(f"sin {cls.variable}")
        cls.base = "chimera_prueba_" + uuid.uuid4().hex[:8]
        admin = cls._motor(base="postgres" if cls.motor == "postgres" else "")
        admin.conectar()
        admin.ejecutar(f"CREATE DATABASE {cls.base}", 1)
        admin.cerrar()

    @classmethod
    def tearDownClass(cls):
        admin = cls._motor(base="postgres" if cls.motor == "postgres" else "")
        admin.conectar()
        admin.ejecutar(f"DROP DATABASE IF EXISTS {cls.base}", 1)
        admin.cerrar()

    @classmethod
    def _motor(cls, base=None, produccion=False):
        perfil = {"motor": cls.motor, "host": cls.datos["host"], "puerto": cls.datos["puerto"],
                  "usuario": cls.datos["usuario"], "base": cls.base if base is None else base,
                  "ssl": "no", "produccion": produccion}
        if cls.motor == "postgres":
            from chimera.db.motores.postgres import Postgres
            return Postgres(perfil, cls.datos["clave"])
        from chimera.db.motores.mysql import MySql
        return MySql(perfil, cls.datos["clave"])

    def setUp(self):
        self.m = self._motor()
        self.m.conectar()
        for s in ["DROP VIEW IF EXISTS resumen", "DROP TABLE IF EXISTS pedidos", "DROP TABLE IF EXISTS clientes",
                  "DROP TABLE IF EXISTS sin_clave"] + (["DROP SCHEMA IF EXISTS ventas CASCADE"]
                                                      if self.motor == "postgres" else []):
            self.m.ejecutar(s, 1)
        for s in ESQUEMAS[self.motor] + DATOS:
            self.m.ejecutar(s, 1)

    def tearDown(self):
        self.m.cerrar()

    def guardar(self, tabla, ediciones=(), borradas=(), nuevas=()):
        info = self.m.esquema().tabla(tabla)
        return self.m.aplicar([(s.sql, s.params) for s in cambios.sentencias(
            tabla, info.clave, list(ediciones), list(borradas), list(nuevas),
            dialecto=self.m.dialecto, tabla_sql=info.nombre_sql)])

    def test_esquema_y_claves(self):
        e = self.m.esquema()
        clientes = e.tabla("clientes")
        self.assertEqual(clientes.clave, ["id"])
        self.assertEqual([c.nombre for c in clientes.columnas], ["id", "nombre", "correo", "saldo", "datos"])
        self.assertFalse(clientes.columnas[1].nula)
        self.assertEqual(e.tabla("pedidos").claves_foraneas[0].tabla, "clientes")
        self.assertFalse(e.tabla("sin_clave").editable)         # sin clave primaria: sólo lectura
        self.assertEqual(e.tabla("resumen").tipo, "vista")
        self.assertIn("CREATE", self.m.definicion("clientes"))

    def test_paginas_y_filtros(self):
        p = self.m.pagina("clientes", 0, 2, orden=[("saldo", True)])
        self.assertEqual([f[2] for f in p.filas], ["Perengano 50%", "Zutano Pérez"])
        self.assertTrue(p.mas)
        self.assertEqual(self.m.contar("clientes", Filtro(texto="50%")), 1)          # el % se busca tal cual
        self.assertEqual(self.m.contar("clientes", Filtro(donde="nombre LIKE 'F%'")), 1)
        self.assertEqual(self.m.contar("clientes", Filtro(texto="example", donde="saldo >= 10")), 2)
        enorme = self.m.pagina("pedidos", 2, 1).filas[0][3]
        self.assertEqual(enorme, decimal.Decimal("9007199254740993.00"))           # exacto, no un double

    def test_el_editor_por_trozos(self):
        r = self.m.ejecutar("SELECT id FROM clientes ORDER BY id;", 3)
        filas = [f[0] for f in r.filas]
        while r.mas and r.cursor:
            r = self.m.seguir(r.cursor, 3)
            filas += [f[0] for f in r.filas]
        self.assertEqual(filas, [1, 2, 3, 4])
        self.assertEqual(self.m.ejecutar("UPDATE clientes SET saldo = saldo WHERE id > 2", 1).afectadas, 2)

    def test_guardar_todo_o_nada(self):
        self.assertEqual(self.guardar("clientes", [([2], {"saldo": "99.50", "correo": None})], [[3]],
                                      [{"nombre": "Nuevo O'Hara \\ barra"}]), 3)
        filas = {f[1]: f for f in self.m.pagina("clientes", 0, 10).filas}
        self.assertEqual(filas[2][4], decimal.Decimal("99.50"))
        self.assertNotIn(3, filas)
        self.assertIn("Nuevo O'Hara \\ barra", [f[2] for f in filas.values()])
        with self.assertRaises(ErrorDeBase) as fallo:
            self.guardar("clientes", [([1], {"saldo": "7"}), ([2], {"nombre": None})])
        self.assertEqual(fallo.exception.indice, 1)
        self.assertEqual(self.m.pagina("clientes", 0, 1).filas[0][4], decimal.Decimal("10.50"))

    def test_una_fila_cambiada_por_detras_no_se_pisa(self):
        otro = self._motor()
        otro.conectar()
        otro.ejecutar("DELETE FROM clientes WHERE id = 4", 1)
        otro.cerrar()
        with self.assertRaises(ErrorDeBase) as fallo:
            self.guardar("clientes", [([1], {"saldo": "1"}), ([4], {"saldo": "2"})])
        self.assertIn("ya no está", fallo.exception.mensaje)

    def test_mismo_valor_no_es_fila_perdida(self):
        # MySQL cuenta las filas cambiadas; con FOUND_ROWS, las encontradas.
        self.assertEqual(self.guardar("clientes", [([1], {"saldo": "10.50"})]), 1)

    def test_claves_foraneas(self):
        with self.assertRaises(ErrorDeBase):
            self.guardar("clientes", borradas=[[1]])

    def test_produccion_es_solo_lectura_en_el_servidor(self):
        ro = self._motor(produccion=True)
        ro.conectar()
        try:
            self.assertFalse(ro.esquema().tabla("clientes").editable)
            with self.assertRaises(ErrorDeBase):
                ro.ejecutar("DELETE FROM pedidos", 1)
            with self.assertRaises(ErrorDeBase):
                ro.aplicar([("DELETE FROM pedidos", [])])
        finally:
            ro.cerrar()
        self.assertEqual(self.m.contar("pedidos"), 3)

    def test_cancelar_desde_otro_hilo(self):
        errores = []

        def correr():
            try:
                self.m.ejecutar(ETERNA[self.motor], 1)
            except ErrorDeBase as e:
                errores.append(e)

        hilo = threading.Thread(target=correr)
        hilo.start()
        time.sleep(0.8)
        inicio = time.monotonic()
        self.m.cancelar()
        hilo.join(15)
        self.assertFalse(hilo.is_alive())
        self.assertLess(time.monotonic() - inicio, 5)
        self.assertTrue(errores and errores[0].cancelada, errores)
        self.assertEqual(self.m.ejecutar("SELECT 1", 1).filas, [[1]])

    def test_json_y_exportar(self):
        from chimera.db import exportar
        self.m.ejecutar("UPDATE clientes SET datos = '{\"nivel\": \"oro\"}' WHERE id = 1", 1)
        columnas, filas = self.m.recorrer_tabla("clientes", filtro=Filtro(texto="Fulano"))
        destino = Path(tempfile.mkdtemp(prefix="chimera_exp_")) / "c.json"
        try:
            self.assertEqual(exportar.escribir("json", str(destino), columnas, filas), 1)
            fila = json.loads(destino.read_text(encoding="utf-8"))[0]
            self.assertEqual(fila["saldo"], "10.50")          # el decimal, exacto y como texto
            self.assertIn("oro", str(fila["datos"]))
        finally:
            shutil.rmtree(destino.parent, ignore_errors=True)


class PostgreSQL(_ContraServidor, unittest.TestCase):
    motor, variable = "postgres", "CHIMERA_PRUEBA_PG"

    def test_esquemas_aparte(self):
        e = self.m.esquema()
        self.assertEqual(e.tabla("ventas.cupones").nombre_sql, '"ventas"."cupones"')
        self.m.ejecutar("INSERT INTO ventas.cupones VALUES ('VERANO', 15)", 1)
        self.assertEqual(self.guardar("ventas.cupones", [(["VERANO"], {"descuento": "20"})]), 1)
        self.assertEqual(self.m.pagina("ventas.cupones", 0, 5).filas[0][2], 20)


class MySQL(_ContraServidor, unittest.TestCase):
    motor, variable = "mysql", "CHIMERA_PRUEBA_MYSQL"


if __name__ == "__main__":
    unittest.main()
