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

from .blocks import (Bullets, Document, Fields, Note, Paragraph, Section,
                     Table, Tree, TreeItem)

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
        self._line(f"{'#' * self.base_level} {document.title}")
        self._line("")
        if document.subtitle:
            self._line(f"> {document.subtitle}")
            self._line("")
        for section in document.sections:
            section.accept(self)
        return "\n".join(self._out).rstrip() + "\n"

    # ── bloques ─────────────────────────────────────────────────────────────
    def section(self, block: Section) -> None:
        hashes = "#" * min(6, self.base_level + block.level)
        self._line(f"{hashes} {block.title}")
        self._line("")
        if block.subtitle:
            self._line(f"*{block.subtitle}*")
            self._line("")
        for child in block.blocks:
            child.accept(self)

    def paragraph(self, block: Paragraph) -> None:
        self._line(block.text)
        self._line("")

    def fields(self, block: Fields) -> None:
        if not block.pairs:
            return
        for key, value in block.pairs:
            self._line(f"- **{key}** — {value}")
        self._line("")

    def bullets(self, block: Bullets) -> None:
        items, rest = block.visible()
        if not items:
            self._line(f"*{block.empty}*")
            self._line("")
            return
        for item in items:
            self._line(f"- {item}")
        if rest:
            self._line(f"- *… y {rest} más*")
        self._line("")

    def table(self, block: Table) -> None:
        if not block.rows:
            self._line(f"*{block.empty}*")
            self._line("")
            return
        self._line("| " + " | ".join(block.headers) + " |")
        self._line("|" + "|".join(
            "---:" if block.alignment(i) == "right" else "---"
            for i in range(len(block.headers))) + "|")
        for row in block.rows:
            cells = [_escape(row[i] if i < len(row) else "")
                     for i in range(len(block.headers))]
            self._line("| " + " | ".join(cells) + " |")
        self._line("")

    def note(self, block: Note) -> None:
        self._line(f"> {TONE_PREFIX.get(block.tone, '')}{block.text}")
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
    return text.replace("|", "·").replace("\n", " ")
