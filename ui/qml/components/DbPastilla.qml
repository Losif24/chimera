// DbPastilla.qml — la pastilla de cifra o estado del área de bases de datos (Perfil,
// Salud, Servidor, Panorama, Gráfica). Hueca con borde, o rellena para lo que importa.
import QtQuick

Rectangle {
    id: pastilla
    property string texto: ""
    //: Rellena (bloque invertido) para marcar lo importante.
    property bool lleno: false
    //: 18 px de alto en vez de 22, para ir junto a un título pequeño.
    property bool compacta: false

    implicitWidth: rotulo.implicitWidth + (compacta ? 12 : 18)
    implicitHeight: compacta ? 18 : 22
    radius: height / 2
    color: lleno ? theme.accent : "transparent"
    border.width: lleno ? 0 : 1
    border.color: theme.border_strong

    Text {
        id: rotulo
        anchors.centerIn: parent
        text: pastilla.texto
        color: pastilla.lleno ? theme.ink_inverse : theme.ink_dim
        font.pixelSize: theme.tiny
        font.family: theme.ui
        font.weight: Font.DemiBold
        font.letterSpacing: pastilla.lleno && !pastilla.compacta ? 1 : 0
    }
}
