// Dropdown.qml — un desplegable que se ve como el resto de la ventana.
//
// El de serie hereda el estilo del sistema y desentona en una interfaz oscura:
// fondo blanco, flecha ajena y un resalte azul que no está en la paleta.
import QtQuick
import QtQuick.Controls.Basic

ComboBox {
    id: control

    property string iconName: ""
    property color dotColor: "transparent"

    implicitHeight: theme.field_h || 32
    font.pixelSize: theme.body
    font.family: theme.ui

    background: Rectangle {
        radius: theme.radius
        color: control.hovered ? theme.raised : theme.background
        Behavior on color { ColorAnimation { duration: theme.fast } }
        border.width: 1
        border.color: control.activeFocus || control.popup.visible
                      ? theme.accent : theme.border
        Behavior on border.color { ColorAnimation { duration: theme.fast } }
    }

    contentItem: Row {
        leftPadding: 10
        spacing: 7
        Icon {
            name: control.iconName
            visible: control.iconName !== ""
            size: 15
            tint: theme.ink_dim
            anchors.verticalCenter: parent.verticalCenter
        }
        Text {
            text: control.displayText
            color: theme.ink
            font: control.font
            elide: Text.ElideRight
            anchors.verticalCenter: parent.verticalCenter
            width: control.width - (control.iconName ? 62 : 44)
        }
    }

    indicator: Icon {
        name: "chevron-down"
        size: 14
        tint: theme.ink_faint
        x: control.width - width - 9
        y: (control.height - height) / 2
        rotation: control.popup.visible ? 180 : 0
        Behavior on rotation { NumberAnimation { duration: theme.fast } }
    }

    popup: Popup {
        y: control.height + 3
        width: control.width
        implicitHeight: Math.min(contentItem.implicitHeight + 8, 340)
        padding: 4
        //: Como los menús: un fundido corto de opacidad al abrir y otro más corto al cerrar.
        enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: theme.fast } }
        exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: Math.round(theme.fast * 0.7) } }

        background: Rectangle {
            color: theme.overlay
            radius: theme.radius
            border.width: 1
            border.color: theme.border_strong
            //: Sombra en dos capas, como ThemedMenu.
            Rectangle { z: -1; x: -1; y: 1; width: parent.width + 2; height: parent.height + 2; radius: parent.radius + 1; color: "#33000000" }
            Rectangle { z: -2; x: -3; y: 4; width: parent.width + 6; height: parent.height + 6; radius: parent.radius + 3; color: "#1a000000" }
        }

        contentItem: ListView {
            clip: true
            implicitHeight: contentHeight
            model: control.popup.visible ? control.delegateModel : null
            currentIndex: control.highlightedIndex
            ScrollBar.vertical: ThinScrollBar {}
        }
    }

    delegate: ItemDelegate {
        width: control.width - 8
        height: 30
        highlighted: control.highlightedIndex === index

        background: Rectangle {
            radius: theme.radius_small
            color: highlighted ? theme.raised : "transparent"
        }
        contentItem: Text {
            leftPadding: 8
            text: control.textRole
                  ? (Array.isArray(control.model)
                     ? modelData[control.textRole]
                     : model[control.textRole])
                  : modelData
            color: highlighted ? theme.accent : theme.ink_dim
            font: control.font
            elide: Text.ElideRight
            verticalAlignment: Text.AlignVCenter
        }
    }
}
