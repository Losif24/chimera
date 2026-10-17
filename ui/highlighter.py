"""
highlighter.py — el color de un archivo de código, mientras se edita.

No reinventa qué es un comentario o una cadena en cada lenguaje: eso ya lo
sabe `core/langs` —lo necesita para no leer símbolos dentro de un comentario
al indexar— y su `LanguageSpec.mask` reconoce las dos cosas de un lenguaje
en una sola pasada.  Aquí sólo se le suma una lista de palabras clave por
lenguaje, que es lo único que el indexador nunca necesitó saber.

**Por qué `QSyntaxHighlighter` y no HTML a mano.**  Un editor de verdad
escribe letra a letra; recalcular el documento entero como texto enriquecido
en cada tecla reinicia el cursor a la primera posición y borra el historial
de deshacer — se puede escribir, pero no se puede editar.  `QSyntaxHighlighter`
colorea bloque a bloque sobre el documento que ya está ahí: el cursor y el
deshacer no se enteran de que existe.

**Por qué el flujo de control es su propia categoría.**  Pedido tal cual:
poder elegir el color de `if`/`else`/los condicionales por separado del
resto de palabras clave.  `def`/`class`/`import` dicen qué existe;
`if`/`for`/`while`/`return` dicen por dónde pasa la ejecución — son dos
preguntas distintas, y de fábrica llevan colores distintos para que se note
la diferencia sin tener que ir a personalizar nada.
"""
from __future__ import annotations

import re

from PySide6.QtCore import Property, QObject, Slot
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QSyntaxHighlighter, QTextBlockFormat,
                           QTextCharFormat, QTextCursor)
from PySide6.QtQml import QmlElement
from PySide6.QtQuick import QQuickTextDocument

from ..core.langs.definitions import REGISTRY
from ..render.theme import RAINBOW, THEME

QML_IMPORT_NAME = "chimera"
QML_IMPORT_MAJOR_VERSION = 1

#: Unas cuantas palabras por lenguaje, no un lexer completo.  El objetivo es
#: que un archivo se reconozca de un vistazo —dónde está el flujo de
#: control, dónde una declaración—, no un análisis sintáctico de verdad.
_KEYWORDS: dict[str, tuple[str, ...]] = {
    "Python": (
        "and as assert async await break class continue def del elif else "
        "except finally for from global if import in is lambda nonlocal "
        "not or pass raise return try while with yield None True False self"
    ).split(),
    "C/C++": (
        "alignas alignof auto bool break case catch char class const "
        "constexpr continue decltype default delete do double else enum "
        "explicit export extern false float for friend goto if inline int "
        "long mutable namespace new noexcept nullptr operator private "
        "protected public register return short signed sizeof static "
        "static_assert struct switch template this throw true try "
        "typedef typename union unsigned using virtual void volatile "
        "while override final constinit consteval"
    ).split(),
    "C#": (
        "abstract as base bool break byte case catch char checked class "
        "const continue decimal default delegate do double else enum event "
        "explicit extern false finally fixed float for foreach goto if "
        "implicit in int interface internal is lock long namespace new "
        "null object operator out override params private protected public "
        "readonly ref return sbyte sealed short sizeof stackalloc static "
        "string struct switch this throw true try typeof uint ulong "
        "unchecked unsafe ushort using var virtual void volatile while var"
    ).split(),
    "JavaScript/TypeScript": (
        "async await break case catch class const continue debugger "
        "default delete do else enum export extends false finally for "
        "from function get if implements import in instanceof interface "
        "let new null of package private protected public return set "
        "static super switch this throw true try type typeof undefined "
        "var void while with yield as namespace declare readonly"
    ).split(),
    "Java/Kotlin": (
        "abstract assert boolean break byte case catch char class const "
        "continue default do double else enum extends final finally float "
        "for fun goto if implements import in instanceof int interface is "
        "long native new null object override package private protected "
        "public return short static super switch synchronized this throw "
        "throws transient true false try val var void volatile when while"
    ).split(),
    "Go": (
        "break case chan const continue default defer else fallthrough "
        "for func go goto if import interface map package range return "
        "select struct switch type var true false nil iota"
    ).split(),
    "Rust": (
        "as async await break const continue crate dyn else enum extern "
        "false fn for if impl in let loop match mod move mut pub ref "
        "return self Self static struct super trait true type unsafe use "
        "where while"
    ).split(),
    "Swift": (
        "associatedtype class deinit enum extension func import init "
        "inout internal let open operator private protocol public rethrows "
        "static struct subscript typealias var break case continue "
        "default defer do else fallthrough for guard if in repeat return "
        "switch where while as false is nil self Self super true try"
    ).split(),
    "Dart": (
        "abstract as assert async await break case catch class const "
        "continue default deferred do dynamic else enum export extends "
        "extension external factory false final finally for function get "
        "if implements import in interface is library mixin new null on "
        "operator part rethrow return set show static super switch sync "
        "this throw true try typedef var void while with yield"
    ).split(),
    "PHP": (
        "abstract and array as break callable case catch class clone "
        "const continue declare default do echo else elseif empty "
        "enddeclare endfor endforeach endif endswitch endwhile extends "
        "final finally fn for foreach function global goto if implements "
        "include include_once instanceof insteadof interface isset list "
        "namespace new or print private protected public require "
        "require_once return static switch throw trait try unset use var "
        "while xor yield true false null"
    ).split(),
    "Ruby": (
        "begin break case class def defined? do else elsif end ensure "
        "false for if in module next nil not or redo rescue retry return "
        "self super then true undef unless until when while yield"
    ).split(),
    # QML: lo declarativo (property, signal, component…) y el JavaScript de dentro.
    "QML": (
        "import as pragma property readonly required default alias signal "
        "component function var let const if else for while do switch case "
        "break continue return try catch finally new delete typeof "
        "instanceof in of true false null undefined this parent"
    ).split(),
    # Shell: las palabras de control y las órdenes internas más usadas.
    "Shell": (
        "if then else elif fi for while until do done case esac in function "
        "select return break continue exit echo printf read cd export local "
        "readonly declare unset source set shift trap exec eval test true false"
    ).split(),
    # R (Chimera R y los .R de CODE): las reservadas y las constantes del lenguaje.
    "R": (
        "function return if else repeat while for in next break TRUE FALSE T F NULL Inf NaN NA "
        "NA_integer_ NA_real_ NA_character_ NA_complex_ library require source invisible stop warning"
    ).split(),
    # SQL (Chimera DB y los .sql de CODE): se reconocen sin mirar mayúsculas.
    "SQL": (
        "select from where and or not in is null like glob between exists as on join left right "
        "inner outer full cross natural using group by order having limit offset asc desc distinct "
        "all union intersect except insert into values update set delete replace create table view "
        "index trigger unique primary key foreign references default check constraint drop alter "
        "add column rename to if with recursive begin commit rollback transaction savepoint release "
        "pragma explain query plan vacuum analyze attach detach database collate autoincrement "
        "without rowid strict returning conflict do nothing cast true false integer int text real "
        "blob numeric varchar char boolean date datetime timestamp filter over partition window rows "
        "range temp temporary virtual case when then else end"
    ).split(),
}

#: El subconjunto de arriba que decide POR DÓNDE pasa la ejecución —el
#: "flujo de control" en el sentido estricto—, para pintarlo con su propio
#: color en vez de mezclarlo con `def`/`class`/`import` y compañía.
_CONDITIONALS: dict[str, tuple[str, ...]] = {
    "Python": "if elif else for while break continue return match case try except finally with".split(),
    "C/C++": "if else for while switch case break continue return do goto try catch".split(),
    "C#": "if else for foreach while switch case break continue return do goto try catch".split(),
    "JavaScript/TypeScript": "if else for while switch case break continue return do try catch".split(),
    "Java/Kotlin": "if else for while switch case break continue return do try catch when".split(),
    "Go": "if else for switch case break continue return fallthrough select goto".split(),
    "Rust": "if else for while loop match break continue return".split(),
    "Swift": "if else for while switch case break continue return guard repeat fallthrough".split(),
    "Dart": "if else for while switch case break continue return do rethrow".split(),
    "PHP": "if else elseif for foreach while switch case break continue return do try catch".split(),
    "Ruby": "if else elsif for while until case when break next redo retry return unless".split(),
    "Shell": "if then else elif fi for while until do done case esac select return break continue exit".split(),
    "QML": "if else for while do switch case break continue return try catch finally".split(),
    "SQL": "case when then else end".split(),
    "R": "if else repeat while for next break return stop".split(),
}


def _format(color: str, *, bold: bool = False) -> QTextCharFormat:
    fmt = QTextCharFormat()
    fmt.setForeground(QColor(color))
    if bold:
        fmt.setFontWeight(QFont.DemiBold)
    return fmt


def _indent_color(color: str, alpha: int) -> str:
    """Un peldaño del arcoíris como `#AARRGGBB`, el formato que QML entiende."""
    tint = QColor(color)
    tint.setAlpha(alpha)
    return tint.name(QColor.NameFormat.HexArgb)


def _pattern(words: tuple[str, ...], flags: int = 0) -> re.Pattern | None:
    if not words:
        return None
    # `?` al final de una palabra (Ruby: `defined?`) es literal, no un
    # cuantificador: hay que escapar cada palabra, no pegarlas tal cual.
    return re.compile(r"\b(?:" + "|".join(re.escape(w) for w in words) + r")\b", flags)


@QmlElement
class CodeHighlighter(QSyntaxHighlighter):
    """Se declara como hijo de un `TextArea` en QML y se le pasan dos cosas:
    `textDocument` (el del propio `TextArea`) y `language` (el que ya
    detectó el indexador para ese archivo).

    Los cinco colores —condicionales, otras palabras clave, comentarios,
    cadenas, números— son propiedades QML de verdad, no una paleta fija:
    `CodeEditor.qml` los lee de `app.editorColors()` al abrir y los deja
    cambiar en caliente desde el panel de personalización, sin tener que
    cerrar y volver a abrir el archivo para verlo.
    """

    _NUMBER = re.compile(r"\b0[xXbBoO]?[0-9a-fA-F]+\b|\b\d+\.?\d*(?:[eE][+-]?\d+)?\b")

    #: Un identificador justo antes de un paréntesis abierto es una llamada
    #: o una definición en CUALQUIERA de los lenguajes que se soportan aquí
    #: —`nombre(` se escribe igual en Python, C++, Java, JS, Go, Rust...—,
    #: así que esta no necesita una lista por lenguaje como `_KEYWORDS`.
    _CALL = re.compile(r"\b([A-Za-z_]\w*)\s*(?=\()")
    #: Lo mismo con `@decorador`: Python, Java, Kotlin, Dart y algunos
    #: frameworks de JS lo escriben igual. En C/C++/Go/Rust simplemente no
    #: aparece nunca un `@`, así que aquí no encuentra nada y no hace daño.
    _DECORATOR = re.compile(r"@[A-Za-z_]\w*")

    #: Cuántos espacios hace un nivel de sangría.  El mismo `_indentUnit` que
    #: usa `EditorPane.qml` al tabular: si los dos no coincidieran, el color
    #: cambiaría a mitad de un nivel y el efecto diría una mentira sobre la
    #: estructura del archivo.  Un tabulador cuenta como un nivel entero, mida
    #: lo que mida en pantalla.
    _INDENT_WIDTH = 4
    #: Cuánto se ve cada peldaño.
    #:
    #: 0x42 (26 %) hacía losas: el código quedaba encima de una escalera de
    #: color y las losas se leían antes que la línea.  0x1C (11 %) apaga los
    #: ocho colores hasta que parecen el mismo gris.  0x30 es un 19 %, y el
    #: efecto se ve sin ganarle a la letra.
    #:
    #: Lo que de verdad arregló el «se ve como una mancha marrón» no fue el
    #: alfa sino el ORDEN de los colores —ver `RAINBOW` en `render/theme.py`—,
    #: que además es gratis.
    #:
    #: Como fondo de carácter costaba ~1,3 s por fotograma en un archivo de
    #: 17.248 líneas (el editor dibuja el documento entero); pintado desde
    #: `indentGuides` sólo existe para las líneas que se ven.
    #: Ahora sólo tiñe el hilo de UN píxel del bloque del cursor (el resto
    #: de guías son grises casi invisibles): con un 19 % no se veía.
    _INDENT_ALPHA = 0x99

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._language = ""
        self._keywords: re.Pattern | None = None
        self._conditionals: re.Pattern | None = None
        self._spec = None
        # Colores tomados del propio tema por defecto: un editor con una
        # paleta ajena al resto de la ventana se ve como una herramienta
        # prestada, no como parte del programa. `accentColor` es la
        # excepción a propósito: el flujo de control se quiere distinto de
        # las palabras clave normales desde el primer vistazo. Función y
        # decorador toman los mismos dos colores que ya identifican los
        # papeles TYPES y DATA en el propio grafo —no son colores nuevos
        # inventados aquí, son los que la ventana ya usa para otra cosa.
        self._comment_hex = THEME.palette.positive
        self._string_hex = THEME.palette.warning
        self._keyword_hex = THEME.palette.info
        self._conditional_hex = THEME.palette.accent
        self._number_hex = THEME.palette.danger
        self._function_hex = "#B388FF"
        self._decorator_hex = "#E04A9B"
        self._comment = _format(self._comment_hex)
        self._string = _format(self._string_hex)
        self._keyword = _format(self._keyword_hex, bold=True)
        self._conditional = _format(self._conditional_hex, bold=True)
        self._number = _format(self._number_hex)
        self._function = _format(self._function_hex)
        self._decorator = _format(self._decorator_hex)
        self._markdown = False
        self._md_bold = _format(THEME.palette.ink, bold=True)
        self._md_url = _format(THEME.palette.info)

        # El arcoíris de sangría, con los ocho colores que la ventana YA usa
        # para distinguir carpetas en el grafo —ni uno nuevo inventado para
        # esto, y por eso el editor sigue pareciendo parte del mismo
        # programa—, en el orden de `RAINBOW`: coral, verde, morado, naranja,
        # turquesa, rosa, oliva, azul.  Dos niveles seguidos caen en lados
        # opuestos del círculo de color, que es lo que hace que se distingan
        # pegados uno al otro (el porqué, en `render/theme.py`).
        #
        # Se construyen una vez —no dependen del archivo ni del fotograma— y
        # se recorren en círculo: el noveno nivel vuelve al coral.
        self._indent_rainbow = True
        self._indent_width = self._INDENT_WIDTH
        self._indent_colors = [_indent_color(c, self._INDENT_ALPHA) for c in RAINBOW]

        #: Mientras se carga un archivo no se colorea: lo hace la pasada del interlineado, que
        #: llega justo detrás (ver `pausar`).
        self._pausado = False

    #: Abrir era colorear el archivo DOS veces: al poner el texto y al poner el interlineado
    #: (cada uno re-procesa el documento entero). Con la primera en pausa, una sola, y dentro
    #: del mismo cambio (Qt maqueta de una vez; un bloque suelto le cuesta ~11 ms de maquetar).
    @Slot(bool)
    def pausar(self, pausa: bool) -> None:
        self._pausado = pausa

    def _previo(self) -> int:
        return self.previousBlockState()

    def _estado(self, real: int) -> None:
        self.setCurrentBlockState(real)

    # ── propiedades QML ─────────────────────────────────────────────────────
    def _set_document(self, doc: QQuickTextDocument | None) -> None:
        self.setDocument(doc.textDocument() if doc is not None else None)

    textDocument = Property(QObject, fset=_set_document)

    #: El interlineado del editor, en porcentaje del tamaño de letra.
    _LINE_HEIGHT = 140.0

    def _get_line_spacing(self) -> float:
        return self.__dict__.get("_espacio", self._LINE_HEIGHT)

    def _set_line_spacing(self, valor: float) -> None:
        """Interlineado en % del alto de la letra (CODE usa uno más prieto)."""
        self._espacio = float(valor) if valor and valor > 50 else self._LINE_HEIGHT
        if self.document() is not None and not self.document().isEmpty():
            self.applyLineSpacing()

    lineSpacing = Property(float, _get_line_spacing, _set_line_spacing)

    def _spacing(self) -> QTextBlockFormat:
        fmt = QTextBlockFormat()
        fmt.setLineHeight(
            self._get_line_spacing(),
            QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
        return fmt

    @Slot(str)
    def loadText(self, text: str) -> None:
        """Llena el documento CON el interlineado ya puesto, de una vez.

        Abrir un archivo se hacía en dos tiempos —`editor.text = …` y después
        `applyLineSpacing()` sobre las líneas ya colocadas—, y cada tiempo
        obliga al editor a maquetar el documento entero.  Con un archivo de
        diecisiete mil líneas eso son dos maquetaciones completas: medido,
        7,8 s de los que 2,8 los pagaba la segunda pasada, que no añade una
        sola letra.

        Un bloque nuevo insertado con el cursor hereda el formato de párrafo
        del bloque donde está el cursor.  Así que basta con ponerle el
        interlineado al documento vacío y escribir el texto detrás: sale con
        el mismo resultado exacto y una sola maquetación.  Medido en el mismo
        archivo, 4,8 s en vez de 7,8.

        Con el deshacer apagado a propósito: abrir un archivo no es una
        edición, y sin esto el primer Ctrl+Z deshacía la carga en vez de lo
        primero que se hubiera escrito.

        CODE ya NO carga así (24/09, ver `EditorPane._cargarTexto`): tras
        escribir el archivo con un cursor, el TextEdit de Qt repintaba el
        documento entero en cada tecla (743 ms en 20.000 líneas; por
        `editor.text` y el interlineado después, 25). Aquellos 7,8 s de dos
        maquetaciones venían del ancho atado a `implicitWidth`, ya quitado.
        """
        document = self.document()
        if document is None:
            return
        document.setUndoRedoEnabled(False)
        document.clear()
        cursor = QTextCursor(document)
        cursor.mergeBlockFormat(self._spacing())
        cursor.insertText(text)
        document.setUndoRedoEnabled(True)

    @Slot()
    def applyLineSpacing(self) -> None:
        """El espacio entre líneas, sin `TextEdit.lineHeight`.

        Esa propiedad —y `lineHeightMode`— no existen en QML en este
        PySide6: se comprobó a mano, «Cannot assign to non-existent
        property» para las dos. Aquí se pone directo sobre el
        `QTextDocument` de debajo, con `QTextBlockFormat`, que sí es una
        API real y estable. Proporcional al tamaño de letra —no en
        píxeles fijos— para que siga viéndose bien si el zoom cambia el
        tamaño más tarde, sin tener que reaplicar esto en cada paso.

        Es también la segunda mitad de ABRIR un archivo en CODE: el texto va
        por `editor.text` y esto detrás (ver `EditorPane._cargarTexto` y el
        porqué en `loadText`).  Con el deshacer apagado un instante: si no,
        pulsar Ctrl+Z justo después deshace ESTO, no la edición de verdad.
        """
        document = self.document()
        if document is None:
            return
        document.setUndoRedoEnabled(False)
        cursor = QTextCursor(document)
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.mergeBlockFormat(self._spacing())
        document.setUndoRedoEnabled(True)

    def _get_indent_rainbow(self) -> bool:
        return self._indent_rainbow

    def _set_indent_rainbow(self, value: bool) -> None:
        if value == self._indent_rainbow:
            return
        self._indent_rainbow = value

    indentRainbow = Property(bool, _get_indent_rainbow, _set_indent_rainbow)

    def _get_indent_width(self) -> int:
        return self._indent_width

    def _set_indent_width(self, value: int) -> None:
        self._indent_width = max(1, min(int(value), 16))

    #: De a cuántos espacios es un nivel de sangría en ESTE archivo (las guías caen en cada nivel).
    indentWidth = Property(int, _get_indent_width, _set_indent_width)

    def _get_language(self) -> str:
        return self._language

    def _set_language(self, value: str) -> None:
        if value == self._language:
            return
        self._language = value
        conditionals = set(_CONDITIONALS.get(value, ()))
        words = _KEYWORDS.get(value, ())
        # SQL no distingue mayúsculas: `select` y `SELECT` son la misma palabra.
        flags = re.IGNORECASE if value == "SQL" else 0
        self._keywords = _pattern(tuple(w for w in words if w not in conditionals), flags)
        self._conditionals = _pattern(tuple(conditionals), flags)
        self._spec = next((s for s in REGISTRY if s.name == value), None)
        self._markdown = value == "Markdown"
        self.rehighlight()

    language = Property(str, _get_language, _set_language)

    # Cinco colores personalizables, cinco pares getter/setter del mismo
    # patrón: guardan el hex tal cual (para devolverlo a QML sin más) y
    # reconstruyen el `QTextCharFormat` que de verdad pinta al asignarse.
    def _get_conditional_color(self) -> str:
        return self._conditional_hex

    def _set_conditional_color(self, value: str) -> None:
        if value == self._conditional_hex:
            return
        self._conditional_hex = value
        self._conditional = _format(value, bold=True)
        self.rehighlight()

    conditionalColor = Property(str, _get_conditional_color, _set_conditional_color)

    def _get_keyword_color(self) -> str:
        return self._keyword_hex

    def _set_keyword_color(self, value: str) -> None:
        if value == self._keyword_hex:
            return
        self._keyword_hex = value
        self._keyword = _format(value, bold=True)
        self.rehighlight()

    keywordColor = Property(str, _get_keyword_color, _set_keyword_color)

    def _get_comment_color(self) -> str:
        return self._comment_hex

    def _set_comment_color(self, value: str) -> None:
        if value == self._comment_hex:
            return
        self._comment_hex = value
        self._comment = _format(value)
        self.rehighlight()

    commentColor = Property(str, _get_comment_color, _set_comment_color)

    def _get_string_color(self) -> str:
        return self._string_hex

    def _set_string_color(self, value: str) -> None:
        if value == self._string_hex:
            return
        self._string_hex = value
        self._string = _format(value)
        self.rehighlight()

    stringColor = Property(str, _get_string_color, _set_string_color)

    def _get_number_color(self) -> str:
        return self._number_hex

    def _set_number_color(self, value: str) -> None:
        if value == self._number_hex:
            return
        self._number_hex = value
        self._number = _format(value)
        self.rehighlight()

    numberColor = Property(str, _get_number_color, _set_number_color)

    def _get_function_color(self) -> str:
        return self._function_hex

    def _set_function_color(self, value: str) -> None:
        if value == self._function_hex:
            return
        self._function_hex = value
        self._function = _format(value)
        self.rehighlight()

    functionColor = Property(str, _get_function_color, _set_function_color)

    def _get_decorator_color(self) -> str:
        return self._decorator_hex

    def _set_decorator_color(self, value: str) -> None:
        if value == self._decorator_hex:
            return
        self._decorator_hex = value
        self._decorator = _format(value)
        self.rehighlight()

    decoratorColor = Property(str, _get_decorator_color, _set_decorator_color)

    def _classify(self, token: str, spec) -> QTextCharFormat:
        if spec.block and token.startswith(spec.block[0]):
            return self._comment
        if spec.line_comment and token.startswith(spec.line_comment):
            return self._comment
        return self._string

    # ── el color en sí ──────────────────────────────────────────────────────
    #: Un comentario de bloque o una cadena triple pueden seguir abiertos
    #: varias líneas después de donde empezaron —un docstring de diez
    #: líneas es lo normal, no la excepción—.  `QSyntaxHighlighter` pinta
    #: un bloque (una línea) cada vez y no se acuerda de la anterior por su
    #: cuenta: por eso el estado de «sigo dentro de X» se guarda a mano con
    #: `setCurrentBlockState` y se recoge con `previousBlockState` en la
    #: siguiente vuelta. Sin esto, sólo la primera línea de cada docstring
    #: salía coloreada y el resto se leía como código normal.
    def _indent_segments(self, block, metrics: QFontMetricsF) -> list | None:
        """Los peldaños de sangría de una línea como `[(x, ancho)]` en píxeles,
        o `None` si la línea está vacía o es sólo blanco.

        Las x salen de la maquetación real del bloque (`cursorToX`), así que
        un tabulador cae donde lo pinta el editor; sin maquetación todavía,
        se cuentan espacios con la métrica de la fuente."""
        text = block.text()
        stop = len(text) - len(text.lstrip(" \t"))
        if stop == len(text):
            return None
        layout = block.layout()
        line = layout.lineAt(0) if layout is not None and layout.lineCount() > 0 else None
        space = metrics.horizontalAdvance(" ")

        def x_at(pos: int) -> float:
            return line.cursorToX(pos)[0] if line is not None else pos * space

        out = []
        pos = 0
        while pos < stop:
            step = 1 if text[pos] == "\t" else min(self._indent_width, stop - pos)
            start = x_at(pos)
            out.append((start, x_at(pos + step) - start))
            pos += step
        return out

    @Slot(int, int, result="QVariantList")
    def indentGuides(self, first_line: int, count: int) -> list:
        """Las guías de las líneas `first_line` (desde 1) a `first_line + count - 1`,
        sin nada plegado: fila y línea coinciden (ver `indentGuidesRows`)."""
        doc = self.document()
        if doc is None:
            return []
        start = max(0, first_line - 1)
        end = min(doc.blockCount(), start + count)
        return self.indentGuidesRows([{"row": n + 1, "line": n + 1} for n in range(start, end)])

    @Slot("QVariantList", result="QVariantList")
    def indentGuidesRows(self, filas) -> list:
        """Las guías como columnas verticales continuas, por FILAS en pantalla.

        Antes era un fondo de CARÁCTER: sólo cubría el alto de la letra, así
        que el interlineado dejaba una raya negra entre fila y fila, y una
        línea vacía cortaba la columna.  Ahora `EditorPane` pinta un
        rectángulo por tramo, del paso de línea entero.  Una línea en blanco
        toma los niveles comunes a la de arriba y la de abajo, como VS Code.

        `filas` = `[{row, line}]` (lo que da `EditorTools.rows`): con bloques
        plegados la línea salta pero la fila no, y el tramo sigue entero.
        Devuelve `[{x, w, line, rows, level, color}]`, con `line` = la fila
        donde empieza el tramo."""
        doc = self.document()
        if doc is None or not self._indent_rainbow or not filas:
            return []
        total = doc.blockCount()
        metrics = QFontMetricsF(doc.defaultFont())
        cache: dict[int, list | None] = {}

        def segs(n: int) -> list | None:
            if n not in cache:
                cache[n] = self._indent_segments(doc.findBlockByNumber(n), metrics)
            return cache[n]

        def neighbour(n: int, direction: int) -> list:
            # Hasta 400 líneas: más allá, un bloque en blanco tan largo no
            # tiene columna que continuar.
            for _ in range(400):
                n += direction
                if n < 0 or n >= total:
                    return []
                found = segs(n)
                if found is not None:
                    return found
            return []

        runs: list[dict] = []
        open_runs: dict[int, dict] = {}
        anterior = None
        for fila in filas:
            n, row = int(fila["line"]) - 1, int(fila["row"])
            if n < 0 or n >= total:
                continue
            if anterior is not None and row != anterior + 1:
                runs.extend(open_runs.values())
                open_runs = {}
            anterior = row
            own = segs(n)
            if own is None:
                above, below = neighbour(n, -1), neighbour(n, 1)
                own = (above or below)[:min(len(above), len(below))]
            for level in list(open_runs):
                if level >= len(own):
                    runs.append(open_runs.pop(level))
            for level, (x, w) in enumerate(own):
                run = open_runs.get(level)
                if run is not None and abs(run["x"] - x) < 0.5 and abs(run["w"] - w) < 0.5:
                    run["rows"] += 1
                    continue
                if run is not None:
                    runs.append(run)
                open_runs[level] = {"x": x, "w": w, "line": row, "rows": 1, "level": level,
                                    "color": self._indent_colors[level % len(self._indent_colors)]}
        runs.extend(open_runs.values())
        return runs

    # ── Markdown ────────────────────────────────────────────────────────────
    # No es un lenguaje del indexador (ver `_DOC_LANGS` en bridge.py): tiene su
    # pasada propia, con los mismos colores del editor en papeles de texto.
    _MD_FENCE_STATE = 100
    _MD_FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")
    _MD_HEADING = re.compile(r"^\s{0,3}#{1,6}(\s|$)")
    _MD_RULE = re.compile(r"^\s{0,3}([-*_])(\s*\1){2,}\s*$")
    _MD_QUOTE = re.compile(r"^\s{0,3}>")
    _MD_LIST = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s")
    _MD_BOLD = re.compile(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1")
    _MD_LINK = re.compile(r"!?\[([^\]]*)\]\(([^)]*)\)")
    _MD_URL = re.compile(r"<?https?://[^\s>)]+>?")
    _MD_CODE = re.compile(r"`[^`\n]+`")

    def _highlight_markdown(self, text: str) -> None:
        in_fence = self._previo() == self._MD_FENCE_STATE
        fence = self._MD_FENCE.match(text) is not None
        if in_fence or fence:
            # Dentro de un bloque de código, todo es código hasta la valla
            # que lo cierra.
            self.setFormat(0, len(text), self._string)
            closes = in_fence and fence
            self._estado(-1 if closes else self._MD_FENCE_STATE)
            return
        self._estado(-1)
        if self._MD_HEADING.match(text):
            self.setFormat(0, len(text), self._conditional)
            return
        if self._MD_RULE.match(text) or self._MD_QUOTE.match(text):
            self.setFormat(0, len(text), self._comment)
        marker = self._MD_LIST.match(text)
        if marker:
            self.setFormat(marker.start(), marker.end() - marker.start(), self._decorator)
        for m in self._MD_BOLD.finditer(text):
            self.setFormat(m.start(), m.end() - m.start(), self._md_bold)
        for m in self._MD_URL.finditer(text):
            self.setFormat(m.start(), m.end() - m.start(), self._md_url)
        for m in self._MD_LINK.finditer(text):
            self.setFormat(m.start(1), m.end(1) - m.start(1), self._function)
            self.setFormat(m.start(2), m.end(2) - m.start(2), self._md_url)
        # El código en línea el último: dentro de `...` no hay negrita ni enlace.
        for m in self._MD_CODE.finditer(text):
            self.setFormat(m.start(), m.end() - m.start(), self._string)

    # ── Shell ───────────────────────────────────────────────────────────────
    # Tampoco es del indexador (el índice lo cuenta como archivo de
    # construcción): comentarios, cadenas y variables con su pasada propia.
    #: `#` sólo abre un comentario al empezar una palabra: `$#` o
    #: `${#lista[@]}` no lo son. Las comillas simples no escapan nada.
    _SH_TOKEN = re.compile(r"(?P<comentario>(?<![^\s;&|(])#[^\n]*)"
                           r"|(?P<simple>'[^'\n]*'?)"
                           r"|(?P<doble>\"(?:\\.|[^\"\\\n])*\"?)"
                           r"|(?P<variable>\$(?:\{[^}\n]*\}|[A-Za-z_]\w*|[0-9@#?$!*-]))")
    _SH_VARIABLE = re.compile(r"\$(?:\{[^}\n]*\}|[A-Za-z_]\w*|[0-9@#?$!*-])")

    def _highlight_shell(self, text: str) -> None:
        self._estado(-1)
        for m in self._CALL.finditer(text):                 # nombre() { … }
            self.setFormat(m.start(1), m.end(1) - m.start(1), self._function)
        for patron, formato in ((self._keywords, self._keyword), (self._conditionals, self._conditional)):
            if patron is not None:
                for m in patron.finditer(text):
                    self.setFormat(m.start(), m.end() - m.start(), formato)
        for m in self._NUMBER.finditer(text):
            self.setFormat(m.start(), m.end() - m.start(), self._number)
        for m in self._SH_TOKEN.finditer(text):
            inicio, largo = m.start(), m.end() - m.start()
            if m.group("comentario"):
                self.setFormat(inicio, largo, self._comment)
            elif m.group("simple"):
                self.setFormat(inicio, largo, self._string)
            elif m.group("doble"):
                # Dentro de comillas dobles las variables se expanden: se ven.
                self.setFormat(inicio, largo, self._string)
                for v in self._SH_VARIABLE.finditer(m.group(0)):
                    self.setFormat(inicio + v.start(), v.end() - v.start(), self._decorator)
            else:
                self.setFormat(inicio, largo, self._decorator)

    # ── JSON ────────────────────────────────────────────────────────────────
    # Tampoco es del indexador. Clave (cadena seguida de «:»), cadena, número y
    # true/false/null; los // y /* */ de un .jsonc, también si siguen abajo.
    _JSON_EN_COMENTARIO = 301
    _JSON_TOKEN = re.compile(r'(?P<clave>"(?:\\.|[^"\\])*"(?=\s*:))'
                             r'|(?P<cadena>"(?:\\.|[^"\\])*"?)'
                             r"|(?P<linea>//.*)"
                             r"|(?P<bloque>/\*.*?(?:\*/|$))"
                             r"|(?P<palabra>\b(?:true|false|null)\b)"
                             r"|(?P<numero>-?\b\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\b)")

    def _highlight_json(self, text: str) -> None:
        inicio = 0
        if self._previo() == self._JSON_EN_COMENTARIO:
            fin = text.find("*/")
            if fin == -1:
                self.setFormat(0, len(text), self._comment)
                self._estado(self._JSON_EN_COMENTARIO)
                return
            inicio = fin + 2
            self.setFormat(0, inicio, self._comment)
        self._estado(-1)
        formatos = {"clave": self._function, "cadena": self._string, "linea": self._comment,
                    "bloque": self._comment, "palabra": self._conditional, "numero": self._number}
        for m in self._JSON_TOKEN.finditer(text, inicio):
            self.setFormat(m.start(), m.end() - m.start(), formatos[m.lastgroup])
            if m.lastgroup == "bloque" and not m.group(0).endswith("*/"):
                self._estado(self._JSON_EN_COMENTARIO)

    # ── SQL ─────────────────────────────────────────────────────────────────
    # Tampoco es del indexador. Una cadena y un /* comentario */ pueden seguir en
    # la línea de abajo: el estado del bloque dice en cuál de los dos se quedó.
    _SQL_EN_COMENTARIO = 201
    _SQL_EN_CADENA = 202

    @staticmethod
    def _cierre(text: str, desde: int, comilla: str) -> int | None:
        """Dónde se cierra una comilla (doblada = comilla dentro), o None si sigue abajo."""
        i = desde
        while True:
            i = text.find(comilla, i)
            if i == -1:
                return None
            if comilla != "]" and text.startswith(comilla * 2, i):
                i += 2
                continue
            return i

    def _highlight_sql(self, text: str) -> None:
        for m in self._CALL.finditer(text):                 # count(, coalesce(…
            self.setFormat(m.start(1), m.end(1) - m.start(1), self._function)
        for patron, formato in ((self._keywords, self._keyword), (self._conditionals, self._conditional)):
            if patron is not None:
                for m in patron.finditer(text):
                    self.setFormat(m.start(), m.end() - m.start(), formato)
        for m in self._NUMBER.finditer(text):
            self.setFormat(m.start(), m.end() - m.start(), self._number)
        # Lo de dentro de cadenas, comentarios y nombres entre comillas pinta encima.
        n, i = len(text), 0
        estado = self._previo()
        self._estado(-1)
        if estado == self._SQL_EN_COMENTARIO:
            fin = text.find("*/")
            if fin == -1:
                self.setFormat(0, n, self._comment)
                self._estado(self._SQL_EN_COMENTARIO)
                return
            self.setFormat(0, fin + 2, self._comment)
            i = fin + 2
        elif estado == self._SQL_EN_CADENA:
            fin = self._cierre(text, 0, "'")
            if fin is None:
                self.setFormat(0, n, self._string)
                self._estado(self._SQL_EN_CADENA)
                return
            self.setFormat(0, fin + 1, self._string)
            i = fin + 1
        while i < n:
            c = text[i]
            if text.startswith("--", i):
                self.setFormat(i, n - i, self._comment)
                return
            if text.startswith("/*", i):
                fin = text.find("*/", i + 2)
                if fin == -1:
                    self.setFormat(i, n - i, self._comment)
                    self._estado(self._SQL_EN_COMENTARIO)
                    return
                self.setFormat(i, fin + 2 - i, self._comment)
                i = fin + 2
            elif c == "'":
                fin = self._cierre(text, i + 1, "'")
                if fin is None:
                    self.setFormat(i, n - i, self._string)
                    self._estado(self._SQL_EN_CADENA)
                    return
                self.setFormat(i, fin + 1 - i, self._string)
                i = fin + 1
            elif c in '"`[':
                fin = self._cierre(text, i + 1, "]" if c == "[" else c)
                fin = n - 1 if fin is None else fin
                self.setFormat(i, fin + 1 - i, self._decorator)     # un nombre, no un texto
                i = fin + 1
            else:
                i += 1

    def highlightBlock(self, text: str) -> None:
        if self._pausado:
            return
        if self._markdown:
            self._highlight_markdown(text)
            return
        if self._language == "Shell":
            self._highlight_shell(text)
            return
        if self._language == "SQL":
            self._highlight_sql(text)
            return
        if self._language == "JSON":
            self._highlight_json(text)
            return
        # El orden decide quién gana cuando dos pasadas se pisan: `_CALL`
        # va primero porque "if (" también encaja con "identificador antes
        # de un paréntesis" y no es una llamada —las palabras clave que
        # vienen detrás pintan encima y corrigen esos casos—.
        for m in self._CALL.finditer(text):
            self.setFormat(m.start(1), m.end(1) - m.start(1), self._function)
        if self._keywords is not None:
            for m in self._keywords.finditer(text):
                self.setFormat(m.start(), m.end() - m.start(), self._keyword)
        if self._conditionals is not None:
            for m in self._conditionals.finditer(text):
                self.setFormat(m.start(), m.end() - m.start(), self._conditional)
        for m in self._DECORATOR.finditer(text):
            self.setFormat(m.start(), m.end() - m.start(), self._decorator)
        for m in self._NUMBER.finditer(text):
            self.setFormat(m.start(), m.end() - m.start(), self._number)

        spec = self._spec
        if spec is None:
            self._estado(-1)
            return

        pos = 0
        state = self._previo()
        if state == 0 and spec.block:
            close = spec.block[1]
            end = text.find(close)
            if end == -1:
                self.setFormat(0, len(text), self._comment)
                self._estado(0)
                return
            self.setFormat(0, end + len(close), self._comment)
            pos = end + len(close)
        elif state is not None and state >= 1:
            quote = spec.triple_quotes[state - 1]
            end = text.find(quote)
            if end == -1:
                self.setFormat(0, len(text), self._string)
                self._estado(state)
                return
            self.setFormat(0, end + len(quote), self._string)
            pos = end + len(quote)

        self._estado(-1)
        while pos < len(text):
            m = spec.mask.search(text, pos)
            if m is None:
                break
            token = m.group(0)
            self.setFormat(m.start(), m.end() - m.start(),
                           self._classify(token, spec))
            pos = m.end()

            if spec.block and token.startswith(spec.block[0]) and \
                    not token.endswith(spec.block[1]):
                self._estado(0)
                return
            for i, quote in enumerate(spec.triple_quotes):
                if token.startswith(quote) and not (
                        len(token) >= 2 * len(quote) and token.endswith(quote)):
                    self._estado(i + 1)
                    return
