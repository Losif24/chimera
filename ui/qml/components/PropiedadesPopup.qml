// PropiedadesPopup.qml — las propiedades en disco de un archivo o carpeta del árbol de CODE.
// Los valores se pueden seleccionar y copiar; Intro o Esc cierran.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Ventanita {
    id: root

    property var filas: []
    property string error: ""

    function mostrar(ruta) {
        var p = app.pathProperties(ruta);
        root.error = p.ok ? "" : p.error;
        var f = [];
        if (p.ok) {
            f.push({ k: "Nombre", v: p.name });
            f.push({ k: "Tipo", v: p.isFolder ? "Carpeta" : (p.ext !== "" ? "Archivo ." + p.ext : "Archivo") });
            f.push({ k: "Ubicación", v: p.folder });
            f.push({ k: "Ruta completa", v: p.path });
            if (p.isFolder) {
                f.push({ k: "Contenido", v: p.files + (p.truncated ? "+" : "") + " archivos, "
                                           + p.folders + (p.truncated ? "+" : "") + " carpetas" });
                f.push({ k: "Tamaño", v: p.sizeText });
            } else {
                f.push({ k: "Tamaño", v: p.sizeText });
                if (p.lines >= 0) f.push({ k: "Líneas", v: String(p.lines) });
                if (p.encoding !== "") f.push({ k: "Codificación", v: p.encoding });
                if (p.newline !== "") f.push({ k: "Saltos de línea", v: p.newline });
            }
            f.push({ k: "Creado", v: p.created });
            f.push({ k: "Modificado", v: p.modified });
            f.push({ k: "Último acceso", v: p.accessed });
            var attr = [];
            if (p.readOnly) attr.push("Sólo lectura");
            if (p.hidden) attr.push("Oculto");
            f.push({ k: "Atributos", v: attr.length ? attr.join(", ") : "Ninguno" });
        }
        root.title = "Propiedades";
        root.filas = f;
        open();
        teclas.forceActiveFocus();
    }

    width: 480

    Item {
        id: teclas
        focus: true
        Layout.preferredHeight: 0
        Keys.onReturnPressed: root.close()
        Keys.onEnterPressed: root.close()
    }

    Text {
        Layout.fillWidth: true
        visible: root.error !== ""
        text: root.error
        wrapMode: Text.WordWrap
        color: theme.danger
        font.pixelSize: theme.body
        font.family: theme.ui
    }

    GridLayout {
        Layout.fillWidth: true
        columns: 2
        columnSpacing: 14
        rowSpacing: 7
        visible: root.error === ""

        Repeater {
            model: root.filas
            delegate: Item {
                required property var modelData
                required property int index
                Layout.column: 0
                Layout.row: index
                Layout.alignment: Qt.AlignTop
                Layout.preferredWidth: 104
                Layout.preferredHeight: etiqueta.implicitHeight
                Text {
                    id: etiqueta
                    width: parent.width
                    text: modelData.k
                    elide: Text.ElideRight
                    color: theme.ink_faint
                    font.pixelSize: theme.small
                    font.family: theme.ui
                }
            }
        }
        Repeater {
            model: root.filas
            delegate: TextEdit {
                required property var modelData
                required property int index
                Layout.column: 1
                Layout.row: index
                Layout.fillWidth: true
                readOnly: true
                selectByMouse: true
                wrapMode: TextEdit.WrapAnywhere
                text: modelData.v
                color: theme.ink
                selectionColor: theme.accent_soft
                selectedTextColor: theme.ink
                font.pixelSize: theme.small
                font.family: modelData.k === "Ruta completa" || modelData.k === "Ubicación" ? theme.mono : theme.ui
            }
        }
    }

    botones: [
        Item { Layout.fillWidth: true },
        IconButton { text: "Cerrar  (Intro)"; accent: true; onClicked: root.close() }
    ]
}
