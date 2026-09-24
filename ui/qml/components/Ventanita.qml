// Ventanita.qml — un diálogo pequeño con la piel de la ventana: título, cuerpo y botones al pie.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Popup {
    id: root

    property string title: ""
    default property alias content: cuerpo.data
    property alias botones: pie.data

    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    padding: 0
    anchors.centerIn: Overlay.overlay
    width: 460

    Overlay.modal: Rectangle { color: Qt.rgba(0, 0, 0, 0.5) }
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: theme.fast } }
    exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: theme.fast } }

    background: Rectangle {
        color: theme.overlay
        radius: theme.radius_large
        border.width: 1
        border.color: theme.border_strong
    }

    contentItem: ColumnLayout {
        spacing: 0

        Item {
            Layout.fillWidth: true
            Layout.preferredHeight: 40
            Text {
                anchors.left: parent.left
                anchors.leftMargin: 16
                anchors.right: cerrar.left
                anchors.rightMargin: 8
                anchors.verticalCenter: parent.verticalCenter
                text: root.title
                color: theme.ink
                font.pixelSize: theme.small
                font.family: theme.ui
                font.weight: Font.DemiBold
                font.letterSpacing: 0.6
                elide: Text.ElideMiddle
            }
            IconButton {
                id: cerrar
                anchors.right: parent.right
                anchors.rightMargin: 6
                anchors.verticalCenter: parent.verticalCenter
                iconName: "close"
                tip: "Cerrar  (Esc)"
                onClicked: root.close()
            }
            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }
        }

        ColumnLayout {
            id: cuerpo
            Layout.fillWidth: true
            Layout.margins: 16
            spacing: 10
        }

        RowLayout {
            id: pie
            Layout.fillWidth: true
            Layout.leftMargin: 16
            Layout.rightMargin: 16
            Layout.bottomMargin: 14
            spacing: 8
        }
    }
}
