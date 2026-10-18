// BuscarDiagrama.qml — buscar dentro del dibujo y volar hasta lo encontrado.
// ↑ / ↓ recorren los resultados y la cámara ya vuela a cada uno; Intro lo deja elegido y cierra,
// Esc cierra y vuelve a donde se estaba. Busca en la escena que esté a la vista (`GraphItem.buscar`).
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Rectangle {
    id: root

    //: El lienzo (`GraphItem`) en el que se busca y por el que se vuela.
    required property var lienzo
    property bool abierto: false
    property var filas: []
    property int total: 0
    property int actual: 0
    readonly property int altoFila: 34
    //: El gris de lo secundario sobre la fila encendida (fondo claro).
    readonly property color grisSobreClaro: Qt.alpha(theme.ink_inverse, 0.68)

    //: Intro o clic en un resultado: el archivo queda elegido en toda la ventana.
    signal fijado(string path)

    visible: opacity > 0.01
    opacity: abierto ? 1 : 0
    scale: abierto ? 1 : 0.98
    transformOrigin: Item.Top
    Behavior on opacity { NumberAnimation { duration: 120; easing.type: Easing.OutCubic } }
    Behavior on scale { NumberAnimation { duration: 140; easing.type: Easing.OutCubic } }

    height: cuerpo.implicitHeight
    radius: 10
    color: Qt.alpha(theme.overlay, 0.97)
    border.width: 1
    border.color: theme.border_strong
    //: Flota sobre el dibujo: sombra en dos capas bajo el borde (se funde con él al abrir y cerrar).
    Rectangle { z: -1; x: -1; y: 1; width: parent.width + 2; height: parent.height + 2; radius: parent.radius + 1; color: "#33000000" }
    Rectangle { z: -2; x: -3; y: 4; width: parent.width + 6; height: parent.height + 6; radius: parent.radius + 3; color: "#1a000000" }

    function abrir() {
        if (!root.abierto) {
            root.lienzo.guardarVista();
            root.abierto = true;
        }
        campo.forceActiveFocus();
        campo.selectAll();
        root.buscar();
    }
    //: Con `volver`, la cámara regresa a donde estaba al abrir (Esc); sin él se queda (Intro).
    function cerrar(volver) {
        if (!root.abierto) return;
        espera.stop();
        vuelo.stop();
        root.abierto = false;
        if (volver) root.lienzo.volverAVista();
        root.lienzo.forceActiveFocus();
    }
    function buscar() {
        var r = root.lienzo.buscar(campo.text);
        root.filas = r.filas;
        root.total = r.total;
        root.actual = 0;
        lista.positionViewAtBeginning();
    }
    function mover(paso) {
        if (!root.filas.length) return;
        root.actual = (root.actual + paso + root.filas.length) % root.filas.length;
        lista.positionViewAtIndex(root.actual, ListView.Contain);
        vuelo.restart();
    }
    function elegir(indice) {
        if (espera.running) { espera.stop(); root.buscar(); }
        if (indice < 0 || indice >= root.filas.length) return;
        var path = root.filas[indice].path;
        root.cerrar(false);
        root.lienzo.volarA(path);
        root.fijado(path);
    }
    //: El nombre con el trozo que casa en claro y el resto apagado.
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

    // Unos milisegundos de espera: en un dibujo de miles de archivos no se busca en cada letra.
    Timer { id: espera; interval: 60; onTriggered: root.buscar() }
    // Mantener ↓ pulsado no lanza un vuelo por fila: sólo vuela a la última tras una pausa corta.
    Timer {
        id: vuelo
        interval: 90
        onTriggered: if (root.filas.length) root.lienzo.volarA(root.filas[root.actual].path)
    }

    // Otra vista u otro proyecto con el buscador abierto: lo escrito se busca en la escena nueva.
    Connections {
        target: root.lienzo
        function onEscenaCambiada() { if (root.abierto) root.buscar(); }
    }

    ColumnLayout {
        id: cuerpo
        anchors.left: parent.left
        anchors.right: parent.right
        spacing: 0

        RowLayout {
            Layout.fillWidth: true
            Layout.margins: 10
            Layout.leftMargin: 12
            spacing: 8
            Icon { name: "search"; size: 15; tint: campo.activeFocus ? theme.accent : theme.ink_faint }
            TextField {
                id: campo
                Layout.fillWidth: true
                placeholderText: "Buscar en el diagrama…"
                placeholderTextColor: theme.ink_faint
                color: theme.ink
                font.pixelSize: theme.body
                font.family: theme.ui
                background: Item {}
                padding: 2
                selectByMouse: true
                onTextEdited: espera.restart()
                // Esc y Ctrl+F son atajos de la ventana: con el cursor aquí, mandan sobre ellos.
                Keys.onShortcutOverride: function(event) {
                    if (event.key === Qt.Key_Escape
                        || (event.key === Qt.Key_F && (event.modifiers & Qt.ControlModifier))) event.accepted = true;
                }
                Keys.onPressed: function(event) {
                    if (event.key === Qt.Key_F && (event.modifiers & Qt.ControlModifier)) {
                        campo.selectAll();
                        event.accepted = true;
                    }
                }
                Keys.onDownPressed: root.mover(1)
                Keys.onUpPressed: root.mover(-1)
                Keys.onTabPressed: root.mover(1)
                Keys.onBacktabPressed: root.mover(-1)
                Keys.onReturnPressed: root.elegir(root.actual)
                Keys.onEnterPressed: root.elegir(root.actual)
                Keys.onEscapePressed: root.cerrar(true)
            }
            Text {
                visible: root.total > 0
                text: (root.actual + 1) + " de " + root.total
                color: theme.ink_faint
                font.pixelSize: theme.small
                font.family: theme.ui
            }
            IconButton {
                iconName: "close"
                iconSize: 12
                implicitHeight: 24
                tip: "Cerrar y volver a donde estabas  (Esc)"
                onClicked: root.cerrar(true)
            }
        }

        Rectangle {
            Layout.fillWidth: true
            implicitHeight: 1
            color: theme.border
            visible: campo.text !== ""
        }

        ListView {
            id: lista
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(contentHeight, root.altoFila * 8)
            Layout.topMargin: count ? 4 : 0
            Layout.bottomMargin: count ? 4 : 0
            visible: count > 0
            clip: true
            model: root.filas
            //: Al filtrar, las filas se encienden en cascada corta (sólo opacidad; ver EntradaFiltrada).
            populate: EntradaFiltrada {}
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ThinScrollBar {}

            delegate: Rectangle {
                id: fila
                required property var modelData
                required property int index
                readonly property bool encendida: index === root.actual
                width: lista.width - 12
                x: 6
                height: root.altoFila
                radius: 6
                color: encendida ? theme.accent : (raton.containsMouse ? theme.raised : "transparent")
                Behavior on color { ColorAnimation { duration: theme.fast } }

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 10
                    anchors.rightMargin: 10
                    spacing: 9
                    // El color del nodo en el dibujo: se reconoce antes de llegar.
                    Rectangle {
                        implicitWidth: 7
                        implicitHeight: 7
                        radius: 3.5
                        color: fila.modelData.color
                        border.width: fila.encendida ? 1 : 0
                        border.color: theme.ink_inverse
                    }
                    Text {
                        Layout.maximumWidth: fila.width * 0.5
                        textFormat: Text.StyledText
                        text: root.resaltado(fila.modelData.label, fila.modelData.marcas, fila.encendida)
                        font.pixelSize: theme.body
                        font.family: theme.ui
                        elide: Text.ElideRight
                    }
                    Text {
                        Layout.fillWidth: true
                        text: fila.modelData.ruta !== fila.modelData.label ? fila.modelData.ruta : ""
                        color: fila.encendida ? root.grisSobreClaro : theme.ink_faint
                        font.pixelSize: theme.small
                        font.family: theme.ui
                        elide: Text.ElideMiddle
                    }
                }
                MouseArea {
                    id: raton
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: root.elegir(fila.index)
                }
            }
        }

        Text {
            Layout.fillWidth: true
            Layout.margins: 12
            Layout.topMargin: 6
            visible: campo.text.trim() !== "" && root.total === 0 && !espera.running
            text: "Sin coincidencias en esta vista"
            color: theme.ink_faint
            font.pixelSize: theme.small
            font.family: theme.ui
        }

        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: theme.border; visible: lista.visible }
        RowLayout {
            Layout.fillWidth: true
            Layout.margins: 8
            Layout.leftMargin: 12
            Layout.rightMargin: 12
            visible: lista.visible
            Text {
                Layout.fillWidth: true
                text: "↑↓ recorrer   ·   Intro elegir   ·   Esc volver"
                color: theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.ui
                elide: Text.ElideRight
            }
            Text {
                visible: root.total > root.filas.length
                text: "+" + (root.total - root.filas.length) + " más · escribe más para afinar"
                color: theme.ink_dim
                font.pixelSize: theme.tiny
                font.family: theme.ui
            }
        }
    }
}
