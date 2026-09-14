// VisorImagen.qml — las imágenes que se abren en CODE: se ven, no se editan.
//
// Ajustada al panel de entrada (sin agrandar las pequeñas), zoom con
// Ctrl+rueda, los botones o doble clic (ajustar ⇄ 100 %), y un damero detrás
// para que se note la transparencia. Abajo, medidas, peso y formato.
import QtQuick
import QtQuick.Controls.Basic

Rectangle {
    id: visor

    property string ruta: ""          //: absoluta
    property string sello: ""         //: "mtime:bytes": si cambia, se relee del disco
    property bool ajustar: true
    property real zoom: 1.0

    readonly property bool lista: imagen.status === Image.Ready && imagen.implicitWidth > 0
    readonly property real _escalaAjuste: visor.lista
        ? Math.min(1, (vista.width - 48) / imagen.implicitWidth, (vista.height - 48) / imagen.implicitHeight)
        : 1
    readonly property real escala: Math.max(0.01, visor.ajustar ? visor._escalaAjuste : visor.zoom)
    readonly property string formato: (visor.ruta.split(".").pop() || "").toUpperCase()
    readonly property real _bytes: visor.sello.indexOf(":") > 0 ? Number(visor.sello.split(":")[1]) : 0

    function _peso(b) {
        if (b <= 0) return "";
        if (b < 1024) return b + " B";
        if (b < 1024 * 1024) return Math.round(b / 1024) + " KB";
        return (b / 1024 / 1024).toFixed(1).replace(".", ",") + " MB";
    }
    function zoomPor(factor) {
        visor.zoom = Math.max(0.05, Math.min(32, visor.escala * factor));
        visor.ajustar = false;
    }
    function tamanoReal() { visor.zoom = 1; visor.ajustar = false; }

    // Otro archivo en la misma ruta (guardado desde otro programa): se vuelve a leer.
    onSelloChanged: {
        imagen.source = "";
        imagen.source = Qt.binding(function() { return visor.ruta ? app.fileUrl(visor.ruta) : ""; });
    }

    color: theme.background

    Flickable {
        id: vista
        anchors.fill: parent
        anchors.bottomMargin: pie.height
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        contentWidth: Math.max(width, marco.width + 48)
        contentHeight: Math.max(height, marco.height + 48)
        ScrollBar.vertical: ThinScrollBar {}
        ScrollBar.horizontal: ThinScrollBar {}

        Item {
            id: marco
            width: Math.max(1, Math.round(imagen.implicitWidth * visor.escala))
            height: Math.max(1, Math.round(imagen.implicitHeight * visor.escala))
            x: Math.round((vista.contentWidth - width) / 2)
            y: Math.round((vista.contentHeight - height) / 2)

            //: Grande de más, sin damero: un Canvas de miles de píxeles no compensa.
            Canvas {
                id: damero
                anchors.fill: parent
                visible: visor.lista && width <= 4096 && height <= 4096
                onWidthChanged: requestPaint()
                onHeightChanged: requestPaint()
                onVisibleChanged: if (visible) requestPaint()
                onPaint: {
                    var ctx = getContext("2d");
                    var lado = 8;
                    ctx.fillStyle = "#2B2B2B";
                    ctx.fillRect(0, 0, width, height);
                    ctx.fillStyle = "#3A3A3A";
                    for (var y = 0; y < height; y += lado)
                        for (var x = (y / lado) % 2 ? lado : 0; x < width; x += 2 * lado)
                            ctx.fillRect(x, y, lado, lado);
                }
            }
            Image {
                id: imagen
                anchors.fill: parent
                source: visor.ruta ? app.fileUrl(visor.ruta) : ""
                cache: false
                asynchronous: true
                fillMode: Image.Stretch
                //: Ampliada, los píxeles se ven como píxeles (iconos, pixel art).
                smooth: visor.escala < 2
                mipmap: visor.escala < 1
            }
        }

        WheelHandler {
            acceptedModifiers: Qt.ControlModifier
            onWheel: function(event) { visor.zoomPor(event.angleDelta.y > 0 ? 1.2 : 1 / 1.2); }
        }
        TapHandler {
            onDoubleTapped: visor.ajustar ? visor.tamanoReal() : (visor.ajustar = true)
        }
    }

    Column {
        anchors.centerIn: vista
        spacing: 6
        visible: imagen.status === Image.Error
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: "No se pudo abrir la imagen"
            color: theme.ink
            font.pixelSize: theme.body
            font.family: theme.ui
        }
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: "El archivo está dañado o el formato no es compatible."
            color: theme.ink_faint
            font.pixelSize: theme.small
            font.family: theme.ui
        }
    }

    // ── el pie: qué es y a qué tamaño se ve ─────────────────────────────
    Rectangle {
        id: pie
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: 26
        color: theme.surface
        Rectangle { width: parent.width; height: 1; color: theme.border }

        Text {
            anchors.left: parent.left
            anchors.leftMargin: 12
            anchors.right: controles.left
            anchors.rightMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            elide: Text.ElideRight
            text: [visor.lista ? imagen.implicitWidth + " × " + imagen.implicitHeight + " px" : "",
                   visor._peso(visor._bytes), visor.formato].filter(function(s) { return s !== ""; }).join("   ·   ")
            color: theme.ink_dim
            font.pixelSize: theme.small
            font.family: theme.ui
        }

        Row {
            id: controles
            anchors.right: parent.right
            anchors.rightMargin: 6
            anchors.verticalCenter: parent.verticalCenter
            spacing: 2

            IconButton {
                iconName: "zoom-out"; iconSize: 11; quiet: true
                width: 22; height: 22; leftPadding: 5; rightPadding: 5
                tip: "Alejar  (Ctrl+rueda)"
                onClicked: visor.zoomPor(1 / 1.25)
            }
            IconButton {
                width: 50; height: 22; quiet: true; leftPadding: 4; rightPadding: 4
                text: Math.round(visor.escala * 100) + " %"
                tip: "Ver a tamaño real (100 %)"
                onClicked: visor.tamanoReal()
            }
            IconButton {
                iconName: "zoom-in"; iconSize: 11; quiet: true
                width: 22; height: 22; leftPadding: 5; rightPadding: 5
                tip: "Acercar  (Ctrl+rueda)"
                onClicked: visor.zoomPor(1.25)
            }
            IconButton {
                iconName: "fit"; iconSize: 11; quiet: true
                width: 22; height: 22; leftPadding: 5; rightPadding: 5
                active: visor.ajustar
                tip: "Ajustar al panel  (doble clic)"
                onClicked: visor.ajustar = true
            }
        }
    }
}
