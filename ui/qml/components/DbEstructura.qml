// DbEstructura.qml — cómo está hecha una tabla: columnas, índices, claves foráneas,
// disparadores y su definición en SQL (resaltada como en CODE, lista para copiar).
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import chimera 1.0

Flickable {
    id: estructura

    //: La tabla tal como la da `Esquema.a_dict()`.
    property var info: null
    //: Los colores de sintaxis de CODE (ver `DbBridge.coloresSintaxis`).
    property var colores: ({})
    //: El CREATE … de la tabla (en MySQL llega después de abrirla).
    property string definicion: ""

    signal abrirTabla(string nombre)

    contentWidth: width
    contentHeight: columna.implicitHeight + 48
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: ThinScrollBar {}

    //: Una celda de las filas de abajo: texto sin más, mono si es código.
    component Celda: Text {
        property bool mono: false
        Layout.alignment: Qt.AlignVCenter
        elide: Text.ElideRight
        color: theme.ink_dim
        font.pixelSize: theme.small
        font.family: mono ? theme.mono : theme.ui
    }
    //: Una marca en bloque (clave) o en contorno (el resto).
    component Marca: Rectangle {
        property string texto: ""
        property bool lleno: false
        implicitWidth: marcaTexto.implicitWidth + 12
        implicitHeight: 18
        radius: 9
        color: lleno ? theme.accent : "transparent"
        border.width: lleno ? 0 : 1
        border.color: theme.border_strong
        Text {
            id: marcaTexto
            anchors.centerIn: parent
            text: parent.texto
            color: parent.lleno ? theme.ink_inverse : theme.ink_dim
            font.pixelSize: theme.tiny
            font.family: theme.ui
            font.weight: Font.DemiBold
        }
    }

    function _foranea(nombreColumna) {
        var fks = estructura.info ? estructura.info.claves_foraneas : [];
        for (var i = 0; i < fks.length; i++) {
            var k = fks[i].columnas.indexOf(nombreColumna);
            if (k >= 0) return fks[i].tabla + "." + (fks[i].a_columnas[k] || "");
        }
        return "";
    }

    ColumnLayout {
        id: columna
        x: 24
        y: 20
        width: Math.min(estructura.width - 48, 980)
        spacing: 22

        // ── columnas ──
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 0
            RotuloSeccion { text: "COLUMNAS  " + (estructura.info ? estructura.info.columnas.length : 0) }
            Repeater {
                model: estructura.info ? estructura.info.columnas : []
                delegate: Rectangle {
                    required property var modelData
                    required property int index
                    Layout.fillWidth: true
                    implicitHeight: 30
                    color: index % 2 ? Qt.rgba(1, 1, 1, 0.02) : "transparent"
                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 8
                        anchors.rightMargin: 8
                        spacing: 12
                        Celda {
                            Layout.preferredWidth: 220
                            text: modelData.nombre
                            color: theme.ink
                            font.weight: modelData.pk ? Font.Bold : Font.Normal
                        }
                        Celda { Layout.preferredWidth: 150; mono: true; text: modelData.tipo || "—" }
                        Row {
                            Layout.preferredWidth: 150
                            spacing: 6
                            Marca { visible: modelData.pk > 0; texto: "CLAVE"; lleno: true }
                            Marca { visible: !modelData.nula; texto: "NOT NULL" }
                            Marca { visible: modelData.generada; texto: "GENERADA" }
                        }
                        Celda {
                            Layout.fillWidth: true
                            mono: true
                            text: modelData.defecto !== null && modelData.defecto !== undefined
                                  ? "= " + modelData.defecto : ""
                        }
                        Text {
                            readonly property string destino: estructura._foranea(modelData.nombre)
                            visible: destino !== ""
                            text: "→ " + destino
                            color: foraneaRaton.containsMouse ? theme.ink : theme.ink_dim
                            font.pixelSize: theme.small
                            font.family: theme.mono
                            font.underline: foraneaRaton.containsMouse
                            MouseArea {
                                id: foraneaRaton
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: estructura.abrirTabla(parent.destino.split(".")[0])
                            }
                        }
                    }
                }
            }
        }

        // ── índices ──
        ColumnLayout {
            Layout.fillWidth: true
            visible: !!estructura.info && estructura.info.indices.length > 0
            spacing: 0
            RotuloSeccion { text: "ÍNDICES  " + (estructura.info ? estructura.info.indices.length : 0) }
            Repeater {
                model: estructura.info ? estructura.info.indices : []
                delegate: RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    Layout.preferredHeight: 28
                    Layout.leftMargin: 8
                    spacing: 12
                    Celda { Layout.preferredWidth: 220; text: modelData.nombre; mono: true }
                    Celda { Layout.fillWidth: true; text: modelData.columnas.join(", ") }
                    Marca { visible: modelData.unico; texto: "ÚNICO" }
                    Marca {
                        visible: modelData.origen !== ""
                        texto: modelData.origen === "pk" ? "DE LA CLAVE" : "DE UN UNIQUE"
                    }
                }
            }
        }

        // ── claves foráneas ──
        ColumnLayout {
            Layout.fillWidth: true
            visible: !!estructura.info && estructura.info.claves_foraneas.length > 0
            spacing: 0
            RotuloSeccion { text: "CLAVES FORÁNEAS  " + (estructura.info ? estructura.info.claves_foraneas.length : 0) }
            Repeater {
                model: estructura.info ? estructura.info.claves_foraneas : []
                delegate: RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    Layout.preferredHeight: 28
                    Layout.leftMargin: 8
                    spacing: 12
                    Celda { Layout.preferredWidth: 220; text: modelData.columnas.join(", "); color: theme.ink }
                    Celda {
                        Layout.fillWidth: true
                        mono: true
                        text: "→ " + modelData.tabla + " (" + modelData.a_columnas.join(", ") + ")"
                    }
                    Celda {
                        text: (modelData.al_borrar && modelData.al_borrar !== "NO ACTION" ? "al borrar " + modelData.al_borrar.toLowerCase() : "")
                    }
                }
            }
        }

        // ── disparadores ──
        ColumnLayout {
            Layout.fillWidth: true
            visible: !!estructura.info && estructura.info.disparadores.length > 0
            spacing: 4
            RotuloSeccion { text: "DISPARADORES  " + (estructura.info ? estructura.info.disparadores.length : 0) }
            Celda { Layout.leftMargin: 8; mono: true; text: estructura.info ? estructura.info.disparadores.join("   ") : "" }
        }

        // ── la definición ──
        ColumnLayout {
            Layout.fillWidth: true
            visible: estructura.definicion !== ""
            spacing: 6
            RowLayout {
                Layout.fillWidth: true
                RotuloSeccion { text: "DEFINICIÓN"; Layout.fillWidth: true }
                IconButton {
                    iconName: "copy"
                    text: "Copiar"
                    onClicked: app.copyText(estructura.definicion)
                }
            }
            Rectangle {
                Layout.fillWidth: true
                implicitHeight: definicion.implicitHeight + 20
                radius: theme.radius
                color: theme.surface
                border.width: 1
                border.color: theme.border
                TextEdit {
                    id: definicion
                    x: 12
                    y: 10
                    width: parent.width - 24
                    readOnly: true
                    selectByMouse: true
                    wrapMode: TextEdit.WrapAtWordBoundaryOrAnywhere
                    text: estructura.definicion
                    color: theme.ink
                    selectionColor: theme.selection
                    font.family: theme.mono
                    font.pixelSize: theme.small
                    CodeHighlighter {
                        textDocument: definicion.textDocument
                        language: "SQL"
                        conditionalColor: estructura.colores.conditional || theme.ink
                        keywordColor: estructura.colores.keyword || theme.ink
                        commentColor: estructura.colores.comment || theme.ink_faint
                        stringColor: estructura.colores.string || theme.ink
                        numberColor: estructura.colores.number || theme.ink
                        functionColor: estructura.colores.function || theme.ink
                        decoratorColor: estructura.colores.decorator || theme.ink
                    }
                }
            }
        }
    }
}
