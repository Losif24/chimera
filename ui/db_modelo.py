"""
db_modelo.py — la rejilla de Chimera DB: las filas de una tabla o de una consulta.

Las filas llegan por páginas (`PAGINA`) según se baja, pedidas al hilo de la
base (`db_trabajo.Conexion`); nada de una tabla entera en memoria de golpe, y
nada de las filas en QML: la vista pide sólo las celdas que dibuja.

Editar no escribe: cada cambio se apunta (celda, fila nueva, fila borrada) y se
enseña marcado. `revisar()` da el SQL exacto con los valores escritos y
`aplicar()` lo ejecuta en UNA transacción, con copia de seguridad antes si se
pide. Una tabla sin clave (y toda vista o consulta) es de sólo lectura.
"""
from __future__ import annotations

import base64
import decimal
import json

from PySide6.QtCore import (Property, QAbstractTableModel, QByteArray, QItemSelection, QItemSelectionModel,
                            QModelIndex, QObject, Qt, Signal, Slot)
from PySide6.QtGui import QGuiApplication

from ..db import auditoria, cambios, copias, exportar, historial
from ..db.dialectos import POR_MOTOR, SQLITE
from ..db.motores.base import ErrorDeBase, Filtro
from ..db.sql import clasificar, LECTURA
from .db_trabajo import Conexion

PAGINA = 200
#: Más de esto cargado en la rejilla no se lee: mejor filtrar.
TOPE_CARGADAS = 100_000
#: Lo que cabe en una celda; el valor entero se ve al editarla o en su ficha.
_CORTE = 300

ROL_TIPO = Qt.ItemDataRole.UserRole + 1
ROL_ESTADO = Qt.ItemDataRole.UserRole + 2
ROL_EDICION = Qt.ItemDataRole.UserRole + 3


def _tamano(n: int) -> str:
    for unidad in ("B", "KB", "MB", "GB"):
        if n < 1024 or unidad == "GB":
            return f"{n:.0f} {unidad}" if unidad == "B" else f"{n:.1f} {unidad}".replace(".", ",")
        n /= 1024
    return f"{n} B"


def _como_texto(valor) -> str:
    """JSON de PostgreSQL (dict/list) como JSON, no como un dict de Python; el resto, str()."""
    if isinstance(valor, (dict, list)):
        return json.dumps(valor, ensure_ascii=False, default=str)
    if isinstance(valor, bool):
        return "true" if valor else "false"
    return str(valor)


def imagen_de(valor) -> tuple[str, int, int] | None:
    """(formato, ancho, alto) si el binario es una imagen conocida; 0 × 0 si no se leen sus medidas."""
    if not isinstance(valor, (bytes, bytearray, memoryview)):
        return None
    b = bytes(valor[:65536])
    try:
        if b.startswith(b"\x89PNG\r\n\x1a\n"):
            return "PNG", int.from_bytes(b[16:20], "big"), int.from_bytes(b[20:24], "big")
        if b[:6] in (b"GIF87a", b"GIF89a"):
            return "GIF", int.from_bytes(b[6:8], "little"), int.from_bytes(b[8:10], "little")
        if b.startswith(b"BM") and len(b) > 26:
            return "BMP", int.from_bytes(b[18:22], "little", signed=True), \
                abs(int.from_bytes(b[22:26], "little", signed=True))
        if b[:4] == b"RIFF" and b[8:12] == b"WEBP":
            if b[12:16] == b"VP8X":
                return "WEBP", int.from_bytes(b[24:27], "little") + 1, int.from_bytes(b[27:30], "little") + 1
            if b[12:16] == b"VP8 ":
                return "WEBP", int.from_bytes(b[26:28], "little") & 0x3FFF, int.from_bytes(b[28:30], "little") & 0x3FFF
            if b[12:16] == b"VP8L":
                bits = int.from_bytes(b[21:25], "little")
                return "WEBP", (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
            return "WEBP", 0, 0
        if b.startswith(b"\xff\xd8\xff"):
            # Las medidas van en el marcador SOF; se salta de segmento en segmento hasta él.
            i = 2
            while i + 9 < len(b):
                if b[i] != 0xFF:
                    i += 1
                    continue
                marca = b[i + 1]
                if marca in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    return "JPEG", int.from_bytes(b[i + 7:i + 9], "big"), int.from_bytes(b[i + 5:i + 7], "big")
                if marca in (0xD8, 0x01) or 0xD0 <= marca <= 0xD7 or marca == 0xFF:
                    i += 2 if marca != 0xFF else 1
                    continue
                i += 2 + int.from_bytes(b[i + 2:i + 4], "big")
            return "JPEG", 0, 0
    except (IndexError, ValueError):
        return None
    return None


def volcado(valor, tope: int = 4096) -> str:
    """Hexadecimal con posiciones y el texto al lado, 16 bytes por línea, como un editor binario."""
    b = bytes(valor[:tope])
    lineas = []
    for i in range(0, len(b), 16):
        trozo = b[i:i + 16]
        hexa = " ".join(f"{x:02X}" for x in trozo[:8]) + "  " + " ".join(f"{x:02X}" for x in trozo[8:])
        texto = "".join(chr(x) if 32 <= x < 127 else "." for x in trozo)
        lineas.append(f"{i:08X}  {hexa:<49} {texto}")
    if len(valor) > tope:
        lineas.append(f"… y {_tamano(len(valor) - tope)} más")
    return "\n".join(lineas)


def texto_de(valor) -> str:
    """Lo que se ve en la celda."""
    if valor is None:
        return "NULL"
    if isinstance(valor, (bytes, bytearray, memoryview)):
        imagen = imagen_de(valor)
        if imagen:
            formato, ancho, alto = imagen
            medidas = f" · {ancho}×{alto}" if ancho and alto else ""
            return f"Imagen {formato}{medidas} · {_tamano(len(valor))}"
        return f"BLOB · {_tamano(len(valor))}"
    texto = _como_texto(valor)
    if len(texto) > _CORTE:
        texto = texto[:_CORTE] + "…"
    return texto.replace("\r\n", " ↵ ").replace("\n", " ↵ ").replace("\t", " ")


def tipo_de(valor) -> str:
    if valor is None:
        return "nulo"
    if isinstance(valor, (bool, int, float, decimal.Decimal)):
        return "numero"
    if isinstance(valor, (bytes, bytearray, memoryview)):
        return "imagen" if imagen_de(valor) else "blob"
    return "texto"


def edicion_de(valor) -> str:
    """Lo que aparece al editar: el valor entero (un binario no se edita como texto)."""
    if valor is None or isinstance(valor, (bytes, bytearray, memoryview)):
        return ""
    return _como_texto(valor)


class ModeloDatos(QAbstractTableModel):
    cambiado = Signal()
    #: Algo que contar abajo: «Guardado», «No es una base…», «Exportadas 1.234 filas».
    aviso = Signal(str)
    #: Tras guardar (bien o mal): (ok, texto, número de la sentencia que falló o −1).
    guardado = Signal(bool, str, int)

    def __init__(self, conexion: Conexion, ruta: str, parent: QObject | None = None):
        super().__init__(parent)
        self._con, self._ruta = conexion, ruta
        self._tabla = ""                  # modo tabla
        self._sql = ""                    # modo consulta
        self._tipos: list[str] = []
        self._clave_cols: list[str] = []
        self._columnas: list[str] = []
        self._filas: list[list] = []
        self._claves: list[str] = []
        self._clave_de: dict[str, list] = {}
        self._nuevas: list[list] = []
        self._nuevas_puestas: list[set[int]] = []
        self._ediciones: dict[str, dict[int, object]] = {}
        self._borradas: set[str] = set()
        self._total, self._mas, self._cursor = -1, False, 0
        self._cargando, self._guardando, self._error = False, False, ""
        self._duracion = 0.0
        self._orden: list[tuple[str, bool]] = []
        self._filtro = Filtro()
        self._generacion = 0
        self._editable = False
        self._motor, self._dialecto, self._tabla_sql = "sqlite", SQLITE, ""

    # ── qué enseña ──────────────────────────────────────────────────────────
    def abrir_tabla(self, info: dict, motor: str = "sqlite") -> None:
        """`info`: la tabla tal como la da `Esquema.a_dict()`; `motor`, el de su base."""
        self._tabla, self._sql = info["nombre"], ""
        self._motor, self._dialecto = motor, POR_MOTOR.get(motor, SQLITE)
        self._tabla_sql = info.get("nombre_sql") or ""
        self._tipos = [c["tipo"] for c in info.get("columnas", [])]
        self._clave_cols = list(info.get("clave") or [])
        self._editable = bool(info.get("editable"))
        self._releer()

    def abrir_resultado(self, sql: str, resultado) -> None:
        """El resultado de una consulta del editor, con su primera página ya leída."""
        self._tabla, self._sql, self._editable = "", sql, False
        self._generacion += 1
        self.beginResetModel()
        self._columnas = list(resultado.columnas)
        self._filas = [list(f) for f in resultado.filas]
        self._claves = [""] * len(self._filas)
        self._mas, self._cursor = resultado.mas, resultado.cursor
        self._total = -1 if resultado.mas else len(self._filas)
        self._duracion = resultado.duracion
        self._limpiar_pendientes()
        self.endResetModel()
        self.cambiado.emit()

    def soltar(self) -> None:
        """Deja libre el cursor de una consulta que ya no se va a seguir leyendo."""
        if self._cursor:
            cursor, self._cursor = self._cursor, 0
            self._con.pedir(lambda m: m.soltar(cursor))

    # ── leer ────────────────────────────────────────────────────────────────
    def _con_pendientes(self, para: str) -> bool:
        """Releer tira lo editado sin guardar: con cambios pendientes se avisa y no se hace
        (filtrar, ordenar o F5 los perdían sin decir nada)."""
        n = self.pendientes
        if n:
            self.aviso.emit(f"Hay {n} {'cambio' if n == 1 else 'cambios'} sin guardar: "
                            f"guárdalos (Ctrl+S) o descártalos antes de {para}.")
        return bool(n)

    @Slot()
    def recargar(self) -> None:
        if not self._con_pendientes("recargar"):
            self._releer()

    def _releer(self) -> None:
        """Vuelve a leer desde la primera página; lo pendiente se va (ver `_con_pendientes`)."""
        if self._sql:
            self._releer_consulta()
            return
        if not self._tabla:
            return
        self._generacion += 1
        generacion = self._generacion
        self.beginResetModel()
        self._filas, self._claves, self._clave_de = [], [], {}
        self._mas, self._total, self._error = True, -1, ""
        self._limpiar_pendientes()
        self.endResetModel()
        tabla, filtro = self._tabla, Filtro(self._filtro.texto, self._filtro.donde)

        def contado(total, error):
            if generacion == self._generacion and error is None:
                self._total = total
                self.cambiado.emit()

        self._con.pedir(lambda m: m.contar(tabla, filtro), contado)
        self._pedir_pagina()

    def _releer_consulta(self) -> None:
        if clasificar(self._sql) != LECTURA:
            return      # volver a ejecutar un INSERT no es «recargar»
        self.soltar()
        sql = self._sql
        self._cargando = True
        self.cambiado.emit()

        def leido(resultado, error):
            self._cargando = False
            if error is not None:
                self._error = error.mensaje
                self.cambiado.emit()
                return
            self.abrir_resultado(sql, resultado)

        self._con.pedir(lambda m: m.ejecutar(sql, PAGINA), leido)

    @Slot()
    def traerMas(self) -> None:
        if self._cargando or not self._mas or len(self._filas) >= TOPE_CARGADAS:
            return
        if self._sql:
            if self._cursor:
                self._pedir_mas_consulta()
            return
        self._pedir_pagina()

    def _pedir_pagina(self) -> None:
        generacion = self._generacion
        tabla, desde = self._tabla, len(self._filas)
        orden, filtro = list(self._orden), Filtro(self._filtro.texto, self._filtro.donde)
        self._cargando = True
        self.cambiado.emit()

        def llegada(resultado, error):
            if generacion != self._generacion:
                return
            self._cargando = False
            if error is not None:
                self._error, self._mas = error.mensaje, False
                self.cambiado.emit()
                return
            if not self._columnas or self._columnas != resultado.columnas:
                self.beginResetModel()
                self._columnas = list(resultado.columnas)
                self.endResetModel()
            self._duracion = resultado.duracion
            self._anadir(resultado.filas, con_clave=True)
            self._mas = resultado.mas
            self.cambiado.emit()

        self._con.pedir(lambda m: m.pagina(tabla, desde, PAGINA, orden, filtro), llegada)

    def _pedir_mas_consulta(self) -> None:
        generacion, cursor = self._generacion, self._cursor
        self._cargando = True
        self.cambiado.emit()

        def llegada(resultado, error):
            if generacion != self._generacion:
                return
            self._cargando = False
            if error is not None:
                self._error, self._mas = error.mensaje, False
            else:
                self._anadir(resultado.filas, con_clave=False)
                self._mas, self._cursor = resultado.mas, resultado.cursor
                if not self._mas:
                    self._total = len(self._filas)
            self.cambiado.emit()

        self._con.pedir(lambda m: m.seguir(cursor, PAGINA), llegada)

    def _anadir(self, filas: list[list], con_clave: bool) -> None:
        if not filas:
            return
        inicio = len(self._filas)
        self.beginInsertRows(QModelIndex(), inicio, inicio + len(filas) - 1)
        for fila in filas:
            if con_clave:
                clave = fila[0]
                marca = json.dumps(clave, default=repr) if clave else ""
                self._clave_de[marca] = clave
                self._claves.append(marca)
                self._filas.append(list(fila[1:]))
            else:
                self._claves.append("")
                self._filas.append(list(fila))
        self.endInsertRows()

    # ── Qt ──────────────────────────────────────────────────────────────────
    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._filas) + len(self._nuevas)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._columnas)

    def flags(self, index: QModelIndex):
        # Sin ItemIsEditable el TableView no abre el editor de la celda (ni con doble clic ni con F2).
        base = super().flags(index)
        if self._editable and index.isValid() and not self._guardando:
            return base | Qt.ItemFlag.ItemIsEditable
        return base

    def roleNames(self):
        return {Qt.ItemDataRole.DisplayRole: QByteArray(b"display"), ROL_TIPO: QByteArray(b"tipo"),
                ROL_ESTADO: QByteArray(b"estado"), ROL_EDICION: QByteArray(b"edicion")}

    def _valor(self, fila: int, col: int):
        """(valor, puesto a mano) teniendo en cuenta lo pendiente."""
        if fila >= len(self._filas):
            n = fila - len(self._filas)
            return self._nuevas[n][col], col in self._nuevas_puestas[n]
        cambios_fila = self._ediciones.get(self._claves[fila])
        if cambios_fila and col in cambios_fila:
            return cambios_fila[col], True
        return self._filas[fila][col], False

    def data(self, index: QModelIndex, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        fila, col = index.row(), index.column()
        if fila >= self.rowCount() or col >= len(self._columnas):
            return None
        valor, puesto = self._valor(fila, col)
        nueva = fila >= len(self._filas)
        if role == Qt.ItemDataRole.DisplayRole:
            return "" if nueva and not puesto else texto_de(valor)
        if role == ROL_TIPO:
            return "defecto" if nueva and not puesto else tipo_de(valor)
        if role == ROL_ESTADO:
            if nueva:
                return "nueva"
            if self._claves[fila] in self._borradas:
                return "borrada"
            return "editada" if puesto else ""
        if role == ROL_EDICION:
            return edicion_de(valor)
        return None

    def headerData(self, section: int, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            return self._columnas[section] if 0 <= section < len(self._columnas) else None
        return "+" if section >= len(self._filas) else str(section + 1)

    # ── editar (sólo apunta) ────────────────────────────────────────────────
    def _puede(self, fila: int) -> bool:
        return self._editable and 0 <= fila < self.rowCount() and not self._guardando

    def _refrescar_fila(self, fila: int) -> None:
        self.dataChanged.emit(self.index(fila, 0), self.index(fila, max(len(self._columnas) - 1, 0)))
        self.headerDataChanged.emit(Qt.Orientation.Vertical, fila, fila)
        self.cambiado.emit()

    def _poner(self, fila: int, col: int, valor) -> None:
        if fila >= len(self._filas):
            n = fila - len(self._filas)
            self._nuevas[n][col] = valor
            self._nuevas_puestas[n].add(col)
        else:
            marca = self._claves[fila]
            cambios_fila = self._ediciones.setdefault(marca, {})
            original = self._filas[fila][col]
            if valor == original and type(valor) is type(original):
                cambios_fila.pop(col, None)          # volver al valor de antes no es un cambio
            else:
                cambios_fila[col] = valor
            if not cambios_fila:
                del self._ediciones[marca]
        self._refrescar_fila(fila)

    @Slot(int, int, str, result=bool)
    def editar(self, fila: int, col: int, texto: str) -> bool:
        if not self._puede(fila) or not 0 <= col < len(self._columnas):
            return False
        tipo = self._tipos[col] if col < len(self._tipos) else ""
        self._poner(fila, col, cambios.convertir(texto, tipo, self._motor))
        return True

    @Slot(int, int, result=bool)
    def ponerNulo(self, fila: int, col: int) -> bool:
        if not self._puede(fila) or not 0 <= col < len(self._columnas):
            return False
        self._poner(fila, col, None)
        return True

    @Slot(result=int)
    def nuevaFila(self) -> int:
        if not self._editable or self._guardando:
            return -1
        fila = self.rowCount()
        self.beginInsertRows(QModelIndex(), fila, fila)
        self._nuevas.append([None] * len(self._columnas))
        self._nuevas_puestas.append(set())
        self.endInsertRows()
        self.cambiado.emit()
        return fila

    @Slot("QVariantList")
    def borrarFilas(self, filas: list) -> None:
        """Las leídas se marcan (se borran al guardar); las nuevas se quitan ya."""
        if not self._editable or self._guardando:
            return
        for fila in sorted({int(f) for f in filas}, reverse=True):
            if fila >= len(self._filas):
                n = fila - len(self._filas)
                if 0 <= n < len(self._nuevas):
                    self.beginRemoveRows(QModelIndex(), fila, fila)
                    del self._nuevas[n], self._nuevas_puestas[n]
                    self.endRemoveRows()
            elif fila >= 0:
                marca = self._claves[fila]
                self._borradas.add(marca)
                self._ediciones.pop(marca, None)
                self._refrescar_fila(fila)
        self.cambiado.emit()

    @Slot("QVariantList")
    def restaurarFilas(self, filas: list) -> None:
        """Deshace lo pendiente de esas filas (borrado y celdas cambiadas)."""
        for fila in {int(f) for f in filas}:
            if 0 <= fila < len(self._filas):
                marca = self._claves[fila]
                self._borradas.discard(marca)
                self._ediciones.pop(marca, None)
                self._refrescar_fila(fila)

    @Slot()
    def descartar(self) -> None:
        if not self.pendientes:
            return
        self.beginResetModel()
        self._limpiar_pendientes()
        self.endResetModel()
        self.cambiado.emit()

    def _limpiar_pendientes(self) -> None:
        self._nuevas, self._nuevas_puestas = [], []
        self._ediciones, self._borradas = {}, set()

    # ── guardar ─────────────────────────────────────────────────────────────
    def _sentencias(self) -> list[cambios.Sentencia]:
        nombres = self._columnas
        ediciones = [(self._clave_de[m], {nombres[c]: v for c, v in cols.items()})
                     for m, cols in self._ediciones.items() if m not in self._borradas]
        borradas = [self._clave_de[m] for m in self._borradas]
        nuevas = [{nombres[c]: fila[c] for c in sorted(puestas)}
                  for fila, puestas in zip(self._nuevas, self._nuevas_puestas)]
        return cambios.sentencias(self._tabla, self._clave_cols, ediciones, borradas, nuevas,
                                  dialecto=self._dialecto, tabla_sql=self._tabla_sql)

    @Slot(result="QVariantList")
    def revisar(self) -> list:
        """El SQL que se va a ejecutar, con los valores escritos."""
        return [s.legible for s in self._sentencias()]

    @Slot(bool)
    def aplicar(self, con_copia: bool) -> None:
        sentencias = self._sentencias()
        if not sentencias or self._guardando:
            return
        self._guardando = True
        self.cambiado.emit()
        ruta = self._ruta
        destino = str(copias.nueva(ruta)) if con_copia else ""

        def trabajo(motor):
            if destino:
                copias.volcar(motor, destino, origen="antes de guardar")
            return motor.aplicar([(s.sql, s.params) for s in sentencias])

        def hecho(tocadas, error: ErrorDeBase | None):
            self._guardando = False
            legible = "\n".join(s.legible for s in sentencias)
            if error is not None:
                historial.anotar(ruta, legible, 0, error=error.mensaje)
                for s in sentencias:
                    auditoria.anotar(ruta, s.legible, error=error.mensaje, origen="rejilla")
                self.cambiado.emit()
                self.guardado.emit(False, error.mensaje, -1 if error.indice is None else error.indice)
                return
            historial.anotar(ruta, legible, 0, tocadas)
            for s in sentencias:
                auditoria.anotar(ruta, s.legible, origen="rejilla")
            texto = f"Guardado: {len(sentencias)} {'cambio' if len(sentencias) == 1 else 'cambios'}"
            if destino:
                texto += " (con copia de seguridad)"
            self._releer()          # lo pendiente ya está en la base
            self.guardado.emit(True, texto, -1)

        self._con.pedir(trabajo, hecho)

    @Slot(QObject, int, int, int, int)
    def elegirRango(self, seleccion: QObject, fila0: int, col0: int, fila1: int, col1: int) -> None:
        """Elige el rectángulo de una vez (arrastrar, Mayús+clic): celda a celda desde QML
        eran miles de llamadas con un rango grande."""
        if not isinstance(seleccion, QItemSelectionModel) or not self.rowCount() or not self._columnas:
            return
        f0, f1 = sorted((max(0, min(fila0, self.rowCount() - 1)), max(0, min(fila1, self.rowCount() - 1))))
        c0, c1 = sorted((max(0, min(col0, len(self._columnas) - 1)), max(0, min(col1, len(self._columnas) - 1))))
        seleccion.select(QItemSelection(self.index(f0, c0), self.index(f1, c1)),
                         QItemSelectionModel.SelectionFlag.ClearAndSelect)

    # ── copiar y exportar ───────────────────────────────────────────────────
    @Slot(int, int, int, int, bool)
    def copiar(self, fila0: int, col0: int, fila1: int, col1: int, con_cabecera: bool) -> None:
        """El rectángulo, listo para pegar en una hoja de cálculo."""
        f0, f1 = sorted((max(fila0, 0), min(fila1, self.rowCount() - 1)))
        c0, c1 = sorted((max(col0, 0), min(col1, len(self._columnas) - 1)))
        if f1 < f0 or c1 < c0:
            return
        filas = [[self._valor(f, c)[0] for c in range(c0, c1 + 1)] for f in range(f0, f1 + 1)]
        QGuiApplication.clipboard().setText(
            exportar.tsv(self._columnas[c0:c1 + 1] if con_cabecera else None, filas))
        n = (f1 - f0 + 1) * (c1 - c0 + 1)
        self.aviso.emit("Copiada 1 celda" if n == 1 else f"Copiadas {f1 - f0 + 1} filas × {c1 - c0 + 1} columnas")

    @Slot(str, str)
    def exportar(self, formato: str, ruta_destino: str) -> None:
        """Todo, no sólo lo cargado: la tabla con su filtro y orden, o la consulta otra vez."""
        if not ruta_destino:
            return
        tabla, sql = self._tabla, self._sql
        orden, filtro = list(self._orden), Filtro(self._filtro.texto, self._filtro.donde)
        if sql and clasificar(sql) != LECTURA:
            self.aviso.emit("Sólo se exporta una consulta que lee: volver a ejecutar ésta cambiaría la base.")
            return

        def trabajo(motor):
            if tabla:
                columnas, filas = motor.recorrer_tabla(tabla, orden, filtro)
            else:
                columnas, filas = motor.recorrer_consulta(sql)
            return exportar.escribir(formato, ruta_destino, columnas, filas, tabla=tabla or "resultado")

        def hecho(n, error):
            if error is not None:
                self.aviso.emit(f"No se pudo exportar: {error.mensaje}")
            else:
                self.aviso.emit(f"Exportadas {n:,} filas a {ruta_destino}".replace(",", "."))

        self._con.pedir(trabajo, hecho)

    @Slot(str, result=int)
    def copiarComo(self, formato: str) -> int:
        """Lo cargado, al portapapeles en CSV, Markdown, JSON o INSERT; sin ir a la base,
        así vale también para lo que devolvió una sentencia que escribe (RETURNING).
        Devuelve cuántas filas; -1 si no hay nada que copiar."""
        if not self._columnas or formato not in exportar.FORMATOS:
            return -1
        filas = [[self._valor(f, c)[0] for c in range(len(self._columnas))] for f in range(self.rowCount())]
        QGuiApplication.clipboard().setText(
            exportar.texto(formato, list(self._columnas), filas, tabla=self._tabla or "resultado"))
        return len(filas)

    # ── para la vista ───────────────────────────────────────────────────────
    @Slot(int, result="QVariantMap")
    def muestra(self, n: int) -> dict:
        """Las primeras `n` filas ya en texto, para la tabla fija de la pestaña Salida.
        {columnas: [{nombre, tipo, ancho}], filas: [[{t, k}]], cargadas, total}."""
        filas = self._filas[:max(0, n)]
        columnas = []
        for c, nombre in enumerate(self._columnas):
            largos = [len(nombre)] + [len(texto_de(f[c])) for f in filas]
            columnas.append({"nombre": nombre, "tipo": self._tipos[c] if self._tabla and c < len(self._tipos) else "",
                             "ancho": max(4, min(max(largos), 40))})
        return {"columnas": columnas,
                "filas": [[{"t": texto_de(v), "k": tipo_de(v)} for v in f] for f in filas],
                "cargadas": len(self._filas), "total": self._total}

    @Slot(int, result=int)
    def ancho(self, col: int) -> int:
        """Cuántos caracteres pide la columna (cabecera y primeras filas), acotado."""
        if not 0 <= col < len(self._columnas):
            return 8
        largos = [len(self._columnas[col]) + 2] + [len(texto_de(f[col])) for f in self._filas[:60]]
        return max(6, min(max(largos), 48))

    @Slot(int, result="QVariantMap")
    def columna(self, col: int) -> dict:
        tipo = self._tipos[col] if 0 <= col < len(self._tipos) else ""
        nombre = self._columnas[col] if 0 <= col < len(self._columnas) else ""
        orden = next((("desc" if desc else "asc") for c, desc in self._orden if c == nombre), "")
        return {"nombre": nombre, "tipo": tipo, "clave": nombre in self._clave_cols, "orden": orden}

    @Slot(int, int, result=str)
    def valorCompleto(self, fila: int, col: int) -> str:
        if not 0 <= fila < self.rowCount() or not 0 <= col < len(self._columnas):
            return ""
        valor = self._valor(fila, col)[0]
        if isinstance(valor, (bytes, bytearray, memoryview)):
            return "0x" + bytes(valor[:4096]).hex().upper() + ("…" if len(valor) > 4096 else "")
        return "NULL" if valor is None else str(valor)

    @Slot(int, int, result="QVariantMap")
    def ficha(self, fila: int, col: int) -> dict:
        """Todo del valor para la ventana de detalle: texto, imagen (data URL) y volcado binario."""
        if not 0 <= fila < self.rowCount() or not 0 <= col < len(self._columnas):
            return {}
        valor = self._valor(fila, col)[0]
        salida = {"tipo": tipo_de(valor), "texto": "", "imagen": "", "formato": "", "ancho": 0, "alto": 0,
                  "bytes": 0, "hex": "", "resumen": texto_de(valor) if valor is not None else "NULL"}
        if isinstance(valor, (bytes, bytearray, memoryview)):
            salida["bytes"] = len(valor)
            salida["hex"] = volcado(valor)
            imagen = imagen_de(valor)
            if imagen:
                formato, salida["ancho"], salida["alto"] = imagen
                salida["formato"] = formato
                if len(valor) <= 16 * 1024 * 1024:
                    mime = "image/" + formato.lower()
                    salida["imagen"] = f"data:{mime};base64," + base64.b64encode(bytes(valor)).decode("ascii")
            return salida
        salida["texto"] = "NULL" if valor is None else _como_texto(valor)
        if isinstance(valor, (dict, list)):
            salida["texto"] = json.dumps(valor, ensure_ascii=False, indent=2, default=str)
        elif isinstance(valor, str) and valor[:1] in "[{":
            try:
                salida["texto"] = json.dumps(json.loads(valor), ensure_ascii=False, indent=2)
                salida["tipo"] = "json"
            except ValueError:
                pass
        return salida

    @Slot(int)
    def ordenarPor(self, col: int) -> None:
        """Ascendente → descendente → sin orden, como en cualquier hoja."""
        if self._sql or not 0 <= col < len(self._columnas) or self._con_pendientes("ordenar"):
            return
        nombre = self._columnas[col]
        actual = next((desc for c, desc in self._orden if c == nombre), None)
        self._orden = [] if actual is True else [(nombre, actual is False)]
        self._releer()

    @Slot(str, str, result=bool)
    def filtrar(self, texto: str, donde: str) -> bool:
        """False si no se pudo (hay cambios sin guardar): quien filtra deja las cosas como estaban."""
        if texto == self._filtro.texto and donde == self._filtro.donde:
            return True
        if self._con_pendientes("filtrar"):
            return False
        self._filtro = Filtro(texto, donde)
        self._releer()
        return True

    def _get_pendientes(self) -> int:
        return (sum(1 for m in self._ediciones if m not in self._borradas) + len(self._borradas)
                + len(self._nuevas))

    columnas = Property("QVariantList", lambda self: list(self._columnas), notify=cambiado)
    total = Property(int, lambda self: self._total, notify=cambiado)
    cargadas = Property(int, lambda self: len(self._filas), notify=cambiado)
    hayMas = Property(bool, lambda self: self._mas and len(self._filas) < TOPE_CARGADAS, notify=cambiado)
    cargando = Property(bool, lambda self: self._cargando, notify=cambiado)
    guardando = Property(bool, lambda self: self._guardando, notify=cambiado)
    error = Property(str, lambda self: self._error, notify=cambiado)
    editable = Property(bool, lambda self: self._editable, notify=cambiado)
    pendientes = Property(int, _get_pendientes, notify=cambiado)
    duracionMs = Property(int, lambda self: int(self._duracion * 1000), notify=cambiado)
    filtroTexto = Property(str, lambda self: self._filtro.texto, notify=cambiado)
    filtroDonde = Property(str, lambda self: self._filtro.donde, notify=cambiado)
    esConsulta = Property(bool, lambda self: bool(self._sql), notify=cambiado)
    tabla = Property(str, lambda self: self._tabla, notify=cambiado)
