// PanelSuelto.qml — un panel de CODE fuera de la ventana: una ventana propia, pequeña, que se
// coloca donde se quiera en la pantalla (o en otra) y vuelve a su sitio con «acoplar».
//
// Es de la ventana de CODE (sube y se minimiza con ella, sin botón propio en la barra de
// tareas). El panel no se copia: es el MISMO que estaba dentro (con su terminal, su búsqueda…),
// que pasa a vivir en `hueco`.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Window

Window {
    id: ventana

    property string titulo: ""
    //: Donde se pone el panel suelto.
    readonly property alias hueco: hueco
    //: Por encima de todas las ventanas, no sólo de la de CODE.
    property bool encima: false
    //: El CodeEditor dueño: los atajos de siempre siguen valiendo con el foco aquí.
    property var editor: null

    signal acoplarPedido()
    signal ocultarPedido()
    signal encimaPedido()
    //: Se movió o cambió de tamaño (se guarda un momento después).
    signal geometriaCambiada()

    flags: Qt.Window | Qt.FramelessWindowHint | (ventana.encima ? Qt.WindowStaysOnTopHint : 0)
    color: theme.background
    minimumWidth: 200
    minimumHeight: 120
    title: ventana.titulo.charAt(0) + ventana.titulo.slice(1).toLowerCase() + " — Chimera CODE"

    onClosing: function(cierre) { cierre.accepted = false; ventana.ocultarPedido(); }
    onXChanged: guardarTimer.restart()
    onYChanged: guardarTimer.restart()
    onWidthChanged: guardarTimer.restart()
    onHeightChanged: guardarTimer.restart()
    Timer { id: guardarTimer; interval: 500; onTriggered: if (ventana.visible) ventana.geometriaCambiada() }

    //: Con el foco aquí no llegan los atajos de la ventana de CODE: los más usados se atienden a
    //: mano (ver `hueco`). Con `Shortcut` repetidos, Qt los daba por ambiguos y no lanzaba ninguno.
    function _atajo(e) {
        var ed = ventana.editor;
        if (!ed || (!(e.modifiers & (Qt.ControlModifier | Qt.AltModifier)) && (e.key < Qt.Key_F1 || e.key > Qt.Key_F12)))
            return false;
        var tecla = app.textoTecla(e.key, e.modifiers);
        var ids = ["archivo.guardar", "buscar.simbolos", "buscar.relacionado", "terminal.alternar", "vista.arbol",
                   "vista.mini", "pestana.siguiente", "pestana.anterior",
                   "paleta.archivos", "paleta.ordenes", "paleta.simbolos"];
        for (var i = 0; i < ids.length; i++) {
            if (ed.atajo(ids[i]).indexOf(tecla) >= 0) {
                ed.orden(ids[i]);
                return true;
            }
        }
        return false;
    }

    component Boton: Rectangle {
        id: boton
        property string icono: ""
        property string tip: ""
        property bool encendido: false
        signal pulsado()
        width: 22
        height: 22
        color: boton.encendido ? theme.accent : raton.containsMouse ? theme.raised : "transparent"
        Icon {
            anchors.centerIn: parent
            name: boton.icono
            size: 10
            tint: boton.encendido ? theme.ink_inverse : raton.containsMouse ? theme.ink : theme.ink_faint
        }
        MouseArea {
            id: raton
            anchors.fill: parent
            hoverEnabled: true
            onClicked: boton.pulsado()
        }
        ToolTip.visible: raton.containsMouse && boton.tip !== ""
        ToolTip.delay: 600
        ToolTip.text: boton.tip
    }

    Rectangle {
        id: barra
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        height: 22
        color: theme.surface

        // Arrastrar mueve; doble clic devuelve el panel a su sitio.
        DragHandler {
            target: null
            onActiveChanged: if (active) ventana.startSystemMove()
        }
        TapHandler { onDoubleTapped: ventana.acoplarPedido() }

        Text {
            anchors.left: parent.left
            anchors.leftMargin: 8
            anchors.right: botones.left
            anchors.rightMargin: 6
            anchors.verticalCenter: parent.verticalCenter
            text: ventana.titulo
            elide: Text.ElideRight
            color: ventana.active ? theme.ink_dim : theme.ink_faint
            font.pixelSize: theme.tiny
            font.family: theme.ui
            font.weight: Font.DemiBold
            font.letterSpacing: 1
        }
        Row {
            id: botones
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            Boton {
                icono: "pin"
                encendido: ventana.encima
                tip: ventana.encima ? "Ya no por encima de todo" : "Siempre por encima de todo"
                onPulsado: ventana.encimaPedido()
            }
            Boton { icono: "acoplar"; tip: "Devolver a la ventana  (doble clic en la barra)"; onPulsado: ventana.acoplarPedido() }
            Boton { icono: "close"; tip: "Ocultar"; onPulsado: ventana.ocultarPedido() }
        }
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }
    }

    Item {
        id: hueco
        Keys.onPressed: function(e) { if (ventana._atajo(e)) e.accepted = true; }
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: barra.bottom
        anchors.bottom: parent.bottom
        clip: true
    }

    // Sin marco del sistema: un borde de 1 px y por dónde agarrar para cambiar el tamaño.
    component Borde: MouseArea {
        property int bordes: 0
        onPressed: ventana.startSystemResize(bordes)
    }
    Item {
        anchors.fill: parent
        z: 1000
        Rectangle {
            anchors.fill: parent
            color: "transparent"
            border.width: 1
            border.color: ventana.active ? theme.border_strong : theme.border
        }
        Borde { bordes: Qt.LeftEdge; cursorShape: Qt.SizeHorCursor; x: 0; y: 6; width: 4; height: parent.height - 12 }
        Borde { bordes: Qt.RightEdge; cursorShape: Qt.SizeHorCursor; x: parent.width - 4; y: 6; width: 4; height: parent.height - 12 }
        Borde { bordes: Qt.BottomEdge; cursorShape: Qt.SizeVerCursor; x: 6; y: parent.height - 4; width: parent.width - 12; height: 4 }
        Borde { bordes: Qt.TopEdge; cursorShape: Qt.SizeVerCursor; x: 6; y: 0; width: parent.width - 12; height: 3 }
        Borde { bordes: Qt.BottomEdge | Qt.LeftEdge; cursorShape: Qt.SizeBDiagCursor; x: 0; y: parent.height - 6; width: 6; height: 6 }
        Borde { bordes: Qt.BottomEdge | Qt.RightEdge; cursorShape: Qt.SizeFDiagCursor; x: parent.width - 6; y: parent.height - 6; width: 6; height: 6 }
        Borde { bordes: Qt.TopEdge | Qt.LeftEdge; cursorShape: Qt.SizeFDiagCursor; x: 0; y: 0; width: 6; height: 6 }
        Borde { bordes: Qt.TopEdge | Qt.RightEdge; cursorShape: Qt.SizeBDiagCursor; x: parent.width - 6; y: 0; width: 6; height: 6 }
    }
}
