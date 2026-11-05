// CollapseTab.qml — la pestaña que colapsa un panel lateral a una tira de
// iconos.
//
// Una cápsula centrada SOBRE el tirador del SplitView: el tirador la parte
// en dos mitades iguales, así no hay bordes que se pisen con los del panel.
// Flota (hija posicionada, no del Layout) sin tocar el ancho del panel.
//
// La flecha mira hacia donde va a moverse el borde al pulsar: colapsado,
// hacia donde se abre; expandido, hacia donde se cierra. El sentido depende
// de qué lado está el panel (`attachedLeft`), no de un valor fijo.
import QtQuick
import QtQuick.Controls.Basic

Rectangle {
    id: tab

    property bool collapsed: false
    //: true si el lado pegado al panel es el IZQUIERDO de esta pestaña
    //: (o sea: el panel está a la izquierda, la pestaña cuelga de su borde
    //: derecho). false si es al revés.
    property bool attachedLeft: true
    property string tip: ""
    signal activated()

    readonly property bool pointsRight: attachedLeft ? collapsed : !collapsed

    implicitWidth: 14
    implicitHeight: 40
    radius: width / 2
    color: mouse.containsMouse ? theme.raised : theme.surface
    border.width: 1
    border.color: mouse.containsMouse ? theme.border_strong : theme.border
    Behavior on color { ColorAnimation { duration: theme.fast } }
    Behavior on border.color { ColorAnimation { duration: theme.fast } }
    //: Se hunde al 96 % al pulsar, como Pill e IconButton.
    scale: mouse.pressed && theme.reducedMotion !== true ? 0.96 : 1.0
    Behavior on scale { NumberAnimation { duration: 150; easing.type: Easing.OutQuad } }

    //: Sombra corta de dos capas: se lee por encima del tirador y del mapa.
    Rectangle { z: -1; x: -1; y: 1; width: parent.width + 2; height: parent.height + 2; radius: parent.radius + 1; color: "#26000000" }
    Rectangle { z: -2; x: -2; y: 3; width: parent.width + 4; height: parent.height + 4; radius: parent.radius + 2; color: "#14000000" }

    IconoFundido {
        anchors.centerIn: parent
        name: "chevron-right"
        size: 10
        tint: mouse.containsMouse ? theme.ink : theme.ink_dim
        rotation: tab.pointsRight ? 0 : 180
        Behavior on rotation { NumberAnimation { duration: theme.normal; easing.type: Easing.OutCubic } }
    }

    MouseArea {
        id: mouse
        //: 4 px más de blanco arriba y abajo: la cápsula es fina, el clic no.
        anchors.fill: parent
        anchors.topMargin: -4
        anchors.bottomMargin: -4
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: tab.activated()
        ToolTip.visible: containsMouse && tab.tip !== ""
        ToolTip.delay: 500
        ToolTip.text: tab.tip
    }
}
