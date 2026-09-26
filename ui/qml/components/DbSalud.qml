// DbSalud.qml — lo que conviene arreglar en una base, de más a menos grave, y
// dónde están sus filas. Pulsar un hallazgo abre su tabla donde se ve el problema.
//
// Lo grave va en bloque invertido (como PRODUCCIÓN): se distingue sin color.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Flickable {
    id: salud

    property string ruta: ""
    property string nombreBase: ""
    //: Lo que devuelve `DbBridge.salud` (ver `db/estudio.py`).
    property var datos: null
    property bool cargando: false
    //: Lo que DbApp espera de cualquier pestaña.
    property bool activa: false
    readonly property int pendientes: 0

    signal abrirTabla(string nombre, string vista)

    readonly property var _hallazgos: salud.datos && salud.datos.hallazgos ? salud.datos.hallazgos : []
    function _cuantos(nivel) { return salud._hallazgos.filter(function(h) { return h.nivel === nivel; }).length; }
    function _numero(n) { return Number(n).toLocaleString(Qt.locale("es_CO"), "f", 0); }

    function revisar() {
        if (salud.cargando || !salud.ruta) return;
        salud.cargando = true;
        app.salud(salud.ruta);
    }
    Component.onCompleted: salud.revisar()
    Shortcut { sequence: "F5"; enabled: salud.activa; onActivated: salud.revisar() }

    Connections {
        target: app
        function onSaludLista(ruta, datos) {
            if (ruta !== salud.ruta) return;
            salud.datos = datos;
            salud.cargando = false;
        }
    }

    contentWidth: width
    contentHeight: cuerpo.implicitHeight + 56
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: ThinScrollBar {}

    component Pastilla: Rectangle {
        property string texto: ""
        property bool lleno: false
        implicitWidth: pastillaTexto.implicitWidth + 18
        implicitHeight: 22
        radius: 11
        color: lleno ? theme.accent : "transparent"
        border.width: lleno ? 0 : 1
        border.color: theme.border_strong
        Text {
            id: pastillaTexto
            anchors.centerIn: parent
            text: parent.texto
            color: parent.lleno ? theme.ink_inverse : theme.ink_dim
            font.pixelSize: theme.tiny
            font.family: theme.ui
            font.weight: Font.DemiBold
        }
    }

    ColumnLayout {
        id: cuerpo
        x: 28
        y: 24
        width: Math.min(salud.width - 56, 980)
        spacing: 24

        RowLayout {
            Layout.fillWidth: true
            spacing: 14
            Rectangle {
                Layout.preferredWidth: 40
                Layout.preferredHeight: theme.db_barra || 40
                radius: theme.radius
                color: theme.surface
                border.width: 1
                border.color: theme.border_strong
                Icon { anchors.centerIn: parent; name: "check"; size: 20; tint: theme.ink }
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 3
                Text {
                    text: "Salud de la base"
                    color: theme.ink
                    font.pixelSize: theme.title
                    font.family: theme.ui
                    font.weight: Font.DemiBold
                }
                Text {
                    Layout.fillWidth: true
                    text: salud.cargando ? "Revisando " + salud.nombreBase + "…" : salud.nombreBase
                    elide: Text.ElideMiddle
                    color: theme.ink_faint
                    font.pixelSize: theme.body
                    font.family: theme.ui
                }
            }
            // En un archivo de varios GB la comprobación de integridad tarda: se puede cortar.
            IconButton {
                iconName: salud.cargando ? "stop" : "refresh"
                text: salud.cargando ? "Cancelar" : "Volver a revisar"
                tip: salud.cargando ? "" : "F5"
                onClicked: salud.cargando ? app.cancelar(salud.ruta) : salud.revisar()
            }
        }

        Text {
            Layout.fillWidth: true
            visible: !!salud.datos && !!salud.datos.error
            text: salud.datos && salud.datos.error ? salud.datos.error : ""
            wrapMode: Text.WordWrap
            color: theme.ink
            font.pixelSize: theme.body
            font.family: theme.ui
        }

        // Lo que hay dentro, y cuánto hay que mirar.
        Flow {
            id: resumen
            Layout.fillWidth: true
            visible: !!salud.datos && !!salud.datos.resumen
            spacing: 8
            readonly property var r: salud.datos && salud.datos.resumen ? salud.datos.resumen : ({})
            Pastilla { visible: salud._cuantos("grave") > 0; lleno: true; texto: salud._cuantos("grave") + (salud._cuantos("grave") === 1 ? " GRAVE" : " GRAVES") }
            Pastilla { texto: salud._cuantos("aviso") + (salud._cuantos("aviso") === 1 ? " aviso" : " avisos") }
            Pastilla { texto: salud._cuantos("nota") + (salud._cuantos("nota") === 1 ? " nota" : " notas") }
            Rectangle { width: 1; height: 22; color: theme.border }
            Pastilla { texto: (resumen.r.tablas || 0) + (resumen.r.tablas === 1 ? " tabla" : " tablas") }
            Pastilla { texto: (resumen.r.vistas || 0) + (resumen.r.vistas === 1 ? " vista" : " vistas") }
            Pastilla { texto: (resumen.r.aproximadas ? "≈ " : "") + salud._numero(resumen.r.filas || 0) + (resumen.r.filas === 1 ? " fila" : " filas") }
            Pastilla { texto: (resumen.r.indices || 0) + (resumen.r.indices === 1 ? " índice" : " índices") }
            Pastilla { texto: (resumen.r.foraneas || 0) + (resumen.r.foraneas === 1 ? " clave foránea" : " claves foráneas") }
        }

        // ── qué arreglar ──
        ColumnLayout {
            Layout.fillWidth: true
            visible: !!salud.datos && !salud.datos.error
            spacing: 0
            RotuloSeccion { text: "QUÉ CONVIENE ARREGLAR" }
            Text {
                Layout.fillWidth: true
                Layout.topMargin: 6
                visible: salud._hallazgos.length === 0
                text: "Nada que arreglar: todas las tablas tienen clave, cada clave foránea tiene su índice y no hay filas huérfanas."
                wrapMode: Text.WordWrap
                color: theme.ink_dim
                font.pixelSize: theme.body
                font.family: theme.ui
            }
            Repeater {
                model: salud._hallazgos
                delegate: Rectangle {
                    id: hallazgo
                    required property var modelData
                    required property int index
                    readonly property bool pulsable: modelData.tabla !== ""
                    Layout.fillWidth: true
                    implicitHeight: filaHallazgo.implicitHeight + 16
                    radius: theme.radius_small
                    color: hallazgoRaton.containsMouse && pulsable ? theme.raised
                           : index % 2 ? Qt.alpha(theme.ink, 0.02) : "transparent"
                    MouseArea {
                        id: hallazgoRaton
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: hallazgo.pulsable ? Qt.PointingHandCursor : Qt.ArrowCursor
                        onClicked: if (hallazgo.pulsable) salud.abrirTabla(hallazgo.modelData.tabla, hallazgo.modelData.vista || "estructura")
                    }
                    RowLayout {
                        id: filaHallazgo
                        x: 8
                        y: 8
                        width: parent.width - 16
                        spacing: 14
                        Pastilla {
                            Layout.alignment: Qt.AlignTop
                            Layout.preferredWidth: 64
                            lleno: hallazgo.modelData.nivel === "grave"
                            texto: hallazgo.modelData.nivel.toUpperCase()
                            opacity: hallazgo.modelData.nivel === "nota" ? 0.7 : 1
                        }
                        Text {
                            Layout.alignment: Qt.AlignTop
                            Layout.preferredWidth: 170
                            Layout.topMargin: 3
                            text: hallazgo.modelData.tabla || "la base"
                            elide: Text.ElideMiddle
                            color: hallazgo.pulsable ? theme.ink : theme.ink_faint
                            font.underline: hallazgoRaton.containsMouse && hallazgo.pulsable
                            font.pixelSize: theme.small
                            font.family: theme.mono
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 3
                            Text {
                                Layout.fillWidth: true
                                Layout.topMargin: 3
                                text: hallazgo.modelData.titulo
                                wrapMode: Text.WordWrap
                                color: theme.ink
                                font.pixelSize: theme.body
                                font.family: theme.ui
                                font.weight: hallazgo.modelData.nivel === "grave" ? Font.Bold : Font.DemiBold
                            }
                            Text {
                                Layout.fillWidth: true
                                visible: text !== ""
                                text: hallazgo.modelData.detalle
                                wrapMode: Text.WordWrap
                                color: theme.ink_dim
                                font.pixelSize: theme.small
                                font.family: theme.ui
                            }
                        }
                    }
                }
            }
        }

        // ── dónde están las filas ──
        ColumnLayout {
            id: tamanos
            Layout.fillWidth: true
            visible: !!salud.datos && !!salud.datos.tamanos && salud.datos.tamanos.length > 0
            spacing: 2
            readonly property real maximo: visible ? Math.max(1, salud.datos.tamanos[0].filas) : 1
            RotuloSeccion {
                text: "LAS TABLAS CON MÁS FILAS" + (salud.datos && salud.datos.resumen && salud.datos.resumen.aproximadas
                                                    ? "  ·  según las estadísticas del servidor" : "")
            }
            Repeater {
                model: salud.datos && salud.datos.tamanos ? salud.datos.tamanos : []
                delegate: Item {
                    id: tamano
                    required property var modelData
                    Layout.fillWidth: true
                    implicitHeight: 26
                    MouseArea {
                        id: tamanoRaton
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: salud.abrirTabla(tamano.modelData.tabla, "datos")
                    }
                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 8
                        spacing: 14
                        Text {
                            Layout.preferredWidth: 234
                            text: tamano.modelData.tabla
                            elide: Text.ElideMiddle
                            color: theme.ink
                            font.underline: tamanoRaton.containsMouse
                            font.pixelSize: theme.small
                            font.family: theme.mono
                        }
                        Rectangle {
                            Layout.fillWidth: true
                            implicitHeight: 6
                            radius: 3
                            color: theme.border
                            Rectangle {
                                width: Math.max(tamano.modelData.filas > 0 ? 2 : 0,
                                                parent.width * tamano.modelData.filas / tamanos.maximo)
                                height: parent.height
                                radius: 3
                                color: tamanoRaton.containsMouse ? theme.ink : theme.ink_dim
                            }
                        }
                        Text {
                            Layout.preferredWidth: 110
                            horizontalAlignment: Text.AlignRight
                            text: salud._numero(tamano.modelData.filas)
                            color: theme.ink_dim
                            font.pixelSize: theme.small
                            font.family: theme.mono
                        }
                    }
                }
            }
        }
    }
}
