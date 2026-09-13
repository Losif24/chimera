// Pill.qml — un interruptor con forma de pastilla.  Encendido = ámbar.
import QtQuick

Rectangle {
    id: pill

    property string label: ""
    property string iconName: ""
    property bool checked: false
    property color dot: "transparent"
    signal toggled()
    //: doble clic izquierdo — distinto del clic simple, que sólo filtra.
    signal activated()

    implicitHeight: 26
    implicitWidth: row.implicitWidth + 20
    radius: 13
    color: checked ? theme.accent_soft : (mouse.containsMouse ? theme.raised
                                                              : "transparent")
    border.width: 1
    border.color: checked ? theme.accent
                          : (mouse.containsMouse ? theme.border_strong : theme.border)

    Behavior on color { ColorAnimation { duration: theme.fast } }
    Behavior on border.color { ColorAnimation { duration: theme.fast } }

    Row {
        id: row
        anchors.centerIn: parent
        spacing: 6

        Rectangle {
            width: 7; height: 7; radius: 2
            color: pill.dot
            //: `pill.dot` es de tipo `color`, así que compararlo con la
            //: cadena "transparent" obliga a convertir por debajo. Un color
            //: sin nada detrás es el que no se ve: se pregunta por su alfa,
            //: que es lo que de verdad decide si el punto pinta algo.
            visible: pill.dot.a > 0
            anchors.verticalCenter: parent.verticalCenter
        }
        Icon {
            name: pill.iconName
            visible: pill.iconName !== ""
            size: 14
            tint: pill.checked ? theme.accent : theme.ink_dim
            anchors.verticalCenter: parent.verticalCenter
        }
        Text {
            text: pill.label
            color: pill.checked ? theme.accent : theme.ink_dim
            font.pixelSize: theme.small
            font.family: theme.ui
            font.weight: pill.checked ? Font.DemiBold : Font.Normal
            anchors.verticalCenter: parent.verticalCenter
            Behavior on color { ColorAnimation { duration: theme.fast } }
        }
    }

    MouseArea {
        id: mouse
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: pill.toggled()
        onDoubleClicked: pill.activated()
    }
}
