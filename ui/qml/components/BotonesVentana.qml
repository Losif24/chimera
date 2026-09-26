// BotonesVentana.qml — minimizar, maximizar y cerrar una `VentanaSinMarco`,
// al tamaño de los de Windows.
import QtQuick
import QtQuick.Controls.Basic

Row {
    id: botones

    //: La `VentanaSinMarco` que manejan.
    property var ventana: null
    //: El alto de la barra de título en la que van.
    property int alto: 30
    // Con guarda: al crearse, `ventana` puede llegar después que este enlace.
    readonly property bool _maximizada: !!botones.ventana && botones.ventana._isMaximized

    spacing: 0

    component Boton: Rectangle {
        id: boton
        property string iconName: ""
        property bool closeButton: false
        property string tip: ""
        signal clicked()
        width: 42
        height: botones.alto
        color: raton.containsMouse
               ? (boton.closeButton ? theme.danger : theme.raised) : "transparent"
        Behavior on color { ColorAnimation { duration: theme.fast } }
        Icon {
            anchors.centerIn: parent
            name: boton.iconName
            size: 14
            tint: raton.containsMouse ? theme.ink : theme.ink_dim
        }
        MouseArea {
            id: raton
            anchors.fill: parent
            hoverEnabled: true
            onClicked: boton.clicked()
        }
        ToolTip.visible: raton.containsMouse && boton.tip !== ""
        ToolTip.delay: 700
        ToolTip.text: boton.tip
    }

    Boton { iconName: "win-minimize"; tip: "Minimizar"; onClicked: botones.ventana.showMinimized() }
    Boton {
        iconName: botones._maximizada ? "win-restore" : "win-maximize"
        tip: botones._maximizada ? "Restaurar" : "Maximizar"
        onClicked: botones.ventana._toggleMaximized()
    }
    Boton { iconName: "close"; closeButton: true; tip: "Cerrar"; onClicked: botones.ventana.close() }
}
