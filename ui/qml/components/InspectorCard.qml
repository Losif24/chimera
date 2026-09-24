// InspectorCard.qml — la ficha corta del archivo señalado, sin apartar la vista del grafo.
// Compacta por omisión (nombre, papel y cifras); la flecha o la tecla I despliegan descripción y motivo.
import QtQuick
import QtQuick.Layouts

Rectangle {
    id: card

    property var info: ({})
    property bool expanded: false
    signal toggleRequested()
    readonly property bool hasInfo: info && info.path !== undefined
    readonly property bool hasDetail: hasInfo && (info.doc !== "" || info.proof !== "")

    width: Math.max(236, Math.min(360, column.implicitWidth + 24))
    height: column.implicitHeight + 16
    radius: theme.radius
    color: Qt.alpha(theme.overlay, 0.96)
    border.width: 1
    border.color: theme.border_strong
    opacity: hasInfo ? 1 : 0
    visible: opacity > 0.01

    Behavior on opacity { NumberAnimation { duration: theme.fast } }
    Behavior on height { NumberAnimation { duration: theme.fast; easing.type: Easing.OutCubic } }

    Rectangle {
        width: 3
        height: parent.height - 14
        radius: 1.5
        anchors.verticalCenter: parent.verticalCenter
        color: card.hasInfo ? card.info.roleColor : "transparent"
    }

    ColumnLayout {
        id: column
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.leftMargin: 13
        anchors.rightMargin: 8
        anchors.topMargin: 8
        spacing: 3

        // ── renglón 1: logo, nombre, papel, ciclo y la flecha ───────────────
        RowLayout {
            Layout.fillWidth: true
            spacing: 6

            Image {
                source: card.hasInfo && card.info.langIcon ? card.info.langIcon : ""
                visible: source != ""
                sourceSize.width: 28
                sourceSize.height: 28
                Layout.preferredWidth: 14
                Layout.preferredHeight: 14
                smooth: true
                mipmap: true
            }
            Text {
                Layout.fillWidth: true
                Layout.maximumWidth: 190
                text: card.hasInfo ? card.info.name : ""
                color: theme.ink
                font.pixelSize: theme.medium
                font.family: theme.ui
                font.weight: Font.DemiBold
                elide: Text.ElideMiddle
            }
            Chip { texto: card.hasInfo ? card.info.role : ""; tinta: card.hasInfo ? card.info.roleColor : theme.ink_faint }
            Chip { texto: "en un ciclo"; tinta: theme.danger; visible: card.hasInfo && card.info.inCycle }
            Item {
                Layout.preferredWidth: 20
                Layout.preferredHeight: 18
                visible: card.hasDetail
                Icon {
                    anchors.centerIn: parent
                    name: "chevron-down"
                    size: 12
                    tint: flecha.containsMouse ? theme.ink : theme.ink_faint
                    rotation: card.expanded ? 180 : 0
                    Behavior on rotation { NumberAnimation { duration: theme.fast } }
                }
                MouseArea {
                    id: flecha
                    anchors.fill: parent
                    anchors.margins: -4
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: card.toggleRequested()
                }
            }
        }

        // ── renglón 2: carpeta y las tres cifras en línea ────────────────────
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Text {
                Layout.maximumWidth: 110
                text: card.hasInfo ? card.info.folder : ""
                visible: text !== ""
                color: theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.mono
                elide: Text.ElideMiddle
            }
            Text {
                Layout.fillWidth: true
                textFormat: Text.StyledText
                text: !card.hasInfo ? "" :
                      "usado por " + card.cifra(card.info.usedBy) + "  ·  depende de "
                      + card.cifra(card.info.dependsOn) + "  ·  " + card.cifra(card.info.lines) + " líneas"
                color: theme.ink_faint
                font.pixelSize: theme.small
                font.family: theme.ui
            }
        }

        // ── desplegado: la descripción y por qué se clasificó así ──────────
        Rectangle {
            Layout.fillWidth: true
            Layout.topMargin: 3
            Layout.preferredHeight: 1
            color: theme.border
            visible: card.expanded && card.hasDetail
        }
        Text {
            Layout.fillWidth: true
            Layout.maximumWidth: 330
            visible: card.expanded && card.hasInfo && card.info.doc !== ""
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
            Layout.maximumWidth: 330
            Layout.bottomMargin: 1
            visible: card.expanded && card.hasInfo && card.info.proof !== ""
            text: card.hasInfo ? "clasificado así porque " + card.info.proof : ""
            color: theme.ink_faint
            font.pixelSize: theme.tiny
            font.family: theme.ui
            wrapMode: Text.WordWrap
            maximumLineCount: 2
            elide: Text.ElideRight
        }
    }

    // La cifra en blanco y en negrita; la palabra que la acompaña, tenue.
    function cifra(n) {
        return "<b><font color=\"" + theme.ink + "\">" + n + "</font></b>";
    }

    component Chip: Rectangle {
        property string texto: ""
        property color tinta: theme.ink_faint
        implicitWidth: chipText.implicitWidth + 12
        implicitHeight: 16
        radius: 8
        color: "transparent"
        border.width: 1
        border.color: tinta
        Text {
            id: chipText
            anchors.centerIn: parent
            text: parent.texto
            color: parent.tinta
            font.pixelSize: theme.tiny
            font.family: theme.ui
            font.weight: Font.DemiBold
        }
    }
}
