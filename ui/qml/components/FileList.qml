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

    spacing: 6

    //: Alto de cada fila (archivos y símbolos): denso, pero con el clic fácil.
    readonly property int filaAlto: 24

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
        compact: true
        Layout.preferredHeight: 26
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

    // Los papeles en una fila: la rueda la desliza y el borde se desvanece si hay más a la derecha.
    ListView {
        id: papeles
        Layout.fillWidth: true
        Layout.preferredHeight: 22
        orientation: ListView.Horizontal
        spacing: 4
        clip: true
        // Sin inercia: con ella un clic durante el deslizamiento sólo lo frenaba y no elegía el papel.
        interactive: false
        boundsBehavior: Flickable.StopAtBounds
        model: app.roles
        delegate: Pill {
            required property var modelData
            required property int index
            compacta: true
            label: modelData.label === "todos los papeles" ? "todos" : modelData.label
            dot: modelData.value ? modelData.color : "transparent"
            checked: roleFilter === modelData.value
            onToggled: {
                roleFilter = modelData.value;
                app.files.setRoleFilter(modelData.value);
                // Al centro: pegado al borde quedaba bajo el desvanecido.
                papeles.positionViewAtIndex(index, ListView.Center);
            }
        }
        function deslizar(paso) {
            papeles.contentX = Math.max(0, Math.min(papeles.contentWidth - papeles.width,
                                                    papeles.contentX - paso * 0.6));
        }
        // La rueda (eje vertical) y el deslizamiento lateral del touchpad: cada handler escucha un solo eje.
        WheelHandler {
            orientation: Qt.Vertical
            acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
            onWheel: function(evento) { papeles.deslizar(evento.angleDelta.y); }
        }
        WheelHandler {
            orientation: Qt.Horizontal
            acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
            onWheel: function(evento) { papeles.deslizar(evento.angleDelta.x); }
        }
        Rectangle {
            anchors.right: parent.right
            width: 28
            height: parent.height
            visible: papeles.contentX + papeles.width < papeles.contentWidth - 2
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0.0; color: Qt.alpha(theme.surface, 0) }
                GradientStop { position: 1.0; color: theme.surface }
            }
        }
        Rectangle {
            anchors.left: parent.left
            width: 28
            height: parent.height
            visible: papeles.contentX > 2
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0.0; color: theme.surface }
                GradientStop { position: 1.0; color: Qt.alpha(theme.surface, 0) }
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
                contentHeight, root.filaAlto * 5)
            clip: true
            spacing: 1
            model: root.symbolHits
            populate: EntradaFiltrada {}
            ScrollBar.vertical: ThinScrollBar {}

            delegate: Rectangle {
                width: symbolList.width
                height: root.filaAlto
                radius: theme.radius_small
                color: symbolHover.containsMouse ? theme.raised : "transparent"
                Behavior on color { ColorAnimation { duration: theme.fast } }

                Text {
                    id: symbolName
                    anchors.left: parent.left
                    anchors.leftMargin: 8
                    anchors.verticalCenter: parent.verticalCenter
                    text: modelData.name
                    elide: Text.ElideRight
                    width: Math.min(implicitWidth, parent.width * 0.55)
                    font.pixelSize: theme.small
                    font.family: theme.mono
                    color: theme.ink_dim
                }
                Text {
                    anchors.left: symbolName.right
                    anchors.leftMargin: 8
                    anchors.right: parent.right
                    anchors.rightMargin: 8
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
        //: Al filtrar, las filas se encienden en cascada corta (sólo opacidad; ver EntradaFiltrada).
        populate: EntradaFiltrada {}
        spacing: 1
        cacheBuffer: 400
        ScrollBar.vertical: ThinScrollBar {}

        delegate: Rectangle {
            width: list.width
            height: root.filaAlto
            radius: theme.radius_small
            // `raised` y no `background`: sobre negro puro, el ratón no señalaba nada.
            color: model.path === root.selectedPath ? theme.raised
                 : hover.containsMouse ? theme.raised : "transparent"
            Behavior on color { ColorAnimation { duration: theme.fast } }

            // El papel, como cuadradito (no raya de borde); lo elegido lo dice el fondo.
            Rectangle {
                id: papelMarca
                width: 6
                height: 6
                radius: 2
                x: 8
                anchors.verticalCenter: parent.verticalCenter
                color: model.roleColor
                opacity: model.path === root.selectedPath ? 1 : 0.7
            }

            Text {
                id: nameText
                anchors.left: papelMarca.right
                anchors.leftMargin: 8
                anchors.verticalCenter: parent.verticalCenter
                // Ancho natural hasta donde quepa: detrás, en gris, su carpeta.
                width: Math.min(implicitWidth, fanIn.x - 12 - x)
                elide: Text.ElideMiddle
                font.pixelSize: theme.small
                font.family: theme.ui
                font.weight: model.path === root.selectedPath ? Font.DemiBold
                                                              : Font.Normal
                color: model.path === root.selectedPath ? theme.accent
                                                        : theme.ink_dim
                // Lo que encaja con lo buscado, en la tinta de acento y sin fondo: un resalte macizo marea.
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

            // Tres «__init__.py» seguidos no se distinguen sin saber de qué carpeta es cada uno.
            Text {
                anchors.left: nameText.right
                anchors.leftMargin: 6
                anchors.right: fanIn.left
                anchors.rightMargin: 6
                anchors.verticalCenter: parent.verticalCenter
                visible: model.folder !== "" && width > 24
                text: model.folder === "(raíz)" ? "raíz" : model.folder + "/"
                elide: Text.ElideLeft
                color: theme.ink_faint
                opacity: 0.8
                font.pixelSize: theme.tiny
                font.family: theme.ui
            }

            // Ancho fijo y alineado a la derecha: las cifras quedan en columna y la carpeta no baila.
            Text {
                id: fanIn
                anchors.right: parent.right
                anchors.rightMargin: 8
                width: 20
                horizontalAlignment: Text.AlignRight
                anchors.verticalCenter: parent.verticalCenter
                text: model.fanIn > 0 ? model.fanIn : ""
                // Muy usado (20 o más) se dice con peso, no con color.
                color: model.fanIn >= 20 ? theme.ink : theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.mono
                font.weight: model.fanIn >= 20 ? Font.Bold : Font.Normal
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
