"""
model.py — el vocabulario del programa.  Datos puros, sin comportamiento.

Todo lo demás de `core` habla en estos tipos y en ninguno más.  Están aquí
solos, sin importar nada del proyecto, a propósito: es lo que permite que el
escáner no sepa de bases de datos, que el análisis no sepa de Qt y que la
ventana no sepa de expresiones regulares.  Si un tipo de éstos necesitara
importar un módulo de arriba, la dependencia iría al revés y la separación
sería mentira.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Kind(str, Enum):
    """Qué clase de archivo es, no qué lenguaje habla."""

    SOURCE = "source"       # código: tiene símbolos y dependencias
    BUILD = "build"         # registro: no tiene símbolos, pero NOMBRA archivos


class Role(str, Enum):
    """El papel que juega un archivo, deducido de su contenido.

    Se hereda del diseño anterior sin cambios porque la clasificación por
    pruebas dentro del archivo —y no por la carpeta— sigue siendo correcta.
    Lo que cambia es que ahora es un tipo cerrado y no una cadena suelta: un
    papel mal escrito revienta al instante en vez de propagarse como un papel
    nuevo que no existe.
    """

    ENTRY = "entrada"
    GRAPHIC = "gráfico"
    DATA = "datos"
    STORE = "almacén"
    TYPES = "tipos"
    LOGIC = "lógica"
    BUILD = "registro"
    OTHER = "otro"

    @property
    def zone(self) -> str:
        """El corte gordo, para cuando el papel exacto da igual."""
        return _ZONES[self]


ROLE_ORDER: tuple[Role, ...] = (
    Role.ENTRY, Role.GRAPHIC, Role.DATA, Role.STORE,
    Role.LOGIC, Role.TYPES, Role.BUILD, Role.OTHER,
)

_ZONES: dict[Role, str] = {
    Role.GRAPHIC: "gráfica", Role.ENTRY: "gráfica",
    Role.LOGIC: "lógica", Role.TYPES: "lógica",
    Role.DATA: "infraestructura", Role.STORE: "infraestructura",
    Role.BUILD: "otros", Role.OTHER: "otros",
}

#: En qué orden se enseñan las zonas, de lo que se ve a lo que no.  Vive aquí
#: —al lado de la tabla que las define— y no en el informe que las escribe: en
#: cuanto hubo un SEGUNDO sitio que las ordenaba (las gráficas de `render`),
#: tener el orden escrito dentro de `report/` obligaba a que el dibujo
#: importara al informe para pintar cuatro barras.
ZONE_ORDER: tuple[str, ...] = ("gráfica", "lógica", "infraestructura", "otros")


class EdgeKind(str, Enum):
    """Cómo se enteró el índice de que A depende de B.

    Importa distinguirlas: un `#include` rompe la compilación, un uso de
    símbolo rompe el enlazado y una mención por nombre de archivo rompe el
    ritual del proyecto.  Antes las tres se mezclaban en un `edges()` plano y
    no se podía filtrar por gravedad.
    """

    INCLUDE = "include"     # lo importa explícitamente
    SYMBOL = "símbolo"      # usa algo que el otro define
    NAME = "nombre"         # lo nombra por nombre de archivo (.vcxproj, scripts)


@dataclass(slots=True)
class Symbol:
    """Una cosa declarada en un archivo.

    `doc` es el comentario que la acompaña —encima en C++, dentro en Python—:
    la única descripción que dice el POR QUÉ y no sólo el qué.
    """

    name: str
    kind: str
    line: int = 0
    doc: str = ""
    sig: str = ""
    bases: tuple[str, ...] = ()

    @property
    def short(self) -> str:
        """El nombre sin el envoltorio: `Clase.metodo` → `metodo`."""
        return self.name.rsplit("::", 1)[-1].rsplit(".", 1)[-1]


@dataclass(slots=True)
class FileFacts:
    """Lo que se sabe de un archivo tras leerlo UNA vez.

    Es deliberadamente un saco de hechos y no un objeto con inteligencia: lo
    produce el escáner en un proceso y viaja hasta el que lo guarda, a veces
    cruzando de un proceso a otro.  Todo lo que haga falta deducir se deduce
    después, sobre el índice completo, donde ya se ve el proyecto entero.
    """

    path: str                       # relativa a la raíz, siempre con /
    ext: str
    kind: Kind
    stem: str = ""
    lang: str = ""
    layer: str = "(raíz)"           # carpeta de primer nivel real
    folder: str = "(raíz)"          # carpeta completa: Analysis/Macro
    lines: int = 0
    doc: str = ""                   # primer bloque de comentario del archivo
    role: Role = Role.OTHER
    proof: str = ""                 # por qué se clasificó así
    q_object: bool = False
    imports: tuple[str, ...] = ()
    symbols: tuple[Symbol, ...] = ()
    idents: frozenset[str] = frozenset()
    mentions: frozenset[str] = frozenset()   # nombres de archivo que cita
    bases: tuple[str, ...] = ()
    qualifiers: frozenset[str] = frozenset()  # lo que el código escribe delante de `::`
    adelantadas: frozenset[str] = frozenset()  # `class X;`: tipos que C/C++ declara por adelantado

    @property
    def defines(self) -> tuple[tuple[str, str], ...]:
        return tuple((s.name, s.kind) for s in self.symbols)


@dataclass(slots=True)
class Edge:
    """A depende de B, y por qué vía."""

    src: str
    dst: str
    kind: EdgeKind
    detail: str = ""                # el símbolo concreto, o el include crudo
    resolved: bool = True           # False = apunta fuera del proyecto
    #: False = deducida por parecido (parte del nombre, un símbolo sin su import): «probable».
    seguro: bool = True


@dataclass(slots=True)
class FolderNode:
    """Un nodo del árbol de carpetas.  Se recorre recursivamente.

    El diseño anterior tenía una LISTA plana de carpetas, así que
    `Analysis/Macro` y `Analysis` eran dos cosas sin relación y no había forma
    de plegar, de sumar hacia arriba ni de dibujar la jerarquía.  Un árbol se
    recorre solo; una lista plana hay que reconstruirla en cada sitio que la
    necesite.
    """

    name: str
    path: str
    children: list[FolderNode] = field(default_factory=list)
    files: list[str] = field(default_factory=list)
    # rellenados por el análisis al plegar el árbol de abajo arriba
    total_files: int = 0
    total_lines: int = 0
    roles: dict[Role, int] = field(default_factory=dict)
    depth: int = 0

    def walk(self):
        """Recorrido en profundidad, este nodo primero."""
        yield self
        for child in self.children:
            yield from child.walk()

    def find(self, path: str) -> FolderNode | None:
        """Busca un nodo por ruta, bajando sólo por la rama que puede tenerlo."""
        if self.path == path:
            return self
        for child in self.children:
            if path == child.path or path.startswith(child.path + "/"):
                return child.find(path)
        return None

    @property
    def dominant_role(self) -> Role:
        if not self.roles:
            return Role.OTHER
        return max(self.roles, key=lambda r: (self.roles[r], -ROLE_ORDER.index(r)))
