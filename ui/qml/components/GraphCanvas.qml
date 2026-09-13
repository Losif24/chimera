// GraphCanvas.qml — el lienzo del grafo y sus mandos flotantes.
//
// Los mandos van ENCIMA del dibujo y no en una barra aparte: ocupan un rincón
// que de todas formas está vacío, y así el grafo se queda con toda la ventana.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import chimera 1.0

Item {
    id: root

    //: La ponen Main.qml: los paneles laterales no son cosa de este
    //: archivo, así que esto sólo dice si están ocultos ahora mismo —para
    //: pintar la flecha del botón hacia dentro o hacia fuera— y pide el
    //: cambio con una señal en vez de tocarlos directamente.
    property bool fullscreen: false

    signal hovered(string path)
    signal picked(string path)
    signal activated(string path)
    signal cleared()
    signal menuRequested(string path, real x, real y)
    signal flash(string message)
    signal fullscreenToggled()

    function fit() { canvas.fit(); }
    function centreOn(path) { canvas.centre_on(path); }
    function zoomIn() { canvas.zoom_by(1.25); }
    function zoomOut() { canvas.zoom_by(0.8); }
    function askForPng() { pngDialog.open(); }

    Rectangle { anchors.fill: parent; color: theme.canvas }

    GraphItem {
        id: canvas
        anchors.fill: parent

        onNodeHovered: function(path) { root.hovered(path); app.graph.hover(path); }
        onNodeClicked: function(path) { root.picked(path); }
        onNodeActivated: function(path) { root.activated(path); }
        onBackgroundClicked: root.cleared()
        onNodeMenuRequested: function(path, x, y) { root.menuRequested(path, x, y); }

        Component.onCompleted: app.graph.attach(canvas)
    }

    // ── las vistas ──────────────────────────────────────────────────────────
    // Una fila por familia y no las siete seguidas: con siete pastillas la
    // fila medía ~690 px y la columna del grafo ronda los 540, así que las dos
    // últimas —«Reparto» y «Tamaños»— se dibujaban por debajo del panel de
    // informes: invisibles, y sin forma de pulsarlas con el ratón. Partirla
    // por `group` (ver `MODES` en `ui/bridge.py`) además dice algo cierto: las
    // de arriba dibujan CONEXIONES entre archivos, las de abajo MEDIDAS de los
    // archivos. Y no se puede desbordar otra vez sin que alguien meta una
    // quinta vista en la misma familia.
    Rectangle {
        id: modeBar
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.margins: theme.space_3
        width: modeColumn.width + 8
        height: modeColumn.height + 8
        radius: theme.radius
        color: Qt.rgba(0.09, 0.09, 0.12, 0.92)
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

                            Rectangle {
                                anchors.fill: parent
                                radius: theme.radius_small
                                color: modeTab.current ? theme.accent_soft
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
                                    tint: modeTab.current ? theme.accent : theme.ink_faint
                                    anchors.verticalCenter: parent.verticalCenter
                                }
                                Text {
                                    text: modeTab.modelData.label
                                    color: modeTab.current ? theme.accent
                                         : modeMouse.containsMouse ? theme.ink : theme.ink_faint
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
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.rightMargin: theme.space_3
        anchors.bottomMargin: theme.space_3
        spacing: 5

        IconButton {
            iconName: root.fullscreen ? "compress" : "expand"
            active: root.fullscreen
            tip: (root.fullscreen ? "Salir de pantalla completa" : "Pantalla completa")
                 + "  (F11)"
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
            root.flash(written ? "Guardado en " + written
                               : "No se ha podido guardar");
        }
    }
}
