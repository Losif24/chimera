"""
registry.py — el registro de proyectos.

Un índice por proyecto, no uno global.  Mezclarlos en una sola base sería
mezclar dos vocabularios: la misma clase `Config` existe en tres proyectos y no
son la misma, y las convenciones de uno contaminarían las estadísticas del otro.

El registro es un JSON a mano, legible y editable: si mueves un proyecto de
carpeta, abres el archivo y cambias la ruta.  Una base de datos para guardar
cuatro rutas sería una ceremonia sin motivo.

Lo que sí se ha corregido es la escritura: antes se sobrescribía el archivo
directamente, así que un fallo a mitad —o dos ventanas guardando a la vez—
dejaba el registro truncado y el programa sin saber qué proyectos existen.
Ahora se escribe al lado y se cambia el nombre de golpe, que en un sistema de
archivos es una operación atómica.
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from ..scan.scanner import kind_of
from ..scan.walker import SKIP_DIRS

def _data_home() -> Path:
    """Dónde viven el registro, los índices y las preferencias.

    En `%APPDATA%\\Chimera`, no junto al programa: el .exe vive en
    `dist\\Chimera`, y `build.bat` (PyInstaller) borra esa carpeta entera en
    cada compilación, llevándose los proyectos, la última sesión de CODE y los
    colores. Es la misma para el .exe y para `python chimera.py`.
    `CHIMERA_HOME` la cambia (pruebas, o tener dos instalaciones aparte).
    """
    override = os.environ.get("CHIMERA_HOME")
    if override:
        return Path(override)
    appdata = os.environ.get("APPDATA")
    return Path(appdata) / "Chimera" if appdata else Path.home() / ".chimera"


HOME = _data_home()
STORE = HOME / "proyectos"
REGISTRY_FILE = HOME / "proyectos.json"

#: Dónde se guardaba todo antes: junto al .exe (y la carpeta del código, dos
#: niveles por encima de `dist\Chimera`) o junto al código en desarrollo.
if getattr(sys, "frozen", False):
    _EXE_DIR = Path(sys.executable).resolve().parent
    LEGACY_HOMES = (_EXE_DIR, _EXE_DIR.parent.parent)
else:
    LEGACY_HOMES = (Path(__file__).resolve().parents[2],)

#: Lo que se trae de la ubicación antigua si en la nueva todavía no está.
_LEGACY_ITEMS = ("proyectos.json", "proyectos", "editor_theme.json",
                 "launcher_prefs.json", "terminal_commands.json",
                 "theme_presets.json")
_MIGRATED_MARK = ".migrado"


def migrate_legacy_home() -> None:
    """Copia UNA vez los datos de la ubicación antigua a `HOME`.

    Copia, no mueve: lo de antes se queda donde estaba. Cada pieza sólo se trae
    si en `HOME` no existe, y la marca evita volver a mirar en cada arranque
    (y resucitar algo que el usuario borrase a propósito)."""
    if os.environ.get("CHIMERA_HOME") or (HOME / _MIGRATED_MARK).exists():
        return
    import shutil
    try:
        HOME.mkdir(parents=True, exist_ok=True)
        for item in _LEGACY_ITEMS:
            target = HOME / item
            if target.exists():
                continue
            source = next((base / item for base in LEGACY_HOMES
                           if (base / item).exists()), None)
            if source is None:
                continue
            if source.is_dir():
                shutil.copytree(source, target)
            else:
                shutil.copy2(source, target)
        (HOME / _MIGRATED_MARK).write_text(
            "Datos copiados desde: " + ", ".join(map(str, LEGACY_HOMES)) + "\n",
            encoding="utf-8")
    except OSError:
        pass   # sin la copia se arranca igual, con el registro vacío


@dataclass
class Project:
    """Un proyecto conocido: dónde vive su código y dónde su índice."""

    name: str
    root: str
    db: str
    indexed: float = 0.0
    files: int = 0
    #: Cuántas rutas vio el recorrido al indexar.  NO es `files`: ese cuenta
    #: sólo el código fuente, y el recorrido devuelve además los archivos de
    #: construcción (`.bat`, `CMakeLists`…).  Se guarda porque `deep_stale()`
    #: compara la cuenta de hoy con la de entonces, y compararla contra
    #: `files` daba siempre distinto: el proyecto salía «cambiado» a cada
    #: vuelta y se reindexaba solo cada quince segundos, para siempre.
    scanned: int = 0
    lines: int = 0
    languages: list[str] = field(default_factory=list)

    @property
    def db_path(self) -> Path:
        path = Path(self.db)
        return path if path.is_absolute() else HOME / path

    @property
    def root_path(self) -> Path:
        return Path(self.root)

    @property
    def when(self) -> str:
        if not self.indexed:
            return "sin indexar"
        return time.strftime("%d/%m/%Y %H:%M", time.localtime(self.indexed))

    @property
    def indexed_ok(self) -> bool:
        return self.db_path.exists()

    @property
    def root_ok(self) -> bool:
        return self.root_path.is_dir()

    @property
    def stale(self) -> bool:
        """Si el código se ha tocado después del último indexado.

        Mirar el árbol entero costaría recorrerlo, así que sólo se mira lo que
        cuelga directamente de la raíz: es una pista, no una certeza, y por eso
        el aviso dice «puede que» y no «está». Lo que el propio guardado del
        índice escribe ahí —«proyectos.json», la carpeta «proyectos»— no cuenta:
        si contara, un proyecto que se indexa a sí mismo (chimera) saldría
        «tocado» nada más terminar de guardar, siempre, sin que nadie hubiera
        tocado nada.
        """
        if not self.indexed or not self.root_ok:
            return False
        ignore_dirs = SKIP_DIRS | {STORE.name}
        try:
            newest = 0.0
            for entry in os.scandir(self.root_path):
                if entry.name == REGISTRY_FILE.name:
                    continue
                if entry.is_dir():
                    if entry.name in ignore_dirs:
                        continue
                elif kind_of(Path(entry.path)) is None:
                    continue
                newest = max(newest, entry.stat().st_mtime)
            return newest > self.indexed
        except OSError:
            return False

    def deep_stale(self) -> bool:
        """Como `stale`, pero de verdad: recorre el árbol entero en vez de
        mirar sólo lo que cuelga de la raíz.

        `stale` es una pista para una lista que se repinta a cada rato, y por
        eso mira poco.  Esto es para el reindexado automático, que sólo lo
        pregunta cada pocos segundos y desde un hilo aparte: puede permitirse
        el recorrido completo —sólo `stat()`, nunca abrir un archivo— y así
        sí se entera de un cambio dos carpetas más abajo, que es donde de
        verdad vive el código.
        """
        if not self.indexed or not self.root_ok:
            return False
        if self.escaner_viejo():
            return True
        from ..scan.walker import walk
        try:
            paths = walk(self.root_path)
        except OSError:
            return False
        # Con la misma cuenta de entonces (`scanned`), no con `files`: ver
        # el porqué en el campo.  Un registro escrito antes de que ese campo
        # existiera vale 0 y entonces esta pregunta se salta —el mtime sola
        # ya detecta lo que se edita, y el primer reindexado de verdad deja
        # el número puesto.
        if self.scanned and len(paths) != self.scanned:
            return True
        try:
            newest = max((p.stat().st_mtime for p in paths), default=0.0)
        except OSError:
            return False
        return newest > self.indexed


    def escaner_viejo(self) -> bool:
        """Si el índice lo escribió otro escáner (una versión anterior): sus veredictos ya no son los de hoy."""
        from .cache import signature
        try:
            con = sqlite3.connect(f"file:{self.db_path}?mode=ro", uri=True)
            try:
                fila = con.execute("SELECT value FROM meta WHERE key = 'scanner_signature'").fetchone()
            finally:
                con.close()
        except sqlite3.Error:
            return False
        return fila is None or fila[0] != signature()


def slug(root: Path) -> str:
    """Nombre por defecto: el de la carpeta, limpio para un nombre de archivo."""
    clean = "".join(c if (c.isalnum() or c in "-_") else "_" for c in root.name)
    return clean.strip("_") or "proyecto"


def _con_reintentos(accion):
    """En Windows, leer el registro mientras otro lo reemplaza (el launcher y
    ANÁLISIS, o un hilo) da «Acceso denegado» un instante. Se reintenta: leerlo
    como vacío y guardarlo después borraría la biblioteca entera."""
    for intento in range(40):
        try:
            return accion()
        except PermissionError:
            if intento == 39:
                raise
            time.sleep(0.025)


def _load() -> dict[str, dict]:
    if not REGISTRY_FILE.exists():
        return {}
    try:
        data = json.loads(_con_reintentos(lambda: REGISTRY_FILE.read_text(encoding="utf-8")))
    except FileNotFoundError:
        return {}
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _save(data: dict[str, dict]) -> None:
    """Escribe al lado y renombra: o está el registro entero o está el viejo."""
    REGISTRY_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = REGISTRY_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False),
                   encoding="utf-8")
    _con_reintentos(lambda: os.replace(tmp, REGISTRY_FILE))


def _project(raw: dict) -> Project:
    """Tolera registros de versiones anteriores, que no tenían todos los campos."""
    known = {f for f in Project.__dataclass_fields__}
    return Project(**{k: v for k, v in raw.items() if k in known})


def all_projects() -> list[Project]:
    """Los proyectos conocidos, el último indexado primero."""
    return sorted((_project(v) for v in _load().values()),
                  key=lambda p: -p.indexed)


def get(name: str) -> Project | None:
    raw = _load().get(name)
    return _project(raw) if raw else None


def last() -> Project | None:
    projects = all_projects()
    return projects[0] if projects else None


def register(root: Path, name: str | None, *, files: int, lines: int,
             languages: list[str], scanned: int = 0) -> Project:
    STORE.mkdir(parents=True, exist_ok=True)
    name = name or slug(root)
    project = Project(
        name=name, root=str(root),
        db=f"proyectos/{name}.db",
        indexed=time.time(), files=files, scanned=scanned, lines=lines,
        languages=languages)
    data = _load()
    data[name] = asdict(project)
    _save(data)
    return project


def forget(name: str) -> bool:
    data = _load()
    if name not in data:
        return False
    project = _project(data.pop(name))
    _save(data)
    try:
        project.db_path.unlink(missing_ok=True)
    except OSError:
        pass
    return True


def rename(old: str, new: str, root: Path | None = None) -> Project | None:
    """Cambia el nombre de un proyecto y, con `root`, también su carpeta (ya
    renombrada en disco). El índice se queda donde está (el campo `db` lo sigue
    apuntando): con ANÁLISIS abierto el archivo está en uso y moverlo fallaría."""
    new = new.strip()
    data = _load()
    if old not in data or not new:
        return None
    if new != old and any(k.lower() == new.lower() for k in data if k != old):
        raise ValueError(f"Ya hay un proyecto llamado «{new}».")
    raw = data.pop(old)
    raw["name"] = new
    if root is not None:
        raw["root"] = str(Path(root).resolve())
    data[new] = raw
    _save(data)
    project = _project(raw)
    if root is not None:
        _fijar_raiz_indice(project.db_path, project.root)
    return project


def relocate(name: str, root: Path) -> Project | None:
    """La carpeta del proyecto se movió: se apunta a la nueva."""
    data = _load()
    if name not in data or not Path(root).is_dir():
        return None
    data[name]["root"] = str(Path(root).resolve())
    _save(data)
    project = _project(data[name])
    _fijar_raiz_indice(project.db_path, project.root)
    return project


def _fijar_raiz_indice(db: Path, root: str) -> None:
    """La raíz guardada dentro del índice, al día. Si no, CODE y ANÁLISIS
    seguían buscando los archivos en la carpeta vieja hasta reindexar."""
    import sqlite3
    if not Path(db).exists():
        return
    try:
        con = sqlite3.connect(str(db), timeout=2)
        try:
            with con:
                con.execute("UPDATE meta SET value = ? WHERE key = 'root'", (str(root),))
        finally:
            con.close()
    except sqlite3.Error:
        pass            # la sesión usa la del registro de todos modos (ver `Session.open`)


def buscar_carpeta_movida(project: Project, limite: int = 400) -> Path | None:
    """La carpeta de un proyecto que ya no está donde se indexó, si se renombró
    en el Explorador: la hermana que tiene sus archivos. `None` si no hay una
    clara (ninguna, o dos copias iguales: ahí no se adivina)."""
    import sqlite3
    raiz = project.root_path
    if raiz.is_dir() or not project.indexed_ok or not raiz.parent.is_dir():
        return None
    try:
        con = sqlite3.connect(f"file:{project.db_path.as_posix()}?mode=ro", uri=True, timeout=2)
        try:
            filas = con.execute("SELECT path FROM files ORDER BY path").fetchall()
        finally:
            con.close()
    except sqlite3.Error:
        return None
    rutas = [f[0] for f in filas]
    if len(rutas) < 3:
        return None
    paso = max(1, len(rutas) // 40)
    muestra = rutas[::paso][:40]
    ocupadas = {os.path.normcase(p.root) for p in all_projects() if p.name != project.name}
    puntos: list[tuple[float, Path]] = []
    try:
        entradas = sorted(os.scandir(raiz.parent), key=lambda e: e.name)[:limite]
    except OSError:
        return None
    for entrada in entradas:
        try:
            if not entrada.is_dir() or entrada.name.startswith(".") \
                    or os.path.normcase(entrada.path) in ocupadas:
                continue
        except OSError:
            continue
        hay = sum(os.path.isfile(os.path.join(entrada.path, rel)) for rel in muestra)
        puntos.append((hay / len(muestra), Path(entrada.path)))
    puntos.sort(key=lambda p: -p[0])
    if not puntos or puntos[0][0] < 0.8 or (len(puntos) > 1 and puntos[1][0] >= 0.8):
        return None
    return puntos[0][1]


def find(name: str) -> Project | None:
    """Por nombre, sin distinguir mayúsculas."""
    exacto = get(name)
    if exacto is not None:
        return exacto
    return next((p for p in all_projects() if p.name.lower() == (name or "").lower()), None)


def project_for_path(path: Path) -> tuple[Project, str] | None:
    """El proyecto que contiene `path` (el más profundo) y la ruta relativa."""
    try:
        destino = Path(path).resolve()
    except OSError:
        return None
    mejor = None
    for project in all_projects():
        try:
            raiz = project.root_path.resolve()
            relativa = destino.relative_to(raiz)
        except (OSError, ValueError):
            continue
        if mejor is None or len(str(raiz)) > len(str(mejor[0].root_path)):
            mejor = (project, relativa.as_posix() if str(relativa) != "." else "")
    return mejor


def db_path_for(name: str) -> Path:
    return STORE / f"{name}.db"
