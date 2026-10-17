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
        //: Siempre invisible: sigue ahí (se arrastra y se desplaza igual) pero no se pinta.
        color: bar.pressed ? theme.accent
             : bar.hovered ? Qt.lighter(theme.muted, 1.5) : theme.muted
        opacity: 0
        Behavior on opacity { NumberAnimation { duration: theme.normal } }
        Behavior on color { ColorAnimation { duration: theme.fast } }
    }
    background: Rectangle { color: "transparent" }
}
