// GraphCanvas.qml — el lienzo del grafo y sus mandos flotantes encima.
// El lienzo sabe qué tapan los mandos (insets) y encaja el dibujo en lo que queda libre.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import chimera 1.0

Item {
    id: root

    //: Si los paneles laterales están ocultos; los mueve Main.qml.
    property bool fullscreen: false
    //: Dónde está el archivo bajo el ratón, en coordenadas de este lienzo.
    readonly property rect hoveredBox: canvas.hoveredBox

    signal hovered(string path)
    signal picked(string path)
    signal activated(string path)
    signal cleared()
    signal menuRequested(string path, real x, real y)
    signal zoneMenuRequested(string folder, real x, real y)
    signal dropped(string path, string folder)
    signal flash(string message)
    signal fullscreenToggled()
    //: El archivo que se lleva pegado al ratón para soltarlo en otra carpeta ("" si ninguno).
    readonly property string carrying: canvas.carrying

    function fit() { canvas.fit(); }
    function vecino(path, dx, dy) { return canvas.vecino(path, dx, dy); }
    function asegurarVisible(path) { canvas.asegurarVisible(path); }
    function centreOn(path) { canvas.centre_on(path); }
    function zoomIn() { canvas.zoom_by(1.25); }
    function zoomOut() { canvas.zoom_by(0.8); }
    function askForPng() { pngDialog.open(); }
    //: La leyenda se recuerda abierta o cerrada entre sesiones (tecla L).
    property bool leyendaAbierta: app.uiPref("leyenda") === "1"
    readonly property bool esMapa: ["rama", "capas", "vecindario", "peso"].indexOf(app.graph.mode) >= 0
    function alternarLeyenda() {
        leyendaAbierta = !leyendaAbierta;
        app.setUiPref("leyenda", leyendaAbierta ? "1" : "0");
    }

    Rectangle { anchors.fill: parent; color: theme.canvas }

    GraphItem {
        id: canvas
        anchors.fill: parent
        insetTop: cabecera.y + cabecera.height
        insetRight: tools.width + theme.space_3

        onNodeHovered: function(path) { root.hovered(path); app.graph.hover(path); }
        onNodeClicked: function(path) { root.picked(path); }
        onNodeActivated: function(path) { root.activated(path); }
        onBackgroundClicked: root.cleared()
        onNodeMenuRequested: function(path, x, y) { root.menuRequested(path, x, y); }
        onZoneMenuRequested: function(folder, x, y) { root.zoneMenuRequested(folder, x, y); }
        onNodeDropped: function(path, folder) { root.dropped(path, folder); }

        Component.onCompleted: app.graph.attach(canvas)
    }

    // ── las vistas y sus ajustes: una fila; lo que no cabe baja a la siguiente ─
    Flow {
        id: cabecera
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.margins: theme.space_3
        anchors.rightMargin: theme.space_3 + 40
        spacing: 6

        // Iconos para no tapar el mapa; la activa lleva su nombre y todas lo dicen al pasar (y 1…7).
        Rectangle {
            id: modeBar
            width: modeRow.width + 8
            height: modeRow.height + 8
            radius: theme.radius
            color: Qt.alpha(theme.overlay, 0.94)
            border.width: 1
            border.color: theme.border

            Row {
                id: modeRow
                anchors.centerIn: parent
                spacing: 2

                Repeater {
                    model: app.modes
                    delegate: Row {
                        id: celda
                        required property var modelData
                        required property int index
                        spacing: 2
                        // Una raya fina entre las vistas de conexiones y las de medidas.
                        Rectangle {
                            visible: celda.index > 0 && app.modes[celda.index - 1].group !== celda.modelData.group
                            width: 1
                            height: (theme.mode_h || 28) - 8
                            anchors.verticalCenter: parent.verticalCenter
                            color: theme.border_strong
                        }
                        Item {
                            id: modeTab
                            readonly property var modelData: celda.modelData
                            readonly property bool current: app.graph.mode === modelData.id
                            width: current ? modeLabel.width + 20 : (theme.mode_h || 28)
                            height: theme.mode_h || 28
                            // Encendida = bloque invertido; sin invertir (otro tema), el acento de siempre.
                            readonly property color ink: current
                                ? (theme.invert ? theme.ink_inverse : theme.accent)
                                : modeMouse.containsMouse ? theme.ink : theme.ink_faint
                            Behavior on width { NumberAnimation { duration: theme.fast; easing.type: Easing.OutCubic } }

                            Rectangle {
                                anchors.fill: parent
                                radius: theme.radius_small
                                color: modeTab.current ? (theme.invert ? theme.accent : theme.accent_soft)
                                     : modeMouse.containsMouse ? theme.raised : "transparent"
                                Behavior on color { ColorAnimation { duration: theme.fast } }
                            }
                            Row {
                                id: modeLabel
                                anchors.centerIn: parent
                                spacing: 6
                                Icon {
                                    name: modeTab.modelData.icon
                                    size: 14
                                    tint: modeTab.ink
                                    anchors.verticalCenter: parent.verticalCenter
                                }
                                Text {
                                    visible: modeTab.current
                                    text: modeTab.modelData.label
                                    color: modeTab.ink
                                    font.pixelSize: theme.small
                                    font.family: theme.ui
                                    font.weight: Font.DemiBold
                                    anchors.verticalCenter: parent.verticalCenter
                                }
                            }
                            MouseArea {
                                id: modeMouse
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: app.graph.setMode(modeTab.modelData.id)
                                ToolTip.visible: containsMouse
                                ToolTip.delay: 350
                                ToolTip.text: modeTab.modelData.label + "  (" + (celda.index + 1) + ")\n"
                                              + modeTab.modelData.hint
                            }
                        }
                    }
                }
            }
        }

        // ── ajustes de la vista actual, al lado de las vistas ───────────────
        Item {
            width: settingsRow.width
            height: modeBar.height
            Row {
                id: settingsRow
                anchors.verticalCenter: parent.verticalCenter
                spacing: 6

                Pill {
                    label: "colorear por papel"
                    checked: app.graph.byRole
                    onToggled: app.graph.setByRole(!app.graph.byRole)
                }
                Pill {
                    label: "sin pruebas ni ejemplos"
                    visible: app.graph.accesorios > 0
                    checked: app.graph.enfoque
                    tip: "Quita del dibujo " + app.graph.accesorios + " archivos de pruebas, ejemplos y "
                         + "documentación: queda el producto. La lista y los informes no cambian."
                    onToggled: {
                        app.graph.setEnfoque(!app.graph.enfoque);
                        app.setUiPref("sinAccesorios", app.graph.enfoque ? "1" : "0");
                    }
                    Component.onCompleted: if (app.uiPref("sinAccesorios") === "1") app.graph.setEnfoque(true)
                }
                Pill {
                    label: "cómo se lee"
                    iconName: "info"
                    visible: root.esMapa
                    checked: root.leyendaAbierta
                    onToggled: root.alternarLeyenda()
                }
                Pill {
                    label: "sólo hacia atrás"
                    checked: app.graph.onlyBackward
                    visible: app.graph.mode === "capas"
                    onToggled: app.graph.setOnlyBackward(!app.graph.onlyBackward)
                }
                Row {
                    spacing: 4
                    visible: app.graph.mode === "vecindario"
                    Repeater {
                        model: [1, 2, 3, 4]
                        delegate: Pill {
                            required property int modelData
                            label: modelData + (modelData === 1 ? " salto" : " saltos")
                            checked: app.graph.hops === modelData
                            onToggled: app.graph.setHops(modelData)
                        }
                    }
                }
            }
        }
    }

    Leyenda {
        anchors.top: cabecera.bottom
        anchors.left: cabecera.left
        anchors.topMargin: theme.space_2
        visible: root.leyendaAbierta && root.esMapa && canvas.carrying === ""
        modo: app.graph.mode
        porPapel: app.graph.byRole
        onCerrar: root.alternarLeyenda()
    }

    // ── zoom y exportación ──────────────────────────────────────────────────
    Column {
        id: tools
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.rightMargin: theme.space_3
        anchors.bottomMargin: theme.space_3
        spacing: 5

        IconButton {
            iconName: root.fullscreen ? "compress" : "expand"
            active: root.fullscreen
            tip: (root.fullscreen ? "Salir de pantalla completa" : "Pantalla completa") + "  (F11)"
            onClicked: root.fullscreenToggled()
        }
        IconButton {
            iconName: "fit"
            tip: "Encajar todo  (F)"
            onClicked: canvas.fit()
        }
        IconButton {
            iconName: "zoom-in"
            tip: "Acercar  (+ o rueda)"
            onClicked: canvas.zoom_by(1.25)
        }
        IconButton {
            iconName: "zoom-out"
            tip: "Alejar  (- o rueda)"
            onClicked: canvas.zoom_by(0.8)
        }
        IconButton {
            iconName: "image"
            tip: "Copiar el grafo como imagen  (Ctrl+Shift+C)"
            onClicked: {
                var r = app.graph.copyImage();
                root.flash(r ? "Imagen copiada · " + r : "No se pudo copiar la imagen");
            }
        }
        IconButton {
            iconName: "save"
            tip: "Guardar el grafo como PNG  (Ctrl+S)"
            onClicked: pngDialog.open()
        }
    }

    FolderDialog {
        id: pngDialog
        title: "¿Dónde se guarda la imagen?"
        onAccepted: {
            var written = app.graph.savePng(selectedFolder);
            root.flash(written ? "Guardado en " + written : "No se ha podido guardar");
        }
    }
}
