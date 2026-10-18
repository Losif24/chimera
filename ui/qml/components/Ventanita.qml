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
    //: Entra con fundido y crece del 97 % (190 ms); sale más corta (110 ms) y apenas encoge.
    //: Con animaciones reducidas, sólo el fundido y de golpe (las duraciones del tema son 0).
    enter: Transition { ParallelAnimation {
        NumberAnimation { property: "opacity"; from: 0; to: 1; duration: theme.normal; easing.type: Easing.OutCubic }
        NumberAnimation { property: "scale"; from: theme.reducedMotion === true ? 1 : 0.97; to: 1; duration: theme.normal; easing.type: Easing.OutCubic }
    } }
    exit: Transition { ParallelAnimation {
        NumberAnimation { property: "opacity"; from: 1; to: 0; duration: theme.fast; easing.type: Easing.OutCubic }
        NumberAnimation { property: "scale"; from: 1; to: theme.reducedMotion === true ? 1 : 0.98; duration: theme.fast; easing.type: Easing.OutCubic }
    } }

    background: Rectangle {
        color: theme.overlay
        radius: theme.radius_large
        border.width: 1
        border.color: theme.border_strong
        //: Sombra en dos capas bajo el canto (entra y sale con la ventanita).
        Rectangle { z: -1; x: -1; y: 1; width: parent.width + 2; height: parent.height + 2; radius: parent.radius + 1; color: "#33000000" }
        Rectangle { z: -2; x: -3; y: 4; width: parent.width + 6; height: parent.height + 6; radius: parent.radius + 3; color: "#1a000000" }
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
