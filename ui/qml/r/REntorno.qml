// REntorno.qml — lo que hay en la sesión de R: datos, valores y funciones.
//
// Llega en cada `estado.json` (ver `r/sesion.R:objetos`). Una tabla (data.frame,
// matriz o vector largo) se abre en la rejilla con un clic; doble clic en cualquier
// otra cosa escribe su nombre en la consola para verla entera.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "../components"

Item {
    id: entorno

    property var objetos: []
    property bool ocupado: false

    signal abrir(string nombre)
    signal mostrar(string nombre)
    signal borrarTodo()

    property string filtro: ""
    readonly property var _vistos: entorno.objetos.filter(function(o) {
        return !entorno.filtro || o.nombre.toLowerCase().indexOf(entorno.filtro.toLowerCase()) >= 0;
    })
    readonly property var _grupos: [
        { id: "datos", titulo: "DATOS" }, { id: "valores", titulo: "VALORES" }, { id: "funciones", titulo: "FUNCIONES" }]

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 34
            color: theme.background
            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 10
                anchors.rightMargin: 6
                spacing: 6
                TextField {
                    id: buscar
                    Layout.fillWidth: true
                    Layout.preferredHeight: 24
                    placeholderText: "Buscar en el entorno"
                    placeholderTextColor: theme.ink_faint
                    color: theme.ink
                    font.family: theme.ui
                    font.pixelSize: theme.small
                    leftPadding: 8
                    background: Rectangle {
                        radius: theme.radius_small
                        color: theme.surface
                        border.width: 1
                        border.color: buscar.activeFocus ? theme.accent : theme.border
                    }
                    onTextChanged: entorno.filtro = text
                }
                IconButton {
                    quiet: true
                    iconName: "trash"
                    iconSize: 13
                    enabled: entorno.objetos.length > 0 && !entorno.ocupado
                    tip: "Borrar todos los objetos de la sesión"
                    onClicked: entorno.borrarTodo()
                }
            }
        }

        ListView {
            id: lista
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ThinScrollBar {}
            model: {
                // Aplanado: un rótulo por grupo y sus objetos debajo.
                var filas = [];
                for (var g = 0; g < entorno._grupos.length; g++) {
                    var grupo = entorno._grupos[g];
                    var de = entorno._vistos.filter(function(o) { return o.grupo === grupo.id; });
                    if (!de.length) continue;
                    filas.push({ rotulo: grupo.titulo });
                    for (var i = 0; i < de.length; i++) filas.push(de[i]);
                }
                return filas;
            }
            delegate: Rectangle {
                id: renglon
                required property var modelData
                readonly property bool esRotulo: !!renglon.modelData.rotulo
                width: ListView.view.width
                height: renglon.esRotulo ? 28 : 26
                color: !renglon.esRotulo && raton.containsMouse ? theme.raised : "transparent"
                RotuloSeccion {
                    visible: renglon.esRotulo
                    anchors.left: parent.left
                    anchors.leftMargin: 12
                    anchors.bottom: parent.bottom
                    anchors.bottomMargin: 4
                    text: renglon.modelData.rotulo || ""
                }
                RowLayout {
                    visible: !renglon.esRotulo
                    anchors.fill: parent
                    anchors.leftMargin: 12
                    anchors.rightMargin: 10
                    spacing: 8
                    Icon {
                        visible: !!renglon.modelData.tabla
                        name: "table"
                        size: 11
                        tint: theme.ink
                    }
                    Text {
                        Layout.preferredWidth: Math.min(implicitWidth, lista.width * 0.35)
                        text: renglon.modelData.nombre || ""
                        elide: Text.ElideRight
                        color: theme.ink
                        font.family: theme.mono
                        font.pixelSize: theme.small
                        font.weight: Font.DemiBold
                    }
                    Text {
                        Layout.fillWidth: true
                        text: renglon.modelData.resumen || ""
                        elide: Text.ElideRight
                        color: theme.ink_dim
                        font.family: theme.mono
                        font.pixelSize: theme.small
                    }
                    Text {
                        text: renglon.modelData.tamano || ""
                        color: theme.ink_faint
                        font.family: theme.ui
                        font.pixelSize: theme.tiny
                    }
                }
                MouseArea {
                    id: raton
                    enabled: !renglon.esRotulo
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: renglon.modelData.tabla ? Qt.PointingHandCursor : Qt.ArrowCursor
                    onClicked: if (renglon.modelData.tabla) entorno.abrir(renglon.modelData.nombre)
                    onDoubleClicked: if (!renglon.modelData.tabla) entorno.mostrar(renglon.modelData.nombre)
                }
                ToolTip.visible: raton.containsMouse && (renglon.modelData.resumen || "").length > 40
                ToolTip.delay: 600
                ToolTip.text: (renglon.modelData.clase || "") + " · " + (renglon.modelData.resumen || "")
            }
        }

    }

    Text {
        visible: entorno.objetos.length === 0
        x: 16
        y: 50
        width: entorno.width - 32
        text: "El entorno está vacío. Lo que asignes (x <- 1:10, datos <- read.csv(…)) aparece aquí."
        wrapMode: Text.WordWrap
        color: theme.ink_faint
        font.family: theme.ui
        font.pixelSize: theme.small
    }
}
