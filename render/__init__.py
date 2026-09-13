"""
render — de un proyecto analizado a un dibujo.

`theme`, `scene` y `layout` no importan Qt: son colores, coordenadas y
matemáticas.  `painter` e `icons` sí, porque a partir de ahí hay que poner
píxeles en algún sitio.  La frontera está donde tiene que estar: se puede
comprobar dónde cae un nodo sin abrir una ventana.
"""
from __future__ import annotations

from . import charts, icons, layout, theme
from .charts import hotspot_map, size_histogram, zone_bars
from .layout import LAYOUTS, ColorScheme, concept_map, layers, neighbourhood, weight_map
from .scene import Emphasis, Frame, Label, Link, Node, NodeShape, Scene
from .theme import CATEGORICAL, ROLE_COLORS, THEME, Theme, categorical_palette, with_alpha

__all__ = ["THEME", "Theme", "ROLE_COLORS", "CATEGORICAL", "categorical_palette",
           "with_alpha",
           "Scene", "Node", "Link", "Frame", "Label", "NodeShape",
           "Emphasis", "ColorScheme", "LAYOUTS", "concept_map", "layers",
           "neighbourhood", "weight_map", "hotspot_map", "zone_bars",
           "size_histogram", "layout", "theme", "icons", "charts"]
