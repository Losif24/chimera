"""
references.py — ir a una definición, quién más la usa, y renombrarla sin
inventar.

Las tres preguntas comparten el mismo punto de partida: el mismo conjunto de
archivos que `donde` (`report/reports.py::symbol_report`) ya considera
seguro para «quién usa esto» — los que lo definen, más los que el índice ya
certifica como usuarios de verdad por una arista `EdgeKind.SYMBOL`. Eso ya
excluye lo que el resto del programa excluye: coincidencias de una sola
palabra, símbolos que un lenguaje con imports explícitos no puede alcanzar
de verdad. **No se vuelve a inventar ese filtro aquí**: se reutiliza.

Lo que SÍ es nuevo es la línea exacta: `edges` sólo sabe «este archivo usa
ese símbolo», no en qué línea. Para eso se lee el archivo del disco —ya hay
que hacerlo para poder editarlo— y se busca la palabra suelta (`\\bname\\b`)
dentro del conjunto de archivos YA considerado seguro. La palabra suelta
sola, sin ese conjunto por delante, inventaría de sobra: es exactamente el
mismo riesgo que ya evita `_symbol_edges` en `core/build.py`, aplicado ahora
a la línea en vez de al archivo.

**Un nombre que define más de un archivo sin relación —`Overview` en dos
sitios— no se resuelve a ciegas.** `EdgeKind.SYMBOL` ya lo sabe: esas
aristas sólo existen para nombres con un único dueño en todo el proyecto
(`core/build.py::_symbol_edges`), así que para un nombre ambiguo simplemente
no hay ninguna. Lo que faltaba era decidir a CUÁL de los dos definidores se
refiere el archivo desde el que se invoca: si es uno de ellos, es ÉSE; si
no lo es, no hay forma de saberlo sin inventar, así que no se toca ninguno
—se pide ir antes a una definición concreta, con «ir a la definición», que
sí enseña las dos y deja elegir—.

Renombrar reutiliza el mismo conjunto y el mismo patrón, y antes de escribir
nada enseña el resultado completo — ver antes de tocar, la misma regla que
lleva a que «todo lo de la derecha se copie con un botón» en el resto del
programa.

**`possible_method_uses`, al final del archivo, es la excepción a propósito.**
Todo lo de arriba se niega a cruzar de archivo para un método —sin
inferencia de tipos, un `objeto.metodo()` en otro archivo no se puede saber
si habla de ESTA clase o de otra con un método del mismo nombre—. Esa
función SÍ cruza, con una pista textual (que el archivo mencione construir
la clase) en vez de una prueba del grafo, y lo dice en su nombre y en cada
resultado: es una conjetura, nunca un hecho, y por eso nunca alimenta un
renombrado — sólo lectura, con el aviso puesto por delante.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from ..model import EdgeKind, Symbol

#: El mismo umbral que `core.build.MIN_SYMBOL_LEN`. No se importa de allí:
#: `core.build` depende de `core.analysis` (importa `core.analysis.churn`),
#: así que importar al revés cerraría un ciclo. Si se cambia uno, cambiar el
#: otro a mano.
MIN_SYMBOL_LEN = 3

#: Un identificador válido para renombrar: letras, dígitos y guión bajo, sin
#: empezar por un dígito. No es una gramática de ningún lenguaje en
#: concreto —cada uno tiene la suya, con palabras reservadas incluidas—,
#: es sólo el mínimo común que hace falta para que el texto resultante siga
#: pareciendo un nombre.
_VALID_NAME = re.compile(r"^[A-Za-z_]\w*$")


@dataclass(slots=True)
class Reference:
    """Una mención real de un símbolo, con su línea exacta."""

    path: str
    line: int
    text: str
    is_definition: bool


@dataclass(slots=True)
class RenameFile:
    """Lo que cambiaría en UN archivo si el renombrado sigue adelante."""

    path: str
    count: int
    before: str
    after: str


@dataclass(slots=True)
class RenamePlan:
    """El resultado de calcular un renombrado, sin haber escrito nada aún."""

    ok: bool
    error: str = ""
    warning: str = ""
    files: tuple[RenameFile, ...] = ()

    @property
    def total(self) -> int:
        return sum(f.count for f in self.files)


@dataclass(slots=True)
class RenameResult:
    """Lo que de verdad se llegó a escribir."""

    ok: bool
    error: str = ""
    changed_paths: tuple[str, ...] = ()


#: `(ruta, Symbol)` de cada definición de un nombre corto — el resultado
#: exacto de `Repository.by_short_name`. Se pasa YA CALCULADO a las
#: funciones de abajo en vez de que cada una vuelva a pedirlo: para una
#: sola pregunta («busca referencias de X») antes se llamaba a
#: `by_short_name` dos veces —una para decidir a cuál definidor referirse,
#: otra para marcar sus líneas— y para un renombrado ambiguo, hasta tres.
Definers = list[tuple[str, Symbol]]


def _relevant_paths(definers: Definers, current_path: str) -> set[str]:
    """A cuál de los archivos que definen el nombre se refiere `current_path`.

    Si `current_path` es uno de ellos, es ÉSE —y sólo ése—. Si no lo es y
    sólo hay un definidor en todo el proyecto, no hay ambigüedad que
    resolver. Si no lo es y hay dos o más, no se elige ninguno: adivinar
    cuál de dos clases sin relación es «la buena» es exactamente lo que
    este programa se niega a hacer en todos los demás sitios.
    """
    paths = {path for path, _symbol in definers}
    if current_path in paths:
        return {current_path}
    if len(paths) == 1:
        return paths
    return set()


def _candidate_files(view, name: str, relevant: set[str]) -> list[str]:
    """Los archivos donde puede haber una mención de verdad de `name`,
    dado ya el definidor que toca (`relevant`, ver `_relevant_paths`).  Los
    que lo definen, más los que la arista `EdgeKind.SYMBOL` ya certifica
    como usuarios DE ESE definidor.
    """
    if not relevant:
        return []
    users = {e.src for e in view.repo.edges((EdgeKind.SYMBOL,))
             if e.detail == name and e.dst in relevant}
    return sorted(relevant | users)


def _lines_by_path(definers: Definers, files: set[str]) -> dict[str, set[int]]:
    out: dict[str, set[int]] = {}
    for path, symbol in definers:
        if path in files:
            out.setdefault(path, set()).add(symbol.line)
    return out


def _read(root: Path, path: str) -> str | None:
    try:
        return (root / path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def definitions_of(view, word: str,
                    current_path: str = "") -> list[tuple[str, Symbol]]:
    """Dónde puede estar declarado `word` — para «ir a la definición».

    Puede haber más de uno: dos clases sin relación con un método del mismo
    nombre son dos definiciones reales, no un empate que haya que romper a
    ciegas. Se ordena con el archivo actual primero — si ya estoy en
    `Ventana`, un `abrir` sin más probablemente habla del suyo —, y a partir
    de ahí por ruta y línea, para que el orden no cambie de una llamada a la
    siguiente.
    """
    hits = view.repo.by_short_name(word)
    return sorted(hits, key=lambda item: (item[0] != current_path, item[0], item[1].line))


def find_references(view, name: str, current_path: str = "") -> list[Reference]:
    """Cada mención real de `name`, línea a línea, en el conjunto seguro.

    La propia definición cuenta como una mención más —marcada con
    `is_definition`— y no se guarda aparte: quien busca «quién usa esto»
    casi siempre quiere ver también dónde vive. `current_path` es desde
    dónde se pregunta —el archivo abierto en el editor—, y decide a cuál
    definidor referirse cuando hay más de uno sin relación (ver
    `_relevant_paths`).
    """
    definers = view.repo.by_short_name(name)
    files = _candidate_files(view, name, _relevant_paths(definers, current_path))
    if not files:
        return []
    definer_lines = _lines_by_path(definers, set(files))
    pattern = re.compile(r"\b" + re.escape(name) + r"\b")

    out: list[Reference] = []
    for path in files:
        text = _read(view.root, path)
        if text is None:
            continue
        marks = definer_lines.get(path, ())
        for lineno, line in enumerate(text.splitlines(), start=1):
            if pattern.search(line):
                out.append(Reference(path=path, line=lineno, text=line.strip(),
                                     is_definition=lineno in marks))
    out.sort(key=lambda r: (not r.is_definition, r.path, r.line))
    return out


def rename_plan(view, name: str, new_name: str, current_path: str = "") -> RenamePlan:
    """Lo que cambiaría si se renombra `name` a `new_name`. No escribe nada.

    Frenos antes de mirar un solo archivo, todos por la misma razón que el
    resto del programa no inventa: un identificador que no lo es, un
    nombre tan corto que ya se descarta como pista en cualquier otro sitio
    (`MIN_SYMBOL_LEN`, ver `core.build._symbol_edges`), un nombre que no
    define nadie en este proyecto, o uno que define más de uno sin que
    `current_path` diga a cuál de ellos —seguir con cualquiera de esos
    renombraría algo que no es el símbolo que se quiso tocar, en vez de
    negarse—.
    """
    if not _VALID_NAME.match(new_name):
        return RenamePlan(False, "El nombre nuevo tiene que ser un identificador "
                                 "válido: letras, dígitos y guión bajo, sin "
                                 "empezar por un dígito.")
    if name == new_name:
        return RenamePlan(False, "El nombre nuevo es igual al de antes.")
    if len(name) < MIN_SYMBOL_LEN:
        return RenamePlan(False, f"«{name}» es demasiado corto para renombrarlo "
                                 f"con confianza (mínimo {MIN_SYMBOL_LEN} letras) "
                                 f"— con tan pocas letras, tocaría demasiadas "
                                 f"coincidencias que no tienen nada que ver.")

    definers = view.repo.by_short_name(name)
    relevant = _relevant_paths(definers, current_path)
    files = _candidate_files(view, name, relevant)
    if not files:
        all_paths = {path for path, _symbol in definers}
        if len(all_paths) > 1 and current_path not in all_paths:
            return RenamePlan(False, f"«{name}» se define en varios archivos sin "
                                     f"relación entre ellos, y no se ha pedido desde "
                                     f"ninguno — ve primero a la definición concreta "
                                     f"que quieres renombrar (elige una de la lista) "
                                     f"y pide el renombrado desde ahí.")
        return RenamePlan(False, f"«{name}» no se define en ningún archivo de "
                                 f"este proyecto — nada seguro que renombrar.")

    pattern = re.compile(r"\b" + re.escape(name) + r"\b")
    out = []
    for path in files:
        before = _read(view.root, path)
        if before is None:
            continue
        count = len(pattern.findall(before))
        if count == 0:
            continue
        out.append(RenameFile(path=path, count=count,
                              before=before, after=pattern.sub(new_name, before)))
    if not out:
        return RenamePlan(False, f"No se ha encontrado ninguna mención de "
                                 f"«{name}» que tocar.")

    warning = ""
    if view.repo.by_short_name(new_name):
        warning = (f"«{new_name}» ya existe en el proyecto — renombrar puede "
                   f"crear ambigüedad con lo que ya se llama así.")
    return RenamePlan(True, warning=warning, files=tuple(out))


def apply_rename(view, name: str, new_name: str, current_path: str = "") -> RenameResult:
    """Calcula el plan y escribe cada archivo afectado.

    Cada archivo se escribe en un temporal en la MISMA carpeta y se
    reemplaza con `os.replace()` — el mismo patrón que ya usa
    `ui.bridge._save_launcher_prefs` para sus propios archivos—: dentro de
    un único archivo no puede quedar a medias ni con la mitad de un
    renombrado si algo falla al escribir. Entre archivos no hay una
    transacción que los cubra a todos —una escritura de verdad a varios
    archivos no puede tenerla—, así que un fallo a mitad de camino deja
    dicho exactamente cuáles se llegaron a tocar, listos para revisar (el
    proyecto es un repositorio git: un `git diff`/`git checkout` a mano
    arregla un fallo a medias sin adivinar nada).
    """
    plan = rename_plan(view, name, new_name, current_path)
    if not plan.ok:
        return RenameResult(False, plan.error)

    changed: list[str] = []
    for f in plan.files:
        destino = view.root / f.path
        tmp = destino.with_name(destino.name + ".chimera-tmp")
        try:
            with open(tmp, "w", encoding="utf-8", newline="") as handle:
                handle.write(f.after)
            os.replace(tmp, destino)
        except OSError as error:
            tmp.unlink(missing_ok=True)
            return RenameResult(False, f"Fallo al escribir {f.path}: {error}",
                                tuple(changed))
        changed.append(f.path)
    return RenameResult(True, changed_paths=tuple(changed))


def _class_prefix(qualified_name: str) -> str:
    """El envoltorio de un nombre cualificado: `Clase.metodo` → `Clase`,
    `Clase::metodo` → `Clase`. La otra mitad de `Symbol.short`, que se
    queda con lo de DESPUÉS del separador en vez de lo de antes."""
    if "::" in qualified_name:
        return qualified_name.rsplit("::", 1)[0]
    if "." in qualified_name:
        return qualified_name.rsplit(".", 1)[0]
    return ""


def possible_method_uses(view, class_path: str, method_name: str) -> list[Reference]:
    """Usos PROBABLES de un método fuera del archivo que lo define — una
    conjetura declarada, nunca un hecho verificado. Ver el docstring del
    módulo para el porqué de que esta función exista aparte.

    La pista: un archivo cuenta como candidato sólo si en algún sitio
    construye la clase de verdad —`NombreClase(` en alguna línea—, y sólo
    entonces sus llamadas a `metodo(` se enseñan como posibles usos. Sigue
    siendo una pista y no una prueba: una variable reasignada a otra cosa, una
    subclase, un método de igual nombre en una clase que TAMBIÉN se
    construye en ese archivo... cualquiera de esas la engaña. Por eso cada
    resultado se marca como conjetura y ninguno alimenta un renombrado.

    El propio archivo que define la clase es la única excepción a esa
    pista: no hace falta que se construya a sí misma para que su propio
    `def metodo` cuente — eso ya se SABE, no hace falta adivinarlo.
    """
    method = next((s for s in view.repo.symbols(class_path)
                   if s.short == method_name and _class_prefix(s.name)), None)
    if method is None:
        return []
    class_name = _class_prefix(method.name)
    if not class_name:
        return []

    ctor_pattern = re.compile(r"\b" + re.escape(class_name) + r"\s*\(")
    call_pattern = re.compile(r"\b" + re.escape(method_name) + r"\s*\(")

    out: list[Reference] = []
    for row in view.files:
        is_definer = row.path == class_path
        text = _read(view.root, row.path)
        if text is None:
            continue
        if not is_definer and not ctor_pattern.search(text):
            continue
        for lineno, line in enumerate(text.splitlines(), start=1):
            if call_pattern.search(line):
                is_def = is_definer and lineno == method.line
                out.append(Reference(path=row.path, line=lineno,
                                     text=line.strip(), is_definition=is_def))
    out.sort(key=lambda r: (not r.is_definition, r.path, r.line))
    return out
