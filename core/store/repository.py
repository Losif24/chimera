"""
repository.py — preguntarle cosas al índice.

Sólo lee.  Guardar y leer estaban antes en la misma clase, y eso obligaba a
tener una base construida para probar cualquier consulta y a tener toda la
lógica de consulta cargada para construir.  Separarlos deja las dos mitades
comprobables por su cuenta.

**La caché.**  Las tablas de un proyecto indexado no cambian mientras la ventana
está abierta: el índice es una foto, no un archivo vivo.  Así que la primera
consulta de cada tipo se guarda y las siguientes no tocan el disco.  El diseño
anterior no lo hacía y se notaba en el sitio menos evidente: el árbol de
carpetas pedía TODAS las aristas del proyecto una vez por carpeta, así que un
proyecto con trece carpetas leía la tabla de aristas trece veces para dibujar
una sola pantalla.

**El protocolo.**  `ProjectSource` existe para que la capa de análisis dependa
de una interfaz y no de SQLite.  Con eso, analizar un proyecto que aún no se ha
guardado —o uno inventado en una prueba— es pasarle otro objeto que cumpla lo
mismo, sin base de datos por medio.
"""
from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from functools import cached_property
from pathlib import Path
from typing import Protocol, runtime_checkable

from ..model import Edge, EdgeKind, Kind, Role, Symbol
from . import schema


@runtime_checkable
class ProjectSource(Protocol):
    """Lo mínimo que necesita saber el análisis sobre un proyecto."""

    def files(self, kind: Kind | None = ...) -> list[FileRow]: ...
    def edges(self, kinds: Iterable[EdgeKind] | None = ...) -> list[Edge]: ...
    def root(self) -> str: ...


#: Archivos de los que hay uno por carpeta: su nombre no identifica a nadie.
GENERIC_NAMES = frozenset({
    "__init__.py", "__init__.pyi", "__main__.py", "index.js", "index.ts",
    "index.jsx", "index.tsx", "index.mjs", "index.cjs", "mod.rs", "lib.rs",
    "main.rs", "index.php", "index.html", "mod.go", "package-info.java",
})


class FileRow:
    """Una fila de `files`, con los tipos ya puestos.

    Devolver `sqlite3.Row` crudo obligaba a que todo el programa supiera que un
    papel es una cadena y que `qobject` es un cero o un uno.  Cada sitio hacía
    esa conversión a mano y cada sitio podía equivocarse.
    """

    __slots__ = ("path", "ext", "kind", "stem", "lang", "layer", "folder",
                 "lines", "doc", "role", "proof", "q_object", "bases")

    def __init__(self, row: sqlite3.Row):
        self.path: str = row["path"]
        self.ext: str = row["ext"]
        self.kind = Kind(row["kind"])
        self.stem: str = row["stem"]
        self.lang: str = row["lang"] or ""
        self.layer: str = row["layer"]
        self.folder: str = row["folder"]
        self.lines: int = row["lines"] or 0
        self.doc: str = row["doc"] or ""
        self.role = Role(row["role"])
        self.proof: str = row["proof"] or ""
        self.q_object: bool = bool(row["qobject"])
        self.bases: tuple[str, ...] = tuple((row["bases"] or "").split())

    @property
    def name(self) -> str:
        """El nombre con el que se reconoce el archivo en una lista.

        Para casi todos es el nombre a secas.  Para los que hay UNO POR CARPETA
        —`__init__.py`, `index.ts`, `mod.rs`— el nombre no distingue nada: tres
        filas seguidas de `__init__.py` en una tabla de dependencias son tres
        archivos distintos que se leen como el mismo, y eso vacía la tabla de
        sentido justo donde más falta hace.  Esos llevan su carpeta delante.
        """
        tail = self.path.rsplit("/", 1)[-1]
        if tail.lower() in GENERIC_NAMES and "/" in self.path:
            return "/".join(self.path.rsplit("/", 2)[-2:])
        return tail

    def __repr__(self) -> str:          # pragma: no cover - ayuda al depurar
        return f"<FileRow {self.path} {self.role.value}>"


class Repository:
    """El índice de un proyecto, sólo de lectura y con memoria."""

    def __init__(self, db: Path):
        self.db = Path(db)
        if not self.db.exists():
            raise FileNotFoundError(self.db)
        self.con = schema.connect_read(self.db)

    def close(self) -> None:
        self.con.close()

    def __enter__(self) -> Repository:
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    # ── metadatos ───────────────────────────────────────────────────────────
    @cached_property
    def meta(self) -> dict[str, str]:
        return {r["key"]: r["value"]
                for r in self.con.execute("SELECT key, value FROM meta")}

    def root(self) -> str:
        return self.meta.get("root", "")

    @property
    def schema_version(self) -> int:
        try:
            return int(self.meta.get("schema_version", 0))
        except ValueError:
            return 0

    # ── archivos ────────────────────────────────────────────────────────────
    @cached_property
    def _all_files(self) -> list[FileRow]:
        return [FileRow(r) for r in
                self.con.execute("SELECT * FROM files ORDER BY path")]

    @cached_property
    def _by_path(self) -> dict[str, FileRow]:
        return {f.path: f for f in self._all_files}

    def files(self, kind: Kind | None = Kind.SOURCE) -> list[FileRow]:
        """Los archivos del proyecto.  Por defecto sólo el código."""
        if kind is None:
            return list(self._all_files)
        return [f for f in self._all_files if f.kind is kind]

    def file(self, path: str) -> FileRow | None:
        return self._by_path.get(path)

    def find(self, needle: str, limit: int = 0) -> list[FileRow]:
        """Los archivos cuya ruta contiene el texto buscado.

        Ordenados por lo bien que encajan: primero el nombre exacto, luego el
        que empieza igual, luego el resto.  Antes salían por orden alfabético y
        buscar `Theme` devolvía primero `ChartTheme.cpp` en vez de `Theme.hpp`.
        """
        low = needle.lower()
        hits = [f for f in self._all_files if low in f.path.lower()]
        hits.sort(key=lambda f: (
            f.stem.lower() != low,
            not f.name.lower().startswith(low),
            len(f.path), f.path))
        return hits[:limit] if limit else hits

    def by_role(self, role: Role) -> list[FileRow]:
        return [f for f in self._all_files if f.role is role]

    @cached_property
    def folders(self) -> list[str]:
        return sorted({f.folder for f in self.files()})

    @cached_property
    def stems(self) -> dict[str, str]:
        """Nombre de archivo sin extensión → ruta.  Para resolver menciones."""
        return {f.stem: f.path for f in self._all_files}

    # ── símbolos ────────────────────────────────────────────────────────────
    @cached_property
    def _symbols_by_path(self) -> dict[str, list[Symbol]]:
        out: dict[str, list[Symbol]] = {}
        for r in self.con.execute(
                "SELECT path, name, kind, line, doc, sig, bases FROM symbols "
                "ORDER BY path, line"):
            out.setdefault(r["path"], []).append(Symbol(
                name=r["name"], kind=r["kind"], line=r["line"],
                doc=r["doc"] or "", sig=r["sig"] or "",
                bases=tuple((r["bases"] or "").split())))
        return out

    def symbols(self, path: str) -> list[Symbol]:
        return self._symbols_by_path.get(path, [])

    def find_symbols(self, needle: str, limit: int = 30) -> list[tuple[str, Symbol]]:
        """Los símbolos cuyo nombre contiene el texto buscado, con su archivo.

        Mismo criterio de orden que `find()`: el nombre exacto primero, luego
        el que empieza igual, luego el resto alfabético — quien escribe
        «view» busca la clase `View`, no cualquier cosa que la mencione a
        mitad de palabra.
        """
        low = needle.lower()
        if not low:
            return []
        hits = [(path, symbol)
                for path, symbols in self._symbols_by_path.items()
                for symbol in symbols if low in symbol.name.lower()]
        hits.sort(key=lambda item: (
            item[1].name.lower() != low,
            not item[1].name.lower().startswith(low),
            len(item[1].name), item[1].name, item[0]))
        return hits[:limit] if limit else hits

    def defines(self, name: str) -> list[tuple[str, str]]:
        """Dónde se define un nombre: (ruta, qué es)."""
        return [(r["path"], r["kind"]) for r in self.con.execute(
            "SELECT path, kind FROM symbols WHERE name = ? ORDER BY path",
            (name,))]

    def by_short_name(self, short: str) -> list[tuple[str, Symbol]]:
        """Símbolos cuyo nombre CORTO es exactamente éste: `Clase.metodo`
        para `metodo`.

        A diferencia de `defines()` —que exige el nombre completo tal cual
        se guardó—, esto es lo que hace falta para «ir a la definición»
        desde un uso: un uso casi nunca escribe el nombre completo
        (`self.metodo()`, no `Clase.metodo()`), así que buscar por el
        nombre completo no encontraría nada la mayoría de las veces.
        """
        return [(path, symbol) for path, symbols in self._symbols_by_path.items()
                for symbol in symbols if symbol.short == short]

    @cached_property
    def symbol_count(self) -> int:
        return sum(len(v) for v in self._symbols_by_path.values())

    # ── aristas ─────────────────────────────────────────────────────────────
    @cached_property
    def _all_edges(self) -> list[Edge]:
        # Un índice de antes de la v4 no distingue: todo cuenta como seguro hasta reindexar.
        seguro = "seguro" if self.certeza_conocida else "1 AS seguro"
        return [Edge(src=r["src"], dst=r["dst"], kind=EdgeKind(r["kind"]),
                     detail=r["detail"] or "", resolved=bool(r["resolved"]),
                     seguro=bool(r["seguro"]))
                for r in self.con.execute(
                    f"SELECT src, dst, kind, detail, resolved, {seguro} FROM edges")]

    @property
    def certeza_conocida(self) -> bool:
        """Si el índice sabe qué flechas son deducidas (esquema 4 en adelante)."""
        return self.schema_version >= 4

    def edges(self, kinds: Iterable[EdgeKind] | None = None) -> list[Edge]:
        """Las aristas del proyecto, opcionalmente filtradas por vía."""
        if kinds is None:
            return list(self._all_edges)
        wanted = frozenset(kinds)
        return [e for e in self._all_edges if e.kind in wanted]

    def imports_of(self, path: str) -> list[Edge]:
        """Lo que importa un archivo, resuelto y sin resolver."""
        return [e for e in self._all_edges
                if e.src == path and e.kind is EdgeKind.INCLUDE]

    def mentions_of(self, stem: str) -> list[str]:
        """Quién nombra un archivo por su nombre: scripts, .vcxproj, listas."""
        path = self.stems.get(stem)
        if path is None:
            return []
        return sorted({e.src for e in self._all_edges
                       if e.dst == path and e.kind is EdgeKind.NAME})

    # ── historial ───────────────────────────────────────────────────────────
    @cached_property
    def churn(self) -> dict[str, int]:
        """Commits por archivo, calculados y guardados al indexar.

        `{}` para un índice de antes de que existiera esta tabla —una base
        vieja que aún no se ha reindexado—: se trata igual que «sin
        historial», nunca como un error.
        """
        try:
            rows = self.con.execute("SELECT path, commits FROM churn")
        except sqlite3.OperationalError:
            return {}
        return {r["path"]: r["commits"] for r in rows}

    @cached_property
    def churn_reciente(self) -> dict[str, int]:
        """Commits por archivo dentro de la ventana reciente (`churn.git_actividad`); `{}` si no se sabe."""
        try:
            rows = self.con.execute("SELECT path, recientes FROM churn")
        except sqlite3.OperationalError:
            return {}
        return {r["path"]: r["recientes"] or 0 for r in rows}

