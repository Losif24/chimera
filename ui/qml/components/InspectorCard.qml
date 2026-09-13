// InspectorCard.qml — la ficha corta del archivo señalado.
//
// Un panel con nueve pestañas contesta mucho pero tarde: hay que buscar la
// pestaña, leerla y volver.  Esta tarjeta contesta lo de siempre —qué es, quién
// tira de él y de quién tira— sin apartar la vista del grafo.
import QtQuick
import QtQuick.Layouts

Rectangle {
    id: card

    property var info: ({})
    readonly property bool hasInfo: info && info.path !== undefined

    implicitWidth: 300
    implicitHeight: column.implicitHeight + 22
    radius: theme.radius
    color: theme.overlay
    border.width: 1
    border.color: theme.border_strong
    opacity: hasInfo ? 1 : 0
    visible: opacity > 0.01

    Behavior on opacity { NumberAnimation { duration: theme.fast } }

    Rectangle {
        width: 3
        height: parent.height - 16
        radius: 1.5
        x: 0
        anchors.verticalCenter: parent.verticalCenter
        color: card.hasInfo ? card.info.roleColor : "transparent"
    }

    ColumnLayout {
        id: column
        anchors.fill: parent
        anchors.margins: 11
        anchors.leftMargin: 15
        spacing: 5

        Text {
            Layout.fillWidth: true
            text: card.hasInfo ? card.info.name : ""
            color: theme.ink
            font.pixelSize: theme.medium
            font.family: theme.ui
            font.weight: Font.DemiBold
            elide: Text.ElideMiddle
        }
        Text {
            Layout.fillWidth: true
            text: card.hasInfo ? card.info.folder : ""
            color: theme.ink_faint
            font.pixelSize: theme.tiny
            font.family: theme.mono
            elide: Text.ElideMiddle
        }

        Row {
            spacing: 6
            Layout.topMargin: 2
            Rectangle {
                width: roleText.width + 14
                height: 18
                radius: 9
                color: "transparent"
                border.width: 1
                border.color: card.hasInfo ? card.info.roleColor : "transparent"
                Text {
                    id: roleText
                    anchors.centerIn: parent
                    text: card.hasInfo ? card.info.role : ""
                    color: card.hasInfo ? card.info.roleColor : "transparent"
                    font.pixelSize: theme.tiny
                    font.family: theme.ui
                    font.weight: Font.DemiBold
                }
            }
            Rectangle {
                width: cycleText.width + 14
                height: 18
                radius: 9
                visible: card.hasInfo && card.info.inCycle
                color: "transparent"
                border.width: 1
                border.color: theme.danger
                Text {
                    id: cycleText
                    anchors.centerIn: parent
                    text: "en un ciclo"
                    color: theme.danger
                    font.pixelSize: theme.tiny
                    font.family: theme.ui
                    font.weight: Font.DemiBold
                }
            }
        }

        // Las tres cifras que se miran siempre, en columnas de ancho fijo para
        // que no bailen al cambiar de archivo.
        Row {
            Layout.topMargin: 4
            spacing: 0
            Repeater {
                model: card.hasInfo ? [
                    {"n": card.info.usedBy,    "t": "usado por"},
                    {"n": card.info.dependsOn, "t": "depende de"},
                    {"n": card.info.lines,     "t": "líneas"}
                ] : []
                delegate: Column {
                    required property var modelData
                    width: 88
                    spacing: 1
                    Text {
                        text: modelData.n
                        color: theme.ink
                        font.pixelSize: 17
                        font.family: theme.mono
                        font.weight: Font.DemiBold
                    }
                    Text {
                        text: modelData.t
                        color: theme.ink_faint
                        font.pixelSize: theme.tiny
                        font.family: theme.ui
                    }
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.topMargin: 4
            Layout.preferredHeight: 1
            color: theme.border
            visible: card.hasInfo && card.info.doc !== ""
        }
        Text {
            Layout.fillWidth: true
            visible: card.hasInfo && card.info.doc !== ""
            text: card.hasInfo ? card.info.doc : ""
            color: theme.ink_dim
            font.pixelSize: theme.small
            font.family: theme.ui
            wrapMode: Text.WordWrap
            maximumLineCount: 3
            elide: Text.ElideRight
        }
        Text {
            Layout.fillWidth: true
            text: card.hasInfo ? "clasificado así porque " + card.info.proof : ""
            color: theme.ink_faint
            font.pixelSize: theme.tiny
            font.family: theme.ui
            wrapMode: Text.WordWrap
            maximumLineCount: 2
            elide: Text.ElideRight
        }
    }
}
