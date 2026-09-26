"""
test_db.py — Chimera DB por dentro: reconocer una base, sus recientes y lo que
piden `ch-db` y «Abrir con Chimera DB».

Las bases son archivos SQLite de verdad en una carpeta temporal; las
preferencias, en un HOME aparte.
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from chimera.cli.commands import encargo_para
from chimera.core.store import registry
from chimera.db import archivo, recientes
from chimera.entrega_rapida import encargo_por_ruta


def base_sqlite(ruta: Path) -> Path:
    """Una base de verdad, con una tabla y una fila."""
    con = sqlite3.connect(ruta)
    con.execute("CREATE TABLE clientes (id INTEGER PRIMARY KEY, nombre TEXT)")
    con.execute("INSERT INTO clientes (nombre) VALUES ('Fulano de Tal')")
    con.commit()
    con.close()
    return ruta


class ConCarpetas(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="chimera_db_home_"))
        self.carpeta = Path(tempfile.mkdtemp(prefix="chimera_db_"))
        self._home = mock.patch.object(registry, "HOME", self.home)
        self._home.start()

    def tearDown(self) -> None:
        self._home.stop()
        shutil.rmtree(self.home, ignore_errors=True)
        shutil.rmtree(self.carpeta, ignore_errors=True)


class ReconocerUnaBase(ConCarpetas):
    def test_una_base_sqlite_se_reconoce_por_la_cabecera(self):
        ruta = base_sqlite(self.carpeta / "tienda.datos")      # la extensión no importa
        info = archivo.que_es(str(ruta))
        self.assertTrue(info["ok"], info)
        self.assertEqual((info["motor"], info["nombre"]), ("sqlite", "tienda.datos"))
        self.assertEqual(info["tamano"], ruta.stat().st_size)
        self.assertEqual(Path(info["carpeta"]), self.carpeta)

    def test_una_base_vacia_tambien_vale(self):
        vacia = self.carpeta / "nueva.db"
        vacia.write_bytes(b"")
        self.assertTrue(archivo.que_es(str(vacia))["ok"])

    def test_lo_que_no_es_una_base_se_dice(self):
        texto = self.carpeta / "notas.db"
        texto.write_text("no soy una base", encoding="utf-8")
        casos = {"no es una base de datos SQLite": texto, "No existe": self.carpeta / "falta.db",
                 "No es un archivo": self.carpeta}
        for mensaje, ruta in casos.items():
            with self.subTest(mensaje=mensaje):
                info = archivo.que_es(str(ruta))
                self.assertFalse(info["ok"])
                self.assertIn(mensaje, info["error"])

    def test_leer_no_deja_restos_junto_a_la_base(self):
        ruta = base_sqlite(self.carpeta / "tienda.db")
        antes = sorted(p.name for p in self.carpeta.iterdir())
        archivo.que_es(str(ruta))
        self.assertEqual(sorted(p.name for p in self.carpeta.iterdir()), antes)

    def test_tamano_legible(self):
        for bytes_, texto in ((0, "0 B"), (812, "812 B"), (4300, "4,2 KB"), (1_363_149, "1,3 MB"),
                              (250 * 1024, "250 KB")):
            self.assertEqual(archivo.tamano_legible(bytes_), texto)


class Recientes(ConCarpetas):
    def test_la_ultima_primero_y_sin_repetir(self):
        a, b = (base_sqlite(self.carpeta / n) for n in ("a.db", "b.db"))
        recientes.anotar(str(a))
        recientes.anotar(str(b))
        recientes.anotar(str(a))
        self.assertEqual([d["nombre"] for d in recientes.leer()], ["a.db", "b.db"])

    @unittest.skipUnless(os.name == "nt", "en Windows mayúsculas y barras no cambian el archivo")
    def test_la_misma_ruta_escrita_distinto_es_la_misma(self):
        a = base_sqlite(self.carpeta / "a.db")
        recientes.anotar(str(a))
        recientes.anotar(str(a).upper().replace("\\", "/"))
        self.assertEqual(len(recientes.leer()), 1)

    def test_la_que_ya_no_esta_se_marca_y_se_puede_olvidar(self):
        a, b = (base_sqlite(self.carpeta / n) for n in ("a.db", "b.db"))
        recientes.anotar(str(a))
        recientes.anotar(str(b))
        a.unlink()
        self.assertEqual([(d["nombre"], d["existe"]) for d in recientes.leer()], [("b.db", True), ("a.db", False)])
        recientes.olvidar(str(a))
        self.assertEqual([d["nombre"] for d in recientes.leer()], ["b.db"])

    def test_se_quedan_las_ultimas(self):
        for i in range(recientes.MAXIMO + 5):
            recientes.anotar(str(self.carpeta / f"base{i}.db"))
        lista = recientes.leer()
        self.assertEqual(len(lista), recientes.MAXIMO)
        self.assertEqual(lista[0]["nombre"], f"base{recientes.MAXIMO + 4}.db")

    def test_un_archivo_roto_no_rompe_nada(self):
        (self.home / "db_recientes.json").write_text("{esto no es json", encoding="utf-8")
        self.assertEqual(recientes.leer(), [])
        (self.home / "db_recientes.json").write_text(json.dumps([{"ruta": 3}, "x", {"ruta": ""}]),
                                                    encoding="utf-8")
        self.assertEqual(recientes.leer(), [])
        recientes.anotar(str(self.carpeta / "a.db"))
        self.assertEqual(len(recientes.leer()), 1)


class RecientesConexiones(ConCarpetas):
    """Las conexiones abiertas en DB también son recientes (el launcher las enseña y las conecta)."""

    def setUp(self) -> None:
        super().setUp()
        from chimera.db import conexiones, credenciales
        credenciales.usar_memoria()
        self.conexiones = conexiones
        self.sigi = conexiones.guardar({"motor": "mysql", "nombre": "SIGI", "host": "localhost", "puerto": 3306,
                                        "base": "examenes", "usuario": "root", "sin_clave": True})

    def test_junto_a_los_archivos_con_lo_de_hoy(self):
        a = base_sqlite(self.carpeta / "a.db")
        recientes.anotar(str(a))
        recientes.anotar_conexion(self.conexiones.perfil(self.sigi["id"]))
        primera, segunda = recientes.leer()
        self.assertEqual((primera["nombre"], primera["conexion"], primera["id"], primera["existe"]),
                         ("SIGI", True, self.sigi["id"], True))
        self.assertEqual((primera["detalle"], primera["motorNombre"]), ("localhost:3306/examenes", "MySQL"))
        self.assertEqual((segunda["nombre"], segunda["conexion"], segunda["motorNombre"]), ("a.db", False, "SQLite"))
        # Cambiarle el puerto y el nombre no la duplica: es la misma conexión (por su id).
        self.conexiones.guardar({**self.sigi, "nombre": "SIGI local", "puerto": 3307})
        recientes.anotar_conexion(self.conexiones.perfil(self.sigi["id"]))
        lista = recientes.leer()
        self.assertEqual([d["nombre"] for d in lista], ["SIGI local", "a.db"])
        self.assertEqual(lista[0]["detalle"], "localhost:3307/examenes")

    def test_la_borrada_se_marca_con_su_nombre_y_se_olvida_por_su_clave(self):
        perfil = self.conexiones.perfil(self.sigi["id"])
        recientes.anotar_conexion(perfil)
        self.conexiones.borrar(self.sigi["id"])
        d = recientes.leer()[0]
        self.assertEqual((d["nombre"], d["existe"], d["detalle"]), ("SIGI", False, "localhost:3306/examenes"))
        recientes.olvidar(perfil["ruta"])
        self.assertEqual(recientes.leer(), [])


class LoQuePideChDb(ConCarpetas):
    def test_un_archivo_se_abre(self):
        base = base_sqlite(self.carpeta / "tienda.db")
        self.assertEqual(encargo_por_ruta("db", "tienda.db", self.carpeta),
                         {"cmd": "abrirBase", "path": str(base.resolve())})

    def test_una_carpeta_no_es_una_base(self):
        mensaje = encargo_por_ruta("db", ".", self.carpeta)
        self.assertEqual(mensaje["cmd"], "focus")
        self.assertIn("carpeta", mensaje["aviso"])

    def test_una_conexion_guardada_por_su_nombre(self):
        from chimera.db import conexiones, credenciales
        credenciales.usar_memoria()
        p = conexiones.guardar({"motor": "postgres", "host": "localhost", "puerto": 5432, "usuario": "fulano",
                                "nombre": "Tienda (PostgreSQL)"})
        self.assertEqual(encargo_para("db", '"tienda (postgresql)"', self.carpeta),
                         ({"cmd": "conectar", "id": p["id"]}, None))

    def test_ni_proyectos_ni_enlaces(self):
        # Un nombre que en CODE o ANÁLISIS sería un proyecto, en DB es un archivo que falta.
        for texto in ("MiProyecto", "chimera://analisis/Demo"):
            with self.subTest(texto=texto):
                mensaje, proyecto = encargo_para("db", texto, self.carpeta)
                self.assertEqual(mensaje["cmd"], "focus")
                self.assertIn("no es un archivo", mensaje["aviso"])
                self.assertIsNone(proyecto)


if __name__ == "__main__":
    unittest.main()
