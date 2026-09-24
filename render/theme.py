"""theme.py — el único sitio con colores escritos; sin Qt, se piden por su nombre."""
from __future__ import annotations

import colorsys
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
        return data


THEME = Theme()

#: CODE con los grises de un IDE y el blanco de Chimera para lo activo (no el azul de VS Code).
TEMA_CODE: dict[str, str] = {
    "canvas": "#1F1F1F",
    "background": "#1F1F1F",        # el código
    "surface": "#181818",           # barras, árbol, pestañas, pie
    "raised": "#2A2A2A",            # al pasar el ratón, la línea activa
    "overlay": "#252526",           # menús y ventanitas
    "border": "#2B2B2B",
    "border_strong": "#3C3C3C",
    "grid": "#1A1A1A",
    "ink": "#CCCCCC",
    "ink_dim": "#9D9D9D",
    "ink_faint": "#737373",
    "ink_inverse": "#1F1F1F",       # la tinta sobre un bloque blanco
    "accent": "#FFFFFF",
    "accent_soft": "#383838",
    "accent_alt": "#FFFFFF",
    "positive": "#2EA043",
    "info": "#3794FF",
    "danger": "#F85149",
    "warning": "#CCA700",
    "muted": "#4D4D4D",
    "selection": "#454545",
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
