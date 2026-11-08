"""
commands.py — los comandos, uno por clase.

Todos los que existían siguen existiendo y con el mismo nombre: hay guiones y
costumbre detrás, y renombrar un comando por gusto es romperle el día a alguien.
Los nuevos —`resumen`, `ciclos`, `camino`, `buscar`— contestan preguntas que
antes había que sacar leyendo tres informes.
"""
from __future__ import annotations

import json
import shutil
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from ..core.analysis import ProjectView
from ..core.build import build
from ..core.store import Repository
from ..entrega_rapida import encargo_por_ruta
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
    usage = ("rama [salida.png|.svg|.pdf] "
             "[--vista rama|capas|peso|calor|reparto|lineas]")
    summary = "todo el proyecto en una sola imagen, sin abrir la ventana"

    def run(self, ctx: Context) -> None:
        from PySide6.QtGui import QGuiApplication

        from ..render import ColorScheme
        from ..render.layout import LAYOUTS, marcar_probables
        from ..render.painter import FORMATOS_VECTOR, render_to_image, render_to_vector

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
        scene = marcar_probables(LAYOUTS[mode](view, ColorScheme(view)), view)
        destination = Path(arguments[0]) if arguments \
            else Path(f"{view.name}_{mode}.png")

        formato = destination.suffix.lower().lstrip(".")
        if formato in FORMATOS_VECTOR:
            # Vectorial: sin tope de píxeles, cada tarjeta con su nombre (para documentos e imprenta).
            if not render_to_vector(scene, destination, formato, titulo=f"{view.name} · {mode}"):
                console.fail(f"No se ha podido escribir {destination}")
            tamano = f"{destination.stat().st_size / 1024:.0f} KB"
        else:
            image = render_to_image(scene)
            if not image.save(str(destination)):
                console.fail(f"No se ha podido escribir {destination}")
            tamano = f"{image.width()}x{image.height()} px"
        backward = sum(1 for link in scene.links if link.backward)
        console.ok(f"{destination}   {tamano}")
        console.out(f"  {len(scene.nodes)} archivos · "
                    f"{sum(1 for l in scene.links if not l.decorative)} conexiones · "
                    f"{backward} hacia atrás (en rojo)")
        del application


def _opcion(args: list[str], nombre: str) -> str | None:
    """Saca `--nombre valor` de la lista y devuelve el valor (None si no está)."""
    if nombre not in args:
        return None
    i = args.index(nombre)
    if i + 1 >= len(args):
        console.fail(f"Falta el valor de {nombre}.")
    valor = args[i + 1]
    del args[i:i + 2]
    return valor


def _bandera(args: list[str], nombre: str) -> bool:
    if nombre in args:
        args.remove(nombre)
        return True
    return False


@contextmanager
def _vista_de(ctx: Context, carpeta: Path | None):
    """(vista, raíz): la carpeta indexada al momento (CI) o el proyecto registrado."""
    if carpeta is None:
        yield ctx.view, Path(ctx.project.root)
        return
    if not carpeta.is_dir():
        console.fail(f"No existe la carpeta {carpeta}")
    temporal = Path(tempfile.mkdtemp(prefix="chimera_ci_"))
    repo = None
    try:
        console.note(f"Indexando {carpeta} …")
        build(carpeta, temporal / "indice.db")
        repo = Repository(temporal / "indice.db")
        yield ProjectView(repo, carpeta.name, carpeta), carpeta
    finally:
        if repo is not None:
            repo.close()
        shutil.rmtree(temporal, ignore_errors=True)


def _balance_en_texto(b, detalle: bool = True) -> list[str]:
    """El balance como lo lee una persona o un log de CI: lo que rompe, lo que avisa, lo arreglado."""
    lineas: list[str] = []
    for src, dst, seguro in b.atras_nuevas:
        marca = "✗" if seguro else "!"
        coletilla = "" if seguro else "   (deducida: avisa, no rompe)"
        lineas.append(f"  {marca} contra las capas   {src} → {dst}{coletilla}")
    for ciclo, entran, antes, seguro in b.ciclos_nuevos:
        cuerpo = ", ".join(entran[:6]) + (f" y {len(entran) - 6} más" if len(entran) > 6 else "")
        que = f"ciclo nuevo ({len(ciclo)})" if not antes else f"ciclo creció {antes} → {len(ciclo)} · entran"
        coletilla = "" if seguro else "   (lo cierra una deducida: avisa, no rompe)"
        lineas.append(f"  {'✗' if seguro else '!'} {que}   {cuerpo}{coletilla}")
    for regla, src, dst, seguro in b.reglas_nuevas:
        coletilla = "" if seguro else "   (deducida: avisa, no rompe)"
        lineas.append(f"  {'✗' if seguro else '!'} regla «{regla}»   {src} → {dst}{coletilla}")
    if detalle:
        for src, dst in b.atras_arregladas:
            lineas.append(f"  ✓ ya no va contra las capas   {src} → {dst}")
        for ciclo, salen in b.ciclos_resueltos:
            que = f"ciclo deshecho ({len(ciclo)})" if len(salen) == len(ciclo) else "salen de un ciclo"
            cuerpo = ", ".join(salen[:6]) + (f" y {len(salen) - 6} más" if len(salen) > 6 else "")
            lineas.append(f"  ✓ {que}   {cuerpo}")
        for regla, src, dst in b.reglas_arregladas:
            lineas.append(f"  ✓ regla «{regla}» ya se cumple   {src} → {dst}")
    return lineas


@command
class Comprobar(Command):
    name = "comprobar"
    usage = "comprobar [carpeta] [--contra <rama>] [--linea-base]"
    summary = "para CI: sale con 1 si hay ciclos, dependencias contra las capas o reglas rotas NUEVAS"
    needs_project = False

    def run(self, ctx: Context) -> int:
        from ..core import tiempo as T
        from ..core.analysis import reglas as R

        args = list(ctx.args)
        contra = _opcion(args, "--contra")
        fijar = _bandera(args, "--linea-base")
        carpeta = Path(args[0]).resolve() if args else None
        with _vista_de(ctx, carpeta) as (view, raiz):
            reglas, malas = R.leer(raiz)
            for mala in malas:
                console.warn(f"{R.ARCHIVO}: no entiendo la {mala}")
            archivo = raiz / ".chimera" / "linea_base.json"
            base = None
            if not fijar and not contra and archivo.is_file():
                base = T.de_json(json.loads(archivo.read_text(encoding="utf-8")))
            # Las dos fotos con el mismo orden de capas: el aceptado en la línea base, o el de ahora.
            ahora = T.problemas(view, reglas, base.orden if base and base.orden else None)
            if fijar:
                archivo.parent.mkdir(exist_ok=True)
                archivo.write_text(json.dumps(T.a_json(ahora), ensure_ascii=False, indent=1),
                                   encoding="utf-8")
                console.ok(f"Línea base guardada: {archivo}")
                console.out(f"  {len(ahora.atras)} contra las capas · {len(ahora.ciclos)} ciclos · "
                            f"{len(ahora.reglas)} reglas rotas quedan aceptadas; sólo fallará lo nuevo.")
                return 0
            if contra:
                try:
                    with T.indexado(raiz, contra, console.note) as antes_v:
                        antes = T.problemas(antes_v, reglas, ahora.orden)
                except T.ErrorDeGit as error:
                    console.fail(f"No se pudo leer {contra}: {error}")
                origen = f"contra {contra}"
            elif base is not None:
                antes = base
                origen = "contra la línea base"
            else:
                antes = T.Problemas()
                origen = "sin línea base: cuenta todo (--linea-base acepta lo que hay)"
            b = T.balance(antes, ahora)
            console.out(console.heading(f"comprobar · {view.name} · {origen}"))
            if reglas:
                console.out(f"  {len(reglas)} reglas de {R.ARCHIVO}")
            for linea in _balance_en_texto(b):
                console.out(linea)
            resumen = (f"{b.rompe} problemas nuevos · {b.avisos} avisos · {b.arreglados} arreglados")
            if b.rompe:
                console.warn(f"✗ {resumen}")
                return 1
            console.ok(f"✓ {resumen}")
            return 0


@command
class Comparar(Command):
    name = "comparar"
    usage = "comparar <rama> [<otra>]"
    summary = "qué cambió en la arquitectura entre una rama o commit y ahora (o entre dos)"

    def run(self, ctx: Context) -> None:
        from ..core import tiempo as T
        from ..core.analysis import reglas as R

        antes_ref = ctx.arg(0, "la rama o el commit con el que comparar")
        despues_ref = ctx.args[1] if len(ctx.args) > 1 else None
        raiz = Path(ctx.project.root) if ctx.project else Path(".")
        reglas, _malas = R.leer(raiz)
        try:
            with T.indexado(raiz, antes_ref, console.note) as antes_v:
                if despues_ref:
                    with T.indexado(raiz, despues_ref, console.note) as ahora_v:
                        ahora, foto_ahora = T.problemas(ahora_v, reglas), T.foto(ahora_v)
                else:
                    ahora, foto_ahora = T.problemas(ctx.view, reglas), T.foto(ctx.view)
                antes, foto_antes = T.problemas(antes_v, reglas, ahora.orden), T.foto(antes_v)
        except T.ErrorDeGit as error:
            console.fail(f"git: {error}")
        titulo = f"{antes_ref} → {despues_ref or 'ahora'}"
        console.out(console.heading(f"comparar · {ctx.view.name if not despues_ref else raiz.name} · {titulo}"))
        for campo, nombre in (("archivos", "archivos"), ("lineas", "líneas"),
                              ("dependencias", "dependencias"), ("ciclos", "grupos enredados"),
                              ("atras", "contra las capas"), ("deducidas", "deducidas")):
            a, d = getattr(foto_antes, campo), getattr(foto_ahora, campo)
            delta = f"{d - a:+,}".replace(",", ".") if d != a else "="
            console.out(f"  {nombre:<18} {a:>9,} → {d:<9,} {delta}".replace(",", "."))
        salud = f"{foto_antes.salud * 100:.0f} % → {foto_ahora.salud * 100:.0f} %"
        console.out(f"  {'salud de capas':<18} {salud}")
        lineas = _balance_en_texto(T.balance(antes, ahora))
        if lineas:
            console.out("")
            for linea in lineas:
                console.out(linea)


@command
class Historia(Command):
    name = "historia"
    usage = "historia [commits] [salida.svg|.pdf|.png]"
    summary = "la arquitectura commit a commit: archivos, dependencias, ciclos, contra las capas"

    def run(self, ctx: Context) -> None:
        from .. import __version__
        from ..core import tiempo as T

        args = list(ctx.args)
        n = int(args.pop(0)) if args and args[0].isdigit() else 8
        salida = Path(args[0]) if args else None
        raiz = Path(ctx.project.root)
        cache = registry.HOME / "tiempo" / registry.slug(raiz)
        try:
            fotos = T.historia(raiz, max(2, n), cache, __version__, console.note)
        except T.ErrorDeGit as error:
            console.fail(f"Sin historial de git: {error}")
        from ..render.charts import _dia
        console.out(console.heading(f"historia · {ctx.view.name} · {len(fotos)} commits"))
        console.out(f"  {'fecha':<9} {'commit':<9} {'archivos':>9} {'deps':>8} {'ciclos':>7} "
                    f"{'atrás':>6} {'salud':>6}  asunto")
        for f in fotos:
            console.out(f"  {_dia(f.fecha):<9} {f.sha[:8]:<9} {f.archivos:>9} {f.dependencias:>8} "
                        f"{f.ciclos:>7} {f.atras:>6} {f.salud * 100:>5.0f}%  {f.asunto[:50]}")
        if salida is None:
            return
        from PySide6.QtGui import QGuiApplication

        from ..render.charts import evolucion
        from ..render.painter import FORMATOS_VECTOR, render_to_image, render_to_vector
        application = QGuiApplication.instance() or QGuiApplication([])
        escena = evolucion(fotos, ctx.view.name)
        formato = salida.suffix.lower().lstrip(".")
        if formato in FORMATOS_VECTOR:
            hecho = render_to_vector(escena, salida, formato, titulo=f"{ctx.view.name} · historia")
        else:
            hecho = render_to_image(escena).save(str(salida))
        if not hecho:
            console.fail(f"No se ha podido escribir {salida}")
        console.ok(str(salida))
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
    if rol == "db":
        # DB abre un archivo de base de datos o una conexión guardada por su nombre
        # (`ch-db "Tienda (PostgreSQL)"`): ni proyectos ni enlaces a vistas.
        por_ruta = encargo_por_ruta(rol, texto, cwd)
        if por_ruta is not None:
            return por_ruta, None
        buscado = texto.strip().strip('"')
        from ..db import conexiones
        perfil = next((p for p in conexiones.leer() if p["nombre"].casefold() == buscado.casefold()), None)
        if perfil is not None:
            return {"cmd": "conectar", "id": perfil["id"]}, None
        return {"cmd": "focus", "aviso": f"No encuentro «{buscado}»: no es un archivo ni una conexión guardada."}, None
    if rol == "r":
        por_ruta = encargo_por_ruta(rol, texto, cwd)
        if por_ruta is not None:
            return por_ruta, None
        return {"cmd": "focus", "aviso": f"No encuentro «{texto.strip()}»: no es un script ni una carpeta."}, None
    if rol == "terminal":
        por_ruta = encargo_por_ruta(rol, texto, cwd)
        if por_ruta is not None:
            return por_ruta, None
        # O un proyecto por su nombre: la pestaña, en su raíz.
        proyecto = registry.find(texto.strip().strip('"'))
        if proyecto is not None:
            return {"cmd": "abrirCarpeta", "folder": str(proyecto.root)}, None
        return {"cmd": "focus", "aviso": f"No encuentro «{texto.strip()}»: no es una carpeta ni un proyecto."}, None
    # Un enlace a una vista (`chimera://analisis/…`, de Ctrl+K → «Copiar el enlace»).
    from ..ui.paleta import leer_enlace
    enlace = leer_enlace(texto)
    if enlace is not None:
        return {"cmd": "enlace", "url": texto.strip().strip('"')}, enlace["proyecto"]
    por_ruta = encargo_por_ruta(rol, texto, cwd)
    if por_ruta is not None:
        return por_ruta, None
    texto = texto.strip().strip('"')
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
class Db(Gui):
    name = "db"
    usage = "db [archivo de base de datos]"
    summary = "abre DB, las bases de datos (ChimeraDB.exe, o «ch-db»)"
    role = "db"


@command
class R(Gui):
    name = "r"
    usage = "r [script.R | carpeta]"
    summary = "abre Chimera R, análisis de datos con R (ChimeraR.exe, o «ch-r»)"
    role = "r"


@command
class Terminal(Gui):
    name = "terminal"
    usage = "terminal [carpeta | proyecto]"
    summary = "abre Chimera Terminal (ChimeraTerminal.exe, o «ch-t»)"
    role = "terminal"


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
