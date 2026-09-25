"""
scanner.py — leer un archivo y quedarse con los HECHOS.

No hay parser de verdad aquí, y es una decisión, no una carencia.  Un AST exacto
—libclang, tree-sitter— necesita o los flags de compilación del proyecto o una
gramática por lenguaje que cambia de API entre versiones menores.  Para la
pregunta que hace este programa —quién nombra a quién— no aporta nada que esto
no dé ya, y a cambio se rompe cada vez que alguien mueve una ruta de includes.

Lo que sí se hace con cuidado: quitar comentarios y cadenas ANTES de buscar
menciones.  Sin eso, un nombre citado dentro de un comentario cuenta como uso
real y el grafo se llena de flechas que no existen.

Este módulo no sabe de bases de datos, ni de Qt, ni de proyectos: recibe una
ruta y devuelve un `FileFacts`.  Por eso puede correr en otro proceso sin
arrastrar medio programa detrás, que es lo que permite indexar en paralelo.
"""
from __future__ import annotations

import re
from pathlib import Path

from .. import langs
from ..model import FileFacts, Kind, Symbol
from . import roles
from .source import SourceText

# Archivos donde un proyecto APUNTA sus archivos: no tienen símbolos, pero son
# la mitad del acoplamiento real de cualquier proyecto compilado.
#
# `.txt` NO está, y es a propósito: un log de compilación o un volcado de árbol
# nombran a media base de código igual que un `.vcxproj`, así que por estadística
# son indistinguibles y se colaban como «convención».  Lo que los separa es que
# un sitio de registro se EDITA y un log se genera.  Las excepciones célebres
# —CMakeLists.txt, requirements.txt— entran por nombre, abajo.
BUILD_EXT = frozenset({
    ".vcxproj", ".filters", ".cmake", ".pro", ".pri", ".bat", ".ps1", ".sh",
    ".mk", ".ninja", ".qrc", ".gradle", ".bazel", ".gyp", ".gni", ".gn",
    ".csproj", ".sln", ".pbxproj", ".podspec", ".cabal",
})
BUILD_NAMES = frozenset({
    "cmakelists.txt", "makefile", "package.json", "pyproject.toml", "setup.py",
    "requirements.txt", "cargo.toml", "go.mod", "build.gradle",
    "build.gradle.kts", "pom.xml", "meson.build", "pubspec.yaml", "gemfile",
    "composer.json", "dockerfile",
})

_IDENT = re.compile(r'\b([A-Za-z_]\w{2,})\b')
#: `col::bajo(x)`: el nombre usado como espacio de nombres, no una variable que se llame igual.
_QUALIFIED = re.compile(r'\b([A-Za-z_]\w*)\s*::')
#: `class ChartWidget;`: el código nombra el tipo que usa sin incluir su cabecera.
_ADELANTADA = re.compile(r'\b(?:class|struct)\s+([A-Za-z_]\w*)\s*;')

# Palabras que aparecen en todas partes y no dicen nada del acoplamiento.
NOISE = frozenset({
    "const", "return", "void", "int", "bool", "double", "float", "char", "auto",
    "class", "struct", "public", "private", "protected", "static", "inline",
    "template", "typename", "namespace", "using", "include", "define", "ifdef",
    "ifndef", "endif", "pragma", "once", "true", "false", "nullptr", "sizeof",
    "for", "while", "switch", "case", "break", "continue", "else", "new",
    "delete", "this", "override", "virtual", "explicit", "friend", "operator",
    "constexpr", "noexcept", "std", "size_t", "unsigned", "signed", "long",
    "short", "enum", "union", "typedef", "extern", "mutable", "volatile",
    "default", "goto", "try", "catch", "throw", "and", "not", "or", "the",
    # y las de los demás lenguajes
    "def", "self", "import", "from", "None", "True", "False", "print", "len",
    "str", "list", "dict", "set", "tuple", "range", "async", "await", "lambda",
    "func", "var", "let", "type", "interface", "export", "require", "module",
    "fun", "val", "package", "with", "yield", "raise", "except", "finally",
    "elif", "pass", "global", "assert", "super", "args", "kwargs", "cls",
    "end", "nil", "then", "elsif", "unless", "begin", "ensure", "defer",
})

_BASE_NOISE = frozenset({"public", "protected", "private", "virtual", "class",
                         "struct", "implements", "extends", "object", "final",
                         "override", "sealed", "abstract", "where", "with"})
_BASE_WORD = re.compile(r'\b([A-Za-z_]\w*)\b')


def kind_of(path: Path) -> Kind | None:
    """Qué clase de archivo es, o None si a este programa no le dice nada."""
    ext = path.suffix.lower()
    if langs.of(ext):
        return Kind.SOURCE
    if ext in BUILD_EXT or path.name.lower() in BUILD_NAMES:
        return Kind.BUILD
    return None


def scan(path: Path, root: Path) -> FileFacts | None:
    """Los hechos de un archivo.  None si no es un archivo que sepamos leer."""
    kind = kind_of(path)
    if kind is None:
        return None
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    # Un `.ts` de Qt Linguist es XML de traducciones, no TypeScript: en Qt Creator eran cuarenta
    # «archivos de código» de 50.000 líneas que se comían el mapa de peso.
    if kind is Kind.SOURCE and text.lstrip("﻿ \t\r\n")[:5].lower() == "<?xml":
        return None

    rel = path.relative_to(root).as_posix()
    parts = rel.split("/")
    facts = FileFacts(
        path=rel, ext=path.suffix.lower(), kind=kind, stem=path.stem,
        layer=parts[0] if len(parts) > 1 else "(raíz)",
        folder="/".join(parts[:-1]) or "(raíz)",
        lines=text.count("\n") + 1,
    )

    if kind is Kind.BUILD:
        # Un archivo de registro no tiene símbolos; lo que importa es a qué
        # archivos NOMBRA, y eso lo resuelve el índice cuando ya conoce a todos.
        verdict = roles.classify(text, kind, facts.ext)
        facts.role, facts.proof = verdict.role, verdict.proof_text
        # El vocabulario de un archivo de registro es su texto entero: ahí es
        # donde están escritos los nombres de los archivos que da de alta.
        facts.idents = frozenset(_IDENT.findall(text))
        return facts

    spec = langs.of(facts.ext)
    src = SourceText(raw=text, spec=spec)
    facts.lang = spec.name
    facts.doc = src.file_doc()
    facts.imports = tuple(dict.fromkeys(_import_names(
        _sin_bloques_de_tipos(text) if spec.name == "Python" else text, spec)))

    code = src.code
    # Q_OBJECT se busca en el CÓDIGO, no en el texto: varias cabeceras explican
    # en un comentario que NO lo llevan, y buscándolo en crudo se colaban en el
    # grupo de las que sí — el grupo salía contaminado y ninguna convención
    # llegaba al umbral.
    facts.q_object = "Q_OBJECT" in code

    facts.symbols = tuple(_symbols(src, spec))
    if spec.file_is_type and facts.stem[:1].isupper():
        # `Boton.qml` define el tipo `Boton` aunque no lo escriba dentro.
        facts.symbols = (Symbol(facts.stem, "componente", 1, facts.doc),) + facts.symbols
    facts.bases = _bases(code, spec, facts.symbols)
    facts.idents = frozenset(w for w in _IDENT.findall(code) if w not in NOISE)
    facts.qualifiers = frozenset(_QUALIFIED.findall(code)) if "::" in code else frozenset()
    if spec.includes_files:
        facts.adelantadas = frozenset(_ADELANTADA.findall(code))

    # El papel se decide sobre el TEXTO original: una URL o un CREATE TABLE son
    # pruebas, y el código pelado ya las ha blanqueado.  El vocabulario, en
    # cambio, se le pasa sacado del código: que un comentario diga «esto NO usa
    # QPainter» no puede contar como que lo usa.
    verdict = roles.classify(text, kind, facts.ext, facts.bases, facts.idents)
    facts.role, facts.proof = verdict.role, verdict.proof_text
    return facts


#: `if TYPE_CHECKING:` sólo lo lee el comprobador de tipos: sus imports no se ejecutan,
#: así que no cierran un círculo al cargar (charts ⇄ layout salía como «puede romperse»).
_TYPE_CHECKING = re.compile(r'^([ \t]*)if\s+(?:typing\.)?TYPE_CHECKING\s*:(.*)$')


def _sin_bloques_de_tipos(text: str) -> str:
    """El texto con los renglones de `if TYPE_CHECKING:` en blanco, para buscar sólo los imports que corren."""
    if "TYPE_CHECKING" not in text:
        return text
    fuera: list[str] = []
    dentro = -1                     # sangría del `if` mientras se está dentro de su bloque
    for linea in text.split("\n"):
        sangria = len(linea) - len(linea.lstrip(" \t"))
        if dentro >= 0:
            if not linea.strip() or sangria > dentro:
                fuera.append("")
                continue
            dentro = -1             # un `else:` a la misma altura sí corre
        m = _TYPE_CHECKING.match(linea)
        if m:
            resto = m.group(2).strip()
            if not resto or resto.startswith("#"):
                dentro = len(m.group(1))
            fuera.append("")
            continue
        fuera.append(linea)
    return "\n".join(fuera)


def _import_names(text: str, spec) -> list[str]:
    """Lo que un archivo importa: rutas de módulo, y nada más.

    Una expresión con DOS grupos —módulo y lista de nombres— no produce un
    nombre suelto por cada cosa importada, sino la ruta completa de cada una:
    `from . import roles` da `.roles`, que o es un archivo del proyecto o no lo
    es.  Guardando `roles` a secas, en cambio, cualquier archivo del proyecto
    llamado igual que una función importada de fuera se llevaba una flecha que
    no existía.

    El `as` se corta: de `import numpy as np` interesa `numpy`, que es lo que
    puede casar con algo.
    """
    out: list[str] = []
    for rx in spec.imports:
        for found in rx.findall(text):
            head, names = ("", found) if isinstance(found, str) else found
            head = head.strip()
            for piece in names.split(","):
                piece = piece.strip().split(" ")[0].replace("\\", "/")
                if not piece:
                    continue
                if not head:
                    out.append(piece)
                elif head.endswith(spec.module_sep):
                    out.append(head + piece)
                else:
                    out.append(head + spec.module_sep + piece)
    return out


def imports_con_posicion(text: str, ext: str) -> list[tuple[str, int, int, int]]:
    """Los imports de un texto que no está en disco, cada uno con (línea, columna, largo) de lo
    escrito: el editor los subraya donde están.  Mismas reglas que `_import_names`."""
    spec = langs.of(ext)
    if spec is None:
        return []
    if spec.name == "Python":
        text = _sin_bloques_de_tipos(text)
    out: list[tuple[str, int, int, int]] = []
    for rx in spec.imports:
        for m in rx.finditer(text):
            # Como `findall` en `_import_names`: con dos grupos, (módulo, nombres); si no, uno solo.
            grupo = 2 if m.re.groups >= 2 else 1
            head = (m.group(1) or "").strip() if grupo == 2 else ""
            if m.group(grupo) is None:
                continue
            inicio, trozo = m.start(grupo), m.group(grupo)
            desde = 0
            for piece in trozo.split(","):
                limpio = piece.strip().split(" ")[0]
                sitio = inicio + trozo.find(limpio, desde)
                desde += len(piece) + 1
                if not limpio:
                    continue
                raw = limpio.replace("\\", "/")
                if head:
                    raw = head + raw if head.endswith(spec.module_sep) else head + spec.module_sep + raw
                # `from vista import v`: se subraya desde el módulo hasta el nombre («vista import v»),
                # no una letra suelta; si el módulo está en otra línea (paréntesis), sólo el nombre.
                fin = sitio + len(limpio)
                if head and "\n" not in text[m.start(1):sitio]:
                    sitio = m.start(1)
                linea = text.count("\n", 0, sitio) + 1
                columna = sitio - (text.rfind("\n", 0, sitio) + 1)
                out.append((raw, linea, columna, fin - sitio))
    return out


def symbols_of_text(text: str, ext: str) -> list[Symbol]:
    """Las declaraciones de un texto que no está en disco (el del editor, a medio escribir)."""
    spec = langs.of(ext)
    return _symbols(SourceText(raw=text, spec=spec), spec) if spec is not None else []


def _symbols(src: SourceText, spec) -> list[Symbol]:
    """Las declaraciones del archivo, cada una con su comentario."""
    code = src.code
    found: list[Symbol] = []
    seen: set[tuple[str, str]] = set()
    for rx, kind_name in spec.defines:
        for m in rx.finditer(code):
            groups = [g for g in m.groups() if g]
            if not groups:
                continue
            name = spec.member_sep.join(groups)
            key = (name, kind_name)
            if key in seen:
                continue
            seen.add(key)
            line = src.line_of(m.start())
            # Se busca en el texto blanqueado y se lee en el original: las dos
            # cadenas miden lo mismo, así que la posición vale para las dos.
            doc = src.doc_above(line) or src.doc_below(line)
            found.append(Symbol(name=name, kind=kind_name, line=line, doc=doc,
                                sig=src.line_text(line).strip()[:140]))
    if spec.indent_is_structure:
        _nest_by_indent(found, src, spec.member_sep)
    found.sort(key=lambda s: s.line)
    return found


def _nest_by_indent(symbols: list[Symbol], src: SourceText, sep: str) -> None:
    """En Python la sangría ES la estructura.

    Sin leerla los métodos salían sueltos, como si `__init__` fuera una función
    del módulo.  Se le pone delante la clase que lo contiene y pasa a llamarse
    método, que es lo que es.
    """
    stack: list[tuple[int, str]] = []        # (sangría de la clase, nombre)
    for sym in sorted(symbols, key=lambda s: s.line):
        column = src.indent_of(sym.line)
        while stack and column <= stack[-1][0]:
            stack.pop()
        if stack:
            sym.name = f"{stack[-1][1]}{sep}{sym.name}"
            if sym.kind == "función":
                sym.kind = "método"
        if sym.kind == "clase":
            stack.append((column, sym.name))


def _bases(code: str, spec, symbols: tuple[Symbol, ...]) -> tuple[str, ...]:
    """De qué hereda cada clase del archivo.

    Se guarda en el archivo Y en el símbolo: el archivo lo usa el clasificador
    de papeles —heredar de un widget es la prueba más limpia de que algo pinta—
    y el símbolo lo usa la ficha, para poder decir de qué desciende una clase
    sin abrirla.
    """
    by_name = {s.name: s for s in symbols}
    out: list[str] = []
    for rx in spec.inheritance:
        for m in rx.finditer(code):
            groups = [g for g in m.groups() if g]
            if not groups:
                continue
            child = groups[0]
            source = groups[1] if len(groups) > 1 else ""
            bases = tuple(w for w in _BASE_WORD.findall(source)
                          if w not in _BASE_NOISE) if source else ()
            if not bases and len(groups) == 1:
                out.append(child)
                continue
            out.extend(bases)
            sym = by_name.get(child)
            if sym is not None:
                sym.bases = tuple(dict.fromkeys(sym.bases + bases))
    return tuple(dict.fromkeys(out))
