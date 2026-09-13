"""
conventions.py — la parte que hace que esto sirva en CUALQUIER proyecto.

El problema de fondo: en C++ el acoplamiento que rompe una compilación casi
nunca es un `#include`.  Es el ritual del proyecto — registrar el `.cpp` en el
sistema de compilación, añadirlo a un script, meter la clase en una tabla, en un
`switch`, en una lista de arranque.  Nada de eso se ve en un grafo de includes,
y cada proyecto tiene el suyo.

Escribir esos rituales a mano ata el programa a UN proyecto.  Así que no se
escriben: se DESCUBREN, por estadística.

1. Se agrupan los archivos por parecido: misma capa, misma extensión, y si
   llevan o no `Q_OBJECT`.  Son grupos que juegan el mismo papel.
2. Para cada grupo se mira qué archivos nombran a sus miembros.
3. Si un archivo nombra al 80 % o más del grupo, eso no es casualidad: es una
   CONVENCIÓN.  «Todos los `.cpp` de UI están en el `.vcxproj`».
4. Un miembro que NO esté ahí es una anomalía — o falta, o es la excepción que
   confirma la regla.  El programa señala; decide quien mira.

Lo mismo vale para los includes: si el 90 % del grupo incluye `Theme.hpp`, un
archivo nuevo de ese grupo casi seguro lo necesita.  De ahí sale la respuesta a
«¿con qué conecto lo que voy a crear?» sin que nadie se la haya enseñado.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..model import EdgeKind
from ..store.repository import FileRow, Repository

MIN_GROUP = 3        # con menos de tres, cualquier coincidencia es azar
STRONG = 0.80        # a partir de aquí, convención
WEAK = 0.50          # entre WEAK y STRONG: costumbre, no regla
LOUD_SHARE = 0.5     # quien nombra a más de esto no distingue nada


@dataclass(frozen=True, slots=True)
class Convention:
    """Un sitio donde casi todo el grupo está apuntado."""

    hub: str
    coverage: float
    members_in: int
    members_total: int
    kind: str            # "registro" | "include"

    @property
    def strength(self) -> str:
        return "convención" if self.coverage >= STRONG else "costumbre"

    @property
    def is_rule(self) -> bool:
        return self.coverage >= STRONG


@dataclass
class Group:
    """Los archivos que juegan el mismo papel, y lo que casi todos hacen."""

    key: str
    files: list[str] = field(default_factory=list)
    registrations: list[Convention] = field(default_factory=list)
    includes: list[Convention] = field(default_factory=list)

    @property
    def size(self) -> int:
        return len(self.files)

    @property
    def rules(self) -> list[Convention]:
        return [c for c in self.registrations if c.is_rule]

    @property
    def habits(self) -> list[Convention]:
        return [c for c in self.registrations if not c.is_rule]

    @property
    def required_includes(self) -> list[Convention]:
        return [c for c in self.includes if c.is_rule]


@dataclass
class Anomaly:
    """Un archivo que se salta una convención de su grupo.

    No es un error: es una PREGUNTA.  Puede ser un olvido —el caso que
    interesa— o la excepción legítima.  El programa no puede distinguirlas y no
    lo finge.
    """

    path: str
    hub: str
    coverage: float
    group: str


def group_key(row: FileRow) -> str:
    suffix = " · Q_OBJECT" if row.q_object else ""
    return f"{row.layer}/*{row.ext}{suffix}"


class ConventionLearner:
    """Aprende los rituales de un proyecto mirando lo que hace la mayoría."""

    def __init__(self, repo: Repository):
        self.repo = repo
        self._files = repo.files()
        self._by_path = {f.path: f for f in self._files}

        # Se indexan las dos relaciones UNA vez.  Antes se preguntaba al índice
        # por cada archivo de cada grupo, así que aprender las convenciones de
        # un proyecto eran cientos de consultas para leer dos tablas enteras.
        self._named_by: dict[str, set[str]] = {}
        self._includes: dict[str, set[str]] = {}
        for edge in repo.edges():
            if not edge.resolved:
                continue
            if edge.kind is EdgeKind.NAME:
                self._named_by.setdefault(edge.dst, set()).add(edge.src)
            elif edge.kind is EdgeKind.INCLUDE:
                self._includes.setdefault(edge.src, set()).add(edge.dst)

    # ── el ruido ────────────────────────────────────────────────────────────
    @property
    def loud(self) -> frozenset[str]:
        """Archivos que nombran a media base de código.

        Un log de compilación, un árbol de directorios volcado a un `.txt` o un
        fichero de notas nombran a casi todo, así que salen como «convención» de
        todos los grupos a la vez y no distinguen nada.  Un sitio de registro DE
        VERDAD es selectivo: registra a los suyos y a nadie más.
        """
        if not hasattr(self, "_loud"):
            total = len(self.repo.files(kind=None))
            if total < 10:
                self._loud = frozenset()
            else:
                counts: dict[str, int] = {}
                for targets in self._named_by.values():
                    for src in targets:
                        counts[src] = counts.get(src, 0) + 1
                self._loud = frozenset(
                    src for src, n in counts.items() if n > total * LOUD_SHARE)
        return self._loud

    # ── aprender ────────────────────────────────────────────────────────────
    def learn(self) -> dict[str, Group]:
        groups: dict[str, Group] = {}
        for row in self._files:
            key = group_key(row)
            groups.setdefault(key, Group(key=key)).files.append(row.path)

        loud = self.loud
        for group in groups.values():
            if group.size < MIN_GROUP:
                continue
            members = frozenset(group.files)
            group.registrations = self._conventions(
                group, members, loud, "registro")
            group.includes = self._common_includes(group, members)
        return groups

    def _conventions(self, group: Group, members: frozenset[str],
                     loud: frozenset[str], kind: str) -> list[Convention]:
        hits: dict[str, int] = {}
        for path in group.files:
            for src in self._named_by.get(path, ()):
                if src in members or src in loud:
                    continue            # nombrarse entre ellos no es registro
                hits[src] = hits.get(src, 0) + 1
        found = [Convention(hub, count / group.size, count, group.size, kind)
                 for hub, count in hits.items()
                 if count / group.size >= WEAK]
        found.sort(key=lambda c: (-c.coverage, c.hub))
        return found

    def _common_includes(self, group: Group,
                         members: frozenset[str]) -> list[Convention]:
        hits: dict[str, int] = {}
        for path in group.files:
            for dst in self._includes.get(path, ()):
                hits[dst] = hits.get(dst, 0) + 1
        found = [Convention(dst, count / group.size, count, group.size, "include")
                 for dst, count in hits.items()
                 if count / group.size >= WEAK and dst not in members]
        found.sort(key=lambda c: (-c.coverage, c.hub))
        return found

    # ── anomalías ───────────────────────────────────────────────────────────
    def anomalies(self, groups: dict[str, Group]) -> list[Anomaly]:
        out: list[Anomaly] = []
        for group in groups.values():
            for convention in group.rules:
                for path in group.files:
                    if convention.hub not in self._named_by.get(path, ()):
                        out.append(Anomaly(path, convention.hub,
                                           convention.coverage, group.key))
        out.sort(key=lambda a: (a.path, a.hub))
        return out

    # ── consejo para lo que aún no existe ───────────────────────────────────
    def advise_new(self, groups: dict[str, Group], layer: str, ext: str,
                   q_object: bool) -> tuple[Group | None, list[str]]:
        """Qué hacer al crear un archivo nuevo de cierto tipo."""
        suffix = " · Q_OBJECT" if q_object else ""
        group = groups.get(f"{layer}/*{ext}{suffix}")
        if group is None or group.size < MIN_GROUP:
            # Sin grupo suficiente se cae al de la misma capa sin mirar Q_OBJECT.
            candidates = [g for key, g in groups.items()
                          if key.startswith(f"{layer}/*{ext}") and g.size >= MIN_GROUP]
            group = candidates[0] if candidates else None
        if group is None:
            return None, ["No hay suficientes archivos parecidos como para "
                          "deducir una convención: éste sería de los primeros "
                          "de su clase."]

        steps: list[str] = []
        for convention in group.required_includes:
            steps.append(f'Importar "{convention.hub}"   '
                         f'({convention.members_in}/{convention.members_total} '
                         f'del grupo lo hacen)')
        for convention in group.rules:
            steps.append(f"Registrarlo en {convention.hub}   "
                         f"({convention.members_in}/{convention.members_total} "
                         f"del grupo están ahí)")
        for convention in group.habits:
            steps.append(f"¿{convention.hub}?   (sólo {convention.members_in}/"
                         f"{convention.members_total}: costumbre, no regla)")
        return group, steps

    # ── plan de borrado ─────────────────────────────────────────────────────
    def advise_delete(self, path: str) -> dict[str, list[str]]:
        """Dónde hay que tocar para borrar un archivo, en orden de dependencia.

        El orden es el inverso al de dependencia: primero se quitan las
        referencias y el archivo va al final.  Al revés, cada paso intermedio
        deja el proyecto sin compilar y no se sabe si el siguiente error es tuyo
        o es el desmontaje a medias.
        """
        row = self.repo.file(path)
        if row is None:
            return {}

        importers = sorted({e.src for e in self.repo.edges((EdgeKind.INCLUDE,))
                            if e.dst == path})
        users = sorted({e.src for e in self.repo.edges((EdgeKind.SYMBOL,))
                        if e.dst == path})
        named = set(self._named_by.get(path, ()))
        build = sorted(p for p in named
                       if (f := self.repo.file(p)) and f.kind.value == "build")
        other = sorted(named - set(build) - set(importers) - set(users))

        orphans = []
        for symbol in self.repo.symbols(path):
            if "::" in symbol.name or "." in symbol.name:
                continue
            if symbol.kind not in ("clase", "enum", "alias"):
                continue
            owners = {p for p, _ in self.repo.defines(symbol.name)}
            if owners == {path}:
                orphans.append(symbol.name)

        return {
            "1 · quítalo de estos imports": importers,
            "2 · éstos usan sus símbolos": users,
            "3 · sistema de compilación y scripts": build,
            "4 · lo nombran por otro lado": other,
            "5 · símbolos que desaparecen con él": sorted(set(orphans)),
        }
