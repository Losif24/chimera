// Casilla.qml — una casilla de verificación con la piel de la ventana: contorno
// fino y, marcada, bloque blanco con la marca en negro (la de Qt es un cuadro blanco
// grande que no pega con nada).
import QtQuick
import QtQuick.Controls.Basic

CheckBox {
    id: casilla
    spacing: 9
    padding: 2
    indicator: Rectangle {
        implicitWidth: 16
        implicitHeight: 16
        x: casilla.leftPadding
        y: Math.round((casilla.height - height) / 2)
        radius: 3
        color: casilla.checked ? theme.accent : "transparent"
        border.width: casilla.checked ? 0 : 1
        border.color: casilla.hovered ? theme.ink_dim : theme.border_strong
        Behavior on color { ColorAnimation { duration: theme.fast } }
        Behavior on border.color { ColorAnimation { duration: theme.fast } }
        //: La marca entra con el relleno: crece del 60 % y se funde (110 ms); al desmarcar, al revés.
        Icon {
            anchors.centerIn: parent
            opacity: casilla.checked ? 1 : 0
            visible: opacity > 0
            scale: casilla.checked || theme.reducedMotion === true ? 1 : 0.6
            name: "check"
            size: 12
            tint: theme.ink_inverse
            Behavior on opacity { NumberAnimation { duration: theme.fast; easing.type: Easing.OutCubic } }
            Behavior on scale { NumberAnimation { duration: theme.fast; easing.type: Easing.OutCubic } }
        }
    }
    contentItem: Text {
        leftPadding: casilla.indicator.width + casilla.spacing
        text: casilla.text
        wrapMode: Text.WordWrap
        color: casilla.hovered ? theme.ink : theme.ink_dim
        Behavior on color { ColorAnimation { duration: theme.fast } }
        font.pixelSize: theme.small
        font.family: theme.ui
        verticalAlignment: Text.AlignVCenter
    }
}
