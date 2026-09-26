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
    color: accionMouse.containsMouse ? theme.raised : "transparent"
    Behavior on color { ColorAnimation { duration: theme.fast } }
    Icon {
        id: accionIcono
        x: 10
        anchors.verticalCenter: parent.verticalCenter
        name: accion.iconName
        size: 14
        tint: accionMouse.containsMouse ? theme.accent : theme.ink_dim
    }
    Text {
        id: accionTexto
        anchors.left: accionIcono.right
        anchors.leftMargin: 10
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
