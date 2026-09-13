"""
stack.py — qué CLASE de proyecto es esto: qué framework, qué capa
(frontend, backend, escritorio, móvil...) y, si es de bajo nivel, qué
infraestructura de compilación usa.

Mismo principio que `roles.py`: se clasifica por PRUEBAS, nunca por
suposición.  Un marcador sólo entra en el informe si su prueba concreta
existe de verdad —una dependencia declarada en un manifiesto real, o un
archivo de infraestructura presente en el proyecto—, y esa prueba se
guarda junto al veredicto.  Nada se adivina por el nombre de una carpeta
ni por parecido: "no inventar" alcanza también a esto.

**Ningún proyecto se queda sin clasificar.**  Si no hay manifiesto
reconocido —o el proyecto no usa ninguno de los gestores de paquetes de
la tabla—, la clasificación cae en la mezcla de PAPELES que el escáner ya
calculó archivo a archivo (`roles.py`), que cubre muchos más entornos
gráficos (Qt, GTK, wx, ImGui, SDL, Win32...) de los que cualquier tabla de
manifiestos podría enumerar.  Así un proyecto de escritorio en C++ con
CMake y sin una sola dependencia declarada sigue saliendo "escritorio",
en vez de cuedar en blanco por no tener package.json.

**Añadir un ecosistema nuevo es añadir una fila a una tabla**, no escribir
código nuevo: así es como esto puede crecer sin volverse un árbol de
`if` por cada framework de moda.  Los manifiestos que ya reconoce el
escáner (`scanner.BUILD_NAMES`/`BUILD_EXT`) son la única fuente de
archivos que se miran aquí — no se recorre el disco por segunda vez.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from ..model import Role

# ── las categorías ───────────────────────────────────────────────────────
FRONTEND = "frontend"
BACKEND = "backend"
DESKTOP = "escritorio"
MOBILE = "móvil"
DATABASE = "base de datos"
BUILD = "infraestructura de compilación"
CONTAINER = "contenedores"
DATA_SCIENCE = "datos / aprendizaje automático"
TESTING = "pruebas"

#: Lenguajes que cuentan como "de bajo nivel" para el veredicto de
#: "sistemas / bajo nivel" — el resto de lenguajes compilados (C#, Java,
#: Go...) también recogen pruebas de infraestructura, pero no fuerzan
#: ese veredicto concreto por sí solos.
LOW_LEVEL_LANGS = frozenset({"C/C++", "Rust"})


@dataclass(frozen=True, slots=True)
class Marker:
    """Una prueba: qué nombre se enseña y en qué categoría entra."""

    name: str
    category: str


@dataclass(frozen=True, slots=True)
class Finding:
    """Un marcador que SÍ apareció, con la prueba concreta que lo sostiene."""

    marker: Marker
    why: str


@dataclass
class StackReport:
    """La foto de stack de un proyecto entero."""

    languages: tuple[str, ...] = ()
    findings: tuple[Finding, ...] = ()
    shape: str = ""
    shape_why: tuple[str, ...] = field(default_factory=tuple)

    def by_category(self, category: str) -> tuple[Finding, ...]:
        return tuple(f for f in self.findings if f.marker.category == category)

    @property
    def categories(self) -> tuple[str, ...]:
        """El orden en que conviene enseñarlas: primero lo que dice QUÉ
        es el proyecto, al final la infraestructura de compilación."""
        order = (FRONTEND, BACKEND, DESKTOP, MOBILE, DATA_SCIENCE,
                 DATABASE, TESTING, BUILD, CONTAINER)
        present = {f.marker.category for f in self.findings}
        return tuple(c for c in order if c in present)


# ── manifiestos: nombre de paquete declarado → marcador ─────────────────────
# Cada tabla es del ecosistema que declara los nombres tal cual: las claves
# de un `package.json`, los nombres en minúscula de un `requirements.txt`,
# las cajas de un `Cargo.toml`... Las claves de aquí van SIEMPRE en
# minúsculas porque la lectura del manifiesto ya normaliza a minúsculas
# antes de mirar la tabla.

NPM_PACKAGES: dict[str, Marker] = {
    "react": Marker("React", FRONTEND), "react-dom": Marker("React", FRONTEND),
    "next": Marker("Next.js", FRONTEND),
    "vue": Marker("Vue", FRONTEND), "nuxt": Marker("Nuxt", FRONTEND),
    "@angular/core": Marker("Angular", FRONTEND),
    "svelte": Marker("Svelte", FRONTEND), "solid-js": Marker("SolidJS", FRONTEND),
    "jquery": Marker("jQuery", FRONTEND),
    "@apollo/client": Marker("Apollo Client", FRONTEND),
    "express": Marker("Express", BACKEND), "koa": Marker("Koa", BACKEND),
    "fastify": Marker("Fastify", BACKEND),
    "@nestjs/core": Marker("NestJS", BACKEND),
    "@hapi/hapi": Marker("Hapi", BACKEND), "hapi": Marker("Hapi", BACKEND),
    "apollo-server": Marker("Apollo Server", BACKEND),
    "socket.io": Marker("Socket.IO", BACKEND),
    "electron": Marker("Electron", DESKTOP),
    "react-native": Marker("React Native", MOBILE),
    "expo": Marker("Expo", MOBILE),
    "@ionic/core": Marker("Ionic", MOBILE), "ionic": Marker("Ionic", MOBILE),
    "@capacitor/core": Marker("Capacitor", MOBILE),
    "mongoose": Marker("Mongoose", DATABASE),
    "@prisma/client": Marker("Prisma", DATABASE), "prisma": Marker("Prisma", DATABASE),
    "sequelize": Marker("Sequelize", DATABASE), "typeorm": Marker("TypeORM", DATABASE),
    "pg": Marker("PostgreSQL (pg)", DATABASE), "mysql2": Marker("MySQL", DATABASE),
    "mysql": Marker("MySQL", DATABASE), "sqlite3": Marker("SQLite", DATABASE),
    "redis": Marker("Redis", DATABASE), "ioredis": Marker("Redis", DATABASE),
    "webpack": Marker("Webpack", BUILD), "vite": Marker("Vite", BUILD),
    "esbuild": Marker("esbuild", BUILD), "rollup": Marker("Rollup", BUILD),
    "parcel": Marker("Parcel", BUILD),
    "jest": Marker("Jest", TESTING), "vitest": Marker("Vitest", TESTING),
    "mocha": Marker("Mocha", TESTING), "cypress": Marker("Cypress", TESTING),
    "playwright": Marker("Playwright", TESTING),
    "@playwright/test": Marker("Playwright", TESTING),
}

PYPI_PACKAGES: dict[str, Marker] = {
    "django": Marker("Django", BACKEND), "flask": Marker("Flask", BACKEND),
    "fastapi": Marker("FastAPI", BACKEND), "tornado": Marker("Tornado", BACKEND),
    "pyramid": Marker("Pyramid", BACKEND), "aiohttp": Marker("aiohttp", BACKEND),
    "sanic": Marker("Sanic", BACKEND), "bottle": Marker("Bottle", BACKEND),
    "celery": Marker("Celery", BACKEND), "gunicorn": Marker("Gunicorn", BACKEND),
    "uvicorn": Marker("Uvicorn", BACKEND), "django-rest-framework": Marker("Django REST", BACKEND),
    "djangorestframework": Marker("Django REST", BACKEND),
    "sqlalchemy": Marker("SQLAlchemy", DATABASE),
    "psycopg2": Marker("psycopg (PostgreSQL)", DATABASE),
    "psycopg2-binary": Marker("psycopg (PostgreSQL)", DATABASE),
    "psycopg": Marker("psycopg (PostgreSQL)", DATABASE),
    "pymongo": Marker("PyMongo", DATABASE), "redis": Marker("Redis", DATABASE),
    "pymysql": Marker("MySQL", DATABASE),
    "pyside6": Marker("Qt (PySide6)", DESKTOP), "pyside2": Marker("Qt (PySide2)", DESKTOP),
    "pyqt5": Marker("Qt (PyQt5)", DESKTOP), "pyqt6": Marker("Qt (PyQt6)", DESKTOP),
    "wxpython": Marker("wxPython", DESKTOP),
    "pygame": Marker("Pygame", DESKTOP), "arcade": Marker("Arcade", DESKTOP),
    "kivy": Marker("Kivy", MOBILE), "kivymd": Marker("Kivy", MOBILE),
    "beeware": Marker("BeeWare", MOBILE),
    "numpy": Marker("NumPy", DATA_SCIENCE), "pandas": Marker("pandas", DATA_SCIENCE),
    "scipy": Marker("SciPy", DATA_SCIENCE),
    "torch": Marker("PyTorch", DATA_SCIENCE), "tensorflow": Marker("TensorFlow", DATA_SCIENCE),
    "keras": Marker("Keras", DATA_SCIENCE), "scikit-learn": Marker("scikit-learn", DATA_SCIENCE),
    "transformers": Marker("Transformers (HF)", DATA_SCIENCE),
    "pyside6-essentials": Marker("Qt (PySide6)", DESKTOP),
    "pytest": Marker("pytest", TESTING), "nose": Marker("nose", TESTING),
    "nose2": Marker("nose2", TESTING), "tox": Marker("tox", TESTING),
}

CARGO_PACKAGES: dict[str, Marker] = {
    "actix-web": Marker("Actix Web", BACKEND), "axum": Marker("Axum", BACKEND),
    "rocket": Marker("Rocket", BACKEND), "warp": Marker("Warp", BACKEND),
    "tokio": Marker("Tokio", BACKEND),
    "diesel": Marker("Diesel", DATABASE), "sqlx": Marker("SQLx", DATABASE),
    "sea-orm": Marker("SeaORM", DATABASE),
    "bevy": Marker("Bevy (motor de juego)", DESKTOP),
    "tauri": Marker("Tauri", DESKTOP),
    "egui": Marker("egui", DESKTOP), "iced": Marker("Iced", DESKTOP),
    "gtk": Marker("GTK-rs", DESKTOP),
}

#: Rutas de módulo de Go: se comparan por SUBCADENA, no por clave exacta
#: —`go.mod` declara rutas completas como `github.com/gin-gonic/gin`—.
GO_MODULES: tuple[tuple[str, Marker], ...] = (
    ("gin-gonic/gin", Marker("Gin", BACKEND)),
    ("labstack/echo", Marker("Echo", BACKEND)),
    ("gofiber/fiber", Marker("Fiber", BACKEND)),
    ("gorilla/mux", Marker("Gorilla Mux", BACKEND)),
    ("astaxie/beego", Marker("Beego", BACKEND)),
    ("go-chi/chi", Marker("Chi", BACKEND)),
    ("gorm.io/gorm", Marker("GORM", DATABASE)),
    ("go-redis/redis", Marker("Redis", DATABASE)),
)

#: `build.gradle`/`pom.xml`: se busca el artifactId o la coordenada tal
#: cual, en minúsculas.
JVM_ARTIFACTS: dict[str, Marker] = {
    "spring-boot": Marker("Spring Boot", BACKEND),
    "spring-boot-starter": Marker("Spring Boot", BACKEND),
    "spring-webmvc": Marker("Spring", BACKEND), "spring-web": Marker("Spring", BACKEND),
    "micronaut": Marker("Micronaut", BACKEND), "quarkus": Marker("Quarkus", BACKEND),
    "hibernate-core": Marker("Hibernate", DATABASE), "hibernate": Marker("Hibernate", DATABASE),
    "android": Marker("Android SDK", MOBILE),
    "androidx": Marker("Android SDK", MOBILE),
    "junit": Marker("JUnit", TESTING),
}

COMPOSER_PACKAGES: dict[str, Marker] = {
    "laravel/framework": Marker("Laravel", BACKEND),
    "symfony/symfony": Marker("Symfony", BACKEND),
    "symfony/framework-bundle": Marker("Symfony", BACKEND),
    "slim/slim": Marker("Slim", BACKEND),
    "codeigniter4/framework": Marker("CodeIgniter", BACKEND),
}

GEM_PACKAGES: dict[str, Marker] = {
    "rails": Marker("Ruby on Rails", BACKEND),
    "sinatra": Marker("Sinatra", BACKEND),
    "rspec": Marker("RSpec", TESTING),
}

#: `.csproj`: `<PackageReference Include="...">`.
NUGET_PACKAGES: dict[str, Marker] = {
    "microsoft.aspnetcore.app": Marker("ASP.NET Core", BACKEND),
    "microsoft.aspnetcore": Marker("ASP.NET Core", BACKEND),
    "microsoft.entityframeworkcore": Marker("Entity Framework Core", DATABASE),
    "xunit": Marker("xUnit", TESTING), "nunit": Marker("NUnit", TESTING),
}

# ── infraestructura: el archivo existe, y eso ya es la prueba ───────────────
INFRA_BY_NAME: dict[str, Marker] = {
    "cmakelists.txt": Marker("CMake", BUILD),
    "makefile": Marker("Make", BUILD),
    "meson.build": Marker("Meson", BUILD),
    "dockerfile": Marker("Docker", CONTAINER),
    "docker-compose.yml": Marker("Docker Compose", CONTAINER),
    "docker-compose.yaml": Marker("Docker Compose", CONTAINER),
    "cargo.toml": Marker("Cargo", BUILD),
    "pom.xml": Marker("Maven", BUILD),
    "go.mod": Marker("Go modules", BUILD),
}
INFRA_BY_EXT: dict[str, Marker] = {
    ".vcxproj": Marker("MSBuild / Visual Studio", BUILD),
    ".sln": Marker("Visual Studio", BUILD),
    ".gradle": Marker("Gradle", BUILD),
    ".bazel": Marker("Bazel", BUILD),
    ".ninja": Marker("Ninja", BUILD),
    ".pro": Marker("qmake", BUILD),
    ".pri": Marker("qmake", BUILD),
    ".csproj": Marker("MSBuild / .NET", BUILD),
}


# ── leer cada manifiesto: sólo los nombres de paquete, nada más ─────────────
def _npm_deps(text: str) -> set[str]:
    try:
        data = json.loads(text)
    except ValueError:
        return set()
    if not isinstance(data, dict):
        return set()
    out: set[str] = set()
    for key in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies"):
        section = data.get(key)
        if isinstance(section, dict):
            out.update(str(k).lower() for k in section)
    return out


def _composer_deps(text: str) -> set[str]:
    try:
        data = json.loads(text)
    except ValueError:
        return set()
    if not isinstance(data, dict):
        return set()
    out: set[str] = set()
    for key in ("require", "require-dev"):
        section = data.get(key)
        if isinstance(section, dict):
            out.update(str(k).lower() for k in section)
    return out


_REQ_LINE = re.compile(r'^\s*([A-Za-z0-9_.\-]+)')


def _requirements_deps(text: str) -> set[str]:
    out: set[str] = set()
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if not line or line.startswith(("-", "git+", "http")):
            continue
        m = _REQ_LINE.match(line)
        if m:
            out.add(m.group(1).lower())
    return out


_TOML_KEY = re.compile(r'^\s*"?([A-Za-z0-9_.\-]+)"?\s*=')
_PEP621_NAME = re.compile(r'["\']([A-Za-z0-9_.\-]+)')


def _pyproject_deps(text: str) -> set[str]:
    """Barrido de línea, no un TOML de verdad —igual que el resto del
    escáner, ver `scanner.py`—: sólo hace falta reconocer nombres de
    paquete dentro de las secciones de dependencias habituales, de Poetry
    o de PEP 621, sin necesitar un parser TOML completo."""
    out: set[str] = set()
    in_deps = False
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("["):
            in_deps = "dependencies" in line.lower()
            continue
        if in_deps:
            m = _TOML_KEY.match(line)
            if m and m.group(1).lower() != "python":
                out.add(m.group(1).lower())
        if "dependencies" in raw.lower() and "=" in raw:
            for m in _PEP621_NAME.finditer(raw.split("=", 1)[1]):
                out.add(m.group(1).lower())
    return out


def _cargo_deps(text: str) -> set[str]:
    out: set[str] = set()
    in_deps = False
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("["):
            section = line.strip("[]").lower()
            in_deps = section.startswith(("dependencies", "dev-dependencies",
                                          "build-dependencies"))
            continue
        if in_deps:
            m = _TOML_KEY.match(line)
            if m:
                out.add(m.group(1).lower())
    return out


_GO_REQUIRE = re.compile(r'^\s*([\w.\-]+(?:/[\w.\-]+)+)\s+v[\d.]', re.M)


def _go_deps(text: str) -> set[str]:
    return {m.group(1).lower() for m in _GO_REQUIRE.finditer(text)}


_GEM_LINE = re.compile(r'^\s*gem\s+["\']([A-Za-z0-9_.\-]+)', re.M)


def _gemfile_deps(text: str) -> set[str]:
    return {m.group(1).lower() for m in _GEM_LINE.finditer(text)}


_GRADLE_COORD = re.compile(r'[\'"]([\w.\-]+):([\w.\-]+):[\w.\-]+[\'"]')


def _gradle_deps(text: str) -> set[str]:
    out: set[str] = set()
    for m in _GRADLE_COORD.finditer(text):
        out.add(m.group(1).lower())
        out.add(m.group(2).lower())
    return out


_MAVEN_ARTIFACT = re.compile(r'<artifactId>\s*([\w.\-]+)\s*</artifactId>')


def _maven_deps(text: str) -> set[str]:
    return {m.group(1).lower() for m in _MAVEN_ARTIFACT.finditer(text)}


_CSPROJ_PKG = re.compile(r'<PackageReference\s+Include="([\w.\-]+)"', re.I)


def _csproj_deps(text: str) -> set[str]:
    return {m.group(1).lower() for m in _CSPROJ_PKG.finditer(text)}


#: nombre de archivo (en minúsculas) → (lector, tabla de nombre exacto)
_MANIFEST_READERS: dict[str, tuple] = {
    "package.json": (_npm_deps, NPM_PACKAGES),
    "requirements.txt": (_requirements_deps, PYPI_PACKAGES),
    "pyproject.toml": (_pyproject_deps, PYPI_PACKAGES),
    "cargo.toml": (_cargo_deps, CARGO_PACKAGES),
    "go.mod": (_go_deps, None),                       # tabla por subcadena, ver abajo
    "pom.xml": (_maven_deps, JVM_ARTIFACTS),
    "build.gradle": (_gradle_deps, JVM_ARTIFACTS),
    "build.gradle.kts": (_gradle_deps, JVM_ARTIFACTS),
    "composer.json": (_composer_deps, COMPOSER_PACKAGES),
    "gemfile": (_gemfile_deps, GEM_PACKAGES),
}


def _lookup(table: dict[str, Marker], dep: str) -> Marker | None:
    marker = table.get(dep)
    if marker is not None:
        return marker
    # Un paquete con alcance, `@nestjs/core`, puede declararse sin el
    # prefijo en tablas que no lo llevan escrito exactamente igual — se
    # prueba también sin la parte de alcance (`nestjs/core` → `core` no
    # basta, así que sólo se corta el `@`).
    if dep.startswith("@"):
        return table.get(dep[1:])
    return None


def _read_text(root: Path, rel_path: str) -> str:
    try:
        return (root / rel_path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _role_mix(files) -> dict[Role, int]:
    counts: dict[Role, int] = {}
    for f in files:
        if f.role is Role.BUILD:
            continue
        counts[f.role] = counts.get(f.role, 0) + 1
    return counts


def _classify_shape(findings: tuple[Finding, ...], role_mix: dict[Role, int],
                    languages: tuple[str, ...]) -> tuple[str, tuple[str, ...]]:
    total = sum(role_mix.values())
    graphic = role_mix.get(Role.GRAPHIC, 0)
    data_store = role_mix.get(Role.DATA, 0) + role_mix.get(Role.STORE, 0)

    def has(category: str) -> bool:
        return any(f.marker.category == category for f in findings)

    def names(category: str) -> list[str]:
        seen: list[str] = []
        for f in findings:
            if f.marker.category == category and f.marker.name not in seen:
                seen.append(f.marker.name)
        return seen

    if has(FRONTEND) and has(BACKEND):
        return ("full-stack  (frontend + backend)",
                (f"frontend: {', '.join(names(FRONTEND))}",
                 f"backend: {', '.join(names(BACKEND))}"))
    if has(FRONTEND):
        return "frontend", (f"usa {', '.join(names(FRONTEND))}",)
    if has(BACKEND):
        return "backend", (f"usa {', '.join(names(BACKEND))}",)
    if has(MOBILE):
        return "aplicación móvil", (f"usa {', '.join(names(MOBILE))}",)
    if has(DESKTOP):
        return "aplicación de escritorio", (f"usa {', '.join(names(DESKTOP))}",)
    if has(DATA_SCIENCE):
        return ("datos / aprendizaje automático",
                (f"usa {', '.join(names(DATA_SCIENCE))}",))

    # Sin manifiesto reconocido: se decide por la mezcla de PAPELES que el
    # escáner ya calculó archivo a archivo — cubre entornos gráficos (Qt,
    # GTK, Win32...) que ninguna tabla de manifiestos podría enumerar.
    if total == 0:
        return "sin señales suficientes", ("no hay archivos de código fuente indexados",)
    if graphic and graphic / total >= 0.15:
        return ("aplicación de escritorio",
                (f"{graphic} de {total} archivos con papel «{Role.GRAPHIC.value}» "
                 "según el clasificador del proyecto (sin manifiesto de "
                 "ningún framework conocido)",))
    if data_store and data_store / total >= 0.25:
        return ("backend / servicio",
                (f"{data_store} de {total} archivos con papel «{Role.DATA.value}» "
                 f"o «{Role.STORE.value}» según el clasificador del proyecto "
                 "(sin manifiesto de ningún framework conocido)",))
    low_level = tuple(l for l in languages if l in LOW_LEVEL_LANGS)
    if low_level and has(BUILD):
        return ("sistemas / bajo nivel",
                (f"lenguaje de bajo nivel ({', '.join(low_level)}) con "
                 f"infraestructura de compilación: {', '.join(names(BUILD))}",))
    return ("biblioteca / herramienta",
            ("ni interfaz ni servidor claros en la mezcla de papeles del "
             "proyecto, y ningún manifiesto de framework reconocido",))


def detect_stack(view) -> StackReport:
    """La foto de stack de `view`.  Reutiliza el índice ya construido: los
    manifiestos son los archivos que el escáner ya guardó como
    `Kind.BUILD` (`view.build_files`), no un recorrido nuevo del disco."""
    languages = tuple(sorted({f.lang for f in view.files if f.lang}))
    findings: list[Finding] = []
    seen: set[tuple[str, str]] = set()

    def add(marker: Marker, why: str) -> None:
        key = (marker.name, marker.category)
        if key not in seen:
            seen.add(key)
            findings.append(Finding(marker, why))

    for row in view.build_files:
        filename = Path(row.path).name.lower()
        ext = Path(row.path).suffix.lower()

        reader_entry = _MANIFEST_READERS.get(filename)
        if reader_entry is None and ext == ".csproj":
            reader_entry = (_csproj_deps, NUGET_PACKAGES)
        if reader_entry is not None:
            reader, table = reader_entry
            text = _read_text(view.root, row.path)
            if text:
                deps = reader(text)
                if filename == "go.mod":
                    for dep in deps:
                        for needle, marker in GO_MODULES:
                            if needle in dep:
                                add(marker, f"«{dep}» en {row.path}")
                elif table is not None:
                    for dep in deps:
                        marker = _lookup(table, dep)
                        if marker is not None:
                            add(marker, f"«{dep}» declarado en {row.path}")

        infra = INFRA_BY_NAME.get(filename) or INFRA_BY_EXT.get(ext)
        if infra is not None:
            add(infra, f"{row.path} presente en el proyecto")

    role_mix = _role_mix(view.files)
    shape, shape_why = _classify_shape(tuple(findings), role_mix, languages)
    findings.sort(key=lambda f: (f.marker.category, f.marker.name))
    return StackReport(languages=languages, findings=tuple(findings),
                       shape=shape, shape_why=shape_why)
