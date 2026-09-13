"""
hierarchy.py — el árbol de carpetas, construido y plegado recursivamente.

El diseño anterior tenía una LISTA plana de carpetas: `Analysis`,
`Analysis/Macro`, `Analysis/Micro`, cada una por su cuenta.  Con eso no se puede
plegar una rama, ni sumar hacia arriba, ni saber que `Macro` está DENTRO de
`Analysis`.  Y como cada carpeta se resumía sola, «cuántos archivos hay en
Analysis» contestaba sólo los sueltos y se dejaba fuera los de sus hijas.

Aquí el árbol se construye una vez y se pliega **de abajo arriba**: cada nodo
suma lo suyo más lo de sus hijos, y esa suma es recursiva porque el árbol lo es.
Lo mismo vale para la descripción de una carpeta: la de arriba se deduce de las
de abajo.

Una carpeta no la documenta nadie, así que su descripción se DEDUCE de qué papel
domina dentro, cuánto pesa, quién la usa y de qué depende.  Si hay un README
dentro, gana el README: lo escribió una persona.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ..model import FolderNode, Role
from ..store.repository import FileRow

README_NAMES = ("README.md", "readme.md", "README.txt", "LEEME.md", "README.rst")


@dataclass
class FolderInsight:
    """Lo que se puede decir de una carpeta sin que nadie lo haya escrito."""

    node: FolderNode
    readme: str = ""
    uses: list[tuple[str, int]] = field(default_factory=list)
    used_by: list[tuple[str, int]] = field(default_factory=list)
    biggest: FileRow | None = None

    @property
    def zone(self) -> str:
        return self.node.dominant_role.zone

    def describe(self) -> str:
        """Una frase que diga para qué es la carpeta."""
        if self.readme:
            return self.readme
        node = self.node
        mix = ", ".join(
            f"{count} de {role.value}"
            for role, count in sorted(node.roles.items(),
                                      key=lambda kv: -kv[1])[:3])
        text = f"{node.total_files} archivos ({mix}). Zona {self.zone}."
        if self.used_by:
            text += " La usan: " + ", ".join(f for f, _ in self.used_by) + "."
        else:
            text += " No la usa ninguna otra carpeta."
        if self.uses:
            text += " Depende de: " + ", ".join(f for f, _ in self.uses) + "."
        return text


def build_tree(files: list[FileRow]) -> FolderNode:
    """El árbol de carpetas del proyecto, ya plegado.

    Se crean también las carpetas intermedias que no tienen archivos propios:
    si existen `a/b/c.py` y `a/d/e.py` pero nada suelto en `a`, `a` sigue siendo
    un nivel real del proyecto y tiene que estar en el árbol para que la rama se
    pueda plegar por ahí.
    """
    root = FolderNode(name="", path="", depth=0)
    index: dict[str, FolderNode] = {"": root}

    for f in files:
        folder = "" if f.folder in ("", "(raíz)") else f.folder
        _ensure(index, folder).files.append(f.path)

    _fold(root, {f.path: f for f in files})
    return root


def _ensure(index: dict[str, FolderNode], path: str) -> FolderNode:
    """El nodo de una ruta, creando de camino los que falten.

    Recursiva a propósito: crear `a/b/c` es asegurarse de que existe `a/b` y
    colgar `c`, que es la misma operación un nivel más arriba.
    """
    existing = index.get(path)
    if existing is not None:
        return existing
    head, _, name = path.rpartition("/")
    parent = _ensure(index, head)
    node = FolderNode(name=name or path, path=path, depth=parent.depth + 1)
    parent.children.append(node)
    index[path] = node
    return node


def _fold(node: FolderNode, by_path: dict[str, FileRow]) -> None:
    """Suma hacia arriba: cada nodo acumula lo suyo y lo de sus hijos."""
    node.children.sort(key=lambda c: c.name.lower())
    node.files.sort()
    node.total_files = len(node.files)
    node.total_lines = 0
    node.roles = {}
    for path in node.files:
        row = by_path.get(path)
        if row is None:
            continue
        node.total_lines += row.lines
        node.roles[row.role] = node.roles.get(row.role, 0) + 1
    for child in node.children:
        _fold(child, by_path)
        node.total_files += child.total_files
        node.total_lines += child.total_lines
        for role, count in child.roles.items():
            node.roles[role] = node.roles.get(role, 0) + count


def flatten(root: FolderNode, *, skip_empty: bool = True) -> list[FolderNode]:
    """El árbol como lista, en orden de lectura y sin perder la profundidad."""
    return [n for n in root.walk()
            if n.path and (not skip_empty or n.total_files)]


def insight(node: FolderNode, files: dict[str, FileRow],
            folder_of: dict[str, str], edges: list[tuple[str, str]],
            project_root: Path | None = None) -> FolderInsight:
    """El resumen de una carpeta: qué domina, con quién habla y qué pesa.

    Recibe las aristas y el mapa de carpetas ya calculados en lugar de pedirlos.
    No es un detalle: antes cada carpeta se resumía sola y volvía a leer TODAS
    las aristas del proyecto para hacerlo, así que dibujar un árbol de trece
    carpetas leía trece veces la tabla entera.
    """
    # Lo «suyo» incluye lo de sus hijas: si no, preguntar por `Analysis` daría
    # sólo los archivos sueltos y dejaría fuera `Analysis/Macro` entero.
    own = {path for sub in node.walk() for path in sub.files}
    uses: dict[str, int] = {}
    used_by: dict[str, int] = {}
    for src, dst in edges:
        src_folder = folder_of.get(src)
        dst_folder = folder_of.get(dst)
        if src in own and dst not in own and dst_folder:
            uses[dst_folder] = uses.get(dst_folder, 0) + 1
        if dst in own and src not in own and src_folder:
            used_by[src_folder] = used_by.get(src_folder, 0) + 1

    rows = [files[p] for p in own if p in files]
    return FolderInsight(
        node=node,
        readme=_read_readme(project_root, node.path) if project_root else "",
        # Con el mismo peso, por nombre: si no, la lista de vecinas se
        # reordenaba sola y el mismo informe salía distinto dos veces.
        uses=sorted(uses.items(), key=lambda kv: (-kv[1], kv[0]))[:3],
        used_by=sorted(used_by.items(), key=lambda kv: (-kv[1], kv[0]))[:3],
        biggest=max(rows, key=lambda r: r.lines) if rows else None,
    )


def _read_readme(project_root: Path, folder: str) -> str:
    """Si hay un README dentro, manda: lo escribió una persona."""
    base = project_root / folder if folder else project_root
    for name in README_NAMES:
        candidate = base / name
        if not candidate.exists():
            continue
        try:
            text = candidate.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""
        return " ".join(line.strip() for line in text.splitlines()[:6]
                        if line.strip() and not line.startswith("#"))[:300]
    return ""


def dominant_zone(node: FolderNode) -> str:
    return node.dominant_role.zone


def role_mix(node: FolderNode) -> list[tuple[Role, int]]:
    return sorted(node.roles.items(), key=lambda kv: -kv[1])
