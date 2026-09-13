// ThinScrollBar.qml — una barra de desplazamiento que no roba ancho.
import QtQuick
import QtQuick.Controls.Basic

ScrollBar {
    id: bar
    policy: ScrollBar.AsNeeded

    contentItem: Rectangle {
        implicitWidth: 6
        implicitHeight: 6
        radius: 3
        color: bar.pressed ? theme.accent
             : bar.hovered ? theme.border_strong : theme.border
        opacity: bar.active || bar.hovered ? 1 : 0.45
        Behavior on opacity { NumberAnimation { duration: theme.normal } }
        Behavior on color { ColorAnimation { duration: theme.fast } }
    }
    background: Rectangle { color: "transparent" }
}
