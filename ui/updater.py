"""
updater.py — buscar, bajar e instalar versiones nuevas desde GitHub.

Las versiones viven en un repositorio público aparte (`RELEASES_REPO`), que
sólo guarda los instaladores: el código sigue privado. Cada release lleva un
`ChimeraSetup-X.Y.Z.exe`; si GitHub publica su huella (`digest`), la descarga
se comprueba contra ella antes de ejecutar nada.

Todo va por `QNetworkAccessManager`, sin hilos: la ventana no se congela y las
señales llegan ya al hilo de QML.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

from PySide6.QtCore import Property, QObject, QProcess, QUrl, Signal, Slot
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from .. import __version__

RELEASES_REPO = "Losif24/chimera-releases"
API_LATEST = f"https://api.github.com/repos/{RELEASES_REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{RELEASES_REPO}/releases"
ASSET_RE = re.compile(r"^ChimeraSetup-(\d+(?:\.\d+)*)\.exe$", re.IGNORECASE)

#: Argumentos de Inno Setup para actualizar sin preguntas; el instalador
#: vuelve a abrir el launcher al terminar (ver `installer/chimera.iss`).
SILENT_ARGS = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"]


def parse_version(text: str) -> tuple[int, ...]:
    """`"v3.1.0"` → `(3, 1, 0)`; lo que no sea número se ignora."""
    numbers = re.findall(r"\d+", (text or "").split("-")[0].split("+")[0])
    return tuple(int(n) for n in numbers[:4]) or (0,)


def is_newer(remote: str, local: str = __version__) -> bool:
    a, b = parse_version(remote), parse_version(local)
    width = max(len(a), len(b))
    return a + (0,) * (width - len(a)) > b + (0,) * (width - len(b))


def pick_asset(release: dict) -> dict | None:
    """El instalador de la release, o `None` si no trae ninguno."""
    for asset in release.get("assets") or []:
        name = asset.get("name", "")
        if ASSET_RE.match(name):
            digest = asset.get("digest") or ""
            return {
                "name": name,
                "url": asset.get("browser_download_url", ""),
                "size": int(asset.get("size") or 0),
                "sha256": digest.split(":", 1)[1].lower() if digest.startswith("sha256:") else "",
            }
    return None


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


class Updater(QObject):
    """Estados: idle · checking · uptodate · available · downloading · ready · error."""

    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._net = QNetworkAccessManager(self)
        self._state = "idle"
        self._latest = ""
        self._notes = ""
        self._published = ""
        self._error = ""
        self._progress = 0.0
        self._asset: dict | None = None
        self._installer = ""
        self._reply: QNetworkReply | None = None
        self._file = None
        self._auto_download = False

    # ── propiedades ─────────────────────────────────────────────────────────
    state = Property(str, lambda self: self._state, notify=changed)
    currentVersion = Property(str, lambda self: __version__, constant=True)
    latestVersion = Property(str, lambda self: self._latest, notify=changed)
    notes = Property(str, lambda self: self._notes, notify=changed)
    publishedAt = Property(str, lambda self: self._published, notify=changed)
    error = Property(str, lambda self: self._error, notify=changed)
    progress = Property(float, lambda self: self._progress, notify=changed)
    releasesPage = Property(str, lambda self: RELEASES_PAGE, constant=True)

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

    # ── buscar ──────────────────────────────────────────────────────────────
    @Slot(bool)
    def check(self, auto_download: bool = False) -> None:
        if self._state in ("checking", "downloading"):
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
        self._notes = release.get("body") or ""
        self._published = (release.get("published_at") or "")[:10]
        self._asset = pick_asset(release)
        if not self._latest or not is_newer(self._latest):
            self._set("uptodate")
            return
        if self._asset is None:
            self._set("error", f"La versión {self._latest} no trae instalador.")
            return
        cached = download_dir() / self._asset["name"]
        if file_matches(cached, self._asset["size"], self._asset["sha256"]):
            self._installer = str(cached)
            self._progress = 1.0
            self._set("ready")
            return
        self._set("available")
        if self._auto_download:
            self.download()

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
        ok, _pid = QProcess.startDetached(self._installer, SILENT_ARGS)
        return bool(ok)

    @Slot(result=str)
    def installerPath(self) -> str:
        return self._installer
