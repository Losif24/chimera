"""
test_db_usos.py — DB y CODE juntos: dónde se usa una tabla en el código, y contra qué
base ejecuta CODE un .sql (lo que viaja de uno a otro).

Un proyecto de mentira con lo que suele haber: consultas en cadenas de Python, un
modelo de ORM, un .sql con el esquema, un comentario, nombres que se parecen pero no
son la tabla (`clientes_vip`), dependencias en `node_modules` y la propia base (un
binario que también dice «clientes» por dentro).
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

from PySide6.QtGui import QGuiApplication                         # noqa: E402

_app = QGuiApplication.instance() or QGuiApplication([])

from chimera.core.store import registry                           # noqa: E402
from chimera.db import conexiones, credenciales, destinos, usos    # noqa: E402
from chimera.ui import ipc                                        # noqa: E402
from chimera.ui.db_bridge import DbBridge                         # noqa: E402

from .test_db_puente import esperar                               # noqa: E402

ARCHIVOS = {
    "app/modelos.py": 'class Cliente(Base):\n    __tablename__ = "clientes"\n    id = Column(Integer)\n',
    "app/consultas.py": ('def todos(cur):\n'
                         '    return cur.execute("SELECT * FROM clientes WHERE activo = 1").fetchall()\n'
                         '\n'
                         'clientes_vip = []          # otra cosa: no es la tabla\n'
                         'total_clientes = 0\n'
                         '# los clientes de siempre\n'),
    "sql/esquema.sql": ('CREATE TABLE IF NOT EXISTS clientes (id INTEGER PRIMARY KEY);\n'
                        'ALTER TABLE "Clientes" ADD COLUMN correo TEXT;\n'
                        'SELECT p.* FROM pedidos p JOIN public.clientes c ON c.id = p.cliente;\n'),
    "docs/notas.md": "La tabla clientes guarda a quién se vende.\n",
    "web/api.js": "db.table('clientes').where('id', 1);\n",
    "node_modules/lib/index.js": "select * from clientes\n",
}


def proyecto_de_ejemplo(raiz: Path) -> Path:
    for rel, texto in ARCHIVOS.items():
        (raiz / rel).parent.mkdir(parents=True, exist_ok=True)
        (raiz / rel).write_text(texto, encoding="utf-8")
    con = sqlite3.connect(raiz / "tienda.db")
    con.execute("CREATE TABLE clientes (id INTEGER PRIMARY KEY, nombre TEXT)")
    con.commit()
    con.close()
    return raiz


class ConHome(unittest.TestCase):
    """Un HOME de Chimera aparte (registro de proyectos, preferencias de DB)."""

    def setUp(self) -> None:
        self.carpeta = Path(tempfile.mkdtemp(prefix="chimera_dbu_"))
        home = self.carpeta / "home"
        home.mkdir()
        self._parches = [mock.patch.object(registry, "HOME", home),
                         mock.patch.object(registry, "STORE", home / "proyectos"),
                         mock.patch.object(registry, "REGISTRY_FILE", home / "proyectos.json")]
        for p in self._parches:
            p.start()
        credenciales.usar_memoria()
        self.raiz = proyecto_de_ejemplo(self.carpeta / "tienda")

    def tearDown(self) -> None:
        for p in reversed(self._parches):
            p.stop()
        shutil.rmtree(self.carpeta, ignore_errors=True)


class DondeSeUsa(ConHome):
    def test_lo_que_parece_sql_o_un_modelo_va_primero(self):
        r = usos.buscar(self.raiz, "clientes")
        rutas = [a["rel"] for a in r["archivos"]]
        self.assertEqual(rutas[:3], ["sql/esquema.sql", "app/consultas.py", "app/modelos.py"])
        self.assertEqual(r["resumen"], {"sql": 4, "modelo": 2, "mencion": 2})
        clases = {(a["rel"], l["linea"]): l["clase"] for a in r["archivos"] for l in a["lineas"]}
        self.assertEqual(clases[("app/modelos.py", 2)], "modelo")
        self.assertEqual(clases[("web/api.js", 1)], "modelo")          # knex / db.table("…")
        self.assertEqual(clases[("app/consultas.py", 6)], "mencion")    # un comentario

    def test_sin_parecidos_dependencias_ni_la_propia_base(self):
        r = usos.buscar(self.raiz, "clientes")
        lineas = {(a["rel"], l["linea"]) for a in r["archivos"] for l in a["lineas"]}
        self.assertNotIn(("app/consultas.py", 4), lineas)               # clientes_vip
        self.assertNotIn(("app/consultas.py", 5), lineas)               # total_clientes
        self.assertFalse(any(a["rel"].startswith("node_modules") or a["rel"].endswith(".db") for a in r["archivos"]))

    def test_sin_distinguir_mayusculas_y_lo_que_caso(self):
        r = usos.buscar(self.raiz, "clientes")
        esquema = next(a for a in r["archivos"] if a["rel"] == "sql/esquema.sql")
        alter = esquema["lineas"][1]
        self.assertEqual(alter["texto"][alter["spans"][0][0]:alter["spans"][0][1]], "Clientes")

    def test_una_tabla_de_otro_esquema_se_busca_sin_el(self):
        self.assertEqual(usos.nombre_a_buscar("ventas.cupones", "ventas"), "cupones")
        self.assertEqual(usos.nombre_a_buscar("clientes", ""), "clientes")

    def test_se_corta_y_se_cancela(self):
        r = usos.buscar(self.raiz, "clientes", limite=3)
        self.assertEqual((r["total"], r["truncado"]), (3, True))
        self.assertEqual(usos.buscar(self.raiz, "clientes", cancelado=lambda: True)["total"], 0)

    def test_una_carpeta_que_no_existe(self):
        self.assertEqual(usos.buscar(self.carpeta / "no", "clientes")["total"], 0)


class DondeBuscar(ConHome):
    def test_una_base_dentro_de_un_proyecto_busca_en_el_sin_preguntar(self):
        registry.register(self.raiz, "tienda", files=5, lines=20, languages=["Python"])
        d = usos.donde_buscar(str(self.raiz / "tienda.db"))
        self.assertEqual((d["proyecto"], d["automatico"]), ("tienda", True))

    def test_si_no_se_pregunta_y_se_recuerda(self):
        base = "postgres://fulano@127.0.0.1:5432/tienda#abc123"
        self.assertEqual(usos.donde_buscar(base), {})
        registry.register(self.raiz, "tienda", files=5, lines=20, languages=["Python"])
        self.assertEqual(usos.elegir(base, proyecto="tienda")["carpeta"], str(self.raiz))
        self.assertEqual(usos.donde_buscar(base)["proyecto"], "tienda")
        # Una carpeta que no está en la biblioteca también vale.
        suelta = str(self.carpeta / "otra.db")
        self.assertEqual(usos.elegir(suelta, carpeta=str(self.raiz / "sql"))["carpeta"], str(self.raiz / "sql"))

    def test_las_opciones_llevan_la_carpeta_de_la_base(self):
        registry.register(self.raiz, "tienda", files=5, lines=20, languages=["Python"])
        fuera = self.carpeta / "fuera"
        fuera.mkdir()
        opciones = usos.opciones(str(fuera / "x.db"))
        self.assertEqual([o["nombre"] for o in opciones], ["tienda", "La carpeta de la base"])
        # Si la base está en la raíz del proyecto, su carpeta no se repite.
        self.assertEqual([o["nombre"] for o in usos.opciones(str(self.raiz / "tienda.db"))], ["tienda"])


class DestinosDeCode(ConHome):
    def test_las_bases_junto_al_archivo_las_recientes_y_las_conexiones(self):
        perfil = conexiones.guardar({"motor": "postgres", "nombre": "Tienda (producción)", "host": "127.0.0.1",
                                     "puerto": 5432, "base": "tienda", "usuario": "fulano", "produccion": True})
        sql = self.raiz / "sql" / "esquema.sql"
        lista = destinos.listar(str(sql), str(self.raiz))
        self.assertEqual([(d["tipo"], d["nombre"], d["detalle"]) for d in lista], [
            ("sqlite", "tienda.db", "en el proyecto"),
            ("conexion", "Tienda (producción)", "PostgreSQL · 127.0.0.1:5432/tienda")])
        self.assertTrue(lista[1]["produccion"])
        self.assertEqual(lista[1]["id"], perfil["id"])

    def test_un_sql_abierto_suelto_mira_la_raiz_de_su_proyecto(self):
        sql = str(self.raiz / "sql" / "esquema.sql")
        self.assertEqual(destinos.listar(sql, ""), [])
        registry.register(self.raiz, "tienda", files=5, lines=20, languages=["Python"])
        self.assertEqual([d["nombre"] for d in destinos.listar(sql, "")], ["tienda.db"])

    def test_un_archivo_db_que_no_es_sqlite_no_sale(self):
        (self.raiz / "sql" / "falsa.db").write_text("no soy una base", encoding="utf-8")
        nombres = [d["nombre"] for d in destinos.listar(str(self.raiz / "sql" / "esquema.sql"), "")]
        self.assertNotIn("falsa.db", nombres)

    def test_se_recuerda_por_archivo_y_se_olvida_si_ya_no_existe(self):
        a, b = str(self.raiz / "sql" / "a.sql"), str(self.raiz / "sql" / "b.sql")
        base = str(self.raiz / "tienda.db")
        self.assertEqual(destinos.elegido(a), {})
        self.assertEqual(destinos.recordar(a, {"tipo": "sqlite", "ruta": base})["nombre"], "tienda.db")
        self.assertEqual(destinos.elegido(a.upper() if os.name == "nt" else a)["ruta"], base)
        self.assertEqual(destinos.elegido(b), {})
        destinos.recordar(b, {"tipo": "conexion", "id": "no-existe"})
        self.assertEqual(destinos.elegido(b), {})                      # la conexión se borró

    def test_el_mensaje_lleva_el_texto_aparte_y_solo_se_lee_una_vez(self):
        texto = "SELECT 1;\n" * 5000                                    # 50.000 caracteres
        m = destinos.mensaje("x.sql", {"tipo": "sqlite", "ruta": "t.db"}, texto, 3, 0, 0, "actual")
        self.assertEqual((m["cmd"], m["modo"], m["base"]), ("ejecutarSql", "actual", {"tipo": "sqlite", "ruta": "t.db"}))
        self.assertNotIn("texto", m)
        self.assertLess(len(str(m)), 1000)                              # cabe en una línea de órdenes
        self.assertEqual(destinos.leer_texto(m["textoEn"]), texto)
        self.assertIsNone(destinos.leer_texto(m["textoEn"]))

    def test_no_lee_ni_borra_nada_fuera_de_su_carpeta(self):
        ajeno = self.carpeta / "ajeno.sql"
        ajeno.write_text("DROP TABLE clientes;", encoding="utf-8")
        self.assertIsNone(destinos.leer_texto(str(ajeno)))
        truco = str(registry.HOME / "encargos_sql" / ".." / ".." / "ajeno.sql")
        self.assertIsNone(destinos.leer_texto(truco))
        self.assertTrue(ajeno.exists())


class Puente(ConHome):
    def setUp(self) -> None:
        super().setUp()
        registry.register(self.raiz, "tienda", files=5, lines=20, languages=["Python"])
        self.ruta = str(self.raiz / "tienda.db")
        self.puente = DbBridge()
        self.llegado = {}
        self.puente.esquemaListo.connect(lambda r, d: self.llegado.__setitem__("esquema", d))
        self.puente.usosListos.connect(lambda n, d: self.llegado.__setitem__(n, d))
        self.puente.abrirBase(self.ruta)
        self.assertTrue(esperar(lambda: "esquema" in self.llegado))

    def tearDown(self) -> None:
        self.puente.cerrar_todo()
        super().tearDown()

    def test_busca_en_su_hilo_y_una_nueva_deja_la_vieja(self):
        donde = self.puente.usosDondeBuscar(self.ruta)
        self.assertEqual(donde["proyecto"], "tienda")
        vieja = self.puente.buscarUsos(self.ruta, "clientes", donde["carpeta"])
        nueva = self.puente.buscarUsos(self.ruta, "clientes", donde["carpeta"])
        self.assertTrue(esperar(lambda: nueva in self.llegado))
        self.assertEqual(self.llegado[nueva]["resumen"]["sql"], 4)
        self.assertTrue(esperar(lambda: vieja in self.llegado))
        self.assertLessEqual(self.llegado[vieja]["total"], 8)

    def test_abrir_en_code_en_su_proyecto_o_suelto(self):
        mandados = []
        with mock.patch.object(ipc, "send", lambda rol, m: mandados.append((rol, m)) or True):
            self.puente.abrirEnCode(str(self.raiz / "app" / "modelos.py"), 2)
            suelto = self.carpeta / "suelto.sql"
            suelto.write_text("SELECT 1;", encoding="utf-8")
            self.puente.abrirEnCode(str(suelto), 1)
        self.assertEqual(mandados[0], ("code", {"cmd": "openFile", "project": "tienda", "path": "app/modelos.py", "line": 2}))
        self.assertEqual(mandados[1], ("code", {"cmd": "soloArchivo", "path": str(suelto), "line": 1}))

    def test_el_texto_de_code_llega_una_vez(self):
        ruta = destinos.guardar_texto("SELECT * FROM clientes;")
        self.assertEqual(self.puente.textoDeCode(ruta), "SELECT * FROM clientes;")
        self.assertIsNone(self.puente.textoDeCode(ruta))


class Rapidez(ConHome):
    def test_mil_quinientos_archivos(self):
        for i in range(1500):
            carpeta = self.raiz / "mucho" / f"m{i // 100}"
            carpeta.mkdir(parents=True, exist_ok=True)
            (carpeta / f"f{i}.py").write_text(
                ("x = 1\n" * 60) + ('cur.execute("SELECT * FROM clientes")\n' if i % 50 == 0 else ""), encoding="utf-8")
        inicio = time.process_time()
        r = usos.buscar(self.raiz, "clientes")
        cpu = time.process_time() - inicio
        self.assertEqual(r["resumen"]["sql"], 4 + 30)
        # Mide ~1,4-1,7 s en esta máquina; 3 s sigue cazando una regresión real.
        self.assertLess(cpu, 3.0, f"{cpu:.2f} s de CPU")


if __name__ == "__main__":
    unittest.main()
