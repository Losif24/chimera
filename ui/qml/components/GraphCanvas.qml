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

    function fit() { canvas.encajar(); }
    //: Abre el buscador del dibujo (lupa o Ctrl+F con el lienzo enfocado).
    function buscar() { buscador.abrir(); }
    function vecino(path, dx, dy) { return canvas.vecino(path, dx, dy); }
    function asegurarVisible(path) { canvas.asegurarVisible(path); }
    function centreOn(path) { canvas.centre_on(path); }
    function zoomIn() { canvas.acercar(1.25); }
    function zoomOut() { canvas.acercar(0.8); }
    function askForPng() { exportMenu.popup(saveButton, -exportMenu.width - 6, 0); }
    function exportarComo(formato) { pngDialog.formato = formato; pngDialog.open(); }
    //: «Sin pruebas ni ejemplos», recordado entre sesiones (lo usan la pastilla y Ctrl+K).
    function alternarEnfoque() {
        app.graph.setEnfoque(!app.graph.enfoque);
        app.setUiPref("sinAccesorios", app.graph.enfoque ? "1" : "0");
    }
    //: La leyenda se recuerda abierta o cerrada entre sesiones (tecla L).
    property bool leyendaAbierta: app.uiPref("leyenda") === "1"
    readonly property bool esMapa: ["rama", "capas", "vecindario", "peso"].indexOf(app.graph.mode) >= 0
    function alternarLeyenda() {
        leyendaAbierta = !leyendaAbierta;
        app.setUiPref("leyenda", leyendaAbierta ? "1" : "0");
    }

    Rectangle { anchors.fill: parent; color: theme.canvas }

    Text {
        z: 4
        anchors.centerIn: parent
        visible: root.dibujando
        text: "Dibujando…"
        color: theme.ink_dim
        font.pixelSize: theme.medium
        font.family: theme.ui
    }

    // Maquetando en otro hilo (proyectos grandes): una raya fina que corre por arriba; la ventana sigue viva.
    Item {
        id: progreso
        z: 5
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        height: 2
        visible: app.graph.construyendo
        clip: true
        Rectangle {
            width: progreso.width * 0.22
            height: progreso.height
            color: theme.ink_dim
            NumberAnimation on x {
                from: -progreso.width * 0.22
                to: progreso.width
                duration: 900
                loops: Animation.Infinite
                running: progreso.visible
                easing.type: Easing.InOutQuad
            }
        }
    }

    // Si la escena nueva tarda (más de 180 ms), la anterior se apaga y un rótulo dice qué pasa:
    // ver el dibujo de otra gráfica con la nueva elegida parecía un error. Lo rápido no parpadea.
    property bool dibujando: false
    Timer {
        interval: 180
        running: app.graph.construyendo
        onTriggered: root.dibujando = app.graph.construyendo
    }
    Connections {
        target: app.graph
        function onConstruyendoChanged() { if (!app.graph.construyendo) root.dibujando = false; }
    }

    GraphItem {
        id: canvas
        anchors.fill: parent
        opacity: root.dibujando ? 0.18 : 1
        Behavior on opacity { NumberAnimation { duration: theme.fast } }
        insetTop: cabecera.y + cabecera.height + (migas.visible ? migas.height + 8 : 0)
        insetRight: tools.width + theme.space_3

        onNodeHovered: function(path) { root.hovered(path); app.graph.hover(path); }
        onNodeClicked: function(path) { root.picked(path); }
        onNodeActivated: function(path) { root.activated(path); }
        onBackgroundClicked: root.cleared()
        onNodeMenuRequested: function(path, x, y) { root.menuRequested(path, x, y); }
        onZoneMenuRequested: function(folder, x, y) { root.zoneMenuRequested(folder, x, y); }
        onNodeDropped: function(path, folder) { root.dropped(path, folder); }

        // Ctrl+F es de la lista de archivos para la ventana; con el lienzo enfocado busca en el dibujo.
        // Esc, con el buscador abierto, lo cierra y vuelve a donde se estaba.
        function _esBuscar(event) {
            return event.key === Qt.Key_F
                && (event.modifiers & (Qt.ControlModifier | Qt.ShiftModifier | Qt.AltModifier)) === Qt.ControlModifier;
        }
        Keys.onShortcutOverride: function(event) {
            if (canvas._esBuscar(event) || (event.key === Qt.Key_Escape && buscador.abierto)) event.accepted = true;
        }
        Keys.onPressed: function(event) {
            if (canvas._esBuscar(event)) { buscador.abrir(); event.accepted = true; }
            else if (event.key === Qt.Key_Escape && buscador.abierto) { buscador.cerrar(true); event.accepted = true; }
        }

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

        // Iconos para no tapar el mapa; la activa lleva su nombre y todas lo dicen al pasar (y 1…8).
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
                            objectName: "modo_" + celda.modelData.id
                            readonly property var modelData: celda.modelData
                            readonly property bool current: app.graph.mode === modelData.id
                            // Ancho fijo: si la pulsada se ensanchara, las vecinas se correrían y un clic en
                            // cola (la ventana va ocupada al cambiar) caería en otra vista. El nombre va fuera.
                            width: theme.mode_h || 28
                            height: theme.mode_h || 28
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

        // El nombre de la vista actual, fuera de la barra: así las pestañas no cambian de sitio al pulsar.
        Rectangle {
            height: modeBar.height
            width: nombreVista.implicitWidth + 24
            radius: theme.radius
            color: theme.invert ? theme.accent : theme.accent_soft
            Text {
                id: nombreVista
                anchors.centerIn: parent
                text: app.modes.filter(function(m) { return m.id === app.graph.mode; }).map(function(m) { return m.label; })[0] || ""
                color: theme.invert ? theme.ink_inverse : theme.accent
                font.pixelSize: theme.small
                font.family: theme.ui
                font.weight: Font.DemiBold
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
                    label: "por módulos"
                    visible: app.graph.mode === "rama"
                    checked: app.graph.porModulos
                    tip: app.graph.porModulos
                         ? "Ahora: carpeta a carpeta (doble clic para entrar). Apágalo para ver el proyecto entero."
                         : "Ahora: el proyecto entero. Enciéndelo para verlo por módulos y entrar carpeta a carpeta."
                    onToggled: app.graph.setPorModulos(!app.graph.porModulos)
                }
                Pill {
                    label: "sin pruebas ni ejemplos"
                    visible: app.graph.accesorios > 0
                    checked: app.graph.enfoque
                    tip: "Quita del dibujo " + app.graph.accesorios + " archivos de pruebas, ejemplos y "
                         + "documentación: queda el producto. La lista y los informes no cambian."
                    onToggled: root.alternarEnfoque()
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

    // ── dónde se está en la rama por módulos: proyecto › carpeta › …; cada miga vuelve a su nivel ─
    Row {
        id: migas
        anchors.top: cabecera.bottom
        anchors.left: cabecera.left
        anchors.topMargin: 8
        spacing: 6
        visible: app.graph.mode === "rama" && app.graph.ramaMigas.length > 0
        Repeater {
            model: app.graph.ramaMigas
            delegate: Row {
                required property var modelData
                required property int index
                readonly property bool ultima: index === app.graph.ramaMigas.length - 1
                spacing: 6
                Text {
                    visible: index > 0
                    text: "›"
                    color: theme.ink_faint
                    font.pixelSize: theme.body
                    font.family: theme.ui
                    anchors.verticalCenter: parent.verticalCenter
                }
                Text {
                    text: modelData.nombre
                    color: ultima ? theme.ink : (miga.containsMouse ? theme.ink : theme.ink_faint)
                    font.pixelSize: theme.body
                    font.family: theme.ui
                    font.weight: ultima ? Font.DemiBold : Font.Normal
                    anchors.verticalCenter: parent.verticalCenter
                    MouseArea {
                        id: miga
                        anchors.fill: parent
                        anchors.margins: -4
                        enabled: !parent.parent.ultima
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: app.graph.abrirCarpeta(modelData.ruta)
                    }
                }
                Text {
                    text: modelData.archivos + (modelData.archivos === 1 ? " archivo" : " archivos")
                    color: theme.ink_faint
                    font.pixelSize: theme.small
                    font.family: theme.ui
                    anchors.verticalCenter: parent.verticalCenter
                }
            }
        }
        Text {
            visible: app.graph.ramaResumen !== ""
            text: "   ·   " + app.graph.ramaResumen + "   ·   doble clic en uno para entrar"
            color: theme.ink_faint
            font.pixelSize: theme.small
            font.family: theme.ui
            anchors.verticalCenter: parent.verticalCenter
        }
    }

    Leyenda {
        anchors.top: migas.visible ? migas.bottom : cabecera.bottom
        anchors.left: cabecera.left
        anchors.topMargin: theme.space_2
        visible: root.leyendaAbierta && root.esMapa && canvas.carrying === ""
        modo: app.graph.mode
        porPapel: app.graph.byRole
        modulos: app.graph.ramaResumen !== ""
        deducidas: app.graph.hayDeducidas
        onCerrar: root.alternarLeyenda()
    }

    // ── buscar en el dibujo: flota arriba a la derecha, sobre el lienzo ─────
    BuscarDiagrama {
        id: buscador
        z: 6
        lienzo: canvas
        anchors.top: migas.visible ? migas.bottom : cabecera.bottom
        anchors.right: parent.right
        anchors.topMargin: theme.space_2
        anchors.rightMargin: theme.space_3
        width: Math.min(480, Math.max(260, root.width - 2 * theme.space_3 - 60))
        onFijado: function(path) { root.picked(path); }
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
            iconName: "search"
            active: buscador.abierto
            tip: "Buscar en el diagrama  (Ctrl+F)"
            onClicked: buscador.abierto ? buscador.cerrar(true) : buscador.abrir()
        }
        IconButton {
            iconName: root.fullscreen ? "compress" : "expand"
            active: root.fullscreen
            tip: (root.fullscreen ? "Salir de pantalla completa" : "Pantalla completa") + "  (F11)"
            onClicked: root.fullscreenToggled()
        }
        IconButton {
            iconName: "fit"
            tip: "Encajar todo  (F)"
            onClicked: canvas.encajar()
        }
        IconButton {
            iconName: "zoom-in"
            tip: "Acercar  (+ o rueda)"
            onClicked: canvas.acercar(1.25)
        }
        IconButton {
            iconName: "zoom-out"
            tip: "Alejar  (- o rueda)"
            onClicked: canvas.acercar(0.8)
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
            id: saveButton
            iconName: "save"
            tip: (root.hayHojas ? "Guardar el grafo: PNG, SVG, PDF u hojas para una IA"
                                : "Guardar el grafo: PNG, SVG o PDF") + "  (Ctrl+S)"
            onClicked: root.askForPng()
        }
    }

    // PNG para pegar; SVG y PDF, vectoriales, para documentos e imprenta (sin límite de tamaño).
    // En Flujo y Estructura, además, en hojas que una IA lee sin reducirlas.
    readonly property bool hayHojas: app.graph.mode === "flujo" || app.graph.mode === "estructura"
    ThemedMenu {
        id: exportMenu
        menuWidth: 250
        Repeater {
            model: [{f: "png", t: "Imagen PNG", h: "para pegar o compartir"},
                    {f: "svg", t: "Vectorial SVG", h: "web, Figma, presentaciones"},
                    {f: "pdf", t: "Documento PDF", h: "informes e impresión"}].concat(
                       root.hayHojas ? [{f: "ia", t: "Hojas para una IA", h: "PNG legibles al pegarlas en un chat"}] : [])
            delegate: ThemedMenuItem {
                required property var modelData
                checkColumn: false
                text: modelData.t
                hint: modelData.h
                onTriggered: { pngDialog.formato = modelData.f; pngDialog.open(); }
            }
        }
    }

    FolderDialog {
        id: pngDialog
        property string formato: "png"
        title: formato === "ia" ? "¿Dónde se guardan las hojas?" : "¿Dónde se guarda el " + formato.toUpperCase() + "?"
        onAccepted: {
            var written = app.graph.exportar(formato, selectedFolder);
            root.flash(written ? "Guardado en " + written
                       : formato === "ia" && !root.hayHojas ? "Las hojas para una IA son del Diagrama de flujo y de la Estructura"
                       : "No se ha podido guardar");
        }
    }
}
