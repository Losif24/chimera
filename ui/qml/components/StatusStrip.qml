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
            //: Un aro tenue con un punto que da la vuelta (un aro liso girando no se ve moverse).
            //: Sólo gira mientras hay trabajo y sin animaciones reducidas; quieto, lo dice el texto.
            Rectangle {
                anchors.centerIn: parent
                width: 10; height: 10; radius: 5
                color: "transparent"
                border.width: 2
                border.color: Qt.alpha(theme.accent, 0.25)
                Rectangle {
                    x: (parent.width - width) / 2
                    width: 4; height: 4; radius: 2
                    color: theme.accent
                }
                RotationAnimation on rotation {
                    running: strip.busy && theme.reducedMotion !== true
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
