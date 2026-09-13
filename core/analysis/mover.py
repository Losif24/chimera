"""
mover.py — mover un archivo a otra capa, reescribiendo sólo los imports que
se pueden reescribir con confianza.

Sólo dos estilos de import se tocan solos: el relativo con puntos (Python:
`.util`, `..core.model`) y el relativo con barras (`./utils`, `../lib/x` —
JS/TS y parecidos). Los dos son los únicos casos donde la ruta nueva sale de
pura aritmética de carpetas, sin ambigüedad: cuántos niveles hay que subir
desde quien importa hasta un ancestro común con el archivo, y qué queda
después de ahí — exactamente lo que `resolve.py` deshace al LEER un import,
hecho aquí al revés para ESCRIBIR uno.

Todo lo demás —imports absolutos (`core.util`, casados por el final de la
ruta), `crate::`/`use` con raíces con nombre, menciones por archivo en un
`.vcxproj`— se deja para revisar A MANO. Reescribirlos bien exigiría saber
cosas que este programa no tiene por qué saber —las rutas de include de un
compilador, el `Cargo.toml` de un paquete—, y adivinar mal aquí no produce
un informe equivocado: produce código que deja de compilar. Se prefiere una
lista corta de «revisa esto tú» a un `import` roto que nadie pidió.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from posixpath import dirname

from ..langs import of as language_of
from ..model import EdgeKind
from ..store.repository import GENERIC_NAMES


@dataclass(slots=True)
class ImportRewrite:
    """Una línea que sí se sabe reescribir con confianza."""

    path: str
    line: int
    before: str
    after: str


@dataclass(slots=True)
class MovePlan:
    ok: bool
    error: str = ""
    old_path: str = ""
    new_path: str = ""
    rewrites: tuple[ImportRewrite, ...] = ()
    #: archivos que mencionan el que se mueve y NO se tocan — hay que
    #: revisarlos a mano después de mover.
    manual: tuple[str, ...] = ()


@dataclass(slots=True)
class MoveResult:
    ok: bool
    error: str = ""
    old_path: str = ""
    new_path: str = ""
    changed_paths: tuple[str, ...] = ()
    manual: tuple[str, ...] = ()


def _read(root: Path, path: str) -> str | None:
    try:
        return (root / path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _route(path: str) -> str:
    """La ruta sin extensión, tal como la usa `resolve.py` para casar
    imports — `core/util.py` → `core/util`."""
    name = path.rsplit("/", 1)[-1]
    dot = name.rfind(".")
    if dot <= 0:
        return path
    return path[:-(len(name) - dot)]


def _spec_of(path: str):
    name = path.rsplit("/", 1)[-1]
    dot = name.rfind(".")
    if dot <= 0:
        return None
    return language_of(name[dot:])


def _climb_and_segments(from_dir: str, to_route: str) -> tuple[int, list[str]]:
    """Cuántos niveles hay que subir desde `from_dir` para llegar a un
    ancestro común con `to_route`, y qué segmentos quedan detrás de ahí.
    """
    from_parts = [p for p in from_dir.split("/") if p]
    to_parts = [p for p in to_route.split("/") if p]
    i = 0
    while i < len(from_parts) and i < len(to_parts) and from_parts[i] == to_parts[i]:
        i += 1
    return len(from_parts) - i, to_parts[i:]


def _new_dotted(from_dir: str, to_route: str) -> str:
    """`from . import x` es un punto = «mi propia carpeta»; cada nivel de
    más que hay que subir añade un punto — el inverso exacto de
    `resolve.py::ImportResolver._relative_route`."""
    climb, remainder = _climb_and_segments(from_dir, to_route)
    return "." * (climb + 1) + ".".join(remainder)


def _new_pathlike(from_dir: str, to_route: str) -> str:
    climb, remainder = _climb_and_segments(from_dir, to_route)
    if climb == 0:
        return "./" + "/".join(remainder)
    return "../" * climb + "/".join(remainder)


def _rewrite(raw: str, spec, from_dir: str, to_route: str) -> str | None:
    """La nueva forma de `raw`, escrita desde `from_dir` hacia `to_route` —
    o `None` si el estilo no es de los dos que se reescriben con confianza.
    """
    if raw.startswith(("./", "../")):
        return _new_pathlike(from_dir, to_route)
    sep = spec.module_sep if spec is not None else "/"
    if sep == "." and raw.startswith("."):
        return _new_dotted(from_dir, to_route)
    return None


def _line_rewrite(view, file_path: str, old_raw: str, new_raw: str
                  ) -> ImportRewrite | None:
    text = _read(view.root, file_path)
    if text is None:
        return None
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if old_raw in line:
            return ImportRewrite(path=file_path, line=i + 1, before=line,
                                 after=line.replace(old_raw, new_raw, 1))
    return None


def move_plan(view, path: str, new_layer: str) -> MovePlan:
    """Lo que cambiaría al mover `path` a la capa `new_layer`. No escribe
    nada — ni el archivo movido ni ningún import—.
    """
    row = view.by_path.get(path)
    if row is None:
        return MovePlan(False, f"«{path}» no está en el índice.")
    new_layer = new_layer.strip().strip("/")
    if not new_layer:
        return MovePlan(False, "Hace falta el nombre de la capa de destino.")
    if new_layer == row.layer:
        return MovePlan(False, f"«{path}» ya está en la capa «{new_layer}».")

    parts = path.split("/", 1)
    rest = parts[1] if len(parts) > 1 else parts[0]
    new_path = f"{new_layer}/{rest}"
    if new_path in view.by_path:
        return MovePlan(False, f"Ya existe un archivo en «{new_path}».")

    new_route = _route(new_path)
    new_dir = dirname(new_path)
    is_package_index = path.rsplit("/", 1)[-1] in GENERIC_NAMES

    rewrites: list[ImportRewrite] = []
    manual: set[str] = set()

    if is_package_index:
        # `__init__.py` y compañía representan a la CARPETA al importarse,
        # no a sí mismos — reescribir esto bien exige saber si el import
        # apuntaba al paquete o a un archivo suelto dentro, y esa distinción
        # se pierde en cuanto se mira sólo la arista. Mejor no adivinar.
        manual |= {e.src for e in view.repo.edges((EdgeKind.INCLUDE,))
                  if e.dst == path and e.resolved and e.src != path}
    else:
        for edge in view.repo.edges((EdgeKind.INCLUDE,)):
            if edge.dst != path or not edge.resolved or edge.src == path:
                continue
            new_raw = _rewrite(edge.detail, _spec_of(edge.src),
                               dirname(edge.src), new_route)
            rewrite = (_line_rewrite(view, edge.src, edge.detail, new_raw)
                      if new_raw is not None else None)
            if rewrite is None:
                manual.add(edge.src)
            else:
                rewrites.append(rewrite)

    # los propios imports del archivo que se mueve: su carpeta cambió, así
    # que los relativos que tuviera hay que recalcularlos igual.
    spec = _spec_of(path)
    for edge in view.repo.imports_of(path):
        if not edge.resolved:
            continue
        new_raw = _rewrite(edge.detail, spec, new_dir, _route(edge.dst))
        rewrite = (_line_rewrite(view, path, edge.detail, new_raw)
                  if new_raw is not None else None)
        if rewrite is None:
            manual.add(path)
        else:
            rewrites.append(rewrite)

    # menciones por nombre de archivo (`.vcxproj` y compañía): nunca se
    # reescriben solas, su sintaxis no es la de un import.
    manual |= {e.src for e in view.repo.edges((EdgeKind.NAME,)) if e.dst == path}

    return MovePlan(True, old_path=path, new_path=new_path,
                    rewrites=tuple(rewrites), manual=tuple(sorted(manual)))


def apply_move(view, path: str, new_layer: str) -> MoveResult:
    """Calcula el plan y lo ejecuta: escribe el archivo en su ruta nueva
    —con sus propios imports ya corregidos—, borra el viejo, y reescribe
    el import de cada archivo afectado.

    Cada escritura pasa por un temporal + `os.replace()`, igual que
    `references.py::apply_rename` — el mismo motivo: que ningún archivo se
    quede a medias si algo falla al escribir.  Si el archivo movido ya no
    coincide exactamente con lo que vio la vista previa —alguien lo tocó
    mientras tanto—, se para ahí sin escribir nada más y se dice
    exactamente qué se llegó a hacer: mejor un aviso que un `import` roto.
    """
    plan = move_plan(view, path, new_layer)
    if not plan.ok:
        return MoveResult(False, plan.error)

    original = _read(view.root, path)
    if original is None:
        return MoveResult(False, f"No se ha podido leer «{path}».")

    own_rewrites = [r for r in plan.rewrites if r.path == path]
    new_text = original
    for r in own_rewrites:
        if r.before not in new_text:
            return MoveResult(False, f"«{path}» cambió justo antes de "
                                     f"mover — no se ha tocado nada.")
        new_text = new_text.replace(r.before, r.after, 1)

    destino_nuevo = view.root / plan.new_path
    destino_nuevo.parent.mkdir(parents=True, exist_ok=True)
    tmp_nuevo = destino_nuevo.with_name(destino_nuevo.name + ".chimera-tmp")
    try:
        with open(tmp_nuevo, "w", encoding="utf-8", newline="") as handle:
            handle.write(new_text)
        os.replace(tmp_nuevo, destino_nuevo)
    except OSError as error:
        try:
            tmp_nuevo.unlink(missing_ok=True)
        except OSError:
            pass
        return MoveResult(False, f"Fallo al escribir {plan.new_path}: {error}")

    try:
        (view.root / path).unlink()
    except OSError as error:
        return MoveResult(False, f"Se escribió {plan.new_path} pero no se "
                                 f"pudo borrar {path}: {error}. Revísalo a "
                                 f"mano: puede que el archivo esté duplicado.",
                          old_path=path, new_path=plan.new_path,
                          changed_paths=(plan.new_path,), manual=plan.manual)

    changed = [plan.new_path]
    for r in plan.rewrites:
        if r.path == path:
            continue
        text = _read(view.root, r.path)
        if text is None or r.before not in text:
            return MoveResult(
                False, f"El archivo se movió, pero «{r.path}» cambió entre "
                       f"la vista previa y ahora — no se ha tocado, "
                       f"revísalo a mano.",
                old_path=path, new_path=plan.new_path,
                changed_paths=tuple(changed),
                manual=plan.manual + (r.path,))
        updated = text.replace(r.before, r.after, 1)
        destino = view.root / r.path
        tmp = destino.with_name(destino.name + ".chimera-tmp")
        try:
            with open(tmp, "w", encoding="utf-8", newline="") as handle:
                handle.write(updated)
            os.replace(tmp, destino)
        except OSError as error:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            return MoveResult(
                False, f"El archivo se movió, pero falló al actualizar "
                       f"{r.path}: {error}",
                old_path=path, new_path=plan.new_path,
                changed_paths=tuple(changed), manual=plan.manual)
        changed.append(r.path)

    return MoveResult(True, old_path=path, new_path=plan.new_path,
                      changed_paths=tuple(changed), manual=plan.manual)
