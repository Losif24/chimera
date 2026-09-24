// FileList.qml — la lista de archivos, con su filtro y su resaltado.
//
// El resaltado de la coincidencia lo calcula el modelo y llega ya hecho: la
// vista no vuelve a buscar el texto en cada repintado de cada fila.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

ColumnLayout {
    id: root

    property string selectedPath: ""
    signal picked(string path)
    signal activated(string path)
    //: Clic derecho sobre un archivo: sus acciones (las mismas que la ficha del grafo).
    signal menuRequested(string path)
    //: Intro o Esc en el buscador: el teclado vuelve al mapa (flechas, Intro, Supr…).
    signal soltarFoco()

    //: ↑ / ↓ desde el buscador: el anterior o el siguiente de lo que se ve en la lista.
    function moverSeleccion(paso) {
        var n = app.files.visibleCount;
        if (n === 0) return;
        var i = app.files.indexOf(root.selectedPath);
        i = i < 0 ? (paso > 0 ? 0 : n - 1) : Math.max(0, Math.min(n - 1, i + paso));
        root.picked(app.files.pathAt(i));
        list.positionViewAtIndex(i, ListView.Contain);
    }

    spacing: theme.space_2

    function focusSearch() { search.focusInput(); }
    function revealSelected() {
        var index = app.files.indexOf(root.selectedPath);
        if (index >= 0) list.positionViewAtIndex(index, ListView.Contain);
    }

    // Símbolos que encajan con lo escrito —funciones, clases, lo que hay
    // POR DENTRO de un archivo, no su ruta—. Se busca en el mismo tecleo que
    // ya filtra la lista de abajo: no hace falta un modo aparte para
    // preguntar «¿en qué archivo estaba `ImportResolver`?».
    property var symbolHits: []

    FilterField {
        Layout.fillWidth: true
        id: search
        placeholder: "buscar archivo o símbolo…"
        shortcutHint: "/"
        flechas: true
        escLimpia: true
        onTextChanged: {
            app.files.setQuery(text);
            symbolHits = text.length >= 2 ? app.findSymbols(text) : [];
        }
        onNavegar: function(paso) { root.moverSeleccion(paso); }
        onAccepted: {
            if (app.files.indexOf(root.selectedPath) < 0 && app.files.visibleCount > 0)
                root.picked(app.files.pathAt(0));
            root.soltarFoco();
        }
        onSoltado: root.soltarFoco()
    }

    Flow {
        Layout.fillWidth: true
        spacing: 5

        Repeater {
            model: app.roles
            Pill {
                label: modelData.label === "todos los papeles" ? "todos"
                                                               : modelData.label
                dot: modelData.value ? modelData.color : "transparent"
                checked: roleFilter === modelData.value
                onToggled: {
                    roleFilter = modelData.value;
                    app.files.setRoleFilter(modelData.value);
                }
            }
        }
    }
    property string roleFilter: ""

    // Aparte de la lista de archivos, y por encima: encontrar la clase se
    // suele resolver antes que encontrar el archivo que la contiene.  Sólo
    // ocupa sitio cuando hay algo que enseñar —una búsqueda por papel, sin
    // texto, no trae símbolos que mostrar.
    ColumnLayout {
        Layout.fillWidth: true
        spacing: 2
        visible: root.symbolHits.length > 0

        Text {
            text: "SÍMBOLOS"
            color: theme.ink_faint
            font.pixelSize: theme.tiny
            font.family: theme.ui
            font.weight: Font.DemiBold
            font.letterSpacing: 1.1
        }

        ListView {
            id: symbolList
            boundsBehavior: Flickable.StopAtBounds
            flickDeceleration: 3000
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(
                contentHeight, 26 * 5)
            clip: true
            spacing: 1
            model: root.symbolHits
            ScrollBar.vertical: ThinScrollBar {}

            delegate: Rectangle {
                width: symbolList.width
                height: 26
                radius: theme.radius_small
                color: symbolHover.containsMouse ? theme.raised : "transparent"
                Behavior on color { ColorAnimation { duration: theme.fast } }

                Text {
                    id: symbolName
                    anchors.left: parent.left
                    anchors.leftMargin: 12
                    anchors.verticalCenter: parent.verticalCenter
                    text: modelData.name
                    elide: Text.ElideRight
                    width: Math.min(implicitWidth, parent.width * 0.55)
                    font.pixelSize: theme.body
                    font.family: theme.mono
                    color: theme.ink_dim
                }
                Text {
                    anchors.left: symbolName.right
                    anchors.leftMargin: 8
                    anchors.right: parent.right
                    anchors.rightMargin: 9
                    anchors.verticalCenter: parent.verticalCenter
                    text: modelData.kind + "  ·  " + modelData.path.split("/").pop()
                    elide: Text.ElideMiddle
                    font.pixelSize: theme.tiny
                    font.family: theme.ui
                    color: theme.ink_faint
                }

                MouseArea {
                    id: symbolHover
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: root.picked(modelData.path)
                    onDoubleClicked: root.activated(modelData.path)
                }

                ToolTip.visible: symbolHover.containsMouse
                ToolTip.delay: 700
                ToolTip.text: modelData.path + ":" + modelData.line
            }
        }

        Rectangle { Layout.fillWidth: true
                    Layout.preferredHeight: 1
                    color: theme.border }
    }

    ListView {
        id: list
        boundsBehavior: Flickable.StopAtBounds
        flickDeceleration: 3000
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        model: app.files
        spacing: 1
        cacheBuffer: 400
        ScrollBar.vertical: ThinScrollBar {}

        delegate: Rectangle {
            width: list.width
            height: 26
            radius: theme.radius_small
            // Ver la nota del árbol de archivos en `CodeEditor.qml`: con el
            // fondo en negro puro, `theme.background` al pasar por encima es
            // el mismo negro de debajo y el ratón no señalaba nada.
            color: model.path === root.selectedPath ? theme.raised
                 : hover.containsMouse ? theme.raised : "transparent"
            Behavior on color { ColorAnimation { duration: theme.fast } }

            Rectangle {
                width: 3
                height: parent.height - 8
                radius: 1.5
                x: 0
                anchors.verticalCenter: parent.verticalCenter
                color: model.roleColor
                opacity: model.path === root.selectedPath ? 1 : 0.55
            }

            Text {
                id: nameText
                anchors.left: parent.left
                anchors.leftMargin: 12
                anchors.right: fanIn.left
                anchors.rightMargin: 6
                anchors.verticalCenter: parent.verticalCenter
                elide: Text.ElideMiddle
                font.pixelSize: theme.body
                font.family: theme.ui
                font.weight: model.path === root.selectedPath ? Font.DemiBold
                                                              : Font.Normal
                color: model.path === root.selectedPath ? theme.accent
                                                        : theme.ink_dim
                // El trozo que encaja con lo buscado va en ámbar, sin fondo:
                // un resalte macizo sobre una lista larga marea.
                text: {
                    if (model.matchStart < 0 || search.text === "")
                        return model.name;
                    var start = model.matchStart;
                    var end = start + search.text.length;
                    return model.name.substring(0, start)
                         + '<span style="color:' + theme.accent + '">'
                         + model.name.substring(start, end) + '</span>'
                         + model.name.substring(end);
                }
                textFormat: Text.RichText
            }

            Text {
                id: fanIn
                anchors.right: parent.right
                anchors.rightMargin: 9
                anchors.verticalCenter: parent.verticalCenter
                text: model.fanIn > 0 ? model.fanIn : ""
                color: model.fanIn >= 20 ? theme.warning : theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.mono
                opacity: hover.containsMouse || model.path === root.selectedPath
                         ? 1 : 0.5
            }

            MouseArea {
                id: hover
                anchors.fill: parent
                hoverEnabled: true
                acceptedButtons: Qt.LeftButton | Qt.RightButton
                cursorShape: Qt.PointingHandCursor
                onClicked: function(mouse) {
                    root.picked(model.path);
                    if (mouse.button === Qt.RightButton) root.menuRequested(model.path);
                }
                onDoubleClicked: function(mouse) { if (mouse.button === Qt.LeftButton) root.activated(model.path); }
            }

            ToolTip.visible: hover.containsMouse && model.doc !== ""
            ToolTip.delay: 700
            ToolTip.text: model.folder + "  ·  " + model.roleName + "  ·  "
                          + model.lines + " líneas\n" + model.doc
        }
    }
}
