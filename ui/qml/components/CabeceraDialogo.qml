// CabeceraDialogo.qml — el título de un `Dialog`, con los colores del tema.
//
// La cabecera de fábrica de Qt Quick Controls es una franja blanca con texto
// negro: en una ventana oscura parecía otro programa. Transparente, deja ver el
// fondo redondeado que ya pone cada diálogo.
import QtQuick

Item {
    property string texto: ""
    implicitHeight: 44

    Text {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.leftMargin: theme.space_3
        anchors.rightMargin: theme.space_3
        text: parent.texto
        elide: Text.ElideRight
        color: theme.ink
        font.family: theme.ui
        font.pixelSize: theme.body + 1
        font.weight: Font.DemiBold
    }
}
