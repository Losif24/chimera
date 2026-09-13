"""
blocks.py — un informe es una ESTRUCTURA, no una cadena de texto.

La regla de la casa no cambia: cualquier cosa que se vea en la ventana se puede
copiar como texto.  Un informe que sólo existe como píxeles no se puede pegar en
un tíquet, ni en un commit, ni mandárselo a nadie — y entonces se vuelve a
escribir a mano, que es donde se cuelan los errores.

Lo que cambia es cómo se consigue.  Antes cada informe se escribía dos veces:
una en texto plano para la terminal y otra en Markdown para el README, con las
mismas cifras sacadas de los mismos sitios.  Dos copias que se separan a la
tercera semana — una arreglada y la otra no.

Aquí el informe se construye UNA vez como estructura —secciones, tablas, listas,
avisos— y quien lo quiere ver elige el formato.  Añadir HTML o JSON mañana es
escribir un visitante nuevo, no volver a escribir los informes.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


class Block(Protocol):
    """Cualquier cosa que un informe puede contener."""

    def accept(self, visitor: Renderer) -> None: ...


class Renderer(Protocol):
    """Quien sabe convertir bloques en algo que se lee."""

    def paragraph(self, block: Paragraph) -> None: ...
    def table(self, block: Table) -> None: ...
    def bullets(self, block: Bullets) -> None: ...
    def fields(self, block: Fields) -> None: ...
    def note(self, block: Note) -> None: ...
    def tree(self, block: Tree) -> None: ...
    def section(self, block: Section) -> None: ...


@dataclass
class Paragraph:
    """Texto corrido.  Explica; no enumera."""

    text: str

    def accept(self, visitor: Renderer) -> None:
        visitor.paragraph(self)


@dataclass
class Table:
    """Filas con cabecera.  `align` dice qué columnas van a la derecha."""

    headers: list[str]
    rows: list[list[str]] = field(default_factory=list)
    align: list[str] = field(default_factory=list)
    empty: str = "(ninguno)"

    def accept(self, visitor: Renderer) -> None:
        visitor.table(self)

    def alignment(self, column: int) -> str:
        return self.align[column] if column < len(self.align) else "left"


@dataclass
class Bullets:
    """Una lista.  `limit` recorta y DICE cuánto se ha dejado fuera, porque
    cortar en seco hace creer que eso es todo lo que hay."""

    items: list[str] = field(default_factory=list)
    empty: str = "(ninguno)"
    limit: int = 0

    def accept(self, visitor: Renderer) -> None:
        visitor.bullets(self)

    def visible(self) -> tuple[list[str], int]:
        if self.limit and len(self.items) > self.limit:
            return self.items[:self.limit], len(self.items) - self.limit
        return list(self.items), 0


@dataclass
class Fields:
    """Pares nombre/valor: la ficha de algo."""

    pairs: list[tuple[str, str]] = field(default_factory=list)

    def accept(self, visitor: Renderer) -> None:
        visitor.fields(self)


@dataclass
class Note:
    """Un aviso.  `tone` no pinta: dice de qué tipo es lo que se está diciendo."""

    text: str
    tone: str = "info"          # info | warning | danger | good

    def accept(self, visitor: Renderer) -> None:
        visitor.note(self)


@dataclass
class TreeItem:
    """Un nodo del árbol.  Se dibuja recursivamente."""

    label: str
    detail: str = ""
    children: list[TreeItem] = field(default_factory=list)
    kind: str = ""


@dataclass
class Tree:
    """Una jerarquía.  El único bloque que no es plano, y por eso existe."""

    roots: list[TreeItem] = field(default_factory=list)

    def accept(self, visitor: Renderer) -> None:
        visitor.tree(self)


@dataclass
class Section:
    """Un apartado con título.  Puede contener otros apartados: la anidación es
    lo que permite que «Estructura» tenga dentro una carpeta por sección sin que
    el informe tenga que saber cuántas hay."""

    title: str
    blocks: list[Block] = field(default_factory=list)
    subtitle: str = ""
    level: int = 1

    def add(self, block: Block) -> Section:
        self.blocks.append(block)
        return self

    def accept(self, visitor: Renderer) -> None:
        visitor.section(self)


@dataclass
class Document:
    """El informe entero."""

    title: str
    subtitle: str = ""
    sections: list[Section] = field(default_factory=list)

    def section(self, title: str, subtitle: str = "", level: int = 1) -> Section:
        created = Section(title=title, subtitle=subtitle, level=level)
        self.sections.append(created)
        return created

    def render(self, renderer: DocumentRenderer) -> str:
        return renderer.render(self)


class DocumentRenderer(Protocol):
    def render(self, document: Document) -> str: ...
