// ReportPane.qml — el panel de la derecha: pestañas e informe como documento.
// Todo lo que se ve aquí se puede copiar: «Copiar informe» da el mismo informe en texto.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts

ColumnLayout {
    id: root
    spacing: 0

    // Las pestañas que no caben van al botón de los tres puntos: se ve que hay más.
    Item {
        id: tabStrip
        Layout.fillWidth: true
        //: 30 px en cualquier densidad: las pestañas son navegación, no deben pesar más que el informe.
        Layout.preferredHeight: 30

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
            // Si caben todas no se reserva sitio al botón: cortaba una pestaña en el ancho por defecto.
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
                    width: label.width + (theme.compacta ? 16 : 20)
                    height: tabStrip.height
                    visible: index < tabStrip.visibleCount

                    Row {
                        id: label
                        anchors.centerIn: parent
                        spacing: 5
                        // En compacta, sólo el nombre: caben dos pestañas más sin el botón de «más».
                        IconoFundido {
                            visible: !theme.compacta
                            name: tabDelegate.modelData.icon
                            size: 13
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
                //: Sombra en dos capas, como ThemedMenu.
                Rectangle { z: -1; x: -1; y: 1; width: parent.width + 2; height: parent.height + 2; radius: parent.radius + 1; color: "#33000000" }
                Rectangle { z: -2; x: -3; y: 4; width: parent.width + 6; height: parent.height + 6; radius: parent.radius + 3; color: "#1a000000" }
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

    // Encima del informe, el recorrido paso a paso (ver StepWalker.qml).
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
        // Una tabla ancha (como un DataFrame) se desliza de lado en vez de cortar los nombres.
        contentWidth: Math.max(width, body.contentWidth + body.leftPadding + body.rightPadding)
        contentHeight: body.height
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ThinScrollBar {}
        ScrollBar.horizontal: ThinScrollBar {}

        // Cada pestaña empieza arriba: seguir a media altura de la anterior desorienta.
        //: Y el documento nuevo entra con un fundido corto (sólo opacidad, 190 ms) en vez de saltar.
        Connections {
            target: app.reportsPane
            function onTabChanged() { scroller.contentY = 0; scroller.contentX = 0; fundidoPestana.restart(); }
        }
        NumberAnimation {
            id: fundidoPestana
            target: body
            property: "opacity"
            from: 0.3
            to: 1
            duration: theme.normal
            easing.type: Easing.OutCubic
        }

        // Columnas para la versión en texto (la que se copia), medidas con la letra fija.
        FontMetrics {
            id: metrics
            font.family: theme.mono
            font.pixelSize: theme.body
        }
        onWidthChanged: {
            app.reportsPane.setColumns(Math.floor((width - theme.space_3 * 2 - 10) / metrics.averageCharacterWidth));
            app.reportsPane.setAncho(width);
        }
        Component.onCompleted: app.reportsPane.setAncho(width)

        // Un documento, no un volcado de terminal: columnas de verdad y se ajusta al ancho del panel.
        TextEdit {
            id: body
            width: scroller.width
            leftPadding: theme.space_3
            rightPadding: theme.space_3
            topPadding: theme.space_3
            bottomPadding: theme.space_4
            text: app.reportsPane.html
            readOnly: true
            selectByMouse: true
            selectionColor: theme.accent
            selectedTextColor: theme.ink_inverse
            color: theme.ink_dim
            font.pixelSize: theme.body
            font.family: theme.ui
            textFormat: TextEdit.RichText
            wrapMode: TextEdit.Wrap
        }
    }

    Rectangle { Layout.fillWidth: true
                Layout.preferredHeight: 1
                color: theme.border }

    RowLayout {
        id: actions
        Layout.fillWidth: true
        Layout.leftMargin: theme.space_2
        Layout.rightMargin: theme.space_2
        Layout.topMargin: 6
        Layout.bottomMargin: 6
        spacing: 6

        // Estrecho: las secundarias en icono (lo dice el tooltip); muy estrecho, también «Copiar informe».
        readonly property bool compact: width < 340
        readonly property bool estrecho: width < 480

        IconButton {
            Layout.preferredHeight: 26
            iconSize: 14
            iconName: "copy"
            text: actions.compact ? "" : "Copiar informe"
            accent: true
            tip: "Copia este informe como texto  (Ctrl+C)"
            onClicked: { app.reportsPane.copy(); root.flash("Informe copiado"); }
        }
        IconButton {
            Layout.preferredHeight: 26
            iconSize: 14
            iconName: "cycle"
            tip: "Copia la cadena completa de dependencias del archivo elegido  (Ctrl+Shift+F)"
            text: actions.estrecho ? "" : "Flujo"
            onClicked: {
                root.flash(app.reportsPane.copyFlow()
                           ? "Flujo copiado"
                           : "Elige antes un archivo");
            }
        }
        Item { Layout.fillWidth: true }
        // Cuaderno (como un .ipynb) o documento: el mismo informe, otra lectura.
        IconButton {
            Layout.preferredHeight: 26
            iconSize: 14
            iconName: "book"
            text: actions.estrecho ? "" : (app.reportsPane.formato === "cuaderno" ? "Cuaderno" : "Documento")
            active: app.reportsPane.formato === "cuaderno"
            tip: app.reportsPane.formato === "cuaderno" ? "Ver como documento" : "Ver como cuaderno (.ipynb)"
            onClicked: app.reportsPane.setFormato(app.reportsPane.formato === "cuaderno" ? "documento" : "cuaderno")
        }
        // El informe como cuaderno de Jupyter de verdad, para abrirlo en Jupyter o VS Code y compartirlo.
        IconButton {
            Layout.preferredHeight: 26
            iconSize: 14
            iconName: "share"
            text: actions.estrecho ? "" : ".ipynb"
            tip: "Guardar este informe como cuaderno .ipynb (Jupyter, VS Code)"
            onClicked: notebookDialog.open()
        }
        IconButton {
            Layout.preferredHeight: 26
            iconSize: 14
            iconName: "save"
            text: actions.estrecho ? "" : "MAPA.md"
            tip: "Escribe el README completo dentro del proyecto"
            onClicked: readmeDialog.open()
        }
    }

    signal flash(string message)

    FolderDialog {
        id: notebookDialog
        title: "¿Dónde se guarda el cuaderno .ipynb?"
        onAccepted: {
            var written = app.reportsPane.saveNotebook(selectedFolder);
            root.flash(written ? "Cuaderno guardado: " + written
                               : "No se ha podido guardar (¿falta elegir un archivo?)");
        }
    }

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
