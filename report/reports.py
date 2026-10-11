"""
reports.py — todo lo que este programa tiene que decir.

Cada función construye un `Document` y no sabe en qué formato acabará.  Ésa es
la única razón por la que un mismo informe puede salir por la terminal, en la
ventana y dentro del README sin escribirse tres veces — y sin que las tres
copias se separen a la tercera semana.

Ninguno de estos textos afirma nada que no salga del índice.  Cuando algo es una
conjetura se dice que lo es; cuando algo sale vacío se queda vacío, porque un
archivo sin descripción es información —dice dónde falta documentación— y
rellenarlo con un resumen automático sería taparlo.
"""
from __future__ import annotations

from ..core.analysis import ProjectView
from ..core.model import ZONE_ORDER, EdgeKind, Role, Symbol
from ..core.store.repository import FileRow
from .blocks import (Bullets, Document, Fields, Note, Paragraph, Table, Tree,
                     TreeItem)

MAX_SYMBOLS = 24
HEADER_EXTS = (".h", ".hpp", ".hh", ".hxx")

ZONE_DESC = {
    "gráfica": "Lo que se ve y lo que responde al ratón. Cambiar algo aquí no "
               "cambia ningún resultado: cambia cómo se lee.",
    "lógica": "Donde se calcula y se decide. Un cambio aquí cambia los números "
              "que salen en pantalla, aunque la pantalla no se toque.",
    "infraestructura": "De dónde vienen los datos y dónde se quedan: red, APIs, "
                       "base de datos, ficheros.",
    "otros": "Sin señales suficientes para clasificarlo. Suele ser pegamento.",
}

RING_NAMES = {
    1: "1 · lo tocan directamente",
    2: "2 · a un paso",
    3: "3 · a dos pasos (probablemente ni se enteran)",
}


def num(value: int) -> str:
    """Miles con punto.  En una función porque hacerlo con un reemplazo sobre la
    línea entera se come también las comas del texto — pasó."""
    return f"{value:,}".replace(",", ".")


def que_es(doc: str, nombre: str, tope: int) -> str:
    """La primera frase de la descripción, sin el «main.py — » del principio (cortar en «.» dejaba «main»)."""
    texto = (doc or "").strip()
    if texto.startswith(nombre) and " — " in texto[:len(nombre) + 4]:
        texto = texto.split(" — ", 1)[1]
    frase = texto.split(". ")[0].rstrip(".")
    return frase if len(frase) <= tope else frase[:tope - 1].rstrip() + "…"


def _pct(value: float) -> str:
    return f"{value * 100:.0f} %"


# ── 1 · el proyecto de un vistazo ───────────────────────────────────────────
def overview_report(view: ProjectView) -> Document:
    """Lo primero que se ve al abrir un proyecto: qué es y por dónde se empieza."""
    o = view.overview
    doc = Document(
        title=view.name,
        subtitle=f"{num(o.files)} archivos · {num(o.lines)} líneas · "
                 f"{num(o.symbols)} declaraciones · {o.folders} carpetas")

    entry = view.entry
    resumen = doc.section("Qué es esto")
    resumen.add(Fields([
        ("Lenguajes", ", ".join(o.languages) or "—"),
        ("Arranca en", entry.path if entry else "no se ha podido determinar"),
        ("Tamaño medio", f"{num(o.average_lines)} líneas por archivo"),
        ("Documentado", f"{o.documented} de {o.files} archivos "
                        f"({_pct(o.doc_share)}) dicen algo de sí mismos"),
        ("Salud de capas", f"{_pct(o.health)} de las dependencias entre "
                           f"carpetas van en el sentido correcto"),
    ]))

    if entry is not None:
        arranque = doc.section(
            "Por dónde se empieza",
            "Lo que el arranque pone en marcha directamente. Es el orden de "
            "lectura de un proyecto que no conoces.")
        direct = sorted(view.graph.depends_on(entry.path))
        rows = []
        for path in direct:
            row = view.by_path.get(path)
            if row is None:
                continue
            rows.append([row.name, row.role.value, row.layer,
                         que_es(row.doc, row.name, 70)])
        arranque.add(Table(["arranca", "papel", "capa", "qué es"], rows,
                           empty="(no pone en marcha nada del proyecto)"))

    papeles = doc.section(
        "Cómo se reparte",
        "Clasificado por lo que hace cada archivo POR DENTRO —qué importa, de "
        "qué hereda, qué métodos define— y no por la carpeta donde está. En un "
        "proyecto con meses encima esas dos cosas dejan de coincidir.")
    zones: dict[str, list[FileRow]] = {}
    for f in view.files:
        zones.setdefault(f.role.zone, []).append(f)
    papeles.add(Table(
        ["zona", "archivos", "líneas", "qué es"],
        [[zone, num(len(group)), num(sum(f.lines for f in group)),
          ZONE_DESC.get(zone, "")]
         for zone in ZONE_ORDER if (group := zones.get(zone))],
        align=["left", "right", "right", "left"]))
    # El detalle por papel, con su zona al lado: suelto, «gráfico 67» bajo «gráfica 77» parecía un error.
    papeles.add(Table(
        ["papel", "zona", "archivos"],
        [[role.value, role.zone, num(count)]
         for role, count in sorted(o.roles.items(), key=lambda kv: (-kv[1], kv[0].value))],
        align=["left", "left", "right"]))

    avisos = doc.section("Lo que conviene mirar")
    _add_warnings(avisos, view)
    return doc


def _add_warnings(section, view: ProjectView) -> None:
    o = view.overview
    any_warning = False
    if o.cycles:
        any_warning = True
        biggest = view.graph.cycles[0]
        grupos = "1 grupo" if o.cycles == 1 else f"{o.cycles} grupos"
        cuantos = "" if o.cycles == 1 else f", {o.cyclic_files} archivos en total. El mayor tiene {biggest.size}"
        # Rojo sólo si el `#include`/`import` cierra el círculo él solo: si no, compila y carga.
        rotos = [c for c in view.graph.cycles if c.category == "circular de #include"]
        if rotos:
            verbo = "compilar" if palabra_enlace(view, rotos[0].members) == "#include" else "cargar"
            texto = f"ninguno de ellos se puede entender ni {verbo} sin los demás."
        else:
            texto = (f"se usan unos a otros por dentro, sin un `{palabra_enlace(view, biggest.members)}` "
                     "de vuelta: pesa en el diseño, no rompe nada.")
        section.add(Note(f"{grupos} de archivos enredados entre sí{cuantos}: {texto}",
                         tone="danger" if rotos else "warning"))
    if view.architecture.violations:
        any_warning = True
        n = len(view.architecture.violations)
        section.add(Note(
            ("1 dependencia va" if n == 1 else f"{n} dependencias van") + " contra la "
            f"arquitectura: una capa de abajo tirando de una de arriba.",
            tone="warning"))
    if o.orphans:
        any_warning = True
        section.add(Note(
            ("1 archivo que nadie importa" if o.orphans == 1 else f"{o.orphans} archivos que nadie importa")
            + ", nadie usa y nadie nombra. No son borrables sin mirar —a un arranque no lo llama "
            "nadie— pero merecen un vistazo.", tone="info"))
    if o.giants:
        any_warning = True
        section.add(Note(
            ("1 archivo pasa" if o.giants == 1 else f"{o.giants} archivos pasan")
            + " de las mil quinientas líneas. Ya no se leen de una sentada.", tone="info"))
    if not any_warning:
        section.add(Note("Sin ciclos, sin violaciones de capas y sin restos "
                         "sueltos.", tone="good"))


# ── 2 · la ficha de un archivo ──────────────────────────────────────────────
def file_report(view: ProjectView, path: str) -> Document:
    row = view.by_path.get(path)
    if row is None:
        return _missing(path)

    doc = Document(title=row.path,
                   subtitle=f"{row.layer} · {num(row.lines)} líneas · "
                            f"{row.lang or '—'}"
                            f"{' · Q_OBJECT' if row.q_object else ''}")

    ficha = doc.section("Qué es")
    pairs = [("Papel", f"{row.role.value} — {row.proof}"),
             ("Zona", row.role.zone)]
    if row.bases:
        pairs.append(("Hereda de", ", ".join(row.bases)))
    depth = view.depths.get(row.path)
    if depth is not None:
        pairs.append(("Distancia al arranque",
                      "es el arranque" if depth == 0 else
                      f"{depth} saltos"))
    ficha.add(Fields(pairs))
    if row.doc:
        ficha.add(Paragraph(row.doc))
    else:
        ficha.add(Note("No dice nada de sí mismo: no tiene comentario de "
                       "cabecera.", tone="info"))

    _add_definitions(doc, view, row)
    _add_dependencies(doc, view, row)
    return doc


def _add_definitions(doc: Document, view: ProjectView, row: FileRow) -> None:
    symbols = view.repo.symbols(row.path)
    section = doc.section("Qué define")
    if not symbols:
        section.add(Note("Ninguna declaración que este escáner reconozca. "
                         "Puede ser un archivo de datos o de configuración.",
                         tone="info"))
        return
    by_kind: dict[str, list[Symbol]] = {}
    for symbol in symbols:
        by_kind.setdefault(symbol.kind, []).append(symbol)
    section.add(Table(
        ["qué es", "cuántos", "cuáles"],
        [[kind, str(len(group)),
          ", ".join(sorted({s.short for s in group})[:8]) +
          (f" … (+{len(group) - 8})" if len(group) > 8 else "")]
         for kind, group in sorted(by_kind.items(), key=lambda kv: -len(kv[1]))],
        align=["left", "right", "left"]))


def _add_dependencies(doc: Document, view: ProjectView, row: FileRow) -> None:
    imports = view.repo.imports_of(row.path)
    inside = sorted({e.dst for e in imports if e.resolved})
    outside = sorted({e.dst for e in imports if not e.resolved})
    users = sorted(view.graph.used_by(row.path))
    uses = sorted(view.graph.depends_on(row.path))

    abajo = doc.section(
        f"De quién depende  ({len(uses)} del proyecto, {len(outside)} externos)")
    rows = []
    for path in uses:
        other = view.by_path.get(path)
        if other is None:
            continue
        via = "importa" if path in inside else "usa símbolos"
        backward = " · HACIA ATRÁS" if view.is_backward(row.path, path) else ""
        rows.append([other.name, other.layer, via + backward])
    abajo.add(Table(["archivo", "capa", "cómo"], rows,
                    empty="(no depende de nada del proyecto)"))
    if outside:
        abajo.add(Bullets([f"<{name}>" for name in outside], limit=12))

    arriba = doc.section(f"Quién depende de él  ({len(users)})")
    rows = []
    for path in users:
        other = view.by_path.get(path)
        if other is None:
            continue
        rows.append([other.name, other.layer, other.role.value])
    arriba.add(Table(["archivo", "capa", "papel"], rows,
                     empty="(nadie: candidato a estar muerto)"))

    named = view.repo.mentions_of(row.stem)
    if named:
        arriba.add(Bullets(
            [f"lo nombra {p}" for p in named], limit=10,
            empty="(nadie lo nombra por su nombre de archivo)"))


# ── 3 · qué hay dentro ──────────────────────────────────────────────────────
def inside_report(view: ProjectView, path: str) -> Document:
    row = view.by_path.get(path)
    if row is None:
        return _missing(path)
    symbols = view.repo.symbols(path)

    doc = Document(title=f"Dentro de {row.name}",
                   subtitle=f"{row.path} · {num(row.lines)} líneas · "
                            f"{row.role.value}")
    if row.doc:
        doc.section("El archivo dice de sí mismo").add(Paragraph(row.doc))

    if not symbols:
        doc.section("Contenido").add(Note(
            "No se reconoce ninguna declaración: puede ser un archivo de datos, "
            "de configuración o de un lenguaje que este escáner no analiza.",
            tone="info"))
        return doc

    by_kind: dict[str, list[Symbol]] = {}
    for symbol in symbols:
        if symbol.kind == "namespace":
            continue                    # envoltorio, no contenido
        by_kind.setdefault(symbol.kind, []).append(symbol)

    order = ["clase", "enum", "alias", "función", "método"]
    for kind in order + [k for k in by_kind if k not in order]:
        group = by_kind.get(kind)
        if not group:
            continue
        section = doc.section(f"{kind}  ({len(group)})", level=1)
        section.add(Table(
            ["línea", "nombre", "para qué"],
            [[str(s.line), s.name, s.doc[:120] or "—"]
             for s in group[:MAX_SYMBOLS]],
            align=["right", "left", "left"]))
        if len(group) > MAX_SYMBOLS:
            section.add(Paragraph(f"… y {len(group) - MAX_SYMBOLS} más."))

    documented = sum(1 for s in symbols if s.doc)
    doc.section("Documentación").add(Note(
        f"{documented} de {len(symbols)} declaraciones llevan una explicación "
        f"encima o dentro. Las otras {len(symbols) - documented} no dicen por "
        f"qué existen — y eso es lo que hay que escribir, no un resumen "
        f"automático.",
        tone="good" if documented >= len(symbols) * 0.6 else "info"))
    return doc


# ── 4 · el alcance de un cambio ─────────────────────────────────────────────
def impact_report(view: ProjectView, path: str) -> Document:
    row = view.by_path.get(path)
    if row is None:
        return _missing(path)

    rings = view.graph.rings(path, depth=3)
    total = sum(len(v) for v in rings.values())
    full = len(view.graph.reach(path))

    doc = Document(title=f"Si tocas {row.name}",
                   subtitle=f"{row.path} · alcance total {full} archivos")
    intro = doc.section("Qué se entera")
    if row.ext in HEADER_EXTS:
        intro.add(Note(
            "Es una CABECERA: cambiarla recompila a todo el que la importe, "
            "aunque sólo hayas movido un comentario.", tone="warning"))
    if not rings:
        intro.add(Note("Nadie depende de él: el cambio se queda aquí.",
                       tone="good"))
        return doc
    intro.add(Paragraph(
        f"{total} archivos se enteran en los tres primeros saltos, {full} en "
        f"total. Van por anillos y no en lista plana porque el primer anillo se "
        f"rompe seguro y el tercero probablemente ni se entere: aplanarlo pierde "
        f"justo lo que decide si el cambio es de una tarde o de una semana."))

    for distance, items in rings.items():
        section = doc.section(
            RING_NAMES.get(distance, f"{distance} · a {distance - 1} pasos") +
            f"  ({len(items)})")
        section.add(Bullets(items, limit=25))

    if len(rings.get(1, [])) >= 20:
        doc.section("Aviso").add(Note(
            "Más de veinte archivos dependen de éste directamente. Eso no es un "
            "problema de este archivo: es que se ha convertido en un cruce de "
            "caminos, y cada cambio suyo cuesta una compilación entera.",
            tone="warning"))
    return doc


# ── 5 · el flujo, aguas arriba y abajo ──────────────────────────────────────
def flow_report(view: ProjectView, path: str) -> Document:
    row = view.by_path.get(path)
    if row is None:
        return _missing(path)

    upstream = sorted(view.graph.used_by(path))
    downstream = sorted(view.graph.depends_on(path))
    external = sorted({e.dst for e in view.repo.imports_of(path)
                       if not e.resolved})

    doc = Document(title=f"Flujo de {row.name}",
                   subtitle=f"{row.path} · {row.layer} · {row.role.value} · "
                            f"{num(row.lines)} líneas")

    arriba = doc.section(f"Aguas arriba — dependen de él  ({len(upstream)})")
    arriba.add(Bullets(
        [f"{p}   [{view.by_path[p].layer}]" for p in upstream
         if p in view.by_path],
        empty="(nadie en el proyecto depende de este archivo)"))

    doc.section("Este archivo").add(Fields([
        ("Ruta", row.path),
        ("Capa", row.layer),
        ("Papel", f"{row.role.value} — {row.proof}"),
    ]))

    abajo = doc.section(
        f"Aguas abajo — depende de ellos  ({len(downstream)} internos, "
        f"{len(external)} externos)")
    abajo.add(Bullets(
        [f"{p}   [{view.by_path[p].layer}]" for p in downstream
         if p in view.by_path],
        empty="(no depende de nada del proyecto)"))
    if external:
        abajo.add(Bullets([f"<{name}>" for name in external], limit=20))
    return doc


def recorrido_report(flujo, proyecto: str = "") -> Document:
    """El Diagrama de flujo en texto, para pegarlo: los pasos en orden, cómo se llega de uno a otro
    y las librerías de fuera. Sólo lo demostrado: lo pendiente de confirmar se cuenta, no se lista."""
    from ..render.flujo import _confirmadas, _orden, _pasos, _sitio, librerias, pendientes

    pasos = _pasos(flujo)
    if not pasos:
        return Document(title="Diagrama de flujo",
                        subtitle="No hay recorrido: elige por dónde entra el programa.")
    orden = _orden(flujo, pasos)
    archivos = list(dict.fromkeys(str(pasos[p].archivo) for p in orden))
    entrada = pasos[orden[0]]
    doc = Document(title=f"Recorrido desde {getattr(entrada, 'simbolo', '') or orden[0]}",
                   subtitle=(f"{proyecto} · " if proyecto else "")
                   + f"{num(len(orden))} pasos en {num(len(archivos))} archivos"
                   + (" · recortado: el recorrido sigue más allá"
                      if getattr(flujo, "recortado", False) else ""))

    numero = {clave: i for i, clave in enumerate(orden, start=1)}
    doc.section(f"Paso a paso  ({len(orden)})").add(Table(
        headers=["#", "Paso", "Dónde", "Qué es"], align=["right"],
        rows=[[str(numero[c]), str(getattr(pasos[c], "simbolo", "") or c),
               _sitio(pasos[c].archivo, getattr(pasos[c], "linea", None)),
               str(getattr(pasos[c], "tipo", "") or "")] for c in orden]))

    flechas = sorted(_confirmadas(flujo, pasos), key=lambda f: (numero[f[0]], numero[f[1]]))
    doc.section(f"Cómo se llega de un paso a otro  ({len(flechas)})").add(Table(
        headers=["Desde", "A", "Cómo"], align=["right", "right"],
        rows=[[f"#{numero[a]}", f"#{numero[b]}", clase] for a, b, clase in flechas],
        empty="(ninguna llamada demostrada entre pasos)"))

    cuenta = {a: 0 for a in archivos}
    for clave in orden:
        cuenta[str(pasos[clave].archivo)] += 1
    doc.section(f"Archivos  ({len(archivos)})").add(Bullets(
        [f"{a}   ({cuenta[a]} paso{'s' if cuenta[a] != 1 else ''})" for a in archivos]))

    libs = librerias(flujo)
    if libs:
        doc.section(f"Librerías de fuera  ({len(libs)})").add(Bullets(
            [f"{lib}   ({n} llamada{'s' if n != 1 else ''})" for lib, n in libs], limit=30))
    resto = len(pendientes(flujo))
    if resto:
        doc.section("Aviso").add(Note(
            f"Sólo sale lo que el código demuestra. {num(resto)} llamada"
            f"{'s' if resto != 1 else ''} pendiente{'s' if resto != 1 else ''} de confirmar "
            "quedan fuera; se ven en el panel del Diagrama de flujo.", tone="info"))
    return doc


# ── 6 · crear y borrar ──────────────────────────────────────────────────────
def new_report(view: ProjectView, layer: str, ext: str, q_object: bool,
               name: str = "MiArchivo") -> Document:
    group, steps = view.learner.advise_new(view.groups, layer, ext, q_object)
    doc = Document(
        title=f"Crear {layer}/{name}{ext}"
              f"{'  (con Q_OBJECT)' if q_object else ''}",
        subtitle=(f"Deducido de {group.size} archivos parecidos del grupo "
                  f"«{group.key}»" if group else "Sin grupo de referencia"))

    pasos = doc.section("Pasos")
    pasos.add(Bullets([f"{i}. {s}" for i, s in enumerate(steps, 1)],
                      empty="(sin datos suficientes)"))
    if group and group.files:
        doc.section("Archivos parecidos que puedes copiar como plantilla").add(
            Bullets(sorted(group.files), limit=8))
    doc.section("Aviso").add(Note(
        "Esto sale de lo que hace la MAYORÍA, no de una regla escrita. Si tu "
        "archivo es la excepción, sáltate lo que no aplique — pero sáltatelo a "
        "sabiendas.", tone="info"))
    return doc


def delete_report(view: ProjectView, path: str) -> Document:
    row = view.by_path.get(path)
    if row is None:
        return _missing(path)
    plan = view.learner.advise_delete(path)

    doc = Document(title=f"Borrar {row.name}", subtitle=row.path)
    doc.section("Cómo").add(Paragraph(
        "En orden inverso al de dependencia: primero se quitan las "
        "referencias y el archivo va al final. Al revés, cada paso intermedio "
        "deja el proyecto sin compilar y no se sabe si el siguiente error es "
        "tuyo o es el desmontaje a medias."))

    total = 0
    for title, items in plan.items():
        total += len(items)
        doc.section(f"{title}  ({len(items)})").add(Bullets(items, limit=30))
    if total == 0:
        doc.section("Resultado").add(Note(
            "Nadie lo nombra: se puede borrar sin tocar nada más.", tone="good"))
    return doc


# ── 7 · convenciones ────────────────────────────────────────────────────────
def conventions_report(view: ProjectView) -> Document:
    doc = Document(
        title=f"Convenciones de {view.name}",
        subtitle="No están escritas en ningún sitio: se deducen de lo que hace "
                 "la mayoría de los archivos de cada grupo.")

    for key in sorted(view.groups):
        group = view.groups[key]
        if group.size < 3:
            continue
        section = doc.section(f"{key}   ({group.size} archivos)")
        rows = []
        for convention in group.required_includes[:6]:
            rows.append(["casi todos importan", convention.hub,
                         f"{convention.members_in}/{convention.members_total}"])
        for convention in group.rules:
            rows.append(["hay que registrarlo en", convention.hub,
                         f"{convention.members_in}/{convention.members_total}"])
        for convention in group.habits[:4]:
            rows.append(["costumbre, no regla", convention.hub,
                         f"{convention.members_in}/{convention.members_total}"])
        section.add(Table(["qué", "dónde", "cuántos"], rows,
                          align=["left", "left", "right"],
                          empty="(sin patrón claro)"))

    anomalies = view.anomalies
    section = doc.section(
        f"Se salen de la convención de su grupo  ({len(anomalies)})",
        "Cada línea es una PREGUNTA, no un error: puede ser un olvido o puede "
        "ser la excepción legítima. Decide quien mira.")
    section.add(Table(
        ["archivo", "no aparece en", "cobertura del grupo"],
        [[a.path, a.hub, _pct(a.coverage)] for a in anomalies[:40]],
        align=["left", "left", "right"],
        empty="Ninguno: todos los grupos son coherentes."))
    if len(anomalies) > 40:
        section.add(Paragraph(f"… y {len(anomalies) - 40} más."))
    return doc


# ── 8 · capas, ciclos y violaciones ─────────────────────────────────────────
def layers_report(view: ProjectView) -> Document:
    arch = view.architecture
    doc = Document(
        title=f"Capas de {view.name}",
        subtitle=f"Salud {_pct(arch.health)} — qué parte de las dependencias "
                 f"entre carpetas va en el sentido correcto")

    orden = doc.section(
        "El orden deducido",
        "Nadie escribe qué capa va debajo de cuál: se deduce de quién llama a "
        "quién. La de arriba del todo es la que depende de todo y de la que no "
        "depende nadie — el arranque.")
    orden.add(Table(
        ["nivel", "capa", "archivos", "líneas", "papel dominante"],
        [[str(i), layer, num(arch.counts.get(layer, 0)),
          num(arch.lines.get(layer, 0)),
          arch.dominant.get(layer, Role.OTHER).value]
         for i, layer in enumerate(arch.order)],
        align=["right", "left", "right", "right", "left"]))

    trafico = doc.section("Quién llama a quién")
    trafico.add(Table(
        ["de", "a", "flechas", "sentido"],
        [[link.src, link.dst, num(link.weight),
          "HACIA ATRÁS" if arch.is_backward(link.src, link.dst) else "correcto"]
         for link in arch.links[:25]],
        align=["left", "left", "right", "left"]))

    violaciones = doc.section(
        f"Dependencias hacia atrás  ({len(arch.violations)})",
        "Una capa de abajo tirando de una de arriba. Es lo único que hay que "
        "mirar en esta vista.")
    violaciones.add(Table(
        ["salta", "desde", "hasta", "archivo", "hacia"],
        [[f"+{v.distance}", v.src_layer, v.dst_layer,
          v.src.rsplit("/", 1)[-1], v.dst.rsplit("/", 1)[-1]]
         for v in arch.violations[:30]],
        align=["right", "left", "left", "left", "left"],
        empty="Ninguna: todas las dependencias van en el buen sentido."))

    _add_cycles(doc, view)
    return doc


def cycles_report(view: ProjectView) -> Document:
    """Los mismos grupos enredados que ya aparecían dentro de «Capas»,
    pero como informe propio: la ventana necesita algo a lo que
    engancharle una pestaña, y la CLI algo que no se construya el texto
    a mano por fuera del sistema de informes de siempre."""
    doc = Document(title="Grupos enredados entre sí")
    _add_cycles(doc, view)
    return doc


def palabra_enlace(view: ProjectView, members) -> str:
    """Cómo se llama el enlace que rompe: «#include» en C, C++ y C#; «import» en lo demás."""
    langs = {view.by_path[m].lang for m in members if m in view.by_path}
    return "#include" if langs & {"C/C++", "C#"} else "import"


def _add_cycles(doc: Document, view: ProjectView) -> None:
    cycles = view.graph.cycles
    section = doc.section(
        "Archivos enredados entre sí  (" + ("1 grupo" if len(cycles) == 1 else f"{len(cycles)} grupos") + ")",
        "Un grupo donde desde cualquier archivo se llega a cualquier otro. No "
        "se puede compilar por separado, ni entender por separado, ni sacar uno "
        "sin arrastrar a los demás.")
    if not cycles:
        section.add(Note("Ninguno.", tone="good"))
        return
    for cycle in cycles[:8]:
        title = ("Pareja" if cycle.is_pair else f"Grupo de {cycle.size}")
        palabra = palabra_enlace(view, cycle.members)
        item = doc.section(f"{title}  ·  {cycle.category.replace('#include', palabra)}", level=2)
        if cycle.category == "circular de #include":
            item.add(Note("Se rompe al compilar: un `#include` de vuelta." if palabra == "#include" else
                          "Puede romperse al cargar: un `import` de vuelta, y el primero en cargarse "
                          "encuentra al otro a medio hacer.", tone="danger"))
        else:
            item.add(Note(f"No hay `{palabra}` de vuelta —esto "
                          f"{'compila' if palabra == '#include' else 'carga'}—, pero por símbolos (qué usa "
                          "a qué por dentro) el círculo se cierra igual. Es acoplamiento de diseño, no un "
                          "error.", tone="warning"))
        item.add(Bullets(list(cycle.members), limit=20))
        if cycle.is_pair:
            a, b = cycle.members
            item.add(Paragraph(f"{a.rsplit('/', 1)[-1]} ⇄ "
                               f"{b.rsplit('/', 1)[-1]}"))
        else:
            loop = view.graph.path_between(cycle.members[0], cycle.members[1])
            back = view.graph.path_between(cycle.members[1], cycle.members[0])
            if loop and back:
                names = [p.rsplit("/", 1)[-1] for p in loop + back[1:]]
                item.add(Paragraph("Un camino que se cierra: " +
                                   " → ".join(names[:8])))
    if len(cycles) > 8:
        section.add(Paragraph(f"… y {len(cycles) - 8} grupos más."))


# ── 9 · la estructura, recursiva ────────────────────────────────────────────
def structure_report(view: ProjectView, only: str | None = None,
                     with_symbols: bool = True) -> Document:
    doc = Document(
        title=f"Estructura de {view.name}",
        subtitle="Cada carpeta con lo que hace, cada archivo con lo que dice de "
                 "sí mismo y cada declaración con el comentario que la acompaña. "
                 "Nada de esto es un resumen automático.")

    root = view.tree
    if only:
        found = root.find(only)
        if found is None:
            doc.section("No encontrada").add(Bullets(
                [n.path for n in view.folders],
                empty="(el proyecto no tiene carpetas)"))
            return doc
        root = found

    doc.section("El árbol").add(Tree([_folder_item(view, root)]))

    for node in [root, *(n for n in root.walk() if n is not root)]:
        if not node.files:
            continue
        insight = view.folder_insight(node)
        section = doc.section(f"{node.path or '(raíz)'}/   "
                              f"({node.total_files} archivos · "
                              f"{num(node.total_lines)} líneas)")
        section.add(Paragraph(insight.describe()))
        rows = []
        for path in node.files:
            row = view.by_path.get(path)
            if row is None:
                continue
            rows.append([row.name, row.role.value, num(row.lines),
                         (row.doc or "—")[:150]])
        section.add(Table(["archivo", "papel", "líneas", "qué dice de sí mismo"],
                          rows, align=["left", "left", "right", "left"]))
        if not with_symbols:
            continue
        for path in node.files:
            symbols = [s for s in view.repo.symbols(path)
                       if s.kind != "namespace"]
            if not symbols:
                continue
            row = view.by_path.get(path)
            documented = sum(1 for s in symbols if s.doc)
            inner = doc.section(
                f"{row.name if row else path} — {len(symbols)} declaraciones, "
                f"{documented} documentadas", level=2)
            inner.add(Table(
                ["línea", "qué es", "nombre", "para qué"],
                [[str(s.line), s.kind, s.name, (s.doc or "")[:130]]
                 for s in symbols[:MAX_SYMBOLS]],
                align=["right", "left", "left", "left"]))
            if len(symbols) > MAX_SYMBOLS:
                inner.add(Paragraph(f"… y {len(symbols) - MAX_SYMBOLS} más."))
    return doc


def _folder_item(view: ProjectView, node) -> TreeItem:
    """Una carpeta y todo lo que cuelga de ella.

    Se llama a sí misma para cada hija: el árbol de la pantalla es el mismo
    árbol que el del disco, y dibujarlo es recorrerlo.
    """
    item = TreeItem(
        label=(node.path or "(raíz)") + "/",
        detail=f"{node.total_files} archivos · {num(node.total_lines)} líneas · "
               f"{node.dominant_role.value}",
        kind="folder")
    for child in node.children:
        if child.total_files:
            item.children.append(_folder_item(view, child))
    for path in node.files:
        row = view.by_path.get(path)
        if row is None:
            continue
        item.children.append(TreeItem(
            label=row.name,
            detail=f"{row.role.value} · {num(row.lines)} líneas",
            kind="file"))
    return item


# ── 10 · el README completo ─────────────────────────────────────────────────
def readme(view: ProjectView) -> Document:
    """El README que el proyecto se escribe a sí mismo.

    No es un resumen inventado: cada línea sale del índice. Lo que dice cada
    archivo de sí mismo es su propio primer comentario, el papel sale de pruebas
    dentro del código y las recetas de «cómo añadir» salen de lo que ya hacen
    sus iguales. Si algo no se puede sostener con un dato, no se escribe.
    """
    o = view.overview
    doc = Document(
        title=view.name,
        subtitle=f"Mapa generado por Chimera. Todo lo de aquí sale del código, "
                 f"no de la memoria de nadie. {num(o.files)} archivos · "
                 f"{num(o.lines)} líneas · {o.folders} carpetas · "
                 f"{', '.join(o.languages) or '—'}.")

    for source in (overview_report(view), stack_report(view), layers_report(view)):
        doc.sections.extend(source.sections)

    piezas = doc.section(
        "Las piezas maestras",
        "Los archivos de los que más gente depende. No son los más importantes: "
        "son los más CAROS de tocar, porque un cambio ahí se propaga a todo lo "
        "que hay debajo.")
    piezas.add(Table(
        ["archivo", "dependen de él", "depende de", "líneas", "papel", "qué es"],
        [[h.path, str(h.fan_in), str(h.fan_out), num(h.lines), h.role.value,
          que_es(view.by_path[h.path].doc, view.by_path[h.path].name, 80)]
         for h in view.hotspots if h.path in view.by_path],
        align=["left", "right", "right", "right", "left", "left"]))

    cruces = view.crossroads
    if cruces:
        piezas.add(Note(
            f"{len(cruces)} de ellos son CRUCES DE CAMINOS: mucha gente depende "
            f"de ellos y ellos dependen de mucha gente, así que cualquier "
            f"cambio en cualquier lado los atraviesa. "
            + ", ".join(h.path.rsplit('/', 1)[-1] for h in cruces[:6]),
            tone="warning"))

    doc.sections.extend(conventions_report(view).sections[:-1])
    _add_leftovers(doc, view)
    doc.sections.extend(structure_report(view).sections)

    doc.section("Cómo se regenera").add(Paragraph(
        "`python chimera.py readme` — un README a mano envejece en semanas; "
        "éste se rehace en un segundo."))
    return doc


def _add_leftovers(doc: Document, view: ProjectView) -> None:
    section = doc.section("Restos y avisos")
    anomalies = view.anomalies
    if anomalies:
        section.add(Note(
            f"{len(anomalies)} archivos se saltan la convención de su grupo. "
            f"Cada uno es una pregunta, no un error.", tone="info"))
    if view.orphans:
        sub = doc.section(f"Nadie los nombra  ({len(view.orphans)})", level=2)
        sub.add(Paragraph(
            "Ni los importa nadie, ni usan sus símbolos, ni aparecen en el "
            "sistema de compilación. Suelen ser restos."))
        sub.add(Bullets(view.orphans, limit=20))
    if view.giants:
        sub = doc.section("Archivos que ya pesan demasiado", level=2)
        sub.add(Table(
            ["archivo", "líneas", "papel"],
            [[f.path, num(f.lines), f.role.value] for f in view.giants],
            align=["left", "right", "left"]))
    if view.undocumented:
        sub = doc.section(
            f"Sin una palabra de sí mismos  ({len(view.undocumented)})", level=2)
        sub.add(Paragraph(
            "Lo que sale vacío se queda vacío, y eso es información: dice dónde "
            "falta documentación."))
        sub.add(Bullets([f"{f.path} — {num(f.lines)} líneas"
                         for f in view.undocumented], limit=15))


# ── 11 · dónde vive un nombre ───────────────────────────────────────────────
def symbol_report(view: ProjectView, name: str) -> Document:
    doc = Document(title=f"¿Dónde vive «{name}»?")
    defined = view.repo.defines(name)
    doc.section("Se define en").add(Table(
        ["archivo", "qué es"], [[path, kind] for path, kind in defined],
        empty="(en ningún sitio del proyecto)"))

    users = sorted({e.src for e in view.repo.edges((EdgeKind.SYMBOL,))
                    if e.detail == name})
    doc.section(f"Lo usan  ({len(users)})").add(Bullets(users, empty="(nadie)"))

    named = view.repo.mentions_of(name)
    doc.section("Lo nombran por nombre de archivo").add(
        Bullets(named, empty="(nadie)"))
    return doc


# ── 12 · dónde se concentra el riesgo ───────────────────────────────────────
def risk_report(view: ProjectView) -> Document:
    """Cruza lo que ya se sabía —de quién depende cada archivo— con lo que
    sólo dice el historial de git —qué tan seguido cambia—.

    Ninguna de las dos cosas por separado contesta la pregunta.  Un archivo
    del que dependen treinta y que no cambia nunca es un cimiento; uno que
    cambia cada semana y del que no depende nadie es ruido de un rincón.  Lo
    que de verdad hay que vigilar es donde las dos cosas coinciden.
    """
    doc = Document(title="¿Dónde se concentra el riesgo?")
    churn = view.churn
    if not churn:
        doc.section("Por qué está vacío esto").add(Note(
            "No se ha podido leer el historial de git de este proyecto —o "
            "no es un repositorio git, o `git` no está instalado, o el "
            "repositorio está en otro sitio del que se indexó—. Sin "
            "historial no hay con qué cruzar la estructura.", tone="warning"))
        return doc

    rows = view.risk
    top = doc.section(
        "Cambia mucho Y es caro de tocar",
        "Ordenado por `commits × de-quién-depende`: no es el archivo más "
        "grande ni el más tocado por separado, es donde las dos cosas se "
        "multiplican. Ahí es donde un cambio descuidado se nota más veces.")
    top.add(Table(
        ["archivo", "commits", "dependen de él", "líneas", "papel"],
        [[r.path, str(r.commits), str(r.fan_in), num(r.lines), r.role.value]
         for r in rows],
        align=["left", "right", "right", "right", "left"],
        empty="(nada cruza las dos señales todavía)"))

    quiet_foundations = [f for f in view.hotspots
                         if churn.get(f.path, 0) <= 1 and f.fan_in >= 5]
    if quiet_foundations:
        doc.section(
            "Cimientos de verdad",
            "Muchos dependen de ellos y casi nunca cambian. Son justo lo "
            "contrario del riesgo: estables porque nadie los toca, no "
            "porque nadie se atreva.").add(Bullets(
            [f"{f.path} — {f.fan_in} dependen de él, "
             f"{churn.get(f.path, 0)} commit{'s' if churn.get(f.path, 0) != 1 else ''}"
             for f in quiet_foundations[:8]]))
    return doc


def stack_report(view: ProjectView) -> Document:
    """Qué clase de proyecto es esto: framework, capa —frontend, backend,
    escritorio, móvil...— y, si es de bajo nivel, infraestructura de
    compilación.  Cada fila viene de un manifiesto real o de un archivo de
    infraestructura presente de verdad; nada de esto se adivina — ver
    `core/analysis/stack.py`."""
    stack = view.stack
    doc = Document(title=f"Stack de {view.name}", subtitle=stack.shape)

    doc.section("Por qué").add(
        Bullets(list(stack.shape_why), empty="(sin motivo registrado)"))

    if stack.languages:
        doc.section("Lenguajes").add(Bullets(list(stack.languages)))

    if not stack.findings:
        doc.section("Manifiestos e infraestructura").add(Note(
            "No se ha reconocido ningún manifiesto de paquetes "
            "(package.json, requirements.txt, Cargo.toml...) ni archivo de "
            "infraestructura de compilación en este proyecto. El veredicto "
            "de arriba sale sólo de la mezcla de papeles por archivo, no de "
            "una dependencia declarada.", tone="info"))
        return doc

    for category in stack.categories:
        section = doc.section(category[0].upper() + category[1:])
        section.add(Table(
            ["nombre", "por qué"],
            [[f.marker.name, f.why] for f in stack.by_category(category)],
            align=["left", "left"]))
    return doc


def _missing(path: str) -> Document:
    doc = Document(title="No encontrado")
    doc.section("Qué pasa").add(Note(
        f"No hay nada indexado en «{path}». Puede que se haya movido desde el "
        f"último indexado.", tone="warning"))
    return doc
