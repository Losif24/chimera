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
//
// `replaceMode` añade el campo «reemplazar por» y deja cada coincidencia
// con su casilla: lo tachado es lo que se va y lo verde lo que entra.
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
    //: y, al reemplazar, [{path, rel, line, col, key, before, match, after}]
    property var results: []
    property string footer: ""

    property bool replaceMode: false
    property string replaceText: ""
    property bool wholeWord: false
    //: {clave: true} de las coincidencias desmarcadas.
    property var excluded: ({})
    property bool canUndo: false

    signal jumpRequested(string path, int line)
    signal closeRequested()
    signal searchSubmitted(string query)
    signal replaceRequested()
    signal undoRequested()

    function focusSearch() { searchField.forceActiveFocus(); searchField.selectAll(); }

    readonly property int _marcadas: {
        var n = 0;
        for (var i = 0; i < root.results.length; i++)
            if (!root.excluded[root.results[i].key]) n++;
        return n;
    }
    function _alternar(clave) {
        var siguiente = {};
        for (var k in root.excluded) siguiente[k] = true;
        if (siguiente[clave]) delete siguiente[clave]; else siguiente[clave] = true;
        root.excluded = siguiente;
    }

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
                font.family: root.replaceMode ? theme.mono : theme.ui
                leftPadding: 6
                topPadding: 3
                bottomPadding: 3
                background: Item {}
                onTextChanged: root.searchQuery = text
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
                visible: root.replaceMode
                text: "ab"
                active: root.wholeWord
                tip: root.wholeWord ? "Sólo palabras completas" : "También dentro de otras palabras"
                onClicked: {
                    root.wholeWord = !root.wholeWord;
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

    // La segunda fila del modo reemplazar: por qué se cambia y el botón.
    Rectangle {
        visible: root.replaceMode
        Layout.fillWidth: true
        Layout.preferredHeight: 30
        color: theme.surface

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: theme.space_2
            anchors.rightMargin: 4
            spacing: theme.space_2

            TextField {
                id: replaceField
                HoverHandler { cursorShape: Qt.IBeamCursor }
                Layout.fillWidth: true
                placeholderText: "reemplazar por…"
                text: root.replaceText
                color: theme.ink
                font.pixelSize: theme.small
                font.family: theme.mono
                leftPadding: 6
                topPadding: 3
                bottomPadding: 3
                background: Item {}
                onTextChanged: root.replaceText = text
                Keys.onReturnPressed: if (root._marcadas > 0) root.replaceRequested()
            }
            Text {
                visible: root.canUndo
                text: "Deshacer"
                color: undoMouse.containsMouse ? theme.accent : theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.ui
                font.underline: undoMouse.containsMouse
                MouseArea {
                    id: undoMouse
                    anchors.fill: parent
                    anchors.margins: -4
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: root.undoRequested()
                }
                ToolTip.visible: undoMouse.containsMouse
                ToolTip.delay: 500
                ToolTip.text: "Devuelve los archivos a como estaban antes del último reemplazo"
            }
            IconButton {
                text: "Reemplazar (" + root._marcadas + ")"
                enabled: root._marcadas > 0
                active: root._marcadas > 0
                tip: "Cambia en disco las coincidencias marcadas  (Intro)"
                onClicked: root.replaceRequested()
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
            readonly property bool _marcada: root.replaceMode && !root.excluded[modelData.key]
            width: list.width
            height: 32
            color: rHover.containsMouse ? theme.raised : "transparent"

            MouseArea {
                id: rHover
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: root.jumpRequested(rowDelegate.modelData.path, rowDelegate.modelData.line)
            }

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: theme.space_2
                anchors.rightMargin: theme.space_2
                spacing: theme.space_2

                // La casilla: desmarcada, esa coincidencia se queda como está.
                Rectangle {
                    visible: root.replaceMode
                    Layout.preferredWidth: 13
                    Layout.preferredHeight: 13
                    radius: 3
                    color: rowDelegate._marcada ? theme.accent : "transparent"
                    border.width: 1
                    border.color: rowDelegate._marcada ? theme.accent : theme.border_strong
                    Icon {
                        anchors.centerIn: parent
                        visible: rowDelegate._marcada
                        name: "check"
                        size: 10
                        tint: theme.ink_inverse
                    }
                    MouseArea {
                        anchors.fill: parent
                        anchors.margins: -5
                        cursorShape: Qt.PointingHandCursor
                        onClicked: root._alternar(rowDelegate.modelData.key)
                    }
                }
                Text {
                    visible: rowDelegate._badge !== ""
                    text: rowDelegate._badge
                    color: rowDelegate._badgeColor
                    font.pixelSize: theme.tiny
                }
                Text {
                    text: (root.replaceMode ? rowDelegate.modelData.rel : rowDelegate.modelData.path.split("/").pop())
                          + ":" + rowDelegate.modelData.line
                    color: theme.ink_dim
                    font.pixelSize: theme.small
                    font.family: theme.mono
                    font.weight: Font.DemiBold
                    Layout.maximumWidth: root.replaceMode ? list.width * 0.35 : -1
                    elide: Text.ElideLeft
                }
                Text {
                    visible: !root.replaceMode
                    Layout.fillWidth: true
                    text: rowDelegate.modelData.text
                    elide: Text.ElideRight
                    color: theme.ink_faint
                    font.pixelSize: theme.small
                    font.family: theme.mono
                }
                // Antes · lo que se va (tachado) · lo que entra · después.
                Text {
                    visible: root.replaceMode
                    Layout.fillWidth: true
                    textFormat: Text.StyledText
                    elide: Text.ElideRight
                    color: theme.ink_faint
                    font.pixelSize: theme.small
                    font.family: theme.mono
                    opacity: rowDelegate._marcada ? 1 : 0.55
                    function _html(s) {
                        return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/ /g, "&nbsp;");
                    }
                    text: !root.replaceMode ? ""
                        : _html(rowDelegate.modelData.before)
                          + (rowDelegate._marcada
                             ? "<s><font color='" + theme.danger + "'>" + _html(rowDelegate.modelData.match) + "</font></s>"
                               + "<font color='" + theme.positive + "'>" + _html(root.replaceText) + "</font>"
                             : "<font color='" + theme.ink_dim + "'>" + _html(rowDelegate.modelData.match) + "</font>")
                          + _html(rowDelegate.modelData.after)
                }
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
