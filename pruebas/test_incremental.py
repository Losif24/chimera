"""
test_incremental.py — reutilizar lo que no ha cambiado, sin mentir.

El indexado incremental es la optimización con más filo del programa: cuando
falla no va lento, va MAL — enseña el proyecto de hace media hora y no hay nada
en la pantalla que lo delate.  Por eso lo que se comprueba aquí no es que sea
rápido, sino que el índice reutilizado sea EL MISMO que el índice hecho de cero.
"""
from __future__ import annotations

import shutil
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path

from chimera.core.build import build
from chimera.core.store.cache import ScanCache, signature

from .util import escribir

ARBOL = {
    "lanzador.py": "from app.motor import arrancar\narrancar()\n",
    "app/__init__.py": "",
    "app/motor.py": ('"""El motor."""\n'
                     "from .datos import Config\n"
                     "def arrancar():\n"
                     "    return Config()\n"),
    "app/datos.py": ('"""Los datos."""\n'
                     "from dataclasses import dataclass\n"
                     "@dataclass\nclass Config:\n    nombre: str = 'x'\n"),
}


def huella(db: Path) -> str:
    """Todo lo que el índice sabe, en una cadena comparable."""
    con = sqlite3.connect(db)
    try:
        partes = []
        for tabla, orden in (("files", "path"),
                             ("symbols", "path, name, kind, line"),
                             ("edges", "src, dst, kind, detail")):
            for fila in con.execute(f"SELECT * FROM {tabla} ORDER BY {orden}"):
                partes.append(repr(fila))
        return "\n".join(partes)
    finally:
        con.close()


class Incremental(unittest.TestCase):

    def setUp(self) -> None:
        self.carpeta = Path(tempfile.mkdtemp(prefix="chimera_inc_"))
        escribir(self.carpeta, ARBOL)
        self.db = self.carpeta / ".indice.db"

    def tearDown(self) -> None:
        shutil.rmtree(self.carpeta, ignore_errors=True)

    def test_la_primera_vez_no_reutiliza_nada(self):
        self.assertEqual(build(self.carpeta, self.db).reused, 0)

    def test_la_segunda_vez_lo_reutiliza_todo(self):
        primero = build(self.carpeta, self.db)
        segundo = build(self.carpeta, self.db)
        self.assertEqual(segundo.reused, primero.files + primero.build_files)

    def test_el_indice_reutilizado_es_el_mismo_indice(self):
        """Lo único que importa de verdad: que no cambie ni una fila."""
        build(self.carpeta, self.db)
        de_cero = huella(self.db)

        otra = self.carpeta / ".otro.db"
        shutil.copy(self.db, otra)
        informe = build(self.carpeta, otra)
        self.assertGreater(informe.reused, 0)
        self.assertEqual(huella(otra), de_cero)

    def test_un_archivo_tocado_se_vuelve_a_leer(self):
        build(self.carpeta, self.db)
        objetivo = self.carpeta / "app/motor.py"
        objetivo.write_text('"""El motor, cambiado."""\n'
                            "from .datos import Config\n"
                            "def arrancar():\n"
                            "    return None\n", encoding="utf-8")
        # En Windows la fecha tiene grano suficiente, pero el tamaño cambia
        # también: los dos criterios juntos son los que deciden.
        build(self.carpeta, self.db)
        con = sqlite3.connect(self.db)
        try:
            doc = con.execute("SELECT doc FROM files WHERE path='app/motor.py'"
                              ).fetchone()[0]
        finally:
            con.close()
        self.assertIn("cambiado", doc)

    def test_un_archivo_nuevo_entra(self):
        build(self.carpeta, self.db)
        (self.carpeta / "app/extra.py").write_text(
            '"""De propina."""\nfrom .datos import Config\n', encoding="utf-8")
        informe = build(self.carpeta, self.db)
        self.assertGreater(informe.reused, 0)
        con = sqlite3.connect(self.db)
        try:
            filas = con.execute(
                "SELECT count(*) FROM files WHERE path='app/extra.py'"
            ).fetchone()[0]
        finally:
            con.close()
        self.assertEqual(filas, 1)

    def test_un_archivo_borrado_desaparece(self):
        build(self.carpeta, self.db)
        (self.carpeta / "app/datos.py").unlink()
        build(self.carpeta, self.db)
        con = sqlite3.connect(self.db)
        try:
            quedan = con.execute(
                "SELECT count(*) FROM files WHERE path='app/datos.py'"
            ).fetchone()[0]
            cacheados = con.execute(
                "SELECT count(*) FROM scan_cache WHERE path='app/datos.py'"
            ).fetchone()[0]
        finally:
            con.close()
        self.assertEqual(quedan, 0)
        self.assertEqual(cacheados, 0, "la caché se queda con un fantasma")

    def test_cambiar_el_escaner_tira_la_cache_entera(self):
        """Sin esto, tocar una regla dejaría los veredictos viejos en pie.

        Es el fallo más caro que puede tener una caché: no va lento, miente.
        """
        build(self.carpeta, self.db)
        con = sqlite3.connect(self.db)
        try:
            con.execute("UPDATE meta SET value='otra-cosa' "
                        "WHERE key='scanner_signature'")
            con.commit()
        finally:
            con.close()
        self.assertEqual(ScanCache.read(self.db).size, 0)
        self.assertEqual(build(self.carpeta, self.db).reused, 0)

    def test_un_indice_de_antes_no_revienta(self):
        """Una base sin la tabla de caché es la de la versión anterior."""
        build(self.carpeta, self.db)
        con = sqlite3.connect(self.db)
        try:
            con.execute("DROP TABLE scan_cache")
            con.commit()
        finally:
            con.close()
        self.assertEqual(ScanCache.read(self.db).size, 0)
        self.assertEqual(build(self.carpeta, self.db).reused, 0)

    def test_sin_indice_previo_no_hay_cache(self):
        self.assertEqual(ScanCache.read(self.carpeta / "no-existe.db").size, 0)

    def test_la_huella_del_escaner_es_estable(self):
        self.assertTrue(signature())
        self.assertEqual(signature(), signature())

    def test_sin_los_fuentes_la_huella_es_la_version(self):
        """El .exe no lleva los .py del escáner: con huella vacía la caché no se usaba nunca."""
        from unittest import mock
        from chimera import __version__
        signature.cache_clear()
        try:
            with mock.patch("chimera.core.store.cache.Path.read_bytes", side_effect=OSError):
                self.assertEqual(signature(), f"version-{__version__}")
        finally:
            signature.cache_clear()


if __name__ == "__main__":
    unittest.main()
