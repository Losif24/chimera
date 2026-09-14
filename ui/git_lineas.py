"""
git_lineas.py — lo que git sabe de lo que se está editando.

Dos preguntas, sin Qt:

- `marcas(ruta, texto)`: qué líneas del texto EN EL EDITOR (no del disco) son
  nuevas, cuáles cambiaron y dónde se borraron, comparando con la versión del
  último commit (`git show HEAD:ruta`, guardada mientras no cambie el commit).
  Cada marca trae lo que había antes, para enseñarlo y poder revertirlo.
- `estado(carpeta)`: la rama y el estado de cada archivo (M, A, D, R, U) para
  colorear el árbol, con las carpetas que contienen cambios y las nuevas enteras.

Si no hay git, o el archivo no está en el repositorio, no hay marcas: nunca
un error en el editor.
"""
from __future__ import annotations

import difflib
import hashlib
import os
import subprocess
import time
from pathlib import Path

_MAX_LINEAS = 30000
_MAX_ARCHIVOS = 5000
_HEAD: dict[str, tuple[str, str | None]] = {}
_ESTADO: dict[str, tuple[float, dict]] = {}


def _git_dir(repo: Path) -> Path:
    punto = repo / ".git"
    if punto.is_file():                      # carpeta enlazada o submódulo: «gitdir: …»
        try:
            texto = punto.read_text(encoding="utf-8").strip()
        except OSError:
            return punto
        if texto.startswith("gitdir:"):
            destino = Path(texto[7:].strip())
            return destino if destino.is_absolute() else (repo / destino).resolve()
    return punto


def repo_de(ruta: str | Path) -> Path | None:
    """La carpeta raíz del repositorio que contiene `ruta`."""
    try:
        actual = Path(ruta).resolve()
    except OSError:
        return None
    for carpeta in [actual, *actual.parents]:
        if (carpeta / ".git").exists():
            return carpeta
    return None


def _git(repo: Path, *argumentos: str, timeout: float = 4.0) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(["git", "-c", "core.quotepath=off", *argumentos], cwd=repo, capture_output=True,
                              timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return None


def rama(repo: Path) -> str:
    try:
        cabeza = (_git_dir(repo) / "HEAD").read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    if cabeza.startswith("ref: refs/heads/"):
        return cabeza[len("ref: refs/heads/"):]
    return cabeza[:7]


def commit_actual(repo: Path) -> str:
    """El commit de HEAD sin lanzar git (se lee a cada consulta: es barato)."""
    git_dir = _git_dir(repo)
    try:
        cabeza = (git_dir / "HEAD").read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    if not cabeza.startswith("ref: "):
        return cabeza
    ref = cabeza[5:]
    try:
        return (git_dir / ref).read_text(encoding="utf-8").strip()
    except OSError:
        pass
    try:
        for linea in (git_dir / "packed-refs").read_text(encoding="utf-8").splitlines():
            if linea.endswith(" " + ref):
                return linea.split(" ", 1)[0]
    except OSError:
        pass
    return ref


def contenido_en_head(ruta: str | Path) -> str | None:
    """El archivo tal como está en el último commit, o `None` si no está."""
    repo = repo_de(Path(ruta).parent)
    if repo is None:
        return None
    try:
        rel = Path(ruta).resolve().relative_to(repo).as_posix()
    except ValueError:
        return None
    clave, commit = os.path.normcase(str(Path(ruta).resolve())), commit_actual(repo)
    guardado = _HEAD.get(clave)
    if guardado and guardado[0] == commit:
        return guardado[1]
    r = _git(repo, "show", f"HEAD:{rel}")
    contenido = None
    if r is not None and r.returncode == 0:
        contenido = r.stdout.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    _HEAD[clave] = (commit, contenido)
    return contenido


def comparar(base: str | None, actual: str) -> list[dict]:
    """Las marcas de `actual` frente a `base` (líneas desde 1).

    `kind`: «added» (líneas nuevas), «modified» (cambiadas; `old` es lo que
    había) o «deleted» (se borraron líneas justo antes de `line`; `count` 0)."""
    if base is None:
        return []
    antes, ahora = base.split("\n"), actual.split("\n")
    if len(antes) > _MAX_LINEAS or len(ahora) > _MAX_LINEAS:
        return []
    # Lo igual al principio y al final no pasa por difflib: una edición
    # normal toca unas pocas líneas de un archivo de miles.
    inicio = 0
    while inicio < len(antes) and inicio < len(ahora) and antes[inicio] == ahora[inicio]:
        inicio += 1
    fin = 0
    while (fin < len(antes) - inicio and fin < len(ahora) - inicio
           and antes[len(antes) - 1 - fin] == ahora[len(ahora) - 1 - fin]):
        fin += 1
    a, b = antes[inicio:len(antes) - fin], ahora[inicio:len(ahora) - fin]
    salida = []
    for tipo, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tipo == "equal":
            continue
        viejo = "\n".join(a[i1:i2])
        if tipo == "insert":
            salida.append({"line": inicio + j1 + 1, "count": j2 - j1, "kind": "added", "old": "", "oldCount": 0,
                           "atEnd": False})
        elif tipo == "delete":
            # `atEnd`: se borró lo que iba DESPUÉS de la última línea que queda.
            salida.append({"line": min(inicio + j1 + 1, len(ahora)), "count": 0, "kind": "deleted",
                           "old": viejo, "oldCount": i2 - i1, "atEnd": inicio + j1 + 1 > len(ahora)})
        else:
            salida.append({"line": inicio + j1 + 1, "count": j2 - j1, "kind": "modified",
                           "old": viejo, "oldCount": i2 - i1, "atEnd": False})
    return salida


def marcas(ruta: str | Path, texto: str) -> list[dict]:
    if not ruta or not Path(ruta).is_file():
        return []
    return comparar(contenido_en_head(ruta), texto)


def estado(carpeta: str | Path, segundos: float = 2.0) -> dict:
    """{branch, changes, files: {ruta_abs_minúsculas: letra}, folders: {…: True},
    untracked: {carpeta nueva entera: True}, stamp}.

    Una carpeta sin seguimiento sale entera (`-unormal`), no archivo a archivo:
    un `venv` sin ignorar serían miles de filas cada pocos segundos. `stamp`
    cambia sólo si cambia algo, para no repintar el árbol de balde."""
    vacio = {"branch": "", "changes": 0, "files": {}, "folders": {}, "untracked": {}, "stamp": ""}
    repo = repo_de(carpeta) if carpeta else None
    if repo is None:
        return vacio
    clave = os.path.normcase(str(repo))
    guardado = _ESTADO.get(clave)
    if guardado and time.monotonic() - guardado[0] < segundos:
        return guardado[1]
    r = _git(repo, "status", "--porcelain=v1", "-unormal", "-z")
    if r is None or r.returncode != 0:
        return {**vacio, "branch": rama(repo), "stamp": rama(repo)}
    archivos, carpetas, nuevas = {}, {}, {}
    trozos = r.stdout.decode("utf-8", errors="replace").split("\0")
    i = 0
    while i < len(trozos):
        entrada = trozos[i]
        i += 1
        if len(entrada) < 4:
            continue
        codigo, rel = entrada[:2], entrada[3:]
        if codigo[0] in "RC":
            i += 1                                   # la ruta de antes del renombrado
        ruta = (repo / rel.rstrip("/")).as_posix()
        if codigo == "??" and rel.endswith("/"):
            nuevas[ruta.lower()] = True
        elif len(archivos) < _MAX_ARCHIVOS:
            archivos[ruta.lower()] = "U" if codigo == "??" else next((c for c in codigo if c != " "), "M")
        padre = Path(ruta).parent
        while True:
            carpetas[padre.as_posix().lower()] = True
            if padre == repo or padre.parent == padre:
                break
            padre = padre.parent
    marca = rama(repo) + "|" + "|".join(sorted(f"{k}={v}" for k, v in archivos.items())) + "|" + "|".join(sorted(nuevas))
    resultado = {"branch": rama(repo), "changes": len(archivos) + len(nuevas), "files": archivos,
                 "folders": carpetas, "untracked": nuevas,
                 "stamp": hashlib.sha1(marca.encode("utf-8")).hexdigest()}
    _ESTADO[clave] = (time.monotonic(), resultado)
    return resultado


def olvidar_estado() -> None:
    """Tras guardar: la próxima consulta vuelve a preguntar a git."""
    _ESTADO.clear()
