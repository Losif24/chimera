"""
metrics.py — las medidas que hacen falta para decir algo útil sobre un proyecto.

Ninguna de éstas es una nota: son señales.  Un archivo del que dependen treinta
no es «malo», es CARO de tocar, y saberlo antes de tocarlo es la diferencia
entre una tarde y una semana.  Un archivo que no nombra nadie puede ser un resto
o puede ser el `main`.  El programa señala; decide quien mira.

Lo que sí se ha añadido es la **inestabilidad**, que es la medida clásica y la
que contesta la pregunta que nadie contestaba: no cuánta gente depende de un
archivo, sino qué relación hay entre lo que le entra y lo que le sale.  Un
archivo del que dependen treinta y que no depende de nadie es un cimiento y está
bien que lo sea.  Uno del que dependen treinta y que además depende de otros
veinte es un cruce de caminos, y ése sí es un problema: cada cambio en cualquier
lado lo atraviesa.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .. import langs
from ..model import Role
from ..store.repository import FileRow
from .graph import DependencyGraph

GIANT_LINES = 1500          # a partir de aquí, un archivo ya no se lee de una vez
CROSSROADS_FAN_IN = 20      # a partir de aquí, cada cambio cuesta una compilación

#: Los nombres con que pytest, unittest, jest o go encuentran sus pruebas.
_PRUEBA = re.compile(r'(?:^|/)(?:tests?|__tests__|pruebas)/|(?:^|/)(?:test_[^/]+|tests?\.[^/.]+)$'
                     r'|_test\.[^/.]+$|\.(?:test|spec)\.[^/.]+$')


def es_prueba(path: str) -> bool:
    """Un archivo de pruebas: lo lanza el ejecutor de pruebas, no lo importa nadie."""
    return bool(_PRUEBA.search(path))


#: Carpetas que acompañan al producto sin serlo: ejemplos, documentación, mediciones, datos de prueba.
_ACOMPANA = re.compile(r'(?:^|/)(?:examples?|samples?|demos?|docs?|docs_src|documentation|'
                       r'benchmarks?|fixtures|testdata|test_data|ejemplos?)/', re.IGNORECASE)


def es_accesorio(path: str) -> bool:
    """Pruebas, ejemplos y documentación: en Django o FastAPI son más de la mitad de los archivos."""
    return es_prueba(path) or bool(_ACOMPANA.search(path))


_AJENO = re.compile(r'(?:^|/)(?:3rdparty|3rd_party|third_party|thirdparty|third-party|vendor|vendored|'
                    r'_vendor|external|extern)/', re.IGNORECASE)


def es_ajeno(path: str) -> bool:
    """Código de terceros copiado dentro del proyecto (`3rdparty/`, `vendor/`…)."""
    return bool(_AJENO.search(path))


def _es_puerta(f: FileRow) -> bool:
    """El `__init__.py` de un paquete: corre en cuanto se importa cualquiera de los suyos."""
    spec = langs.of(f.ext)
    return spec is not None and f.path.rsplit("/", 1)[-1] in spec.package_files


@dataclass(frozen=True, slots=True)
class Hotspot:
    """Un archivo caro de tocar, con el porqué medido."""

    path: str
    fan_in: int
    fan_out: int
    lines: int
    role: Role

    @property
    def instability(self) -> float:
        """0 = cimiento (todos dependen de él, él de nadie); 1 = hoja."""
        total = self.fan_in + self.fan_out
        return self.fan_out / total if total else 0.0

    @property
    def is_crossroads(self) -> bool:
        return self.fan_in >= CROSSROADS_FAN_IN and self.fan_out >= 5

    @property
    def cost(self) -> int:
        """Cuánto arrastra un cambio aquí: gente que se entera por líneas."""
        return self.fan_in * max(1, self.lines // 100)


def hotspots(files: list[FileRow], graph: DependencyGraph,
             limit: int = 12) -> list[Hotspot]:
    """Los archivos de los que más gente depende, con su contexto."""
    out = [Hotspot(f.path, graph.fan_in.get(f.path, 0),
                   graph.fan_out.get(f.path, 0), f.lines, f.role)
           for f in files]
    out.sort(key=lambda h: (-h.fan_in, -h.lines, h.path))
    return out[:limit] if limit else out


def crossroads(files: list[FileRow], graph: DependencyGraph) -> list[Hotspot]:
    """Los que están en medio de todo: muchos dependen de ellos y ellos de muchos."""
    return [h for h in hotspots(files, graph, limit=0) if h.is_crossroads]


@dataclass(frozen=True, slots=True)
class RiskFile:
    """Un archivo caro de tocar Y que se toca seguido: las dos mitades de
    la pregunta clásica —riesgo = complejidad × frecuencia de cambio— que
    ninguna de las dos por separado contesta."""

    path: str
    fan_in: int
    commits: int
    lines: int
    role: Role

    @property
    def risk(self) -> int:
        return self.fan_in * self.commits


def risk_hotspots(files: list[FileRow], graph: DependencyGraph,
                  churn: dict[str, int], limit: int = 15) -> list[RiskFile]:
    """Cruza lo que ya se sabía —de quién depende cada archivo— con lo que
    sólo dice el historial de git —qué tan seguido cambia—.

    Un archivo del que dependen treinta y que nunca cambia es un cimiento
    estable: da igual lo caro que sea tocarlo si nadie lo toca.  Uno del
    que dependen treinta Y que cambia cada dos semanas es exactamente
    donde se rompen las cosas sin que nadie lo viera venir.
    """
    out = [RiskFile(f.path, graph.fan_in.get(f.path, 0),
                    churn.get(f.path, 0), f.lines, f.role)
           for f in files if churn.get(f.path, 0) > 0]
    out.sort(key=lambda r: (-r.risk, -r.commits, r.path))
    return out[:limit] if limit else out


def orphans(files: list[FileRow], graph: DependencyGraph,
            mentioned: frozenset[str]) -> list[str]:
    """Archivos que nadie importa, nadie usa y nadie nombra.

    No son «borrables» sin mirar: a un `main.cpp` no lo incluye nadie y hace
    falta.  Son archivos a los que hay que echarles un vistazo, y por eso se
    excluyen los puntos de entrada, las pruebas y las puertas de paquete, que están
    sueltos por definición.
    """
    return sorted(
        f.path for f in files
        if f.role is not Role.ENTRY and not es_prueba(f.path) and not _es_puerta(f)
        and not graph.used_by(f.path)
        and f.path not in mentioned)


def giants(files: list[FileRow], limit: int = 10,
           threshold: int = GIANT_LINES) -> list[FileRow]:
    """Los archivos que ya no caben en la cabeza de nadie."""
    big = [f for f in files if f.lines >= threshold]
    big.sort(key=lambda f: -f.lines)
    return big[:limit] if limit else big


def undocumented(files: list[FileRow], limit: int = 0) -> list[FileRow]:
    """Los que no dicen ni una palabra de sí mismos.

    Sale vacío lo que está vacío: un archivo sin cabecera aparece sin
    descripción, y eso es información — dice dónde falta documentación, no que
    el programa no supiera resumirlo.
    """
    out = [f for f in files if not f.doc.strip()]
    out.sort(key=lambda f: (-f.lines, f.path))
    return out[:limit] if limit else out


@dataclass
class Overview:
    """El resumen de una pantalla: lo que se dice antes de mirar nada."""

    files: int
    lines: int
    symbols: int
    folders: int
    languages: list[str]
    roles: dict[Role, int]
    documented: int
    cycles: int
    cyclic_files: int
    orphans: int
    giants: int
    health: float

    @property
    def doc_share(self) -> float:
        return self.documented / self.files if self.files else 0.0

    @property
    def average_lines(self) -> int:
        return self.lines // self.files if self.files else 0


def lenguajes_por_peso(files) -> list[str]:
    """Los lenguajes del proyecto, del que más líneas tiene al que menos (a igualdad, por nombre).
    Por orden alfabético, en Chimera salía «JavaScript» delante de «Python» por un solo .js."""
    peso: dict[str, int] = {}
    for f in files:
        if f.lang:
            peso[f.lang] = peso.get(f.lang, 0) + max(1, f.lines)
    return sorted(peso, key=lambda lang: (-peso[lang], lang))


def overview(files: list[FileRow], graph: DependencyGraph, *,
             symbols: int, folders: int, mentioned: frozenset[str],
             health: float) -> Overview:
    roles: dict[Role, int] = {}
    for f in files:
        roles[f.role] = roles.get(f.role, 0) + 1
    return Overview(
        files=len(files),
        lines=sum(f.lines for f in files),
        symbols=symbols,
        folders=folders,
        languages=lenguajes_por_peso(files),
        roles=roles,
        documented=sum(1 for f in files if f.doc.strip()),
        cycles=len(graph.cycles),
        cyclic_files=len(graph.cyclic_nodes),
        orphans=len(orphans(files, graph, mentioned)),
        giants=len(giants(files, limit=0)),
        health=health,
    )
