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

    Rectangle { anchors.fill: parent; color: theme.canvas }

    GraphItem {
        id: canvas
        anchors.fill: parent
        insetTop: settingsRow.y + settingsRow.height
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

    // ── las vistas: una fila por familia (conexiones arriba, medidas abajo) ─
    Rectangle {
        id: modeBar
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.margins: theme.space_3
        width: modeColumn.width + 8
        height: modeColumn.height + 8
        radius: theme.radius
        color: Qt.alpha(theme.overlay, 0.94)
        border.width: 1
        border.color: theme.border

        Column {
            id: modeColumn
            anchors.centerIn: parent
            spacing: 4

            Repeater {
                model: ["grafo", "grafica"]

                delegate: Row {
                    id: familyRow
                    required property string modelData
                    spacing: 2

                    Repeater {
                        model: app.modes.filter(function(vista) {
                            return vista.group === familyRow.modelData;
                        })

                        delegate: Item {
                            id: modeTab
                            required property var modelData
                            width: modeLabel.width + 22
                            height: 28
                            readonly property bool current: app.graph.mode === modeTab.modelData.id
                            // Encendida = bloque invertido; sin invertir (otro tema), el acento de siempre.
                            readonly property color ink: current
                                ? (theme.invert ? theme.ink_inverse : theme.accent)
                                : modeMouse.containsMouse ? theme.ink : theme.ink_faint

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
                                    text: modeTab.modelData.label
                                    color: modeTab.ink
                                    font.pixelSize: theme.small
                                    font.family: theme.ui
                                    font.weight: modeTab.current ? Font.DemiBold : Font.Normal
                                    anchors.verticalCenter: parent.verticalCenter
                                    Behavior on color { ColorAnimation { duration: theme.fast } }
                                }
                            }
                            MouseArea {
                                id: modeMouse
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: app.graph.setMode(modeTab.modelData.id)
                                ToolTip.visible: containsMouse
                                ToolTip.delay: 600
                                ToolTip.text: modeTab.modelData.hint
                            }
                        }
                    }
                }
            }
        }
    }

    // ── ajustes de la vista actual ──────────────────────────────────────────
    Row {
        id: settingsRow
        anchors.top: modeBar.bottom
        anchors.left: modeBar.left
        anchors.topMargin: theme.space_2
        spacing: 6

        Pill {
            label: "colorear por papel"
            checked: app.graph.byRole
            onToggled: app.graph.setByRole(!app.graph.byRole)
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
            onClicked: { app.graph.copyImage(); root.flash("Imagen copiada"); }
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
