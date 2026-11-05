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
    //: Más baja y con menos aire (filtros de la lista de ANÁLISIS); por defecto, la de siempre.
    property bool compacta: false
    signal toggled()
    //: doble clic izquierdo — distinto del clic simple, que sólo filtra.
    signal activated()

    readonly property bool solid: checked && theme.invert === true
    readonly property color ink: solid ? theme.ink_inverse
                               : checked ? theme.accent
                               : mouse.containsMouse ? theme.ink : theme.ink_dim

    implicitHeight: compacta ? 22 : (theme.pill_h || 26)
    implicitWidth: row.implicitWidth + (compacta ? 16 : 20)
    radius: height / 2
    color: solid ? (mouse.containsMouse ? Qt.darker(theme.accent, 1.1) : theme.accent)
         : checked ? theme.accent_soft
         : mouse.containsMouse ? theme.raised : "transparent"
    //: Con el foco del teclado, un marco de 2 px (sólo se llega con Tab: el ratón no da foco aquí).
    border.width: pill.activeFocus ? 2 : 1
    border.color: pill.activeFocus ? (pill.solid ? theme.ink_inverse : theme.ink)
                : checked ? theme.accent
                          : (mouse.containsMouse ? theme.border_strong : theme.border)

    Behavior on color { ColorAnimation { duration: theme.fast } }
    Behavior on border.color { ColorAnimation { duration: theme.fast } }
    //: Se hunde al 96 % mientras se pulsa (150 ms), como IconButton; sin animaciones reducidas.
    scale: mouse.pressed && pill.enabled && theme.reducedMotion !== true ? 0.96 : 1.0
    Behavior on scale { NumberAnimation { duration: 150; easing.type: Easing.OutQuad } }

    //: Se alcanza con Tab y se activa con Espacio o Intro, igual que con el clic; el doble clic
    //: (`activated`) sigue siendo sólo del ratón.
    activeFocusOnTab: true
    Accessible.role: Accessible.CheckBox
    Accessible.name: pill.label !== "" ? pill.label : pill.tip
    Accessible.checkable: true
    Accessible.checked: pill.checked
    Accessible.onToggleAction: pill.toggled()
    Accessible.onPressAction: pill.toggled()
    Keys.onSpacePressed: pill.toggled()
    Keys.onReturnPressed: pill.toggled()
    Keys.onEnterPressed: pill.toggled()

    Row {
        id: row
        anchors.centerIn: parent
        spacing: pill.compacta ? 5 : 6

        Rectangle {
            width: pill.compacta ? 6 : 7; height: width; radius: 2
            color: pill.dot
            // Se pregunta por el alfa: un color de tipo `color` no se compara con "transparent".
            visible: pill.dot.a > 0
            anchors.verticalCenter: parent.verticalCenter
        }
        IconoFundido {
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
