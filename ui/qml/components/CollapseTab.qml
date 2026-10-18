// CollapseTab.qml — la pestaña que colapsa un panel lateral a una tira de
// iconos.
//
// Vive DEL TODO fuera del panel, pegada a su borde (`left: 100%` en CSS
// sería esto): no a caballo, no la mitad dentro y la mitad fuera. Flota
// sobre lo que haya al otro lado sin tocar el ancho del panel, porque es
// un hijo posicionado con anchors, no un miembro del Layout.
//
// Sólo el lado de fuera lleva esquina redondeada — el lado pegado al panel
// va recto, como si naciera de él y no como una pastilla suelta al lado.
// Qt Quick no tiene radio por esquina en Rectangle, así que se dibuja
// redondo entero y se tapa el lado pegado con un rectángulo recto encima.
//
// La flecha no mira «a la izquierda» o «a la derecha» porque sí: mira
// hacia donde va a aparecer el panel si se pulsa. Colapsado, hacia donde
// se abre; expandido, hacia donde se cierra. Eso es lo mismo que decir
// «colapsado apunta hacia el panel, expandido apunta hacia fuera», y por
// eso el sentido depende de qué lado está pegado, no de un valor fijo.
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

    implicitWidth: 18
    implicitHeight: 44
    radius: 9
    color: mouse.containsMouse ? theme.raised : theme.surface
    border.width: 1
    border.color: mouse.containsMouse ? theme.border_strong : theme.border
    Behavior on color { ColorAnimation { duration: theme.fast } }
    Behavior on border.color { ColorAnimation { duration: theme.fast } }

    // Cuadra el lado pegado al panel tapando su esquina redonda: sin esto
    // las cuatro esquinas salen redondas y la pestaña parece flotar suelta
    // en vez de nacer del borde del panel.
    Rectangle {
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.left: tab.attachedLeft ? parent.left : undefined
        anchors.right: tab.attachedLeft ? undefined : parent.right
        width: parent.radius
        color: parent.color
        Behavior on color { ColorAnimation { duration: theme.fast } }
    }

    IconoFundido {
        anchors.centerIn: parent
        name: "chevron-right"
        size: 12
        tint: mouse.containsMouse ? theme.ink : theme.ink_dim
        rotation: tab.pointsRight ? 0 : 180
        Behavior on rotation { NumberAnimation { duration: theme.normal; easing.type: Easing.OutCubic } }
    }

    MouseArea {
        id: mouse
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: tab.activated()
        ToolTip.visible: containsMouse && tab.tip !== ""
        ToolTip.delay: 500
        ToolTip.text: tab.tip
    }
}
