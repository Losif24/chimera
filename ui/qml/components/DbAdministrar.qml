// DbAdministrar.qml — administrar una base: sus copias (hacer, probar, restaurar y
// programar), la bitácora de cambios, usuarios y permisos, el monitor del servidor y
// comparar su estructura con otra. Lo que escribe en el servidor enseña antes su SQL.
//
// Sin color: lo grave y lo elegido van en bloque invertido (como PRODUCCIÓN).
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Dialogs
import "DbCifras.js" as Cifras

Item {
    id: admin

    property string ruta: ""
    property string nombreBase: ""
    //: La ficha de la base en `DbApp.bases` (servidor, produccion, motor, base…).
    property var base: null
    //: Todas las abiertas, para elegir con cuál comparar.
    property var bases: []
    property string vistaInicial: ""
    //: Lo que DbApp espera de cualquier pestaña.
    property bool activa: false
    readonly property int pendientes: 0

    signal aviso(string texto)
    //: Abrir un guion en una consulta nueva de esa base (no se ejecuta solo).
    signal abrirGuion(string ruta, string texto)

    readonly property bool servidor: !!admin.base && !!admin.base.servidor
    readonly property bool produccion: !!admin.base && !!admin.base.produccion
    readonly property string motor: admin.base && admin.base.motor ? admin.base.motor : "sqlite"
    readonly property var secciones: admin.servidor
        ? [{ id: "copias", t: "Copias" }, { id: "bitacora", t: "Bitácora" }, { id: "usuarios", t: "Usuarios y permisos" },
           { id: "monitor", t: "Monitor" }, { id: "comparar", t: "Comparar estructura" }]
        : [{ id: "copias", t: "Copias" }, { id: "bitacora", t: "Bitácora" }, { id: "comparar", t: "Comparar estructura" }]
    property string seccion: "copias"

    function _misma(r) { return r.toLowerCase() === admin.ruta.toLowerCase(); }
    function ir(que) {
        if (!admin.servidor && (que === "usuarios" || que === "monitor")) que = "copias";
        admin.seccion = que;
        if (que === "copias") admin.recargarCopias();
        else if (que === "bitacora") admin.buscarBitacora();
        else if (que === "usuarios" && !admin._usuarios) admin.cargarUsuarios();
        else if (que === "monitor") admin.refrescarMonitor();
    }
    function refrescar() {
        if (admin.seccion === "usuarios") admin.cargarUsuarios();
        else if (admin.seccion === "comparar") admin.compararYa();
        else admin.ir(admin.seccion);
    }
    Component.onCompleted: admin.ir(admin.vistaInicial || "copias")
    Shortcut { sequence: "F5"; enabled: admin.activa; onActivated: admin.refrescar() }

    function segundos(s) {
        if (s < 60) return s + " s";
        if (s < 3600) return Math.floor(s / 60) + " min " + (s % 60) + " s";
        return Math.floor(s / 3600) + " h " + Math.floor((s % 3600) / 60) + " min";
    }
    function ms(v) { return v < 1000 ? v.toFixed(v < 10 ? 1 : 0) + " ms" : (v / 1000).toFixed(1) + " s"; }

    // ── lo que llega del puente ─────────────────────────────────────────────
    Connections {
        target: empresa
        function onListo(ruta, que, datos) {
            if (!admin._misma(ruta)) return;
            if (que === "copia") {
                admin.ocupada = ""; admin.progreso = null;
                admin.mensajeCopias = datos.error ? "No se pudo hacer la copia: " + datos.error
                    : (datos.programada ? "Copia programada hecha: " : "Copia hecha: ") + datos.tablas
                      + (datos.tablas === 1 ? " tabla, " : " tablas, ") + Cifras.filas(datos.filas) + ", " + datos.tamano
                      + (datos.prueba && datos.prueba.mensaje ? ". Prueba: " + datos.prueba.mensaje : ".");
                admin.copiasMal = !!datos.error || (!!datos.prueba && datos.prueba.ok === false);
                admin.recargarCopias();
            } else if (que === "prueba") {
                admin.ocupada = ""; admin.progreso = null;
                admin.mensajeCopias = datos.error ? "No se pudo probar: " + datos.error
                    : (datos.ok ? "La copia se restaura bien: " : "La copia NO cuadra: ") + datos.mensaje;
                admin.copiasMal = !!datos.error || !datos.ok;
                admin.recargarCopias();
            } else if (que === "vista") {
                if (datos.error) { admin.mensajeCopias = datos.error; admin.copiasMal = true; admin.vista = null; }
                else admin.vista = datos;
            } else if (que === "restaurada") {
                admin.ocupada = ""; admin.progreso = null; admin.vista = null;
                admin.mensajeCopias = datos.error ? "No se pudo restaurar: " + datos.error
                    : "Restaurada. Lo que había antes quedó en otra copia (" + datos.previa.replace(/^.*[\\\/]/, "") + ").";
                admin.copiasMal = !!datos.error;
                admin.recargarCopias();
                admin.aviso(datos.error ? "No se pudo restaurar" : "Base restaurada");
            } else if (que === "usuarios") {
                admin._cargandoUsuarios = false;
                admin._usuarios = datos;
                if (admin.elegido) admin.cargarPermisos(admin.elegido);
            } else if (que === "permisos") {
                if (admin.elegido && datos.nombre === admin.elegido.nombre && datos.host === admin.elegido.host)
                    admin._permisos = datos;
                else if (datos.error) admin._permisos = datos;
            } else if (que === "hecho") {
                var bien = !datos.error;
                if (datos.que === "cortar") {
                    admin.mensajeMonitor = bien ? "Cortada." : "No se pudo cortar: " + datos.error;
                    admin.refrescarMonitor();
                } else {
                    admin.mensajeUsuarios = bien ? "Hecho." : "No se pudo: " + datos.error;
                    admin.usuariosMal = !bien;
                    if (bien) admin.modo = "";
                    if (bien && datos.que === "borrar") { admin.elegido = null; admin._permisos = null; }
                    admin.cargarUsuarios();
                }
            } else if (que === "procesos" || que === "bloqueos" || que === "lentas" || que === "estado") {
                var pedidas = Object.assign({}, admin._pidiendo);
                delete pedidas[que];
                admin._pidiendo = pedidas;
                var m = Object.assign({}, admin._monitor);
                m[que] = datos;
                admin._monitor = m;
            }
        }
        function onAvance(ruta, texto, hechas, total) {
            if (admin._misma(ruta)) admin.progreso = { texto: texto, hechas: hechas, total: total };
        }
    }

    // ── copias ──────────────────────────────────────────────────────────────
    property var _copias: ({ copias: [], programa: {}, carpeta: "", cada: [] })
    readonly property var _programa: admin._copias.programa || ({})
    readonly property bool _programada: !!admin._programa.cada
    property string ocupada: ""
    property var progreso: null
    property var vista: null
    property string mensajeCopias: ""
    property bool copiasMal: false

    function recargarCopias() {
        admin._copias = empresa.copias(admin.ruta);
        if (admin._copias.ocupada && !admin.ocupada) admin.ocupada = admin._copias.ocupada;
    }
    function hacerCopia() {
        admin.ocupada = "copia"; admin.mensajeCopias = ""; admin.progreso = { texto: "Empezando…", hechas: 0, total: 0 };
        empresa.hacerCopia(admin.ruta);
    }
    function probarCopia(copia) {
        admin.ocupada = "prueba"; admin.mensajeCopias = ""; admin.progreso = { texto: "Restaurándola aparte…", hechas: 0, total: 0 };
        empresa.probarCopia(admin.ruta, copia);
    }
    function programar(cambio) {
        empresa.programar(admin.ruta, Object.assign({ nombre: admin.nombreBase }, admin._programa, cambio));
        admin.recargarCopias();
    }
    function restaurarYa() {
        var v = admin.vista;
        pregunta.pedir("Restaurar «" + admin.nombreBase + "»",
                       "Se cambia lo que hay en la base por lo de la copia del " + v.cuando + ".",
                       "", "Antes se guarda otra copia de cómo está ahora, por si hay que volver.",
                       admin.nombreBase, "Restaurar", function() {
            admin.ocupada = "restaurar"; admin.mensajeCopias = "";
            admin.progreso = { texto: "Guardando cómo está ahora…", hechas: 0, total: 0 };
            empresa.restaurar(admin.ruta, v.copia);
        });
    }

    // ── bitácora ────────────────────────────────────────────────────────────
    property var _entradas: []
    property string ambito: "esta"
    property string clase: ""
    property int dias: 30
    property bool soloErrores: false
    property var _verificada: null
    readonly property int _limiteBitacora: 500

    function _filtro() {
        return { texto: buscarBitacora.text, base: admin.ambito === "esta" ? admin.ruta : "", clase: admin.clase,
                 dias: admin.dias, errores: admin.soloErrores, limite: admin._limiteBitacora };
    }
    function buscarBitacora() { admin._entradas = empresa.bitacora(admin._filtro()); }
    onAmbitoChanged: admin.buscarBitacora()
    onClaseChanged: admin.buscarBitacora()
    onDiasChanged: admin.buscarBitacora()
    onSoloErroresChanged: admin.buscarBitacora()

    // ── usuarios ────────────────────────────────────────────────────────────
    property var _usuarios: null
    property bool _cargandoUsuarios: false
    property var elegido: null
    property var _permisos: null
    //: El formulario abierto: "" · crear · clave · permisos · rol.
    property string modo: ""
    property string mensajeUsuarios: ""
    property bool usuariosMal: false
    readonly property var _listaUsuarios: admin._usuarios && admin._usuarios.usuarios ? admin._usuarios.usuarios : []

    function cargarUsuarios() {
        admin._cargandoUsuarios = true;
        empresa.usuarios(admin.ruta);
    }
    function cargarPermisos(u) {
        admin._permisos = null;
        empresa.permisos(admin.ruta, u.nombre, u.host || "");
    }
    function elegir(u) {
        admin.elegido = { nombre: u.nombre, host: u.host || "", bloqueado: !!u.bloqueado, rol: !!u.rol };
        admin.modo = "";
        admin.mensajeUsuarios = "";
        admin.cargarPermisos(u);
    }
    function cuenta(u) { return admin.motor === "mysql" ? "'" + u.nombre + "'@'" + (u.host || "%") + "'" : u.nombre; }
    //: Pide el SQL, lo enseña y sólo al aceptar se ejecuta (y queda en la bitácora).
    function proponer(accion, datos, titulo, escribir) {
        var r = empresa.sqlAdmin(admin.ruta, accion, datos);
        if (r.error) {
            if (accion === "cortar") admin.mensajeMonitor = r.error;
            else { admin.mensajeUsuarios = r.error; admin.usuariosMal = true; }
            return;
        }
        var riesgo = r.riesgo || {};
        pregunta.pedir(titulo, "Se va a ejecutar en el servidor:", r.ver, riesgo.motivo || "",
                       escribir || riesgo.nombre || "", "Ejecutar", function() {
            empresa.adminEjecutar(admin.ruta, r.sql, accion);
        });
    }

    // ── monitor ─────────────────────────────────────────────────────────────
    property string subMonitor: "marcha"
    property var _monitor: ({})
    property var _pidiendo: ({})
    property bool autoMonitor: true
    property bool verDormidas: false
    property string mensajeMonitor: ""

    function _pedir(que) {
        if (admin._pidiendo[que]) return;
        var p = Object.assign({}, admin._pidiendo);
        p[que] = true;
        admin._pidiendo = p;
        if (que === "procesos") empresa.procesos(admin.ruta);
        else if (que === "bloqueos") empresa.bloqueos(admin.ruta);
        else if (que === "lentas") empresa.lentas(admin.ruta);
        else empresa.estado(admin.ruta);
    }
    function refrescarMonitor() {
        if (!admin.servidor) return;
        var que = { marcha: "procesos", bloqueos: "bloqueos", lentas: "lentas", estado: "estado" }[admin.subMonitor];
        admin._pedir(que);
    }
    onSubMonitorChanged: admin.refrescarMonitor()
    Timer {
        interval: 3000
        repeat: true
        running: admin.activa && admin.seccion === "monitor" && admin.autoMonitor
                 && (admin.subMonitor === "marcha" || admin.subMonitor === "bloqueos")
        onTriggered: admin.refrescarMonitor()
    }
    function cortar(id, conexion) {
        admin.proponer("cortar", { id: id, conexion: conexion },
                       conexion ? "Cerrar la conexión " + id : "Cortar la consulta de la conexión " + id, "");
    }

    // ── comparar ────────────────────────────────────────────────────────────
    property string otra: ""
    //: true: cambiar la otra para que sea como esta; false: al revés.
    property bool haciaOtra: true
    property var _comparacion: null
    readonly property var _otras: {
        var lista = [];
        for (var i = 0; i < admin.bases.length; i++)
            if (!admin._misma(admin.bases[i].ruta)) lista.push({ id: admin.bases[i].ruta, t: admin.bases[i].nombre });
        return lista;
    }
    function compararYa() {
        if (!admin.otra) return;
        admin._comparacion = admin.haciaOtra ? empresa.comparar(admin.ruta, admin.otra) : empresa.comparar(admin.otra, admin.ruta);
    }
    onOtraChanged: admin.compararYa()
    onHaciaOtraChanged: admin.compararYa()

    // ── piezas ──────────────────────────────────────────────────────────────
    //: Opciones en fila, la elegida en bloque invertido (un ComboBox de Qt salía gris claro).
    component Bloques: Flow {
        id: bloques
        property var opciones: []
        property var valor
        signal elegido(var id)
        spacing: 4
        Repeater {
            model: bloques.opciones
            delegate: Rectangle {
                id: bloque
                required property var modelData
                readonly property bool puesto: bloques.valor === bloque.modelData.id
                width: bloqueTexto.implicitWidth + 20
                height: 28
                radius: theme.radius_small
                color: bloque.puesto ? theme.accent : bloqueRaton.containsMouse ? theme.raised : "transparent"
                border.width: bloque.puesto ? 0 : 1
                border.color: theme.border_strong
                Text {
                    id: bloqueTexto
                    anchors.centerIn: parent
                    text: bloque.modelData.t
                    color: bloque.puesto ? theme.ink_inverse : theme.ink_dim
                    font.pixelSize: theme.small
                    font.family: theme.ui
                    font.weight: bloque.puesto ? Font.DemiBold : Font.Normal
                }
                MouseArea {
                    id: bloqueRaton
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: bloques.elegido(bloque.modelData.id)
                }
            }
        }
    }
    component Entrada: TextField {
        implicitHeight: 30
        color: theme.ink
        placeholderTextColor: theme.ink_faint
        selectByMouse: true
        font.family: theme.ui
        font.pixelSize: theme.body
        leftPadding: 10
        background: Rectangle {
            radius: theme.radius_small
            color: theme.background
            border.width: 1
            border.color: parent.activeFocus ? theme.accent : theme.border_strong
        }
    }
    component Nota: Text {
        Layout.fillWidth: true
        wrapMode: Text.WordWrap
        color: theme.ink_dim
        font.pixelSize: theme.small
        font.family: theme.ui
    }
    component Celda: Text {
        elide: Text.ElideRight
        color: theme.ink_dim
        font.pixelSize: theme.small
        font.family: theme.mono
    }
    //: El resultado de lo último hecho; si salió mal, en bloque invertido.
    component Resultado: Rectangle {
        id: resultado
        property string texto: ""
        property bool mal: false
        Layout.fillWidth: true
        visible: resultado.texto !== ""
        implicitHeight: resultadoTexto.implicitHeight + 16
        radius: theme.radius_small
        color: resultado.mal ? theme.accent : "transparent"
        border.width: resultado.mal ? 0 : 1
        border.color: theme.border_strong
        Text {
            id: resultadoTexto
            x: 12
            y: 8
            width: parent.width - 24
            text: resultado.texto
            wrapMode: Text.WordWrap
            color: resultado.mal ? theme.ink_inverse : theme.ink
            font.pixelSize: theme.body
            font.family: theme.ui
            font.weight: resultado.mal ? Font.DemiBold : Font.Normal
        }
    }
    //: Una hoja con su propio desplazamiento.
    component Hoja: Flickable {
        id: hoja
        default property alias contenido: columna.data
        contentWidth: width
        contentHeight: columna.implicitHeight + 48
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ThinScrollBar {}
        ColumnLayout {
            id: columna
            x: 28
            y: 20
            width: Math.max(320, Math.min(hoja.width - 56, 1100))
            spacing: 18
        }
    }
    //: Fila de lista: rayada y con fondo al pasar.
    component Fila: Rectangle {
        id: fila
        property int indice: 0
        property bool marcada: false
        default property alias contenido: filaCuerpo.data
        Layout.fillWidth: true
        implicitHeight: filaCuerpo.implicitHeight + 12
        radius: theme.radius_small
        color: fila.marcada ? theme.raised : filaRaton.containsMouse ? Qt.alpha(theme.ink, 0.04)
               : fila.indice % 2 ? Qt.alpha(theme.ink, 0.02) : "transparent"
        property alias raton: filaRaton
        MouseArea { id: filaRaton; anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.NoButton }
        Rectangle { visible: fila.marcada; width: 2; height: parent.height; color: theme.accent }
        RowLayout {
            id: filaCuerpo
            x: 10
            y: 6
            width: parent.width - 20
            spacing: 12
        }
    }

    // ── la pestaña ──────────────────────────────────────────────────────────
    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        Item {
            Layout.fillWidth: true
            implicitHeight: cabecera.implicitHeight + 34
            ColumnLayout {
                id: cabecera
                x: 28
                y: 22
                width: Math.max(320, Math.min(parent.width - 56, 1100))
                spacing: 14
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 14
                    Rectangle {
                        Layout.preferredWidth: 40
                        Layout.preferredHeight: 40
                        radius: theme.radius
                        color: theme.surface
                        border.width: 1
                        border.color: theme.border_strong
                        Icon { anchors.centerIn: parent; name: "settings"; size: 20; tint: theme.ink }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 3
                        Text {
                            text: "Administrar"
                            color: theme.ink
                            font.pixelSize: theme.title
                            font.family: theme.ui
                            font.weight: Font.DemiBold
                        }
                        Text {
                            Layout.fillWidth: true
                            text: admin.nombreBase + (admin.base && admin.base.motorNombre ? "  ·  " + admin.base.motorNombre : "")
                            elide: Text.ElideMiddle
                            color: theme.ink_faint
                            font.pixelSize: theme.body
                            font.family: theme.ui
                        }
                    }
                    DbPastilla { visible: admin.produccion; lleno: true; texto: "PRODUCCIÓN · SÓLO LECTURA" }
                    IconButton { iconName: "refresh"; text: "Actualizar"; tip: "F5"; onClicked: admin.refrescar() }
                }
                Bloques { Layout.fillWidth: true; opciones: admin.secciones; valor: admin.seccion; onElegido: function(id) { admin.ir(id); } }
            }
        }
        Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: theme.border }

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            // ═══ COPIAS ═══
            Hoja {
                anchors.fill: parent
                visible: admin.seccion === "copias"

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    IconButton {
                        iconName: "save"
                        accent: true
                        text: "Hacer una copia ahora"
                        enabled: admin.ocupada === ""
                        onClicked: admin.hacerCopia()
                    }
                    IconButton {
                        iconName: "folder"
                        text: "Abrir la carpeta"
                        onClicked: Qt.openUrlExternally("file:///" + admin._copias.carpeta.replace(/\\/g, "/"))
                    }
                    Item { Layout.fillWidth: true }
                }
                Nota {
                    text: "Guarda la estructura (tablas, vistas, índices, rutinas) y todas las filas en un archivo aparte. "
                          + "Probar una copia la restaura en un sitio aparte y cuenta sus filas: así se sabe que sirve."
                }

                // Lo que se está haciendo, con su avance y para cortarlo.
                RowLayout {
                    Layout.fillWidth: true
                    visible: admin.ocupada !== ""
                    spacing: 12
                    Text {
                        Layout.preferredWidth: 300
                        text: admin.progreso ? admin.progreso.texto : "Trabajando…"
                        elide: Text.ElideMiddle
                        color: theme.ink
                        font.pixelSize: theme.small
                        font.family: theme.ui
                    }
                    DbBarraParte {
                        Layout.fillWidth: true
                        implicitHeight: 6
                        valor: admin.progreso ? admin.progreso.hechas : 0
                        total: admin.progreso && admin.progreso.total > 0 ? admin.progreso.total : 1
                        fuerte: true
                    }
                    IconButton { iconName: "stop"; text: "Cancelar"; onClicked: empresa.cancelar(admin.ruta) }
                }
                Resultado { texto: admin.mensajeCopias; mal: admin.copiasMal }

                // ── antes de restaurar ──
                ColumnLayout {
                    Layout.fillWidth: true
                    visible: !!admin.vista
                    spacing: 6
                    RotuloSeccion { text: "ANTES DE RESTAURAR  ·  copia del " + (admin.vista ? admin.vista.cuando : "") }
                    Nota {
                        visible: !!admin.vista && (!admin.vista.probada || !admin.vista.bien)
                        text: admin.vista && !admin.vista.probada ? "Esta copia no se ha probado: conviene probarla antes."
                              : "La prueba de esta copia falló: puede faltarle algo."
                        color: theme.ink
                        font.weight: Font.DemiBold
                    }
                    Fila {
                        Celda { Layout.fillWidth: true; text: "tabla"; color: theme.ink_faint; font.family: theme.ui }
                        Celda { Layout.preferredWidth: 120; horizontalAlignment: Text.AlignRight; text: "en la copia"; color: theme.ink_faint; font.family: theme.ui }
                        Celda { Layout.preferredWidth: 120; horizontalAlignment: Text.AlignRight; text: "ahora"; color: theme.ink_faint; font.family: theme.ui }
                        Celda { Layout.preferredWidth: 140; horizontalAlignment: Text.AlignRight; text: "al restaurar"; color: theme.ink_faint; font.family: theme.ui }
                    }
                    Repeater {
                        model: admin.vista ? admin.vista.tablas : []
                        delegate: Fila {
                            id: filaVista
                            required property var modelData
                            required property int index
                            indice: index
                            readonly property int diferencia: modelData.ahora < 0 ? modelData.copia : modelData.copia - modelData.ahora
                            Celda { Layout.fillWidth: true; text: filaVista.modelData.tabla; color: theme.ink }
                            Celda { Layout.preferredWidth: 120; horizontalAlignment: Text.AlignRight; text: Cifras.numero(filaVista.modelData.copia) }
                            Celda {
                                Layout.preferredWidth: 120
                                horizontalAlignment: Text.AlignRight
                                text: filaVista.modelData.ahora < 0 ? "no está" : Cifras.numero(filaVista.modelData.ahora)
                            }
                            Celda {
                                Layout.preferredWidth: 140
                                horizontalAlignment: Text.AlignRight
                                text: filaVista.modelData.ahora < 0 ? "se crea" : filaVista.diferencia === 0 ? "igual"
                                      : (filaVista.diferencia > 0 ? "+" : "−") + Cifras.numero(Math.abs(filaVista.diferencia)) + " filas"
                                color: filaVista.diferencia < 0 ? theme.ink : theme.ink_dim
                                font.weight: filaVista.diferencia < 0 ? Font.Bold : Font.Normal
                            }
                        }
                    }
                    Nota {
                        visible: !!admin.vista && admin.vista.sobran.length > 0
                        text: admin.vista ? "No están en la copia (se quedan como están): " + admin.vista.sobran.join(", ") : ""
                    }
                    Nota {
                        visible: !!admin.vista
                        text: admin.vista ? "También trae " + admin.vista.vistas.length + (admin.vista.vistas.length === 1 ? " vista" : " vistas")
                                            + " y " + admin.vista.rutinas.length + (admin.vista.rutinas.length === 1 ? " rutina o disparador." : " rutinas y disparadores.")
                                            + " Antes de restaurar se guarda una copia de cómo está ahora." : ""
                    }
                    RowLayout {
                        Layout.topMargin: 4
                        spacing: 8
                        IconButton { text: "Cancelar"; onClicked: admin.vista = null }
                        IconButton {
                            iconName: "history"
                            danger: true
                            text: "Restaurar esta copia"
                            enabled: admin.ocupada === "" && !admin.produccion
                            onClicked: admin.restaurarYa()
                        }
                        Nota { visible: admin.produccion; text: "Producción: no se restaura sobre ella." }
                    }
                }

                // ── las copias ──
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2
                    RotuloSeccion { text: "COPIAS GUARDADAS  ·  " + admin._copias.copias.length }
                    Nota { text: app.rutaNativa ? app.rutaNativa(admin._copias.carpeta) : admin._copias.carpeta; font.family: theme.mono; elide: Text.ElideMiddle; wrapMode: Text.NoWrap }
                    Nota {
                        Layout.topMargin: 6
                        visible: admin._copias.copias.length === 0
                        text: "Todavía no hay copias de esta base."
                    }
                    Repeater {
                        model: admin._copias.copias
                        delegate: Fila {
                            id: filaCopia
                            required property var modelData
                            required property int index
                            indice: index
                            marcada: !!admin.vista && admin.vista.copia === modelData.ruta
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 2
                                RowLayout {
                                    spacing: 10
                                    Text {
                                        text: filaCopia.modelData.cuando
                                        color: theme.ink
                                        font.pixelSize: theme.body
                                        font.family: theme.mono
                                    }
                                    DbPastilla {
                                        compacta: true
                                        lleno: filaCopia.modelData.probada && !filaCopia.modelData.bien
                                        texto: !filaCopia.modelData.probada ? "SIN PROBAR" : filaCopia.modelData.bien ? "PROBADA" : "FALLÓ LA PRUEBA"
                                        opacity: filaCopia.modelData.probada ? 1 : 0.7
                                    }
                                    Text {
                                        text: filaCopia.modelData.origen
                                        color: theme.ink_faint
                                        font.pixelSize: theme.small
                                        font.family: theme.ui
                                    }
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: filaCopia.modelData.tablas + (filaCopia.modelData.tablas === 1 ? " tabla" : " tablas") + " · "
                                          + Cifras.filas(filaCopia.modelData.filas) + " · " + filaCopia.modelData.vistas
                                          + (filaCopia.modelData.vistas === 1 ? " vista" : " vistas") + " · " + filaCopia.modelData.tamano
                                          + (filaCopia.modelData.probada ? "  ·  probada el " + filaCopia.modelData.probadaCuando : "")
                                    elide: Text.ElideRight
                                    color: theme.ink_dim
                                    font.pixelSize: theme.small
                                    font.family: theme.ui
                                }
                                Nota {
                                    visible: filaCopia.modelData.probada && !filaCopia.modelData.bien
                                    text: filaCopia.modelData.prueba
                                    color: theme.ink
                                }
                            }
                            IconButton {
                                iconName: "check"
                                text: "Probar"
                                enabled: admin.ocupada === ""
                                onClicked: admin.probarCopia(filaCopia.modelData.ruta)
                            }
                            IconButton {
                                iconName: "history"
                                text: "Restaurar…"
                                enabled: admin.ocupada === "" && !admin.produccion
                                onClicked: { admin.vista = null; empresa.vistaRestaurar(admin.ruta, filaCopia.modelData.ruta); }
                            }
                        }
                    }
                }

                // ── programadas ──
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 10
                    RotuloSeccion { text: "COPIAS SOLAS" }
                    Casilla {
                        text: "Hacer copias de esta base solas, cada cierto tiempo"
                        checked: admin._programada
                        onToggled: checked ? admin.programar({}) : (empresa.desprogramar(admin.ruta), admin.recargarCopias())
                    }
                    GridLayout {
                        Layout.fillWidth: true
                        visible: admin._programada
                        columns: 2
                        columnSpacing: 16
                        rowSpacing: 10
                        Nota { Layout.fillWidth: false; Layout.preferredWidth: 110; text: "Cada" }
                        Bloques {
                            Layout.fillWidth: true
                            opciones: [{ id: 1, t: "hora" }, { id: 6, t: "6 horas" }, { id: 12, t: "12 horas" },
                                       { id: 24, t: "día" }, { id: 168, t: "semana" }]
                            valor: admin._programa.cada
                            onElegido: function(id) { admin.programar({ cada: id }); }
                        }
                        Nota { Layout.fillWidth: false; Layout.preferredWidth: 110; text: "Se guardan" }
                        Bloques {
                            Layout.fillWidth: true
                            opciones: [{ id: 3, t: "las 3 últimas" }, { id: 5, t: "5" }, { id: 7, t: "7" },
                                       { id: 14, t: "14" }, { id: 30, t: "30" }]
                            valor: admin._programa.guardar
                            onElegido: function(id) { admin.programar({ guardar: id }); }
                        }
                        Nota { Layout.fillWidth: false; Layout.preferredWidth: 110; text: "Dónde" }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8
                            Text {
                                Layout.fillWidth: true
                                text: admin._programa.carpeta ? (app.rutaNativa ? app.rutaNativa(admin._programa.carpeta) : admin._programa.carpeta)
                                                              : "La carpeta de copias de Chimera"
                                elide: Text.ElideMiddle
                                color: theme.ink
                                font.pixelSize: theme.small
                                font.family: admin._programa.carpeta ? theme.mono : theme.ui
                            }
                            IconButton { iconName: "folder"; text: "Elegir…"; onClicked: carpetaDialogo.open() }
                            IconButton { visible: !!admin._programa.carpeta; text: "La de siempre"; onClicked: admin.programar({ carpeta: "" }) }
                        }
                    }
                    Casilla {
                        visible: admin._programada
                        text: "Probar cada copia al hacerla (la restaura aparte y cuenta sus filas)"
                        checked: !!admin._programa.probar
                        onToggled: admin.programar({ probar: checked })
                    }
                    RowLayout {
                        visible: admin._programada && !!admin._programa.ultimaCuando
                        spacing: 10
                        DbPastilla { compacta: true; lleno: admin._programa.ok === false; texto: admin._programa.ok === false ? "LA ÚLTIMA FALLÓ" : "ÚLTIMA" }
                        Nota {
                            Layout.fillWidth: true
                            text: (admin._programa.ultimaCuando || "") + (admin._programa.mensaje ? "  ·  " + admin._programa.mensaje : "")
                            color: theme.ink
                        }
                    }
                    Nota {
                        visible: admin._programada
                        text: "Se hacen mientras Chimera DB esté abierto, aunque la base no lo esté: un archivo siempre; "
                              + "un servidor, si su contraseña está recordada (o no la pide). Sólo se borran las copias que hizo Chimera."
                    }
                }
            }

            // ═══ BITÁCORA ═══
            Hoja {
                anchors.fill: parent
                visible: admin.seccion === "bitacora"

                Nota {
                    text: "Cada cambio de datos o de estructura hecho desde Chimera DB: quién, en qué base, cuántas filas y si falló. "
                          + "Las lecturas no se apuntan y las contraseñas se tapan. Cada apunte va encadenado al anterior: "
                          + "si alguien cambia el archivo a mano, se nota."
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    FilterField {
                        id: buscarBitacora
                        Layout.fillWidth: true
                        placeholder: "buscar en el SQL, el usuario o la base…"
                        onTextChanged: esperaBusqueda.restart()
                        Timer { id: esperaBusqueda; interval: 250; onTriggered: admin.buscarBitacora() }
                    }
                    IconButton {
                        iconName: "check"
                        text: "Comprobar que está entera"
                        onClicked: admin._verificada = empresa.verificarBitacora()
                    }
                    IconButton { iconName: "share"; text: "Exportar…"; onClicked: exportarDialogo.open() }
                }
                Flow {
                    Layout.fillWidth: true
                    spacing: 14
                    Bloques {
                        opciones: [{ id: "esta", t: "Esta base" }, { id: "todas", t: "Todas" }]
                        valor: admin.ambito
                        onElegido: function(id) { admin.ambito = id; }
                    }
                    Bloques {
                        opciones: [{ id: "", t: "Todo" }, { id: "escritura", t: "Datos" }, { id: "estructura", t: "Estructura" }]
                        valor: admin.clase
                        onElegido: function(id) { admin.clase = id; }
                    }
                    Bloques {
                        opciones: [{ id: 1, t: "Hoy" }, { id: 7, t: "7 días" }, { id: 30, t: "30 días" }, { id: 0, t: "Siempre" }]
                        valor: admin.dias
                        onElegido: function(id) { admin.dias = id; }
                    }
                    Casilla {
                        text: "Sólo lo que falló"
                        checked: admin.soloErrores
                        onToggled: admin.soloErrores = checked
                    }
                }
                Resultado {
                    texto: !admin._verificada ? ""
                           : admin._verificada.ok ? "Está entera: " + Cifras.numero(admin._verificada.lineas) + " apuntes y ninguno cambiado a mano."
                           : "Alguien la ha cambiado a mano: " + admin._verificada.archivo + ", línea " + admin._verificada.linea + "."
                    mal: !!admin._verificada && !admin._verificada.ok
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2
                    RotuloSeccion {
                        text: (admin._entradas.length >= admin._limiteBitacora ? "LOS " + admin._limiteBitacora + " MÁS NUEVOS (EXPORTAR LOS SACA TODOS)"
                               : admin._entradas.length + (admin._entradas.length === 1 ? " APUNTE" : " APUNTES"))
                    }
                    Nota { Layout.topMargin: 6; visible: admin._entradas.length === 0; text: "Nada apuntado con estos filtros." }
                    Repeater {
                        model: admin._entradas
                        delegate: Fila {
                            id: filaApunte
                            required property var modelData
                            required property int index
                            indice: index
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 3
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 10
                                    Celda { text: filaApunte.modelData.cuando; color: theme.ink }
                                    DbPastilla { visible: !!filaApunte.modelData.error; compacta: true; lleno: true; texto: "FALLÓ" }
                                    DbPastilla { visible: !!filaApunte.modelData.riesgo; compacta: true; texto: "SIN WHERE" }
                                    Text {
                                        Layout.fillWidth: true
                                        text: [admin.ambito === "todas" ? filaApunte.modelData.base : "",
                                               filaApunte.modelData.usuario ? "por " + filaApunte.modelData.usuario : "",
                                               filaApunte.modelData.equipo ? "en " + filaApunte.modelData.equipo : "",
                                               filaApunte.modelData.origen,
                                               filaApunte.modelData.filas !== "" ? Cifras.filas(filaApunte.modelData.filas) : "",
                                               filaApunte.modelData.ms ? admin.ms(filaApunte.modelData.ms) : ""]
                                              .filter(function(x) { return x; }).join("  ·  ")
                                        elide: Text.ElideRight
                                        color: theme.ink_faint
                                        font.pixelSize: theme.small
                                        font.family: theme.ui
                                    }
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: filaApunte.modelData.sql
                                    maximumLineCount: 3
                                    elide: Text.ElideRight
                                    wrapMode: Text.WrapAnywhere
                                    color: theme.ink_dim
                                    font.pixelSize: theme.small
                                    font.family: theme.mono
                                }
                                Nota { visible: !!filaApunte.modelData.error; text: filaApunte.modelData.error || ""; color: theme.ink }
                            }
                        }
                    }
                }
            }

            // ═══ USUARIOS ═══
            Hoja {
                anchors.fill: parent
                visible: admin.seccion === "usuarios"

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    IconButton {
                        iconName: "plus"
                        accent: true
                        text: "Nuevo usuario"
                        enabled: !admin.produccion
                        onClicked: { admin.modo = "crear"; admin.mensajeUsuarios = ""; nuevoNombre.forceActiveFocus(); }
                    }
                    Nota {
                        text: admin.produccion ? "Producción: aquí sólo se mira. Para cambiar usuarios, abre la conexión sin la marca de producción."
                              : admin._usuarios && admin._usuarios.yo ? "Conectado como " + admin._usuarios.yo + "." : ""
                    }
                }
                Resultado {
                    texto: admin._usuarios && admin._usuarios.error ? admin._usuarios.error
                           : admin._usuarios && admin._usuarios.aviso ? admin._usuarios.aviso : ""
                    mal: !!admin._usuarios && !!admin._usuarios.error
                }
                Resultado { texto: admin.mensajeUsuarios; mal: admin.usuariosMal }

                // Nuevo usuario.
                ColumnLayout {
                    Layout.fillWidth: true
                    visible: admin.modo === "crear"
                    spacing: 8
                    RotuloSeccion { text: "NUEVO USUARIO" }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        Entrada { id: nuevoNombre; Layout.preferredWidth: 200; placeholderText: "nombre" }
                        Entrada {
                            id: nuevoHost
                            visible: admin.motor === "mysql"
                            Layout.preferredWidth: 160
                            placeholderText: "desde dónde (% = cualquiera)"
                            text: "%"
                        }
                        Entrada { id: nuevaClave; Layout.preferredWidth: 200; placeholderText: "contraseña"; echoMode: TextInput.Password }
                        Casilla { id: nuevoRol; text: "Es un rol (no entra; agrupa permisos)" }
                        Item { Layout.fillWidth: true }
                    }
                    RowLayout {
                        spacing: 8
                        IconButton { text: "Cancelar"; onClicked: admin.modo = "" }
                        IconButton {
                            iconName: "eye"
                            accent: true
                            text: "Ver el SQL"
                            enabled: nuevoNombre.text.trim() !== ""
                            onClicked: admin.proponer("crear", { nombre: nuevoNombre.text.trim(), host: nuevoHost.text.trim(),
                                                                 clave: nuevaClave.text, rol: nuevoRol.checked },
                                                      "Crear «" + nuevoNombre.text.trim() + "»", "")
                        }
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 24

                    // La lista.
                    ColumnLayout {
                        Layout.preferredWidth: 380
                        Layout.alignment: Qt.AlignTop
                        spacing: 2
                        RotuloSeccion { text: admin._cargandoUsuarios ? "CARGANDO…" : admin._listaUsuarios.length + " USUARIOS Y ROLES" }
                        Repeater {
                            model: admin._listaUsuarios
                            delegate: Fila {
                                id: filaUsuario
                                required property var modelData
                                required property int index
                                indice: index
                                marcada: !!admin.elegido && admin.elegido.nombre === modelData.nombre && admin.elegido.host === (modelData.host || "")
                                MouseArea {
                                    parent: filaUsuario
                                    anchors.fill: parent
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: admin.elegir(filaUsuario.modelData)
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: filaUsuario.modelData.nombre + (filaUsuario.modelData.host ? "@" + filaUsuario.modelData.host : "")
                                    elide: Text.ElideMiddle
                                    color: theme.ink
                                    font.pixelSize: theme.small
                                    font.family: theme.mono
                                    font.weight: filaUsuario.marcada ? Font.Bold : Font.Normal
                                }
                                DbPastilla { visible: filaUsuario.modelData.bloqueado; compacta: true; lleno: true; texto: "BLOQUEADO" }
                                DbPastilla { visible: !!filaUsuario.modelData.caduca; compacta: true; texto: String(filaUsuario.modelData.caduca).toUpperCase() }
                                DbPastilla { visible: filaUsuario.modelData.super; compacta: true; texto: "TODO" }
                                DbPastilla { visible: filaUsuario.modelData.rol; compacta: true; texto: "ROL" }
                            }
                        }
                    }

                    // Lo del elegido.
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.alignment: Qt.AlignTop
                        spacing: 10
                        Nota { visible: !admin.elegido; text: "Elige un usuario para ver sus permisos y cambiarlos." }
                        ColumnLayout {
                            Layout.fillWidth: true
                            visible: !!admin.elegido
                            spacing: 10
                            Text {
                                Layout.fillWidth: true
                                text: admin.elegido ? admin.cuenta(admin.elegido) : ""
                                elide: Text.ElideMiddle
                                color: theme.ink
                                font.pixelSize: theme.body
                                font.family: theme.mono
                                font.weight: Font.DemiBold
                            }
                            Flow {
                                Layout.fillWidth: true
                                spacing: 6
                                IconButton {
                                    text: "Cambiar la contraseña"
                                    enabled: !admin.produccion && !!admin.elegido && !admin.elegido.rol
                                    onClicked: { admin.modo = "clave"; claveNueva.text = ""; claveOtra.text = ""; claveNueva.forceActiveFocus(); }
                                }
                                IconButton {
                                    text: "Dar o quitar permisos"
                                    enabled: !admin.produccion
                                    onClicked: admin.modo = "permisos"
                                }
                                IconButton {
                                    text: "Dar o quitar un rol"
                                    enabled: !admin.produccion
                                    onClicked: admin.modo = "rol"
                                }
                                IconButton {
                                    text: admin.elegido && admin.elegido.bloqueado ? "Desbloquear" : "Bloquear"
                                    enabled: !admin.produccion && !!admin.elegido && !admin.elegido.rol
                                    onClicked: admin.proponer("bloquear", { nombre: admin.elegido.nombre, host: admin.elegido.host,
                                                                            bloquear: !admin.elegido.bloqueado },
                                                              (admin.elegido.bloqueado ? "Desbloquear " : "Bloquear ") + admin.elegido.nombre, "")
                                }
                                IconButton {
                                    iconName: "trash"
                                    danger: true
                                    text: "Borrar"
                                    enabled: !admin.produccion
                                    onClicked: admin.proponer("borrar", { nombre: admin.elegido.nombre, host: admin.elegido.host },
                                                              "Borrar «" + admin.elegido.nombre + "»", admin.elegido.nombre)
                                }
                            }

                            // Cambiar la contraseña.
                            RowLayout {
                                Layout.fillWidth: true
                                visible: admin.modo === "clave"
                                spacing: 8
                                Entrada { id: claveNueva; Layout.preferredWidth: 200; placeholderText: "contraseña nueva"; echoMode: TextInput.Password }
                                Entrada { id: claveOtra; Layout.preferredWidth: 200; placeholderText: "otra vez"; echoMode: TextInput.Password }
                                IconButton { text: "Cancelar"; onClicked: admin.modo = "" }
                                IconButton {
                                    iconName: "eye"
                                    accent: true
                                    text: claveNueva.text !== "" && claveNueva.text !== claveOtra.text ? "No coinciden" : "Ver el SQL"
                                    enabled: claveNueva.text !== "" && claveNueva.text === claveOtra.text
                                    onClicked: admin.proponer("clave", { nombre: admin.elegido.nombre, host: admin.elegido.host, clave: claveNueva.text },
                                                              "Contraseña de " + admin.elegido.nombre, "")
                                }
                            }

                            // Permisos sobre una base o una tabla.
                            ColumnLayout {
                                id: formPermisos
                                Layout.fillWidth: true
                                visible: admin.modo === "permisos"
                                spacing: 8
                                property bool dar: true
                                property var marcados: ({})
                                readonly property var posibles: admin._permisos && admin._permisos.posibles ? admin._permisos.posibles : []
                                Bloques {
                                    opciones: [{ id: true, t: "Dar" }, { id: false, t: "Quitar" }]
                                    valor: formPermisos.dar
                                    onElegido: function(id) { formPermisos.dar = id; }
                                }
                                Flow {
                                    Layout.fillWidth: true
                                    spacing: 10
                                    Repeater {
                                        model: formPermisos.posibles
                                        delegate: Casilla {
                                            required property string modelData
                                            text: modelData
                                            checked: !!formPermisos.marcados[modelData]
                                            onToggled: {
                                                var m = Object.assign({}, formPermisos.marcados);
                                                if (checked) m[modelData] = true; else delete m[modelData];
                                                formPermisos.marcados = m;
                                            }
                                        }
                                    }
                                }
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 8
                                    Entrada {
                                        id: permisoBase
                                        Layout.preferredWidth: 200
                                        placeholderText: admin.motor === "mysql" ? "base (vacío = todas)" : "esquema (vacío = public)"
                                        text: admin.motor === "mysql" && admin.base ? (admin.base.base || "") : ""
                                    }
                                    Entrada { id: permisoTabla; Layout.preferredWidth: 200; placeholderText: "tabla (vacío = todas)" }
                                    Casilla { id: permisoReparte; visible: formPermisos.dar; text: "Puede dárselos a otros" }
                                    Item { Layout.fillWidth: true }
                                }
                                RowLayout {
                                    spacing: 8
                                    IconButton { text: "Cancelar"; onClicked: admin.modo = "" }
                                    IconButton {
                                        iconName: "eye"
                                        accent: true
                                        text: "Ver el SQL"
                                        enabled: Object.keys(formPermisos.marcados).length > 0
                                        onClicked: admin.proponer("permisos", {
                                            nombre: admin.elegido.nombre, host: admin.elegido.host, permisos: Object.keys(formPermisos.marcados),
                                            base: permisoBase.text.trim(), tabla: permisoTabla.text.trim(), dar: formPermisos.dar,
                                            reparte: formPermisos.dar && permisoReparte.checked
                                        }, (formPermisos.dar ? "Dar permisos a " : "Quitar permisos a ") + admin.elegido.nombre, "")
                                    }
                                }
                            }

                            // Un rol.
                            RowLayout {
                                id: formRol
                                Layout.fillWidth: true
                                visible: admin.modo === "rol"
                                spacing: 8
                                property bool dar: true
                                Bloques {
                                    opciones: [{ id: true, t: "Dar" }, { id: false, t: "Quitar" }]
                                    valor: formRol.dar
                                    onElegido: function(id) { formRol.dar = id; }
                                }
                                Entrada { id: rolNombre; Layout.preferredWidth: 200; placeholderText: "nombre del rol" }
                                IconButton { text: "Cancelar"; onClicked: admin.modo = "" }
                                IconButton {
                                    iconName: "eye"
                                    accent: true
                                    text: "Ver el SQL"
                                    enabled: rolNombre.text.trim() !== ""
                                    onClicked: admin.proponer("rol", { rol: rolNombre.text.trim(), nombre: admin.elegido.nombre,
                                                                       host: admin.elegido.host, dar: formRol.dar },
                                                              (formRol.dar ? "Dar el rol " : "Quitar el rol ") + rolNombre.text.trim(), "")
                                }
                            }

                            RotuloSeccion { Layout.topMargin: 6; text: "SUS PERMISOS" }
                            Nota { visible: !admin._permisos; text: "Cargando…" }
                            Nota {
                                visible: !!admin._permisos && !!admin._permisos.error
                                text: admin._permisos && admin._permisos.error ? admin._permisos.error : ""
                                color: theme.ink
                            }
                            Nota {
                                visible: !!admin._permisos && !admin._permisos.error && admin._permisos.permisos.length === 0
                                text: "Ninguno."
                            }
                            Repeater {
                                model: admin._permisos && admin._permisos.permisos ? admin._permisos.permisos : []
                                delegate: Fila {
                                    id: filaPermiso
                                    required property var modelData
                                    required property int index
                                    indice: index
                                    Celda { Layout.preferredWidth: 200; text: filaPermiso.modelData.sobre; color: theme.ink; elide: Text.ElideMiddle }
                                    Celda { Layout.fillWidth: true; text: filaPermiso.modelData.permisos; wrapMode: Text.WordWrap; elide: Text.ElideNone }
                                }
                            }
                        }
                    }
                }
            }

            // ═══ MONITOR ═══
            Hoja {
                anchors.fill: parent
                visible: admin.seccion === "monitor"

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 14
                    Bloques {
                        Layout.fillWidth: true
                        opciones: [{ id: "marcha", t: "En marcha" }, { id: "bloqueos", t: "Bloqueos y transacciones" },
                                   { id: "lentas", t: "Las más lentas" }, { id: "estado", t: "Estado y variables" }]
                        valor: admin.subMonitor
                        onElegido: function(id) { admin.subMonitor = id; }
                    }
                    Casilla {
                        visible: admin.subMonitor === "marcha" || admin.subMonitor === "bloqueos"
                        text: "Actualizar sola cada 3 s"
                        checked: admin.autoMonitor
                        onToggled: admin.autoMonitor = checked
                    }
                }
                Resultado { texto: admin.mensajeMonitor; mal: admin.mensajeMonitor.indexOf("No se pudo") === 0 }
                Resultado {
                    readonly property var d: admin._monitor[{ marcha: "procesos", bloqueos: "bloqueos", lentas: "lentas", estado: "estado" }[admin.subMonitor]]
                    texto: d && d.error ? d.error : d && d.aviso ? d.aviso : ""
                    mal: !!d && !!d.error
                }

                // En marcha.
                ColumnLayout {
                    id: marcha
                    Layout.fillWidth: true
                    visible: admin.subMonitor === "marcha"
                    spacing: 2
                    readonly property var todos: admin._monitor.procesos && admin._monitor.procesos.procesos ? admin._monitor.procesos.procesos : []
                    readonly property var vistos: admin.verDormidas ? marcha.todos : marcha.todos.filter(function(p) { return p.activo || p.yo; })
                    RowLayout {
                        Layout.fillWidth: true
                        RotuloSeccion { Layout.fillWidth: true; text: marcha.vistos.length + " DE " + marcha.todos.length + " CONEXIONES" }
                        Casilla { text: "Ver también las que esperan sin hacer nada"; checked: admin.verDormidas; onToggled: admin.verDormidas = checked }
                    }
                    Repeater {
                        model: marcha.vistos
                        delegate: Fila {
                            id: filaProceso
                            required property var modelData
                            required property int index
                            indice: index
                            Celda { Layout.preferredWidth: 60; Layout.alignment: Qt.AlignTop; text: String(filaProceso.modelData.id); color: theme.ink }
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 2
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 8
                                    DbPastilla { visible: filaProceso.modelData.bloqueado; compacta: true; lleno: true; texto: "ESPERANDO" }
                                    DbPastilla { visible: filaProceso.modelData.yo; compacta: true; texto: "ESTA VENTANA" }
                                    Text {
                                        Layout.fillWidth: true
                                        text: [filaProceso.modelData.usuario + (filaProceso.modelData.host ? "@" + filaProceso.modelData.host : ""),
                                               filaProceso.modelData.base, filaProceso.modelData.estado,
                                               filaProceso.modelData.espera, admin.segundos(filaProceso.modelData.segundos)]
                                              .filter(function(x) { return x; }).join("  ·  ")
                                        elide: Text.ElideRight
                                        color: theme.ink_dim
                                        font.pixelSize: theme.small
                                        font.family: theme.ui
                                    }
                                }
                                Text {
                                    Layout.fillWidth: true
                                    visible: text !== ""
                                    text: filaProceso.modelData.sql
                                    maximumLineCount: 2
                                    elide: Text.ElideRight
                                    wrapMode: Text.WrapAnywhere
                                    color: theme.ink
                                    font.pixelSize: theme.small
                                    font.family: theme.mono
                                }
                            }
                            IconButton {
                                Layout.alignment: Qt.AlignTop
                                visible: !filaProceso.modelData.yo
                                text: "Cortar la consulta"
                                enabled: !admin.produccion && filaProceso.modelData.activo
                                onClicked: admin.cortar(filaProceso.modelData.id, false)
                            }
                            IconButton {
                                Layout.alignment: Qt.AlignTop
                                visible: !filaProceso.modelData.yo
                                iconName: "close"
                                text: "Cerrar la conexión"
                                enabled: !admin.produccion
                                onClicked: admin.cortar(filaProceso.modelData.id, true)
                            }
                        }
                    }
                }

                // Bloqueos y transacciones abiertas.
                ColumnLayout {
                    id: bloqueos
                    Layout.fillWidth: true
                    visible: admin.subMonitor === "bloqueos"
                    spacing: 2
                    readonly property var d: admin._monitor.bloqueos || ({})
                    RotuloSeccion { text: "QUIÉN ESPERA A QUIÉN" }
                    Nota { Layout.topMargin: 4; visible: !bloqueos.d.bloqueos || bloqueos.d.bloqueos.length === 0; text: "Nadie espera a nadie." }
                    Repeater {
                        model: bloqueos.d.bloqueos || []
                        delegate: Fila {
                            id: filaBloqueo
                            required property var modelData
                            required property int index
                            indice: index
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 3
                                Text {
                                    Layout.fillWidth: true
                                    text: "La conexión " + filaBloqueo.modelData.espera + " lleva " + admin.segundos(filaBloqueo.modelData.segundos)
                                          + " esperando a la " + filaBloqueo.modelData.bloquea
                                          + (filaBloqueo.modelData.tabla ? " (tabla " + filaBloqueo.modelData.tabla + ")" : "")
                                    wrapMode: Text.WordWrap
                                    color: theme.ink
                                    font.pixelSize: theme.body
                                    font.family: theme.ui
                                    font.weight: Font.DemiBold
                                }
                                Celda { Layout.fillWidth: true; text: "espera:  " + (filaBloqueo.modelData.esperaSql || "—") }
                                Celda {
                                    Layout.fillWidth: true
                                    text: "bloquea: " + (filaBloqueo.modelData.bloqueaSql || "(nada ahora: una transacción abierta sin terminar)")
                                          + (filaBloqueo.modelData.bloqueaEstado ? "  ·  " + filaBloqueo.modelData.bloqueaEstado : "")
                                }
                            }
                            IconButton {
                                Layout.alignment: Qt.AlignTop
                                iconName: "close"
                                danger: true
                                text: "Cerrar la que bloquea"
                                enabled: !admin.produccion
                                onClicked: admin.cortar(filaBloqueo.modelData.bloquea, true)
                            }
                        }
                    }
                    RotuloSeccion { Layout.topMargin: 14; text: "TRANSACCIONES ABIERTAS" }
                    Nota { Layout.topMargin: 4; visible: !bloqueos.d.transacciones || bloqueos.d.transacciones.length === 0; text: "Ninguna." }
                    Repeater {
                        model: bloqueos.d.transacciones || []
                        delegate: Fila {
                            id: filaTransaccion
                            required property var modelData
                            required property int index
                            indice: index
                            Celda { Layout.preferredWidth: 60; text: String(filaTransaccion.modelData.id); color: theme.ink }
                            Celda { Layout.preferredWidth: 220; text: filaTransaccion.modelData.usuario + "  ·  " + admin.segundos(filaTransaccion.modelData.segundos); font.family: theme.ui }
                            Celda { Layout.preferredWidth: 140; text: filaTransaccion.modelData.estado; font.family: theme.ui }
                            Celda { Layout.fillWidth: true; text: filaTransaccion.modelData.sql || "—"; color: theme.ink }
                        }
                    }
                }

                // Las más lentas.
                ColumnLayout {
                    id: lentas
                    Layout.fillWidth: true
                    visible: admin.subMonitor === "lentas"
                    spacing: 2
                    readonly property var lista: admin._monitor.lentas && admin._monitor.lentas.lentas ? admin._monitor.lentas.lentas : []
                    readonly property real maximo: lentas.lista.length ? Math.max(1, lentas.lista[0].totalMs) : 1
                    RotuloSeccion { text: "LAS QUE MÁS TIEMPO SUMAN" }
                    Repeater {
                        model: lentas.lista
                        delegate: Fila {
                            id: filaLenta
                            required property var modelData
                            required property int index
                            indice: index
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 4
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 12
                                    Celda { Layout.preferredWidth: 150; text: "media " + admin.ms(filaLenta.modelData.mediaMs); color: theme.ink }
                                    Celda { Layout.preferredWidth: 120; text: Cifras.numero(filaLenta.modelData.veces) + " veces" }
                                    Celda { Layout.preferredWidth: 150; text: "total " + admin.ms(filaLenta.modelData.totalMs) }
                                    DbBarraParte { Layout.fillWidth: true; implicitHeight: 6; valor: filaLenta.modelData.totalMs; total: lentas.maximo }
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: filaLenta.modelData.sql
                                    maximumLineCount: 3
                                    elide: Text.ElideRight
                                    wrapMode: Text.WrapAnywhere
                                    color: theme.ink_dim
                                    font.pixelSize: theme.small
                                    font.family: theme.mono
                                }
                            }
                        }
                    }
                }

                // Estado y variables.
                ColumnLayout {
                    id: estado
                    Layout.fillWidth: true
                    visible: admin.subMonitor === "estado"
                    spacing: 8
                    readonly property var d: admin._monitor.estado || ({})
                    property string tipo: "variable"
                    readonly property var filtradas: {
                        var lista = estado.d.variables || [], texto = buscarVariable.text.toLowerCase(), salida = [];
                        for (var i = 0; i < lista.length && salida.length < 400; i++)
                            if (lista[i].tipo === estado.tipo && (!texto || lista[i].nombre.toLowerCase().indexOf(texto) >= 0))
                                salida.push(lista[i]);
                        return salida;
                    }
                    Flow {
                        Layout.fillWidth: true
                        spacing: 8
                        Repeater {
                            model: estado.d.resumen || []
                            delegate: Rectangle {
                                id: cifra
                                required property var modelData
                                width: 180
                                height: 58
                                radius: theme.radius
                                color: theme.surface
                                border.width: 1
                                border.color: theme.border
                                Column {
                                    x: 12
                                    anchors.verticalCenter: parent.verticalCenter
                                    width: parent.width - 24
                                    spacing: 3
                                    Text { width: parent.width; text: cifra.modelData.nombre; elide: Text.ElideRight; color: theme.ink_faint; font.pixelSize: theme.tiny; font.family: theme.ui }
                                    Text { width: parent.width; text: cifra.modelData.valor; elide: Text.ElideRight; color: theme.ink; font.pixelSize: theme.body; font.family: theme.mono; font.weight: Font.DemiBold }
                                }
                            }
                        }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        Layout.topMargin: 6
                        spacing: 8
                        FilterField { id: buscarVariable; Layout.fillWidth: true; placeholder: "buscar una variable…" }
                        Bloques {
                            visible: admin.motor === "mysql"
                            opciones: [{ id: "variable", t: "Configuración" }, { id: "estado", t: "Contadores" }]
                            valor: estado.tipo
                            onElegido: function(id) { estado.tipo = id; }
                        }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 0
                        Repeater {
                            model: estado.filtradas
                            delegate: Fila {
                                id: filaVariable
                                required property var modelData
                                required property int index
                                indice: index
                                Celda { Layout.preferredWidth: 300; text: filaVariable.modelData.nombre; color: theme.ink; elide: Text.ElideMiddle }
                                Celda {
                                    Layout.preferredWidth: 220
                                    text: filaVariable.modelData.valor + (filaVariable.modelData.unidad ? " " + filaVariable.modelData.unidad : "")
                                    elide: Text.ElideMiddle
                                }
                                Celda { Layout.fillWidth: true; text: filaVariable.modelData.ayuda; font.family: theme.ui; color: theme.ink_faint }
                            }
                        }
                    }
                }
            }

            // ═══ COMPARAR ═══
            Hoja {
                anchors.fill: parent
                visible: admin.seccion === "comparar"

                Nota {
                    text: "Qué cambiar en una base para que tenga la misma estructura que la otra (tablas, columnas, índices, "
                          + "claves foráneas y vistas). Los datos no se comparan. El guion se abre en una consulta para revisarlo: no se ejecuta solo."
                }
                Nota { visible: admin._otras.length === 0; text: "Abre otra base (o conéctate a otra) para compararla con esta."; color: theme.ink }
                GridLayout {
                    Layout.fillWidth: true
                    visible: admin._otras.length > 0
                    columns: 2
                    columnSpacing: 16
                    rowSpacing: 10
                    Nota { Layout.fillWidth: false; Layout.preferredWidth: 110; text: "Con" }
                    Bloques {
                        Layout.fillWidth: true
                        opciones: admin._otras
                        valor: admin.otra
                        onElegido: function(id) { admin.otra = id; }
                    }
                    Nota { Layout.fillWidth: false; Layout.preferredWidth: 110; text: "Cambiar" }
                    Bloques {
                        Layout.fillWidth: true
                        opciones: [{ id: true, t: "la otra, para que sea como esta" }, { id: false, t: "esta, para que sea como la otra" }]
                        valor: admin.haciaOtra
                        onElegido: function(id) { admin.haciaOtra = id; }
                    }
                }
                Resultado {
                    texto: admin._comparacion && admin._comparacion.error ? admin._comparacion.error : ""
                    mal: true
                }
                ColumnLayout {
                    id: comparacion
                    Layout.fillWidth: true
                    visible: !!admin._comparacion && !admin._comparacion.error
                    spacing: 2
                    readonly property var cambios: admin._comparacion && admin._comparacion.cambios ? admin._comparacion.cambios : []
                    Flow {
                        Layout.fillWidth: true
                        Layout.bottomMargin: 8
                        spacing: 8
                        DbPastilla { visible: !!admin._comparacion && admin._comparacion.peligro > 0; lleno: true; texto: (admin._comparacion ? admin._comparacion.peligro : 0) + " BORRAN DATOS" }
                        DbPastilla { texto: comparacion.cambios.length + (comparacion.cambios.length === 1 ? " cambio" : " cambios") }
                        DbPastilla {
                            visible: !!admin._comparacion && !!admin._comparacion.motores && admin._comparacion.motores[0] !== admin._comparacion.motores[1]
                            texto: "motores distintos: revisa los tipos"
                        }
                    }
                    RotuloSeccion { text: admin._comparacion ? "EN «" + admin._comparacion.destino + "», PARA QUE SEA COMO «" + admin._comparacion.origen + "»" : "" }
                    Nota { Layout.topMargin: 4; visible: comparacion.cambios.length === 0; text: "Tienen la misma estructura: nada que cambiar."; color: theme.ink }
                    Repeater {
                        model: comparacion.cambios
                        delegate: Fila {
                            id: filaCambio
                            required property var modelData
                            required property int index
                            indice: index
                            DbPastilla {
                                Layout.preferredWidth: 72
                                Layout.alignment: Qt.AlignTop
                                compacta: true
                                lleno: filaCambio.modelData.peligro
                                texto: filaCambio.modelData.como.toUpperCase()
                            }
                            Celda { Layout.preferredWidth: 180; Layout.alignment: Qt.AlignTop; text: filaCambio.modelData.tabla; color: theme.ink; elide: Text.ElideMiddle }
                            Text {
                                Layout.fillWidth: true
                                text: filaCambio.modelData.texto
                                wrapMode: Text.WordWrap
                                color: filaCambio.modelData.peligro ? theme.ink : theme.ink_dim
                                font.pixelSize: theme.small
                                font.family: theme.ui
                                font.weight: filaCambio.modelData.peligro ? Font.DemiBold : Font.Normal
                            }
                        }
                    }
                    RowLayout {
                        Layout.topMargin: 12
                        visible: comparacion.cambios.length > 0
                        spacing: 8
                        IconButton {
                            iconName: "code"
                            accent: true
                            text: "Abrir el guion en una consulta de «" + (admin._comparacion ? admin._comparacion.destino : "") + "»"
                            onClicked: admin.abrirGuion(admin.haciaOtra ? admin.otra : admin.ruta, admin._comparacion.script)
                        }
                    }
                }
            }
        }
    }

    // ── ventanitas ──────────────────────────────────────────────────────────
    //: Antes de algo que cuesta deshacer: el SQL que se va a ejecutar y, si es grave,
    //: escribir un nombre para confirmarlo (como al borrar sin WHERE en una consulta).
    Ventanita {
        id: pregunta
        property string mensaje: ""
        property string codigo: ""
        property string motivo: ""
        property string detalle: ""
        property string escribir: ""
        property string boton: "Aceptar"
        property var alAceptar: null
        readonly property bool vale: pregunta.escribir === "" || escrito.text === pregunta.escribir
        width: 560

        function pedir(titulo, texto, sql, motivo, escribir, boton, accion) {
            // Siete argumentos: (titulo, texto, sql, motivo|detalle, escribir, boton, accion).
            pregunta.title = titulo;
            pregunta.mensaje = texto;
            pregunta.codigo = sql || "";
            pregunta.motivo = sql ? motivo : "";
            pregunta.detalle = sql ? "" : motivo;
            pregunta.escribir = escribir || "";
            pregunta.boton = boton;
            pregunta.alAceptar = accion;
            escrito.text = "";
            pregunta.open();
            if (pregunta.escribir) escrito.forceActiveFocus();
        }
        function aceptar() {
            if (!pregunta.vale) return;
            var accion = pregunta.alAceptar;
            pregunta.close();
            if (accion) accion();
        }

        Text {
            Layout.fillWidth: true
            text: pregunta.mensaje
            wrapMode: Text.WordWrap
            color: theme.ink
            font.pixelSize: theme.body
            font.family: theme.ui
        }
        Rectangle {
            Layout.fillWidth: true
            visible: pregunta.codigo !== ""
            implicitHeight: Math.min(codigoTexto.implicitHeight + 20, 220)
            radius: theme.radius_small
            color: theme.background
            border.width: 1
            border.color: theme.border_strong
            clip: true
            Text {
                id: codigoTexto
                x: 10
                y: 10
                width: parent.width - 20
                text: pregunta.codigo
                wrapMode: Text.WrapAnywhere
                color: theme.ink
                font.pixelSize: theme.small
                font.family: theme.mono
            }
        }
        Rectangle {
            Layout.fillWidth: true
            visible: pregunta.motivo !== ""
            implicitHeight: motivoTexto.implicitHeight + 14
            radius: theme.radius_small
            color: theme.accent
            Text {
                id: motivoTexto
                x: 10
                y: 7
                width: parent.width - 20
                text: pregunta.motivo
                wrapMode: Text.WordWrap
                color: theme.ink_inverse
                font.pixelSize: theme.body
                font.family: theme.ui
                font.weight: Font.DemiBold
            }
        }
        Text {
            Layout.fillWidth: true
            visible: pregunta.detalle !== ""
            text: pregunta.detalle
            wrapMode: Text.WordWrap
            color: theme.ink_dim
            font.pixelSize: theme.small
            font.family: theme.ui
        }
        Text {
            Layout.fillWidth: true
            visible: pregunta.escribir !== ""
            text: "Escribe <b>" + pregunta.escribir + "</b> para confirmarlo."
            textFormat: Text.StyledText
            wrapMode: Text.WordWrap
            color: theme.ink_dim
            font.pixelSize: theme.small
            font.family: theme.ui
        }
        Entrada {
            id: escrito
            Layout.fillWidth: true
            visible: pregunta.escribir !== ""
            onAccepted: pregunta.aceptar()
        }

        botones: [
            Item { Layout.fillWidth: true },
            IconButton { text: "Cancelar"; onClicked: pregunta.close() },
            IconButton {
                accent: true
                text: pregunta.boton
                enabled: pregunta.vale
                onClicked: pregunta.aceptar()
            }
        ]
    }

    FolderDialog {
        id: carpetaDialogo
        title: "Dónde guardar las copias de " + admin.nombreBase
        onAccepted: admin.programar({ carpeta: app.localPath(selectedFolder.toString()) })
    }
    FileDialog {
        id: exportarDialogo
        title: "Exportar la bitácora"
        fileMode: FileDialog.SaveFile
        defaultSuffix: "csv"
        nameFilters: ["CSV para Excel (*.csv)", "JSON (*.json)"]
        onAccepted: {
            var r = empresa.exportarBitacora(selectedFile.toString(), admin._filtro());
            admin.aviso(r.error ? r.error : "Bitácora exportada: " + r.cuantas + (r.cuantas === 1 ? " apunte" : " apuntes"));
        }
    }
}
