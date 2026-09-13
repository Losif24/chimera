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
    readonly property var _area: app.workArea()
    width: Math.min(1280, _area.width - 40)
    height: Math.min(760, _area.height - 40)
    x: _area.x + Math.round((_area.width - width) / 2)
    y: _area.y + Math.round((_area.height - height) / 2)
    minimumWidth: 1040
    minimumHeight: 640
    visible: true
    flags: Qt.Window | Qt.FramelessWindowHint | Qt.WindowMinimizeButtonHint
    color: "#0A0907"
    title: "Chimera"

    // Romana clásica para la marca y los títulos: va con los grabados.
    readonly property string display: "Palatino Linotype"
    property string page: "home"
    property string selectedApp: app.pref("selectedApp") === "analysis" ? "analysis" : "code"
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
            secondary: "Añadir proyecto…"
        },
        code: {
            id: "code", name: "CODE", tagline: "Edita con contexto",
            description: "El editor que conoce tu proyecto: pestañas, ir a definición, "
                         + "referencias, y una terminal con tu perfil y los comandos "
                         + "de cada carpeta a mano.",
            features: ["Terminal con autocompletado", "Definiciones y referencias", "Markdown y proyectos"],
            accent: "#D4703F", deep: "#2B130A", icon: appIcons.code,
            secondary: "Abrir carpeta…"
        }
    })
    readonly property var current: win.apps[win.selectedApp]
    readonly property color accentColor: win.current.accent
    readonly property bool currentRunning: !!app.running[win.selectedApp]
    readonly property bool currentLaunching: !!app.launching[win.selectedApp]

    property var projectList: app.projects()
    property var recentList: app.recentCode()
    function refreshLibrary() {
        win.projectList = app.projects();
        win.recentList = app.recentCode();
    }
    onActiveChanged: if (active) refreshLibrary()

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

    function _onReady(role) {
        var awaited = !!win._awaiting[role];
        app.markReady(role);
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
        win.raise();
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
            else if (m.cmd === "focus") win._present();
            else if (m.cmd === "quit") Qt.quit();
        }
    }
    Connections {
        target: app
        function onNotice(message) { win.notify(message); }
    }

    // ── actualizaciones ─────────────────────────────────────────────────────
    readonly property bool updateBusy: updater.state === "checking" || updater.state === "downloading"
    function checkUpdates(userAsked) {
        if (userAsked) win._userAskedUpdate = true;
        updater.check(app.pref("backgroundDownload") === "true");
    }
    property bool _userAskedUpdate: false
    Connections {
        target: updater
        function onChanged() {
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
        if (app.pref("autoUpdate") === "true") Qt.callLater(function() { win.checkUpdates(false); });
    }

    function startInstall() {
        if (updater.state !== "ready") return;
        if (app.anyAppRunning()) installDialog.open();
        else win._runInstaller();
    }
    function _runInstaller() {
        if (updater.install()) Qt.quit();
        else win.notify("No se pudo lanzar el instalador.");
    }
    Timer {
        id: installWait
        interval: 700
        repeat: true
        property int ticks: 0
        onTriggered: {
            ticks++;
            if (!app.anyAppRunning()) { stop(); win._runInstaller(); }
            else if (ticks > 120) { stop(); win.notify("Guarda y cierra CODE y ANÁLISIS para actualizar."); }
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
        signal clicked()
        implicitWidth: Math.max(buttonText.implicitWidth + 40, primary ? 220 : 0)
        implicitHeight: primary ? 56 : 38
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
            font.pixelSize: button.primary ? 19 : 13
            font.weight: button.primary ? Font.Bold : Font.DemiBold
            font.letterSpacing: button.primary ? 3 : 0.6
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
                NavTab { label: "BIBLIOTECA"; active: win.page === "library"; onClicked: { win.refreshLibrary(); win.page = "library"; } }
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
                        text: updater.state === "ready" ? "ACTUALIZAR A " + updater.latestVersion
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
                Layout.preferredWidth: 248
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
                        model: ["code", "analysis"]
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
                            Layout.preferredHeight: 74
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
                                width: 44; height: 44
                                anchors.left: parent.left
                                anchors.leftMargin: 16
                                anchors.verticalCenter: parent.verticalCenter
                                smooth: true
                                mipmap: true
                            }
                            Column {
                                anchors.left: tileIcon.right
                                anchors.leftMargin: 14
                                anchors.verticalCenter: parent.verticalCenter
                                spacing: 4
                                Text {
                                    text: tile.info.name
                                    color: "#FFFFFF"
                                    font.family: win.display
                                    font.pixelSize: 16
                                    font.weight: Font.Bold
                                    font.letterSpacing: 1.5
                                }
                                Row {
                                    spacing: 6
                                    Rectangle {
                                        width: 7; height: 7; radius: 4
                                        anchors.verticalCenter: parent.verticalCenter
                                        color: tile.running ? "#2FBF71" : tile.launching ? tile.info.accent : "#3F3528"
                                    }
                                    Text {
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
                                    : updater.state === "downloading" ? "Descargando " + updater.latestVersion + "…"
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
                currentIndex: ["home", "library", "news", "settings"].indexOf(win.page)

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
                        spacing: 26

                        // La portada.
                        Rectangle {
                            id: hero
                            Layout.fillWidth: true
                            Layout.preferredHeight: Math.max(380, Math.min(470, win.height - 290))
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
                            // La portada animada: el grabado de Belerofonte y la
                            // Quimera en un bucle de 8 s con alfa (color a la
                            // izquierda, alfa a la derecha, ver shaders/alpha_video.frag).
                            // Hasta el primer fotograma, o sin vídeo, la lámina fija.
                            Video {
                                id: portada
                                readonly property bool wanted: String(heroVideo).length > 0
                                    && win.page === "home" && win.visible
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
                                layer.enabled: shown || wanted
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
                                anchors.leftMargin: 44
                                anchors.bottom: parent.bottom
                                anchors.bottomMargin: 38
                                width: Math.min(520, hero.width * 0.55)
                                spacing: 0

                                NumberAnimation on opacity { id: heroFade; from: 0.25; to: 1; duration: 320; running: false }

                                RowLayout {
                                    spacing: 16
                                    Image {
                                        source: win.current.icon
                                        sourceSize.width: 128
                                        sourceSize.height: 128
                                        Layout.preferredWidth: 58
                                        Layout.preferredHeight: 58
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
                                            font.pixelSize: 58
                                            font.weight: Font.Bold
                                            font.letterSpacing: 2
                                        }
                                    }
                                }
                                Text {
                                    Layout.topMargin: 8
                                    text: win.current.tagline
                                    color: "#F3EDE2"
                                    font.family: theme.ui
                                    font.pixelSize: 19
                                    font.weight: Font.DemiBold
                                }
                                Text {
                                    Layout.topMargin: 8
                                    Layout.fillWidth: true
                                    text: win.current.description
                                    color: "#C2B8A6"
                                    font.family: theme.ui
                                    font.pixelSize: 13
                                    lineHeight: 1.25
                                    wrapMode: Text.WordWrap
                                }
                                Flow {
                                    Layout.topMargin: 14
                                    Layout.fillWidth: true
                                    spacing: 8
                                    Repeater {
                                        model: win.current.features
                                        delegate: Rectangle {
                                            required property string modelData
                                            width: featureText.implicitWidth + 22
                                            height: 26
                                            radius: 13
                                            color: "#6613100D"
                                            border.width: 1
                                            border.color: "#33FFFFFF"
                                            Text {
                                                id: featureText
                                                anchors.centerIn: parent
                                                text: modelData
                                                color: "#E4DCCD"
                                                font.family: theme.ui
                                                font.pixelSize: 11
                                            }
                                        }
                                    }
                                }
                                RowLayout {
                                    Layout.topMargin: 24
                                    spacing: 14
                                    ActionButton {
                                        primary: true
                                        busy: win.currentLaunching
                                        label: win.currentLaunching ? "ABRIENDO…" : win.currentRunning ? "MOSTRAR" : "ABRIR"
                                        onClicked: win.openApp(win.selectedApp)
                                    }
                                    ActionButton {
                                        label: win.current.secondary
                                        onClicked: {
                                            if (win.selectedApp === "code") folderDialog.open();
                                            else win.openApp("analysis", { cmd: "addProject" });
                                        }
                                    }
                                    // La carga: el sello de la app gira mientras arranca.
                                    Image {
                                        visible: win.currentLaunching
                                        Layout.preferredWidth: 46
                                        Layout.preferredHeight: 46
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
                            spacing: 12
                            RowLayout {
                                Layout.fillWidth: true
                                SectionTitle { text: win.selectedApp === "code" ? "CONTINUAR EN CODE" : "TUS PROYECTOS" }
                                Item { Layout.fillWidth: true }
                                Text {
                                    text: "Ver biblioteca  ›"
                                    color: libraryLink.containsMouse ? "#FFFFFF" : "#9A9080"
                                    font.family: theme.ui
                                    font.pixelSize: 12
                                    MouseArea { id: libraryLink; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { win.refreshLibrary(); win.page = "library"; } }
                                }
                            }
                            ListView {
                                id: continueList
                                Layout.fillWidth: true
                                Layout.preferredHeight: count > 0 ? 112 : 0
                                visible: count > 0
                                orientation: ListView.Horizontal
                                spacing: 12
                                clip: true
                                boundsBehavior: Flickable.StopAtBounds
                                model: win.selectedApp === "code" ? win.recentList : win.projectList.slice(0, 10)
                                ScrollBar.horizontal: ThinScrollBar { visible: size < 1.0 }
                                delegate: Rectangle {
                                    id: card
                                    required property var modelData
                                    readonly property bool isCode: win.selectedApp === "code"
                                    width: 250
                                    height: 104
                                    radius: 10
                                    color: cardMouse.containsMouse ? "#1B1712" : "#14110E"
                                    border.width: 1
                                    border.color: cardMouse.containsMouse ? Qt.darker(win.current.accent, 1.6) : "#221E18"
                                    Behavior on color { ColorAnimation { duration: 120 } }
                                    Column {
                                        anchors.fill: parent
                                        anchors.margins: 16
                                        spacing: 6
                                        Text {
                                            text: card.isCode ? (card.modelData.kind === "project" ? "PROYECTO" : "CARPETA")
                                                              : (card.modelData.languages || []).slice(0, 3).join(" · ").toUpperCase() || "PROYECTO"
                                            color: win.current.accent
                                            font.family: win.display
                                            font.pixelSize: 10
                                            font.weight: Font.Bold
                                            font.letterSpacing: 1.5
                                        }
                                        Text {
                                            width: parent.width
                                            text: card.isCode ? card.modelData.title : card.modelData.name
                                            color: "#FFFFFF"
                                            font.family: theme.ui
                                            font.pixelSize: 15
                                            font.weight: Font.DemiBold
                                            elide: Text.ElideRight
                                        }
                                        Text {
                                            width: parent.width
                                            text: card.isCode ? card.modelData.subtitle
                                                              : card.modelData.files + " archivos · " + Number(card.modelData.lines).toLocaleString(Qt.locale("es_CO"), "f", 0) + " líneas"
                                            color: "#9A9080"
                                            font.family: theme.ui
                                            font.pixelSize: 11
                                            elide: Text.ElideMiddle
                                        }
                                    }
                                    MouseArea {
                                        id: cardMouse
                                        anchors.fill: parent
                                        hoverEnabled: true
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: {
                                            if (!card.isCode) win.openApp("analysis", { cmd: "openProject", name: card.modelData.name });
                                            else if (card.modelData.kind === "project") win.openApp("code", { cmd: "openProject", name: card.modelData.value });
                                            else win.openApp("code", { cmd: "openFolder", folder: card.modelData.value });
                                        }
                                    }
                                }
                            }
                            Text {
                                visible: continueList.count === 0
                                text: win.selectedApp === "code" ? "Aún no has abierto nada en CODE. Pulsa ABRIR o «Abrir carpeta…»."
                                                                 : "Aún no hay proyectos. Pulsa «Añadir proyecto…» para indexar el primero."
                                color: "#7C7264"
                                font.family: theme.ui
                                font.pixelSize: 12
                            }
                        }
                    }
                }

                // ═══ BIBLIOTECA ═══════════════════════════════════════════
                Item {
                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: 28
                        spacing: 16
                        RowLayout {
                            Layout.fillWidth: true
                            ColumnLayout {
                                spacing: 2
                                Text { text: "BIBLIOTECA"; color: "#FFFFFF"; font.family: win.display; font.pixelSize: 28; font.weight: Font.Bold; font.letterSpacing: 2 }
                                Text { text: win.projectList.length + (win.projectList.length === 1 ? " proyecto indexado" : " proyectos indexados"); color: "#9A9080"; font.family: theme.ui; font.pixelSize: 12 }
                            }
                            Item { Layout.fillWidth: true }
                            ActionButton { label: "Añadir proyecto…"; tone: win.apps.analysis.accent; onClicked: win.openApp("analysis", { cmd: "addProject" }) }
                        }
                        ListView {
                            id: libraryList
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            clip: true
                            spacing: 8
                            boundsBehavior: Flickable.StopAtBounds
                            model: win.projectList
                            ScrollBar.vertical: ThinScrollBar { visible: size < 1.0 }
                            delegate: Rectangle {
                                id: row
                                required property var modelData
                                width: libraryList.width - 10
                                height: 72
                                radius: 10
                                color: rowMouse.containsMouse ? "#191510" : "#13100D"
                                border.width: 1
                                border.color: "#211C16"
                                MouseArea { id: rowMouse; anchors.fill: parent; hoverEnabled: true }
                                RowLayout {
                                    anchors.fill: parent
                                    anchors.leftMargin: 18
                                    anchors.rightMargin: 14
                                    spacing: 16
                                    ColumnLayout {
                                        Layout.fillWidth: true
                                        spacing: 4
                                        RowLayout {
                                            spacing: 10
                                            Text { text: row.modelData.name; color: "#FFFFFF"; font.family: theme.ui; font.pixelSize: 15; font.weight: Font.DemiBold }
                                            Text {
                                                visible: !row.modelData.exists
                                                text: "carpeta no encontrada"
                                                color: "#EF5350"
                                                font.family: theme.ui
                                                font.pixelSize: 11
                                            }
                                        }
                                        Text {
                                            Layout.fillWidth: true
                                            text: row.modelData.root
                                            color: "#8A806F"
                                            font.family: theme.ui
                                            font.pixelSize: 11
                                            elide: Text.ElideMiddle
                                        }
                                    }
                                    Text {
                                        text: row.modelData.files + " archivos\n" + Number(row.modelData.lines).toLocaleString(Qt.locale("es_CO"), "f", 0) + " líneas"
                                        color: "#B0A694"
                                        horizontalAlignment: Text.AlignRight
                                        font.family: theme.ui
                                        font.pixelSize: 11
                                        Layout.preferredWidth: 110
                                    }
                                    Text {
                                        text: (row.modelData.languages || []).slice(0, 4).join(" · ") + "\n" + row.modelData.when
                                        color: "#8A806F"
                                        font.family: theme.ui
                                        font.pixelSize: 11
                                        Layout.preferredWidth: 170
                                        elide: Text.ElideRight
                                    }
                                    ActionButton { label: "ANÁLISIS"; enabled: row.modelData.exists; onClicked: win.openApp("analysis", { cmd: "openProject", name: row.modelData.name }) }
                                    ActionButton { label: "CODE"; enabled: row.modelData.exists; onClicked: win.openApp("code", { cmd: "openProject", name: row.modelData.name }) }
                                }
                            }
                        }
                        Text {
                            visible: libraryList.count === 0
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
                                            text: updater.state === "ready" ? "Chimera " + updater.latestVersion + " está lista"
                                                : updater.state === "downloading" ? "Descargando Chimera " + updater.latestVersion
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
                                                : "Instalada: " + appVersion + (updater.latestVersion ? "  ·  Última publicada: " + updater.latestVersion + (updater.publishedAt ? " (" + updater.publishedAt + ")" : "") : "")
                                            color: updater.state === "error" ? "#EF9A9A" : "#9A9080"
                                            font.family: theme.ui
                                            font.pixelSize: 12
                                            wrapMode: Text.WordWrap
                                        }
                                    }
                                    ActionButton {
                                        visible: updater.state !== "ready" && updater.state !== "downloading"
                                        label: updater.state === "available" ? "Descargar" : "Buscar ahora"
                                        busy: win.updateBusy
                                        onClicked: updater.state === "available" ? updater.download() : win.checkUpdates(true)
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
                                        label: "ACTUALIZAR"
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
            }
        }
    }

    FolderDialog {
        id: folderDialog
        title: "Abrir carpeta en CODE"
        onAccepted: win.openApp("code", { cmd: "openFolder", folder: app.localPath(selectedFolder.toString()) })
    }

    // Antes de instalar: CODE y ANÁLISIS se cierran (CODE pregunta si hay
    // cambios sin guardar) y el instalador sólo arranca cuando ya no corren.
    Popup {
        id: installDialog
        anchors.centerIn: parent
        width: 460
        modal: true
        padding: 24
        background: Rectangle { color: "#16130F"; radius: 12; border.width: 1; border.color: "#2F281F" }
        contentItem: ColumnLayout {
            spacing: 14
            Text { text: "Actualizar a " + updater.latestVersion; color: "#FFFFFF"; font.family: theme.ui; font.pixelSize: 18; font.weight: Font.DemiBold }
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
                ActionButton { label: "Más tarde"; onClicked: installDialog.close() }
                ActionButton {
                    label: "Cerrar y actualizar"
                    tone: "#2FBF71"
                    onClicked: {
                        installDialog.close();
                        app.closeApps();
                        installWait.ticks = 0;
                        installWait.start();
                        win.notify("Esperando a que se cierren CODE y ANÁLISIS…");
                    }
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
    Shortcut { sequence: "Ctrl+1"; onActivated: { win.selectedApp = "code"; win.page = "home"; } }
    Shortcut { sequence: "Ctrl+2"; onActivated: { win.selectedApp = "analysis"; win.page = "home"; } }
}
