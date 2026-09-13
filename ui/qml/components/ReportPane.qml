// ReportPane.qml — el panel de la derecha: pestañas y texto copiable.
//
// La regla de la casa: cualquier cosa que se vea aquí se puede copiar.  Un
// informe que sólo existe como píxeles se acaba reescribiendo a mano, y ahí es
// donde se cuelan los errores.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts

ColumnLayout {
    id: root
    spacing: 0

    // Antes esto era un Flickable: lo que no cabía seguía ahí, sólo que fuera
    // de la vista y sin ninguna pista de que hacía falta arrastrar para
    // llegar a «Flujo» o «Crear». Ahora lo que no cabe se recoge en el botón
    // de los tres puntos — se ve que hay más, y un clic basta para llegar.
    Item {
        id: tabStrip
        Layout.fillWidth: true
        Layout.preferredHeight: 34

        property int visibleCount: tabRepeater.count
        readonly property bool overflowHasCurrent: {
            for (var i = visibleCount; i < tabRepeater.count; i++) {
                var it = tabRepeater.itemAt(i);
                if (it && it.current) return true;
            }
            return false;
        }

        function recomputeVisible() {
            if (tabRepeater.count === 0) return;
            var total = 0;
            for (var j = 0; j < tabRepeater.count; j++) {
                var each = tabRepeater.itemAt(j);
                if (!each) { visibleCount = tabRepeater.count; return; }
                total += each.width;
            }
            // Caben todas: no hace falta reservar sitio para un botón que no
            // va a aparecer. Reservarlo siempre cortaba una pestaña de más
            // justo en el ancho por defecto, que es donde más se nota.
            if (total <= width) { visibleCount = tabRepeater.count; return; }

            var reserve = overflowButton.width + 4;
            var used = 0, fit = 0;
            for (var i = 0; i < tabRepeater.count; i++) {
                var it = tabRepeater.itemAt(i);
                if (i === 0 || used + it.width <= width - reserve) { used += it.width; fit++; }
                else break;
            }
            visibleCount = Math.max(1, fit);
        }

        onWidthChanged: recomputeVisible()
        Component.onCompleted: recomputeVisible()

        Row {
            id: tabRow
            height: parent.height
            spacing: 0

            Repeater {
                id: tabRepeater
                model: app.tabs
                delegate: Item {
                    id: tabDelegate
                    required property var modelData
                    required property int index
                    readonly property bool current: app.reportsPane.tab === modelData.id
                    width: label.width + 26
                    height: tabStrip.height
                    visible: index < tabStrip.visibleCount

                    Row {
                        id: label
                        anchors.centerIn: parent
                        spacing: 6
                        Icon {
                            name: tabDelegate.modelData.icon
                            size: 14
                            tint: tabDelegate.current ? theme.accent
                                 : tabMouse.containsMouse ? theme.ink : theme.ink_faint
                            anchors.verticalCenter: parent.verticalCenter
                        }
                        Text {
                            text: tabDelegate.modelData.label
                            color: tabDelegate.current ? theme.accent
                                 : tabMouse.containsMouse ? theme.ink : theme.ink_faint
                            font.pixelSize: theme.small
                            font.family: theme.ui
                            font.weight: tabDelegate.current ? Font.DemiBold : Font.Normal
                            anchors.verticalCenter: parent.verticalCenter
                            Behavior on color { ColorAnimation { duration: theme.fast } }
                        }
                    }

                    Rectangle {
                        anchors.bottom: parent.bottom
                        width: parent.width
                        height: 2
                        color: theme.accent
                        opacity: tabDelegate.current ? 1 : 0
                        Behavior on opacity { NumberAnimation { duration: theme.fast } }
                    }

                    MouseArea {
                        id: tabMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: app.reportsPane.setTab(tabDelegate.modelData.id)
                    }
                }
            }
        }

        IconButton {
            id: overflowButton
            anchors.left: tabRow.right
            anchors.leftMargin: 4
            anchors.verticalCenter: tabRow.verticalCenter
            iconName: "more"
            active: tabStrip.overflowHasCurrent
            visible: tabStrip.visibleCount < tabRepeater.count
            tip: "Más pestañas"
            onClicked: overflowMenu.popup()
        }

        Menu {
            id: overflowMenu
            y: tabStrip.height

            background: Rectangle {
                implicitWidth: 180
                color: theme.overlay
                radius: theme.radius
                border.width: 1
                border.color: theme.border_strong
            }
            delegate: MenuItem {
                id: entry
                implicitHeight: 30
                background: Rectangle {
                    radius: theme.radius_small
                    color: entry.highlighted ? theme.raised : "transparent"
                    anchors.margins: 3
                    anchors.fill: parent
                }
                contentItem: Text {
                    leftPadding: 12
                    rightPadding: 12
                    text: entry.text
                    color: entry.highlighted ? theme.accent : theme.ink_dim
                    font.pixelSize: theme.body
                    font.family: theme.ui
                    verticalAlignment: Text.AlignVCenter
                }
            }

            Repeater {
                model: app.tabs.slice(tabStrip.visibleCount)
                MenuItem {
                    required property var modelData
                    text: modelData.label
                    onTriggered: app.reportsPane.setTab(modelData.id)
                }
            }
        }
    }

    Rectangle { Layout.fillWidth: true
                Layout.preferredHeight: 1
                color: theme.border }

    // El informe de siempre sigue explicando el porqué; esto enseña el
    // cómo, un paso a la vez y con botones a la vista —nada que adivinar
    // por teclado—. Ver StepWalker.qml.
    ImpactWalker {
        Layout.fillWidth: true
        Layout.margins: theme.space_3
        visible: app.reportsPane.tab === "impacto" && app.graph.selected !== ""
        path: app.graph.selected
        selectedPath: app.graph.selected
        onFileClicked: function(p) { app.graph.select(p); }
    }

    CyclesExplorer {
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.margins: theme.space_3
        visible: app.reportsPane.tab === "ciclos"
        selectedPath: app.graph.selected
        onFileClicked: function(p) { app.graph.select(p); }
    }

    Flickable {
        id: scroller
        Layout.fillWidth: true
        Layout.fillHeight: true
        visible: app.reportsPane.tab !== "ciclos"
        clip: true
        contentWidth: body.width
        contentHeight: body.height
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ThinScrollBar {}
        ScrollBar.horizontal: ThinScrollBar {}

        // El texto se reinicia arriba al cambiar de pestaña: seguir a media
        // altura del informe anterior desorienta más que ayuda.
        Connections {
            target: app.reportsPane
            function onTabChanged() { scroller.contentY = 0; scroller.contentX = 0; }
        }

        // El informe se rehace al ancho del panel.  `Math.floor` sobre el
        // ancho de un carácter del tipo monoespaciado: es el número de columnas
        // que caben de verdad, no una estimación.
        FontMetrics {
            id: metrics
            font.family: theme.mono
            font.pixelSize: theme.body
        }
        onWidthChanged: app.reportsPane.setColumns(
            Math.floor((width - theme.space_4 - 10) / metrics.averageCharacterWidth))

        TextEdit {
            id: body
            padding: theme.space_3
            text: app.reportsPane.text
            readOnly: true
            selectByMouse: true
            selectionColor: theme.accent
            selectedTextColor: theme.ink_inverse
            color: theme.ink_dim
            font.pixelSize: theme.body
            font.family: theme.mono
            textFormat: TextEdit.PlainText
            wrapMode: TextEdit.NoWrap
        }
    }

    Rectangle { Layout.fillWidth: true
                Layout.preferredHeight: 1
                color: theme.border }

    RowLayout {
        id: actions
        Layout.fillWidth: true
        Layout.margins: theme.space_2
        spacing: theme.space_2

        // Con el panel al mínimo (340px) los tres botones con texto no caben
        // sin apretarse; por debajo de este ancho se quedan en icono y
        // tooltip, igual que ya hacen «Atrás»/«Adelante» en el panel de la
        // izquierda.
        readonly property bool compact: width < 420

        IconButton {
            iconName: "copy"
            text: actions.compact ? "" : "Copiar informe"
            accent: true
            tip: "Copia este informe como texto  (Ctrl+C)"
            onClicked: { app.reportsPane.copy(); root.flash("Informe copiado"); }
        }
        IconButton {
            iconName: "cycle"
            tip: "Copia la cadena completa de dependencias del archivo elegido  (Ctrl+Shift+F)"
            text: actions.compact ? "" : "Flujo"
            onClicked: {
                root.flash(app.reportsPane.copyFlow()
                           ? "Flujo copiado"
                           : "Elige antes un archivo");
            }
        }
        Item { Layout.fillWidth: true }
        IconButton {
            iconName: "save"
            text: actions.compact ? "" : "MAPA.md"
            tip: "Escribe el README completo dentro del proyecto"
            onClicked: readmeDialog.open()
        }
    }

    signal flash(string message)

    FolderDialog {
        id: readmeDialog
        title: "¿Dónde se guarda el README?"
        onAccepted: {
            var written = app.reportsPane.saveReadme(selectedFolder);
            root.flash(written ? "Guardado en " + written
                               : "No se ha podido guardar");
        }
    }
}
