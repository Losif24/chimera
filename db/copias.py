"""
copias.py — copias de seguridad de cualquier base, restaurarlas y probar que sirven.

En las preferencias de Chimera (`HOME/copias_db/<base>/`), no junto a la base:
llenarle la carpeta del proyecto de `.bak` al usuario sería otra forma de
ensuciar. SQLite se copia tal cual (la API de copia, coherente); MySQL y
PostgreSQL, a un `.sql` que se puede leer, con su ficha al lado (`.json`: tablas,
filas, vistas, rutinas y el resultado de la última prueba).

Probar una copia = restaurarla aparte (un archivo temporal, o una base
`chimera_prueba_…` en el mismo servidor que se borra al terminar) y contar que
están todas las tablas y todas las filas. Una copia sin probar es una esperanza.
"""
from __future__ import annotations

import glob
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import time
import uuid
from datetime import datetime
from pathlib import Path

from ..core.store import registry
from . import sql as dbsql
from .motores.base import ErrorDeBase

GUARDADAS = 5
#: Filas por INSERT en las copias propias (y un tope de bytes, por filas muy anchas).
LOTE, LOTE_BYTES = 500, 1_000_000


# ── dónde ───────────────────────────────────────────────────────────────────
def _nombre(base: str) -> str:
    """«tienda» de «C:/x/tienda.db» o de «mysql://u@h:3306/tienda#id»."""
    if "://" in base:
        return (base.split("#", 1)[0].rstrip("/").rsplit("/", 1)[-1] or "servidor").replace(":", "_")
    return Path(base).stem


def carpeta(base: str, raiz: str = "") -> Path:
    """Una carpeta por base: el nombre y un trozo de la ruta (dos `tienda.db` distintas no se mezclan)."""
    ruta = base if "://" in base else os.path.normcase(os.path.abspath(base))
    marca = hashlib.sha1(ruta.encode("utf-8")).hexdigest()[:8]
    return (Path(raiz) if raiz else registry.HOME / "copias_db") / f"{_nombre(base)}-{marca}"


def _extension(base: str) -> str:
    return ".sql" if "://" in base else (Path(base).suffix or ".db")


def nueva(base: str, ahora: datetime | None = None, raiz: str = "", dejar: int = GUARDADAS) -> Path:
    """La ruta de la copia de ahora; de paso, borra las que sobran."""
    ahora = ahora or datetime.now()
    lugar, raiz_nombre = carpeta(base, raiz), f"{_nombre(base)}-{ahora:%Y-%m-%d-%H%M%S}"
    destino, n = lugar / f"{raiz_nombre}{_extension(base)}", 2
    while destino.exists():
        # Dos copias en el mismo segundo (la de «antes de restaurar» tras otra): no se pisan.
        destino, n = lugar / f"{raiz_nombre}-{n}{_extension(base)}", n + 1
    podar(base, dejar=dejar - 1, raiz=raiz)
    return destino


def listar(base: str, raiz: str = "") -> list[Path]:
    """Las copias de esa base, la más nueva primero (sin las fichas ni lo a medias)."""
    lugar = carpeta(base, raiz)
    if not lugar.is_dir():
        return []
    return sorted((p for p in lugar.iterdir() if p.is_file() and p.suffix.lower() not in (".json", ".tmp")),
                  key=lambda p: (p.name[:len(_nombre(base)) + 18], p.stat().st_mtime), reverse=True)


def podar(base: str, dejar: int = GUARDADAS, raiz: str = "") -> None:
    for vieja in listar(base, raiz)[max(dejar, 0):]:
        for p in (vieja, _ficha_de(vieja)):
            try:
                p.unlink()
            except OSError:
                pass


def _ficha_de(copia: Path) -> Path:
    return copia.with_name(copia.name + ".json")


def guardar_ficha(copia: Path, ficha: dict) -> None:
    _ficha_de(copia).write_text(json.dumps(ficha, ensure_ascii=False, indent=1), encoding="utf-8")


def ficha(copia: str | Path) -> dict:
    """Lo que hay dentro: {motor, base, hora, tablas: {nombre: filas}, vistas, rutinas, prueba…}.
    Una copia de fuera (un `mysqldump`, un `pg_dump`) se lee la primera vez."""
    copia = Path(copia)
    try:
        datos = json.loads(_ficha_de(copia).read_text(encoding="utf-8"))
        if isinstance(datos, dict):
            datos["tamano"] = copia.stat().st_size
            return datos
    except (OSError, ValueError):
        pass
    datos = analizar(copia)
    datos["hora"] = copia.stat().st_mtime if copia.exists() else 0
    return datos


def anotar_prueba(copia: str | Path, prueba: dict) -> None:
    datos = ficha(copia)
    datos.pop("tamano", None)
    datos["prueba"] = prueba
    guardar_ficha(Path(copia), datos)


# ── qué hay en una copia ────────────────────────────────────────────────────
def _es_sqlite(ruta: Path) -> bool:
    try:
        with open(ruta, "rb") as f:
            return f.read(16) == b"SQLite format 3\x00"
    except OSError:
        return False


def _contar_sqlite(ruta: str) -> tuple[dict, list, str]:
    """Filas por tabla, las vistas y lo que dice `integrity_check` («ok» si nada)."""
    con = sqlite3.connect(f"file:{Path(ruta).as_posix()}?mode=ro", uri=True)
    try:
        nombres = con.execute("SELECT name, type FROM sqlite_master WHERE type IN ('table', 'view') "
                              "AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()
        tablas = {n: con.execute(f"SELECT COUNT(*) FROM {dbsql.comillas(n)}").fetchone()[0]
                  for n, t in nombres if t == "table"}
        integridad = "; ".join(r[0] for r in con.execute("PRAGMA integrity_check").fetchall()[:5])
        return tablas, [n for n, t in nombres if t == "view"], integridad
    finally:
        con.close()


def _filas_de_insert(fichas: list) -> int:
    """Cuántas filas mete un INSERT … VALUES (…), (…): los paréntesis de primer nivel tras VALUES."""
    nivel, contar, filas = 0, False, 0
    for f in fichas:
        if f.tipo == "palabra" and nivel == 0 and f.valor.upper() in ("VALUES", "VALUE"):
            contar = True
        elif f.tipo == "palabra" and nivel == 0 and contar and f.valor.upper() in ("ON", "RETURNING"):
            break
        elif f.tipo == "signo" and f.valor == "(":
            if contar and nivel == 0:
                filas += 1
            nivel += 1
        elif f.tipo == "signo" and f.valor == ")":
            nivel -= 1
    return filas


def _texto_ejecutable(texto: str) -> str:
    """Un volcado ajeno, listo para ir sentencia a sentencia: los `/*!40101 … */` de mysqldump
    se descomentan (MySQL los ejecuta) y las órdenes de psql (`\\connect`, `\\restrict`) se quitan."""
    texto = re.sub(r"/\*M?!\d{0,6}\s?(.*?)\*/", r"\1", texto, flags=re.S)
    return re.sub(r"(?m)^\\[a-zA-Z].*$", "", texto)


_CREAR = re.compile(r"^\s*CREATE\s+(?:OR\s+REPLACE\s+)?(?:DEFINER\s*=\s*\S+\s+)?(?:ALGORITHM\s*=\s*\w+\s+)?"
                    r"(?:SQL\s+SECURITY\s+\w+\s+)?(?:(?:GLOBAL\s+|LOCAL\s+)?TEMP(?:ORARY)?\s+|UNLOGGED\s+)?"
                    r"(TABLE|VIEW|PROCEDURE|FUNCTION|TRIGGER|EVENT)\s+(?:IF\s+NOT\s+EXISTS\s+)?"
                    r"((?:[`\"][^`\"]+[`\"]|[\w$]+)(?:\s*\.\s*(?:[`\"][^`\"]+[`\"]|[\w$]+))?)", re.I)


def _sin_esquema(nombre: str) -> str:
    partes = [dbsql.sin_comillas(p.strip()) for p in re.split(r"\.(?=(?:[^`\"]*[`\"][^`\"]*[`\"])*[^`\"]*$)", nombre)]
    return partes[-1] if len(partes) == 1 or partes[0] in ("public", "") else ".".join(partes)


def analizar(copia: Path) -> dict:
    """La ficha de una copia sin ficha: SQLite se abre en sólo lectura; un `.sql` se recorre."""
    if _es_sqlite(copia):
        tablas, vistas, _ = _contar_sqlite(str(copia))
        return {"motor": "sqlite", "tablas": tablas, "vistas": vistas, "rutinas": [], "disparadores": [],
                "sentencias": 0, "tamano": copia.stat().st_size}
    texto = _texto_ejecutable(copia.read_text(encoding="utf-8", errors="replace"))
    tablas: dict[str, int] = {}
    vistas, rutinas, disparadores = [], [], []
    motor = "postgres" if re.search(r"pg_catalog|PostgreSQL database dump", texto[:20000]) else "mysql"
    sentencias = dbsql.dividir(texto, barra=motor == "mysql")
    for s in sentencias:
        m = _CREAR.match(s.texto)
        if m:
            que, nombre = m.group(1).upper(), _sin_esquema(m.group(2))
            if que == "TABLE":
                tablas.setdefault(nombre, 0)
            elif que == "VIEW":
                vistas.append(nombre)
            elif que == "TRIGGER":
                disparadores.append(nombre)
            else:
                rutinas.append(nombre)
            continue
        cabeza = s.texto.lstrip()[:12].upper()
        if cabeza.startswith("INSERT") or cabeza.startswith("REPLACE"):
            fichas = list(dbsql._fichas(s.texto, barra=motor == "mysql"))
            nombre, _ = dbsql._nombre(fichas, next((i + 1 for i, f in enumerate(fichas)
                                                   if f.tipo == "palabra" and f.valor.upper() == "INTO"), 1))
            nombre = _sin_esquema(nombre)
            tablas[nombre] = tablas.get(nombre, 0) + _filas_de_insert(fichas)
    return {"motor": motor, "tablas": tablas, "vistas": vistas, "rutinas": rutinas, "disparadores": disparadores,
            "sentencias": len(sentencias), "tamano": copia.stat().st_size}


# ── hacer la copia ──────────────────────────────────────────────────────────
def _sin_definer(texto: str) -> str:
    """Sin «DEFINER=`root`@`localhost`»: así se restaura con otro usuario (como `mysqldump --skip-definer`)."""
    return re.sub(r"\s+DEFINER\s*=\s*(?:`[^`]*`|'[^']*'|[^\s@]+)(?:@(?:`[^`]*`|'[^']*'|\S+))?", "", texto, count=1)


def _ordenar_por_dependencias(nombres: list[str], depende) -> list[str]:
    """Primero lo que otros necesitan (tablas madre, vistas usadas por otras vistas)."""
    hechos, salida, visitando = set(), [], set()

    def visitar(n):
        if n in hechos or n in visitando:
            return
        visitando.add(n)
        for otra in depende(n):
            if otra in nombres and otra != n:
                visitar(otra)
        visitando.discard(n)
        hechos.add(n)
        salida.append(n)
    for n in nombres:
        visitar(n)
    return salida


class _Escritor:
    """Escribe el volcado a un `.tmp` y lo cambia de nombre al final: una copia a medias
    nunca se confunde con una buena."""

    def __init__(self, destino: Path):
        self.destino = destino
        destino.parent.mkdir(parents=True, exist_ok=True)
        self.temporal = destino.with_name(destino.name + ".tmp")
        self.f = open(self.temporal, "w", encoding="utf-8", newline="\n")

    def __call__(self, texto: str = "") -> None:
        self.f.write(texto + "\n")

    def terminar(self) -> None:
        self.f.close()
        os.replace(self.temporal, self.destino)

    def tirar(self) -> None:
        self.f.close()
        try:
            self.temporal.unlink()
        except OSError:
            pass


def _volcar_mysql(motor, escribir, esquema, avance, cancelado) -> dict:
    con = motor._con
    q = motor.dialecto.comillas
    base = motor._consulta("SELECT DATABASE()")[0][0]
    tablas = [t for t in esquema.tablas if t.tipo == "tabla"]
    vistas = [t for t in esquema.tablas if t.tipo == "vista"]
    ficha = {"tablas": {}, "vistas": [], "rutinas": [], "disparadores": [], "eventos": []}
    escribir("SET NAMES utf8mb4;")
    escribir("SET @CHIMERA_FK = @@FOREIGN_KEY_CHECKS, FOREIGN_KEY_CHECKS = 0;")
    escribir("SET @CHIMERA_MODO = @@SQL_MODE, SQL_MODE = 'NO_AUTO_VALUE_ON_ZERO';")
    escribir("SET @CHIMERA_ZONA = @@TIME_ZONE, TIME_ZONE = '+00:00';")
    with con.cursor() as c:
        c.execute("SET SESSION TIME_ZONE = '+00:00'")
        # Todas las tablas como estaban en el mismo instante (InnoDB), sin bloquear a nadie.
        c.execute("SET SESSION TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        c.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT")
    try:
        for n, t in enumerate(tablas, 1):
            if cancelado():
                raise ErrorDeBase("Cancelada.", cancelada=True)
            avance(n - 1, len(tablas), t.nombre)
            crear = motor._consulta(f"SHOW CREATE TABLE {q(t.nombre)}")[0][1]
            escribir(f"\n-- Tabla {t.nombre}")
            escribir(f"DROP TABLE IF EXISTS {q(t.nombre)};")
            escribir(crear + ";")
            columnas = [c.nombre for c in t.columnas if not c.generada]
            cabeza = f"INSERT INTO {q(t.nombre)} ({', '.join(q(c) for c in columnas)}) VALUES"
            filas, lote, tam = 0, [], 0
            cursor = motor._cursor_flujo()
            try:
                cursor.execute(f"SELECT {', '.join(q(c) for c in columnas)} FROM {q(t.nombre)}")
                for fila in cursor:
                    texto = "(" + ",".join(con.escape(v) for v in fila) + ")"
                    lote.append(texto)
                    tam += len(texto)
                    filas += 1
                    if len(lote) >= LOTE or tam >= LOTE_BYTES:
                        escribir(cabeza + "\n" + ",\n".join(lote) + ";")
                        lote, tam = [], 0
                        if cancelado():
                            raise ErrorDeBase("Cancelada.", cancelada=True)
            finally:
                cursor.close()
            if lote:
                escribir(cabeza + "\n" + ",\n".join(lote) + ";")
            ficha["tablas"][t.nombre] = filas
            for (nombre,) in motor._consulta("SELECT TRIGGER_NAME FROM information_schema.TRIGGERS "
                                             "WHERE EVENT_OBJECT_SCHEMA = DATABASE() AND EVENT_OBJECT_TABLE = %s "
                                             "ORDER BY ACTION_ORDER", (t.nombre,)):
                cuerpo = motor._consulta(f"SHOW CREATE TRIGGER {q(nombre)}")[0][2]
                escribir("DELIMITER ;;")
                escribir(_sin_definer(cuerpo) + ";;")
                escribir("DELIMITER ;")
                ficha["disparadores"].append(nombre)
        definiciones = {v.nombre: _sin_definer(motor._consulta(f"SHOW CREATE VIEW {q(v.nombre)}")[0][1])
                        for v in vistas}
        orden = _ordenar_por_dependencias(list(definiciones), lambda n: [
            o for o in definiciones if re.search(rf"`{re.escape(o)}`", definiciones[n].split(" AS ", 1)[-1])])
        for nombre in orden:
            escribir(f"\n-- Vista {nombre}")
            escribir(f"DROP VIEW IF EXISTS {q(nombre)};")
            escribir(definiciones[nombre] + ";")
            ficha["vistas"].append(nombre)
        for nombre, tipo in motor._consulta("SELECT ROUTINE_NAME, ROUTINE_TYPE FROM information_schema.ROUTINES "
                                            "WHERE ROUTINE_SCHEMA = DATABASE() ORDER BY ROUTINE_TYPE, ROUTINE_NAME"):
            cuerpo = motor._consulta(f"SHOW CREATE {tipo} {q(nombre)}")[0][2]
            if not cuerpo:
                raise ErrorDeBase(f"El usuario no puede leer el cuerpo de «{nombre}» (hace falta permiso sobre "
                                  f"mysql.proc o SHOW_ROUTINE): la copia saldría incompleta.")
            escribir(f"\n-- {'Procedimiento' if tipo == 'PROCEDURE' else 'Función'} {nombre}")
            escribir(f"DROP {tipo} IF EXISTS {q(nombre)};")
            escribir("DELIMITER ;;")
            escribir(_sin_definer(cuerpo) + ";;")
            escribir("DELIMITER ;")
            ficha["rutinas"].append(nombre)
        try:
            eventos = motor._consulta("SELECT EVENT_NAME FROM information_schema.EVENTS WHERE EVENT_SCHEMA = DATABASE()")
        except Exception:
            eventos = []
        for (nombre,) in eventos:
            cuerpo = motor._consulta(f"SHOW CREATE EVENT {q(nombre)}")[0][3]
            escribir(f"\n-- Evento {nombre}")
            escribir(f"DROP EVENT IF EXISTS {q(nombre)};")
            escribir("DELIMITER ;;")
            escribir(_sin_definer(cuerpo) + ";;")
            escribir("DELIMITER ;")
            ficha["eventos"].append(nombre)
    finally:
        with con.cursor() as c:
            c.execute("COMMIT")
    escribir("\nSET FOREIGN_KEY_CHECKS = @CHIMERA_FK, SQL_MODE = @CHIMERA_MODO, TIME_ZONE = @CHIMERA_ZONA;")
    ficha["base"] = base
    return ficha


def herramienta(nombre: str) -> str:
    """`pg_dump` en el PATH o en una instalación normal de PostgreSQL (la más nueva)."""
    ruta = shutil.which(nombre)
    if ruta:
        return ruta
    candidatos = glob.glob(rf"C:\Program Files\PostgreSQL\*\bin\{nombre}.exe")
    candidatos.sort(key=lambda p: [int(x) if x.isdigit() else 0 for x in re.split(r"[\\/.]", p)], reverse=True)
    return candidatos[0] if candidatos else ""


def _literal_pg(con, valor) -> str:
    from psycopg import sql as pgsql
    from psycopg.types.json import Jsonb
    if isinstance(valor, dict) or (isinstance(valor, list) and valor and isinstance(valor[0], dict)):
        valor = Jsonb(valor)
    try:
        return pgsql.Literal(valor).as_string(con)
    except Exception:
        return dbsql.literal(str(valor))


def _volcar_postgres(motor, escribir, esquema, avance, cancelado) -> dict:
    """Sin pg_dump: tablas (con sus secuencias e índices), datos y vistas, desde el catálogo."""
    con = motor._con
    d = motor.dialecto
    tablas = [t for t in esquema.tablas if t.tipo == "tabla"]
    por_nombre = {t.nombre: t for t in tablas}
    orden = _ordenar_por_dependencias([t.nombre for t in tablas],
                                      lambda n: [fk.tabla for fk in por_nombre[n].claves_foraneas])
    ficha = {"tablas": {}, "vistas": [], "rutinas": [], "disparadores": [], "eventos": []}
    escribir("SET client_encoding = 'UTF8';")
    escribir("SET standard_conforming_strings = on;")
    con.execute("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
    try:
        secuencias = []
        for n, nombre in enumerate(orden, 1):
            if cancelado():
                raise ErrorDeBase("Cancelada.", cancelada=True)
            t = por_nombre[nombre]
            avance(n - 1, len(orden), t.nombre)
            crear = motor._reconstruir(t)
            escribir(f"\n-- Tabla {t.nombre}")
            for sec in re.findall(r"nextval\('([^']+)'(?:::regclass)?\)", crear):
                escribir(f"CREATE SEQUENCE IF NOT EXISTS {sec};")
                columna = next((c.nombre for c in t.columnas if c.defecto and sec in c.defecto), None)
                if columna:
                    secuencias.append((sec, t.nombre_sql, d.comillas(columna)))
            escribir(f"DROP TABLE IF EXISTS {t.nombre_sql} CASCADE;")
            escribir(crear)
            columnas = [c.nombre for c in t.columnas if not c.generada]
            cabeza = f"INSERT INTO {t.nombre_sql} ({', '.join(d.comillas(c) for c in columnas)}) VALUES"
            filas, lote, tam = 0, [], 0
            cursor = motor._cursor_flujo()
            try:
                cursor.execute(f"SELECT {', '.join(d.comillas(c) for c in columnas)} FROM {t.nombre_sql}")
                for fila in cursor:
                    texto = "(" + ",".join(_literal_pg(con, v) for v in fila) + ")"
                    lote.append(texto)
                    tam += len(texto)
                    filas += 1
                    if len(lote) >= LOTE or tam >= LOTE_BYTES:
                        escribir(cabeza + "\n" + ",\n".join(lote) + ";")
                        lote, tam = [], 0
            finally:
                cursor.close()
            if lote:
                escribir(cabeza + "\n" + ",\n".join(lote) + ";")
            for ind in t.indices:
                if not ind.origen:
                    escribir(f"CREATE {'UNIQUE ' if ind.unico else ''}INDEX IF NOT EXISTS {d.comillas(ind.nombre)} "
                             f"ON {t.nombre_sql} ({', '.join(d.comillas(c) for c in ind.columnas)});")
            ficha["tablas"][t.nombre] = filas
        for sec, tabla, columna in secuencias:
            escribir(f"SELECT setval('{sec}', COALESCE((SELECT MAX({columna}) FROM {tabla}), 0) + 1, false);")
        for v in (t for t in esquema.tablas if t.tipo == "vista"):
            cuerpo = motor._consulta("SELECT pg_get_viewdef(%s::regclass, true)", (v.nombre_sql,))[0][0]
            escribir(f"\n-- Vista {v.nombre}")
            escribir(f"CREATE OR REPLACE VIEW {v.nombre_sql} AS\n{cuerpo.rstrip().rstrip(';')};")
            ficha["vistas"].append(v.nombre)
    finally:
        con.execute("COMMIT")
    return ficha


def _pg_dump(motor, destino: Path) -> bool:
    """Con pg_dump si está instalado: la copia completa de verdad (secuencias, funciones, permisos…)."""
    programa = herramienta("pg_dump")
    if not programa:
        return False
    p = motor.perfil
    entorno = dict(os.environ, PGPASSWORD=motor._clave or "", PGCONNECT_TIMEOUT="10",
                   PGSSLMODE={"exigir": "require", "no": "disable"}.get(p.get("ssl"), "prefer"))
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporal = destino.with_name(destino.name + ".tmp")
    orden = [programa, "--host", p.get("host") or "localhost", "--port", str(p.get("puerto") or 5432),
             "--username", p.get("usuario") or "postgres", "--dbname", p.get("base") or "postgres",
             "--no-owner", "--no-privileges", "--clean", "--if-exists", "--inserts", f"--rows-per-insert={LOTE}",
             "--encoding", "UTF8", "--file", str(temporal)]
    hecho = subprocess.run(orden, env=entorno, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if hecho.returncode != 0:
        try:
            temporal.unlink()
        except OSError:
            pass
        return False        # p. ej. pg_dump más viejo que el servidor: se hace la copia propia
    os.replace(temporal, destino)
    return True


def volcar(motor, destino: str | Path, esquema=None, avance=None, cancelado=None, origen: str = "manual") -> dict:
    """Hace la copia en `destino` (en el hilo de la base) y guarda su ficha al lado."""
    destino = Path(destino)
    avance = avance or (lambda *_: None)
    cancelado = cancelado or (lambda: False)
    reloj = time.perf_counter()
    if motor.nombre == "sqlite":
        motor.copia(str(destino))
        tablas, vistas, _ = _contar_sqlite(str(destino))
        datos = {"tablas": tablas, "vistas": vistas, "rutinas": [], "disparadores": [], "eventos": [],
                 "base": Path(motor.ruta).name}
    else:
        esquema = esquema or motor.esquema()
        if motor.nombre == "postgres" and _pg_dump(motor, destino):
            datos = analizar(destino)
            datos["herramienta"] = "pg_dump"
        else:
            escritor = _Escritor(destino)
            try:
                escritor(f"-- Copia de Chimera DB · {motor.perfil.get('base') or ''} · "
                         f"{datetime.now():%Y-%m-%d %H:%M:%S} · {motor.version()}")
                escritor("-- Se restaura en cualquier base vacía o en la misma (borra y rehace cada tabla).")
                hacer = _volcar_mysql if motor.nombre == "mysql" else _volcar_postgres
                datos = hacer(motor, escritor, esquema, avance, cancelado)
            except BaseException:
                escritor.tirar()
                raise
            escritor.terminar()
    datos.update({"motor": motor.nombre, "hora": time.time(), "origen": origen,
                  "segundos": round(time.perf_counter() - reloj, 2), "ruta": getattr(motor, "ruta", "")})
    guardar_ficha(destino, datos)
    datos["tamano"] = destino.stat().st_size
    return datos


# ── restaurar ───────────────────────────────────────────────────────────────
def restaurar(motor, copia: str | Path, avance=None, cancelado=None) -> dict:
    """Ejecuta la copia en la base de `motor`, sentencia a sentencia; se para en el primer
    error y dice cuál fue. SQLite: la copia entera sustituye a la base (API de copia)."""
    copia = Path(copia)
    avance = avance or (lambda *_: None)
    cancelado = cancelado or (lambda: False)
    reloj = time.perf_counter()
    if motor.nombre == "sqlite":
        if not _es_sqlite(copia):
            raise ErrorDeBase("Esa copia no es de SQLite.")
        origen = sqlite3.connect(f"file:{copia.as_posix()}?mode=ro", uri=True)
        try:
            origen.backup(motor._con)
        except sqlite3.Error as e:
            raise ErrorDeBase(f"No se pudo restaurar: {e}") from None
        finally:
            origen.close()
        return {"sentencias": 0, "segundos": round(time.perf_counter() - reloj, 2)}
    if _es_sqlite(copia):
        raise ErrorDeBase("Esa copia es de SQLite: se restaura en una base SQLite.")
    sentencias = dbsql.dividir(_texto_ejecutable(copia.read_text(encoding="utf-8", errors="replace")),
                               barra=motor.nombre == "mysql")
    for i, s in enumerate(sentencias):
        if cancelado():
            raise ErrorDeBase(f"Cancelada en la sentencia {i + 1} de {len(sentencias)}.", cancelada=True)
        try:
            r = motor.ejecutar(s.texto, 1)
            if r.cursor:
                motor.soltar(r.cursor)
        except ErrorDeBase as e:
            corta = " ".join(s.texto.split())[:160]
            raise ErrorDeBase(f"Falló la sentencia {i + 1} de {len(sentencias)}: {e.mensaje}\n{corta}",
                              cancelada=e.cancelada) from None
        if i % 25 == 0:
            avance(i, len(sentencias), "")
    return {"sentencias": len(sentencias), "segundos": round(time.perf_counter() - reloj, 2)}


def comparar_conteos(esperado: dict, hallado: dict) -> list[str]:
    """Lo que no cuadra entre la ficha de la copia y lo restaurado (vacío = todo bien)."""
    fallos = []
    hallado_bajo = {k.lower(): v for k, v in hallado.items()}
    for tabla, filas in esperado.items():
        hay = hallado_bajo.get(tabla.lower())
        if hay is None:
            fallos.append(f"Falta la tabla «{tabla}».")
        elif hay != filas:
            fallos.append(f"«{tabla}»: {hay} filas restauradas de {filas}.")
    return fallos


def probar_sqlite(copia: str | Path) -> dict:
    """Abre una copia temporal de la copia (la original no se toca) y la revisa entera."""
    copia = Path(copia)
    datos = ficha(copia)
    temporal = Path(registry.HOME) / "copias_db" / f"prueba-{uuid.uuid4().hex[:8]}.db"
    temporal.parent.mkdir(parents=True, exist_ok=True)
    reloj = time.perf_counter()
    try:
        shutil.copyfile(copia, temporal)
        tablas, vistas, integridad = _contar_sqlite(str(temporal))
    except (OSError, sqlite3.Error) as e:
        return {"ok": False, "hora": time.time(), "mensaje": f"No se pudo abrir: {e}", "tablas": 0, "filas": 0}
    finally:
        try:
            temporal.unlink()
        except OSError:
            pass
    fallos = comparar_conteos(datos.get("tablas", {}), tablas)
    if integridad != "ok":
        fallos.insert(0, f"La base está dañada: {integridad}")
    return _resultado_prueba(fallos, tablas, time.perf_counter() - reloj)


def _resultado_prueba(fallos: list[str], tablas: dict, segundos: float) -> dict:
    filas = sum(tablas.values())
    mensaje = (f"Bien: {len(tablas)} {'tabla' if len(tablas) == 1 else 'tablas'} y {filas} "
               f"{'fila' if filas == 1 else 'filas'}, como en la copia." if not fallos
               else " ".join(fallos[:6]) + (f" (y {len(fallos) - 6} más)" if len(fallos) > 6 else ""))
    return {"ok": not fallos, "hora": time.time(), "mensaje": mensaje, "tablas": len(tablas), "filas": filas,
            "segundos": round(segundos, 2)}


def probar_servidor(admin, copia: str | Path, abrir_en, avance=None) -> dict:
    """Crea `chimera_prueba_…` con `admin`, restaura ahí con el motor que da `abrir_en(base)`,
    cuenta y la borra pase lo que pase."""
    copia = Path(copia)
    datos = ficha(copia)
    nombre = f"chimera_prueba_{uuid.uuid4().hex[:8]}"
    q = admin.dialecto.comillas
    reloj = time.perf_counter()
    try:
        admin.ejecutar(f"CREATE DATABASE {q(nombre)}", 1)
    except ErrorDeBase as e:
        return {"ok": False, "hora": time.time(), "tablas": 0, "filas": 0,
                "mensaje": f"No se pudo crear la base de prueba (hace falta permiso para crear bases): {e.mensaje}"}
    otro = None
    try:
        otro = abrir_en(nombre)
        otro.conectar()
        restaurar(otro, copia, avance)
        hallado = {}
        for t in otro.esquema().tablas:
            if t.tipo == "tabla":
                hallado[t.nombre] = otro.contar(t.nombre)
        fallos = comparar_conteos(datos.get("tablas", {}), hallado)
        faltan = [v for v in datos.get("vistas", []) if not otro.esquema().tabla(v)]
        fallos += [f"Falta la vista «{v}»." for v in faltan]
        return _resultado_prueba(fallos, hallado, time.perf_counter() - reloj)
    except ErrorDeBase as e:
        return {"ok": False, "hora": time.time(), "tablas": 0, "filas": 0, "mensaje": e.mensaje}
    finally:
        if otro is not None:
            otro.cerrar()
        try:
            admin.ejecutar(f"DROP DATABASE IF EXISTS {q(nombre)}", 1)
        except ErrorDeBase:
            pass


# ── copias programadas ──────────────────────────────────────────────────────
#: Cada cuánto se ofrece (horas).
CADA = (1, 6, 12, 24, 168)


def _archivo_programas() -> Path:
    return registry.HOME / "db_copias_programadas.json"


def programas() -> dict[str, dict]:
    """Ruta de la base → {nombre, id, cada, guardar, probar, carpeta, ultima, ok, mensaje}."""
    try:
        datos = json.loads(registry._con_reintentos(lambda: _archivo_programas().read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in datos.items() if isinstance(v, dict)} if isinstance(datos, dict) else {}


def _escribir_programas(todos: dict) -> None:
    ruta = _archivo_programas()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_suffix(".json.tmp")
    temporal.write_text(json.dumps(todos, ensure_ascii=False, indent=1), encoding="utf-8")
    registry._con_reintentos(lambda: os.replace(temporal, ruta))


def programar(ruta: str, datos: dict) -> dict:
    todos = programas()
    viejo = todos.get(ruta, {})
    nuevo = {"nombre": str(datos.get("nombre") or viejo.get("nombre") or _nombre(ruta)),
             "id": str(datos.get("id") or viejo.get("id") or ""),
             "cada": int(datos.get("cada") or viejo.get("cada") or 24),
             "guardar": max(1, min(int(datos.get("guardar") or viejo.get("guardar") or 7), 365)),
             "probar": bool(datos.get("probar", viejo.get("probar", True))),
             "carpeta": str(datos.get("carpeta", viejo.get("carpeta", "")) or ""),
             "ultima": float(viejo.get("ultima", 0)), "ok": viejo.get("ok"), "mensaje": viejo.get("mensaje", "")}
    todos[ruta] = nuevo
    _escribir_programas(todos)
    return nuevo


def desprogramar(ruta: str) -> None:
    todos = programas()
    if todos.pop(ruta, None) is not None:
        _escribir_programas(todos)


def tocan(ahora: float | None = None) -> list[str]:
    """Las bases a las que ya les toca copia."""
    ahora = time.time() if ahora is None else ahora
    return [r for r, p in programas().items() if ahora - float(p.get("ultima", 0)) >= int(p.get("cada", 24)) * 3600]


def anotar_programa(ruta: str, ok: bool, mensaje: str, ahora: float | None = None) -> None:
    todos = programas()
    if ruta in todos:
        todos[ruta].update({"ultima": time.time() if ahora is None else ahora, "ok": ok, "mensaje": mensaje})
        _escribir_programas(todos)
