"""
theme.py — el único sitio donde hay un color escrito.

Antes había tres: una hoja de estilos en la ventana, una tabla de constantes en
el grafo y una tercera en los papeles.  El ámbar de «esto está activo» aparecía
escrito a mano en catorce sitios con dos tonos distintos, y cambiar el fondo era
buscar `#121216` por todo el proyecto.  Aquí es un dato, se pide por su nombre y
se cambia en un renglón.

Los nombres dicen para qué sirve el color, no de qué color es.  `ACCENT` es «lo
que el usuario está mirando ahora»; que hoy sea ámbar es una decisión de esta
paleta y no un hecho del programa.  Un nombre como `AMARILLO` obliga a mentir el
día que deje de ser amarillo.

Nada de esto importa Qt: son cadenas y números.  La ventana los recibe tal cual
—QML entiende `"#E8B339"` sin ayuda— y el pintor los convierte a `QColor` una
sola vez al arrancar.
"""
from __future__ import annotations

import colorsys
from dataclasses import asdict, dataclass, field

from ..core.model import Role


@dataclass(frozen=True)
class Palette:
    """Los colores del cromo: lo que no depende del proyecto que se mire."""

    # ── superficies, de la más honda a la más alta ──────────────────────────
    # Negro puro de verdad —pedido tal cual, «full negra»—, no el gris casi
    # negro de antes. Con el fondo YA en el suelo de la escala no queda sitio
    # para que `canvas` sea más oscuro todavía que `background` —como sí lo
    # era antes—, así que los dos comparten el mismo negro; lo que separa un
    # panel de otro pasa a ser sólo la propia escalera surface/raised/overlay
    # de aquí para arriba, un poco más espaciada que antes para que se note
    # el escalón sobre un fondo que ya no da ningún margen por debajo.
    canvas: str = "#000000"          # el lienzo del grafo
    background: str = "#000000"      # el fondo de la ventana
    surface: str = "#0A0A0A"         # paneles
    raised: str = "#141414"          # tarjetas, filas sobre panel
    overlay: str = "#1C1C1C"         # menús, emergentes

    # ── líneas ──────────────────────────────────────────────────────────────
    border: str = "#262626"
    border_strong: str = "#3A3A3A"
    grid: str = "#101010"

    # ── tinta ───────────────────────────────────────────────────────────────
    # Blanco puro para el texto principal —«su letra blanca», pedido tal
    # cual—. `ink_dim`/`ink_faint` se aclaran un punto respecto a antes para
    # seguir leyéndose de un vistazo ahora que compiten con negro puro en vez
    # de con el gris de antes, que ya les daba parte del contraste gratis.
    ink: str = "#FFFFFF"
    ink_dim: str = "#B8B8B8"
    ink_faint: str = "#7A7A7A"
    ink_inverse: str = "#000000"

    # ── significado ─────────────────────────────────────────────────────────
    accent: str = "#E8B339"          # lo que se está mirando
    accent_soft: str = "#3A2F16"
    accent_alt: str = "#C9A45C"      # el bronce del sello de Chimera: va junto
                                      # al ámbar sólo en los sitios de marca, no
                                      # sustituye a `accent` en el resto
    positive: str = "#4ADE9B"        # depende de mí
    info: str = "#4C9AFF"            # yo dependo de él
    danger: str = "#EF5350"          # dependencia hacia atrás
    warning: str = "#F2A63B"
    muted: str = "#4A4A57"           # aristas apagadas

    def as_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass(frozen=True)
class Typography:
    """Dos familias y una escala.  Ni una más."""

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
    """Espaciado, radios y tiempos.

    La escala es de cuatro en cuatro porque una escala libre acaba siendo
    dieciséis márgenes distintos que nadie recuerda y que no se alinean entre
    paneles.
    """

    space_1: int = 4
    space_2: int = 8
    space_3: int = 12
    space_4: int = 16
    space_5: int = 24
    space_6: int = 32
    radius_small: int = 4
    radius: int = 7
    radius_large: int = 12
    fast: int = 110                  # milisegundos
    normal: int = 190
    slow: int = 320

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


#: El color de cada papel.  Es el mismo en la lista, en el grafo y en la
#: leyenda porque sale de aquí: cuando estaban en dos tablas, la leyenda decía
#: una cosa y el grafo pintaba otra.
ROLE_COLORS: dict[Role, str] = {
    Role.GRAPHIC: "#4C9AFF",
    Role.LOGIC: "#4ADE9B",
    Role.DATA: "#E04A9B",
    Role.STORE: "#F2A63B",
    Role.TYPES: "#B388FF",
    Role.ENTRY: "#E8B339",
    Role.BUILD: "#7C7C85",
    Role.OTHER: "#5E5E66",
}

#: Para colorear por carpeta, cuando el papel no es lo que se está mirando.
#: Ocho tonos elegidos a mano que se distinguen entre sí incluso en una hoja
#: de 3 px de grosor. Mientras alcancen, ganan siempre a los generados: se
#: han mirado uno a uno y los generados no.
CATEGORICAL: tuple[str, ...] = (
    "#4C9AFF", "#4ADE9B", "#E04A9B", "#F2A63B",
    "#B388FF", "#2EC5C5", "#FF7A5C", "#9AB040",
)


def _hue(hex_color: str) -> float:
    """El tono de un color, de 0 a 1.  Lo único que hace falta para ordenarlos
    como los ordena el ojo: primero los cálidos, luego los fríos."""
    red = int(hex_color[1:3], 16) / 255.0
    green = int(hex_color[3:5], 16) / 255.0
    blue = int(hex_color[5:7], 16) / 255.0
    return colorsys.rgb_to_hls(red, green, blue)[0]


#: Cuántos puestos se avanza en el círculo de tono de un nivel de sangría al
#: siguiente.  Tres y ocho no tienen divisor común, así que la vuelta pasa por
#: los OCHO colores sin repetir ninguno, y a la vez deja 135° entre un nivel y
#: el de al lado — que es de lo que va esto.
_RAINBOW_STEP = 3

#: Los MISMOS ocho colores de `CATEGORICAL` para el arcoíris de sangría del
#: editor, en el orden en que se leen mejor pegados unos a otros.
#:
#: Se probaron los dos órdenes obvios y ninguno vale.  El de `CATEGORICAL`
#: está pensado para una lista de carpetas y salta a lo loco.  Y ordenarlos
#: por tono —que fue lo primero que se hizo aquí— tiene el defecto contrario:
#: coral, naranja y oliva son vecinos en el círculo, así que los tres primeros
#: niveles de sangría, que son justo los que tiene casi todo el código, salían
#: del mismo calor y se leían como UNA mancha marrón en vez de como tres
#: escalones.
#:
#: Así que se recorre el círculo por tono, pero a saltos de `_RAINBOW_STEP`:
#: los ocho colores siguen estando, cada uno una sola vez, y dos niveles
#: contiguos caen en lados opuestos del círculo.
RAINBOW: tuple[str, ...] = tuple(
    sorted(CATEGORICAL, key=_hue)[(i * _RAINBOW_STEP) % len(CATEGORICAL)]
    for i in range(len(CATEGORICAL)))


def categorical_palette(n: int) -> tuple[str, ...]:
    """`n` colores para carpetas sin que ninguna repita el color de otra.

    `CATEGORICAL[i % 8]` era la cuenta de antes, y con nueve carpetas de
    primer nivel —o nueve capas: a TradingTuff le pasa— la novena repetía el
    color de la primera. Dos carpetas sin nada que ver pintadas igual no es
    una categoría: es la paleta quedándose corta y disimulándolo. Aquí no
    hay techo: por debajo de nueve se devuelven los ocho de siempre tal
    cual; por encima se reparte el círculo de tono entero entre las que
    hagan falta, así que la carpeta 9, 20 o 40 saca un color que no es el de
    ninguna otra.
    """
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
    """La paleta completa, lista para dársela a la ventana o al pintor."""

    palette: Palette = field(default_factory=Palette)
    typography: Typography = field(default_factory=Typography)
    metrics: Metrics = field(default_factory=Metrics)

    def as_dict(self) -> dict[str, object]:
        """Todo el tema en un diccionario plano, para exponerlo a QML."""
        data: dict[str, object] = {}
        data.update(self.palette.as_dict())
        data.update(self.typography.as_dict())
        data.update(self.metrics.as_dict())
        data["roleColors"] = {role.value: color
                              for role, color in ROLE_COLORS.items()}
        data["categorical"] = list(CATEGORICAL)
        return data


THEME = Theme()

#: CODE con los colores de un IDE de siempre —grises neutros, azul para lo
#: activo—, como el editor que el usuario tiene al lado, y no con el negro y el
#: ámbar del resto de Chimera. Sólo cambia lo que difiere; lo demás es THEME.
TEMA_CODE: dict[str, str] = {
    "canvas": "#1F1F1F",
    "background": "#1F1F1F",        # el código
    "surface": "#181818",           # barras, árbol, pestañas, pie
    "raised": "#2A2D2E",            # al pasar el ratón, la línea activa
    "overlay": "#252526",           # menús y ventanitas
    "border": "#2B2B2B",
    "border_strong": "#3C3C3C",
    "grid": "#1A1A1A",
    "ink": "#CCCCCC",
    "ink_dim": "#9D9D9D",
    "ink_faint": "#6E7681",
    "ink_inverse": "#FFFFFF",
    "accent": "#0078D4",
    "accent_soft": "#1B3A57",
    "accent_alt": "#0078D4",
    "positive": "#2EA043",
    "info": "#3794FF",
    "danger": "#F85149",
    "warning": "#CCA700",
    "muted": "#4D4D4D",
    "selection": "#264F78",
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
    """El mismo color con transparencia, en el formato `#AARRGGBB` de Qt.

    Se hace con cadenas y no con `QColor` para que esto siga siendo un módulo
    sin Qt: lo usan por igual el pintor y las hojas de estilo declarativas.
    """
    value = max(0, min(255, round(alpha * 255)))
    return f"#{value:02X}{hex_color.lstrip('#')}"
