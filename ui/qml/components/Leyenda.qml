// Leyenda.qml — cómo se lee la vista: qué es cada color y cada línea, con las tintas del propio dibujo.
import QtQuick
import QtQuick.Layouts

Rectangle {
    id: root

    property string modo: ""
    property bool porPapel: false
    //: La rama por módulos (encendida a mano): se lee de otra manera.
    property bool modulos: false
    //: Hay flechas a trazos en el dibujo (deducidas, sin confirmar por el proyecto).
    property bool deducidas: false
    signal cerrar()

    readonly property var filas: calcular(modo, porPapel, modulos).concat(
        deducidas && modo !== "peso"
            ? [{ tipo: "trazos", tinta: theme.ink_dim,
                 texto: "A trazos: deducida por el nombre; el proyecto no la confirma" }] : [])

    function calcular(m, papel, porModulos) {
        var color = { tipo: "colores", texto: papel
            ? "Color: su papel, el mismo que en los filtros de la izquierda"
            : "Color: su carpeta; cada bloque lleva uno" };
        var senalar = [
            { tipo: "linea", tinta: theme.positive, texto: "Al señalar un archivo: quien depende de él" },
            { tipo: "linea", tinta: theme.info, texto: "Al señalar un archivo: de quién depende él" }];
        var atras = { tipo: "linea", tinta: theme.danger, texto: "Va contra las capas: una de abajo tira de una de arriba" };
        var lejos = { tipo: "tesela", texto: "De lejos una tarjeta es un bloque: acércate o señálala para leer su nombre" };
        if (m === "rama" && porModulos)
            return [{ tipo: "caja", texto: "Cada caja es una carpeta: su ancho, cuántos archivos; su raya, de qué papeles" },
                    { tipo: "texto", texto: "Abajo lo que no depende de nadie de aquí; encima, quien lo usa" },
                    { tipo: "linea", tinta: theme.ink_dim, texto: "Dependencias sumadas: más opaco, más dependencias" },
                    atras,
                    { tipo: "caja", texto: "Contorno discontinuo: fuera de esta carpeta (arriba te usa, abajo la usas)" },
                    { tipo: "texto", texto: "Doble clic entra en una carpeta; Retroceso sube; las migas vuelven" }]
                   .concat(senalar);
        if (m === "rama")
            return [color, { tipo: "linea", tinta: theme.accent, texto: "Lo que el arranque pone en marcha" },
                    atras, { tipo: "linea", tinta: theme.muted, texto: "El resto de dependencias" }]
                   .concat(senalar)
                   .concat([{ tipo: "caja", texto: "Carpeta vacía: suelta archivos en ella" }, lejos]);
        if (m === "capas")
            return [color, { tipo: "texto", texto: "Cada columna es una carpeta, de cimiento (izquierda) a cúspide" },
                    atras, { tipo: "linea", tinta: theme.muted, texto: "Dependencias en el sentido correcto" }]
                   .concat(senalar).concat([lejos]);
        if (m === "vecindario")
            return [{ tipo: "texto", texto: "En el centro, el archivo elegido" },
                    { tipo: "linea", tinta: theme.positive, texto: "A la izquierda: lo que se rompe si lo tocas" },
                    { tipo: "linea", tinta: theme.info, texto: "A la derecha: lo que necesita para funcionar" },
                    atras];
        if (m === "peso")
            return [{ tipo: "tesela", texto: "El tamaño de cada bloque son sus líneas de código" },
                    color, { tipo: "texto", texto: "Los recuadros anidados son carpetas dentro de carpetas" }];
        return [];
    }

    width: 300
    height: columna.implicitHeight + 22
    radius: theme.radius
    color: Qt.alpha(theme.overlay, 0.96)
    border.width: 1
    border.color: theme.border

    //: Al abrirse entra con fundido y 4 px desde arriba (190 ms); flota sobre el mapa con sombra.
    transform: Translate { id: entradaY }
    onVisibleChanged: if (visible) entrada.restart()
    ParallelAnimation {
        id: entrada
        NumberAnimation { target: root; property: "opacity"; from: 0; to: 1; duration: theme.normal; easing.type: Easing.OutCubic }
        NumberAnimation { target: entradaY; property: "y"; from: theme.reducedMotion === true ? 0 : -4; to: 0; duration: theme.normal; easing.type: Easing.OutCubic }
    }
    Rectangle { z: -1; x: -1; y: 1; width: parent.width + 2; height: parent.height + 2; radius: parent.radius + 1; color: "#33000000" }
    Rectangle { z: -2; x: -3; y: 4; width: parent.width + 6; height: parent.height + 6; radius: parent.radius + 3; color: "#1a000000" }

    ColumnLayout {
        id: columna
        anchors.fill: parent
        anchors.margins: 11
        spacing: 8

        RowLayout {
            Layout.fillWidth: true
            Text {
                text: "CÓMO SE LEE"
                color: theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.ui
                font.weight: Font.DemiBold
                font.letterSpacing: 1.2
            }
            Item { Layout.fillWidth: true }
            Icon {
                name: "close"
                size: 12
                tint: cierre.containsMouse ? theme.ink : theme.ink_faint
                MouseArea {
                    id: cierre
                    anchors.fill: parent
                    anchors.margins: -6
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: root.cerrar()
                }
            }
        }

        Repeater {
            model: root.filas
            RowLayout {
                required property var modelData
                Layout.fillWidth: true
                spacing: 10

                // La muestra, dibujada como en el mapa.
                Item {
                    Layout.preferredWidth: 22
                    Layout.preferredHeight: 12
                    Layout.alignment: Qt.AlignTop
                    Layout.topMargin: 2
                    Rectangle {
                        visible: modelData.tipo === "linea"
                        anchors.verticalCenter: parent.verticalCenter
                        width: parent.width
                        height: 2
                        radius: 1
                        color: modelData.tinta || "transparent"
                    }
                    Row {
                        visible: modelData.tipo === "trazos"
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 3
                        Repeater {
                            model: 4
                            Rectangle { width: 3.5; height: 1.5; color: modelData.tinta || "transparent" }
                        }
                    }
                    Row {
                        visible: modelData.tipo === "colores"
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 2
                        Repeater {
                            model: 3
                            Rectangle {
                                required property int index
                                width: 6
                                height: 6
                                radius: 1
                                color: theme.categorical[index]
                            }
                        }
                    }
                    Rectangle {
                        visible: modelData.tipo === "tesela"
                        anchors.centerIn: parent
                        width: 18
                        height: 8
                        color: Qt.alpha(theme.categorical[1], 0.62)
                    }
                    Canvas {
                        visible: modelData.tipo === "caja"
                        anchors.fill: parent
                        onPaint: {
                            var ctx = getContext("2d");
                            ctx.reset();
                            ctx.strokeStyle = theme.ink_faint;
                            ctx.lineWidth = 1;
                            ctx.setLineDash([2, 2]);
                            ctx.strokeRect(1.5, 1.5, width - 3, height - 3);
                        }
                    }
                    Rectangle {
                        visible: modelData.tipo === "texto"
                        anchors.centerIn: parent
                        width: 4
                        height: 4
                        radius: 2
                        color: theme.ink_faint
                    }
                }
                Text {
                    Layout.fillWidth: true
                    text: modelData.texto
                    wrapMode: Text.WordWrap
                    color: theme.ink_dim
                    font.pixelSize: theme.small
                    font.family: theme.ui
                    lineHeight: 1.1
                }
            }
        }
    }
}
