"""
models.py — las listas que ve la ventana.

Un `QAbstractListModel` en vez de rellenar una lista a mano en cada cambio.  La
diferencia se nota en un proyecto de dos mil archivos: escribir en el buscador
recreaba los dos mil elementos por cada tecla pulsada, y se notaba al teclear.
Con un modelo, la vista se entera de qué filas han cambiado y sólo repinta las
que están en pantalla — que son veinte.

El filtro vive aquí y no en la vista, y tampoco es capricho: la ventana pregunta
«dame los archivos que encajan con esto» y no tiene por qué saber que encajar
significa mirar la ruta, el papel y la carpeta.
"""
from __future__ import annotations

from PySide6.QtCore import (Property, QAbstractListModel, QByteArray,
                            QModelIndex, Qt, Signal, Slot)

from ..core.model import Role
from ..core.store.repository import FileRow
from ..render.theme import ROLE_COLORS


class FileListModel(QAbstractListModel):
    """Los archivos del proyecto, filtrables."""

    PathRole = Qt.UserRole + 1
    NameRole = Qt.UserRole + 2
    FolderRole = Qt.UserRole + 3
    RoleNameRole = Qt.UserRole + 4
    ColorRole = Qt.UserRole + 5
    LinesRole = Qt.UserRole + 6
    DocRole = Qt.UserRole + 7
    MatchRole = Qt.UserRole + 8
    FanInRole = Qt.UserRole + 9

    countChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._all: list[FileRow] = []
        self._rows: list[FileRow] = []
        self._fan_in: dict[str, int] = {}
        self._query = ""
        self._role = ""

    # ── datos ───────────────────────────────────────────────────────────────
    def load(self, files: list[FileRow], fan_in: dict[str, int]) -> None:
        self.beginResetModel()
        self._all = list(files)
        self._fan_in = fan_in
        self._apply()
        self.endResetModel()
        self.countChanged.emit()

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._rows)

    def roleNames(self) -> dict[int, QByteArray]:
        return {
            self.PathRole: b"path",
            self.NameRole: b"name",
            self.FolderRole: b"folder",
            self.RoleNameRole: b"roleName",
            self.ColorRole: b"roleColor",
            self.LinesRole: b"lines",
            self.DocRole: b"doc",
            self.MatchRole: b"matchStart",
            self.FanInRole: b"fanIn",
        }

    def data(self, index: QModelIndex, role: int = Qt.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self._rows):
            return None
        row = self._rows[index.row()]
        if role in (Qt.DisplayRole, self.NameRole):
            return row.name
        if role == self.PathRole:
            return row.path
        if role == self.FolderRole:
            return row.folder
        if role == self.RoleNameRole:
            return row.role.value
        if role == self.ColorRole:
            return ROLE_COLORS.get(row.role, "#5E5E66")
        if role == self.LinesRole:
            return row.lines
        if role == self.DocRole:
            return row.doc[:160]
        if role == self.FanInRole:
            return self._fan_in.get(row.path, 0)
        if role == self.MatchRole:
            # Dónde empieza la coincidencia, para que la vista la resalte sin
            # tener que volver a buscarla ella misma en cada repintado.
            return row.name.lower().find(self._query) if self._query else -1
        return None

    # ── filtro ──────────────────────────────────────────────────────────────
    @Slot(str)
    def setQuery(self, text: str) -> None:
        text = text.strip().lower()
        if text == self._query:
            return
        self._query = text
        self._refilter()

    @Slot(str)
    def setRoleFilter(self, role: str) -> None:
        if role == self._role:
            return
        self._role = role
        self._refilter()

    def _refilter(self) -> None:
        self.beginResetModel()
        self._apply()
        self.endResetModel()
        self.countChanged.emit()

    def _apply(self) -> None:
        query, role = self._query, self._role
        rows = self._all
        if role:
            rows = [r for r in rows if r.role.value == role]
        if query:
            rows = [r for r in rows if query in r.path.lower()]
            # Lo que encaja por el NOMBRE va antes de lo que encaja por la
            # carpeta: quien escribe «theme» busca `Theme.hpp`, no los treinta
            # archivos que viven en `UI/Theme/`.
            rows = sorted(rows, key=lambda r: (
                query not in r.name.lower(),
                not r.name.lower().startswith(query),
                r.path.lower()))
        self._rows = list(rows)

    # ── consultas desde QML ─────────────────────────────────────────────────
    @Slot(str, result=int)
    def indexOf(self, path: str) -> int:
        for i, row in enumerate(self._rows):
            if row.path == path:
                return i
        return -1

    @Slot(int, result=str)
    def pathAt(self, index: int) -> str:
        if 0 <= index < len(self._rows):
            return self._rows[index].path
        return ""

    def _get_count(self) -> int:
        return len(self._rows)

    def _get_total(self) -> int:
        return len(self._all)

    # Expuestos como propiedades de Qt y no de Python: la ventana necesita
    # enterarse cuando cambian, y una propiedad de Python no avisa a nadie.
    visibleCount = Property(int, _get_count, notify=countChanged)
    totalCount = Property(int, _get_total, notify=countChanged)


def role_options() -> list[dict[str, str]]:
    """Los papeles para el desplegable, con su color."""
    return [{"value": "", "label": "todos los papeles", "color": "#7C7C85"}] + [
        {"value": role.value, "label": role.value,
         "color": ROLE_COLORS.get(role, "#5E5E66")}
        for role in Role
    ]
