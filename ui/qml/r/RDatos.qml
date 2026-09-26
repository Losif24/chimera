// RDatos.qml — un data.frame (o lo abierto con `View()`) en su pestaña.
//
// La rejilla es la de Chimera DB (`DbRejilla`); el modelo (`ui/r_modelo.py`) le trae
// las filas de R por páginas. Sólo se mira: los datos se cambian en R. Si el objeto
// cambia en la sesión (se vuelve a asignar), la ventana pide `recargar()`.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "../components"

Item {
    id: vista

    //: «global:nombre» (un objeto del entorno) o el id que dio `View()`.
    property string ident: ""
    property string titulo: ""
    property bool activa: false
    property int puerto: 0
    property var modelo: null

    signal aviso(string texto)

    function _crear() {
        if (vista.modelo || !vista.puerto || !vista.ident) return;
        vista.modelo = app.modeloDatos(vista.ident, vista.titulo);
    }
    function recargar() {
        if (vista.modelo) vista.modelo.recargar();
        else vista._crear();
    }
    onPuertoChanged: vista._crear()
    Component.onCompleted: vista._crear()
    Component.onDestruction: if (vista.modelo) app.soltarModelo(vista.modelo)

    Connections {
        target: vista.modelo
        function onAviso(texto) { vista.aviso(texto); }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: theme.db_barra || 34
            color: theme.background
            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 12
                anchors.rightMargin: 10
                spacing: 8
                Icon { name: "table"; size: 13; tint: theme.ink }
                Text {
                    text: vista.titulo
                    color: theme.ink
                    font.pixelSize: theme.small
                    font.family: theme.mono
                    font.weight: Font.DemiBold
                }
                Text {
                    Layout.fillWidth: true
                    text: !vista.modelo ? "esperando a R…"
                          : vista.modelo.error ? vista.modelo.error
                          : Number(vista.modelo.total).toLocaleString(Qt.locale("es_CO"), "f", 0)
                            + (vista.modelo.total === 1 ? " fila" : " filas") + " × " + vista.modelo.columnas.length
                            + (vista.modelo.columnas.length === 1 ? " columna" : " columnas")
                            + (vista.modelo.cargadas < vista.modelo.total
                               ? "  ·  " + vista.modelo.cargadas + " leídas (baja para ver más)" : "")
                    elide: Text.ElideRight
                    color: theme.ink_faint
                    font.pixelSize: theme.small
                    font.family: theme.ui
                }
                Text {
                    visible: vista.width > 640
                    text: "clic en una columna para ordenar"
                    color: theme.ink_faint
                    font.pixelSize: theme.tiny
                    font.family: theme.ui
                }
                IconButton {
                    quiet: true
                    iconName: "refresh"
                    iconSize: 13
                    tip: "Volver a leer de R"
                    onClicked: vista.recargar()
                }
            }
        }

        DbRejilla {
            Layout.fillWidth: true
            Layout.fillHeight: true
            modelo: vista.modelo
            onAviso: function(texto) { vista.aviso(texto); }
        }
    }
}
