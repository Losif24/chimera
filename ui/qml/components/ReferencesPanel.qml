// ReferencesPanel.qml — una lista de sitios en el código, clicable.
//
// Sirve para las preguntas que dan una lista en vez de un salto único:
// «buscar referencias», «ir a definición» cuando hay más de una posible,
// «problemas del proyecto» y «buscar texto». El título dice cuál toca cada
// vez; la fila es la misma. Cada fila puede llevar un `badge` —un símbolo
// corto y su color— para lo que haga falta remarcar: el rombo de «esto es
// la definición», el triángulo de una violación de capas, nada si no hace
// falta ninguno.
//
// `searchable: true` cambia el título fijo por un campo de texto: la única
// de las cuatro preguntas de arriba que necesita que el propio panel pida
// algo, en vez de recibirlo ya calculado.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

ColumnLayout {
    id: root

    property string title: ""
    property bool searchable: false
    //: Distinguir mayúsculas al buscar.  Lo enseña sólo el modo búsqueda;
    //: quien lo escucha decide qué hacer con él (ver `CodeEditor.qml`).
    property bool caseSensitive: false
    property string searchQuery: ""
    property string searchPlaceholder: "buscar…"
    //: [{path, line, text, isDefinition}] o [{path, line, text, badge, badgeColor}]
    property var results: []
    property string footer: ""
    signal jumpRequested(string path, int line)
    signal closeRequested()
    signal searchSubmitted(string query)

    function focusSearch() { searchField.forceActiveFocus(); searchField.selectAll(); }

    spacing: 0

    Rectangle {
        Layout.fillWidth: true
        Layout.preferredHeight: 30
        color: theme.surface

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: theme.space_2
            anchors.rightMargin: 4
            spacing: theme.space_2

            TextField {
                id: searchField
                HoverHandler { cursorShape: Qt.IBeamCursor }
                visible: root.searchable
                Layout.fillWidth: true
                placeholderText: root.searchPlaceholder
                text: root.searchQuery
                color: theme.ink
                font.pixelSize: theme.small
                font.family: theme.ui
                leftPadding: 6
                topPadding: 3
                bottomPadding: 3
                background: Item {}
                Keys.onReturnPressed: root.searchSubmitted(searchField.text)
            }
            Text {
                visible: !root.searchable
                Layout.fillWidth: true
                text: root.title
                elide: Text.ElideRight
                color: theme.ink_dim
                font.pixelSize: theme.small
                font.family: theme.ui
                font.weight: Font.DemiBold
            }
            IconButton {
                visible: root.searchable
                text: "Aa"
                active: root.caseSensitive
                tip: root.caseSensitive
                     ? "Distinguiendo mayúsculas y minúsculas"
                     : "Sin distinguir mayúsculas y minúsculas"
                onClicked: {
                    root.caseSensitive = !root.caseSensitive;
                    if (searchField.text.length > 0)
                        root.searchSubmitted(searchField.text);
                }
            }
            IconButton {
                iconName: "close"
                iconSize: 11
                tip: "Cerrar"
                onClicked: root.closeRequested()
            }
        }
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }
    }

    Text {
        visible: root.searchable && root.title !== ""
        Layout.fillWidth: true
        Layout.leftMargin: theme.space_2
        Layout.topMargin: 3
        text: root.title
        color: theme.ink_faint
        font.pixelSize: theme.tiny
        font.family: theme.ui
    }

    ListView {
        id: list
        boundsBehavior: Flickable.StopAtBounds
        flickDeceleration: 3000
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        spacing: 1
        model: root.results
        ScrollBar.vertical: ThinScrollBar {}

        delegate: Rectangle {
            id: rowDelegate
            required property var modelData
            readonly property string _badge: modelData.badge !== undefined ? modelData.badge
                                             : (modelData.isDefinition ? "◆" : "")
            readonly property color _badgeColor: modelData.badgeColor !== undefined
                                                 ? modelData.badgeColor : theme.accent
            width: list.width
            height: 32
            color: rHover.containsMouse ? theme.raised : "transparent"

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: theme.space_2
                anchors.rightMargin: theme.space_2
                spacing: theme.space_2

                Text {
                    visible: rowDelegate._badge !== ""
                    text: rowDelegate._badge
                    color: rowDelegate._badgeColor
                    font.pixelSize: theme.tiny
                }
                Text {
                    text: rowDelegate.modelData.path.split("/").pop() + ":" + rowDelegate.modelData.line
                    color: theme.ink_dim
                    font.pixelSize: theme.small
                    font.family: theme.mono
                    font.weight: Font.DemiBold
                }
                Text {
                    Layout.fillWidth: true
                    text: rowDelegate.modelData.text
                    elide: Text.ElideRight
                    color: theme.ink_faint
                    font.pixelSize: theme.small
                    font.family: theme.mono
                }
            }
            MouseArea {
                id: rHover
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: root.jumpRequested(rowDelegate.modelData.path, rowDelegate.modelData.line)
            }
            ToolTip.visible: rHover.containsMouse
            ToolTip.delay: 700
            ToolTip.text: rowDelegate.modelData.path
        }

        Text {
            anchors.centerIn: parent
            visible: list.count === 0
            text: "Sin resultados."
            color: theme.ink_faint
            font.pixelSize: theme.small
            font.family: theme.ui
        }
    }

    Text {
        visible: root.footer !== ""
        Layout.fillWidth: true
        Layout.margins: theme.space_2
        text: root.footer
        color: theme.ink_faint
        font.pixelSize: theme.tiny
        font.family: theme.ui
    }
}
