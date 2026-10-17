// BarraMenus.qml — los menús de la barra de título (Archivo, Editar…) con la piel
// de la ventana: sin fondo propio, rótulos tenues y un bloque al abrirse.
// Los menús van dentro como con un `MenuBar` (lo es): `ThemedMenu { title: … }`.
import QtQuick
import QtQuick.Controls.Basic

MenuBar {
    background: Item {}
    delegate: MenuBarItem {
        id: menuTitle
        implicitHeight: 22
        leftPadding: 8
        rightPadding: 8
        topPadding: 0
        bottomPadding: 0
        contentItem: Text {
            text: menuTitle.text
            color: menuTitle.highlighted ? theme.ink : theme.ink_dim
            font.pixelSize: theme.small
            font.family: theme.ui
            verticalAlignment: Text.AlignVCenter
            horizontalAlignment: Text.AlignHCenter
        }
        background: Rectangle {
            radius: theme.radius_small
            color: menuTitle.highlighted ? theme.raised : "transparent"
        }
    }
}
