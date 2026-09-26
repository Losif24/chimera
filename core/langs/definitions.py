"""
definitions.py — la tabla de lenguajes.  Una fila por lenguaje.

Las expresiones de C/C++ y de Python vienen del diseño anterior SIN TOCAR, y hay
un motivo para cada una:

- **En C++ una definición no se distingue de una llamada por la sangría.**  Un
  proyecto que mete todo dentro de `namespace x {` escribe `void Clase::metodo()`
  con la misma sangría que `std::sort(...)`.  Lo que las separa es lo que viene
  DETRÁS: la definición lleva cuerpo (`{`, `const`, `:`, `->`, fin de línea) y la
  llamada acaba en `;`.  Y la lista de argumentos no cruza saltos de línea: si
  los cruzaba, una llamada multilínea con lambda dentro alcanzaba la `{` de la
  lambda y se colaba como definición.
- **En Python la sangría SÍ es la estructura.**  Se lee para colgar cada método
  de su clase; sin eso `__init__` sale como una función suelta del módulo.

Cambiar cualquiera de las dos cosas vuelve a romper lo que ya estaba arreglado.
"""
from __future__ import annotations

import re

from .spec import LanguageRegistry, LanguageSpec

REGISTRY = LanguageRegistry()
_r = REGISTRY.register


CPP = _r(LanguageSpec(
    name="C/C++",
    exts=frozenset({".h", ".hpp", ".hh", ".hxx", ".c", ".cc", ".cpp", ".cxx",
                    ".inl", ".ipp"}),
    imports=(re.compile(r'^[ \t]*#\s*include\s*[<"]([^">]+)[">]', re.M),
             # La vista QML que carga (`engine.load("qrc:/Main.qml")`): depende de ella.
             re.compile(r'["\'](?:qrc:)?:?/*((?:[\w.-]+/)*[\w-]+\.qml)["\']')),
    defines=(
        (re.compile(r'\b(?:class|struct)\s+(?:[A-Z_]+_EXPORT\s+)?([A-Za-z_]\w*)\s*'
                    r'(?:final\s*)?(?::[^{;]*)?\{'), "clase"),
        (re.compile(r'\benum\s+(?:class\s+|struct\s+)?([A-Za-z_]\w*)\s*(?::[^{]*)?\{'),
         "enum"),
        (re.compile(r'\busing\s+([A-Za-z_]\w*)\s*='), "alias"),
        (re.compile(r'^[ \t]*namespace\s+([A-Za-z_]\w*)', re.M), "namespace"),
        (re.compile(r"^[ \t]*(?:[A-Za-z_][ \t\w:<>,&*~]{0,70}?[ \t*&])?"
                    r"(?!std\b|QString\b|QVector\b|QList\b)"
                    r"([A-Za-z_]\w*)::([A-Za-z_~]\w*)[ \t]*\([^;{}\n]*?\)[ \t]*"
                    r"(?:const\b|noexcept\b|override\b|final\b|->|:|\{|$)",
                    re.M), "método"),
    ),
    inheritance=(re.compile(r'\b(?:class|struct)\s+(?:[A-Z_]+_EXPORT\s+)?'
                            r'([A-Za-z_]\w*)\s*(?:final\s*)?:\s*([^{;]+)\{'),),
    # En C y C++ un tipo llega sin que nadie lo pida: una cabecera arrastra a
    # las que ella incluye.  Por eso aquí el rastro de símbolos NO se condiciona
    # a que exista el `#include` — es justo donde ve lo que el include no dice.
    explicit_imports=False,
    includes_files=True,
))

PYTHON = _r(LanguageSpec(
    name="Python",
    exts=frozenset({".py", ".pyw", ".pyi"}),
    imports=(re.compile(r'^[ \t]*import\s+([A-Za-z_][\w.]*)', re.M),
             re.compile(r'^[ \t]*from\s+([.\w]+)\s+import', re.M),
             # También los NOMBRES importados, pero COLGADOS DE SU MÓDULO.
             #
             # `from . import roles` no dice ninguna ruta, y el nombre suelto
             # `roles` no se distingue de un símbolo cualquiera.  Con dos
             # grupos el escáner los une —`.roles`— y entonces o existe ese
             # archivo o no existe: `from dataclasses import field` produce
             # `dataclasses.field`, que no encaja con nada y no inventa nada.
             re.compile(r'^[ \t]*from\s+([.\w]+)\s+import\s+\(?\s*([\w, \t]+)',
                        re.M),
             # La vista QML que carga (`QML_DIR / "Main.qml"`): depende de ella.
             re.compile(r'["\'](?:qrc:)?:?/*((?:[\w.-]+/)*[\w-]+\.qml)["\']')),
    defines=((re.compile(r'^[ \t]*class\s+([A-Za-z_]\w*)', re.M), "clase"),
             (re.compile(r'^[ \t]*(?:async\s+)?def\s+([A-Za-z_]\w*)', re.M),
              "función")),
    inheritance=(re.compile(r'^[ \t]*class\s+([A-Za-z_]\w*)\s*\(\s*([^)]+)\s*\):',
                            re.M),),
    line_comment="#", block=None,
    triple_quotes=('"""', "'''"),
    indent_is_structure=True, member_sep=".", doc_inside=True,
    module_sep=".", package_files=frozenset({"__init__.py", "__init__.pyi"}),
))

CSHARP = _r(LanguageSpec(
    name="C#",
    exts=frozenset({".cs"}),
    imports=(re.compile(r'^[ \t]*using\s+(?:static\s+)?([A-Za-z_][\w.]*)\s*;', re.M),),
    defines=((re.compile(r'\b(?:class|struct|interface|record)\s+([A-Za-z_]\w*)'),
              "clase"),
             (re.compile(r'\benum\s+([A-Za-z_]\w*)'), "enum"),
             (re.compile(r'\bnamespace\s+([A-Za-z_][\w.]*)'), "namespace")),
    inheritance=(re.compile(r'\b(?:class|struct|record)\s+([A-Za-z_]\w*)\s*:\s*'
                            r'([^{;]+)\{'),),
    module_sep=".",
))

JSTS = _r(LanguageSpec(
    name="JavaScript/TypeScript",
    exts=frozenset({".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}),
    imports=(re.compile(r'^[ \t]*import\s+[^;]*?from\s*[\'"]([^\'"]+)[\'"]', re.M),
             re.compile(r'^[ \t]*import\s*[\'"]([^\'"]+)[\'"]', re.M),
             re.compile(r'require\s*\(\s*[\'"]([^\'"]+)[\'"]\s*\)')),
    defines=((re.compile(r'\b(?:export\s+)?(?:default\s+)?class\s+([A-Za-z_$]\w*)'),
              "clase"),
             (re.compile(r'\b(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_$]\w*)'),
              "función"),
             (re.compile(r'\bexport\s+const\s+([A-Za-z_$]\w*)'), "alias"),
             (re.compile(r'\b(?:type|interface)\s+([A-Za-z_$]\w*)'), "alias")),
    inheritance=(re.compile(r'\bclass\s+([A-Za-z_$]\w*)\s+extends\s+([A-Za-z_$][\w.]*)'),),
    quotes=('"', "'", "`"),
    package_files=frozenset({"index.js", "index.ts", "index.jsx",
                             "index.tsx", "index.mjs", "index.cjs"}),
))

JVM = _r(LanguageSpec(
    name="Java/Kotlin",
    exts=frozenset({".java", ".kt", ".kts"}),
    imports=(re.compile(r'^[ \t]*import\s+([A-Za-z_][\w.]*)', re.M),),
    defines=((re.compile(r'\b(?:data\s+class|enum\s+class|class|interface|object)'
                         r'\s+([A-Za-z_]\w*)'), "clase"),
             (re.compile(r'\bfun\s+([A-Za-z_]\w*)'), "función"),
             (re.compile(r'\bpackage\s+([A-Za-z_][\w.]*)'), "namespace")),
    inheritance=(re.compile(r'\b(?:class|interface)\s+([A-Za-z_]\w*)\s*'
                            r'(?:extends|implements|:)\s*([^{;]+)\{'),),
    triple_quotes=('"""',),
    module_sep=".",
))

GO = _r(LanguageSpec(
    name="Go",
    exts=frozenset({".go"}),
    imports=(re.compile(r'^[ \t]*(?:import\s+)?[\w.]*\s*"([^"]+)"', re.M),),
    defines=((re.compile(r'\btype\s+([A-Za-z_]\w*)\s+(?:struct|interface)'), "clase"),
             (re.compile(r'\bfunc\s+(?:\([^)]*\)\s*)?([A-Za-z_]\w*)'), "función"),
             (re.compile(r'^[ \t]*package\s+([A-Za-z_]\w*)', re.M), "namespace")),
    quotes=('"', "'", "`"), doc_inside=True,
))

RUST = _r(LanguageSpec(
    name="Rust",
    exts=frozenset({".rs"}),
    imports=(re.compile(r'^[ \t]*use\s+([\w:]+)', re.M),
             re.compile(r'^[ \t]*mod\s+(\w+)\s*;', re.M)),
    defines=((re.compile(r'\b(?:struct|enum|trait)\s+([A-Za-z_]\w*)'), "clase"),
             (re.compile(r'\bfn\s+([A-Za-z_]\w*)'), "función")),
    inheritance=(re.compile(r'\bimpl\s+(?:([A-Za-z_]\w*)\s+for\s+)?([A-Za-z_]\w*)'),),
    doc_inside=True,
    module_sep="::",
    package_files=frozenset({"mod.rs", "lib.rs", "main.rs"}),
    module_roots={"crate": -1, "self": 0, "super": 1},
))

SWIFT = _r(LanguageSpec(
    name="Swift",
    exts=frozenset({".swift"}),
    imports=(re.compile(r'^[ \t]*import\s+([A-Za-z_][\w.]*)', re.M),),
    defines=((re.compile(r'\b(?:class|struct|protocol|extension|actor)\s+([A-Za-z_]\w*)'),
              "clase"),
             (re.compile(r'\benum\s+([A-Za-z_]\w*)'), "enum"),
             (re.compile(r'\bfunc\s+([A-Za-z_]\w*)'), "función"),
             (re.compile(r'\btypealias\s+([A-Za-z_]\w*)'), "alias")),
    inheritance=(re.compile(r'\b(?:class|struct|extension)\s+([A-Za-z_]\w*)\s*:\s*'
                            r'([A-Za-z_][\w,\s]*)'),),
    quotes=('"',), triple_quotes=('"""',), doc_inside=True,
    module_sep=".",
))

DART = _r(LanguageSpec(
    name="Dart",
    exts=frozenset({".dart"}),
    imports=(re.compile(r'^[ \t]*(?:import|part|export)\s+[\'"]([^\'"]+)[\'"]', re.M),),
    defines=((re.compile(r'\b(?:abstract\s+)?class\s+([A-Za-z_]\w*)'), "clase"),
             (re.compile(r'\bmixin\s+([A-Za-z_]\w*)'), "clase"),
             (re.compile(r'\benum\s+([A-Za-z_]\w*)'), "enum"),
             (re.compile(r'\btypedef\s+([A-Za-z_]\w*)'), "alias")),
    inheritance=(re.compile(r'\bclass\s+([A-Za-z_]\w*)\s+(?:extends|implements|with)'
                            r'\s+([A-Za-z_][\w,\s<>]*)'),),
    triple_quotes=('"""', "'''"), doc_inside=True,
))

PHP = _r(LanguageSpec(
    name="PHP",
    exts=frozenset({".php"}),
    imports=(re.compile(r'^[ \t]*(?:use|require|require_once|include|include_once)'
                        r'\s+[\'"]?([\w\\/.]+)', re.M),),
    defines=((re.compile(r'\b(?:class|interface|trait)\s+([A-Za-z_]\w*)'), "clase"),
             (re.compile(r'\bfunction\s+([A-Za-z_]\w*)'), "función"),
             (re.compile(r'\bnamespace\s+([A-Za-z_][\w\\]*)'), "namespace")),
    inheritance=(re.compile(r'\bclass\s+([A-Za-z_]\w*)\s+(?:extends|implements)\s+'
                            r'([A-Za-z_][\w,\s\\]*)'),),
    line_comment="//",
))

QML = _r(LanguageSpec(
    name="QML",
    exts=frozenset({".qml"}),
    # `import "Core.js" as Core` trae un archivo; `import QtQuick.Controls` es de fuera.
    # `import "components"` (una carpeta entera) no se guarda: lo que se usa ya lo dice el tipo.
    imports=(re.compile(r'^[ \t]*import\s+"([^"]+\.(?:m?js|qml))"', re.M),
             re.compile(r'^[ \t]*import\s+([A-Za-z_][\w.]*)', re.M)),
    defines=((re.compile(r'^[ \t]*component\s+([A-Z]\w*)\s*:', re.M), "componente"),
             (re.compile(r'^[ \t]*function\s+([A-Za-z_]\w*)\s*\(', re.M), "función"),
             (re.compile(r'^[ \t]*signal\s+([A-Za-z_]\w*)', re.M), "señal")),
    quotes=('"', "'", "`"),
    # Un `Boton { }` de la misma carpeta llega sin import: el rastro de tipos no se condiciona.
    explicit_imports=False,
    file_is_type=True,
    symbol_kinds=frozenset({"componente"}),
))

RUBY = _r(LanguageSpec(
    name="Ruby",
    exts=frozenset({".rb", ".rake"}),
    imports=(re.compile(r'^[ \t]*require(?:_relative)?\s+[\'"]([^\'"]+)[\'"]', re.M),),
    defines=((re.compile(r'^[ \t]*class\s+([A-Za-z_]\w*)', re.M), "clase"),
             (re.compile(r'^[ \t]*module\s+([A-Za-z_]\w*)', re.M), "namespace"),
             (re.compile(r'^[ \t]*def\s+([A-Za-z_]\w*[?!]?)', re.M), "función")),
    inheritance=(re.compile(r'^[ \t]*class\s+([A-Za-z_]\w*)\s*<\s*([A-Za-z_][\w:]*)',
                            re.M),),
    line_comment="#", block=None,
    indent_is_structure=True, member_sep=".", doc_inside=True,
))

R = _r(LanguageSpec(
    name="R",
    # El registro compara en minúsculas: `.R` y `.r` son la misma.
    exts=frozenset({".r"}),
    # `source("utils.R")` trae un archivo del proyecto; `library(dplyr)` es un paquete de fuera.
    imports=(re.compile(r'\b(?:sys\.)?source\(\s*["\']([^"\']+)["\']'),
             re.compile(r'\b(?:library|require|requireNamespace)\(\s*["\']?([A-Za-z][\w.]*)')),
    defines=((re.compile(r'^[ \t]*`?([A-Za-z.][\w.]*)`?[ \t]*(?:<<?-|=)[ \t]*function\b', re.M), "función"),
             (re.compile(r'\b(?:setClass|setRefClass|R6Class)\(\s*["\']([\w.]+)'), "clase"),
             (re.compile(r'\bsetGeneric\(\s*["\']([\w.]+)'), "función")),
    line_comment="#", block=None,
    quotes=('"', "'", "`"),
    # Lo que define un script lo usa otro que lo cargó antes, sin nombrarlo: como en C.
    explicit_imports=False,
    includes_files=True,
    member_sep="$",
))
