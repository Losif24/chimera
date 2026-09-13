"""
text.py — el informe en texto plano, para la terminal y para el portapapeles.

Las tablas se alinean midiendo las columnas, no poniendo tabuladores: un
tabulador se ve distinto en cada terminal y en cada editor, y una tabla que se
descuadra al pegarla deja de ser una tabla.

Aquí no hay emojis.  Los signos que se usan —flechas, marcas de árbol, puntos
medios— son tipografía: se copian y se pegan en un tíquet, en un commit o en un
correo sin convertirse en un cuadrado, y no le ponen cara de simpático a un
informe que dice que hay diecinueve archivos enredados entre sí.
"""
from __future__ import annotations

from .blocks import (Bullets, Document, Fields, Note, Paragraph, Section,
                     Table, Tree, TreeItem)

RULE = "─"
TONE_MARK = {"info": "·", "warning": "!", "danger": "!!", "good": "✓"}


class TextRenderer:
    """Convierte un informe en texto plano alineado."""

    def __init__(self, width: int = 96, indent: str = "  "):
        self.width = width
        self.indent = indent
        self._out: list[str] = []

    # ── entrada ─────────────────────────────────────────────────────────────
    def render(self, document: Document) -> str:
        self._out = []
        self._line(document.title.upper())
        self._line(RULE * min(self.width, max(24, len(document.title) + 8)))
        if document.subtitle:
            self._line(document.subtitle)
        self._line("")
        for section in document.sections:
            section.accept(self)
        return "\n".join(self._out).rstrip() + "\n"

    # ── bloques ─────────────────────────────────────────────────────────────
    def section(self, block: Section) -> None:
        prefix = "" if block.level <= 1 else self.indent * (block.level - 1)
        marker = "■" if block.level <= 1 else "▸"
        self._line(f"{prefix}{marker} {block.title}")
        if block.subtitle:
            self._line(f"{prefix}{self.indent}{block.subtitle}")
        self._line("")
        for child in block.blocks:
            child.accept(self)
        self._line("")

    def paragraph(self, block: Paragraph) -> None:
        for line in _wrap(block.text, self.width - len(self.indent)):
            self._line(f"{self.indent}{line}")
        self._line("")

    def fields(self, block: Fields) -> None:
        if not block.pairs:
            return
        pad = max(len(k) for k, _ in block.pairs)
        for key, value in block.pairs:
            self._line(f"{self.indent}{key:<{pad}}   {value}")
        self._line("")

    def bullets(self, block: Bullets) -> None:
        items, rest = block.visible()
        if not items:
            self._line(f"{self.indent}{block.empty}")
            self._line("")
            return
        for item in items:
            self._line(f"{self.indent}- {item}")
        if rest:
            self._line(f"{self.indent}  … y {rest} más")
        self._line("")

    def table(self, block: Table) -> None:
        if not block.rows:
            self._line(f"{self.indent}{block.empty}")
            self._line("")
            return
        columns = len(block.headers)
        widths = _fit(block, columns, self.width - len(self.indent))

        self._line(self.indent + "  ".join(
            _pad(h, widths[i], block.alignment(i))
            for i, h in enumerate(block.headers)))
        self._line(self.indent + "  ".join(RULE * w for w in widths))
        for row in block.rows:
            self._line(self.indent + "  ".join(
                _pad(_clip(row[i] if i < len(row) else "", widths[i]),
                     widths[i], block.alignment(i))
                for i in range(columns)).rstrip())
        self._line("")

    def note(self, block: Note) -> None:
        mark = TONE_MARK.get(block.tone, "·")
        lines = _wrap(block.text, self.width - len(self.indent) - 4)
        self._line(f"{self.indent}{mark} {lines[0]}")
        for extra in lines[1:]:
            self._line(f"{self.indent}  {extra}")
        self._line("")

    def tree(self, block: Tree) -> None:
        for i, root in enumerate(block.roots):
            self._tree_item(root, "", i == len(block.roots) - 1)
        self._line("")

    def _tree_item(self, item: TreeItem, prefix: str, last: bool) -> None:
        """Dibuja una rama y se llama a sí misma para las de abajo.

        El prefijo que se pasa hacia abajo es el de arriba más el trozo de
        canal que corresponda: una barra si quedan hermanos por debajo, un
        hueco si éste era el último.  Así las líneas verticales se cierran
        solas cuando la rama se acaba, sin tener que llevar la cuenta.
        """
        elbow = "└─ " if last else "├─ "
        detail = f"   {item.detail}" if item.detail else ""
        self._line(f"{self.indent}{prefix}{elbow}{item.label}{detail}")
        channel = "   " if last else "│  "
        for i, child in enumerate(item.children):
            self._tree_item(child, prefix + channel, i == len(item.children) - 1)

    # ── utilidades ──────────────────────────────────────────────────────────
    def _line(self, text: str) -> None:
        if text == "" and self._out and self._out[-1] == "":
            return                      # nunca dos líneas en blanco seguidas
        self._out.append(text)


MIN_COLUMN = 6


def _fit(block: Table, columns: int, budget: int) -> list[int]:
    """Reparte el ancho disponible entre las columnas.

    Una tabla que se sale del ancho deja de ser una tabla: al pegarla, el
    terminal la parte por donde le da la gana y las filas dejan de estar unas
    debajo de otras.  Así que cuando no cabe, se recorta — y se recorta la
    columna MÁS ANCHA, una y otra vez, hasta que entra.  Encoger todas por igual
    castigaría a la columna de números, que ya cabía, para salvar dos caracteres
    de la de descripciones, que es la que sobra.
    """
    widths = [len(h) for h in block.headers]
    for row in block.rows:
        for i in range(columns):
            cell = row[i] if i < len(row) else ""
            widths[i] = max(widths[i], len(cell))

    separators = 2 * (columns - 1)
    while sum(widths) + separators > budget:
        widest = max(range(columns), key=lambda i: widths[i])
        if widths[widest] <= MIN_COLUMN:
            break
        widths[widest] -= 1
    return widths


def _clip(text: str, width: int) -> str:
    if len(text) <= width:
        return text
    return text[:max(1, width - 1)] + "…"


def _pad(text: str, width: int, alignment: str) -> str:
    return text.rjust(width) if alignment == "right" else text.ljust(width)


def _wrap(text: str, width: int) -> list[str]:
    """Corta por palabras.  Sin `textwrap` porque hace falta respetar los saltos
    que ya trae el texto: un párrafo de dos frases separadas a propósito no se
    vuelve a juntar."""
    lines: list[str] = []
    for chunk in text.split("\n"):
        current = ""
        for word in chunk.split():
            if current and len(current) + 1 + len(word) > width:
                lines.append(current)
                current = word
            else:
                current = f"{current} {word}".strip()
        lines.append(current)
    return lines or [""]
