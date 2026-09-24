"""
test_registro.py — cuándo dice el registro que un proyecto se ha tocado.

`Project` se construye a mano y nunca pasa por `registry.register()`: esa
función escribe en el `proyectos.json` de verdad, el mismo que usa la
ventana con los proyectos reales del usuario, y una prueba no tiene por qué
tocarlo — `deep_stale()` sólo necesita los campos del propio objeto y lo
que haya en disco.
"""
from __future__ import annotations

import shutil
import tempfile
import time
import unittest
from pathlib import Path

from chimera.core.store.registry import Project

from .util import escribir

ARBOL = {
    "main.py": "arrancar()\n",
    "a/__init__.py": "",
    "a/b/hondo.py": "def algo():\n    return 1\n",
    # No es código: el recorrido lo ve, pero el índice no lo cuenta como
    # archivo de código.  Está aquí a propósito — ver la prueba de abajo.
    "construir.bat": "python -m chimera\n",
}


class Vigilante(unittest.TestCase):
    """`deep_stale()` recorre el árbol entero; `stale()` sólo la raíz."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.carpeta = Path(tempfile.mkdtemp(prefix="chimera_registro_"))
        escribir(cls.carpeta, ARBOL)

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.carpeta, ignore_errors=True)

    def _proyecto(self, files: int = 3, scanned: int = 4) -> Project:
        return Project(name="prueba", root=str(self.carpeta), db="no_hace_falta.db",
                       indexed=time.time(), files=files, scanned=scanned,
                       lines=0, languages=["Python"])

    def test_recien_indexado_no_esta_tocado(self):
        self.assertFalse(self._proyecto().deep_stale())

    def test_tocar_un_archivo_dos_carpetas_por_debajo_se_nota(self):
        """`a/b/hondo.py`: dos niveles más abajo de lo que mira `stale()`."""
        proyecto = self._proyecto()
        # El reloj del sistema de archivos no siempre tiene más resolución
        # que un segundo; sin este margen, tocar y comprobar en la misma
        # centésima podía dar el mismo mtime que el indexado y salir falso.
        time.sleep(1.05)
        (self.carpeta / "a" / "b" / "hondo.py").touch()
        self.assertTrue(proyecto.deep_stale())

    def test_borrar_un_archivo_tambien_cuenta_aunque_nada_mas_cambie(self):
        """El recuento de rutas no cuadra: eso también es «se ha tocado»."""
        proyecto = self._proyecto(scanned=999)
        self.assertTrue(proyecto.deep_stale())

    def test_los_archivos_que_no_son_codigo_no_cuentan_como_un_cambio(self):
        """La regresión que tenía la ventana reindexando sola cada 15 s.

        El árbol tiene cuatro rutas y sólo tres son código, así que un
        proyecto recién indexado tiene `files=3` y `scanned=4`.  Cuando esto
        se comparaba contra `files`, el recuento NUNCA cuadraba: el proyecto
        salía «tocado» en cada vuelta del vigilante y se reindexaba entero
        cada quince segundos, para siempre, con la ventana dando un tirón de
        tres cuartos de segundo en cada una.
        """
        self.assertFalse(self._proyecto(files=3, scanned=4).deep_stale())

    def test_un_registro_de_antes_no_se_reindexa_solo(self):
        """Sin la cuenta guardada (registros viejos) la pregunta se salta.

        Cero no es «cero rutas», es «esto se escribió antes de que el campo
        existiera».  Tratarlo como una cuenta de verdad devolvería a la
        ventana justo al bucle de reindexado que esto vino a quitar; el
        primer reindexado de verdad deja el número puesto y ya se compara.
        """
        self.assertFalse(self._proyecto(scanned=0).deep_stale())

    def test_un_indice_de_otro_escaner_se_relee(self):
        """Tras actualizar Chimera, el vigilante relee el proyecto: sus veredictos eran los de antes."""
        import sqlite3

        from chimera.core.build import build
        db = self.carpeta / ".indice.db"
        build(self.carpeta, db)
        proyecto = Project(name="prueba", root=str(self.carpeta), db=str(db), indexed=time.time() + 5,
                           files=3, scanned=4, lines=0, languages=["Python"])
        self.assertFalse(proyecto.deep_stale())
        con = sqlite3.connect(db)
        try:
            con.execute("UPDATE meta SET value = 'de-otra-version' WHERE key = 'scanner_signature'")
            con.commit()
        finally:
            con.close()
        self.assertTrue(proyecto.deep_stale())

    def test_sin_indexar_nunca_esta_tocado(self):
        sin_indexar = Project(name="prueba", root=str(self.carpeta),
                              db="no_hace_falta.db", indexed=0.0, files=0,
                              scanned=0, lines=0, languages=[])
        self.assertFalse(sin_indexar.deep_stale())


if __name__ == "__main__":
    unittest.main()
