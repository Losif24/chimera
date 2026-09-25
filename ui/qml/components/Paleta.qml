// Paleta.qml — Ctrl+K: ir a cualquier archivo, símbolo, carpeta, vista, informe u orden escribiendo un
// trozo. «>» sólo órdenes · «@» sólo símbolos · «/» sólo carpetas. La fila elegida, en bloque invertido.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Popup {
    id: root

    //: Lo que hay que hacer con la fila elegida: {tipo, clave, texto}.
    signal elegido(var fila)

    property var filas: []
    property int actual: 0
    //: Lo secundario de la fila encendida (bloque blanco): gris medio, no el negro de la tinta.
    readonly property color grisSobreClaro: "#5C5C5C"

    parent: Overlay.overlay
    modal: true
    focus: true
    padding: 0
    width: Math.min(640, (parent ? parent.width : 800) - 48)
    height: cuerpo.implicitHeight
    x: ((parent ? parent.width : 0) - width) / 2
    y: (parent ? parent.height : 0) * 0.12

    Overlay.modal: Rectangle { color: Qt.rgba(0, 0, 0, 0.55) }

    enter: Transition {
        ParallelAnimation {
            NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 120; easing.type: Easing.OutCubic }
            NumberAnimation { property: "scale"; from: 0.98; to: 1; duration: 140; easing.type: Easing.OutCubic }
        }
    }
    exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: 90 } }

    background: Rectangle {
        radius: 10
        color: theme.overlay
        border.width: 1
        border.color: theme.border_strong
    }

    function abrir(prefijo) {
        campo.text = prefijo || "";
        root.open();
        campo.forceActiveFocus();
        buscar();
    }
    function buscar() {
        root.filas = app.paleta(campo.text);
        root.actual = 0;
        lista.positionViewAtBeginning();
    }
    function elegir(indice) {
        if (indice < 0 || indice >= root.filas.length) return;
        var fila = root.filas[indice];
        root.close();
        root.elegido(fila);
    }
    //: Intro con la búsqueda aún pendiente: primero se busca, luego se elige.
    function confirmar() {
        if (espera.running) { espera.stop(); root.buscar(); }
        root.elegir(root.actual);
    }
    function mover(paso) {
        if (!root.filas.length) return;
        root.actual = (root.actual + paso + root.filas.length) % root.filas.length;
        lista.positionViewAtIndex(root.actual, ListView.Contain);
    }
    //: El texto con las letras que casan en claro y el resto apagado.
    function resaltado(texto, marcas, encendida) {
        var claro = encendida ? theme.ink_inverse : theme.ink;
        var tenue = encendida ? root.grisSobreClaro : theme.ink_dim;
        var conjunto = {};
        for (var i = 0; i < marcas.length; i++) conjunto[marcas[i]] = true;
        var html = "";
        for (var k = 0; k < texto.length; k++) {
            var c = texto[k].replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;");
            html += conjunto[k] ? "<b><font color='" + claro + "'>" + c + "</font></b>"
                                : "<font color='" + tenue + "'>" + c + "</font>";
        }
        return html;
    }
    function icono(fila) {
        if (fila.tipo === "vista") {
            for (var i = 0; i < app.modes.length; i++)
                if (app.modes[i].id === fila.clave) return app.modes[i].icon;
        }
        return ({"archivo": "file", "símbolo": "code", "carpeta": "folder", "informe": "book",
                 "orden": "chevron-right"})[fila.tipo] || "search";
    }

    // Unos milisegundos de espera: en un proyecto de diez mil archivos no se busca en cada letra.
    Timer { id: espera; interval: 60; onTriggered: root.buscar() }

    contentItem: ColumnLayout {
        id: cuerpo
        spacing: 0

        RowLayout {
            Layout.fillWidth: true
            Layout.margins: 14
            spacing: 10
            Icon { name: "search"; size: 16; tint: theme.ink_faint }
            TextField {
                id: campo
                Layout.fillWidth: true
                placeholderText: "Archivo, símbolo, carpeta, vista u orden…"
                placeholderTextColor: theme.ink_faint
                color: theme.ink
                font.pixelSize: 15
                font.family: theme.ui
                background: Item {}
                selectByMouse: true
                onTextEdited: espera.restart()
                Keys.onDownPressed: root.mover(1)
                Keys.onUpPressed: root.mover(-1)
                Keys.onTabPressed: root.mover(1)
                Keys.onBacktabPressed: root.mover(-1)
                Keys.onReturnPressed: root.confirmar()
                Keys.onEnterPressed: root.confirmar()
                Keys.onEscapePressed: root.close()
            }
            Text {
                text: "> órdenes  ·  @ símbolos  ·  / carpetas"
                color: theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.ui
                visible: campo.text === ""
            }
        }

        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: theme.border }

        ListView {
            id: lista
            Layout.fillWidth: true
            // Lo que quepa en el 70 % de la ventana, descontando buscador y pie: el pie nunca se sale.
            Layout.preferredHeight: Math.min(contentHeight, Math.max(120, (root.parent ? root.parent.height : 600) * 0.7 - 110))
            Layout.topMargin: 6
            Layout.bottomMargin: 6
            clip: true
            model: root.filas
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ThinScrollBar {}

            delegate: Rectangle {
                id: fila
                required property var modelData
                required property int index
                readonly property bool encendida: index === root.actual
                width: lista.width - 12
                x: 6
                height: 34
                radius: 6
                color: encendida ? theme.accent : (raton.containsMouse ? theme.raised : "transparent")

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 10
                    anchors.rightMargin: 10
                    spacing: 10
                    Icon {
                        name: root.icono(fila.modelData)
                        size: 14
                        tint: fila.encendida ? theme.ink_inverse : theme.ink_faint
                    }
                    Text {
                        Layout.fillWidth: false
                        textFormat: Text.StyledText
                        text: root.resaltado(fila.modelData.texto, fila.modelData.marcas, fila.encendida)
                        font.pixelSize: theme.body
                        font.family: theme.ui
                        elide: Text.ElideRight
                        Layout.maximumWidth: fila.width * 0.55
                    }
                    Text {
                        Layout.fillWidth: true
                        text: fila.modelData.detalle
                        color: fila.encendida ? root.grisSobreClaro : theme.ink_faint
                        font.pixelSize: theme.small
                        font.family: theme.ui
                        elide: Text.ElideMiddle
                    }
                    Rectangle {
                        visible: fila.modelData.pista !== ""
                        implicitWidth: teclaTexto.implicitWidth + 12
                        implicitHeight: 20
                        radius: 4
                        color: "transparent"
                        border.width: 1
                        border.color: fila.encendida ? root.grisSobreClaro : theme.border_strong
                        Text {
                            id: teclaTexto
                            anchors.centerIn: parent
                            text: fila.modelData.pista
                            color: fila.encendida ? theme.ink_inverse : theme.ink_dim
                            font.pixelSize: theme.tiny
                            font.family: theme.ui
                        }
                    }
                }
                MouseArea {
                    id: raton
                    anchors.fill: parent
                    hoverEnabled: true
                    onEntered: root.actual = fila.index
                    onClicked: root.elegir(fila.index)
                }
            }
        }

        Text {
            Layout.fillWidth: true
            Layout.margins: 14
            Layout.topMargin: 0
            visible: root.filas.length === 0
            text: campo.text ? "Nada casa con «" + campo.text + "»." : ""
            color: theme.ink_faint
            font.pixelSize: theme.small
            font.family: theme.ui
        }

        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: theme.border }
        Text {
            Layout.fillWidth: true
            Layout.margins: 10
            Layout.leftMargin: 14
            text: "↑↓ moverse   ·   Intro abrir   ·   Esc cerrar"
            color: theme.ink_faint
            font.pixelSize: theme.tiny
            font.family: theme.ui
        }
    }
}
