"""
schema.py — la forma del índice y cómo se abre la base.

Por qué una base y no un JSON en memoria: la pregunta cara de este programa es
«¿quién nombra a X?», y se hace cientos de veces seguidas.  Con un JSON hay que
recorrer el proyecto entero en cada consulta; con un índice es instantáneo y
además sobrevive entre ejecuciones — indexar es lo lento, preguntar no.

**Una sola tabla de aristas.**  El diseño anterior tenía tres —includes, usos de
símbolo y menciones por nombre— y para contestar «¿de quién depende esto?» había
que consultar las tres y unir los resultados a mano, en cada sitio que lo
preguntara.  Ahora es una tabla con una columna que dice por qué vía, así que se
puede pedir todo junto o filtrar por gravedad sin escribir tres consultas: un
`#include` roto no compila, un símbolo perdido no enlaza y una mención perdida
sólo rompe el ritual del proyecto, y no siempre interesan las tres.

**Los PRAGMA no son adorno.**  Al construir, el índice es desechable: si se va
la luz a media escritura se vuelve a indexar y ya está, así que pagar por que
cada transacción llegue al disco es pagar por una garantía que no se necesita.
Al leer, en cambio, interesa que la base quepa en memoria.

**`journal_mode = WAL`, no `OFF`.**  `reindex()` deja el proyecto ABIERTO —con
su `Repository` leyendo— mientras el indexado escribe encima del mismo
archivo, a propósito, para no vaciar la ventana durante los varios segundos
que dura.  Sin diario, un escritor a mitad de un `INSERT` bloquea a cualquier
lector hasta el `commit` —o hasta agotar el timeout de sqlite3 y reventar con
`database is locked`—, y ese bloqueo pasa en el hilo de la ventana: es la
misma «ventana que no responde» que un `git log` largo, sólo que aquí no hace
falta un historial grande, basta con reindexar mientras alguien mira una
ficha.  WAL deja que un escritor y varios lectores trabajen a la vez sin
que nadie espere a nadie: los lectores siguen viendo la foto de antes hasta
que el escritor hace `commit`, ni un milisegundo bloqueados.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA_VERSION = 4

DDL = """
CREATE TABLE meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE files (
    path    TEXT PRIMARY KEY,
    ext     TEXT,
    kind    TEXT,
    stem    TEXT,
    lang    TEXT,
    layer   TEXT,
    folder  TEXT,
    lines   INTEGER,
    doc     TEXT,
    role    TEXT,
    proof   TEXT,
    qobject INTEGER,
    bases   TEXT
);

CREATE TABLE symbols (
    path  TEXT,
    name  TEXT,
    kind  TEXT,
    line  INTEGER,
    doc   TEXT,
    sig   TEXT,
    bases TEXT
);

CREATE TABLE edges (
    src      TEXT,
    dst      TEXT,
    kind     TEXT,
    detail   TEXT,
    resolved INTEGER,
    seguro   INTEGER
);

CREATE TABLE churn (
    path      TEXT PRIMARY KEY,
    commits   INTEGER,
    recientes INTEGER
);

CREATE INDEX ix_files_folder  ON files(folder);
CREATE INDEX ix_files_layer   ON files(layer);
CREATE INDEX ix_files_role    ON files(role);
CREATE INDEX ix_files_stem    ON files(stem);
CREATE INDEX ix_symbols_path  ON symbols(path);
CREATE INDEX ix_symbols_name  ON symbols(name);
CREATE INDEX ix_edges_src     ON edges(src, kind);
CREATE INDEX ix_edges_dst     ON edges(dst, kind);
CREATE INDEX ix_edges_kind    ON edges(kind);
"""

#: Al construir: la base es desechable, así que se le quita el diario y la
#: sincronización con el disco.  Es lo que separa un indexado de un segundo de
#: uno de diez, y lo único que se arriesga es tener que repetirlo.
WRITE_PRAGMAS = (
    "PRAGMA journal_mode = WAL",
    "PRAGMA synchronous = OFF",
    "PRAGMA temp_store = MEMORY",
    "PRAGMA cache_size = -32000",       # 32 MB
)

#: Al leer: que la base viva en memoria y no se toque el disco por consulta.
#: `journal_mode` es una propiedad del archivo, normalmente la fija quien
#: escribe —y para una base construida con este mismo programa ya llega en
#: WAL—, pero va aquí TAMBIÉN, y ANTES de `query_only`: para una base de una
#: versión anterior (todavía en modo `OFF`) esto la deja en WAL con sólo
#: abrirla, sin esperar a que alguien la reindexe primero.  Después de
#: `query_only` no serviría — una conexión que ya se ha puesto en modo
#: «sólo preguntar» no tiene por qué poder cambiarle la forma al archivo.
READ_PRAGMAS = (
    "PRAGMA journal_mode = WAL",
    "PRAGMA query_only = 1",
    "PRAGMA temp_store = MEMORY",
    "PRAGMA cache_size = -32000",
    "PRAGMA mmap_size = 268435456",     # 256 MB
)


def connect_read(db: Path) -> sqlite3.Connection:
    """Una conexión de sólo lectura, configurada para preguntar mucho."""
    con = sqlite3.connect(db, check_same_thread=False)
    con.row_factory = sqlite3.Row
    for pragma in READ_PRAGMAS:
        con.execute(pragma)
    return con


def connect_write(db: Path) -> sqlite3.Connection:
    """Una conexión para construir el índice de cero.

    `isolation_level = None` apaga el manejo automático de transacciones de
    Python —que sólo envuelve el `INSERT`/`UPDATE`/`DELETE`, nunca el DDL— a
    cambio de control manual con `BEGIN`/`commit()` de verdad: es lo que deja
    a `IndexWriter` meter el `DROP`+`CREATE` de `create()` y los `INSERT` de
    `write()` en la MISMA transacción.  Hace falta con WAL: un lector ya no
    espera a que el escritor termine —de eso trata WAL—, así que si el
    `DROP`+`CREATE` fuera aparte, ese lector podría colarse justo entre las
    dos sentencias y preguntar por una tabla que en ese instante no existe.
    Con las dos en una transacción, un lector concurrente sólo puede ver el
    índice de antes entero o el de después entero, nunca un punto intermedio.
    """
    db.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db, isolation_level=None)
    con.row_factory = sqlite3.Row
    for pragma in WRITE_PRAGMAS:
        con.execute(pragma)
    return con


def create(con: sqlite3.Connection) -> None:
    """Deja la base vacía y con la forma correcta.

    Sentencia a sentencia con `execute()`, nunca `executescript()`:
    `executescript()` hace su propio `COMMIT` de lo que hubiera pendiente
    antes de correr, así que partiría en dos la transacción que abre
    `IndexWriter` a propósito (ver `connect_write`).
    """
    for tabla in ("meta", "files", "symbols", "edges", "churn", "scan_cache"):
        con.execute(f"DROP TABLE IF EXISTS {tabla}")
    for sentencia in DDL.strip().split(";"):
        sentencia = sentencia.strip()
        if sentencia:
            con.execute(sentencia)
