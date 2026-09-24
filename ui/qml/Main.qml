// Main.qml — la ventana: archivos a la izquierda, grafo en medio, informes a la derecha.
// Todo lo de la derecha se copia con un botón, y cada gesto frecuente tiene atajo.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Window
import "components"

ApplicationWindow {
    id: window

    // Tamaño al restaurar desde maximizada (arranca maximizada).
    width: 1680
    height: 980
    minimumWidth: 1080
    minimumHeight: 620
    // ANÁLISIS es su propio proceso; el launcher y CODE se hablan por `ipc`.
    visible: true
    visibility: Window.Maximized
    color: theme.background
    title: app.projects.current
           ? "Chimera ANÁLISIS — " + app.projects.current
           : "Chimera ANÁLISIS"

    property string selected: app.graph.selected
    property string hovered: ""
    property string toast: ""
    //: El grafo solo, sin paneles laterales (F11): no cambia el dibujo, sólo el sitio que le queda.
    property bool graphFullscreen: false
    //: La ficha flotante con descripción y motivo (tecla I); se recuerda entre sesiones.
    property bool fichaAmpliada: app.uiPref("fichaAmpliada") === "1"

    function alternarFicha() {
        window.fichaAmpliada = !window.fichaAmpliada;
        app.setUiPref("fichaAmpliada", window.fichaAmpliada ? "1" : "0");
    }

    // La ficha del archivo elegido; en Vecindario no, porque su título ya lo dice y taparía el dibujo.
    function fichaDeLaSeleccion() {
        return window.selected && app.graph.mode !== "vecindario" ? app.fileInfo(window.selected) : ({});
    }

    function flash(message) {
        window.toast = message;
        toastTimer.restart();
    }

    // Doble clic sobre un archivo = abrirlo en CODE (otro programa; `ipc` lo arranca si hace falta).
    function openEditor(path) {
        ipc.send("code", { cmd: "openFile", project: app.projects.current, path: path, line: 0 });
    }

    // El botón «casa»: al launcher, abriéndolo si hace falta.
    function returnToLauncher() {
        ipc.send("launcher", { cmd: "focus" });
    }

    function _present() {
        if (window.visibility === Window.Minimized || !window.visible) window.showMaximized();
        if (Qt.platform.pluginName !== "offscreen") window.raise();  // sin pantalla no existe «al frente»
        window.requestActivate();
    }

    // Lo que llega de las otras dos apps (ver `ui/ipc.py`).
    function handleMessage(m) {
        switch (m.cmd) {
        case "focus":
            window._present();
            if (m.aviso) window.flash(m.aviso);
            break;
        case "openProject":
            if (m.name && app.projects.current !== m.name) app.projects.open(m.name);
            window._present();
            break;
        case "selectFile":
            if (m.project && app.projects.current !== m.project && !app.projects.open(m.project)) {
                window.flash("No se ha podido abrir «" + m.project + "»");
                break;
            }
            if (m.path) app.graph.select(m.path);
            window._present();
            break;
        case "openPath": {
            // `ch-an .` o «Analizar con Chimera»: el proyecto que la contiene, o se indexa la carpeta.
            var hallado = app.projects.projectForPath(m.path);
            if (hallado.name) {
                if (app.projects.current !== hallado.name) app.projects.open(hallado.name);
                if (hallado.rel) app.graph.select(hallado.rel);
            } else {
                window.flash("Indexando " + m.path + "…");
                app.projects.add(hallado.folder);
            }
            window._present();
            break;
        }
        case "proyectoMovido":
            // Renombrado o reubicado en el launcher: el índice abierto se suelta y se reabre.
            app.projects.movido(m.viejo, m.nuevo);
            if (m.viejo !== m.nuevo && app.projects.current === m.nuevo)
                window.flash("«" + m.viejo + "» ahora se llama «" + m.nuevo + "»");
            break;
        case "addProject":
            window._present();
            projectBar.openAddProjectDialog();
            break;
        case "quit":
            Qt.quit();
            break;
        }
    }

    Connections {
        target: ipc
        function onMessageReceived(message) { window.handleMessage(message); }
    }

    Component.onCompleted: {
        var first = ipc.initialMessage;
        if (first && first.cmd) window.handleMessage(first);
        ipc.announceReady();
    }

    Timer {
        id: toastTimer
        interval: 3200
        onTriggered: window.toast = ""
    }

    // ── atajos ──────────────────────────────────────────────────────────────
    Shortcut { sequence: "Esc";          onActivated: app.graph.clearSelection() }
    Shortcut { sequence: "/";            onActivated: files.focusSearch() }
    Shortcut { sequence: "Ctrl+F";       onActivated: files.focusSearch() }
    Shortcut { sequence: "F";            onActivated: canvas.fit() }
    Shortcut { sequence: "F11";          onActivated: window.graphFullscreen = !window.graphFullscreen }
    // `=` junto a `+`: en un teclado normal el más lleva Shift.
    Shortcut { sequences: ["+", "="];    onActivated: canvas.zoomIn() }
    Shortcut { sequences: ["-", "_"];    onActivated: canvas.zoomOut() }
    Shortcut { sequence: "Ctrl+S";       onActivated: canvas.askForPng() }
    Shortcut { sequence: "Ctrl+C";       onActivated: { app.reportsPane.copy(); flash("Informe copiado"); } }
    Shortcut { sequence: "Ctrl+Shift+C"; onActivated: { app.graph.copyImage(); flash("Imagen copiada"); } }
    Shortcut { sequence: "Ctrl+Shift+F"; onActivated: { app.reportsPane.copyFlow(); flash("Flujo copiado"); } }
    Shortcut { sequence: "Ctrl+R";       onActivated: app.projects.reindex() }
    Shortcut { sequence: "Alt+Left";     onActivated: app.graph.back() }
    Shortcut { sequence: "Alt+Right";    onActivated: app.graph.forward() }
    Shortcut { sequence: "Ctrl+P";       onActivated: app.graph.toggleAnchor() }
    Shortcut { sequence: "I";            onActivated: window.alternarFicha() }
    // Una tecla por vista en el orden de la barra; el `if` cubre que haya menos vistas que teclas.
    Shortcut { sequences: ["1","2","3","4","5","6","7"]
               onActivated: {
                   var elegido = app.modes[parseInt(sequence) - 1];
                   if (elegido) app.graph.setMode(elegido.id);
               } }

    // ── cuerpo ──────────────────────────────────────────────────────────────
    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        ProjectBar {
            id: projectBar
            Layout.fillWidth: true
            onFlash: function(message) { window.flash(message); }
            onOpenCode: function(folder) { ipc.send("code", { cmd: "openFolder", folder: folder }); }
            onOpenCodeForCurrentProject: ipc.send("code", { cmd: "openProject", name: app.projects.current })
            onHome: window.returnToLauncher()
            onOpenThemeSettings: themePresetsDialog.open()
        }

        // Item liso alrededor del SplitView: las pestañas de colapsar viven fuera del borde de cada panel.
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

        SplitView {
            id: splitView
            anchors.fill: parent
            orientation: Qt.Horizontal

            handle: Rectangle {
                implicitWidth: 5
                color: SplitHandle.pressed ? theme.accent
                     : SplitHandle.hovered ? theme.border_strong : theme.border
                Behavior on color { ColorAnimation { duration: theme.fast } }
            }

            // ── izquierda: los archivos ─────────────────────────────────────
            Panel {
                id: filesPanel
                //: Fuera del todo en pantalla completa: SplitView no cuenta a un hijo invisible.
                visible: !window.graphFullscreen

                // Colapsado a una tira de iconos; se recuerda el ancho de antes para devolverlo tal cual.
                property bool collapsed: false
                property real expandedWidth: 300
                readonly property real railWidth: 52

                // El ancho NUNCA se ata a `collapsed`: en el primer layout SplitView colapsaba solo a veces.
                SplitView.preferredWidth: expandedWidth
                SplitView.minimumWidth: 220

                function toggleCollapse() {
                    if (collapsed) {
                        collapsed = false;
                        SplitView.minimumWidth = expandedWidth;
                        SplitView.maximumWidth = expandedWidth;
                    } else {
                        expandedWidth = width;
                        collapsed = true;
                        SplitView.minimumWidth = railWidth;
                        SplitView.maximumWidth = railWidth;
                    }
                    filesBoundsTimer.restart();
                }
                // Suelta el máximo forzado para que el borde se pueda volver a arrastrar.
                Timer {
                    id: filesBoundsTimer
                    interval: 30
                    onTriggered: {
                        filesPanel.SplitView.minimumWidth = filesPanel.collapsed
                            ? filesPanel.railWidth : 220;
                        filesPanel.SplitView.maximumWidth = filesPanel.collapsed
                            ? filesPanel.railWidth : 100000;
                    }
                }

                title: collapsed ? "" : "ARCHIVOS"
                subtitle: collapsed ? "" : (app.files.visibleCount === app.files.totalCount
                          ? app.files.totalCount + " archivos"
                          : app.files.visibleCount + " de " + app.files.totalCount)

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: theme.space_2
                    spacing: theme.space_2
                    visible: !filesPanel.collapsed

                    FileList {
                        id: files
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        selectedPath: window.selected
                        onPicked: function(path) { app.graph.select(path); }
                        onActivated: function(path) { window.openEditor(path); }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 5
                        IconButton {
                            iconName: "back"
                            enabled: app.graph.canGoBack
                            tip: "Atrás  (Alt+←)"
                            onClicked: app.graph.back()
                        }
                        IconButton {
                            iconName: "forward"
                            enabled: app.graph.canGoForward
                            tip: "Adelante  (Alt+→)"
                            onClicked: app.graph.forward()
                        }
                        IconButton {
                            Layout.fillWidth: true
                            //: El único que puede quedar más estrecho que su texto.
                            elideText: true
                            iconName: "pin"
                            text: app.graph.anchor ? "Soltar ancla" : "Fijar conexión"
                            active: app.graph.anchor !== ""
                            enabled: window.selected !== "" || app.graph.anchor !== ""
                            tip: "Mantiene encendidas las conexiones del archivo elegido  (Ctrl+P)"
                            onClicked: app.graph.toggleAnchor()
                        }
                    }
                }

                // Colapsado: lupa y los puntos de cada papel; piden la lista en un modal, sin desplegar el panel.
                Column {
                    anchors.top: parent.top
                    anchors.topMargin: theme.space_2
                    anchors.horizontalCenter: parent.horizontalCenter
                    spacing: 3
                    visible: filesPanel.collapsed

                    Rectangle {
                        id: searchRail
                        width: 34
                        height: 28
                        radius: theme.radius_small
                        color: searchHover.containsMouse ? theme.raised : "transparent"
                        Icon {
                            anchors.centerIn: parent
                            name: "search"
                            size: 15
                            tint: searchHover.containsMouse ? theme.accent : theme.ink_faint
                        }
                        MouseArea {
                            id: searchHover
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                files.roleFilter = "";
                                app.files.setRoleFilter("");
                                filesModalList.roleFilter = "";
                                filesModal.open();
                            }
                            ToolTip.visible: containsMouse
                            ToolTip.delay: 500
                            ToolTip.text: "Buscar un archivo"
                        }
                    }

                    Rectangle {
                        width: 22; height: 1
                        anchors.horizontalCenter: parent.horizontalCenter
                        color: theme.border
                    }

                    Repeater {
                        model: app.roles
                        // El mismo punto de color que en la lista y la leyenda: un papel se reconoce por su color.
                        Rectangle {
                            id: roleDot
                            required property var modelData
                            readonly property bool active: files.roleFilter === modelData.value
                            width: 34
                            height: 28
                            radius: theme.radius_small
                            color: active ? theme.accent_soft
                                 : (hover.containsMouse ? theme.raised : "transparent")
                            border.width: active ? 1 : 0
                            border.color: theme.accent
                            Behavior on color { ColorAnimation { duration: theme.fast } }

                            Rectangle {
                                anchors.centerIn: parent
                                width: 8; height: 8; radius: 2
                                color: roleDot.modelData.value
                                       ? roleDot.modelData.color : theme.ink_faint
                                opacity: roleDot.active ? 1 : 0.7
                            }
                            MouseArea {
                                id: hover
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    files.roleFilter = roleDot.modelData.value;
                                    app.files.setRoleFilter(roleDot.modelData.value);
                                    filesModalList.roleFilter = roleDot.modelData.value;
                                    filesModal.open();
                                }
                                ToolTip.visible: containsMouse
                                ToolTip.delay: 500
                                ToolTip.text: roleDot.modelData.label
                            }
                        }
                    }
                }
            }

            // ── centro: el grafo ────────────────────────────────────────────
            Item {
                SplitView.fillWidth: true
                SplitView.minimumWidth: 380

                GraphCanvas {
                    id: canvas
                    anchors.fill: parent
                    fullscreen: window.graphFullscreen

                    onHovered: function(path) {
                        window.hovered = path;
                        inspector.info = path ? app.fileInfo(path) : window.fichaDeLaSeleccion();
                    }
                    onPicked: function(path) { app.graph.select(path); files.revealSelected(); }
                    onActivated: function(path) { window.openEditor(path); }
                    onCleared: app.graph.clearSelection()
                    onFlash: function(message) { window.flash(message); }
                    onFullscreenToggled: window.graphFullscreen = !window.graphFullscreen
                    onMenuRequested: function(path, x, y) {
                        if (!path) return;
                        contextMenu.path = path;
                        contextMenu.popup(canvas, Qt.point(x, y));
                    }
                }

                InspectorCard {
                    id: inspector
                    anchors.bottom: parent.bottom
                    anchors.bottomMargin: theme.space_3
                    expanded: window.fichaAmpliada
                    onToggleRequested: window.alternarFicha()
                    // Si tapa el archivo señalado, se pasa a la derecha (junto a los mandos de zoom, sin pisarlos).
                    readonly property rect hueco: canvas.hoveredBox
                    readonly property bool tapa: hueco.width > 0
                        && hueco.x < theme.space_3 + width + 8
                        && hueco.y + hueco.height > parent.height - height - theme.space_3 - 8
                    x: tapa ? parent.width - width - 54 : theme.space_3
                    Behavior on x { NumberAnimation { duration: theme.normal; easing.type: Easing.OutCubic } }
                }

                // El aviso flotante: dice que algo pasó y se va solo, sin botón de aceptar.
                Rectangle {
                    anchors.horizontalCenter: parent.horizontalCenter
                    anchors.top: parent.top
                    anchors.topMargin: window.toast ? theme.space_4 : -40
                    width: toastText.width + 30
                    height: 32
                    radius: 16
                    color: theme.overlay
                    border.width: 1
                    border.color: theme.accent
                    opacity: window.toast ? 1 : 0
                    visible: opacity > 0.01

                    Behavior on anchors.topMargin { NumberAnimation { duration: theme.normal; easing.type: Easing.OutCubic } }
                    Behavior on opacity { NumberAnimation { duration: theme.normal } }

                    Text {
                        id: toastText
                        anchors.centerIn: parent
                        text: window.toast
                        color: theme.accent
                        font.pixelSize: theme.body
                        font.family: theme.ui
                        font.weight: Font.DemiBold
                    }
                }
            }

            // ── derecha: los informes ───────────────────────────────────────
            Panel {
                id: reportsPanel
                visible: !window.graphFullscreen
                property bool collapsed: false
                property real expandedWidth: 520
                readonly property real railWidth: 52

                // Igual que en filesPanel: el ancho no se ata a `collapsed`.
                SplitView.preferredWidth: expandedWidth
                SplitView.minimumWidth: 340

                function toggleCollapse() {
                    if (collapsed) {
                        collapsed = false;
                        SplitView.minimumWidth = expandedWidth;
                        SplitView.maximumWidth = expandedWidth;
                    } else {
                        expandedWidth = width;
                        collapsed = true;
                        SplitView.minimumWidth = railWidth;
                        SplitView.maximumWidth = railWidth;
                    }
                    boundsTimer.restart();
                }
                Timer {
                    id: boundsTimer
                    interval: 30
                    onTriggered: {
                        reportsPanel.SplitView.minimumWidth = reportsPanel.collapsed
                            ? reportsPanel.railWidth : 340;
                        reportsPanel.SplitView.maximumWidth = reportsPanel.collapsed
                            ? reportsPanel.railWidth : 100000;
                    }
                }

                ReportPane {
                    anchors.fill: parent
                    visible: !reportsPanel.collapsed
                    onFlash: function(message) { window.flash(message); }
                }

                // Colapsado: las pestañas de siempre con su icono; elegir una abre el informe en un modal.
                Column {
                    anchors.top: parent.top
                    anchors.topMargin: theme.space_2
                    anchors.horizontalCenter: parent.horizontalCenter
                    spacing: 3
                    visible: reportsPanel.collapsed

                    Repeater {
                        model: app.tabs
                        IconButton {
                            required property var modelData
                            iconName: modelData.icon
                            active: app.reportsPane.tab === modelData.id
                            tip: modelData.label
                            onClicked: {
                                app.reportsPane.setTab(modelData.id);
                                reportsModal.open();
                            }
                        }
                    }
                }
            }
        }

        // Hermanas del SplitView dentro del Item: fuera, el ColumnLayout les reescribía x/y en cada pasada.
        CollapseTab {
            visible: !window.graphFullscreen
            attachedLeft: true
            collapsed: filesPanel.collapsed
            x: filesPanel.x + filesPanel.width
            y: filesPanel.y + (filesPanel.height - height) / 2
            tip: filesPanel.collapsed ? "Mostrar los archivos" : "Colapsar a iconos"
            onActivated: filesPanel.toggleCollapse()
        }
        CollapseTab {
            visible: !window.graphFullscreen
            attachedLeft: false
            collapsed: reportsPanel.collapsed
            x: reportsPanel.x - width
            y: reportsPanel.y + (reportsPanel.height - height) / 2
            tip: reportsPanel.collapsed ? "Mostrar los informes" : "Colapsar a iconos"
            onActivated: reportsPanel.toggleCollapse()
        }
        }

        StatusStrip {
            Layout.fillWidth: true
            busy: app.projects.busy
            message: app.projects.busy ? app.projects.status : app.graph.status
            note: app.projects.busy ? "" : app.projects.status
        }
    }

    // ── lo que pide un carril colapsado, en un modal y no expandiendo ───────
    PanelModal {
        id: filesModal
        title: "ARCHIVOS"
        onOpened: filesModalList.focusSearch()

        FileList {
            id: filesModalList
            anchors.fill: parent
            anchors.margins: theme.space_2
            selectedPath: window.selected
            onPicked: function(path) {
                app.graph.select(path);
                filesModal.close();
            }
            onActivated: function(path) {
                filesModal.close();
                window.openEditor(path);
            }
        }
    }

    PanelModal {
        id: reportsModal
        title: "INFORMES"

        ReportPane {
            anchors.fill: parent
            onFlash: function(message) { window.flash(message); }
        }
    }

    ThemePresetsDialog { id: themePresetsDialog }

    // ── menú del botón derecho ──────────────────────────────────────────────
    ThemedMenu {
        id: contextMenu
        property string path: ""
        menuWidth: 250

        MenuItem {
            text: "Centrar el grafo aquí"
            onTriggered: app.graph.activate(contextMenu.path)
        }
        MenuItem {
            text: app.graph.anchor === contextMenu.path
                  ? "Soltar el ancla" : "Anclar esta conexión"
            onTriggered: { app.graph.select(contextMenu.path); app.graph.toggleAnchor(); }
        }
        MenuSeparator {
            contentItem: Rectangle { implicitHeight: 1; color: theme.border }
        }
        MenuItem {
            text: "Copiar la ruta"
            onTriggered: { app.copyText(contextMenu.path); window.flash("Ruta copiada"); }
        }
        MenuItem {
            text: "Copiar el flujo de dependencias"
            onTriggered: {
                app.graph.select(contextMenu.path);
                app.reportsPane.copyFlow();
                window.flash("Flujo copiado");
            }
        }
        MenuItem {
            text: "Abrir en el explorador"
            onTriggered: app.revealInExplorer(contextMenu.path)
        }
        MenuSeparator {
            contentItem: Rectangle { implicitHeight: 1; color: theme.border }
        }
        MenuItem {
            text: "Ver el impacto de tocarlo"
            onTriggered: {
                app.graph.select(contextMenu.path);
                app.reportsPane.setTab("impacto");
            }
        }
        MenuItem {
            text: "Ver qué hay dentro"
            onTriggered: {
                app.graph.select(contextMenu.path);
                app.reportsPane.setTab("dentro");
            }
        }
    }

    // ── sin proyecto: decir qué hacer, no dejar la ventana vacía ────────────
    Rectangle {
        anchors.fill: parent
        color: theme.background
        visible: app.projects.current === "" && !app.projects.busy

        Column {
            anchors.centerIn: parent
            spacing: theme.space_3
            width: 460

            Icon {
                name: "graph"
                size: 46
                tint: theme.accent
                anchors.horizontalCenter: parent.horizontalCenter
            }
            Text {
                text: "Todavía no hay ningún proyecto indexado"
                color: theme.ink
                font.pixelSize: theme.title
                font.family: theme.ui
                font.weight: Font.DemiBold
                anchors.horizontalCenter: parent.horizontalCenter
            }
            Text {
                width: parent.width
                text: "Elige una carpeta y Chimera lee el código, deduce qué "
                    + "hace cada archivo y dibuja cómo se conecta todo. No "
                    + "hace falta configurar nada."
                color: theme.ink_dim
                font.pixelSize: theme.medium
                font.family: theme.ui
                wrapMode: Text.WordWrap
                horizontalAlignment: Text.AlignHCenter
            }

            // El botón de verdad, no sólo el nombre citado en el párrafo.
            IconButton {
                anchors.horizontalCenter: parent.horizontalCenter
                iconName: "plus"
                text: "Añadir proyecto"
                accent: true
                enabled: !app.projects.busy
                onClicked: projectBar.openAddProjectDialog()
            }
        }
    }

    // ── seguir la selección ─────────────────────────────────────────────────
    Connections {
        target: app.graph
        function onSelectionChanged(path) {
            window.selected = path;
            inspector.info = window.fichaDeLaSeleccion();
        }
        function onModeChanged() {
            if (!window.hovered) inspector.info = window.fichaDeLaSeleccion();
        }
    }
    Connections {
        target: app.projects
        function onIndexed(name, summary) { window.flash(name + " indexado"); }
        function onSilentlyReindexed(name, summary) {
            window.flash("Cambios detectados — " + name + " reindexado");
        }
    }
}
