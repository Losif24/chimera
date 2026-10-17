"""
tiempo.py — la arquitectura en otro momento: una rama, un commit, los últimos meses.

Todo sale de indexar el proyecto TAL COMO ESTABA: `git archive` lo deja en una carpeta
temporal sin tocar el repositorio —ni ramas, ni el índice de git— y el mismo
`build()` de siempre lo lee.  Así una comparación usa exactamente las reglas del mapa, y
«¿esta rama mete ciclos nuevos?» se contesta con el mismo grafo que se ve en pantalla.

Lo que se compara son PROBLEMAS, no aristas sueltas: dependencias contra las capas, ciclos y
reglas de `chimera.reglas`.  Una flecha deducida (`Edge.seguro`) avisa pero no rompe CI.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tarfile
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .analysis import ProjectView
from .analysis import reglas as R
from .analysis.churn import _NO_WINDOW
from .analysis.graph import STRUCTURAL, DependencyGraph
from .build import build
from .store import Repository

Log = Callable[[str], None]

#: Una rama o un commit se indexan en minutos como mucho; más que esto es un git colgado.
GIT_TIMEOUT = 600


class ErrorDeGit(RuntimeError):
    """Lo que git contestó al pedirle un commit que no puede dar."""


def _git(root: Path, *args: str, timeout: int = 30) -> str:
    try:
        hecho = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=timeout,
                               creationflags=_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ErrorDeGit(f"git no respondió: {e}") from e
    if hecho.returncode != 0:
        raise ErrorDeGit(hecho.stderr.strip() or f"git {' '.join(args)} falló")
    return hecho.stdout


def commit_de(root: Path, ref: str) -> tuple[str, int, str]:
    """(sha, fecha, asunto) de una referencia: rama, etiqueta, `HEAD~10`…"""
    linea = _git(root, "log", "-1", "--format=%H%x1f%ct%x1f%s", ref, "--").strip()
    sha, fecha, asunto = (linea.split("\x1f") + ["", "", ""])[:3]
    return sha, int(fecha or 0), asunto


# ── un commit, indexado ─────────────────────────────────────────────────────
@contextmanager
def indexado(root: Path, ref: str, log: Log = lambda _m: None) -> Iterator[ProjectView]:
    """La vista del proyecto en `ref`, indexada en una carpeta temporal que se borra al salir.

    Si el proyecto es una subcarpeta del repositorio, se extrae sólo esa subcarpeta."""
    root = Path(root).resolve()
    prefijo = _git(root, "rev-parse", "--show-prefix").strip()
    sha, _fecha, _asunto = commit_de(root, ref)
    temporal = Path(tempfile.mkdtemp(prefix="chimera_tiempo_"))
    repo = None
    try:
        log(f"Extrayendo {ref} ({sha[:8]})…")
        _extraer(root, sha, prefijo, temporal / "arbol")
        carpeta = temporal / "arbol" / prefijo if prefijo else temporal / "arbol"
        log(f"Indexando {ref}…")
        build(carpeta, temporal / "indice.db")
        repo = Repository(temporal / "indice.db")
        yield ProjectView(repo, root.name, carpeta)
    finally:
        if repo is not None:
            repo.close()
        shutil.rmtree(temporal, ignore_errors=True)


def _extraer(root: Path, sha: str, prefijo: str, destino: Path) -> None:
    """`git archive` en tuberías hacia `tarfile`: ni un byte del repositorio cambia."""
    destino.mkdir(parents=True)
    orden = ["git", "-C", str(root), "archive", "--format=tar", sha]
    if prefijo:
        orden += ["--", "."]
    # stderr a un archivo y no a una tubería: si git escribe mucho ahí mientras se lee stdout,
    # las dos tuberías llenas se esperan la una a la otra.
    with tempfile.TemporaryFile() as errores:
        proceso = subprocess.Popen(orden, stdout=subprocess.PIPE, stderr=errores,
                                   creationflags=_NO_WINDOW)
        fallo = None
        try:
            with tarfile.open(fileobj=proceso.stdout, mode="r|") as tar:
                for miembro in tar:
                    try:
                        tar.extract(miembro, destino, filter="data")
                    except (tarfile.FilterError, OSError):
                        continue            # un nombre que Windows no admite: ese archivo, no el commit
            # `tarfile` para en la marca de fin, pero git aún manda el relleno del último bloque:
            # cerrar sin leerlo lo mataba con SIGPIPE (código 141) en algunos commits.
            while proceso.stdout.read(1 << 16):
                pass
        except tarfile.TarError as e:
            fallo = e
            proceso.kill()                  # sin esto git se queda escribiendo en una tubería sin lector
        finally:
            proceso.stdout.close()
            codigo = proceso.wait(timeout=GIT_TIMEOUT)
        if fallo is not None or codigo != 0:
            errores.seek(0)
            texto = errores.read().decode("utf-8", "replace").strip()
            raise ErrorDeGit(texto or f"no se pudo extraer {sha[:8]}: {fallo or codigo}")


# ── los problemas de un momento ─────────────────────────────────────────────
@dataclass
class Problemas:
    """Lo que CI vigila: contra las capas, ciclos y reglas rotas (con si son deducidos)."""

    atras: dict[tuple[str, str], bool] = field(default_factory=dict)       # par → seguro
    ciclos: dict[frozenset[str], bool] = field(default_factory=dict)       # miembros → seguro
    reglas: dict[tuple[int, str, str], bool] = field(default_factory=dict)  # (línea, src, dst) → seguro
    textos: dict[int, str] = field(default_factory=dict)                   # línea → la regla
    #: El orden de capas con que se midió «contra las capas» (de la base a la cúspide).
    orden: list[str] = field(default_factory=list)


def problemas(view: ProjectView, reglas: list[R.Regla], orden: list[str] | None = None) -> Problemas:
    """Los problemas de un momento.  `orden` fija las capas: las capas se DEDUCEN de cada foto, y
    si el orden se da la vuelta entre dos commits, medir cada una con el suyo inventaba
    «arreglos» y «roturas» que eran sólo el orden moviéndose (23 en TradingTuff contra HEAD~40)."""
    probables = view.graph.probables
    out = Problemas(orden=list(orden if orden is not None else view.architecture.order))
    rango = {capa: i for i, capa in enumerate(out.orden)}
    capa_de = {f.path: f.layer for f in view.files}
    for src, dst in view.simple_edges:
        a, b = capa_de.get(src, ""), capa_de.get(dst, "")
        if a != b and rango.get(b, len(rango)) > rango.get(a, len(rango)):
            out.atras[(src, dst)] = (src, dst) not in probables
    # Un ciclo es seguro si también lo es sin las flechas deducidas (al menos dos de sus miembros).
    confirmado = DependencyGraph.of(capa_de, [e for e in view.repo.edges() if e.seguro], STRUCTURAL)
    seguros = [frozenset(c.members) for c in confirmado.cycles]
    for c in view.graph.cycles:
        miembros = frozenset(c.members)
        out.ciclos[miembros] = any(len(miembros & s) >= 2 for s in seguros)
    for i in R.infracciones(reglas, view.simple_edges, probables):
        out.reglas[(i.regla.linea, i.src, i.dst)] = i.seguro
        out.textos[i.regla.linea] = i.regla.texto
    return out


def a_json(p: Problemas) -> dict:
    """La línea base: sólo lo que hace falta para comparar, ordenado (se versiona en el repo)."""
    return {
        "version": 1,
        "orden": p.orden,
        "atras": sorted([a, b] for a, b in p.atras),
        "ciclos": sorted(sorted(c) for c in p.ciclos),
        "reglas": sorted([p.textos[n], a, b] for (n, a, b) in p.reglas),
    }


def de_json(datos: dict) -> Problemas:
    p = Problemas(orden=list(datos.get("orden", [])))
    p.atras = {(a, b): True for a, b in datos.get("atras", [])}
    p.ciclos = {frozenset(c): True for c in datos.get("ciclos", [])}
    for n, (texto, a, b) in enumerate(datos.get("reglas", [])):
        p.reglas[(-1 - n, a, b)] = True
        p.textos[-1 - n] = texto
    return p


@dataclass
class Balance:
    """Lo que cambió entre dos momentos: lo nuevo rompe (si es seguro), lo arreglado se celebra."""

    atras_nuevas: list[tuple[str, str, bool]] = field(default_factory=list)
    atras_arregladas: list[tuple[str, str]] = field(default_factory=list)
    #: (miembros, los que entran, tamaño del ciclo del que creció o 0 si es nuevo, seguro)
    ciclos_nuevos: list[tuple[tuple[str, ...], tuple[str, ...], int, bool]] = field(default_factory=list)
    #: (miembros de antes, los que salen: todos si se deshizo)
    ciclos_resueltos: list[tuple[tuple[str, ...], tuple[str, ...]]] = field(default_factory=list)
    reglas_nuevas: list[tuple[str, str, str, bool]] = field(default_factory=list)   # regla, src, dst, seguro
    reglas_arregladas: list[tuple[str, str, str]] = field(default_factory=list)

    @property
    def rompe(self) -> int:
        """Cuántos problemas nuevos y CONFIRMADOS: lo que decide el código de salida."""
        return (sum(1 for *_x, s in self.atras_nuevas if s) + sum(1 for *_x, s in self.ciclos_nuevos if s)
                + sum(1 for *_x, s in self.reglas_nuevas if s))

    @property
    def avisos(self) -> int:
        return (sum(1 for *_x, s in self.atras_nuevas if not s)
                + sum(1 for *_x, s in self.ciclos_nuevos if not s)
                + sum(1 for *_x, s in self.reglas_nuevas if not s))

    @property
    def arreglados(self) -> int:
        return len(self.atras_arregladas) + len(self.ciclos_resueltos) + len(self.reglas_arregladas)


def balance(antes: Problemas, ahora: Problemas) -> Balance:
    """Nuevo = no estaba antes.  Un ciclo que ya existía y gana miembros «crece» (y rompe, porque
    enreda archivos que antes no lo estaban); uno que queda dentro de otro de antes no es nuevo."""
    b = Balance()
    b.atras_nuevas = sorted((a, d, s) for (a, d), s in ahora.atras.items() if (a, d) not in antes.atras)
    b.atras_arregladas = sorted(p for p in antes.atras if p not in ahora.atras)
    for c, seguro in ahora.ciclos.items():
        if any(c <= viejo for viejo in antes.ciclos):
            continue
        viejos = [o for o in antes.ciclos if len(c & o) >= 2]
        entran = c - frozenset().union(*viejos) if viejos else c
        b.ciclos_nuevos.append((tuple(sorted(c)), tuple(sorted(entran)),
                                max((len(o) for o in viejos), default=0), seguro))
    for o in antes.ciclos:
        if any(o <= nuevo for nuevo in ahora.ciclos):
            continue
        siguen = [c for c in ahora.ciclos if len(o & c) >= 2]
        salen = o - frozenset().union(*siguen) if siguen else o
        if salen:
            b.ciclos_resueltos.append((tuple(sorted(o)), tuple(sorted(salen))))
    b.ciclos_nuevos.sort()
    b.ciclos_resueltos.sort()
    rotas_antes = {(antes.textos[n], a, d) for (n, a, d) in antes.reglas}
    rotas_ahora = {(ahora.textos[n], a, d): s for (n, a, d), s in ahora.reglas.items()}
    b.reglas_nuevas = sorted((t, a, d, s) for (t, a, d), s in rotas_ahora.items()
                             if (t, a, d) not in rotas_antes)
    b.reglas_arregladas = sorted(r for r in rotas_antes if r not in rotas_ahora)
    return b


# ── la historia ─────────────────────────────────────────────────────────────
@dataclass
class Foto:
    """La arquitectura resumida en un commit: lo que dibuja la línea de tiempo."""

    sha: str
    fecha: int
    asunto: str
    archivos: int = 0
    lineas: int = 0
    dependencias: int = 0
    deducidas: int = 0
    ciclos: int = 0
    mayor_ciclo: int = 0
    atras: int = 0
    salud: float = 0.0


def foto(view: ProjectView, sha: str = "", fecha: int = 0, asunto: str = "") -> Foto:
    ciclos = view.graph.cycles
    return Foto(sha=sha, fecha=fecha, asunto=asunto,
                archivos=len(view.files), lineas=sum(f.lines for f in view.files),
                dependencias=view.graph.edge_count, deducidas=len(view.graph.probables),
                ciclos=len(ciclos), mayor_ciclo=max((c.size for c in ciclos), default=0),
                atras=len(view.architecture.violations),
                salud=round(float(view.architecture.health), 3))


def muestras(root: Path, n: int) -> list[tuple[str, int, str]]:
    """`n` commits repartidos por la historia (primer padre, del más viejo al último)."""
    lineas = _git(root, "log", "--first-parent", "--format=%H%x1f%ct%x1f%s", "HEAD", "--", ".",
                  timeout=GIT_TIMEOUT).splitlines()
    commits = [tuple(l.split("\x1f", 2)) for l in lineas if l.count("\x1f") == 2]
    commits.reverse()
    if len(commits) <= n:
        elegidos = commits
    else:
        paso = (len(commits) - 1) / (n - 1)
        elegidos = [commits[round(i * paso)] for i in range(n)]
    return [(sha, int(fecha), asunto) for sha, fecha, asunto in elegidos]


def guardadas(cache: Path, version: str) -> list[Foto]:
    """Las fotos que ya se calcularon (con esta versión), de la más vieja a la última."""
    fotos: list[Foto] = []
    for archivo in sorted(Path(cache).glob("*.json")) if Path(cache).is_dir() else ():
        try:
            datos = json.loads(archivo.read_text(encoding="utf-8"))
            if datos.pop("version", "") == version:
                fotos.append(Foto(**datos))
        except (OSError, ValueError, TypeError):
            continue
    return sorted(fotos, key=lambda f: f.fecha)


def historia(root: Path, n: int, cache: Path, version: str,
             log: Log = lambda _m: None, parcial: Callable[[list[Foto]], None] | None = None) -> list[Foto]:
    """Una foto por commit elegido.  Cada foto se guarda (`cache`/<sha>.json) con la versión que
    la hizo: un commit no cambia, así que volver a pedir la historia sólo indexa los nuevos.
    `parcial` recibe las fotos hechas hasta ahora tras cada una, para dibujar mientras se calcula."""
    cache.mkdir(parents=True, exist_ok=True)
    fotos: list[Foto] = []
    elegidos = muestras(root, n)
    for i, (sha, fecha, asunto) in enumerate(elegidos, 1):
        guardada = cache / f"{sha}.json"
        try:
            datos = json.loads(guardada.read_text(encoding="utf-8"))
            if datos.pop("version", "") == version:
                fotos.append(Foto(**datos))
                if parcial:
                    parcial(list(fotos))
                continue
        except (OSError, ValueError, TypeError):
            pass
        log(f"Historia: {i} de {len(elegidos)} · {sha[:8]} {asunto[:48]}")
        with indexado(root, sha) as vista:
            hecha = foto(vista, sha, fecha, asunto)
        guardada.write_text(json.dumps({"version": version, **asdict(hecha)}, ensure_ascii=False),
                            encoding="utf-8")
        fotos.append(hecha)
        if parcial:
            parcial(list(fotos))
    return fotos
