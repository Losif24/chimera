"""
report — un informe se construye una vez y se lee en el formato que haga falta.

`as_text` para la terminal y el portapapeles, `as_markdown` para el README.  Los
dos recorren la MISMA estructura, así que una cifra corregida se corrige en los
dos sitios a la vez o en ninguno.
"""
from __future__ import annotations

from . import reports
from .blocks import (Block, Bullets, Document, Fields, Note, Paragraph,
                     Renderer, Section, Table, Tree, TreeItem)
from .markdown import MarkdownRenderer
from .text import TextRenderer


def as_text(document: Document, width: int = 96) -> str:
    return TextRenderer(width=width).render(document)


def as_markdown(document: Document, base_level: int = 1) -> str:
    return MarkdownRenderer(base_level=base_level).render(document)


__all__ = ["reports", "as_text", "as_markdown", "Document", "Section",
           "Paragraph", "Table", "Bullets", "Fields", "Note", "Tree",
           "TreeItem", "Block", "Renderer", "TextRenderer", "MarkdownRenderer"]
