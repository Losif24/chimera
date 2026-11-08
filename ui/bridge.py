"""
bridge.py — lo que la ventana puede pedirle al programa.

Qt Quick describe la ventana; esto decide qué pasa.  La frontera se mantiene a
propósito estrecha: el QML no sabe qué es un `Repository`, ni un `ProjectView`,
ni una `Scene`.  Pide «selecciona este archivo» y recibe «se ha seleccionado»;
todo lo demás pasa de este lado.

Está partido en tres porque son tres trabajos distintos y no se estorban:

  `ProjectsBridge`  qué proyectos hay, cuál está abierto y cómo se indexa uno.
  `GraphBridge`     qué vista se dibuja, qué está seleccionado y qué anclado.
  `ReportsBridge`   qué texto se enseña en el panel de la derecha.

La ventana anterior era una sola clase de setecientas líneas que hacía las tres
cosas, más el portapapeles, más los diálogos de archivo.  Tocar el filtro de la
lista obligaba a leer el método que también reindexaba proyectos.

**Indexar no bloquea la ventana.**  Un proyecto grande son varios segundos, y
una ventana congelada varios segundos parece una ventana rota.  El trabajo se va
a un hilo y la ventana sigue viva, informando de por dónde va.
"""
from __future__ import annotations

import functools
import json
import os
import re
import threading
import time
from pathlib import Path

from PySide6.QtCore import (Property, QMimeData, QObject, Qt, QThread, QTimer, QUrl,
                            Signal, Slot)
from PySide6.QtGui import QDesktopServices, QFontDatabase, QGuiApplication

from ..core.analysis import ProjectView
from ..core.analysis.search import PatronInvalido
from ..core.build import BuildReport, build
from ..core.langs import of as language_of
from ..core.model import EdgeKind, Role
from ..core.scan.scanner import scan as scan_file
from ..core.scan.scanner import symbols_of_text
from ..core.scan.walker import walk_arbol
from ..core.store import Repository, registry
from ..render import ColorScheme
from ..render.charts import evolucion
from ..render.scene import BARRA_PREFIJO
from ..render.layout import (LAYOUTS, RESPONSIVE, concept_map, layers, marcar_probables,
                             marcar_reglas, neighbourhood)
from ..render.modulos import carpeta_de, es_modulo, rama_de
from ..render.painter import (FORMATOS_VECTOR, LANG_ICONS, MAX_SCALE, PIXEL_BUDGET, PNG_MAX_SIDE,
                              _LANG_ICON_DIR, imagen_para_pegar, rect_dibujado, render_to_vector,
                              svg_para_pegar)
from ..render.theme import ROLE_COLORS, SINTAXIS_CODE, THEME, with_alpha
from ..report import as_markdown, as_text, reports
from ..report.cuaderno import CuadernoRenderer
from ..report.html import HtmlRenderer
from ..report.ipynb import como_ipynb, nombre_archivo, texto_ipynb
from . import archivos_proyecto as archivos
from . import arbol_cache
from . import codificacion, editorconfig, enlaces, git_lineas, ipc, paleta, paleta_code, reemplazar, sesion_code, tareas
from .vigia_carpeta import Vigia
from .models import FileListModel, role_options
from .calentador import NO_CALENTAR, Calentador, orden
from .turnos import cediendo

#: Las vistas del lienzo, en el orden en el que salen en su barra.  `group`
#: las parte en dos familias —las que dibujan CONEXIONES y las que dibujan
#: MEDIDAS— y no es decoración: con siete, la barra ya no cabe en una fila
#: dentro de la columna del grafo, y las dos últimas se quedaban debajo del
#: panel de informes, invisibles y sin manera de llegar a ellas con el ratón.
#: La barra pone una fila por familia (ver `GraphCanvas.qml`), así que el
#: reparto de aquí es también el que decide que no se desborde.
def _deducidas(graph, path: str) -> int:
    """Cuántas flechas de este archivo (de ida o de vuelta) son deducidas y no confirmadas."""
    if not graph.probables:
        return 0
    return (sum((path, d) in graph.probables for d in graph.depends_on(path))
            + sum((u, path) in graph.probables for u in graph.used_by(path)))


def _diagnostico(d, fuera) -> dict:
    """Un aviso del editor para QML; `reglas` es la ruta de `chimera.reglas` (su marcador lo abre)."""
    from ..core.analysis.reglas import ARCHIVO
    return {"line": d.line, "kinds": list(d.kinds), "message": d.message, "seguro": d.seguro,
            "col": d.col, "largo": d.largo, "destino": fuera(d.destino) if d.destino else "",
            "regla": d.regla, "reglas": fuera(ARCHIVO)}


@functools.lru_cache(maxsize=64)
def _lang_icon_url(lang: str) -> str:
    """La dirección del logo de un lenguaje, o `""` si no hay.

    Sale de la MISMA tabla que usa el pintor del grafo (`LANG_ICONS`), no de
    una segunda lista en QML: si se añade un lenguaje, el árbol y el grafo se
    enteran a la vez o no se entera ninguno.  Devolver la ruta ya resuelta
    —y no el nombre del lenguaje para que QML la componga— es lo que hace que
    esto siga funcionando dentro del `.exe`, donde `resources/icons` cuelga de
    la carpeta del paquete y no del directorio de trabajo.
    """
    if lang == _IMAGEN:
        return _IMAGEN_ICONO
    if lang == "Shell":
        return "image://icono/terminal/89E051"          # el verde con el que GitHub marca Shell
    if lang == "JSON":
        return "image://icono/code/CBCB41"              # el amarillo con el que GitHub marca JSON
    name = LANG_ICONS.get(lang) or _DOC_ICONS.get(lang)
    if not name:
        return ""
    path = _LANG_ICON_DIR / f"{name}.png"
    return QUrl.fromLocalFile(str(path)).toString() if path.is_file() else ""


#: Documentos que CODE enseña y abre aunque el indexador no los lea: fuera de
#: `langs` a propósito, para que un README no entre en el grafo ni en los
#: informes del análisis.
_DOC_LANGS = {".md": "Markdown", ".markdown": "Markdown", ".sh": "Shell", ".bash": "Shell",
              ".sql": "SQL", ".json": "JSON", ".jsonc": "JSON"}
_DOC_EXTS = frozenset(_DOC_LANGS)
_DOC_ICONS = {"Markdown": "markdown", "SQL": "sql"}

#: Imágenes: CODE las enseña en el árbol y las abre en un visor, no como texto.
_IMAGE_EXTS = frozenset({".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".svg", ".ico"})
#: Las que no son texto: escribirlas como texto las destrozaría (el SVG sí lo es).
_IMAGE_BINARIAS = _IMAGE_EXTS - {".svg"}
_IMAGEN = "Imagen"
_IMAGEN_ICONO = "image://icono/image/C586C0"


def _language_for_ext(ext: str) -> str:
    if ext.lower() in _IMAGE_EXTS:
        return _IMAGEN
    spec = language_of(ext)
    return spec.name if spec is not None else _DOC_LANGS.get(ext.lower(), "")


def _lang_icon_url_for_ext(ext: str) -> str:
    """Lo mismo a partir de la extensión.  Una extensión desconocida —un
    `.txt`, un `.bat`— se queda sin logo y con su rayita de papel."""
    return _lang_icon_url(_language_for_ext(ext))


# ── las filas del árbol de CODE (sin Qt: también se leen en un hilo) ─────────
def _fila_de_disco(path: str, rel: Path, file_path: Path) -> dict:
    return {"path": path, "name": file_path.name,
            "folder": rel.parent.as_posix() if str(rel.parent) != "." else "(raíz)",
            "roleColor": "#5E5E66", "langIcon": _lang_icon_url_for_ext(file_path.suffix.lower())}


def _fila_vacia(path: str, rel: Path) -> dict:
    """Una carpeta sin nada dentro: no es un archivo (`vacia`), sólo hace que el árbol la pinte."""
    return {"path": path, "name": "", "folder": rel.as_posix(), "vacia": True, "roleColor": "", "langIcon": ""}


def _filas_carpeta(root_path: str) -> list[dict]:
    """Una carpeta cualquiera (CODE sin proyecto): rutas absolutas; el lenguaje, por la extensión."""
    root = _local_path(root_path)
    if root is None or not root.is_dir():
        return []
    archivos, vacias = walk_arbol(root)
    return ([_fila_de_disco(f.as_posix(), f.relative_to(root), f) for f in archivos]
            + [_fila_vacia(c.as_posix(), c.relative_to(root)) for c in vacias])


def _filas_proyecto(raiz: Path, indice: list[tuple]) -> list[dict]:
    """Un proyecto: lo indexado (con su papel) que sigue en disco, y lo que hay en disco y el índice
    aún no conoce —creado fuera hace un momento, los .md, las imágenes, los de construcción—.
    `indice`: (ruta, papel, lenguaje) de cada archivo indexado.

    Nombre y carpeta salen SIEMPRE de la ruta en disco: los del índice no valen para el árbol
    (`folder` quita el prefijo común de las capas —todo `client/` salía en la raíz— y `name`
    lleva la carpeta delante en los `index.js`: «server/index.js» colgaba de la raíz)."""
    archivos, vacias = walk_arbol(raiz)
    en_disco = {f.relative_to(raiz).as_posix(): f for f in archivos}
    filas = []
    for ruta, papel, lang in indice:
        if en_disco.pop(ruta, None) is not None:
            fila = _fila_de_disco(ruta, Path(ruta), Path(ruta))
            fila.update(roleColor=ROLE_COLORS.get(papel, "#5E5E66"), langIcon=_lang_icon_url(lang))
            filas.append(fila)
    filas.extend(_fila_de_disco(rel, Path(rel), f) for rel, f in en_disco.items())
    filas.extend(_fila_vacia(c.relative_to(raiz).as_posix(), c.relative_to(raiz)) for c in vacias)
    return filas


def _firma_arbol(filas: list[dict]) -> int:
    """Lo que el árbol enseña de cada fila: si no cambia, no se le manda nada.
    Con papel, logo y carpeta: un reindexado, un .exe en otra carpeta o un árbol guardado
    con las carpetas de antes también cuentan."""
    return hash(tuple((f["path"], f["folder"], f["roleColor"], f["langIcon"]) for f in filas))


def _guardar_arbol_aparte(raiz: Path | str, filas: list[dict]) -> None:
    """Para el árbol al instante de la próxima vez, sin que la ventana espere al disco."""
    threading.Thread(target=arbol_cache.guardar, args=(raiz, filas), name="arbol-guardar", daemon=True).start()


_MODOS_DE_ESCENA = frozenset({"rama", "capas", "vecindario", "peso", "estructura", "calor", "historia"})

MODES = [
    {"id": "rama", "label": "Rama completa", "icon": "quimera", "group": "grafo",
     "hint": "Todo el proyecto en un dibujo. Pasa el ratón por encima de un "
             "archivo para encender sólo sus conexiones."},
    {"id": "capas", "label": "Capas", "icon": "layers", "group": "grafo",
     "hint": "Una columna por carpeta, de cimiento a cúspide. Lo rojo va "
             "contra la arquitectura."},
    {"id": "vecindario", "label": "Vecindario", "icon": "target", "group": "grafo",
     "hint": "Un archivo en el centro y lo que le rodea. La vista de «¿qué "
             "toco si cambio esto?»."},
    {"id": "peso", "label": "Mapa de peso", "icon": "weight", "group": "grafo",
     "hint": "Dónde está el volumen del proyecto, por carpetas anidadas."},
    {"id": "calor", "label": "Mapa de calor", "icon": "scatter", "group": "grafica",
     "hint": "Cada archivo, un punto: cuánto cambia contra cuánto mide. "
             "Arriba a la derecha está lo que duele tocar."},
    {"id": "reparto", "label": "Reparto", "icon": "share", "group": "grafica",
     "hint": "En qué se ha gastado el proyecto: por zona y por papel, con la "
             "proporción dibujada en vez de escrita."},
    {"id": "lineas", "label": "Tamaños", "icon": "histogram", "group": "grafica",
     "hint": "Cuántos archivos hay de cada tamaño, y de qué zona son. La "
             "última columna son los que ya no se leen de una vez."},
    {"id": "historia", "label": "Historia", "icon": "history", "group": "grafica",
     "hint": "La arquitectura commit a commit: archivos, dependencias, grupos "
             "enredados y lo que va contra las capas. Cada commit se calcula "
             "una vez y queda guardado."},
    {"id": "flujo", "label": "Diagrama de flujo", "icon": "flujo", "group": "flujo",
     "hint": "Lo que pasa de verdad desde un punto de entrada: qué función "
             "llama a cuál, en qué archivo y en qué línea. Sólo sale lo que "
             "el código demuestra; lo demás queda aparte como «sin confirmar»."},
    {"id": "estructura", "label": "Estructura", "icon": "arbol", "group": "flujo",
     "hint": "Las carpetas y archivos del proyecto como un árbol. Elige otro "
             "proyecto arriba para ver el suyo."},
]

#: La profundidad del diagrama de flujo: cuántas llamadas se siguen desde la entrada.
FLUJO_PROFUNDIDAD = (1, 12, 8)


def _paso_qml(paso) -> dict:
    """Un `Paso` del núcleo, para QML: los campos que haya, sin inventar los que falten."""
    return {"id": str(getattr(paso, "id", "") or ""),
            "simbolo": str(getattr(paso, "simbolo", "") or ""),
            "archivo": str(getattr(paso, "archivo", "") or ""),
            "linea": int(getattr(paso, "linea", 0) or 0),
            "tipo": str(getattr(paso, "tipo", "") or ""),
            "prueba": str(getattr(paso, "prueba", "") or "")}


def _sin_confirmar_qml(cosa) -> dict:
    """Una llamada pendiente de confirmar, sea cual sea su forma, en {texto, motivo, desde, archivo,
    linea}. `motivo` es el de `Llamada.motivo` (vacío con un núcleo que aún no lo da)."""
    if isinstance(cosa, str):
        return {"texto": cosa, "motivo": "", "desde": "", "archivo": "", "linea": 0}
    if isinstance(cosa, dict):
        dato = cosa.get
    elif isinstance(cosa, (tuple, list)):
        return {"texto": " · ".join(str(x) for x in cosa if x not in (None, "")), "motivo": "",
                "desde": "", "archivo": "", "linea": 0}
    else:
        dato = lambda k, d=None: getattr(cosa, k, d)  # noqa: E731
    # Una `Llamada` del núcleo: lo escrito en el código (`literal`) o su destino «?obj.metodo».
    nombre = (dato("literal") or str(dato("destino") or "").lstrip("?") or dato("simbolo")
              or dato("nombre") or dato("texto") or "")
    origen = str(dato("origen") or "")
    return {"texto": str(nombre or cosa), "motivo": str(dato("motivo") or dato("razon") or ""),
            "desde": origen.split("::", 1)[1] if "::" in origen else "",
            "archivo": str(dato("archivo") or ""), "linea": int(dato("linea") or 0)}


def _librerias_qml(flujo) -> list:
    """Las llamadas a librerías de fuera, una fila por librería: cuántas y dónde está la primera."""
    from ..render.flujo import externas, libreria_de

    filas: dict[str, dict] = {}
    for llamada in externas(flujo):
        lib = libreria_de(llamada)
        fila = filas.setdefault(lib, {"libreria": lib, "llamadas": 0,
                                      "archivo": str(getattr(llamada, "archivo", "") or ""),
                                      "linea": int(getattr(llamada, "linea", 0) or 0)})
        fila["llamadas"] += 1
    return sorted(filas.values(), key=lambda f: (-f["llamadas"], f["libreria"].lower()))

#: Commits que muestrea la vista Historia (los guardados no se vuelven a indexar).
HISTORIA_COMMITS = 10

TABS = [
    {"id": "resumen", "label": "Resumen", "icon": "info"},
    {"id": "pila", "label": "Stack", "icon": "map"},
    {"id": "archivo", "label": "Archivo", "icon": "file"},
    {"id": "dentro", "label": "Dentro", "icon": "search"},
    {"id": "impacto", "label": "Impacto", "icon": "target"},
    {"id": "flujo", "label": "Flujo", "icon": "cycle"},
    {"id": "crear", "label": "Crear", "icon": "plus"},
    {"id": "borrar", "label": "Borrar", "icon": "trash"},
    {"id": "convenciones", "label": "Convenciones", "icon": "filter"},
    {"id": "riesgo", "label": "Riesgo", "icon": "warning"},
    {"id": "ciclos", "label": "Ciclos", "icon": "refresh"},
    {"id": "capas", "label": "Capas", "icon": "layers"},
    {"id": "estructura", "label": "Estructura", "icon": "tree"},
    {"id": "readme", "label": "README", "icon": "book"},
]

#: El comando de `ch` que da cada informe en la terminal: la celda de código del cuaderno.
COMANDOS_CH = {"resumen": "resumen", "archivo": "ver", "dentro": "dentro", "impacto": "impacto",
               "flujo": "flujo", "borrar": "borrar", "convenciones": "conv", "riesgo": "riesgo",
               "ciclos": "ciclos", "capas": "capas", "estructura": "estructura", "readme": "readme"}
FORMATOS = ("cuaderno", "documento")

NEEDS_FILE = frozenset({"archivo", "dentro", "impacto", "flujo", "crear",
                        "borrar"})


# ── indexar sin congelar la ventana ─────────────────────────────────────────
class _IndexWorker(QObject):
    """El trabajo de indexar, en su propio hilo."""

    progress = Signal(str)
    finished = Signal(str, object)
    failed = Signal(str)
    #: El árbol se miró y no hacía falta indexar nada — sólo lo emite el
    #: reindexado silencioso, que comprueba antes de decidir si trabaja.
    unchanged = Signal()

    def __init__(self, root: Path, name: str | None, *, check_first: bool = False):
        super().__init__()
        self.root = root
        self.name = name
        self.check_first = check_first

    @Slot()
    def run(self) -> None:
        try:
            if self.check_first:
                project = registry.get(self.name or registry.slug(self.root))
                # `deep_stale()` recorre el árbol entero, y por eso vive aquí
                # y no en el hilo de la ventana: es la comprobación que hace
                # posible preguntar cada pocos segundos sin que se note.
                if project is not None and not project.deep_stale():
                    self.unchanged.emit()
                    return
            db = registry.db_path_for(self.name or registry.slug(self.root))
            self.progress.emit(f"Leyendo {self.root} …")
            report: BuildReport = build(self.root, db,
                                        log=lambda message: self.progress.emit(message))
            project = registry.register(
                self.root, self.name, files=report.files,
                lines=report.lines, languages=report.languages,
                scanned=report.scanned)
            self.finished.emit(project.name, report)
        except Exception as error:            # el hilo no puede dejar escapar nada
            self.failed.emit(f"{type(error).__name__}: {error}")


# ── el estado compartido ────────────────────────────────────────────────────
#: Cuántos proyectos se quedan abiertos a la vez.  Tres cubre el ir y venir
#: de verdad —el que se está tocando, aquel de donde se copia una idea y el que
#: sirve de ejemplo— sin dejar media docena de índices agarrados.
OPEN_PROJECTS = 3

#: Desde cuántos archivos una escena sin hacer se maqueta en otro hilo: en Qt Creator una vista tardó
#: 1,7 s y congelaba la ventana; con 318 archivos Calor ya pasaba de 180 ms. Todas se precalientan.
ASINCRONO_DESDE = 200
#: Las vistas que se maquetan en otro hilo y se precalientan sea cual sea el tamaño del proyecto:
#: el Flujo y la Estructura de un proyecto mediano ya paraban la ventana al cambiar de gráfica.
VISTAS_PESADAS = frozenset({"flujo", "estructura"})
#: Lo más que un hilo espera a que otro acabe la misma escena antes de hacerla él.
MAQUETA_ESPERA_S = 30.0
#: Entrar o salir de un módulo: lo que dura el acercamiento de la cámara antes de cambiar de escena.
ENTRAR_MS = 150


class Session(QObject):
    """El proyecto abierto ahora mismo, y los últimos que lo estuvieron.

    **Cambiar de proyecto no puede costar lo mismo la primera vez que la
    quinta.**  Un `ProjectView` calcula el grafo, las capas, los ciclos, las
    convenciones y el árbol la primera vez que se los piden, y se los queda.
    Cerrarlo al cambiar de proyecto tiraba todo eso, así que ir y volver entre
    dos proyectos pagaba el cálculo entero cada vez — y en el grande son cinco
    centésimas por vuelta, que en un desplegable se notan como un tirón.

    Aquí los últimos se quedan abiertos, con todo lo que llevaban calculado.
    Volver a uno es ponerlo delante: ni una consulta, ni un ciclo recalculado.
    """

    changed = Signal()

    def __init__(self):
        super().__init__()
        self._open: dict[str, tuple[Repository, ProjectView]] = {}
        self._order: list[str] = []
        self._name = ""

    @property
    def view(self) -> ProjectView | None:
        entry = self._open.get(self._name)
        return entry[1] if entry else None

    @property
    def name(self) -> str:
        return self._name

    def open(self, name: str) -> bool:
        project = registry.get(name)
        if project is None or not project.indexed_ok:
            return False
        if project.name not in self._open:
            repo = Repository(project.db_path)
            self._open[project.name] = (repo, ProjectView(repo, project.name, project.root_path))
        self._touch(project.name)
        self._name = project.name
        self._trim()
        self.changed.emit()
        return True

    def vista_de(self, ruta: str) -> tuple[ProjectView, str, bool] | None:
        """(índice, ruta dentro de él, ¿es el activo?) para un archivo del editor.

        Una pestaña de otro proyecto (se cambió de proyecto con ella abierta) preguntaba al
        índice del ACTIVO con su ruta relativa: F12 y referencias salían vacíos, y renombrar
        podía tocar archivos del proyecto equivocado si las rutas coincidían."""
        actual = self.view
        if not ruta:
            return None
        if not Path(ruta).is_absolute():
            return (actual, ruta.replace("\\", "/"), True) if actual is not None else None
        normal = ruta.replace("\\", "/")
        if actual is not None:
            raiz = str(actual.root).replace("\\", "/").rstrip("/") + "/"
            if normal.lower().startswith(raiz.lower()):
                return actual, normal[len(raiz):], True
        hallado = registry.project_for_path(Path(ruta))
        if hallado is None:
            return None
        proyecto, rel = hallado
        if proyecto.name == self._name and actual is not None:
            return actual, rel, True
        otra = self._de_fondo(proyecto)
        return (otra, rel, False) if otra is not None else None

    def _de_fondo(self, proyecto: registry.Project) -> ProjectView | None:
        """El índice de otro proyecto, abierto sin cambiar el activo."""
        if proyecto.name not in self._open:
            if not proyecto.indexed_ok:
                return None
            repo = Repository(proyecto.db_path)
            self._open[proyecto.name] = (repo, ProjectView(repo, proyecto.name, proyecto.root_path))
            # Justo detrás del activo: si sobran, se suelta antes uno viejo que éste.
            self._order.insert(max(0, len(self._order) - 1), proyecto.name)
            self._trim()
        entry = self._open.get(proyecto.name)
        return entry[1] if entry else None

    def drop(self, name: str) -> None:
        """Suelta un proyecto concreto: su índice acaba de dejar de valer.

        Hace falta de verdad en Windows, donde un archivo con una conexión viva
        no se puede reemplazar: sin soltarlo, reindexar el proyecto abierto
        fallaría por un archivo en uso.
        """
        entry = self._open.pop(name, None)
        if entry is not None:
            entry[0].close()
        if name in self._order:
            self._order.remove(name)
        if self._name == name:
            self._name = ""

    def close(self) -> None:
        for name in list(self._open):
            self.drop(name)
        self._name = ""

    def _touch(self, name: str) -> None:
        if name in self._order:
            self._order.remove(name)
        self._order.append(name)

    def _trim(self) -> None:
        while len(self._order) > OPEN_PROJECTS:
            self.drop(self._order[0])


#: Cada cuánto se mira si el proyecto abierto ha cambiado en disco. Quince
#: segundos es «se nota antes de que a nadie le dé tiempo a preguntarse por
#: qué el grafo no se ha enterado» sin convertirlo en un recorrido constante
#: del árbol para un proyecto que nadie está tocando.
WATCH_INTERVAL_MS = 15_000
#: `ProjectsBridge.details` se reutiliza este rato: «tocado» es una pista, no hace falta al segundo.
DETALLES_VIGENCIA_S = 5.0


# ── proyectos ───────────────────────────────────────────────────────────────
class ProjectsBridge(QObject):
    """Qué proyectos hay, cuál está abierto y cómo se indexa uno nuevo."""

    listChanged = Signal()
    busyChanged = Signal()
    statusChanged = Signal()
    opened = Signal(str)
    indexed = Signal(str, str)
    #: El proyecto que se estaba mirando se ha reindexado solo, sin que nadie
    #: lo pidiera. A diferencia de `indexed`, esto NO reabre la sesión desde
    #: cero: quien escuche esto conserva selección, ancla y encuadre.
    silentlyReindexed = Signal(str, str)

    def __init__(self, session: Session):
        super().__init__()
        self._session = session
        self._busy = False
        self._silent = False
        self._status = ""
        self._thread: QThread | None = None
        self._worker: _IndexWorker | None = None
        #: Se tocó un archivo mientras otro reindexado corría: se repite al terminar.
        self._otra_vuelta = False
        #: `details` ya calculado y cuándo (ver `_get_details`).
        self._detalles: list | None = None
        self._detalles_en = 0.0
        self.listChanged.connect(self._olvidar_detalles)

        # El reindexado automático sólo vigila el proyecto que se está
        # mirando ahora mismo — los otros dos que `Session` mantiene en
        # memoria se ponen al día solos en cuanto se vuelve a abrir uno.
        self._watch = QTimer(self)
        self._watch.setInterval(WATCH_INTERVAL_MS)
        self._watch.timeout.connect(self._watch_tick)
        self._watch.start()

    # ── propiedades ─────────────────────────────────────────────────────────
    def _get_names(self) -> list[str]:
        return [p.name for p in registry.all_projects()]

    names = Property("QVariantList", _get_names, notify=listChanged)

    def _get_details(self) -> list:
        """Recalculado como mucho cada `DETALLES_VIGENCIA_S` o al cambiar la lista. QML lo lee
        en muchos sitios (la raíz del proyecto, la terminal…) y cada lectura miraba en disco
        todos los proyectos (`stale`, `indexed_ok`): ~0,25 s al abrir CODE, medido."""
        ahora = time.monotonic()
        if self._detalles is None or ahora - self._detalles_en > DETALLES_VIGENCIA_S:
            self._detalles = [{
                "name": project.name,
                "root": project.root,
                "files": project.files,
                "lines": project.lines,
                "when": project.when,
                "languages": ", ".join(project.languages),
                "ok": project.indexed_ok,
                "stale": project.stale,
            } for project in registry.all_projects()]
            self._detalles_en = ahora
        return self._detalles

    @Slot()
    def _olvidar_detalles(self) -> None:
        self._detalles = None

    details = Property("QVariantList", _get_details, notify=listChanged)

    def _get_current(self) -> str:
        return self._session.name

    current = Property(str, _get_current, notify=opened)

    def _get_busy(self) -> bool:
        return self._busy

    busy = Property(bool, _get_busy, notify=busyChanged)

    def _get_status(self) -> str:
        return self._status

    status = Property(str, _get_status, notify=statusChanged)

    @Slot(str)
    def _set_status(self, text: str) -> None:
        self._status = text
        self.statusChanged.emit()

    # ── acciones ────────────────────────────────────────────────────────────
    @Slot(str, result=bool)
    def open(self, name: str) -> bool:
        if not name or name == self._session.name:
            return False
        if not self._session.open(name):
            self._set_status(f"«{name}» no tiene índice. Reindexa el proyecto.")
            return False
        self.opened.emit(name)
        return True

    @Slot(str, result="QVariantMap")
    def projectForPath(self, path: str) -> dict:
        """{name, rel} del proyecto que contiene la ruta; si ninguno, {folder}
        con la carpeta a indexar (la del archivo, si es un archivo)."""
        ruta = _local_path(path) or Path(path)
        hallado = registry.project_for_path(ruta)
        if hallado is not None:
            return {"name": hallado[0].name, "rel": hallado[1], "folder": hallado[0].root}
        carpeta = ruta if ruta.is_dir() else ruta.parent
        return {"name": "", "rel": "", "folder": str(carpeta)}

    @Slot(str)
    def add(self, folder: str) -> None:
        path = _local_path(folder)
        if path is None or not path.is_dir():
            self._set_status("Esa carpeta no existe.")
            return
        self._start(path, None)

    @Slot()
    def reindex(self) -> None:
        project = registry.get(self._session.name)
        if project is None:
            return
        # El proyecto se queda ABIERTO mientras se indexa, y se suelta al
        # final, justo antes de volver a abrirlo.  Soltarlo aquí dejaba la
        # ventana sin proyecto durante los segundos que dura el trabajo: el
        # informe pasaba a decir «ningún proyecto abierto» y la vista se
        # vaciaba, que es exactamente lo que uno no quiere ver después de
        # pulsar «reindexar» sobre el proyecto que está mirando.
        self._start(project.root_path, project.name)

    @Slot(str, str)
    def movido(self, viejo: str, nuevo: str) -> None:
        """Otro proceso renombró o reubicó un proyecto: se suelta lo que había
        abierto con los datos viejos y, si era el activo, se abre de nuevo."""
        era_actual = viejo == self._session.name
        self._session.drop(viejo)
        self._session.drop(nuevo)
        self.listChanged.emit()
        if era_actual and nuevo:
            self.open(nuevo)

    @Slot()
    def recargar(self) -> None:
        """Otro proceso cambió la biblioteca (el launcher añadió un proyecto): la lista, de nuevo."""
        self.listChanged.emit()

    @Slot(str)
    def forget(self, name: str) -> None:
        if not name:
            return
        was_current = name == self._session.name
        registry.forget(name)
        self._session.drop(name)
        self.listChanged.emit()
        if was_current:
            remaining = registry.all_projects()
            if remaining:
                self.open(remaining[0].name)
            else:
                self._set_status("No queda ningún proyecto indexado.")

    def _start(self, root: Path, name: str | None, *, silent: bool = False,
               comprobar: bool = True) -> None:
        if self._busy:
            return
        self._busy = True
        self._silent = silent
        self.busyChanged.emit()
        if not silent:
            self._set_status(f"Indexando {root} …")

        thread = QThread()
        worker = _IndexWorker(root, name, check_first=silent and comprobar)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        if not silent:
            worker.progress.connect(self._set_status)
        worker.finished.connect(self._done)
        worker.failed.connect(self._error)
        worker.unchanged.connect(self._nothing_changed)
        worker.finished.connect(thread.quit)
        worker.failed.connect(thread.quit)
        worker.unchanged.connect(thread.quit)
        thread.finished.connect(self._cleanup)
        self._thread, self._worker = thread, worker
        thread.start()

    @Slot(str)
    def pedir_reindexado(self, nombre: str = "") -> None:
        """Tras crear, renombrar o mover: el índice (del activo o de `nombre`) se pone al día ya."""
        project = registry.get(nombre or self._session.name)
        if project is None:
            return
        if self._busy:
            self._otra_vuelta = True
            return
        # Sin preguntar antes: renombrar o mover no cambia ni la cuenta ni las fechas que mira el vigilante.
        self._start(project.root_path, project.name, silent=True, comprobar=False)

    @Slot()
    def _watch_tick(self) -> None:
        """Cada `WATCH_INTERVAL_MS`: ¿el proyecto abierto ha cambiado solo?

        No mira nada él mismo — sólo decide si vale la pena preguntar, y la
        pregunta (`deep_stale`, un recorrido del árbol) se hace en el hilo
        del worker, igual que el indexado. Si ya hay algo corriendo —un
        reindexado a mano, u otra vuelta de este mismo timer que aún no ha
        terminado—, esta vuelta no hace nada: la siguiente lo intentará.
        """
        if self._busy or not self._session.name:
            return
        project = registry.get(self._session.name)
        if project is None or not project.indexed_ok:
            return
        self._start(project.root_path, project.name, silent=True)

    @Slot(str, object)
    def _done(self, name: str, report: BuildReport) -> None:
        self.listChanged.emit()
        stages = " · ".join(f"{k} {v:.1f} s" for k, v in report.seconds.items())
        summary = (f"{name}: {report.files} archivos, "
                   f"{report.lines:,} líneas, {report.total_edges} dependencias "
                   f"en {report.total_seconds:.1f} s   ({stages})"
                   ).replace(",", ".")
        if self._silent:
            # Sólo se toca la sesión si el proyecto reindexado sigue siendo
            # el que se está mirando: si mientras tanto se cambió de
            # proyecto, esto no debe interrumpir nada ahí — sólo se suelta
            # la conexión vieja para que, al volver, se lea de la base
            # nueva y no de una que apunta a los datos de antes.
            still_current = name == self._session.name
            self._session.drop(name)
            if still_current:
                self._session.open(name)
                self.silentlyReindexed.emit(name, summary)
            return
        self._set_status(summary)
        self.indexed.emit(name, summary)
        # Se vuelve a abrir aunque ya estuviera abierto: el índice es otro
        # archivo y el que había en memoria apunta a los datos de antes.
        self._session.drop(name)
        if self._session.open(name):
            self.opened.emit(name)

    @Slot()
    def _nothing_changed(self) -> None:
        pass          # el árbol seguía igual: nada que anunciar

    @Slot(str)
    def _error(self, message: str) -> None:
        if self._silent:
            return    # un fallo del vigilante no interrumpe con un error
        self._set_status(f"No se ha podido indexar — {message}")

    @Slot()
    def _cleanup(self) -> None:
        self._busy = False
        self._silent = False
        self.busyChanged.emit()
        self._thread = None
        self._worker = None
        if self._otra_vuelta:
            self._otra_vuelta = False
            QTimer.singleShot(0, self.pedir_reindexado)


# ── el grafo ────────────────────────────────────────────────────────────────
class GraphBridge(QObject):
    """Qué se dibuja y qué está señalado."""

    sceneChanged = Signal()
    selectionChanged = Signal(str)
    anchorChanged = Signal(str)
    modeChanged = Signal()
    historyChanged = Signal()
    statusChanged = Signal()
    construyendoChanged = Signal()
    #: La entrada, la profundidad o el recorrido del diagrama de flujo cambiaron (panel de la derecha).
    flujoChanged = Signal()
    #: Entradas y recorrido leídos en su hilo: (lo que se pidió, lo leído).
    _flujoLeido = Signal(object, object)
    #: Una escena hecha en otro hilo: (escena, generación, conservar encuadre).
    _escenaLista = Signal(object, int, bool)
    #: La historia, de su hilo: el progreso («3 de 10 · a1b2c3d4 …») y el resultado (fotos o error).
    _historiaProgreso = Signal(str)
    _historiaLista = Signal(str, object)

    def __init__(self, session: Session):
        super().__init__()
        self._session = session
        self._item = None                 # el GraphItem, puesto desde QML
        self._mode = "rama"
        self._by_role = True
        self._only_backward = False
        #: Sin pruebas, ejemplos ni documentación (`ProjectView.enfocada`).
        self._enfoque = False
        #: La carpeta abierta en la rama por módulos: None = recién abierto (se saltan los envoltorios),
        #: "" = la raíz pedida a mano.
        self._rama_raiz: str | None = None
        #: La rama por módulos sólo si se pide: por defecto, el proyecto entero (se recuerda).
        self._por_modulos = _load_analisis_prefs().get("porModulos") == "1"
        self._role_focus = ""
        self._hops = 1
        self._selected = ""
        self._anchor = ""
        self._hovered = ""
        self._history: list[str] = []
        self._position = -1
        self._navigating = False
        self._cache: dict[tuple, object] = {}
        self._pendiente = ""
        #: Cada petición de dibujo sube la generación: una escena que llega tarde de otro hilo se descarta.
        self._generacion = 0
        self._construyendo = False
        #: Cambia con el proyecto: el precalentamiento del anterior se para solo.
        self._proyecto_gen = 0
        # Lo que llega de un hilo de fondo se atiende en el de la ventana, siempre en cola: con una
        # conexión directa `set_scene` corría en el hilo, el fundido no arrancaba y la escena
        # anterior se quedaba encima (Estructura en negro, Flujo enseñando la Estructura).
        self._escenaLista.connect(self._al_estar_lista, Qt.QueuedConnection)
        #: La historia por proyecto (raíz → fotos, o el texto de por qué no hay), y la que se calcula.
        self._fotos: dict[str, object] = {}
        self._historia_en_marcha: set[str] = set()
        self._historia_callada: set[str] = set()           # calculándose de fondo, sin velo
        self._fotos_parcial: dict[str, list] = {}
        self._historia_texto = ""
        self._historiaProgreso.connect(self._al_progresar_historia, Qt.QueuedConnection)
        self._historiaLista.connect(self._al_estar_la_historia, Qt.QueuedConnection)
        #: El diagrama de flujo: la entrada pedida ("" = la primera que haya) y cuántas llamadas se siguen.
        #: Los recorridos se guardan por (índice, entrada, profundidad): el panel y el dibujo leen el mismo.
        self._flujo_entrada = ""
        self._flujo_profundidad = FLUJO_PROFUNDIDAD[2]
        self._flujos: dict[tuple, object] = {}
        self._entradas_de: dict[int, list] = {}
        self._flujo_en_marcha: set[tuple] = set()
        self._flujo_cerrojo = threading.Lock()
        self._flujoLeido.connect(self._al_leer_flujo, Qt.QueuedConnection)
        #: Las escenas que algún hilo está maquetando ahora mismo (clave → aviso de que acabó).
        self._maquetas: dict[tuple, threading.Event] = {}
        self._maqueta_cerrojo = threading.Lock()
        self._calentador = Calentador()
        self._medida_calentada: tuple | None = None   # la medida con la que se calentó lo último

    # ── enganche con el lienzo ──────────────────────────────────────────────
    @Slot(QObject)
    def attach(self, item) -> None:
        self._item = item
        item.viewportSettled.connect(self._on_viewport)
        self.rebuild()

    @Slot()
    def _on_viewport(self) -> None:
        """El lienzo cambió de tamaño: las vistas a medida se rehacen si su medida cambió."""
        if self._mode in RESPONSIVE and self._item is not None:
            scene = self._item.scene
            if scene is None or getattr(scene, "_medida", None) != self._medida():
                self.rebuild(keep_view=False)
        # Las demás vistas eran de la medida vieja: se vuelven a calentar para que el cambio siga siendo instantáneo.
        if self._item is not None and self._session.view is not None and self._medida() != self._medida_calentada:
            self._precalentar()

    def _medida(self) -> tuple[int, int] | None:
        """El hueco útil del lienzo redondeado a 24 px, para no rehacer por cada píxel."""
        size = self._item.usable_size() if self._item is not None else None
        if size is None:
            return None
        return (int(size[0] // 24) * 24, int(size[1] // 24) * 24)

    def reset(self) -> None:
        self._cache.clear()
        self._proyecto_gen += 1                     # el precalentamiento del proyecto anterior se para
        self.__dict__["_calentar"] = True
        self._rama_raiz = None
        self.__dict__.pop("_vacias_de", None)
        # La vista se queda (Estructura sigue en Estructura); la entrada del flujo era del proyecto anterior.
        self._flujo_entrada = ""
        self._flujos.clear()
        self._entradas_de.clear()
        self._selected = self._anchor = self._hovered = ""
        self._history.clear()
        self._position = -1
        # keep_view=False a propósito: esto sólo lo llama un cambio de
        # PROYECTO, no de vista dentro del mismo. Conservar el encuadre
        # del proyecto anterior en uno nuevo —con su propio tamaño, a
        # veces muy distinto— dejaba la cámara mirando un rincón vacío o
        # metida dentro del centro, según cuál fuera más grande.
        self.rebuild(keep_view=False)
        self.modeChanged.emit()               # `accesorios` es de cada proyecto
        self.selectionChanged.emit("")
        self.anchorChanged.emit("")
        self.historyChanged.emit()
        self.flujoChanged.emit()

    def refresh_after_reindex(self) -> None:
        """Como `reset()`, pero para cuando el índice se ha renovado SOLO,
        debajo de los pies de quien está mirando —no para un cambio de
        proyecto—.  `reset()` empieza de cero a propósito; esto hace lo
        contrario a propósito: conserva selección, ancla, modo y encuadre,
        y sólo suelta lo que ya no existe en el árbol nuevo.
        """
        view = self._session.view
        if view is None or self._item is None:
            return
        self._cache.clear()
        self._flujos.clear()
        self._entradas_de.clear()
        self.__dict__.pop("_vacias_de", None)
        self._proyecto_gen += 1
        self.__dict__["_calentar"] = True
        # Un paso del flujo («archivo::símbolo») sigue elegido mientras su archivo exista.
        if self._selected and self._selected.split("::", 1)[0] not in view.by_path:
            self._selected = ""
            self.selectionChanged.emit("")
        if self._anchor and self._anchor not in view.by_path:
            self._anchor = ""
            self.anchorChanged.emit("")
        self.rebuild(keep_view=True)
        self.modeChanged.emit()
        self.statusChanged.emit()
        self.flujoChanged.emit()
        # El archivo recién creado, renombrado o movido desde aquí queda elegido en su ruta nueva.
        pendiente, self._pendiente = self._pendiente, ""
        if pendiente and pendiente in view.by_path:
            self.select(pendiente)

    def pedir_seleccion(self, path: str) -> None:
        """Elegir `path` en cuanto el índice nuevo lo tenga (tras tocar un archivo desde ANÁLISIS)."""
        self._pendiente = path

    # ── propiedades ─────────────────────────────────────────────────────────
    def _get_mode(self) -> str:
        return self._mode

    mode = Property(str, _get_mode, notify=modeChanged)

    def _get_by_role(self) -> bool:
        return self._by_role

    byRole = Property(bool, _get_by_role, notify=modeChanged)

    def _get_only_backward(self) -> bool:
        return self._only_backward

    onlyBackward = Property(bool, _get_only_backward, notify=modeChanged)

    def _get_enfoque(self) -> bool:
        return self._enfoque

    enfoque = Property(bool, _get_enfoque, notify=modeChanged)

    def _get_accesorios(self) -> int:
        """Cuántos archivos quita el enfoque (0 = no hay nada que quitar: el mando no sale)."""
        view = self._session.view
        return len(view.accesorios) if view is not None and view.enfocada is not None else 0

    accesorios = Property(int, _get_accesorios, notify=modeChanged)

    def _get_hops(self) -> int:
        return self._hops

    hops = Property(int, _get_hops, notify=modeChanged)

    def _get_selected(self) -> str:
        return self._selected

    selected = Property(str, _get_selected, notify=selectionChanged)

    def _get_anchor(self) -> str:
        return self._anchor

    anchor = Property(str, _get_anchor, notify=anchorChanged)

    def _get_can_back(self) -> bool:
        return self._position > 0

    canGoBack = Property(bool, _get_can_back, notify=historyChanged)

    def _get_can_forward(self) -> bool:
        return self._position < len(self._history) - 1

    canGoForward = Property(bool, _get_can_forward, notify=historyChanged)

    def _get_history_label(self) -> str:
        if self._position < 0:
            return ""
        return f"{self._position + 1} / {len(self._history)}"

    historyLabel = Property(str, _get_history_label, notify=historyChanged)

    def _get_status(self) -> str:
        return self._status_text()

    status = Property(str, _get_status, notify=statusChanged)

    # ── mandos ──────────────────────────────────────────────────────────────
    @Slot(str)
    def setMode(self, mode: str) -> None:
        if mode == self._mode:
            return
        self._mode = mode
        self.modeChanged.emit()
        # Un paso del flujo («archivo::símbolo») no existe en las demás vistas: queda elegido su archivo.
        if mode != "flujo" and "::" in self._selected:
            self._selected = self._selected.split("::", 1)[0]
            self.selectionChanged.emit(self._selected)
        # Cambiar de vista SÍ recoloca el encuadre.  Conservarlo dejaba el
        # dibujo nuevo con el zoom del anterior, y como cada vista tiene un
        # tamaño distinto —el mapa es redondo, la de capas es una torre— el
        # resultado era un rincón del grafo en una esquina de la pantalla.
        self.rebuild(keep_view=False)

    @Slot(bool)
    def setByRole(self, value: bool) -> None:
        if value == self._by_role:
            return
        self._by_role = value
        self._cache.clear()
        self.modeChanged.emit()
        self.rebuild()

    @Slot(bool)
    def setOnlyBackward(self, value: bool) -> None:
        self._only_backward = value
        self._cache.pop(("capas", self._by_role, not value), None)
        self.modeChanged.emit()
        self.rebuild()

    def _get_rama_raiz(self) -> str:
        return self._rama_raiz or ""

    ramaRaiz = Property(str, _get_rama_raiz, notify=modeChanged)

    def _get_por_modulos(self) -> bool:
        return self._por_modulos

    porModulos = Property(bool, _get_por_modulos, notify=modeChanged)

    @Slot(bool)
    def setPorModulos(self, value: bool) -> None:
        """Rama por módulos (entrar carpeta a carpeta) o el proyecto entero de una vez."""
        if value == self._por_modulos:
            return
        self._por_modulos = value
        self._rama_raiz = None                       # al volver a módulos, se saltan los envoltorios
        _guardar_pref("porModulos", "1" if value else "0")
        self.modeChanged.emit()
        self.rebuild(keep_view=False)

    def _get_migas(self) -> list:
        """Las migas de la rama por módulos: [{nombre, ruta}], del proyecto a la carpeta abierta ([] si no hay)."""
        escena = self._item.scene if self._item is not None else None
        if self._mode != "rama" or escena is None or not hasattr(escena, "_raiz"):
            return []
        # QML la lee varias veces por cambio: se calcula una vez por (vista, carpeta abierta).
        clave = (id(self._session.view), self._session.name, self._rama_raiz)
        memo = self.__dict__.get("_migas_memo")
        if memo is not None and memo[0] == clave:
            return memo[1]
        rutas = [f.path for f in self._session.view.files] if self._session.view is not None else []
        migas = [{"nombre": self._session.name, "ruta": "", "archivos": len(rutas)}]
        partes = [p for p in (self._rama_raiz or "").split("/") if p]
        for i, parte in enumerate(partes):
            ruta = "/".join(partes[:i + 1])
            migas.append({"nombre": "archivos sueltos" if parte == "*" else parte, "ruta": ruta,
                          "archivos": sum(1 for r in rutas if r.startswith(ruta + "/"))})
        self._migas_memo = (clave, migas)
        return migas

    ramaMigas = Property("QVariantList", _get_migas, notify=modeChanged)

    def _get_resumen(self) -> str:
        escena = self._item.scene if self._item is not None else None
        return getattr(escena, "_resumen", "") if self._mode == "rama" else ""

    ramaResumen = Property(str, _get_resumen, notify=modeChanged)

    def _get_hay_deducidas(self) -> bool:
        """Si el dibujo lleva alguna flecha a trazos: sólo entonces la leyenda la explica."""
        escena = self._item.scene if self._item is not None else None
        if escena is None:
            return False
        if not hasattr(escena, "_hay_deducidas"):
            escena._hay_deducidas = any(link.probable for link in escena.links)
        return escena._hay_deducidas

    hayDeducidas = Property(bool, _get_hay_deducidas, notify=sceneChanged)

    @Slot(str)
    def abrirCarpeta(self, ruta: str) -> None:
        """Entra en esa carpeta de la rama por módulos ("" = la raíz del proyecto)."""
        ruta = ruta.strip("/")
        if ruta == self._rama_raiz:
            return
        self._rama_raiz = ruta
        self.modeChanged.emit()
        self.rebuild(keep_view=False)

    @Slot()
    def subirNivel(self) -> None:
        """De la carpeta abierta a la que la contiene (alejando la cámara antes de cambiar)."""
        if not self._rama_raiz:
            return
        padre = self._rama_raiz.rsplit("/", 1)[0] if "/" in self._rama_raiz else ""
        if self._item is not None:
            self._item.alejar()
        QTimer.singleShot(ENTRAR_MS, lambda: self.abrirCarpeta(padre))

    def _entrar(self, path: str) -> None:
        """Doble clic en un módulo: la cámara se acerca a él y, a medio camino, se entra."""
        if self._item is not None:
            self._item.acercar_a(path)
        QTimer.singleShot(ENTRAR_MS, lambda: self.abrirCarpeta(carpeta_de(path)))

    @Slot(bool)
    def setEnfoque(self, value: bool) -> None:
        if value == self._enfoque:
            return
        self._enfoque = value
        if not self._rama_raiz:
            self._rama_raiz = None                   # en la raíz: se vuelven a saltar los envoltorios
        self.modeChanged.emit()
        self.rebuild(keep_view=False)
        self.statusChanged.emit()
        self.flujoChanged.emit()                     # sin pruebas, algunas entradas desaparecen

    @Slot(int)
    def setHops(self, value: int) -> None:
        value = max(1, min(4, value))
        if value == self._hops:
            return
        self._hops = value
        self.modeChanged.emit()
        self.rebuild()

    # ── el diagrama de flujo ────────────────────────────────────────────────
    def _vista_flujo(self) -> ProjectView | None:
        """El mismo índice que dibuja el lienzo: con el enfoque puesto, el que no lleva pruebas."""
        view = self._session.view
        if view is not None and self._enfoque and view.enfocada is not None:
            return view.enfocada
        return view

    def _entradas(self, view: ProjectView | None) -> list:
        """Los puntos de entrada ya leídos de este índice ([] mientras se leen: ver `_pedir_flujo`)."""
        return self._entradas_de.get(id(view), []) if view is not None else []

    def _ids_entrada(self, entradas: list) -> str:
        """De una lista de entradas, la que se dibuja: la pedida si está; si no, la primera que haya."""
        ids = [str(getattr(p, "id", "")) for p in entradas]
        if self._flujo_entrada in ids:
            return self._flujo_entrada
        return ids[0] if ids else ""

    def _entrada_de(self, view: ProjectView | None) -> str:
        return self._ids_entrada(self._entradas(view))

    def _flujo_actual(self):
        """El recorrido de la entrada y profundidad de ahora, si ya está leído (None si no)."""
        view = self._vista_flujo()
        if view is None:
            return None
        return self._flujos.get((id(view), self._entrada_de(view), self._flujo_profundidad))

    def _pedir_flujo(self, callado: bool = False) -> None:
        """Lee entradas y recorrido en otro hilo: la primera vez el núcleo lee todo el código (varios
        segundos en un proyecto grande) y la ventana no puede quedarse congelada mientras tanto.
        Un solo hilo a la vez (`_flujo_cerrojo`): dos lecturas del mismo índice no se pisan.

        La lectura en frío va a un proceso aparte (`flujo_aparte`): el hilo sólo carga la caché.
        `callado`: precalentar desde otra vista, sin aviso y sólo si la caché ya vale."""
        view = self._vista_flujo()
        if view is None or not hasattr(view, "flujo") or not hasattr(view, "entradas"):
            return
        vid, profundidad = id(view), self._flujo_profundidad
        leidas = vid in self._entradas_de
        entrada = self._entrada_de(view) if leidas else None
        if leidas and (not entrada or (vid, entrada, profundidad) in self._flujos):
            return
        clave = (vid, entrada, profundidad)
        if clave in self._flujo_en_marcha:
            return
        self._flujo_en_marcha.add(clave)
        if not callado:
            self._set_construyendo(True)
            self.flujoChanged.emit()
        enfocada = view is not self._session.view

        def trabajo() -> None:
            from ..core.analysis import flujo_aparte

            entradas, elegida, flujo = [], entrada, None
            with self._flujo_cerrojo, cediendo():
                if callado and "grafo_flujo" not in view.__dict__ and not flujo_aparte.al_dia(view):
                    self._flujoLeido.emit(clave, None)       # sin caché: se leerá cuando se pida
                    return
                try:
                    flujo_aparte.preparar(view, enfocada)
                    entradas = list(view.entradas or [])
                    if elegida is None:
                        elegida = self._ids_entrada(entradas)
                    flujo = view.flujo(elegida, profundidad) if elegida else None
                except Exception:  # noqa: BLE001 — un fallo del núcleo se dice en el panel, no tumba nada
                    import traceback
                    traceback.print_exc()
            self._flujoLeido.emit(clave, (view, entradas, elegida, profundidad, flujo))

        threading.Thread(target=trabajo, name="flujo", daemon=True).start()

    @Slot(object, object)
    def _al_leer_flujo(self, clave, datos) -> None:
        self._flujo_en_marcha.discard(clave)
        if datos is None:                            # precalentar callado sin caché: nada que guardar
            if self._mode == "flujo":
                self._pedir_flujo()                  # se entró en el Flujo mientras: ahora sí, en serio
            return
        view, entradas, entrada, profundidad, flujo = datos
        self._entradas_de[id(view)] = entradas
        if entrada:
            self._flujos[(id(view), entrada, profundidad)] = flujo
        if not self._flujo_en_marcha:
            self._set_construyendo(False)
        if view is not self._vista_flujo():
            return                                   # llegó tarde: ya es otro proyecto (queda guardado)
        self.flujoChanged.emit()
        if self._mode == "flujo":
            self.rebuild(keep_view=False)            # y si se pidió otra cosa mientras, se lee ahora
        elif flujo is not None:
            self._calentar_flujo()

    def _get_flujo_cargando(self) -> bool:
        return bool(self._flujo_en_marcha)

    flujoCargando = Property(bool, _get_flujo_cargando, notify=flujoChanged)

    def _get_flujo_recortado(self) -> bool:
        """Si el núcleo cortó el recorrido por tamaño (`Flujo.recortado`)."""
        return bool(getattr(self._flujo_actual(), "recortado", False))

    flujoRecortado = Property(bool, _get_flujo_recortado, notify=flujoChanged)

    def _pasos_en_orden(self, flujo) -> list:
        """Los pasos en el orden del recorrido (`Flujo.orden`); los que no salgan en él, detrás."""
        if flujo is None:
            return []
        pasos = getattr(flujo, "pasos", None) or []
        por_id = dict(pasos) if isinstance(pasos, dict) else {str(getattr(p, "id", "")): p for p in pasos}
        vistos, salida = set(), []
        for cosa in list(getattr(flujo, "orden", None) or []) + list(por_id):
            pid = cosa if isinstance(cosa, str) else str(getattr(cosa, "id", ""))
            paso = por_id.get(pid, None if isinstance(cosa, str) else cosa)
            if paso is not None and pid not in vistos:
                vistos.add(pid)
                salida.append(paso)
        return salida

    def _get_flujo_disponible(self) -> bool:
        """Si este índice sabe recorrer el programa (el núcleo da `entradas` y `flujo`)."""
        view = self._vista_flujo()
        return view is not None and hasattr(view, "flujo") and hasattr(view, "entradas")

    flujoDisponible = Property(bool, _get_flujo_disponible, notify=flujoChanged)

    def _get_flujo_entradas(self) -> list:
        return [{"id": str(getattr(p, "id", "")), "archivo": str(getattr(p, "archivo", "")),
                 "simbolo": str(getattr(p, "simbolo", "")), "linea": int(getattr(p, "linea", 0) or 0),
                 "etiqueta": f"{getattr(p, 'simbolo', '')}  ·  {getattr(p, 'archivo', '')}"}
                for p in self._entradas(self._vista_flujo())]

    flujoEntradas = Property("QVariantList", _get_flujo_entradas, notify=flujoChanged)

    def _get_flujo_entrada(self) -> str:
        return self._entrada_de(self._vista_flujo())

    flujoEntrada = Property(str, _get_flujo_entrada, notify=flujoChanged)

    def _get_flujo_profundidad(self) -> int:
        return self._flujo_profundidad

    flujoProfundidad = Property(int, _get_flujo_profundidad, notify=flujoChanged)
    flujoProfundidadMin = Property(int, lambda self: FLUJO_PROFUNDIDAD[0], constant=True)
    flujoProfundidadMax = Property(int, lambda self: FLUJO_PROFUNDIDAD[1], constant=True)

    def _get_flujo_pasos(self) -> list:
        return [_paso_qml(p) for p in self._pasos_en_orden(self._flujo_actual())]

    flujoPasos = Property("QVariantList", _get_flujo_pasos, notify=flujoChanged)

    def _get_flujo_archivos(self) -> list:
        """Los archivos que toca el recorrido, en el orden en que aparecen, con cuántos pasos tiene cada uno."""
        flujo = self._flujo_actual()
        cuenta: dict[str, int] = {}
        primera: dict[str, int] = {}
        for paso in self._pasos_en_orden(flujo):
            archivo = str(getattr(paso, "archivo", "") or "")
            if not archivo:
                continue
            cuenta[archivo] = cuenta.get(archivo, 0) + 1
            primera.setdefault(archivo, int(getattr(paso, "linea", 0) or 0))
        # Los que el núcleo da como del recorrido sin ningún paso propio (`Flujo.archivos`), detrás.
        for archivo in getattr(flujo, "archivos", None) or ():
            if archivo and archivo not in cuenta:
                cuenta[archivo], primera[archivo] = 0, 0
        return [{"archivo": a, "pasos": n, "linea": primera[a]} for a, n in cuenta.items()]

    flujoArchivos = Property("QVariantList", _get_flujo_archivos, notify=flujoChanged)

    def _get_flujo_sin_confirmar(self) -> list:
        """Lo que el diagrama no dibuja: las sin resolver y las no demostradas, sin las de fuera."""
        from ..render.flujo import pendientes

        flujo = self._flujo_actual()
        return [_sin_confirmar_qml(c) for c in pendientes(flujo)] if flujo else []

    flujoSinConfirmar = Property("QVariantList", _get_flujo_sin_confirmar, notify=flujoChanged)

    def _get_flujo_externas(self) -> list:
        flujo = self._flujo_actual()
        return _librerias_qml(flujo) if flujo else []

    #: [{libreria, llamadas, archivo, linea}]: lo de fuera, resumido (no son pasos del dibujo).
    flujoExternas = Property("QVariantList", _get_flujo_externas, notify=flujoChanged)

    @Slot(str)
    def setFlujoEntrada(self, entrada: str) -> None:
        if entrada == self._entrada_de(self._vista_flujo()):
            return
        self._flujo_entrada = entrada
        self.flujoChanged.emit()
        if self._mode == "flujo":
            self.rebuild(keep_view=False)

    @Slot(int)
    def setFlujoProfundidad(self, value: int) -> None:
        value = max(FLUJO_PROFUNDIDAD[0], min(FLUJO_PROFUNDIDAD[1], value))
        if value == self._flujo_profundidad:
            return
        self._flujo_profundidad = value
        self.flujoChanged.emit()
        if self._mode == "flujo":
            self.rebuild(keep_view=False)

    @Slot(str, result="QVariantMap")
    def ubicarNodo(self, path: str) -> dict:
        """Dónde abrir un nodo en CODE: {path, line}. Un paso («archivo::símbolo») se separa y va a su línea."""
        if "::" not in path:
            return {"path": path, "line": 0}
        archivo, simbolo = path.split("::", 1)
        candidatos = self._pasos_en_orden(self._flujo_actual()) + self._entradas(self._vista_flujo())
        for paso in candidatos:
            if str(getattr(paso, "id", "")) == path:
                return {"path": str(getattr(paso, "archivo", "") or archivo),
                        "line": int(getattr(paso, "linea", 0) or 0)}
        for paso in candidatos:
            if getattr(paso, "archivo", "") == archivo and getattr(paso, "simbolo", "") == simbolo:
                return {"path": archivo, "line": int(getattr(paso, "linea", 0) or 0)}
        # Una llamada sin confirmar del dibujo es «archivo::?literal@línea»: la línea va en el nombre.
        linea = simbolo.rsplit("@", 1)[-1] if simbolo.startswith("?") and "@" in simbolo else ""
        return {"path": archivo, "line": int(linea) if linea.isdigit() else 0}

    # ── selección ───────────────────────────────────────────────────────────
    @Slot(str, result="QVariantMap")
    def barraInfo(self, path: str) -> dict:
        """La ficha de una barra de gráfica («barra::id»): título, resumen y sus archivos más grandes."""
        escena = self._item.scene if self._item is not None else None
        return dict(escena.grupos.get(path, {})) if escena is not None else {}

    @Slot(str)
    def select(self, path: str) -> None:
        if path == self._selected or path.startswith(BARRA_PREFIJO):
            return
        self._selected = path
        if path and not self._navigating:
            self._push(path)
        if self._item is not None:
            self._item.select(self._en_escena(path))
        if self._mode == "vecindario":
            self.rebuild(keep_view=False)
        self.selectionChanged.emit(path)
        self.statusChanged.emit()

    @Slot(str)
    def activate(self, path: str) -> None:
        """Doble clic: centrar el grafo en ese archivo; en un módulo, entrar en él."""
        if self._mode == "rama" and es_modulo(path):
            self._entrar(path)
            return
        self.select(path)
        if self._item is not None:
            self._item.centre_on(path)

    @Slot()
    def clearSelection(self) -> None:
        self._selected = ""
        if self._item is not None:
            self._item.select("")
        if self._mode == "vecindario":
            self.rebuild()
        self.selectionChanged.emit("")
        self.statusChanged.emit()

    @Slot(str)
    def hover(self, path: str) -> None:
        self._hovered = path
        self.statusChanged.emit()

    @Slot()
    def toggleAnchor(self) -> None:
        """Fija las conexiones del archivo elegido para poder soltar el ratón.

        Sin esto, mirar las dependencias de un archivo y a la vez leer su ficha
        es imposible: en cuanto el ratón sale del nodo se apaga todo.
        """
        target = self._selected
        self._anchor = "" if self._anchor == target else target
        if self._item is not None:
            self._item.set_anchor(self._anchor)
        self.anchorChanged.emit(self._anchor)
        self.statusChanged.emit()

    # ── historial ───────────────────────────────────────────────────────────
    def _push(self, path: str) -> None:
        if self._position < len(self._history) - 1:
            del self._history[self._position + 1:]
        if not self._history or self._history[-1] != path:
            self._history.append(path)
            if len(self._history) > 40:
                self._history.pop(0)
        self._position = len(self._history) - 1
        self.historyChanged.emit()

    @Slot()
    def back(self) -> None:
        if self._position <= 0:
            return
        self._position -= 1
        self._go(self._history[self._position])

    @Slot()
    def forward(self) -> None:
        if self._position >= len(self._history) - 1:
            return
        self._position += 1
        self._go(self._history[self._position])

    def _go(self, path: str) -> None:
        self._navigating = True
        self.select(path)
        self._navigating = False
        self.historyChanged.emit()
        if self._item is not None:
            self._item.centre_on(path)

    # ── dibujar ─────────────────────────────────────────────────────────────
    @Slot()
    def _get_construyendo(self) -> bool:
        return self._construyendo

    construyendo = Property(bool, _get_construyendo, notify=construyendoChanged)

    def _estado(self, *, exportar: bool = False, modo: str | None = None) -> dict:
        """Lo que decide la escena, copiado: así se puede maquetar en otro hilo sin leer esto a medias."""
        modo = modo or self._mode
        medida = (None if exportar or (modo not in RESPONSIVE and modo not in ("vecindario", "flujo"))
                  else self._medida())
        return {"modo": modo, "por_papel": self._by_role, "solo_atras": self._only_backward,
                "enfoque": self._enfoque, "elegido": self._selected, "saltos": self._hops,
                "raiz": self._rama_raiz, "modulos": self._por_modulos, "medida": medida,
                "entrada": self._entrada_de(self._vista_flujo()) if modo == "flujo" else "",
                "profundidad": self._flujo_profundidad}

    def rebuild(self, keep_view: bool = True) -> None:
        view = self._session.view
        if view is None or self._item is None:
            return
        if self._mode == "flujo":
            self._pedir_flujo()                      # mientras se lee, la escena es un aviso
        estado = self._estado()
        self._generacion += 1
        if self._en_hilo(view, estado):
            # Escena grande por hacer: se maqueta en otro hilo y la ventana sigue viva.
            generacion = self._generacion
            self._set_construyendo(True)

            def trabajo() -> None:
                try:
                    with cediendo():
                        escena = self._scene_for(view, estado=estado)
                except Exception:  # noqa: BLE001 — un fallo de maquetación no tumba la ventana
                    import traceback
                    traceback.print_exc()
                    escena = None
                self._escenaLista.emit(escena, generacion, keep_view)

            threading.Thread(target=trabajo, name="escena", daemon=True).start()
            return
        self._poner(self._scene_for(view, estado=estado), keep_view)
        if self.__dict__.pop("_calentar", False):
            self._precalentar()                      # proyecto pequeño: también se calienta lo pesado

    def _en_hilo(self, view: ProjectView, estado: dict) -> bool:
        """Si la escena pedida se maqueta en otro hilo: no está hecha y es de un proyecto grande o de
        una vista pesada. El Flujo aún sin leer es un aviso al instante: ése no."""
        if self._clave(view, estado) in self._cache:
            return False
        if estado["modo"] == "flujo":
            vista = view.enfocada if estado["enfoque"] and view.enfocada is not None else view
            if (id(vista), estado["entrada"], estado["profundidad"]) not in self._flujos:
                return len(view.files) >= ASINCRONO_DESDE
        return len(view.files) >= ASINCRONO_DESDE or estado["modo"] in VISTAS_PESADAS

    @Slot(object, int, bool)
    def _al_estar_lista(self, escena, generacion: int, keep_view: bool) -> None:
        if generacion != self._generacion:
            return                                  # llegó tarde: ya se pidió otra (queda en la caché)
        self._set_construyendo(False)
        if escena is None and self._item is not None:
            # Un fallo al maquetar no deja la vista anterior bajo la pestaña nueva: se dice.
            escena = self._aviso_flujo(self._session.view, None, "No se pudo dibujar esta vista "
                                                                 "(el detalle está en la consola).")
            escena.mode = self._mode
        if escena is not None and self._item is not None:
            self._poner(escena, keep_view)
        if self.__dict__.pop("_calentar", False):
            self._precalentar()

    def _poner(self, escena, keep_view: bool) -> None:
        # La rama por módulos dice a qué carpeta llegó (al abrir se saltan los envoltorios).
        modo = getattr(escena, "mode", self._mode)
        if modo != self._mode and modo in _MODOS_DE_ESCENA and not self.__dict__.get("_rehaciendo"):
            # Llegó la escena de otra pestaña: no se enseña bajo ésta, se rehace la que toca.
            self._rehaciendo = True
            try:
                self.rebuild(keep_view=False)
            finally:
                self._rehaciendo = False
            return
        raiz = getattr(escena, "_raiz", None)
        if self._mode == "rama" and raiz is not None and raiz != self._rama_raiz:
            self._rama_raiz = raiz
        self._item.set_scene(escena, keep_view=keep_view and self._mode != "vecindario")
        self._item.select(self._en_escena(self._selected))
        self._item.set_anchor(self._anchor)
        self.sceneChanged.emit()
        if self._mode == "rama":
            self.modeChanged.emit()                  # las migas

    def _en_escena(self, path: str) -> str:
        """Lo que se enciende al elegir `path`: él mismo o, en la rama por módulos, el módulo que lo contiene."""
        escena = self._item.scene if self._item is not None else None
        if not path or escena is None or escena.node(path) is not None or not getattr(escena, "_modulos", False):
            return path
        carpeta = path.rsplit("/", 1)[0]
        mejor = ""
        for nodo in escena.nodes:
            p = nodo.path
            dentro = ((p.endswith("*/") and carpeta == p[:-3]) or (p.endswith("/") and path.startswith(p))
                      or (p.startswith("fuera:") and path.startswith(p[len("fuera:"):] + "/")))
            if dentro and len(p) > len(mejor):
                mejor = p
        return mejor or path

    def _set_construyendo(self, valor: bool) -> None:
        if valor != self._construyendo:
            self._construyendo = valor
            self.construyendoChanged.emit()

    def _precalentar(self) -> None:
        """Las demás vistas se maquetan de fondo (`ui.calentador`), las vecinas primero: cambiar de
        vista pasa a ser mostrar una escena ya hecha. El Flujo se lee callado si su caché ya vale y se
        maqueta al llegar. Se para si cambia el proyecto o la medida del lienzo."""
        view = self._session.view
        if view is None:
            return
        propia = self._proyecto_gen
        medida = self._medida_calentada = self._medida()
        modos = orden([m["id"] for m in MODES], self._mode)
        estados = [self._estado(modo=m) for m in modos if m not in NO_CALENTAR]
        if self._mode != "flujo" and self._get_flujo_disponible():
            self._pedir_flujo(callado=True)
        self._calentador.calentar(
            estados, lambda estado: self._maquetar_y_pintar(view, estado),
            lambda: propia == self._proyecto_gen and medida == self._medida())
        if self._mode != "historia" and str(view.root) not in self._fotos:
            self._pedir_historia(view, callado=True)

    def _maquetar_y_pintar(self, view: ProjectView, estado: dict):
        """Una vista del precalentado: su escena y, ya hecha, su fondo con el encuadre que tendrá."""
        escena = self._scene_for(view, estado=estado)
        item = self._item
        if item is not None and escena is not None and estado["medida"] in (None, self._medida_calentada):
            item.fondo_previo(escena)
        return escena

    def _calentar_flujo(self) -> None:
        """El recorrido acaba de llegar sin estar en el Flujo: su escena se maqueta ya, de fondo."""
        view = self._session.view
        if view is None:
            return
        estado = self._estado(modo="flujo")
        propia = self._proyecto_gen

        def trabajo() -> None:
            if propia != self._proyecto_gen:
                return
            try:
                with cediendo():
                    self._scene_for(view, estado=estado)
            except Exception:  # noqa: BLE001
                pass

        threading.Thread(target=trabajo, name="calentar-flujo", daemon=True).start()

    def _clave(self, view: ProjectView, estado: dict) -> tuple:
        vista = view.enfocada if estado["enfoque"] and view.enfocada is not None else view
        extra = ((estado["raiz"], estado["modulos"]) if estado["modo"] == "rama"
                 else (estado["entrada"], estado["profundidad"]) if estado["modo"] == "flujo" else "")
        return (estado["modo"], estado["por_papel"], estado["solo_atras"], vista.name, estado["medida"],
                estado["enfoque"], extra)

    def _scene_for(self, view: ProjectView, *, exportar: bool = False, estado: dict | None = None):
        """La escena de la vista pedida, reutilizando la anterior si vale (el vecindario no se guarda).

        Las vistas a medida se maquetan al hueco del lienzo; al exportar, a su tamaño grande de siempre."""
        estado = estado or self._estado(exportar=exportar)
        modo, medida = estado["modo"], estado["medida"]
        clave = self._clave(view, estado)
        if estado["enfoque"] and view.enfocada is not None:
            view = view.enfocada
        scheme = ColorScheme(view, estado["por_papel"])
        if modo == "vecindario":
            scene = neighbourhood(view, scheme, estado["elegido"], estado["saltos"], size=medida)
            scene._medida = medida
            return marcar_reglas(marcar_probables(scene, view), view)
        if modo == "historia":
            # No se guarda en la caché: mientras se calcula es un aviso, y dibujarla cuesta nada.
            scene = self._historia(view, medida)
            scene._medida = medida
            return scene
        if modo == "flujo" and (id(view), estado["entrada"], estado["profundidad"]) not in self._flujos:
            # Aún sin leer (o sin entradas): un aviso que no se guarda; al llegar el recorrido se rehace.
            scene = self._aviso_flujo(view, medida)
            scene._medida = medida
            return scene

        cached = self._cache.get(clave)
        if cached is not None:
            return cached
        # Si otro hilo ya la está maquetando (el precalentado), se espera a la suya en vez de repetirla.
        propia = None
        with self._maqueta_cerrojo:
            en_marcha = self._maquetas.get(clave)
            if en_marcha is None:
                propia = self._maquetas[clave] = threading.Event()
        if en_marcha is not None:
            en_marcha.wait(MAQUETA_ESPERA_S)
            cached = self._cache.get(clave)
            if cached is not None:
                return cached
        try:
            # `capas` lleva su interruptor; un modo desconocido cae en la rama antes que en blanco.
            if modo == "flujo":
                scene = self._diagrama_flujo(view, scheme, medida, estado["entrada"], estado["profundidad"])
            elif modo == "capas":
                scene = layers(view, scheme, estado["solo_atras"], size=medida)
            elif modo == "rama":
                scene = self._rama(view, scheme, estado["raiz"], estado["modulos"])
            elif modo == "estructura" and modo not in LAYOUTS:
                scene = self._estructura(view, scheme, medida)
            elif modo in RESPONSIVE:
                scene = LAYOUTS[modo](view, scheme, size=medida)
            else:
                scene = LAYOUTS.get(modo, concept_map)(view, scheme)
            # El flujo trae su propia prueba por flecha: no se le marcan dependencias deducidas encima.
            if modo != "flujo":
                marcar_reglas(marcar_probables(scene, view), view)
            scene._medida = medida
            scene.bounds()                    # medido aquí (quizá en el hilo de fondo) y no al encajar
            if medida is not None:
                # Una sola medida viva por vista: arrastrar el divisor no llena la caché.
                for viejo in [k for k in list(self._cache) if k[0] == modo and k[4] not in (None, medida)]:
                    self._cache.pop(viejo, None)
            scene.cajas_enlaces()             # también de fondo: el primer fotograma no las mide
            self._cache[clave] = scene
        finally:
            if propia is not None:
                with self._maqueta_cerrojo:
                    self._maquetas.pop(clave, None)
                propia.set()
        return scene

    def _diagrama_flujo(self, view: ProjectView, scheme: ColorScheme, medida, entrada: str, profundidad: int):
        """El recorrido real desde `entrada` (`render.flujo`), con el que ya se leyó en su hilo."""
        flujo = self._flujos.get((id(view), entrada, profundidad))
        if flujo is None:
            return self._aviso_flujo(view, medida, "No se pudo sacar el recorrido desde esta entrada "
                                                   "(el detalle está en la consola).")
        try:
            from ..render.flujo import diagrama_flujo
            return diagrama_flujo(view, scheme, medida, entrada, profundidad, flujo=flujo)
        except Exception:  # noqa: BLE001 — un fallo de dibujo no tumba la ventana
            import traceback
            traceback.print_exc()
            return self._aviso_flujo(view, medida, "No se pudo dibujar este recorrido "
                                                   "(el detalle está en la consola).")

    def _aviso_flujo(self, view: ProjectView, medida, texto: str = ""):
        """El lienzo del flujo cuando no hay recorrido que dibujar: por qué, dicho en el sitio del dibujo."""
        if not texto:
            if not hasattr(view, "flujo") or not hasattr(view, "entradas"):
                texto = "El diagrama de flujo no está disponible para este proyecto."
            elif self._flujo_en_marcha:
                texto = "Leyendo el código para seguir el recorrido… La primera vez tarda unos segundos."
            elif id(view) in self._entradas_de and not self._entradas_de[id(view)]:
                texto = "No se ha encontrado ningún punto de entrada: no hay desde dónde empezar a recorrer."
            else:
                texto = "Preparando el recorrido…"
        try:
            from ..render.flujo import _aviso
            from ..render.scene import Scene
            return _aviso(Scene(mode="flujo"), texto)
        except Exception:  # noqa: BLE001
            return evolucion([], view.name, size=medida, aviso=texto)

    def _estructura(self, view: ProjectView, scheme: ColorScheme, medida):
        """El árbol del proyecto (`render.estructura`), por si su dibujo no está en `LAYOUTS`."""
        try:
            from ..render.estructura import estructura
            return estructura(view, scheme, size=medida)
        except Exception:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            return evolucion([], view.name, size=medida,
                             aviso="No se pudo dibujar la estructura (el detalle está en la consola).")

    # ── la historia ─────────────────────────────────────────────────────────
    def _historia(self, view: ProjectView, medida):
        """La gráfica si ya está; si no, un aviso con el progreso y el cálculo en marcha de fondo."""
        clave = str(view.root)
        fotos = self._fotos.get(clave)
        if isinstance(fotos, list):
            return evolucion(fotos, view.name, size=medida,
                             aviso="" if len(fotos) > 1 else "Hace falta más de un commit para ver una tendencia.")
        if isinstance(fotos, str):                           # el error, dicho una vez
            return evolucion([], view.name, size=medida, aviso=fotos)
        self._pedir_historia(view)
        aviso = self._historia_texto or "Leyendo el historial de git…"
        return evolucion(self._fotos_parcial.get(clave, []), view.name, size=medida, aviso=aviso)

    def _pedir_historia(self, view: ProjectView, callado: bool = False) -> None:
        """Calcula la historia de fondo. `callado`: al abrir el proyecto, sin velo, para que llegue hecha."""
        clave = str(view.root)
        if clave in self._historia_en_marcha:
            if not callado and clave in self._historia_callada:    # ya la pide la vista: ahora sí, velo
                self._historia_callada.discard(clave)
                self._set_construyendo(True)
            return
        self._historia_en_marcha.add(clave)
        if callado:
            self._historia_callada.add(clave)
        else:
            self._set_construyendo(True)
        raiz = Path(view.root)

        def parcial(fotos: list) -> None:
            self._fotos_parcial[clave] = fotos

        def trabajo() -> None:
            from .. import __version__
            from ..core import tiempo
            from ..core.store import registry
            try:
                with cediendo():
                    fotos = tiempo.historia(raiz, HISTORIA_COMMITS,
                                            registry.HOME / "tiempo" / registry.slug(raiz), __version__,
                                            log=self._historiaProgreso.emit, parcial=parcial)
            except tiempo.ErrorDeGit:
                fotos = "Este proyecto no tiene historial de git: no hay commits que comparar."
            except Exception:  # noqa: BLE001 — un commit ilegible no tumba la ventana
                import traceback
                traceback.print_exc()
                fotos = "No se pudo reconstruir la historia (el detalle está en la consola)."
            self._historiaLista.emit(clave, fotos)

        threading.Thread(target=trabajo, name="historia", daemon=True).start()

    @Slot(str)
    def _al_progresar_historia(self, texto: str) -> None:
        self._historia_texto = texto
        # Un mensaje por commit: rehacer la escena en cada uno la dejaba sin aire. Dos por segundo bastan.
        ahora = time.monotonic()
        if self._mode == "historia" and ahora - self.__dict__.get("_historia_pintada", 0.0) >= 0.5:
            self._historia_pintada = ahora
            self.rebuild(keep_view=False)

    @Slot(str, object)
    def _al_estar_la_historia(self, clave: str, fotos) -> None:
        self._historia_en_marcha.discard(clave)
        callada = clave in self._historia_callada
        self._historia_callada.discard(clave)
        self._fotos_parcial.pop(clave, None)
        self._fotos[clave] = fotos
        self._historia_texto = ""
        if not callada:
            self._set_construyendo(False)
        if self._mode == "historia":
            self.rebuild(keep_view=False)

    def _rama(self, view: ProjectView, scheme: ColorScheme, raiz: str | None, por_modulos: bool):
        """La rama de siempre (todos los archivos); por módulos sólo si se pide."""
        def clasica(vista: ProjectView):
            if vista is view:
                return concept_map(view, scheme, vacias=self._vacias(view))
            return concept_map(vista, ColorScheme(vista, scheme.by_role))
        return rama_de(view, scheme, raiz, clasica, por_modulos)

    def _vacias(self, view: ProjectView) -> list[str]:
        """Las carpetas vacías del proyecto: en la rama salen como bloques donde soltar archivos.

        Guardadas hasta el próximo reindexado (crear una carpeta desde aquí también reindexa):
        recorrer el disco costaba 1,1 s en Django en cada rama rehecha, en el hilo de la ventana."""
        from ..core.scan.walker import SKIP_DIRS

        guardadas = self.__dict__.get("_vacias_de")
        if guardadas is not None and guardadas[0] == str(view.root):
            return guardadas[1]
        try:
            vacias = archivos.carpetas_vacias(view.root, SKIP_DIRS)
        except OSError:
            vacias = []
        self.__dict__["_vacias_de"] = (str(view.root), vacias)
        return vacias

    def _export_scene(self):
        """Lo que se copia o se guarda: las vistas a medida, a su tamaño grande con el mismo énfasis."""
        scene = self._item.scene if self._item is not None else None
        view = self._session.view
        if scene is None or view is None or self._mode not in RESPONSIVE:
            return scene
        grande = self._scene_for(view, exportar=True)
        # En Flujo y Estructura se copia para leerlo: sin el foco que apaga las demás tarjetas.
        grande.spotlight(None if self._mode in ("flujo", "estructura")
                         else self._anchor or self._selected or None)
        return grande

    # ── la barra de estado ──────────────────────────────────────────────────
    def _status_text(self) -> str:
        view = self._session.view
        if view is None:
            return "Sin proyecto abierto."
        # Con el enfoque, las cifras son las del dibujo (sin pruebas ni ejemplos), y se dice.
        enfocada = self._enfoque and view.enfocada is not None
        path = self._hovered or self._selected
        if enfocada and (not path or path in view.enfocada.by_path):
            view = view.enfocada
        if not path:
            summary = view.overview
            entry = view.entry
            ciclos = "sin ciclos" if not summary.cycles else (
                "1 ciclo" if summary.cycles == 1 else f"{summary.cycles} ciclos")
            deducidas = len(view.graph.probables)
            rotas = getattr(self._item.scene if self._item is not None else None, "_reglas_rotas", 0)
            return (f"{reports.num(summary.files)} archivos · {reports.num(view.graph.edge_count)} "
                    f"dependencias"
                    + (f" ({reports.num(deducidas)} deducidas)" if deducidas else "")
                    + (f" · {rotas} {'rompe' if rotas == 1 else 'rompen'} chimera.reglas" if rotas else "")
                    + f" · {ciclos} · arranque en {entry.name if entry else '—'}"
                    + (" · sin pruebas ni ejemplos" if enfocada else ""))
        if "::" in path:
            sitio = self.ubicarNodo(path)
            linea = f":{sitio['line']}" if sitio["line"] else ""
            nombre = path.split("::", 1)[1]
            if nombre.startswith("?"):                # «?literal@línea»: una llamada que no se pudo demostrar
                nombre = "sin confirmar: " + nombre[1:].rsplit("@", 1)[0]
            return f"{nombre}   ·   {sitio['path']}{linea}   ·   doble clic para abrirlo en CODE"
        row = view.by_path.get(path)
        if row is None:
            if es_modulo(path):
                carpeta = carpeta_de(path)
                dentro = sum(1 for f in view.files if f.path.startswith(carpeta + "/"))
                que = "fuera de aquí" if path.startswith("fuera:") else "módulo"
                return f"{carpeta}   ·   {que}   ·   {reports.num(dentro)} archivos   ·   doble clic para entrar"
            return ""
        deducidas = _deducidas(view.graph, path)
        pieces = [row.name, row.role.value, row.layer,
                  f"usado por {len(view.graph.used_by(path))}",
                  f"depende de {len(view.graph.depends_on(path))}",
                  f"{row.lines} líneas"]
        if deducidas:
            pieces.insert(5, f"{deducidas} deducida{'s' if deducidas > 1 else ''}")
        if self._anchor:
            pieces.append(f"anclado: {self._anchor.rsplit('/', 1)[-1]}")
        if self._history:
            pieces.append(self._get_history_label())
        return "   ·   ".join(pieces)

    # ── exportar ────────────────────────────────────────────────────────────
    #: Tras copiar una vista entera que no se lee, volver a copiar en estos segundos da lo que se ve.
    COPIA_OTRA_VEZ_S = 12.0

    @Slot(result=str)
    def copyImage(self) -> str:
        """La vista entera al portapapeles; si así no se lee, el aviso ofrece copiar sólo lo que se ve
        y pulsar otra vez enseguida lo hace. Devuelve el texto del aviso o "" si no se pudo."""
        anterior = self.__dict__.pop("_copia_ilegible", None)
        if anterior is not None and time.monotonic() - anterior[0] < self.COPIA_OTRA_VEZ_S \
                and self._item is not None and anterior[1] is self._item.scene:
            return self.copiarImagen("visible")
        return self.copiarImagen("entera")

    @Slot(str, result=str)
    def copiarImagen(self, parte: str) -> str:
        """«entera»: la vista completa; «visible»: sólo lo que se ve en el lienzo. Va como PNG nítido,
        recortado a lo dibujado y con márgenes limpios, y además como SVG si no es enorme."""
        if parte == "visible":
            scene = self._item.scene if self._item is not None else None
            if scene is None or self._item.width() < 1:
                return ""
            x0, y0 = self._item.to_scene(0.0, 0.0)
            x1, y1 = self._item.to_scene(self._item.width(), self._item.height())
            rect = (x0, y0, x1, y1)
        else:
            scene, rect = self._export_scene(), None
        if scene is None:
            return ""
        copia = imagen_para_pegar(scene, rect)
        if copia.imagen.isNull():
            return ""
        datos = QMimeData()
        datos.setImageData(copia.imagen)
        svg = svg_para_pegar(scene, copia.rect, titulo=f"{self._session.name} · {self._mode}")
        if svg:
            datos.setData("image/svg+xml", svg)
        QGuiApplication.clipboard().setMimeData(datos)
        medida = f"{copia.imagen.width()} × {copia.imagen.height()} px"
        if parte == "visible":
            return f"lo que se ve · {medida}" + ("" if copia.legible else " · acerca el zoom para leerlo mejor")
        if copia.legible:
            return medida
        if self._item is not None:
            self._copia_ilegible = (time.monotonic(), self._item.scene)
        para_ia = (" · para una IA, guárdalo en «Hojas para una IA»"
                   if self._mode in ("flujo", "estructura") else "")
        return (f"{medida} · entera se lee pequeña: copia otra vez (Ctrl+Shift+C) "
                f"para llevarte sólo lo que se ve{para_ia}")

    @Slot(str, result=str)
    def savePng(self, folder: str) -> str:
        return self.exportar("png", folder)

    @Slot(str, str, result=str)
    def exportar(self, formato: str, folder: str) -> str:
        """La vista entera a `folder` en PNG, SVG o PDF («ia»: en hojas legibles); devuelve la ruta
        escrita o ""."""
        if formato == "ia":
            return self._exportar_hojas(folder)
        scene = self._export_scene()
        if scene is None or formato not in ("png", *FORMATOS_VECTOR):
            return ""
        target = _local_path(folder)
        if target is None:
            return ""
        if target.is_dir():
            target = target / f"{self._session.name}_{self._mode}.{formato}"
        if formato == "png":
            # Como la copia: recortada a lo dibujado y con márgenes limpios, pero con el tope de un archivo.
            image = imagen_para_pegar(scene, escala=MAX_SCALE, budget=PIXEL_BUDGET, max_side=PNG_MAX_SIDE).imagen
            return str(target) if image.save(str(target)) else ""
        titulo = f"{self._session.name} · {self._mode}"
        hecho = render_to_vector(scene, target, formato, titulo=titulo, rect=rect_dibujado(scene))
        return str(target) if hecho else ""

    def _exportar_hojas(self, folder: str) -> str:
        """El Diagrama de flujo o la Estructura en hojas PNG que una IA lee sin reducirlas
        (`render.hojas`), en su propia carpeta dentro de `folder`; devuelve «carpeta · n hojas» o ""."""
        from ..core.analysis.hierarchy import build_tree
        from ..render.hojas import hojas_estructura, hojas_flujo

        destino = _local_path(folder)
        view = self._vista_flujo()
        if destino is None or not destino.is_dir() or view is None:
            return ""
        if self._mode == "flujo":
            flujo = self._flujo_actual()
            hojas = hojas_flujo(flujo, self._session.name, self._flujo_profundidad) if flujo else []
        elif self._mode == "estructura":
            raiz = getattr(view, "tree", None) or build_tree(view.files)
            hojas = hojas_estructura(raiz, view.by_path, self._session.name)
        else:
            return ""
        if not hojas:
            return ""
        carpeta = destino / f"{self._session.name}_{self._mode}_para_IA"
        carpeta.mkdir(exist_ok=True)
        # Una tanda anterior más larga no deja hojas sueltas que ya no son de este dibujo.
        for vieja in carpeta.glob("hoja_*.png"):
            vieja.unlink()
        for n, imagen in enumerate(hojas, start=1):
            if not imagen.save(str(carpeta / f"hoja_{n:02d}.png")):
                return ""
        return f"{carpeta} · {len(hojas)} hoja{'s' if len(hojas) != 1 else ''}"

    @Slot(result=bool)
    def copiarRecorrido(self) -> bool:
        """El Diagrama de flujo como texto (pasos, llamadas y librerías de fuera), sin lo pendiente."""
        flujo = self._flujo_actual()
        if flujo is None or not getattr(flujo, "pasos", None):
            return False
        QGuiApplication.clipboard().setText(as_text(reports.recorrido_report(flujo, self._session.name)))
        return True


# ── los informes ────────────────────────────────────────────────────────────
class ReportsBridge(QObject):
    """El panel de texto: qué informe se enseña y en qué formato."""

    textChanged = Signal()
    tabChanged = Signal()

    #: Los informes se maquetan a un ancho fijo de caracteres.  Se redondea a
    #: saltos para que arrastrar el separador no rehaga el informe entero en
    #: cada píxel: entre 72 y 80 columnas la tabla se ve igual.
    COLUMN_STEP = 8
    MIN_COLUMNS = 56
    MAX_COLUMNS = 132

    def __init__(self, session: Session, graph: GraphBridge):
        super().__init__()
        self._session = session
        self._graph = graph
        self._tab = "resumen"
        self._columns = 96
        self._cache: dict[tuple[str, str, int], str] = {}
        self._cache_html: dict[tuple[str, str], str] = {}
        #: Ancho del panel en puntos, en saltos de 8: fichas de cifras y celdas del cuaderno se miden con él.
        self._ancho = 0
        #: «cuaderno» (como un .ipynb) o «documento»; se recuerda entre sesiones.
        formato = str(_load_analisis_prefs().get("informe", "cuaderno"))
        self._formato = formato if formato in FORMATOS else "cuaderno"
        #: Los colores con que se pinta el HTML: los de la ventana, preset incluido.
        self._tema: dict | None = None
        graph.selectionChanged.connect(self._invalidate_file_tabs)
        session.changed.connect(self._invalidate_all)

    def _get_tab(self) -> str:
        return self._tab

    tab = Property(str, _get_tab, notify=tabChanged)

    def _get_text(self) -> str:
        return self._render(self._tab)

    text = Property(str, _get_text, notify=textChanged)

    def _get_html(self) -> str:
        return self._render_html(self._tab)

    #: El mismo informe como documento: tablas de verdad y avisos por peso. Copiar sigue dando `text`.
    html = Property(str, _get_html, notify=textChanged)

    def set_tema(self, tema: dict) -> None:
        self._tema = dict(tema)
        self._cache_html.clear()
        self.textChanged.emit()

    @Slot(str)
    def setTab(self, tab: str) -> None:
        if tab == self._tab:
            return
        self._tab = tab
        self.tabChanged.emit()
        self.textChanged.emit()

    formatoChanged = Signal()

    def _get_formato(self) -> str:
        return self._formato

    formato = Property(str, _get_formato, notify=formatoChanged)

    @Slot(str)
    def setFormato(self, formato: str) -> None:
        if formato not in FORMATOS or formato == self._formato:
            return
        self._formato = formato
        _guardar_pref("informe", formato)
        self._cache_html.clear()
        self.formatoChanged.emit()
        self.textChanged.emit()

    def _comando(self, tab: str, path: str) -> str:
        """`!ch <informe> [archivo] -p <proyecto>`, lo que se escribiría en una celda de Jupyter."""
        nombre = COMANDOS_CH.get(tab)
        if tab == "crear":
            row = self._session.view.by_path.get(path) if self._session.view else None
            nombre = f"crear {_arg(row.layer)} {row.ext}" + (" qobject" if row.q_object else "") if row else None
        if not nombre:
            return ""
        archivo = f" {_arg(path)}" if tab in NEEDS_FILE and tab != "crear" and path else ""
        return f"!ch {nombre}{archivo} -p {_arg(self._session.name)}"

    @Slot(str, result=str)
    def saveNotebook(self, folder: str) -> str:
        """El informe abierto como cuaderno .ipynb en esa carpeta; devuelve la ruta ("" si no se pudo)."""
        view, path, tab = self._session.view, self._graph.selected, self._tab
        carpeta = _local_path(folder)
        if view is None or carpeta is None or (tab in NEEDS_FILE and not path):
            return ""
        archivo = Path(path).stem if tab in NEEDS_FILE and path else ""
        destino = carpeta / nombre_archivo(self._session.name, tab, archivo)
        cuaderno = como_ipynb(self._build(view, tab, path), self._comando(tab, path), self._session.name, tab)
        try:
            destino.write_text(texto_ipynb(cuaderno), encoding="utf-8")
        except OSError:
            return ""
        return str(destino)

    @Slot(float)
    def setAncho(self, ancho: float) -> None:
        paso = int(ancho // 8) * 8
        if paso != self._ancho:
            self._ancho = paso
            self._cache_html.clear()
            self.textChanged.emit()

    @Slot(int)
    def setColumns(self, columns: int) -> None:
        """Cuántos caracteres caben de ancho en el panel.

        El informe se maqueta al ancho que hay, no a uno fijo: una tabla más
        ancha que el panel obliga a desplazarse en horizontal para leer una fila,
        que es la manera más segura de que nadie la lea.
        """
        columns = max(self.MIN_COLUMNS,
                      min(self.MAX_COLUMNS,
                          round(columns / self.COLUMN_STEP) * self.COLUMN_STEP))
        if columns == self._columns:
            return
        self._columns = columns
        self._cache.clear()
        self.textChanged.emit()

    @Slot(str)
    def _invalidate_file_tabs(self, _path: str) -> None:
        for cache in (self._cache, self._cache_html):
            for key in list(cache):
                if key[0] in NEEDS_FILE:
                    del cache[key]
        self.textChanged.emit()

    @Slot()
    def _invalidate_all(self) -> None:
        self._cache.clear()
        self._cache_html.clear()
        self.textChanged.emit()

    def _render(self, tab: str) -> str:
        view = self._session.view
        if view is None:
            return "Ningún proyecto abierto.\n\nAñade uno con el botón de arriba."
        path = self._graph.selected
        if tab in NEEDS_FILE and not path:
            return _placeholder(tab)
        key = (tab, path if tab in NEEDS_FILE else "", self._columns)
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        text = as_text(self._build(view, tab, path), width=self._columns)
        self._cache[key] = text
        return text

    def _render_html(self, tab: str) -> str:
        tema = self._tema or para_qml(THEME.as_dict())
        view = self._session.view
        if view is None:
            return _vacio_html(tema, "Ningún proyecto abierto", "Añade uno con «Añadir proyecto», arriba.")
        path = self._graph.selected
        if tab in NEEDS_FILE and not path:
            etiqueta = {t["id"]: t["label"] for t in TABS}.get(tab, tab)
            return _vacio_html(tema, etiqueta, "Elige un archivo en la lista o en el mapa para ver este informe.")
        key = (tab, path if tab in NEEDS_FILE else "")
        cached = self._cache_html.get(key)
        if cached is None:
            documento = self._build(view, tab, path)
            pintor = (CuadernoRenderer(tema, self._ancho, self._comando(tab, path)) if self._formato == "cuaderno"
                      else HtmlRenderer(tema, self._ancho))
            cached = self._cache_html[key] = pintor.render(documento)
        return cached

    def _build(self, view: ProjectView, tab: str, path: str):
        if tab == "resumen":
            return reports.overview_report(view)
        if tab == "pila":
            return reports.stack_report(view)
        if tab == "archivo":
            return reports.file_report(view, path)
        if tab == "dentro":
            return reports.inside_report(view, path)
        if tab == "impacto":
            return reports.impact_report(view, path)
        if tab == "flujo":
            return reports.flow_report(view, path)
        if tab == "borrar":
            return reports.delete_report(view, path)
        if tab == "crear":
            row = view.by_path.get(path)
            if row is None:
                return reports.overview_report(view)
            return reports.new_report(view, row.layer, row.ext, row.q_object)
        if tab == "convenciones":
            return reports.conventions_report(view)
        if tab == "riesgo":
            return reports.risk_report(view)
        if tab == "ciclos":
            return reports.cycles_report(view)
        if tab == "capas":
            return reports.layers_report(view)
        if tab == "estructura":
            return reports.structure_report(view)
        return reports.readme(view)

    # ── acciones ────────────────────────────────────────────────────────────
    @Slot(result=bool)
    def copy(self) -> bool:
        QGuiApplication.clipboard().setText(self._render(self._tab))
        return True

    @Slot(result=bool)
    def copyFlow(self) -> bool:
        view = self._session.view
        path = self._graph.selected
        if view is None:
            return False
        if not path and view.entry is not None:
            path = view.entry.path
        if not path:
            return False
        # En el Diagrama de flujo, «copiar el flujo» es su recorrido (sólo lo demostrado).
        if self._graph.mode == "flujo" and self._graph.copiarRecorrido():
            return True
        QGuiApplication.clipboard().setText(
            as_text(reports.flow_report(view, path)))
        return True

    @Slot(str, result=str)
    def saveReadme(self, folder: str) -> str:
        view = self._session.view
        if view is None:
            return ""
        target = _local_path(folder)
        if target is None:
            return ""
        if target.is_dir():
            target = target / "MAPA.md"
        markdown = as_markdown(reports.readme(view))
        with open(target, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(markdown)
        return str(target)


# ── el aspecto del editor, personalizable y guardado ────────────────────────
#: Colores, familia de letra y zoom —todo lo que cambia cómo SE VE el
#: editor, en un solo archivo—. Mismos valores por defecto que ya traía
#: `CodeHighlighter` de fábrica: si el archivo de preferencias no existe
#: todavía, lo que se ve es justo lo que ya se veía antes de que esto
#: existiera, nada cambia solo.
_EDITOR_THEME_FILE = registry.HOME / "editor_theme.json"
#: Los colores de fábrica de antes (ámbar, azul chillón…): si lo guardado es
#: esto, no lo eligió nadie, así que pasa al resaltado nuevo (`SINTAXIS_CODE`).
_SINTAXIS_ANTERIOR: dict[str, str] = {
    "conditional": "#E8B339", "keyword": "#4C9AFF", "comment": "#4ADE9B", "string": "#F2A63B",
    "number": "#EF5350", "function": "#B388FF", "decorator": "#E04A9B",
}

_EDITOR_PREFS_DEFAULTS: dict[str, str] = {
    **SINTAXIS_CODE,
    "fontFamily": "Cascadia Mono",
    "fontScale": "1.0",
    #: Como el resto de este diccionario, se guarda como texto —"true"/
    #: "false"—, nunca como booleano de verdad: `_save_editor_prefs` fuerza
    #: `str(v)` a todo lo que llega. QML lo compara contra la cadena "true"
    #: en vez de fiarse de su verdad JS: la cadena "false" también es
    #: verdadera para JavaScript.
    "autosave": "false",
    #: Cargar el perfil de PowerShell en las terminales nuevas.
    "terminalProfile": "true",
    #: «usado en N archivos» junto a cada declaración del editor.
    "usos": "true",
}


def _load_editor_prefs() -> dict[str, str]:
    prefs = dict(_EDITOR_PREFS_DEFAULTS)
    if _EDITOR_THEME_FILE.exists():
        try:
            saved = json.loads(_EDITOR_THEME_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saved = {}
        if isinstance(saved, dict):
            prefs.update({k: v for k, v in saved.items() if k in prefs
                          and str(v).upper() != _SINTAXIS_ANTERIOR.get(k, "").upper()})
    return prefs


def _save_editor_prefs(prefs: dict[str, str]) -> None:
    # Al lado y renombrado: igual que `registry._save`, para que un fallo a
    # mitad de escritura no deje el archivo de preferencias a medias.
    _EDITOR_THEME_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = _EDITOR_THEME_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(prefs, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, _EDITOR_THEME_FILE)


# ── qué eligió la última vez en la pestaña ANÁLISIS/CODE ────────────────────
#: Archivo aparte y no una clave más de `_EDITOR_THEME_FILE`: ese otro
#: archivo se sobrescribe ENTERO cada vez que se guarda —`setEditorPrefs`
#: asume que QML manda el diccionario completo, porque el panel de
#: personalización siempre lo hace así—, y esto se guarda desde un sitio
#: distinto (`CodeEditor.openStandalone`) que no tiene por qué conocer ni
#: repetir los siete colores del resaltado.
_LAUNCHER_PREFS_FILE = registry.HOME / "launcher_prefs.json"
#: Cuántas entradas guarda «Archivo → Abrir reciente».
_RECENT_MAX = 10


def _load_launcher_prefs() -> dict[str, str]:
    data = _leer_launcher_prefs()
    # Una vez: lo que falte en los recientes sale de las sesiones de CODE, que guardan su hora
    # (el 18/10 se perdió la lista). La marca va con el siguiente guardado; vaciar no lo resucita.
    if not data.get("recentCodeRehecho"):
        clave = lambda r: (r.get("kind"), os.path.normcase(r.get("value") or "").replace("\\", "/"))
        actuales = [r for r in data.get("recentCode") or [] if isinstance(r, dict)]
        vistos = {clave(r) for r in actuales}
        faltan = [r for r in sesion_code.recientes(_RECENT_MAX) if clave(r) not in vistos]
        if faltan:
            data["recentCode"] = (actuales + faltan)[:_RECENT_MAX]
        data["recentCodeRehecho"] = True
    return data


def _leer_launcher_prefs() -> dict:
    if not _LAUNCHER_PREFS_FILE.exists():
        return {}
    # Con reintentos: el launcher y CODE lo reescriben (`os.replace`) y leerlo a la
    # vez da «Acceso denegado» un instante. Tomarlo por vacío y guardar después
    # borraba los recientes y las preferencias (la misma trampa del registro).
    try:
        data = json.loads(registry._con_reintentos(lambda: _LAUNCHER_PREFS_FILE.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save_launcher_prefs(prefs: dict[str, str]) -> None:
    _LAUNCHER_PREFS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = _LAUNCHER_PREFS_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(prefs, indent=2, ensure_ascii=False), encoding="utf-8")
    registry._con_reintentos(lambda: os.replace(tmp, _LAUNCHER_PREFS_FILE))


# ── carpetas abiertas del árbol de CODE, por proyecto o carpeta ─────────────
_TREE_STATE_FILE = registry.HOME / "arbol_carpetas.json"
_TREE_STATE_MAX = 400


def _load_tree_state() -> dict:
    try:
        data = json.loads(registry._con_reintentos(lambda: _TREE_STATE_FILE.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save_json_atomico(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    registry._con_reintentos(lambda: os.replace(tmp, path))


# ── comandos rápidos de la terminal, los del usuario ─────────────────────────
#: Los de fábrica (`git status`, `git diff`...) viven escritos a mano en
#: `CodeEditor.qml` —son universales, no dependen de qué proyecto esté
#: abierto—. Los del USUARIO son distintos: puede querer uno concreto para
#: ESTE proyecto o para su forma de trabajar, así que se guardan aparte y
#: se suman a la lista, nunca la reemplazan.
_TERMINAL_COMMANDS_FILE = registry.HOME / "terminal_commands.json"


def _load_terminal_commands() -> list[dict[str, str]]:
    if not _TERMINAL_COMMANDS_FILE.exists():
        return []
    try:
        data = json.loads(_TERMINAL_COMMANDS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    out = []
    for item in data:
        if isinstance(item, dict) and item.get("label") and item.get("command"):
            out.append({"label": str(item["label"]), "command": str(item["command"])})
    return out


def _save_terminal_commands(commands: list[dict[str, str]]) -> None:
    _TERMINAL_COMMANDS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = _TERMINAL_COMMANDS_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(commands, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, _TERMINAL_COMMANDS_FILE)


# ── presets de color de la interfaz, guardados por el usuario ───────────────
#: Sólo los colores de «significado» de `Palette` son elegibles —`accent`,
#: `accent_alt`, `positive`, `info`, `danger`, `warning`, `muted`—. La
#: escala neutra (fondo, superficies, bordes, tinta) no es un campo de
#: preset: se queda negra/blanca siempre, pedido tal cual, «todo debe
#: estar en negro». `accent_soft` tampoco se pide: se deriva de `accent`
#: con transparencia (`with_alpha`, más abajo), así que ningún preset deja
#: el halo de un ámbar viejo detrás de un acento nuevo.
_PRESET_FIELDS = ("accent", "accent_alt", "positive", "info", "danger", "warning", "muted")
_THEME_PRESETS_FILE = registry.HOME / "theme_presets.json"
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
#: El de fábrica no vive en el archivo —no hay nada que borrar ni
#: sobrescribir por accidente—; es la fila cero, siempre disponible,
#: siempre la primera de la lista.
DEFAULT_PRESET_NAME = "Chimera (de fábrica)"


#: Preferencias pequeñas de la ventana de ANÁLISIS (p. ej. la ficha desplegada), en su propio archivo.
_ANALISIS_PREFS_FILE = registry.HOME / "analisis_prefs.json"


def _load_analisis_prefs() -> dict:
    try:
        data = json.loads(_ANALISIS_PREFS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _default_preset_colors() -> dict[str, str]:
    return {field: getattr(THEME.palette, field) for field in _PRESET_FIELDS}


#: Alto de las piezas por densidad. «cómoda» son las de siempre (CODE y el launcher no cambian).
DENSIDADES: dict[str, dict[str, int]] = {
    "comoda": {"control_h": 30, "pill_h": 26, "row_h": 26, "tab_h": 34, "bar_h": 48,
               "status_h": 26, "mode_h": 28, "panel_head": 34, "field_h": 32, "compacta": 0},
    "compacta": {"control_h": 26, "pill_h": 22, "row_h": 23, "tab_h": 30, "bar_h": 40,
                 "status_h": 22, "mode_h": 26, "panel_head": 30, "field_h": 28, "compacta": 1},
}
#: Tamaños de toda la interfaz de ANÁLISIS; se aplican al volver a abrirla.
ESCALAS = ("0.9", "1", "1.1", "1.25")


#: La escala con la que arrancó el proceso; la pone `app.run` antes de crear la aplicación.
ESCALA_ARRANQUE = ["1"]


def escala_guardada() -> str:
    """La escala elegida para ANÁLISIS ("1" si no hay otra válida)."""
    valor = str(_load_analisis_prefs().get("escala", "1"))
    return valor if valor in ESCALAS else "1"


def para_qml(tema: dict) -> dict:
    """El tema listo para QML: «Cascadia Mono, Consolas, …» se queda en la primera instalada.

    QML no reparte la lista como QFont: la toma como un nombre que no existe y cae a Arial."""
    datos = dict(tema)
    instaladas = set(QFontDatabase.families())
    for clave in ("ui", "mono"):
        lista = str(datos.get(clave, ""))
        elegida = next((f.strip() for f in lista.split(",") if f.strip() in instaladas), "")
        if not elegida:
            fija = QFontDatabase.FixedFont if clave == "mono" else QFontDatabase.GeneralFont
            elegida = QFontDatabase.systemFont(fija).family()
        datos[clave] = elegida
    for clave, valor in DENSIDADES["comoda"].items():
        datos.setdefault(clave, valor)
    return datos


def _load_theme_state() -> dict:
    empty = {"active": "", "presets": {}}
    if not _THEME_PRESETS_FILE.exists():
        return empty
    try:
        data = json.loads(_THEME_PRESETS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return empty
    if not isinstance(data, dict):
        return empty
    raw_presets = data.get("presets")
    presets: dict[str, dict[str, str]] = {}
    if isinstance(raw_presets, dict):
        for name, colors in raw_presets.items():
            if not isinstance(name, str) or not isinstance(colors, dict):
                continue
            clean = {f: colors[f] for f in _PRESET_FIELDS
                     if isinstance(colors.get(f), str) and _HEX.match(colors[f])}
            if len(clean) == len(_PRESET_FIELDS):
                presets[name] = clean
    active = data.get("active")
    return {"active": active if isinstance(active, str) and active in presets else "",
            "presets": presets}


def _save_theme_state(state: dict) -> None:
    _THEME_PRESETS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = _THEME_PRESETS_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, _THEME_PRESETS_FILE)


# ── la fachada que ve el QML ────────────────────────────────────────────────
class Bridge(QObject):
    """Un solo objeto expuesto a la ventana, con los tres puentes dentro."""

    def __init__(self):
        super().__init__()
        self.session = Session()
        self._projects = ProjectsBridge(self.session)
        self._graph = GraphBridge(self.session)
        self._reports = ReportsBridge(self.session, self._graph)
        self._files = FileListModel()
        #: El contexto de QML, para poder re-escribir la propiedad `theme`
        #: cuando se aplica un preset — ver `attach_context`/`_apply_theme_dict`.
        #: `None` hasta que `app.py` lo entrega, justo después de crear el
        #: motor y antes de cargar `Main.qml`.
        self._qml_context = None
        #: Densidad de la ventana: sólo ANÁLISIS la cambia; CODE se queda en «cómoda».
        self._densidad = "comoda"
        self._tema_crudo: dict | None = None
        #: Lo escaneado del disco para el panel ESQUEMA — ver
        #: `_scanned_symbols`.
        self._symbol_scans: dict[tuple, list] = {}
        #: Las rutas del árbol de CODE por carpeta ("" = el proyecto), para la paleta (Ctrl+P):
        #: se preparan al leer el árbol, no en cada tecla.
        self._paleta_archivos: dict[str, paleta_code.Archivos] = {}
        #: Lo de fuera (Explorador, git, otro programa) también se ve: el vigía avisa, el árbol se
        #: relee en un hilo y sólo se manda si cambió algo (`_firma_arbol`).
        self._vigia = Vigia(self)
        self._vigia.cambio.connect(self._releer_arbol)
        self._vigia.tocados.connect(lambda rutas: self.archivosTocados.emit([r.replace("\\", "/") for r in rutas]))
        self._arbolLeido.connect(self._al_leer_arbol, Qt.QueuedConnection)    # de su hilo, en cola
        self._clave_arbol = ""
        self._firma_arbol: dict[str, int] = {}
        self._releyendo = False
        self._otra_vez = False

        self._projects.opened.connect(self._on_opened)
        self._projects.silentlyReindexed.connect(self._on_silently_reindexed)
        self.session.changed.connect(self._reload_files)

    # ── acceso desde QML ────────────────────────────────────────────────────
    projects = Property(QObject, lambda self: self._projects, constant=True)
    graph = Property(QObject, lambda self: self._graph, constant=True)
    reportsPane = Property(QObject, lambda self: self._reports, constant=True)
    files = Property(QObject, lambda self: self._files, constant=True)
    theme = Property("QVariantMap", lambda self: para_qml(THEME.as_dict()), constant=True)
    modes = Property("QVariantList", lambda self: MODES, constant=True)
    tabs = Property("QVariantList", lambda self: TABS, constant=True)
    roles = Property("QVariantList", lambda self: role_options(), constant=True)
    defaultThemePresetName = Property(str, lambda self: DEFAULT_PRESET_NAME, constant=True)

    def _get_legend(self) -> list:
        view = self.session.view
        used = {row.role for row in view.files} if view else set(Role)
        return [{"label": role.value, "color": ROLE_COLORS[role]}
                for role in Role if role in used]

    legendChanged = Signal()
    legend = Property("QVariantList", _get_legend, notify=legendChanged)

    # ── arranque ────────────────────────────────────────────────────────────
    def solo_editor(self) -> None:
        """CODE: su árbol es `projectFiles`, no la lista de ANÁLISIS. Rellenarla al abrir
        un proyecto calculaba el grafo de dependencias entero con la ventana esperando.
        Tampoco en un hilo: compite por el GIL con la ventana y CODE entero va más lento."""
        self.session.changed.disconnect(self._reload_files)

    def set_auto_reindex(self, enabled: bool) -> None:
        """Encender o apagar la vigilancia del proyecto abierto (ver
        `ProjectsBridge._watch_tick`). CODE la apaga: la lleva ANÁLISIS."""
        if enabled:
            self._projects._watch.start()
        else:
            self._projects._watch.stop()

    def start(self, name: str | None = None) -> bool:
        project = registry.get(name) if name else registry.last()
        if project is None:
            return False
        return self._projects.open(project.name)

    @Slot(str)
    def _on_opened(self, _name: str) -> None:
        self._graph.reset()
        self.legendChanged.emit()

    @Slot(str, str)
    def _on_silently_reindexed(self, _name: str, _summary: str) -> None:
        # `session.changed` (disparado por `Session.open()` un poco antes)
        # ya recargó la lista de archivos — aquí sólo falta lo que
        # `_on_opened` no debe hacer en este caso: `refresh_after_reindex()`
        # en vez de `reset()`, para no tirar lo que se estaba mirando.
        self._graph.refresh_after_reindex()
        self.legendChanged.emit()

    @Slot()
    def _reload_files(self) -> None:
        view = self.session.view
        if view is None:
            self._files.load([], {})
            return
        self._files.load(view.files, view.graph.fan_in)

    # ── utilidades sueltas ──────────────────────────────────────────────────
    @Slot(str)
    def copyText(self, text: str) -> None:
        QGuiApplication.clipboard().setText(text)

    @Slot(result=str)
    def textoPortapapeles(self) -> str:
        return QGuiApplication.clipboard().text()

    @Slot(str, result=bool)
    def abrirUrl(self, url: str) -> bool:
        """Abre un enlace `http(s)` en el navegador del sistema. Lo que imprime un programa no
        abre otra cosa (`file:`, `ms-settings:`…): `enlaces.normalizar` sólo deja pasar la web."""
        listo = enlaces.normalizar(url)
        return bool(listo) and QDesktopServices.openUrl(QUrl(listo))

    @Slot(str)
    def revealInExplorer(self, path: str) -> None:
        """Abre el archivo en el explorador del sistema."""
        import subprocess
        import sys

        absolute = self._resolve_editable_path(path)
        if absolute is None:
            return
        try:
            if sys.platform == "win32":
                subprocess.Popen(["explorer", "/select,", str(absolute)])
            elif sys.platform == "darwin":
                subprocess.Popen(["open", "-R", str(absolute)])
            else:
                subprocess.Popen(["xdg-open", str(absolute.parent)])
        except OSError:
            pass

    @staticmethod
    def mime_de_archivos(rutas) -> QMimeData | None:
        """Los archivos como los entrega el Explorador (CF_HDROP en Windows): lo que
        aceptan WhatsApp, Gmail, Discord o una carpeta al soltar o pegar. Sólo los
        que existen; ninguno = None."""
        urls = []
        for ruta in rutas or []:
            p = Path(str(ruta))
            if ruta and p.is_absolute() and p.exists():
                urls.append(QUrl.fromLocalFile(str(p)))
        if not urls:
            return None
        mime = QMimeData()
        mime.setUrls(urls)
        return mime

    @Slot("QVariantList", result=int)
    def arrastrarArchivos(self, rutas) -> int:
        """Arrastra los archivos fuera de CODE, a otra aplicación. Bloquea hasta
        soltar (el bucle de arrastre es del sistema). Devuelve cuántos iban."""
        from PySide6.QtGui import QDrag

        mime = self.mime_de_archivos(rutas)
        if mime is None:
            return 0
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.exec(Qt.CopyAction, Qt.CopyAction)
        return len(mime.urls())

    @Slot("QVariantList", result=int)
    def copiarArchivos(self, rutas) -> int:
        """Los archivos al portapapeles: Ctrl+V en un chat o en una carpeta los adjunta."""
        mime = self.mime_de_archivos(rutas)
        if mime is None:
            return 0
        QGuiApplication.clipboard().setMimeData(mime)
        return len(mime.urls())

    def _resolve_editable_path(self, path: str) -> Path | None:
        """La ruta absoluta de un archivo para el editor —de un proyecto
        abierto, o de una carpeta cualquiera abierta con el botón CODE, sin
        pasar por ningún proyecto—. Una ruta absoluta (el modo CODE siempre
        manda una: `Bridge.browseFolder` las entrega así) se usa tal cual;
        una relativa exige tener un proyecto para saber contra qué raíz
        resolverla."""
        if not path:
            return None
        candidate = Path(path)
        if candidate.is_absolute():
            return candidate
        view = self.session.view
        return (view.root / path) if view is not None else None

    @Slot(str, result="QVariantMap")
    def readFile(self, path: str) -> dict:
        """El texto de un archivo, para el editor, con la codificación que traiga.

        A diferencia del escáner —que lee con `errors="replace"` porque sólo
        mira símbolos y un carácter roto no le cambia nada—, aquí el texto se
        lee con la codificación de verdad del archivo (UTF-8 con o sin marca,
        UTF-16, el ANSI de Windows: ver `codificacion.leer`) y `encoding` dice
        cuál fue, para que `writeFile` la devuelva tal cual: abrir y guardar no
        cambia ni un byte.  Sólo se rechaza lo que no es texto.

        Devuelve además `newline`, que es la convención de saltos que el
        archivo trae de casa.  Dentro el editor trabaja siempre con `\n`
        —es lo que espera el documento de Qt—, y `writeFile` deshace la
        traducción al guardar: ver `_dominant_newline`.
        """
        absolute = self._resolve_editable_path(path)
        if absolute is None:
            return _lectura_fallida("Sin proyecto abierto.")
        # La huella ANTES de leer, no después: si el archivo cambia entre
        # las dos cosas, quedarse con la de antes hace que la próxima
        # comprobación lo note. Con la de después, el texto sería el viejo
        # y la huella la nueva, y el cambio no se vería nunca.
        stamp = _file_stamp(absolute)
        try:
            crudo = absolute.read_bytes()
        except OSError as error:
            return _lectura_fallida(str(error))
        leido = _decodificar(absolute, crudo)
        if leido is None:
            return _lectura_fallida("No parece un archivo de texto (es binario): no se abre aquí.", stamp)
        return _lectura(leido[0], leido[1], stamp)

    @Slot(str, str, result="QVariantMap")
    def readFileAs(self, path: str, encoding: str) -> dict:
        """Lo mismo que `readFile`, pero leyendo con la codificación que se pide
        («Reabrir con codificación»).  Si los bytes no cuadran con ella, no abre nada
        y lo dice; la elegida se recuerda para esa ruta mientras CODE siga abierto."""
        absolute = self._resolve_editable_path(path)
        if absolute is None:
            return _lectura_fallida("Sin proyecto abierto.")
        stamp = _file_stamp(absolute)
        try:
            crudo = absolute.read_bytes()
            elegida = codificacion.por_nombre(encoding)
            raw = codificacion.leer_como(crudo, elegida.nombre)
        except OSError as error:
            return _lectura_fallida(str(error))
        except ValueError:
            return _lectura_fallida(f"Ese archivo no se puede leer como {encoding}: hay bytes que no encajan.", stamp)
        _recordar_codificacion(absolute, elegida.nombre, a_mano=True)
        return _lectura(raw, elegida.nombre, stamp)

    @Slot(result="QVariantList")
    def encodings(self) -> list:
        """Las codificaciones del menú del pie: `nombre` y una frase llana de cada una."""
        return codificacion.opciones()

    @Slot(str, result="QVariantMap")
    def editorconfigDe(self, path: str) -> dict:
        """Lo que el `.editorconfig` del proyecto dice de este archivo (`{}` si no dice nada):
        `estilo`, `ancho`, `saltos`, `codificacion`, `recortar` y `saltoFinal`."""
        absolute = self._resolve_editable_path(path)
        return editorconfig.para_el_editor(absolute) if absolute is not None else {}

    @Slot(str, str, result="QVariantMap")
    @Slot(str, str, str, result="QVariantMap")
    @Slot(str, str, str, str, result="QVariantMap")
    def writeFile(self, path: str, text: str, newline: str = "LF", encoding: str = "") -> dict:
        """Guarda el texto editado, con los saltos de línea que el archivo
        tenía —no con los que el editor usa por dentro— y con su codificación.

        **Esto se hacía mal y se comía archivos enteros.**  `readFile` leía
        con traducción automática (`read_text`), así que un archivo Windows
        llegaba al editor ya sin sus `\r`; y aquí se escribía con
        `newline=""`, o sea «tal cual», o sea sin devolverlos.  Abrir
        `MainWindow.cpp` y pulsar Ctrl+S convertía sus 17.247 finales de
        línea de CRLF a LF: el archivo perdía 17 KB y git lo daba entero por
        cambiado sin que nadie hubiera tocado una letra.

        `newline=""` sigue estando, y ahora sí quiere decir lo que parece:
        la traducción la hace esta función a propósito, con la convención
        que `readFile` leyó del archivo, y Python no vuelve a meter mano.

        `encoding` es la que dijo `readFile` (vacía = la que se recuerda de esa ruta, o UTF-8).
        Si el texto lleva algo que esa codificación no puede guardar, se guarda en UTF-8 antes
        que perder el carácter, y `aviso` lo cuenta; `encoding` devuelve la que quedó.
        """
        absolute = self._resolve_editable_path(path)
        if absolute is None:
            return {"ok": False, "error": "Sin proyecto abierto."}
        if absolute.suffix.lower() in _IMAGE_BINARIAS:
            return {"ok": False, "error": "Es una imagen: no se guarda como texto."}
        salto = _NEWLINES.get(newline, "\n")
        if salto != "\n":
            text = text.replace("\n", salto)
        previa = _CODIFICACION_DE.get(_clave_de(absolute))
        nombre = encoding or (previa[0] if previa else codificacion.UTF8)
        aviso = ""
        try:
            try:
                datos = codificacion.codificar(text, nombre)
            except codificacion.NoCabe as error:
                nombre, aviso = codificacion.UTF8, f"«{error.caracter}» no cabe en {error.nombre}: se guardó en UTF-8."
                datos = codificacion.codificar(text, nombre)
            except ValueError:                                # un nombre que no existe
                nombre = codificacion.UTF8
                datos = codificacion.codificar(text, nombre)
        except codificacion.NoCabe as error:
            return {"ok": False, "error": f"El texto lleva un carácter que no se puede guardar («{error.caracter}»)."}
        try:
            absolute.write_bytes(datos)
        except OSError as error:
            return {"ok": False, "error": str(error)}
        _recordar_codificacion(absolute, nombre, a_mano=bool(previa and previa[1] and previa[0] == nombre))
        # La huella de lo que acaba de quedar escrito: sin esto, el propio
        # guardado se vería como «alguien tocó el archivo por fuera».
        return {"ok": True, "error": "", "stamp": _file_stamp(absolute), "encoding": nombre, "aviso": aviso}

    @Slot(str, str, str, result=bool)
    @Slot(str, str, str, str, result=bool)
    def igualQueEnDisco(self, path: str, text: str, newline: str = "LF", encoding: str = "") -> bool:
        """Si guardar `text` dejaría el archivo tal cual está (mismo texto, mismos saltos).
        Al cerrar: una pestaña marcada «sin guardar» donde se escribió y se borró lo mismo
        no tiene nada que perder, y no se pregunta por ella."""
        absolute = self._resolve_editable_path(path)
        if absolute is None:
            return False
        try:
            crudo = absolute.read_bytes()
            if encoding:
                raw = codificacion.leer_como(crudo, encoding)
            else:
                leido = codificacion.leer(crudo)
                if leido is None:
                    return False
                raw = leido[0]
        except (OSError, ValueError):
            return False
        return raw.replace("\r\n", "\n").replace("\r", "\n") == text and _dominant_newline(raw) == newline

    @Slot(str, result=str)
    def fileStamp(self, path: str) -> str:
        """Una huella de `path` tal y como está AHORA en disco.

        Fecha de modificación y tamaño: dos cosas que un editor ajeno, un
        `git checkout` o un renombrado cambian, y que leerlo no toca.  Cadena
        vacía si el archivo ya no está —tampoco eso es «sin cambios», pero
        recargar algo que no existe no lleva a ninguna parte, así que quien
        pregunta lo trata como «no se sabe» y no hace nada.
        """
        absolute = self._resolve_editable_path(path)
        return _file_stamp(absolute) if absolute is not None else ""

    @Slot(str, result="QVariantMap")
    def createFile(self, path: str) -> dict:
        """Un archivo nuevo, vacío —el árbol del editor, «nuevo archivo»—.
        Se niega si ya hay algo con ese nombre: «nuevo» no es «machacar»."""
        absolute = self._resolve_editable_path(path)
        if absolute is None:
            return {"ok": False, "error": "Sin proyecto abierto."}
        if absolute.exists():
            return {"ok": False, "error": "Ya existe algo con ese nombre."}
        try:
            absolute.parent.mkdir(parents=True, exist_ok=True)
            absolute.touch()
        except OSError as error:
            return {"ok": False, "error": str(error)}
        return {"ok": True, "error": ""}

    @Slot(str, result="QVariantMap")
    def createFolder(self, path: str) -> dict:
        """Una carpeta nueva y vacía."""
        absolute = self._resolve_editable_path(path)
        if absolute is None:
            return {"ok": False, "error": "Sin proyecto abierto."}
        if absolute.exists():
            return {"ok": False, "error": "Ya existe algo con ese nombre."}
        try:
            absolute.mkdir(parents=True)
        except OSError as error:
            return {"ok": False, "error": str(error)}
        return {"ok": True, "error": ""}

    @Slot(str, bool, result="QVariantMap")
    def crearEnRuta(self, ruta: str, es_carpeta: bool) -> dict:
        """«Nuevo archivo/carpeta» de CODE en cualquier ruta absoluta, dentro o fuera
        de lo abierto; crea las carpetas intermedias. Devuelve la ruta final."""
        try:
            destino = archivos.crear_en_ruta(ruta, es_carpeta)
        except (OSError, ValueError) as error:
            return {"ok": False, "error": str(error), "path": ""}
        return {"ok": True, "error": "", "path": destino.as_posix()}

    @Slot(str, str, result="QVariantList")
    def sugerirCarpetas(self, base: str, escrito: str) -> list:
        """Las carpetas que completan lo escrito en «Ubicación» (ver `sugerir_carpetas`)."""
        return archivos.sugerir_carpetas(base, escrito)

    @Slot(str, result=str)
    def languageForPath(self, path: str) -> str:
        """El lenguaje de un archivo por su extensión, sin que haga falta
        tenerlo indexado —para abrirlo desde el modo CODE, que no pasa por
        ningún proyecto—."""
        return _language_for_ext(Path(path).suffix)

    @Slot(str, result=str)
    def fileUrl(self, path: str) -> str:
        """`file:///…` bien escapada (espacios, «#»), para el visor de imágenes."""
        absolute = self._resolve_editable_path(path)
        return QUrl.fromLocalFile(str(absolute)).toString() if absolute is not None else ""

    @Slot(str, result=str)
    def localPath(self, url: str) -> str:
        """`FolderDialog.selectedFolder` entrega `file:///C:/…`; esto lo
        deja en una ruta normal —la que de verdad hace falta para
        `browseFolder`, y sobre todo para el directorio de arranque de la
        terminal, que no entiende una URL como `cwd`—."""
        path = _local_path(url)
        return str(path) if path is not None else ""

    @Slot(str, result=str)
    def raizProyectoDe(self, path: str) -> str:
        """La raíz del proyecto registrado que contiene `path` ("" si ninguno): desde ahí valen
        sus imports al ejecutar (con otro proyecto activo se usaba la carpeta del archivo)."""
        hallado = registry.project_for_path(Path(path)) if path else None
        return str(hallado[0].root_path).replace("\\", "/") if hallado else ""

    @Slot(str, result=bool)
    def folderExists(self, path: str) -> bool:
        """Si sigue siendo una carpeta de verdad —para la pestaña ANÁLISIS/
        CODE: la última carpeta usada en modo CODE se recuerda entre
        sesiones, y puede haberse movido o borrado desde la última vez."""
        return bool(path) and Path(path).is_dir()

    @Slot(result="QVariantMap")
    def lastCodeSession(self) -> dict:
        """Con qué se entró a CODE la última vez: `{kind, value}`, con `kind`
        «project» (nombre registrado), «folder» (ruta) o `""`. Antes sólo se
        guardaba la carpeta (`lastCodeFolder`), y un proyecto elegido desde
        CODE no se recordaba."""
        prefs = _load_launcher_prefs()
        kind, value = prefs.get("lastCodeKind", ""), prefs.get("lastCodeValue", "")
        if not kind and prefs.get("lastCodeFolder"):
            kind, value = "folder", prefs["lastCodeFolder"]
        return {"kind": kind, "value": value}

    @Slot(str, str)
    def setLastCodeSession(self, kind: str, value: str) -> None:
        """Guarda la sesión y la sube al principio de «Abrir reciente»
        (máximo `_RECENT_MAX`, sin repetidos). `kind` vacío = cerrar carpeta:
        se olvida la última sesión, no la lista de recientes."""
        prefs = _load_launcher_prefs()
        recent_top = (prefs.get("recentCode") or [{}])[0]
        if (prefs.get("lastCodeKind") == kind and prefs.get("lastCodeValue") == value
                and (not kind or recent_top == {"kind": kind, "value": value})):
            return
        prefs["lastCodeKind"], prefs["lastCodeValue"] = kind, value
        if kind == "folder":
            prefs["lastCodeFolder"] = value
        if kind:
            recent = [r for r in prefs.get("recentCode", [])
                      if isinstance(r, dict) and (r.get("kind"), r.get("value")) != (kind, value)]
            prefs["recentCode"] = [{"kind": kind, "value": value}] + recent[:_RECENT_MAX - 1]
        try:
            _save_launcher_prefs(prefs)
        except OSError:
            pass

    @Slot(result="QVariantList")
    def recentCodeSessions(self) -> list:
        """Los últimos proyectos y carpetas abiertos en CODE, el más reciente
        primero. `exists` dice si todavía se pueden abrir: un proyecto que ya
        no está registrado o una carpeta borrada salen, pero apagados."""
        names = {p.name for p in registry.all_projects()}
        out = []
        for entry in _load_launcher_prefs().get("recentCode", []):
            if not isinstance(entry, dict):
                continue
            kind, value = entry.get("kind", ""), entry.get("value", "")
            if kind == "project":
                out.append({"kind": kind, "value": value, "label": f"{value}  —  proyecto",
                            "exists": value in names})
            elif kind == "folder":
                out.append({"kind": kind, "value": value, "label": value,
                            "exists": Path(value).is_dir()})
        return out

    @Slot()
    def clearRecentCodeSessions(self) -> None:
        prefs = _load_launcher_prefs()
        prefs["recentCode"] = []
        try:
            _save_launcher_prefs(prefs)
        except OSError:
            pass

    # ── las pestañas de CODE de cada proyecto o carpeta (ver `ui/sesion_code.py`) ──
    @Slot(str, result="QVariantMap")
    def sesionCode(self, clave: str) -> dict:
        """{pestanas: [{ruta, grupo, linea, col, arriba}], activa, visibles, division}, sin lo borrado."""
        return sesion_code.leer(clave)

    @Slot(str, "QVariantMap")
    def guardarSesionCode(self, clave: str, datos) -> None:
        try:
            sesion_code.guardar(clave, dict(datos))
        except OSError:
            pass

    @Slot(str, result="QVariantList")
    def treeOpenFolders(self, key: str) -> list:
        """Las carpetas que se dejaron abiertas en el árbol de CODE (`key` =
        «project:nombre» o «folder:ruta»). Lo que no esté aquí nace cerrado."""
        entry = _load_tree_state().get(key)
        return [p for p in entry if isinstance(p, str)] if isinstance(entry, list) else []

    @Slot(str, "QVariantList")
    def setTreeOpenFolders(self, key: str, folders: list) -> None:
        if not key:
            return
        state = _load_tree_state()
        state[key] = sorted({str(p) for p in folders if p})[:_TREE_STATE_MAX]
        try:
            _save_json_atomico(_TREE_STATE_FILE, state)
        except OSError:
            pass

    @Slot()
    def openDataFolder(self) -> None:
        """Abre `%APPDATA%\\Chimera` —proyectos, índices y preferencias— en
        el explorador (Archivo → Preferencias)."""
        import subprocess
        import sys

        try:
            registry.HOME.mkdir(parents=True, exist_ok=True)
            if sys.platform == "win32":
                subprocess.Popen(["explorer", str(registry.HOME)])
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(registry.HOME)])
            else:
                subprocess.Popen(["xdg-open", str(registry.HOME)])
        except OSError:
            pass

    @Slot(str, result="QVariantList")
    def browseFolder(self, root_path: str) -> list:
        """Los archivos de una carpeta cualquiera, para el botón CODE —abrir
        el editor sin elegir proyecto—. Mismo recorrido que ya usa el
        indexador de verdad (`core.scan.walker.walk`): la misma poda de
        node_modules/.git/build y compañía, sin inventar una segunda lista
        de descartes que se puede desalinear de la primera."""
        filas = _filas_carpeta(root_path)
        _guardar_arbol_aparte(_local_path(root_path) or root_path, filas)
        return self._recordar_arbol(root_path, filas)

    # ── el árbol al instante (ver `arbol_cache.py`) ─────────────────────────
    # Al abrir un proyecto o una carpeta, o al volver a la ventana: lo de la última vez ya,
    # y el disco en un hilo. Tras crear, renombrar o borrar desde CODE, en cambio, el árbol
    # se lee exacto (`projectFiles`, `browseFolder`): ahí lo guardado ya no vale.
    @Slot(result="QVariantList")
    def projectFilesAlInstante(self) -> list:
        view = self.session.view
        if view is None:
            return []
        return self._arbol_al_instante("", view.root, self.projectFiles)

    @Slot(str, result="QVariantList")
    def browseFolderAlInstante(self, root_path: str) -> list:
        raiz = _local_path(root_path) or Path(root_path)
        return self._arbol_al_instante(root_path, raiz, lambda: self.browseFolder(root_path))

    def _arbol_al_instante(self, clave: str, raiz: Path, exacto) -> list:
        guardadas = arbol_cache.leer(raiz)
        # Sólo para lo que vigila el árbol: el hilo relee esa clave y no otra.
        if guardadas is None or clave != self._clave_arbol:
            return exacto()
        self._recordar_arbol(clave, guardadas)
        self._releer_arbol()
        return guardadas

    def _recordar_arbol(self, clave: str, filas: list) -> list:
        """Lo recién leído: para la paleta (Ctrl+P) y para no mandar dos veces lo mismo."""
        self._paleta_archivos[clave] = paleta_code.Archivos(f["path"] for f in filas if not f.get("vacia"))
        self._firma_arbol[clave] = _firma_arbol(filas)
        return filas

    # ── el árbol de CODE al día: lo de fuera también se ve (ver `vigia_carpeta`) ──
    arbolCambiado = Signal(str, "QVariantList")
    #: Rutas absolutas (con «/») cuyo contenido cambió en disco: CODE recarga sus pestañas limpias.
    archivosTocados = Signal("QVariantList")
    _arbolLeido = Signal(str, "QVariantList", bool)

    @Slot(str, str)
    def vigilarArbol(self, clave: str, raiz: str) -> None:
        """Qué carpeta enseña CODE: `clave` "" es el proyecto; si no, la carpeta suelta."""
        self._clave_arbol = clave
        self._vigia.vigilar(raiz)

    @Slot(str)
    def _releer_arbol(self, _raiz: str = "") -> None:
        """En un hilo: recorrer un proyecto grande eran ~0,2 s con la ventana quieta."""
        if self._releyendo:
            self._otra_vez = True                       # al acabar, otra vuelta con lo último
            return
        self._releyendo = True
        clave, view = self._clave_arbol, self.session.view
        indice = None if clave or view is None else (view.root, [(r.path, r.role, r.lang) for r in view.files])

        def leer() -> None:
            try:
                filas, ok = (_filas_carpeta(clave) if clave else _filas_proyecto(*indice) if indice else []), True
            except OSError:
                filas, ok = [], False
            raiz = _local_path(clave) if clave else (indice[0] if indice else None)
            if ok and raiz is not None:
                arbol_cache.guardar(raiz, filas)
            try:
                self._arbolLeido.emit(clave, filas, ok)
            except RuntimeError:
                pass                                    # la ventana ya se cerró
        threading.Thread(target=leer, name="arbol-code", daemon=True).start()

    @Slot(str, "QVariantList", bool)
    def _al_leer_arbol(self, clave: str, filas: list, ok: bool) -> None:
        self._releyendo = False
        if ok and clave == self._clave_arbol and _firma_arbol(filas) != self._firma_arbol.get(clave):
            self.arbolCambiado.emit(clave, self._recordar_arbol(clave, filas))
        if self._otra_vez:
            self._otra_vez = False
            self._releer_arbol()

    @Slot(str, result="QVariantMap")
    def trashPath(self, path: str) -> dict:
        """Un archivo o una carpeta del árbol de CODE a la Papelera de Windows (se puede recuperar)."""
        absoluta = self._resolve_editable_path(path)
        if absoluta is None or not absoluta.exists():
            return {"ok": False, "error": "Ya no existe."}
        absoluta = absoluta.resolve()
        view = self.session.view
        raices = {Path(r).resolve() for r in (str(view.root) if view is not None else "", self._vigia.raiz) if r}
        if absoluta in raices or absoluta.parent == absoluta:
            return {"ok": False, "error": "La carpeta abierta entera no se borra desde aquí."}
        ventana = QGuiApplication.focusWindow()
        try:
            archivos.mandar_a_papelera(absoluta, int(ventana.winId()) if ventana is not None else 0)
        except (OSError, ValueError) as error:
            return {"ok": False, "error": str(error)}
        return {"ok": True, "error": ""}

    @Slot(str, str, result="QVariantMap")
    def renamePath(self, path: str, nuevo: str) -> dict:
        """Renombra un archivo o carpeta del árbol de CODE por su ruta absoluta.
        Devuelve la ruta nueva; el vigía del árbol y `rutaMovida` hacen el resto."""
        absoluta = self._resolve_editable_path(path)
        if absoluta is None:
            return {"ok": False, "error": "Ya no existe.", "a": ""}
        view = self.session.view
        raices = {Path(r).resolve() for r in (str(view.root) if view is not None else "", self._vigia.raiz) if r}
        if absoluta.resolve() in raices:
            return {"ok": False, "error": "La carpeta abierta se renombra desde fuera de Chimera.", "a": ""}
        try:
            destino = archivos.renombrar_ruta(absoluta, nuevo)
        except (OSError, ValueError) as error:
            return {"ok": False, "error": str(error), "a": ""}
        return {"ok": True, "error": "", "a": str(destino)}

    @Slot(str, result="QVariantMap")
    def pathProperties(self, path: str) -> dict:
        """Las propiedades en disco de un archivo o carpeta (para la ficha de CODE)."""
        absoluta = self._resolve_editable_path(path)
        if absoluta is None or not absoluta.exists():
            return {"ok": False, "error": "Ya no existe."}
        try:
            return {"ok": True, "error": "", **archivos.propiedades(absoluta)}
        except OSError as error:
            return {"ok": False, "error": str(error)}

    @Slot(result="QVariantMap")
    def editorColorDefaults(self) -> dict:
        """El resaltado de fábrica, para «Restablecer»."""
        return dict(SINTAXIS_CODE)

    @Slot(result="QVariantMap")
    def editorPrefs(self) -> dict:
        """Cómo se ve el editor —colores del resaltado, familia de letra,
        zoom—, guardado o de fábrica."""
        return _load_editor_prefs()

    @Slot("QVariantMap", result=bool)
    def setEditorPrefs(self, prefs: dict) -> bool:
        """Guarda las preferencias tal cual las mande QML: ya llegan
        completas —el panel de personalización siempre las manda todas—,
        así que aquí no hace falta fundirlas con nada."""
        try:
            _save_editor_prefs({k: str(v) for k, v in prefs.items()})
        except OSError:
            return False
        return True

    @Slot(result="QVariantList")
    def terminalCommands(self) -> list:
        """Los comandos rápidos que el usuario se ha añadido —los de
        fábrica (`git status`...) los trae `CodeEditor.qml` ya escritos,
        universales; éstos son sólo los suyos."""
        return _load_terminal_commands()

    # ── atajos de teclado (ver `atajos.py`) ───────────────────────────────────
    atajosChanged = Signal()

    @Slot(result="QVariantMap")
    def atajos(self) -> dict:
        from . import atajos
        return atajos.vigentes()

    @Slot(result="QVariantList")
    def listaAtajos(self) -> list:
        from . import atajos
        return atajos.lista()

    @Slot(str, str, result=str)
    def cambiarAtajo(self, accion: str, secuencia: str) -> str:
        """Devuelve la acción que se quedó sin esa combinación, si alguna."""
        from . import atajos
        quitada = atajos.cambiar(accion, secuencia)
        self.atajosChanged.emit()
        return quitada

    @Slot(str)
    def restablecerAtajo(self, accion: str) -> None:
        """Una acción a su atajo de fábrica; con `""`, todas."""
        from . import atajos
        atajos.restablecer(accion or None)
        self.atajosChanged.emit()

    @Slot(int, int, result=str)
    def textoTecla(self, tecla: int, modificadores: int) -> str:
        from . import atajos
        return atajos.texto_tecla(tecla, modificadores)

    @Slot(str, "QVariantMap", result="QVariantList")
    def paletaCode(self, consulta: str, contexto) -> list:
        """Las filas de la paleta de CODE (ver `paleta_code`). `contexto`: carpeta del árbol,
        pestañas abiertas, lo último visto, símbolos del archivo y órdenes que no aplican ahora."""
        from . import atajos
        c = dict(contexto or {})
        return paleta_code.buscar(
            consulta, archivos=self._paleta_archivos.get(str(c.get("carpeta") or "")),
            abiertos=list(c.get("abiertos") or []), vistos=list(c.get("vistos") or []),
            actual=str(c.get("actual") or ""), base=str(c.get("base") or ""),
            ordenes=paleta_code.ordenes_de(atajos.FABRICA, atajos.vigentes()),
            ocultas=list(c.get("ocultas") or []), usadas=list(c.get("usadas") or []),
            simbolos=list(c.get("simbolos") or []), total_lineas=int(c.get("lineas") or 0))

    # ── terminal: sugerencias, shells, fuente, portapapeles ─────────────────
    @Slot(str, str, result="QVariantList")
    def terminalSuggestions(self, root: str, shell: str) -> list:
        """Los comandos probables de esa carpeta (ver `terminal_suggest.py`):
        los propios más usados, los scripts y lo que se deduce del proyecto."""
        from . import terminal_suggest
        return terminal_suggest.suggestions(root, shell)

    @Slot(str, str, str, str, str, result="QVariantList")
    def terminalCompletions(self, line: str, cwd: str, root: str, shell: str, editor_dir: str) -> list:
        """Lo que va detrás del comando que se escribe (ver `terminal_complete.py`)."""
        from . import terminal_complete
        try:
            return terminal_complete.completar(line, cwd, root, shell, editor_dir)
        except Exception:        # completar nunca debe romper la terminal
            return []

    @Slot(str, str, str, str, result="QVariantMap")
    def terminalProblems(self, line: str, cwd: str, root: str, shell: str) -> dict:
        """Los errores de la línea antes de Intro (ver `terminal_revisar.py`); sin motor."""
        from . import terminal_revisar
        try:
            return terminal_revisar.revisar(line, shell, cwd, root)
        except Exception:
            return {"problemas": [], "tokens": []}

    @Slot(str, str, str, str, result="QVariantMap")
    def terminalErrorDe(self, text: str, cwd: str, command: str, shell: str) -> dict:
        """El error que acaba de escribir un comando que falló (ver `terminal_errores.py`):
        dónde está, qué significa y, si el comando no existe, a qué se parece."""
        from . import terminal_comandos, terminal_errores
        try:
            hallado = terminal_errores.analizar(text, cwd, command)
        except Exception:
            return {}
        if not hallado:
            return {}
        if hallado.get("ruta"):
            hallado["visible"] = terminal_errores.ruta_visible(hallado["ruta"], cwd)
        if hallado.get("tipo") == "comando desconocido":
            try:
                nombres = {d[0] for k, d in terminal_comandos.catalogo(shell).items() if d[1] != "programa" or "." not in k}
                hallado["parecidos"] = terminal_comandos.parecidos(hallado.get("nombre", ""), nombres, 3)
            except Exception:
                hallado["parecidos"] = []
        return hallado

    @Slot(str, str)
    def recordTerminalDir(self, root: str, folder: str) -> None:
        from . import terminal_complete
        terminal_complete.apuntar_carpeta(root, folder)

    @Slot(str, str, str)
    def recordTerminalCommand(self, root: str, command: str, folder: str) -> None:
        from . import terminal_suggest
        terminal_suggest.record(root, command, folder)

    @Slot(str, result="QVariantList")
    def terminalHistory(self, root: str) -> list:
        """El registro de comandos de esa carpeta, lo último primero."""
        from . import terminal_suggest
        return terminal_suggest.history_log(root)

    @Slot(str, str)
    def forgetTerminalCommand(self, root: str, command: str) -> None:
        from . import terminal_suggest
        terminal_suggest.forget(root, command)

    @Slot("QVariantList")
    def saveTerminalSessions(self, items: list) -> None:
        """[{folder, lines}] de todas las terminales al cerrar (ver `terminal_suggest.save_sessions`)."""
        from . import terminal_suggest
        terminal_suggest.save_sessions(items)

    @Slot(str, result="QVariantMap")
    def takeTerminalSession(self, folder: str) -> dict:
        from . import terminal_suggest
        return terminal_suggest.take_session(folder)

    @Slot(result="QVariantList")
    def terminalShells(self) -> list:
        from .terminal import available_shells
        return available_shells()

    @Slot(result=str)
    def terminalFontFamily(self) -> str:
        from .terminal import terminal_font_family
        return terminal_font_family()

    @Slot(result=str)
    def clipboardText(self) -> str:
        return QGuiApplication.clipboard().text()

    @Slot(str, str, result=bool)
    def addTerminalCommand(self, label: str, command: str) -> bool:
        label, command = label.strip(), command.strip()
        if not label or not command:
            return False
        commands = _load_terminal_commands()
        commands.append({"label": label, "command": command})
        try:
            _save_terminal_commands(commands)
        except OSError:
            return False
        return True

    @Slot(int, result=bool)
    def removeTerminalCommand(self, index: int) -> bool:
        commands = _load_terminal_commands()
        if not 0 <= index < len(commands):
            return False
        commands.pop(index)
        try:
            _save_terminal_commands(commands)
        except OSError:
            return False
        return True

    # ── presets de tema: sólo la interfaz, la escala negra no se toca ──────
    def attach_context(self, context) -> None:
        """Guarda el contexto de QML — lo entrega `app.py` una vez, nada
        más crear el motor. Sin esto, aplicar un preset cambiaría el
        archivo guardado pero la ventana ya abierta no se enteraría hasta
        reiniciar: `theme` es una propiedad de contexto, no una señal Qt, y
        volver a asignarla es la única manera de que QML la vuelva a leer."""
        self._qml_context = context

    def usar_tema(self, base: dict) -> None:
        """El tema de esta ventana (CODE tiene el suyo): los presets van encima."""
        self._theme_base = dict(base)
        self._poner_tema(base)

    def _apply_theme_dict(self, colors: dict[str, str]) -> None:
        merged = dict(getattr(self, "_theme_base", None) or THEME.as_dict())
        merged.update(colors)
        merged["accent_soft"] = with_alpha(colors.get("accent", THEME.palette.accent), 0.18)
        self._poner_tema(merged)

    def _poner_tema(self, tema: dict) -> None:
        """El tema a QML y a los informes, con la fuente resuelta y las medidas de la densidad."""
        self._tema_crudo = dict(tema)
        listo = para_qml(tema)
        listo.update(DENSIDADES[self._densidad])
        self._reports.set_tema(listo)
        if self._qml_context is not None:
            self._qml_context.setContextProperty("theme", listo)

    def usar_densidad(self, densidad: str) -> None:
        """La de ANÁLISIS al montar la ventana (la guardada, o compacta la primera vez)."""
        self._densidad = densidad if densidad in DENSIDADES else "compacta"
        self._poner_tema(self._tema_crudo or THEME.as_dict())

    @Slot(result=str)
    def densidad(self) -> str:
        return self._densidad

    @Slot(str)
    def setDensidad(self, densidad: str) -> None:
        """Cambia en vivo: se reescribe el tema con las medidas nuevas."""
        if densidad not in DENSIDADES or densidad == self._densidad:
            return
        self.setUiPref("densidad", densidad)
        self.usar_densidad(densidad)

    @Slot(result=str)
    def escalaGuardada(self) -> str:
        return escala_guardada()

    @Slot(result=str)
    def escalaActual(self) -> str:
        """La escala con la que arrancó esta ventana (la guardada se aplica al volver a abrir)."""
        return ESCALA_ARRANQUE[0]

    @Slot(str)
    def setEscala(self, valor: str) -> None:
        if valor in ESCALAS:
            self.setUiPref("escala", valor)

    def apply_saved_theme(self) -> None:
        """Al arrancar: si la última vez se dejó un preset puesto, se
        aplica ANTES de cargar `Main.qml` — así el primer fotograma ya sale
        con esos colores, sin un parpadeo del ámbar de fábrica al de
        verdad."""
        state = _load_theme_state()
        colors = state["presets"].get(state["active"]) if state["active"] else None
        if colors:
            self._apply_theme_dict(colors)

    @Slot(result="QVariantList")
    def themePresetNames(self) -> list:
        state = _load_theme_state()
        return [DEFAULT_PRESET_NAME] + sorted(state["presets"])

    @Slot(result=str)
    def currentThemePresetName(self) -> str:
        state = _load_theme_state()
        return state["active"] or DEFAULT_PRESET_NAME

    @Slot(str, result="QVariantMap")
    def themePresetColors(self, name: str) -> dict:
        if name and name != DEFAULT_PRESET_NAME:
            colors = _load_theme_state()["presets"].get(name)
            if colors:
                return dict(colors)
        return _default_preset_colors()

    @Slot(str, result=bool)
    def applyThemePreset(self, name: str) -> bool:
        """Cambia el preset activo —de verdad, al instante, en toda la
        ventana— y lo recuerda para la próxima vez que se abra el programa."""
        state = _load_theme_state()
        if name != DEFAULT_PRESET_NAME and name not in state["presets"]:
            return False
        self._apply_theme_dict(self.themePresetColors(name))
        state["active"] = "" if name == DEFAULT_PRESET_NAME else name
        try:
            _save_theme_state(state)
        except OSError:
            return False
        return True

    @Slot("QVariantMap")
    def previewThemeColors(self, colors: dict) -> None:
        """Enseña estos colores al instante SIN guardar nada — lo que se ve
        mientras se mueve un swatch encima del preset de fábrica, antes de
        decidir si merece un nombre propio."""
        clean = {f: colors[f] for f in _PRESET_FIELDS
                 if isinstance(colors.get(f), str) and _HEX.match(colors[f])}
        self._apply_theme_dict({**_default_preset_colors(), **clean})

    @Slot(str, "QVariantMap", result=bool)
    def saveThemePreset(self, name: str, colors: dict) -> bool:
        """Guarda (o actualiza, si el nombre ya existía) un preset propio,
        lo aplica y lo deja como activo."""
        name = name.strip()
        if not name or name == DEFAULT_PRESET_NAME:
            return False
        clean = {f: colors[f] for f in _PRESET_FIELDS
                 if isinstance(colors.get(f), str) and _HEX.match(colors[f])}
        if len(clean) != len(_PRESET_FIELDS):
            return False
        state = _load_theme_state()
        state["presets"][name] = clean
        state["active"] = name
        try:
            _save_theme_state(state)
        except OSError:
            return False
        self._apply_theme_dict(clean)
        return True

    @Slot(str, result=bool)
    def deleteThemePreset(self, name: str) -> bool:
        state = _load_theme_state()
        if name not in state["presets"]:
            return False
        del state["presets"][name]
        was_active = state["active"] == name
        if was_active:
            state["active"] = ""
        try:
            _save_theme_state(state)
        except OSError:
            return False
        if was_active:
            self._apply_theme_dict(_default_preset_colors())
        return True

    @Slot(result="QVariantList")
    def monospaceFonts(self) -> list:
        """Las fuentes de paso fijo que de verdad hay instaladas en esta
        máquina —no una lista escrita a mano que puede no existir en la
        del usuario—, para el desplegable de personalizar la fuente."""
        return sorted(f for f in QFontDatabase.families() if QFontDatabase.isFixedPitch(f))

    @Slot(str, result="QVariantList")
    def fileSymbols(self, path: str) -> list:
        """Lo que declara ESTE archivo, en orden de aparición —el esquema
        del panel del editor. Mismo dato que ya usa `findSymbols` para
        buscar por nombre en todo el proyecto; aquí en cambio ya se sabe el
        archivo, así que no hace falta buscar, sólo listar.

        **Y si el archivo no está en el índice, se lee del disco.**  Antes
        esto sólo miraba el índice, y en modo CODE eso deja el panel VACÍO
        casi siempre: se abre una carpeta cualquiera (`openLastSession`),
        no hay índice de ella —o el que hay es el de otro proyecto—, y
        `repo.symbols()` devuelve una lista vacía para una ruta que no
        conoce.  El panel decía «Sin símbolos que enseñar aquí» sobre un
        archivo lleno de clases y funciones: no es que no tuviera, es que no
        se le había preguntado a nadie.

        Se escanea con el MISMO `scan()` del indexador, no con una segunda
        forma de reconocer una función: si las dos difirieran, el esquema
        diría una cosa y «ir a definición» otra sobre el mismo archivo.
        """
        lenguaje = _DOC_LANGS.get(Path(path).suffix.lower(), "") if path else ""
        if lenguaje == "Markdown":
            return self._markdown_headings(path)
        if lenguaje == "Shell":
            return self._shell_functions(path)
        view, rel, _fuera = self._en_indice(path)
        if view is not None and rel:
            indexed = view.repo.symbols(rel)
            if indexed:
                return [{"name": s.name, "kind": s.kind, "line": s.line,
                         "sig": s.sig} for s in indexed]
        return self._scanned_symbols(path)

    @Slot(str, result="QVariantMap")
    def simbolosRapidos(self, path: str) -> dict:
        """El esquema si sale sin leer el archivo entero (índice, caché, Markdown, shell):
        {listo, lista}. Si no, CODE lo pide al proceso aparte y no espera."""
        lenguaje = _DOC_LANGS.get(Path(path).suffix.lower(), "") if path else ""
        if lenguaje in ("Markdown", "Shell"):
            return {"listo": True, "lista": self.fileSymbols(path)}
        view, rel, _fuera = self._en_indice(path)
        if view is not None and rel:
            indexed = view.repo.symbols(rel)
            if indexed:
                return {"listo": True, "lista": [{"name": s.name, "kind": s.kind, "line": s.line, "sig": s.sig}
                                                 for s in indexed]}
        try:
            hit = self._symbol_scans.get((path, Path(path).stat().st_mtime_ns))
        except OSError:
            hit = None
        return {"listo": hit is not None, "lista": hit or []}

    @Slot(str, result=bool)
    def lentesPosibles(self, path: str) -> bool:
        """Si el índice sabe de alguien que use lo de este archivo (si no, ni se calculan)."""
        view, rel, _fuera = self._en_indice(path)
        return bool(view is not None and rel and view.symbol_users.get(rel))

    @Slot(str, "QVariantList", result="QVariantList")
    def lentesDeSimbolos(self, path: str, simbolos) -> list:
        """Las lentes a partir de las declaraciones del texto de ahora (las lee el proceso aparte)."""
        view, rel, _fuera = self._en_indice(path)
        usos = view.symbol_users.get(rel) if view is not None and rel else None
        if not usos:
            return []
        out, vistos = [], set()
        for s in simbolos:
            quienes = usos.get(s["name"])
            if not quienes or s["name"] in vistos:
                continue
            vistos.add(s["name"])
            nombres = sorted(view.by_path[p].name if p in view.by_path else p for p in quienes)
            out.append({**s, "count": len(quienes), "files": nombres[:12]})
        return out

    #: `nombre() {` o `function nombre {`: las dos formas de declarar una función en shell.
    _SH_FUNCION = re.compile(r"^\s*(?:function\s+([A-Za-z_][\w.:-]*)\s*(?:\(\s*\))?|([A-Za-z_][\w.:-]*)\s*\(\s*\))\s*\{?")

    def _shell_functions(self, path: str) -> list:
        """El esquema de un script de shell: sus funciones."""
        absolute = self._resolve_editable_path(path)
        try:
            lines = absolute.read_text(encoding="utf-8", errors="replace").splitlines()
        except (OSError, AttributeError):
            return []
        out = []
        for number, line in enumerate(lines, start=1):
            match = self._SH_FUNCION.match(line)
            if match:
                out.append({"name": match.group(1) or match.group(2), "kind": "función", "line": number, "sig": ""})
        return out

    _MD_HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
    _MD_FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")

    def _markdown_headings(self, path: str) -> list:
        """El esquema de un Markdown: sus títulos, sangrados por nivel. Lo
        que va dentro de un bloque de código (```) no cuenta aunque empiece
        por «#» —en un README es un comentario de shell, no un título—."""
        absolute = self._resolve_editable_path(path)
        try:
            lines = absolute.read_text(encoding="utf-8", errors="replace").splitlines()
        except (OSError, AttributeError):
            return []
        out, in_fence = [], False
        for number, line in enumerate(lines, start=1):
            if self._MD_FENCE.match(line):
                in_fence = not in_fence
                continue
            match = None if in_fence else self._MD_HEADING.match(line)
            if match:
                level = len(match.group(1))
                out.append({"name": "  " * (level - 1) + match.group(2),
                            "kind": f"título {level}", "line": number, "sig": ""})
        return out

    #: Lo escaneado del disco, por (ruta, cuándo se tocó por última vez).  El
    #: modelo del panel se vuelve a pedir en cada cambio de pestaña, y volver
    #: a leer y analizar el archivo cada vez que se va y se vuelve es trabajo
    #: repetido; la fecha en la clave hace que guardar el archivo invalide la
    #: entrada sola, sin tener que avisar desde ningún sitio.
    _SCAN_CACHE_MAX = 40

    def _scanned_symbols(self, path: str) -> list:
        if not path:
            return []
        target = Path(path)
        try:
            if not target.is_file():
                return []
            key = (path, target.stat().st_mtime_ns)
        except OSError:
            return []
        hit = self._symbol_scans.get(key)
        if hit is not None:
            return hit
        # `target.parent` como raíz: `scan()` la usa sólo para calcular la
        # ruta relativa del archivo, y aquí de todo lo que devuelve sólo
        # interesan los símbolos.
        facts = scan_file(target, target.parent)
        found = [] if facts is None else [
            {"name": s.name, "kind": s.kind, "line": s.line, "sig": s.sig}
            for s in facts.symbols]
        if len(self._symbol_scans) >= self._SCAN_CACHE_MAX:
            self._symbol_scans.clear()
        self._symbol_scans[key] = found
        return found

    @Slot(str, result="QVariantList")
    def findSymbols(self, query: str) -> list:
        """Funciones, clases y demás cuyo nombre encaja con `query`.

        Aparte de `app.files`, que sólo busca por ruta: esto busca por lo que
        un archivo DECLARA por dentro, que es lo que se recuerda de verdad
        —«¿dónde estaba `ImportResolver`?»— y no en qué archivo vive.
        """
        view = self.session.view
        if view is None or len(query.strip()) < 2:
            return []
        return [{"path": path, "name": symbol.name, "kind": symbol.kind,
                 "line": symbol.line}
                for path, symbol in view.find_symbols(query)]

    @Slot(str, str, result="QVariantList")
    def definitionsOf(self, path: str, word: str) -> list:
        """Dónde puede estar declarado `word` —F12 del editor—,
        con lo que ya vive en `path` primero si hay más de una posibilidad.
        Puede salir más de una: dos clases sin relación con un método del
        mismo nombre son dos definiciones reales, no algo que adivinar."""
        view, rel, fuera = self._en_indice(path)
        if view is None or not word:
            return []
        return [{"path": fuera(p), "name": s.name, "kind": s.kind, "line": s.line,
                 "sig": s.sig} for p, s in view.definitions_of(word, rel)]

    @Slot(str, str, result="QVariantList")
    def referencesOf(self, path: str, word: str) -> list:
        """Cada mención real de `word`, línea a línea —Mayús+F12—, dentro
        del mismo conjunto de archivos que ya considera seguro `donde`.
        `path` es desde dónde se pregunta: decide a cuál definidor
        referirse si `word` se define en más de un sitio sin relación."""
        view, rel, fuera = self._en_indice(path)
        if view is None or not word:
            return []
        return [{"path": fuera(r.path), "line": r.line, "text": r.text,
                 "isDefinition": r.is_definition}
                for r in view.find_references(word, rel)]

    @Slot(str, str, str, result="QVariantMap")
    def renamePreview(self, path: str, name: str, newName: str) -> dict:
        """Lo que cambiaría al renombrar, sin tocar ningún archivo todavía."""
        view, rel, fuera = self._en_indice(path)
        if view is None:
            return {"ok": False, "error": "Sin proyecto abierto.",
                    "warning": "", "total": 0, "files": []}
        plan = view.rename_plan(name, newName, rel)
        return {"ok": plan.ok, "error": plan.error, "warning": plan.warning,
                "total": plan.total, "project": view.name,
                "files": [{"path": fuera(f.path), "count": f.count} for f in plan.files]}

    @Slot(str, str, str, result="QVariantMap")
    def applyRename(self, path: str, name: str, newName: str) -> dict:
        """Escribe el renombrado de verdad. Se recalcula el plan aquí mismo
        —no se fía del último que vio QML— por si algo cambió entre medias."""
        view, rel, fuera = self._en_indice(path)
        if view is None:
            return {"ok": False, "error": "Sin proyecto abierto.", "files": []}
        result = view.apply_rename(name, newName, rel)
        return {"ok": result.ok, "error": result.error, "project": view.name,
                "files": [fuera(p) for p in result.changed_paths]}

    @Slot(str, result="QVariantList")
    def keywordsForLanguage(self, language: str) -> list:
        """Las palabras clave de este lenguaje, para el autocompletado del
        editor —las mismas listas que ya usa el resaltado de sintaxis
        (`ui.highlighter`), no una segunda tabla escrita a mano que se
        puede desalinear de la primera."""
        from .highlighter import _KEYWORDS
        return list(_KEYWORDS.get(language, ()))

    @Slot(str, result=str)
    def lineCommentFor(self, language: str) -> str:
        """El token de comentario de línea de este lenguaje —"//", "#"...—
        para Ctrl+/ en el editor. Sale del mismo `LanguageSpec` que ya
        decide el resto (imports, definiciones, herencia): no una tabla
        nueva en QML que se puede desalinear de la de verdad."""
        from ..core.langs import REGISTRY
        for spec in REGISTRY:
            if spec.name == language:
                return spec.line_comment or ""
        return "#" if language == "Shell" else ""

    @Slot(result="QVariantList")
    def projectFiles(self) -> list:
        """Todos los archivos, sin filtrar y de una sentada —para el árbol
        del editor, que filtra por su cuenta en QML.

        A propósito NO es `app.files` (el modelo de la barra lateral): ESE
        modelo guarda el filtro escrito como estado compartido, y una
        segunda lista filtrando por su cuenta sobre el mismo modelo
        cambiaría lo que ve la ventana principal cada vez que se escribe
        aquí. Esto es una foto aparte, independiente."""
        view = self.session.view
        if view is None:
            return []
        filas = _filas_proyecto(view.root, [(r.path, r.role, r.lang) for r in view.files])
        _guardar_arbol_aparte(view.root, filas)
        return self._recordar_arbol("", filas)

    @Slot(str, result=str)
    def languageIcon(self, lang: str) -> str:
        """El logo de un lenguaje, para quien tenga el nombre y no la fila.

        El árbol lo recibe ya metido en cada fila (`projectFiles`); el pie del
        editor, en cambio, sólo sabe cómo se llama el lenguaje del archivo
        abierto, así que lo pide aquí.
        """
        return _lang_icon_url(lang)

    # ── trabajar con los archivos del proyecto desde ANÁLISIS ──────────────
    def _raiz_proyecto(self) -> Path | None:
        view = self.session.view
        return Path(view.root) if view is not None else None

    @Slot(str, result=str)
    def filePath(self, rel: str) -> str:
        """La ruta absoluta de un archivo del proyecto abierto."""
        raiz = self._raiz_proyecto()
        return str(raiz / rel) if raiz is not None and rel else ""

    @Slot(result="QVariantList")
    def projectFolders(self) -> list:
        """Las carpetas del proyecto en disco (la raíz es ""), con la misma poda que el indexador."""
        from ..core.scan.walker import SKIP_DIRS

        raiz = self._raiz_proyecto()
        if raiz is None or not raiz.is_dir():
            return []
        carpetas = [""]
        for base, dirs, _ in os.walk(raiz):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
            rel = Path(base).relative_to(raiz).as_posix()
            if rel != ".":
                carpetas.append(rel)
            if len(carpetas) > 5000:
                break
        return sorted(carpetas, key=str.casefold)

    @Slot(str, result="QVariantMap")
    def fileImpact(self, rel: str) -> dict:
        """Quién importa este archivo: lo que habrá que retocar si cambia de nombre o de sitio."""
        view = self.session.view
        if view is None or rel not in view.by_path:
            return {"usedBy": 0, "names": []}
        usan = sorted(view.graph.used_by(rel))
        return {"usedBy": len(usan), "names": [p.rsplit("/", 1)[-1] for p in usan[:6]]}

    def _tocar(self, accion, de: str = "") -> dict:
        """Hace la operación en disco; si sale bien, avisa a CODE, reindexa y elige el resultado."""
        raiz = self._raiz_proyecto()
        if raiz is None:
            return {"ok": False, "error": "No hay ningún proyecto abierto.", "rel": "", "path": ""}
        try:
            nuevo = accion(raiz) or ""
        except (OSError, ValueError) as error:
            return {"ok": False, "error": str(error), "rel": "", "path": ""}
        if de and nuevo and de != nuevo and ipc.is_running("code"):
            # Las pestañas de CODE con ese archivo siguen abiertas en su ruta nueva.
            ipc.deliver("code", {"cmd": "rutaMovida", "de": str(raiz / de), "a": str(raiz / nuevo)})
        if nuevo:
            self._graph.pedir_seleccion(nuevo)
        self._projects.pedir_reindexado()
        return {"ok": True, "error": "", "rel": nuevo, "path": str(raiz / nuevo) if nuevo else ""}

    @Slot(str, str, result="QVariantMap")
    def renameFile(self, rel: str, nuevo: str) -> dict:
        return self._tocar(lambda raiz: archivos.renombrar(raiz, rel, nuevo), rel)

    @Slot(str, str, result="QVariantMap")
    def moveFile(self, rel: str, carpeta: str) -> dict:
        return self._tocar(lambda raiz: archivos.mover(raiz, rel, carpeta), rel)

    @Slot(str, str, bool, result="QVariantMap")
    def createEntry(self, carpeta: str, nombre: str, es_carpeta: bool) -> dict:
        if es_carpeta:
            return self._tocar(lambda raiz: archivos.crear_carpetas(raiz, carpeta, nombre))
        return self._tocar(lambda raiz: archivos.crear(raiz, carpeta, nombre, False))

    @Slot(str, str, result="QVariantMap")
    def createFolderAndMove(self, rel: str, carpeta_nueva: str) -> dict:
        """«Crear carpeta y mover aquí»: la carpeta (anidada si hace falta) y el archivo dentro, de una vez."""
        def crear_y_mover(raiz: Path) -> str:
            destino = archivos.crear_carpetas(raiz, "", carpeta_nueva)
            return archivos.mover(raiz, rel, destino)
        return self._tocar(crear_y_mover, rel)

    @Slot(str, result="QVariantMap")
    def duplicateFile(self, rel: str) -> dict:
        def duplicar(raiz: Path) -> str:
            origen = archivos.dentro(raiz, rel)
            hechos = archivos.copiar_a([origen], origen.parent)
            return hechos[0].relative_to(raiz.resolve()).as_posix() if hechos else ""
        return self._tocar(duplicar)

    @Slot(str, result="QVariantMap")
    def trashFile(self, rel: str) -> dict:
        ventana = QGuiApplication.focusWindow()
        hwnd = int(ventana.winId()) if ventana is not None else 0
        return self._tocar(lambda raiz: archivos.a_papelera(raiz, rel, hwnd) or "")

    # ── la paleta (Ctrl+K) y los enlaces a una vista ────────────────────────
    @Slot(str, result="QVariantList")
    def paleta(self, consulta: str) -> list:
        """Las filas de Ctrl+K: archivos, símbolos, carpetas, vistas, informes y órdenes."""
        view = self.session.view
        if view is None:
            return paleta.buscar(consulta, vistas=MODES, informes=TABS)
        return paleta.buscar(
            consulta, archivos=[f.path for f in view.files],
            simbolos=lambda q: view.repo.find_symbols(q, 20),
            carpetas=sorted({f.folder for f in view.files if f.folder and f.folder != "(raíz)"}),
            vistas=MODES, informes=TABS, nombre_de=view.nombre)

    @Slot(result=str)
    def enlaceVista(self) -> str:
        """`chimera://…` con el proyecto, la vista, el elegido, los ajustes y el encuadre de ahora."""
        grafo = self._graph
        estado = {"vista": grafo._mode, "archivo": grafo._selected, "enfoque": grafo._enfoque,
                  "porPapel": grafo._by_role, "carpeta": grafo._rama_raiz}
        if grafo._mode == "vecindario":
            estado["saltos"] = grafo._hops
        if grafo._item is not None:
            estado["zoom"], estado["x"], estado["y"] = grafo._item.camara()
        return paleta.enlace(self.session.name, estado)

    @Slot(str, result=str)
    def abrirEnlace(self, texto: str) -> str:
        """Abre la vista que guarda un enlace `chimera://`; devuelve "" o por qué no se pudo."""
        datos = paleta.leer_enlace(texto)
        if datos is None:
            return "Eso no es un enlace de Chimera."
        if datos["proyecto"] != self.session.name and not self._projects.open(datos["proyecto"]):
            return f"No encuentro el proyecto «{datos['proyecto']}»."
        grafo = self._graph
        if "enfoque" in datos:
            grafo.setEnfoque(datos["enfoque"])
        if "porPapel" in datos:
            grafo.setByRole(datos["porPapel"])
        if "saltos" in datos:
            grafo.setHops(datos["saltos"])
        if datos.get("vista") in {m["id"] for m in MODES}:
            grafo.setMode(datos["vista"])
        if "carpeta" in datos:
            grafo.abrirCarpeta(datos["carpeta"])
        if datos.get("archivo"):
            grafo.select(datos["archivo"])
        if "zoom" in datos and grafo._item is not None:
            grafo._item.poner_camara(datos["zoom"], datos.get("x", 0.0), datos.get("y", 0.0))
        return ""

    @Slot(str, result=str)
    def uiPref(self, key: str) -> str:
        return str(_load_analisis_prefs().get(key, ""))

    @Slot(str, str)
    def setUiPref(self, key: str, value: str) -> None:
        _guardar_pref(key, value)

    @Slot(str, result="QVariantMap")
    def fileInfo(self, path: str) -> dict:
        """La ficha corta de un archivo, para la tarjeta flotante (de un paso del flujo: la de su archivo)."""
        if path.startswith(BARRA_PREFIJO):
            return {}
        if "::" in path:
            sitio = self._graph.ubicarNodo(path)
            ficha = self.fileInfo(sitio["path"])
            if ficha:
                ficha.update(simbolo=path.split("::", 1)[1], linea=sitio["line"], nodo=path)
            return ficha
        view = self.session.view
        row = view.by_path.get(path) if view else None
        if row is None:
            return {}
        return {
            "path": row.path,
            "name": row.name,
            "folder": row.folder,
            "role": row.role.value,
            "roleColor": ROLE_COLORS.get(row.role, "#5E5E66"),
            "lang": row.lang,
            "langIcon": _lang_icon_url(row.lang),
            "proof": row.proof,
            "lines": row.lines,
            "doc": row.doc[:220],
            "usedBy": len(view.graph.used_by(path)),
            "dependsOn": len(view.graph.depends_on(path)),
            "deducidas": _deducidas(view.graph, path),
            "depth": view.depths.get(path, -1),
            "inCycle": path in view.graph.cyclic_nodes,
        }

    def _en_indice(self, path: str):
        """(índice, ruta relativa, cómo devolver rutas) del proyecto de `path` (`Session.vista_de`).

        Las rutas de otro proyecto vuelven enteras: relativas, CODE las abriría en el activo."""
        hallado = self.session.vista_de(path)
        if hallado is None:
            return None, "", lambda p: p
        vista, rel, propia = hallado
        if propia:
            return vista, rel, lambda p: p
        raiz = str(vista.root).replace("\\", "/").rstrip("/")
        return vista, rel, lambda p: f"{raiz}/{p}" if p else p

    @Slot(str, result="QVariantMap")
    def dependientesDe(self, path: str) -> dict:
        """Quién depende de este archivo, para la ruta del editor: se sabe antes de tocarlo."""
        view, rel, fuera = self._en_indice(path)
        if view is None or rel not in view.by_path:
            return {}
        filas = [view.by_path[p] for p in view.graph.used_by(rel) if p in view.by_path]
        filas.sort(key=lambda f: (f.folder, f.name.lower()))
        return {"usedBy": [{"path": fuera(f.path), "name": f.name, "folder": f.folder} for f in filas],
                "dependsOn": len(view.graph.depends_on(rel)),
                "inCycle": rel in view.graph.cyclic_nodes}

    @Slot(str, str, result="QVariantList")
    def lentesDe(self, path: str, texto: str) -> list:
        """Cada declaración que otros archivos usan, con su línea en el texto DE AHORA
        (el índice guarda la del disco, que se mueve en cuanto se escribe encima)."""
        view, rel, _fuera = self._en_indice(path)
        usos = view.symbol_users.get(rel) if view is not None and rel else None
        if not usos:
            return []
        lineas = texto.split("\n")
        out, vistos = [], set()
        for simbolo in symbols_of_text(texto, Path(path).suffix):
            quienes = usos.get(simbolo.name)
            if not quienes or simbolo.name in vistos or not 0 < simbolo.line <= len(lineas):
                continue
            vistos.add(simbolo.name)            # el mismo nombre dos veces (clase y alias): una lente
            linea = lineas[simbolo.line - 1].rstrip()
            tabs = len(linea) - len(linea.lstrip("\t"))
            nombres = sorted(view.by_path[p].name if p in view.by_path else p for p in quienes)
            out.append({"line": simbolo.line, "name": simbolo.name, "col": max(0, linea.find(simbolo.name)),
                        "tabs": tabs, "chars": len(linea) - tabs, "count": len(quienes),
                        "files": nombres[:12]})
        return out

    @Slot(result="QVariantList")
    def cyclesData(self) -> list:
        """Los grupos enredados, con sus conexiones en el orden estable de
        siempre, para recorrerlas paso a paso sin que el orden cambie de
        una vuelta a otra a otra."""
        view = self.session.view
        if view is None:
            return []
        # Una vez por índice: el explorador lo pedía en cada cambio de vista (820 ms en Qt Creator).
        hecho = view.__dict__.get("_ciclos_qml")
        if hecho is not None:
            return hecho
        out = view.__dict__["_ciclos_qml"] = []
        for cycle in view.graph.cycles:
            palabra = reports.palabra_enlace(view, cycle.members)
            edges = []
            for (src, dst), kinds in zip(cycle.edges, cycle.kinds):
                src_row, dst_row = view.by_path.get(src), view.by_path.get(dst)
                edges.append({
                    "src": src, "srcName": src_row.name if src_row else src,
                    "dst": dst, "dstName": dst_row.name if dst_row else dst,
                    "srcColor": ROLE_COLORS.get(src_row.role, "#5E5E66") if src_row else "#5E5E66",
                    "dstColor": ROLE_COLORS.get(dst_row.role, "#5E5E66") if dst_row else "#5E5E66",
                    "byInclude": EdgeKind.INCLUDE in kinds,
                    "bySymbol": EdgeKind.SYMBOL in kinds,
                })
            out.append({"size": cycle.size, "members": list(cycle.members),
                        "edges": edges, "category": cycle.category,
                        "rompe": cycle.category == "circular de #include", "palabra": palabra,
                        "etiqueta": cycle.category.replace("#include", palabra)})
        return out

    #: Un anillo puede traer cientos de archivos —el primero de un cimiento
    #: real, siempre—. Enseñarlos todos como pastillas es ruido, no
    #: información, así que se recorta iguel que en `Bullets`: se dice
    #: cuántos se dejan fuera en vez de esconderlo.
    IMPACT_RING_LIMIT = 24

    @Slot(str, result="QVariantList")
    def impactSteps(self, path: str) -> list:
        """El impacto de tocar `path`, anillo a anillo —quién se entera
        primero, quién después—, con cuántos commits lleva cada archivo
        según git: un anillo grande de archivos que casi nunca cambian
        pesa menos que uno pequeño de archivos que cambian cada semana.
        """
        view = self.session.view
        if view is None or path not in view.by_path:
            return []
        churn = view.churn
        rings = view.graph.rings(path, depth=3)
        out = []
        for distance in sorted(rings):
            members = sorted(rings[distance],
                             key=lambda p: (-churn.get(p, 0), p))
            files = []
            for member in members[:self.IMPACT_RING_LIMIT]:
                row = view.by_path.get(member)
                if row is None:
                    continue
                files.append({
                    "path": member, "name": row.name, "role": row.role.value,
                    "roleColor": ROLE_COLORS.get(row.role, "#5E5E66"),
                    "commits": churn.get(member, 0),
                })
            out.append({
                "distance": distance, "files": files,
                "hidden": max(0, len(members) - self.IMPACT_RING_LIMIT),
            })
        return out

    @Slot(str, result="QVariantList")
    def fileDiagnostics(self, path: str) -> list:
        """Violaciones de capas y ciclos que salen de `path`, con su línea
        —el margen del editor, para no tener que abrir Capas/Ciclos aparte
        a mirar si lo que se acaba de escribir rompe algo—."""
        view, rel, fuera = self._en_indice(path)
        if view is None or not rel:
            return []
        return [_diagnostico(d, fuera) for d in view.file_diagnostics(rel)]

    @Slot(str, str, result="QVariantList")
    def diagnosticosEnVivo(self, path: str, texto: str) -> list:
        """Los avisos del TEXTO del editor (capas, ciclos, `chimera.reglas`), resueltos al momento:
        un `#include` que rompe algo se marca al escribirlo, sin guardar ni reindexar."""
        view, rel, fuera = self._en_indice(path)
        if view is None or not rel:
            return []
        try:
            return [_diagnostico(d, fuera) for d in view.diagnosticos_en_vivo(rel, texto)]
        except Exception:  # noqa: BLE001 — un aviso que falla no puede tumbar el editor
            import traceback
            traceback.print_exc()
            return []

    @Slot(str, result="QVariantList")
    def projectDiagnostics(self) -> list:
        """Cada violación de capas y cada ciclo de TODO el proyecto, no
        sólo del archivo abierto —el panel de «problemas»—."""
        view = self.session.view
        if view is None:
            return []
        return [{"path": d.path, "line": d.line, "kinds": list(d.kinds),
                 "message": d.message, "seguro": d.seguro, "regla": d.regla}
                for d in view.project_diagnostics()]

    @Slot(str, str, result="QVariantList")
    def possibleMethodUses(self, classPath: str, methodName: str) -> list:
        """Usos PROBABLES de un método fuera de su archivo — una
        conjetura, nunca un hecho: ver `references.possible_method_uses`.
        Nunca se ofrece para renombrar, sólo para leer."""
        view, rel, fuera = self._en_indice(classPath)
        if view is None or not rel or not methodName:
            return []
        return [{"path": fuera(r.path), "line": r.line, "text": r.text,
                 "isDefinition": r.is_definition}
                for r in view.possible_method_uses(rel, methodName)]

    @Slot(str, bool, bool, bool, result="QVariantMap")
    def searchText(self, query: str, caseSensitive: bool, wholeWord: bool, regex: bool) -> dict:
        """Búsqueda de texto completo en el proyecto —Mayús+Ctrl+F—. Lee
        todos los archivos del disco, así que se pide con Intro, no en
        cada tecla.  Una regex mal escrita vuelve como `error`, no revienta."""
        view = self.session.view
        if view is None:
            return {"hits": [], "total": 0}
        try:
            hits, total = view.search_text(query, case_sensitive=caseSensitive,
                                           whole_word=wholeWord, regex=regex)
        except PatronInvalido as error:
            return {"hits": [], "total": 0, "error": str(error)}
        return {"hits": [{"path": h.path, "line": h.line, "text": h.text,
                          "spans": [list(t) for t in h.spans]} for h in hits], "total": total}

    # ── git en el editor y reemplazar en el proyecto ───────────────────────
    @Slot(str, str, result="QVariantList")
    def gitLineMarks(self, path: str, text: str) -> list:
        """Las marcas del margen: el texto del editor contra el último commit."""
        absolute = self._resolve_editable_path(path)
        return git_lineas.marcas(absolute, text) if absolute is not None else []

    @Slot(str, result="QVariantMap")
    def gitStatus(self, root: str) -> dict:
        """Rama y estado de cada archivo del repositorio que contiene `root`
        (vacío o sin proyecto: el del proyecto abierto)."""
        carpeta = _local_path(root) if root else (self.session.view.root if self.session.view else None)
        return git_lineas.estado(carpeta) if carpeta is not None else git_lineas.estado("")

    #: (carpeta pedida, estado): llega del hilo de `requestGitStatus`.
    gitStatusReady = Signal(str, "QVariantMap")

    @Slot(str, bool)
    def requestGitStatus(self, root: str, fresh: bool) -> None:
        """`gitStatus` en un hilo: `git status` en un repositorio grande tarda
        lo bastante para notarse si se hace en el de la ventana."""
        import threading

        if fresh:
            git_lineas.olvidar_estado()
        pendientes = self.__dict__.setdefault("_git_en_curso", set())
        if root in pendientes:
            return
        pendientes.add(root)

        def trabajo() -> None:
            try:
                resultado = git_lineas.estado(_local_path(root)) if root else git_lineas.estado("")
            except Exception:  # noqa: BLE001 — un fallo de git nunca tumba el editor
                resultado = {"branch": "", "changes": 0, "files": {}, "folders": {}}
            finally:
                pendientes.discard(root)
            try:
                self.gitStatusReady.emit(root, resultado)
            except RuntimeError:
                pass                                 # la ventana ya se cerró

        threading.Thread(target=trabajo, name="git-status", daemon=True).start()

    def _replace_root(self, root: str) -> Path | None:
        if root:
            return _local_path(root)
        view = self.session.view
        return view.root if view is not None else None

    @Slot(str, str, str, bool, bool, bool, result="QVariantMap")
    def replacePreview(self, root: str, query: str, replacement: str, caseSensitive: bool, wholeWord: bool,
                       regex: bool) -> dict:
        carpeta = self._replace_root(root)
        try:
            salida = reemplazar.buscar(carpeta, query, replacement, caseSensitive, wholeWord, regex=regex) \
                if carpeta else {"hits": [], "total": 0, "files": 0, "truncated": False}
        except PatronInvalido as error:
            salida = {"hits": [], "total": 0, "files": 0, "truncated": False, "error": str(error)}
        salida["root"] = carpeta.as_posix() if carpeta else ""
        return salida

    @Slot(str, str, str, bool, bool, bool, "QVariantList", "QVariantList", result="QVariantMap")
    def replaceApply(self, root: str, query: str, replacement: str, caseSensitive: bool, wholeWord: bool,
                     regex: bool, excluded, skipPaths) -> dict:
        carpeta = self._replace_root(root)
        if carpeta is None:
            return {"files": 0, "count": 0, "changed": [], "skipped": []}
        try:
            resultado = reemplazar.aplicar(carpeta, query, replacement, caseSensitive, wholeWord,
                                           [str(e) for e in excluded], [str(s) for s in skipPaths], regex=regex)
        except PatronInvalido as error:
            return {"files": 0, "count": 0, "changed": [], "skipped": [], "error": str(error)}
        git_lineas.olvidar_estado()
        return resultado

    # ── compilar y ejecutar el proyecto (ver `ui/tareas.py`) ─────────────────
    @Slot(str, bool, result="QVariantMap")
    def tareasProyecto(self, raiz: str, conSugerencia: bool) -> dict:
        """Lo guardado para compilar y ejecutar este proyecto; con `conSugerencia`, también lo que
        se deduce de él (puede preguntar a vswhere: sólo al abrir la configuración)."""
        carpeta = _local_path(raiz) if raiz else None
        if carpeta is None:
            return {"compilar": "", "ejecutar": "", "carpeta": "", "compilarAntes": False, "guardado": False}
        guardado = tareas.leer(carpeta)
        salida = {"compilar": "", "ejecutar": "", "carpeta": "", "compilarAntes": False,
                  **guardado, "guardado": bool(guardado)}
        if conSugerencia:
            salida["sugerido"] = tareas.sugerir(carpeta)
        return salida

    @Slot(str, "QVariantMap")
    def guardarTareas(self, raiz: str, datos) -> None:
        carpeta = _local_path(raiz) if raiz else None
        if carpeta is not None:
            tareas.guardar(carpeta, dict(datos))

    @Slot(str, str, result="QVariantMap")
    def prepararTarea(self, raiz: str, accion: str) -> dict:
        """El programa que lanza la terminal para «compilar» o «ejecutar»: {argv, cwd, comando}."""
        carpeta = _local_path(raiz) if raiz else None
        return tareas.preparar(carpeta, accion) if carpeta is not None else {"error": "sin carpeta"}

    @Slot(str, str, result="QVariantList")
    def erroresDeCompilacion(self, texto: str, carpeta: str) -> list:
        return tareas.errores(texto, carpeta)

    @Slot(result=bool)
    def replaceCanUndo(self) -> bool:
        return reemplazar.puede_deshacer()

    @Slot(result="QVariantMap")
    def replaceUndo(self) -> dict:
        resultado = reemplazar.deshacer()
        git_lineas.olvidar_estado()
        return resultado

    @Slot(str, str, bool, bool, bool, result="QVariantMap")
    def searchFolder(self, root: str, query: str, caseSensitive: bool, wholeWord: bool, regex: bool) -> dict:
        """Buscar texto en una carpeta suelta, sin índice: `searchText` sólo
        conoce proyectos y en modo CODE devolvía siempre cero. Mismo recorrido
        que reemplazar; una fila por línea, como la búsqueda del índice."""
        carpeta = _local_path(root) if root else None
        if carpeta is None or len(query.strip()) < 2:
            return {"hits": [], "total": 0}
        try:
            r = reemplazar.buscar(carpeta, query, "", caseSensitive, wholeWord, limite=3000, regex=regex)
        except PatronInvalido as error:
            return {"hits": [], "total": 0, "error": str(error)}
        por_linea: dict[tuple, dict] = {}
        hits = []
        for h in r["hits"]:
            # Una fila por línea, con dónde casa cada coincidencia (relativo al texto sin sangría).
            clave = (h["path"], h["line"])
            fila = por_linea.get(clave)
            if fila is None:
                fila = por_linea[clave] = {"path": h["path"], "rel": h["rel"], "line": h["line"],
                                           "text": h["text"], "spans": []}
                hits.append(fila)
            fila["spans"].append(h["span"])
        return {"hits": hits[:1000], "total": len(hits)}

    @Slot(str, str, result="QVariantMap")
    def movePlan(self, path: str, newLayer: str) -> dict:
        """Lo que cambiaría al mover `path` a la capa `newLayer`, sin
        tocar nada todavía."""
        view = self.session.view
        if view is None:
            return {"ok": False, "error": "Sin proyecto abierto.",
                    "newPath": "", "rewrites": [], "manual": []}
        plan = view.move_plan(path, newLayer)
        return {"ok": plan.ok, "error": plan.error, "newPath": plan.new_path,
                "rewrites": [{"path": r.path, "line": r.line,
                             "before": r.before, "after": r.after}
                            for r in plan.rewrites],
                "manual": list(plan.manual)}

    @Slot(str, str, result="QVariantMap")
    def applyMove(self, path: str, newLayer: str) -> dict:
        """Mueve el archivo de verdad y reescribe lo que se pueda
        reescribir con confianza. Se recalcula el plan aquí mismo, igual
        que `applyRename` — no se fía del último que vio QML."""
        view = self.session.view
        if view is None:
            return {"ok": False, "error": "Sin proyecto abierto."}
        result = view.apply_move(path, newLayer)
        return {"ok": result.ok, "error": result.error,
                "oldPath": result.old_path, "newPath": result.new_path,
                "changedPaths": list(result.changed_paths),
                "manual": list(result.manual)}


def _file_stamp(path: Path) -> str:
    """Fecha de modificación y tamaño, juntos, como una sola cadena."""
    try:
        info = path.stat()
    except OSError:
        return ""
    return f"{info.st_mtime_ns}:{info.st_size}"


#: El nombre que se enseña en el pie del editor, y lo que escribe al guardar.
_NEWLINES = {"CRLF": "\r\n", "CR": "\r", "LF": "\n"}


def _dominant_newline(raw: str) -> str:
    """Qué convención de salto de línea usa este archivo.

    La MAYORITARIA, no «la primera que aparezca»: un archivo con mezcla no
    tiene una respuesta correcta, y todos los editores resuelven igual —se
    quedan con la que manda y normalizan a ella al guardar—.  Uno sin ningún
    salto (una línea suelta, o vacío) no dice nada, y entonces vale LF, que
    es lo que el editor usa por dentro y no cambia nada al guardarlo.
    """
    crlf = raw.count("\r\n")
    cr = raw.count("\r") - crlf
    lf = raw.count("\n") - crlf
    if crlf and crlf >= cr and crlf >= lf:
        return "CRLF"
    if cr > lf:
        return "CR"
    return "LF"


#: Con qué codificación se leyó cada archivo y si la eligió el usuario a mano («Reabrir con…»).
#: Por ruta y en memoria: un `writeFile` sin codificación no se la cambia, y una elección a mano
#: vale al volver a abrir ese archivo mientras CODE siga abierto.
_CODIFICACION_DE: dict[str, tuple[str, bool]] = {}
_CODIFICACION_TOPE = 400


def _clave_de(absolute: Path) -> str:
    return os.path.normcase(os.path.abspath(absolute))


def _recordar_codificacion(absolute: Path, nombre: str, a_mano: bool = False) -> None:
    if len(_CODIFICACION_DE) >= _CODIFICACION_TOPE:
        _CODIFICACION_DE.pop(next(iter(_CODIFICACION_DE)))
    _CODIFICACION_DE[_clave_de(absolute)] = (nombre, a_mano)


def _decodificar(absolute: Path, crudo: bytes) -> tuple[str, str] | None:
    """(texto, codificación) de los bytes de un archivo, o None si es binario. La que el usuario
    eligió a mano para esa ruta gana mientras los bytes sigan cuadrando con ella."""
    previa = _CODIFICACION_DE.get(_clave_de(absolute))
    if previa and previa[1]:
        try:
            return codificacion.leer_como(crudo, previa[0]), previa[0]
        except ValueError:
            pass
    leido = codificacion.leer(crudo)
    if leido is not None:
        _recordar_codificacion(absolute, leido[1])
    return leido


def _lectura(raw: str, nombre: str, stamp: str) -> dict:
    """La respuesta de `readFile`: el texto ya con `\\n` por dentro y la convención de saltos aparte."""
    return {"ok": True, "text": raw.replace("\r\n", "\n").replace("\r", "\n"), "error": "",
            "newline": _dominant_newline(raw), "stamp": stamp, "encoding": nombre}


def _lectura_fallida(error: str, stamp: str = "") -> dict:
    return {"ok": False, "text": "", "error": error, "newline": "LF", "stamp": stamp,
            "encoding": codificacion.UTF8}


def _local_path(url: str) -> Path | None:
    """QML entrega rutas como `file:///C:/…`; el resto del programa usa rutas."""
    if not url:
        return None
    if url.startswith("file:"):
        return Path(QUrl(url).toLocalFile())
    return Path(url)


def _arg(texto: str) -> str:
    """Un argumento de la línea de órdenes, entre comillas si lleva espacios."""
    return f'"{texto}"' if any(c.isspace() for c in texto) else texto


def _guardar_pref(clave: str, valor: str) -> None:
    """Una preferencia de ANÁLISIS al archivo, sin romperlo si se corta a medias."""
    prefs = _load_analisis_prefs()
    if prefs.get(clave) == valor:
        return
    prefs[clave] = valor
    try:
        _ANALISIS_PREFS_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = _ANALISIS_PREFS_FILE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(prefs, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, _ANALISIS_PREFS_FILE)
    except OSError:
        pass


def _vacio_html(tema: dict, titulo: str, pista: str) -> str:
    """Un informe que aún no tiene de qué hablar: qué es y qué hacer, sin parecer un error."""
    return (f'<p style="margin:0;font-size:{tema["large"] + 2}px;font-weight:600;color:{tema["ink"]}">'
            f'{titulo}</p><p style="margin:8px 0 0 0;color:{tema["ink_faint"]};line-height:145%">{pista}</p>')


def _placeholder(tab: str) -> str:
    labels = {t["id"]: t["label"] for t in TABS}
    return (f"{labels.get(tab, tab).upper()}\n\n"
            "Elige un archivo en la lista o en el grafo para ver este informe.")
