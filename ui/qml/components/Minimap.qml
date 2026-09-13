// Minimap.qml — el archivo entero, en miniatura, con el trozo que se ve
// marcado encima.
//
// Es el mismo texto que el editor grande, coloreado por el mismo
// `CodeHighlighter` a un tamaño de letra diminuto —no una tira de rayas
// de mentira—: una miniatura que no es de verdad el código no sirve para
// reconocer la forma de una función de un vistazo, que es justo para lo
// que sirve un minimapa.
//
// El tamaño de letra se calcula para que el archivo ENTERO quepa en el
// alto disponible, sin scroll propio: dos barras de desplazamiento
// independientes —la del editor grande y una del minimapa— que hay que
// mantener sincronizadas en las dos direcciones es la mitad del trabajo
// para la mitad del beneficio. Un archivo larguísimo sale comprimido y
// poco legible a este tamaño, y es una limitación aceptada, no un intento
// fallido de que se vea bien a cualquier longitud.
import QtQuick
import QtQuick.Controls.Basic
import chimera 1.0

Item {
    id: mini
    clip: true

    property string sourceText: ""
    //: Cuántas líneas tiene el archivo ENTERO, que no es lo mismo que las que
    //: trae `sourceText`: de un archivo muy largo llega sólo el trozo que de
    //: verdad cabe aquí (ver `EditorPane.qml`).  El tamaño de letra se calcula
    //: con ÉSTE, no con lo que llega, o el recorte se notaría como un cambio
    //: de escala.  Cero = «lo que llegue es todo».
    property int totalLines: 0
    property string language: ""
    property string fontFamily: "Cascadia Mono"
    property color viewportColor: theme.raised
    property color borderColor: theme.border_strong
    property string conditionalColor: ""
    property string keywordColorValue: ""
    property string commentColorValue: ""
    property string stringColorValue: ""
    property string numberColorValue: ""
    property string functionColorValue: ""
    property string decoratorColorValue: ""

    // Lo que hace falta saber del editor grande para dibujar el marco del
    // trozo visible: cuánto mide su contenido, cuánto se ve de una vez y
    // por dónde va el scroll ahora mismo. Los tres en píxeles DEL EDITOR
    // GRANDE —con su interlineado del 140 %—, que no tiene por qué
    // coincidir con los píxeles de la miniatura; por eso todo el cálculo
    // de abajo trabaja en FRACCIÓN (0..1), nunca en píxeles sueltos.
    property real editorContentY: 0
    property real editorContentHeight: 1
    property real editorViewportHeight: 1

    signal jumpToFraction(real fraction)

    readonly property int _lineCount: mini.totalLines > 0
        ? mini.totalLines
        : (mini.sourceText.match(/\n/g) || []).length + 1
    readonly property int _miniFontPx: Math.max(1, Math.min(4,
        Math.floor((mini.height / Math.max(1, mini._lineCount)) / 1.25)))
    readonly property real _scrollFraction: {
        var span = mini.editorContentHeight - mini.editorViewportHeight;
        return span > 0 ? Math.max(0, Math.min(1, mini.editorContentY / span)) : 0;
    }

    TextEdit {
        id: mText
        x: 3
        y: 2
        width: mini.width - 6
        readOnly: true
        textFormat: TextEdit.PlainText
        wrapMode: TextEdit.NoWrap
        font.family: mini.fontFamily
        font.pixelSize: mini._miniFontPx
        color: theme.ink_faint
        text: mini.sourceText
        //: A uno o dos píxeles de letra, el color del resaltado ya no se
        //: puede LEER: nadie distingue ahí una cadena de un número. Lo que
        //: queda es una tira de confeti que compite con el código de al
        //: lado, que sí se lee. Bajándole el contraste contra el negro, esos
        //: mismos colores pasan a ser una textura —dónde hay comentarios
        //: largos, dónde una función densa, dónde huecos— que es para lo
        //: único que sirve un minimapa. El color no se quita: se calla.
        opacity: 0.55

        CodeHighlighter {
            textDocument: mText.textDocument
            language: mini.language
            conditionalColor: mini.conditionalColor
            keywordColor: mini.keywordColorValue
            commentColor: mini.commentColorValue
            stringColor: mini.stringColorValue
            numberColor: mini.numberColorValue
            functionColor: mini.functionColorValue
            decoratorColor: mini.decoratorColorValue
        }
    }

    // El trozo que se ve ahora mismo en el editor grande, a escala.
    //
    // Con el gris de antes al 60 % sobre un fondo negro apenas se distinguía
    // dónde estabas: el marcador del sitio donde estás tiene que ser lo más
    // visible de la miniatura, no lo menos. Ahora lleva además una barra
    // ámbar pegada al borde izquierdo —el mismo ámbar de «esto es lo que
    // estás mirando» que usa el resto de la ventana—, que se ve de reojo sin
    // tapar ni una línea del código de debajo.
    Rectangle {
        id: viewport
        y: mini._scrollFraction * (mini.height - height)
        width: mini.width
        height: Math.max(14, mini.height *
                (mini.editorViewportHeight / Math.max(1, mini.editorContentHeight)))
        color: mini.viewportColor
        opacity: 0.75
        border.width: 1
        border.color: mini.borderColor
    }
    Rectangle {
        y: viewport.y
        height: viewport.height
        width: 2
        color: theme.accent
        opacity: 0.85
    }

    // Aquí el ratón salta de sitio, no elige texto —por eso no hay
    // `selectByMouse` en el `TextEdit` de arriba, y este `MouseArea` se lo
    // lleva todo por delante—.
    MouseArea {
        anchors.fill: parent
        cursorShape: Qt.PointingHandCursor
        onPressed: function(mouse) { mini._jumpAt(mouse.y); }
        onPositionChanged: function(mouse) { if (pressed) mini._jumpAt(mouse.y); }
    }

    function _jumpAt(y) {
        mini.jumpToFraction(Math.max(0, Math.min(1, y / mini.height)));
    }
}
