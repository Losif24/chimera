"""
servidor.py — lo común a PostgreSQL y MySQL: el mismo trato que SQLite a través
de DB-API (páginas, filtro, consultas por trozos, guardar todo o nada).

Cada motor pone lo suyo: cómo conectarse, leer el esquema, cancelar y si hay una
transacción abierta. La conexión va en autocommit, como en cualquier cliente;
los cambios de la rejilla van juntos en `aplicar`, dentro de una transacción.
Una conexión de producción se abre en SÓLO LECTURA en el propio servidor: aunque
algo se escape, el servidor lo rechaza.
"""
from __future__ import annotations

import time
from abc import abstractmethod

from ..dialectos import Dialecto
from ..esquema import Esquema, Tabla
from ..sql import clasificar, LECTURA
from .base import ErrorDeBase, Filtro, Motor, Resultado

#: Dónde va un parámetro mientras se arma una sentencia (ver `_final`).
_M = "\x00"


class MotorServidor(Motor):
    dialecto: Dialecto
    #: Qué hace CAST(columna AS …) para buscar texto en cualquier columna.
    tipo_texto = "TEXT"
    #: Buscar sin distinguir mayúsculas: ILIKE en PostgreSQL, LIKE (colación) en MySQL.
    operador_like = "LIKE"
    #: Cómo se abre una transacción a mano.
    empezar = "BEGIN"
    #: Y una en la que el servidor rechaza cualquier escritura (ver `leer_solo`).
    empezar_lectura = "BEGIN READ ONLY"

    def __init__(self, perfil: dict, clave: str = "", solo_lectura: bool = False):
        self.perfil, self._clave = dict(perfil), clave
        self.solo_lectura = solo_lectura or bool(perfil.get("produccion"))
        self.ruta = perfil.get("ruta", "")
        self._con = None
        self._cursores: dict[int, object] = {}
        self._siguiente = 1
        self._tablas: dict[str, Tabla] = {}

    # ── lo de cada motor ────────────────────────────────────────────────────
    @abstractmethod
    def _error(self, e: Exception, indice: int | None = None) -> ErrorDeBase: ...

    @abstractmethod
    def _leer_esquema(self) -> Esquema: ...

    @abstractmethod
    def _cursor_consulta(self, sql: str):
        """Un cursor que trae las filas poco a poco (del servidor), o None si no hace falta."""

    @property
    @abstractmethod
    def en_transaccion(self) -> bool: ...

    def version(self) -> str:
        return ""

    def definicion(self, tabla: str) -> str:
        info = self._info(tabla)
        return info.sql if info else ""

    # ── comunes ─────────────────────────────────────────────────────────────
    def cerrar(self) -> None:
        for cursor in list(self._cursores.values()):
            try:
                cursor.close()
            except Exception:
                pass
        self._cursores.clear()
        if self._con is not None:
            try:
                self._con.close()
            except Exception:
                pass
            self._con = None

    def esquema(self) -> Esquema:
        try:
            esquema = self._leer_esquema()
        except ErrorDeBase:
            raise
        except Exception as e:
            raise self._error(e) from None
        esquema.solo_lectura = self.solo_lectura
        for t in esquema.tablas:
            t.solo_lectura = self.solo_lectura
        self._tablas = {t.nombre.lower(): t for t in esquema.tablas}
        return esquema

    def _info(self, tabla: str) -> Tabla:
        if tabla.lower() not in self._tablas:
            self.esquema()
        info = self._tablas.get(tabla.lower())
        if info is None:
            raise ErrorDeBase(f"No encuentro la tabla «{tabla}». Recarga el esquema.")
        return info

    def clave_de(self, tabla: str) -> list[str]:
        return self._info(tabla).clave

    def _final(self, texto: str) -> str:
        """El texto armado con `_M` donde van los parámetros, listo para el driver: con `%s`,
        todo `%` que no sea un parámetro se dobla (un `LIKE 'A%'` escrito en el filtro)."""
        if self.dialecto.marcador == "%s":
            return texto.replace("%", "%%").replace(_M, "%s")
        return texto.replace(_M, self.dialecto.marcador)

    def _donde(self, info: Tabla, filtro: Filtro | None) -> tuple[str, list]:
        if filtro is None or filtro.vacio():
            return "", []
        d = self.dialecto
        partes, params = [], []
        if filtro.texto.strip() and info.columnas:
            buscado = filtro.texto.strip()
            patron = "%" + buscado.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            partes.append("(" + " OR ".join(f"CAST({d.comillas(c.nombre)} AS {self.tipo_texto}) "
                                             f"{self.operador_like} {_M}" for c in info.columnas) + ")")
            params += [patron] * len(info.columnas)
        if filtro.donde.strip():
            # En su propio renglón: un `--` escrito al final no se come lo que va detrás.
            partes.append("(\n" + filtro.donde.strip() + "\n)")
        return (" WHERE " + " AND ".join(partes)) if partes else "", params

    def _consulta_tabla(self, tabla: str, orden, filtro) -> tuple[str, list, int, Tabla]:
        """(texto con `_M`, parámetros, columnas de la clave delante, la tabla)."""
        d = self.dialecto
        info = self._info(tabla)
        donde, params = self._donde(info, filtro)
        claves = "".join(f"{d.comillas(c)}, " for c in info.clave)
        orden = orden or []
        criterios = [f"{d.comillas(c)}{' DESC' if desc else ''}" for c, desc in orden]
        ordenadas = {c for c, _ in orden}
        criterios += [d.comillas(c) for c in info.clave if c not in ordenadas]
        por = (" ORDER BY " + ", ".join(criterios)) if criterios else ""
        # «tabla.*» y no «*» a secas: MySQL no acepta un * suelto detrás de otras columnas.
        return (f"SELECT {claves}{info.nombre_sql}.* FROM {info.nombre_sql}{donde}{por}", params,
                len(info.clave), info)

    def _cursor(self):
        return self._con.cursor()

    def contar(self, tabla: str, filtro: Filtro | None = None) -> int:
        info = self._info(tabla)
        donde, params = self._donde(info, filtro)
        try:
            with self._cursor() as c:
                c.execute(self._final(f"SELECT count(*) FROM {info.nombre_sql}{donde}"), params)
                return int(c.fetchone()[0])
        except Exception as e:
            raise self._error(e) from None

    def pagina(self, tabla: str, desde: int, cuantas: int, orden=None, filtro: Filtro | None = None) -> Resultado:
        consulta, params, k, _info = self._consulta_tabla(tabla, orden, filtro)
        inicio = time.perf_counter()
        try:
            with self._cursor() as c:
                c.execute(self._final(f"{consulta} LIMIT {_M} OFFSET {_M}"), params + [cuantas, desde])
                filas = c.fetchall()
                columnas = [d[0] for d in c.description][k:]
        except Exception as e:
            raise self._error(e) from None
        return Resultado(columnas, [[list(f[:k])] + list(f[k:]) for f in filas],
                         duracion=time.perf_counter() - inicio, mas=len(filas) == cuantas)

    def recorrer_tabla(self, tabla: str, orden=None, filtro: Filtro | None = None):
        consulta, params, k, _info = self._consulta_tabla(tabla, orden, filtro)
        cursor = self._cursor_flujo()
        try:
            cursor.execute(self._final(consulta), params)
        except Exception as e:
            cursor.close()
            raise self._error(e) from None
        columnas = [d[0] for d in cursor.description][k:]

        def filas():
            try:
                while True:
                    lote = cursor.fetchmany(1000)
                    if not lote:
                        return
                    for fila in lote:
                        yield list(fila[k:])
            finally:
                cursor.close()
        return columnas, filas()

    def _cursor_flujo(self):
        """Para recorrer mucho sin tenerlo todo en memoria."""
        return self._cursor()

    # ── el editor SQL ───────────────────────────────────────────────────────
    def ejecutar(self, sql: str, cuantas: int) -> Resultado:
        inicio = time.perf_counter()
        cursor = None
        try:
            cursor = self._cursor_consulta(sql) if clasificar(sql) == LECTURA else None
            if cursor is None:
                cursor = self._cursor()
            cursor.execute(sql)
            if cursor.description is None:
                tocadas = cursor.rowcount
                cursor.close()
                return Resultado(afectadas=tocadas if tocadas is not None and tocadas >= 0 else None,
                                 duracion=time.perf_counter() - inicio, transaccion=self.en_transaccion)
            filas = cursor.fetchmany(cuantas)
            columnas = [d[0] for d in cursor.description]
        except Exception as e:
            if cursor is not None:
                try:
                    cursor.close()
                except Exception:
                    pass
            raise self._error(e) from None
        resultado = Resultado(columnas, [list(f) for f in filas], duracion=time.perf_counter() - inicio,
                              mas=len(filas) == cuantas, transaccion=self.en_transaccion)
        return self._guardar_cursor(resultado, cursor)

    def _guardar_cursor(self, resultado: Resultado, cursor) -> Resultado:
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
            columnas = [d[0] for d in abierto.description]
        except Exception as e:
            self.soltar(cursor)
            raise self._error(e) from None
        resultado = Resultado(columnas, [list(f) for f in filas], duracion=time.perf_counter() - inicio,
                              mas=len(filas) == cuantas)
        if resultado.mas:
            resultado.cursor = cursor
        else:
            self.soltar(cursor)
        return resultado

    def soltar(self, cursor: int) -> None:
        abierto = self._cursores.pop(cursor, None)
        if abierto is not None:
            try:
                abierto.close()
            except Exception:
                pass

    def recorrer_consulta(self, sql: str):
        cursor = self._cursor_flujo()
        try:
            cursor.execute(sql)
        except Exception as e:
            cursor.close()
            raise self._error(e) from None
        if cursor.description is None:
            cursor.close()
            return [], iter(())
        columnas = [d[0] for d in cursor.description]

        def filas():
            try:
                while True:
                    lote = cursor.fetchmany(1000)
                    if not lote:
                        return
                    yield from (list(f) for f in lote)
            finally:
                cursor.close()
        return columnas, filas()

    def leer_solo(self, sql: str, cuantas: int) -> Resultado:
        """Una lectura en una transacción de SÓLO LECTURA que se deshace al terminar: aunque
        la consulta escondiera una escritura (una función, un CTE con DELETE), la rechaza el
        servidor. Es lo que usan las gráficas, que nunca escriben."""
        if self.en_transaccion:
            raise ErrorDeBase("Hay una transacción abierta en el editor: termínala (COMMIT o ROLLBACK) antes.")
        inicio = time.perf_counter()
        try:
            with self._cursor() as c:
                c.execute(self.empezar_lectura)
                try:
                    c.execute(sql)
                    columnas = [d[0] for d in c.description] if c.description else []
                    filas = c.fetchmany(cuantas) if c.description else []
                finally:
                    try:
                        c.execute("ROLLBACK")
                    except Exception:
                        pass        # la conexión se cayó: el error de verdad es el de arriba
        except Exception as e:
            raise self._error(e) from None
        return Resultado(columnas, [list(f) for f in filas], duracion=time.perf_counter() - inicio,
                         mas=len(filas) == cuantas)

    # ── escribir ────────────────────────────────────────────────────────────
    def aplicar(self, sentencias: list[tuple[str, list]]) -> int:
        """Todas o ninguna. Un UPDATE o DELETE que no encuentra su fila (otro la cambió
        o la borró mientras tanto) también deshace todo: se habría guardado a medias."""
        if self.solo_lectura:
            raise ErrorDeBase("La conexión es de sólo lectura (producción): no se guarda nada.")
        if self.en_transaccion:
            raise ErrorDeBase("Hay una transacción abierta en el editor SQL. "
                              "Termínala (COMMIT o ROLLBACK) antes de guardar los cambios.")
        tocadas, i = 0, 0
        try:
            with self._cursor() as c:
                c.execute(self.empezar)
                for i, (consulta, params) in enumerate(sentencias):
                    # Siempre con la lista (aunque vacía): así el driver deshace los `%%` del nombre.
                    c.execute(consulta, list(params))
                    if c.rowcount == 0 and not consulta.lstrip().upper().startswith("INSERT"):
                        raise ErrorDeBase("Esa fila ya no está como se leyó: alguien la cambió o la borró. "
                                          "No se ha guardado nada; recarga y vuelve a intentarlo.", i)
                    tocadas += max(c.rowcount or 0, 0)
                c.execute("COMMIT")
        except ErrorDeBase:
            self._deshacer()
            raise
        except Exception as e:
            self._deshacer()
            raise self._error(e, i) from None
        return tocadas

    def _deshacer(self) -> None:
        try:
            with self._cursor() as c:
                c.execute("ROLLBACK")
        except Exception:
            pass

    def copia(self, destino: str) -> None:
        raise ErrorDeBase(f"Las copias de un servidor se hacen con sus herramientas "
                          f"({'pg_dump' if self.nombre == 'postgres' else 'mysqldump'}).")
