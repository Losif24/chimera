// StatusStrip.qml — el pie.  Dice qué se está mirando sin que haya que buscarlo.
import QtQuick

Rectangle {
    id: strip

    property string message: ""
    property string note: ""
    property bool busy: false

    height: theme.status_h || 26
    color: theme.background

    Rectangle { width: parent.width; height: 1; color: theme.border }

    Row {
        anchors.left: parent.left
        anchors.leftMargin: theme.space_3
        anchors.right: noteText.left
        anchors.rightMargin: theme.space_3
        anchors.verticalCenter: parent.verticalCenter
        spacing: 8

        Item {
            width: strip.busy ? 12 : 0
            height: 12
            visible: strip.busy
            anchors.verticalCenter: parent.verticalCenter
            Rectangle {
                anchors.centerIn: parent
                width: 10; height: 10; radius: 5
                color: "transparent"
                border.width: 2
                border.color: theme.accent
                opacity: 0.9
                RotationAnimation on rotation {
                    running: strip.busy
                    loops: Animation.Infinite
                    from: 0; to: 360; duration: 900
                }
            }
        }
        Text {
            text: strip.message
            color: theme.ink_faint
            font.pixelSize: theme.small
            font.family: theme.ui
            elide: Text.ElideRight
            width: Math.min(implicitWidth, parent.width - 20)
            anchors.verticalCenter: parent.verticalCenter
        }
    }

    Text {
        id: noteText
        anchors.right: parent.right
        anchors.rightMargin: theme.space_3
        anchors.verticalCenter: parent.verticalCenter
        text: strip.note
        color: theme.ink_faint
        font.pixelSize: theme.tiny
        font.family: theme.mono
        opacity: 0.75
    }
}
