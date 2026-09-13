"""
command.py — cómo se declara un comando.

El despachador anterior era un diccionario de nombres a funciones, y cada
función volvía a hacer a mano lo mismo: buscar el `-p` entre los argumentos,
quitarlo de la lista, abrir el índice, comprobar que existía.  Cinco líneas
copiadas quince veces, y quince sitios donde arreglar el mismo fallo.

Aquí un comando declara qué necesita —un proyecto abierto, un archivo elegido—
y lo recibe ya resuelto.  Añadir uno nuevo es escribir una clase y decorarla:
no hay ninguna tabla central que actualizar, que es lo que convierte «añadir»
en «tocar el archivo que ya funcionaba».
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from difflib import get_close_matches

from ..core.analysis import ProjectView
from ..core.store import Repository, registry
from . import console


@dataclass
class Context:
    """Lo que un comando recibe ya masticado."""

    args: list[str]
    project: registry.Project | None = None
    _repo: Repository | None = field(default=None, repr=False)
    _view: ProjectView | None = field(default=None, repr=False)

    @property
    def view(self) -> ProjectView:
        """El proyecto abierto.  Se abre la primera vez que se pide."""
        if self._view is None:
            if self.project is None:
                console.fail("No hay ningún proyecto indexado todavía.\n"
                             "  python chimera.py index C:/ruta/al/proyecto")
            if not self.project.indexed_ok:
                console.fail(
                    f"El índice de «{self.project.name}» no está.\n"
                    f'  python chimera.py index "{self.project.root}"')
            self._repo = Repository(self.project.db_path)
            self._view = ProjectView(self._repo, self.project.name)
        return self._view

    def close(self) -> None:
        if self._repo is not None:
            self._repo.close()
            self._repo = None

    def arg(self, index: int, what: str) -> str:
        if index >= len(self.args):
            console.fail(f"Falta {what}.")
        return self.args[index]

    def file(self, index: int = 0) -> str:
        """El archivo que pide el usuario, buscado con tolerancia.

        Se acepta un trozo del nombre y no la ruta entera: nadie escribe
        `TradingTuff/UI/Charts/ChartWidget.cpp` cuando `chartwidget` basta.  Si
        encaja más de uno se coge el mejor y se avisa de los otros, en vez de
        elegir en silencio.
        """
        needle = self.arg(index, "el archivo")
        hits = self.view.find(needle)
        if not hits:
            console.fail(f"Nada que se parezca a «{needle}».")
        if len(hits) > 1:
            others = ", ".join(h.name for h in hits[1:5])
            console.note(f"({len(hits) - 1} más encajan: {others})")
        return hits[0].path


class Command(ABC):
    """Un comando de la línea de órdenes."""

    name: str = ""
    usage: str = ""
    summary: str = ""
    needs_project: bool = True

    @abstractmethod
    def run(self, ctx: Context) -> int | None:
        ...


@dataclass
class Registry:
    """El catálogo de comandos.  Abierto a extensión, cerrado a modificación."""

    commands: dict[str, Command] = field(default_factory=dict)

    def register(self, command_class: type[Command]) -> type[Command]:
        instance = command_class()
        self.commands[instance.name] = instance
        return command_class

    def get(self, name: str) -> Command | None:
        if name in self.commands:
            return self.commands[name]
        # Un prefijo sin ambigüedad vale: `chimera estruc` es `estructura`.
        matches = [c for n, c in self.commands.items() if n.startswith(name)]
        return matches[0] if len(matches) == 1 else None

    def suggest(self, name: str) -> str:
        """El comando más parecido a lo que se ha escrito mal.

        Con `difflib`, que compara SECUENCIAS.  Comparando conjuntos de letras
        —que es lo que había— «comandoinventado» se parecía muchísimo a
        «impacto» porque comparten casi todas las letras, y la sugerencia
        despistaba más que callarse.
        """
        matches = get_close_matches(name, list(self.commands), n=1, cutoff=0.6)
        return matches[0] if matches else ""

    def __iter__(self):
        return iter(self.commands.values())


REGISTRY = Registry()
command = REGISTRY.register


def resolve_project(argv: list[str]) -> tuple[registry.Project | None, list[str]]:
    """Separa `-p <proyecto>` del resto de los argumentos.

    Se hace una vez, aquí, y no dentro de cada comando.  Antes cada uno lo
    buscaba por su cuenta y luego volvía a recorrer la lista para quitarlo, así
    que un comando que se olvidara del segundo paso recibía «-p» como si fuera
    un nombre de archivo.
    """
    rest: list[str] = []
    wanted: str | None = None
    skip = False
    for index, argument in enumerate(argv):
        if skip:
            skip = False
            continue
        if argument in ("-p", "--proyecto"):
            if index + 1 >= len(argv):
                console.fail("Falta el nombre del proyecto después de -p.")
            wanted = argv[index + 1]
            skip = True
            continue
        rest.append(argument)

    if wanted is None:
        return registry.last(), rest
    project = registry.get(wanted)
    if project is None:
        known = ", ".join(p.name for p in registry.all_projects()) or "ninguno"
        console.fail(f"No conozco el proyecto «{wanted}».  Hay: {known}")
    return project, rest


