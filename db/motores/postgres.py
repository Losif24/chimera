"""
postgres.py — PostgreSQL, con psycopg 3.

- Las consultas del editor que leen van por un cursor del SERVIDOR (WITH HOLD):
  un SELECT de diez millones de filas trae 200 y el resto se queda allí hasta
  pedirlo. Sin esto psycopg descarga el resultado entero a la memoria.
- Producción = sesión en sólo lectura (`default_transaction_read_only`): lo
  garantiza el servidor, no la ventana.
- Una tabla sin clave primaria es de sólo lectura: `ctid` cambia con cada
  UPDATE y un VACUUM puede dárselo a otra fila.
- El esquema sale del catálogo en unas pocas consultas, no una por tabla.
"""
from __future__ import annotations

import re

from ..dialectos import POSTGRES
from ..esquema import ClaveForanea, Columna, Esquema, Indice, Tabla
from .base import ErrorDeBase
from .servidor import MotorServidor

_SISTEMA = "n.nspname NOT IN ('pg_catalog', 'information_schema') AND n.nspname NOT LIKE 'pg\\_toast%' " \
           "AND n.nspname NOT LIKE 'pg\\_temp%'"
_ACCION = {"a": "NO ACTION", "r": "RESTRICT", "c": "CASCADE", "n": "SET NULL", "d": "SET DEFAULT"}
_SSL = {"no": "disable", "preferir": "prefer", "exigir": "require"}
_CURSOR_SERVIDOR = re.compile(r"^\s*(SELECT|WITH|VALUES|TABLE)\b", re.I)


class Postgres(MotorServidor):
    nombre = "postgres"
    dialecto = POSTGRES
    tipo_texto = "TEXT"
    operador_like = "ILIKE"
    empezar = "BEGIN"

    def conectar(self) -> None:
        import psycopg
        p = self.perfil
        limite = int(p.get("limite") or 0)
        opciones = " ".join(o for o in ("-c default_transaction_read_only=on" if self.solo_lectura else "",
                                         f"-c statement_timeout={limite * 1000}" if limite else "") if o) or None
        try:
            self._con = psycopg.connect(host=p.get("host") or "localhost", port=int(p.get("puerto") or 5432),
                                        dbname=p.get("base") or None, user=p.get("usuario") or None,
                                        password=self._clave or None, sslmode=_SSL.get(p.get("ssl"), "prefer"),
                                        connect_timeout=10, application_name="Chimera DB", autocommit=True,
                                        options=opciones)
        except Exception as e:
            raise self._error(e) from None

    def cancelar(self) -> None:
        if self._con is not None:
            try:
                self._con.cancel_safe(timeout=5)
            except Exception:
                pass

    @property
    def en_transaccion(self) -> bool:
        if self._con is None:
            return False
        from psycopg import pq
        return self._con.info.transaction_status != pq.TransactionStatus.IDLE

    def _error(self, e: Exception, indice: int | None = None) -> ErrorDeBase:
        import psycopg
        if isinstance(e, ErrorDeBase):
            return e
        if isinstance(e, psycopg.errors.QueryCanceled):
            if "statement timeout" in str(e):
                return ErrorDeBase(f"Cortada: pasó el límite de {self.perfil.get('limite')} s por sentencia "
                                   f"de esta conexión.", indice)
            return ErrorDeBase("Cancelada.", indice, cancelada=True)
        texto = str(e).strip() or type(e).__name__
        return ErrorDeBase(texto, indice)

    def version(self) -> str:
        with self._cursor() as c:
            c.execute("SHOW server_version")
            return "PostgreSQL " + str(c.fetchone()[0])

    # ── para estudiar la base (ver `db/estudio.py`) ─────────────────────────
    def _nombre_visto(self, esquema: str, tabla: str) -> str:
        info = next((t for t in self._tablas.values() if t.esquema == esquema and
                     t.nombre_sql == self.dialecto.cualificado(esquema, tabla)), None)
        return info.nombre if info else f"{esquema}.{tabla}"

    def filas_aproximadas(self) -> dict[str, int]:
        """Las del planificador (reltuples): al instante, sin recorrer nada. −1 = sin estadísticas."""
        if not self._tablas:
            self.esquema()
        salida = {}
        for esquema, tabla, n in self._consulta(
                f"SELECT n.nspname, c.relname, c.reltuples::bigint FROM pg_class c "
                f"JOIN pg_namespace n ON n.oid = c.relnamespace WHERE c.relkind IN ('r', 'p') AND {_SISTEMA}"):
            salida[self._nombre_visto(esquema, tabla)] = int(n) if n is not None and n >= 0 else None
        return salida

    def metricas(self) -> dict[str, dict]:
        """Por tabla: filas estimadas, lo que ocupa (con índices y TOAST) y cuántas escrituras
        lleva desde que se reiniciaron las estadísticas del servidor."""
        if not self._tablas:
            self.esquema()
        salida = {}
        for esquema, tabla, n, bytes_, escrituras in self._consulta(
                "SELECT n.nspname, c.relname, c.reltuples::bigint, pg_total_relation_size(c.oid), "
                "s.n_tup_ins + s.n_tup_upd + s.n_tup_del FROM pg_class c "
                "JOIN pg_namespace n ON n.oid = c.relnamespace LEFT JOIN pg_stat_user_tables s ON s.relid = c.oid "
                f"WHERE c.relkind IN ('r', 'p') AND {_SISTEMA}"):
            salida[self._nombre_visto(esquema, tabla)] = {
                "filas": int(n) if n is not None and n >= 0 else None, "bytes": int(bytes_ or 0),
                "escrituras": int(escrituras) if escrituras is not None else None}
        return salida

    def revisar_salud(self, esquema) -> list:
        from ..estudio import NOTA, Hallazgo, sostiene_foranea
        hallazgos = []
        for esq, tabla, indice in self._consulta(
                "SELECT s.schemaname, s.relname, s.indexrelname FROM pg_stat_user_indexes s "
                "JOIN pg_index i ON i.indexrelid = s.indexrelid "
                "WHERE s.idx_scan = 0 AND NOT i.indisunique AND NOT i.indisprimary ORDER BY 1, 2, 3"):
            if sostiene_foranea(esquema, self._nombre_visto(esq, tabla), indice):
                continue
            hallazgos.append(Hallazgo(NOTA, self._nombre_visto(esq, tabla), f"Índice sin usar: {indice}",
                                      "Ninguna consulta lo ha usado desde que se reiniciaron las estadísticas del "
                                      "servidor: si sigue así, sólo frena las escrituras."))
        return hallazgos

    def _cursor_consulta(self, sql: str):
        if not _CURSOR_SERVIDOR.match(sql):
            return None
        numero = self._siguiente
        self._siguiente += 1
        return self._con.cursor(name=f"chimera_{numero}", withhold=True)

    def _cursor_flujo(self):
        numero = self._siguiente
        self._siguiente += 1
        return self._con.cursor(name=f"chimera_{numero}", withhold=True)

    def ejecutar(self, sql: str, cuantas: int):
        # En un DECLARE CURSOR el «;» final es un error de sintaxis.
        return super().ejecutar(sql.rstrip().rstrip(";").rstrip(), cuantas)

    # ── el esquema ──────────────────────────────────────────────────────────
    def _consulta(self, sql: str, params=None) -> list:
        with self._cursor() as c:
            c.execute(sql, params)
            return c.fetchall()

    def _leer_esquema(self) -> Esquema:
        d = self.dialecto
        (actual,), = self._consulta("SELECT current_schema()")
        tablas: dict[tuple[str, str], Tabla] = {}
        for esquema, nombre, tipo, definicion in self._consulta(
                f"SELECT n.nspname, c.relname, c.relkind, "
                f"CASE WHEN c.relkind IN ('v', 'm') THEN pg_get_viewdef(c.oid, true) END "
                f"FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                f"WHERE c.relkind IN ('r', 'p', 'v', 'm', 'f') AND {_SISTEMA} ORDER BY n.nspname, c.relname"):
            visto = nombre if esquema == actual else f"{esquema}.{nombre}"
            t = Tabla(visto, "tabla" if tipo in ("r", "p") else "vista", esquema=esquema,
                      nombre_sql=d.cualificado(esquema, nombre), virtual=tipo == "f")
            if definicion:
                clase = "MATERIALIZED VIEW" if tipo == "m" else "VIEW"
                t.sql = f"CREATE {clase} {t.nombre_sql} AS\n{definicion.strip()}"
            tablas[(esquema, nombre)] = t
        for esquema, nombre, columna, tipo, no_nula, defecto, generada in self._consulta(
                f"SELECT n.nspname, c.relname, a.attname, format_type(a.atttypid, a.atttypmod), a.attnotnull, "
                f"pg_get_expr(ad.adbin, ad.adrelid), a.attgenerated "
                f"FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid "
                f"JOIN pg_namespace n ON n.oid = c.relnamespace "
                f"LEFT JOIN pg_attrdef ad ON ad.adrelid = a.attrelid AND ad.adnum = a.attnum "
                f"WHERE a.attnum > 0 AND NOT a.attisdropped AND c.relkind IN ('r', 'p', 'v', 'm', 'f') "
                f"AND {_SISTEMA} ORDER BY n.nspname, c.relname, a.attnum"):
            t = tablas.get((esquema, nombre))
            if t is not None:
                t.columnas.append(Columna(columna, tipo, not no_nula, defecto, 0, generada=bool(generada)))
        for esquema, tabla, indice, unico, primario, de_restriccion, columnas in self._consulta(
                f"SELECT n.nspname, t.relname, ic.relname, i.indisunique, i.indisprimary, "
                f"EXISTS (SELECT 1 FROM pg_constraint k WHERE k.conindid = i.indexrelid AND k.contype = 'u'), "
                f"ARRAY(SELECT pg_get_indexdef(i.indexrelid, k, true) FROM generate_series(1, i.indnkeyatts) AS k) "
                f"FROM pg_index i JOIN pg_class t ON t.oid = i.indrelid JOIN pg_class ic ON ic.oid = i.indexrelid "
                f"JOIN pg_namespace n ON n.oid = t.relnamespace WHERE {_SISTEMA} ORDER BY n.nspname, t.relname, ic.relname"):
            t = tablas.get((esquema, tabla))
            if t is None:
                continue
            t.indices.append(Indice(indice, list(columnas), bool(unico),
                                    "pk" if primario else "unique" if de_restriccion else ""))
            if primario:
                for posicion, columna in enumerate(columnas, 1):
                    for c in t.columnas:
                        if c.nombre == columna.strip('"'):
                            c.pk = posicion
        for esquema, tabla, columnas, destino_esquema, destino, a_columnas, al_borrar, al_cambiar in self._consulta(
                f"SELECT n.nspname, c.relname, "
                f"ARRAY(SELECT a.attname FROM unnest(k.conkey) WITH ORDINALITY u(num, orden) "
                f"      JOIN pg_attribute a ON a.attrelid = k.conrelid AND a.attnum = u.num ORDER BY u.orden), "
                f"fn.nspname, fc.relname, "
                f"ARRAY(SELECT a.attname FROM unnest(k.confkey) WITH ORDINALITY u(num, orden) "
                f"      JOIN pg_attribute a ON a.attrelid = k.confrelid AND a.attnum = u.num ORDER BY u.orden), "
                f"k.confdeltype, k.confupdtype "
                f"FROM pg_constraint k JOIN pg_class c ON c.oid = k.conrelid JOIN pg_namespace n ON n.oid = c.relnamespace "
                f"JOIN pg_class fc ON fc.oid = k.confrelid JOIN pg_namespace fn ON fn.oid = fc.relnamespace "
                f"WHERE k.contype = 'f' AND {_SISTEMA} ORDER BY n.nspname, c.relname, k.conname"):
            t = tablas.get((esquema, tabla))
            if t is not None:
                visto = destino if destino_esquema == actual else f"{destino_esquema}.{destino}"
                t.claves_foraneas.append(ClaveForanea(list(columnas), visto, list(a_columnas),
                                                      _ACCION.get(al_borrar, ""), _ACCION.get(al_cambiar, "")))
        for esquema, tabla, disparador in self._consulta(
                f"SELECT n.nspname, c.relname, g.tgname FROM pg_trigger g JOIN pg_class c ON c.oid = g.tgrelid "
                f"JOIN pg_namespace n ON n.oid = c.relnamespace WHERE NOT g.tgisinternal AND {_SISTEMA} "
                f"ORDER BY g.tgname"):
            t = tablas.get((esquema, tabla))
            if t is not None:
                t.disparadores.append(disparador)
        for t in tablas.values():
            t.clave = t.pk() if t.tipo == "tabla" and not t.virtual else []
            if t.tipo == "tabla" and not t.sql:
                t.sql = self._reconstruir(t)
        return Esquema(sorted(tablas.values(), key=lambda t: (t.esquema != actual, t.nombre.lower())), motor="postgres")

    def _reconstruir(self, t: Tabla) -> str:
        """PostgreSQL no guarda el CREATE TABLE: se escribe desde el catálogo (sin permisos,
        particiones ni restricciones CHECK)."""
        d = self.dialecto
        lineas = []
        for c in t.columnas:
            linea = f"    {d.comillas(c.nombre)} {c.tipo}"
            if not c.nula:
                linea += " NOT NULL"
            if c.defecto:
                linea += f" DEFAULT {c.defecto}"
            lineas.append(linea)
        if t.pk():
            lineas.append(f"    PRIMARY KEY ({', '.join(d.comillas(c) for c in t.pk())})")
        for fk in t.claves_foraneas:
            destino = d.cualificado(*fk.tabla.split(".", 1)) if "." in fk.tabla else d.comillas(fk.tabla)
            linea = (f"    FOREIGN KEY ({', '.join(d.comillas(c) for c in fk.columnas)}) REFERENCES {destino} "
                     f"({', '.join(d.comillas(c) for c in fk.a_columnas)})")
            if fk.al_borrar and fk.al_borrar != "NO ACTION":
                linea += f" ON DELETE {fk.al_borrar}"
            lineas.append(linea)
        return (f"-- Reconstruida por Chimera DB desde el catálogo\n"
                f"CREATE TABLE {t.nombre_sql} (\n" + ",\n".join(lineas) + "\n);")
