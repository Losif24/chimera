// Paleta.qml — Ctrl+K: ir a cualquier archivo, símbolo, carpeta, vista, informe u orden escribiendo un
// trozo. «>» sólo órdenes · «@» sólo símbolos · «/» sólo carpetas. La fila elegida, en bloque invertido.
// CODE la usa con su propia `fuente` (ver `paleta_code.py`): Ctrl+P, Ctrl+Mayús+P, F1.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Popup {
    id: root

    //: Lo que hay que hacer con la fila elegida: {tipo, clave, texto}.
    signal elegido(var fila)
    //: La fila encendida al moverse (CODE enseña esa línea mientras tanto) y el cierre sin elegir.
    signal resaltada(var fila)
    signal cancelada()
    property bool _hecho: false
    onActualChanged: if (root.opened && root.filas.length) root.resaltada(root.filas[root.actual])
    onFilasChanged: if (root.opened && root.filas.length) root.resaltada(root.filas[Math.min(root.actual, root.filas.length - 1)])
    onClosed: if (!root._hecho) root.cancelada()

    property var filas: []
    property int actual: 0
    //: De dónde salen las filas para lo escrito; ANÁLISIS usa la de fábrica.
    property var fuente: function(texto) { return app.paleta(texto); }
    property string indicacion: "Archivo, símbolo, carpeta, vista u orden…"
    property string ayuda: "> órdenes  ·  @ símbolos  ·  / carpetas"
    //: Lo escrito ahora (para quien rellena `filas` más tarde, como el motor de BUSCAR).
    readonly property string texto: campo.text
    //: CODE la quiere a su escala: filas y letra más bajas.
    property int altoFila: 34
    property int letraCampo: 15
    property int ancho: 640
    //: Lo secundario de la fila encendida (bloque blanco): gris medio, no el negro de la tinta.
    readonly property color grisSobreClaro: "#5C5C5C"

    parent: Overlay.overlay
    modal: true
    focus: true
    padding: 0
    width: Math.min(root.ancho, (parent ? parent.width : 800) - 48)
    height: cuerpo.implicitHeight
    x: ((parent ? parent.width : 0) - width) / 2
    y: (parent ? parent.height : 0) * 0.12

    Overlay.modal: Rectangle { color: Qt.rgba(0, 0, 0, 0.55) }

    //: Con animaciones reducidas, sólo el fundido (sin crecer) y de golpe: las duraciones son las del tema.
    enter: Transition {
        ParallelAnimation {
            NumberAnimation { property: "opacity"; from: 0; to: 1; duration: theme.fast; easing.type: Easing.OutCubic }
            NumberAnimation {
                property: "scale"
                from: theme.reducedMotion === true ? 1 : 0.98
                to: 1
                duration: theme.fast
                easing.type: Easing.OutCubic
            }
        }
    }
    exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: theme.fast } }

    background: Rectangle {
        radius: 10
        color: theme.overlay
        border.width: 1
        border.color: theme.border_strong
        //: Sombra en dos capas bajo el canto, como Ventanita.
        Rectangle { z: -1; x: -1; y: 1; width: parent.width + 2; height: parent.height + 2; radius: parent.radius + 1; color: "#33000000" }
        Rectangle { z: -2; x: -3; y: 4; width: parent.width + 6; height: parent.height + 6; radius: parent.radius + 3; color: "#1a000000" }
    }

    function abrir(prefijo) {
        root._hecho = false;
        campo.text = prefijo || "";
        root.open();
        campo.forceActiveFocus();
        buscar();
    }
    function buscar() {
        root.filas = root.fuente(campo.text);
        root.actual = 0;
        lista.positionViewAtBeginning();
    }
    function elegir(indice) {
        if (indice < 0 || indice >= root.filas.length) return;
        var fila = root.filas[indice];
        // Una pista («> Órdenes»…) no cierra: escribe su prefijo y sigue.
        if (fila.tipo === "pista") { campo.text = fila.clave; campo.forceActiveFocus(); root.buscar(); return; }
        if (fila.tipo === "aviso") return;
        root._hecho = true;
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
        return ({"archivo": "file", "símbolo": "code", "nombre": "code", "carpeta": "folder", "informe": "book",
                 "orden": "chevron-right", "línea": "target", "pista": "info", "aviso": "info"})[fila.tipo] || "search";
    }

    // Unos milisegundos de espera: en un proyecto de diez mil archivos no se busca en cada letra.
    Timer { id: espera; interval: 60; onTriggered: root.buscar() }

    contentItem: ColumnLayout {
        id: cuerpo
        spacing: 0

        RowLayout {
            Layout.fillWidth: true
            Layout.margins: root.altoFila < 30 ? 9 : 14
            spacing: 10
            Icon { name: "search"; size: root.altoFila < 30 ? 14 : 16; tint: theme.ink_faint }
            TextField {
                id: campo
                Layout.fillWidth: true
                placeholderText: root.indicacion
                placeholderTextColor: theme.ink_faint
                color: theme.ink
                font.pixelSize: root.letraCampo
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
                text: root.ayuda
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
