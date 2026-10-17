"""
terminal_suggest.py — qué comandos tienen sentido en ESTA carpeta.

El autocompletado de la terminal no adivina: mira lo que hay en el proyecto
(scripts `.bat`, `package.json`, `requirements.txt`, `*.sln`, `gradlew`…) y lo
que el propio usuario ya ha escrito en esa carpeta, y propone eso. Todo se lee
del disco en frío y se guarda en caché por carpeta con la fecha de sus archivos
clave, así que pedir sugerencias a cada tecla no toca el disco.

La historia de comandos es de Chimera —`terminal_history.json` en la carpeta
de datos—, por carpeta raíz: lo que se escribe en TradingTuff no se ofrece en
ChessLab. Guarda también el ORDEN, y de ahí salen los patrones: qué sueles
escribir después de cada comando, rutinas de tres pasos y comandos que sólo
cambian lo de entre comillas.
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


# ── historia: qué se escribe, en qué orden y cada cuánto ──────────────────────
#: Por raíz: `cmds` {comando: [veces, última]}, `next` {anterior: {siguiente: veces}}
#: y `log` [[cuándo, comando, carpeta]] en orden. De ahí salen los patrones.
_LOG_MAX = 500
#: Dos comandos seguidos cuentan como secuencia si entre ellos no pasa más que esto.
_SEQ_GAP = 30 * 60
#: «Lo que sueles escribir ahora» sólo si el último comando es reciente.
_NEXT_WINDOW = 2 * 3600
_ROUTINE_MIN = 3


def _load_history() -> dict:
    data = _read_json(_HISTORY_FILE)
    if data.get("v") == 2 and isinstance(data.get("roots"), dict):
        return data
    # Formato viejo: {raíz: {comando: [veces, cuándo]}}. Se conserva lo contado.
    roots = {}
    for key, cmds in data.items():
        if isinstance(cmds, dict):
            roots[key] = {"cmds": {c: v for c, v in cmds.items() if isinstance(v, list) and len(v) == 2},
                          "next": {}, "log": []}
    return {"v": 2, "roots": roots}


def _save_history(data: dict) -> None:
    try:
        _HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = _HISTORY_FILE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, _HISTORY_FILE)
    except OSError:
        pass


def _key(root: str) -> str:
    return os.path.normcase(os.path.abspath(root))


def _entry(data: dict, root: str) -> dict:
    entry = data["roots"].get(_key(root))
    if not isinstance(entry, dict):
        entry = {}
    for name, empty in (("cmds", {}), ("next", {}), ("log", [])):
        if not isinstance(entry.get(name), type(empty)):
            entry[name] = empty
    return entry


def _frecency(count: int, last: float, now: float) -> float:
    """Veces pesadas por lo reciente: lo de esta semana gana a lo de hace meses."""
    age = (now - last) / 86400
    weight = 1.0 if age < 1 else 0.7 if age < 7 else 0.45 if age < 30 else 0.2
    return count * weight


def record(root: str, command: str, folder: str = "", now: float | None = None) -> None:
    """Apunta un comando escrito de verdad en la terminal de esa carpeta."""
    command = command.strip()
    if not root or not command or len(command) > 400:
        return
    now = time.time() if now is None else now
    data = _load_history()
    entry = _entry(data, root)
    count, _ = entry["cmds"].get(command, [0, 0])
    entry["cmds"][command] = [int(count) + 1, now]
    log = entry["log"]
    if log and log[-1][1] != command and now - log[-1][0] <= _SEQ_GAP:
        after = entry["next"].setdefault(log[-1][1], {})
        after[command] = int(after.get(command, 0)) + 1
    log.append([now, command, folder or root])
    entry["log"] = log[-_LOG_MAX:]
    if len(entry["cmds"]) > _HISTORY_MAX_PER_ROOT:
        keep = sorted(entry["cmds"].items(), key=lambda kv: -_frecency(kv[1][0], kv[1][1], now))
        entry["cmds"] = dict(keep[:_HISTORY_MAX_PER_ROOT])
        entry["next"] = {a: {b: n for b, n in f.items() if b in entry["cmds"]}
                         for a, f in entry["next"].items() if a in entry["cmds"]}
    data["roots"][_key(root)] = entry
    _save_history(data)


def forget(root: str, command: str) -> None:
    """Quita un comando de la historia (cuenta, secuencias y registro)."""
    data = _load_history()
    entry = _entry(data, root)
    entry["cmds"].pop(command, None)
    entry["next"].pop(command, None)
    for followers in entry["next"].values():
        followers.pop(command, None)
    entry["log"] = [row for row in entry["log"] if row[1] != command]
    data["roots"][_key(root)] = entry
    _save_history(data)


_QUOTED = re.compile(r'"[^"]*"|\'[^\']*\'')


def template(command: str) -> str:
    """El comando con las comillas vaciadas: `git commit -m "arreglo"` → `git commit -m ""`."""
    return _QUOTED.sub(lambda m: m.group(0)[0] * 2, command)


def _patterns(cmds: dict, now: float) -> list[dict]:
    """Comandos que se repiten cambiando sólo lo de entre comillas: se ofrecen
    una vez, con el cursor dentro de las comillas."""
    groups: dict[str, list] = {}
    for cmd, (n, last) in cmds.items():
        shape = template(cmd)
        if shape != cmd:
            groups.setdefault(shape, []).append((n, last))
    out = []
    for shape, uses in groups.items():
        if len(uses) < 2:
            continue
        cut = re.search(r'""|\'\'', shape)
        item = _item(shape, f"patrón · {len(uses)} variantes", "pattern",
                     label=shape[:cut.start() + 1] + "…" + shape[cut.start() + 1:] if cut else shape)
        item["back"] = len(shape) - cut.start() - 1 if cut else 0
        item["score"] = sum(_frecency(n, last, now) for n, last in uses)
        out.append(item)
    return out


def _routines(log: list, shell: str) -> list[dict]:
    """Tríos de comandos que se escriben seguidos una y otra vez: una rutina."""
    counts: dict[tuple, int] = {}
    for i in range(len(log) - 2):
        a, b, c = log[i], log[i + 1], log[i + 2]
        if b[0] - a[0] > _SEQ_GAP or c[0] - b[0] > _SEQ_GAP:
            continue
        trio = (a[1], b[1], c[1])
        if len(set(trio)) == 3:
            counts[trio] = counts.get(trio, 0) + 1
    joiner = " ; " if shell == "powershell" else " && "
    best = sorted((kv for kv in counts.items() if kv[1] >= _ROUTINE_MIN), key=lambda kv: -kv[1])[:3]
    return [_item(joiner.join(trio), f"rutina · {n} veces seguidas", "routine", label="  →  ".join(trio))
            for trio, n in best]


def _following(entry: dict, now: float) -> list[dict]:
    """Lo que sueles escribir después del último comando (visto al menos dos veces)."""
    log = entry["log"]
    if not log or now - log[-1][0] > _NEXT_WINDOW:
        return []
    last = log[-1][1]
    followers = sorted(entry["next"].get(last, {}).items(), key=lambda kv: -kv[1])
    short = last if len(last) <= 28 else last[:27] + "…"
    return [dict(_item(cmd, f"sueles usarlo tras «{short}» · {n}×", "next"), uses=n)
            for cmd, n in followers[:3] if n >= 2]


def _history(entry: dict, now: float) -> list[dict]:
    ranked = sorted(entry["cmds"].items(), key=lambda kv: -_frecency(kv[1][0], kv[1][1], now))
    return [dict(_item(cmd, f"usado {n} {'vez' if n == 1 else 'veces'} aquí", "history"), uses=n)
            for cmd, (n, _) in ranked[:40]]


def history_log(root: str, limit: int = 200) -> list[dict]:
    """El registro de la carpeta, lo último primero, para el panel de historial."""
    if not root:
        return []
    entry = _entry(_load_history(), root)
    base = Path(root)
    out = []
    for when, cmd, folder in reversed(entry["log"][-limit:]):
        try:
            rel = Path(folder).relative_to(base).as_posix()
        except ValueError:
            rel = folder
        n = entry["cmds"].get(cmd, [0, 0])[0]
        out.append({"command": cmd, "label": cmd, "kind": "log", "when": when,
                    "detail": _hace(when) + (f" · {rel}" if rel not in (".", "") else "")
                              + (f" · {n}×" if n > 1 else "")})
    return out


def first_words(root: str) -> dict[str, int]:
    """Cuántas veces empezó un comando por cada palabra en esa carpeta: lo que ya has
    usado (un alias de tu perfil, un script tuyo) no es un nombre mal escrito."""
    if not root:
        return {}
    salida: dict[str, int] = {}
    for cmd, datos in _entry(_load_history(), root)["cmds"].items():
        palabra = cmd.split(None, 1)[0].lower() if cmd.strip() else ""
        if palabra:
            veces = datos[0] if isinstance(datos, list) and datos and isinstance(datos[0], int) else 1
            salida[palabra] = salida.get(palabra, 0) + veces
    return salida


def _hace(when: float) -> str:
    secs = max(0, time.time() - when)
    if secs < 60:
        return "ahora"
    if secs < 3600:
        return f"hace {int(secs // 60)} min"
    if secs < 86400:
        return f"hace {int(secs // 3600)} h"
    days = int(secs // 86400)
    return "ayer" if days == 1 else f"hace {days} días"


def suggestions(root: str, shell: str = "pwsh") -> list[dict]:
    """Todas las sugerencias de una carpeta: lo que suele venir ahora, rutinas,
    patrones e historia, y luego lo que sale de sus archivos. Sin repetidos."""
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
    now = time.time()
    entry = _entry(_load_history(), root)
    patterns = sorted(_patterns(entry["cmds"], now), key=lambda it: -it["score"])[:5]
    learned = _following(entry, now) + _routines(entry["log"], shell) + patterns + _history(entry, now)
    seen, out = set(), []
    for item in learned + static:
        if item["command"] in seen:
            continue
        seen.add(item["command"])
        out.append(item)
    return out


# ── la sesión anterior de cada carpeta ────────────────────────────────────────
_SESSIONS_FILE = registry.HOME / "terminal_sesiones.json"
_SESSION_LINES = 400
_SESSION_DAYS = 14


def save_session(folder: str, lines: list) -> None:
    """Lo que había en la terminal al cerrar CODE, para reponerlo al volver."""
    save_sessions([{"folder": folder, "lines": lines}])


def save_sessions(items: list) -> None:
    """Todas las terminales al cerrar CODE, en una escritura y en orden: guardadas una a una
    por carpeta, la segunda del mismo proyecto pisaba a la primera y ésta se perdía."""
    nuevas: dict[str, list] = {}
    for item in items:
        folder = str(item.get("folder") or "")
        lines = [str(l) for l in item.get("lines") or []][-_SESSION_LINES:]
        if folder and any(l.strip() for l in lines):
            nuevas.setdefault(_key(folder), []).append({"when": time.time(), "lines": lines})
    if not nuevas:
        return
    data = _read_json(_SESSIONS_FILE)
    data.update(nuevas)
    _write_sessions(data)


def _write_sessions(data: dict) -> None:
    try:
        _SESSIONS_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = _SESSIONS_FILE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, _SESSIONS_FILE)
    except OSError:
        pass


def take_session(folder: str) -> dict:
    """La siguiente sesión guardada de esa carpeta, UNA vez: cuando se acaban, nacen limpias."""
    if not folder:
        return {}
    data = _read_json(_SESSIONS_FILE)
    saved = data.pop(_key(folder), None)
    if isinstance(saved, list):              # una por terminal; la de antes guardaba sólo una
        if len(saved) > 1:
            data[_key(folder)] = saved[1:]
        saved = saved[0] if saved else None
    if saved is None:
        return {}
    _write_sessions(data)
    if not isinstance(saved, dict) or time.time() - float(saved.get("when", 0)) > _SESSION_DAYS * 86400:
        return {}
    when = time.strftime("%d/%m %H:%M", time.localtime(float(saved["when"])))
    return {"when": when, "lines": [str(l) for l in saved.get("lines", [])]}
