// MoverPopup.qml — mover un archivo a otra carpeta (o a una nueva) sabiendo antes a quién afecta.
// Todo con teclado: escribir filtra, ↑↓ eligen, Intro mueve; una ruta que no existe se ofrece crearla.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Ventanita {
    id: root

    // La raíz va como "." por dentro: una cadena vacía no sobrevive al viaje de Python a una lista de QML.
    property string path: ""
    readonly property string nombre: path.split("/").pop()
    readonly property string origen: path.lastIndexOf("/") >= 0 ? path.substring(0, path.lastIndexOf("/")) : "."
    property string elegida: ""
    property var carpetas: []
    property var impacto: ({ usedBy: 0, names: [] })
    property string error: ""
    readonly property var visibles: calcular(filtro.text, carpetas)

    //: Las carpetas que encajan con lo escrito y, si lo escrito es una ruta que no existe, «+ruta» para crearla.
    function calcular(texto, todas) {
        var q = texto.toLowerCase();
        var lista = todas.filter(function(c) { return (c === "." ? "raíz" : c.toLowerCase()).indexOf(q) >= 0; });
        var t = texto.replace(/\\/g, "/").replace(/^\/+|\/+$/g, "").trim();
        var existe = todas.some(function(c) { return c.toLowerCase() === t.toLowerCase(); });
        return t !== "" && t !== "." && !existe ? lista.concat(["+" + t]) : lista;
    }
    readonly property bool esNueva: elegida.charAt(0) === "+"
    readonly property bool listo: esNueva || (elegida !== origen && carpetas.indexOf(elegida) >= 0)
    signal moverPedido(string path, string carpeta)
    signal crearYMoverPedido(string path, string carpeta)

    //: `carpeta` viene elegida cuando se soltó el archivo sobre ella en el mapa.
    function abrir(p, carpeta) {
        path = p;
        carpetas = ["."].concat(app.projectFolders().filter(function(c) { return !!c; }));
        impacto = app.fileImpact(p);
        error = "";
        filtro.clear();
        elegida = carpeta === undefined || carpeta === null ? "\u0000" : (carpeta === "" ? "." : carpeta);
        open();
        filtro.focusInput();
        lista.positionViewAtIndex(Math.max(0, visibles.indexOf(elegida)), ListView.Contain);
    }
    function confirmar() {
        if (!listo) return;
        if (esNueva) crearYMoverPedido(path, elegida.substring(1));
        else moverPedido(path, elegida === "." ? "" : elegida);
    }
    //: ↑ / ↓: la carpeta anterior o siguiente de la lista, saltando aquella donde ya está.
    function navegar(paso) {
        var n = visibles.length;
        if (n === 0) return;
        var i = visibles.indexOf(elegida);
        for (var intento = 0; intento < n; intento++) {
            i = i < 0 ? (paso > 0 ? 0 : n - 1) : (i + paso + n) % n;
            if (visibles[i] !== origen) break;
        }
        elegida = visibles[i];
        lista.positionViewAtIndex(i, ListView.Contain);
    }

    title: "MOVER  «" + nombre + "»"
    width: 480

    FilterField {
        id: filtro
        Layout.fillWidth: true
        placeholder: "buscar carpeta, o escribir una nueva…"
        flechas: true
        onNavegar: function(paso) { root.navegar(paso); }
        // Al escribir, la primera coincidencia queda elegida: Intro la usa.
        onTextChanged: {
            var ahora = root.calcular(text, root.carpetas);
            if (text === "" || ahora.indexOf(root.elegida) >= 0 && root.elegida !== root.origen) return;
            var primera = ahora.filter(function(c) { return c !== root.origen; })[0];
            root.elegida = primera !== undefined ? primera : "\u0000";
        }
        onAccepted: root.confirmar()
    }

    ListView {
        id: lista
        Layout.fillWidth: true
        Layout.preferredHeight: 232
        clip: true
        spacing: 1
        model: root.visibles
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ThinScrollBar {}

        delegate: Rectangle {
            required property string modelData
            readonly property bool esOrigen: modelData === root.origen
            readonly property bool esElegida: modelData === root.elegida
            readonly property bool esNueva: modelData.charAt(0) === "+"
            width: lista.width
            height: 28
            radius: theme.radius_small
            color: esElegida ? theme.accent : raton.containsMouse && !esOrigen ? theme.raised : "transparent"
            //: Fondo y texto se funden a la vez (110 ms); el icono cruza su imagen (IconoFundido).
            Behavior on color { ColorAnimation { duration: theme.fast } }
            IconoFundido {
                id: icono
                anchors.left: parent.left
                anchors.leftMargin: 9
                anchors.verticalCenter: parent.verticalCenter
                name: parent.esNueva ? "plus" : "folder"
                size: 14
                tint: parent.esElegida ? theme.ink_inverse : parent.esOrigen ? theme.ink_faint : theme.ink_dim
            }
            Text {
                anchors.left: icono.right
                anchors.leftMargin: 8
                anchors.right: marca.left
                anchors.rightMargin: 8
                anchors.verticalCenter: parent.verticalCenter
                text: parent.esNueva ? "Crear «" + parent.modelData.substring(1) + "/» y moverlo ahí"
                      : parent.modelData === "." ? "(raíz del proyecto)" : parent.modelData + "/"
                elide: Text.ElideMiddle
                color: parent.esElegida ? theme.ink_inverse : parent.esOrigen ? theme.ink_faint : theme.ink
                Behavior on color { ColorAnimation { duration: theme.fast } }
                font.pixelSize: theme.body
                font.family: parent.esNueva ? theme.ui : theme.mono
                font.weight: parent.esNueva ? Font.DemiBold : Font.Normal
            }
            Text {
                id: marca
                anchors.right: parent.right
                anchors.rightMargin: 9
                anchors.verticalCenter: parent.verticalCenter
                text: parent.esOrigen ? "aquí está" : parent.esNueva ? "carpeta nueva" : ""
                color: parent.esElegida ? theme.ink_inverse : theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.ui
            }
            MouseArea {
                id: raton
                anchors.fill: parent
                hoverEnabled: true
                enabled: !parent.esOrigen
                cursorShape: Qt.PointingHandCursor
                onClicked: root.elegida = parent.modelData
                onDoubleClicked: { root.elegida = parent.modelData; root.confirmar(); }
            }
        }
    }

    // Lo que se rompe: los imports de quien lo usa no se reescriben solos.
    Text {
        Layout.fillWidth: true
        wrapMode: Text.WordWrap
        textFormat: Text.StyledText
        color: theme.ink_dim
        font.pixelSize: theme.small
        font.family: theme.ui
        text: root.impacto.usedBy === 0
              ? "Nadie lo importa: moverlo no rompe nada."
              : "<b><font color=\"" + theme.ink + "\">" + root.impacto.usedBy + "</font></b> archivo"
                + (root.impacto.usedBy === 1 ? " lo importa" : "s lo importan") + " (" + root.impacto.names.join(", ")
                + (root.impacto.usedBy > root.impacto.names.length ? "…" : "")
                + "): sus imports no se cambian solos."
    }
    Text {
        Layout.fillWidth: true
        text: root.error !== "" ? root.error : "↑↓ elegir  ·  Intro mover  ·  una ruta que no existe se crea (p. ej. «app/modelos»)"
        wrapMode: Text.WordWrap
        color: root.error !== "" ? theme.danger : theme.ink_faint
        font.pixelSize: root.error !== "" ? theme.small : theme.tiny
        font.family: theme.ui
    }

    botones: [
        Item { Layout.fillWidth: true },
        IconButton { text: "Cancelar"; onClicked: root.close() },
        IconButton {
            iconName: root.esNueva ? "plus" : "move"
            accent: true
            enabled: root.listo
            text: !root.listo ? "Mover"
                  : root.esNueva ? "Crear y mover"
                  : "Mover a " + (root.elegida === "." ? "la raíz" : root.elegida.split("/").pop() + "/")
            onClicked: root.confirmar()
        }
    ]
}
