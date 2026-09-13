"""
util.py — un proyecto de mentira, indexado de verdad.

Escribir los archivos en el disco y pasarles el indexador entero es más lento
que fabricar los `FileFacts` a mano, y es a propósito: los fallos que de verdad
se cuelan no viven dentro de una función, viven en el acuerdo entre dos.  El
escáner guardaba `.model` y el que resolvía buscaba `model.py`; cada uno por
separado hacía exactamente lo que decía su documentación.
"""
from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from chimera.core.build import build                       # noqa: E402
from chimera.core.model import Edge, EdgeKind, FileFacts, Kind  # noqa: E402
from chimera.core.resolve import ImportResolver            # noqa: E402
from chimera.core.store import Repository                  # noqa: E402
from chimera.core.analysis import ProjectView              # noqa: E402


def escribir(raiz: Path, archivos: dict[str, str]) -> Path:
    """Deja en el disco un árbol de archivos descrito como un diccionario."""
    for ruta, texto in archivos.items():
        destino = raiz / ruta
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(texto, encoding="utf-8")
    return raiz


def hechos(*rutas: str) -> list[FileFacts]:
    """`FileFacts` con lo justo para el que resuelve imports: la ruta.

    El resolvedor no mira dentro de los archivos —sólo dónde están y cómo se
    llaman— así que para probarlo no hace falta inventarse contenido.
    """
    salida = []
    for ruta in rutas:
        nombre = ruta.rsplit("/", 1)[-1]
        punto = nombre.rfind(".")
        ext = nombre[punto:].lower() if punto > 0 else ""
        salida.append(FileFacts(path=ruta, ext=ext, kind=Kind.SOURCE,
                                stem=nombre[:punto] if punto > 0 else nombre))
    return salida


def resolver(*rutas: str) -> ImportResolver:
    return ImportResolver(hechos(*rutas))


class ProyectoTemporal(unittest.TestCase):
    """Una prueba que indexa un proyecto entero y luego le pregunta."""

    archivos: dict[str, str] = {}

    @classmethod
    def setUpClass(cls) -> None:
        cls.carpeta = Path(tempfile.mkdtemp(prefix="chimera_prueba_"))
        escribir(cls.carpeta, cls.archivos)
        cls.db = cls.carpeta / ".indice.db"
        cls.informe = build(cls.carpeta, cls.db)
        cls.repo = Repository(cls.db)
        cls.vista = ProjectView(cls.repo, "prueba")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.repo.close()
        shutil.rmtree(cls.carpeta, ignore_errors=True)

    # ── preguntas cómodas sobre el índice ───────────────────────────────────
    def aristas(self, tipo: EdgeKind | None = None) -> list[Edge]:
        todas = self.repo.edges()
        if tipo is None:
            return todas
        return [e for e in todas if e.kind is tipo]

    def destinos(self, origen: str, tipo: EdgeKind = EdgeKind.INCLUDE) -> set[str]:
        """A qué archivos apunta `origen`, resueltos dentro del proyecto."""
        return {e.dst for e in self.aristas(tipo)
                if e.src == origen and e.resolved}

    def externos(self, origen: str) -> set[str]:
        return {e.dst for e in self.aristas(EdgeKind.INCLUDE)
                if e.src == origen and not e.resolved}
