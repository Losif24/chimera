// Panel.qml — una superficie con título.  El marco de todo lo que no es grafo.
import QtQuick

Rectangle {
    id: panel

    property string title: ""
    property string subtitle: ""
    default property alias content: body.data

    color: theme.surface
    border.width: 1
    border.color: theme.border
    radius: theme.radius

    Column {
        anchors.fill: parent
        anchors.margins: 1
        spacing: 0

        Item {
            width: parent.width
            height: panel.title ? (theme.panel_head || 34) : 0
            visible: panel.title !== ""

            Text {
                anchors.left: parent.left
                anchors.leftMargin: theme.space_3
                anchors.verticalCenter: parent.verticalCenter
                text: panel.title
                color: theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.ui
                font.weight: Font.DemiBold
                font.letterSpacing: 1.1
            }
            Text {
                anchors.right: parent.right
                anchors.rightMargin: theme.space_3
                anchors.verticalCenter: parent.verticalCenter
                text: panel.subtitle
                color: theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.mono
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
            height: parent.height - (panel.title ? (theme.panel_head || 34) : 0)
            clip: true
        }
    }
}
