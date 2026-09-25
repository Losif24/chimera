"""
graph.py — el grafo de dependencias y las preguntas que se le hacen.

Aquí está la recursividad que de verdad hace falta, y no como adorno: las tres
preguntas caras de un proyecto son recursivas por naturaleza.

**El alcance de un cambio.**  Si tocas una cabecera no se rompe quien la
incluye: se rompe quien incluye a quien la incluye, y así hasta arriba.  Eso es
el cierre transitivo inverso, y se calcula bajando por la relación hasta que no
quede nadie nuevo.  Se hace por ANILLOS y no como lista plana porque el primer
anillo se rompe seguro y el tercero probablemente ni se entere: aplanarlo pierde
justo la información que decide si el cambio es de una tarde o de una semana.

**Los ciclos.**  El diseño anterior sólo encontraba parejas: A incluye a B y B
incluye a A.  Un ciclo de tres —A → B → C → A— es igual de venenoso y no lo veía
NADIE, así que un proyecto podía tener la arquitectura anudada y salir limpio en
el informe.  Aquí se usa Tarjan, que encuentra ciclos de cualquier longitud
recorriendo el grafo UNA vez.

**La profundidad.**  A qué distancia está cada archivo del arranque del
programa.  Es lo que da un orden de lectura a un proyecto desconocido: por dónde
se empieza y qué viene después.

Tarjan es recursivo en el libro, y aquí está escrito con una pila explícita.  No
es por gusto: Python corta la recursión a los mil niveles por defecto y una
cadena de includes de mil archivos existe — un `.cpp` que incluye una cabecera
que incluye otra… Con pila propia el límite es la memoria, no el intérprete, y
un proyecto grande no revienta con un error que no dice nada.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import cached_property

from ..model import Edge, EdgeKind

#: Las vías que cuentan como «dependencia» cuando nadie dice otra cosa.  Una
#: mención por nombre en un `.vcxproj` acopla de verdad, pero no en el sentido
#: de «esto se compila antes que aquello», y meterla en el grafo de arquitectura
#: llenaba las capas de flechas que salían todas del sistema de compilación.
STRUCTURAL: tuple[EdgeKind, ...] = (EdgeKind.INCLUDE, EdgeKind.SYMBOL)


@dataclass
class Cycle:
    """Un grupo de archivos que no se pueden entender por separado.

    No todos los ciclos pesan igual, y desde que `DependencyGraph` mezclaba
    `#include` y símbolo en el mismo grafo sin distinguirlos, un ciclo podía
    ser de las dos cosas a la vez sin que nada lo dijera: uno que rompe la
    COMPILACIÓN —A incluye a B, B incluye a A— y uno que sólo rompe el
    ENTENDIMIENTO —A usa una clase de B, B usa una de A, pero ninguno incluye
    al otro—.  El segundo no lo ve un Tarjan sobre `#include` a secas, y es
    justo el que un parser de verdad —éste— puede ver y uno de grep no.
    """

    members: tuple[str, ...]
    edges: tuple[tuple[str, str], ...] = ()
    #: Por qué vía está unido cada par de `edges`, en el mismo orden.  Un par
    #: puede estar unido por más de una vía a la vez —incluye Y usa símbolos
    #: de él—, de ahí el conjunto.
    kinds: tuple[frozenset[EdgeKind], ...] = ()
    #: ¿El grupo cierra un ciclo usando SÓLO `#include`?  Que el enredo tenga
    #: una arista `#include` en algún sitio no dice que el `#include` por sí
    #: solo cierre el ciclo —puede que sólo cierre mezclado con símbolos, y
    #: entonces el compilador no ve nada—.  Vale igual para una pareja.
    structural: bool = True

    @property
    def size(self) -> int:
        return len(self.members)

    @property
    def is_pair(self) -> bool:
        return self.size == 2

    @property
    def all_kinds(self) -> frozenset[EdgeKind]:
        out: set[EdgeKind] = set()
        for ks in self.kinds:
            out |= ks
        return frozenset(out)

    @property
    def category(self) -> str:
        """La categoría que de verdad importa: ¿esto rompe la compilación,
        o es acoplamiento que el compilador no ve pero el diseño sí sufre?"""
        if self.structural and EdgeKind.INCLUDE in self.all_kinds:
            return "circular de #include"
        if EdgeKind.SYMBOL in self.all_kinds:
            return "acoplado por símbolos"
        return "acoplado"


@dataclass
class DependencyGraph:
    """El grafo, con las respuestas caras guardadas.

    Se construye una vez por proyecto y se le pregunta muchas.  Todo lo que
    cuesta —listas de adyacencia, ciclos, profundidades— se calcula la primera
    vez que hace falta y se queda.
    """

    nodes: tuple[str, ...]
    out: dict[str, frozenset[str]] = field(default_factory=dict)
    into: dict[str, frozenset[str]] = field(default_factory=dict)
    #: Por qué vía(s) está unido cada par — lo que permite decir si un ciclo
    #: rompe la compilación o sólo el diseño (ver `Cycle.category`).
    edge_kinds: dict[tuple[str, str], frozenset[EdgeKind]] = field(default_factory=dict)
    #: Los pares unidos SÓLO por flechas deducidas por parecido (`Edge.seguro`): se dibujan
    #: aparte y se cuentan aparte, para no presentarlos como hechos.
    probables: frozenset[tuple[str, str]] = frozenset()

    # ── construcción ────────────────────────────────────────────────────────
    @classmethod
    def of(cls, nodes: Iterable[str], edges: Iterable[Edge],
           kinds: Iterable[EdgeKind] | None = STRUCTURAL) -> DependencyGraph:
        """El grafo de un proyecto, quedándose sólo con las vías pedidas."""
        wanted = frozenset(kinds) if kinds is not None else None
        node_set = frozenset(nodes)
        forward: dict[str, set[str]] = {}
        backward: dict[str, set[str]] = {}
        pair_kinds: dict[tuple[str, str], set[EdgeKind]] = {}
        seguros: set[tuple[str, str]] = set()
        for edge in edges:
            if wanted is not None and edge.kind not in wanted:
                continue
            if not edge.resolved:
                continue
            if edge.src not in node_set or edge.dst not in node_set:
                continue
            if edge.src == edge.dst:
                continue
            forward.setdefault(edge.src, set()).add(edge.dst)
            backward.setdefault(edge.dst, set()).add(edge.src)
            pair_kinds.setdefault((edge.src, edge.dst), set()).add(edge.kind)
            if edge.seguro:
                seguros.add((edge.src, edge.dst))
        return cls(
            nodes=tuple(sorted(node_set)),
            out={k: frozenset(v) for k, v in forward.items()},
            into={k: frozenset(v) for k, v in backward.items()},
            edge_kinds={k: frozenset(v) for k, v in pair_kinds.items()},
            probables=frozenset(pair_kinds.keys() - seguros),
        )

    # ── vecinos ─────────────────────────────────────────────────────────────
    def depends_on(self, node: str) -> frozenset[str]:
        return self.out.get(node, frozenset())

    def used_by(self, node: str) -> frozenset[str]:
        return self.into.get(node, frozenset())

    @cached_property
    def fan_in(self) -> dict[str, int]:
        return {n: len(self.into.get(n, ())) for n in self.nodes}

    @cached_property
    def fan_out(self) -> dict[str, int]:
        return {n: len(self.out.get(n, ())) for n in self.nodes}

    @property
    def edge_count(self) -> int:
        return sum(len(v) for v in self.out.values())

    # ── alcance, por anillos ────────────────────────────────────────────────
    def rings(self, node: str, depth: int = 3, *,
              upstream: bool = True) -> dict[int, list[str]]:
        """Quién se entera si tocas esto, por distancia.

        `upstream` mira quién depende de él —el alcance de un cambio—; con
        `False` mira de quién depende él, que es el orden de lectura.
        """
        table = self.into if upstream else self.out
        seen = {node: 0}
        frontier = [node]
        for distance in range(1, depth + 1):
            nxt: list[str] = []
            for current in frontier:
                for other in table.get(current, ()):
                    if other not in seen:
                        seen[other] = distance
                        nxt.append(other)
            frontier = nxt
            if not frontier:
                break
        out: dict[int, list[str]] = {}
        for path, distance in seen.items():
            if distance:
                out.setdefault(distance, []).append(path)
        return {d: sorted(v) for d, v in sorted(out.items())}

    def reach(self, node: str, *, upstream: bool = True,
              limit: int = 1 << 30) -> frozenset[str]:
        """El cierre transitivo completo, sin contar el propio nodo."""
        table = self.into if upstream else self.out
        seen: set[str] = set()
        stack = [node]
        while stack and len(seen) < limit:
            current = stack.pop()
            for other in table.get(current, ()):
                if other not in seen and other != node:
                    seen.add(other)
                    stack.append(other)
        return frozenset(seen)

    def path_between(self, src: str, dst: str) -> list[str]:
        """Un camino de dependencias entre dos archivos, el más corto que haya.

        Contesta la pregunta que de verdad se hace uno cuando ve una violación
        de capas: «¿y CÓMO llega la interfaz a depender del cliente de red?».
        Saber que existe el camino no sirve de nada; verlo, sí.
        """
        if src == dst:
            return [src]
        previous: dict[str, str] = {src: ""}
        queue = [src]
        while queue:
            nxt: list[str] = []
            for current in queue:
                # Ordenado: cuando hay dos caminos igual de cortos, el que se
                # encuentra primero depende de en qué orden se recorra el
                # conjunto de vecinos, y ese orden cambia entre ejecuciones.
                # Sin esto, `camino a b` contestaba hoy una cosa y mañana otra,
                # las dos ciertas y sin forma de saber cuál se vio ayer.
                for other in sorted(self.out.get(current, ())):
                    if other in previous:
                        continue
                    previous[other] = current
                    if other == dst:
                        return _unwind(previous, src, dst)
                    nxt.append(other)
            queue = nxt
        return []

    # ── ciclos: Tarjan ──────────────────────────────────────────────────────
    @cached_property
    def cycles(self) -> list[Cycle]:
        """Todos los grupos de archivos enredados entre sí, de cualquier tamaño.

        Un componente fuertemente conexo de más de un nodo es exactamente eso:
        un conjunto donde desde cualquiera se llega a cualquier otro.  No se
        puede compilar por separado, ni entender por separado, ni sacar de ahí
        un archivo sin arrastrar a los demás.
        """
        groups = [g for g in self._components if len(g) > 1]
        cycles: list[Cycle] = []
        for group in groups:
            members = frozenset(group)
            edges = tuple(sorted(
                (a, b) for a in group for b in self.out.get(a, ())
                if b in members))
            kinds = tuple(self.edge_kinds.get(e, frozenset()) for e in edges)
            # «Hay un #include en el grupo» no basta, tampoco en una pareja: la
            # cabecera que declara por adelantado una clase del .cpp que la
            # incluye compila (LiveDataPanel en TradingTuff salía «se rompe al compilar»).
            structural = bool(members & self._include_cyclic_nodes)
            cycles.append(Cycle(members=tuple(sorted(group)), edges=edges,
                                kinds=kinds, structural=structural))
        cycles.sort(key=lambda c: (-c.size, c.members))
        return cycles

    @cached_property
    def _components(self) -> list[list[str]]:
        """Componentes fuertemente conexos (Tarjan) de TODo el grafo."""
        return _tarjan(self.nodes, self.out)

    @cached_property
    def _include_only_out(self) -> dict[str, frozenset[str]]:
        """El mismo grafo, pero quedándose sólo con lo que es `#include` de
        verdad.  Es lo que hace falta para no confundir «hay una arista de
        `#include` en algún sitio del grupo» con «este grupo es un ciclo de
        `#include`»: lo primero no basta, y confundirlas es decir que algo
        rompe la compilación cuando en realidad sólo pesa en el diseño.
        """
        out: dict[str, set[str]] = {}
        for (a, b), kinds in self.edge_kinds.items():
            if EdgeKind.INCLUDE in kinds:
                out.setdefault(a, set()).add(b)
        return {k: frozenset(v) for k, v in out.items()}

    @cached_property
    def _include_cyclic_nodes(self) -> frozenset[str]:
        """Quién participa en un ciclo que se cierra SÓLO con `#include`."""
        groups = _tarjan(self.nodes, self._include_only_out)
        return frozenset(n for g in groups if len(g) > 1 for n in g)

    @cached_property
    def cyclic_nodes(self) -> frozenset[str]:
        return frozenset(m for c in self.cycles for m in c.members)

    # ── profundidad desde el arranque ───────────────────────────────────────
    def depths(self, roots: Iterable[str]) -> dict[str, int]:
        """A cuántos saltos está cada archivo del arranque del programa.

        Los que no se alcanzan desde ningún arranque no salen en el resultado, y
        eso es información: o son herramientas sueltas, o son restos.
        """
        depth: dict[str, int] = {}
        frontier = [r for r in roots if r in self.out or r in self.into]
        for root in frontier:
            depth[root] = 0
        distance = 0
        while frontier:
            distance += 1
            nxt: list[str] = []
            for current in frontier:
                for other in self.out.get(current, ()):
                    if other not in depth:
                        depth[other] = distance
                        nxt.append(other)
            frontier = nxt
        return depth


def _unwind(previous: dict[str, str], src: str, dst: str) -> list[str]:
    path = [dst]
    while path[-1] != src:
        path.append(previous[path[-1]])
    path.reverse()
    return path


def _tarjan(nodes: Iterable[str],
           out: dict[str, frozenset[str]]) -> list[list[str]]:
    """Componentes fuertemente conexos, con pila explícita.

    El algoritmo del libro es una función que se llama a sí misma por cada
    vecino.  Aquí la llamada recursiva se cambia por una pila de trabajo con
    el estado de cada visita, porque la profundidad de la recursión es la
    longitud de la cadena de dependencias más larga del grafo y ésa no la
    elige uno.  Recibe la adyacencia en vez de mirar `self.out` porque se usa
    dos veces sobre dos grafos distintos: el de todas las vías juntas y el
    que se queda sólo con `#include`.
    """
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    on_stack: set[str] = set()
    stack: list[str] = []
    result: list[list[str]] = []
    counter = 0

    for root in nodes:
        if root in index:
            continue
        work: list[tuple[str, list[str]]] = [(root, list(out.get(root, ())))]
        index[root] = low[root] = counter
        counter += 1
        stack.append(root)
        on_stack.add(root)

        while work:
            node, pending = work[-1]
            if pending:
                nxt = pending.pop()
                if nxt not in index:
                    index[nxt] = low[nxt] = counter
                    counter += 1
                    stack.append(nxt)
                    on_stack.add(nxt)
                    work.append((nxt, list(out.get(nxt, ()))))
                elif nxt in on_stack:
                    low[node] = min(low[node], index[nxt])
                continue

            work.pop()
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[node])
            if low[node] == index[node]:
                group: list[str] = []
                while True:
                    member = stack.pop()
                    on_stack.discard(member)
                    group.append(member)
                    if member == node:
                        break
                result.append(group)
    return result
