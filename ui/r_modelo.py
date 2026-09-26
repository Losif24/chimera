"""
r_modelo.py — un data.frame (o lo que se abra con `View()`) en la rejilla de DB.

La rejilla (`DbRejilla.qml`) pide sólo las celdas que dibuja; este modelo las trae
de R por páginas de 200 al ir bajando, del servidor de la sesión
(`/custom/chimera/datos`, ver `r/sesion.R`). Es de sólo lectura: se cambia en R,
no aquí. Ordenar por una columna lo hace R, sobre todas las filas.
"""
from __future__ import annotations

import json
from urllib.parse import quote

from PySide6.QtCore import (QAbstractTableModel, QByteArray, QItemSelection, QItemSelectionModel, QModelIndex,
                            QObject, Property, Qt, QUrl, Signal, Slot)
from PySide6.QtGui import QGuiApplication
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from ..db import exportar

PAGINA = 200
#: Más filas no caben con sentido en una rejilla: para eso está R.
TOPE_CARGADAS = 100_000
_CORTE = 300

ROL_TIPO = Qt.ItemDataRole.UserRole + 1
ROL_ESTADO = Qt.ItemDataRole.UserRole + 2
ROL_EDICION = Qt.ItemDataRole.UserRole + 3
_NUMERICOS = frozenset({"numeric", "integer", "double", "complex"})


class ModeloR(QAbstractTableModel):
    cambiado = Signal()
    aviso = Signal(str)

    def __init__(self, puerto: int, id_: str, titulo: str, parent: QObject | None = None):
        super().__init__(parent)
        self._red = QNetworkAccessManager(self)
        self._puerto, self._id, self._titulo = puerto, id_, titulo
        self._columnas: list[str] = []
        self._tipos: list[str] = []
        self._filas: list[list] = []
        self._nombres: list[str] = []
        self._total = 0
        self._orden = (0, False)             # (columna desde 1, descendente); 0 = sin orden
        self._cargando = False
        self._error = ""
        self._pedida = None
        self._generacion = 0
        self.recargar()

    # ── pedir a R ───────────────────────────────────────────────────────────
    def _url(self, desde: int) -> QUrl:
        col, desc = self._orden
        return QUrl(f"http://127.0.0.1:{self._puerto}/custom/chimera/datos?id={quote(self._id)}"
                    f"&desde={desde}&n={PAGINA}&orden={col}&desc={1 if desc else 0}")

    def _pedir(self, desde: int) -> None:
        self._cargando = True
        self.cambiado.emit()
        generacion = self._generacion
        respuesta = self._red.get(QNetworkRequest(self._url(desde)))
        self._pedida = respuesta
        respuesta.finished.connect(lambda: self._llegada(respuesta, desde, generacion))

    def _llegada(self, respuesta: QNetworkReply, desde: int, generacion: int) -> None:
        respuesta.deleteLater()
        if self._pedida is respuesta:
            self._pedida = None
        if generacion != self._generacion:
            return                              # de antes de recargar u ordenar
        self._cargando = False
        if respuesta.error() != QNetworkReply.NetworkError.NoError:
            self._error = "R no contesta: " + respuesta.errorString()
            self.cambiado.emit()
            return
        try:
            datos = json.loads(bytes(respuesta.readAll()).decode("utf-8"))
        except ValueError:
            datos = {"error": "R devolvió algo ilegible."}
        if datos.get("error"):
            self._error = str(datos["error"])
            self.cambiado.emit()
            return
        self._error = ""
        filas = [list(f) if isinstance(f, list) else [f] for f in datos.get("filas") or []]
        nombres = [str(n) for n in datos.get("nombres") or []]
        if desde == 0:
            self.beginResetModel()
            self._columnas = [str(c.get("nombre", "")) for c in datos.get("columnas") or []]
            self._tipos = [str(c.get("tipo", "")) for c in datos.get("columnas") or []]
            self._filas, self._nombres = filas, nombres
            self._total = int(datos.get("total") or 0)
            self.endResetModel()
        elif filas:
            inicio = len(self._filas)
            self.beginInsertRows(QModelIndex(), inicio, inicio + len(filas) - 1)
            self._filas.extend(filas)
            self._nombres.extend(nombres)
            self.endInsertRows()
        self.cambiado.emit()

    @Slot()
    def recargar(self) -> None:
        self._generacion += 1
        if self._pedida is not None:
            self._pedida.abort()
        self._pedir(0)

    @Slot()
    def traerMas(self) -> None:
        if not self._cargando and len(self._filas) < min(self._total, TOPE_CARGADAS):
            self._pedir(len(self._filas))

    def soltar(self) -> None:
        self._generacion += 1
        if self._pedida is not None:
            self._pedida.abort()

    # ── lo que lee la rejilla ───────────────────────────────────────────────
    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._filas)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._columnas)

    def roleNames(self):
        return {Qt.ItemDataRole.DisplayRole: QByteArray(b"display"), ROL_TIPO: QByteArray(b"tipo"),
                ROL_ESTADO: QByteArray(b"estado"), ROL_EDICION: QByteArray(b"edicion")}

    def _valor(self, fila: int, col: int):
        valores = self._filas[fila]
        return valores[col] if col < len(valores) else None

    def data(self, index: QModelIndex, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or index.row() >= len(self._filas) or index.column() >= len(self._columnas):
            return None
        valor = self._valor(index.row(), index.column())
        if role == Qt.ItemDataRole.DisplayRole:
            if valor is None:
                return "NA"
            texto = str(valor)
            texto = texto[:_CORTE] + "…" if len(texto) > _CORTE else texto
            return texto.replace("\r\n", " ↵ ").replace("\n", " ↵ ").replace("\t", " ")
        if role == ROL_TIPO:
            if valor is None:
                return "nulo"
            return "numero" if self._tipos[index.column()] in _NUMERICOS else "texto"
        if role in (ROL_ESTADO, ROL_EDICION):
            return ""
        return None

    def headerData(self, section: int, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            return self._columnas[section] if 0 <= section < len(self._columnas) else None
        # Los nombres de fila de verdad (los coches de mtcars); si no, el número.
        if 0 <= section < len(self._nombres):
            return self._nombres[section]
        return str(section + 1)

    @Slot(int, result=int)
    def ancho(self, col: int) -> int:
        if not 0 <= col < len(self._columnas):
            return 8
        largos = [len(self._columnas[col]) + 2] + [len(str(f[col])) for f in self._filas[:60] if col < len(f)]
        return max(6, min(max(largos), 48))

    @Slot(int, result="QVariantMap")
    def columna(self, col: int) -> dict:
        nombre = self._columnas[col] if 0 <= col < len(self._columnas) else ""
        tipo = self._tipos[col] if 0 <= col < len(self._tipos) else ""
        orden = ("desc" if self._orden[1] else "asc") if self._orden[0] == col + 1 else ""
        return {"nombre": nombre, "tipo": tipo, "clave": False, "orden": orden}

    @Slot(int, int, result=str)
    def valorCompleto(self, fila: int, col: int) -> str:
        if not 0 <= fila < len(self._filas) or not 0 <= col < len(self._columnas):
            return ""
        valor = self._valor(fila, col)
        return "NA" if valor is None else str(valor)

    @Slot(int)
    def ordenarPor(self, col: int) -> None:
        """Ascendente → descendente → sin orden, como en cualquier hoja."""
        if not 0 <= col < len(self._columnas):
            return
        actual_col, desc = self._orden
        if actual_col != col + 1:
            self._orden = (col + 1, False)
        elif not desc:
            self._orden = (col + 1, True)
        else:
            self._orden = (0, False)
        self.recargar()

    @Slot(QObject, int, int, int, int)
    def elegirRango(self, seleccion: QObject, fila0: int, col0: int, fila1: int, col1: int) -> None:
        if not isinstance(seleccion, QItemSelectionModel) or not self._filas or not self._columnas:
            return
        f0, f1 = sorted((max(0, min(fila0, len(self._filas) - 1)), max(0, min(fila1, len(self._filas) - 1))))
        c0, c1 = sorted((max(0, min(col0, len(self._columnas) - 1)), max(0, min(col1, len(self._columnas) - 1))))
        seleccion.select(QItemSelection(self.index(f0, c0), self.index(f1, c1)),
                         QItemSelectionModel.SelectionFlag.ClearAndSelect)

    @Slot(int, int, int, int, bool)
    def copiar(self, fila0: int, col0: int, fila1: int, col1: int, con_cabecera: bool) -> None:
        f0, f1 = sorted((max(fila0, 0), min(fila1, len(self._filas) - 1)))
        c0, c1 = sorted((max(col0, 0), min(col1, len(self._columnas) - 1)))
        if f1 < f0 or c1 < c0:
            return
        filas = [["NA" if v is None else v for v in (self._valor(f, c) for c in range(c0, c1 + 1))]
                 for f in range(f0, f1 + 1)]
        QGuiApplication.clipboard().setText(exportar.tsv(self._columnas[c0:c1 + 1] if con_cabecera else None, filas))
        n = (f1 - f0 + 1) * (c1 - c0 + 1)
        self.aviso.emit("Copiada 1 celda" if n == 1 else f"Copiadas {f1 - f0 + 1} filas × {c1 - c0 + 1} columnas")

    # Lo de editar de la rejilla: aquí no se edita (se cambia en R).
    @Slot(int, int, str, result=bool)
    def editar(self, fila: int, col: int, texto: str) -> bool:
        return False

    @Slot(int, int, result=bool)
    def ponerNulo(self, fila: int, col: int) -> bool:
        return False

    @Slot("QVariantList")
    def borrarFilas(self, filas: list) -> None:
        pass

    @Slot("QVariantList")
    def restaurarFilas(self, filas: list) -> None:
        pass

    columnas = Property("QVariantList", lambda self: list(self._columnas), notify=cambiado)
    total = Property(int, lambda self: self._total, notify=cambiado)
    cargadas = Property(int, lambda self: len(self._filas), notify=cambiado)
    hayMas = Property(bool, lambda self: len(self._filas) < min(self._total, TOPE_CARGADAS), notify=cambiado)
    cargando = Property(bool, lambda self: self._cargando, notify=cambiado)
    error = Property(str, lambda self: self._error, notify=cambiado)
    editable = Property(bool, lambda self: False, notify=cambiado)
    guardando = Property(bool, lambda self: False, notify=cambiado)
    pendientes = Property(int, lambda self: 0, notify=cambiado)
    esConsulta = Property(bool, lambda self: False, notify=cambiado)
    tabla = Property(str, lambda self: self._titulo, notify=cambiado)
    ident = Property(str, lambda self: self._id, constant=True)
