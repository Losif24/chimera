// DbPerfil.qml — cómo son los datos de cada columna: nulos, distintos, extremos,
// media y lo que más se repite. Pulsar un valor repetido filtra la tabla por él.
//
// Se calcula sobre las primeras 200.000 filas (ver `db/estudio.py`): en una tabla
// enorme se avisa de que es una muestra en vez de leerla entera.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "DbCifras.js" as Cifras

Flickable {
    id: perfil

    //: Lo que devuelve `DbBridge.perfil` (null mientras se calcula).
    property var datos: null
    property bool cargando: false
    //: La tabla según el esquema: para marcar la clave.
    property var info: null

    signal filtrar(string condicion)
    signal repetir()
    signal cancelar()

    readonly property int _porFila: Math.max(1, Math.floor((width - 48 + 14) / (300 + 14)))
    readonly property real _ancho: Math.floor((width - 48 - (_porFila - 1) * 14) / _porFila)
    readonly property int _filas: perfil.datos && perfil.datos.filas ? perfil.datos.filas : 0

    contentWidth: width
    contentHeight: cuerpo.implicitHeight + 44
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: ThinScrollBar {}

    function _esClave(nombre) {
        var cols = perfil.info ? perfil.info.columnas : [];
        for (var i = 0; i < cols.length; i++) if (cols[i].nombre === nombre) return cols[i].pk > 0;
        return false;
    }

    //: Una cifra con su barra: «Nulos  9 · 30 %».
    component Medida: ColumnLayout {
        id: medida
        property string etiqueta: ""
        property real valor: 0
        property real total: 0
        property string texto: ""
        spacing: 3
        RowLayout {
            Layout.fillWidth: true
            Text {
                Layout.fillWidth: true
                text: medida.etiqueta
                color: theme.ink_faint
                font.pixelSize: theme.small
                font.family: theme.ui
            }
            Text {
                text: medida.texto
                color: theme.ink_dim
                font.pixelSize: theme.small
                font.family: theme.mono
            }
        }
        DbBarraParte {
            Layout.fillWidth: true
            valor: medida.valor
            total: medida.total
        }
    }
    component Dato: RowLayout {
        id: dato
        property string etiqueta: ""
        property string valor: ""
        visible: valor !== ""
        spacing: 8
        Text {
            Layout.preferredWidth: 58
            text: dato.etiqueta
            color: theme.ink_faint
            font.pixelSize: theme.small
            font.family: theme.ui
        }
        Text {
            Layout.fillWidth: true
            text: dato.valor
            elide: Text.ElideRight
            color: theme.ink
            font.pixelSize: theme.small
            font.family: theme.mono
        }
    }

    ColumnLayout {
        id: cuerpo
        x: 24
        y: 20
        width: perfil.width - 48
        spacing: 16

        RowLayout {
            Layout.fillWidth: true
            spacing: 10
            RotuloSeccion { text: "PERFIL DE LAS COLUMNAS" }
            Text {
                Layout.fillWidth: true
                text: perfil.cargando ? "estudiando las columnas…"
                      : !perfil.datos || perfil.datos.error ? ""
                      : (perfil.datos.columnas.length === 1 ? "1 columna" : perfil.datos.columnas.length + " columnas") + "  ·  "
                        + (perfil.datos.muestra ? "sobre las primeras " + Cifras.numero(perfil.datos.limite) + " filas (la tabla tiene más)"
                           : Cifras.filas(perfil._filas))
                color: theme.ink_faint
                font.pixelSize: theme.small
                font.family: theme.ui
            }
            // Con muchas columnas tarda, y la base no atiende otra cosa mientras: se puede cortar.
            IconButton {
                iconName: perfil.cargando ? "stop" : "refresh"
                text: perfil.cargando ? "Cancelar" : "Volver a calcular"
                quiet: true
                onClicked: perfil.cargando ? perfil.cancelar() : perfil.repetir()
            }
        }

        Text {
            Layout.fillWidth: true
            visible: !!perfil.datos && !!perfil.datos.error
            text: perfil.datos && perfil.datos.error ? perfil.datos.error : ""
            wrapMode: Text.WordWrap
            color: theme.ink
            font.pixelSize: theme.body
            font.family: theme.ui
        }

        Flow {
            Layout.fillWidth: true
            spacing: 14
            Repeater {
                model: perfil.datos && perfil.datos.columnas ? perfil.datos.columnas : []
                delegate: Rectangle {
                    id: tarjeta
                    required property var modelData
                    readonly property int noNulas: perfil._filas - modelData.nulos
                    readonly property bool esClave: perfil._esClave(modelData.nombre)
                    readonly property bool todoNull: perfil._filas > 0 && modelData.nulos === perfil._filas
                    readonly property bool sinRepetidos: noNulas > 1 && modelData.distintos === noNulas && !esClave
                    readonly property bool unValor: noNulas > 1 && modelData.distintos === 1
                    width: perfil._ancho
                    implicitHeight: contenido.implicitHeight + 26
                    radius: theme.radius
                    color: theme.surface
                    border.width: 1
                    border.color: theme.border

                    ColumnLayout {
                        id: contenido
                        x: 14
                        y: 13
                        width: parent.width - 28
                        spacing: 9

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8
                            Text {
                                Layout.fillWidth: true
                                text: tarjeta.modelData.nombre
                                elide: Text.ElideRight
                                color: theme.ink
                                font.pixelSize: theme.body
                                font.family: theme.ui
                                font.weight: Font.DemiBold
                            }
                            Text {
                                Layout.maximumWidth: tarjeta.width * 0.4
                                text: tarjeta.modelData.tipo || "—"
                                elide: Text.ElideRight
                                color: theme.ink_faint
                                font.pixelSize: theme.small
                                font.family: theme.mono
                            }
                        }
                        // Lo que salta a la vista, en una palabra.
                        Flow {
                            Layout.fillWidth: true
                            spacing: 6
                            visible: tarjeta.esClave || tarjeta.todoNull || tarjeta.sinRepetidos || tarjeta.unValor
                            DbPastilla { compacta: true; visible: tarjeta.esClave; texto: "CLAVE"; lleno: true }
                            DbPastilla { compacta: true; visible: tarjeta.todoNull; texto: "TODO NULL"; lleno: true }
                            DbPastilla { compacta: true; visible: tarjeta.sinRepetidos; texto: "SIN REPETIDOS" }
                            DbPastilla { compacta: true; visible: tarjeta.unValor; texto: "UN SOLO VALOR" }
                        }

                        Medida {
                            Layout.fillWidth: true
                            etiqueta: "Nulos"
                            valor: tarjeta.modelData.nulos
                            total: perfil._filas
                            texto: Cifras.numero(tarjeta.modelData.nulos) + "  ·  " + Cifras.porcentaje(tarjeta.modelData.nulos, perfil._filas)
                        }
                        Medida {
                            Layout.fillWidth: true
                            visible: tarjeta.modelData.distintos !== null
                            etiqueta: "Distintos"
                            valor: tarjeta.modelData.distintos || 0
                            total: tarjeta.noNulas
                            texto: tarjeta.modelData.distintos === null ? "" : Cifras.numero(tarjeta.modelData.distintos)
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 2
                            Dato { Layout.fillWidth: true; etiqueta: "Mínimo"; valor: tarjeta.modelData.minimo }
                            Dato { Layout.fillWidth: true; etiqueta: "Máximo"; valor: tarjeta.modelData.maximo }
                            // La media de una clave no dice nada.
                            Dato { Layout.fillWidth: true; etiqueta: "Media"; valor: tarjeta.esClave ? "" : tarjeta.modelData.media }
                        }

                        Text {
                            Layout.fillWidth: true
                            visible: tarjeta.modelData.error !== ""
                            text: tarjeta.modelData.error
                            wrapMode: Text.WordWrap
                            maximumLineCount: 3
                            elide: Text.ElideRight
                            color: theme.ink_dim
                            font.pixelSize: theme.small
                            font.family: theme.ui
                        }

                        // Lo que más se repite: la barra es su parte de las filas; un clic filtra.
                        // Si nada se repite, la lista sería cinco valores con un 1: no se enseña.
                        ColumnLayout {
                            Layout.fillWidth: true
                            visible: tarjeta.modelData.repetidos.length > 0 && tarjeta.modelData.repetidos[0].veces > 1
                            spacing: 2
                            Text {
                                text: "LO QUE MÁS SE REPITE"
                                color: theme.ink_faint
                                font.pixelSize: theme.tiny
                                font.family: theme.ui
                                font.weight: Font.DemiBold
                                font.letterSpacing: 1
                                Layout.bottomMargin: 2
                            }
                            Repeater {
                                model: tarjeta.modelData.repetidos
                                delegate: Rectangle {
                                    id: repetido
                                    required property var modelData
                                    readonly property bool pulsable: modelData.filtro !== ""
                                    Layout.fillWidth: true
                                    implicitHeight: 22
                                    radius: theme.radius_small
                                    color: repetidoRaton.containsMouse && pulsable ? theme.raised : "transparent"
                                    Rectangle {
                                        width: perfil._filas > 0 ? parent.width * repetido.modelData.veces / perfil._filas : 0
                                        height: parent.height
                                        radius: theme.radius_small
                                        color: Qt.alpha(theme.ink, 0.08)
                                    }
                                    RowLayout {
                                        anchors.fill: parent
                                        anchors.leftMargin: 6
                                        anchors.rightMargin: 6
                                        spacing: 8
                                        Text {
                                            Layout.fillWidth: true
                                            text: repetido.modelData.valor
                                            elide: Text.ElideRight
                                            color: repetido.modelData.tipo === "nulo" ? theme.ink_faint : theme.ink
                                            font.italic: repetido.modelData.tipo === "nulo"
                                            font.underline: repetidoRaton.containsMouse && repetido.pulsable
                                            font.pixelSize: theme.small
                                            font.family: theme.mono
                                        }
                                        Text {
                                            text: Cifras.numero(repetido.modelData.veces)
                                            color: theme.ink_dim
                                            font.pixelSize: theme.small
                                            font.family: theme.mono
                                        }
                                    }
                                    MouseArea {
                                        id: repetidoRaton
                                        anchors.fill: parent
                                        hoverEnabled: true
                                        cursorShape: repetido.pulsable ? Qt.PointingHandCursor : Qt.ArrowCursor
                                        onClicked: if (repetido.pulsable) perfil.filtrar(repetido.modelData.filtro)
                                    }
                                    ToolTip.visible: repetidoRaton.containsMouse && repetido.pulsable
                                    ToolTip.delay: 600
                                    ToolTip.text: "Ver estas filas:  WHERE " + repetido.modelData.filtro
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
