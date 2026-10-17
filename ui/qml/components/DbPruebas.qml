// DbPruebas.qml — pestaña de pruebas en SQL: cada «-- @prueba» se ejecuta y se deshace.
// La lógica vive en db/pruebas.py; aquí sólo el editor, los botones y la lista de resultados.
// Pulsar un resultado lleva el cursor a su prueba.

import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import chimera 1.0

Item {
    id: pruebas

    property string ruta: ""
    property var colores: ({})
    property bool activa: false
    property bool ejecutando: false
    property var resultado: null
    property string resumen: ""
    property string archivoSql: ""
    // -2 = esperando la respuesta de la llamada en curso (puede llegar antes de que vuelva).
    property int _peticion: -1

    signal aviso(string texto)

    readonly property string ejemplo:
        "-- Pruebas: todo se ejecuta dentro de una transacción y se deshace al terminar.\n"
        + app.ayudaPruebas().split("\n").filter(function (l) { return l.length > 0; }).join("\n")
        + "\n\n-- Lo de antes de la primera prueba se prepara una vez para todas.\n"
        + "CREATE TABLE cliente (id INTEGER PRIMARY KEY, nombre TEXT NOT NULL);\n"
        + "INSERT INTO cliente (nombre) VALUES ('Ana'), ('Luis');\n\n"
        + "-- @prueba hay dos clientes\n"
        + "-- @espera filas 2\n"
        + "SELECT * FROM cliente;\n\n"
        + "-- @prueba el nombre es obligatorio\n"
        + "-- @espera error NOT NULL\n"
        + "INSERT INTO cliente (nombre) VALUES (NULL);\n"

    function ejecutar(soloCursor) {
        if (pruebas.ejecutando || !pruebas.ruta) return;
        pruebas.ejecutando = true;
        pruebas.resumen = "Ejecutando…";
        pruebas._peticion = -2;
        var id = app.ejecutarPruebas(pruebas.ruta, editor.text, soloCursor ? editor.cursorPosition : -1);
        if (pruebas._peticion === -2) pruebas._peticion = id;
    }

    function irA(posicion) {
        editor.forceActiveFocus();
        editor.cursorPosition = Math.max(0, Math.min(posicion, editor.length));
    }

    function ms(valor) {
        if (valor === undefined || valor === null) return "—";
        return valor < 1 ? valor.toFixed(2) + " ms" : valor < 1000 ? valor.toFixed(1) + " ms" : (valor / 1000).toFixed(2) + " s";
    }

    function abrirSql(url) {
        var r = app.leerSql(url);
        if (!r.ok) { pruebas.aviso(r.error || "No se pudo abrir el archivo."); return; }
        editor.text = r.texto;
        pruebas.archivoSql = r.ruta;
    }

    function guardarSql(url) {
        var r = app.guardarSql(url, editor.text);
        if (!r.ok) { pruebas.aviso(r.error || "No se pudo guardar."); return; }
        pruebas.archivoSql = r.ruta;
        pruebas.aviso("Guardado.");
    }

    Component.onCompleted: editor.text = pruebas.ejemplo

    Connections {
        target: app
        function onPruebasListas(peticion, r) {
            if (pruebas._peticion !== -2 && peticion !== pruebas._peticion) return;
            pruebas._peticion = peticion;
            pruebas.ejecutando = false;
            if (r.error) {
                pruebas.resultado = null;
                pruebas.resumen = "No se pudo probar";
                pruebas.aviso(r.error);
                mensajeError.text = r.error;
                return;
            }
            mensajeError.text = "";
            pruebas.resultado = r;
            pruebas.resumen = (r.mal === 0 ? "Todas bien" : r.mal + (r.mal === 1 ? " falla" : " fallan"))
                + " · " + r.bien + " de " + (r.bien + r.mal) + " · " + pruebas.ms(r.ms);
        }
        function onProgreso(peticion, hechas, total) {
            if (peticion !== pruebas._peticion || !pruebas.ejecutando) return;
            pruebas.resumen = "Prueba " + hechas + " de " + total + "…";
        }
    }

    Shortcut {
        enabled: pruebas.activa
        sequences: ["Ctrl+Return", "Ctrl+Enter", "F5"]
        onActivated: pruebas.ejecutar(false)
    }
    Shortcut {
        enabled: pruebas.activa
        sequences: ["Ctrl+Shift+Return", "Ctrl+Shift+Enter"]
        onActivated: pruebas.ejecutar(true)
    }
    Shortcut {
        enabled: pruebas.activa
        sequence: "Ctrl+S"
        onActivated: pruebas.archivoSql ? pruebas.guardarSql(pruebas.archivoSql) : guardarDialogo.open()
    }

    FileDialog {
        id: abrirDialogo
        title: "Abrir pruebas"
        nameFilters: ["SQL (*.sql)", "Todos (*)"]
        onAccepted: pruebas.abrirSql(String(selectedFile))
    }
    FileDialog {
        id: guardarDialogo
        title: "Guardar pruebas"
        fileMode: FileDialog.SaveFile
        defaultSuffix: "sql"
        nameFilters: ["SQL (*.sql)", "Todos (*)"]
        onAccepted: pruebas.guardarSql(String(selectedFile))
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // ── barra ───────────────────────────────────────────────────────────
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 40
            color: theme.surface

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 8
                anchors.rightMargin: 8
                spacing: 6

                IconButton {
                    accent: true
                    iconName: pruebas.ejecutando ? "stop" : "run"
                    text: "Ejecutar todas"
                    tip: "Ejecutar todas las pruebas (Ctrl+Intro, F5)"
                    enabled: !pruebas.ejecutando
                    onClicked: pruebas.ejecutar(false)
                }
                IconButton {
                    iconName: "step-over"
                    text: "Sólo la del cursor"
                    tip: "La prueba donde está el cursor (Ctrl+Mayús+Intro)"
                    enabled: !pruebas.ejecutando
                    onClicked: pruebas.ejecutar(true)
                }
                Rectangle { width: 1; Layout.preferredHeight: 20; color: theme.border }
                IconButton {
                    quiet: true
                    iconName: "folder"
                    tip: "Abrir un archivo .sql"
                    onClicked: abrirDialogo.open()
                }
                IconButton {
                    quiet: true
                    iconName: "save"
                    tip: "Guardar (Ctrl+S)"
                    onClicked: guardarDialogo.open()
                }
                IconButton {
                    quiet: true
                    iconName: "refresh"
                    tip: "Volver al ejemplo"
                    onClicked: editor.text = pruebas.ejemplo
                }
                Text {
                    visible: !!pruebas.archivoSql
                    text: pruebas.archivoSql.split(/[\\/]/).pop()
                    color: theme.ink_faint
                    font.pixelSize: theme.small
                    font.family: theme.ui
                    elide: Text.ElideMiddle
                    Layout.maximumWidth: 200
                }
                Item { Layout.fillWidth: true }
                Text {
                    text: pruebas.resumen || "Nada se guarda: cada prueba se deshace."
                    color: pruebas.resultado && pruebas.resultado.mal > 0 ? theme.ink : theme.ink_dim
                    font.pixelSize: theme.small
                    font.family: theme.ui
                    font.bold: !!(pruebas.resultado && pruebas.resultado.mal > 0)
                    elide: Text.ElideRight
                    Layout.maximumWidth: 360
                }
            }
            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }
        }

        SplitView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            orientation: Qt.Horizontal

            handle: Rectangle {
                implicitWidth: 1
                color: SplitHandle.hovered || SplitHandle.pressed ? theme.border_strong : theme.border
            }

            // ── editor ──────────────────────────────────────────────────────
            ScrollView {
                SplitView.fillWidth: true
                SplitView.minimumWidth: 260
                clip: true
                ScrollBar.vertical: ThinScrollBar {}

                TextArea {
                    id: editor
                    leftPadding: 14
                    topPadding: 10
                    rightPadding: 12
                    bottomPadding: 10
                    wrapMode: TextEdit.NoWrap
                    selectByMouse: true
                    persistentSelection: true
                    tabStopDistance: letraEditor.advanceWidth * 4
                    color: theme.ink
                    selectionColor: theme.selection
                    selectedTextColor: theme.ink
                    font.family: theme.mono
                    font.pixelSize: theme.body
                    background: Rectangle { color: theme.background }

                    TextMetrics { id: letraEditor; font: editor.font; text: "M" }

                    CodeHighlighter {
                        textDocument: editor.textDocument
                        language: "SQL"
                        conditionalColor: pruebas.colores.conditional || theme.ink
                        keywordColor: pruebas.colores.keyword || theme.ink
                        commentColor: pruebas.colores.comment || theme.ink_faint
                        stringColor: pruebas.colores.string || theme.ink
                        numberColor: pruebas.colores.number || theme.ink
                        functionColor: pruebas.colores.function || theme.ink
                        decoratorColor: pruebas.colores.decorator || theme.ink
                    }
                }
            }

            // ── resultados ──────────────────────────────────────────────────
            Rectangle {
                SplitView.preferredWidth: 340
                SplitView.minimumWidth: 220
                color: theme.surface

                ColumnLayout {
                    anchors.fill: parent
                    spacing: 0

                    // Barra de proporción: negro = bien, rayado claro = mal.
                    Rectangle {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 4
                        visible: !!pruebas.resultado
                        color: theme.border
                        Rectangle {
                            readonly property int total: pruebas.resultado ? pruebas.resultado.bien + pruebas.resultado.mal : 0
                            width: total > 0 ? parent.width * pruebas.resultado.bien / total : 0
                            height: parent.height
                            color: theme.ink
                        }
                    }

                    Text {
                        id: mensajeError
                        Layout.fillWidth: true
                        Layout.margins: 12
                        visible: text.length > 0
                        wrapMode: Text.Wrap
                        color: theme.ink
                        font.pixelSize: theme.small
                        font.family: theme.mono
                    }

                    Text {
                        Layout.fillWidth: true
                        Layout.margins: 12
                        visible: !pruebas.resultado && !mensajeError.text
                        wrapMode: Text.Wrap
                        text: "Escribe pruebas con «-- @prueba nombre» y «-- @espera …», y ejecútalas. "
                            + "La base no cambia: todo se deshace al terminar."
                        color: theme.ink_faint
                        font.pixelSize: theme.small
                        font.family: theme.ui
                    }

                    Text {
                        Layout.fillWidth: true
                        Layout.leftMargin: 12
                        Layout.rightMargin: 12
                        Layout.topMargin: 8
                        visible: !!(pruebas.resultado && pruebas.resultado.aviso)
                        text: pruebas.resultado ? "▲ " + (pruebas.resultado.aviso || "") : ""
                        wrapMode: Text.Wrap
                        color: theme.ink_dim
                        font.pixelSize: theme.small
                        font.family: theme.ui
                    }

                    ListView {
                        id: lista
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        model: pruebas.resultado ? pruebas.resultado.pruebas : []
                        ScrollBar.vertical: ThinScrollBar {}

                        delegate: Rectangle {
                            id: fila
                            required property var modelData
                            required property int index
                            width: lista.width
                            height: columna.implicitHeight + 16
                            color: zona.containsMouse ? theme.raised : "transparent"

                            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }

                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: 12
                                anchors.rightMargin: 12
                                spacing: 10

                                // ✓ relleno = bien; ✗ con borde = mal.
                                Rectangle {
                                    Layout.alignment: Qt.AlignTop
                                    Layout.topMargin: 8
                                    width: 18
                                    height: 18
                                    radius: 9
                                    color: fila.modelData.ok ? theme.ink : "transparent"
                                    border.color: theme.ink
                                    border.width: 1
                                    Text {
                                        anchors.centerIn: parent
                                        text: fila.modelData.ok ? "✓" : "✗"
                                        color: fila.modelData.ok ? theme.ink_inverse : theme.ink
                                        font.pixelSize: theme.tiny
                                        font.bold: true
                                    }
                                }

                                ColumnLayout {
                                    id: columna
                                    Layout.fillWidth: true
                                    Layout.topMargin: 8
                                    spacing: 2

                                    RowLayout {
                                        Layout.fillWidth: true
                                        Text {
                                            Layout.fillWidth: true
                                            text: fila.modelData.nombre
                                            elide: Text.ElideRight
                                            color: theme.ink
                                            font.pixelSize: theme.body
                                            font.family: theme.ui
                                            font.bold: !fila.modelData.ok
                                        }
                                        Text {
                                            text: pruebas.ms(fila.modelData.ms)
                                            color: theme.ink_faint
                                            font.pixelSize: theme.tiny
                                            font.family: theme.mono
                                        }
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        text: "Línea " + fila.modelData.linea + " · espera " + fila.modelData.esperas
                                        elide: Text.ElideRight
                                        color: theme.ink_faint
                                        font.pixelSize: theme.tiny
                                        font.family: theme.mono
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        visible: !!fila.modelData.mensaje
                                        text: fila.modelData.mensaje
                                        wrapMode: Text.Wrap
                                        maximumLineCount: 4
                                        elide: Text.ElideRight
                                        color: theme.ink_dim
                                        font.pixelSize: theme.small
                                        font.family: theme.mono
                                    }
                                }
                            }

                            MouseArea {
                                id: zona
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                acceptedButtons: Qt.LeftButton | Qt.RightButton
                                onClicked: function (ev) {
                                    if (ev.button === Qt.RightButton) {
                                        app.copyText(fila.modelData.nombre + (fila.modelData.mensaje ? ": " + fila.modelData.mensaje : ""));
                                        pruebas.aviso("Copiado.");
                                    } else {
                                        pruebas.irA(fila.modelData.inicio);
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
