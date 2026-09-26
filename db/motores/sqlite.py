"""
sqlite.py — el motor de SQLite, con el `sqlite3` que ya trae Python.

Decisiones que se ven:
- Se abre en modo `rw` (o `ro`), nunca `rwc`: una ruta mal escrita no crea una
  base vacía nueva sin que nadie lo pida.
- Autocommit: lo que se ejecuta en el editor SQL entra al momento, como en
  cualquier cliente; los cambios de la rejilla van juntos en `aplicar`, en UNA
  transacción, y se comprueba que cada fila siga ahí.
- Claves foráneas activadas: editando a mano es fácil dejar huérfanos.
- Una fila se señala por su `rowid` (o el alias libre: `oid`, `_rowid_`); en
  las tablas WITHOUT ROWID, por su clave primaria.
"""
from __future__ import annotations

import re
import sqlite3
import time
from pathlib import Path

from ..dialectos import SQLITE
from ..esquema import ClaveForanea, Columna, Esquema, Indice, Tabla
from ..sql import comillas
from .base import ErrorDeBase, Filtro, Motor, Resultado

_ALIAS_ROWID = ("rowid", "oid", "_rowid_")
_SIN_ROWID = re.compile(r"\bWITHOUT\s+ROWID\b", re.I)
_VIRTUAL = re.compile(r"^\s*CREATE\s+VIRTUAL\b", re.I)


def _error(e: sqlite3.Error, indice: int | None = None) -> ErrorDeBase:
    texto = str(e)
    if texto == "interrupted":
        return ErrorDeBase("Cancelada.", indice, cancelada=True)
    return ErrorDeBase(texto, indice)


class Sqlite(Motor):
    nombre = "sqlite"
    dialecto = SQLITE

    def __init__(self, ruta: str, solo_lectura: bool = False):
        self.ruta, self.solo_lectura = ruta, solo_lectura
        self._con: sqlite3.Connection | None = None
        self._cursores: dict[int, sqlite3.Cursor] = {}
        self._siguiente = 1
        self._claves: dict[str, list[str]] = {}
        self._columnas: dict[str, list[str]] = {}

    # ── conexión ────────────────────────────────────────────────────────────
    def conectar(self) -> None:
        modo = "ro" if self.solo_lectura else "rw"
        uri = Path(self.ruta).resolve().as_uri() + f"?mode={modo}"
        try:
            # check_same_thread=False sólo por `cancelar()`: todo lo demás va en el hilo del motor.
            self._con = sqlite3.connect(uri, uri=True, isolation_level=None, check_same_thread=False, timeout=5)
            # Un texto con bytes que no son UTF-8 se enseña con «�» en vez de romper la página entera.
            self._con.text_factory = lambda b: b.decode("utf-8", "replace")
            if not self.solo_lectura:
                self._con.execute("PRAGMA foreign_keys = ON")
            self._con.execute("SELECT count(*) FROM sqlite_master").fetchone()
        except sqlite3.Error as e:
            raise _error(e) from None

    def cerrar(self) -> None:
        for cursor in self._cursores.values():
            cursor.close()
        self._cursores.clear()
        if self._con is not None:
            self._con.close()
            self._con = None

    def cancelar(self) -> None:
        if self._con is not None:
            self._con.interrupt()

    @property
    def en_transaccion(self) -> bool:
        return self._con is not None and self._con.in_transaction

    def leer_solo(self, sql: str, cuantas: int) -> Resultado:
        """Una lectura con `PRAGMA query_only`: mientras dura, SQLite rechaza cualquier
        escritura aunque viniera escondida. Es lo que usan las gráficas, que nunca escriben."""
        if self.en_transaccion:
            raise ErrorDeBase("Hay una transacción abierta en el editor: termínala (COMMIT o ROLLBACK) antes.")
        inicio = time.perf_counter()
        self._con.execute("PRAGMA query_only = ON")
        cursor = None
        try:
            cursor = self._con.execute(sql)
            columnas = [d[0] for d in cursor.description] if cursor.description else []
            filas = cursor.fetchmany(cuantas) if cursor.description else []
        except sqlite3.Error as e:
            raise _error(e) from None
        finally:
            if cursor is not None:
                cursor.close()
            self._con.execute("PRAGMA query_only = OFF")
        return Resultado(columnas, [list(f) for f in filas], duracion=time.perf_counter() - inicio,
                         mas=len(filas) == cuantas)

    # ── esquema ─────────────────────────────────────────────────────────────
    def esquema(self) -> Esquema:
        self._claves.clear()
        self._columnas.clear()
        try:
            objetos = self._con.execute(
                "SELECT type, name, tbl_name, sql FROM sqlite_master "
                "WHERE name NOT LIKE 'sqlite_%' ORDER BY name COLLATE NOCASE").fetchall()
        except sqlite3.Error as e:
            raise _error(e) from None
        disparadores: dict[str, list[str]] = {}
        for tipo, nombre, tabla, _sql in objetos:
            if tipo == "trigger":
                disparadores.setdefault(tabla.lower(), []).append(nombre)
        esquema = Esquema(motor="sqlite", solo_lectura=self.solo_lectura)
        for tipo, nombre, _tabla, sql in objetos:
            if tipo not in ("table", "view"):
                continue
            sql = sql or ""
            t = Tabla(nombre, "tabla" if tipo == "table" else "vista", sql=sql,
                      virtual=bool(_VIRTUAL.match(sql)),
                      sin_rowid=tipo == "table" and bool(_SIN_ROWID.search(sql[sql.rfind(")"):])),
                      disparadores=disparadores.get(nombre.lower(), []), nombre_sql=comillas(nombre),
                      solo_lectura=self.solo_lectura)
            try:
                self._leer_tabla(t)
            except sqlite3.Error:
                pass    # una vista que apunta a una tabla que ya no existe: se lista igual, sin columnas
            t.clave = self._clave(t)
            self._claves[nombre.lower()] = t.clave
            self._columnas[nombre.lower()] = [c.nombre for c in t.columnas]
            esquema.tablas.append(t)
        return esquema

    def _leer_tabla(self, t: Tabla) -> None:
        con = self._con
        for _cid, nombre, tipo, notnull, defecto, pk, oculta in con.execute(
                "SELECT cid, name, type, \"notnull\", dflt_value, pk, hidden FROM pragma_table_xinfo(?)",
                (t.nombre,)):
            if oculta == 1:     # columnas escondidas de las tablas virtuales
                continue
            t.columnas.append(Columna(nombre, tipo or "", not notnull, defecto, pk, generada=oculta in (2, 3)))
        if t.tipo != "tabla":
            return
        foraneas: dict[int, ClaveForanea] = {}
        for fid, _seq, destino, desde, hacia, al_cambiar, al_borrar in con.execute(
                "SELECT id, seq, \"table\", \"from\", \"to\", on_update, on_delete "
                "FROM pragma_foreign_key_list(?) ORDER BY id, seq", (t.nombre,)):
            fk = foraneas.setdefault(fid, ClaveForanea([], destino, [], al_borrar, al_cambiar))
            fk.columnas.append(desde)
            fk.a_columnas.append(hacia or "")
        t.claves_foraneas = list(foraneas.values())
        for nombre, unico, origen in con.execute(
                "SELECT name, \"unique\", origin FROM pragma_index_list(?)", (t.nombre,)).fetchall():
            columnas = [c or "(expresión)" for (c,) in con.execute(
                "SELECT name FROM pragma_index_info(?) ORDER BY seqno", (nombre,))]
            t.indices.append(Indice(nombre, columnas, bool(unico), {"pk": "pk", "u": "unique"}.get(origen, "")))

    def _clave(self, t: Tabla) -> list[str]:
        if t.tipo != "tabla" or t.virtual:
            return []
        if t.sin_rowid:
            return t.pk()
        usadas = {c.nombre.lower() for c in t.columnas}
        libre = next((a for a in _ALIAS_ROWID if a not in usadas), None)
        return [libre] if libre else t.pk()

    def version(self) -> str:
        return "SQLite " + sqlite3.sqlite_version

    # ── para estudiar la base (ver `db/estudio.py`) ─────────────────────────
    def filas_aproximadas(self) -> dict[str, int]:
        """En SQLite contar es exacto y barato (no hay estadísticas que leer)."""
        salida = {}
        for nombre, in self._con.execute("SELECT name FROM sqlite_master WHERE type = 'table' "
                                         "AND name NOT LIKE 'sqlite_%'").fetchall():
            try:
                salida[nombre] = self._con.execute(f"SELECT count(*) FROM {comillas(nombre)}").fetchone()[0]
            except sqlite3.Error as e:
                if str(e) == "interrupted":
                    raise _error(e) from None
                # si no, una tabla virtual de un módulo que no está cargado: se salta
        return salida

    def metricas(self) -> dict[str, dict]:
        """Por tabla: filas (exactas) y, si este SQLite trae `dbstat`, lo que ocupa con sus índices."""
        salida = {t: {"filas": n} for t, n in self.filas_aproximadas().items()}
        try:
            duenos = dict(self._con.execute(
                "SELECT name, tbl_name FROM sqlite_master WHERE type IN ('table', 'index')").fetchall())
            for nombre, bytes_ in self._con.execute("SELECT name, sum(pgsize) FROM dbstat GROUP BY name"):
                tabla = duenos.get(nombre)
                if tabla in salida:
                    salida[tabla]["bytes"] = salida[tabla].get("bytes", 0) + int(bytes_ or 0)
        except sqlite3.Error as e:
            if str(e) == "interrupted":
                raise _error(e) from None
            # sin `dbstat` (no todos los SQLite lo traen): sin tamaños
        return salida

    def revisar_salud(self, esquema) -> list:
        """Integridad del archivo (quick_check) y filas huérfanas: SQLite no comprueba las
        claves foráneas salvo que se le pida, así que una base puede tenerlas rotas sin saberlo."""
        from ..estudio import GRAVE, Hallazgo
        hallazgos = []
        try:
            mensajes = [m for (m,) in self._con.execute("PRAGMA quick_check").fetchall()]
        except sqlite3.Error as e:
            if str(e) == "interrupted":
                raise _error(e) from None       # cancelada: no es un archivo dañado
            mensajes = [str(e)]
        if mensajes != ["ok"]:
            hallazgos.append(Hallazgo(GRAVE, "", "La base está dañada",
                                      "SQLite encontró problemas en el archivo: " + "; ".join(mensajes[:5])
                                      + ". Haz una copia antes de tocar nada.", "datos"))
        huerfanas: dict[tuple[str, str], int] = {}
        try:
            for tabla, _rowid, padre, _fk in self._con.execute("PRAGMA foreign_key_check").fetchall():
                huerfanas[(tabla, padre)] = huerfanas.get((tabla, padre), 0) + 1
        except sqlite3.Error as e:
            if str(e) == "interrupted":
                raise _error(e) from None
        for (tabla, padre), n in sorted(huerfanas.items()):
            hallazgos.append(Hallazgo(GRAVE, tabla, f"Filas huérfanas: {n}",
                                      f"{n} {'fila de' if n == 1 else 'filas de'} «{tabla}» apunta"
                                      f"{'' if n == 1 else 'n'} a «{padre}» que no existe.", "datos"))
        return hallazgos

    def definicion(self, tabla: str) -> str:
        fila = self._con.execute("SELECT sql FROM sqlite_master WHERE name = ?", (tabla,)).fetchone()
        return (fila[0] or "") if fila else ""

    def clave_de(self, tabla: str) -> list[str]:
        if tabla.lower() not in self._claves:
            self.esquema()
        return self._claves.get(tabla.lower(), [])

    # ── leer una tabla ──────────────────────────────────────────────────────
    def _donde(self, tabla: str, filtro: Filtro | None) -> tuple[str, list]:
        if filtro is None or filtro.vacio():
            return "", []
        partes, params = [], []
        if filtro.texto.strip():
            if tabla.lower() not in self._columnas:
                self.esquema()
            buscado = filtro.texto.strip()
            patron = "%" + buscado.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            columnas = self._columnas.get(tabla.lower(), [])
            if columnas:
                partes.append("(" + " OR ".join(f"CAST({comillas(c)} AS TEXT) LIKE ? ESCAPE '\\'"
                                                for c in columnas) + ")")
                params += [patron] * len(columnas)
        if filtro.donde.strip():
            # En su propio renglón: un `--` escrito al final no se come lo que va detrás.
            partes.append("(\n" + filtro.donde.strip() + "\n)")
        return (" WHERE " + " AND ".join(partes)) if partes else "", params

    def contar(self, tabla: str, filtro: Filtro | None = None) -> int:
        donde, params = self._donde(tabla, filtro)
        try:
            return self._con.execute(f"SELECT count(*) FROM {comillas(tabla)}{donde}", params).fetchone()[0]
        except sqlite3.Error as e:
            raise _error(e) from None

    def _consulta_tabla(self, tabla: str, orden, filtro) -> tuple[str, list, int]:
        clave = self.clave_de(tabla)
        donde, params = self._donde(tabla, filtro)
        claves = "".join(f"{comillas(c)}, " for c in clave)
        orden = orden or []
        criterios = [f"{comillas(c)}{' DESC' if desc else ''}" for c, desc in orden]
        # La clave al final: sin ella, dos filas con el mismo valor podían salir en páginas distintas.
        ordenadas = {c for c, _ in orden}
        criterios += [comillas(c) for c in clave if c not in ordenadas]
        por = (" ORDER BY " + ", ".join(criterios)) if criterios else ""
        return f"SELECT {claves}* FROM {comillas(tabla)}{donde}{por}", params, len(clave)

    def pagina(self, tabla: str, desde: int, cuantas: int, orden=None, filtro: Filtro | None = None) -> Resultado:
        consulta, params, k = self._consulta_tabla(tabla, orden, filtro)
        inicio = time.perf_counter()
        try:
            cursor = self._con.execute(consulta + " LIMIT ? OFFSET ?", params + [cuantas, desde])
            filas = cursor.fetchall()
        except sqlite3.Error as e:
            raise _error(e) from None
        columnas = [d[0] for d in cursor.description][k:]
        # Cada fila: [clave, valores…]; la clave, lista (una o varias columnas).
        return Resultado(columnas, [[list(f[:k])] + list(f[k:]) for f in filas],
                         duracion=time.perf_counter() - inicio, mas=len(filas) == cuantas)

    def recorrer_tabla(self, tabla: str, orden=None, filtro: Filtro | None = None):
        """(columnas, filas una a una): para exportar la tabla entera sin tenerla en memoria."""
        consulta, params, k = self._consulta_tabla(tabla, orden, filtro)
        try:
            cursor = self._con.execute(consulta, params)
        except sqlite3.Error as e:
            raise _error(e) from None
        return [d[0] for d in cursor.description][k:], (list(f[k:]) for f in cursor)

    # ── el editor SQL ───────────────────────────────────────────────────────
    def ejecutar(self, sql: str, cuantas: int) -> Resultado:
        inicio = time.perf_counter()
        cursor = self._con.cursor()
        try:
            cursor.execute(sql)
            if cursor.description is None:
                tocadas = cursor.rowcount
                cursor.close()
                return Resultado(afectadas=tocadas if tocadas >= 0 else None,
                                 duracion=time.perf_counter() - inicio, transaccion=self.en_transaccion)
            filas = cursor.fetchmany(cuantas)
        except sqlite3.Error as e:
            cursor.close()
            raise _error(e) from None
        resultado = Resultado([d[0] for d in cursor.description], [list(f) for f in filas],
                              duracion=time.perf_counter() - inicio, mas=len(filas) == cuantas,
                              transaccion=self.en_transaccion)
        if resultado.mas:
            resultado.cursor = self._siguiente
            self._cursores[self._siguiente] = cursor
            self._siguiente += 1
        else:
            cursor.close()
        return resultado

    def seguir(self, cursor: int, cuantas: int) -> Resultado:
        abierto = self._cursores.get(cursor)
        if abierto is None:
            return Resultado()
        inicio = time.perf_counter()
        try:
            filas = abierto.fetchmany(cuantas)
        except sqlite3.Error as e:
            self.soltar(cursor)
            raise _error(e) from None
        resultado = Resultado([d[0] for d in abierto.description], [list(f) for f in filas],
                              duracion=time.perf_counter() - inicio, mas=len(filas) == cuantas)
        if resultado.mas:
            resultado.cursor = cursor
        else:
            self.soltar(cursor)
        return resultado

    def soltar(self, cursor: int) -> None:
        abierto = self._cursores.pop(cursor, None)
        if abierto is not None:
            abierto.close()

    def recorrer_consulta(self, sql: str):
        try:
            cursor = self._con.execute(sql)
        except sqlite3.Error as e:
            raise _error(e) from None
        if cursor.description is None:
            return [], iter(())
        return [d[0] for d in cursor.description], (list(f) for f in cursor)

    # ── escribir ────────────────────────────────────────────────────────────
    def aplicar(self, sentencias: list[tuple[str, list]]) -> int:
        """Todas o ninguna. Un UPDATE o DELETE que no encuentra su fila (otro la cambió o la
        borró mientras tanto) también deshace todo: se habría guardado a medias."""
        if self._con.in_transaction:
            raise ErrorDeBase("Hay una transacción abierta en el editor SQL. "
                              "Termínala (COMMIT o ROLLBACK) antes de guardar los cambios.")
        tocadas, i = 0, 0
        try:
            self._con.execute("BEGIN IMMEDIATE")
            for i, (consulta, params) in enumerate(sentencias):
                cursor = self._con.execute(consulta, params)
                if cursor.rowcount == 0 and not consulta.lstrip().upper().startswith("INSERT"):
                    raise ErrorDeBase("Esa fila ya no está como se leyó: alguien la cambió o la borró. "
                                      "No se ha guardado nada; recarga y vuelve a intentarlo.", i)
                tocadas += max(cursor.rowcount, 0)
            self._con.execute("COMMIT")
        except ErrorDeBase:
            self._con.execute("ROLLBACK")
            raise
        except sqlite3.Error as e:
            if self._con.in_transaction:
                self._con.execute("ROLLBACK")
            raise _error(e, i) from None
        return tocadas

    def copia(self, destino: str) -> None:
        """Una copia exacta y coherente (la API de copia de SQLite, no copiar el archivo a pelo)."""
        Path(destino).parent.mkdir(parents=True, exist_ok=True)
        otra = sqlite3.connect(destino)
        try:
            self._con.backup(otra)
        except sqlite3.Error as e:
            raise _error(e) from None
        finally:
            otra.close()
