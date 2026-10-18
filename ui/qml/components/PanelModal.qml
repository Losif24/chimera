// PanelModal.qml — lo que pide un carril colapsado, encima y no expandido.
//
// Colapsar un panel es una promesa: ese sitio es del grafo hasta que se pida
// lo contrario. Antes, pulsar un icono del carril rompía esa promesa —el
// panel volvía a su ancho de siempre sólo por mirar un archivo o una
// pestaña—. Ahora lo que pide el carril aparece flotando encima, y el panel
// se queda tan estrecho como estaba en cuanto esto se cierra.
//
// El tamaño no es fijo: es una fracción de la ventana, con un techo para que
// no se vuelva absurdo en un monitor grande y un margen para que nunca
// toque el borde en uno pequeño.
import QtQuick
import QtQuick.Controls.Basic

Popup {
    id: root

    property string title: ""
    default property alias content: body.data

    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    padding: 0

    anchors.centerIn: Overlay.overlay
    width: Math.max(320, Math.min(560,
           (Overlay.overlay ? Overlay.overlay.width : 900) - 80))
    height: Math.max(360, Math.min(680,
           (Overlay.overlay ? Overlay.overlay.height : 700) - 120))

    Overlay.modal: Rectangle { color: Qt.rgba(0, 0, 0, 0.45) }

    //: Como Ventanita: entra con fundido y crece del 97 % (190 ms); sale en 110 ms y apenas encoge.
    enter: Transition { ParallelAnimation {
        NumberAnimation { property: "opacity"; from: 0; to: 1; duration: theme.normal; easing.type: Easing.OutCubic }
        NumberAnimation { property: "scale"; from: theme.reducedMotion === true ? 1 : 0.97; to: 1; duration: theme.normal; easing.type: Easing.OutCubic }
    } }
    exit: Transition { ParallelAnimation {
        NumberAnimation { property: "opacity"; from: 1; to: 0; duration: theme.fast; easing.type: Easing.OutCubic }
        NumberAnimation { property: "scale"; from: 1; to: theme.reducedMotion === true ? 1 : 0.98; duration: theme.fast; easing.type: Easing.OutCubic }
    } }

    background: Rectangle {
        color: theme.overlay
        radius: theme.radius
        border.width: 1
        border.color: theme.border_strong
        //: Sombra en dos capas bajo el canto, como Ventanita.
        Rectangle { z: -1; x: -1; y: 1; width: parent.width + 2; height: parent.height + 2; radius: parent.radius + 1; color: "#33000000" }
        Rectangle { z: -2; x: -3; y: 4; width: parent.width + 6; height: parent.height + 6; radius: parent.radius + 3; color: "#1a000000" }
    }

    Column {
        anchors.fill: parent
        spacing: 0

        Item {
            width: parent.width
            height: 38

            Text {
                anchors.left: parent.left
                anchors.leftMargin: theme.space_3
                anchors.verticalCenter: parent.verticalCenter
                text: root.title
                color: theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.ui
                font.weight: Font.DemiBold
                font.letterSpacing: 1.1
            }
            IconButton {
                anchors.right: parent.right
                anchors.rightMargin: 5
                anchors.verticalCenter: parent.verticalCenter
                iconName: "close"
                tip: "Cerrar  (Esc)"
                onClicked: root.close()
            }
            Rectangle {
                anchors.bottom: parent.bottom
                width: parent.width
                height: 1
                color: theme.border
            }
        }

        Item {
            id: body
            width: parent.width
            height: parent.height - 38
            clip: true
        }
    }
}
