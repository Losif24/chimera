"""theme.py — el único sitio con colores escritos; sin Qt, se piden por su nombre."""
from __future__ import annotations

import colorsys
import os
import sys
from dataclasses import asdict, dataclass, field
from functools import lru_cache

from ..core.model import Role


@dataclass(frozen=True)
class Palette:
    """Los colores del cromo: lo que no depende del proyecto que se mire."""

    # superficies, de la más honda a la más alta
    canvas: str = "#000000"
    background: str = "#000000"
    surface: str = "#0A0A0A"
    raised: str = "#141414"
    overlay: str = "#1C1C1C"

    # líneas
    border: str = "#262626"
    border_strong: str = "#3A3A3A"
    grid: str = "#101010"

    # tinta
    ink: str = "#FFFFFF"
    ink_dim: str = "#B8B8B8"
    ink_faint: str = "#7A7A7A"
    ink_inverse: str = "#000000"

    # significado: lo activo va en blanco y se marca invirtiendo el bloque
    accent: str = "#FFFFFF"
    accent_soft: str = "#262626"
    accent_alt: str = "#FFFFFF"
    positive: str = "#4ADE9B"        # depende de mí
    info: str = "#4C9AFF"            # yo dependo de él
    danger: str = "#EF5350"          # dependencia hacia atrás
    warning: str = "#FF7A5C"
    muted: str = "#666666"           # aristas apagadas

    def as_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass(frozen=True)
class Typography:
    """Dos familias y una escala."""

    ui: str = "Segoe UI"
    mono: str = "Cascadia Mono, Consolas, monospace"
    tiny: int = 10
    small: int = 11
    body: int = 12
    medium: int = 13
    large: int = 16
    title: int = 21
    weight_normal: int = 400
    weight_medium: int = 600
    weight_bold: int = 700

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class Metrics:
    """Espaciado de cuatro en cuatro, radios y tiempos (ms)."""

    space_1: int = 4
    space_2: int = 8
    space_3: int = 12
    space_4: int = 16
    space_5: int = 24
    space_6: int = 32
    radius_small: int = 4
    radius: int = 7
    radius_large: int = 12
    fast: int = 110
    normal: int = 190
    slow: int = 320

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


#: Un color por papel, el mismo en la lista, el grafo y la leyenda. Sin ámbar.
ROLE_COLORS: dict[Role, str] = {
    Role.GRAPHIC: "#4C9AFF",
    Role.LOGIC: "#4ADE9B",
    Role.DATA: "#E04A9B",
    Role.STORE: "#FF7A5C",
    Role.TYPES: "#B388FF",
    Role.ENTRY: "#E6E6E6",
    Role.BUILD: "#7C7C85",
    Role.OTHER: "#5E5E66",
}

#: Carpetas y zonas: ocho tonos a mano que se distinguen incluso en 3 px, sin amarillos.
CATEGORICAL: tuple[str, ...] = (
    "#4C9AFF", "#4ADE9B", "#E04A9B", "#E6E6E6",
    "#B388FF", "#2EC5C5", "#FF7A5C", "#7C8CFF",
)

#: Dominios de la arquitectura y su color (rama y capas): el mapa se lee por barrios antes que
#: por archivos. Orden de la tabla de palabras = desempate; la carpeta más honda manda.
DOMAIN_COLORS: dict[str, str] = {
    "core": "#4C9AFF", "ui": "#22D3EE", "analysis": "#B388FF", "indicators": "#4ADE9B",
    "data": "#F2C744", "orchestration": "#FF8A3D", "external": "#7C7C85",
}
_DOMAIN_WORDS: tuple[tuple[str, frozenset[str]], ...] = (
    ("external", frozenset({"vendor", "third_party", "thirdparty", "3rdparty", "external", "extern",
                            "deps", "node_modules", "site-packages", "libs"})),
    ("indicators", frozenset({"indicators", "indicator", "indicadores", "signals", "senales",
                              "strategies", "estrategias"})),
    ("analysis", frozenset({"analysis", "analisis", "análisis", "analytics", "metrics", "stats",
                            "ml", "learning", "aprendizaje"})),
    ("data", frozenset({"data", "datos", "store", "storage", "db", "database", "repository",
                        "persistence", "cache", "io", "models", "schemas", "migrations"})),
    ("orchestration", frozenset({"orchestration", "services", "service", "engine", "engines",
                                 "pipeline", "workers", "jobs", "tasks", "scheduler", "bridge",
                                 "controllers", "api", "server", "cli"})),
    ("ui", frozenset({"ui", "qml", "gui", "view", "views", "components", "widgets", "screens",
                      "pages", "features", "frontend", "render", "web", "templates", "styles", "assets"})),
    ("core", frozenset({"core", "kernel", "base", "common", "shared", "lib", "utils", "util",
                        "helpers", "domain", "types", "config", "model"})),
)
#: Sin palabra conocida, por turno entre los seis con color (el gris queda para lo de fuera).
_DOMAIN_TURNO = ("core", "ui", "analysis", "indicators", "data", "orchestration")


def domain_of(name: str) -> str:
    """El dominio de una carpeta («core/analysis» → analysis); "" si ninguna parte suena."""
    for parte in reversed(name.replace("\\", "/").lower().split("/")):
        for dominio, palabras in _DOMAIN_WORDS:
            if parte in palabras:
                return dominio
    return ""


def domain_color(name: str, turno: int) -> str:
    """Su color de dominio; sin dominio, el que le toque por `turno` (su puesto entre las carpetas)."""
    return DOMAIN_COLORS[domain_of(name) or _DOMAIN_TURNO[turno % len(_DOMAIN_TURNO)]]


#: Los ocho del arcoíris de sangría de CODE, que conserva su paleta de siempre.
ARCOIRIS_CODE: tuple[str, ...] = (
    "#4C9AFF", "#4ADE9B", "#E04A9B", "#F2A63B",
    "#B388FF", "#2EC5C5", "#FF7A5C", "#9AB040",
)


def _hue(hex_color: str) -> float:
    red = int(hex_color[1:3], 16) / 255.0
    green = int(hex_color[3:5], 16) / 255.0
    blue = int(hex_color[5:7], 16) / 255.0
    return colorsys.rgb_to_hls(red, green, blue)[0]


#: Por tono a saltos de 3 (primo con 8): dos niveles seguidos caen en lados opuestos del círculo.
_RAINBOW_STEP = 3
RAINBOW: tuple[str, ...] = tuple(
    sorted(ARCOIRIS_CODE, key=_hue)[(i * _RAINBOW_STEP) % len(ARCOIRIS_CODE)]
    for i in range(len(ARCOIRIS_CODE)))


@lru_cache(maxsize=64)
def categorical_palette(n: int) -> tuple[str, ...]:
    """`n` colores sin repetir: los ocho de siempre y, pasado eso, el círculo repartido.

    Guardada: la rama la pedía una vez por carpeta, y en Django eran 206 círculos de 206 colores (1,4 s)."""
    if n <= 0:
        return ()
    if n <= len(CATEGORICAL):
        return CATEGORICAL[:n]
    step = 1.0 / n
    colors = []
    for i in range(n):
        r, g, b = colorsys.hls_to_rgb((i * step) % 1.0, 0.64, 0.60)
        colors.append(f"#{round(r * 255):02X}{round(g * 255):02X}{round(b * 255):02X}")
    return tuple(colors)


@dataclass(frozen=True)
class Theme:
    """La paleta completa, lista para la ventana o el pintor."""

    palette: Palette = field(default_factory=Palette)
    typography: Typography = field(default_factory=Typography)
    metrics: Metrics = field(default_factory=Metrics)

    def as_dict(self) -> dict[str, object]:
        """Todo el tema en un diccionario plano, para QML."""
        data: dict[str, object] = {}
        data.update(self.palette.as_dict())
        data.update(self.typography.as_dict())
        data.update(self.metrics.as_dict())
        data["roleColors"] = {role.value: color for role, color in ROLE_COLORS.items()}
        data["categorical"] = list(CATEGORICAL)
        # Encendido = bloque invertido (fondo de acento, tinta inversa), también en CODE.
        data["invert"] = True
        # Sin animaciones: todo lo que usa `fast`/`normal`/`slow` pasa a ser instantáneo, y lo que
        # se mueve o crece (el hundimiento al pulsar) mira `reducedMotion` para no hacerlo.
        data["reducedMotion"] = animaciones_reducidas()
        if data["reducedMotion"]:
            data.update(fast=0, normal=0, slow=0)
        return data


@lru_cache(maxsize=1)
def animaciones_reducidas() -> bool:
    """Si quien usa el equipo apagó las animaciones (Windows: «Mostrar animaciones»).
    `CHIMERA_SIN_ANIMACIONES=1` (o `0`) manda sobre el sistema, para probar y para quien lo quiera así."""
    forzado = os.environ.get("CHIMERA_SIN_ANIMACIONES", "").strip().lower()
    if forzado:
        return forzado not in ("0", "no", "false")
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        encendidas = ctypes.c_int(1)
        # SPI_GETCLIENTAREAANIMATION
        if ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(encendidas), 0):
            return not encendidas.value
    except (OSError, AttributeError):
        pass
    return False


THEME = Theme()

#: CODE con los grises de un IDE y el blanco de Chimera para lo activo (no el azul de VS Code).
TEMA_CODE: dict[str, str] = {
    "canvas": "#171717",
    "background": "#171717",        # el código: un peldaño MÁS CLARO que lo que lo rodea
    "surface": "#0F0F0F",           # barras, árbol, pestañas, pie: el marco oscuro del código
    "raised": "#242424",            # al pasar el ratón, la línea activa
    "overlay": "#1E1E1E",           # menús y ventanitas
    "border": "#232323",
    "border_strong": "#3A3A3A",
    "grid": "#121212",
    "ink": "#D2D2D2",
    # Los dos secundarios, medidos: ≥ 4,5:1 sobre el código, las barras, los menús y el fondo
    # al pasar el ratón (el «#737373» de antes se quedaba en 3,0–3,7:1 y no se leía).
    "ink_dim": "#AAAAAA",
    "ink_faint": "#919191",
    "ink_inverse": "#171717",       # la tinta sobre un bloque blanco
    "accent": "#FFFFFF",
    "accent_soft": "#303030",
    "accent_alt": "#FFFFFF",
    "positive": "#2EA043",
    "info": "#3794FF",
    "danger": "#F85149",
    "warning": "#CCA700",
    "muted": "#4D4D4D",
    "selection": "#414141",
}

#: El resaltado de fábrica de CODE: el de VS Code (Dark Modern).
SINTAXIS_CODE: dict[str, str] = {
    "conditional": "#C586C0",       # if, for, return…
    "keyword": "#569CD6",           # def, class, import…
    "comment": "#6A9955",
    "string": "#CE9178",
    "number": "#B5CEA8",
    "function": "#DCDCAA",
    "decorator": "#DCDCAA",
}


def tema_code() -> dict[str, object]:
    """El tema entero de las ventanas de CODE."""
    datos = THEME.as_dict()
    datos.update(TEMA_CODE)
    return datos


def with_alpha(hex_color: str, alpha: float) -> str:
    """El mismo color con transparencia, como `#AARRGGBB` de Qt (sin Qt)."""
    value = max(0, min(255, round(alpha * 255)))
    return f"#{value:02X}{hex_color.lstrip('#')}"
