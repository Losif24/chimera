// DbUsos.qml — dónde se usa una tabla en el código (ver `db/usos.py`).
//
// Busca su nombre en el proyecto de la base con el recorrido del buscador de CODE.
// La primera vez que una base no vive dentro de un proyecto de la biblioteca se
// pregunta dónde está su código, y se recuerda. Cada línea dice si parece SQL, la
// tabla de un modelo (ORM) o una mención; un clic la abre en CODE, en esa línea.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts

Item {
    id: usos

    property string ruta: ""
    property string tabla: ""
    property string nombreBase: ""
    property bool activa: false
    //: {proyecto, carpeta, automatico} o {} (hay que elegir).
    property var donde: ({})
    property bool eligiendo: false
    property var opciones: []
    property var datos: null
    property bool buscando: false
    property int _peticion: -1
    //: "" (todo), "sql", "modelo" o "mencion".
    property string filtro: ""
    readonly property int pendientes: 0

    signal aviso(string texto)

    Component.onCompleted: {
        usos.donde = app.usosDondeBuscar(usos.ruta);
        if (usos.donde.carpeta) usos.buscar();
        else usos.preguntar();
    }

    function buscar() {
        if (!usos.donde.carpeta) { usos.preguntar(); return; }
        usos.eligiendo = false;
        usos.buscando = true;
        usos._peticion = app.buscarUsos(usos.ruta, usos.tabla, usos.donde.carpeta);
    }
    function preguntar() {
        usos.opciones = app.usosOpciones(usos.ruta);
        usos.eligiendo = true;
    }
    function elegir(opcion) {
        usos.donde = app.usosElegir(usos.ruta, opcion.proyecto || "", opcion.proyecto ? "" : opcion.carpeta);
        usos.buscar();
    }
    //: Lo que dice dónde se busca: el proyecto, o la carpeta si no es de la biblioteca.
    readonly property string lugar: usos.donde.proyecto ? usos.donde.proyecto
                                    : usos.donde.carpeta ? app.rutaNativa(usos.donde.carpeta) : ""

    Connections {
        target: app
        function onUsosListos(peticion, datos) {
            if (peticion !== usos._peticion) return;
            usos.buscando = false;
            usos.datos = datos;
        }
    }
    Shortcut { sequence: "F5"; enabled: usos.activa && !usos.eligiendo; onActivated: usos.buscar() }

    readonly property var _nombres: ({ sql: "SQL", modelo: "MODELO", mencion: "" })
    //: Una fila por archivo y una por línea, con el filtro puesto (el ListView no anida).
    readonly property var filas: {
        var d = usos.datos, salida = [];
        if (!d || !d.archivos) return salida;
        for (var i = 0; i < d.archivos.length; i++) {
            var a = d.archivos[i];
            var lineas = a.lineas.filter(function(l) { return !usos.filtro || l.clase === usos.filtro; });
            if (!lineas.length) continue;
            salida.push({ tipo: "archivo", rel: a.rel, cuantas: lineas.length });
            for (var j = 0; j < lineas.length; j++)
                salida.push({ tipo: "linea", ruta: a.ruta, linea: lineas[j].linea, texto: lineas[j].texto,
                              spans: lineas[j].spans, clase: lineas[j].clase });
        }
        return salida;
    }
    function _escapar(t) { return t.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); }
    //: El texto de la línea con lo que casó en tinta plena (el resto, apagado).
    function _resaltar(texto, spans) {
        var salida = "", desde = 0;
        for (var i = 0; i < spans.length; i++) {
            salida += usos._escapar(texto.substring(desde, spans[i][0]));
            salida += "<b><font color=\"" + theme.ink + "\">" + usos._escapar(texto.substring(spans[i][0], spans[i][1])) + "</font></b>";
            desde = spans[i][1];
        }
        return salida + usos._escapar(texto.substring(desde));
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // ── la barra ──
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: theme.db_barra || 40
            color: theme.background
            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 14
                anchors.rightMargin: 8
                spacing: 8
                Text {
                    text: usos.tabla
                    color: theme.ink
                    font.pixelSize: theme.body
                    font.family: theme.mono
                    font.weight: Font.DemiBold
                }
                Text {
                    text: usos.lugar ? "en el código de" : "en el código"
                    color: theme.ink_faint
                    font.pixelSize: theme.small
                    font.family: theme.ui
                }
                IconButton {
                    visible: usos.lugar !== ""
                    quiet: true
                    iconName: "folder"
                    iconSize: 13
                    text: usos.lugar
                    tip: usos.donde.automatico ? "La base vive dentro de este proyecto. Clic: buscar en otro"
                                               : "Clic: buscar en otro proyecto o carpeta"
                    onClicked: usos.preguntar()
                }
                Item { Layout.fillWidth: true }
                // Todo | SQL | Modelos | Menciones: el elegido invertido.
                Row {
                    visible: !usos.eligiendo && !!usos.datos && usos.datos.total > 0 && usos.width > 640
                    spacing: 2
                    Repeater {
                        model: [{ v: "", t: "Todo" }, { v: "sql", t: "SQL" }, { v: "modelo", t: "Modelos" },
                                { v: "mencion", t: "Menciones" }]
                        delegate: Rectangle {
                            required property var modelData
                            readonly property bool elegido: usos.filtro === modelData.v
                            readonly property int cuantas: !usos.datos ? 0 : modelData.v ? usos.datos.resumen[modelData.v]
                                                                                         : usos.datos.total
                            width: filtroTexto.implicitWidth + 18
                            height: 24
                            radius: theme.radius_small
                            color: elegido ? theme.accent : filtroRaton.containsMouse ? theme.raised : "transparent"
                            opacity: cuantas > 0 || elegido ? 1 : 0.4
                            Text {
                                id: filtroTexto
                                anchors.centerIn: parent
                                text: modelData.t + "  " + parent.cuantas
                                color: parent.elegido ? theme.ink_inverse : theme.ink_dim
                                font.pixelSize: theme.small
                                font.family: theme.ui
                                font.weight: Font.DemiBold
                            }
                            MouseArea {
                                id: filtroRaton
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                enabled: parent.cuantas > 0
                                onClicked: usos.filtro = modelData.v
                            }
                        }
                    }
                }
                IconButton {
                    quiet: true
                    iconName: "refresh"
                    iconSize: 14
                    tip: "Buscar otra vez  (F5)"
                    enabled: !usos.buscando && !usos.eligiendo && usos.donde.carpeta !== undefined
                    onClicked: usos.buscar()
                }
            }
        }

        // ── lo de en medio ──
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            // Dónde buscar: la primera vez (o al pulsar el proyecto de arriba).
            ColumnLayout {
                visible: usos.eligiendo
                width: Math.min(parent.width - 48, 520)
                x: Math.round((parent.width - width) / 2)
                y: 40
                spacing: 14
                Text {
                    Layout.fillWidth: true
                    text: "¿Dónde está el código que usa «" + usos.nombreBase + "»?"
                    wrapMode: Text.WordWrap
                    color: theme.ink
                    font.pixelSize: theme.body + 2
                    font.family: theme.ui
                    font.weight: Font.DemiBold
                }
                Text {
                    Layout.fillWidth: true
                    text: "Se busca el nombre de la tabla en sus archivos, sin dependencias ni compilados. "
                          + "Lo que elijas se recuerda para esta base."
                    wrapMode: Text.WordWrap
                    color: theme.ink_dim
                    font.pixelSize: theme.small
                    font.family: theme.ui
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2
                    Repeater {
                        model: usos.opciones
                        delegate: Rectangle {
                            required property var modelData
                            Layout.fillWidth: true
                            implicitHeight: 42
                            radius: theme.radius_small
                            color: opcionRaton.containsMouse ? theme.raised : "transparent"
                            border.width: 1
                            border.color: theme.border
                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: 12
                                anchors.rightMargin: 12
                                spacing: 10
                                Icon { name: "folder"; size: 14; tint: theme.ink_dim }
                                Text {
                                    text: modelData.nombre
                                    color: theme.ink
                                    font.pixelSize: theme.body
                                    font.family: theme.ui
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: app.rutaNativa(modelData.carpeta)
                                    elide: Text.ElideMiddle
                                    horizontalAlignment: Text.AlignRight
                                    color: theme.ink_faint
                                    font.pixelSize: theme.small
                                    font.family: theme.ui
                                }
                            }
                            MouseArea {
                                id: opcionRaton
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: usos.elegir(modelData)
                            }
                        }
                    }
                    Text {
                        visible: usos.opciones.length === 0
                        text: "No hay proyectos en la biblioteca: elige la carpeta del código."
                        color: theme.ink_dim
                        font.pixelSize: theme.small
                        font.family: theme.ui
                    }
                }
                RowLayout {
                    spacing: 8
                    IconButton { iconName: "folder"; text: "Otra carpeta…"; onClicked: carpetaDialogo.open() }
                    IconButton {
                        visible: usos.donde.carpeta !== undefined
                        quiet: true
                        text: "Cancelar"
                        onClicked: usos.eligiendo = false
                    }
                }
            }

            Text {
                visible: !usos.eligiendo && (usos.buscando || (!!usos.datos && (!!usos.datos.error || usos.datos.total === 0)))
                anchors.centerIn: parent
                width: Math.min(parent.width - 60, 560)
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.WordWrap
                text: usos.buscando ? "Buscando «" + usos.tabla + "» en " + usos.lugar + "…"
                      : !usos.datos ? "" : usos.datos.error ? usos.datos.error
                      : "«" + usos.tabla + "» no aparece en el código de " + usos.lugar + "."
                color: theme.ink_dim
                font.pixelSize: theme.body
                font.family: theme.ui
            }

            ListView {
                id: lista
                anchors.fill: parent
                visible: !usos.eligiendo && !usos.buscando && !!usos.datos && usos.datos.total > 0
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                model: usos.filas
                ScrollBar.vertical: ThinScrollBar {}
                header: Item { width: lista.width; height: 8 }
                footer: Text {
                    width: lista.width
                    height: visible ? 36 : 8
                    visible: !!usos.datos && usos.datos.truncado
                    leftPadding: 16
                    verticalAlignment: Text.AlignVCenter
                    text: "Se ven las primeras " + (usos.datos ? usos.datos.total : 0) + " líneas: hay más."
                    color: theme.ink_faint
                    font.pixelSize: theme.small
                    font.family: theme.ui
                }
                delegate: Item {
                    id: fila
                    required property var modelData
                    width: lista.width
                    height: modelData.tipo === "archivo" ? 32 : 24

                    // Un archivo: su ruta y cuántas líneas.
                    RowLayout {
                        visible: fila.modelData.tipo === "archivo"
                        anchors.fill: parent
                        anchors.leftMargin: 14
                        anchors.rightMargin: 14
                        spacing: 8
                        Icon { name: "file"; size: 12; tint: theme.ink_dim }
                        Text {
                            Layout.fillWidth: true
                            text: fila.modelData.rel || ""
                            elide: Text.ElideMiddle
                            color: theme.ink
                            font.pixelSize: theme.small
                            font.family: theme.ui
                            font.weight: Font.DemiBold
                        }
                        Text {
                            text: fila.modelData.cuantas === 1 ? "1 línea" : fila.modelData.cuantas + " líneas"
                            color: theme.ink_faint
                            font.pixelSize: theme.tiny
                            font.family: theme.ui
                        }
                    }

                    // Una línea: su número, qué parece y el texto; clic = abrirla en CODE.
                    Rectangle {
                        visible: fila.modelData.tipo === "linea"
                        anchors.fill: parent
                        color: lineaRaton.containsMouse ? theme.raised : "transparent"
                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 30
                            anchors.rightMargin: 14
                            spacing: 10
                            Text {
                                Layout.preferredWidth: 44
                                horizontalAlignment: Text.AlignRight
                                text: fila.modelData.linea || ""
                                color: theme.ink_faint
                                font.pixelSize: theme.small
                                font.family: theme.mono
                            }
                            Item {
                                Layout.preferredWidth: 52
                                Layout.fillHeight: true
                                Rectangle {
                                    visible: !!usos._nombres[fila.modelData.clase]
                                    anchors.verticalCenter: parent.verticalCenter
                                    width: claseTexto.implicitWidth + 10
                                    height: 16
                                    radius: 3
                                    color: fila.modelData.clase === "sql" ? theme.accent : "transparent"
                                    border.width: fila.modelData.clase === "sql" ? 0 : 1
                                    border.color: theme.border_strong
                                    Text {
                                        id: claseTexto
                                        anchors.centerIn: parent
                                        text: usos._nombres[fila.modelData.clase] || ""
                                        color: fila.modelData.clase === "sql" ? theme.ink_inverse : theme.ink_dim
                                        font.pixelSize: 9
                                        font.family: theme.ui
                                        font.weight: Font.Bold
                                    }
                                }
                            }
                            Text {
                                Layout.fillWidth: true
                                text: fila.modelData.tipo === "linea" ? usos._resaltar(fila.modelData.texto, fila.modelData.spans) : ""
                                textFormat: Text.StyledText
                                elide: Text.ElideRight
                                color: theme.ink_dim
                                font.pixelSize: theme.small
                                font.family: theme.mono
                            }
                        }
                        MouseArea {
                            id: lineaRaton
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                app.abrirEnCode(fila.modelData.ruta, fila.modelData.linea);
                                usos.aviso("Abriendo en CODE: " + fila.modelData.ruta.replace(/^.*[\\\/]/, "")
                                           + ", línea " + fila.modelData.linea);
                            }
                        }
                    }
                }
            }
        }
    }

    FolderDialog {
        id: carpetaDialogo
        title: "La carpeta del código de «" + usos.nombreBase + "»"
        onAccepted: usos.elegir({ proyecto: "", carpeta: app.localPath(selectedFolder.toString()) })
    }
}
