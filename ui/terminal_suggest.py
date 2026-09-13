"""
terminal_suggest.py — qué comandos tienen sentido en ESTA carpeta.

El autocompletado de la terminal no adivina: mira lo que hay en el proyecto
(scripts `.bat`, `package.json`, `requirements.txt`, `*.sln`, `gradlew`…) y lo
que el propio usuario ya ha escrito en esa carpeta, y propone eso. Todo se lee
del disco en frío y se guarda en caché por carpeta con la fecha de sus archivos
clave, así que pedir sugerencias a cada tecla no toca el disco.

La historia de comandos es de Chimera —`terminal_history.json` en la carpeta
de datos—, por carpeta raíz: lo que se escribe en TradingTuff no se ofrece en
ChessLab.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

from ..core.store import registry

_HISTORY_FILE = registry.HOME / "terminal_history.json"
_HISTORY_MAX_PER_ROOT = 200
_CACHE: dict[str, tuple[float, float, list[dict]]] = {}
_CACHE_SECONDS = 20.0

#: Carpetas donde se buscan scripts, además de la raíz.
_SCRIPT_DIRS = ("commands", "scripts", "tools", "bin")


def _item(command: str, detail: str, kind: str, label: str | None = None) -> dict:
    return {"command": command, "label": label or command, "detail": detail, "kind": kind}


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _scripts(root: Path, shell: str) -> list[dict]:
    out = []
    # Con el nombre REAL de cada carpeta: en Windows «commands» y «Commands»
    # son la misma, y buscarlas por la lista salían los scripts dos veces.
    wanted = {name.lower() for name in _SCRIPT_DIRS if name}
    try:
        subs = [""] + sorted(p.name for p in root.iterdir() if p.is_dir() and p.name.lower() in wanted)
    except OSError:
        subs = [""]
    for sub in subs:
        folder = root / sub if sub else root
        try:
            entries = sorted(folder.iterdir())
        except OSError:
            continue
        for entry in entries:
            ext = entry.suffix.lower()
            if not entry.is_file() or ext not in (".bat", ".cmd", ".ps1", ".sh"):
                continue
            rel = f"{sub}\\{entry.name}" if sub else entry.name
            if shell == "bash":
                posix = rel.replace("\\", "/")
                command = f"./{posix}" if ext == ".sh" else f"cmd //c {posix}"
            elif shell == "cmd":
                command = rel if ext != ".ps1" else f"powershell -File {rel}"
            else:
                command = ".\\" + rel
            out.append(_item(command, f"script del proyecto · {entry.name}", "script"))
    return out


def _node(root: Path) -> list[dict]:
    pkg = root / "package.json"
    if not pkg.is_file():
        return []
    runner = "npm"
    if (root / "pnpm-lock.yaml").exists():
        runner = "pnpm"
    elif (root / "yarn.lock").exists():
        runner = "yarn"
    out = [_item(f"{runner} install", "instala dependencias (package.json)", "node")]
    for name, body in (_read_json(pkg).get("scripts") or {}).items():
        command = f"{runner} run {name}" if runner != "yarn" else f"yarn {name}"
        out.append(_item(command, str(body)[:80], "node"))
    return out


def _python(root: Path) -> list[dict]:
    out = []
    for venv in (".venv", "venv", "env"):
        activate = root / venv / "Scripts" / "Activate.ps1"
        if activate.is_file():
            out.append(_item(f".\\{venv}\\Scripts\\Activate.ps1", "activa el entorno virtual", "python"))
            break
    if (root / "requirements.txt").is_file():
        out.append(_item("pip install -r requirements.txt", "instala requirements.txt", "python"))
    if (root / "pyproject.toml").is_file():
        out.append(_item("pip install -e .", "instala el proyecto en modo editable", "python"))
    if (root / "manage.py").is_file():
        for sub in ("runserver", "migrate", "makemigrations", "createsuperuser", "test"):
            out.append(_item(f"python manage.py {sub}", "Django", "python"))
    for main in ("main.py", "app.py", "run.py", "server.py"):
        if (root / main).is_file():
            out.append(_item(f"python {main}", "punto de entrada", "python"))
    for tests in ("tests", "test", "pruebas"):
        if (root / tests).is_dir():
            if (root / "pytest.ini").exists() or "pytest" in _text(root / "requirements.txt"):
                out.append(_item("python -m pytest", f"pruebas ({tests}/)", "python"))
            else:
                out.append(_item(f'python -m unittest discover -s {tests} -t .. -p "test_*.py"',
                                 f"pruebas ({tests}/)", "python"))
    if (root / "chimera.py").is_file():
        try:
            from ..cli.command import REGISTRY
            for cmd in REGISTRY:
                head = cmd.usage.split(" ")[0]
                out.append(_item(f"python chimera.py {head}", cmd.summary, "chimera",
                                 label=f"python chimera.py {cmd.usage}"))
        except Exception:     # la CLI es opcional para sugerir: nunca debe romper
            pass
    return out


def _text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").lower()
    except OSError:
        return ""


def _build_tools(root: Path) -> list[dict]:
    out = []
    try:
        names = {p.name.lower(): p for p in root.iterdir()}
    except OSError:
        return out
    slns = [p for n, p in names.items() if n.endswith(".sln")]
    for sln in slns[:2]:
        out.append(_item(f'msbuild "{sln.name}" /p:Configuration=Release /m', "compila la solución", "build"))
        out.append(_item(f'dotnet build "{sln.name}"', ".NET", "build"))
    if any(n.endswith(".csproj") for n in names):
        out += [_item("dotnet run", ".NET", "build"), _item("dotnet test", ".NET", "build")]
    if "cmakelists.txt" in names:
        out += [_item("cmake -S . -B build", "configura CMake", "build"),
                _item("cmake --build build --config Release", "compila con CMake", "build")]
    if "gradlew.bat" in names:
        for task in ("assembleDebug", "installDebug", "build", "clean", "test"):
            out.append(_item(f".\\gradlew.bat {task}", "Gradle", "build"))
    if "pom.xml" in names:
        out += [_item("mvn package", "Maven", "build"), _item("mvn test", "Maven", "build")]
    if "go.mod" in names:
        out += [_item("go run .", "Go", "build"), _item("go build ./...", "Go", "build"),
                _item("go test ./...", "Go", "build")]
    if "cargo.toml" in names:
        out += [_item("cargo run", "Rust", "build"), _item("cargo build --release", "Rust", "build"),
                _item("cargo test", "Rust", "build")]
    if "pubspec.yaml" in names:
        out += [_item("flutter pub get", "Flutter", "build"), _item("flutter run", "Flutter", "build")]
    if "makefile" in names:
        for target in re.findall(r"^([A-Za-z0-9_.-]+):(?!=)", _text(names["makefile"]), re.M)[:12]:
            out.append(_item(f"make {target}", "Makefile", "build"))
    if "docker-compose.yml" in names or "compose.yaml" in names or "docker-compose.yaml" in names:
        out += [_item("docker compose up -d", "Docker", "build"), _item("docker compose down", "Docker", "build")]
    elif "dockerfile" in names:
        out.append(_item("docker build -t app .", "Docker", "build"))
    return out


def _git(root: Path) -> list[dict]:
    git = root / ".git"
    if not git.is_dir():
        return []
    out = [_item("git status", "estado del repositorio", "git"),
           _item("git pull", "trae los cambios del remoto", "git"),
           _item("git push", "sube los commits", "git"),
           _item("git log --oneline -15", "últimos commits", "git"),
           _item("git diff", "cambios sin preparar", "git"),
           _item('git commit -am ""', "commit de lo modificado", "git")]
    branches = set()
    heads = git / "refs" / "heads"
    if heads.is_dir():
        for path in heads.rglob("*"):
            if path.is_file():
                branches.add(path.relative_to(heads).as_posix())
    packed = _text(git / "packed-refs")
    branches.update(re.findall(r"refs/heads/(\S+)", packed))
    for branch in sorted(branches)[:15]:
        out.append(_item(f"git checkout {branch}", "cambiar de rama", "git"))
    return out


def _signature(root: Path) -> float:
    stamp = 0.0
    for name in ("package.json", "requirements.txt", "pyproject.toml", ".git/HEAD", "commands"):
        try:
            stamp = max(stamp, (root / name).stat().st_mtime)
        except OSError:
            pass
    return stamp


# ── historia ──────────────────────────────────────────────────────────────────
def _load_history() -> dict:
    return _read_json(_HISTORY_FILE)


def record(root: str, command: str) -> None:
    """Apunta un comando escrito de verdad en la terminal de esa carpeta."""
    command = command.strip()
    if not root or not command or len(command) > 400:
        return
    data = _load_history()
    key = os.path.normcase(os.path.abspath(root))
    entries = data.get(key, {})
    if not isinstance(entries, dict):
        entries = {}
    count, _ = entries.get(command, [0, 0])
    entries[command] = [int(count) + 1, time.time()]
    if len(entries) > _HISTORY_MAX_PER_ROOT:
        keep = sorted(entries.items(), key=lambda kv: -kv[1][1])[:_HISTORY_MAX_PER_ROOT]
        entries = dict(keep)
    data[key] = entries
    try:
        _HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = _HISTORY_FILE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, _HISTORY_FILE)
    except OSError:
        pass


def _history(root: Path) -> list[dict]:
    entries = _load_history().get(os.path.normcase(os.path.abspath(str(root))), {})
    ranked = sorted(entries.items(), key=lambda kv: (-kv[1][0], -kv[1][1]))
    return [dict(_item(cmd, f"usado {n} {'vez' if n == 1 else 'veces'} aquí", "history"), uses=n)
            for cmd, (n, _) in ranked[:40]]


def suggestions(root: str, shell: str = "pwsh") -> list[dict]:
    """Todas las sugerencias de una carpeta: historia primero, luego lo que
    sale de sus archivos. Sin repetidos (gana la entrada de historia)."""
    if not root or not Path(root).is_dir():
        return []
    path = Path(root)
    key = f"{os.path.normcase(str(path))}|{shell}"
    signature = _signature(path)
    cached = _CACHE.get(key)
    if cached and cached[0] == signature and time.time() - cached[1] < _CACHE_SECONDS:
        static = cached[2]
    else:
        static = (_scripts(path, shell) + _node(path) + _python(path)
                  + _build_tools(path) + _git(path))
        _CACHE[key] = (signature, time.time(), static)
    seen, out = set(), []
    for item in _history(path) + static:
        if item["command"] in seen:
            continue
        seen.add(item["command"])
        out.append(item)
    return out
