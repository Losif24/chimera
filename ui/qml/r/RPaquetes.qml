// RPaquetes.qml — los paquetes de R: los tuyos, los que trae Chimera y los de R.
//
// Instalar, actualizar, quitar y cargar se hace escribiendo la orden en la consola,
// a la vista (así se ve el progreso y cualquier error, como si se hubiera tecleado).
// Los tuyos van a tu biblioteca, fuera de Chimera: sobreviven a las actualizaciones.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "../components"

Item {
    id: panel

    property int puerto: 0
    property bool ocupado: false
    property bool activa: false

    //: Una orden para la consola (ver `RApp.enviar`).
    signal orden(string codigo)

    property var paquetes: []
    property string filtro: ""
    property string error: ""

    function recargar() {
        if (!panel.puerto) return;
        var peticion = new XMLHttpRequest();
        peticion.onreadystatechange = function() {
            if (peticion.readyState !== XMLHttpRequest.DONE) return;
            if (peticion.status !== 200) { panel.error = "R no contesta."; return; }
            try {
                var lista = JSON.parse(peticion.responseText);
                if (lista.error) { panel.error = lista.error; return; }
                lista.sort(function(a, b) { return a.nombre.toLowerCase() < b.nombre.toLowerCase() ? -1 : 1; });
                panel.paquetes = lista;
                panel.error = "";
            } catch (e) {
                panel.error = "R devolvió algo ilegible.";
            }
        };
        peticion.open("GET", "http://127.0.0.1:" + panel.puerto + "/custom/chimera/paquetes");
        peticion.send();
    }
    onPuertoChanged: panel.recargar()
    onActivaChanged: if (panel.activa) panel.recargar()

    readonly property var _grupos: [
        { titulo: "TUYOS", de: function(p) { return !p.base && !p.serie; } },
        { titulo: "INCLUIDOS CON CHIMERA", de: function(p) { return !p.base && p.serie; } },
        { titulo: "DE R", de: function(p) { return p.base; } }]

    function _comillas(nombre) { return "\"" + nombre.replace(/["\\]/g, "") + "\""; }

    Ventanita {
        id: instalarVentana
        title: "Instalar paquetes"
        width: 460
        function abrir() { nombres.text = ""; instalarVentana.open(); nombres.forceActiveFocus(); }
        function aceptar() {
            var lista = nombres.text.split(/[\s,]+/).filter(function(n) { return /^[A-Za-z][\w.]*$/.test(n); });
            instalarVentana.close();
            if (lista.length)
                panel.orden("install.packages(c(" + lista.map(panel._comillas).join(", ") + "))");
        }
        Text {
            Layout.fillWidth: true
            text: "Los nombres, separados por espacios o comas (por ejemplo: ggplot2 dplyr readxl). "
                  + "Se bajan ya compilados de CRAN a tu biblioteca: no hace falta nada más."
            wrapMode: Text.WordWrap
            color: theme.ink_dim
            font.pixelSize: theme.small
            font.family: theme.ui
        }
        TextField {
            id: nombres
            Layout.fillWidth: true
            color: theme.ink
            placeholderText: "ggplot2 dplyr"
            placeholderTextColor: theme.ink_faint
            font.family: theme.mono
            font.pixelSize: theme.body
            background: Rectangle {
                radius: theme.radius_small
                color: theme.background
                border.width: 1
                border.color: nombres.activeFocus ? theme.accent : theme.border_strong
            }
            onAccepted: instalarVentana.aceptar()
        }
        botones: [
            Item { Layout.fillWidth: true },
            IconButton { text: "Cancelar"; onClicked: instalarVentana.close() },
            IconButton { accent: true; iconName: "plus"; text: "Instalar"; onClicked: instalarVentana.aceptar() }
        ]
    }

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
                IconButton {
                    accent: true
                    iconName: "plus"
                    text: "Instalar…"
                    enabled: !panel.ocupado
                    onClicked: instalarVentana.abrir()
                }
                IconButton {
                    iconName: "refresh"
                    text: "Actualizar"
                    enabled: !panel.ocupado
                    tip: "Pone al día los paquetes que instalaste tú"
                    onClicked: panel.orden("update.packages(lib.loc = .libPaths()[1], ask = FALSE)")
                }
                TextField {
                    id: buscar
                    Layout.fillWidth: true
                    Layout.preferredHeight: 24
                    placeholderText: "Buscar"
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
                    onTextChanged: panel.filtro = text.toLowerCase()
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
                var filas = [];
                var vistos = panel.paquetes.filter(function(p) {
                    return !panel.filtro || p.nombre.toLowerCase().indexOf(panel.filtro) >= 0
                           || (p.titulo || "").toLowerCase().indexOf(panel.filtro) >= 0;
                });
                for (var g = 0; g < panel._grupos.length; g++) {
                    var de = vistos.filter(panel._grupos[g].de);
                    if (!de.length) continue;
                    filas.push({ rotulo: panel._grupos[g].titulo + "  ·  " + de.length });
                    for (var i = 0; i < de.length; i++) filas.push(de[i]);
                }
                return filas;
            }
            delegate: Rectangle {
                id: renglon
                required property var modelData
                readonly property bool esRotulo: !!renglon.modelData.rotulo
                width: ListView.view.width
                height: renglon.esRotulo ? 28 : 34
                color: !renglon.esRotulo && raton.containsMouse ? theme.raised : "transparent"
                RotuloSeccion {
                    visible: renglon.esRotulo
                    anchors.left: parent.left
                    anchors.leftMargin: 12
                    anchors.bottom: parent.bottom
                    anchors.bottomMargin: 4
                    text: renglon.modelData.rotulo || ""
                }
                MouseArea { id: raton; anchors.fill: parent; hoverEnabled: true; enabled: !renglon.esRotulo }
                RowLayout {
                    visible: !renglon.esRotulo
                    anchors.fill: parent
                    anchors.leftMargin: 10
                    anchors.rightMargin: 8
                    spacing: 8
                    // Cargado o no: se carga o se suelta con library() / detach().
                    Casilla {
                        checked: !!renglon.modelData.cargado
                        enabled: !panel.ocupado && renglon.modelData.nombre !== "base"
                        onClicked: {
                            var n = renglon.modelData.nombre;
                            panel.orden(checked ? "library(" + n + ")"
                                                : "detach(\"package:" + n + "\", unload = TRUE)");
                        }
                    }
                    Column {
                        Layout.fillWidth: true
                        spacing: 1
                        Text {
                            width: parent.width
                            text: (renglon.modelData.nombre || "") + "  " + (renglon.modelData.version || "")
                            elide: Text.ElideRight
                            color: theme.ink
                            font.family: theme.mono
                            font.pixelSize: theme.small
                        }
                        Text {
                            width: parent.width
                            text: renglon.modelData.titulo || ""
                            elide: Text.ElideRight
                            color: theme.ink_faint
                            font.family: theme.ui
                            font.pixelSize: theme.tiny
                        }
                    }
                    IconButton {
                        quiet: true
                        visible: raton.containsMouse || hovered
                        iconName: "book"
                        iconSize: 12
                        tip: "Su ayuda"
                        onClicked: panel.orden("help(package = \"" + renglon.modelData.nombre + "\", help_type = \"html\")")
                    }
                    IconButton {
                        quiet: true
                        visible: (raton.containsMouse || hovered) && !renglon.modelData.base && !renglon.modelData.serie
                        enabled: !panel.ocupado
                        iconName: "trash"
                        iconSize: 12
                        tip: "Quitarlo de tu biblioteca"
                        onClicked: panel.orden("remove.packages(" + panel._comillas(renglon.modelData.nombre) + ")")
                    }
                }
            }
        }
    }

    Text {
        visible: panel.error !== "" || panel.paquetes.length === 0
        x: 16
        y: 50
        width: panel.width - 32
        text: panel.error || "Esperando a R…"
        wrapMode: Text.WordWrap
        color: theme.ink_faint
        font.family: theme.ui
        font.pixelSize: theme.small
    }
}
