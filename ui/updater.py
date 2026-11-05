"""
updater.py — buscar, bajar e instalar versiones desde GitHub, también las anteriores.

Las versiones viven en un repositorio público aparte (`RELEASES_REPO`), que
sólo guarda los instaladores: el código sigue privado. Cada release lleva un
`ChimeraSetup-X.Y.Z.exe` (con R) y, desde Chimera R, un
`ChimeraUpdate-X.Y.Z_R-<runtime>.exe` sin R: si el R instalado es ese, se baja
el ligero. Si GitHub publica su huella (`digest`), la descarga se comprueba
contra ella antes de ejecutar nada.

Si una actualización sale mal se puede volver a una versión anterior
(`downloadVersion`). La que se deja atrás queda «omitida» (`ignoredVersion`):
se sigue viendo, pero no se descarga ni se ofrece sola hasta que se pida.

Todo va por `QNetworkAccessManager`, sin hilos: la ventana no se congela y las
señales llegan ya al hilo de QML. Con `CHIMERA_SIN_RED` no sale a la red (pruebas).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

from PySide6.QtCore import Property, QObject, QProcess, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from .. import __version__
from ..core.store import registry

RELEASES_REPO = "Losif24/chimera-releases"
API_LATEST = f"https://api.github.com/repos/{RELEASES_REPO}/releases/latest"
API_RELEASES = f"https://api.github.com/repos/{RELEASES_REPO}/releases?per_page=20"
RELEASES_PAGE = f"https://github.com/{RELEASES_REPO}/releases"
ASSET_RE = re.compile(r"^ChimeraSetup-(\d+(?:\.\d+)*)\.exe$", re.IGNORECASE)
#: La actualización ligera: sin R, para quien ya tiene ESE runtime (lo lleva en el nombre).
LIGERA_RE = re.compile(r"^ChimeraUpdate-(\d+(?:\.\d+)*)_R-([\w.-]+)\.exe$", re.IGNORECASE)

#: Argumentos de Inno Setup para actualizar sin preguntas; el instalador
#: vuelve a abrir el launcher al terminar (ver `installer/chimera.iss`).
#: `/FORCECLOSEAPPLICATIONS`: las apps ya se pidieron cerrar y se esperó a que lo hicieran
#: (`startInstall` en LauncherApp.qml); un hijo suelto bloquearía `_internal` y dejaría la
#: instalación a medias.
SILENT_ARGS = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS",
               "/FORCECLOSEAPPLICATIONS"]
#: Una instalación sana termina en menos de esto; pasado el plazo sin la versión nueva, salió mal.
GRACIA_INSTALACION_S = 300
#: Un `.part` más viejo que esto no es una descarga en marcha.
PART_CADUCA_S = 24 * 3600
_INSTALADOR_RE = re.compile(r"^Chimera(?:Setup|Update)-(\d+(?:\.\d+)*)(?:_R-[\w.-]+)?\.exe$", re.IGNORECASE)


def parse_version(text: str) -> tuple[int, ...]:
    """`"v3.1.0"` → `(3, 1, 0)`; lo que no sea número se ignora."""
    numbers = re.findall(r"\d+", (text or "").split("-")[0].split("+")[0])
    return tuple(int(n) for n in numbers[:4]) or (0,)


def compare(a: str, b: str) -> int:
    x, y = parse_version(a), parse_version(b)
    width = max(len(x), len(y))
    x, y = x + (0,) * (width - len(x)), y + (0,) * (width - len(y))
    return (x > y) - (x < y)


def is_newer(remote: str, local: str = __version__) -> bool:
    return compare(remote, local) > 0


def runtime_instalado() -> str:
    """El id del R que trae esta instalación (`{app}\\r`), o "" (en desarrollo, o sin R)."""
    if not getattr(sys, "frozen", False):
        return ""
    from ..r import runtime
    return str(runtime.marca(Path(sys.executable).resolve().parent / "r").get("id") or "")


def _asset(asset: dict) -> dict:
    digest = asset.get("digest") or ""
    return {
        "name": asset.get("name", ""),
        "url": asset.get("browser_download_url", ""),
        "size": int(asset.get("size") or 0),
        "sha256": digest.split(":", 1)[1].lower() if digest.startswith("sha256:") else "",
    }


def pick_asset(release: dict, runtime: str | None = None) -> dict | None:
    """El instalador de la release, o `None` si no trae ninguno. Con el R de esa versión ya
    instalado (`runtime`), la actualización ligera; si no, el completo, que trae R."""
    runtime = runtime_instalado() if runtime is None else runtime
    completo = None
    for asset in release.get("assets") or []:
        name = asset.get("name", "")
        ligera = LIGERA_RE.match(name)
        if ligera and runtime and ligera.group(2).lower() == runtime.lower():
            return _asset(asset)
        if completo is None and ASSET_RE.match(name):
            completo = _asset(asset)
    return completo


_QUE_CAMBIA = re.compile(r"^#{2,3}\s*(?:Cambios|Qué cambia)\s*$(.*?)(?=^#{1,3}\s|\Z)", re.M | re.S)


def resumen_notas(cuerpo: str) -> str:
    """Lo que enseña el launcher de unas notas de GitHub: la lista «Cambios»
    («Qué cambia» en las notas anteriores).

    Las notas llevan banner, insignias y capturas en HTML; el texto Markdown de
    Qt no entiende ese HTML (la lista salía en blanco) y las imágenes remotas
    las pinta a tamaño completo, desbordando la página."""
    texto = cuerpo or ""
    seccion = _QUE_CAMBIA.search(texto)
    if seccion:
        texto = seccion.group(1)
    texto = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", texto)
    texto = re.sub(r"<details>.*?</details>", "", texto, flags=re.S)
    texto = re.sub(r"<[^>]+>", "", texto)
    return re.sub(r"\n{3,}", "\n\n", texto).strip()


def parse_history(releases: list, current: str = __version__) -> list[dict]:
    """Las versiones instalables, la más nueva primero: sin borradores ni
    releases que no traigan instalador."""
    out = []
    for release in releases or []:
        if release.get("draft"):
            continue
        asset = pick_asset(release)
        version = str(release.get("tag_name", "")).lstrip("vV")
        if asset is None or not version:
            continue
        out.append({
            "version": version,
            "date": (release.get("published_at") or "")[:10],
            "notes": resumen_notas(release.get("body") or ""),
            "sizeMb": round(asset["size"] / 1_048_576, 1),
            "installed": compare(version, current) == 0,
            "newer": compare(version, current) > 0,
            "asset": asset,
        })
    out.sort(key=lambda e: parse_version(e["version"]), reverse=True)
    return out


def download_dir() -> Path:
    return Path(tempfile.gettempdir()) / "ChimeraUpdate"


def file_matches(path: Path, size: int, sha256: str) -> bool:
    if not path.is_file() or (size and path.stat().st_size != size):
        return False
    if not sha256:
        return True
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest() == sha256


def log_instalador() -> Path:
    """Lo que escribe Inno Setup (`/LOG`): si una actualización falla, aquí está el porqué."""
    return registry.HOME / "logs" / "actualizacion.log"


def marca_instalacion() -> Path:
    return registry.HOME / "actualizacion.json"


def argumentos_instalador(log: Path) -> str:
    """La línea de órdenes del instalador, como texto nativo: Inno quiere `/LOG="ruta"` con las
    comillas sólo alrededor de la ruta; con una lista, Qt entrecomillaría el argumento entero."""
    return " ".join([*SILENT_ARGS, f'/LOG="{log}"'])


def arrancado(resultado) -> bool:
    """Lo que da `startDetached`: la estática, `(bool, pid)`; la de un `QProcess`, sólo el bool
    (PySide6 6.10). Desempaquetar el bool lanzaba TypeError con el instalador YA en marcha: el
    launcher no se cerraba y se colgaba mientras el instalador le borraba `_internal`."""
    return bool(resultado[0] if isinstance(resultado, tuple) else resultado)


#: Copias de los datos antes de instalar que se guardan (las más nuevas).
COPIAS_GUARDADAS = 3


def copiar_datos(destino: str, ahora: float | None = None) -> Path | None:
    """Antes de instalar, los `.json` de `registry.HOME` (proyectos, recientes, sesiones, atajos)
    a `HOME/copias/antes-de-<versión>-<fecha>`. El instalador no los toca; si algo los pisara,
    ahí siguen. Nunca impide actualizar: lo que no se pueda copiar se salta."""
    carpeta = registry.HOME / "copias" / f"antes-de-{destino}-{time.strftime('%Y%m%d-%H%M%S', time.localtime(ahora))}"
    try:
        carpeta.mkdir(parents=True, exist_ok=True)
        archivos = list(registry.HOME.glob("*.json"))
    except OSError:
        return None
    for archivo in archivos:
        try:
            shutil.copy2(archivo, carpeta / archivo.name)
        except OSError:
            pass
    # El nombre acaba en fecha-hora: ordenar por ese final es ordenar por antigüedad.
    copias = sorted((p for p in carpeta.parent.glob("antes-de-*") if p.is_dir()),
                    key=lambda p: p.name.rsplit("-", 2)[-2:])
    for vieja in copias[:-COPIAS_GUARDADAS]:
        shutil.rmtree(vieja, ignore_errors=True)
    return carpeta


def escribir_marca(destino: str, instalador: str, ahora: float | None = None) -> bool:
    """Apunta qué se va a instalar, para comprobar en el arranque siguiente que llegó."""
    datos = {"de": __version__, "a": destino, "instalador": instalador,
             "cuando": time.time() if ahora is None else ahora, "registro": str(log_instalador())}
    ruta = marca_instalacion()
    try:
        ruta.parent.mkdir(parents=True, exist_ok=True)
        tmp = ruta.with_suffix(".tmp")
        tmp.write_text(json.dumps(datos), encoding="utf-8")
        os.replace(tmp, ruta)
        return True
    except OSError:
        return False


def leer_marca() -> dict:
    try:
        datos = json.loads(marca_instalacion().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return datos if isinstance(datos, dict) and datos.get("a") else {}


def veredicto_instalacion(marca: dict, actual: str = __version__, ahora: float | None = None) -> str:
    """"" (nada que contar) · "ok" · "curso" (aún puede estar instalándose) · "fallo" · "otra"
    (quedó una versión que no es ni la de antes ni la pedida: no se juzga)."""
    if not marca:
        return ""
    if compare(actual, str(marca.get("a", ""))) == 0:
        return "ok"
    if compare(actual, str(marca.get("de", ""))) != 0:
        return "otra"
    try:
        edad = (time.time() if ahora is None else ahora) - float(marca.get("cuando") or 0)
    except (TypeError, ValueError):
        return "otra"
    return "curso" if 0 <= edad < GRACIA_INSTALACION_S else "fallo"


def instaladores_obsoletos(carpeta: Path, actual: str = __version__, ahora: float | None = None) -> list[Path]:
    """Lo que sobra en la carpeta de descargas: instaladores de la versión instalada o anteriores
    (se pueden volver a bajar desde NOVEDADES) y `.part` abandonados. Los de versiones más nuevas
    se quedan: son la actualización lista, o la que hay que reintentar."""
    ahora = time.time() if ahora is None else ahora
    sobran = []
    try:
        archivos = list(carpeta.iterdir())
    except OSError:
        return sobran
    for ruta in archivos:
        try:
            if not ruta.is_file():
                continue
            if ruta.suffix == ".part":
                if ahora - ruta.stat().st_mtime > PART_CADUCA_S:
                    sobran.append(ruta)
                continue
        except OSError:
            continue
        coincide = _INSTALADOR_RE.match(ruta.name)
        if coincide and compare(coincide.group(1), actual) <= 0:
            sobran.append(ruta)
    return sobran


def _sin_red() -> bool:
    return bool(os.environ.get("CHIMERA_SIN_RED"))


class Updater(QObject):
    """Estados: idle · checking · uptodate · available · ignored · downloading · ready · error."""

    changed = Signal()
    historyChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._net = QNetworkAccessManager(self)
        self._state = "idle"
        self._latest = ""
        self._target = ""
        self._notes = ""
        self._published = ""
        self._error = ""
        self._progress = 0.0
        self._asset: dict | None = None
        self._installer = ""
        self._reply: QNetworkReply | None = None
        self._file = None
        self._auto_download = False
        self._ignored = ""
        self._history: list[dict] = []
        self._history_state = "idle"

    # ── propiedades ─────────────────────────────────────────────────────────
    state = Property(str, lambda self: self._state, notify=changed)
    currentVersion = Property(str, lambda self: __version__, constant=True)
    latestVersion = Property(str, lambda self: self._latest, notify=changed)
    #: La que se va a instalar: la última, o una anterior al volver atrás.
    targetVersion = Property(str, lambda self: self._target, notify=changed)
    ignoredVersion = Property(str, lambda self: self._ignored, notify=changed)
    notes = Property(str, lambda self: self._notes, notify=changed)
    publishedAt = Property(str, lambda self: self._published, notify=changed)
    error = Property(str, lambda self: self._error, notify=changed)
    progress = Property(float, lambda self: self._progress, notify=changed)
    releasesPage = Property(str, lambda self: RELEASES_PAGE, constant=True)
    history = Property("QVariantList",
                       lambda self: [{k: v for k, v in e.items() if k != "asset"} for e in self._history],
                       notify=historyChanged)
    historyState = Property(str, lambda self: self._history_state, notify=historyChanged)

    def _set(self, state: str, error: str = "") -> None:
        self._state, self._error = state, error
        self.changed.emit()

    def _request(self, url: str) -> QNetworkRequest:
        request = QNetworkRequest(QUrl(url))
        request.setRawHeader(b"User-Agent", f"Chimera-Updater/{__version__}".encode())
        request.setRawHeader(b"Accept", b"application/vnd.github+json")
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)
        return request

    # ── omitir una versión ──────────────────────────────────────────────────
    @Slot(str)
    def setIgnoredVersion(self, version: str) -> None:
        """La versión que no se ofrece sola (la que se dejó al volver atrás)."""
        self._ignored = (version or "").lstrip("vV")
        if self._state == "ignored" and self._latest != self._ignored:
            self._set("available")
        elif self._state == "available" and self._latest and self._latest == self._ignored:
            self._set("ignored")
        else:
            self.changed.emit()

    # ── buscar ──────────────────────────────────────────────────────────────
    @Slot(bool)
    def check(self, auto_download: bool = False) -> None:
        if self._state in ("checking", "downloading") or _sin_red():
            return
        self._auto_download = auto_download
        self._set("checking")
        request = self._request(API_LATEST)
        request.setTransferTimeout(15000)
        reply = self._net.get(request)
        reply.finished.connect(lambda: self._on_checked(reply))

    def _on_checked(self, reply: QNetworkReply) -> None:
        reply.deleteLater()
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        if reply.error() != QNetworkReply.NetworkError.NoError:
            message = "Aún no hay versiones publicadas." if status == 404 else reply.errorString()
            self._set("error", message)
            return
        try:
            release = json.loads(bytes(reply.readAll()).decode("utf-8"))
        except ValueError:
            self._set("error", "GitHub devolvió una respuesta ilegible.")
            return
        self.apply_release(release)

    def apply_release(self, release: dict) -> None:
        """Separado de la red para poder probarlo con un JSON cualquiera."""
        self._latest = str(release.get("tag_name", "")).lstrip("vV")
        self._notes = resumen_notas(release.get("body") or "")
        self._published = (release.get("published_at") or "")[:10]
        asset = pick_asset(release)
        if not self._latest or not is_newer(self._latest):
            self._set("uptodate")
            return
        if asset is None:
            self._set("error", f"La versión {self._latest} no trae instalador.")
            return
        if self._latest == self._ignored:
            # Omitida: queda apuntada, pero ni se prepara ni se ofrece.
            self._target, self._asset = self._latest, asset
            self._set("ignored")
            return
        self._prepare(self._latest, asset)
        if self._state == "ready":
            return
        self._set("available")
        if self._auto_download:
            self.download()

    def _prepare(self, version: str, asset: dict) -> None:
        """Deja apuntada la versión a instalar; si ya está bajada y su huella
        cuadra, queda lista sin volver a descargar."""
        self._target, self._asset = version, asset
        cached = download_dir() / asset["name"]
        if file_matches(cached, asset["size"], asset["sha256"]):
            self._installer = str(cached)
            self._progress = 1.0
            self._set("ready")

    # ── historial y volver atrás ────────────────────────────────────────────
    @Slot()
    def loadHistory(self) -> None:
        if self._history_state == "loading" or _sin_red():
            return
        self._history_state = "loading"
        self.historyChanged.emit()
        request = self._request(API_RELEASES)
        request.setTransferTimeout(15000)
        reply = self._net.get(request)
        reply.finished.connect(lambda: self._on_history(reply))

    def _on_history(self, reply: QNetworkReply) -> None:
        reply.deleteLater()
        if reply.error() != QNetworkReply.NetworkError.NoError:
            self._history_state = "error"
            self.historyChanged.emit()
            return
        try:
            releases = json.loads(bytes(reply.readAll()).decode("utf-8"))
        except ValueError:
            releases = None
        self.apply_history(releases if isinstance(releases, list) else [])

    def apply_history(self, releases: list) -> None:
        """Separado de la red, como `apply_release`."""
        self._history = parse_history(releases)
        self._history_state = "ready"
        self.historyChanged.emit()

    @Slot(str, result=bool)
    def downloadVersion(self, version: str) -> bool:
        """Baja (o deja lista) una versión concreta del historial, más nueva o
        más vieja que la instalada. Después, `install()` como siempre."""
        if self._state == "downloading":
            return False
        entry = next((e for e in self._history if e["version"] == version.lstrip("vV")), None)
        if entry is None or entry["installed"]:
            return False
        self._progress = 0.0
        self._installer = ""
        self._state = "available"
        self._prepare(entry["version"], entry["asset"])
        if self._state != "ready":
            self.download()
        return True

    # ── bajar ───────────────────────────────────────────────────────────────
    @Slot()
    def download(self) -> None:
        if self._asset is None or self._state in ("downloading", "ready"):
            return
        folder = download_dir()
        folder.mkdir(parents=True, exist_ok=True)
        part = folder / (self._asset["name"] + ".part")
        try:
            self._file = part.open("wb")
        except OSError as exc:
            self._set("error", f"No se puede escribir en {folder}: {exc}")
            return
        self._progress = 0.0
        self._set("downloading")
        request = self._request(self._asset["url"])
        request.setRawHeader(b"Accept", b"application/octet-stream")
        reply = self._net.get(request)
        self._reply = reply
        reply.readyRead.connect(lambda: self._file.write(bytes(reply.readAll())))
        reply.downloadProgress.connect(self._on_progress)
        reply.finished.connect(lambda: self._on_downloaded(reply, part))

    @Slot("qint64", "qint64")
    def _on_progress(self, received: int, total: int) -> None:
        total = total if total > 0 else (self._asset or {}).get("size", 0)
        if total:
            self._progress = min(1.0, received / total)
            self.changed.emit()

    def _on_downloaded(self, reply: QNetworkReply, part: Path) -> None:
        reply.deleteLater()
        self._reply = None
        if self._file:
            self._file.write(bytes(reply.readAll()))
            self._file.close()
            self._file = None
        if reply.error() != QNetworkReply.NetworkError.NoError:
            part.unlink(missing_ok=True)
            self._set("error", reply.errorString())
            return
        asset = self._asset or {}
        if not file_matches(part, asset.get("size", 0), asset.get("sha256", "")):
            part.unlink(missing_ok=True)
            self._set("error", "La descarga no coincide con la huella publicada; se descartó.")
            return
        final = part.with_suffix("")
        os.replace(part, final)
        self._installer = str(final)
        self._progress = 1.0
        self._set("ready")

    @Slot()
    def cancel(self) -> None:
        if self._reply is not None:
            self._reply.abort()

    # ── instalar ────────────────────────────────────────────────────────────
    @Slot(result=bool)
    def install(self) -> bool:
        """Lanza el instalador en silencio. Quien llama cierra la app después."""
        if self._state != "ready" or not Path(self._installer).is_file():
            return False
        try:
            log_instalador().parent.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        copiar_datos(self._target)
        escribir_marca(self._target, self._installer)
        proceso = QProcess()
        proceso.setProgram(self._installer)
        proceso.setNativeArguments(argumentos_instalador(log_instalador()))
        ok = arrancado(proceso.startDetached())
        if not ok:
            marca_instalacion().unlink(missing_ok=True)
        return bool(ok)

    # ── comprobar que la actualización llegó ────────────────────────────────
    @Slot(result="QVariantMap")
    def resultadoPrevio(self) -> dict:
        """Cómo acabó la última actualización lanzada: "ok" · "fallo" · "" (nada que contar)."""
        marca = leer_marca()
        veredicto = veredicto_instalacion(marca)
        if veredicto == "otra":
            marca_instalacion().unlink(missing_ok=True)
        if veredicto not in ("ok", "fallo"):
            return {"estado": ""}
        return {"estado": veredicto, "de": marca.get("de", ""), "a": marca.get("a", ""),
                "registro": marca.get("registro", "")}

    @Slot()
    def reconocerResultado(self) -> None:
        marca_instalacion().unlink(missing_ok=True)

    @Slot(result=bool)
    def reintentar(self) -> bool:
        """Deja lista otra vez la instalación que no llegó, si su instalador sigue ahí."""
        marca = leer_marca()
        ruta = Path(str(marca.get("instalador", "")))
        if not marca or self._state == "downloading" or not ruta.is_file():
            return False
        asset = self._asset if (self._asset and self._target == marca.get("a")) else None
        if asset and not file_matches(ruta, asset.get("size", 0), asset.get("sha256", "")):
            return False
        self._target, self._installer, self._progress = str(marca["a"]), str(ruta), 1.0
        self._set("ready")
        return True

    @Slot()
    def abrirRegistro(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(log_instalador().parent)))

    @Slot()
    def limpiarDescargas(self) -> None:
        """Quita instaladores viejos de la carpeta de descargas; nunca durante una descarga ni
        con una instalación en curso."""
        if self._state == "downloading" or veredicto_instalacion(leer_marca()) == "curso":
            return
        for ruta in instaladores_obsoletos(download_dir()):
            if str(ruta) == self._installer:
                continue
            try:
                ruta.unlink()
            except OSError:
                pass

    @Slot(result=str)
    def installerPath(self) -> str:
        return self._installer
