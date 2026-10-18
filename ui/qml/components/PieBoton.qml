// PieBoton.qml — un dato del pie de CODE que también es un botón: la posición del cursor, la
// sangría, la codificación y los saltos de línea. Se enciende al pasar el ratón, enseña el foco
// del teclado y se pulsa con Intro o Espacio igual que con el ratón.
import QtQuick
import QtQuick.Controls.Basic

Item {
    id: boton

    property string texto: ""
    //: Lo que dice al pararse encima y lo que lee un lector de pantalla.
    property string tip: ""
    //: El texto más ancho que puede llegar a tener: sin él, el botón mide lo que mide su texto.
    //: Sólo para lo que cambia sin parar (la posición del cursor): así los vecinos no bailan.
    property string plantilla: ""
    property bool mono: true
    //: Con plantilla, el texto pegado a la derecha deja el hueco sobrante a la izquierda.
    property bool alDerecha: false
    signal pulsado()

    //: Pulsado con el ratón, su aviso no se vuelve a enseñar hasta que se va: taparía el menú que abre.
    property bool _yaPulsado: false

    implicitWidth: Math.ceil(Math.max(etiqueta.implicitWidth, medida.advanceWidth)) + 2 * theme.space_2
    implicitHeight: 24
    //: Se hunde al 96 % mientras se pulsa (150 ms), como IconButton; sin animaciones reducidas.
    scale: raton.pressed && boton.enabled && theme.reducedMotion !== true ? 0.96 : 1.0
    Behavior on scale { NumberAnimation { duration: 150; easing.type: Easing.OutQuad } }

    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: boton.tip !== "" ? boton.tip : boton.texto
    Accessible.onPressAction: boton.pulsado()
    Keys.onReturnPressed: boton.pulsado()
    Keys.onEnterPressed: boton.pulsado()
    Keys.onSpacePressed: boton.pulsado()

    TextMetrics {
        id: medida
        text: boton.plantilla
        font.pixelSize: theme.small
        font.family: boton.mono ? theme.mono : theme.ui
    }

    Rectangle {
        anchors.fill: parent
        anchors.topMargin: 2
        anchors.bottomMargin: 2
        radius: theme.radius_small
        color: raton.pressed ? theme.accent_soft : raton.containsMouse ? theme.raised : "transparent"
        // El foco del teclado: un marco que se ve sin depender del color del fondo.
        border.width: boton.activeFocus ? 1 : 0
        border.color: theme.ink_dim
        Behavior on color { ColorAnimation { duration: theme.fast } }
    }
    Text {
        id: etiqueta
        anchors.verticalCenter: parent.verticalCenter
        anchors.horizontalCenter: boton.alDerecha ? undefined : parent.horizontalCenter
        anchors.right: boton.alDerecha ? parent.right : undefined
        anchors.rightMargin: theme.space_2
        text: boton.texto
        color: raton.containsMouse || boton.activeFocus ? theme.ink : theme.ink_dim
        font.pixelSize: theme.small
        font.family: boton.mono ? theme.mono : theme.ui
        Behavior on color { ColorAnimation { duration: theme.fast } }
    }
    MouseArea {
        id: raton
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: { boton._yaPulsado = true; boton.pulsado(); }
        onExited: boton._yaPulsado = false
        ToolTip.visible: containsMouse && !pressed && !boton._yaPulsado && boton.tip !== ""
        ToolTip.delay: 600
        ToolTip.text: boton.tip
    }
}
