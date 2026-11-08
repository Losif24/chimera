// TerminalApp.qml — Chimera Terminal, la ventana (ChimeraTerminal.exe, o «ch-t»).
//
// La terminal de CODE entera (`TerminalDock`: pestañas, lado a lado, puertos, sugerencias,
// revisión antes de Intro y la ficha del error) en su propia ventana, con un panel a la
// izquierda que recuerda carpetas y comandos de todas las sesiones (ver `ui/terminal_bridge.py`).
// Estrecha, el panel deja de ocupar sitio y sale por encima al pedirlo.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import "components"

VentanaSinMarco {
    id: tApp

    width: 1180
    height: 760
    minimumWidth: 480
    minimumHeight: 320
    // Nace oculta: `_present()` la enseña maximizada, como las demás apps.
    visible: false
    color: theme.background
    title: (tApp.carpetaActual ? tApp._nombre(tApp.carpetaActual) + " — " : "") + "Chimera Terminal"

    readonly property int _alturaBarra: 30
    //: Por debajo, el panel lateral va por encima de la terminal en vez de a su lado.
    readonly property bool angosta: width < 820
    //: Por debajo, la barra de título y la de estado enseñan sólo lo imprescindible.
    readonly property bool minima: width < 600
    property bool panelFijo: true
    property bool cajonAbierto: false
    readonly property bool panelVisible: tApp.angosta ? tApp.cajonAbierto : tApp.panelFijo
    property int anchoPanel: 272

    // ── lo recordado ────────────────────────────────────────────────────────
    property var recientes: []
    property var favoritas: []
    property var comandos: []
    property string filtro: ""
    function refrescar() {
        tApp.recientes = app.carpetasRecientes();
        tApp.favoritas = app.favoritas();
        tApp.comandos = app.comandosRecientes();
    }
    Connections {
        target: app
        function onLugaresCambio() { refrescoTimer.restart(); }
    }
    // Cada `cd` y cada comando avisan: se juntan para leer el disco una vez.
    Timer { id: refrescoTimer; interval: 300; onTriggered: tApp.refrescar() }

    // ── la terminal de delante ──────────────────────────────────────────────
    property var panelActual: null
    readonly property string carpetaActual: tApp.panelActual ? tApp.panelActual.currentDir : ""
    property string rama: ""
    onCarpetaActualChanged: tApp.rama = tApp.carpetaActual ? app.ramaGit(tApp.carpetaActual) : ""
    function _sincronizarPanel() { tApp.panelActual = dock.count > 0 ? dock.current() : null; }

    function _nombre(ruta) {
        var partes = String(ruta || "").replace(/[\\\/]+$/, "").split(/[\\\/]/);
        return partes[partes.length - 1] || ruta;
    }
    function _clave(ruta) { return String(ruta || "").replace(/\\/g, "/").replace(/\/+$/, "").toLowerCase(); }
    function _pasa(texto) {
        return tApp.filtro === "" || String(texto || "").toLowerCase().indexOf(tApp.filtro.toLowerCase()) >= 0;
    }
    function _esFavorita(ruta) {
        for (var i = 0; i < tApp.favoritas.length; i++)
            if (tApp._clave(tApp.favoritas[i].ruta) === tApp._clave(ruta)) return true;
        return false;
    }

    //: Una pestaña nueva en `carpeta`, con la raíz de su proyecto (historial y sugerencias
    //: compartidos con la terminal de CODE en ese proyecto).
    function abrirAqui(carpeta, shell) {
        var destino = app.carpetaDe(carpeta);
        if (destino === "") { tApp.avisar("Esa carpeta ya no existe."); return; }
        dock.cwd = app.raizDe(destino);
        dock.newTerminal(destino, shell || "");
        // El panel sólo apunta los `cd`: la carpeta donde nace la pestaña, aquí.
        app.recordTerminalDir(dock.cwd, destino);
        tApp._cerrarCajon();
    }
    //: `cd` en la pestaña de delante si espera órdenes; si está ocupada, una pestaña nueva.
    function irA(carpeta) {
        var destino = app.carpetaDe(carpeta);
        if (destino === "") { tApp.avisar("Esa carpeta ya no existe."); return; }
        var p = tApp.panelActual;
        if (!p || !p.started || p.exited || p.isProgram || !p.emu.atPrompt) { tApp.abrirAqui(destino); return; }
        var shell = String(p.shell || p.shellName || "").toLowerCase();
        var orden = shell === "cmd" || shell.indexOf("símbolo") >= 0 ? 'cd /d "' + destino + '"'
                  : shell.indexOf("bash") >= 0 ? "cd '" + destino.replace(/\\/g, "/") + "'"
                  : "Set-Location -LiteralPath '" + destino.replace(/'/g, "''") + "'";
        p.runCommand(orden);
        p.focusInput();
        tApp._cerrarCajon();
    }
    //: Escribe el comando en la pestaña de delante, sin Intro: se revisa antes de lanzarlo.
    function escribir(comando) {
        var p = tApp.panelActual;
        if (!p || !p.started || p.exited) { tApp.avisar("No hay una terminal lista para escribir."); return; }
        p.insertCommand(comando, 0);
        p.focusInput();
        tApp._cerrarCajon();
    }
    function ejecutarEn(comando, carpeta) {
        var destino = app.carpetaDe(carpeta);
        if (destino === "") { tApp.avisar("La carpeta de ese comando ya no existe."); return; }
        dock.cwd = app.raizDe(destino);
        dock.runCommandIn(comando, destino);
        tApp._cerrarCajon();
    }
    function _cerrarCajon() { if (tApp.angosta) tApp.cajonAbierto = false; }
    function alternarPanel() {
        if (tApp.angosta) tApp.cajonAbierto = !tApp.cajonAbierto;
        else tApp.panelFijo = !tApp.panelFijo;
    }
    onAngostaChanged: tApp.cajonAbierto = false

    // ── la ventana ──────────────────────────────────────────────────────────
    function _present() {
        if (!tApp.visible) {
            tApp._maximize();
            tApp.show();
        } else if (tApp.visibility === Window.Minimized) {
            tApp.showNormal();
        }
        if (Qt.platform.pluginName !== "offscreen") tApp.raise();
        tApp.requestActivate();
    }
    property string _aviso: ""
    property bool _avisoVisible: false
    function avisar(texto) {
        tApp._aviso = texto;
        tApp._avisoVisible = true;
        avisoTimer.restart();
    }
    Timer { id: avisoTimer; interval: 3600; onTriggered: tApp._avisoVisible = false }

    // Lo que llega de las otras apps y de `ch-t carpeta` (ver `ui/ipc.py`).
    function handleMessage(m) {
        switch (m.cmd) {
        case "focus":
            tApp._present();
            if (m.aviso) tApp.avisar(m.aviso);
            break;
        case "abrirCarpeta":
            tApp._present();
            tApp.abrirAqui(m.folder);
            break;
        case "ejecutar":
            tApp._present();
            tApp.ejecutarEn(m.command, m.folder);
            break;
        case "quit":
            tApp.close();
            break;
        }
    }
    Connections {
        target: ipc
        function onMessageReceived(message) {
            if (tApp._sinArrancar) tApp._arrancar(message);
            else tApp.handleMessage(message);
        }
    }

    //: De reserva (preparada por el launcher): arranca con el primer encargo, que dice dónde.
    property bool _sinArrancar: false
    Component.onCompleted: {
        tApp.refrescar();
        if (ipc.enReserva) tApp._sinArrancar = true;
        else tApp._arrancar(ipc.initialMessage || {});
    }
    function _arrancar(primero) {
        tApp._sinArrancar = false;
        tApp._present();
        var carpeta = primero.cmd === "abrirCarpeta" ? primero.folder : app.carpetaInicial();
        // Con la ventana ya puesta: la shell nace con el ancho de verdad.
        Qt.callLater(function() {
            if (primero.cmd === "ejecutar") tApp.ejecutarEn(primero.command, primero.folder);
            else tApp.abrirAqui(carpeta);
        });
        ipc.announceReady();
    }

    onClosing: function(cierre) {
        // Lo que había en cada pestaña vuelve la próxima vez que se abra esa carpeta.
        dock.closeAll();
        Qt.quit();
    }

    component AccionMenu: Action {
        property string hint: ""
    }

    // Con Mayús: Ctrl+T, Ctrl+W o Ctrl+B a secas son de la shell y de lo que corre en ella.
    Shortcut { sequence: "Ctrl+Shift+T"; onActivated: tApp.abrirAqui(tApp.carpetaActual || app.carpetaInicial()) }
    Shortcut { sequence: "Ctrl+Shift+W"; enabled: dock.count > 0; onActivated: dock.closeTerminal(dock.currentIndex) }
    Shortcut { sequence: "Ctrl+Shift+O"; onActivated: carpetaDialogo.open() }
    Shortcut { sequence: "Ctrl+Shift+B"; onActivated: tApp.alternarPanel() }
    Shortcut {
        sequence: "Ctrl+Shift+E"
        onActivated: {
            if (tApp.angosta) tApp.cajonAbierto = true;
            else tApp.panelFijo = true;
            filtroCampo.forceActiveFocus();
        }
    }
    Shortcut { sequence: "Ctrl+Tab"; enabled: dock.count > 1; onActivated: dock.currentIndex = (dock.currentIndex + 1) % dock.count }
    Shortcut { sequence: "Ctrl+Shift+Tab"; enabled: dock.count > 1; onActivated: dock.currentIndex = (dock.currentIndex - 1 + dock.count) % dock.count }

    FolderDialog {
        id: carpetaDialogo
        title: "Abrir una terminal en…"
        currentFolder: app.urlDeArchivo(tApp.carpetaActual)
        onAccepted: tApp.abrirAqui(app.localPath(selectedFolder.toString()))
    }

    // Soltar una carpeta (o un archivo: la suya) fuera de la terminal abre una pestaña allí.
    DropArea {
        anchors.fill: parent
        keys: ["text/uri-list"]
        onDropped: function(drop) {
            for (var i = 0; i < drop.urls.length; i++) tApp.abrirAqui(app.localPath(drop.urls[i].toString()));
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // ── la barra de título ──────────────────────────────────────────────
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: tApp._alturaBarra
            color: theme.background

            AsaVentana { ventana: tApp }
            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }

            Row {
                id: barraIzquierda
                anchors.left: parent.left
                anchors.leftMargin: 10
                anchors.verticalCenter: parent.verticalCenter
                spacing: 6

                Image {
                    source: appIcons.terminal
                    width: 16
                    height: 16
                    sourceSize.width: 16 * Screen.devicePixelRatio
                    sourceSize.height: 16 * Screen.devicePixelRatio
                    anchors.verticalCenter: parent.verticalCenter
                    smooth: true
                    mipmap: true
                }

                IconButton {
                    anchors.verticalCenter: parent.verticalCenter
                    width: 24
                    height: 24
                    leftPadding: 6
                    rightPadding: 6
                    iconSize: 13
                    quiet: true
                    iconName: "panel-left"
                    active: tApp.panelVisible
                    tip: (tApp.panelVisible ? "Ocultar" : "Ver") + " carpetas y comandos  (Ctrl+Mayús+B)"
                    onClicked: tApp.alternarPanel()
                }

                BarraMenus {
                    anchors.verticalCenter: parent.verticalCenter

                    ThemedMenu {
                        title: "Terminal"
                        menuWidth: 320
                        itemHeight: 26
                        checkColumn: true
                        AccionMenu {
                            text: "Nueva pestaña aquí"
                            hint: "Ctrl+Mayús+T"
                            onTriggered: tApp.abrirAqui(tApp.carpetaActual || app.carpetaInicial())
                        }
                        ThemedMenu {
                            title: "Nueva pestaña con…"
                            menuWidth: 260
                            itemHeight: 26
                            checkColumn: true
                            Repeater {
                                model: dock.shells
                                delegate: ThemedMenuItem {
                                    required property var modelData
                                    text: modelData.label
                                    onTriggered: tApp.abrirAqui(tApp.carpetaActual || app.carpetaInicial(), modelData.id)
                                }
                            }
                        }
                        AccionMenu { text: "Abrir una carpeta…"; hint: "Ctrl+Mayús+O"; onTriggered: carpetaDialogo.open() }
                        MenuLine {}
                        AccionMenu {
                            text: "Limpiar la pantalla"
                            enabled: tApp.panelActual !== null
                            onTriggered: tApp.panelActual.clear()
                        }
                        AccionMenu {
                            text: "Cerrar la pestaña"
                            hint: "Ctrl+Mayús+W"
                            enabled: dock.count > 0
                            onTriggered: dock.closeTerminal(dock.currentIndex)
                        }
                        AccionMenu { text: "Salir"; onTriggered: tApp.close() }
                    }
                    ThemedMenu {
                        title: "Ver"
                        menuWidth: 320
                        itemHeight: 26
                        checkColumn: true
                        AccionMenu {
                            text: "Carpetas y comandos"
                            hint: "Ctrl+Mayús+B"
                            checkable: true
                            checked: tApp.panelVisible
                            onTriggered: tApp.alternarPanel()
                        }
                        AccionMenu {
                            text: "Todas lado a lado"
                            checkable: true
                            checked: dock.split
                            enabled: dock.count > 1
                            onTriggered: dock.split = !dock.split
                        }
                        MenuLine {}
                        AccionMenu { text: "Buscar carpeta o comando"; hint: "Ctrl+Mayús+E"; onTriggered: { tApp.panelFijo = true; tApp.cajonAbierto = true; filtroCampo.forceActiveFocus(); } }
                        AccionMenu { text: "Historial de esta carpeta"; enabled: dock.count > 0; onTriggered: dock.showHistory() }
                        AccionMenu { text: "Comandos del proyecto"; enabled: dock.count > 0; onTriggered: dock.showCommandPalette() }
                        AccionMenu { text: "Puertos abiertos"; onTriggered: dock.mostrarPuertos(0) }
                    }
                    ThemedMenu {
                        title: "Abrir en"
                        menuWidth: 300
                        itemHeight: 26
                        checkColumn: true
                        enabled: tApp.carpetaActual !== ""
                        AccionMenu { text: "Chimera CODE"; onTriggered: app.abrirEnCode(tApp.carpetaActual, 0) }
                        AccionMenu { text: "Chimera ANÁLISIS"; onTriggered: app.abrirEnAnalisis(tApp.carpetaActual) }
                        AccionMenu { text: "Chimera R"; onTriggered: app.abrirEnR(tApp.carpetaActual) }
                        AccionMenu { text: "El Explorador"; onTriggered: app.abrirCarpeta(tApp.carpetaActual) }
                        MenuLine {}
                        AccionMenu { text: "Copiar la ruta"; onTriggered: { app.copyText(app.rutaNativa(tApp.carpetaActual)); tApp.avisar("Ruta copiada"); } }
                        AccionMenu {
                            text: tApp._esFavorita(tApp.carpetaActual) ? "Quitar de favoritas" : "Fijar en favoritas"
                            onTriggered: app.fijarFavorita(tApp.carpetaActual, !tApp._esFavorita(tApp.carpetaActual))
                        }
                    }
                }
            }

            Text {
                visible: !tApp.minima
                readonly property real _desde: barraIzquierda.x + barraIzquierda.width + 16
                readonly property real _hasta: barraDerecha.x - 16
                width: Math.max(0, Math.min(implicitWidth, _hasta - _desde))
                x: Math.max(_desde, Math.min((parent.width - width) / 2, _hasta - width))
                anchors.verticalCenter: parent.verticalCenter
                text: tApp.carpetaActual ? "Chimera Terminal  ·  " + app.rutaNativa(tApp.carpetaActual) : "Chimera Terminal"
                elide: Text.ElideMiddle
                color: theme.ink_faint
                font.pixelSize: theme.small
                font.family: theme.ui
            }

            Row {
                id: barraDerecha
                anchors.right: parent.right
                anchors.top: parent.top
                BotonesVentana { ventana: tApp; alto: tApp._alturaBarra }
            }
        }

        // ── el cuerpo: panel + terminal ─────────────────────────────────────
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            // Ancha: el panel empuja a la terminal. Estrecha: la terminal ocupa todo.
            readonly property real _reservado: !tApp.angosta && tApp.panelFijo ? tApp.anchoPanel + 1 : 0

            TerminalDock {
                id: dock
                x: parent._reservado
                width: parent.width - x
                height: parent.height
                motor: null
                onCountChanged: Qt.callLater(tApp._sincronizarPanel)
                onCurrentIndexChanged: Qt.callLater(tApp._sincronizarPanel)
                onOpenPathRequested: function(path, line) { app.abrirEnCode(path, line); }
            }

            // Sin pestañas: lo de abrir, en grande.
            Rectangle {
                anchors.fill: dock
                visible: dock.count === 0
                color: theme.background
                Column {
                    anchors.centerIn: parent
                    width: Math.min(parent.width - 48, 360)
                    spacing: 14
                    Icon { anchors.horizontalCenter: parent.horizontalCenter; name: "terminal"; size: 28; tint: theme.ink_faint }
                    Text {
                        width: parent.width
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.WordWrap
                        text: "No hay ninguna terminal abierta"
                        color: theme.ink
                        font.pixelSize: theme.body
                        font.family: theme.ui
                        font.weight: Font.DemiBold
                    }
                    Text {
                        width: parent.width
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.WordWrap
                        text: "Abre una en la última carpeta, elige otra o suelta aquí una carpeta del Explorador."
                        color: theme.ink_dim
                        font.pixelSize: theme.small
                        font.family: theme.ui
                    }
                    Row {
                        anchors.horizontalCenter: parent.horizontalCenter
                        spacing: 8
                        IconButton {
                            accent: true
                            iconName: "plus"
                            text: "Nueva terminal"
                            onClicked: tApp.abrirAqui(app.carpetaInicial())
                        }
                        IconButton {
                            iconName: "folder"
                            text: "Abrir carpeta…"
                            onClicked: carpetaDialogo.open()
                        }
                    }
                }
            }

            // Estrecha: un velo detrás del panel; tocarlo lo cierra.
            Rectangle {
                anchors.fill: parent
                visible: opacity > 0
                opacity: tApp.angosta && tApp.cajonAbierto ? 0.5 : 0
                color: "#000000"
                Behavior on opacity { NumberAnimation { duration: theme.fast } }
                MouseArea { anchors.fill: parent; enabled: parent.visible; onClicked: tApp.cajonAbierto = false }
            }

            PanelLugares {
                id: lateral
                width: tApp.angosta ? Math.min(tApp.anchoPanel + 24, parent.width - 48) : tApp.anchoPanel
                height: parent.height
                // Sale y entra por la izquierda, por donde está su botón.
                x: tApp.panelVisible ? 0 : -width - 1
                visible: x > -width - 1
                Behavior on x {
                    enabled: theme.reducedMotion !== true
                    NumberAnimation { duration: theme.normal; easing.type: Easing.OutCubic }
                }
            }
            // El borde entre panel y terminal: arrastrarlo cambia el ancho.
            Rectangle {
                visible: !tApp.angosta && tApp.panelFijo
                x: tApp.anchoPanel
                width: 1
                height: parent.height
                color: asa.containsMouse || asa.pressed ? theme.border_strong : theme.border
                MouseArea {
                    id: asa
                    anchors.fill: parent
                    anchors.leftMargin: -3
                    anchors.rightMargin: -3
                    hoverEnabled: true
                    cursorShape: Qt.SplitHCursor
                    onPositionChanged: function(e) {
                        if (pressed) tApp.anchoPanel = Math.max(200, Math.min(440, tApp.anchoPanel + e.x - 3));
                    }
                }
            }
        }

        // ── la barra de estado ──────────────────────────────────────────────
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 22
            color: theme.surface
            Rectangle { anchors.top: parent.top; width: parent.width; height: 1; color: theme.border }

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 10
                anchors.rightMargin: 10
                spacing: 14

                Text {
                    Layout.fillWidth: true
                    text: tApp.carpetaActual ? app.rutaNativa(tApp.carpetaActual) : "Sin terminal"
                    elide: Text.ElideMiddle
                    color: theme.ink_dim
                    font.pixelSize: theme.tiny
                    font.family: theme.mono
                }
                Row {
                    visible: tApp.rama !== ""
                    spacing: 4
                    Icon { anchors.verticalCenter: parent.verticalCenter; name: "branch"; size: 11; tint: theme.ink_dim }
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        text: tApp.rama
                        color: theme.ink_dim
                        font.pixelSize: theme.tiny
                        font.family: theme.mono
                    }
                }
                Text {
                    visible: !tApp.minima && tApp.panelActual !== null
                    text: tApp.panelActual ? (tApp.panelActual.shellName || tApp.panelActual.shell || "") : ""
                    color: theme.ink_faint
                    font.pixelSize: theme.tiny
                    font.family: theme.ui
                }
                Text {
                    text: dock.count + (dock.count === 1 ? " pestaña" : " pestañas")
                    color: theme.ink_faint
                    font.pixelSize: theme.tiny
                    font.family: theme.ui
                }
            }
        }
    }

    // ── el panel: favoritas, recientes, comandos y proyectos ───────────────
    component PanelLugares: Rectangle {
        color: theme.surface
        clip: true

        // Soltar una carpeta encima también abre una pestaña en ella.
        DropArea {
            anchors.fill: parent
            keys: ["text/uri-list"]
            onDropped: function(drop) {
                for (var i = 0; i < drop.urls.length; i++) tApp.abrirAqui(app.localPath(drop.urls[i].toString()));
            }
        }

        ColumnLayout {
            anchors.fill: parent
            spacing: 0

            FilterField {
                id: filtroCampo
                Layout.fillWidth: true
                Layout.margins: 10
                compact: true
                escLimpia: true
                placeholder: "buscar carpeta o comando…"
                shortcutHint: "Ctrl+Mayús+E"
                onTextChanged: tApp.filtro = text.trim()
            }

            Flickable {
                id: lista
                Layout.fillWidth: true
                Layout.fillHeight: true
                contentHeight: columna.implicitHeight + 12
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ThinScrollBar {}

                Column {
                    id: columna
                    width: lista.width

                    Seccion {
                        id: secFavoritas
                        titulo: "FAVORITAS"
                        cuenta: favRep.count
                        vacio: "Fija una carpeta con el clic derecho y queda aquí."
                        Repeater {
                            id: favRep
                            model: tApp.favoritas.filter(function(c) { return tApp._pasa(c.ruta); })
                            delegate: FilaCarpeta { required property var modelData; required property int index; dato: modelData; fila: index }
                        }
                    }
                    Seccion {
                        titulo: "CARPETAS RECIENTES"
                        cuenta: recRep.count
                        vacio: "Aquí aparecen las carpetas por las que pases con «cd»."
                        Repeater {
                            id: recRep
                            model: tApp.recientes.filter(function(c) { return !c.favorita && tApp._pasa(c.ruta); })
                            delegate: FilaCarpeta { required property var modelData; required property int index; dato: modelData; fila: index }
                        }
                    }
                    Seccion {
                        titulo: "COMANDOS RECIENTES"
                        cuenta: cmdRep.count
                        vacio: "Los comandos que escribas, de todas las carpetas."
                        Repeater {
                            id: cmdRep
                            model: tApp.comandos.filter(function(c) { return tApp._pasa(c.command) || tApp._pasa(c.carpeta); })
                            delegate: FilaComando { required property var modelData; required property int index; dato: modelData; fila: index }
                        }
                    }
                    Seccion {
                        titulo: "PROYECTOS"
                        cuenta: proRep.count
                        abierta: false
                        vacio: "Los proyectos de Chimera CODE salen aquí."
                        Repeater {
                            id: proRep
                            model: app.projects.details.filter(function(p) { return tApp._pasa(p.name) || tApp._pasa(p.root); })
                            delegate: FilaCarpeta {
                                required property var modelData
                                required property int index
                                dato: ({ ruta: modelData.root, nombre: modelData.name, padre: modelData.root,
                                         hace: "", existe: true, favorita: tApp._esFavorita(modelData.root) })
                                fila: index
                            }
                        }
                    }
                }
            }
        }
    }

    //: Un grupo plegable: «+» cerrado, «−» abierto, y cuántas filas tiene.
    component Seccion: Column {
        id: sec
        property string titulo: ""
        property int cuenta: 0
        property string vacio: ""
        property bool abierta: true
        default property alias filas: cuerpo.data
        width: parent ? parent.width : 0

        Rectangle {
            width: parent.width
            height: 30
            color: cabeza.containsMouse ? theme.raised : "transparent"
            Row {
                anchors.left: parent.left
                anchors.leftMargin: 12
                anchors.verticalCenter: parent.verticalCenter
                spacing: 8
                RotuloSeccion { anchors.verticalCenter: parent.verticalCenter; bottomPadding: 0; text: sec.titulo }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: sec.cuenta
                    color: theme.ink_dim
                    font.pixelSize: theme.tiny
                    font.family: theme.ui
                    font.weight: Font.DemiBold
                }
            }
            Icon {
                anchors.right: parent.right
                anchors.rightMargin: 12
                anchors.verticalCenter: parent.verticalCenter
                name: sec.abierta ? "minus" : "plus"
                size: 12
                tint: theme.ink_dim
            }
            MouseArea {
                id: cabeza
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: sec.abierta = !sec.abierta
            }
        }
        Column {
            id: cuerpo
            width: parent.width
            visible: sec.abierta
        }
        Text {
            visible: sec.abierta && sec.cuenta === 0
            width: parent.width
            leftPadding: 12
            rightPadding: 12
            bottomPadding: 10
            wrapMode: Text.WordWrap
            text: tApp.filtro !== "" ? "Nada coincide con «" + tApp.filtro + "»." : sec.vacio
            color: theme.ink_faint
            font.pixelSize: theme.tiny
            font.family: theme.ui
        }
    }

    //: Una carpeta: clic, ir a ella en la pestaña de delante; Ctrl+clic o clic central,
    //: pestaña nueva; clic derecho, todo lo demás.
    component FilaCarpeta: Rectangle {
        id: filaC
        property var dato: ({})
        property int fila: 0
        width: parent ? parent.width : 0
        height: 38
        color: zonaC.pressed ? theme.selection : zonaC.containsMouse ? theme.raised
             : filaC.fila % 2 === 1 ? Qt.rgba(1, 1, 1, 0.025) : "transparent"
        opacity: dato.existe === false ? 0.45 : 1

        Icon {
            id: iconoC
            anchors.left: parent.left
            anchors.leftMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            name: filaC.dato.favorita ? "pin" : "folder"
            size: 14
            tint: filaC.dato.favorita ? theme.ink : theme.ink_dim
        }
        Column {
            anchors.left: iconoC.right
            anchors.leftMargin: 10
            anchors.right: haceC.left
            anchors.rightMargin: 8
            anchors.verticalCenter: parent.verticalCenter
            spacing: 1
            Text {
                width: parent.width
                text: filaC.dato.nombre || ""
                elide: Text.ElideRight
                color: theme.ink
                font.pixelSize: theme.small
                font.family: theme.ui
            }
            Text {
                width: parent.width
                text: app.rutaNativa(filaC.dato.padre || "")
                elide: Text.ElideMiddle
                color: theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.ui
            }
        }
        Text {
            id: haceC
            anchors.right: parent.right
            anchors.rightMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            text: filaC.dato.hace || ""
            color: theme.ink_faint
            font.pixelSize: theme.tiny
            font.family: theme.ui
        }
        MouseArea {
            id: zonaC
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            acceptedButtons: Qt.LeftButton | Qt.MiddleButton | Qt.RightButton
            ToolTip.visible: containsMouse && !pressed
            ToolTip.delay: 700
            ToolTip.text: app.rutaNativa(filaC.dato.ruta) + "\nClic: ir aquí · Ctrl+clic: pestaña nueva · Clic derecho: más"
            onClicked: function(e) {
                if (e.button === Qt.RightButton) { menuCarpeta.ruta = filaC.dato.ruta; menuCarpeta.popup(); }
                else if (e.button === Qt.MiddleButton || (e.modifiers & Qt.ControlModifier)) tApp.abrirAqui(filaC.dato.ruta);
                else tApp.irA(filaC.dato.ruta);
            }
        }
    }

    //: Un comando: clic, escribirlo sin Intro en la pestaña de delante; doble clic,
    //: lanzarlo en la carpeta donde se usó; clic derecho, lo demás.
    component FilaComando: Rectangle {
        id: filaK
        property var dato: ({})
        property int fila: 0
        width: parent ? parent.width : 0
        height: 40
        color: zonaK.pressed ? theme.selection : zonaK.containsMouse ? theme.raised
             : filaK.fila % 2 === 1 ? Qt.rgba(1, 1, 1, 0.025) : "transparent"

        Column {
            anchors.left: parent.left
            anchors.leftMargin: 12
            anchors.right: parent.right
            anchors.rightMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            spacing: 2
            Text {
                width: parent.width
                text: filaK.dato.command || ""
                elide: Text.ElideRight
                color: theme.ink
                font.pixelSize: theme.small
                font.family: theme.mono
            }
            Row {
                width: parent.width
                spacing: 6
                Text {
                    width: Math.min(implicitWidth, parent.width - vecesK.width - haceK.width - 12)
                    text: filaK.dato.nombreCarpeta || ""
                    elide: Text.ElideRight
                    color: theme.ink_faint
                    font.pixelSize: theme.tiny
                    font.family: theme.ui
                }
                Text { id: haceK; text: "· " + (filaK.dato.hace || ""); color: theme.ink_faint; font.pixelSize: theme.tiny; font.family: theme.ui }
                Text {
                    id: vecesK
                    visible: (filaK.dato.veces || 0) > 1
                    text: "· " + filaK.dato.veces + "×"
                    color: theme.ink_dim
                    font.pixelSize: theme.tiny
                    font.family: theme.ui
                    font.weight: Font.DemiBold
                }
            }
        }
        MouseArea {
            id: zonaK
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            acceptedButtons: Qt.LeftButton | Qt.RightButton
            ToolTip.visible: containsMouse && !pressed
            ToolTip.delay: 700
            ToolTip.text: filaK.dato.command + "\nen " + app.rutaNativa(filaK.dato.carpeta)
                          + "\nClic: escribirlo · Doble clic: ejecutarlo allí · Clic derecho: más"
            onClicked: function(e) {
                if (e.button === Qt.RightButton) { menuComando.dato = filaK.dato; menuComando.popup(); }
                else tApp.escribir(filaK.dato.command);
            }
            onDoubleClicked: function(e) { if (e.button === Qt.LeftButton) tApp.ejecutarEn(filaK.dato.command, filaK.dato.carpeta); }
        }
    }

    ThemedMenu {
        id: menuCarpeta
        property string ruta: ""
        menuWidth: 280
        itemHeight: 26
        checkColumn: true
        AccionMenu { text: "Ir aquí en esta pestaña"; onTriggered: tApp.irA(menuCarpeta.ruta) }
        AccionMenu { text: "Abrir en una pestaña nueva"; hint: "Ctrl+clic"; onTriggered: tApp.abrirAqui(menuCarpeta.ruta) }
        MenuLine {}
        AccionMenu { text: "Abrir en Chimera CODE"; onTriggered: app.abrirEnCode(menuCarpeta.ruta, 0) }
        AccionMenu { text: "Abrir en Chimera ANÁLISIS"; onTriggered: app.abrirEnAnalisis(menuCarpeta.ruta) }
        AccionMenu { text: "Abrir en el Explorador"; onTriggered: app.abrirCarpeta(menuCarpeta.ruta) }
        AccionMenu { text: "Copiar la ruta"; onTriggered: { app.copyText(app.rutaNativa(menuCarpeta.ruta)); tApp.avisar("Ruta copiada"); } }
        MenuLine {}
        AccionMenu {
            text: tApp._esFavorita(menuCarpeta.ruta) ? "Quitar de favoritas" : "Fijar en favoritas"
            onTriggered: app.fijarFavorita(menuCarpeta.ruta, !tApp._esFavorita(menuCarpeta.ruta))
        }
        AccionMenu { text: "Quitar de recientes"; onTriggered: app.olvidarCarpeta(menuCarpeta.ruta) }
    }

    ThemedMenu {
        id: menuComando
        property var dato: ({})
        menuWidth: 300
        itemHeight: 26
        checkColumn: true
        AccionMenu { text: "Escribirlo en esta pestaña"; hint: "Clic"; onTriggered: tApp.escribir(menuComando.dato.command) }
        AccionMenu { text: "Ejecutarlo en su carpeta"; hint: "Doble clic"; onTriggered: tApp.ejecutarEn(menuComando.dato.command, menuComando.dato.carpeta) }
        AccionMenu {
            text: "Ejecutarlo aquí"
            enabled: tApp.carpetaActual !== ""
            onTriggered: tApp.ejecutarEn(menuComando.dato.command, tApp.carpetaActual)
        }
        MenuLine {}
        AccionMenu { text: "Copiar el comando"; onTriggered: { app.copyText(menuComando.dato.command); tApp.avisar("Comando copiado"); } }
        AccionMenu { text: "Ir a su carpeta"; onTriggered: tApp.irA(menuComando.dato.carpeta) }
        AccionMenu { text: "Olvidar el comando"; onTriggered: app.forgetTerminalCommand(menuComando.dato.raiz, menuComando.dato.command) }
    }

    // ── el aviso de abajo ───────────────────────────────────────────────────
    Rectangle {
        z: 50000
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.rightMargin: 16
        anchors.bottomMargin: 34
        width: Math.min(avisoTexto.implicitWidth + 28, tApp.width - 60)
        height: 30
        radius: theme.radius
        color: theme.overlay
        border.width: 1
        border.color: theme.border_strong
        opacity: tApp._avisoVisible ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: theme.normal } }
        Text {
            id: avisoTexto
            anchors.fill: parent
            anchors.leftMargin: 14
            anchors.rightMargin: 14
            verticalAlignment: Text.AlignVCenter
            text: tApp._aviso
            elide: Text.ElideMiddle
            color: theme.ink
            font.pixelSize: theme.small
            font.family: theme.ui
        }
    }
}
