"""
churn.py — cuántas veces ha cambiado cada archivo, según git.

No sale del índice: sale del historial, que es un archivo aparte que el
escáner nunca abre.  Un archivo con fan-in alto es CARO de tocar; uno que
además cambia mucho es CARO Y FRECUENTE — la combinación clásica que dice
dónde se concentra el riesgo de verdad, y que ninguna métrica sacada del
código en un instante puede ver por sí sola.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

#: Se pregunta desde `core.build`, en el hilo del worker de indexado —nunca
#: desde el hilo de la ventana, que es donde vivía antes esta llamada y
#: donde un historial grande la dejaba «no responde» los varios segundos que
#: tarda `git log` en recorrerlo entero (ver `core.analysis.ProjectView.churn`
#: y `core.store.repository.Repository.churn`).  El límite sigue siendo
#: bajo: el indexado entero ya se mide en segundos, y `git log` sobre un
#: historial normal tarda bien por debajo de esto, así que si no lo hace,
#: mejor guardar «sin historial» que dejar el indexado esperando algo que ni
#: siquiera es indispensable.
TIMEOUT_SECONDS = 8

#: Sin esto, cada `git` abre una consola parpadeante: la ventana no tiene
#: consola propia (`console=False`) y Windows le crea una a cada hijo.
_NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0


def git_churn(root: Path) -> dict[str, int]:
    """Cuántos commits ha tocado cada archivo.  `{}` si no hay git que
    preguntar —no es un repositorio, no hay `git` instalado, tarda
    demasiado—: el llamador lo trata como «no se sabe», no como un error.

    `--relative` deja las rutas relativas a `root` y no a la raíz del
    repositorio: hace falta cuando el proyecto indexado es una subcarpeta
    de un repo más grande, que es donde este programa vive la mayor parte
    del tiempo.
    """
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "log", "--pretty=format:",
             "--name-only", "--relative"],
            capture_output=True, text=True, timeout=TIMEOUT_SECONDS,
            encoding="utf-8", errors="replace", creationflags=_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return {}
    if result.returncode != 0:
        return {}
    counts: dict[str, int] = {}
    for line in result.stdout.splitlines():
        path = line.strip().replace("\\", "/")
        if not path:
            continue
        counts[path] = counts.get(path, 0) + 1
    return counts


_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def git_line_changes(root: Path, path: str) -> dict[int, str]:
    """Qué líneas de `path` cambiaron desde el último commit —para la franja
    del margen del editor—. `{}` en cualquier situación sin una respuesta
    segura —sin git, fuera de un repositorio, sin commits todavía, o
    cualquier fallo—: se trata como «no se sabe», igual que `git_churn`,
    nunca como «no ha cambiado nada».

    A diferencia de `git_churn`, esto se pregunta EN CALIENTE —cada vez que
    se abre o se guarda un archivo en el editor, no una vez al indexar—: una
    línea cambiada no es un hecho que se pueda guardar en el índice sin que
    se quede vieja en el siguiente tecleo.
    """
    try:
        tracked = subprocess.run(
            ["git", "-C", str(root), "ls-files", "--error-unmatch", "--", path],
            capture_output=True, timeout=TIMEOUT_SECONDS, creationflags=_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return {}
    if tracked.returncode != 0:
        # Nadie lo seguía todavía: el archivo ENTERO es nuevo, no hay un
        # `git diff` que lo diga línea a línea.
        try:
            total = len((root / path).read_text(encoding="utf-8").splitlines())
        except (OSError, UnicodeDecodeError):
            return {}
        return {line: "added" for line in range(1, total + 1)}

    try:
        result = subprocess.run(
            ["git", "-C", str(root), "diff", "HEAD", "--no-color",
             "--unified=0", "--", path],
            capture_output=True, text=True, timeout=TIMEOUT_SECONDS,
            encoding="utf-8", errors="replace", creationflags=_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return {}
    if result.returncode != 0:
        return {}
    return _parse_hunks(result.stdout)


def _parse_hunks(diff_text: str) -> dict[int, str]:
    """`--unified=0` deja cada tramo cambiado en una sola cabecera
    `@@ -antes,cuenta +ahora,cuenta @@`, sin líneas de contexto alrededor que
    haya que descartar a mano.

    `antes.cuenta == 0` es una inserción pura —nada se borró para que esto
    apareciera—; `ahora.cuenta == 0` es un borrado puro —no queda una línea
    propia en el archivo NUEVO que colorear, así que se marca la que queda
    justo encima del hueco, que es donde cualquier editor pone el aviso—.
    """
    out: dict[int, str] = {}
    for line in diff_text.splitlines():
        match = _HUNK.match(line)
        if not match:
            continue
        old_count = int(match.group(2)) if match.group(2) is not None else 1
        new_start = int(match.group(3))
        new_count = int(match.group(4)) if match.group(4) is not None else 1
        if new_count == 0:
            out[max(1, new_start)] = "removed"
            continue
        state = "added" if old_count == 0 else "modified"
        for lineno in range(new_start, new_start + new_count):
            out[lineno] = state
    return out
