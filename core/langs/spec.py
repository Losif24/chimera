"""
spec.py — qué es «un lenguaje» para este programa.

Un puñado de expresiones y tres reglas de puntuación.  Nada de lo que hay por
encima —el índice, las convenciones, los papeles, el grafo, el README— sabe en
qué lenguaje está escrito el proyecto: sólo ve importaciones, definiciones y
menciones.  Añadir un lenguaje es añadir una fila, no tocar código.

Lo que NO se hace: resolver módulos como lo haría el intérprete.  `import numpy`
y `from .core import x` se guardan como vienen; el índice ya sabe casar lo que
apunte a un archivo del proyecto y marcar el resto como externo.  Emular la
resolución de siete lenguajes sería un trabajo sin fin para una precisión que
este mapa no necesita.

La novedad frente al diseño anterior es la MÁSCARA: cada lenguaje se compila una
sola vez en una expresión que reconoce de golpe sus comentarios y sus cadenas.
Antes eso era un bucle carácter a carácter en Python puro y se llevaba un tercio
del tiempo de indexado — siete millones de `startswith` para leer un proyecto.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import cached_property

Pattern = re.Pattern[str]

_NON_NEWLINE = re.compile(r"[^\n]")


@dataclass(frozen=True)
class LanguageSpec:
    """La ficha de un lenguaje.  Inmutable: se comparte entre procesos."""

    name: str
    exts: frozenset[str]
    imports: tuple[Pattern, ...] = ()
    defines: tuple[tuple[Pattern, str], ...] = ()
    inheritance: tuple[Pattern, ...] = ()
    line_comment: str = "//"
    block: tuple[str, str] | None = ("/*", "*/")
    quotes: tuple[str, ...] = ('"', "'")
    triple_quotes: tuple[str, ...] = ()
    #: la sangría es la estructura (Python): se lee para colgar cada método de
    #: su clase.  Sin esto `__init__` sale como función suelta del módulo.
    indent_is_structure: bool = False
    #: separador con el que se cuelga un símbolo de su contenedor
    member_sep: str = "::"
    doc_inside: bool = False        # la documentación va DENTRO (Python, Rust, Go)
    #: Con qué separa este lenguaje las partes de una ruta de módulo.
    #:
    #: `import chimera.core.model` y `#include "core/model.hpp"` dicen lo mismo
    #: con distinta puntuación.  Guardando el separador aquí, el que resuelve
    #: los imports no necesita saber en qué lenguaje está escrito nada: pasa
    #: todo a rutas con barras y busca contra los archivos del proyecto.
    module_sep: str = "/"
    #: El archivo que representa a una carpeta entera cuando se la importa.
    #:
    #: `from chimera import core` no apunta a ningún archivo llamado `core`:
    #: apunta a `core/__init__.py`.  Sin esta lista, media docena de imports
    #: perfectamente internos salían como dependencias externas.
    package_files: frozenset[str] = frozenset()
    #: Primeros segmentos que no son una carpeta sino un PUNTO DE PARTIDA, y
    #: desde dónde cuenta cada uno: `-1` la raíz del proyecto, `0` la carpeta de
    #: quien importa, `1` la de encima.
    #:
    #: Es lo que hace legible el `use crate::model` de Rust sin una sola línea
    #: de código dedicada a Rust: `crate` vale lo que en Python vale empezar sin
    #: puntos, y `super` lo que vale un punto de más.
    module_roots: dict[str, int] = field(default_factory=dict)
    #: Si para usar un nombre de otro archivo hay que nombrarlo arriba.
    #:
    #: En casi todos los lenguajes sí: sin un `import`, el nombre no existe.  En
    #: C y C++ no, porque una cabecera arrastra a las que ella incluye y un tipo
    #: puede llegar sin que nadie lo haya pedido — y ahí es justo donde el rastro
    #: de símbolos gana al de includes, porque ve acoplamiento que no aparece en
    #: ninguna línea `#include`.
    explicit_imports: bool = True
    #: El archivo es un tipo con su nombre: en QML `Boton.qml` se usa como
    #: `Boton { }` sin que nada dentro lo declare.
    file_is_type: bool = False
    #: Qué clase de símbolo cuenta en el rastro (vacío = todos).  Desde QML sólo
    #: los tipos: una función de nombre único de otra vista casaba y enredaba 29
    #: archivos en un círculo que no existe (y un `copy` casaba con Python).
    symbol_kinds: frozenset[str] = frozenset()
    #: Lo importado es el nombre de un ARCHIVO, extensión incluida (C y C++): sin ella no es de
    #: casa. `#include <QObject>` acababa en la carpeta `tests/manual/qobject/` y `#include
    #: <algorithm>`, la de la biblioteca estándar, en el `utils/algorithm.h` de Qt Creator.
    includes_files: bool = False

    @cached_property
    def mask(self) -> Pattern:
        """Reconoce comentarios y cadenas de este lenguaje, en una pasada.

        El orden de las alternativas es la lógica entera: las comillas triples
        van antes que las simples o `\"\"\"` se leería como tres cadenas vacías,
        y los bloques van antes que las líneas porque comparten prefijo en
        algunos lenguajes.  Las alternativas sin cerrar terminan en `\\Z`: un
        comentario a medias al final del archivo se traga el resto, que es lo
        que hace el compilador.
        """
        parts: list[str] = []
        for q in self.triple_quotes:
            e = re.escape(q)
            parts.append(rf"{e}[\s\S]*?(?:{e}|\Z)")
        if self.block:
            o, c = re.escape(self.block[0]), re.escape(self.block[1])
            parts.append(rf"{o}[\s\S]*?(?:{c}|\Z)")
        if self.line_comment:
            parts.append(re.escape(self.line_comment) + r"[^\n]*")
        for q in self.quotes:
            e = re.escape(q)
            # Una cadena no cruza el salto de línea.  El diseño anterior sí la
            # dejaba cruzar y una comilla suelta —un apóstrofo en un literal de
            # carácter mal cerrado— se comía medio archivo.
            parts.append(rf"{e}(?:\\.|[^{e}\\\n])*(?:{e}|(?=\n)|\Z)")
        return re.compile("|".join(parts))

    def blank(self, text: str) -> str:
        """Comentarios y cadenas a ESPACIOS, sin mover una sola posición.

        Blanquear en vez de borrar no es un capricho: el texto limpio y el
        original quedan siendo el MISMO mapa, así que se busca la definición en
        uno y se lee el comentario que tiene encima en el otro.  Borrando, los
        desplazamientos dejaban de valer y no había forma de volver atrás a por
        la mejor descripción que existe de una función.

        Los saltos de línea se conservan por el mismo motivo: si no, el número
        de línea de cada símbolo se descuadraría.
        """
        return self.mask.sub(lambda m: _NON_NEWLINE.sub(" ", m.group(0)), text)


@dataclass
class LanguageRegistry:
    """El catálogo de lenguajes, abierto a extensión y cerrado a modificación.

    Registrar un lenguaje nuevo no obliga a tocar este archivo ni ningún otro:
    se llama a `register()` con su ficha.  El resto del programa pregunta por
    extensión y no se entera de cuántos hay.
    """

    _specs: list[LanguageSpec] = field(default_factory=list)
    _by_ext: dict[str, LanguageSpec] = field(default_factory=dict)

    def register(self, spec: LanguageSpec) -> LanguageSpec:
        self._specs.append(spec)
        for ext in spec.exts:
            self._by_ext[ext.lower()] = spec
        return spec

    def of(self, ext: str) -> LanguageSpec | None:
        return self._by_ext.get(ext.lower())

    @property
    def extensions(self) -> frozenset[str]:
        return frozenset(self._by_ext)

    def __iter__(self):
        return iter(self._specs)

    def __len__(self) -> int:
        return len(self._specs)
