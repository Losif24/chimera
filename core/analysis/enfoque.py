"""
enfoque.py — el proyecto sin sus pruebas, ejemplos ni documentación.

En un proyecto grande lo que acompaña al producto se come los dibujos: Django son
2.977 archivos y su paquete no llega a novecientos; en FastAPI los ejemplos de la
documentación son mil. `RepoEnfocado` es el mismo índice con esos archivos (y sus
dependencias) fuera, así que un `ProjectView` encima saca grafo, capas, árbol y
calor coherentes sin que ninguna vista sepa que está enfocada.
"""
from __future__ import annotations

from collections.abc import Iterable

from ..model import EdgeKind, Kind
from ..store.repository import FileRow, Repository


class RepoEnfocado:
    """Un `Repository` que no ve los archivos de `fuera`; lo demás lo contesta el de verdad."""

    def __init__(self, repo: Repository, fuera: frozenset[str]):
        self._repo = repo
        self._fuera = fuera

    def __getattr__(self, nombre: str):
        return getattr(self._repo, nombre)

    def files(self, kind: Kind | None = Kind.SOURCE) -> list[FileRow]:
        return [f for f in self._repo.files(kind) if f.path not in self._fuera]

    def file(self, path: str) -> FileRow | None:
        return None if path in self._fuera else self._repo.file(path)

    def find(self, needle: str, limit: int = 0) -> list[FileRow]:
        hallados = [f for f in self._repo.find(needle) if f.path not in self._fuera]
        return hallados[:limit] if limit else hallados

    def by_role(self, role) -> list[FileRow]:
        return [f for f in self._repo.by_role(role) if f.path not in self._fuera]

    @property
    def folders(self) -> list[str]:
        return sorted({f.folder for f in self.files()})

    def edges(self, kinds: Iterable[EdgeKind] | None = None):
        return [e for e in self._repo.edges(kinds) if e.src not in self._fuera and e.dst not in self._fuera]

    def imports_of(self, path: str):
        return [e for e in self._repo.imports_of(path) if e.dst not in self._fuera]

    @property
    def churn(self) -> dict[str, int]:
        return {p: n for p, n in self._repo.churn.items() if p not in self._fuera}

    def defines(self, name: str):
        return [d for d in self._repo.defines(name) if d[0] not in self._fuera]

    def by_short_name(self, short: str):
        return [d for d in self._repo.by_short_name(short) if d[0] not in self._fuera]

    def find_symbols(self, needle: str, limit: int = 30):
        return [d for d in self._repo.find_symbols(needle, limit) if d[0] not in self._fuera]
