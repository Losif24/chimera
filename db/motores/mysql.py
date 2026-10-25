"""
mysql.py — MySQL (y MariaDB), con PyMySQL: Python puro, nada que instalar al lado.

- CLIENT.FOUND_ROWS: un UPDATE cuenta las filas que ENCONTRÓ, no las que cambió;
  si no, guardar un valor igual al que había parecía «esa fila ya no está».
- Cancelar = `KILL QUERY` desde otra conexión (el protocolo no tiene otra forma).
- Una conexión no puede atender otra sentencia mientras lee un resultado a
  trozos, así que las consultas del editor traen hasta `TOPE` filas y cortan;
  para más: LIMIT/OFFSET o exportar (que sí recorre todo).
- Producción = sesión en sólo lectura (`SET SESSION TRANSACTION READ ONLY`).
"""
from __future__ import annotations

from ..dialectos import MYSQL
from ..esquema import ClaveForanea, Columna, Esquema, Indice, Tabla
from ..sql import clasificar, LECTURA
from .base import ErrorDeBase, Resultado
from .servidor import MotorServidor

#: Filas que trae una consulta del editor (ver arriba).
TOPE = 20_000


class MySql(MotorServidor):
    nombre = "mysql"
    dialecto = MYSQL
    tipo_texto = "CHAR"
    operador_like = "LIKE"
    empezar = "START TRANSACTION"
    empezar_lectura = "START TRANSACTION READ ONLY"

    _cancelada = False

    def _parametros(self) -> dict:
        from pymysql.constants import CLIENT
        p = self.perfil
        return {"host": p.get("host") or "localhost", "port": int(p.get("puerto") or 3306),
                "user": p.get("usuario") or None, "password": self._clave or "",
                "database": p.get("base") or None, "charset": "utf8mb4", "connect_timeout": 10,
                "autocommit": True, "client_flag": CLIENT.FOUND_ROWS, "program_name": "Chimera DB"}

    def conectar(self) -> None:
        import pymysql
        parametros = self._parametros()
        modo = self.perfil.get("ssl") or "preferir"
        try:
            if modo == "no":
                self._con = pymysql.connect(**parametros)
            else:
                try:
                    # Cifrado sin comprobar el certificado (como `--ssl-mode=REQUIRED`).
                    self._con = pymysql.connect(**parametros, ssl={"check_hostname": False})
                except pymysql.err.OperationalError:
                    if modo == "exigir":
                        raise
                    self._con = pymysql.connect(**parametros)      # «preferir»: sin cifrar si no se puede
            if self.solo_lectura:
                with self._con.cursor() as c:
                    c.execute("SET SESSION TRANSACTION READ ONLY")
            self._poner_limite()
        except Exception as e:
            raise self._error(e) from None

    def _poner_limite(self) -> None:
        """El límite por sentencia del perfil: MariaDB lo aplica a todas (`max_statement_time`, s);
        MySQL sólo a los SELECT (`max_execution_time`, ms)."""
        limite = int(self.perfil.get("limite") or 0)
        if not limite:
            return
        with self._con.cursor() as c:
            try:
                c.execute("SET SESSION max_statement_time = %s", (limite,))
            except Exception:
                c.execute("SET SESSION max_execution_time = %s", (limite * 1000,))

    def _matar_consulta(self) -> None:
        import pymysql
        if self._con is None:
            return
        try:
            otra = pymysql.connect(**self._parametros())
            try:
                with otra.cursor() as c:
                    c.execute("KILL QUERY %s", (self._con.thread_id(),))
            finally:
                otra.close()
        except Exception:
            pass

    def cancelar(self) -> None:
        # SLEEP() o BENCHMARK() cortados terminan sin error: se apunta que se pidió.
        self._cancelada = True
        self._matar_consulta()

    @property
    def en_transaccion(self) -> bool:
        if self._con is None:
            return False
        from pymysql.constants import SERVER_STATUS
        return bool(self._con.server_status & SERVER_STATUS.SERVER_STATUS_IN_TRANS)

    def _error(self, e: Exception, indice: int | None = None) -> ErrorDeBase:
        if isinstance(e, ErrorDeBase):
            return e
        codigo, texto = (e.args[0], e.args[1]) if len(getattr(e, "args", ())) >= 2 else (0, str(e))
        if codigo in (1969, 3024) and not self._cancelada:    # max_statement_time · max_execution_time
            return ErrorDeBase(f"Cortada: pasó el límite de {self.perfil.get('limite')} s por sentencia "
                               f"de esta conexión.", indice)
        if codigo in (1317, 1969, 3024):    # interrumpida (KILL QUERY o el límite tras cancelar)
            return ErrorDeBase("Cancelada.", indice, cancelada=True)
        return ErrorDeBase(f"{texto} ({codigo})" if codigo else str(texto), indice)

    def version(self) -> str:
        with self._cursor() as c:
            c.execute("SELECT VERSION()")
            return "MySQL " + str(c.fetchone()[0])

    def _cursor_consulta(self, sql: str):
        return None

    def _cursor_flujo(self):
        import pymysql
        return self._con.cursor(pymysql.cursors.SSCursor)

    def ejecutar(self, sql: str, cuantas: int) -> Resultado:
        """Lo que lee, a trozos hasta `TOPE` y se corta (ver arriba); lo demás, como siempre."""
        if clasificar(sql) != LECTURA:
            return super().ejecutar(sql, cuantas)
        import time
        inicio = time.perf_counter()
        self._cancelada = False
        cursor = self._cursor_flujo()
        try:
            cursor.execute(sql)
            if cursor.description is None:
                cursor.close()
                return Resultado(duracion=time.perf_counter() - inicio, transaccion=self.en_transaccion)
            filas = cursor.fetchmany(TOPE + 1)
            columnas = [d[0] for d in cursor.description]
        except Exception as e:
            try:
                cursor.close()
            except Exception:
                pass
            raise self._error(e) from None
        if self._cancelada:
            # Una LECTURA cancelada no enseña un resultado a medias (una escritura, que ya
            # pudo terminar, la juzga el servidor: si no la cortó, se hizo).
            try:
                cursor.close()
            except Exception:
                pass
            raise ErrorDeBase("Cancelada.", cancelada=True)
        cortada = len(filas) > TOPE
        if cortada:
            # Cerrar leería hasta el final: antes se corta la consulta en el servidor.
            self._matar_consulta()
        try:
            cursor.close()
        except Exception:
            pass
        return Resultado(columnas, [list(f) for f in filas[:TOPE]], duracion=time.perf_counter() - inicio,
                         mas=cortada, transaccion=self.en_transaccion)

    def leer_solo(self, sql: str, cuantas: int) -> Resultado:
        # Como en `ejecutar`: una lectura cortada con KILL QUERY puede acabar sin error.
        self._cancelada = False
        resultado = super().leer_solo(sql, cuantas)
        if self._cancelada:
            raise ErrorDeBase("Cancelada.", cancelada=True)
        return resultado

    # ── el esquema ──────────────────────────────────────────────────────────
    def _consulta(self, sql: str, params=None) -> list:
        with self._cursor() as c:
            c.execute(sql, params)
            return c.fetchall()

    def _leer_esquema(self) -> Esquema:
        d = self.dialecto
        if not self._consulta("SELECT DATABASE()")[0][0]:
            raise ErrorDeBase("La conexión no tiene base: pon el nombre de una en «Base de datos».")
        tablas: dict[str, Tabla] = {}
        for nombre, tipo in self._consulta(
                "SELECT TABLE_NAME, TABLE_TYPE FROM information_schema.TABLES "
                "WHERE TABLE_SCHEMA = DATABASE() ORDER BY TABLE_NAME"):
            tablas[nombre] = Tabla(nombre, "vista" if tipo == "VIEW" else "tabla", nombre_sql=d.comillas(nombre))
        for tabla, columna, tipo, nula, defecto, extra in self._consulta(
                "SELECT TABLE_NAME, COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, COLUMN_DEFAULT, EXTRA "
                "FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() "
                "ORDER BY TABLE_NAME, ORDINAL_POSITION"):
            t = tablas.get(tabla)
            if t is not None:
                # «DEFAULT_GENERATED» es un DEFAULT CURRENT_TIMESTAMP, no una columna generada.
                extra = (extra or "").upper()
                generada = "VIRTUAL GENERATED" in extra or "STORED GENERATED" in extra
                t.columnas.append(Columna(columna, tipo, nula == "YES", defecto, 0, generada=generada))
        indices: dict[tuple[str, str], Indice] = {}
        for tabla, indice, no_unico, columna in self._consulta(
                "SELECT TABLE_NAME, INDEX_NAME, NON_UNIQUE, COLUMN_NAME FROM information_schema.STATISTICS "
                "WHERE TABLE_SCHEMA = DATABASE() ORDER BY TABLE_NAME, INDEX_NAME, SEQ_IN_INDEX"):
            t = tablas.get(tabla)
            if t is None:
                continue
            i = indices.get((tabla, indice))
            if i is None:
                i = Indice(indice, [], not int(no_unico), "pk" if indice == "PRIMARY" else "")
                indices[(tabla, indice)] = i
                t.indices.append(i)
            i.columnas.append(columna or "(expresión)")
            if indice == "PRIMARY":
                for c in t.columnas:
                    if c.nombre == columna:
                        c.pk = len(i.columnas)
        foraneas: dict[tuple[str, str], ClaveForanea] = {}
        for tabla, nombre, columna, destino, a_columna, al_borrar, al_cambiar in self._consulta(
                "SELECT k.TABLE_NAME, k.CONSTRAINT_NAME, k.COLUMN_NAME, k.REFERENCED_TABLE_NAME, "
                "k.REFERENCED_COLUMN_NAME, r.DELETE_RULE, r.UPDATE_RULE "
                "FROM information_schema.KEY_COLUMN_USAGE k JOIN information_schema.REFERENTIAL_CONSTRAINTS r "
                "ON r.CONSTRAINT_SCHEMA = k.CONSTRAINT_SCHEMA AND r.CONSTRAINT_NAME = k.CONSTRAINT_NAME "
                "AND r.TABLE_NAME = k.TABLE_NAME "
                "WHERE k.TABLE_SCHEMA = DATABASE() AND k.REFERENCED_TABLE_NAME IS NOT NULL "
                "ORDER BY k.TABLE_NAME, k.CONSTRAINT_NAME, k.ORDINAL_POSITION"):
            t = tablas.get(tabla)
            if t is None:
                continue
            fk = foraneas.get((tabla, nombre))
            if fk is None:
                fk = ClaveForanea([], destino, [], al_borrar or "", al_cambiar or "")
                foraneas[(tabla, nombre)] = fk
                t.claves_foraneas.append(fk)
            fk.columnas.append(columna)
            fk.a_columnas.append(a_columna)
        for tabla, disparador in self._consulta(
                "SELECT EVENT_OBJECT_TABLE, TRIGGER_NAME FROM information_schema.TRIGGERS "
                "WHERE TRIGGER_SCHEMA = DATABASE() ORDER BY TRIGGER_NAME"):
            if tabla in tablas:
                tablas[tabla].disparadores.append(disparador)
        # Las vistas sí, de una vez: sin su SELECT no se sabe qué vistas rompe borrar una tabla.
        for vista, definicion in self._consulta(
                "SELECT TABLE_NAME, VIEW_DEFINITION FROM information_schema.VIEWS WHERE TABLE_SCHEMA = DATABASE()"):
            if vista in tablas and definicion:
                tablas[vista].sql = f"CREATE VIEW {tablas[vista].nombre_sql} AS {definicion};"
        for t in tablas.values():
            t.clave = t.pk() if t.tipo == "tabla" else []
        return Esquema(list(tablas.values()), motor="mysql")

    # ── para estudiar la base (ver `db/estudio.py`) ─────────────────────────
    def filas_aproximadas(self) -> dict[str, int]:
        """TABLE_ROWS: la estimación de InnoDB (puede desviarse bastante; al instante)."""
        return {tabla: (int(n) if n is not None else None) for tabla, n in self._consulta(
            "SELECT TABLE_NAME, TABLE_ROWS FROM information_schema.TABLES "
            "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_TYPE = 'BASE TABLE'")}

    def metricas(self) -> dict[str, dict]:
        """Por tabla: filas estimadas, lo que ocupa (datos + índices), cuándo se modificó por
        última vez (UPDATE_TIME; InnoDB lo olvida al reiniciar el servidor) y su motor."""
        return {tabla: {"filas": int(n) if n is not None else None, "bytes": int(datos or 0) + int(indices or 0),
                        "modificada": cambio.isoformat(sep=" ") if cambio is not None else None, "motor": motor}
                for tabla, n, datos, indices, cambio, motor in self._consulta(
                    "SELECT TABLE_NAME, TABLE_ROWS, DATA_LENGTH, INDEX_LENGTH, UPDATE_TIME, ENGINE "
                    "FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_TYPE = 'BASE TABLE'")}

    def revisar_salud(self, esquema) -> list:
        from ..estudio import AVISO, NOTA, Hallazgo, sostiene_foranea
        hallazgos = []
        for tabla, motor in self._consulta(
                "SELECT TABLE_NAME, ENGINE FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() "
                "AND TABLE_TYPE = 'BASE TABLE' AND ENGINE <> 'InnoDB' ORDER BY TABLE_NAME"):
            hallazgos.append(Hallazgo(AVISO, tabla, f"Tabla {motor}",
                                      f"{motor} no tiene transacciones ni claves foráneas: un guardado a medias se "
                                      f"queda a medias. InnoDB sí las tiene."))
        try:
            for tabla, indice in self._consulta(
                    "SELECT object_name, index_name FROM sys.schema_unused_indexes "
                    "WHERE object_schema = DATABASE() ORDER BY 1, 2"):
                if sostiene_foranea(esquema, tabla, indice):
                    continue        # InnoDB lo exige para la clave foránea: ni se puede quitar
                hallazgos.append(Hallazgo(NOTA, tabla, f"Índice sin usar: {indice}",
                                          "Ninguna consulta lo ha usado desde que arrancó el servidor: si sigue "
                                          "así, sólo frena las escrituras."))
        except Exception:
            pass        # sin el esquema «sys» o sin permiso para leerlo
        return hallazgos

    def definicion(self, tabla: str) -> str:
        """SHOW CREATE, al pedirla (una consulta por tabla: con cientos de tablas y un
        servidor lejos, leerlas todas al abrir tardaría demasiado)."""
        info = self._info(tabla)
        if not info.sql:
            orden = "SHOW CREATE VIEW" if info.tipo == "vista" else "SHOW CREATE TABLE"
            try:
                info.sql = str(self._consulta(f"{orden} {info.nombre_sql}")[0][1]) + ";"
            except Exception as e:
                raise self._error(e) from None
        return info.sql
