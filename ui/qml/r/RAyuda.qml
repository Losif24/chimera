// RAyuda.qml — la ayuda de R dentro de Chimera R.
//
// `?mean` no abre el navegador: `sesion.R` manda aquí la dirección y la página se
// pide al servidor de ayuda de la propia sesión. Sus enlaces se siguen aquí mismo
// (con atrás y adelante); los de fuera de R, en el navegador.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "../components"

Item {
    id: ayuda

    property int puerto: 0
    property string url: ""
    property string titulo: ""
    property string html: ""
    property bool cargando: false
    property var _atras: []
    property var _adelante: []

    //: Abre una página; `historial` en falso para atrás/adelante.
    function abrir(direccion, historial) {
        if (!direccion) return;
        if (historial !== false && ayuda.url && ayuda.url !== direccion) {
            ayuda._atras = ayuda._atras.concat([ayuda.url]);
            ayuda._adelante = [];
        }
        ayuda.url = direccion;
        ayuda.cargando = true;
        var peticion = new XMLHttpRequest();
        peticion.onreadystatechange = function() {
            if (peticion.readyState !== XMLHttpRequest.DONE) return;
            ayuda.cargando = false;
            if (peticion.status !== 200) {
                ayuda.titulo = "";
                ayuda.html = "<p>No se encuentra esa página de ayuda.</p>";
                return;
            }
            var limpio = app.limpiarAyuda(peticion.responseText, direccion);
            ayuda.titulo = limpio.titulo;
            ayuda.html = limpio.html;
            desplazable.contentY = 0;
        };
        peticion.open("GET", direccion);
        peticion.send();
    }
    function atras() {
        if (!ayuda._atras.length) return;
        var previa = ayuda._atras[ayuda._atras.length - 1];
        ayuda._adelante = [ayuda.url].concat(ayuda._adelante);
        ayuda._atras = ayuda._atras.slice(0, -1);
        ayuda.abrir(previa, false);
    }
    function adelante() {
        if (!ayuda._adelante.length) return;
        var siguiente = ayuda._adelante[0];
        ayuda._atras = ayuda._atras.concat([ayuda.url]);
        ayuda._adelante = ayuda._adelante.slice(1);
        ayuda.abrir(siguiente, false);
    }
    //: Lo escrito en el buscador: la búsqueda de R en nombres, títulos y conceptos.
    function buscar(texto) {
        if (!texto.trim() || !ayuda.puerto) return;
        ayuda.abrir("http://127.0.0.1:" + ayuda.puerto + "/doc/html/Search?pattern=" + encodeURIComponent(texto.trim())
                    + "&fields.alias=1&fields.title=1&fields.concept=1&ignore.case=1&types.help=1");
    }
    function inicio() {
        if (ayuda.puerto) ayuda.abrir("http://127.0.0.1:" + ayuda.puerto + "/doc/html/packages.html");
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
                anchors.leftMargin: 6
                anchors.rightMargin: 6
                spacing: 4
                IconButton { quiet: true; iconName: "back"; iconSize: 13; enabled: ayuda._atras.length > 0; tip: "Atrás"; onClicked: ayuda.atras() }
                IconButton { quiet: true; iconName: "forward"; iconSize: 13; enabled: ayuda._adelante.length > 0; tip: "Adelante"; onClicked: ayuda.adelante() }
                IconButton { quiet: true; iconName: "home"; iconSize: 13; enabled: ayuda.puerto > 0; tip: "Los paquetes instalados"; onClicked: ayuda.inicio() }
                TextField {
                    id: campo
                    Layout.fillWidth: true
                    Layout.preferredHeight: 24
                    placeholderText: "Buscar en la ayuda (mean, read.csv, regresión…)"
                    placeholderTextColor: theme.ink_faint
                    color: theme.ink
                    font.family: theme.ui
                    font.pixelSize: theme.small
                    leftPadding: 8
                    background: Rectangle {
                        radius: theme.radius_small
                        color: theme.surface
                        border.width: 1
                        border.color: campo.activeFocus ? theme.accent : theme.border
                    }
                    onAccepted: ayuda.buscar(text)
                }
                IconButton {
                    quiet: true
                    iconName: "external"
                    iconSize: 13
                    enabled: ayuda.url !== ""
                    tip: "Abrir en el navegador"
                    onClicked: app.abrirEnNavegador(ayuda.url)
                }
            }
        }

        Flickable {
            id: desplazable
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            contentWidth: width
            contentHeight: pagina.implicitHeight + 32
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ThinScrollBar {}
            Text {
                id: pagina
                x: 16
                y: 12
                width: desplazable.width - 32
                textFormat: Text.RichText
                wrapMode: Text.WordWrap
                text: ayuda.html
                color: theme.ink
                linkColor: theme.ink
                font.family: theme.ui
                font.pixelSize: theme.body
                onLinkActivated: function(enlace) {
                    if (app.esDeR(enlace)) ayuda.abrir(enlace);
                    else app.abrirEnNavegador(enlace);
                }
                HoverHandler { cursorShape: pagina.hoveredLink ? Qt.PointingHandCursor : Qt.ArrowCursor }
            }
        }
    }

    Text {
        visible: ayuda.html === ""
        x: 16
        y: 50
        width: ayuda.width - 32
        text: ayuda.cargando ? "Leyendo…" : "Escribe ?mean en la consola, o busca arriba: la ayuda de R se lee aquí."
        wrapMode: Text.WordWrap
        color: theme.ink_faint
        font.family: theme.ui
        font.pixelSize: theme.small
    }
}
