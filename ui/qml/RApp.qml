// RApp.qml — Chimera R, la ventana (ChimeraR.exe, o «ch-r»).
//
// Cuatro zonas, como se trabaja con R: arriba a la izquierda los scripts (y las tablas
// abiertas con View()), debajo la consola —el Rterm del R que va dentro de Chimera, en
// la terminal de la casa—, y a la derecha el entorno y los paquetes, y las gráficas y
// la ayuda. La consola manda: todo lo que se ejecuta pasa por ella, a la vista.
//
// Llega abierta desde el launcher, `ch-r script.R`, `ch-r carpeta` o «Abrir con Chimera R»
// del Explorador; lo de R llega por `app` (ver `ui/r_bridge.py` y `r/sesion.R`).
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import "components"
import "r"

VentanaSinMarco {
    id: rApp

    width: 1360
    height: 860
    minimumWidth: 820
    minimumHeight: 520
    // Nace oculta: `_present()` la enseña maximizada, como CODE y DB.
    visible: false
    color: theme.background
    title: (rApp.pestanaVista ? rApp.pestanaVista.titulo + " — " : "") + "Chimera R"

    readonly property int _alturaBarra: 30
    readonly property var info: app.infoR()
    readonly property var colores: app.coloresSintaxis()

    // ── la sesión de R ──────────────────────────────────────────────────────
    property int puerto: 0
    property bool ocupado: false
    property bool rViva: false
    //: La carpeta de trabajo, como la dice R (`getwd()`).
    property string carpeta: ""
    property var objetos: []
    property var graficas: []
    property var recientes: app.recientes()
    property string _error: ""

    function iniciarR(carpetaPedida) {
        var s = app.nuevaSesion(carpetaPedida || rApp.carpeta || "");
        rApp.puerto = 0;
        rApp.objetos = [];
        rApp.graficas = [];
        rApp.ocupado = false;
        if (!s.ok) { rApp._error = s.error; rApp.rViva = false; return; }
        rApp._error = "";
        rApp.carpeta = s.carpeta;
        consola.cwd = s.carpeta;
        consola.program = s.programa;
        consola.environment = s.entorno;
        consola.restart();
        rApp.rViva = true;
    }
    function reiniciarR() {
        if (rApp.objetos.length === 0) { rApp.iniciarR(rApp.carpeta); return; }
        confirmar.preguntar("Reiniciar R", "Se empieza una sesión nueva en la misma carpeta.",
                            "Se pierden los " + rApp.objetos.length + " objetos que hay ahora (los scripts no se tocan).",
                            "Reiniciar", "refresh", function() { rApp.iniciarR(rApp.carpeta); });
    }

    //: Código a la consola: tal cual, o con `source()` si es largo (ver `r/codigo.py`).
    function enviar(codigo) {
        if (!rApp.rViva || consola.exited) { rApp.avisar("R no está en marcha: pulsa Intro en la consola."); return; }
        var texto = app.paraConsola(codigo);
        if (texto === "") return;
        consola.runCommand(texto);
    }
    function detener() { consola.writeRaw("\x03"); }
    //: Lo que se pidió antes de que R contestara (F5 en CODE con Chimera R cerrado): al arrancar.
    property var _alEmpezar: []
    //: Un script de CODE (F5): se abre aquí y se ejecuta entero con source().
    function ejecutarScript(ruta) {
        rApp.abrirScript(ruta);
        var orden = app.ordenSource(ruta);
        if (rApp.puerto > 0 && rApp.rViva && !consola.exited) rApp.enviar(orden);
        else rApp._alEmpezar = rApp._alEmpezar.concat([orden]);
    }
    function cambiarCarpeta(nueva) {
        if (!nueva) return;
        app.anotarReciente(nueva, "carpeta");
        rApp.recientes = app.recientes();
        if (rApp.rViva && !consola.exited) rApp.enviar(app.ordenSetwd(nueva));
        else rApp.iniciarR(nueva);
    }

    // Lo que avisa R al acabar cada orden.
    property var _firmas: ({})
    Connections {
        target: app
        function onSesionLista(info) {
            rApp.puerto = info.puerto;
            graficasPanel.medir();
            var pendientes = rApp._alEmpezar;
            rApp._alEmpezar = [];
            pendientes.forEach(function(orden) { rApp.enviar(orden); });
        }
        function onEstadoCambio(e) {
            rApp.ocupado = false;
            rApp.carpeta = e.carpeta || rApp.carpeta;
            rApp.objetos = e.objetos || [];
            if (JSON.stringify(e.graficas || []) !== JSON.stringify(rApp.graficas)) rApp.graficas = e.graficas || [];
            (e.peticiones || []).forEach(function(p) {
                if (p.tipo === "grafica") { abajo.pestana = 0; graficasPanel.refrescar(); }
                else if (p.tipo === "ver") rApp.abrirDatos(p.id, p.titulo);
                else if (p.tipo === "ayuda") { abajo.pestana = 1; ayudaPanel.abrir(p.url); }
            });
            rApp._refrescarTablas();
            if (arriba.pestana === 1) paquetesPanel.recargar();
        }
        function onAviso(texto) { rApp.avisar(texto); }
    }
    //: Las tablas abiertas de objetos del entorno que acaban de cambiar se vuelven a leer.
    function _refrescarTablas() {
        var firmas = {};
        rApp.objetos.forEach(function(o) { firmas[o.nombre] = o.resumen + "|" + o.tamano; });
        for (var i = 0; i < pestanas.count; i++) {
            var p = pestanas.get(i);
            if (p.tipo !== "datos" || p.ident.indexOf("global:") !== 0) continue;
            var nombre = p.ident.slice(7);
            if (firmas[nombre] !== undefined && firmas[nombre] !== rApp._firmas[nombre]) {
                var item = rApp._item(i);
                if (item) item.recargar();
            }
        }
        rApp._firmas = firmas;
    }

    // Ocupada: desde que se manda una línea hasta que R avisa o vuelve a pedir («>» o «+»).
    Timer {
        id: vigiaPrompt
        interval: 300
        repeat: true
        running: rApp.ocupado
        onTriggered: {
            var linea = consola.emu.lineText(consola.emu.cursorLine()).trim();
            if (linea === ">" || linea === "+") rApp.ocupado = false;
        }
    }

    // ── pestañas: scripts y tablas ──────────────────────────────────────────
    ListModel { id: pestanas }
    property int pestanaActual: -1
    property int _siguiente: 1
    property int _sinTitulo: 0
    readonly property var pestanaVista: rApp.pestanaActual >= 0 && rApp.pestanaActual < pestanas.count
                                        ? pestanas.get(rApp.pestanaActual) : null
    function _item(indice) {
        var cargador = contenido.itemAt(indice);
        return cargador ? cargador.item : null;
    }
    function itemVisto() { return rApp._item(rApp.pestanaActual); }
    function _mismaRuta(a, b) { return a.toLowerCase().replace(/\\/g, "/") === b.toLowerCase().replace(/\\/g, "/"); }

    function nuevoScript() {
        rApp._sinTitulo++;
        pestanas.append({ uid: rApp._siguiente++, tipo: "script", ruta: "", titulo: "Sin título " + rApp._sinTitulo,
                          texto: "", ident: "" });
        rApp.pestanaActual = pestanas.count - 1;
        Qt.callLater(function() { var it = rApp.itemVisto(); if (it) it.enfocar(); });
    }
    function abrirScript(ruta) {
        if (!ruta) return;
        for (var i = 0; i < pestanas.count; i++)
            if (pestanas.get(i).tipo === "script" && rApp._mismaRuta(pestanas.get(i).ruta, ruta)) { rApp.pestanaActual = i; return; }
        var r = app.leerScript(ruta);
        rApp.recientes = app.recientes();
        if (!r.ok) { rApp.avisar(r.error); return; }
        pestanas.append({ uid: rApp._siguiente++, tipo: "script", ruta: ruta, titulo: ruta.replace(/^.*[\\\/]/, ""),
                          texto: r.texto, ident: "" });
        rApp.pestanaActual = pestanas.count - 1;
        if (r.latin) rApp.avisar("Estaba guardado en Windows-1252: se guarda igual.");
    }
    function abrirDatos(ident, titulo) {
        for (var i = 0; i < pestanas.count; i++) {
            if (pestanas.get(i).tipo === "datos" && pestanas.get(i).ident === ident) {
                rApp.pestanaActual = i;
                var item = rApp._item(i);
                if (item) item.recargar();
                return;
            }
        }
        pestanas.append({ uid: rApp._siguiente++, tipo: "datos", ruta: "", titulo: titulo, texto: "", ident: ident });
        rApp.pestanaActual = pestanas.count - 1;
    }
    function cerrarPestana(indice) {
        if (indice < 0 || indice >= pestanas.count) return;
        var item = rApp._item(indice);
        if (item && item.modificado) {
            confirmar.preguntar("Cerrar «" + pestanas.get(indice).titulo + "»", "Tiene cambios sin guardar.",
                                "Si lo cierras ahora se pierden.", "Cerrar sin guardar", "close",
                                function() { rApp._quitarPestana(indice); });
            return;
        }
        rApp._quitarPestana(indice);
    }
    function _quitarPestana(indice) {
        pestanas.remove(indice);
        if (rApp.pestanaActual >= pestanas.count || rApp.pestanaActual > indice) rApp.pestanaActual--;
        rApp.pestanaActual = Math.min(Math.max(rApp.pestanaActual, pestanas.count ? 0 : -1), pestanas.count - 1);
    }
    function _sinGuardar() {
        var n = 0;
        for (var i = 0; i < pestanas.count; i++) { var it = rApp._item(i); if (it && it.modificado) n++; }
        return n;
    }

    // ── guardar como ────────────────────────────────────────────────────────
    property int _guardandoComo: -1
    function guardarComo(indice) {
        if (indice < 0 || pestanas.get(indice).tipo !== "script") return;
        rApp._guardandoComo = indice;
        guardarDialogo.open();
    }
    FileDialog {
        id: guardarDialogo
        title: "Guardar el script"
        fileMode: FileDialog.SaveFile
        defaultSuffix: "R"
        nameFilters: ["Scripts de R (*.R)", "Todos los archivos (*)"]
        currentFolder: app.urlDeArchivo(rApp.carpeta)
        onAccepted: {
            var indice = rApp._guardandoComo;
            var item = rApp._item(indice);
            if (!item) return;
            var ruta = app.localPath(selectedFile.toString());
            var r = app.guardarScript(ruta, item.texto());
            if (!r.ok) { rApp.avisar(r.error); return; }
            item.marcarGuardado(ruta);
            pestanas.setProperty(indice, "ruta", ruta);
            pestanas.setProperty(indice, "titulo", ruta.replace(/^.*[\\\/]/, ""));
            rApp.recientes = app.recientes();
            rApp.avisar("Guardado");
        }
    }
    FileDialog {
        id: abrirDialogo
        title: "Abrir script"
        nameFilters: ["Scripts de R (*.R *.r)", "Todos los archivos (*)"]
        currentFolder: app.urlDeArchivo(rApp.carpeta)
        onAccepted: rApp.abrirScript(app.localPath(selectedFile.toString()))
    }
    FolderDialog {
        id: carpetaDialogo
        title: "Carpeta de trabajo de R"
        currentFolder: app.urlDeArchivo(rApp.carpeta)
        onAccepted: rApp.cambiarCarpeta(app.localPath(selectedFolder.toString()))
    }
    ConfirmarPopup { id: confirmar }

    // ── la ventana ──────────────────────────────────────────────────────────
    function _present() {
        if (!rApp.visible) {
            rApp._maximize();
            rApp.show();
        } else if (rApp.visibility === Window.Minimized) {
            rApp.showNormal();
        }
        if (Qt.platform.pluginName !== "offscreen") rApp.raise();
        rApp.requestActivate();
    }
    property string _aviso: ""
    property bool _avisoVisible: false
    function avisar(texto) {
        rApp._aviso = texto;
        rApp._avisoVisible = true;
        avisoTimer.restart();
    }
    Timer { id: avisoTimer; interval: 3600; onTriggered: rApp._avisoVisible = false }

    // Lo que llega de las otras apps (ver `ui/ipc.py`).
    function handleMessage(m) {
        switch (m.cmd) {
        case "focus":
            rApp._present();
            if (m.aviso) rApp.avisar(m.aviso);
            break;
        case "abrirScript":
            rApp.abrirScript(m.path);
            rApp._present();
            break;
        case "abrirCarpeta":
            rApp.cambiarCarpeta(m.folder);
            rApp._present();
            break;
        case "ejecutarScript":
            // F5 sobre un .R en CODE (ver `CodeEditor.ejecutarEnR`).
            rApp.ejecutarScript(m.path);
            rApp._present();
            break;
        case "quit":
            rApp.close();
            break;
        }
    }
    Connections {
        target: ipc
        function onMessageReceived(message) {
            if (rApp._sinArrancar) rApp._arrancar(message);
            else rApp.handleMessage(message);
        }
    }

    //: De reserva (preparada por el launcher): R arranca con el primer encargo,
    //: que dice en qué carpeta, y con la ventana ya puesta.
    property bool _sinArrancar: false
    Component.onCompleted: {
        if (ipc.enReserva) rApp._sinArrancar = true;
        else rApp._arrancar(ipc.initialMessage || {});
    }

    function _arrancar(primero) {
        rApp._sinArrancar = false;
        // La carpeta de trabajo: la pedida, la del script que se abre, o la última.
        var conScript = primero.cmd === "abrirScript" || primero.cmd === "ejecutarScript";
        var inicio = primero.cmd === "abrirCarpeta" ? primero.folder
                   : conScript ? String(primero.path || "").replace(/[\\\/][^\\\/]*$/, "") : "";
        if (primero.cmd === "abrirCarpeta") app.anotarReciente(primero.folder, "carpeta");
        rApp._present();
        // Con la ventana ya puesta: la consola mide su ancho antes de arrancar R.
        Qt.callLater(function() { rApp.iniciarR(inicio); });
        if (primero.cmd === "abrirScript") rApp.abrirScript(primero.path);
        else if (primero.cmd === "ejecutarScript") rApp.ejecutarScript(primero.path);
        ipc.announceReady();
    }

    property bool _salirSinGuardar: false
    onClosing: function(cierre) {
        var n = rApp._sinGuardar();
        if (n > 0 && !rApp._salirSinGuardar) {
            cierre.accepted = false;
            confirmar.preguntar("Salir de Chimera R", n === 1 ? "Hay un script sin guardar." : "Hay " + n + " scripts sin guardar.",
                                "Si sales ahora se pierden los cambios.", "Salir sin guardar", "close",
                                function() { rApp._salirSinGuardar = true; rApp.close(); });
            return;
        }
        consola.stop();
        Qt.quit();
    }

    component AccionMenu: Action {
        property string hint: ""
    }

    Shortcut { sequence: "Ctrl+N"; onActivated: rApp.nuevoScript() }
    Shortcut { sequence: "Ctrl+O"; onActivated: abrirDialogo.open() }
    Shortcut { sequence: "Ctrl+W"; enabled: pestanas.count > 0; onActivated: rApp.cerrarPestana(rApp.pestanaActual) }
    Shortcut { sequence: "Ctrl+Tab"; enabled: pestanas.count > 1; onActivated: rApp.pestanaActual = (rApp.pestanaActual + 1) % pestanas.count }
    Shortcut { sequence: "Ctrl+Shift+Tab"; enabled: pestanas.count > 1; onActivated: rApp.pestanaActual = (rApp.pestanaActual - 1 + pestanas.count) % pestanas.count }
    Shortcut { sequence: "Ctrl+1"; onActivated: { var it = rApp.itemVisto(); if (it && it.enfocar) it.enfocar(); } }
    Shortcut { sequence: "Ctrl+2"; onActivated: consola.focusInput() }
    Shortcut { sequence: "Ctrl+L"; onActivated: consola.clear() }
    Shortcut { sequence: "Ctrl+Shift+F10"; onActivated: rApp.reiniciarR() }

    // Soltar un script encima lo abre; una carpeta pasa a ser la de trabajo.
    DropArea {
        anchors.fill: parent
        keys: ["text/uri-list"]
        onDropped: function(drop) {
            for (var i = 0; i < drop.urls.length; i++) {
                var ruta = app.localPath(drop.urls[i].toString());
                if (/\.[rR]$/.test(ruta)) rApp.abrirScript(ruta);
                else rApp.cambiarCarpeta(ruta);
            }
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // ── la barra de título ──────────────────────────────────────────────
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: rApp._alturaBarra
            color: theme.background

            AsaVentana { ventana: rApp }
            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }

            Row {
                id: barraIzquierda
                anchors.left: parent.left
                anchors.leftMargin: 10
                anchors.verticalCenter: parent.verticalCenter
                spacing: 6

                Image {
                    source: appIcons.r
                    width: 16
                    height: 16
                    sourceSize.width: 16 * Screen.devicePixelRatio
                    sourceSize.height: 16 * Screen.devicePixelRatio
                    anchors.verticalCenter: parent.verticalCenter
                    smooth: true
                    mipmap: true
                }

                BarraMenus {
                    anchors.verticalCenter: parent.verticalCenter

                    ThemedMenu {
                        title: "Archivo"
                        menuWidth: 300
                        itemHeight: 26
                        checkColumn: true
                        AccionMenu { text: "Nuevo script"; hint: "Ctrl+N"; onTriggered: rApp.nuevoScript() }
                        AccionMenu { text: "Abrir script…"; hint: "Ctrl+O"; onTriggered: abrirDialogo.open() }
                        ThemedMenu {
                            title: "Abrir reciente"
                            menuWidth: 420
                            itemHeight: 26
                            checkColumn: true
                            onAboutToShow: rApp.recientes = app.recientes()
                            ThemedMenuItem {
                                text: "No hay nada reciente"
                                enabled: false
                                visible: rApp.recientes.length === 0
                                height: visible ? implicitHeight : 0
                            }
                            Repeater {
                                model: rApp.recientes
                                delegate: ThemedMenuItem {
                                    required property var modelData
                                    text: modelData.nombre + "   " + app.rutaNativa(modelData.carpeta)
                                    enabled: modelData.existe
                                    onTriggered: modelData.tipo === "carpeta" ? rApp.cambiarCarpeta(modelData.ruta)
                                                                             : rApp.abrirScript(modelData.ruta)
                                }
                            }
                        }
                        MenuLine {}
                        AccionMenu {
                            text: "Guardar"
                            hint: "Ctrl+S"
                            enabled: !!rApp.pestanaVista && rApp.pestanaVista.tipo === "script"
                            onTriggered: rApp.itemVisto().guardar()
                        }
                        AccionMenu {
                            text: "Guardar como…"
                            hint: "Ctrl+Mayús+S"
                            enabled: !!rApp.pestanaVista && rApp.pestanaVista.tipo === "script"
                            onTriggered: rApp.guardarComo(rApp.pestanaActual)
                        }
                        MenuLine {}
                        AccionMenu { text: "Cambiar la carpeta de trabajo…"; onTriggered: carpetaDialogo.open() }
                        AccionMenu {
                            text: "Abrir la carpeta de trabajo"
                            enabled: rApp.carpeta !== ""
                            onTriggered: app.abrirCarpeta(rApp.carpeta)
                        }
                        MenuLine {}
                        AccionMenu {
                            text: "Cerrar la pestaña"
                            hint: "Ctrl+W"
                            enabled: pestanas.count > 0
                            onTriggered: rApp.cerrarPestana(rApp.pestanaActual)
                        }
                        AccionMenu { text: "Salir"; onTriggered: rApp.close() }
                    }
                    ThemedMenu {
                        id: codigoMenu
                        title: "Código"
                        menuWidth: 340
                        itemHeight: 26
                        checkColumn: true
                        readonly property bool conScript: !!rApp.pestanaVista && rApp.pestanaVista.tipo === "script"
                        AccionMenu {
                            text: "Ejecutar la orden o la selección"
                            hint: "Ctrl+Intro"
                            enabled: codigoMenu.conScript
                            onTriggered: rApp.itemVisto().ejecutarActual()
                        }
                        AccionMenu {
                            text: "Ejecutar el script entero"
                            hint: "Ctrl+Mayús+Intro"
                            enabled: codigoMenu.conScript
                            onTriggered: rApp.itemVisto().ejecutarTodo()
                        }
                        MenuLine {}
                        AccionMenu {
                            text: "Comentar o descomentar"
                            hint: "Ctrl+Mayús+C"
                            enabled: codigoMenu.conScript
                            onTriggered: rApp.itemVisto().alternarComentario()
                        }
                    }
                    ThemedMenu {
                        title: "Sesión"
                        menuWidth: 320
                        itemHeight: 26
                        checkColumn: true
                        AccionMenu {
                            text: "Detener lo que se está ejecutando"
                            hint: "Ctrl+C en la consola"
                            enabled: rApp.rViva
                            onTriggered: rApp.detener()
                        }
                        AccionMenu { text: "Reiniciar R"; hint: "Ctrl+Mayús+F10"; onTriggered: rApp.reiniciarR() }
                        MenuLine {}
                        AccionMenu { text: "Limpiar la consola"; hint: "Ctrl+L"; onTriggered: consola.clear() }
                        AccionMenu {
                            text: "Borrar todos los objetos"
                            enabled: rApp.objetos.length > 0 && !rApp.ocupado
                            onTriggered: entornoPanel.borrarTodo()
                        }
                    }
                    ThemedMenu {
                        title: "Ver"
                        menuWidth: 260
                        itemHeight: 26
                        checkColumn: true
                        AccionMenu { text: "Ir al editor"; hint: "Ctrl+1"; onTriggered: { var it = rApp.itemVisto(); if (it && it.enfocar) it.enfocar(); } }
                        AccionMenu { text: "Ir a la consola"; hint: "Ctrl+2"; onTriggered: consola.focusInput() }
                    }
                }
            }

            Text {
                readonly property real _desde: barraIzquierda.x + barraIzquierda.width + 16
                readonly property real _hasta: barraDerecha.x - 16
                width: Math.max(0, Math.min(implicitWidth, _hasta - _desde))
                x: Math.max(_desde, Math.min((parent.width - width) / 2, _hasta - width))
                anchors.verticalCenter: parent.verticalCenter
                text: rApp.carpeta ? "Chimera R  ·  " + app.rutaNativa(rApp.carpeta) : "Chimera R"
                elide: Text.ElideMiddle
                color: theme.ink_faint
                font.pixelSize: theme.small
                font.family: theme.ui
            }

            Row {
                id: barraDerecha
                anchors.right: parent.right
                anchors.top: parent.top
                BotonesVentana { ventana: rApp; alto: rApp._alturaBarra }
            }
        }

        SplitView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            orientation: Qt.Horizontal
            handle: Rectangle {
                implicitWidth: 5
                color: SplitHandle.pressed || SplitHandle.hovered ? theme.border_strong : theme.border
            }

            // ── la izquierda: scripts arriba, consola abajo ─────────────────
            SplitView {
                SplitView.preferredWidth: rApp.width * 0.58
                SplitView.minimumWidth: 360
                orientation: Qt.Vertical
                handle: Rectangle {
                    implicitHeight: 5
                    color: SplitHandle.pressed || SplitHandle.hovered ? theme.border_strong : theme.border
                }

                ColumnLayout {
                    SplitView.preferredHeight: rApp.height * 0.55
                    SplitView.minimumHeight: 120
                    spacing: 0

                    // La fila de pestañas.
                    Rectangle {
                        Layout.fillWidth: true
                        Layout.preferredHeight: pestanas.count > 0 ? 30 : 0
                        visible: pestanas.count > 0
                        color: theme.surface
                        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }
                        ListView {
                            anchors.fill: parent
                            orientation: ListView.Horizontal
                            clip: true
                            boundsBehavior: Flickable.StopAtBounds
                            model: pestanas
                            currentIndex: rApp.pestanaActual
                            onCurrentIndexChanged: positionViewAtIndex(currentIndex, ListView.Contain)
                            delegate: Rectangle {
                                id: ficha
                                required property int index
                                required property string tipo
                                required property string titulo
                                readonly property bool vista: ficha.index === rApp.pestanaActual
                                readonly property var item: { pestanas.count; rApp.pestanaActual; return rApp._item(ficha.index); }
                                readonly property bool modificado: !!ficha.item && !!ficha.item.modificado
                                width: Math.min(240, fichaFila.implicitWidth + 20)
                                height: 30
                                color: ficha.vista ? theme.background : fichaRaton.containsMouse ? theme.raised : "transparent"
                                Rectangle { visible: ficha.vista; width: parent.width; height: 2; color: theme.accent }
                                Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: theme.border }
                                MouseArea {
                                    id: fichaRaton
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    acceptedButtons: Qt.LeftButton | Qt.MiddleButton
                                    onClicked: function(evento) {
                                        if (evento.button === Qt.MiddleButton) rApp.cerrarPestana(ficha.index);
                                        else rApp.pestanaActual = ficha.index;
                                    }
                                }
                                Row {
                                    id: fichaFila
                                    x: 10
                                    anchors.verticalCenter: parent.verticalCenter
                                    spacing: 7
                                    Icon {
                                        anchors.verticalCenter: parent.verticalCenter
                                        name: ficha.tipo === "datos" ? "table" : "code"
                                        size: 12
                                        tint: ficha.vista ? theme.ink : theme.ink_faint
                                    }
                                    Text {
                                        anchors.verticalCenter: parent.verticalCenter
                                        width: Math.min(implicitWidth, 160)
                                        text: ficha.titulo
                                        elide: Text.ElideMiddle
                                        color: ficha.vista ? theme.ink : theme.ink_dim
                                        font.pixelSize: theme.small
                                        font.family: ficha.tipo === "datos" ? theme.mono : theme.ui
                                    }
                                    // Sin guardar, un punto; si no, la × al pasar.
                                    Rectangle {
                                        anchors.verticalCenter: parent.verticalCenter
                                        width: 16
                                        height: 16
                                        radius: theme.radius_small
                                        color: cerrarFicha.containsMouse ? theme.border_strong : "transparent"
                                        Rectangle {
                                            visible: ficha.modificado && !cerrarFicha.containsMouse
                                            anchors.centerIn: parent
                                            width: 7; height: 7; radius: 3.5
                                            color: theme.accent
                                        }
                                        Icon {
                                            visible: !ficha.modificado || cerrarFicha.containsMouse
                                            opacity: ficha.vista || fichaRaton.containsMouse || cerrarFicha.containsMouse ? 1 : 0
                                            anchors.centerIn: parent
                                            name: "close"
                                            size: 9
                                            tint: theme.ink_dim
                                        }
                                        MouseArea {
                                            id: cerrarFicha
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            onClicked: rApp.cerrarPestana(ficha.index)
                                        }
                                    }
                                }
                            }
                        }
                    }

                    Item {
                        Layout.fillWidth: true
                        Layout.fillHeight: true

                        Repeater {
                            id: contenido
                            model: pestanas
                            delegate: Loader {
                                required property int index
                                required property string tipo
                                required property string ruta
                                required property string titulo
                                required property string texto
                                required property string ident
                                anchors.fill: parent
                                visible: index === rApp.pestanaActual
                                sourceComponent: tipo === "datos" ? datosComponente : scriptComponente
                                readonly property bool _activa: index === rApp.pestanaActual
                                on_ActivaChanged: if (item) item.activa = _activa
                                onLoaded: item.activa = _activa
                            }
                        }
                        Component {
                            id: scriptComponente
                            REditor {
                                id: esteGuion
                                ruta: parent ? parent.ruta : ""
                                titulo: parent ? parent.titulo : ""
                                textoInicial: parent ? parent.texto : ""
                                colores: rApp.colores
                                puerto: rApp.puerto
                                onAviso: function(texto) { rApp.avisar(texto); }
                                onEjecutar: function(codigo) { rApp.enviar(codigo); }
                                onEjecutarArchivo: function(ruta) { rApp.enviar(app.ordenSource(ruta)); }
                                onPideGuardarComo: {
                                    for (var i = 0; i < pestanas.count; i++)
                                        if (rApp._item(i) === esteGuion) { rApp.guardarComo(i); return; }
                                }
                                onGuardado: function(ruta) { rApp.recientes = app.recientes(); rApp.avisar("Guardado"); }
                            }
                        }
                        Component {
                            id: datosComponente
                            RDatos {
                                ident: parent ? parent.ident : ""
                                titulo: parent ? parent.titulo : ""
                                puerto: rApp.puerto
                                onAviso: function(texto) { rApp.avisar(texto); }
                            }
                        }

                        // Sin pestañas: la bienvenida.
                        ColumnLayout {
                            visible: pestanas.count === 0
                            width: Math.min(parent.width - 56, 560)
                            x: Math.round((parent.width - width) / 2)
                            y: Math.max(20, Math.round((parent.height - implicitHeight) / 2) - 16)
                            spacing: 22

                            RowLayout {
                                spacing: 14
                                Image {
                                    source: appIcons.r
                                    Layout.preferredWidth: 40
                                    Layout.preferredHeight: 40
                                    sourceSize.width: 40 * Screen.devicePixelRatio
                                    sourceSize.height: 40 * Screen.devicePixelRatio
                                    smooth: true
                                    mipmap: true
                                }
                                ColumnLayout {
                                    spacing: 3
                                    Layout.fillWidth: true
                                    Text {
                                        text: "Chimera R"
                                        color: theme.ink
                                        font.pixelSize: theme.title
                                        font.family: theme.ui
                                        font.weight: Font.DemiBold
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        text: rApp.info.hay
                                              ? "R " + rApp.info.version + " incluido, con " + rApp.info.paquetesSerie
                                                + " paquetes de serie. Escribe en la consola de abajo o abre un script."
                                              : "Esta instalación de Chimera no trae R. Vuelve a instalar Chimera con el instalador completo (ChimeraSetup)."
                                        color: theme.ink_faint
                                        font.pixelSize: theme.body
                                        font.family: theme.ui
                                        wrapMode: Text.WordWrap
                                    }
                                }
                            }

                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 2
                                RotuloSeccion { text: "EMPEZAR" }
                                AccionBienvenida { Layout.fillWidth: true; iconName: "plus"; texto: "Nuevo script"; atajo: "Ctrl+N"; onClicked: rApp.nuevoScript() }
                                AccionBienvenida { Layout.fillWidth: true; iconName: "file"; texto: "Abrir script…"; atajo: "Ctrl+O"; onClicked: abrirDialogo.open() }
                                AccionBienvenida {
                                    Layout.fillWidth: true
                                    iconName: "folder"
                                    texto: "Carpeta de trabajo…"
                                    detalle: rApp.carpeta ? app.rutaNativa(rApp.carpeta) : ""
                                    onClicked: carpetaDialogo.open()
                                }
                            }

                            ColumnLayout {
                                visible: rApp.recientes.length > 0
                                Layout.fillWidth: true
                                spacing: 2
                                RotuloSeccion { text: "RECIENTES" }
                                Repeater {
                                    model: rApp.recientes.slice(0, 6)
                                    delegate: AccionBienvenida {
                                        required property var modelData
                                        Layout.fillWidth: true
                                        opacity: modelData.existe ? 1 : 0.5
                                        iconName: modelData.tipo === "carpeta" ? "folder" : "code"
                                        texto: modelData.nombre
                                        detalle: app.rutaNativa(modelData.carpeta)
                                        onClicked: modelData.tipo === "carpeta" ? rApp.cambiarCarpeta(modelData.ruta)
                                                                                : rApp.abrirScript(modelData.ruta)
                                    }
                                }
                            }
                        }
                    }
                }

                // La consola.
                ColumnLayout {
                    SplitView.minimumHeight: 120
                    spacing: 0
                    Rectangle {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 30
                        color: theme.surface
                        Rectangle { anchors.top: parent.top; width: parent.width; height: 1; color: theme.border }
                        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }
                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 10
                            anchors.rightMargin: 6
                            spacing: 8
                            Icon { name: "terminal"; size: 12; tint: theme.ink }
                            Text {
                                text: "Consola"
                                color: theme.ink
                                font.pixelSize: theme.small
                                font.family: theme.ui
                                font.weight: Font.DemiBold
                            }
                            Text {
                                Layout.fillWidth: true
                                text: !rApp.rViva ? (rApp._error || "R no está en marcha")
                                      : consola.exited ? "R se cerró · Intro en la consola para empezar otra sesión"
                                      : "R " + rApp.info.version + "  ·  " + app.rutaNativa(rApp.carpeta)
                                elide: Text.ElideMiddle
                                color: theme.ink_faint
                                font.pixelSize: theme.small
                                font.family: theme.ui
                            }
                            // Ocupada: bloque invertido, y el botón para cortarla.
                            Rectangle {
                                visible: rApp.ocupado
                                Layout.preferredWidth: ocupadoTexto.implicitWidth + 16
                                Layout.preferredHeight: 18
                                radius: 3
                                color: theme.accent
                                Text {
                                    id: ocupadoTexto
                                    anchors.centerIn: parent
                                    text: "EJECUTANDO"
                                    color: theme.ink_inverse
                                    font.pixelSize: theme.tiny
                                    font.family: theme.ui
                                    font.weight: Font.Bold
                                    font.letterSpacing: 1
                                }
                            }
                            IconButton {
                                visible: rApp.ocupado
                                iconName: "stop"
                                text: "Detener"
                                tip: "Corta lo que se está ejecutando (Ctrl+C en la consola)"
                                onClicked: rApp.detener()
                            }
                            IconButton { quiet: true; iconName: "trash"; iconSize: 12; tip: "Limpiar la consola  (Ctrl+L)"; onClicked: consola.clear() }
                            IconButton { quiet: true; iconName: "refresh"; iconSize: 12; tip: "Reiniciar R  (Ctrl+Mayús+F10)"; onClicked: rApp.reiniciarR() }
                        }
                    }
                    TerminalPanel {
                        id: consola
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        programLabel: "R"
                        finishedText: "R se cerró · Intro para empezar otra sesión"
                        onLineSent: rApp.ocupado = true
                        onRerunRequested: rApp.iniciarR(rApp.carpeta)
                        onProgramFinished: function(codigo) { rApp.ocupado = false; }
                    }
                }
            }

            // ── la derecha: entorno y paquetes; gráficas y ayuda ────────────
            SplitView {
                SplitView.minimumWidth: 300
                orientation: Qt.Vertical
                handle: Rectangle {
                    implicitHeight: 5
                    color: SplitHandle.pressed || SplitHandle.hovered ? theme.border_strong : theme.border
                }

                ColumnLayout {
                    id: arriba
                    property int pestana: 0
                    SplitView.preferredHeight: rApp.height * 0.4
                    SplitView.minimumHeight: 120
                    spacing: 0
                    Rectangle {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 30
                        color: theme.surface
                        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }
                        Row {
                            anchors.left: parent.left
                            height: parent.height
                            Repeater {
                                model: [{ t: "Entorno", i: "layers" }, { t: "Paquetes", i: "book" }]
                                delegate: FichaPanel {
                                    required property var modelData
                                    required property int index
                                    texto: modelData.t
                                    icono: modelData.i
                                    elegida: arriba.pestana === index
                                    onClicked: arriba.pestana = index
                                }
                            }
                        }
                        Text {
                            anchors.right: parent.right
                            anchors.rightMargin: 10
                            anchors.verticalCenter: parent.verticalCenter
                            visible: arriba.pestana === 0 && rApp.objetos.length > 0
                            text: rApp.objetos.length + (rApp.objetos.length === 1 ? " objeto" : " objetos")
                            color: theme.ink_faint
                            font.pixelSize: theme.tiny
                            font.family: theme.ui
                        }
                    }
                    StackLayout {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        currentIndex: arriba.pestana
                        REntorno {
                            id: entornoPanel
                            objetos: rApp.objetos
                            ocupado: rApp.ocupado
                            onAbrir: function(nombre) { rApp.abrirDatos("global:" + nombre, nombre); }
                            onMostrar: function(nombre) { rApp.enviar(nombre); }
                            onBorrarTodo: confirmar.preguntar("Borrar todos los objetos",
                                                              "Se vacía el entorno de la sesión: rm(list = ls()).",
                                                              "Los scripts no se tocan; lo borrado se recupera volviendo a ejecutarlos.",
                                                              "Borrar", "trash", function() { rApp.enviar("rm(list = ls())"); })
                        }
                        RPaquetes {
                            id: paquetesPanel
                            puerto: rApp.puerto
                            ocupado: rApp.ocupado
                            activa: arriba.pestana === 1
                            onOrden: function(codigo) { rApp.enviar(codigo); }
                        }
                    }
                }

                ColumnLayout {
                    id: abajo
                    property int pestana: 0
                    SplitView.minimumHeight: 120
                    spacing: 0
                    Rectangle {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 30
                        color: theme.surface
                        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }
                        Row {
                            anchors.left: parent.left
                            height: parent.height
                            Repeater {
                                model: [{ t: "Gráficas", i: "histogram" }, { t: "Ayuda", i: "info" }]
                                delegate: FichaPanel {
                                    required property var modelData
                                    required property int index
                                    texto: modelData.t
                                    icono: modelData.i
                                    elegida: abajo.pestana === index
                                    onClicked: abajo.pestana = index
                                }
                            }
                        }
                    }
                    StackLayout {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        currentIndex: abajo.pestana
                        RGraficas {
                            id: graficasPanel
                            puerto: rApp.puerto
                            graficas: rApp.graficas
                            onAviso: function(texto) { rApp.avisar(texto); }
                        }
                        RAyuda {
                            id: ayudaPanel
                            puerto: rApp.puerto
                        }
                    }
                }
            }
        }

        // ── el pie ──────────────────────────────────────────────────────────
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 22
            color: theme.surface
            Rectangle { anchors.top: parent.top; width: parent.width; height: 1; color: theme.border }
            Text {
                anchors.left: parent.left
                anchors.leftMargin: 12
                anchors.verticalCenter: parent.verticalCenter
                text: !rApp.info.hay ? "Sin R" : "R " + rApp.info.version + "  ·  tus paquetes en " + app.rutaNativa(rApp.info.biblioteca)
                elide: Text.ElideMiddle
                width: parent.width * 0.7
                color: theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.ui
            }
            Text {
                anchors.right: parent.right
                anchors.rightMargin: 12
                anchors.verticalCenter: parent.verticalCenter
                text: "Chimera R " + appVersion
                color: theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.ui
            }
        }
    }

    //: Una pestaña de los paneles de la derecha: blanco y negro, la elegida con su raya.
    component FichaPanel: Rectangle {
        id: fp
        property string texto: ""
        property string icono: ""
        property bool elegida: false
        signal clicked()
        width: fpFila.implicitWidth + 24
        height: parent ? parent.height : 30
        color: fp.elegida ? theme.background : fpRaton.containsMouse ? theme.raised : "transparent"
        Rectangle { visible: fp.elegida; width: parent.width; height: 2; color: theme.accent }
        Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: theme.border }
        Row {
            id: fpFila
            anchors.centerIn: parent
            spacing: 6
            Icon { anchors.verticalCenter: parent.verticalCenter; name: fp.icono; size: 12; tint: fp.elegida ? theme.ink : theme.ink_faint }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: fp.texto
                color: fp.elegida ? theme.ink : theme.ink_dim
                font.pixelSize: theme.small
                font.family: theme.ui
            }
        }
        MouseArea { id: fpRaton; anchors.fill: parent; hoverEnabled: true; onClicked: fp.clicked() }
    }

    // El aviso de abajo a la derecha.
    Rectangle {
        z: 50000
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.rightMargin: 16
        anchors.bottomMargin: 34
        width: Math.min(avisoTexto.implicitWidth + 28, rApp.width - 60)
        height: 30
        radius: theme.radius
        color: theme.overlay
        border.width: 1
        border.color: theme.border_strong
        opacity: rApp._avisoVisible ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: theme.normal } }
        Text {
            id: avisoTexto
            anchors.fill: parent
            anchors.leftMargin: 14
            anchors.rightMargin: 14
            verticalAlignment: Text.AlignVCenter
            text: rApp._aviso
            elide: Text.ElideMiddle
            color: theme.ink
            font.pixelSize: theme.small
            font.family: theme.ui
        }
    }
}
