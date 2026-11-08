// LauncherApp.qml — Chimera.exe: el menú de lo que ofrece el programa.
//
// Al estilo de un cliente de juegos: a la izquierda las apps (ANÁLISIS y
// CODE), en medio la portada de la elegida con su botón ABRIR, debajo lo
// último que se abrió en ella. Arriba, la biblioteca de proyectos, las
// novedades (actualizaciones) y los ajustes. Cada app es otro proceso: aquí
// sólo se arrancan por `app.open()` y se vigila si siguen vivas.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import QtQuick.Window
import QtMultimedia
import "components"

ApplicationWindow {
    id: win

    // Centrado en el área útil (sin la barra de tareas) de la pantalla donde
    // está el ratón. `Screen.desktopAvailable*` suma todos los monitores y,
    // sin x/y, Windows lo dejaba arriba a la izquierda.
    readonly property var _area: pantallas.areaDelRaton()
    // Es un panel, no un espacio de trabajo: tamaño contenido.
    width: Math.min(1040, _area.width - 40)
    height: Math.min(640, _area.height - 40)
    x: _area.x + Math.round((_area.width - width) / 2)
    y: _area.y + Math.round((_area.height - height) / 2)
    minimumWidth: 900
    minimumHeight: 560
    visible: true
    flags: Qt.Window | Qt.FramelessWindowHint | Qt.WindowMinimizeButtonHint
    color: "#0A0907"
    title: "Chimera"

    readonly property string display: "Bahnschrift"
    property string page: "home"
    //: La pestaña de app del inicio; una guardada que ya no existe vuelve a la primera.
    property string selectedApp: app.apps.indexOf(app.pref("selectedApp")) >= 0 ? app.pref("selectedApp") : app.apps[0]
    onSelectedAppChanged: {
        app.setPref("selectedApp", win.selectedApp);
        heroFade.restart();
    }

    readonly property var apps: ({
        analysis: {
            id: "analysis", name: "ANÁLISIS", tagline: "El mapa de tu código",
            description: "Indexa un proyecto y dibuja sus dependencias: capas, ciclos, "
                         + "el impacto de un cambio y el riesgo de cada archivo, en un "
                         + "grafo que se recorre a golpe de clic.",
            features: ["Grafo de dependencias", "Ciclos e impacto", "Informes copiables"],
            accent: "#C9A45C", deep: "#261D0E", icon: appIcons.analysis,
            secondary: "Añadir proyecto…",
            continuar: "TUS PROYECTOS",
            vacio: "Aún no hay proyectos. Pulsa «Añadir proyecto…» para indexar el primero."
        },
        code: {
            id: "code", name: "CODE", tagline: "Edita con contexto",
            description: "El editor que conoce tu proyecto: git en el margen, ir a definición, "
                         + "reemplazar en todos los archivos y una terminal a mano. "
                         + "Ejecuta tu Python y, si falla, te explica por qué.",
            features: ["Ejecutar y depurar Python", "Git y reemplazar en el proyecto", "Terminal con autocompletado"],
            accent: "#D4703F", deep: "#2B130A", icon: appIcons.code,
            secondary: "Abrir carpeta…",
            continuar: "CONTINUAR EN CODE",
            vacio: "Aún no has abierto nada en CODE. Pulsa ABRIR o «Abrir carpeta…»."
        },
        // Sin color propio: el pergamino de su sello (la marca es blanco y negro).
        db: {
            id: "db", name: "DB", tagline: "Tus bases de datos, por dentro",
            description: "Abre bases SQLite o conéctate a PostgreSQL y MySQL, o trae las de XAMPP a su "
                         + "propio servidor sin abrir XAMPP: recorre sus tablas, edita sus datos viendo el SQL "
                         + "antes de guardar y consúltalas con un editor que completa nombres.",
            features: ["SQLite, PostgreSQL y MySQL", "Servidor propio: XAMPP sin XAMPP", "Edición revisada antes de guardar"],
            accent: "#E2DED6", deep: "#1C1A17", icon: appIcons.db,
            secondary: "Abrir base de datos…",
            continuar: "BASES RECIENTES",
            vacio: "Aún no has abierto ninguna base. Pulsa «Abrir base de datos…»."
        },
        // Pergamino como DB. R va dentro de Chimera: no hay nada más que instalar.
        r: {
            id: "r", name: "R", tagline: "Tus datos, con R",
            description: "R ya viene dentro: sin instalar nada ni configurar controladores. Escribe tus "
                         + "scripts y ejecútalos por partes, mira tus tablas y variables, y tus gráficas "
                         + "y la ayuda aparecen al lado.",
            features: ["R incluido, sin instalar nada", "Tablas, variables y gráficas a la vista", "Paquetes con un clic"],
            accent: "#DDD6C8", deep: "#1B1915", icon: appIcons.r,
            secondary: "Abrir script…",
            continuar: "CONTINUAR EN R",
            vacio: "Aún no has abierto nada en R. Pulsa ABRIR o «Abrir script…»."
        },
        // Pergamino también: la terminal de CODE en su propia ventana, «ch-t».
        terminal: {
            id: "terminal", name: "TERMINAL", tagline: "Tu terminal, con memoria",
            description: "La terminal de CODE en su propia ventana: varias pestañas y shells, "
                         + "completa rutas y comandos mientras escribes y recuerda las carpetas "
                         + "y los comandos que usas para volver a ellos con un clic.",
            features: ["Carpetas y comandos recientes", "Completa rutas al escribir", "Abre en CODE, ANÁLISIS y R"],
            accent: "#D8D2C6", deep: "#1A1814", icon: appIcons.terminal,
            secondary: "Abrir carpeta…",
            continuar: "CARPETAS RECIENTES",
            vacio: "Aún no has usado la terminal. Pulsa ABRIR o «Abrir carpeta…»."
        }
    })
    readonly property var current: win.apps[win.selectedApp]
    readonly property color accentColor: win.current.accent
    readonly property bool currentRunning: !!app.running[win.selectedApp]
    readonly property bool currentLaunching: !!app.launching[win.selectedApp]

    property var projectList: app.projects()
    property var recentList: app.recentCode()
    property var recentDbList: app.recentDb()
    property var recentRList: app.recentR()
    property var recentTerminalList: app.recentTerminal()
    function refreshLibrary() {
        win.projectList = app.projects();
        win.recentList = app.recentCode();
        win.recentDbList = app.recentDb();
        win.recentRList = app.recentR();
        win.recentTerminalList = app.recentTerminal();
    }

    //: El botón de al lado de ABRIR: cada app el suyo.
    function accionSecundaria(rol) {
        if (rol === "code") folderDialog.open();
        else if (rol === "db") baseDialog.open();
        else if (rol === "r") scriptDialog.open();
        else if (rol === "terminal") terminalDialog.open();
        else proyectoDialog.open();
    }
    //: «Añadir proyecto…» lo indexa el launcher (`app.addProject`), sin abrir ANÁLISIS.
    readonly property bool indexando: app.indexando !== ""

    //: Las tarjetas de «Continuar» de cada app.
    function tarjetasDe(rol) {
        if (rol === "code") return win.recentList;
        if (rol === "db") return win.recentDbList;
        if (rol === "r") return win.recentRList;
        if (rol === "terminal") return win.recentTerminalList;
        return win.projectList;
    }
    onActiveChanged: { if (active) { refreshLibrary(); despertar(); } else presente = false; }

    // Alguien mirando: ventana activa y ratón movido hace menos de un minuto.
    // Sin nadie, la portada se pausa: el vídeo en bucle gastaba ~20 % de un núcleo en reposo.
    property bool presente: true
    function despertar() { presente = active; if (active) ausencia.restart(); }
    Timer { id: ausencia; interval: 60000; running: true; onTriggered: win.presente = false }

    //: El proyecto que se está mirando por dentro (página «project»).
    property string proyectoSel: ""
    readonly property var proyectoInfo: {
        for (var i = 0; i < win.projectList.length; i++)
            if (win.projectList[i].name === win.proyectoSel) return win.projectList[i];
        return null;
    }
    function abrirProyecto(nombre, carpeta) {
        win.refreshLibrary();
        win.proyectoSel = nombre;
        paginaProyecto.irA(carpeta || "");
        win.page = "project";
    }

    //: Al portapapeles como la escribe Windows (con «\»), y dicha en el aviso.
    function copiarRuta(ruta, etiqueta) {
        var nativa = app.rutaNativa(ruta);
        app.copyText(nativa);
        win.notify((etiqueta || "Ruta copiada") + ": " + nativa);
    }

    //: Renombrar un proyecto: en la biblioteca y, marcado de entrada, también su
    //: carpeta en disco (lo que se ve en el Explorador y en Propiedades).
    function pedirRenombrarProyecto(info) {
        if (!info) return;
        var viejo = info.name;
        var carpeta = info.exists ? info.root.replace(/[\\/]+$/, "").split(/[\\/]/).pop() : "";
        nombreDialog.pedir("Renombrar el proyecto", viejo, function(nuevo, conCarpeta) {
            var r = app.renameProject(viejo, nuevo, conCarpeta);
            if (!r.ok) { win.notify(r.error); return; }
            if (win.proyectoSel === viejo) win.proyectoSel = r.name;
            win.refreshLibrary();
            if (win.page === "project") paginaProyecto.recargar();
            win.notify((r.carpeta ? "«" + viejo + "» → «" + r.name + "», también en disco: " + r.root
                                  : "«" + viejo + "» ahora se llama «" + r.name + "».")
                       + (r.aviso ? "  " + r.aviso : ""));
        }, carpeta);
    }
    function pedirReubicar(nombre) {
        reubicarDialog.nombre = nombre;
        reubicarDialog.open();
    }

    // ── abrir ───────────────────────────────────────────────────────────────
    //: Qué apps arrancó ESTE launcher y aún no han dicho «lista».
    property var _awaiting: ({})

    function openApp(role, message) {
        var wasRunning = !!app.running[role];
        if (!app.open(role, message || { cmd: "focus" })) return;
        if (!wasRunning) {
            var next = Object.assign({}, win._awaiting);
            next[role] = true;
            win._awaiting = next;
        }
    }

    //: Un archivo pedido desde la biblioteca: al verse su ventana, el launcher
    //: se minimiza (Ajustes → «Minimizar al abrir un archivo»).
    property bool _minimizarAlListo: false
    Timer { id: minimizarCaduca; interval: 20000; onTriggered: win._minimizarAlListo = false }
    function abrirArchivo(ruta) {
        win._minimizarAlListo = app.pref("minimizarAlAbrirArchivo") === "true";
        minimizarCaduca.restart();
        win.openApp("code", { cmd: "soloArchivo", path: ruta });
    }

    function _onReady(role) {
        var awaited = !!win._awaiting[role];
        app.markReady(role);
        if (role === "code" && win._minimizarAlListo) {
            win._minimizarAlListo = false;
            win.showMinimized();
        }
        if (!awaited) return;
        var next = Object.assign({}, win._awaiting);
        delete next[role];
        win._awaiting = next;
        var after = app.pref("afterOpen");
        if (after === "close") Qt.quit();
        else if (after === "minimize") win.showMinimized();
    }

    function _present() {
        if (win.visibility === Window.Minimized || !win.visible) win.showNormal();
        if (Qt.platform.pluginName !== "offscreen") win.raise();     // sin pantalla no existe «al frente»
        win.requestActivate();
    }

    function notify(message) {
        toast.text = message;
        toast.shown = true;
        toastTimer.restart();
    }

    Connections {
        target: ipc
        function onMessageReceived(m) {
            if (m.cmd === "ready") win._onReady(m.role);
            else if (m.cmd === "abrirProyecto") { win.abrirProyecto(m.name); win._present(); }
            else if (m.cmd === "abrirRuta") {
                var hallado = app.projectForPath(m.path);
                if (hallado.name) win.abrirProyecto(hallado.name, hallado.carpeta);
                else win.notify("Esa carpeta no es de ningún proyecto de la biblioteca: añádelo con «Añadir proyecto…».");
                win._present();
            }
            else if (m.cmd === "focus") { win._present(); if (m.aviso) win.notify(m.aviso); }
            else if (m.cmd === "quit") Qt.quit();
        }
    }
    Connections {
        target: app
        function onNotice(message) { win.notify(message); }
    }

    // ── actualizaciones ─────────────────────────────────────────────────────
    readonly property bool updateBusy: updater.state === "checking" || updater.state === "downloading"
    function esAnterior(version) {
        var a = String(version).split("."), b = String(appVersion).split(".");
        for (var i = 0; i < 3; i++) {
            var x = parseInt(a[i] || "0"), y = parseInt(b[i] || "0");
            if (x !== y) return x < y;
        }
        return false;
    }
    function checkUpdates(userAsked) {
        if (userAsked) win._userAskedUpdate = true;
        updater.check(app.pref("backgroundDownload") === "true");
    }
    property bool _userAskedUpdate: false
    //: Al elegir una versión del historial: instalar en cuanto esté bajada.
    property bool _instalarAlBajar: false
    Connections {
        target: updater
        function onChanged() {
            if (win._instalarAlBajar && updater.state === "ready") {
                win._instalarAlBajar = false;
                win.startInstall();
            } else if (win._instalarAlBajar && updater.state === "error") {
                win._instalarAlBajar = false;
                win.notify(updater.error);
            }
            if (!win._userAskedUpdate) return;
            if (updater.state === "uptodate") { win.notify("Estás al día: Chimera " + appVersion); win._userAskedUpdate = false; }
            else if (updater.state === "error") { win.notify(updater.error); win._userAskedUpdate = false; }
        }
    }
    Timer {
        // Cada seis horas mientras el launcher siga abierto.
        interval: 6 * 3600 * 1000
        repeat: true
        running: app.pref("autoUpdate") === "true"
        onTriggered: win.checkUpdates(false)
    }
    Component.onCompleted: {
        updater.setIgnoredVersion(app.pref("ignoredVersion"));
        Qt.callLater(win._revisarActualizacion);
        if (app.pref("autoUpdate") === "true") Qt.callLater(function() { win.checkUpdates(false); });
    }
    onPageChanged: if (page === "news") updater.loadHistory()

    // Volver a una versión anterior (o saltar a una concreta). La más nueva
    // que se deja atrás queda omitida: no se baja ni se ofrece sola.
    function pedirVersion(version, esNueva) {
        versionDialog.version = version;
        versionDialog.esNueva = esNueva;
        versionDialog.open();
    }
    function _instalarVersion(version, esNueva) {
        var historial = updater.history;
        if (!esNueva && historial.length > 0 && historial[0].version !== version)
            win._omitir(historial[0].version);
        else if (esNueva)
            win._omitir("");
        win._instalarAlBajar = true;
        if (!updater.downloadVersion(version)) {
            win._instalarAlBajar = false;
            win.notify("No se pudo preparar Chimera " + version + ".");
        }
    }
    function _omitir(version) {
        app.setPref("ignoredVersion", version);
        updater.setIgnoredVersion(version);
    }
    function actualizarIgualmente() {
        win._omitir("");
        win.checkUpdates(true);
    }

    //: Al arrancar: ¿llegó la actualización pedida la vez anterior? Si no, se dice y se puede reintentar.
    function _revisarActualizacion() {
        var r = updater.resultadoPrevio();
        if (r.estado === "ok") {
            updater.reconocerResultado();
            win.notify("Chimera se actualizó a la " + r.a + ".");
        } else if (r.estado === "fallo") {
            fallaDialog.destino = r.a;
            fallaDialog.open();
        }
        updater.limpiarDescargas();
    }
    //: El instalador ya va: un segundo clic lanzaba otro encima (17/10, dos a la vez).
    property bool _instalando: false
    function startInstall() {
        if (updater.state !== "ready" || installWait.running || win._instalando) return;
        app.pausarReservas(true);
        if (app.anyAppRunning()) installDialog.open();
        else win._esperarYInstalar();
    }
    function _esperarYInstalar() {
        installWait.ticks = 0;
        installWait.start();
    }
    function _runInstaller() {
        win._instalando = true;
        if (updater.install()) Qt.quit();
        else { win._instalando = false; app.pausarReservas(false); win.notify("No se pudo lanzar el instalador."); }
    }
    Timer {
        id: installWait
        interval: 700
        repeat: true
        property int ticks: 0
        onTriggered: {
            ticks++;
            app.soltarReservas();
            if (!app.anyProcessRunning()) { stop(); win._runInstaller(); }
            else if (ticks > 120) {
                stop();
                app.pausarReservas(false);
                win.notify("Guarda y cierra las apps abiertas para actualizar.");
            }
        }
    }

    // ── piezas ──────────────────────────────────────────────────────────────
    component NavTab: Item {
        id: tab
        property string label: ""
        property bool active: false
        signal clicked()
        implicitWidth: tabText.implicitWidth + 28
        implicitHeight: 52
        Text {
            id: tabText
            anchors.centerIn: parent
            text: tab.label
            color: tab.active ? "#FFFFFF" : (tabMouse.containsMouse ? "#E2DACB" : "#9A9080")
            font.family: win.display
            font.pixelSize: 14
            font.weight: Font.DemiBold
            font.letterSpacing: 1.6
            Behavior on color { ColorAnimation { duration: 120 } }
        }
        Rectangle {
            anchors.bottom: parent.bottom
            anchors.horizontalCenter: parent.horizontalCenter
            width: tab.active ? tabText.implicitWidth : 0
            height: 2
            color: win.current.accent
            Behavior on width { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
        }
        MouseArea {
            id: tabMouse
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: tab.clicked()
        }
    }

    component ActionButton: Rectangle {
        id: button
        property string label: ""
        property color tone: win.current.accent
        property bool primary: false
        property bool busy: false
        //: El de las filas de la biblioteca: más bajo y con letra menor.
        property bool compact: false
        signal clicked()
        implicitWidth: Math.max(buttonText.implicitWidth + (compact ? 24 : 40), primary ? 190 : 0)
        implicitHeight: primary ? 46 : compact ? 28 : 38
        radius: primary ? 6 : 5
        opacity: enabled ? 1 : 0.45
        color: primary ? (buttonMouse.pressed ? Qt.darker(tone, 1.25) : buttonMouse.containsMouse ? Qt.lighter(tone, 1.12) : tone)
                       : (buttonMouse.containsMouse ? "#231E18" : "#191510")
        border.width: primary ? 0 : 1
        border.color: buttonMouse.containsMouse ? "#443A2D" : "#2F281F"
        scale: buttonMouse.pressed ? 0.98 : 1
        Behavior on color { ColorAnimation { duration: 120 } }
        Behavior on scale { NumberAnimation { duration: 90 } }
        Text {
            id: buttonText
            anchors.centerIn: parent
            text: button.label
            color: button.primary ? "#0A0A0C" : "#EDE6D8"
            font.family: win.display
            font.pixelSize: button.primary ? 16 : button.compact ? 11 : 13
            font.weight: button.primary ? Font.Bold : Font.DemiBold
            font.letterSpacing: button.primary ? 2.6 : 0.6
        }
        MouseArea {
            id: buttonMouse
            anchors.fill: parent
            hoverEnabled: true
            enabled: button.enabled && !button.busy
            cursorShape: Qt.PointingHandCursor
            onClicked: button.clicked()
        }
    }

    component ToggleRow: Rectangle {
        id: toggle
        property string label: ""
        property string detail: ""
        property bool checked: false
        signal toggled()
        Layout.fillWidth: true
        implicitHeight: 64
        radius: 8
        color: "#14110E"
        border.width: 1
        border.color: "#221E18"
        Column {
            anchors.left: parent.left
            anchors.leftMargin: 18
            anchors.right: knob.left
            anchors.rightMargin: 18
            anchors.verticalCenter: parent.verticalCenter
            spacing: 3
            Text { text: toggle.label; color: "#F3EDE2"; font.family: theme.ui; font.pixelSize: 13; font.weight: Font.DemiBold }
            Text { text: toggle.detail; color: "#9A9080"; font.family: theme.ui; font.pixelSize: 12; width: parent.width; elide: Text.ElideRight }
        }
        Rectangle {
            id: knob
            anchors.right: parent.right
            anchors.rightMargin: 18
            anchors.verticalCenter: parent.verticalCenter
            width: 40; height: 22; radius: 11
            color: toggle.checked ? win.current.accent : "#2F281F"
            Behavior on color { ColorAnimation { duration: 140 } }
            Rectangle {
                width: 16; height: 16; radius: 8
                y: 3
                x: toggle.checked ? 21 : 3
                color: toggle.checked ? "#0A0A0C" : "#A59B89"
                Behavior on x { NumberAnimation { duration: 140; easing.type: Easing.OutCubic } }
            }
        }
        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: toggle.toggled() }
    }

    component BarButton: Rectangle {
        id: barButton
        property string icon: ""
        property bool danger: false
        signal clicked()
        Layout.preferredWidth: 46
        Layout.fillHeight: true
        color: barMouse.containsMouse ? (danger ? "#C42B1C" : "#211C16") : "transparent"
        Icon {
            anchors.centerIn: parent
            name: barButton.icon
            size: 14
            tint: barMouse.containsMouse ? "#FFFFFF" : "#ADA391"
        }
        MouseArea { id: barMouse; anchors.fill: parent; hoverEnabled: true; onClicked: barButton.clicked() }
    }

    //: Las flechas del paginador de la biblioteca.
    component PageArrow: Rectangle {
        id: flecha
        property string label: ""
        signal clicked()
        implicitWidth: 28
        implicitHeight: 24
        radius: 5
        opacity: enabled ? 1 : 0.35
        color: flechaMouse.containsMouse && enabled ? "#231E18" : "#191510"
        border.width: 1
        border.color: "#2F281F"
        Text {
            anchors.centerIn: parent
            text: flecha.label
            color: "#EDE6D8"
            font.family: win.display
            font.pixelSize: 15
        }
        MouseArea {
            id: flechaMouse
            anchors.fill: parent
            hoverEnabled: true
            enabled: flecha.enabled
            cursorShape: Qt.PointingHandCursor
            onClicked: flecha.clicked()
        }
    }

    component SectionTitle: Text {
        color: "#F6F1E7"
        font.family: win.display
        font.pixelSize: 13
        font.weight: Font.Bold
        font.letterSpacing: 2
    }

    // ── marco ───────────────────────────────────────────────────────────────
    Rectangle {
        anchors.fill: parent
        color: "transparent"
        border.width: 1
        border.color: "#29231C"
        z: 100
        // Encima de todo y pasivo: ve el ratón en cualquier sitio sin quitárselo a nadie.
        HoverHandler { onPointChanged: win.despertar() }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 1
        spacing: 0

        // ── barra superior ──────────────────────────────────────────────────
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 52
            color: "#0E0C0A"

            MouseArea {
                anchors.fill: parent
                onPressed: win.startSystemMove()
            }

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 18
                spacing: 0

                Image {
                    source: brandImage
                    sourceSize.width: 64
                    sourceSize.height: 64
                    Layout.preferredWidth: 30
                    Layout.preferredHeight: 30
                    smooth: true
                    mipmap: true
                }
                Text {
                    Layout.leftMargin: 10
                    Layout.rightMargin: 26
                    text: "CHIMERA"
                    color: "#FFFFFF"
                    font.family: win.display
                    font.pixelSize: 17
                    font.weight: Font.Bold
                    font.letterSpacing: 3
                }
                Rectangle { Layout.preferredWidth: 1; Layout.preferredHeight: 20; color: "#2B251D"; Layout.rightMargin: 8 }

                NavTab { label: "INICIO"; active: win.page === "home"; onClicked: win.page = "home" }
                NavTab { label: "BIBLIOTECA"; active: win.page === "library" || win.page === "project"; onClicked: { win.refreshLibrary(); win.page = "library"; } }
                NavTab { label: "NOVEDADES"; active: win.page === "news"; onClicked: win.page = "news" }

                Item { Layout.fillWidth: true }

                // La pastilla de la actualización: sólo cuando hay algo que hacer.
                Rectangle {
                    id: updatePill
                    visible: updater.state === "available" || updater.state === "downloading" || updater.state === "ready"
                    Layout.rightMargin: 10
                    Layout.preferredHeight: 30
                    Layout.preferredWidth: pillText.implicitWidth + 34
                    radius: 15
                    color: updater.state === "ready" ? "#2FBF71" : "#1E1A15"
                    border.width: updater.state === "ready" ? 0 : 1
                    border.color: "#3A3126"
                    clip: true
                    Rectangle {
                        visible: updater.state === "downloading"
                        width: parent.width * updater.progress
                        height: parent.height
                        color: "#2A3F33"
                    }
                    Text {
                        id: pillText
                        anchors.centerIn: parent
                        text: updater.state === "ready" ? (win.esAnterior(updater.targetVersion) ? "VOLVER A " : "ACTUALIZAR A ")
                                                            + updater.targetVersion
                            : updater.state === "downloading" ? "DESCARGANDO " + Math.round(updater.progress * 100) + " %"
                            : "NUEVA VERSIÓN " + updater.latestVersion
                        color: updater.state === "ready" ? "#04140B" : "#EDE6D8"
                        font.family: win.display
                        font.pixelSize: 12
                        font.weight: Font.Bold
                        font.letterSpacing: 1
                    }
                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: updater.state === "ready" ? win.startInstall() : (win.page = "news")
                    }
                }

                BarButton { icon: "settings"; onClicked: win.page = "settings" }
                Rectangle { Layout.preferredWidth: 1; Layout.preferredHeight: 20; color: "#2B251D"; Layout.leftMargin: 4; Layout.rightMargin: 4 }
                BarButton { icon: "win-minimize"; onClicked: win.showMinimized() }
                BarButton { icon: "close"; danger: true; onClicked: win.close() }
            }
            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: "#1E1A15" }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            // ── carril de apps ──────────────────────────────────────────────
            Rectangle {
                Layout.preferredWidth: 210
                Layout.fillHeight: true
                color: "#0E0C0A"

                ColumnLayout {
                    anchors.fill: parent
                    anchors.topMargin: 22
                    anchors.bottomMargin: 16
                    spacing: 8

                    Text {
                        Layout.leftMargin: 20
                        Layout.bottomMargin: 6
                        text: "TUS APPS"
                        color: "#7C7264"
                        font.family: win.display
                        font.pixelSize: 11
                        font.weight: Font.Bold
                        font.letterSpacing: 2
                    }

                    Repeater {
                        model: app.apps
                        delegate: Rectangle {
                            id: tile
                            required property string modelData
                            readonly property var info: win.apps[modelData]
                            readonly property bool selected: win.selectedApp === modelData && win.page === "home"
                            readonly property bool running: !!app.running[modelData]
                            readonly property bool launching: !!app.launching[modelData]
                            Layout.fillWidth: true
                            Layout.leftMargin: 10
                            Layout.rightMargin: 10
                            Layout.preferredHeight: 62
                            radius: 8
                            color: tile.selected ? "#1D1813" : (tileMouse.containsMouse ? "#16130F" : "transparent")
                            Behavior on color { ColorAnimation { duration: 120 } }

                            Rectangle {
                                visible: tile.selected
                                width: 3; height: 34; radius: 2
                                anchors.left: parent.left
                                anchors.verticalCenter: parent.verticalCenter
                                color: tile.info.accent
                            }
                            Image {
                                id: tileIcon
                                source: tile.info.icon
                                sourceSize.width: 96
                                sourceSize.height: 96
                                width: 38; height: 38
                                anchors.left: parent.left
                                anchors.leftMargin: 14
                                anchors.verticalCenter: parent.verticalCenter
                                smooth: true
                                mipmap: true
                            }
                            Column {
                                anchors.left: tileIcon.right
                                anchors.leftMargin: 12
                                anchors.right: parent.right
                                anchors.rightMargin: 8
                                anchors.verticalCenter: parent.verticalCenter
                                spacing: 4
                                Text {
                                    width: parent.width
                                    elide: Text.ElideRight
                                    text: tile.info.name
                                    color: "#FFFFFF"
                                    font.family: win.display
                                    font.pixelSize: 15
                                    font.weight: Font.Bold
                                    font.letterSpacing: 1.5
                                }
                                Row {
                                    width: parent.width
                                    spacing: 6
                                    Rectangle {
                                        id: tileDot
                                        width: 7; height: 7; radius: 4
                                        anchors.verticalCenter: parent.verticalCenter
                                        color: tile.running ? "#2FBF71" : tile.launching ? tile.info.accent : "#3F3528"
                                    }
                                    Text {
                                        width: parent.width - tileDot.width - parent.spacing
                                        elide: Text.ElideRight
                                        text: tile.running ? "En ejecución" : tile.launching ? "Abriendo…" : "Listo para abrir"
                                        color: "#9A9080"
                                        font.family: theme.ui
                                        font.pixelSize: 11
                                    }
                                }
                            }
                            MouseArea {
                                id: tileMouse
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: { win.selectedApp = tile.modelData; win.page = "home"; }
                                onDoubleClicked: win.openApp(tile.modelData)
                            }
                        }
                    }

                    Item { Layout.fillHeight: true }

                    // Versión y estado de la actualización, al pie del carril.
                    Rectangle {
                        Layout.fillWidth: true
                        Layout.leftMargin: 10
                        Layout.rightMargin: 10
                        Layout.preferredHeight: 54
                        radius: 8
                        color: footMouse.containsMouse ? "#16130F" : "transparent"
                        Column {
                            anchors.left: parent.left
                            anchors.leftMargin: 12
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: 3
                            Text {
                                text: "Chimera " + appVersion
                                color: "#D4CBBA"
                                font.family: theme.ui
                                font.pixelSize: 12
                                font.weight: Font.DemiBold
                            }
                            Text {
                                text: updater.state === "checking" ? "Buscando actualizaciones…"
                                    : updater.state === "uptodate" ? "Al día"
                                    : updater.state === "available" ? "Versión " + updater.latestVersion + " disponible"
                                    : updater.state === "downloading" ? "Descargando " + updater.targetVersion + "…"
                                    : updater.state === "ignored" ? "Versión " + updater.latestVersion + " omitida"
                                    : updater.state === "ready" ? "Lista para instalar"
                                    : updater.state === "error" ? "Sin conexión con GitHub"
                                    : "Actualizaciones"
                                color: updater.state === "ready" ? "#2FBF71" : "#7C7264"
                                font.family: theme.ui
                                font.pixelSize: 11
                            }
                        }
                        MouseArea { id: footMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: win.page = "news" }
                    }
                }
                Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: "#1E1A15" }
            }

            // ── páginas ─────────────────────────────────────────────────────
            StackLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                currentIndex: ["home", "library", "news", "settings", "project"].indexOf(win.page)

                // ═══ INICIO ═══════════════════════════════════════════════
                Flickable {
                    clip: true
                    contentHeight: homeColumn.implicitHeight + 48
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ThinScrollBar { visible: size < 1.0 }

                    ColumnLayout {
                        id: homeColumn
                        x: 28
                        y: 24
                        width: parent.width - 56
                        spacing: 18

                        // La portada.
                        Rectangle {
                            id: hero
                            Layout.fillWidth: true
                            Layout.preferredHeight: Math.max(280, Math.min(360, win.height - 290))
                            radius: 12
                            clip: true
                            color: "#110F0C"

                            Rectangle {
                                anchors.fill: parent
                                gradient: Gradient {
                                    orientation: Gradient.Horizontal
                                    GradientStop { position: 0.0; color: "#0B0A08" }
                                    GradientStop { position: 1.0; color: win.current.deep }
                                }
                            }
                            Canvas {
                                id: glow
                                anchors.fill: parent
                                property color tone: win.current.accent
                                onToneChanged: requestPaint()
                                onWidthChanged: requestPaint()
                                onPaint: {
                                    var ctx = getContext("2d");
                                    ctx.reset();
                                    var cx = width * 0.74, cy = height * 0.45, r = height * 0.85;
                                    var g = ctx.createRadialGradient(cx, cy, 0, cx, cy, r);
                                    g.addColorStop(0, Qt.rgba(tone.r, tone.g, tone.b, 0.38));
                                    g.addColorStop(0.45, Qt.rgba(tone.r, tone.g, tone.b, 0.10));
                                    g.addColorStop(1, Qt.rgba(tone.r, tone.g, tone.b, 0));
                                    ctx.fillStyle = g;
                                    ctx.fillRect(0, 0, width, height);
                                }
                            }
                            // ANÁLISIS, DB y R: cada una su grabado, quieto. Nacen las
                            // tres a la vez (decodificadas en otro hilo) y cambiar de app
                            // es sólo un fundido: ni carga ni parpadeo.
                            Repeater {
                                model: ["analysis", "db", "r", "terminal"]
                                delegate: Image {
                                    required property string modelData
                                    readonly property bool elegida: win.selectedApp === modelData
                                    source: heroCovers[modelData] || ""
                                    asynchronous: true
                                    cache: true
                                    smooth: true
                                    mipmap: true
                                    sourceSize.height: 704
                                    height: hero.height * 1.08
                                    width: implicitHeight > 0 ? height * implicitWidth / implicitHeight : 0
                                    x: hero.width - width + hero.width * 0.02
                                    y: (hero.height - height) / 2
                                    opacity: elegida && status === Image.Ready ? 1 : 0
                                    visible: opacity > 0
                                    Behavior on opacity { NumberAnimation { duration: 260 } }
                                }
                            }
                            // CODE: el grabado de Belerofonte y la Quimera en un bucle
                            // de 8 s con alfa (color a la izquierda, alfa a la derecha,
                            // ver shaders/alpha_video.frag). Sólo corre con CODE a la
                            // vista; hasta el primer fotograma, la lámina fija.
                            Item {
                                id: portadaCode
                                anchors.fill: parent
                                opacity: win.selectedApp === "code" ? 1 : 0
                                visible: opacity > 0
                                Behavior on opacity { NumberAnimation { duration: 260 } }
                            Video {
                                id: portada
                                readonly property bool wanted: String(heroVideo).length > 0
                                    && win.selectedApp === "code"
                                    && win.page === "home" && win.visible && win.presente
                                    && win.visibility !== Window.Minimized
                                property bool shown: false
                                height: hero.height * 1.08
                                width: height * 640 / 704
                                x: hero.width - width - hero.width * 0.035
                                y: (hero.height - height) / 2
                                source: heroVideo
                                muted: true
                                loops: MediaPlayer.Infinite
                                fillMode: VideoOutput.Stretch
                                opacity: shown ? 1 : 0
                                Behavior on opacity { NumberAnimation { duration: 450 } }
                                // La capa al doble de ancho: cada mitad conserva su resolución.
                                layer.enabled: wanted || (shown && portadaCode.visible)
                                layer.textureSize: Qt.size(width * 2 * Screen.devicePixelRatio,
                                                           height * Screen.devicePixelRatio)
                                layer.smooth: true
                                layer.effect: ShaderEffect {
                                    fragmentShader: "shaders/alpha_video.frag.qsb"
                                }
                                onPositionChanged: if (position > 0 && !shown) shown = true
                                onErrorOccurred: shown = false
                                onWantedChanged: wanted ? play() : pause()
                                Component.onCompleted: if (wanted) play()
                            }
                            Image {
                                id: art
                                visible: opacity > 0
                                source: heroImage
                                asynchronous: true
                                x: portada.x
                                y: portada.y
                                width: portada.width
                                height: portada.height
                                sourceSize.width: 640
                                sourceSize.height: 704
                                smooth: true
                                mipmap: true
                                // Cede el sitio al vídeo en el mismo fundido.
                                opacity: 1 - portada.opacity
                            }
                            }
                            // Oscurece la izquierda para que el texto se lea.
                            Rectangle {
                                anchors.fill: parent
                                gradient: Gradient {
                                    orientation: Gradient.Horizontal
                                    GradientStop { position: 0.0; color: "#F20B0A08" }
                                    GradientStop { position: 0.42; color: "#B30B0A08" }
                                    GradientStop { position: 0.7; color: "#000B0A08" }
                                }
                            }
                            Rectangle {
                                anchors.fill: parent
                                gradient: Gradient {
                                    GradientStop { position: 0.55; color: "#000B0A08" }
                                    GradientStop { position: 1.0; color: "#CC0B0A08" }
                                }
                            }

                            ColumnLayout {
                                id: heroText
                                anchors.left: parent.left
                                anchors.leftMargin: 30
                                anchors.bottom: parent.bottom
                                anchors.bottomMargin: 24
                                width: Math.min(480, hero.width * 0.6)
                                spacing: 0

                                NumberAnimation on opacity { id: heroFade; from: 0.25; to: 1; duration: 320; running: false }

                                RowLayout {
                                    spacing: 16
                                    Image {
                                        source: win.current.icon
                                        sourceSize.width: 128
                                        sourceSize.height: 128
                                        Layout.preferredWidth: 40
                                        Layout.preferredHeight: 40
                                        smooth: true
                                        mipmap: true
                                    }
                                    ColumnLayout {
                                        spacing: 0
                                        Text {
                                            text: "CHIMERA"
                                            color: win.current.accent
                                            font.family: win.display
                                            font.pixelSize: 12
                                            font.weight: Font.Bold
                                            font.letterSpacing: 3
                                        }
                                        Text {
                                            text: win.current.name
                                            color: "#FFFFFF"
                                            font.family: win.display
                                            font.pixelSize: 38
                                            font.weight: Font.Bold
                                            font.letterSpacing: 2
                                        }
                                    }
                                }
                                Text {
                                    Layout.topMargin: 8
                                    Layout.fillWidth: true
                                    elide: Text.ElideRight
                                    text: win.current.tagline
                                    color: "#F3EDE2"
                                    font.family: theme.ui
                                    font.pixelSize: 15
                                    font.weight: Font.DemiBold
                                }
                                Text {
                                    Layout.topMargin: 8
                                    Layout.fillWidth: true
                                    text: win.current.description
                                    color: "#C2B8A6"
                                    font.family: theme.ui
                                    font.pixelSize: 12
                                    lineHeight: 1.25
                                    wrapMode: Text.WordWrap
                                    maximumLineCount: 3
                                    elide: Text.ElideRight
                                }
                                // Una sola fila: la pastilla que no cabe se queda entera
                                // en la segunda, recortada fuera de la vista.
                                Flow {
                                    Layout.topMargin: 10
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 22
                                    clip: true
                                    spacing: 8
                                    Repeater {
                                        model: win.current.features
                                        delegate: Rectangle {
                                            required property string modelData
                                            width: Math.min(featureText.implicitWidth + 18, heroText.width)
                                            height: 22
                                            radius: 11
                                            color: "#6613100D"
                                            border.width: 1
                                            border.color: "#33FFFFFF"
                                            Text {
                                                id: featureText
                                                anchors.centerIn: parent
                                                width: Math.min(implicitWidth, parent.width - 18)
                                                elide: Text.ElideRight
                                                text: modelData
                                                color: "#E4DCCD"
                                                font.family: theme.ui
                                                font.pixelSize: 10
                                            }
                                        }
                                    }
                                }
                                RowLayout {
                                    Layout.topMargin: 14
                                    spacing: 12
                                    ActionButton {
                                        primary: true
                                        busy: win.currentLaunching
                                        label: win.currentLaunching ? "ABRIENDO…" : win.currentRunning ? "MOSTRAR" : "ABRIR"
                                        onClicked: win.openApp(win.selectedApp)
                                    }
                                    ActionButton {
                                        readonly property bool indexa: win.selectedApp === "analysis" && win.indexando
                                        label: indexa ? "Indexando…" : win.current.secondary
                                        busy: indexa
                                        onClicked: win.accionSecundaria(win.selectedApp)
                                    }
                                    // La carga: el sello de la app gira mientras arranca.
                                    Image {
                                        visible: win.currentLaunching
                                        Layout.preferredWidth: 38
                                        Layout.preferredHeight: 38
                                        source: win.current.icon
                                        sourceSize.width: 128
                                        sourceSize.height: 128
                                        smooth: true
                                        mipmap: true
                                        RotationAnimation on rotation {
                                            running: win.currentLaunching
                                            loops: Animation.Infinite
                                            from: 0; to: 360; duration: 2400
                                        }
                                    }
                                    Row {
                                        visible: win.currentRunning && !win.currentLaunching
                                        spacing: 7
                                        Rectangle { width: 8; height: 8; radius: 4; color: "#2FBF71"; anchors.verticalCenter: parent.verticalCenter }
                                        Text { text: "En ejecución"; color: "#C2B8A6"; font.family: theme.ui; font.pixelSize: 12 }
                                    }
                                }
                            }
                        }

                        // Continuar: lo último de la app elegida.
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 8
                            RowLayout {
                                Layout.fillWidth: true
                                SectionTitle { text: win.current.continuar; font.pixelSize: 11; font.letterSpacing: 1.6 }
                                Item { Layout.fillWidth: true }
                                Text {
                                    text: continueGrid.fuera > 0 ? "Ver biblioteca (+" + continueGrid.fuera + ")  ›" : "Ver biblioteca  ›"
                                    color: libraryLink.containsMouse ? "#FFFFFF" : "#9A9080"
                                    font.family: theme.ui
                                    font.pixelSize: 11
                                    MouseArea { id: libraryLink; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { win.refreshLibrary(); win.page = "library"; } }
                                }
                            }
                            // Sin barra de desplazamiento: las tarjetas que caben en
                            // `filas`, repartidas a lo ancho; las demás, en la
                            // biblioteca. Sólo nacen las que se ven.
                            Item {
                                Layout.fillWidth: true
                                Layout.preferredHeight: continueGrid.lista.length > 0 ? continueGrid.implicitHeight : 0
                                visible: continueGrid.lista.length > 0
                                Grid {
                                    id: continueGrid
                                    readonly property int filas: 2
                                    readonly property int anchoMinimo: 150
                                    readonly property int altoTarjeta: 54
                                    readonly property var lista: win.tarjetasDe(win.selectedApp)
                                    readonly property int columnasQueCaben: Math.max(1, Math.floor((width + spacing) / (anchoMinimo + spacing)))
                                    readonly property int cabe: columnasQueCaben * filas
                                    readonly property int fuera: Math.max(0, lista.length - cabe)
                                    readonly property real anchoTarjeta: Math.floor((width - (columnasQueCaben - 1) * spacing) / columnasQueCaben)
                                    width: parent.width
                                    columns: columnasQueCaben
                                    spacing: 6
                                    Repeater {
                                        model: continueGrid.lista.slice(0, continueGrid.cabe)
                                        delegate: Rectangle {
                                            id: card
                                            required property var modelData
                                            //: De qué app es la tarjeta: cambia sus textos y qué abre.
                                            readonly property string rol: win.selectedApp
                                            //: Los logos de sus lenguajes (o carpeta / base / script): los
                                            //: nombres no cabían y pisaban la tarjeta de al lado.
                                            readonly property var iconos: modelData.iconos || []
                                            readonly property int lado: 14
                                            readonly property int hueco: 4
                                            //: Cuántos logos caben a lo ancho; si no caben todos, el último
                                            //: sitio es para «+N».
                                            readonly property int caben: Math.max(1, Math.floor((iconosFila.width + hueco) / (lado + hueco)))
                                            readonly property int vistos: iconos.length <= caben ? iconos.length : Math.max(0, caben - 1)
                                            width: continueGrid.anchoTarjeta
                                            height: continueGrid.altoTarjeta
                                            radius: 6
                                            // Nada se sale de la tarjeta, mida lo que mida.
                                            clip: true
                                            color: cardMouse.containsMouse ? "#1B1712" : "#14110E"
                                            border.width: 1
                                            border.color: cardMouse.containsMouse ? Qt.darker(win.current.accent, 1.6) : "#221E18"
                                            Behavior on color { ColorAnimation { duration: 120 } }
                                            Column {
                                                anchors.fill: parent
                                                anchors.leftMargin: 9
                                                anchors.rightMargin: 9
                                                anchors.topMargin: 7
                                                anchors.bottomMargin: 6
                                                spacing: 3
                                                Row {
                                                    id: iconosFila
                                                    width: parent.width
                                                    height: card.lado
                                                    spacing: card.hueco
                                                    Repeater {
                                                        model: card.iconos.slice(0, card.vistos)
                                                        delegate: Image {
                                                            required property var modelData
                                                            source: modelData.src
                                                            width: card.lado
                                                            height: card.lado
                                                            sourceSize.width: card.lado * Screen.devicePixelRatio
                                                            sourceSize.height: card.lado * Screen.devicePixelRatio
                                                            fillMode: Image.PreserveAspectFit
                                                            asynchronous: true
                                                            cache: true
                                                            smooth: true
                                                            mipmap: true
                                                        }
                                                    }
                                                    Rectangle {
                                                        visible: card.iconos.length > card.vistos
                                                        width: masTexto.implicitWidth + 8
                                                        height: card.lado
                                                        radius: 3
                                                        color: "#221E18"
                                                        Text {
                                                            id: masTexto
                                                            anchors.centerIn: parent
                                                            text: "+" + (card.iconos.length - card.vistos)
                                                            color: "#C2B8A6"
                                                            font.family: win.display
                                                            font.pixelSize: 9
                                                            font.weight: Font.Bold
                                                        }
                                                    }
                                                }
                                                Text {
                                                    width: parent.width
                                                    text: card.rol === "code" ? card.modelData.title
                                                          : card.rol === "db" || card.rol === "r" || card.rol === "terminal" ? card.modelData.nombre : card.modelData.name
                                                    color: "#FFFFFF"
                                                    font.family: theme.ui
                                                    font.pixelSize: 11
                                                    font.weight: Font.DemiBold
                                                    elide: Text.ElideRight
                                                    maximumLineCount: 1
                                                }
                                                Text {
                                                    width: parent.width
                                                    text: card.rol === "code" ? card.modelData.subtitle
                                                          : card.rol === "db" ? (card.modelData.conexion ? card.modelData.detalle
                                                                                                         : app.rutaNativa(card.modelData.carpeta || ""))
                                                          : card.rol === "r" ? app.rutaNativa(card.modelData.carpeta || "")
                                                          : card.rol === "terminal" ? app.rutaNativa(card.modelData.padre || "")
                                                          : card.modelData.files + " archivos · " + Number(card.modelData.lines).toLocaleString(Qt.locale("es_CO"), "f", 0) + " líneas"
                                                    color: "#9A9080"
                                                    font.family: theme.ui
                                                    font.pixelSize: 9
                                                    elide: Text.ElideMiddle
                                                    maximumLineCount: 1
                                                }
                                            }
                                            MouseArea {
                                                id: cardMouse
                                                anchors.fill: parent
                                                hoverEnabled: true
                                                cursorShape: Qt.PointingHandCursor
                                                //: Los nombres de los logos se leen al pasar por encima.
                                                ToolTip.visible: containsMouse && card.iconos.length > 0
                                                ToolTip.delay: 500
                                                ToolTip.text: card.iconos.map(function(i) { return i.nombre; }).join(" · ")
                                                onClicked: {
                                                    // Una conexión (a un servidor o del servidor de Chimera) se conecta; un archivo se abre.
                                                    if (card.rol === "db" && card.modelData.conexion) win.openApp("db", { cmd: "conectar", id: card.modelData.id });
                                                    else if (card.rol === "db") win.openApp("db", { cmd: "abrirBase", path: card.modelData.ruta });
                                                    else if (card.rol === "r" && card.modelData.tipo === "carpeta") win.openApp("r", { cmd: "abrirCarpeta", folder: card.modelData.ruta });
                                                    else if (card.rol === "r") win.openApp("r", { cmd: "abrirScript", path: card.modelData.ruta });
                                                    else if (card.rol === "terminal") win.openApp("terminal", { cmd: "abrirCarpeta", folder: card.modelData.ruta });
                                                    else if (card.rol === "analysis") win.openApp("analysis", { cmd: "openProject", name: card.modelData.name });
                                                    else if (card.modelData.kind === "project") win.openApp("code", { cmd: "openProject", name: card.modelData.value });
                                                    else win.openApp("code", { cmd: "openFolder", folder: card.modelData.value });
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                            Text {
                                visible: continueGrid.lista.length === 0
                                text: win.current.vacio
                                color: "#7C7264"
                                font.family: theme.ui
                                font.pixelSize: 11
                            }
                        }
                    }
                }

                // ═══ BIBLIOTECA ═══════════════════════════════════════════
                Item {
                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: 24
                        spacing: 12
                        RowLayout {
                            Layout.fillWidth: true
                            ColumnLayout {
                                spacing: 2
                                Text { text: "BIBLIOTECA"; color: "#FFFFFF"; font.family: win.display; font.pixelSize: 22; font.weight: Font.Bold; font.letterSpacing: 2 }
                                Text { text: win.projectList.length + (win.projectList.length === 1 ? " proyecto indexado" : " proyectos indexados"); color: "#9A9080"; font.family: theme.ui; font.pixelSize: 11 }
                            }
                            Item { Layout.fillWidth: true }
                            ActionButton { label: win.indexando ? "Indexando…" : "Añadir proyecto…"; compact: true; busy: win.indexando; tone: win.apps.analysis.accent; onClicked: proyectoDialog.open() }
                        }
                        // Filas por páginas, sin barra de desplazamiento: las que caben
                        // en el alto de la ventana y sólo ésas existen (con cientos de
                        // proyectos no hay nada que desplazar ni que crear de más).
                        Item {
                            id: libraryList
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            readonly property int altoFila: 52
                            readonly property int separacion: 6
                            readonly property int porPagina: Math.max(1, Math.floor((height + separacion) / (altoFila + separacion)))
                            readonly property int paginas: Math.max(1, Math.ceil(win.projectList.length / porPagina))
                            property int pagina: 0
                            //: La pedida, dentro de las que hay (la ventana cambia de alto, la lista de largo).
                            readonly property int paginaVista: Math.min(pagina, paginas - 1)
                            function irA(n) { pagina = Math.max(0, Math.min(paginas - 1, n)); }

                            WheelHandler {
                                property real acumulado: 0
                                onWheel: function(ev) {
                                    acumulado += ev.angleDelta.y;
                                    if (Math.abs(acumulado) < 120) return;
                                    libraryList.irA(libraryList.paginaVista + (acumulado < 0 ? 1 : -1));
                                    acumulado = 0;
                                }
                            }
                            Column {
                                width: parent.width
                                spacing: libraryList.separacion
                                Repeater {
                                    model: win.projectList.slice(libraryList.paginaVista * libraryList.porPagina,
                                                                 (libraryList.paginaVista + 1) * libraryList.porPagina)
                                    delegate: Rectangle {
                                        id: row
                                        required property var modelData
                                        width: libraryList.width
                                        height: libraryList.altoFila
                                        radius: 8
                                        clip: true
                                        color: rowMouse.containsMouse ? "#191510" : "#13100D"
                                        border.width: 1
                                        border.color: "#211C16"
                                        MouseArea {
                                            id: rowMouse
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            cursorShape: Qt.PointingHandCursor
                                            acceptedButtons: Qt.LeftButton | Qt.RightButton
                                            onClicked: function(ev) {
                                                if (ev.button === Qt.RightButton) {
                                                    bibliotecaMenu.info = row.modelData;
                                                    bibliotecaMenu.popup();
                                                } else win.abrirProyecto(row.modelData.name);
                                            }
                                        }
                                        RowLayout {
                                            anchors.fill: parent
                                            anchors.leftMargin: 14
                                            anchors.rightMargin: 10
                                            spacing: 12
                                            ColumnLayout {
                                                Layout.fillWidth: true
                                                spacing: 2
                                                RowLayout {
                                                    Layout.fillWidth: true
                                                    spacing: 10
                                                    Text { Layout.fillWidth: true; Layout.maximumWidth: implicitWidth; elide: Text.ElideRight; text: row.modelData.name; color: "#FFFFFF"; font.family: theme.ui; font.pixelSize: 13; font.weight: Font.DemiBold }
                                                    Text {
                                                        visible: !row.modelData.exists
                                                        text: "carpeta no encontrada"
                                                        color: "#EF5350"
                                                        font.family: theme.ui
                                                        font.pixelSize: 10
                                                    }
                                                }
                                                //: La ruta: un clic la copia (el icono sale al pasar por encima).
                                                Item {
                                                    Layout.fillWidth: true
                                                    implicitHeight: rutaFila.implicitHeight
                                                    Row {
                                                        id: rutaFila
                                                        width: parent.width
                                                        spacing: 6
                                                        Text {
                                                            id: rutaTexto
                                                            width: Math.min(implicitWidth, rutaFila.width - 18)
                                                            text: row.modelData.root
                                                            color: rutaRaton.containsMouse ? "#EDE6D8" : "#8A806F"
                                                            font.family: theme.ui
                                                            font.pixelSize: 10
                                                            elide: Text.ElideMiddle
                                                        }
                                                        Icon {
                                                            anchors.verticalCenter: parent.verticalCenter
                                                            name: "copy"
                                                            size: 11
                                                            tint: win.apps.analysis.accent
                                                            opacity: rutaRaton.containsMouse ? 1 : (rowMouse.containsMouse ? 0.45 : 0)
                                                        }
                                                    }
                                                    MouseArea {
                                                        id: rutaRaton
                                                        width: rutaTexto.width + 18
                                                        height: parent.height
                                                        hoverEnabled: true
                                                        cursorShape: Qt.PointingHandCursor
                                                        onClicked: win.copiarRuta(row.modelData.root)
                                                        ToolTip.visible: containsMouse
                                                        ToolTip.delay: 500
                                                        ToolTip.text: "Copiar la ruta"
                                                    }
                                                }
                                            }
                                            Text {
                                                text: row.modelData.files + " archivos\n" + Number(row.modelData.lines).toLocaleString(Qt.locale("es_CO"), "f", 0) + " líneas"
                                                color: "#B0A694"
                                                horizontalAlignment: Text.AlignRight
                                                font.family: theme.ui
                                                font.pixelSize: 10
                                                Layout.preferredWidth: 96
                                            }
                                            //: Los lenguajes como logos (los que caben, y «+N»); debajo, cuándo.
                                            Column {
                                                id: filaLenguajes
                                                Layout.preferredWidth: 150
                                                spacing: 4
                                                readonly property var iconos: row.modelData.iconos || []
                                                readonly property int caben: Math.floor((150 + 4) / (16 + 4))
                                                readonly property int vistos: iconos.length <= caben ? iconos.length : caben - 1
                                                Row {
                                                    width: parent.width
                                                    height: 16
                                                    spacing: 4
                                                    clip: true
                                                    Repeater {
                                                        model: filaLenguajes.iconos.slice(0, filaLenguajes.vistos)
                                                        delegate: Image {
                                                            required property var modelData
                                                            source: modelData.src
                                                            width: 16; height: 16
                                                            sourceSize.width: 16 * Screen.devicePixelRatio
                                                            sourceSize.height: 16 * Screen.devicePixelRatio
                                                            fillMode: Image.PreserveAspectFit
                                                            asynchronous: true
                                                            smooth: true
                                                            mipmap: true
                                                            ToolTip.visible: lenguajeRaton.containsMouse
                                                            ToolTip.delay: 400
                                                            ToolTip.text: modelData.nombre
                                                            MouseArea { id: lenguajeRaton; anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.NoButton }
                                                        }
                                                    }
                                                    Text {
                                                        visible: filaLenguajes.iconos.length > filaLenguajes.vistos
                                                        anchors.verticalCenter: parent.verticalCenter
                                                        text: "+" + (filaLenguajes.iconos.length - filaLenguajes.vistos)
                                                        color: "#9A9080"
                                                        font.family: win.display
                                                        font.pixelSize: 10
                                                        font.weight: Font.Bold
                                                    }
                                                }
                                                Text {
                                                    width: parent.width
                                                    text: row.modelData.when
                                                    color: "#8A806F"
                                                    font.family: theme.ui
                                                    font.pixelSize: 10
                                                    elide: Text.ElideRight
                                                }
                                            }
                                            ActionButton { label: "ANÁLISIS"; compact: true; visible: row.modelData.exists; onClicked: win.openApp("analysis", { cmd: "openProject", name: row.modelData.name }) }
                                            ActionButton { label: "CODE"; compact: true; visible: row.modelData.exists; onClicked: win.openApp("code", { cmd: "openProject", name: row.modelData.name }) }
                                            //: Sin carpeta: lo útil es decir dónde está, no dos botones apagados.
                                            ActionButton { label: "Reubicar…"; compact: true; visible: !row.modelData.exists; onClicked: win.pedirReubicar(row.modelData.name) }
                                        }
                                    }
                                }
                            }
                        }
                        // ‹ página › — también con la rueda sobre la lista y con RePág/AvPág.
                        RowLayout {
                            Layout.alignment: Qt.AlignHCenter
                            visible: libraryList.paginas > 1
                            spacing: 10
                            PageArrow { label: "‹"; enabled: libraryList.paginaVista > 0; onClicked: libraryList.irA(libraryList.paginaVista - 1) }
                            Text {
                                text: "Página " + (libraryList.paginaVista + 1) + " de " + libraryList.paginas
                                color: "#9A9080"
                                font.family: theme.ui
                                font.pixelSize: 11
                            }
                            PageArrow { label: "›"; enabled: libraryList.paginaVista < libraryList.paginas - 1; onClicked: libraryList.irA(libraryList.paginaVista + 1) }
                        }
                        Shortcut { sequence: StandardKey.MoveToNextPage; enabled: win.page === "library"; onActivated: libraryList.irA(libraryList.paginaVista + 1) }
                        Shortcut { sequence: StandardKey.MoveToPreviousPage; enabled: win.page === "library"; onActivated: libraryList.irA(libraryList.paginaVista - 1) }
                        ThemedMenu {
                            id: bibliotecaMenu
                            property var info: ({})
                            menuWidth: 250
                            itemHeight: 28
                            ThemedMenuItem { text: "Abrir"; onTriggered: win.abrirProyecto(bibliotecaMenu.info.name) }
                            ThemedMenuItem { text: "Copiar la ruta"; onTriggered: win.copiarRuta(bibliotecaMenu.info.root) }
                            ThemedMenuItem { text: "Mostrar en el Explorador"; enabled: !!bibliotecaMenu.info.exists; onTriggered: app.revealInExplorer(bibliotecaMenu.info.root) }
                            MenuLine {}
                            ThemedMenuItem { text: "Renombrar…"; onTriggered: win.pedirRenombrarProyecto(bibliotecaMenu.info) }
                            ThemedMenuItem { text: "Reubicar la carpeta…"; onTriggered: win.pedirReubicar(bibliotecaMenu.info.name) }
                        }
                        Text {
                            visible: win.projectList.length === 0
                            Layout.alignment: Qt.AlignHCenter
                            Layout.bottomMargin: 200
                            text: "No hay proyectos todavía."
                            color: "#7C7264"
                            font.family: theme.ui
                            font.pixelSize: 13
                        }
                    }
                }

                // ═══ NOVEDADES ════════════════════════════════════════════
                Flickable {
                    clip: true
                    contentHeight: newsColumn.implicitHeight + 56
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ThinScrollBar { visible: size < 1.0 }
                    ColumnLayout {
                        id: newsColumn
                        x: 28
                        y: 28
                        width: Math.min(860, parent.width - 56)
                        spacing: 18
                        Text { text: "NOVEDADES"; color: "#FFFFFF"; font.family: win.display; font.pixelSize: 28; font.weight: Font.Bold; font.letterSpacing: 2 }

                        Rectangle {
                            Layout.fillWidth: true
                            implicitHeight: updateCard.implicitHeight + 40
                            radius: 12
                            color: "#13100D"
                            border.width: 1
                            border.color: "#221E18"
                            ColumnLayout {
                                id: updateCard
                                anchors.left: parent.left
                                anchors.right: parent.right
                                anchors.top: parent.top
                                anchors.margins: 20
                                spacing: 12
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 16
                                    ColumnLayout {
                                        Layout.fillWidth: true
                                        spacing: 4
                                        Text {
                                            text: updater.state === "ready" ? "Chimera " + updater.targetVersion + " está lista"
                                                : updater.state === "downloading" ? "Descargando Chimera " + updater.targetVersion
                                                : updater.state === "ignored" ? "Omitiste Chimera " + updater.latestVersion
                                                : updater.state === "available" ? "Chimera " + updater.latestVersion + " disponible"
                                                : updater.state === "checking" ? "Buscando actualizaciones…"
                                                : updater.state === "uptodate" ? "Estás al día"
                                                : updater.state === "error" ? "No se pudo comprobar"
                                                : "Actualizaciones"
                                            color: "#FFFFFF"
                                            font.family: theme.ui
                                            font.pixelSize: 18
                                            font.weight: Font.DemiBold
                                        }
                                        Text {
                                            Layout.fillWidth: true
                                            text: updater.state === "error" ? updater.error
                                                : updater.state === "ignored" ? "Volviste a una versión anterior: ésta no se instalará sola. Instalada: " + appVersion
                                                : "Instalada: " + appVersion + (updater.latestVersion ? "  ·  Última publicada: " + updater.latestVersion + (updater.publishedAt ? " (" + updater.publishedAt + ")" : "") : "")
                                            color: updater.state === "error" ? "#EF9A9A" : "#9A9080"
                                            font.family: theme.ui
                                            font.pixelSize: 12
                                            wrapMode: Text.WordWrap
                                        }
                                    }
                                    ActionButton {
                                        visible: updater.state !== "ready" && updater.state !== "downloading"
                                        label: updater.state === "available" ? "Descargar"
                                             : updater.state === "ignored" ? "Actualizar igualmente" : "Buscar ahora"
                                        busy: win.updateBusy
                                        onClicked: updater.state === "available" ? updater.download()
                                                 : updater.state === "ignored" ? win.actualizarIgualmente() : win.checkUpdates(true)
                                    }
                                    ActionButton {
                                        visible: updater.state === "downloading"
                                        label: "Cancelar"
                                        onClicked: updater.cancel()
                                    }
                                    ActionButton {
                                        visible: updater.state === "ready"
                                        primary: true
                                        tone: "#2FBF71"
                                        label: win.esAnterior(updater.targetVersion) ? "VOLVER" : "ACTUALIZAR"
                                        onClicked: win.startInstall()
                                    }
                                }
                                Rectangle {
                                    visible: updater.state === "downloading"
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 6
                                    radius: 3
                                    color: "#221E18"
                                    Rectangle {
                                        width: parent.width * updater.progress
                                        height: parent.height
                                        radius: 3
                                        color: "#2FBF71"
                                        Behavior on width { NumberAnimation { duration: 200 } }
                                    }
                                }
                            }
                        }

                        SectionTitle {
                            visible: updater.notes !== ""
                            text: "QUÉ TRAE LA " + updater.latestVersion
                        }
                        Text {
                            visible: updater.notes !== ""
                            Layout.fillWidth: true
                            text: updater.notes
                            textFormat: Text.MarkdownText
                            wrapMode: Text.WordWrap
                            color: "#D4CBBA"
                            linkColor: win.current.accent
                            font.family: theme.ui
                            font.pixelSize: 13
                            onLinkActivated: function(link) { app.openUrl(link); }
                        }
                        SectionTitle { text: "VERSIONES PUBLICADAS"; Layout.topMargin: 8 }
                        Text {
                            Layout.fillWidth: true
                            text: updater.historyState === "loading" ? "Cargando las versiones…"
                                : updater.historyState === "error" ? "No se pudo leer el historial de GitHub."
                                : "Si una versión te da problemas, vuelve a una anterior. La más nueva que dejes atrás no se instalará sola hasta que la pidas."
                            color: updater.historyState === "error" ? "#EF9A9A" : "#9A9080"
                            wrapMode: Text.WordWrap
                            font.family: theme.ui
                            font.pixelSize: 12
                        }
                        Repeater {
                            model: updater.history
                            delegate: Rectangle {
                                id: fila
                                required property var modelData
                                readonly property bool omitida: modelData.version === updater.ignoredVersion
                                Layout.fillWidth: true
                                implicitHeight: 58
                                radius: 10
                                color: modelData.installed ? "#1B1712" : "#13100D"
                                border.width: 1
                                border.color: modelData.installed ? win.accentColor : "#221E18"
                                RowLayout {
                                    anchors.fill: parent
                                    anchors.leftMargin: 16
                                    anchors.rightMargin: 12
                                    spacing: 12
                                    Column {
                                        spacing: 3
                                        Text { text: "Chimera " + fila.modelData.version; color: "#FFFFFF"; font.family: theme.ui; font.pixelSize: 14; font.weight: Font.DemiBold }
                                        Text { text: fila.modelData.date + "  ·  " + fila.modelData.sizeMb + " MB"; color: "#7C7264"; font.family: theme.ui; font.pixelSize: 11 }
                                    }
                                    Rectangle {
                                        visible: fila.modelData.installed || fila.modelData.newer || fila.omitida
                                        implicitWidth: etiqueta.implicitWidth + 16
                                        implicitHeight: 20
                                        radius: 10
                                        color: "transparent"
                                        border.width: 1
                                        border.color: fila.modelData.installed ? win.accentColor : fila.omitida ? "#6E6456" : "#2FBF71"
                                        Text {
                                            id: etiqueta
                                            anchors.centerIn: parent
                                            text: fila.modelData.installed ? "INSTALADA" : fila.omitida ? "OMITIDA" : "MÁS NUEVA"
                                            color: parent.border.color
                                            font.family: win.display
                                            font.pixelSize: 10
                                            font.weight: Font.Bold
                                            font.letterSpacing: 1
                                        }
                                    }
                                    Item { Layout.fillWidth: true }
                                    ActionButton {
                                        visible: !fila.modelData.installed
                                        enabled: !win.updateBusy
                                        label: fila.modelData.newer ? "Instalar" : "Volver a esta"
                                        onClicked: win.pedirVersion(fila.modelData.version, fila.modelData.newer)
                                    }
                                }
                            }
                        }
                        Text {
                            text: "Ver todas las versiones en GitHub  ›"
                            color: releasesLink.containsMouse ? "#FFFFFF" : "#9A9080"
                            font.family: theme.ui
                            font.pixelSize: 12
                            MouseArea { id: releasesLink; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: app.openUrl(updater.releasesPage) }
                        }
                    }
                }

                // ═══ AJUSTES ══════════════════════════════════════════════
                Flickable {
                    clip: true
                    contentHeight: settingsColumn.implicitHeight + 56
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ThinScrollBar { visible: size < 1.0 }
                    ColumnLayout {
                        id: settingsColumn
                        x: 28
                        y: 28
                        width: Math.min(760, parent.width - 56)
                        spacing: 12
                        Text { text: "AJUSTES"; color: "#FFFFFF"; font.family: win.display; font.pixelSize: 28; font.weight: Font.Bold; font.letterSpacing: 2; Layout.bottomMargin: 6 }

                        SectionTitle { text: "ACTUALIZACIONES" }
                        ToggleRow {
                            id: autoUpdateRow
                            label: "Buscar actualizaciones automáticamente"
                            detail: "Al abrir el launcher y cada seis horas, en " + updater.releasesPage.replace("https://", "")
                            checked: app.pref("autoUpdate") === "true"
                            onToggled: { app.setPref("autoUpdate", checked ? "false" : "true"); checked = !checked; }
                        }
                        ToggleRow {
                            label: "Descargar en segundo plano"
                            detail: "La versión nueva se baja sola; sólo se instala cuando tú lo pidas"
                            checked: app.pref("backgroundDownload") === "true"
                            onToggled: { app.setPref("backgroundDownload", checked ? "false" : "true"); checked = !checked; }
                        }
                        SectionTitle { text: "RAPIDEZ"; Layout.topMargin: 14 }
                        ToggleRow {
                            label: "Abrir las apps al instante"
                            detail: "Con el launcher abierto deja preparadas de fondo las que quepan en la memoria libre"
                            checked: app.pref("codeAlInstante") === "true"
                            onToggled: { app.setPref("codeAlInstante", checked ? "false" : "true"); checked = !checked; }
                        }
                        ToggleRow {
                            label: "CODE listo al encender el equipo"
                            detail: "Arranca oculto con Windows: ch-code y «Abrir con» son instantáneos desde la primera vez"
                            checked: app.codeConWindows()
                            onToggled: { app.ponerCodeConWindows(!checked); checked = app.codeConWindows(); }
                        }
                        ToggleRow {
                            label: "Minimizar el launcher al abrir un archivo"
                            detail: "Desde la biblioteca, en cuanto se ve la ventana de CODE"
                            checked: app.pref("minimizarAlAbrirArchivo") === "true"
                            onToggled: { app.setPref("minimizarAlAbrirArchivo", checked ? "false" : "true"); checked = !checked; }
                        }

                        SectionTitle { text: "AL ABRIR UNA APP"; Layout.topMargin: 14 }
                        RowLayout {
                            id: afterOpenRow
                            spacing: 8
                            property string value: app.pref("afterOpen")
                            Repeater {
                                model: [{ id: "minimize", label: "Minimizar el launcher" },
                                        { id: "keep", label: "Dejarlo abierto" },
                                        { id: "close", label: "Cerrarlo" }]
                                delegate: Rectangle {
                                    required property var modelData
                                    readonly property bool on: afterOpenRow.value === modelData.id
                                    implicitWidth: optionText.implicitWidth + 30
                                    implicitHeight: 36
                                    radius: 18
                                    color: on ? Qt.rgba(win.accentColor.r, win.accentColor.g, win.accentColor.b, 0.16) : "#14110E"
                                    border.width: 1
                                    border.color: on ? win.current.accent : "#29231C"
                                    Text {
                                        id: optionText
                                        anchors.centerIn: parent
                                        text: modelData.label
                                        color: on ? "#FFFFFF" : "#B0A694"
                                        font.family: theme.ui
                                        font.pixelSize: 12
                                    }
                                    MouseArea {
                                        anchors.fill: parent
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: { app.setPref("afterOpen", modelData.id); afterOpenRow.value = modelData.id; }
                                    }
                                }
                            }
                        }

                        SectionTitle { text: "DATOS Y DIAGNÓSTICO"; Layout.topMargin: 14 }
                        RowLayout {
                            spacing: 10
                            ActionButton { label: "Carpeta de datos"; onClicked: app.openDataFolder() }
                            ActionButton { label: "Registros (logs)"; onClicked: app.openLogsFolder() }
                            ActionButton { label: "Versiones en GitHub"; onClicked: app.openUrl(updater.releasesPage) }
                        }
                        Text {
                            Layout.topMargin: 18
                            text: "Chimera " + appVersion + (app.frozen ? "" : "  ·  modo desarrollo") + "  ·  hecho por Losif24"
                            color: "#6E6456"
                            font.family: theme.ui
                            font.pixelSize: 11
                        }
                        Text {
                            Layout.fillWidth: true
                            text: "Arte: grabados de dominio público — «Belerofonte mata a la Quimera», Theodoor van Thulden "
                                  + "según Rubens (1641, Rijksmuseum) y «Belerofonte en Pegaso», grabado en madera (1878)."
                            color: "#6E6456"
                            wrapMode: Text.WordWrap
                            font.family: theme.ui
                            font.pixelSize: 11
                        }
                    }
                }

                // ═══ PROYECTO (por dentro) ═════════════════════════════════
                Item {
                    id: paginaProyecto
                    readonly property var p: win.proyectoInfo
                    property string carpeta: ""
                    property var entradas: []
                    property string renombrando: ""
                    property string seleccion: ""
                    readonly property var visibles: {
                        var q = filtroArchivos.text.trim().toLowerCase();
                        return q ? paginaProyecto.entradas.filter(function(e) { return e.name.toLowerCase().indexOf(q) >= 0; })
                                 : paginaProyecto.entradas;
                    }
                    function irA(rel) {
                        paginaProyecto.carpeta = rel;
                        paginaProyecto.renombrando = "";
                        paginaProyecto.seleccion = "";
                        filtroArchivos.text = "";
                        paginaProyecto.recargar();
                    }
                    function recargar() {
                        var info = paginaProyecto.p;
                        paginaProyecto.entradas = info && info.exists ? app.listDir(info.root, paginaProyecto.carpeta) : [];
                    }
                    function ruta(rel) { return paginaProyecto.p.root + (rel ? "/" + rel : ""); }
                    function resultado(r, ok) {
                        if (!r.ok) win.notify(r.error);
                        else if (ok) win.notify(ok);
                        paginaProyecto.recargar();
                    }
                    function abrir(e) {
                        if (e.dir) paginaProyecto.irA(e.rel);
                        else win.abrirArchivo(paginaProyecto.ruta(e.rel));
                    }
                    readonly property var migas: {
                        var partes = paginaProyecto.carpeta ? paginaProyecto.carpeta.split("/") : [];
                        var salida = [{ nombre: paginaProyecto.p ? paginaProyecto.p.name : "", rel: "" }];
                        for (var i = 0; i < partes.length; i++)
                            salida.push({ nombre: partes[i], rel: partes.slice(0, i + 1).join("/") });
                        return salida;
                    }
                    Connections {
                        target: app
                        function onCarpetaCambiada(raiz) { if (paginaProyecto.p) paginaProyecto.recargar(); }
                        function onLibraryChanged() { win.refreshLibrary(); paginaProyecto.recargar(); }
                    }

                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: 28
                        spacing: 14
                        visible: paginaProyecto.p !== null

                        Text {
                            text: "‹  BIBLIOTECA"
                            color: volverRaton.containsMouse ? "#FFFFFF" : "#9A9080"
                            font.family: win.display
                            font.pixelSize: 12
                            font.weight: Font.Bold
                            font.letterSpacing: 1.5
                            MouseArea { id: volverRaton; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: win.page = "library" }
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 12
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 3
                                Text {
                                    text: paginaProyecto.p ? paginaProyecto.p.name : ""
                                    color: "#FFFFFF"
                                    font.family: win.display
                                    font.pixelSize: 28
                                    font.weight: Font.Bold
                                    font.letterSpacing: 1
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: paginaProyecto.p ? paginaProyecto.p.root : ""
                                    color: raizRaton.containsMouse ? win.accentColor : "#8A806F"
                                    elide: Text.ElideMiddle
                                    font.family: theme.ui
                                    font.pixelSize: 11
                                    MouseArea {
                                        id: raizRaton
                                        width: Math.min(parent.implicitWidth, parent.width)
                                        height: parent.height
                                        hoverEnabled: true
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: win.copiarRuta(paginaProyecto.p.root, "Ruta del proyecto copiada")
                                        ToolTip.visible: containsMouse
                                        ToolTip.delay: 500
                                        ToolTip.text: "Copiar la ruta del proyecto"
                                    }
                                }
                                Text {
                                    text: paginaProyecto.p ? paginaProyecto.p.files + " archivos · "
                                          + Number(paginaProyecto.p.lines).toLocaleString(Qt.locale("es_CO"), "f", 0) + " líneas · indexado "
                                          + paginaProyecto.p.when : ""
                                    color: "#7C7264"
                                    font.family: theme.ui
                                    font.pixelSize: 11
                                }
                            }
                            ActionButton {
                                label: "ANÁLISIS"
                                enabled: paginaProyecto.p !== null && paginaProyecto.p.exists
                                onClicked: win.openApp("analysis", { cmd: "openProject", name: paginaProyecto.p.name })
                            }
                            ActionButton {
                                label: "CODE"
                                enabled: paginaProyecto.p !== null && paginaProyecto.p.exists
                                onClicked: win.openApp("code", { cmd: "openProject", name: paginaProyecto.p.name })
                            }
                            ActionButton {
                                label: "Proyecto  ▾"
                                onClicked: proyectoMenu.popup()
                            }
                        }

                        // La carpeta ya no está donde se indexó.
                        Rectangle {
                            visible: paginaProyecto.p !== null && !paginaProyecto.p.exists
                            Layout.fillWidth: true
                            implicitHeight: 64
                            radius: 10
                            color: "#2A1512"
                            border.width: 1
                            border.color: "#5A2A22"
                            RowLayout {
                                anchors.fill: parent
                                anchors.margins: 14
                                spacing: 12
                                Text {
                                    Layout.fillWidth: true
                                    text: "La carpeta de este proyecto ya no está donde se indexó. Si la moviste, dile dónde está ahora."
                                    color: "#F0C8BE"
                                    wrapMode: Text.WordWrap
                                    font.family: theme.ui
                                    font.pixelSize: 12
                                }
                                ActionButton { label: "Reubicar…"; onClicked: win.pedirReubicar(paginaProyecto.p.name) }
                                ActionButton { label: "Quitar"; onClicked: paginaProyecto.pedirQuitar() }
                            }
                        }

                        RowLayout {
                            visible: paginaProyecto.p !== null && paginaProyecto.p.exists
                            Layout.fillWidth: true
                            spacing: 8
                            Flow {
                                Layout.fillWidth: true
                                spacing: 4
                                Repeater {
                                    model: paginaProyecto.migas
                                    delegate: Text {
                                        required property var modelData
                                        required property int index
                                        text: (index > 0 ? "›  " : "") + modelData.nombre
                                        color: index === paginaProyecto.migas.length - 1 ? "#FFFFFF"
                                             : (migaRaton.containsMouse ? win.accentColor : "#9A9080")
                                        font.family: theme.ui
                                        font.pixelSize: 12
                                        rightPadding: 4
                                        MouseArea { id: migaRaton; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: paginaProyecto.irA(modelData.rel) }
                                    }
                                }
                            }
                            TextField {
                                id: filtroArchivos
                                Layout.preferredWidth: 200
                                placeholderText: "Filtrar…"
                                color: "#EDE6D8"
                                placeholderTextColor: "#7C7264"
                                font.family: theme.ui
                                font.pixelSize: 12
                                background: Rectangle { implicitHeight: 34; radius: 5; color: "#14110E"; border.width: 1; border.color: filtroArchivos.activeFocus ? win.accentColor : "#2B251D" }
                            }
                            ActionButton { label: "Nuevo archivo"; onClicked: nombreDialog.pedir("Nuevo archivo", "", function(n) { paginaProyecto.resultado(app.createEntry(paginaProyecto.p.root, paginaProyecto.carpeta, n, false), "Creado «" + n + "»."); }) }
                            ActionButton { label: "Nueva carpeta"; onClicked: nombreDialog.pedir("Nueva carpeta", "", function(n) { paginaProyecto.resultado(app.createEntry(paginaProyecto.p.root, paginaProyecto.carpeta, n, true), "Creada «" + n + "»."); }) }
                            ActionButton { label: "Pegar"; onClicked: app.pasteInto(paginaProyecto.p.root, paginaProyecto.carpeta) }
                        }

                        ListView {
                            id: listaArchivos
                            visible: paginaProyecto.p !== null && paginaProyecto.p.exists
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            clip: true
                            spacing: 0
                            boundsBehavior: Flickable.StopAtBounds
                            model: paginaProyecto.visibles
                            ScrollBar.vertical: ThinScrollBar { visible: size < 1.0 }
                            delegate: Rectangle {
                                id: entrada
                                required property var modelData
                                readonly property bool editando: paginaProyecto.renombrando === modelData.rel
                                width: listaArchivos.width - 10
                                height: 28
                                radius: 4
                                color: entrada.editando || paginaProyecto.seleccion === modelData.rel ? "#221C15"
                                     : entradaRaton.containsMouse ? "#1B1712" : "transparent"
                                MouseArea {
                                    id: entradaRaton
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                                    onClicked: function(ev) {
                                        if (paginaProyecto.renombrando !== entrada.modelData.rel) paginaProyecto.renombrando = "";
                                        paginaProyecto.seleccion = entrada.modelData.rel;
                                        listaArchivos.forceActiveFocus();
                                        if (ev.button === Qt.RightButton) { entradaMenu.entrada = entrada.modelData; entradaMenu.popup(); }
                                    }
                                    onDoubleClicked: paginaProyecto.abrir(entrada.modelData)
                                }
                                RowLayout {
                                    anchors.fill: parent
                                    anchors.leftMargin: 10
                                    anchors.rightMargin: 6
                                    spacing: 8
                                    Icon {
                                        name: entrada.modelData.dir ? "folder" : "file"
                                        size: 13
                                        tint: entrada.modelData.dir ? win.accentColor : "#9A9080"
                                    }
                                    Text {
                                        visible: !entrada.editando
                                        Layout.fillWidth: true
                                        text: entrada.modelData.name
                                        color: "#EDE6D8"
                                        elide: Text.ElideMiddle
                                        font.family: theme.ui
                                        font.pixelSize: 12
                                    }
                                    TextField {
                                        id: campoNombre
                                        visible: entrada.editando
                                        Layout.fillWidth: true
                                        text: entrada.modelData.name
                                        color: "#FFFFFF"
                                        font.family: theme.ui
                                        font.pixelSize: 12
                                        topPadding: 2
                                        bottomPadding: 2
                                        selectByMouse: true
                                        background: Rectangle { radius: 4; color: "#14110E"; border.width: 1; border.color: win.accentColor }
                                        // Tras cerrarse el menú, que si no se queda el foco.
                                        function empezar() {
                                            text = entrada.modelData.name;
                                            forceActiveFocus();
                                            select(0, text.lastIndexOf(".") > 0 && !entrada.modelData.dir ? text.lastIndexOf(".") : text.length);
                                        }
                                        onVisibleChanged: if (visible) Qt.callLater(campoNombre.empezar)
                                        onAccepted: {
                                            var nuevo = text;
                                            paginaProyecto.renombrando = "";
                                            if (nuevo === entrada.modelData.name) return;
                                            var r = app.renameEntry(paginaProyecto.p.root, entrada.modelData.rel, nuevo);
                                            if (r.ok) paginaProyecto.seleccion = r.rel;
                                            paginaProyecto.resultado(r, "Renombrado a «" + nuevo + "».");
                                        }
                                        Keys.onEscapePressed: paginaProyecto.renombrando = ""
                                    }
                                    Text {
                                        text: entrada.modelData.sizeText
                                        color: "#7C7264"
                                        Layout.preferredWidth: 60
                                        horizontalAlignment: Text.AlignRight
                                        font.family: theme.ui
                                        font.pixelSize: 11
                                    }
                                    Text {
                                        text: entrada.modelData.modified
                                        color: "#6E6456"
                                        Layout.preferredWidth: 100
                                        font.family: theme.ui
                                        font.pixelSize: 11
                                    }
                                    Row {
                                        spacing: 2
                                        opacity: entradaRaton.containsMouse ? 1 : 0.0
                                        Repeater {
                                            model: [
                                                { icono: entrada.modelData.dir ? "chevron-right" : "code", tip: entrada.modelData.dir ? "Entrar" : "Abrir sólo este archivo en CODE", accion: "abrir" },
                                                { icono: "copy", tip: "Copiar (para pegar aquí o en el Explorador)", accion: "copiar" },
                                                { icono: "link", tip: "Copiar la ruta  (Ctrl+Mayús+C)", accion: "ruta" },
                                                { icono: "trash", tip: "Mandar a la Papelera", accion: "borrar" },
                                                { icono: "more", tip: "Más", accion: "mas" }
                                            ]
                                            delegate: Rectangle {
                                                required property var modelData
                                                width: 22; height: 20; radius: 4
                                                color: botonRaton.containsMouse ? "#2B251D" : "transparent"
                                                Icon { anchors.centerIn: parent; name: modelData.icono; size: 11; tint: botonRaton.containsMouse ? "#FFFFFF" : "#ADA391" }
                                                MouseArea {
                                                    id: botonRaton
                                                    anchors.fill: parent
                                                    hoverEnabled: true
                                                    cursorShape: Qt.PointingHandCursor
                                                    ToolTip.visible: containsMouse
                                                    ToolTip.text: modelData.tip
                                                    ToolTip.delay: 500
                                                    onClicked: {
                                                        var e = entrada.modelData;
                                                        if (modelData.accion === "abrir") paginaProyecto.abrir(e);
                                                        else if (modelData.accion === "copiar") { app.copyPaths([paginaProyecto.ruta(e.rel)]); win.notify("Copiado «" + e.name + "»."); }
                                                        else if (modelData.accion === "ruta") win.copiarRuta(paginaProyecto.ruta(e.rel));
                                                        else if (modelData.accion === "borrar") paginaProyecto.pedirBorrar(e);
                                                        else { entradaMenu.entrada = e; entradaMenu.popup(); }
                                                    }
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                        Text {
                            visible: paginaProyecto.p !== null && paginaProyecto.p.exists && listaArchivos.count === 0
                            text: filtroArchivos.text ? "Nada coincide con el filtro." : "Esta carpeta está vacía."
                            color: "#7C7264"
                            font.family: theme.ui
                            font.pixelSize: 12
                        }
                        Text {
                            visible: paginaProyecto.p !== null && paginaProyecto.p.exists && listaArchivos.count > 0
                            text: "Doble clic abre (un archivo, sólo él en CODE)  ·  clic derecho: más  ·  F2 renombrar  ·  Supr a la Papelera  ·  Ctrl+C / Ctrl+V  ·  Ctrl+Mayús+C copia la ruta"
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                            color: "#5E5549"
                            font.family: theme.ui
                            font.pixelSize: 11
                        }
                    }

                    // Teclado sobre la entrada elegida (un clic la elige).
                    readonly property var elegida: {
                        for (var i = 0; i < paginaProyecto.entradas.length; i++)
                            if (paginaProyecto.entradas[i].rel === paginaProyecto.seleccion) return paginaProyecto.entradas[i];
                        return null;
                    }
                    readonly property bool teclado: win.page === "project" && paginaProyecto.renombrando === ""
                                                    && !filtroArchivos.activeFocus && !nombreDialog.opened && !confirmarDialog.opened
                    Shortcut { sequence: "F2"; enabled: paginaProyecto.teclado && paginaProyecto.elegida !== null; onActivated: paginaProyecto.renombrando = paginaProyecto.seleccion }
                    Shortcut { sequences: [StandardKey.Delete]; enabled: paginaProyecto.teclado && paginaProyecto.elegida !== null; onActivated: paginaProyecto.pedirBorrar(paginaProyecto.elegida) }
                    Shortcut { sequence: "Return"; enabled: paginaProyecto.teclado && paginaProyecto.elegida !== null; onActivated: paginaProyecto.abrir(paginaProyecto.elegida) }
                    Shortcut {
                        sequences: [StandardKey.Copy]
                        enabled: paginaProyecto.teclado && paginaProyecto.elegida !== null
                        onActivated: { app.copyPaths([paginaProyecto.ruta(paginaProyecto.seleccion)]); win.notify("Copiado «" + paginaProyecto.elegida.name + "»."); }
                    }
                    Shortcut { sequences: [StandardKey.Paste]; enabled: paginaProyecto.teclado && paginaProyecto.p !== null && paginaProyecto.p.exists; onActivated: app.pasteInto(paginaProyecto.p.root, paginaProyecto.carpeta) }
                    //: Sin nada elegido, la carpeta en la que se está.
                    Shortcut {
                        sequence: "Ctrl+Shift+C"
                        enabled: paginaProyecto.teclado && paginaProyecto.p !== null
                        onActivated: win.copiarRuta(paginaProyecto.ruta(paginaProyecto.elegida !== null ? paginaProyecto.seleccion : paginaProyecto.carpeta))
                    }
                    Shortcut {
                        sequence: "Alt+Shift+C"
                        enabled: paginaProyecto.teclado && paginaProyecto.elegida !== null
                        onActivated: paginaProyecto.copiarRelativa(paginaProyecto.seleccion)
                    }
                    function copiarRelativa(rel) {
                        var texto = rel.replace(/\//g, "\\");
                        app.copyText(texto);
                        win.notify("Ruta relativa copiada: " + texto);
                    }
                    Shortcut { sequence: "Backspace"; enabled: paginaProyecto.teclado && paginaProyecto.carpeta !== ""; onActivated: paginaProyecto.irA(paginaProyecto.carpeta.lastIndexOf("/") > 0 ? paginaProyecto.carpeta.substring(0, paginaProyecto.carpeta.lastIndexOf("/")) : "") }

                    function pedirBorrar(e) {
                        confirmarDialog.pedir("Mandar a la Papelera", "«" + e.name + "»" + (e.dir ? " y todo lo que contiene" : "")
                                              + " irá a la Papelera de Windows; desde ahí se puede recuperar.", "A la Papelera",
                                              function() { app.trashEntry(paginaProyecto.p.root, e.rel); });
                    }
                    function pedirEliminar() {
                        var nombre = paginaProyecto.p.name;
                        confirmarDialog.pedir("Eliminar «" + nombre + "»",
                                              "La carpeta entera (" + paginaProyecto.p.root + ") va a la Papelera de Windows y el proyecto sale de la biblioteca. "
                                              + "Si algo no cabe en la Papelera, Windows te preguntará antes. Cierra CODE y ANÁLISIS si lo tienen abierto.",
                                              "Eliminar", function() { app.deleteProject(nombre); win.page = "library"; }, nombre);
                    }
                    function pedirQuitar() {
                        var nombre = paginaProyecto.p.name;
                        confirmarDialog.pedir("Quitar «" + nombre + "» de la biblioteca", "Se borra su índice de Chimera; la carpeta y sus archivos no se tocan. "
                                              + "Puedes volver a añadirlo cuando quieras.", "Quitar",
                                              function() { app.forgetProject(nombre); win.page = "library"; win.notify("«" + nombre + "» ya no está en la biblioteca."); });
                    }

                    ThemedMenu {
                        id: entradaMenu
                        property var entrada: ({})
                        menuWidth: 260
                        itemHeight: 28
                        ThemedMenuItem {
                            text: entradaMenu.entrada.dir ? "Entrar" : "Abrir sólo este archivo en CODE"
                            onTriggered: paginaProyecto.abrir(entradaMenu.entrada)
                        }
                        ThemedMenuItem {
                            visible: !!entradaMenu.entrada.dir
                            height: visible ? implicitHeight : 0
                            text: "Abrir la carpeta en CODE"
                            onTriggered: win.openApp("code", { cmd: "openFolder", folder: paginaProyecto.ruta(entradaMenu.entrada.rel) })
                        }
                        ThemedMenuItem { text: "Renombrar"; onTriggered: paginaProyecto.renombrando = entradaMenu.entrada.rel }
                        ThemedMenuItem { text: "Copiar"; onTriggered: { app.copyPaths([paginaProyecto.ruta(entradaMenu.entrada.rel)]); win.notify("Copiado «" + entradaMenu.entrada.name + "»."); } }
                        ThemedMenuItem { text: "Copiar la ruta"; onTriggered: win.copiarRuta(paginaProyecto.ruta(entradaMenu.entrada.rel)) }
                        ThemedMenuItem { text: "Copiar la ruta relativa"; onTriggered: paginaProyecto.copiarRelativa(entradaMenu.entrada.rel) }
                        ThemedMenuItem { text: "Mostrar en el Explorador"; onTriggered: app.revealInExplorer(paginaProyecto.ruta(entradaMenu.entrada.rel)) }
                        MenuLine {}
                        ThemedMenuItem { text: "Mandar a la Papelera"; onTriggered: paginaProyecto.pedirBorrar(entradaMenu.entrada) }
                    }

                    ThemedMenu {
                        id: proyectoMenu
                        menuWidth: 260
                        itemHeight: 28
                        ThemedMenuItem { text: "Renombrar el proyecto…"; onTriggered: win.pedirRenombrarProyecto(paginaProyecto.p) }
                        ThemedMenuItem { text: "Copiar la ruta"; onTriggered: win.copiarRuta(paginaProyecto.p.root, "Ruta del proyecto copiada") }
                        ThemedMenuItem { text: "Copiar la carpeta entera"; enabled: paginaProyecto.p !== null && paginaProyecto.p.exists; onTriggered: { app.copyPaths([paginaProyecto.p.root]); win.notify("Carpeta copiada: pégala en el Explorador."); } }
                        ThemedMenuItem { text: "Guardar una copia en…"; enabled: paginaProyecto.p !== null && paginaProyecto.p.exists; onTriggered: copiaDialog.open() }
                        ThemedMenuItem { text: "Mostrar en el Explorador"; enabled: paginaProyecto.p !== null && paginaProyecto.p.exists; onTriggered: app.revealInExplorer(paginaProyecto.p.root) }
                        ThemedMenuItem { text: "Reubicar la carpeta…"; onTriggered: win.pedirReubicar(paginaProyecto.p.name) }
                        MenuLine {}
                        ThemedMenuItem { text: "Quitar de la biblioteca…"; onTriggered: paginaProyecto.pedirQuitar() }
                        ThemedMenuItem { text: "Eliminar el proyecto (a la Papelera)…"; onTriggered: paginaProyecto.pedirEliminar() }
                    }

                    FolderDialog {
                        id: reubicarDialog
                        property string nombre: ""
                        title: "¿Dónde está ahora la carpeta de «" + reubicarDialog.nombre + "»?"
                        onAccepted: {
                            if (app.relocateProject(reubicarDialog.nombre, selectedFolder.toString())) {
                                win.refreshLibrary();
                                if (win.page === "project") paginaProyecto.irA("");
                                win.notify("«" + reubicarDialog.nombre + "» reubicado.");
                            } else win.notify("Esa carpeta no existe.");
                        }
                    }
                    FolderDialog {
                        id: copiaDialog
                        title: "Guardar una copia del proyecto en…"
                        onAccepted: app.saveProjectCopy(paginaProyecto.p.name, selectedFolder.toString())
                    }
                }
            }
        }
    }

    FolderDialog {
        id: folderDialog
        title: "Abrir carpeta en CODE"
        onAccepted: win.openApp("code", { cmd: "openFolder", folder: app.localPath(selectedFolder.toString()) })
    }
    FolderDialog {
        id: proyectoDialog
        title: "Añadir un proyecto a la biblioteca"
        onAccepted: app.addProject(selectedFolder.toString())
    }

    FileDialog {
        id: baseDialog
        title: "Abrir base de datos en DB"
        nameFilters: ["Bases de datos (" + app.extensionesDb().join(" ") + ")", "Todos los archivos (*)"]
        onAccepted: win.openApp("db", { cmd: "abrirBase", path: app.localPath(selectedFile.toString()) })
    }

    FileDialog {
        id: scriptDialog
        title: "Abrir script en Chimera R"
        nameFilters: ["Scripts de R (*.R *.r)", "Todos los archivos (*)"]
        onAccepted: win.openApp("r", { cmd: "abrirScript", path: app.localPath(selectedFile.toString()) })
    }

    FolderDialog {
        id: terminalDialog
        title: "Abrir carpeta en Chimera Terminal"
        onAccepted: win.openApp("terminal", { cmd: "abrirCarpeta", folder: app.localPath(selectedFolder.toString()) })
    }

    // La actualización pedida no llegó (el instalador falló o no terminó): se dice, con el registro
    // a mano, y se puede reintentar con el mismo instalador si sigue en la carpeta de descargas.
    Popup {
        id: fallaDialog
        property string destino: ""
        anchors.centerIn: parent
        width: 460
        modal: true
        padding: 24
        background: Rectangle { color: "#16130F"; radius: 12; border.width: 1; border.color: "#2F281F" }
        contentItem: ColumnLayout {
            spacing: 14
            Text { text: "La actualización no se completó"; color: "#FFFFFF"; font.family: theme.ui; font.pixelSize: 18; font.weight: Font.DemiBold }
            Text {
                Layout.fillWidth: true
                text: "Chimera sigue en la " + appVersion + " y no llegó a la " + fallaDialog.destino + ". Tus proyectos y ajustes no se tocaron. Puedes reintentar o abrir el registro del instalador."
                color: "#C2B8A6"
                wrapMode: Text.WordWrap
                font.family: theme.ui
                font.pixelSize: 13
            }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                spacing: 10
                ActionButton { label: "Ver registro"; onClicked: updater.abrirRegistro() }
                ActionButton { label: "Cerrar"; onClicked: { updater.reconocerResultado(); fallaDialog.close(); } }
                ActionButton {
                    label: "Reintentar"
                    tone: "#2FBF71"
                    onClicked: {
                        fallaDialog.close();
                        if (updater.reintentar()) win.startInstall();
                        else { updater.reconocerResultado(); win.notify("El instalador ya no está: se vuelve a buscar."); win.checkUpdates(true); }
                    }
                }
            }
        }
    }

    // Antes de instalar: las apps se cierran (CODE pregunta si hay
    // cambios sin guardar) y el instalador sólo arranca cuando ya no corren.
    Popup {
        id: installDialog
        onClosed: if (!installWait.running) app.pausarReservas(false)
        anchors.centerIn: parent
        width: 460
        modal: true
        padding: 24
        background: Rectangle { color: "#16130F"; radius: 12; border.width: 1; border.color: "#2F281F" }
        contentItem: ColumnLayout {
            spacing: 14
            Text { text: (win.esAnterior(updater.targetVersion) ? "Volver a " : "Actualizar a ") + updater.targetVersion; color: "#FFFFFF"; font.family: theme.ui; font.pixelSize: 18; font.weight: Font.DemiBold }
            Text {
                Layout.fillWidth: true
                text: "CODE o ANÁLISIS siguen abiertos. Se cerrarán para instalar; si tienes cambios sin guardar, CODE te preguntará antes. Chimera se volverá a abrir al terminar."
                color: "#C2B8A6"
                wrapMode: Text.WordWrap
                font.family: theme.ui
                font.pixelSize: 13
            }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                spacing: 10
                ActionButton { label: "Más tarde"; onClicked: installDialog.close() }                ActionButton {
                    label: "Cerrar y actualizar"
                    tone: "#2FBF71"
                    onClicked: {
                        app.closeApps();
                        win._esperarYInstalar();
                        installDialog.close();
                        win.notify("Esperando a que se cierren las apps abiertas…");
                    }
                }
            }
        }
    }

    Popup {
        id: versionDialog
        property string version: ""
        property bool esNueva: false
        anchors.centerIn: parent
        width: 480
        modal: true
        padding: 24
        background: Rectangle { color: "#16130F"; radius: 12; border.width: 1; border.color: "#2F281F" }
        contentItem: ColumnLayout {
            spacing: 14
            Text {
                text: (versionDialog.esNueva ? "Instalar Chimera " : "Volver a Chimera ") + versionDialog.version
                color: "#FFFFFF"; font.family: theme.ui; font.pixelSize: 18; font.weight: Font.DemiBold
            }
            Text {
                Layout.fillWidth: true
                text: versionDialog.esNueva
                      ? "Se descarga, se comprueba su huella y se instala encima de la " + appVersion + ". Tus proyectos y preferencias no se tocan."
                      : "Se descarga, se comprueba su huella y se instala encima de la " + appVersion + ". Tus proyectos y preferencias no se tocan, "
                        + "y la versión más nueva no se volverá a instalar sola hasta que la pidas en NOVEDADES."
                color: "#C2B8A6"
                wrapMode: Text.WordWrap
                font.family: theme.ui
                font.pixelSize: 13
            }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                spacing: 10
                ActionButton { label: "Cancelar"; onClicked: versionDialog.close() }
                ActionButton {
                    label: versionDialog.esNueva ? "Instalar" : "Volver a esta versión"
                    tone: "#2FBF71"
                    onClicked: {
                        versionDialog.close();
                        win._instalarVersion(versionDialog.version, versionDialog.esNueva);
                    }
                }
            }
        }
    }

    Popup {
        id: nombreDialog
        property string titulo: ""
        property var alAceptar: null
        //: Con valor, sale la casilla «también la carpeta en disco» (su nombre actual).
        property string carpeta: ""
        property bool conCarpeta: true
        function pedir(titulo, inicial, alAceptar, carpeta) {
            nombreDialog.titulo = titulo;
            nombreDialog.carpeta = carpeta || "";
            nombreDialog.conCarpeta = true;
            nombreDialog.alAceptar = alAceptar;
            campoDialogo.text = inicial;
            nombreDialog.open();
            campoDialogo.forceActiveFocus();
            campoDialogo.selectAll();
        }
        function aceptar() {
            var texto = campoDialogo.text.trim();
            if (!texto) return;
            nombreDialog.close();
            if (nombreDialog.alAceptar) nombreDialog.alAceptar(texto, nombreDialog.carpeta !== "" && nombreDialog.conCarpeta);
        }
        anchors.centerIn: parent
        width: 440
        modal: true
        padding: 24
        background: Rectangle { color: "#16130F"; radius: 12; border.width: 1; border.color: "#2F281F" }
        contentItem: ColumnLayout {
            spacing: 14
            Text { text: nombreDialog.titulo; color: "#FFFFFF"; font.family: theme.ui; font.pixelSize: 18; font.weight: Font.DemiBold }
            TextField {
                id: campoDialogo
                Layout.fillWidth: true
                color: "#FFFFFF"
                font.family: theme.ui
                font.pixelSize: 14
                selectByMouse: true
                background: Rectangle { implicitHeight: 36; radius: 6; color: "#0E0C0A"; border.width: 1; border.color: win.accentColor }
                onAccepted: nombreDialog.aceptar()
            }
            Rectangle {
                visible: nombreDialog.carpeta !== ""
                Layout.fillWidth: true
                implicitHeight: casillaFila.implicitHeight + 14
                radius: 6
                color: casillaRaton.containsMouse ? "#1D1914" : "#110F0C"
                border.width: 1
                border.color: "#2A241C"
                RowLayout {
                    id: casillaFila
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.leftMargin: 10
                    anchors.rightMargin: 10
                    spacing: 10
                    Rectangle {
                        Layout.alignment: Qt.AlignTop
                        Layout.topMargin: 1
                        width: 16; height: 16; radius: 3
                        color: nombreDialog.conCarpeta ? win.accentColor : "transparent"
                        border.width: 1
                        border.color: nombreDialog.conCarpeta ? win.accentColor : "#6A6052"
                        Icon { anchors.centerIn: parent; name: "check"; size: 11; tint: "#0A0A0C"; visible: nombreDialog.conCarpeta }
                    }
                    Column {
                        Layout.fillWidth: true
                        spacing: 2
                        Text {
                            width: parent.width
                            text: "Cambiar también el nombre de la carpeta en disco"
                            color: "#EDE6D8"
                            font.family: theme.ui
                            font.pixelSize: 12
                            wrapMode: Text.WordWrap
                        }
                        Text {
                            width: parent.width
                            text: campoDialogo.text.trim() === nombreDialog.carpeta
                                  ? "La carpeta ya se llama «" + nombreDialog.carpeta + "»."
                                  : "«" + nombreDialog.carpeta + "»  →  «" + campoDialogo.text.trim() + "»   (Explorador, Propiedades y terminal)"
                            color: "#9A9080"
                            font.family: theme.ui
                            font.pixelSize: 11
                            wrapMode: Text.WordWrap
                        }
                    }
                }
                MouseArea {
                    id: casillaRaton
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: nombreDialog.conCarpeta = !nombreDialog.conCarpeta
                }
            }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                spacing: 10
                ActionButton { label: "Cancelar"; onClicked: nombreDialog.close() }
                ActionButton { label: "Aceptar"; tone: win.accentColor; onClicked: nombreDialog.aceptar() }
            }
        }
    }

    Popup {
        id: confirmarDialog
        property string titulo: ""
        property string texto: ""
        property string boton: ""
        property var alAceptar: null
        //: Si no está vacío, hay que escribirlo tal cual para poder aceptar.
        property string escribir: ""
        readonly property bool listo: confirmarDialog.escribir === "" || campoConfirmar.text.trim() === confirmarDialog.escribir
        function pedir(titulo, texto, boton, alAceptar, escribir) {
            confirmarDialog.titulo = titulo;
            confirmarDialog.texto = texto;
            confirmarDialog.boton = boton;
            confirmarDialog.alAceptar = alAceptar;
            confirmarDialog.escribir = escribir || "";
            campoConfirmar.text = "";
            confirmarDialog.open();
            if (confirmarDialog.escribir) campoConfirmar.forceActiveFocus();
        }
        function aceptar() {
            if (!confirmarDialog.listo) return;
            confirmarDialog.close();
            if (confirmarDialog.alAceptar) confirmarDialog.alAceptar();
        }
        anchors.centerIn: parent
        width: 460
        modal: true
        padding: 24
        background: Rectangle { color: "#16130F"; radius: 12; border.width: 1; border.color: "#2F281F" }
        contentItem: ColumnLayout {
            spacing: 14
            Text { text: confirmarDialog.titulo; color: "#FFFFFF"; font.family: theme.ui; font.pixelSize: 18; font.weight: Font.DemiBold; Layout.fillWidth: true; wrapMode: Text.WordWrap }
            Text { text: confirmarDialog.texto; color: "#C2B8A6"; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: theme.ui; font.pixelSize: 13 }
            Text {
                visible: confirmarDialog.escribir !== ""
                text: "Escribe «" + confirmarDialog.escribir + "» para confirmar:"
                color: "#9A9080"
                font.family: theme.ui
                font.pixelSize: 12
            }
            TextField {
                id: campoConfirmar
                visible: confirmarDialog.escribir !== ""
                Layout.fillWidth: true
                color: "#FFFFFF"
                font.family: theme.ui
                font.pixelSize: 14
                selectByMouse: true
                background: Rectangle { implicitHeight: 36; radius: 6; color: "#0E0C0A"; border.width: 1; border.color: confirmarDialog.listo ? "#C0503C" : "#2F281F" }
                onAccepted: confirmarDialog.aceptar()
            }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                spacing: 10
                ActionButton { label: "Cancelar"; onClicked: confirmarDialog.close() }
                ActionButton {
                    label: confirmarDialog.boton
                    enabled: confirmarDialog.listo
                    onClicked: confirmarDialog.aceptar()
                }
            }
        }
    }

    // El aviso de abajo.
    Rectangle {
        id: toast
        property string text: ""
        property bool shown: false
        anchors.horizontalCenter: parent.horizontalCenter
        y: shown ? parent.height - height - 22 : parent.height + 10
        width: Math.min(toastText.implicitWidth + 40, parent.width - 80)
        height: 40
        radius: 20
        color: "#211C16"
        border.width: 1
        border.color: "#332B22"
        z: 50
        Behavior on y { NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
        Text {
            id: toastText
            anchors.centerIn: parent
            width: Math.min(implicitWidth, parent.width - 30)
            elide: Text.ElideRight
            text: toast.text
            color: "#F3EDE2"
            font.family: theme.ui
            font.pixelSize: 12
        }
        Timer { id: toastTimer; interval: 3600; onTriggered: toast.shown = false }
    }

    Shortcut { sequence: "Return"; enabled: win.page === "home"; onActivated: win.openApp(win.selectedApp) }
    // Ctrl+1, Ctrl+2…: la app de ese puesto en el carril.
    Repeater {
        model: app.apps
        delegate: Item {
            required property string modelData
            required property int index
            Shortcut {
                sequence: "Ctrl+" + (index + 1)
                onActivated: { win.selectedApp = modelData; win.page = "home"; }
            }
        }
    }
}
