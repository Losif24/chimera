"""
administrar.py — usuarios, permisos y el monitor de un servidor (MySQL/MariaDB y PostgreSQL).

Todo va por una conexión APARTE de la de las consultas (si una consulta se
cuelga, el monitor tiene que poder verla y cortarla). Cambiar (crear un usuario,
dar permisos, cortar) NO se hace aquí: se escribe el SQL, la ventana lo enseña,
pide confirmar lo arriesgado y lo apunta en la bitácora. SQLite no tiene ni
usuarios ni procesos.
"""
from __future__ import annotations

import re

from . import sql as dbsql
from .motores.base import ErrorDeBase

#: Los permisos que se ofrecen, por motor (los de siempre; «ALL» aparte).
PERMISOS = {
    "mysql": ["SELECT", "INSERT", "UPDATE", "DELETE", "CREATE", "ALTER", "DROP", "INDEX",
              "CREATE VIEW", "SHOW VIEW", "TRIGGER", "EXECUTE", "CREATE ROUTINE", "ALTER ROUTINE",
              "EVENT", "LOCK TABLES", "REFERENCES"],
    "postgres": ["SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER"],
}


def _servidor(motor) -> None:
    if motor.nombre not in ("mysql", "postgres"):
        raise ErrorDeBase("SQLite no tiene usuarios ni procesos: es un archivo, lo protege Windows.")


def _filas(motor, sql: str, params=None) -> list[dict]:
    """Filas como dicts (por nombre de columna, en minúsculas)."""
    with motor._cursor() as c:
        c.execute(sql, params)
        nombres = [d[0].lower() for d in c.description or []]
        return [dict(zip(nombres, f)) for f in c.fetchall()]


def _texto(v) -> str:
    if v is None:
        return ""
    if isinstance(v, (bytes, bytearray)):
        return v.decode("utf-8", "replace")
    return str(v)


def _my(texto: str) -> str:
    """Cadena de MySQL: allí la barra invertida escapa, así que va doblada (claves con `\\`)."""
    return "'" + str(texto).replace("\\", "\\\\").replace("'", "''") + "'"


# ── usuarios ────────────────────────────────────────────────────────────────
def usuarios(motor) -> dict:
    """{usuarios: [{nombre, host, rol, super, entra, bloqueado, caduca, roles}], yo, puede}."""
    _servidor(motor)
    if motor.nombre == "postgres":
        yo = motor._consulta("SELECT current_user")[0][0]
        lista = []
        for f in _filas(motor, """
                SELECT r.rolname, r.rolsuper, r.rolcanlogin, r.rolcreatedb, r.rolcreaterole,
                       r.rolvaliduntil, r.rolconnlimit,
                       ARRAY(SELECT b.rolname FROM pg_auth_members m JOIN pg_roles b ON b.oid = m.roleid
                             WHERE m.member = r.oid ORDER BY 1) AS roles
                FROM pg_roles r WHERE r.rolname !~ '^pg_' ORDER BY r.rolname"""):
            lista.append({"nombre": f["rolname"], "host": "", "rol": not f["rolcanlogin"],
                          "super": bool(f["rolsuper"]), "entra": bool(f["rolcanlogin"]), "bloqueado": False,
                          "creaBases": bool(f["rolcreatedb"]), "creaRoles": bool(f["rolcreaterole"]),
                          "caduca": _texto(f["rolvaliduntil"]), "roles": list(f["roles"] or [])})
        puede = bool(motor._consulta("SELECT rolsuper OR rolcreaterole FROM pg_roles WHERE rolname = current_user")[0][0])
        return {"usuarios": lista, "yo": yo, "puede": puede, "motor": "postgres"}
    yo = _texto(motor._consulta("SELECT CURRENT_USER()")[0][0])
    try:
        filas = _filas(motor, "SELECT * FROM mysql.user")
    except Exception:
        # Sin permiso sobre mysql.user: al menos la cuenta propia.
        usuario, _, host = yo.partition("@")
        return {"usuarios": [{"nombre": usuario, "host": host, "rol": False, "super": False, "entra": True,
                              "bloqueado": False, "caduca": "", "roles": []}],
                "yo": yo, "puede": False, "motor": "mysql",
                "aviso": "Este usuario no puede ver mysql.user: sólo sale su propia cuenta."}
    # MariaDB guarda el bloqueo en el JSON de mysql.global_priv; su vista mysql.user no lo trae fiable.
    try:
        cerradas = {(_texto(u), _texto(h)) for u, h, v in motor._consulta(
            "SELECT User, Host, JSON_VALUE(Priv, '$.account_locked') FROM mysql.global_priv")
            if _texto(v).lower() in ("true", "1")}
    except Exception:
        cerradas = set()
    lista = []
    for f in filas:
        nombre, host = _texto(f.get("user")), _texto(f.get("host"))
        es_rol = _texto(f.get("is_role")).upper() == "Y"
        lista.append({"nombre": nombre, "host": host, "rol": es_rol,
                      "super": _texto(f.get("super_priv")).upper() == "Y",
                      "entra": not es_rol, "bloqueado": _texto(f.get("account_locked")).upper() == "Y"
                      or (nombre, host) in cerradas,
                      "caduca": "caducada" if _texto(f.get("password_expired")).upper() == "Y" else "",
                      "roles": []})
    lista.sort(key=lambda u: (u["rol"], u["nombre"].lower(), u["host"]))
    puede = bool(motor._consulta("SELECT COUNT(*) FROM information_schema.USER_PRIVILEGES "
                                 "WHERE PRIVILEGE_TYPE = 'CREATE USER'")[0][0])
    return {"usuarios": lista, "yo": yo, "puede": puede, "motor": "mysql"}


def cuenta(motor, nombre: str, host: str = "") -> str:
    """«'ana'@'%'» en MySQL, «"ana"» en PostgreSQL."""
    if motor.nombre == "mysql":
        return _my(nombre) + "@" + _my(host or "%")
    return motor.dialecto.comillas(nombre)


def permisos(motor, nombre: str, host: str = "") -> list[dict]:
    """Lo que puede hacer: [{sobre, permisos, texto}] (el texto, como lo diría GRANT)."""
    _servidor(motor)
    if motor.nombre == "mysql":
        salida = []
        for (linea,) in motor._consulta(f"SHOW GRANTS FOR {cuenta(motor, nombre, host)}"):
            linea = dbsql.ocultar_claves(_texto(linea))
            m = re.match(r"GRANT\s+(.*?)\s+ON\s+(.*?)\s+TO\s", linea, re.I | re.S)
            salida.append({"sobre": m.group(2) if m else "", "permisos": m.group(1) if m else "", "texto": linea})
        return salida
    salida = []
    for f in _filas(motor, """
            SELECT datname FROM pg_database
            WHERE NOT datistemplate AND has_database_privilege(%s, datname, 'CONNECT')
            ORDER BY 1""", (nombre,)):
        salida.append({"sobre": f"base {f['datname']}", "permisos": "CONNECT",
                       "texto": f"GRANT CONNECT ON DATABASE {motor.dialecto.comillas(f['datname'])} TO "
                                f"{motor.dialecto.comillas(nombre)}"})
    for f in _filas(motor, """
            SELECT table_schema, table_name, string_agg(privilege_type, ', ' ORDER BY privilege_type) AS p
            FROM information_schema.role_table_grants WHERE grantee = %s
            GROUP BY 1, 2 ORDER BY 1, 2""", (nombre,)):
        objeto = motor.dialecto.cualificado(f["table_schema"], f["table_name"])
        salida.append({"sobre": f"{f['table_schema']}.{f['table_name']}", "permisos": f["p"],
                       "texto": f"GRANT {f['p']} ON {objeto} TO {motor.dialecto.comillas(nombre)}"})
    return salida


def sql_crear(motor_nombre: str, nombre: str, host: str, clave: str, rol: bool = False) -> str:
    q = '"' + nombre.replace('"', '""') + '"'
    if motor_nombre == "postgres":
        if rol:
            return f"CREATE ROLE {q}"
        return f"CREATE ROLE {q} WITH LOGIN PASSWORD {dbsql.literal(clave)}"
    cuenta_ = _my(nombre) + "@" + _my(host or "%")
    if rol:
        return f"CREATE ROLE {_my(nombre)}"
    return f"CREATE USER {cuenta_} IDENTIFIED BY {_my(clave)}"


def sql_clave(motor_nombre: str, nombre: str, host: str, clave: str) -> str:
    if motor_nombre == "postgres":
        return f"ALTER ROLE \"{nombre.replace(chr(34), chr(34) * 2)}\" WITH PASSWORD {dbsql.literal(clave)}"
    return f"ALTER USER {_my(nombre)}@{_my(host or '%')} IDENTIFIED BY {_my(clave)}"


def sql_bloquear(motor_nombre: str, nombre: str, host: str, bloquear: bool) -> str:
    if motor_nombre == "postgres":
        return f"ALTER ROLE \"{nombre.replace(chr(34), chr(34) * 2)}\" WITH {'NOLOGIN' if bloquear else 'LOGIN'}"
    return (f"ALTER USER {_my(nombre)}@{_my(host or '%')} "
            f"ACCOUNT {'LOCK' if bloquear else 'UNLOCK'}")


def sql_borrar(motor_nombre: str, nombre: str, host: str) -> str:
    if motor_nombre == "postgres":
        return f"DROP ROLE \"{nombre.replace(chr(34), chr(34) * 2)}\""
    return f"DROP USER {_my(nombre)}@{_my(host or '%')}"


def _objeto(motor_nombre: str, base: str, tabla: str) -> str:
    if motor_nombre == "postgres":
        if not tabla:
            return "ALL TABLES IN SCHEMA public"
        partes = tabla.split(".", 1)
        return ".".join('"' + p.replace('"', '""') + '"' for p in partes)
    b = "*" if not base else "`" + base.replace("`", "``") + "`"
    t = "*" if not tabla else "`" + tabla.replace("`", "``") + "`"
    return f"{b}.{t}"


def sql_permisos(motor_nombre: str, nombre: str, host: str, permisos_: list[str], base: str, tabla: str,
                 dar: bool, reparte: bool = False) -> str:
    """GRANT/REVOKE de `permisos_` sobre una tabla, sobre toda la base (`tabla` vacía) o, en
    MySQL con `base` vacía, sobre todo el servidor."""
    permisos_ = [p.upper() for p in permisos_ if p]
    if not permisos_:
        raise ErrorDeBase("Elige al menos un permiso.")
    lista = "ALL PRIVILEGES" if "ALL" in permisos_ else ", ".join(permisos_)
    objeto = _objeto(motor_nombre, base, tabla)
    if motor_nombre == "postgres":
        if lista == "ALL PRIVILEGES" and not tabla:
            lista = "ALL"
        quien = '"' + nombre.replace('"', '""') + '"'
    else:
        quien = _my(nombre) + "@" + _my(host or "%")
    if dar:
        return f"GRANT {lista} ON {objeto} TO {quien}" + (" WITH GRANT OPTION" if reparte else "")
    return f"REVOKE {lista} ON {objeto} FROM {quien}"


def sql_rol(motor_nombre: str, rol: str, nombre: str, host: str, dar: bool) -> str:
    """Meter a un usuario en un rol (o sacarlo)."""
    if motor_nombre == "postgres":
        r, u = ('"' + x.replace('"', '""') + '"' for x in (rol, nombre))
    else:
        r, u = _my(rol), _my(nombre) + "@" + _my(host or "%")
    return f"GRANT {r} TO {u}" if dar else f"REVOKE {r} FROM {u}"


# ── monitor ─────────────────────────────────────────────────────────────────
def procesos(motor) -> dict:
    """Las conexiones al servidor y lo que hace cada una: {procesos: [...], yo}."""
    _servidor(motor)
    if motor.nombre == "postgres":
        yo = motor._consulta("SELECT pg_backend_pid()")[0][0]
        lista = []
        for f in _filas(motor, """
                SELECT pid, usename, client_addr::text AS host, datname, application_name, state,
                       EXTRACT(EPOCH FROM (now() - COALESCE(query_start, backend_start)))::int AS segundos,
                       wait_event_type, wait_event, query, backend_type,
                       cardinality(pg_blocking_pids(pid)) AS esperando
                FROM pg_stat_activity ORDER BY state = 'active' DESC, segundos DESC NULLS LAST"""):
            if f["backend_type"] and f["backend_type"] != "client backend":
                continue
            lista.append({"id": f["pid"], "usuario": _texto(f["usename"]), "host": _texto(f["host"]) or "local",
                          "base": _texto(f["datname"]), "programa": _texto(f["application_name"]),
                          "estado": _texto(f["state"]), "segundos": int(f["segundos"] or 0),
                          "espera": " ".join(x for x in (_texto(f["wait_event_type"]), _texto(f["wait_event"])) if x),
                          "sql": dbsql.ocultar_claves(_texto(f["query"])), "yo": f["pid"] == yo,
                          "bloqueado": bool(f["esperando"]),
                          "activo": f["state"] == "active"})
        return {"procesos": lista, "yo": yo}
    yo = motor._con.thread_id()
    lista = []
    for f in _filas(motor, "SELECT ID, USER, HOST, DB, COMMAND, TIME, STATE, INFO "
                           "FROM information_schema.PROCESSLIST ORDER BY TIME DESC"):
        comando = _texto(f["command"])
        if comando == "Daemon" or _texto(f["user"]) in ("system user", "event_scheduler"):
            continue
        estado = _texto(f["state"])
        lista.append({"id": f["id"], "usuario": _texto(f["user"]), "host": _texto(f["host"]),
                      "base": _texto(f["db"]), "programa": comando, "estado": estado or comando.lower(),
                      "segundos": int(f["time"] or 0), "espera": estado if "lock" in estado.lower() else "",
                      "sql": dbsql.ocultar_claves(_texto(f["info"])), "yo": f["id"] == yo,
                      "bloqueado": "lock" in estado.lower(), "activo": comando not in ("Sleep",)})
    return {"procesos": lista, "yo": yo}


def sql_cortar(motor_nombre: str, id_: int, conexion: bool) -> str:
    """Cortar la consulta (la conexión sigue) o echar la conexión entera."""
    id_ = int(id_)
    if motor_nombre == "postgres":
        return f"SELECT {'pg_terminate_backend' if conexion else 'pg_cancel_backend'}({id_})"
    return f"KILL {'CONNECTION' if conexion else 'QUERY'} {id_}"


def bloqueos(motor) -> dict:
    """Quién espera a quién: [{espera, esperaSql, bloquea, bloqueaSql, segundos, tabla}]."""
    _servidor(motor)
    if motor.nombre == "postgres":
        lista = []
        for f in _filas(motor, """
                SELECT a.pid, a.query, EXTRACT(EPOCH FROM now() - a.query_start)::int AS segundos,
                       b.pid AS bloquea, b.query AS bloquea_sql, b.state AS bloquea_estado
                FROM pg_stat_activity a
                JOIN LATERAL unnest(pg_blocking_pids(a.pid)) AS x(pid) ON true
                JOIN pg_stat_activity b ON b.pid = x.pid"""):
            lista.append({"espera": f["pid"], "esperaSql": _texto(f["query"]), "segundos": int(f["segundos"] or 0),
                          "bloquea": f["bloquea"], "bloqueaSql": _texto(f["bloquea_sql"]),
                          "bloqueaEstado": _texto(f["bloquea_estado"]), "tabla": ""})
        return {"bloqueos": lista, "transacciones": _transacciones_pg(motor)}
    lista, aviso = [], ""
    consultas = (
        # MySQL 8
        """SELECT r.THREAD_ID AS espera_hilo, r_t.PROCESSLIST_ID AS espera, r_t.PROCESSLIST_INFO AS espera_sql,
                  b_t.PROCESSLIST_ID AS bloquea, b_t.PROCESSLIST_INFO AS bloquea_sql,
                  r_t.PROCESSLIST_TIME AS segundos, CONCAT(l.OBJECT_SCHEMA, '.', l.OBJECT_NAME) AS tabla
           FROM performance_schema.data_lock_waits w
           JOIN performance_schema.data_locks l ON l.ENGINE_LOCK_ID = w.REQUESTING_ENGINE_LOCK_ID
           JOIN performance_schema.threads r ON r.THREAD_ID = w.REQUESTING_THREAD_ID
           JOIN performance_schema.threads r_t ON r_t.THREAD_ID = w.REQUESTING_THREAD_ID
           JOIN performance_schema.threads b_t ON b_t.THREAD_ID = w.BLOCKING_THREAD_ID""",
        # MariaDB y MySQL 5.7
        """SELECT r.trx_mysql_thread_id AS espera, r.trx_query AS espera_sql,
                  b.trx_mysql_thread_id AS bloquea, b.trx_query AS bloquea_sql,
                  TIMESTAMPDIFF(SECOND, r.trx_wait_started, NOW()) AS segundos, l.lock_table AS tabla
           FROM information_schema.INNODB_LOCK_WAITS w
           JOIN information_schema.INNODB_TRX r ON r.trx_id = w.requesting_trx_id
           JOIN information_schema.INNODB_TRX b ON b.trx_id = w.blocking_trx_id
           LEFT JOIN information_schema.INNODB_LOCKS l ON l.lock_id = w.requested_lock_id""",
    )
    for consulta in consultas:
        try:
            filas = _filas(motor, consulta)
        except Exception:
            continue
        for f in filas:
            lista.append({"espera": f["espera"], "esperaSql": _texto(f["espera_sql"]),
                          "segundos": int(f["segundos"] or 0), "bloquea": f["bloquea"],
                          "bloqueaSql": _texto(f["bloquea_sql"]) or "(sin consulta: una transacción abierta)",
                          "bloqueaEstado": "", "tabla": _texto(f["tabla"]).replace("`", "")})
        break
    else:
        aviso = "Este servidor no deja ver los bloqueos (hace falta permiso PROCESS)."
    salida = {"bloqueos": lista, "transacciones": _transacciones_mysql(motor)}
    if aviso:
        salida["aviso"] = aviso
    return salida


def _transacciones_pg(motor) -> list[dict]:
    return [{"id": f["pid"], "usuario": _texto(f["usename"]), "segundos": int(f["segundos"] or 0),
             "estado": _texto(f["state"]), "sql": _texto(f["query"])}
            for f in _filas(motor, """
                SELECT pid, usename, state, query,
                       EXTRACT(EPOCH FROM now() - xact_start)::int AS segundos
                FROM pg_stat_activity
                WHERE xact_start IS NOT NULL AND pid <> pg_backend_pid() AND backend_type = 'client backend'
                ORDER BY xact_start""")]


def _transacciones_mysql(motor) -> list[dict]:
    try:
        filas = _filas(motor, """
            SELECT t.trx_mysql_thread_id AS id, p.USER AS usuario, t.trx_state AS estado, t.trx_query AS consulta,
                   TIMESTAMPDIFF(SECOND, t.trx_started, NOW()) AS segundos, t.trx_rows_locked AS filas
            FROM information_schema.INNODB_TRX t
            LEFT JOIN information_schema.PROCESSLIST p ON p.ID = t.trx_mysql_thread_id
            ORDER BY t.trx_started""")
    except Exception:
        return []
    return [{"id": f["id"], "usuario": _texto(f["usuario"]), "segundos": int(f["segundos"] or 0),
             "estado": _texto(f["estado"]).lower(), "sql": _texto(f["consulta"]), "filas": int(f["filas"] or 0)}
            for f in filas]


def lentas(motor, cuantas: int = 50) -> dict:
    """Las consultas que más tiempo se llevan en total (del propio servidor, no de Chimera)."""
    _servidor(motor)
    if motor.nombre == "postgres":
        try:
            filas = _filas(motor, """
                SELECT query, calls, total_exec_time AS total, mean_exec_time AS media, rows
                FROM pg_stat_statements ORDER BY total_exec_time DESC LIMIT %s""", (cuantas,))
        except Exception:
            return {"lentas": [], "aviso": "Falta la extensión pg_stat_statements (CREATE EXTENSION "
                                           "pg_stat_statements, y en postgresql.conf "
                                           "shared_preload_libraries = 'pg_stat_statements')."}
        return {"lentas": [{"sql": _texto(f["query"]), "veces": int(f["calls"]), "totalMs": float(f["total"]),
                            "mediaMs": float(f["media"]), "filas": int(f["rows"] or 0)} for f in filas]}
    try:
        filas = _filas(motor, """
            SELECT DIGEST_TEXT AS consulta, COUNT_STAR AS veces, SUM_TIMER_WAIT / 1e9 AS total,
                   AVG_TIMER_WAIT / 1e9 AS media, SUM_ROWS_EXAMINED AS examinadas, SUM_ROWS_SENT AS enviadas,
                   SCHEMA_NAME AS base
            FROM performance_schema.events_statements_summary_by_digest
            WHERE DIGEST_TEXT IS NOT NULL ORDER BY SUM_TIMER_WAIT DESC LIMIT %s""", (cuantas,))
    except Exception:
        filas = None
    if not filas:
        estado = {k.lower(): _texto(v) for k, v in motor._consulta(
            "SHOW GLOBAL VARIABLES WHERE Variable_name IN ('performance_schema', 'slow_query_log', "
            "'long_query_time', 'slow_query_log_file')")}
        aviso = ("performance_schema está apagado: enciéndelo en my.ini (performance_schema = ON) y reinicia "
                 "el servidor para ver aquí las consultas que más tardan."
                 if estado.get("performance_schema", "").upper() != "ON" else
                 "Aún no hay consultas medidas.")
        if estado.get("slow_query_log", "").upper() in ("ON", "1"):
            aviso += (f" El registro de lentas está encendido (más de {estado.get('long_query_time')} s) en "
                      f"{estado.get('slow_query_log_file')}.")
        return {"lentas": [], "aviso": aviso}
    return {"lentas": [{"sql": _texto(f["consulta"]), "veces": int(f["veces"]), "totalMs": float(f["total"]),
                        "mediaMs": float(f["media"]), "filas": int(f["examinadas"] or 0),
                        "base": _texto(f["base"])} for f in filas]}


#: Lo que se enseña arriba del monitor: (nombre del estado, cómo se dice).
_RESUMEN_MYSQL = (("Uptime", "Encendido (s)"), ("Threads_connected", "Conexiones"),
                  ("Threads_running", "Trabajando ahora"), ("Max_used_connections", "Máximo de conexiones a la vez"),
                  ("Questions", "Consultas desde que arrancó"), ("Slow_queries", "Consultas lentas"),
                  ("Aborted_connects", "Conexiones fallidas"), ("Innodb_row_lock_waits", "Esperas por bloqueo"),
                  ("Innodb_deadlocks", "Interbloqueos"))


def estado(motor) -> dict:
    """{resumen: [{nombre, valor}], variables: [{nombre, valor, unidad, ayuda, tipo}]}."""
    _servidor(motor)
    if motor.nombre == "postgres":
        f = _filas(motor, """
            SELECT EXTRACT(EPOCH FROM now() - pg_postmaster_start_time())::bigint AS encendido,
                   (SELECT count(*) FROM pg_stat_activity WHERE backend_type = 'client backend') AS conexiones,
                   (SELECT count(*) FROM pg_stat_activity WHERE state = 'active') AS activas,
                   current_setting('max_connections')::int AS maximo,
                   d.xact_commit, d.xact_rollback, d.deadlocks, d.blks_hit, d.blks_read,
                   pg_database_size(current_database()) AS tamano
            FROM pg_stat_database d WHERE d.datname = current_database()""")[0]
        acierto = (100.0 * f["blks_hit"] / (f["blks_hit"] + f["blks_read"])) if (f["blks_hit"] + f["blks_read"]) else 100
        resumen = [{"nombre": "Encendido", "valor": _duracion(int(f["encendido"]))},
                   {"nombre": "Conexiones", "valor": f"{f['conexiones']} de {f['maximo']}"},
                   {"nombre": "Trabajando ahora", "valor": str(f["activas"])},
                   {"nombre": "Transacciones confirmadas", "valor": str(f["xact_commit"])},
                   {"nombre": "Deshechas", "valor": str(f["xact_rollback"])},
                   {"nombre": "Interbloqueos", "valor": str(f["deadlocks"])},
                   {"nombre": "Lecturas desde memoria", "valor": f"{acierto:.1f} %"},
                   {"nombre": "Tamaño de la base", "valor": _bytes(int(f["tamano"]))}]
        variables = [{"nombre": v["name"], "valor": _texto(v["setting"]), "unidad": _texto(v["unit"]),
                      "ayuda": _texto(v["short_desc"]), "tipo": "variable"}
                     for v in _filas(motor, "SELECT name, setting, unit, short_desc FROM pg_settings ORDER BY name")]
        return {"resumen": resumen, "variables": variables}
    estado_ = {_texto(k): _texto(v) for k, v in motor._consulta("SHOW GLOBAL STATUS")}
    variables_ = {_texto(k): _texto(v) for k, v in motor._consulta("SHOW GLOBAL VARIABLES")}
    resumen = []
    for clave, nombre in _RESUMEN_MYSQL:
        if clave in estado_:
            valor = _duracion(int(estado_[clave])) if clave == "Uptime" else estado_[clave]
            if clave == "Threads_connected" and "max_connections" in variables_:
                valor += f" de {variables_['max_connections']}"
            resumen.append({"nombre": nombre.replace(" (s)", ""), "valor": valor})
    leidas, pedidas = int(estado_.get("Innodb_buffer_pool_reads", 0)), int(estado_.get("Innodb_buffer_pool_read_requests", 0))
    if pedidas:
        resumen.append({"nombre": "Lecturas desde memoria", "valor": f"{100.0 * (1 - leidas / pedidas):.1f} %"})
    lista = [{"nombre": k, "valor": v, "unidad": "", "ayuda": "", "tipo": "variable"} for k, v in sorted(variables_.items())]
    lista += [{"nombre": k, "valor": v, "unidad": "", "ayuda": "", "tipo": "estado"} for k, v in sorted(estado_.items())]
    return {"resumen": resumen, "variables": lista}


def _duracion(segundos: int) -> str:
    dias, resto = divmod(segundos, 86400)
    horas, resto = divmod(resto, 3600)
    minutos = resto // 60
    if dias:
        return f"{dias} d {horas} h"
    if horas:
        return f"{horas} h {minutos} min"
    return f"{minutos} min"


def _bytes(n: int) -> str:
    for unidad in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {unidad}" if unidad == "B" else f"{n:.1f} {unidad}"
        n /= 1024
    return f"{n:.1f} TB"
