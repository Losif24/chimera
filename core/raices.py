"""
raices.py — desde qué carpetas busca el propio proyecto sus archivos.

`#include <utils/x.h>`, `import flask` o `import '@/api'` no dicen dónde empieza la ruta: lo deciden
los `-I` del compilador, el `sys.path` del intérprete y el `baseUrl` de TypeScript.  Sin esa lista
el índice sólo puede casar por el final del nombre, y eso es una deducción.  Aquí se lee donde el
proyecto la escribe —compile_commands.json, .vcxproj, CMakeLists.txt, pyproject.toml, setup.py,
go.mod, tsconfig.json— para que una flecha pueda decir «lo confirma el proyecto».

No se emula ningún sistema de compilación: se toman los datos literales y se descarta lo que
dependa de algo que no se sabe sin configurar (`${QT_DIR}`, `$(QtIncludes)`, `%(…)`).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

#: Un compile_commands.json de un proyecto grande pesa decenas de megas; con esto basta para
#: ver todas sus carpetas de cabeceras (se repiten en cada unidad).
MAX_UNIDADES = 20000


@dataclass
class Raices:
    """Lo que el proyecto declara: carpetas de búsqueda y alias de ruta."""

    #: Rutas relativas a la raíz, en minúsculas y con «/»; "" es la propia raíz.
    carpetas: set[str] = field(default_factory=set)
    #: (prefijo escrito, carpeta): `@/` → `src/`, `github.com/org/app/` → ``.
    alias: list[tuple[str, str]] = field(default_factory=list)
    #: De qué archivos salió, para poder decirlo.
    fuentes: list[str] = field(default_factory=list)


def leer(root: Path, paths: list[Path]) -> Raices:
    """Todas las raíces declaradas; lo que no se entiende se ignora sin avisar."""
    root = root.resolve()
    out = Raices()
    por_nombre: dict[str, list[Path]] = {}
    for p in paths:
        por_nombre.setdefault(p.name.lower(), []).append(p)
        if p.suffix.lower() == ".vcxproj":
            por_nombre.setdefault("*.vcxproj", []).append(p)

    def anota(origen: Path, carpetas) -> None:
        nuevas = {c for c in (_relativa(root, d) for d in carpetas) if c is not None}
        if nuevas:
            out.carpetas |= nuevas
            out.fuentes.append(_relativa(root, origen) or origen.name)

    for cc in _compile_commands(root):
        anota(cc, _de_compile_commands(cc))
    for p in por_nombre.get("*.vcxproj", ()):
        anota(p, _de_vcxproj(root, p))
    for p in por_nombre.get("cmakelists.txt", ()):
        anota(p, _de_cmake(root, p))
    for p in por_nombre.get("pyproject.toml", ()):
        anota(p, _de_pyproject(p))
    for p in por_nombre.get("setup.py", ()):
        anota(p, _de_setup(p))
    for p in por_nombre.get("go.mod", ()):
        modulo = _modulo_go(p)
        carpeta = _relativa(root, p.parent)
        if modulo and carpeta is not None:
            out.alias.append((modulo.lower() + "/", carpeta))
            out.fuentes.append(_relativa(root, p) or p.name)
    for p in _tsconfigs(root, por_nombre.get("package.json", ())):
        carpetas, alias = _de_tsconfig(root, p)
        anota(p, carpetas)
        out.alias += alias
    # La carpeta del proyecto ES el paquete (`chimera/__init__.py`): se importa como `chimera.ui.x`
    # desde la carpeta de encima, así que ese primer nombre es la propia raíz.
    if any(p.name == "__init__.py" and p.parent == root for p in por_nombre.get("__init__.py", ())):
        out.alias.append((root.name.lower() + "/", ""))
    # El más largo primero: `@/app/` antes que `@/`.
    out.alias.sort(key=lambda a: -len(a[0]))
    return out


def _relativa(root: Path, carpeta: Path) -> str | None:
    """La carpeta relativa a la raíz, o None si queda fuera del proyecto."""
    try:
        rel = Path(carpeta).resolve().relative_to(root)
    except (ValueError, OSError):
        return None
    texto = rel.as_posix().lower()
    return "" if texto == "." else texto


def _texto(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


# ── C y C++ ─────────────────────────────────────────────────────────────────
_FLAG_I = re.compile(r'(?:^|\s)(?:-I|-isystem|-iquote|/I)\s*(?:"([^"]+)"|(\S+))')


def _compile_commands(root: Path) -> list[Path]:
    """Donde suele dejarlo CMake o Meson: la raíz y las carpetas de compilación de primer nivel."""
    vistos = [root / "compile_commands.json"]
    for patron in ("build*", "out/*", "cmake-build-*", "builddir", "_build"):
        vistos += [d / "compile_commands.json" for d in root.glob(patron) if d.is_dir()]
    return [p for p in vistos if p.is_file()]


def _de_compile_commands(path: Path) -> set[Path]:
    try:
        unidades = json.loads(_texto(path) or "[]")
    except ValueError:
        return set()
    out: set[Path] = set()
    for unidad in unidades[:MAX_UNIDADES]:
        base = Path(unidad.get("directory") or path.parent)
        args = unidad.get("arguments")
        orden = " ".join(f'"{a}"' if " " in a else a for a in args) if args else unidad.get("command", "")
        for entre_comillas, suelta in _FLAG_I.findall(orden):
            out.add(base / (entre_comillas or suelta))
    return out


_VCX_INCLUDE = re.compile(r"<AdditionalIncludeDirectories[^>]*>(.*?)</AdditionalIncludeDirectories>", re.S)


def _de_vcxproj(root: Path, path: Path) -> set[Path]:
    carpeta = path.parent
    solucion = next((d for d in [carpeta, *carpeta.parents]
                     if d == root or any(d.glob("*.sln*"))), carpeta)
    out: set[Path] = set()
    for bloque in _VCX_INCLUDE.findall(_texto(path)):
        for entrada in bloque.split(";"):
            entrada = entrada.strip()
            for macro in ("$(ProjectDir)", "$(MSBuildProjectDirectory)", "$(MSBuildThisFileDirectory)"):
                entrada = re.sub(re.escape(macro), str(carpeta).replace("\\", "/") + "/",
                                 entrada, flags=re.I)
            entrada = re.sub(re.escape("$(SolutionDir)"), str(solucion).replace("\\", "/") + "/",
                             entrada, flags=re.I)
            if entrada and "$(" not in entrada and "%(" not in entrada:
                out.add(carpeta / entrada)
    return out


_CMAKE_INCLUDE = re.compile(r"\b(target_include_directories|include_directories)\s*\(([^)]*)\)", re.I)
_CMAKE_CLAVES = frozenset({"PUBLIC", "PRIVATE", "INTERFACE", "SYSTEM", "BEFORE", "AFTER"})


def _de_cmake(root: Path, path: Path) -> set[Path]:
    carpeta = path.parent
    texto = re.sub(r"#[^\n]*", "", _texto(path))
    out: set[Path] = set()
    for orden, args in _CMAKE_INCLUDE.findall(texto):
        partes = args.split()
        if orden.lower() == "target_include_directories":
            partes = partes[1:]                     # el primero es el objetivo
        for parte in partes:
            parte = parte.strip('"')
            if parte.upper() in _CMAKE_CLAVES:
                continue
            fuera = re.fullmatch(r"\$<BUILD_INTERFACE:(.*)>", parte)
            if fuera:
                parte = fuera.group(1)
            for var in ("CMAKE_CURRENT_SOURCE_DIR", "CMAKE_CURRENT_LIST_DIR"):
                parte = parte.replace("${%s}" % var, str(carpeta).replace("\\", "/"))
            for var in ("CMAKE_SOURCE_DIR", "PROJECT_SOURCE_DIR"):
                parte = parte.replace("${%s}" % var, str(root).replace("\\", "/"))
            if parte and "${" not in parte and "$<" not in parte:
                out.add(carpeta / parte)
    return out


# ── Python ──────────────────────────────────────────────────────────────────
def _de_pyproject(path: Path) -> set[Path]:
    """La carpeta del pyproject y la que declare como raíz de paquetes (`src/`, casi siempre)."""
    try:
        import tomllib
        datos = tomllib.loads(_texto(path))
    except Exception:
        return set()
    carpeta = path.parent
    out = {carpeta}
    herramientas = datos.get("tool", {})
    setuptools = herramientas.get("setuptools", {})
    raiz = (setuptools.get("package-dir") or {}).get("")
    if isinstance(raiz, str):
        out.add(carpeta / raiz)
    busca = ((setuptools.get("packages") or {}) if isinstance(setuptools.get("packages"), dict)
             else {}).get("find", {})
    for donde in busca.get("where", []) or []:
        out.add(carpeta / donde)
    for paquete in (herramientas.get("poetry", {}).get("packages") or []):
        if isinstance(paquete, dict) and paquete.get("from"):
            out.add(carpeta / paquete["from"])
    ruedas = herramientas.get("hatch", {}).get("build", {}).get("targets", {}).get("wheel", {})
    for paquete in ruedas.get("packages", []) or []:
        out.add((carpeta / paquete).parent)
    pdm = (herramientas.get("pdm", {}).get("build", {}) or {}).get("package-dir")
    if isinstance(pdm, str):
        out.add(carpeta / pdm)
    return out


_SETUP_DIR = re.compile(r"""package_dir\s*=\s*\{\s*['"]{2}\s*:\s*['"]([^'"]+)['"]""")


def _de_setup(path: Path) -> set[Path]:
    out = {path.parent}
    for carpeta in _SETUP_DIR.findall(_texto(path)):
        out.add(path.parent / carpeta)
    cfg = _texto(path.parent / "setup.cfg")
    hallado = re.search(r"package_dir\s*=\s*(?:\n\s*)?=\s*(\S+)", cfg)
    if hallado:
        out.add(path.parent / hallado.group(1))
    return out


# ── Go y TypeScript ─────────────────────────────────────────────────────────
def _modulo_go(path: Path) -> str:
    hallado = re.search(r"^\s*module\s+(\S+)", _texto(path), re.M)
    return hallado.group(1).strip('"') if hallado else ""


def _tsconfigs(root: Path, paquetes) -> list[Path]:
    carpetas = {root} | {p.parent for p in paquetes}
    return sorted(c / nombre for c in carpetas for nombre in ("tsconfig.json", "jsconfig.json")
                  if (c / nombre).is_file())


def _de_tsconfig(root: Path, path: Path) -> tuple[set[Path], list[tuple[str, str]]]:
    """`baseUrl` es una raíz; `paths` son alias (`"@/*": ["src/*"]`)."""
    try:
        datos = json.loads(_sin_comentarios(_texto(path)))
    except ValueError:
        return set(), []
    opciones = datos.get("compilerOptions") or {}
    base = path.parent / opciones["baseUrl"] if opciones.get("baseUrl") else None
    carpetas = {base} if base is not None else set()
    alias: list[tuple[str, str]] = []
    for patron, destinos in (opciones.get("paths") or {}).items():
        if not destinos or not isinstance(destinos, list):
            continue
        destino = str(destinos[0])
        if patron.endswith("/*") and destino.endswith("/*"):
            carpeta = _relativa(root, (base or path.parent) / destino[:-2])
            if carpeta is not None:
                alias.append((patron[:-1].lower(), (carpeta + "/") if carpeta else ""))
    return carpetas, alias


def _sin_comentarios(texto: str) -> str:
    """JSON con comentarios y comas finales (lo que admite tsconfig) → JSON.  Respeta las cadenas:
    `"@/*"` lleva un «/*» que no abre nada."""
    out: list[str] = []
    i, n = 0, len(texto)
    while i < n:
        c = texto[i]
        if c == '"':
            j = i + 1
            while j < n and texto[j] != '"':
                j += 2 if texto[j] == "\\" else 1
            out.append(texto[i:j + 1])
            i = j + 1
        elif texto.startswith("//", i):
            i = texto.find("\n", i)
            i = n if i < 0 else i
        elif texto.startswith("/*", i):
            i = texto.find("*/", i + 2)
            i = n if i < 0 else i + 2
        else:
            out.append(c)
            i += 1
    return re.sub(r",(\s*[}\]])", r"\1", "".join(out))
