"""
analysis — todo lo que se deduce de un índice ya construido.

`ProjectView` es la puerta.  Ata el índice con el grafo, las capas, las
convenciones y el árbol de carpetas, y calcula cada cosa **la primera vez que se
pide**.  Eso importa: la ventana abre mostrando un resumen y no necesita los
ciclos hasta que alguien pulsa «Capas», así que calcularlos al abrir sería
tiempo de arranque regalado.  Y calcularlos DOS veces —una para la pestaña y
otra para el README— sería tiempo tirado, que es lo que pasaba antes.

Ni este módulo ni nada de lo que hay debajo importa Qt.  Toda esta capa se puede
ejecutar, medir y comprobar desde una terminal sin abrir una ventana.
"""
from __future__ import annotations

from collections import Counter
from functools import cached_property
from pathlib import Path

from ..model import EdgeKind, FolderNode, Kind, Role, Symbol
from ..store.repository import FileRow, Repository
from .architecture import Architecture, Violation, analyse
from .conventions import Anomaly, ConventionLearner, Convention, Group
from .graph import STRUCTURAL, Cycle, DependencyGraph
from .hierarchy import FolderInsight, build_tree, flatten, insight
from .enfoque import RepoEnfocado
from .metrics import GIANT_LINES, Hotspot, Overview, RiskFile, crossroads, es_accesorio, giants, \
    hotspots, orphans, overview, risk_hotspots, undocumented
from . import churn as _churn
from . import flujo as _flujo
from . import diagnostics as _diagnostics
from . import mover as _mover
from . import references as _references
from . import search as _search
from . import stack as _stack
from .diagnostics import Diagnostic, ProjectDiagnostic
from .flujo import Flujo, Grafo, Llamada, Paso
from .mover import ImportRewrite, MovePlan, MoveResult
from .references import Reference, RenameFile, RenamePlan, RenameResult
from .search import Hit
from .stack import Finding, Marker, StackReport

__all__ = ["ProjectView", "DependencyGraph", "Architecture", "Violation",
           "Cycle", "Group", "Convention", "Anomaly", "ConventionLearner",
           "Hotspot", "Overview", "RiskFile", "FolderInsight", "STRUCTURAL",
           "GIANT_LINES",
           "hotspots", "crossroads", "orphans", "giants", "undocumented",
           "risk_hotspots", "overview", "build_tree", "flatten", "insight",
           "analyse", "Reference", "RenameFile", "RenamePlan", "RenameResult",
           "Diagnostic", "ProjectDiagnostic", "ImportRewrite", "MovePlan",
           "MoveResult", "Hit", "Finding", "Marker", "StackReport", "Paso", "Llamada", "Flujo"]


class ProjectView:
    """Un proyecto indexado, con todo lo deducible a mano y calculado una vez."""

    def __init__(self, repo: Repository, name: str = "", root: Path | None = None):
        self.repo = repo
        self.name = name or Path(repo.root()).name
        if root is not None:
            # La del registro: la carpeta pudo renombrarse después de indexar.
            self.__dict__["root"] = Path(root)

    # ── lo básico ───────────────────────────────────────────────────────────
    @cached_property
    def files(self) -> list[FileRow]:
        return self.repo.files()

    @cached_property
    def by_path(self) -> dict[str, FileRow]:
        return {f.path: f for f in self.files}

    @cached_property
    def root(self) -> Path:
        return Path(self.repo.root())

    @cached_property
    def folder_of(self) -> dict[str, str]:
        return {f.path: f.folder for f in self.files}

    @cached_property
    def nombres(self) -> dict[str, str]:
        """El nombre que distingue a cada archivo en un dibujo: el suyo, y si se repite en el
        proyecto, las carpetas justas para no confundirlo («auth_tests/tests.py»).

        En Django salían veinte tarjetas «tests» y ocho «models» sin forma de saber cuál era cuál."""
        grupos: dict[str, list[FileRow]] = {}
        for f in self.files:
            grupos.setdefault(f.name.lower(), []).append(f)
        nombres = {}
        for filas in grupos.values():
            if len(filas) == 1:
                nombres[filas[0].path] = filas[0].name
                continue
            base = filas[0].name.count("/") + 1
            partes = {f.path: f.path.split("/") for f in filas}
            restantes = filas
            for k in range(base + 1, base + 4):          # hasta tres carpetas más; luego, lo que haya
                cuenta = Counter("/".join(p[-k:]).lower() for p in partes.values())
                siguen = []
                for f in restantes:
                    cola = "/".join(partes[f.path][-k:])
                    if cuenta[cola.lower()] == 1 or k == base + 3:
                        nombres[f.path] = cola
                    else:
                        siguen.append(f)
                restantes = siguen
                if not restantes:
                    break
        return nombres

    def nombre(self, path: str) -> str:
        """`nombres` de un archivo (el nombre a secas si no está en el índice)."""
        return self.nombres.get(path) or path.rsplit("/", 1)[-1]

    # ── el producto, sin lo que lo acompaña ─────────────────────────────────
    @cached_property
    def accesorios(self) -> frozenset[str]:
        """Pruebas, ejemplos y documentación (`metrics.es_accesorio`)."""
        return frozenset(f.path for f in self.files if es_accesorio(f.path))

    @cached_property
    def enfocada(self) -> ProjectView | None:
        """El mismo proyecto sin sus accesorios, o None si no hay nada que quitar o no quedaría casi nada."""
        quedan = len(self.files) - len(self.accesorios)
        if not self.accesorios or quedan < 3:
            return None
        vista = ProjectView(RepoEnfocado(self.repo, self.accesorios), self.name, self.root)
        vista.__dict__["accesorios"] = frozenset()
        return vista

    # ── el grafo ────────────────────────────────────────────────────────────
    @cached_property
    def graph(self) -> DependencyGraph:
        """El grafo estructural: lo que rompe la compilación si se mueve."""
        return DependencyGraph.of((f.path for f in self.files),
                                  self.repo.edges(), STRUCTURAL)

    @cached_property
    def simple_edges(self) -> list[tuple[str, str]]:
        """Las aristas como pares, para quien sólo necesita el dibujo.

        **Ordenadas.**  Salían de recorrer conjuntos de vecinos, y el orden de
        un conjunto cambia entre ejecuciones del intérprete: las dos vistas que
        se apoyan en esto —la rama y las capas— dibujaban las mismas líneas en
        distinto orden, y con ellas unas encima de otras.  Exportar la misma
        imagen dos veces daba dos imágenes distintas, que es justo lo que no
        puede pasar en algo que se pega en un tíquet para hablar de ello.
        """
        return sorted((src, dst) for src, targets in self.graph.out.items()
                      for dst in targets)

    @cached_property
    def symbol_users(self) -> dict[str, dict[str, frozenset[str]]]:
        """{archivo: {símbolo: archivos que lo usan}}: lo que el editor enseña junto a cada declaración."""
        out: dict[str, dict[str, set[str]]] = {}
        for e in self.repo.edges((EdgeKind.SYMBOL,)):
            if e.resolved and e.src != e.dst:
                out.setdefault(e.dst, {}).setdefault(e.detail, set()).add(e.src)
        return {dst: {name: frozenset(srcs) for name, srcs in por.items()} for dst, por in out.items()}

    @cached_property
    def mentioned(self) -> frozenset[str]:
        return frozenset(e.dst for e in self.repo.edges((EdgeKind.NAME,)))

    # ── capas ───────────────────────────────────────────────────────────────
    @cached_property
    def architecture(self) -> Architecture:
        return analyse(self.files, self.graph)

    # ── qué clase de proyecto es esto ──────────────────────────────────────
    @cached_property
    def stack(self) -> StackReport:
        """Framework, capa (frontend/backend/escritorio/móvil) e
        infraestructura de compilación, deducidos de los manifiestos que
        el escáner ya reconoce (`build_files`) y de la mezcla de papeles
        de `roles.py` cuando no hay ninguno."""
        return _stack.detect_stack(self)

    @cached_property
    def layer_order(self) -> list[str]:
        return self.architecture.order

    def is_backward(self, src: str, dst: str) -> bool:
        """Si esta arista concreta va contra la arquitectura."""
        a = self.by_path.get(src)
        b = self.by_path.get(dst)
        if a is None or b is None or a.layer == b.layer:
            return False
        return self.architecture.is_backward(a.layer, b.layer)

    # ── convenciones ────────────────────────────────────────────────────────
    @cached_property
    def learner(self) -> ConventionLearner:
        return ConventionLearner(self.repo)

    @cached_property
    def groups(self) -> dict[str, Group]:
        return self.learner.learn()

    @cached_property
    def anomalies(self) -> list[Anomaly]:
        return self.learner.anomalies(self.groups)

    # ── carpetas ────────────────────────────────────────────────────────────
    @cached_property
    def tree(self) -> FolderNode:
        return build_tree(self.files)

    @cached_property
    def folders(self) -> list[FolderNode]:
        return flatten(self.tree)

    def folder_insight(self, node: FolderNode) -> FolderInsight:
        return insight(node, self.by_path, self.folder_of, self.simple_edges,
                       self.root if self.root.is_dir() else None)

    # ── medidas ─────────────────────────────────────────────────────────────
    @cached_property
    def hotspots(self) -> list[Hotspot]:
        return hotspots(self.files, self.graph)

    @cached_property
    def orphans(self) -> list[str]:
        return orphans(self.files, self.graph, self.mentioned)

    @cached_property
    def giants(self) -> list[FileRow]:
        return giants(self.files)

    @cached_property
    def crossroads(self) -> list[Hotspot]:
        return crossroads(self.files, self.graph)

    @cached_property
    def churn(self) -> dict[str, int]:
        """Cuántos commits ha tocado cada archivo.  `{}` si no hay historial.

        El `git log` que produce esto se corre UNA vez, al indexar
        (`core.build`, en el hilo del worker) — aquí sólo se lee la tabla ya
        calculada.  No siempre fue así: antes esto llamaba a `git_churn()`
        aquí mismo, la primera vez que alguien pedía la pestaña «Riesgo» o
        «Impacto», y como esta clase se consulta desde el hilo de la
        ventana, un historial grande dejaba la ventana sin responder los
        varios segundos que tarda `git log` en recorrerlo entero.
        """
        return self.repo.churn

    def tendencia(self, path: str) -> int:
        """+1 se está calentando, -1 se ha enfriado, 0 a su ritmo (`churn.tendencia`)."""
        meta = self.repo.meta

        def cifra(clave: str) -> int:
            try:
                return int(meta.get(clave, 0))
            except ValueError:
                return 0
        return _churn.tendencia(self.churn.get(path, 0), self.repo.churn_reciente.get(path, 0),
                                cifra("commits_total"), cifra("commits_recientes"))

    @property
    def ventana_dias(self) -> int:
        """Ancho de la ventana «reciente» con que se midió la tendencia (0 = sin historial)."""
        try:
            return int(self.repo.meta.get("ventana_dias", 0))
        except ValueError:
            return 0

    @cached_property
    def risk(self) -> list[RiskFile]:
        return risk_hotspots(self.files, self.graph, self.churn)

    @cached_property
    def undocumented(self) -> list[FileRow]:
        return undocumented(self.files)

    @cached_property
    def overview(self) -> Overview:
        return overview(self.files, self.graph,
                        symbols=self.repo.symbol_count,
                        folders=len(self.repo.folders),
                        mentioned=self.mentioned,
                        health=self.architecture.health)

    # ── el arranque ─────────────────────────────────────────────────────────
    @cached_property
    def entry(self) -> FileRow | None:
        """El archivo por el que empieza el programa.

        Se busca por pruebas y en este orden: el papel `entrada` es el veredicto
        del escáner y manda; si hay varios gana el que se llame como el proyecto
        o como se llaman siempre los arranques; y si no hay ninguno se elige el
        que está más arriba en el árbol, del que menos gente depende y que más
        cosas arranca.  Ese último caso es una conjetura y no se disimula.
        """
        entries = [f for f in self.files if f.role is Role.ENTRY]
        canonical = ("main", "app", "index", "cli", "run", "start", "__main__",
                     self.name.lower())

        # Primero el producto (Qt Creator «arrancaba» en el main.cpp de un ejemplo de su
        # documentación), luego el nombre de arranque y luego el más cerca de la raíz.
        def orden(f: FileRow) -> tuple:
            return (es_accesorio(f.path), f.stem.lower() not in canonical, f.path.count("/"), f.path)

        if entries:
            return min(entries, key=orden)

        nombrados = [f for f in self.files if f.stem.lower() in canonical]
        if nombrados:
            return min(nombrados, key=orden)
        if not self.files:
            return None
        return min(self.files, key=lambda f: (
            f.path.count("/"),
            self.graph.fan_in.get(f.path, 0),
            -self.graph.fan_out.get(f.path, 0),
            f.path))

    # ── el flujo real: funciones, procesos, señales y vistas (`flujo.py`) ───
    @cached_property
    def grafo_flujo(self) -> Grafo:
        """Todos los pasos y llamadas del proyecto, leídos del código la primera vez que se piden."""
        return _flujo.construir(self)

    @cached_property
    def entradas(self) -> list[Paso]:
        """Todos los arranques demostrados: los que declara el proyecto (.spec, pyproject…) y luego `entry`."""
        return _flujo.entradas(self)

    def flujo(self, entrada: str | None = None, profundidad: int = 8) -> Flujo:
        """El camino desde `entrada` (id de paso o ruta); se guarda por argumentos."""
        cache = self.__dict__.setdefault("_flujos", {})
        clave = (entrada, profundidad)
        if clave not in cache:
            cache[clave] = _flujo.flujo(self, entrada, profundidad)
        return cache[clave]

    def detalle_archivo(self, ruta: str) -> dict:
        """Funciones de un archivo, a quién llaman y quién les llama (`flujo.detalle_archivo`)."""
        return _flujo.detalle_archivo(self, ruta)

    @cached_property
    def depths(self) -> dict[str, int]:
        """Distancia de cada archivo al arranque: un orden de lectura."""
        entry = self.entry
        return self.graph.depths([entry.path] if entry else [])

    # ── conveniencias ───────────────────────────────────────────────────────
    def find(self, needle: str) -> list[FileRow]:
        return self.repo.find(needle)

    def find_symbols(self, needle: str) -> list[tuple[str, Symbol]]:
        return self.repo.find_symbols(needle)

    # ── ir a la definición, referencias, renombrado ────────────────────────
    def definitions_of(self, word: str, current_path: str = "") -> list[tuple[str, Symbol]]:
        return _references.definitions_of(self, word, current_path)

    def find_references(self, name: str, current_path: str = "") -> list[Reference]:
        return _references.find_references(self, name, current_path)

    def rename_plan(self, name: str, new_name: str, current_path: str = "") -> RenamePlan:
        return _references.rename_plan(self, name, new_name, current_path)

    def apply_rename(self, name: str, new_name: str, current_path: str = "") -> RenameResult:
        return _references.apply_rename(self, name, new_name, current_path)

    # ── avisos del editor: capas, ciclos, líneas cambiadas en git ──────────
    def file_diagnostics(self, path: str) -> list[Diagnostic]:
        return _diagnostics.file_diagnostics(self, path)

    def project_diagnostics(self) -> list[ProjectDiagnostic]:
        return _diagnostics.project_diagnostics(self)

    def diagnosticos_en_vivo(self, path: str, texto: str) -> list[Diagnostic]:
        """Los avisos del texto que se está escribiendo (`diagnostics.en_vivo`)."""
        return _diagnostics.en_vivo(self, path, texto)

    def git_line_changes(self, path: str) -> dict[int, str]:
        return _churn.git_line_changes(self.root, path)

    # ── posibles referencias de un método (conjetura, nunca para renombrar) ─
    def possible_method_uses(self, class_path: str, method_name: str) -> list[Reference]:
        return _references.possible_method_uses(self, class_path, method_name)

    # ── búsqueda de texto completo ───────────────────────────────────────────
    def search_text(self, query: str, *, case_sensitive: bool = False, whole_word: bool = False,
                    regex: bool = False) -> tuple[list[Hit], int]:
        return _search.search_text(self, query, case_sensitive=case_sensitive,
                                   whole_word=whole_word, regex=regex)

    # ── mover un archivo a otra capa ─────────────────────────────────────────
    def move_plan(self, path: str, new_layer: str) -> MovePlan:
        return _mover.move_plan(self, path, new_layer)

    def apply_move(self, path: str, new_layer: str) -> MoveResult:
        return _mover.apply_move(self, path, new_layer)

    def resolve(self, needle: str) -> FileRow | None:
        """El archivo que mejor encaja con lo que se ha escrito."""
        exact = self.by_path.get(needle)
        if exact is not None:
            return exact
        hits = self.repo.find(needle, limit=1)
        return hits[0] if hits else None

    @property
    def build_files(self) -> list[FileRow]:
        return self.repo.files(Kind.BUILD)
