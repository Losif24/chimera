"""
writer.py — guardar el índice.  Sólo eso.

No decide nada: recibe hechos y aristas ya resueltos y los escribe.  Lo que hay
que decidir —qué carpeta es una capa, a qué archivo apunta un include, qué
identificador es del proyecto— se decide en `core.build`, que es donde se ve el
proyecto entero.  Separarlo no es ceremonia: mientras el que escribe también
deducía, no había forma de probar la deducción sin una base de datos delante.
"""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path

from ..model import Edge, FileFacts
from . import cache, schema


class IndexWriter:
    """Vuelca hechos y aristas a un archivo SQLite.

    El `BEGIN` es a propósito, antes incluso de recrear las tablas: deja el
    `DROP`+`CREATE` de `schema.create()` en la MISMA transacción que los
    `INSERT` de `write()`, para que un lector concurrente en WAL —el
    `Repository` del proyecto que se queda abierto mientras se reindexa—
    nunca vea el índice a medio recrear.  Si algo falla a mitad de camino,
    `close()` cierra sin haber hecho `commit()`: la transacción se deshace
    sola y el índice queda como si este intento nunca hubiera empezado, en
    vez de a medias.
    """

    def __init__(self, db: Path):
        self.db = db
        self._con: sqlite3.Connection | None = schema.connect_write(db)
        self._con.execute("BEGIN")
        schema.create(self._con)

    def __enter__(self) -> IndexWriter:
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    def write(self, files: list[FileFacts], edges: list[Edge],
              meta: dict[str, object],
              stats: dict[str, tuple[float, int]] | None = None,
              churn: dict[str, int] | None = None,
              recientes: dict[str, int] | None = None) -> None:
        """Vuelca el índice.  `stats` es la fecha y el tamaño de cada archivo.

        Van aquí y no dentro de los hechos porque no son un hecho DEL archivo
        sino del disco: al reutilizarlos en el indexado siguiente hay que
        compararlos con lo que hay ahora mismo, no con lo que había cuando se
        leyó.

        `churn` —commits por archivo, según git— se calcula en `core.build`,
        en el mismo hilo de fondo que el resto del indexado, y se guarda aquí
        con todo lo demás: así `ProjectView.churn` sólo lee una tabla ya
        lista y nunca tiene que salir a preguntarle a git desde el hilo de la
        ventana.  `{}` si no hay historial que guardar.
        """
        con = self._con
        if con is None:
            raise RuntimeError("el índice ya está cerrado")
        con.executemany(
            "INSERT INTO files VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [(f.path, f.ext, f.kind.value, f.stem, f.lang, f.layer, f.folder,
              f.lines, f.doc, f.role.value, f.proof, int(f.q_object),
              " ".join(f.bases))
             for f in files])
        con.executemany(
            "INSERT INTO symbols VALUES (?,?,?,?,?,?,?)",
            [(f.path, s.name, s.kind, s.line, s.doc, s.sig, " ".join(s.bases))
             for f in files for s in f.symbols])
        con.executemany(
            "INSERT INTO edges VALUES (?,?,?,?,?,?)",
            [(e.src, e.dst, e.kind.value, e.detail, int(e.resolved), int(e.seguro))
             for e in edges])
        con.executemany(
            "INSERT INTO churn VALUES (?,?,?)",
            [(p, n, (recientes or {}).get(p, 0)) for p, n in (churn or {}).items()])
        con.executemany(
            "INSERT INTO meta VALUES (?,?)",
            [(k, str(v)) for k, v in {
                "schema_version": schema.SCHEMA_VERSION,
                "built_at": time.time(),
                "scanner_signature": cache.signature(),
                **meta,
            }.items()])
        if stats:
            cache.write(con, files, stats)
        con.commit()
        # Sin esto las estadísticas del planificador se quedan vacías y SQLite
        # elige el índice a ciegas en las consultas con dos condiciones.
        con.execute("ANALYZE")
        con.commit()

    def close(self) -> None:
        """Cerrar de verdad, no confiar en el recolector.

        En Windows un archivo con una conexión viva no se puede borrar ni
        reemplazar, así que un índice que nadie cierra impide reindexar el
        proyecto hasta que muere el proceso.  Al diseño anterior le pasaba: la
        construcción devolvía un índice abierto sobre la base que acababa de
        escribir y nadie lo cerraba nunca.
        """
        if self._con is not None:
            self._con.close()
            self._con = None
