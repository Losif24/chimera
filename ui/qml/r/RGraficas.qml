// RGraficas.qml — las gráficas de la sesión, una a una.
//
// R las dibuja en un dispositivo sin archivo y las guarda (ver `r/sesion.R:capturar`);
// aquí se piden como PNG al servidor de la sesión, al tamaño del panel y con la
// densidad de la pantalla: al cambiar el panel de tamaño, R vuelve a dibujarla.
// Mientras llega la nueva se sigue viendo la anterior.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import "../components"

Item {
    id: panel

    property int puerto: 0
    //: Los ids de las gráficas, de la más vieja a la más nueva.
    property var graficas: []
    property int actual: graficas.length - 1
    readonly property string id_: actual >= 0 && actual < graficas.length ? graficas[actual] : ""
    //: Hay una imagen a la vista (la ventana y las pruebas lo miran).
    readonly property bool conImagen: imagenA.status === Image.Ready || imagenB.status === Image.Ready

    signal aviso(string texto)

    onGraficasChanged: panel.actual = panel.graficas.length - 1
    //: Una nueva (o la misma, con algo más dibujado): se pide otra vez.
    function refrescar() { panel._pedir(); }

    property int _version: 0
    readonly property int _ancho: Math.max(50, Math.round(lienzo.width))
    readonly property int _alto: Math.max(50, Math.round(lienzo.height))
    function _pedir() {
        if (!panel.puerto || !panel.id_) return;
        panel._version++;
        var url = "http://127.0.0.1:" + panel.puerto + "/custom/chimera/grafica?id=" + panel.id_
                  + "&ancho=" + panel._ancho + "&alto=" + panel._alto + "&escala=" + Screen.devicePixelRatio
                  + "&v=" + panel._version;
        // Dos imágenes: la nueva carga detrás y pasa delante cuando está lista.
        var detras = arriba.esA ? imagenB : imagenA;
        detras.source = url;
    }
    //: El tamaño del panel a R: las gráficas nuevas nacen a esa medida.
    function medir() { app.tamanoGrafica(panel._ancho, panel._alto, Screen.devicePixelRatio); }
    on_AnchoChanged: redibujar.restart()
    on_AltoChanged: redibujar.restart()
    onId_Changed: panel._pedir()
    onPuertoChanged: panel._pedir()
    Timer {
        id: redibujar
        interval: 250
        onTriggered: {
            panel.medir();
            panel._pedir();
        }
    }

    FileDialog {
        id: guardarDialogo
        title: "Guardar la gráfica"
        fileMode: FileDialog.SaveFile
        defaultSuffix: "png"
        nameFilters: ["Imagen PNG (*.png)"]
        onAccepted: app.guardarGrafica(panel.id_, app.localPath(selectedFile.toString()), panel._ancho, panel._alto)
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
                IconButton {
                    quiet: true
                    iconName: "back"
                    iconSize: 13
                    enabled: panel.actual > 0
                    tip: "La anterior"
                    onClicked: panel.actual--
                }
                IconButton {
                    quiet: true
                    iconName: "forward"
                    iconSize: 13
                    enabled: panel.actual < panel.graficas.length - 1
                    tip: "La siguiente"
                    onClicked: panel.actual++
                }
                Text {
                    Layout.fillWidth: true
                    text: panel.graficas.length ? (panel.actual + 1) + " de " + panel.graficas.length : "Sin gráficas"
                    color: theme.ink_faint
                    font.pixelSize: theme.small
                    font.family: theme.ui
                }
                IconButton {
                    quiet: true
                    iconName: "copy"
                    iconSize: 13
                    enabled: panel.id_ !== ""
                    tip: "Copiar la imagen"
                    onClicked: app.copiarGrafica(panel.id_, panel._ancho, panel._alto)
                }
                IconButton {
                    quiet: true
                    iconName: "save"
                    iconSize: 13
                    enabled: panel.id_ !== ""
                    tip: "Guardar como PNG (al doble de resolución)"
                    onClicked: guardarDialogo.open()
                }
            }
        }

        Rectangle {
            id: lienzo
            Layout.fillWidth: true
            Layout.fillHeight: true
            color: theme.surface
            clip: true

            //: Cuál de las dos imágenes está delante.
            QtObject { id: arriba; property bool esA: true }
            Image {
                id: imagenA
                anchors.fill: parent
                fillMode: Image.PreserveAspectFit
                cache: false
                smooth: true
                visible: arriba.esA
                onStatusChanged: if (status === Image.Ready && !arriba.esA) arriba.esA = true
            }
            Image {
                id: imagenB
                anchors.fill: parent
                fillMode: Image.PreserveAspectFit
                cache: false
                smooth: true
                visible: !arriba.esA
                onStatusChanged: if (status === Image.Ready && arriba.esA) arriba.esA = false
            }

            Text {
                visible: panel.graficas.length === 0
                anchors.centerIn: parent
                width: parent.width - 48
                horizontalAlignment: Text.AlignHCenter
                text: "Las gráficas aparecen aquí: plot(…), hist(…), barplot(…) o ggplot2."
                wrapMode: Text.WordWrap
                color: theme.ink_faint
                font.family: theme.ui
                font.pixelSize: theme.small
            }
        }
    }
}
