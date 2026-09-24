// ThemePresetsDialog.qml — apariencia de ANÁLISIS: tamaño, densidad y presets de color.
// Sólo los colores de «significado» son de preset; la escala negra y blanca no se toca.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Dialog {
    id: root
    anchors.centerIn: Overlay.overlay
    modal: true
    width: 480
    title: "Apariencia"
    header: CabeceraDialogo { texto: root.title }
    padding: theme.space_3

    readonly property var fields: ["accent", "accent_alt", "positive", "info",
                                   "danger", "warning", "muted"]
    readonly property var fieldLabels: ({
        accent: "Acento  (lo que se está mirando)",
        accent_alt: "Acento secundario  (marca, junto al anterior)",
        positive: "Positivo  (depende de mí)",
        info: "Info  (yo dependo de él)",
        danger: "Peligro  (dependencia hacia atrás)",
        warning: "Aviso",
        muted: "Aristas apagadas"
    })

    property var presetNames: []
    property string escala: ""
    property string escalaActual: ""
    property string densidad: ""
    property string selected: ""
    property var workingColors: ({})
    readonly property bool isBuiltin: root.selected === app.defaultThemePresetName

    function reload() {
        root.escala = app.escalaGuardada();
        root.escalaActual = app.escalaActual();
        root.densidad = app.densidad();
        root.presetNames = app.themePresetNames();
        root.selected = app.currentThemePresetName();
        root.workingColors = app.themePresetColors(root.selected);
    }
    onOpened: root.reload()

    function selectPreset(name) {
        root.selected = name;
        root.workingColors = app.themePresetColors(name);
        app.applyThemePreset(name);
    }

    function setColor(field, hex) {
        // Copia a mano y no `Object.assign`: nada que dependa de qué tan
        // moderno sea el motor JS de turno para algo tan simple.
        var next = {};
        for (var k in root.workingColors) next[k] = root.workingColors[k];
        next[field] = hex;
        root.workingColors = next;
        if (root.isBuiltin) {
            app.previewThemeColors(next);          // se ve, no se guarda
        } else {
            app.saveThemePreset(root.selected, next);   // preset propio: se guarda al vuelo
        }
    }

    background: Rectangle {
        color: theme.overlay
        radius: theme.radius
        border.width: 1
        border.color: theme.border_strong
    }

    // Con tope de alto y desplazamiento: en una ventana baja el pie tapaba el último campo.
    contentItem: Flickable {
        implicitWidth: contenido.implicitWidth
        implicitHeight: Math.min(contenido.implicitHeight,
                                 (Overlay.overlay ? Overlay.overlay.height : 700) - 150)
        contentHeight: contenido.implicitHeight
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ThinScrollBar {}

        ColumnLayout {
            id: contenido
            width: parent.width - 10
            spacing: theme.space_3

            // ── tamaño y densidad ───────────────────────────────────────────
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 6
                Text {
                    text: "Tamaño de la interfaz"
                    color: theme.ink_dim
                    font.pixelSize: theme.small
                    font.family: theme.ui
                }
                Row {
                    spacing: 6
                    Repeater {
                        model: [["0.9", "90 %"], ["1", "100 %"], ["1.1", "110 %"], ["1.25", "125 %"]]
                        delegate: Pill {
                            required property var modelData
                            label: modelData[1]
                            checked: root.escala === modelData[0]
                            onToggled: { app.setEscala(modelData[0]); root.escala = modelData[0]; }
                        }
                    }
                }
                Text {
                    Layout.fillWidth: true
                    text: root.escala === root.escalaActual
                          ? "Agranda o reduce todo por igual, mapa incluido."
                          : "Se aplica al volver a abrir ANÁLISIS."
                    wrapMode: Text.WordWrap
                    color: root.escala === root.escalaActual ? theme.ink_faint : theme.ink
                    font.pixelSize: theme.tiny
                    font.family: theme.ui
                }
                Text {
                    Layout.topMargin: 4
                    text: "Densidad"
                    color: theme.ink_dim
                    font.pixelSize: theme.small
                    font.family: theme.ui
                }
                Row {
                    spacing: 6
                    Pill {
                        label: "Compacta"
                        checked: root.densidad === "compacta"
                        onToggled: { app.setDensidad("compacta"); root.densidad = "compacta"; }
                    }
                    Pill {
                        label: "Cómoda"
                        checked: root.densidad === "comoda"
                        onToggled: { app.setDensidad("comoda"); root.densidad = "comoda"; }
                    }
                }
                Text {
                    Layout.fillWidth: true
                    text: "Compacta deja más sitio al mapa; la letra no cambia. Se ve al instante."
                    wrapMode: Text.WordWrap
                    color: theme.ink_faint
                    font.pixelSize: theme.tiny
                    font.family: theme.ui
                }
            }

            Rectangle { Layout.fillWidth: true
                        Layout.preferredHeight: 1
                        color: theme.border }

            // ── lista de presets ────────────────────────────────────────────
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 6
                Text {
                    text: "Presets"
                    color: theme.ink_dim
                    font.pixelSize: theme.small
                    font.family: theme.ui
                }
                Flow {
                    Layout.fillWidth: true
                    spacing: 6
                    Repeater {
                        model: root.presetNames
                        delegate: Rectangle {
                            height: 28
                            width: chipLabel.implicitWidth + 24
                            radius: theme.radius
                            color: modelData === root.selected ? theme.accent_soft
                                 : (chipHover.containsMouse ? theme.raised : theme.surface)
                            border.width: 1
                            border.color: modelData === root.selected ? theme.accent : theme.border
                            Behavior on color { ColorAnimation { duration: theme.fast } }
                            Behavior on border.color { ColorAnimation { duration: theme.fast } }
                            Text {
                                id: chipLabel
                                anchors.centerIn: parent
                                text: modelData
                                color: modelData === root.selected ? theme.accent : theme.ink_dim
                                font.pixelSize: theme.small
                                font.family: theme.ui
                            }
                            MouseArea {
                                id: chipHover
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: root.selectPreset(modelData)
                            }
                        }
                    }
                }
            }

            Rectangle { Layout.fillWidth: true
                        Layout.preferredHeight: 1
                        color: theme.border }

            // ── los colores del preset activo ───────────────────────────────
            Repeater {
                model: root.fields
                delegate: ColumnLayout {
                    id: colorRow
                    Layout.fillWidth: true
                    property string field: modelData
                    spacing: 6

                    Text {
                        text: root.fieldLabels[colorRow.field] || colorRow.field
                        color: theme.ink_dim
                        font.pixelSize: theme.small
                        font.family: theme.ui
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6

                        Repeater {
                            model: theme.categorical
                            delegate: Rectangle {
                                width: 22
                                height: 22
                                radius: 5
                                color: modelData
                                border.width: (root.workingColors[colorRow.field] || "")
                                              .toLowerCase() === modelData.toLowerCase() ? 2
                                              : (swatchHover.containsMouse ? 1 : 0)
                                border.color: theme.ink
                                Behavior on border.width { NumberAnimation { duration: theme.fast } }
                                MouseArea {
                                    id: swatchHover
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: root.setColor(colorRow.field, modelData)
                                }
                            }
                        }

                        Item { Layout.fillWidth: true }

                        TextField {
                            id: hexField
                            HoverHandler { cursorShape: Qt.IBeamCursor }
                            Layout.preferredWidth: 92
                            text: root.workingColors[colorRow.field] || ""
                            font.family: theme.mono
                            font.pixelSize: theme.small
                            color: theme.ink
                            selectByMouse: true
                            leftPadding: 8
                            rightPadding: 8
                            background: Rectangle {
                                color: theme.surface
                                radius: theme.radius_small
                                border.width: 1
                                border.color: hexField.activeFocus ? theme.accent : theme.border
                            }
                            onEditingFinished: {
                                if (/^#[0-9a-fA-F]{6}$/.test(text)) {
                                    root.setColor(colorRow.field, text);
                                } else {
                                    text = root.workingColors[colorRow.field] || "";
                                }
                            }
                        }
                    }
                }
            }

            Rectangle { Layout.fillWidth: true
                        Layout.preferredHeight: 1
                        color: theme.border }

            // ── guardar como preset nuevo ────────────────────────────────────
            RowLayout {
                Layout.fillWidth: true
                spacing: 6
                TextField {
                    id: newNameField
                    HoverHandler { cursorShape: Qt.IBeamCursor }
                    Layout.fillWidth: true
                    placeholderText: "Nombre para guardar estos colores como preset…"
                    font.family: theme.ui
                    font.pixelSize: theme.small
                    color: theme.ink
                    selectByMouse: true
                    leftPadding: 8
                    rightPadding: 8
                    background: Rectangle {
                        color: theme.surface
                        radius: theme.radius_small
                        border.width: 1
                        border.color: newNameField.activeFocus ? theme.accent : theme.border
                    }
                    onAccepted: if (saveAsButton.enabled) saveAsButton.clicked()
                }
                IconButton {
                    id: saveAsButton
                    iconName: "save"
                    text: "Guardar como…"
                    accent: true
                    enabled: newNameField.text.trim().length > 0
                    onClicked: {
                        if (app.saveThemePreset(newNameField.text.trim(), root.workingColors)) {
                            newNameField.text = "";
                            root.reload();
                        }
                    }
                }
            }
        }
    }

    footer: Item {
        implicitHeight: Math.max(footerLeft.implicitHeight, footerRight.implicitHeight)
                        + theme.space_3
        Row {
            id: footerLeft
            anchors.left: parent.left
            anchors.bottom: parent.bottom
            anchors.margins: theme.space_2
            spacing: theme.space_2
            IconButton {
                width: 150
                iconName: "trash"
                text: "Eliminar preset"
                danger: true
                enabled: !root.isBuiltin
                onClicked: {
                    var toDelete = root.selected;
                    if (app.deleteThemePreset(toDelete)) root.reload();
                }
            }
        }
        Row {
            id: footerRight
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            anchors.margins: theme.space_2
            spacing: theme.space_2
            IconButton {
                width: 150
                iconName: "refresh"
                text: "Restablecer"
                tip: "Volver a los colores de fábrica"
                onClicked: root.selectPreset(app.defaultThemePresetName)
            }
            IconButton {
                width: 90
                iconName: "close"
                text: "Cerrar"
                onClicked: root.close()
            }
        }
    }
}
