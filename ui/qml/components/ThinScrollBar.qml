// ThinScrollBar.qml — una barra de desplazamiento que no roba ancho.
import QtQuick
import QtQuick.Controls.Basic

ScrollBar {
    id: bar
    policy: ScrollBar.AsNeeded
    visible: size < 1.0

    contentItem: Rectangle {
        implicitWidth: 6
        implicitHeight: 6
        radius: 3
        color: bar.pressed ? theme.accent
             : bar.hovered ? theme.border_strong : theme.border
        // Sin nada que desplazar no se pinta: a opacidad fija era una raya
        // gris a todo lo alto de cada panel corto.
        opacity: bar.size >= 1.0 ? 0 : (bar.active || bar.hovered ? 1 : 0.4)
        Behavior on opacity { NumberAnimation { duration: theme.normal } }
        Behavior on color { ColorAnimation { duration: theme.fast } }
    }
    background: Rectangle { color: "transparent" }
}
