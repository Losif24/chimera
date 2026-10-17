"""
pipeline.py — leer muchos archivos a la vez.

Escanear es trabajo de CPU puro y cada archivo es independiente del resto, así
que reparte perfecto entre núcleos.  Lo único delicado es cuándo NO repartir:
arrancar un proceso en Windows cuesta unas décimas de segundo porque el
intérprete se levanta de cero y vuelve a importar todo.  En un proyecto de
treinta archivos ese arranque se come la ganancia y sale más caro que hacerlo
seguido.  Por eso hay un umbral, y por debajo se trabaja en el propio proceso.

`scan` no importa nada de Qt, ni de la base de datos, ni del registro de
proyectos: por eso los procesos hijos levantan sólo el escáner y no medio
programa.  Esa independencia no es limpieza decorativa, es lo que hace que esto
sea barato.
"""
from __future__ import annotations

import os
from collections.abc import Callable, Iterable
from pathlib import Path

from ..model import FileFacts
from .scanner import scan

#: Por debajo de esto, repartir cuesta más de lo que ahorra.
PARALLEL_THRESHOLD = 90
CHUNK = 12

Progress = Callable[[int, int], None]


def scan_all(paths: Iterable[Path], root: Path, *,
             workers: int | None = None,
             progress: Progress | None = None) -> list[FileFacts]:
    """Los hechos de todos los archivos, en paralelo si compensa."""
    paths = list(paths)
    total = len(paths)
    if workers is None:
        workers = _default_workers(total)

    if workers <= 1:
        return _scan_serial(paths, root, progress)
    try:
        return _scan_parallel(paths, root, workers, progress)
    except (OSError, RuntimeError, ImportError):
        # Si el sistema no deja abrir procesos —permisos, un entorno empotrado,
        # un ejecutable congelado sin soporte de multiproceso— esto sigue siendo
        # correcto, sólo más lento.  Fallar del todo por no poder ir rápido
        # sería cambiar un inconveniente por una avería.
        return _scan_serial(paths, root, progress)


def _default_workers(total: int) -> int:
    if total < PARALLEL_THRESHOLD:
        return 1
    return max(1, min(os.cpu_count() or 1, 8))


def _scan_serial(paths: list[Path], root: Path,
                 progress: Progress | None) -> list[FileFacts]:
    out: list[FileFacts] = []
    for i, path in enumerate(paths, 1):
        facts = scan(path, root)
        if facts is not None:
            out.append(facts)
        if progress is not None:
            progress(i, len(paths))
    return out


def _scan_parallel(paths: list[Path], root: Path, workers: int,
                   progress: Progress | None) -> list[FileFacts]:
    # Aquí y no arriba: `multiprocessing` entero son ~70 ms que cualquiera que importe el
    # escáner (CODE al abrir, sin indexar nada) pagaba sin usarlo.
    from concurrent.futures import ProcessPoolExecutor

    out: list[FileFacts] = []
    # Los grandes primero y de uno en uno: un .cpp de 1 MB tarda 3 s, y si cae al final de un
    # reparto en bloques, todos los núcleos esperan a ése. El orden lo recompone quien llama.
    args = [(str(p), str(root)) for p in sorted(paths, key=_peso, reverse=True)]
    grandes = sum(1 for p in args if _peso(Path(p[0])) > GRANDE)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        pedidos = [pool.submit(_scan_one, a) for a in args[:grandes]]
        for i, facts in enumerate(pool.map(_scan_one, args[grandes:], chunksize=CHUNK), len(pedidos) + 1):
            if facts is not None:
                out.append(facts)
            if progress is not None:
                progress(i, len(args))
        for f in pedidos:
            facts = f.result()
            if facts is not None:
                out.append(facts)
    return out


#: Desde aquí un archivo cuenta como grande para el reparto (bytes).
GRANDE = 150_000


def _peso(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _scan_one(job: tuple[str, str]) -> FileFacts | None:
    """El trabajo de un hijo.  Toma cadenas porque cruzan el proceso más barato
    que un `Path`, que hay que reconstruir al otro lado igualmente."""
    path, root = job
    try:
        return scan(Path(path), Path(root))
    except Exception:
        # Un archivo raro —codificación imposible, permiso denegado a mitad—
        # no puede tumbar el indexado de un proyecto entero.
        return None
