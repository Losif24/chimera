// MenuCabecera.qml — la cabecera de un menú contextual: qué se ha pulsado.
// Icono (de línea o el logo del lenguaje), nombre y una línea de detalle; no se pulsa.
import QtQuick
import QtQuick.Controls.Basic

MenuItem {
    id: entry

    property string iconName: ""
    //: Logo del lenguaje (ruta de imagen); manda sobre `iconName` si viene.
    property url logo: ""
    property string detalle: ""

    enabled: false
    implicitHeight: 40
    leftPadding: 0
    rightPadding: 0
    indicator: Item {}
    arrow: Item {}

    background: Item {}

    contentItem: Item {
        implicitWidth: nombre.implicitWidth + 60
        implicitHeight: 40

        Rectangle {
            id: ficha
            x: 10
            anchors.verticalCenter: parent.verticalCenter
            width: 26
            height: 26
            radius: theme.radius_small
            color: theme.accent_soft
            border.width: 1
            border.color: theme.border

            Image {
                visible: entry.logo.toString() !== ""
                anchors.centerIn: parent
                width: 16
                height: 16
                source: entry.logo
                sourceSize: Qt.size(32, 32)
                fillMode: Image.PreserveAspectFit
            }
            Icon {
                visible: entry.logo.toString() === "" && entry.iconName !== ""
                anchors.centerIn: parent
                name: entry.iconName
                size: 14
                tint: theme.ink_dim
            }
        }
        Column {
            anchors.left: ficha.right
            anchors.leftMargin: 9
            anchors.right: parent.right
            anchors.rightMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            spacing: 1
            Text {
                id: nombre
                width: parent.width
                text: entry.text
                elide: Text.ElideMiddle
                color: theme.ink
                font.pixelSize: theme.small
                font.weight: Font.DemiBold
                font.family: theme.ui
            }
            Text {
                width: parent.width
                visible: entry.detalle !== ""
                text: entry.detalle
                elide: Text.ElideRight
                color: theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.ui
            }
        }
    }
}
