// Tecla.qml — una tecla dibujada como tecla: «Ctrl», «Mayús», «F»… (ver `Atajo`).
import QtQuick

Rectangle {
    property string texto: ""
    implicitWidth: teclaTexto.implicitWidth + 10
    implicitHeight: 18
    radius: 4
    color: theme.surface
    border.width: 1
    border.color: theme.border_strong
    Text {
        id: teclaTexto
        anchors.centerIn: parent
        text: parent.texto
        color: theme.ink_dim
        font.pixelSize: theme.tiny
        font.family: theme.mono
    }
}
