"""
commands.py — los comandos, uno por clase.

Todos los que existían siguen existiendo y con el mismo nombre: hay guiones y
costumbre detrás, y renombrar un comando por gusto es romperle el día a alguien.
Los nuevos —`resumen`, `ciclos`, `camino`, `buscar`— contestan preguntas que
antes había que sacar leyendo tres informes.
"""
from __future__ import annotations

import time
from pathlib import Path

from ..core.build import build
from ..core.store import registry
from ..report import as_markdown, as_text, reports
from . import console
from .command import Command, Context, command


def _render(ctx: Context, document) -> None:
    console.out(as_text(document, width=console.width()))


# ── proyectos ───────────────────────────────────────────────────────────────
@command
class Index(Command):
    name = "index"
    usage = "index <ruta> [nombre]"
    summary = "lee un proyecto entero y lo registra"
    needs_project = False

    def run(self, ctx: Context) -> None:
        root = Path(ctx.arg(0, "la ruta del proyecto")).resolve()
        if not root.is_dir():
            console.fail(f"No es una carpeta: {root}")
        name = ctx.args[1] if len(ctx.args) > 1 else registry.slug(root)

        console.note(f"Indexando {root} …")
        started = time.perf_counter()
        report = build(root, registry.db_path_for(name), log=console.note)
        project = registry.register(root, name, files=report.files,
                                    lines=report.lines,
                                    languages=report.languages,
                                    scanned=report.scanned)

        console.ok(f"«{project.name}» listo en "
                   f"{time.perf_counter() - started:.1f} s")
        console.out(f"  {report.files} archivos de código "
                    f"({report.build_files} de registro)")
        console.out(f"  {report.lines:,} líneas · {report.symbols} declaraciones"
                    .replace(",", "."))
        console.out(f"  {report.total_edges} dependencias  "
                    + " · ".join(f"{k}: {v}" for k, v in report.edges.items()))
        console.out(f"  lenguajes: {', '.join(report.languages) or '—'}")
        if report.layer_prefix:
            console.out(f"  las capas cuelgan de {report.layer_prefix}/")
        console.out("  tiempos: " + " · ".join(
            f"{stage} {seconds:.2f} s"
            for stage, seconds in report.seconds.items()))


@command
class Projects(Command):
    name = "proyectos"
    usage = "proyectos"
    summary = "los que ya conoce"
    needs_project = False

    def run(self, ctx: Context) -> None:
        projects = registry.all_projects()
        if not projects:
            console.out("Ninguno todavía.   python chimera.py index C:/ruta")
            return
        console.out(console.heading("PROYECTOS INDEXADOS"))
        console.out("")
        for project in projects:
            marker = "*" if project is projects[0] else " "
            state = "" if project.indexed_ok else "   (sin índice: reindexa)"
            stale = "   (el código se ha tocado desde el indexado)" \
                if project.stale else ""
            console.out(f" {marker} {project.name:<22} {project.files:>5} archivos"
                        f"   {project.when}{state}{stale}")
            console.out(f"     {project.root}")
            if project.languages:
                console.out(f"     {', '.join(project.languages)}")
        console.out("")
        console.out("(el marcado con * es el que se usa si no dices otro con -p)")


@command
class Forget(Command):
    name = "olvidar"
    usage = "olvidar <nombre>"
    summary = "quita un proyecto del registro"
    needs_project = False

    def run(self, ctx: Context) -> None:
        name = ctx.arg(0, "el nombre del proyecto")
        if registry.forget(name):
            console.ok(f"Olvidado: {name}")
        else:
            console.fail(f"«{name}» no estaba registrado.", code=1)


# ── mirar el proyecto ───────────────────────────────────────────────────────
@command
class Overview(Command):
    name = "resumen"
    usage = "resumen"
    summary = "qué es este proyecto y por dónde se empieza"

    def run(self, ctx: Context) -> None:
        _render(ctx, reports.overview_report(ctx.view))


@command
class Show(Command):
    name = "ver"
    usage = "ver <archivo>"
    summary = "ficha: qué define, de quién depende y quién de él"

    def run(self, ctx: Context) -> None:
        _render(ctx, reports.file_report(ctx.view, ctx.file()))


@command
class Inside(Command):
    name = "dentro"
    usage = "dentro <archivo>"
    summary = "qué hay dentro y para qué sirve cada cosa"

    def run(self, ctx: Context) -> None:
        _render(ctx, reports.inside_report(ctx.view, ctx.file()))


@command
class Impact(Command):
    name = "impacto"
    usage = "impacto <archivo>"
    summary = "qué se entera si lo tocas, por anillos"

    def run(self, ctx: Context) -> None:
        _render(ctx, reports.impact_report(ctx.view, ctx.file()))


@command
class Flow(Command):
    name = "flujo"
    usage = "flujo <archivo>"
    summary = "la cadena de dependencias, aguas arriba y abajo"

    def run(self, ctx: Context) -> None:
        _render(ctx, reports.flow_report(ctx.view, ctx.file()))


@command
class Structure(Command):
    name = "estructura"
    usage = "estructura [carpeta]"
    summary = "el árbol: carpeta, archivo y qué hay dentro"

    def run(self, ctx: Context) -> None:
        only = ctx.args[0] if ctx.args else None
        _render(ctx, reports.structure_report(ctx.view, only))


@command
class Where(Command):
    name = "donde"
    usage = "donde <Simbolo>"
    summary = "dónde se define un nombre y quién lo usa"

    def run(self, ctx: Context) -> None:
        _render(ctx, reports.symbol_report(ctx.view, ctx.arg(0, "el nombre")))


@command
class Search(Command):
    name = "buscar"
    usage = "buscar <texto>"
    summary = "los archivos cuya ruta contiene ese texto"

    def run(self, ctx: Context) -> None:
        needle = ctx.arg(0, "el texto a buscar")
        hits = ctx.view.find(needle)
        if not hits:
            console.fail(f"Nada que se parezca a «{needle}».", code=1)
        console.out(console.heading(f"{len(hits)} archivos encajan con "
                                    f"«{needle}»"))
        console.out("")
        for row in hits[:40]:
            fan_in = ctx.view.graph.fan_in.get(row.path, 0)
            console.out(f"  {row.path}")
            console.out(f"      {row.role.value} · {row.lines} líneas · "
                        f"dependen de él {fan_in}")
        if len(hits) > 40:
            console.out(f"  … y {len(hits) - 40} más")


# ── arquitectura ────────────────────────────────────────────────────────────
@command
class Layers(Command):
    name = "capas"
    usage = "capas"
    summary = "el orden de las capas, los ciclos y las violaciones"

    def run(self, ctx: Context) -> None:
        _render(ctx, reports.layers_report(ctx.view))


@command
class Cycles(Command):
    name = "ciclos"
    usage = "ciclos"
    summary = "grupos de archivos enredados entre sí, de cualquier tamaño"

    def run(self, ctx: Context) -> None:
        _render(ctx, reports.cycles_report(ctx.view))


@command
class PathBetween(Command):
    name = "camino"
    usage = "camino <origen> <destino>"
    summary = "cómo llega un archivo a depender de otro"

    def run(self, ctx: Context) -> None:
        source = ctx.file(0)
        target = ctx.file(1)
        route = ctx.view.graph.path_between(source, target)
        if not route:
            console.out(f"No hay ningún camino de dependencias de "
                        f"{source} a {target}.")
            return
        console.out(console.heading(f"{len(route) - 1} saltos"))
        console.out("")
        for step, path in enumerate(route):
            row = ctx.view.by_path.get(path)
            arrow = "   " if step == 0 else " ->"
            console.out(f"  {arrow} {path}"
                        f"{f'   [{row.layer} · {row.role.value}]' if row else ''}")


@command
class Conventions(Command):
    name = "conv"
    usage = "conv"
    summary = "las convenciones que el proyecto se ha puesto sin escribirlas"

    def run(self, ctx: Context) -> None:
        _render(ctx, reports.conventions_report(ctx.view))


@command
class Risk(Command):
    name = "riesgo"
    usage = "riesgo"
    summary = "qué cambia mucho y es caro de tocar, según git y el grafo"

    def run(self, ctx: Context) -> None:
        _render(ctx, reports.risk_report(ctx.view))


# ── crear y borrar ──────────────────────────────────────────────────────────
@command
class New(Command):
    name = "crear"
    usage = "crear <capa> <.ext> [qobject]"
    summary = "con qué hay que conectar un archivo nuevo"

    def run(self, ctx: Context) -> None:
        layer = ctx.arg(0, "la capa")
        ext = ctx.arg(1, "la extensión")
        q_object = len(ctx.args) > 2 and ctx.args[2].lower() in (
            "q", "qobject", "si", "sí", "1", "true")
        _render(ctx, reports.new_report(ctx.view, layer, ext, q_object))


@command
class Delete(Command):
    name = "borrar"
    usage = "borrar <archivo>"
    summary = "dónde hay que tocar para quitarlo, en orden"

    def run(self, ctx: Context) -> None:
        _render(ctx, reports.delete_report(ctx.view, ctx.file()))


# ── salidas ─────────────────────────────────────────────────────────────────
@command
class Readme(Command):
    name = "readme"
    usage = "readme [destino.md]"
    summary = "escribe el mapa completo del proyecto en Markdown"

    def run(self, ctx: Context) -> None:
        view = ctx.view
        destination = (Path(ctx.args[0]) if ctx.args
                       else view.root / "MAPA.md")
        markdown = as_markdown(reports.readme(view))
        with open(destination, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(markdown)
        console.ok(f"README de «{view.name}» -> {destination}")
        console.out(f"  {len(markdown.splitlines())} líneas")


@command
class Branch(Command):
    name = "rama"
    usage = ("rama [salida.png] "
             "[--vista rama|capas|peso|calor|reparto|lineas]")
    summary = "todo el proyecto en una sola imagen, sin abrir la ventana"

    def run(self, ctx: Context) -> None:
        from PySide6.QtGui import QGuiApplication

        from ..render import ColorScheme
        from ..render.layout import LAYOUTS
        from ..render.painter import render_to_image

        arguments = list(ctx.args)
        mode = "rama"
        if "--vista" in arguments:
            position = arguments.index("--vista")
            if position + 1 < len(arguments):
                mode = arguments[position + 1]
                del arguments[position:position + 2]
        # `vecindario` no: necesita un archivo elegido en el centro, y
        # aquí no hay ventana en la que elegirlo.
        if mode not in LAYOUTS or mode == "vecindario":
            console.fail("La vista tiene que ser una de: "
                         + ", ".join(k for k in LAYOUTS
                                     if k != "vecindario") + ".")

        view = ctx.view
        application = QGuiApplication.instance() or QGuiApplication([])
        scene = LAYOUTS[mode](view, ColorScheme(view))
        destination = Path(arguments[0]) if arguments \
            else Path(f"{view.name}_{mode}.png")

        image = render_to_image(scene)
        if not image.save(str(destination)):
            console.fail(f"No se ha podido escribir {destination}")
        backward = sum(1 for link in scene.links if link.backward)
        console.ok(f"{destination}   {image.width()}x{image.height()} px")
        console.out(f"  {len(scene.nodes)} archivos · "
                    f"{sum(1 for l in scene.links if not l.decorative)} conexiones · "
                    f"{backward} hacia atrás (en rojo)")
        del application


@command
class Gui(Command):
    name = "gui"
    usage = "gui [carpeta | archivo | proyecto]"
    summary = "abre el launcher (Chimera.exe, o «ch» en Win+R)"
    needs_project = False
    role = "launcher"

    def run(self, ctx: Context) -> int:
        from ..ui import ipc, run
        args, message = ipc.split_message(list(ctx.args))
        project = ctx.project.name if ctx.project else None
        if message is None and args:
            message, nombrado = encargo_para(self.role, " ".join(args), Path.cwd())
            project = nombrado or project
        return run(project, role=self.role, message=message)


def encargo_para(rol: str, texto: str, cwd: Path) -> tuple[dict, str | None]:
    """Lo que se le pide a la ventana con lo escrito detrás de `ch`, `ch-code`
    o `ch-an`: una carpeta o archivo (relativos a donde se lanzó, así vale
    `ch-code .`) o el nombre de un proyecto registrado. Devuelve el mensaje y,
    si es un proyecto, su nombre para abrirlo al arrancar."""
    texto = texto.strip().strip('"')
    # El Explorador en la raíz de una unidad manda `"C:\"`, y la barra se come
    # la comilla: llega `C:`, que a secas sería «la carpeta actual de C:».
    if len(texto) == 2 and texto[1] == ":" and texto[0].isalpha():
        texto += "\\"
    ruta = Path(texto).expanduser()
    if not ruta.is_absolute():
        ruta = cwd / ruta
    if texto and ruta.exists():
        ruta = ruta.resolve()
        if rol == "code":
            if ruta.is_file():
                return {"cmd": "soloArchivo", "path": str(ruta)}, None
            return {"cmd": "openFolder", "folder": str(ruta)}, None
        if rol == "analysis":
            return {"cmd": "openPath", "path": str(ruta)}, None
        return {"cmd": "abrirRuta", "path": str(ruta)}, None
    proyecto = registry.find(texto) if texto else None
    if proyecto is not None:
        if rol == "launcher":
            return {"cmd": "abrirProyecto", "name": proyecto.name}, None
        return {"cmd": "openProject", "name": proyecto.name}, proyecto.name
    return {"cmd": "focus", "aviso": f"No encuentro «{texto}»: no es una carpeta, un archivo ni un proyecto."}, None


@command
class Code(Gui):
    name = "code"
    usage = "code [carpeta | archivo | proyecto]"
    summary = "abre CODE, el editor (ChimeraCode.exe, o «ch-code»)"
    role = "code"


@command
class Analisis(Gui):
    name = "analisis"
    usage = "analisis [carpeta | proyecto]"
    summary = "abre ANÁLISIS, el grafo (ChimeraAnalisis.exe, o «ch-an»)"
    role = "analysis"


@command
class Pruebas(Command):
    """Comprobar el programa sin abrir una ventana.

    Está aquí y no en un guión aparte por lo mismo que `readme` está aquí: lo
    que no se escribe se olvida.  Un `python -m unittest discover pruebas` con
    el camino puesto a mano es una línea que hay que recordar; `chimera pruebas`
    sale en la ayuda.
    """

    name = "pruebas"
    usage = "pruebas [nombre]"
    summary = "comprueba el programa entero, sin abrir la ventana"
    needs_project = False

    def run(self, ctx: Context) -> int:
        import unittest

        # Antes esto subía tres niveles porque el paquete vivía anidado
        # dentro de una carpeta contenedora del mismo nombre; ahora la
        # carpeta del proyecto Y la del paquete son la misma, así que hay
        # un nivel menos que subir.
        raiz = Path(__file__).resolve().parent.parent
        carpeta = raiz / "pruebas"
        if not carpeta.is_dir():
            console.fail(f"No hay carpeta de pruebas en {raiz}")

        cargador = unittest.TestLoader()
        if ctx.args:
            suite = cargador.discover(str(carpeta), pattern=f"*{ctx.args[0]}*.py",
                                      top_level_dir=str(raiz))
        else:
            suite = cargador.discover(str(carpeta), top_level_dir=str(raiz))

        resultado = unittest.TextTestRunner(verbosity=2).run(suite)
        if resultado.wasSuccessful():
            console.ok(f"{resultado.testsRun} comprobaciones, todo en orden.")
            return 0
        console.warn(f"{len(resultado.failures)} fallos y "
                     f"{len(resultado.errors)} errores "
                     f"de {resultado.testsRun} comprobaciones.")
        return 1
