"""
diagnostics.py — violaciones de capas y ciclos, en la línea exacta del
archivo que las causa.

No se recalcula nada de lo que ya calculan `capas` y `ciclos`: se reutilizan
tal cual `ProjectView.is_backward` (la misma prueba que usa `Architecture`,
con el signo que costó arreglar una vez — ver `architecture.py`) y
`DependencyGraph.cycles` (los mismos componentes fuertemente conexos que ya
enseña la pestaña Ciclos). Lo único nuevo aquí es la LÍNEA: una arista sólo
sabe «este archivo depende de aquél», no en qué renglón — así que se busca el
texto crudo del import (`Edge.detail`, tal cual se escribió) o el nombre
suelto de un símbolo dentro del propio archivo, el mismo truco de
`references.py` para «buscar referencias», aplicado aquí a una arista en vez
de a un nombre.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from ..model import EdgeKind
from .graph import STRUCTURAL


@dataclass(slots=True)
class Diagnostic:
    """Un aviso sobre una línea concreta de un archivo."""

    line: int
    kinds: tuple[str, ...]     # ("capa",) · ("ciclo",) · ("capa", "ciclo")
    message: str


@dataclass(slots=True)
class ProjectDiagnostic:
    """Un `Diagnostic`, pero con el archivo delante — para la lista de
    «problemas» de TODO el proyecto, no de uno solo."""

    path: str
    line: int
    kinds: tuple[str, ...]
    message: str


def _read(root: Path, path: str) -> str | None:
    try:
        return (root / path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _line_containing(text: str, needle: str) -> int | None:
    """La primera línea que contiene `needle` tal cual —para el texto crudo
    de un import, que puede llevar puntos, barras o comillas—."""
    if not needle:
        return None
    for lineno, line in enumerate(text.splitlines(), start=1):
        if needle in line:
            return lineno
    return None


def _line_of_word(text: str, word: str) -> int | None:
    """La primera línea donde `word` aparece como palabra suelta —para el
    nombre corto de un símbolo, que sí necesita límites de palabra: sin
    ellos, `Edge` encontraría antes una línea que dice `EdgeKind`."""
    if not word:
        return None
    pattern = re.compile(r"\b" + re.escape(word) + r"\b")
    for lineno, line in enumerate(text.splitlines(), start=1):
        if pattern.search(line):
            return lineno
    return None


def file_diagnostics(view, path: str) -> list[Diagnostic]:
    """Violaciones de capas y ciclos que salen de ESTE archivo, con línea.

    A lo sumo un `Diagnostic` por línea: si una misma arista es a la vez
    violación de capas Y parte de un ciclo —pasa, sobre todo en ciclos entre
    capas—, sale una sola vez con las dos razones juntas, no un aviso
    duplicado.
    """
    row = view.by_path.get(path)
    if row is None:
        return []
    text = _read(view.root, path)
    if text is None:
        return []

    my_cycle = next((c for c in view.graph.cycles if path in c.members), None)

    by_line: dict[int, list[tuple[str, str]]] = {}
    for edge in view.repo.edges(STRUCTURAL):
        if edge.src != path or not edge.resolved:
            continue
        target = view.by_path.get(edge.dst)
        reasons: list[tuple[str, str]] = []
        if target is not None and view.is_backward(edge.src, edge.dst):
            reasons.append(("capa", f"contra el orden de capas: "
                                    f"{row.layer} depende de {target.layer}"))
        if my_cycle is not None and edge.dst in my_cycle.members:
            dst_name = target.name if target is not None else edge.dst
            reasons.append(("ciclo", f"ciclo con {dst_name}"))
        if not reasons:
            continue

        finder = _line_containing if edge.kind is EdgeKind.INCLUDE else _line_of_word
        lineno = finder(text, edge.detail)
        if lineno is None:
            continue
        by_line.setdefault(lineno, []).extend(reasons)

    out = []
    for lineno in sorted(by_line):
        entries = by_line[lineno]
        kinds = tuple(dict.fromkeys(kind for kind, _msg in entries))
        message = "; ".join(msg for _kind, msg in entries)
        out.append(Diagnostic(line=lineno, kinds=kinds, message=message))
    return out


def project_diagnostics(view) -> list[ProjectDiagnostic]:
    """Cada aviso de capas/ciclos de TODO el proyecto, no sólo de un
    archivo — para el panel de «problemas».

    Recorre `file_diagnostics` archivo a archivo en vez de fundir la
    lógica en un único paso por las aristas: a las escalas donde este
    programa ya se mide en milisegundos (ver «Rendimiento» en el README —
    248 archivos, 128 000 líneas, resumen completo en 70 ms), un recorrido
    de más no se nota, y evita mantener dos caminos que calculen la misma
    violación de dos formas que se puedan desalinear.
    """
    out = []
    for row in view.files:
        for d in file_diagnostics(view, row.path):
            out.append(ProjectDiagnostic(path=row.path, line=d.line,
                                         kinds=d.kinds, message=d.message))
    return out
