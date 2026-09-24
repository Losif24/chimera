"""
roles.py — qué PAPEL juega cada archivo: gráfico, lógica, datos, almacén…

La tentación es clasificar por carpeta: lo que está en `UI/` es interfaz.  Pero
la carpeta es una intención, no un hecho: en cualquier proyecto con unos meses
encima hay motores viviendo en `UI/` y widgets colados en `Analysis/`.
Clasificar por carpeta repite la mentira que ya cuenta el árbol de directorios.

Aquí se clasifica por PRUEBAS dentro del archivo: qué importa, de qué hereda,
qué métodos define.  Un archivo que incluye `QPainter` y define `paintEvent`
pinta, esté donde esté.  Y cada veredicto guarda las pruebas que lo sostienen,
porque una clasificación que no se puede discutir no se puede corregir.

Los marcadores cubren varios entornos —Qt, GTK, wxWidgets, ImGui, SDL, Win32,
React, .NET, Tkinter— para que esto no sirva sólo en un proyecto Qt.

**El cedazo.**  Cada regla lleva delante una lista de palabras sueltas, y la
regla sólo se ejecuta si alguna aparece en el archivo.  Buscar una palabra
literal en minúsculas es una operación de memoria; ejecutar una expresión
regular es interpretar un autómata.  Como la palabra es condición NECESARIA de
la regla, saltarse la expresión cuando no está no cambia ni un veredicto — sólo
se ahorra el trabajo.  Antes se lanzaban las treinta expresiones contra el
archivo entero pasara lo que pasara, y eso era la quinta parte del indexado.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..model import ROLE_ORDER, Kind, Role

_MAIN = re.compile(
    r'\bint\s+(?:WINAPI\s+)?w?main\s*\(|if\s+__name__\s*==\s*[\'"]__main__[\'"]'
    r'|\bdef\s+main\s*\(|\bfn\s+main\s*\(|\bfunc\s+main\s*\(')
_MAIN_PROBE = ("main",)
#: Un `main` que sólo lanza las pruebas no es el arranque del programa: cada test_*.py contaba como «entrada».
_TEST_RUNNER = re.compile(r'\b(?:unittest|pytest)\.main\s*\(|\bdoctest\.testmod\s*\('
                          r'|\bInitGoogleTest\s*\(|\bCatch::Session\s*\(')
_TEST_PROBE = ("unittest", "pytest", "doctest", "initgoogletest", "catch::session")

_STRUCT_ONLY = re.compile(r'\b(struct|enum)\s+\w+')
_FUNC_BODY = re.compile(r'\)\s*(const\s*)?(noexcept\s*)?\{')
_WORD = re.compile(r'\b([A-Za-z_]\w*)\b')

#: Declarar vocabulario compartido en un lenguaje que no usa cabeceras: un
#: `dataclass`, un `Enum`, un `TypedDict`, un `type`/`interface` de TypeScript,
#: un `record`.  Sin esto, un módulo que sólo declara tipos caía en «otro», que
#: es la única categoría que no orienta a nadie.
_DECLARATIVE = re.compile(
    r'@dataclass'
    r'|\bNamedTuple\b|\bTypedDict\b|\bProtocol\b'
    r'|\bclass\s+\w+\s*\([^)]*\b(?:Enum|IntEnum|StrEnum|Flag)\b[^)]*\)'
    r'|^[ \t]*(?:export\s+)?(?:type|interface)\s+\w+'
    r'|\brecord\s+\w+', re.M)
#: Sin una de estas palabras, `_DECLARATIVE` no puede encajar, y ejecutarla
#: sobre un `.cpp` de tres mil líneas para no encontrar nada es el mismo
#: desperdicio que el cedazo evita en las demás reglas.
_DECLARATIVE_WORDS = ("dataclass", "namedtuple", "typeddict", "protocol",
                      "enum", "flag", "type", "interface", "record", "export")
#: Implementar comportamiento de verdad: una función con nombre y cuerpo.
_BEHAVIOUR = re.compile(
    r'^[ \t]*(?:async\s+)?(?:def|func|fn|function)\s+\w+', re.M)

HEADER_EXTS = frozenset({".h", ".hpp", ".hh", ".hxx"})


@dataclass(frozen=True, slots=True)
class Rule:
    """Una prueba: cuánto pesa, cómo se reconoce y cómo se le explica a alguien.

    Hay dos maneras de reconocerla y la diferencia es de coste, no de estilo:

    - **Por identificador.**  «¿Aparece `paintEvent` en este archivo?» es una
      pregunta sobre el vocabulario, y el vocabulario ya está calculado.  Se
      contesta con una intersección de conjuntos: instantánea y sin volver a
      mirar el texto.
    - **Por forma.**  «¿Hay un `#include` de una cabecera de widgets?» o «¿hay
      una URL?» son preguntas sobre la ESTRUCTURA del texto y no se pueden
      contestar con una lista de palabras.  Ésas sí llevan expresión regular, y
      delante el cedazo de palabras que evita ejecutarla en balde.
    """

    weight: int
    why: str
    tokens: frozenset[str] = frozenset()
    probes: tuple[str, ...] = ()
    pattern: re.Pattern | None = None

    def matches(self, text: str, lowered: str, tokens: frozenset[str]) -> bool:
        if self.tokens and not self.tokens.isdisjoint(tokens):
            return True
        if self.pattern is None:
            return False
        if self.probes and not any(p in lowered for p in self.probes):
            return False
        return self.pattern.search(text) is not None


def _tokens(weight: int, words: str, why: str) -> Rule:
    """Una regla que se contesta mirando el vocabulario del archivo."""
    return Rule(weight, why, tokens=frozenset(words.split()))


def _rule(weight: int, probes: str, pattern: str, why: str,
          flags: int = 0) -> Rule:
    """Una regla que necesita mirar la forma del texto.

    `flags` existe porque olvidarse de `re.MULTILINE` en una expresión anclada
    con `^` la convierte en «al principio del archivo» en vez de «al principio
    de una línea», y entonces no encaja nunca.  Pasó, y el síntoma fue que
    veintinueve de cuarenta y ocho archivos de un proyecto en Python salían
    clasificados como «otro»: la regla de reserva —la que dice «esto define
    comportamiento y nada más»— no llegaba a ejecutarse.
    """
    return Rule(weight, why, probes=tuple(probes.split()),
                pattern=re.compile(pattern, flags))


RULES: dict[Role, tuple[Rule, ...]] = {
    Role.GRAPHIC: (
        _tokens(5, "paintEvent paintGL onPaint OnDraw", "pinta (paintEvent)"),
        _tokens(4, "mousePressEvent mouseMoveEvent mouseReleaseEvent wheelEvent "
                   "keyPressEvent resizeEvent hoverEnterEvent",
                "atiende eventos de ratón o teclado"),
        _rule(4, "qpainter qwidget qdialog qmainwindow qgraphicsview qlabel "
                 "qpushbutton qlayout qvboxlayout qhboxlayout",
              r'#\s*include\s*[<"](QPainter|QWidget|QDialog|QMainWindow|QGraphicsView'
              r'|QLabel|QPushButton|QLayout|QVBoxLayout|QHBoxLayout)',
              "incluye widgets"),
        _rule(4, "qwidget qdialog qmainwindow qframe qgraphicsview qabstractbutton "
                 "qgraphicsitem",
              r'\bpublic\s+(QWidget|QDialog|QMainWindow|QFrame|QGraphicsView'
              r'|QAbstractButton|QGraphicsItem)\b', "hereda de un widget"),
        _rule(3, "gtk/ wx/ imgui sdl windows.h d3d gl/gl",
              r'#\s*include\s*[<"](gtk/|wx/|imgui|SDL|windows\.h|d3d\d|GL/gl)',
              "usa un entorno gráfico"),
        _tokens(2, "QPixmap QPainterPath QBrush QPen QColor QFont QPainter",
                "usa primitivas de dibujo"),
        _tokens(2, "setStyleSheet QGridLayout QToolButton QComboBox QMenu QSplitter",
                "monta interfaz"),
        _rule(5, "pyside pyqt tkinter kivy customtkinter pygame",
              r"from\s+(PySide\d|PyQt\d|tkinter|kivy|customtkinter)"
              r"|import\s+(tkinter|pygame|kivy|customtkinter)",
              "entorno gráfico de Python"),
        _rule(5, "qtquick qtqml qquick qqml quickwidget",
              r"from\s+PySide\d\.Qt(Quick|Qml)|\bQQuick\w+|\bQQml\w+",
              "monta una interfaz declarativa Qt Quick"),
        _rule(4, "react vue svelte angular",
              r"from\s+[\w.]*(react|vue|svelte|@angular)|import\s+React",
              "entorno gráfico web"),
        _tokens(4, "useState useEffect createRoot ReactDOM querySelector "
                   "addEventListener", "monta interfaz web"),
        _rule(4, "system.windows xaml winforms usercontrol",
              r"using\s+System\.Windows|\bXaml\b|\bWinForms\b"
              r"|:\s*(Window|UserControl|Page)\b", "interfaz .NET"),
        _rule(3, "setlayout pack( grid( mainloop( show( exec(",
              r"\b(setLayout|pack\(\)|grid\(\)|mainloop\(\)|show\(\)\s*$|exec\(\))",
              "arranca una ventana"),
        _rule(3, "matplotlib plt. cv2.imshow draw",
              r"\bmatplotlib|plt\.|cv2\.imshow|\bdraw\w*\(", "dibuja"),
    ),
    Role.DATA: (
        _rule(5, "qnetworkaccessmanager qnetworkreply qwebsocket curl httplib cpr/ asio",
              r'#\s*include\s*[<"](QNetworkAccessManager|QNetworkReply|QWebSocket'
              r'|curl|httplib|cpr/|asio)', "abre conexiones de red"),
        _rule(4, "http:// https:// wss:// ws://",
              r'\b(https?://|api\.\w+\.\w+|wss?://)', "apunta a un servicio externo"),
        _rule(4, "requests. httpx aiohttp urllib fetch(",
              r'\b(requests\.(get|post)|httpx\.|aiohttp|urllib\.request|fetch\s*\()',
              "hace peticiones HTTP"),
        _tokens(3, "QJsonDocument QJsonObject nlohmann rapidjson QJsonArray",
                "parsea respuestas"),
        _rule(2, "fetch request poll subscribe onmessage download",
              r'\b(fetch|request|poll|subscribe|onMessage|download)\w*\s*\(',
              "pide datos"),
    ),
    Role.STORE: (
        _rule(5, "qsqldatabase qsqlquery sqlite3 leveldb rocksdb",
              r'#\s*include\s*[<"](QSqlDatabase|QSqlQuery|sqlite3|leveldb|rocksdb)',
              "habla con una base de datos"),
        _tokens(5, "sqlite3 sqlalchemy psycopg psycopg2 pymongo QSqlDatabase",
                "abre una base de datos"),
        _rule(4, "create table insert into select",
              r'\b(CREATE TABLE|INSERT INTO|SELECT .* FROM)\b', "ejecuta SQL"),
        _tokens(3, "QFile ofstream ifstream fopen write_text read_text write_bytes",
                "lee o escribe ficheros"),
        _rule(2, "save load persist serialize deserialize",
              r'\b(save|load|persist|serialize|deserialize)\w*\s*\(',
              "persiste estado"),
    ),
    Role.LOGIC: (
        _rule(3, "compute calculate analyze evaluate update process detect score simulate",
              r'\b(compute|calculate|analyze|evaluate|update|process|detect|score'
              r'|simulate)\w*\s*\(', "calcula"),
        _rule(2, "cmath numeric algorithm vector deque map",
              r'#\s*include\s*[<"](cmath|numeric|algorithm|vector|deque|map)',
              "trabaja con números y colecciones"),
        _tokens(2, "Engine Analyzer Calculator Simulator Detector Filter Model "
                   "Solver Estimator Scorer Builder Resolver Planner Scheduler",
                "se nombra como un motor"),
        _rule(3, "import math import statistics numpy from collections heapq bisect",
              r"^[ 	]*(?:from|import)\s+(math|statistics|numpy|itertools|heapq"
              r"|bisect|functools|decimal|fractions|random)",
              "trabaja con números, colecciones y algoritmos", re.M),
        _tokens(2, "sorted reversed enumerate accumulate reduce heappush bisect_right "
                   "defaultdict deque Counter", "recorre y ordena datos"),
        # Peso 1: sólo gana cuando NO hay ninguna otra señal.  Un archivo que
        # define comportamiento y nada más es lógica por descarte, y decirlo así
        # es más útil que un «otro» que no orienta a nadie.
        _rule(1, "def class func fun function",
              r"^[ 	]*(?:async\s+)?(def|class|func|fn|fun|function)\s+\w+",
              "define comportamiento y ninguna otra señal", re.M),
    ),
}

#: Bases que delatan un componente visual sin necesidad de mirar el texto.
_UI_BASES = ("QWidget", "QDialog", "QMainWindow", "QFrame", "QGraphicsView",
             "QGraphicsItem", "QAbstractButton", "QQuickItem", "QQuickPaintedItem",
             "Component", "Window", "UserControl", "View", "Activity", "Fragment",
             "StatelessWidget", "StatefulWidget", "UIView", "UIViewController")


@dataclass(frozen=True, slots=True)
class Verdict:
    """El veredicto y las pruebas que lo sostienen."""

    role: Role
    proof: tuple[str, ...]
    scores: dict[Role, int]

    @property
    def proof_text(self) -> str:
        return " · ".join(self.proof)

    @property
    def margin(self) -> int:
        """Cuánto le saca el ganador al segundo.

        Un margen de cero es un empate resuelto por orden de prioridad: la
        clasificación es correcta pero débil, y merece decirse en vez de
        presentarse con la misma seguridad que un veredicto de cinco a cero.
        """
        if len(self.scores) < 2:
            return self.scores.get(self.role, 0)
        best, second = sorted(self.scores.values(), reverse=True)[:2]
        return best - second


def classify(text: str, kind: Kind, ext: str, bases: tuple[str, ...] = (),
             tokens: frozenset[str] | None = None) -> Verdict:
    """El papel de un archivo, con las pruebas que lo sostienen.

    `tokens` es el vocabulario del archivo.  Se pide de fuera porque el escáner
    ya lo tiene calculado y volver a sacarlo aquí sería recorrer el archivo una
    segunda vez para averiguar lo mismo.
    """
    if kind is Kind.BUILD:
        return Verdict(Role.BUILD, ("archivo del sistema de compilación",), {})

    if tokens is None:
        tokens = frozenset(_WORD.findall(text))

    lowered = text.lower()

    if ext == ".qml":
        # QML es el lenguaje de la interfaz: hasta su lógica es lógica de pantalla.
        return Verdict(Role.GRAPHIC, ("declara interfaz en QML",), {Role.GRAPHIC: 10})

    if any(p in lowered for p in _MAIN_PROBE) and _MAIN.search(text) \
            and not (any(p in lowered for p in _TEST_PROBE) and _TEST_RUNNER.search(text)):
        return Verdict(Role.ENTRY,
                       ("define punto de entrada main(): es el arranque del programa",),
                       {Role.ENTRY: 10})

    scores: dict[Role, int] = {}
    proof: dict[Role, list[str]] = {}

    for role, rules in RULES.items():
        for rule in rules:
            if rule.matches(text, lowered, tokens):
                scores[role] = scores.get(role, 0) + rule.weight
                proof.setdefault(role, []).append(rule.why)

    # ── Herencia: una prueba estructural, más fiable que cualquier regex ────
    for base in bases:
        if base in _UI_BASES:
            scores[Role.GRAPHIC] = scores.get(Role.GRAPHIC, 0) + 4
            proof.setdefault(Role.GRAPHIC, []).append(f"hereda de {base}")
            break

    # ── TIPOS: lo que declara y no hace ─────────────────────────────────────
    # Un archivo de tipos se reconoce por lo que NO tiene: cuerpos de función.
    # Si declara vocabulario y apenas implementa nada, es vocabulario COMPARTIDO
    # — y eso importa, porque un cambio ahí toca a todo el que lo hable.
    #
    # La prueba estaba atada a las cabeceras de C++, así que un módulo de Python
    # que sólo declara `dataclass` y `Enum` no era «tipos» sino «otro»: la única
    # categoría que no orienta a nadie.
    # Contar los cuerpos de función cuesta una pasada por el archivo entero, y
    # sólo sirve para decidir un empate que ni siquiera se plantea si no hay
    # declaraciones que contar.  Se mira lo barato primero.
    if ext in HEADER_EXTS:
        decls = len(_STRUCT_ONLY.findall(text))
        bodies = len(_FUNC_BODY.findall(text)) if decls >= 2 else 0
        if decls >= 2 and bodies <= max(3, decls // 2):
            scores[Role.TYPES] = scores.get(Role.TYPES, 0) + 4 + decls
            proof.setdefault(Role.TYPES, []).append(
                f"{decls} structs o enums y casi nada implementado")
    else:
        # La misma idea donde no hay cabeceras: mucho vocabulario declarado y
        # poco comportamiento escrito.  Antes esta prueba sólo miraba archivos
        # `.h`, así que un módulo de Python entero de `dataclass` no era «tipos».
        decls = len(_DECLARATIVE.findall(text)) \
            if any(w in lowered for w in _DECLARATIVE_WORDS) else 0
        bodies = len(_BEHAVIOUR.findall(text)) if decls >= 2 else 0
        if decls >= 2 and bodies <= max(2, decls):
            scores[Role.TYPES] = scores.get(Role.TYPES, 0) + 3 + decls
            proof.setdefault(Role.TYPES, []).append(
                f"{decls} declaraciones de tipo y casi nada de comportamiento")

    if not scores:
        return Verdict(Role.OTHER, ("sin señales claras",), {})

    # El desempate sigue el orden de prioridad declarado, no el del enum: son
    # dos cosas distintas y confundirlas cambiaba silenciosamente el veredicto
    # de los archivos donde `tipos` y `lógica` empatan.
    rank = {role: i for i, role in enumerate(ROLE_ORDER)}
    best = max(scores, key=lambda r: (scores[r], -rank[r]))
    return Verdict(best, tuple(proof.get(best, [])[:3]), scores)
