// TerminalDock.qml — varias terminales abajo del editor.
//
// Cada una es un `TerminalPanel` con su propia shell. Se ven de una en una
// (pestañas) o todas a la vez, lado a lado (`split`). Los paneles NO se
// recrean al cambiar de modo: sólo cambian de sitio, así que ninguna shell
// pierde lo que tenía en pantalla ni lo que estaba corriendo.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Item {
    id: root

    //: Carpeta de arranque de las terminales nuevas que no piden otra.
    property string cwd: ""
    //: La carpeta del archivo abierto en el editor (la ofrece `cd`).
    property string editorDir: ""
    //: false = una a la vista, con pestañas; true = todas lado a lado.
    property bool split: false
    property int currentIndex: -1
    readonly property int count: terminalsModel.count

    //: Cargar el perfil de PowerShell (oh-my-posh, módulos) en las nuevas.
    property bool loadProfile: true
    //: El proceso aparte de CODE: completa sin parar la terminal (ver `ui/explorar.py`).
    property var motor: null

    //: Se cerró la última: `CodeEditor` pliega el panel.
    signal hideRequested()
    //: Sacarla a una ventana aparte (sólo se ofrece mientras está dentro de CODE).
    property bool puedeSoltar: false
    signal soltarPedido()
    //: Ctrl+clic en una ruta de la salida: `CodeEditor` la abre.
    signal openPathRequested(string path, int line)
    //: Pestañas de programa («▶ ejercicio.py»): acabó, o Intro pide repetirlo.
    signal programFinished(string key, int code)
    signal rerunRequested(string key)

    readonly property var shells: app.terminalShells()

    ListModel { id: terminalsModel }
    property int _nextNumber: 1

    function current() { return panels.itemAt(root.currentIndex); }

    // El `Repeater` puede no haber creado todavía el panel de una terminal
    // recién añadida: si no está, se reintenta al final del ciclo.
    function _withCurrent(fn) {
        var panel = root.current();
        if (panel) { fn(panel); return; }
        Qt.callLater(function() {
            var later = root.current();
            if (later) fn(later);
        });
    }

    function newTerminal(folder, shell) {
        // Carpeta y raíz fijadas al crearla: atadas a `root.cwd`, al cambiar de proyecto la
        // terminal que seguía en el anterior se apuntaba historial, recientes y sesión en el nuevo.
        terminalsModel.append({ number: root._nextNumber, folder: folder || root.cwd, raiz: root.cwd, exited: false,
                                shell: shell || "", shellName: "", programJson: "", label: "", runKey: "",
                                fallo: false });
        root._nextNumber++;
        root.currentIndex = terminalsModel.count - 1;
        root._withCurrent(function(panel) { panel.focusInput(); });
    }

    //: Corre `argv` en su propia pestaña; la misma `key` reutiliza la pestaña
    //: (volver a ejecutar un archivo no llena la barra de pestañas).
    function runProgram(key, argv, cwd, label) {
        var indice = root._indexOfKey(key);
        if (indice < 0) {
            terminalsModel.append({ number: root._nextNumber, folder: cwd || root.cwd, raiz: root.cwd, exited: false, shell: "",
                                    shellName: "", programJson: JSON.stringify(argv), label: label, runKey: key,
                                    fallo: false });
            root._nextNumber++;
            root.currentIndex = terminalsModel.count - 1;
        } else {
            terminalsModel.setProperty(indice, "programJson", JSON.stringify(argv));
            terminalsModel.setProperty(indice, "folder", cwd || "");
            terminalsModel.setProperty(indice, "label", label);
            root.currentIndex = indice;
            var panel = panels.itemAt(indice);
            if (panel) {
                panel.program = argv;
                panel.restart();
            }
        }
        root._withCurrent(function(panel) { panel.focusInput(); });
    }

    //: El texto de lo que escribió el programa de `key` (sus últimas `lineas`): para leer los
    //: errores de una compilación. Las líneas partidas por el ancho de la terminal van enteras.
    function textoDe(key, lineas) {
        var indice = root._indexOfKey(key);
        var panel = indice >= 0 ? panels.itemAt(indice) : null;
        return panel ? panel.emu.plainText(lineas).join("\n") : "";
    }

    function stopProgram(key) {
        var indice = root._indexOfKey(key);
        var panel = indice >= 0 ? panels.itemAt(indice) : null;
        if (panel && panel.started && !panel.exited) panel.stop();
    }

    function _indexOfKey(key) {
        for (var i = 0; i < terminalsModel.count; i++)
            if (key && terminalsModel.get(i).runKey === key) return i;
        return -1;
    }

    function ensureOne() {
        if (terminalsModel.count === 0) root.newTerminal("");
    }

    function runCommand(command) {
        root.ensureOne();
        root._withCurrent(function(panel) {
            panel.runCommand(command);
            panel.focusInput();
        });
    }

    function focusInput() { root._withCurrent(function(panel) { panel.focusInput(); }); }

    function closeTerminal(index) {
        if (index < 0 || index >= terminalsModel.count) return;
        var panel = panels.itemAt(index);
        if (panel) panel.stop();
        var wasCurrent = index === root.currentIndex;
        terminalsModel.remove(index);
        if (terminalsModel.count === 0) {
            root.currentIndex = -1;
            root._nextNumber = 1;
            root.hideRequested();
            return;
        }
        if (index < root.currentIndex || root.currentIndex >= terminalsModel.count) {
            root.currentIndex -= 1;
        }
        if (wasCurrent) root.focusInput();
    }

    //: Mata todas las shells: al cerrar la ventana del editor no pueden
    //: quedarse procesos huérfanos corriendo de fondo.
    function closeAll() {
        var sesiones = [];
        for (var i = 0; i < terminalsModel.count; i++) {
            var panel = panels.itemAt(i);
            if (!panel) continue;
            // Lo que había en pantalla vuelve la próxima vez que se abra esa carpeta.
            if (panel.started && !panel.isProgram) sesiones.push({folder: panel.cwd, lines: panel.sessionLines()});
            panel.stop();
        }
        if (sesiones.length > 0) app.saveTerminalSessions(sesiones);
        terminalsModel.clear();
        root.currentIndex = -1;
        root._nextNumber = 1;
    }

    function _label(folder, number, shellName, raiz) {
        // En la raíz de su proyecto, «PowerShell 7 1»: dos del mismo proyecto no se llaman igual.
        if (!folder || root._clave(folder) === root._clave(raiz)) return (shellName || "Terminal") + " " + number;
        var parts = folder.replace(/[\\/]+$/, "").split(/[\\/]/);
        return parts[parts.length - 1] || folder;
    }
    function _clave(ruta) { return (ruta || "").replace(/\\/g, "/").replace(/\/+$/, "").toLowerCase(); }
    //: El proyecto de una terminal si no es el activo ("" si lo es): se enseña junto a su nombre.
    function _otroProyecto(raiz) {
        if (!raiz || root._clave(raiz) === root._clave(root.cwd)) return "";
        var lista = app.projects.details;
        for (var i = 0; i < lista.length; i++)
            if (root._clave(lista[i].root) === root._clave(raiz)) return lista[i].name;
        var partes = root._clave(raiz).split("/");
        return partes[partes.length - 1];
    }

    //: En una terminal de `folder` (la raíz del proyecto activo, normalmente): la de delante
    //: podía ser de otro proyecto, y «git status» miraba el repositorio equivocado.
    function runCommandIn(command, folder) {
        for (var i = 0; i < terminalsModel.count; i++) {
            var t = terminalsModel.get(i);
            if (!t.runKey && !t.exited && root._clave(t.raiz || t.folder) === root._clave(folder)
                    && root._clave(t.folder) === root._clave(folder)) {
                root.currentIndex = i;
                root._withCurrent(function(panel) { panel.runCommand(command); panel.focusInput(); });
                return;
            }
        }
        root.newTerminal(folder);
        root._withCurrent(function(panel) { panel.runCommand(command); panel.focusInput(); });
    }

    // Una ruta de la salida (relativa a la carpeta de la terminal si no es
    // absoluta) con su línea.
    function _openPath(folder, path, line) {
        var absolute = /^([A-Za-z]:[\\/]|[\\/])/.test(path) ? path
                       : (folder ? folder.replace(/[\\/]+$/, "") + "/" + path.replace(/^\.[\\/]/, "") : path);
        root.openPathRequested(absolute.replace(/\\/g, "/"), line);
    }

    // ── comandos del proyecto: la paleta ─────────────────────────────────────
    function showCommandPalette() { root._openPalette(false); }
    //: El registro de comandos de la carpeta, lo último primero.
    function showHistory() { root._openPalette(true); }

    function _openPalette(history) {
        root.ensureOne();
        root._withCurrent(function(panel) {
            palette.history = history;
            palette.folder = panel.cwd;
            paletteModel.all = history ? app.terminalHistory(panel.cwd)
                                       : app.terminalSuggestions(panel.cwd, panel.shell || "pwsh");
            paletteSearch.text = "";
            palette.open();
            paletteSearch.forceActiveFocus();
        });
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // ── la fila de pestañas y mandos ─────────────────────────────────
        // El mismo lenguaje que las pestañas de archivos: banda gris, la
        // activa en negro con línea ámbar arriba y unida a su terminal.
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 26
            color: theme.surface

            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }

            ListView {
                id: tabsList
                anchors.left: parent.left
                anchors.right: tools.left
                anchors.rightMargin: theme.space_2
                anchors.top: parent.top
                anchors.bottom: parent.bottom
                orientation: ListView.Horizontal
                clip: true
                model: terminalsModel
                boundsBehavior: Flickable.StopAtBounds
                //: Como las pestañas del editor: la nueva entra con fundido y un 6 % de escala,
                //: y al cerrar una las vecinas se deslizan a su sitio. Sólo transform y opacidad.
                add: Transition { ParallelAnimation {
                    NumberAnimation { property: "opacity"; from: 0; to: 1; duration: theme.normal; easing.type: Easing.OutCubic }
                    NumberAnimation { property: "scale"; from: theme.reducedMotion === true ? 1 : 0.94; to: 1; duration: theme.normal; easing.type: Easing.OutCubic }
                } }
                displaced: Transition { ParallelAnimation {
                    NumberAnimation { property: "x"; duration: theme.fast; easing.type: Easing.OutCubic }
                    NumberAnimation { properties: "opacity,scale"; to: 1; duration: theme.fast }
                } }

                delegate: Rectangle {
                    id: tab
                    readonly property bool current: index === root.currentIndex
                    readonly property bool hovered: tabMouse.containsMouse || closeMouse.containsMouse
                    // Del `implicitWidth` del texto y no del de la fila: la
                    // fila recorta el texto con su propio ancho (bucle).
                    width: Math.min(200, Math.max(104, tabText.implicitWidth + 62 + (falloDot.visible ? 12 : 0)))
                    height: tabsList.height
                    color: tab.current ? theme.background
                         : tab.hovered ? theme.raised : "transparent"
                    Behavior on color { ColorAnimation { duration: theme.fast } }

                    //: La raya de la abierta crece desde el centro (110 ms), como en el editor.
                    Rectangle {
                        width: parent.width
                        height: 2
                        color: theme.accent
                        opacity: tab.current ? 1 : 0
                        visible: opacity > 0
                        Behavior on opacity { NumberAnimation { duration: theme.fast } }
                        transform: Scale {
                            origin.x: tab.width / 2
                            xScale: tab.current || theme.reducedMotion === true ? 1 : 0.3
                            Behavior on xScale { NumberAnimation { duration: theme.fast; easing.type: Easing.OutCubic } }
                        }
                    }
                    Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: theme.border }

                    Row {
                        id: tabRow
                        anchors.left: parent.left
                        anchors.leftMargin: 11
                        anchors.right: closeBtn.left
                        anchors.rightMargin: 4
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 6

                        Icon {
                            name: model.runKey ? "run" : "terminal"
                            size: 12
                            tint: model.runKey && !model.exited ? theme.positive
                                : tab.current ? theme.accent : theme.ink_faint
                            anchors.verticalCenter: parent.verticalCenter
                        }
                        Text {
                            id: tabText
                            text: (model.label || root._label(model.folder, model.number, model.shellName, model.raiz))
                                  + (root._otroProyecto(model.raiz) ? "  · " + root._otroProyecto(model.raiz) : "")
                                  + (model.exited ? (model.runKey ? "  · terminó" : "  · terminada") : "")
                            elide: Text.ElideMiddle
                            width: Math.min(implicitWidth, tabRow.width - 18 - (falloDot.visible ? 12 : 0))
                            color: model.exited ? theme.ink_faint
                                 : tab.current ? theme.ink
                                 : tab.hovered ? theme.ink_dim : theme.ink_faint
                            font.pixelSize: theme.small
                            font.family: theme.ui
                            anchors.verticalCenter: parent.verticalCenter
                        }
                        // El último comando de esta pestaña falló (se ve sin tener que abrirla).
                        Rectangle {
                            id: falloDot
                            visible: !!model.fallo && !model.exited
                            width: 6
                            height: 6
                            radius: 3
                            color: theme.danger
                            anchors.verticalCenter: parent.verticalCenter
                        }
                    }

                    MouseArea {
                        id: tabMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        acceptedButtons: Qt.LeftButton | Qt.MiddleButton
                        cursorShape: Qt.PointingHandCursor
                        onClicked: function(mouse) {
                            if (mouse.button === Qt.MiddleButton) {
                                root.closeTerminal(index);
                            } else {
                                root.currentIndex = index;
                                root.focusInput();
                            }
                        }
                    }
                    ToolTip.visible: tabMouse.containsMouse && model.folder !== ""
                    ToolTip.delay: 600
                    ToolTip.text: model.folder

                    Rectangle {
                        id: closeBtn
                        anchors.right: parent.right
                        anchors.rightMargin: 7
                        anchors.verticalCenter: parent.verticalCenter
                        width: 18
                        height: 18
                        radius: theme.radius_small
                        opacity: (tab.current || tab.hovered) ? 1 : 0
                        visible: opacity > 0
                        Behavior on opacity { NumberAnimation { duration: theme.fast } }
                        color: closeMouse.containsMouse ? theme.overlay : "transparent"

                        Icon {
                            anchors.centerIn: parent
                            name: "close"
                            size: 10
                            tint: closeMouse.containsMouse ? theme.ink
                                : tab.current ? theme.ink_dim : theme.ink_faint
                        }
                        MouseArea {
                            id: closeMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: root.closeTerminal(index)
                            ToolTip.visible: containsMouse
                            ToolTip.delay: 500
                            ToolTip.text: "Cerrar esta terminal (mata su proceso)"
                        }
                    }
                }
            }

            Row {
                id: tools
                anchors.right: parent.right
                anchors.rightMargin: 4
                anchors.verticalCenter: parent.verticalCenter
                spacing: 2

                IconButton {
                    width: 24
                    height: 24
                    leftPadding: 6
                    rightPadding: 6
                    iconSize: 13
                    quiet: true
                    iconName: "plus"
                    tip: "Nueva terminal  (Ctrl+Mayús+`)"
                    onClicked: root.newTerminal("")
                }
                IconButton {
                    width: 16
                    height: 24
                    leftPadding: 2
                    rightPadding: 2
                    iconSize: 10
                    quiet: true
                    iconName: "chevron-down"
                    tip: "Nueva terminal con otra shell"
                    onClicked: shellMenu.popup()
                }
                IconButton {
                    width: 24
                    height: 24
                    leftPadding: 6
                    rightPadding: 6
                    iconSize: 13
                    quiet: true
                    iconName: "run"
                    tip: "Comandos del proyecto…  (scripts, npm, git, pruebas…)"
                    onClicked: root.showCommandPalette()
                }
                IconButton {
                    width: 24
                    height: 24
                    leftPadding: 6
                    rightPadding: 6
                    iconSize: 13
                    quiet: true
                    iconName: "refresh"
                    tip: "Historial de comandos de esta carpeta"
                    onClicked: root.showHistory()
                }
                IconButton {
                    width: 24
                    height: 24
                    leftPadding: 6
                    rightPadding: 6
                    iconSize: 13
                    quiet: true
                    iconName: "split"
                    active: root.split
                    tip: root.split ? "Ver de una en una, con pestañas"
                                    : "Ver todas las terminales a la vez, lado a lado"
                    onClicked: {
                        root.split = !root.split;
                        root.focusInput();
                    }
                }
                IconButton {
                    visible: root.puedeSoltar
                    width: 24
                    height: 24
                    leftPadding: 6
                    rightPadding: 6
                    iconSize: 12
                    quiet: true
                    iconName: "external"
                    tip: "Soltar en una ventana aparte"
                    onClicked: root.soltarPedido()
                }
            }
        }

        // ── las terminales ───────────────────────────────────────────────
        Item {
            id: body
            Layout.fillWidth: true
            Layout.fillHeight: true

            Repeater {
                id: panels
                model: terminalsModel

                delegate: TerminalPanel {
                    readonly property real _slot: body.width / Math.max(1, terminalsModel.count)
                    x: root.split ? Math.round(index * _slot) : 0
                    width: root.split
                           ? Math.round(_slot) - (index < terminalsModel.count - 1 ? 4 : 0)
                           : body.width
                    height: body.height
                    visible: root.split || index === root.currentIndex
                    cwd: model.folder || root.cwd
                    projectRoot: model.raiz || root.cwd
                    editorDir: root.editorDir
                    shell: model.shell || ""
                    program: model.programJson ? JSON.parse(model.programJson) : []
                    programLabel: model.label || ""
                    onProgramFinished: function(code) { root.programFinished(model.runKey, code); }
                    onRerunRequested: root.rerunRequested(model.runKey)
                    loadProfile: root.loadProfile
                    motor: root.motor
                    highlighted: root.split && terminalsModel.count > 1
                                 && index === root.currentIndex
                    onActivated: root.currentIndex = index
                    onWantsSuggestions: suggestionSource = app.terminalSuggestions(cwd, shell || "pwsh")
                    onCommandEntered: function(command) {
                        app.recordTerminalCommand(cwd, command, currentDir);
                        suggestionSource = app.terminalSuggestions(cwd, shell || "pwsh");
                    }
                    onOpenPathRequested: function(path, line) { root._openPath(cwd, path, line); }
                    onShellNameChanged: {
                        if (index >= 0 && index < terminalsModel.count)
                            terminalsModel.setProperty(index, "shellName", shellName);
                    }
                    onExitedChanged: {
                        if (index >= 0 && index < terminalsModel.count)
                            terminalsModel.setProperty(index, "exited", exited);
                    }
                    onLastStatusChanged: {
                        var mal = lastStatus === "fallo";
                        if (index >= 0 && index < terminalsModel.count && terminalsModel.get(index).fallo !== mal)
                            terminalsModel.setProperty(index, "fallo", mal);
                    }
                    Component.onCompleted: start()
                }
            }
        }
    }

    ThemedMenu {
        id: shellMenu
        menuWidth: 220
        itemHeight: 26
        Repeater {
            model: root.shells
            delegate: ThemedMenuItem {
                required property var modelData
                checkColumn: false
                text: modelData.label
                onTriggered: root.newTerminal("", modelData.id)
            }
        }
    }

    // La paleta: todos los comandos probables de la carpeta, con buscador.
    Popup {
        id: palette
        parent: Overlay.overlay
        modal: true
        dim: false
        width: Math.min(640, (parent ? parent.width : 800) - 80)
        height: Math.min(440, paletteList.contentHeight + 64)
        x: parent ? (parent.width - width) / 2 : 0
        y: 80
        padding: 8
        background: Rectangle {
            color: theme.overlay
            radius: theme.radius
            border.width: 1
            border.color: theme.border_strong
        }
        QtObject {
            id: paletteModel
            property var all: []
            readonly property var filtered: {
                var q = paletteSearch.text.trim().toLowerCase();
                if (!q) return all;
                var words = q.split(/\s+/);
                return all.filter(function(item) {
                    var hay = (item.label + " " + item.detail).toLowerCase();
                    for (var i = 0; i < words.length; i++) if (hay.indexOf(words[i]) < 0) return false;
                    return true;
                });
            }
        }
        property int selected: 0
        //: true = el registro de comandos; false = los comandos del proyecto.
        property bool history: false
        property string folder: ""
        onOpened: selected = 0
        function _forget(index) {
            var item = paletteModel.filtered[index];
            if (!item) return;
            app.forgetTerminalCommand(palette.folder, item.command);
            paletteModel.all = app.terminalHistory(palette.folder);
            palette.selected = Math.min(palette.selected, paletteModel.filtered.length - 1);
        }

        contentItem: ColumnLayout {
            spacing: 6
            TextField {
                id: paletteSearch
                Layout.fillWidth: true
                placeholderText: palette.history ? "Buscar en el historial…  (Supr lo olvida)"
                                                 : "Buscar un comando del proyecto…"
                color: theme.ink
                placeholderTextColor: theme.ink_faint
                font.pixelSize: theme.body
                font.family: theme.ui
                background: Rectangle {
                    implicitHeight: 32
                    color: theme.surface
                    radius: theme.radius_small
                    border.width: 1
                    border.color: paletteSearch.activeFocus ? theme.accent : theme.border
                }
                onTextChanged: palette.selected = 0
                Keys.onDownPressed: palette.selected = Math.min(palette.selected + 1, paletteModel.filtered.length - 1)
                Keys.onUpPressed: palette.selected = Math.max(palette.selected - 1, 0)
                Keys.onReturnPressed: palette._run(palette.selected)
                Keys.onEnterPressed: palette._run(palette.selected)
                Keys.onEscapePressed: palette.close()
                Keys.onDeletePressed: function(event) {
                    if (palette.history && paletteSearch.cursorPosition === paletteSearch.length) palette._forget(palette.selected);
                    else event.accepted = false;
                }
            }
            ListView {
                id: paletteList
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                model: paletteModel.filtered
                currentIndex: palette.selected
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ThinScrollBar {}
                delegate: Rectangle {
                    required property var modelData
                    required property int index
                    width: paletteList.width
                    height: 28
                    radius: theme.radius_small
                    color: index === palette.selected ? theme.accent_soft
                         : (itemMouse.containsMouse ? theme.raised : "transparent")
                    Text {
                        id: paletteCmd
                        anchors.left: parent.left
                        anchors.leftMargin: 10
                        anchors.verticalCenter: parent.verticalCenter
                        width: Math.min(implicitWidth, parent.width * 0.6)
                        elide: Text.ElideRight
                        textFormat: Text.PlainText
                        text: modelData.label
                        color: index === palette.selected ? theme.accent : theme.ink
                        font.pixelSize: 12
                        font.family: theme.mono
                    }
                    Text {
                        anchors.left: paletteCmd.right
                        anchors.leftMargin: 12
                        anchors.right: forgetBtn.visible ? forgetBtn.left : parent.right
                        anchors.rightMargin: forgetBtn.visible ? 4 : 10
                        anchors.verticalCenter: parent.verticalCenter
                        horizontalAlignment: Text.AlignRight
                        elide: Text.ElideRight
                        text: modelData.detail
                        color: theme.ink_faint
                        font.pixelSize: 11
                        font.family: theme.ui
                    }
                    MouseArea {
                        id: itemMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        onClicked: palette._run(index)
                    }
                    Rectangle {
                        id: forgetBtn
                        visible: palette.history && (itemMouse.containsMouse || forgetMouse.containsMouse)
                        anchors.right: parent.right
                        anchors.rightMargin: 4
                        anchors.verticalCenter: parent.verticalCenter
                        width: 18
                        height: 18
                        radius: theme.radius_small
                        color: forgetMouse.containsMouse ? theme.overlay : "transparent"
                        Icon { anchors.centerIn: parent; name: "close"; size: 9
                               tint: forgetMouse.containsMouse ? theme.danger : theme.ink_faint }
                        MouseArea {
                            id: forgetMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            onClicked: palette._forget(index)
                            ToolTip.visible: containsMouse
                            ToolTip.delay: 500
                            ToolTip.text: "Olvidar este comando"
                        }
                    }
                }
            }
            Text {
                visible: paletteModel.filtered.length === 0
                Layout.alignment: Qt.AlignHCenter
                text: palette.history && paletteModel.all.length === 0 ? "Todavía no hay comandos en esta carpeta."
                                                                      : "Nada que coincida."
                color: theme.ink_faint
                font.pixelSize: theme.small
                font.family: theme.ui
            }
        }

        function _run(index) {
            var item = paletteModel.filtered[index];
            palette.close();
            if (!item) return;
            // Un patrón («git commit -m "…"») se escribe sin ejecutar, con el cursor en las comillas.
            if (item.back > 0) {
                root._withCurrent(function(panel) { panel.insertCommand(item.command, item.back); panel.focusInput(); });
                return;
            }
            root.runCommand(item.command);
        }
    }
}
