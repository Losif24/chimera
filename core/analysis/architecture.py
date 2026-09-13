"""
architecture.py — las capas, su orden y quién se lo salta.

Una capa es una carpeta de primer nivel.  El orden entre ellas no lo escribe
nadie: se DEDUCE de quién llama a quién.  Si `UI` llama mucho a `Core` y `Core`
casi nunca a `UI`, entonces `Core` está debajo, y una flecha de `Core` hacia
`UI` es una dependencia HACIA ATRÁS: la arquitectura al revés.

**El signo.**  En el diseño anterior esta prueba estaba invertida en los tres
sitios donde se usaba, así que pintaba en rojo las cientos de dependencias sanas
`UI → Core` y dejaba pasar limpias las pocas malas.  Un informe que marca lo
correcto y aprueba lo incorrecto es peor que no tener informe: enseña a
ignorarlo.  Ahora el orden y la prueba viven aquí, en un solo sitio, y todo el
que la necesita la pide — no hay tres copias que puedan discrepar.

**El orden.**  Antes salía de restar llamadas: cada capa sumaba un punto por
cada flecha que salía y restaba uno por cada una que entraba.  Eso ordena bien
cuando las capas son limpias y se equivoca en cuanto una capa gorda llama mucho
a todo.  Ahora se ordena topológicamente por el peso de las flechas entre
capas, que resiste mucho mejor a una capa dominante.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..model import Role
from ..store.repository import FileRow
from .graph import DependencyGraph


@dataclass
class LayerLink:
    """Cuántas veces una capa llama a otra."""

    src: str
    dst: str
    weight: int


@dataclass
class Violation:
    """Una dependencia que va hacia abajo en la pila, o sea al revés."""

    src: str
    dst: str
    src_layer: str
    dst_layer: str
    distance: int          # cuántos escalones se salta hacia atrás


@dataclass
class Architecture:
    """La foto de capas de un proyecto."""

    order: list[str] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)
    lines: dict[str, int] = field(default_factory=dict)
    dominant: dict[str, Role] = field(default_factory=dict)
    links: list[LayerLink] = field(default_factory=list)
    violations: list[Violation] = field(default_factory=list)
    mutual: list[tuple[str, str, int, int]] = field(default_factory=list)

    def rank(self, layer: str) -> int:
        try:
            return self.order.index(layer)
        except ValueError:
            return len(self.order)

    def is_backward(self, src_layer: str, dst_layer: str) -> bool:
        """Depender de una capa que está POR ENCIMA en la pila.

        Las capas van de abajo arriba: el índice 0 es la más básica.  Que una
        capa baja dependa de una alta es la violación; al revés es lo normal y
        lo esperable.
        """
        return self.rank(src_layer) < self.rank(dst_layer)

    @property
    def health(self) -> float:
        """De 0 a 1: qué parte de las flechas entre capas va en el buen sentido."""
        total = sum(link.weight for link in self.links)
        if not total:
            return 1.0
        bad = sum(link.weight for link in self.links
                  if self.is_backward(link.src, link.dst))
        return 1.0 - bad / total


def analyse(files: list[FileRow], graph: DependencyGraph) -> Architecture:
    """Deduce el orden de las capas y encuentra a quien se lo salta."""
    layer_of = {f.path: f.layer for f in files}
    arch = Architecture()

    for f in files:
        arch.counts[f.layer] = arch.counts.get(f.layer, 0) + 1
        arch.lines[f.layer] = arch.lines.get(f.layer, 0) + f.lines

    role_mix: dict[str, dict[Role, int]] = {}
    for f in files:
        bucket = role_mix.setdefault(f.layer, {})
        bucket[f.role] = bucket.get(f.role, 0) + 1
    arch.dominant = {layer: max(mix, key=lambda r: mix[r])
                     for layer, mix in role_mix.items()}

    weights: dict[tuple[str, str], int] = {}
    for src, targets in graph.out.items():
        src_layer = layer_of.get(src)
        if src_layer is None:
            continue
        for dst in targets:
            dst_layer = layer_of.get(dst)
            if dst_layer is None or dst_layer == src_layer:
                continue
            weights[(src_layer, dst_layer)] = weights.get((src_layer, dst_layer), 0) + 1

    # El desempate por nombre no es cosmética: con el mismo número de flechas
    # el orden lo decidía el recorrido de un conjunto, así que dos capas
    # empatadas se adelantaban la una a la otra entre ejecuciones y la tabla
    # —que se corta por arriba— enseñaba filas distintas cada vez.
    arch.links = [LayerLink(a, b, w) for (a, b), w in
                  sorted(weights.items(), key=lambda kv: (-kv[1], kv[0]))]
    arch.order = _order_layers(sorted(arch.counts), weights)
    arch.mutual = sorted(
        (a, b, weights[(a, b)], weights[(b, a)])
        for (a, b) in weights if (b, a) in weights and a < b)

    for src, targets in graph.out.items():
        src_layer = layer_of.get(src, "")
        for dst in targets:
            dst_layer = layer_of.get(dst, "")
            if src_layer == dst_layer:
                continue
            gap = arch.rank(dst_layer) - arch.rank(src_layer)
            if gap > 0:
                arch.violations.append(
                    Violation(src, dst, src_layer, dst_layer, gap))
    arch.violations.sort(key=lambda v: (-v.distance, v.src, v.dst))
    return arch


def _order_layers(layers: list[str],
                  weights: dict[tuple[str, str], int]) -> list[str]:
    """Ordena las capas de la más básica a la más alta.

    Un orden topológico puro no existe: el grafo de capas casi siempre tiene
    ciclos, porque dos carpetas que se llaman entre sí son la norma y no la
    excepción.  Así que se ordena por **inestabilidad**: qué parte del tráfico
    de una capa es hacia fuera.

        inestabilidad = flechas que salen / (las que salen + las que entran)

    Cero es un cimiento —todos dependen de ella, ella de nadie— y uno es la
    cúspide: depende de todo y nadie depende de ella.  Ordenar por ahí pone
    los cimientos abajo y el arranque del programa arriba, que es donde está.

    La medida es una PROPORCIÓN, y eso es lo que arregla el error de antes.
    Contando flechas en bruto, una capa de dos archivos tiene pocas se mire como
    se mire, así que salía la primera —la más básica— sólo por ser pequeña.  El
    arranque del programa, que suele vivir suelto en la raíz con un único
    archivo, aterrizaba en el suelo de la pila y entonces TODO lo que hace —
    abrir la ventana, cargar la configuración— se contaba como dependencia hacia
    atrás.  Cincuenta violaciones inventadas, encabezadas por el `main`.

    El desempate va por tráfico de entrada: entre dos capas igual de estables,
    está más abajo la que usa más gente.
    """
    outgoing: dict[str, int] = {l: 0 for l in layers}
    incoming: dict[str, int] = {l: 0 for l in layers}
    for (src, dst), weight in weights.items():
        if src == dst:
            continue
        outgoing[src] = outgoing.get(src, 0) + weight
        incoming[dst] = incoming.get(dst, 0) + weight

    def instability(layer: str) -> float:
        total = outgoing.get(layer, 0) + incoming.get(layer, 0)
        return outgoing.get(layer, 0) / total if total else 0.5

    return sorted(layers, key=lambda l: (instability(l), -incoming.get(l, 0), l))
