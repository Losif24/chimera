"""
cache.py — no volver a leer lo que no ha cambiado.

Indexar un proyecto de doscientos cincuenta archivos de C++ cuesta unos tres
segundos, y casi todo se va en leer y analizar.  Pero entre dos indexados
seguidos —que es lo que hace cualquiera mientras trabaja: tocar dos archivos y
pulsar `Ctrl+R`— lo que ha cambiado son esos dos archivos.  Volver a analizar
los doscientos cuarenta y ocho restantes es pagar tres segundos por dos.

Aquí se guardan los hechos de cada archivo junto a su fecha y su tamaño.  En el
indexado siguiente, el que coincida en las dos cosas no se abre siquiera: sus
hechos se sacan de aquí.

**Por qué fecha Y tamaño, y no un hash del contenido.**  Un hash obliga a leer
el archivo entero, que es justo lo que se quiere evitar; la fecha sola se puede
repetir al restaurar una copia; las dos juntas fallan sólo si un archivo cambia
conservando el mismo tamaño y la misma fecha al milisegundo, y para eso hay que
proponérselo.  Si pasa, se arregla borrando el índice y volviendo a indexar, que
es una tecla.

**La caché se invalida sola cuando cambia el escáner.**  Se guarda la huella de
los archivos que deciden cómo se lee el código —el escáner, el lector de texto,
el clasificador de papeles y las fichas de los lenguajes—, y si no coincide, la
caché entera se tira.  Sin eso, cambiar una expresión regular dejaría el
proyecto indexado con los veredictos viejos y sin ninguna señal de que pasa:
el peor fallo posible en una herramienta cuyo trabajo es decir la verdad sobre
un proyecto.
"""
from __future__ import annotations

import functools
import hashlib
import pickle
import sqlite3
import zlib
from pathlib import Path

from ... import __version__
from ..model import FileFacts

DDL = """
CREATE TABLE IF NOT EXISTS scan_cache (
    path  TEXT PRIMARY KEY,
    mtime REAL,
    size  INTEGER,
    facts BLOB
);
"""

#: Los archivos cuyo contenido decide cómo se leen los demás.  Si cambia
#: cualquiera, lo guardado ya no representa lo que el escáner diría hoy.
_SOURCES = (
    "scan/scanner.py", "scan/source.py", "scan/roles.py", "scan/walker.py",
    "langs/spec.py", "langs/definitions.py", "model.py",
)

#: Comprimir al nivel 1 y no al 9: es diez veces más rápido y ocupa apenas un
#: quince por ciento más.  Lo que se persigue aquí es tiempo, no espacio.
_LEVEL = 1


@functools.lru_cache(maxsize=1)
def signature() -> str:
    """La huella del escáner: cambia en cuanto cambia cómo se lee el código.

    Una vez por proceso: el código que corre es el que se cargó al arrancar, y el
    vigilante la pregunta cada quince segundos."""
    core = Path(__file__).resolve().parent.parent
    digest = hashlib.blake2b(digest_size=12)
    for name in _SOURCES:
        try:
            digest.update((core / name).read_bytes())
        except OSError:
            # En el .exe no viajan los fuentes: vale la versión, que congela su escáner.
            # Con "" la caché no se usaba nunca y cada reindexado leía el proyecto entero.
            return f"version-{__version__}"
    return digest.hexdigest()


class ScanCache:
    """Los hechos de la vez anterior, listos para reutilizar."""

    def __init__(self, entries: dict[str, tuple[float, int, bytes]],
                 valid: bool):
        self._entries = entries
        self._valid = valid

    @property
    def size(self) -> int:
        return len(self._entries) if self._valid else 0

    @classmethod
    def read(cls, db: Path) -> ScanCache:
        """Lo guardado la última vez, si sirve para hoy."""
        if not db.exists():
            return cls({}, False)
        try:
            con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        except sqlite3.Error:
            return cls({}, False)
        try:
            stored = dict(con.execute(
                "SELECT key, value FROM meta WHERE key IN "
                "('scanner_signature', 'root')"))
            mine = signature()
            if not mine or stored.get("scanner_signature") != mine:
                return cls({}, False)
            rows = con.execute("SELECT path, mtime, size, facts FROM scan_cache")
            return cls({r[0]: (r[1], r[2], r[3]) for r in rows}, True)
        except sqlite3.Error:
            # Un índice de una versión anterior no tiene la tabla.  No es un
            # error: es que no hay nada que reutilizar todavía.
            return cls({}, False)
        finally:
            con.close()

    def take(self, path: str, mtime: float, size: int) -> FileFacts | None:
        """Los hechos de este archivo si no ha cambiado desde la última vez."""
        if not self._valid:
            return None
        entry = self._entries.get(path)
        if entry is None or entry[1] != size or entry[0] != mtime:
            return None
        try:
            return pickle.loads(zlib.decompress(entry[2]))
        except Exception:
            # Un blob corrupto o de un formato viejo se ignora y se vuelve a
            # leer el archivo: perder velocidad es aceptable, perder verdad no.
            return None


def write(con: sqlite3.Connection, facts: list[FileFacts],
          stats: dict[str, tuple[float, int]]) -> None:
    """Guarda los hechos de cada archivo para el indexado siguiente."""
    # `execute()` y no `executescript()`: éste hace su propio `COMMIT` antes
    # de correr, y aquí hay que quedarse DENTRO de la transacción que
    # `IndexWriter` mantiene abierta (ver `schema.connect_write`).
    con.execute(DDL)
    rows = []
    for f in facts:
        stat = stats.get(f.path)
        if stat is None:
            continue
        blob = zlib.compress(pickle.dumps(f, protocol=pickle.HIGHEST_PROTOCOL),
                             _LEVEL)
        rows.append((f.path, stat[0], stat[1], blob))
    con.executemany("INSERT OR REPLACE INTO scan_cache VALUES (?,?,?,?)", rows)
