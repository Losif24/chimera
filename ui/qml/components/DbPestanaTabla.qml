// DbPestanaTabla.qml — una tabla o vista abierta: sus datos (editables si tiene
// clave), su estructura, el perfil de sus columnas o una gráfica.
//
// Lo editado espera en la franja de abajo: «Revisar y guardar» enseña el SQL
// exacto que se va a ejecutar, con una copia de seguridad antes la primera vez,
// y lo ejecuta todo junto; si una sentencia falla no se guarda nada.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts

Item {
    id: pestana

    property string ruta: ""
    property string tabla: ""
    //: La tabla tal como la da el esquema (se renueva al recargarlo).
    property var info: null
    //: La base entera (`Esquema.a_dict()`): la estructura enseña quién referencia la tabla.
    property var esquema: null
    property var colores: ({})
    //: "datos", "estructura", "perfil" o "grafica".
    property string vista: "datos"
    //: Si es la pestaña que se ve: sólo ésa atiende a sus atajos.
    property bool activa: false
    //: Ofrecer la copia de seguridad antes de guardar (ver `DbApp.copiaHecha`).
    property bool proponerCopia: true
    property var modelo: null
    //: MySQL no da el CREATE de todas las tablas al leer el esquema: se pide al abrir la estructura.
    property string definicion: ""
    //: El perfil de las columnas: se calcula al abrir esa vista la primera vez (lee la tabla).
    property var perfil: null
    property bool perfilCargando: false
    onVistaChanged: { pestana._pedirDefinicion(); pestana._pedirPerfil(false); pestana._iniciarGrafica(); }
    function _iniciarGrafica() {
        if (pestana.vista !== "grafica" || !pestana.ruta || !pestana.tabla) return;
        if (graficaVista.iniciada) graficaVista.alVolver();
        else graficaVista.iniciar();
    }
    function _pedirDefinicion() {
        if (pestana.vista === "estructura" && pestana.info && !pestana.info.sql && !pestana.definicion)
            app.definicion(pestana.ruta, pestana.tabla);
    }
    function _pedirPerfil(otraVez) {
        // Al crearse, `vista` puede llegar antes que `ruta` y `tabla`: se espera a tenerlas.
        if (!pestana.ruta || !pestana.tabla) return;
        if (pestana.vista !== "perfil" || pestana.perfilCargando || (pestana.perfil && !otraVez)) return;
        pestana.perfilCargando = true;
        app.perfil(pestana.ruta, pestana.tabla);
    }
    //: Desde el perfil: la tabla, filtrada por un valor (con «WHERE», como si se escribiera).
    function filtrarPor(condicion) {
        pestana.vista = "datos";
        pestana.ponerFiltro("", condicion);
    }
    //: El filtro de la tabla, como si se hubiera escrito (la gráfica lo pone y lo quita).
    //: Con cambios sin guardar no se aplica (el modelo lo avisa) y el buscador no cambia.
    function ponerFiltro(texto, donde) {
        if (!pestana.modelo || !pestana.modelo.filtrar(donde !== "" ? "" : texto, donde)) return false;
        pestana._mostrarFiltro();
        return true;
    }
    //: El buscador dice el filtro que tiene de verdad la tabla.
    function _mostrarFiltro() {
        if (!pestana.modelo) return;
        buscador.donde = pestana.modelo.filtroDonde !== "";
        buscador.text = buscador.donde ? pestana.modelo.filtroDonde : pestana.modelo.filtroTexto;
    }
    readonly property alias rejilla: rejilla
    readonly property alias grafica: graficaVista

    readonly property int pendientes: pestana.modelo ? pestana.modelo.pendientes : 0
    readonly property string resumen: {
        var m = pestana.modelo;
        if (!m) return "";
        if (m.total < 0) return m.cargadas + (m.hayMas ? "+" : "") + " filas";
        return (m.total === 1 ? "1 fila" : Number(m.total).toLocaleString(Qt.locale("es_CO"), "f", 0) + " filas")
               + (m.cargadas < m.total ? " · " + Number(m.cargadas).toLocaleString(Qt.locale("es_CO"), "f", 0) + " leídas" : "");
    }

    signal aviso(string texto)
    signal abrirTabla(string nombre)
    signal copiaHecha()
    //: Dónde se usa esta tabla en el código (ver `DbUsos`).
    signal usos()

    Component.onCompleted: {
        pestana.modelo = app.modeloTabla(pestana.ruta, pestana.tabla);
        pestana._pedirDefinicion();
        pestana._pedirPerfil(false);
        pestana._iniciarGrafica();
    }
    Component.onDestruction: if (pestana.modelo) app.soltarModelo(pestana.modelo)

    //: En el perfil, recalcularlo; en la gráfica, redibujarla; en el resto, volver a leer las filas.
    function recargar() {
        if (pestana.vista === "perfil") pestana._pedirPerfil(true);
        // Con cambios sin guardar, el modelo avisa y no relee: la gráfica tampoco se rehace.
        else if (pestana.vista === "grafica" && pestana.pendientes > 0) pestana.modelo.recargar();
        else if (pestana.vista === "grafica") { graficaVista.dibujar(true); if (pestana.modelo) pestana.modelo.recargar(); }
        else if (pestana.modelo) pestana.modelo.recargar();
    }
    function revisar() {
        if (!pestana.modelo || pestana.pendientes === 0) return;
        revisarVentana.sentencias = pestana.modelo.revisar();
        revisarVentana.error = "";
        revisarVentana.fallo = -1;
        copiaCasilla.checked = pestana.proponerCopia;
        revisarVentana.open();
    }
    function nuevaFila() {
        if (!pestana.modelo || !pestana.modelo.editable) return;
        pestana.vista = "datos";
        var fila = pestana.modelo.nuevaFila();
        if (fila >= 0) rejilla.irAFila(fila);
    }

    Connections {
        target: app
        function onDefinicionLista(ruta, tabla, sql) {
            if (ruta === pestana.ruta && tabla === pestana.tabla) pestana.definicion = sql;
        }
        function onPerfilListo(ruta, tabla, datos) {
            if (ruta !== pestana.ruta || tabla !== pestana.tabla) return;
            pestana.perfil = datos;
            pestana.perfilCargando = false;
        }
    }

    Connections {
        target: pestana.modelo
        function onAviso(texto) { pestana.aviso(texto); }
        function onGuardado(ok, texto, indice) {
            if (ok) {
                revisarVentana.close();
                if (copiaCasilla.checked) pestana.copiaHecha();
                pestana.aviso(texto);
                // Lo guardado cambia lo que se dibuja: la gráfica se rehace con la barra elegida.
                if (graficaVista.iniciada) graficaVista.dibujar(true);
            } else {
                revisarVentana.error = texto;
                revisarVentana.fallo = indice;
            }
        }
    }

    Shortcut { sequence: "Ctrl+S"; enabled: pestana.activa && pestana.pendientes > 0; onActivated: pestana.revisar() }
    Shortcut { sequence: "F5"; enabled: pestana.activa; onActivated: pestana.recargar() }
    Shortcut { sequence: "Ctrl+F"; enabled: pestana.activa && pestana.vista === "datos"; onActivated: buscador.forceActiveFocus() }
    Shortcut { sequence: "Ctrl+Shift+N"; enabled: pestana.activa; onActivated: pestana.nuevaFila() }

    //: Un botón de la barra: icono y texto corto, o sólo icono.
    component BotonBarra: IconButton {
        quiet: true
        iconSize: 14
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
                anchors.leftMargin: 10
                anchors.rightMargin: 8
                spacing: 6

                // Datos | Estructura | Perfil | Gráfica: carril segmentado, la elegida en bloque invertido.
                Rectangle {
                    implicitWidth: vistas.implicitWidth + 4
                    implicitHeight: vistas.implicitHeight + 4
                    radius: theme.radius_small + 2
                    color: theme.raised
                    border.width: 1
                    border.color: theme.border
                    Row {
                        id: vistas
                        anchors.centerIn: parent
                        spacing: 2
                        Repeater {
                            model: [{ id: "datos", t: "Datos" }, { id: "estructura", t: "Estructura" }, { id: "perfil", t: "Perfil" },
                                    { id: "grafica", t: "Gráfica" }]
                            delegate: Rectangle {
                                required property var modelData
                                readonly property bool elegida: pestana.vista === modelData.id
                                width: vistaTexto.implicitWidth + 22
                                height: theme.db_vista || 26
                                radius: theme.radius_small
                                color: elegida ? theme.accent
                                     : vistaRaton.containsMouse ? Qt.rgba(theme.ink.r, theme.ink.g, theme.ink.b, 0.07) : "transparent"
                                Behavior on color { ColorAnimation { duration: theme.fast } }
                                Text {
                                    id: vistaTexto
                                    anchors.centerIn: parent
                                    text: modelData.t
                                    color: parent.elegida ? theme.ink_inverse : theme.ink_dim
                                    font.pixelSize: theme.small
                                    font.family: theme.ui
                                    font.weight: Font.DemiBold
                                }
                                MouseArea {
                                    id: vistaRaton
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: pestana.vista = modelData.id
                                }
                            }
                        }
                    }
                }

                Rectangle { Layout.preferredWidth: 1; Layout.preferredHeight: 20; color: theme.border; Layout.leftMargin: 4; Layout.rightMargin: 4 }

                // El filtro: un texto en cualquier columna o, con «WHERE», una condición.
                IconButton {
                    visible: pestana.vista === "datos"
                    text: "WHERE"
                    active: buscador.donde
                    quiet: true
                    tip: buscador.donde ? "Volver a buscar texto en todas las columnas"
                                        : "Filtrar con una condición SQL (lo que va detrás de WHERE)"
                    onClicked: { buscador.donde = !buscador.donde; buscador.text = ""; buscador.aplicar(); }
                }
                FilterField {
                    id: buscador
                    property bool donde: false
                    visible: pestana.vista === "datos"
                    // Crece con la ventana hasta 320 y encoge hasta 110: la barra cabe en cualquier ancho.
                    Layout.fillWidth: true
                    Layout.maximumWidth: 320
                    Layout.minimumWidth: 110
                    compact: true
                    escLimpia: true
                    placeholder: donde ? "precio > 10 AND activo = 1" : "buscar en la tabla…"
                    shortcutHint: "Ctrl+F"
                    function aplicar() {
                        if (!pestana.modelo) return;
                        var ok = donde ? pestana.modelo.filtrar("", buscador.text) : pestana.modelo.filtrar(buscador.text, "");
                        // Rechazado (cambios sin guardar, ya avisado): que no parezca filtrada.
                        if (!ok) pestana._mostrarFiltro();
                    }
                    onAccepted: aplicar()
                    onTextChanged: if (!donde) filtroTimer.restart()
                    Timer { id: filtroTimer; interval: 350; onTriggered: buscador.aplicar() }
                }

                Item { Layout.fillWidth: true }

                Text {
                    visible: pestana.vista === "datos" && pestana.width > 760
                    text: pestana.modelo && pestana.modelo.cargando ? "leyendo…" : pestana.resumen
                    color: theme.ink_faint
                    font.pixelSize: theme.small
                    font.family: theme.ui
                }
                Rectangle {
                    visible: !!pestana.modelo && !pestana.modelo.editable
                    Layout.leftMargin: 6
                    implicitWidth: soloLectura.implicitWidth + 16
                    implicitHeight: 20
                    radius: 10
                    color: "transparent"
                    border.width: 1
                    border.color: theme.border_strong
                    Text {
                        id: soloLectura
                        anchors.centerIn: parent
                        text: pestana.width < 900 ? "SÓLO LECTURA"
                              : pestana.info && pestana.info.solo_lectura ? "PRODUCCIÓN · SÓLO LECTURA"
                              : pestana.info && pestana.info.tipo === "vista" ? "VISTA · SÓLO LECTURA" : "SIN CLAVE · SÓLO LECTURA"
                        color: theme.ink_dim
                        font.pixelSize: theme.tiny
                        font.family: theme.ui
                        font.weight: Font.DemiBold
                    }
                }
                BotonBarra { iconName: "search"; tip: "Dónde se usa en el código"; onClicked: pestana.usos() }
                BotonBarra { iconName: "refresh"; tip: "Recargar  (F5)"; onClicked: pestana.recargar() }
                BotonBarra {
                    visible: !!pestana.modelo && pestana.modelo.editable
                    iconName: "plus"
                    tip: "Fila nueva  (Ctrl+Mayús+N)"
                    onClicked: pestana.nuevaFila()
                }
                BotonBarra {
                    visible: !!pestana.modelo && pestana.modelo.editable && pestana.vista === "datos"
                    iconName: "trash"
                    tip: "Borrar las filas elegidas  (Supr): se borran al guardar"
                    onClicked: rejilla.borrarElegidas()
                }
                BotonBarra {
                    id: exportarBoton
                    iconName: "share"
                    tip: "Exportar la tabla (con su filtro y orden)"
                    onClicked: exportarMenu.popup(exportarBoton, 0, exportarBoton.height + 2)
                }
            }
        }

        // ── lo de en medio ──
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            DbRejilla {
                id: rejilla
                anchors.fill: parent
                visible: pestana.vista === "datos"
                modelo: pestana.modelo
            }
            DbEstructura {
                anchors.fill: parent
                visible: pestana.vista === "estructura"
                info: pestana.info
                esquema: pestana.esquema
                colores: pestana.colores
                definicion: pestana.definicion || (pestana.info ? pestana.info.sql : "")
                onAbrirTabla: function(nombre) { pestana.abrirTabla(nombre); }
            }
            DbPerfil {
                id: perfilVista
                anchors.fill: parent
                visible: pestana.vista === "perfil"
                datos: pestana.perfil
                cargando: pestana.perfilCargando
                info: pestana.info
                onFiltrar: function(condicion) { pestana.filtrarPor(condicion); }
                onRepetir: pestana._pedirPerfil(true)
                onCancelar: app.cancelar(pestana.ruta)
            }
            DbGrafica {
                id: graficaVista
                anchors.fill: parent
                visible: pestana.vista === "grafica"
                ruta: pestana.ruta
                tabla: pestana.tabla
                modelo: pestana.modelo
                colores: pestana.colores
                activa: pestana.activa && pestana.vista === "grafica"
                onFiltrar: function(condicion) { pestana.ponerFiltro("", condicion); }
                onRestaurarFiltro: function(texto, donde) { pestana.ponerFiltro(texto, donde); }
                onVerEnDatos: pestana.vista = "datos"
                onAviso: function(texto) { pestana.aviso(texto); }
            }
        }

        // ── lo que falta por guardar ──
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: pestana.pendientes > 0 ? 44 : 0
            visible: pestana.pendientes > 0
            color: theme.surface
            Rectangle { anchors.top: parent.top; width: parent.width; height: 1; color: theme.border_strong }
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 14
                anchors.rightMargin: 10
                spacing: 8
                Rectangle { width: 8; height: 8; radius: 4; color: theme.accent }
                Text {
                    Layout.fillWidth: true
                    text: pestana.pendientes === 1 ? "1 cambio sin guardar: todavía no está en la base."
                                                   : pestana.pendientes + " cambios sin guardar: todavía no están en la base."
                    color: theme.ink
                    font.pixelSize: theme.small
                    font.family: theme.ui
                }
                IconButton { text: "Descartar"; onClicked: pestana.modelo.descartar() }
                IconButton {
                    accent: true
                    iconName: "check"
                    text: "Revisar y guardar  (Ctrl+S)"
                    enabled: !pestana.modelo.guardando
                    onClicked: pestana.revisar()
                }
            }
        }
    }

    ThemedMenu {
        id: exportarMenu
        menuWidth: 230
        itemHeight: 26
        Repeater {
            model: [{ f: "csv", t: "CSV (Excel, hojas de cálculo)" }, { f: "json", t: "JSON" },
                    { f: "insert", t: "SQL (sentencias INSERT)" }, { f: "markdown", t: "Markdown (tabla)" }]
            delegate: ThemedMenuItem {
                required property var modelData
                text: modelData.t
                onTriggered: {
                    // Junto a la base, con el nombre de la tabla: lo normal es dejarlo ahí.
                    var carpeta = "file:///" + pestana.ruta.replace(/\\/g, "/").replace(/\/[^\/]*$/, "");
                    var extension = ({ csv: ".csv", json: ".json", insert: ".sql", markdown: ".md" })[modelData.f];
                    guardarComo.formato = modelData.f;
                    guardarComo.currentFolder = carpeta;
                    guardarComo.selectedFile = carpeta + "/" + pestana.tabla + extension;
                    guardarComo.open();
                }
            }
        }
    }

    FileDialog {
        id: guardarComo
        property string formato: "csv"
        title: "Exportar «" + pestana.tabla + "»"
        fileMode: FileDialog.SaveFile
        onAccepted: pestana.modelo.exportar(formato, app.localPath(selectedFile.toString()))
    }

    // ── revisar antes de guardar ──
    Ventanita {
        id: revisarVentana
        property var sentencias: []
        property string error: ""
        property int fallo: -1
        title: "Guardar en «" + pestana.tabla + "»"
        width: Math.min(720, pestana.width - 80)

        Text {
            Layout.fillWidth: true
            text: revisarVentana.sentencias.length === 1 ? "Se va a ejecutar esta sentencia, en una transacción:"
                  : "Se van a ejecutar estas " + revisarVentana.sentencias.length
                    + " sentencias, en UNA transacción: si una falla, no se guarda ninguna."
            wrapMode: Text.WordWrap
            color: theme.ink_dim
            font.pixelSize: theme.small
            font.family: theme.ui
        }
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(sqlLista.contentHeight + 16, 260)
            radius: theme.radius
            color: theme.background
            border.width: 1
            border.color: theme.border
            ListView {
                id: sqlLista
                anchors.fill: parent
                anchors.margins: 8
                clip: true
                model: revisarVentana.sentencias
                spacing: 4
                ScrollBar.vertical: ThinScrollBar {}
                delegate: Text {
                    required property string modelData
                    required property int index
                    width: ListView.view.width
                    text: modelData
                    wrapMode: Text.WrapAnywhere
                    color: index === revisarVentana.fallo ? theme.ink : theme.ink_dim
                    font.family: theme.mono
                    font.pixelSize: theme.small
                    font.underline: index === revisarVentana.fallo
                }
            }
        }
        Text {
            Layout.fillWidth: true
            visible: revisarVentana.error !== ""
            text: "No se ha guardado nada. " + revisarVentana.error
            wrapMode: Text.WordWrap
            color: theme.ink
            font.pixelSize: theme.small
            font.family: theme.ui
            font.weight: Font.DemiBold
        }
        Casilla {
            id: copiaCasilla
            checked: true
            text: "Hacer antes una copia de seguridad de la base"
        }
        botones: [
            Item { Layout.fillWidth: true },
            IconButton { text: "Cancelar"; onClicked: revisarVentana.close() },
            IconButton {
                accent: true
                iconName: "check"
                enabled: !pestana.modelo || !pestana.modelo.guardando
                text: pestana.modelo && pestana.modelo.guardando ? "Guardando…"
                      : revisarVentana.sentencias.length === 1 ? "Guardar 1 cambio" : "Guardar " + revisarVentana.sentencias.length + " cambios"
                onClicked: pestana.modelo.aplicar(copiaCasilla.checked)
            }
        ]
    }
}
