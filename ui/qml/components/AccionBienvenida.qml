// AccionBienvenida.qml — una fila de la bienvenida (CODE, DB): icono, qué hace,
// un detalle y su atajo.
import QtQuick

Rectangle {
    id: accion
    property string iconName: ""
    property string texto: ""
    property string detalle: ""
    property string atajo: ""
    signal clicked()
    implicitHeight: 32
    radius: 6
    color: accionMouse.pressed ? theme.accent_soft : accionMouse.containsMouse ? theme.raised : "transparent"
    Behavior on color { ColorAnimation { duration: theme.fast } }
    //: Al pasar el ratón, el icono se adelanta 2 px (150 ms): señala la fila sin mover el texto.
    Icon {
        id: accionIcono
        x: accionMouse.containsMouse && theme.reducedMotion !== true ? 12 : 10
        Behavior on x { NumberAnimation { duration: 150; easing.type: Easing.OutCubic } }
        anchors.verticalCenter: parent.verticalCenter
        name: accion.iconName
        size: 14
        tint: accionMouse.containsMouse ? theme.accent : theme.ink_dim
    }
    Text {
        id: accionTexto
        anchors.left: parent.left
        anchors.leftMargin: 34      // 10 + icono de 14 + 10: fijo, el icono se mueve solo
        anchors.verticalCenter: parent.verticalCenter
        text: accion.texto
        color: accionMouse.containsMouse ? theme.ink : theme.ink_dim
        font.pixelSize: theme.body
        font.family: theme.ui
    }
    Text {
        anchors.left: accionTexto.right
        anchors.leftMargin: 8
        anchors.right: accionAtajo.left
        anchors.rightMargin: 10
        anchors.verticalCenter: parent.verticalCenter
        text: accion.detalle
        elide: Text.ElideMiddle
        color: theme.ink_faint
        font.pixelSize: theme.small
        font.family: theme.ui
    }
    Atajo {
        id: accionAtajo
        anchors.right: parent.right
        anchors.rightMargin: 8
        anchors.verticalCenter: parent.verticalCenter
        secuencia: accion.atajo
    }
    MouseArea {
        id: accionMouse
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: accion.clicked()
    }
}
