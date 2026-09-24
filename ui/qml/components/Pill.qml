// Pill.qml — un interruptor con forma de pastilla; encendido = bloque invertido.
import QtQuick
import QtQuick.Controls

Rectangle {
    id: pill

    property string label: ""
    property string iconName: ""
    property bool checked: false
    property color dot: "transparent"
    //: Explicación al pasar el ratón ("" = ninguna).
    property string tip: ""
    signal toggled()
    //: doble clic izquierdo — distinto del clic simple, que sólo filtra.
    signal activated()

    readonly property bool solid: checked && theme.invert === true
    readonly property color ink: solid ? theme.ink_inverse
                               : checked ? theme.accent
                               : mouse.containsMouse ? theme.ink : theme.ink_dim

    implicitHeight: theme.pill_h || 26
    implicitWidth: row.implicitWidth + 20
    radius: height / 2
    color: solid ? (mouse.containsMouse ? Qt.darker(theme.accent, 1.1) : theme.accent)
         : checked ? theme.accent_soft
         : mouse.containsMouse ? theme.raised : "transparent"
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
            // Se pregunta por el alfa: un color de tipo `color` no se compara con "transparent".
            visible: pill.dot.a > 0
            anchors.verticalCenter: parent.verticalCenter
        }
        Icon {
            name: pill.iconName
            visible: pill.iconName !== ""
            size: 14
            tint: pill.ink
            anchors.verticalCenter: parent.verticalCenter
        }
        Text {
            text: pill.label
            color: pill.ink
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
        ToolTip.visible: pill.tip !== "" && containsMouse
        ToolTip.delay: 350
        ToolTip.text: pill.tip
    }
}
