// DbServidor.qml — el servidor de Chimera: un MariaDB propio para abrir las bases sin
// XAMPP. Instalarlo (una descarga, una vez), arrancarlo y apagarlo, sus bases, e
// importar las de XAMPP leyendo sus archivos (ver `db/importar.py`).
//
// Lo que está en marcha va en bloque invertido, como PRODUCCIÓN: se distingue sin color.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts

Flickable {
    id: panel

    //: Lo que DbApp espera de cualquier pestaña.
    property bool activa: false
    readonly property int pendientes: 0

    signal abrirBase(string id)
    signal aviso(string texto)
    //: Antes de reemplazar o borrar una base: DbApp cierra lo que tenga abierto de ella.
    signal soltarBase(string id)

    //: Ver `ui/db_servidor.py:ServidorPuente.estado`.
    property var estado: servidor.estado()
    readonly property string tarea: panel.estado.ocupado || ""
    //: Los XAMPP encontrados (ver `db/importar.py:describir`) y una carpeta elegida a mano.
    property var origenes: []
    property int origenElegido: 0
    property var carpetaPropia: null
    readonly property var origen: panel.carpetaPropia ? panel.carpetaPropia
                                  : panel.origenes.length ? panel.origenes[Math.min(panel.origenElegido, panel.origenes.length - 1)]
                                  : null
    //: {carpeta: true} de las bases elegidas para importar.
    property var elegidas: ({})
    property var resultados: []
    property string como: ""
    property bool pideClave: false
    property string avanceTexto: ""
    property real avanceHecho: 0
    property real avanceTotal: 0
    property string error: ""
    //: Lo que pidió «Abrir con Chimera» desde una conexión a XAMPP: se importa (tras instalar) y se abre.
    property var pendiente: null
    property var _ultimoPedido: null
    property bool _abrirAlTerminar: false
    property bool verRegistro: false
    property var lineas: []
    property bool verClave: false

    readonly property var _tareas: ({ instalar: "Instalando", arrancar: "Arrancando", apagar: "Apagando",
                                      importar: "Importando", crearBase: "Creando la base",
                                      borrarBase: "Borrando la base", refrescar: "Leyendo sus bases" })

    function recargar() {
        panel.estado = servidor.estado();
        panel.origenes = servidor.origenes();
        if (panel.carpetaPropia) panel.carpetaPropia = servidor.describirCarpeta(panel.carpetaPropia.datos);
        if (panel.verRegistro) panel.lineas = servidor.registro();
    }
    Component.onCompleted: {
        panel.recargar();
        if (panel.estado.enMarcha) servidor.refrescar();
    }
    onActivaChanged: if (panel.activa) panel.recargar()
    Shortcut {
        sequence: "F5"
        enabled: panel.activa && !panel.tarea
        onActivated: { panel.recargar(); servidor.refrescar(); }
    }

    function _numero(n) { return Number(n).toLocaleString(Qt.locale("es_CO"), "f", 0); }
    //: «2026-09-25T18:40:12» → «25/09 18:40».
    function _fecha(iso) {
        var m = /^(\d+)-(\d+)-(\d+)T(\d+):(\d+)/.exec(iso || "");
        return m ? m[3] + "/" + m[2] + " " + m[4] + ":" + m[5] : "";
    }
    function enChimera(nombre) {
        var bases = panel.estado.bases || [];
        for (var i = 0; i < bases.length; i++) if (bases[i].nombre.toLowerCase() === nombre.toLowerCase()) return true;
        return false;
    }
    readonly property var _carpetasElegidas: {
        if (!panel.origen || !panel.origen.bases) return [];
        return panel.origen.bases.filter(function(b) { return !!panel.elegidas[b.carpeta]; });
    }
    function elegirTodas(si) {
        var nuevas = {};
        if (si && panel.origen && panel.origen.bases)
            panel.origen.bases.forEach(function(b) { nuevas[b.carpeta] = true; });
        panel.elegidas = nuevas;
    }
    function alternar(carpeta) {
        var nuevas = Object.assign({}, panel.elegidas);
        nuevas[carpeta] = !nuevas[carpeta];
        panel.elegidas = nuevas;
    }

    // ── importar ──
    function importarElegidas() {
        if (!panel.origen || panel._carpetasElegidas.length === 0) return;
        panel._importar(panel.origen, panel._carpetasElegidas.map(function(b) { return b.carpeta; }),
                        panel._carpetasElegidas.map(function(b) { return b.nombre; }), reemplazar.checked, false);
    }
    function _importar(origen, carpetas, nombres, reemplazo, abrir) {
        // Las que se van a reemplazar dejan de estar abiertas antes (su base se borra y se rehace).
        if (reemplazo) nombres.forEach(function(n) { if (panel.enChimera(n)) panel.soltarBase(servidor.idDe(n)); });
        panel.error = "";
        panel.resultados = [];
        panel._abrirAlTerminar = abrir;
        panel._ultimoPedido = { origen: origen, carpetas: carpetas, nombres: nombres, reemplazo: reemplazo, abrir: abrir };
        if (!servidor.importar(origen, carpetas, reemplazo, claveXampp.text, panel.pideClave))
            panel.aviso("El servidor está ocupado: espera a que termine lo que está haciendo.");
    }
    function reintentar() {
        var p = panel._ultimoPedido;
        if (p) panel._importar(p.origen, p.carpetas, p.nombres, p.reemplazo, p.abrir);
    }
    //: «Abrir con Chimera» desde una conexión a XAMPP apagado (ver `DbApp.abrirConChimera`).
    function importarYAbrir(origen, base) {
        panel.pendiente = { origen: origen, base: base };
        if (panel.estado.creado && !panel.tarea) panel._seguirPendiente();
    }
    function _seguirPendiente() {
        var p = panel.pendiente;
        panel.pendiente = null;
        if (p) panel._importar(p.origen, [p.base], [p.base], false, true);
    }

    Connections {
        target: servidor
        function onEstadoCambio(e) { panel.estado = e; }
        function onAvance(tarea, texto, hecho, total) {
            panel.avanceTexto = texto;
            panel.avanceHecho = hecho;
            panel.avanceTotal = total;
        }
        function onTerminado(que, r) {
            panel.avanceTexto = "";
            panel.avanceHecho = 0;
            panel.avanceTotal = 0;
            panel.origenes = servidor.origenes();
            if (panel.carpetaPropia) panel.carpetaPropia = servidor.describirCarpeta(panel.carpetaPropia.datos);
            if (panel.verRegistro) panel.lineas = servidor.registro();
            if (!r.ok) {
                panel.error = r.cancelada ? "" : r.error;
                if (r.cancelada) panel.aviso("Cancelado: no ha cambiado nada.");
                if (que === "importar") panel.pideClave = !!r.pideClave;
                return;
            }
            panel.error = "";
            if (que === "instalar") {
                panel.aviso("El servidor de Chimera está en marcha.");
                if (panel.pendiente) panel._seguirPendiente();
            } else if (que === "importar") {
                panel.resultados = r.resultados;
                panel.como = r.como;
                panel.pideClave = false;
                claveXampp.text = "";
                panel.elegidas = ({});
                var hechas = r.resultados.filter(function(x) { return x.ok; });
                if (panel._abrirAlTerminar && hechas.length) panel.abrirBase(servidor.idDe(hechas[0].destino));
                else if (!panel._abrirAlTerminar) panel.aviso(hechas.length + (hechas.length === 1 ? " base importada." : " bases importadas."));
                // La que se pidió abrir y no se pudo: el porqué, arriba y claro.
                if (panel._abrirAlTerminar && !hechas.length && r.resultados.length) panel.error = r.resultados[0].error;
            } else if (que === "crearBase") {
                panel.abrirBase(servidor.idDe(r.nombre));
            } else if (que === "borrarBase") {
                panel.aviso("«" + r.nombre + "» borrada; su copia quedó en " + app.rutaNativa(r.copia));
            }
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
            font.letterSpacing: parent.lleno ? 1 : 0
        }
    }
    component Parrafo: Text {
        Layout.fillWidth: true
        wrapMode: Text.WordWrap
        color: theme.ink_dim
        font.pixelSize: theme.small
        font.family: theme.ui
        textFormat: Text.StyledText
    }
    component Entrada: TextField {
        color: theme.ink
        placeholderTextColor: theme.ink_faint
        selectByMouse: true
        font.family: theme.ui
        font.pixelSize: theme.body
        leftPadding: 10
        implicitHeight: 30
        background: Rectangle {
            radius: theme.radius_small
            color: theme.background
            border.width: 1
            border.color: parent.activeFocus ? theme.accent : theme.border_strong
        }
    }
    //: Una fila «rótulo · valor · copiar» de los datos de conexión.
    component Dato: RowLayout {
        property string rotulo: ""
        property string valor: ""
        property string mostrado: valor
        Layout.fillWidth: true
        spacing: 12
        Text {
            Layout.preferredWidth: 110
            text: parent.rotulo
            color: theme.ink_dim
            font.pixelSize: theme.small
            font.family: theme.ui
        }
        Text {
            Layout.fillWidth: true
            text: parent.mostrado
            elide: Text.ElideMiddle
            color: theme.ink
            font.pixelSize: theme.small
            font.family: theme.mono
        }
        IconButton {
            iconName: "copy"
            quiet: true
            iconSize: 13
            tip: "Copiar"
            onClicked: { app.copyText(parent.valor); panel.aviso(parent.rotulo + " copiado"); }
        }
    }

    ColumnLayout {
        id: cuerpo
        x: 28
        y: 24
        width: Math.min(panel.width - 56, 980)
        spacing: 24

        // ── cabecera ──
        RowLayout {
            Layout.fillWidth: true
            spacing: 14
            Rectangle {
                Layout.preferredWidth: 40
                Layout.preferredHeight: 40
                radius: theme.radius
                color: panel.estado.enMarcha ? theme.accent : theme.surface
                border.width: panel.estado.enMarcha ? 0 : 1
                border.color: theme.border_strong
                Icon { anchors.centerIn: parent; name: "database"; size: 22; tint: panel.estado.enMarcha ? theme.ink_inverse : theme.ink }
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 3
                Text {
                    text: "Servidor de Chimera"
                    color: theme.ink
                    font.pixelSize: theme.title
                    font.family: theme.ui
                    font.weight: Font.DemiBold
                }
                Text {
                    Layout.fillWidth: true
                    text: !panel.estado.creado ? "Un MariaDB propio para abrir tus bases de MySQL sin XAMPP"
                          : "MariaDB " + panel.estado.version + "  ·  " + panel.estado.host + ":" + panel.estado.puerto
                            + "  ·  " + (panel.estado.enMarcha ? "en marcha" : "apagado")
                    elide: Text.ElideRight
                    color: theme.ink_faint
                    font.pixelSize: theme.body
                    font.family: theme.ui
                }
            }
            IconButton {
                visible: panel.estado.creado
                enabled: !panel.tarea
                accent: !panel.estado.enMarcha
                iconName: panel.estado.enMarcha ? "stop" : "run"
                text: panel.estado.enMarcha ? "Apagar" : "Arrancar"
                onClicked: panel.estado.enMarcha ? servidor.apagar() : servidor.arrancar()
            }
            IconButton {
                visible: panel.estado.creado
                enabled: !panel.tarea
                iconName: "refresh"
                tip: "Volver a mirar  (F5)"
                onClicked: { panel.recargar(); servidor.refrescar(); }
            }
        }

        Flow {
            Layout.fillWidth: true
            visible: panel.estado.creado
            spacing: 8
            Pastilla { lleno: panel.estado.enMarcha; texto: panel.estado.enMarcha ? "EN MARCHA" : "APAGADO" }
            Pastilla {
                readonly property int n: (panel.estado.bases || []).length
                texto: n + (n === 1 ? " base" : " bases")
            }
            Pastilla { texto: "sólo este equipo (" + panel.estado.host + ")" }
            Pastilla { texto: "no usa XAMPP" }
        }

        // ── lo que está haciendo ──
        ColumnLayout {
            Layout.fillWidth: true
            visible: panel.tarea !== ""
            spacing: 8
            RowLayout {
                Layout.fillWidth: true
                spacing: 12
                Text {
                    Layout.fillWidth: true
                    text: panel.avanceTexto || (panel._tareas[panel.tarea] || "Trabajando") + "…"
                    elide: Text.ElideMiddle
                    color: theme.ink
                    font.pixelSize: theme.body
                    font.family: theme.ui
                }
                Text {
                    visible: panel.avanceTotal > 0
                    text: Math.floor(100 * Math.min(1, panel.avanceHecho / Math.max(panel.avanceTotal, 1e-9))) + " %"
                    color: theme.ink_dim
                    font.pixelSize: theme.small
                    font.family: theme.mono
                }
                IconButton {
                    visible: panel.tarea === "instalar" || panel.tarea === "importar"
                    iconName: "stop"
                    text: "Cancelar"
                    onClicked: servidor.cancelar()
                }
            }
            Rectangle {
                Layout.fillWidth: true
                implicitHeight: 4
                radius: 2
                color: theme.border
                clip: true
                Rectangle {
                    visible: panel.avanceTotal > 0
                    width: parent.width * Math.min(1, panel.avanceHecho / Math.max(panel.avanceTotal, 1e-9))
                    height: parent.height
                    radius: 2
                    color: theme.ink
                }
                // Sin medida (arrancar, crear): un tramo que va y viene.
                Rectangle {
                    id: vaiven
                    visible: panel.avanceTotal <= 0
                    width: parent.width * 0.25
                    height: parent.height
                    radius: 2
                    color: theme.ink_dim
                    NumberAnimation on x {
                        running: vaiven.visible
                        loops: Animation.Infinite
                        from: -vaiven.width
                        to: vaiven.parent ? vaiven.parent.width : 0
                        duration: 1300
                    }
                }
            }
        }

        // El último fallo, arriba y en bloque invertido: no se pasa por alto.
        Rectangle {
            Layout.fillWidth: true
            visible: panel.error !== "" && panel.tarea === ""
            implicitHeight: errorTexto.implicitHeight + 20
            radius: theme.radius_small
            color: theme.accent
            Text {
                id: errorTexto
                x: 12
                y: 10
                width: parent.width - 24
                text: panel.error
                wrapMode: Text.WordWrap
                color: theme.ink_inverse
                font.pixelSize: theme.small
                font.family: theme.ui
                font.weight: Font.DemiBold
            }
        }

        // ── instalar ──
        ColumnLayout {
            Layout.fillWidth: true
            visible: !panel.estado.creado
            spacing: 10
            RotuloSeccion { text: panel.estado.motor ? "CREAR EL SERVIDOR" : "INSTALAR EL SERVIDOR" }
            Parrafo {
                visible: !panel.estado.windows
                text: "El servidor propio sólo está para Windows."
            }
            Parrafo {
                visible: panel.estado.windows
                text: panel.estado.motor
                      ? "El motor ya está descargado. Falta crear sus datos (unos segundos) y arrancarlo."
                      : "Chimera trae su propio servidor: <b>MariaDB " + panel.estado.version + "</b>, la versión de soporte largo, "
                        + "el mismo motor que XAMPP. Se descarga una sola vez de mariadb.org (" + panel.estado.descargaTexto
                        + "), se comprueba que llega intacto y queda en " + app.rutaNativa(panel.estado.carpeta) + "."
            }
            Parrafo {
                visible: panel.estado.windows
                text: "Sólo acepta conexiones de este equipo. Su usuario root lleva una contraseña que Chimera genera y "
                      + "guarda en el Administrador de credenciales de Windows: no hay que escribirla nunca."
            }
            Parrafo {
                visible: !!panel.pendiente
                color: theme.ink
                font.weight: Font.DemiBold
                text: panel.pendiente ? "Después se importará «" + panel.pendiente.base + "» de XAMPP y se abrirá." : ""
            }
            RowLayout {
                visible: panel.estado.windows
                spacing: 12
                Text {
                    Layout.preferredWidth: 110
                    text: "Puerto"
                    color: theme.ink_dim
                    font.pixelSize: theme.small
                    font.family: theme.ui
                }
                Entrada {
                    id: puertoNuevo
                    Layout.preferredWidth: 90
                    text: String(panel.estado.puerto || 3307)
                    validator: IntValidator { bottom: 1024; top: 65535 }
                }
                Text {
                    Layout.fillWidth: true
                    text: "XAMPP usa el 3306: los dos pueden estar en marcha a la vez."
                    elide: Text.ElideRight
                    color: theme.ink_faint
                    font.pixelSize: theme.small
                    font.family: theme.ui
                }
            }
            RowLayout {
                visible: panel.estado.windows
                spacing: 8
                IconButton {
                    accent: true
                    enabled: !panel.tarea
                    iconName: "save"
                    text: panel.estado.motor ? "Crear y arrancar" : "Descargar e instalar  (" + panel.estado.descargaTexto + ")"
                    onClicked: servidor.instalar(parseInt(puertoNuevo.text) || 0)
                }
                IconButton {
                    visible: !panel.estado.motor
                    enabled: !panel.tarea
                    text: "¿Sin internet? Elegir el zip…"
                    onClicked: zipDialogo.open()
                }
            }
        }

        // ── sus bases ──
        ColumnLayout {
            Layout.fillWidth: true
            visible: panel.estado.creado
            spacing: 2
            RowLayout {
                Layout.fillWidth: true
                RotuloSeccion { text: "SUS BASES"; Layout.fillWidth: true }
                IconButton {
                    iconName: "plus"
                    text: "Nueva base"
                    enabled: !panel.tarea
                    onClicked: nuevaVentana.abrir()
                }
            }
            Parrafo {
                visible: (panel.estado.bases || []).length === 0
                Layout.topMargin: 6
                text: "Todavía no tiene ninguna: impórtalas de XAMPP (aquí debajo) o crea una."
            }
            Repeater {
                model: panel.estado.bases || []
                delegate: Rectangle {
                    id: filaBase
                    required property var modelData
                    required property int index
                    readonly property var importada: (panel.estado.importadas || {})[modelData.nombre]
                    Layout.fillWidth: true
                    implicitHeight: theme.db_arbol_base || 32
                    radius: theme.radius_small
                    color: filaBaseRaton.containsMouse ? theme.raised : index % 2 ? Qt.alpha(theme.ink, 0.02) : "transparent"
                    MouseArea {
                        id: filaBaseRaton
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: panel.abrirBase(filaBase.modelData.id)
                    }
                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 10
                        anchors.rightMargin: 4
                        spacing: 14
                        Icon { name: "database"; size: 14; tint: theme.ink_dim }
                        Text {
                            Layout.preferredWidth: 220
                            text: filaBase.modelData.nombre
                            elide: Text.ElideMiddle
                            color: theme.ink
                            font.underline: filaBaseRaton.containsMouse
                            font.pixelSize: theme.small
                            font.family: theme.mono
                        }
                        Text {
                            Layout.preferredWidth: 80
                            text: filaBase.modelData.tablas + (filaBase.modelData.tablas === 1 ? " tabla" : " tablas")
                            color: theme.ink_dim
                            font.pixelSize: theme.small
                            font.family: theme.ui
                        }
                        Text {
                            Layout.preferredWidth: 70
                            horizontalAlignment: Text.AlignRight
                            text: filaBase.modelData.tamanoTexto
                            color: theme.ink_dim
                            font.pixelSize: theme.small
                            font.family: theme.mono
                        }
                        Text {
                            Layout.fillWidth: true
                            text: filaBase.importada ? "importada " + panel._fecha(filaBase.importada.fecha) + " de " + filaBase.importada.origen : ""
                            elide: Text.ElideMiddle
                            color: theme.ink_faint
                            font.pixelSize: theme.tiny
                            font.family: theme.ui
                        }
                        IconButton {
                            iconName: "trash"
                            quiet: true
                            iconSize: 13
                            enabled: !panel.tarea
                            opacity: filaBaseRaton.containsMouse || hovered ? 1 : 0
                            tip: "Borrar la base (antes se guarda una copia)"
                            onClicked: borrarVentana.pedir(filaBase.modelData.nombre)
                        }
                    }
                }
            }
        }

        // ── importar de XAMPP ──
        ColumnLayout {
            Layout.fillWidth: true
            visible: panel.estado.creado || !!panel.origen
            spacing: 8
            RowLayout {
                Layout.fillWidth: true
                RotuloSeccion { text: "IMPORTAR DE XAMPP"; Layout.fillWidth: true }
                IconButton {
                    iconName: "folder"
                    text: "Otra carpeta de datos…"
                    enabled: !panel.tarea
                    onClicked: carpetaDialogo.open()
                }
            }
            Parrafo {
                text: "Chimera lee los archivos de XAMPP sin arrancarlo ni abrir su panel: los copia, los abre con su "
                      + "propio motor y trae las bases elegidas a este servidor. Los archivos de XAMPP no se tocan."
            }
            Parrafo {
                visible: !panel.origen
                color: theme.ink
                text: "No se encontró XAMPP en C:\\xampp (ni en D:, E: o F:). Si lo tienes en otro sitio, o tienes la "
                      + "carpeta de datos copiada de otro equipo, elígela con «Otra carpeta de datos…» (es la que tiene "
                      + "dentro la carpeta <b>mysql</b>)."
            }
            // De dónde: si hay más de un XAMPP (o una carpeta elegida), bloques como el motor de una conexión.
            Row {
                visible: panel.origenes.length + (panel.carpetaPropia ? 1 : 0) > 1
                spacing: 6
                Repeater {
                    model: panel.origenes.concat(panel.carpetaPropia ? [panel.carpetaPropia] : [])
                    delegate: Rectangle {
                        required property var modelData
                        required property int index
                        readonly property bool elegido: panel.carpetaPropia ? index === panel.origenes.length
                                                                            : index === panel.origenElegido
                        width: origenTexto.implicitWidth + 24
                        height: 28
                        radius: theme.radius_small
                        color: elegido ? theme.accent : origenRaton.containsMouse ? theme.raised : "transparent"
                        border.width: elegido ? 0 : 1
                        border.color: theme.border_strong
                        Text {
                            id: origenTexto
                            anchors.centerIn: parent
                            text: app.rutaNativa(modelData.carpeta || modelData.datos)
                            color: parent.elegido ? theme.ink_inverse : theme.ink_dim
                            font.pixelSize: theme.small
                            font.family: theme.ui
                        }
                        MouseArea {
                            id: origenRaton
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                if (index < panel.origenes.length) { panel.carpetaPropia = null; panel.origenElegido = index; }
                                panel.elegidas = ({});
                            }
                        }
                    }
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                visible: !!panel.origen
                spacing: 2
                Text {
                    Layout.fillWidth: true
                    text: panel.origen ? (panel.origen.ok === false ? panel.origen.error
                                          : panel.origen.nombre + "  ·  " + app.rutaNativa(panel.origen.datos) + "  ·  " + panel.origen.lectura)
                                       : ""
                    wrapMode: Text.WordWrap
                    color: panel.origen && panel.origen.ok === false ? theme.ink : theme.ink_faint
                    font.pixelSize: theme.small
                    font.family: theme.ui
                }
                RowLayout {
                    visible: !!panel.origen && !!panel.origen.bases && panel.origen.bases.length > 0
                    Layout.topMargin: 6
                    spacing: 6
                    IconButton { text: "Todas"; quiet: true; onClicked: panel.elegirTodas(true) }
                    IconButton { text: "Ninguna"; quiet: true; onClicked: panel.elegirTodas(false) }
                }
                Repeater {
                    model: panel.origen && panel.origen.bases ? panel.origen.bases : []
                    delegate: Rectangle {
                        id: filaXampp
                        required property var modelData
                        required property int index
                        readonly property bool yaEsta: panel.enChimera(modelData.nombre)
                        Layout.fillWidth: true
                        implicitHeight: 30
                        radius: theme.radius_small
                        color: filaXamppRaton.containsMouse ? theme.raised : "transparent"
                        MouseArea {
                            id: filaXamppRaton
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: panel.alternar(filaXampp.modelData.carpeta)
                        }
                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 6
                            anchors.rightMargin: 8
                            spacing: 12
                            Casilla {
                                checked: !!panel.elegidas[filaXampp.modelData.carpeta]
                                // El clic la cambia y rompe el enlace: se vuelve a atar a la selección.
                                onClicked: {
                                    panel.alternar(filaXampp.modelData.carpeta);
                                    checked = Qt.binding(function() { return !!panel.elegidas[filaXampp.modelData.carpeta]; });
                                }
                            }
                            Text {
                                Layout.preferredWidth: 220
                                text: filaXampp.modelData.nombre
                                elide: Text.ElideMiddle
                                color: theme.ink
                                font.pixelSize: theme.small
                                font.family: theme.mono
                            }
                            Text {
                                Layout.preferredWidth: 80
                                text: filaXampp.modelData.tablas + (filaXampp.modelData.tablas === 1 ? " tabla" : " tablas")
                                color: theme.ink_dim
                                font.pixelSize: theme.small
                                font.family: theme.ui
                            }
                            Text {
                                Layout.preferredWidth: 70
                                horizontalAlignment: Text.AlignRight
                                text: filaXampp.modelData.tamanoTexto
                                color: theme.ink_dim
                                font.pixelSize: theme.small
                                font.family: theme.mono
                            }
                            Item { Layout.fillWidth: true }
                            Pastilla { visible: filaXampp.yaEsta; texto: "YA EN CHIMERA" }
                        }
                    }
                }
                Casilla {
                    id: reemplazar
                    visible: !!panel.origen && !!panel.origen.bases && panel.origen.bases.length > 0
                    Layout.topMargin: 6
                    text: "Reemplazar las que ya estén en Chimera (antes se guarda una copia de cada una)"
                }
                // XAMPP en marcha y su root con contraseña: se pide aquí y se reintenta.
                RowLayout {
                    visible: panel.pideClave
                    Layout.fillWidth: true
                    spacing: 12
                    Text {
                        Layout.preferredWidth: 180
                        text: "Contraseña del root de XAMPP"
                        color: theme.ink
                        font.pixelSize: theme.small
                        font.family: theme.ui
                    }
                    Entrada {
                        id: claveXampp
                        Layout.fillWidth: true
                        echoMode: TextInput.Password
                        onAccepted: panel.reintentar()
                    }
                    IconButton { text: "Reintentar"; enabled: !panel.tarea; onClicked: panel.reintentar() }
                }
                RowLayout {
                    visible: !!panel.origen && !!panel.origen.bases && panel.origen.bases.length > 0
                    Layout.topMargin: 6
                    spacing: 8
                    IconButton {
                        accent: true
                        iconName: "database"
                        enabled: !panel.tarea && panel._carpetasElegidas.length > 0 && !!panel.origen && panel.origen.ok !== false
                        text: panel._carpetasElegidas.length === 0 ? "Elige qué bases importar"
                              : "Importar " + panel._carpetasElegidas.length + (panel._carpetasElegidas.length === 1 ? " base" : " bases")
                        onClicked: panel.estado.creado ? panel.importarElegidas()
                                                       : panel.aviso("Primero instala el servidor de Chimera (arriba).")
                    }
                }
            }

            // Lo que pasó con cada una.
            ColumnLayout {
                Layout.fillWidth: true
                visible: panel.resultados.length > 0
                spacing: 2
                Text {
                    Layout.fillWidth: true
                    Layout.topMargin: 6
                    text: panel.como ? "Última importación: " + panel.como + "." : ""
                    color: theme.ink_faint
                    font.pixelSize: theme.small
                    font.family: theme.ui
                }
                Repeater {
                    model: panel.resultados
                    delegate: ColumnLayout {
                        id: resultado
                        required property var modelData
                        Layout.fillWidth: true
                        spacing: 2
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 12
                            Pastilla {
                                Layout.preferredWidth: 96
                                lleno: !resultado.modelData.ok && !resultado.modelData.omitida
                                texto: resultado.modelData.ok ? (resultado.modelData.avisos.length ? "CON AVISOS" : "IMPORTADA")
                                       : resultado.modelData.omitida ? "OMITIDA" : "FALLÓ"
                            }
                            Text {
                                Layout.preferredWidth: 200
                                text: resultado.modelData.destino
                                elide: Text.ElideMiddle
                                color: theme.ink
                                font.pixelSize: theme.small
                                font.family: theme.mono
                            }
                            Text {
                                Layout.fillWidth: true
                                text: resultado.modelData.ok
                                      ? resultado.modelData.cuenta.tablas + " tablas, " + resultado.modelData.cuenta.vistas + " vistas, "
                                        + resultado.modelData.cuenta.rutinas + " rutinas, " + resultado.modelData.cuenta.disparadores + " disparadores"
                                      : resultado.modelData.error
                                wrapMode: Text.WordWrap
                                color: theme.ink_dim
                                font.pixelSize: theme.small
                                font.family: theme.ui
                            }
                            IconButton {
                                visible: resultado.modelData.ok
                                text: "Abrir"
                                onClicked: panel.abrirBase(servidor.idDe(resultado.modelData.destino))
                            }
                        }
                        Repeater {
                            model: resultado.modelData.avisos
                            delegate: Text {
                                required property string modelData
                                Layout.fillWidth: true
                                Layout.leftMargin: 108
                                text: modelData
                                wrapMode: Text.WrapAnywhere
                                color: theme.ink_dim
                                font.pixelSize: theme.tiny
                                font.family: theme.mono
                            }
                        }
                    }
                }
            }
        }

        // ── usarlo desde otros programas ──
        ColumnLayout {
            id: deFuera
            Layout.fillWidth: true
            visible: panel.estado.creado
            spacing: 4
            readonly property var datos: panel.estado.creado ? servidor.datosConexion() : ({})
            RotuloSeccion { text: "USARLO DESDE OTROS PROGRAMAS" }
            Parrafo {
                Layout.bottomMargin: 4
                text: "Una app PHP o cualquier cliente de MySQL de este equipo puede conectarse con estos datos."
            }
            Dato { rotulo: "Servidor"; valor: deFuera.datos.host || "" }
            Dato { rotulo: "Puerto"; valor: String(deFuera.datos.puerto || "") }
            Dato { rotulo: "Usuario"; valor: deFuera.datos.usuario || "" }
            RowLayout {
                Layout.fillWidth: true
                Dato {
                    rotulo: "Contraseña"
                    valor: deFuera.datos.clave || ""
                    mostrado: panel.verClave ? valor : "••••••••••••"
                }
                IconButton {
                    iconName: "eye"
                    quiet: true
                    iconSize: 13
                    active: panel.verClave
                    tip: panel.verClave ? "Ocultarla" : "Verla"
                    onClicked: panel.verClave = !panel.verClave
                }
            }
        }

        // ── ajustes ──
        ColumnLayout {
            Layout.fillWidth: true
            visible: panel.estado.creado
            spacing: 8
            RotuloSeccion { text: "AJUSTES" }
            Casilla {
                checked: !!panel.estado.apagarAlSalir
                text: "Apagarlo al cerrar Chimera DB (si no, sigue en marcha para otros programas)"
                onClicked: {
                    servidor.setApagarAlSalir(checked);
                    checked = Qt.binding(function() { return !!panel.estado.apagarAlSalir; });
                }
            }
            RowLayout {
                spacing: 12
                Text {
                    Layout.preferredWidth: 110
                    text: "Puerto"
                    color: theme.ink_dim
                    font.pixelSize: theme.small
                    font.family: theme.ui
                }
                Entrada {
                    id: puertoCambio
                    Layout.preferredWidth: 90
                    enabled: !panel.estado.enMarcha && !panel.tarea
                    text: String(panel.estado.puerto || "")
                    validator: IntValidator { bottom: 1024; top: 65535 }
                    onAccepted: cambiarPuertoBoton.clicked()
                }
                IconButton {
                    id: cambiarPuertoBoton
                    text: "Cambiar"
                    enabled: !panel.estado.enMarcha && !panel.tarea && puertoCambio.text !== String(panel.estado.puerto)
                    onClicked: {
                        var fallo = servidor.cambiarPuerto(parseInt(puertoCambio.text) || 0);
                        panel.aviso(fallo || "Puerto cambiado: vale desde el próximo arranque.");
                    }
                }
                Text {
                    Layout.fillWidth: true
                    visible: panel.estado.enMarcha
                    text: "Apágalo para cambiarlo."
                    color: theme.ink_faint
                    font.pixelSize: theme.small
                    font.family: theme.ui
                }
            }
            Flow {
                Layout.fillWidth: true
                spacing: 8
                IconButton { iconName: "folder"; text: "Su carpeta"; onClicked: servidor.abrirCarpeta() }
                IconButton { iconName: "history"; text: "Copias de seguridad"; onClicked: servidor.abrirCopias() }
                IconButton {
                    iconName: "terminal"
                    text: panel.verRegistro ? "Ocultar el registro" : "Ver el registro"
                    active: panel.verRegistro
                    onClicked: {
                        panel.verRegistro = !panel.verRegistro;
                        if (panel.verRegistro) panel.lineas = servidor.registro();
                    }
                }
            }
            Rectangle {
                Layout.fillWidth: true
                visible: panel.verRegistro
                implicitHeight: Math.min(320, registroTexto.implicitHeight + 20)
                radius: theme.radius_small
                color: theme.surface
                border.width: 1
                border.color: theme.border
                clip: true
                Flickable {
                    id: registroVista
                    anchors.fill: parent
                    anchors.margins: 10
                    contentHeight: registroTexto.implicitHeight
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ThinScrollBar {}
                    // Lo último, a la vista.
                    onContentHeightChanged: contentY = Math.max(0, contentHeight - height)
                    Text {
                        id: registroTexto
                        width: registroVista.width
                        text: panel.lineas.length ? panel.lineas.join("\n") : "(vacío)"
                        wrapMode: Text.WrapAnywhere
                        color: theme.ink_dim
                        font.pixelSize: theme.tiny
                        font.family: theme.mono
                    }
                }
            }
        }
    }

    FolderDialog {
        id: carpetaDialogo
        title: "La carpeta de datos (la que tiene dentro «mysql»)"
        onAccepted: {
            panel.carpetaPropia = servidor.describirCarpeta(app.localPath(selectedFolder.toString()));
            panel.elegidas = ({});
        }
    }

    FileDialog {
        id: zipDialogo
        title: "El zip de MariaDB ya descargado"
        nameFilters: ["MariaDB para Windows (mariadb-*-winx64.zip)", "Todos los archivos (*)"]
        onAccepted: servidor.instalarDesdeZip(app.localPath(selectedFile.toString()), parseInt(puertoNuevo.text) || 0)
    }

    // Una base vacía en el servidor.
    Ventanita {
        id: nuevaVentana
        title: "Nueva base en el servidor de Chimera"
        width: 440
        function abrir() {
            nombreNueva.text = "";
            nuevaVentana.open();
            nombreNueva.forceActiveFocus();
        }
        function aceptar() {
            if (!nombreNueva.text.trim()) return;
            nuevaVentana.close();
            servidor.crearBase(nombreNueva.text.trim());
        }
        Entrada {
            id: nombreNueva
            Layout.fillWidth: true
            placeholderText: "nombre (utf8mb4)"
            font.family: theme.mono
            onAccepted: nuevaVentana.aceptar()
        }
        botones: [
            Item { Layout.fillWidth: true },
            IconButton { text: "Cancelar"; onClicked: nuevaVentana.close() },
            IconButton { accent: true; iconName: "plus"; text: "Crear"; enabled: nombreNueva.text.trim() !== ""; onClicked: nuevaVentana.aceptar() }
        ]
    }

    // Borrar una base: se escribe su nombre (como un DROP en el editor), y antes se copia.
    Ventanita {
        id: borrarVentana
        property string nombre: ""
        readonly property bool vale: escritoBorrar.text.trim().toLowerCase() === borrarVentana.nombre.toLowerCase()
        title: "Borrar «" + borrarVentana.nombre + "»"
        width: 480
        function pedir(nombre) {
            borrarVentana.nombre = nombre;
            escritoBorrar.text = "";
            borrarVentana.open();
            escritoBorrar.forceActiveFocus();
        }
        function aceptar() {
            if (!borrarVentana.vale) return;
            borrarVentana.close();
            panel.soltarBase(servidor.idDe(borrarVentana.nombre));
            servidor.borrarBase(borrarVentana.nombre);
        }
        Parrafo {
            color: theme.ink
            text: "Se borra del servidor de Chimera con todas sus tablas. Antes se guarda una copia en «Copias de "
                  + "seguridad». Escribe <b>" + borrarVentana.nombre + "</b> para confirmarlo."
        }
        Entrada {
            id: escritoBorrar
            Layout.fillWidth: true
            placeholderText: borrarVentana.nombre
            font.family: theme.mono
            onAccepted: borrarVentana.aceptar()
        }
        botones: [
            Item { Layout.fillWidth: true },
            IconButton { text: "Cancelar"; onClicked: borrarVentana.close() },
            IconButton { accent: true; iconName: "trash"; text: "Borrar"; enabled: borrarVentana.vale; onClicked: borrarVentana.aceptar() }
        ]
    }
}
