// DestinoSqlPopup.qml — contra qué base se ejecuta este .sql en Chimera DB (ver `db/destinos.py`).
// Las que hay junto al archivo o en el proyecto, las recientes de DB y sus conexiones guardadas;
// la elegida se recuerda para ESTE archivo. Las conexiones nuevas se crean en DB (allí se
// guarda la contraseña): desde aquí sólo se elige.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts

Ventanita {
    id: root

    property string ruta: ""
    property var lista: []
    //: La clave de la elegida ahora (se marca).
    property string actual: ""
    //: Lo que se pidió al abrir («actual», «todo» o nada): se hace al elegir.
    property string luego: ""
    signal elegido(var destino, string luego)
    signal abrirDb()

    function abrir(rutaSql, destinos, claveActual, pedido) {
        root.ruta = rutaSql;
        root.lista = destinos;
        root.actual = claveActual || "";
        root.luego = pedido || "";
        var i = destinos.findIndex(function(d) { return d.clave === root.actual; });
        vista.currentIndex = i >= 0 ? i : 0;
        open();
        vista.forceActiveFocus();
    }
    function _elegir(destino) {
        close();
        root.elegido(destino, root.luego);
    }

    width: 560
    title: "EJECUTAR EN CHIMERA DB  ·  " + root.ruta.replace(/^.*[\\\/]/, "")

    Text {
        Layout.fillWidth: true
        text: "¿Contra qué base? Se recuerda para este archivo."
        wrapMode: Text.WordWrap
        color: theme.ink_dim
        font.pixelSize: theme.small
        font.family: theme.ui
    }

    ListView {
        id: vista
        Layout.fillWidth: true
        Layout.preferredHeight: Math.min(contentHeight, 320)
        visible: root.lista.length > 0
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        model: root.lista
        ScrollBar.vertical: ThinScrollBar {}
        Keys.onReturnPressed: if (currentIndex >= 0) root._elegir(root.lista[currentIndex])
        Keys.onEnterPressed: if (currentIndex >= 0) root._elegir(root.lista[currentIndex])
        delegate: Rectangle {
            id: fila
            required property var modelData
            required property int index
            width: vista.width
            height: 44
            color: vista.currentIndex === fila.index || filaRaton.containsMouse ? theme.raised : "transparent"
            radius: theme.radius_small
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 10
                anchors.rightMargin: 10
                spacing: 10
                Icon { name: "database"; size: 14; tint: theme.ink_dim }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 1
                    Text {
                        Layout.fillWidth: true
                        text: fila.modelData.nombre
                        elide: Text.ElideMiddle
                        color: theme.ink
                        font.pixelSize: theme.body
                        font.family: theme.ui
                    }
                    Text {
                        Layout.fillWidth: true
                        text: fila.modelData.detalle
                        elide: Text.ElideMiddle
                        color: theme.ink_faint
                        font.pixelSize: theme.tiny
                        font.family: theme.ui
                    }
                }
                // Producción: sólo lectura en DB, y que se vea antes de elegirla.
                Rectangle {
                    visible: fila.modelData.produccion
                    implicitWidth: produccionTexto.implicitWidth + 12
                    implicitHeight: 18
                    radius: 3
                    color: theme.accent
                    Text {
                        id: produccionTexto
                        anchors.centerIn: parent
                        text: "PRODUCCIÓN"
                        color: theme.ink_inverse
                        font.pixelSize: 9
                        font.family: theme.ui
                        font.weight: Font.Bold
                    }
                }
                Icon { visible: fila.modelData.clave === root.actual; name: "check"; size: 13; tint: theme.ink }
            }
            MouseArea {
                id: filaRaton
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: root._elegir(fila.modelData)
            }
        }
    }

    Text {
        Layout.fillWidth: true
        visible: root.lista.length === 0
        text: "No hay ninguna base a mano: elige un archivo SQLite, o crea una conexión en Chimera DB."
        wrapMode: Text.WordWrap
        color: theme.ink_dim
        font.pixelSize: theme.small
        font.family: theme.ui
    }

    botones: [
        IconButton { iconName: "folder"; text: "Otro archivo SQLite…"; onClicked: archivoDialogo.open() },
        IconButton { iconName: "database"; text: "Conexiones en Chimera DB"; onClicked: { root.close(); root.abrirDb(); } },
        Item { Layout.fillWidth: true },
        IconButton { text: "Cancelar"; onClicked: root.close() }
    ]

    FileDialog {
        id: archivoDialogo
        title: "La base SQLite contra la que ejecutar"
        nameFilters: ["Bases SQLite (*.db *.sqlite *.sqlite3 *.db3)", "Todos los archivos (*)"]
        onAccepted: root._elegir({ tipo: "sqlite", ruta: app.localPath(selectedFile.toString()) })
    }
}
