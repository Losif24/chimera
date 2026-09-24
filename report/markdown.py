"""
markdown.py — el mismo informe, en Markdown, para guardarlo en el repositorio.

Un README a mano envejece en semanas; éste se rehace en un segundo.  Por eso
está pensado para volver a generarse y no para editarse: si algo hay que
cambiar, se cambia el código que lo deduce.

El árbol de carpetas sale plegado dentro de un `<details>`.  Una tabla plana de
doscientos archivos no se lee: el índice cabe en una pantalla y el detalle está
a un clic, sin abrir un solo archivo.
"""
from __future__ import annotations

import re

from .blocks import (Bullets, Document, Fields, Note, Paragraph, Section,
                     Table, Tree, TreeItem)

#: Lo que Markdown se come fuera del código: «__init__.py» salía en negrita y «<enum>» desaparecía.
_ESPECIALES = str.maketrans({"\\": "\\\\", "_": "\\_", "*": "\\*", "<": "&lt;", ">": "&gt;"})

TONE_PREFIX = {
    "info": "",
    "good": "**Bien:** ",
    "warning": "**Ojo:** ",
    "danger": "**Aviso:** ",
}


class MarkdownRenderer:
    """Convierte un informe en Markdown de GitHub."""

    def __init__(self, base_level: int = 1):
        self.base_level = base_level
        self._out: list[str] = []

    def render(self, document: Document) -> str:
        self._out = []
        self._line(f"{'#' * self.base_level} {escapar(document.title)}")
        self._line("")
        if document.subtitle:
            self._line(f"> {escapar(document.subtitle)}")
            self._line("")
        for section in document.sections:
            section.accept(self)
        return "\n".join(self._out).rstrip() + "\n"

    def seccion(self, block: Section) -> str:
        """Un apartado suelto, sin el título del informe: una celda de Markdown de un cuaderno."""
        self._out = []
        block.accept(self)
        return "\n".join(self._out).strip() + "\n"

    # ── bloques ─────────────────────────────────────────────────────────────
    def section(self, block: Section) -> None:
        hashes = "#" * min(6, self.base_level + block.level)
        self._line(f"{hashes} {escapar(block.title)}")
        self._line("")
        if block.subtitle:
            self._line(f"*{escapar(block.subtitle)}*")
            self._line("")
        for child in block.blocks:
            child.accept(self)

    def paragraph(self, block: Paragraph) -> None:
        self._line(escapar(block.text))
        self._line("")

    def fields(self, block: Fields) -> None:
        if not block.pairs:
            return
        for key, value in block.pairs:
            self._line(f"- **{escapar(key)}** — {escapar(value)}")
        self._line("")

    def bullets(self, block: Bullets) -> None:
        items, rest = block.visible()
        if not items:
            self._line(f"*{escapar(block.empty)}*")
            self._line("")
            return
        for item in items:
            self._line(f"- {escapar(item)}")
        if rest:
            self._line(f"- *… y {rest} más*")
        self._line("")

    def table(self, block: Table) -> None:
        if not block.rows:
            self._line(f"*{block.empty}*")
            self._line("")
            return
        self._line("| " + " | ".join(escapar(h) for h in block.headers) + " |")
        self._line("|" + "|".join(
            "---:" if block.alignment(i) == "right" else "---"
            for i in range(len(block.headers))) + "|")
        for row in block.rows:
            cells = [_escape(row[i] if i < len(row) else "")
                     for i in range(len(block.headers))]
            self._line("| " + " | ".join(cells) + " |")
        self._line("")

    def note(self, block: Note) -> None:
        self._line(f"> {TONE_PREFIX.get(block.tone, '')}{escapar(block.text)}")
        self._line("")

    def tree(self, block: Tree) -> None:
        self._line("```")
        for i, root in enumerate(block.roots):
            self._tree_item(root, "", i == len(block.roots) - 1)
        self._line("```")
        self._line("")

    def _tree_item(self, item: TreeItem, prefix: str, last: bool) -> None:
        elbow = "└─ " if last else "├─ "
        detail = f"   {item.detail}" if item.detail else ""
        self._line(f"{prefix}{elbow}{item.label}{detail}")
        channel = "   " if last else "│  "
        for i, child in enumerate(item.children):
            self._tree_item(child, prefix + channel, i == len(item.children) - 1)

    def _line(self, text: str) -> None:
        if text == "" and self._out and self._out[-1] == "":
            return
        self._out.append(text)


def _escape(text: str) -> str:
    """Una barra vertical dentro de una celda parte la tabla en dos."""
    return escapar(text.replace("|", "·").replace("\n", " "))


def escapar(texto: str) -> str:
    """El texto tal cual en Markdown: lo de fuera de `código` se escapa; lo de dentro, no."""
    trozos = re.split(r"(`[^`]*`)", texto)
    return "".join(t if i % 2 else t.translate(_ESPECIALES) for i, t in enumerate(trozos))
