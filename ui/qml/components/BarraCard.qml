// BarraCard.qml — la ficha de una barra de gráfica (reparto, tamaños): su cifra y los archivos más grandes.
// Un clic en un archivo lo elige en el mapa; se queda mientras el ratón está encima.
import QtQuick
import QtQuick.Layouts

Rectangle {
    id: card

    property var info: ({})
    readonly property bool hasInfo: info && info.titulo !== undefined
    readonly property bool hovered: sobre.hovered

    signal picked(string path)

    width: 300
    height: column.implicitHeight + 16
    radius: theme.radius
    color: Qt.alpha(theme.overlay, 0.97)
    border.width: 1
    border.color: sobre.hovered ? theme.ink_faint : theme.border_strong
    opacity: hasInfo ? 1 : 0
    visible: opacity > 0.01

    Behavior on opacity { NumberAnimation { duration: theme.fast } }
    Behavior on border.color { ColorAnimation { duration: theme.fast } }
    //: Como la ficha del archivo: sube 4 px al aparecer y flota con sombra en dos capas.
    transform: Translate {
        y: card.hasInfo || theme.reducedMotion === true ? 0 : 4
        Behavior on y { NumberAnimation { duration: theme.fast; easing.type: Easing.OutCubic } }
    }
    Rectangle { z: -1; x: -1; y: 1; width: parent.width + 2; height: parent.height + 2; radius: parent.radius + 1; color: "#33000000" }
    Rectangle { z: -2; x: -3; y: 4; width: parent.width + 6; height: parent.height + 6; radius: parent.radius + 3; color: "#1a000000" }

    HoverHandler { id: sobre }

    Rectangle {
        width: 3
        height: parent.height - 14
        radius: 1.5
        anchors.verticalCenter: parent.verticalCenter
        color: card.hasInfo ? card.info.color : "transparent"
    }

    ColumnLayout {
        id: column
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.leftMargin: 13
        anchors.rightMargin: 8
        anchors.topMargin: 8
        spacing: 2

        Text {
            Layout.fillWidth: true
            text: card.hasInfo ? card.info.titulo : ""
            color: theme.ink
            font.pixelSize: theme.medium
            font.family: theme.ui
            font.weight: Font.DemiBold
            elide: Text.ElideRight
        }
        Text {
            Layout.fillWidth: true
            text: card.hasInfo ? card.info.resumen : ""
            color: theme.ink_dim
            font.pixelSize: theme.small
            font.family: theme.ui
            elide: Text.ElideRight
        }
        Repeater {
            model: card.hasInfo ? card.info.archivos : []
            delegate: Rectangle {
                required property var modelData
                Layout.fillWidth: true
                Layout.preferredHeight: 22
                radius: theme.radius_small
                color: fila.containsMouse ? Qt.alpha(theme.ink, 0.08) : "transparent"
                Behavior on color { ColorAnimation { duration: theme.fast } }
                Text {
                    anchors.left: parent.left
                    anchors.leftMargin: 4
                    anchors.right: detalle.left
                    anchors.rightMargin: 8
                    anchors.verticalCenter: parent.verticalCenter
                    text: modelData.name
                    color: theme.ink
                    font.pixelSize: theme.small
                    font.family: theme.ui
                    elide: Text.ElideMiddle
                }
                Text {
                    id: detalle
                    anchors.right: parent.right
                    anchors.rightMargin: 4
                    anchors.verticalCenter: parent.verticalCenter
                    text: modelData.detalle
                    color: theme.ink_faint
                    font.pixelSize: theme.tiny
                    font.family: theme.ui
                }
                MouseArea {
                    id: fila
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: card.picked(modelData.path)
                }
            }
        }
        Text {
            Layout.fillWidth: true
            visible: card.hasInfo && card.info.total > card.info.archivos.length
            text: card.hasInfo ? "y " + (card.info.total - card.info.archivos.length) + " más" : ""
            color: theme.ink_faint
            font.pixelSize: theme.tiny
            font.family: theme.ui
        }
    }
}
