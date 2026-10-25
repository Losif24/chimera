// DbModeloRelacional.qml — el modelo relacional de la base, escrito como en clase: cada tabla
// con sus atributos (la clave subrayada, las foráneas en cursiva), a quién apunta y quién la
// apunta. Pulsar una tabla de destino lleva hasta ella; su nombre abre su estructura.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Item {
    id: rel

    property string ruta: ""
    //: Lo que se escribe en el buscador del diagrama: tablas o columnas que lo contengan.
    property string filtro: ""
    //: Con el tipo detrás de cada atributo.
    property bool tipos: false
    //: Lo que devuelve `DbBridge.modeloRelacional`.
    property var relaciones: []
    //: La tabla a la que se acaba de saltar: se marca un momento.
    property string marcada: ""

    signal abrirTabla(string nombre, string vista)

    readonly property var _vistas: {
        var f = rel.filtro.trim().toLowerCase();
        if (!f) return rel.relaciones;
        return rel.relaciones.filter(function(r) {
            return r.nombre.toLowerCase().indexOf(f) >= 0
                || r.atributos.some(function(a) { return a.nombre.toLowerCase().indexOf(f) >= 0; });
        });
    }
    readonly property string resumen: {
        var n = rel.relaciones.length, fks = 0;
        rel.relaciones.forEach(function(r) { fks += r.foraneas.length; });
        return n === 0 ? "" : n + (n === 1 ? " relación" : " relaciones") + "  ·  " + fks
                              + (fks === 1 ? " clave foránea" : " claves foráneas")
                              + (rel._vistas.length !== n ? "  ·  " + rel._vistas.length + " a la vista" : "");
    }

    function cargar() { rel.relaciones = app.modeloRelacional(rel.ruta); }
    //: Lleva la lista hasta una tabla y la marca (si el buscador la escondía, se vacía antes).
    function ver(nombre) {
        var i = rel._indice(nombre);
        if (i < 0 && rel.filtro) { rel.vaciarFiltro(); return Qt.callLater(rel.ver, nombre); }
        if (i < 0) return;
        lista.positionViewAtIndex(i, ListView.Beginning);
        rel.marcada = nombre;
        olvidar.restart();
    }
    signal vaciarFiltro()
    function _indice(nombre) {
        for (var i = 0; i < rel._vistas.length; i++) if (rel._vistas[i].nombre === nombre) return i;
        return -1;
    }
    function _e(s) { return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); }
    function _atributos(r) {
        var tenue = String(theme.ink_faint);
        return "(" + r.atributos.map(function(a) {
            var t = rel._e(a.nombre);
            if (a.fk) t = "<i>" + t + "</i>";
            if (a.pk) t = "<u>" + t + "</u>";
            if (rel.tipos && a.tipo) t += " <font color=\"" + tenue + "\">" + rel._e(a.tipo) + "</font>";
            return t;
        }).join(", ") + ")";
    }
    //: ON DELETE / ON UPDATE en palabras (NO ACTION no se dice: es lo de siempre).
    function _reglas(fk) {
        var nombres = { "CASCADE": "en cascada", "SET NULL": "a NULL", "SET DEFAULT": "a su valor por defecto",
                        "RESTRICT": "lo impide" };
        var partes = [];
        if (nombres[fk.alBorrar]) partes.push("al borrar: " + nombres[fk.alBorrar]);
        if (nombres[fk.alCambiar]) partes.push("al cambiar: " + nombres[fk.alCambiar]);
        return partes.length ? "  ·  " + partes.join("  ·  ") : "";
    }

    Timer { id: olvidar; interval: 1400; onTriggered: rel.marcada = "" }

    Text {
        anchors.centerIn: parent
        visible: rel.relaciones.length === 0 || rel._vistas.length === 0
        text: rel.relaciones.length === 0 ? "Esta base no tiene tablas." : "Ninguna tabla ni columna contiene «" + rel.filtro.trim() + "»."
        color: theme.ink_dim
        font.pixelSize: theme.body
        font.family: theme.ui
    }

    ListView {
        id: lista
        anchors.fill: parent
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        model: rel._vistas
        ScrollBar.vertical: ThinScrollBar {}
        header: Item {
            width: lista.width
            height: leyenda.implicitHeight + 18
            visible: rel._vistas.length > 0
            Text {
                id: leyenda
                x: 16
                y: 10
                text: "Subrayado: clave primaria  ·  cursiva: clave foránea  ·  las madres antes que las hijas"
                color: theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.ui
            }
        }
        footer: Item { width: lista.width; height: 16 }

        delegate: Item {
            id: fila
            required property var modelData
            required property int index
            width: lista.width
            height: bloque.implicitHeight + 10

            Rectangle {
                anchors.fill: parent
                anchors.leftMargin: 8
                anchors.rightMargin: 8
                radius: theme.radius_small
                color: theme.selection
                opacity: rel.marcada === fila.modelData.nombre ? 1 : 0
                Behavior on opacity { NumberAnimation { duration: theme.normal } }
            }

            ColumnLayout {
                id: bloque
                x: 16
                y: 5
                width: Math.min(fila.width - 32, 980)
                spacing: 1

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 6
                    Text {
                        Layout.alignment: Qt.AlignTop
                        text: fila.modelData.nombre
                        color: theme.ink
                        font.pixelSize: theme.body
                        font.family: theme.ui
                        font.weight: Font.DemiBold
                        font.underline: nombreRaton.containsMouse
                        MouseArea {
                            id: nombreRaton
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: rel.abrirTabla(fila.modelData.nombre, "estructura")
                        }
                    }
                    Text {
                        Layout.fillWidth: true
                        Layout.alignment: Qt.AlignTop
                        Layout.topMargin: 1
                        textFormat: Text.StyledText
                        text: rel._atributos(fila.modelData)
                        wrapMode: Text.Wrap
                        color: theme.ink_dim
                        font.pixelSize: theme.small
                        font.family: theme.ui
                    }
                }
                Repeater {
                    model: fila.modelData.foraneas
                    delegate: RowLayout {
                        id: foranea
                        required property var modelData
                        Layout.leftMargin: 18
                        spacing: 5
                        Text {
                            text: foranea.modelData.columnas.join(", ") + "  →"
                            color: theme.ink_dim
                            font.pixelSize: theme.small
                            font.family: theme.ui
                            font.italic: true
                        }
                        Text {
                            text: foranea.modelData.tabla
                            color: theme.ink
                            font.pixelSize: theme.small
                            font.family: theme.ui
                            font.underline: destinoRaton.containsMouse
                            MouseArea {
                                id: destinoRaton
                                anchors.fill: parent
                                enabled: foranea.modelData.existe
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: rel.ver(foranea.modelData.tabla)
                            }
                        }
                        Text {
                            text: "(" + foranea.modelData.aColumnas.join(", ") + ")" + rel._reglas(foranea.modelData)
                            color: theme.ink_faint
                            font.pixelSize: theme.small
                            font.family: theme.ui
                        }
                    }
                }
                Text {
                    Layout.leftMargin: 18
                    visible: fila.modelData.unicas.length > 0
                    text: (fila.modelData.unicas.length === 1 ? "Única: " : "Únicas: ")
                          + fila.modelData.unicas.map(function(g) { return g.length > 1 ? "(" + g.join(", ") + ")" : g[0]; }).join(", ")
                    color: theme.ink_faint
                    font.pixelSize: theme.small
                    font.family: theme.ui
                }
                Text {
                    Layout.leftMargin: 18
                    visible: fila.modelData.clave.length === 0
                    text: "Sin clave primaria: ninguna columna distingue una fila de otra."
                    color: theme.ink_faint
                    font.pixelSize: theme.small
                    font.family: theme.ui
                    font.italic: true
                }
                Flow {
                    Layout.leftMargin: 18
                    Layout.fillWidth: true
                    visible: fila.modelData.referenciadaPor.length > 0
                    spacing: 4
                    Text {
                        text: "La referencian:"
                        color: theme.ink_faint
                        font.pixelSize: theme.small
                        font.family: theme.ui
                    }
                    Repeater {
                        model: fila.modelData.referenciadaPor
                        delegate: Text {
                            id: entrante
                            required property var modelData
                            required property int index
                            text: modelData.tabla + " (" + modelData.columnas.join(", ") + ")"
                                  + (index < fila.modelData.referenciadaPor.length - 1 ? "  ·" : "")
                            color: entranteRaton.containsMouse ? theme.ink : theme.ink_dim
                            font.pixelSize: theme.small
                            font.family: theme.ui
                            font.underline: entranteRaton.containsMouse
                            MouseArea {
                                id: entranteRaton
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: rel.ver(entrante.modelData.tabla)
                            }
                        }
                    }
                }
            }
        }
    }
}
