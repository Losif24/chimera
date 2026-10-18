// ThemedMenuItem.qml — una entrada de menú al estilo de un IDE: marca de
// activado a la izquierda, atajo gris a la derecha y flecha si abre submenú.
//
// Es el delegado de `ThemedMenu` (para las `Action`) y también se usa suelto
// en listas que se rellenan solas —recientes, proyectos—, que un delegado no
// alcanza: sin esto esas entradas salían con el aspecto de fábrica de Qt.
import QtQuick
import QtQuick.Controls.Basic

MenuItem {
    id: entry

    //: El atajo que se escribe a la derecha. Con una `Action` sale de su
    //: propiedad `hint` (ver `MenuAction` en CodeEditor.qml).
    property string hint: entry.action && entry.action.hint ? entry.action.hint : ""
    //: Sitio para la marca aunque esta entrada no la lleve: así todas las del
    //: menú empiezan a la misma altura.
    property bool checkColumn: true
    //: Marca fija, sin `checkable` —que se invierte sola al pulsar—: el
    //: proyecto que ya está abierto, por ejemplo.
    property bool marked: false
    //: Un título que agrupa las entradas de debajo: más pequeño, sin resaltarse ni poder pulsarse.
    property bool titulo: false
    //: Icono de línea a la izquierda (nombre de `render/icons.py`); sin él la entrada queda como siempre.
    property string iconName: ""
    //: Acción que borra o pierde algo: se tiñe de peligro.
    property bool danger: false

    enabled: !entry.titulo
    implicitHeight: entry.titulo ? 20 : 22
    leftPadding: 0
    rightPadding: 0

    indicator: Item {}
    arrow: Icon {
        visible: entry.subMenu !== null
        x: entry.width - width - 10
        anchors.verticalCenter: parent.verticalCenter
        name: "chevron-right"
        size: 9
        tint: entry.highlighted ? theme.accent : theme.ink_faint
    }

    background: Rectangle {
        anchors.fill: parent
        anchors.leftMargin: 4
        anchors.rightMargin: 4
        radius: theme.radius_small
        color: entry.highlighted && entry.enabled ? theme.accent_soft : "transparent"
    }

    contentItem: Item {
        implicitWidth: label.implicitWidth + hintText.implicitWidth
                       + (entry.iconName !== "" ? 32 : entry.checkColumn ? 24 : 12) + 40
        implicitHeight: entry.implicitHeight

        Icon {
            visible: (entry.checkable && entry.checked) || entry.marked
            x: 9
            anchors.verticalCenter: parent.verticalCenter
            name: "check"
            size: 10
            tint: theme.accent
        }
        Icon {
            visible: entry.iconName !== ""
            x: 10
            anchors.verticalCenter: parent.verticalCenter
            name: entry.iconName
            size: 13
            opacity: entry.enabled ? 1 : 0.5
            tint: entry.danger ? theme.danger : entry.highlighted ? theme.accent : theme.ink_faint
        }
        Text {
            id: label
            anchors.left: parent.left
            anchors.leftMargin: entry.iconName !== "" ? 32 : entry.checkColumn ? 24 : 12
            anchors.right: hintText.left
            anchors.rightMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            text: entry.text
            elide: Text.ElideRight
            color: !entry.enabled ? theme.ink_faint
                 : entry.danger ? theme.danger
                 : entry.highlighted ? theme.accent : theme.ink_dim
            font.pixelSize: entry.titulo ? theme.tiny : theme.small
            font.weight: entry.titulo ? Font.DemiBold : Font.Normal
            font.family: theme.ui
        }
        Text {
            id: hintText
            anchors.right: parent.right
            anchors.rightMargin: entry.subMenu !== null ? 24 : 12
            anchors.verticalCenter: parent.verticalCenter
            text: entry.hint
            color: theme.ink_faint
            opacity: entry.enabled ? 1 : 0.6
            font.pixelSize: theme.tiny
            font.family: theme.ui
        }
    }
}
