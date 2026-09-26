// DbPanorama.qml — todas las tablas de una base de un vistazo (ver `db/panorama.py`).
//
// El mapa: cada tabla es un rectángulo con el área de sus filas y más claro cuanto más
// reciente es su actividad (la fecha más nueva de sus datos, o cuándo la modificó el
// servidor). Pasar o elegir una enciende las que se relacionan con ella: por clave
// foránea o DEDUCIDAS de los nombres (`cliente_id`); también se pueden encender las que
// comparten una columna (`nombre_completo`). La lista, lo mismo ordenable. A la derecha,
// la ficha de la elegida o el resumen de la base; en una ventana estrecha, flota.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Item {
    id: pano

    property string ruta: ""
    property string nombreBase: ""
    //: «MySQL · localhost:3306/examenes» o la carpeta del archivo.
    property string detalleBase: ""
    property bool activa: false
    property var datos: null
    property bool cargando: false
    property string elegida: ""
    property string encima: ""
    property string columnaResaltada: ""
    //: «mapa» o «lista».
    property string modo: "mapa"
    property string orden: "filas"
    property string filtro: ""
    readonly property int pendientes: 0
    readonly property bool estrecha: pano.width < 760
    readonly property int fichaAncho: Math.round(Math.max(250, Math.min(340, pano.width * 0.27)))
    readonly property bool fichaVisible: !!pano.datos && !pano.datos.error && (!pano.estrecha || pano.elegida !== "")
    readonly property bool _listaAncha: pano.width - (pano.fichaVisible && !pano.estrecha ? pano.fichaAncho : 0) > 700
    //: SQLite sin `dbstat` no dice lo que ocupa cada tabla: entonces esa columna sobra.
    readonly property bool _conTamanos: !!pano.datos && !!pano.datos.resumen && pano.datos.resumen.bytes != null

    signal abrirTabla(string nombre, string vista)
    signal usos(string nombre)
    signal estudiar(string que)
    signal aviso(string texto)

    Component.onCompleted: pano.pedir()
    function pedir() {
        pano.cargando = true;
        app.panorama(pano.ruta);
    }
    Connections {
        target: app
        function onPanoramaListo(ruta, datos) {
            if (ruta !== pano.ruta) return;
            pano.cargando = false;
            pano.datos = datos;
        }
    }
    Shortcut { sequence: "F5"; enabled: pano.activa && !pano.cargando; onActivated: pano.pedir() }
    Shortcut { sequence: "Esc"; enabled: pano.activa && (pano.elegida !== "" || pano.columnaResaltada !== ""); onActivated: { pano.elegida = ""; pano.columnaResaltada = ""; } }

    // ── lo que se calcula de los datos ──
    readonly property var tablas: pano.datos && pano.datos.tablas ? pano.datos.tablas.filter(function(t) { return t.tipo === "tabla"; }) : []
    readonly property var _vecinos: {
        var v = {};
        var rels = pano.datos && pano.datos.relaciones ? pano.datos.relaciones : [];
        for (var i = 0; i < rels.length; i++) {
            var r = rels[i];
            (v[r.desde] = v[r.desde] || {})[r.hacia] = true;
            (v[r.hacia] = v[r.hacia] || {})[r.desde] = true;
        }
        return v;
    }
    //: Lo encendido: la de encima (o la elegida) y sus relacionadas, o las de una columna en común.
    readonly property var _resalte: {
        var foco = pano.encima || pano.elegida;
        var s = {};
        if (foco) {
            s[foco] = true;
            var v = pano._vecinos[foco] || {};
            for (var k in v) s[k] = true;
            return s;
        }
        if (pano.columnaResaltada && pano.datos) {
            var c = pano.datos.compartidas.filter(function(x) { return x.columna === pano.columnaResaltada; })[0];
            if (c) { c.tablas.forEach(function(t) { s[t] = true; }); return s; }
        }
        return null;
    }
    function coincide(t) { return !pano.filtro || t.nombre.toLowerCase().indexOf(pano.filtro.toLowerCase()) >= 0; }
    function tabla(nombre) {
        var lista = pano.datos ? pano.datos.tablas : [];
        for (var i = 0; i < lista.length; i++) if (lista[i].nombre === nombre) return lista[i];
        return null;
    }

    // ── cómo se escribe ──
    function miles(n) { return n === null || n === undefined ? "—" : Number(n).toLocaleString(Qt.locale("es_CO"), "f", 0); }
    function tamano(b) {
        if (b === null || b === undefined) return "—";
        var u = ["B", "KB", "MB", "GB", "TB"], v = b, i = 0;
        while (v >= 1024 && i < u.length - 1) { v /= 1024; i++; }
        return (i === 0 || v >= 100 ? String(Math.round(v)) : v.toFixed(1).replace(".", ",")) + " " + u[i];
    }
    //: Lo más reciente que se sabe de una tabla: la fecha de sus datos o cuándo la modificó el servidor.
    function ultima(t) {
        var a = t.fecha ? t.fecha.valor : "", b = t.modificada || "";
        return a > b ? a : b;
    }
    function dias(iso) {
        if (!iso) return null;
        var d = new Date(iso.replace(" ", "T"));
        return isNaN(d.getTime()) ? null : Math.floor((Date.now() - d.getTime()) / 86400000);
    }
    function hace(iso) {
        var d = pano.dias(iso);
        if (d === null) return "";
        if (d < 0) return iso.substring(0, 10);
        if (d === 0) return "hoy";
        if (d === 1) return "ayer";
        if (d < 31) return "hace " + d + " días";
        if (d < 365) { var m = Math.round(d / 30); return m <= 1 ? "hace 1 mes" : "hace " + m + " meses"; }
        var a = Math.round(d / 365);
        return a <= 1 ? "hace 1 año" : "hace " + a + " años";
    }
    //: 0 vacía · 1 antes de un año (o sin fecha) · 2 este año · 3 este mes · 4 esta semana.
    function nivel(t) {
        if (t.filas === 0) return 0;
        var d = pano.dias(pano.ultima(t));
        if (d === null) return 1;
        return d <= 7 ? 4 : d <= 31 ? 3 : d <= 365 ? 2 : 1;
    }
    readonly property var _tonos: [0, 0.05, 0.12, 0.22, 0.36]
    readonly property var _nombresNivel: ["vacía", "hace más de un año o sin fecha", "este año", "este mes", "esta semana"]

    // ── el mapa: se reparte al cambiar de tamaño ──
    property var celdas: []
    function recolocar() {
        pano.celdas = app.repartir(pano.tablas.map(function(t) { return t.filas || 0; }), mapa.width, mapa.height);
    }
    Timer { id: recolocarTimer; interval: 40; onTriggered: pano.recolocar() }
    onTablasChanged: recolocarTimer.restart()

    //: La lista, ordenada por lo elegido arriba.
    readonly property var ordenada: {
        var lista = pano.datos ? pano.datos.tablas.filter(pano.coincide) : [];
        var o = pano.orden;
        return lista.slice().sort(function(a, b) {
            if (o === "nombre") return a.nombre.localeCompare(b.nombre);
            if (o === "fecha") return pano.ultima(b).localeCompare(pano.ultima(a));
            if (o === "relaciones") return (b.salientes + b.entrantes) - (a.salientes + a.entrantes);
            var x = o === "bytes" ? (a.bytes || 0) : o === "columnas" ? a.columnas : (a.filas || 0);
            var y = o === "bytes" ? (b.bytes || 0) : o === "columnas" ? b.columnas : (b.filas || 0);
            return y - x || a.nombre.localeCompare(b.nombre);
        });
    }
    readonly property real _maxFilas: Math.max(1, Math.max.apply(null, pano.tablas.map(function(t) { return t.filas || 0; }).concat([1])))

    component Cifra: Rectangle {
        property string texto: ""
        implicitWidth: cifraTexto.implicitWidth + 16
        implicitHeight: 22
        radius: 11
        color: "transparent"
        border.width: 1
        border.color: theme.border_strong
        Text {
            id: cifraTexto
            anchors.centerIn: parent
            text: parent.texto
            color: theme.ink_dim
            font.pixelSize: theme.tiny
            font.family: theme.ui
            font.weight: Font.DemiBold
        }
    }
    component Bloque: Rectangle {
        property string texto: ""
        property bool elegido: false
        signal pulsado()
        implicitWidth: bloqueTexto.implicitWidth + 18
        implicitHeight: 24
        radius: theme.radius_small
        color: elegido ? theme.accent : bloqueRaton.containsMouse ? theme.raised : "transparent"
        Text {
            id: bloqueTexto
            anchors.centerIn: parent
            text: parent.texto
            color: parent.elegido ? theme.ink_inverse : theme.ink_dim
            font.pixelSize: theme.small
            font.family: theme.ui
            font.weight: Font.DemiBold
        }
        MouseArea { id: bloqueRaton; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: parent.pulsado() }
    }
    component Titulo: Text {
        color: theme.ink_faint
        font.pixelSize: theme.tiny
        font.family: theme.ui
        font.weight: Font.DemiBold
        font.letterSpacing: 1
        topPadding: 6
    }
    //: Un título de la lista: pulsarlo la ordena por él.
    component Columna: Text {
        property string clave: ""
        color: pano.orden === clave ? theme.ink : theme.ink_faint
        font.pixelSize: theme.tiny
        font.family: theme.ui
        font.weight: Font.DemiBold
        font.letterSpacing: 0.6
        elide: Text.ElideRight
        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: parent.pulsar() }
        function pulsar() { pano.orden = clave; }
    }
    component Enlace: Text {
        signal pulsado()
        color: enlaceRaton.containsMouse ? theme.ink : theme.ink_dim
        font.pixelSize: theme.small
        font.family: theme.mono
        font.underline: enlaceRaton.containsMouse
        elide: Text.ElideRight
        MouseArea { id: enlaceRaton; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: parent.pulsado() }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // ── la barra: la base y sus cifras ──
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
                    text: pano.nombreBase
                    color: theme.ink
                    font.pixelSize: theme.body
                    font.family: theme.ui
                    font.weight: Font.DemiBold
                }
                Text {
                    Layout.maximumWidth: 240
                    visible: pano.width > 980
                    text: pano.detalleBase
                    elide: Text.ElideMiddle
                    color: theme.ink_faint
                    font.pixelSize: theme.small
                    font.family: theme.ui
                }
                Row {
                    visible: !!pano.datos && !pano.datos.error && pano.width > 640
                    spacing: 6
                    Cifra { texto: pano.datos && pano.datos.resumen ? pano.datos.resumen.tablas + " tablas" : "" }
                    Cifra {
                        texto: pano.datos && pano.datos.resumen
                               ? (pano.datos.resumen.aproximadas ? "≈ " : "") + pano.miles(pano.datos.resumen.filas) + " filas" : ""
                    }
                    Cifra {
                        visible: pano.width > 860 && !!pano.datos && !!pano.datos.resumen && pano.datos.resumen.bytes != null
                        texto: pano.datos && pano.datos.resumen ? pano.tamano(pano.datos.resumen.bytes) : ""
                    }
                    Cifra {
                        visible: pano.width > 760
                        texto: pano.datos && pano.datos.resumen
                               ? (pano.datos.resumen.declaradas + pano.datos.resumen.deducidas) + " relaciones" : ""
                    }
                }
                Item { Layout.fillWidth: true }
                Row {
                    spacing: 2
                    Bloque { texto: "Mapa"; elegido: pano.modo === "mapa"; onPulsado: pano.modo = "mapa" }
                    Bloque { texto: "Lista"; elegido: pano.modo === "lista"; onPulsado: pano.modo = "lista" }
                }
                FilterField {
                    Layout.fillWidth: true
                    Layout.maximumWidth: 220
                    Layout.minimumWidth: 90
                    compact: true
                    escLimpia: true
                    placeholder: "buscar una tabla…"
                    onTextChanged: pano.filtro = text
                }
                IconButton {
                    quiet: true
                    iconName: "refresh"
                    iconSize: 14
                    tip: "Volver a medir  (F5)"
                    enabled: !pano.cargando
                    onClicked: pano.pedir()
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            // ── el mapa o la lista ──
            Item {
                Layout.fillWidth: true
                Layout.fillHeight: true

                Text {
                    anchors.centerIn: parent
                    visible: pano.cargando && !pano.datos || (!!pano.datos && !!pano.datos.error)
                    width: Math.min(parent.width - 40, 520)
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    text: pano.cargando && !pano.datos ? "Midiendo las tablas de «" + pano.nombreBase + "»…"
                          : pano.datos && pano.datos.error ? pano.datos.error : ""
                    color: theme.ink_dim
                    font.pixelSize: theme.body
                    font.family: theme.ui
                }

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 10
                    visible: pano.modo === "mapa" && !!pano.datos && !pano.datos.error
                    spacing: 8

                    Item {
                        id: mapa
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        onWidthChanged: recolocarTimer.restart()
                        onHeightChanged: recolocarTimer.restart()

                        // Un clic en el fondo suelta lo elegido.
                        MouseArea { anchors.fill: parent; onClicked: { pano.elegida = ""; pano.columnaResaltada = ""; } }

                        Repeater {
                            model: pano.tablas
                            delegate: Item {
                                id: celda
                                required property var modelData
                                required property int index
                                readonly property var r: pano.celdas[celda.index] || [0, 0, 0, 0]
                                readonly property bool elegida: pano.elegida === modelData.nombre
                                readonly property bool encendida: !!pano._resalte && !!pano._resalte[modelData.nombre]
                                readonly property bool apagada: (!!pano._resalte && !celda.encendida) || !pano.coincide(modelData)
                                readonly property int nivel: pano.nivel(modelData)
                                x: r[0] + 1
                                y: r[1] + 1
                                width: Math.max(0, r[2] - 2)
                                height: Math.max(0, r[3] - 2)
                                opacity: celda.apagada ? 0.3 : 1

                                Rectangle {
                                    anchors.fill: parent
                                    radius: 2
                                    color: celda.elegida ? theme.accent : theme.ink
                                    opacity: celda.elegida ? 1 : pano._tonos[celda.nivel]
                                }
                                Rectangle {
                                    anchors.fill: parent
                                    radius: 2
                                    color: "transparent"
                                    border.width: celda.encendida && !celda.elegida ? 2 : 1
                                    border.color: celda.encendida ? theme.ink : celda.nivel === 0 ? theme.border_strong : theme.border
                                }
                                Column {
                                    x: 7
                                    y: 5
                                    width: parent.width - 12
                                    height: parent.height - 8
                                    clip: true
                                    spacing: 1
                                    visible: parent.width > 34 && parent.height > 16
                                    Text {
                                        width: parent.width
                                        text: celda.modelData.nombre
                                        elide: Text.ElideRight
                                        color: celda.elegida ? theme.ink_inverse : celda.nivel === 0 ? theme.ink_dim : theme.ink
                                        font.pixelSize: celda.width > 150 && celda.height > 60 ? theme.body : theme.small
                                        font.family: theme.ui
                                        font.weight: Font.DemiBold
                                    }
                                    Text {
                                        width: parent.width
                                        visible: celda.height > 36
                                        text: pano.miles(celda.modelData.filas) + (celda.modelData.filas === 1 ? " fila" : " filas")
                                              + (pano.ultima(celda.modelData) && celda.width > 130 ? "  ·  " + pano.hace(pano.ultima(celda.modelData)) : "")
                                        elide: Text.ElideRight
                                        color: celda.elegida ? theme.ink_inverse : theme.ink_dim
                                        font.pixelSize: theme.tiny
                                        font.family: theme.ui
                                    }
                                    Text {
                                        width: parent.width
                                        elide: Text.ElideRight
                                        visible: celda.height > 54 && celda.modelData.salientes + celda.modelData.entrantes > 0
                                        text: "↔ " + (celda.modelData.salientes + celda.modelData.entrantes)
                                              + ((celda.modelData.salientes + celda.modelData.entrantes) === 1 ? " relación" : " relaciones")
                                        color: celda.elegida ? theme.ink_inverse : theme.ink_faint
                                        font.pixelSize: theme.tiny
                                        font.family: theme.ui
                                    }
                                }
                                MouseArea {
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onEntered: pano.encima = celda.modelData.nombre
                                    onExited: if (pano.encima === celda.modelData.nombre) pano.encima = ""
                                    onClicked: {
                                        pano.columnaResaltada = "";
                                        pano.elegida = pano.elegida === celda.modelData.nombre ? "" : celda.modelData.nombre;
                                    }
                                    onDoubleClicked: pano.abrirTabla(celda.modelData.nombre, "datos")
                                }
                                ToolTip.visible: pano.encima === celda.modelData.nombre && (celda.width < 110 || celda.height < 38)
                                ToolTip.delay: 300
                                ToolTip.text: celda.modelData.nombre + " · " + pano.miles(celda.modelData.filas) + " filas"
                            }
                        }
                    }

                    // Cómo se lee: el tono es la actividad; el área, las filas; el borde, lo relacionado.
                    Flow {
                        Layout.fillWidth: true
                        spacing: 12
                        Repeater {
                            model: [4, 3, 2, 1, 0]
                            delegate: Row {
                                required property int modelData
                                spacing: 5
                                Item {
                                    width: 12
                                    height: 12
                                    anchors.verticalCenter: parent.verticalCenter
                                    Rectangle { anchors.fill: parent; radius: 2; color: theme.ink; opacity: pano._tonos[modelData] }
                                    Rectangle { anchors.fill: parent; radius: 2; color: "transparent"; border.width: 1; border.color: modelData === 0 ? theme.border_strong : theme.border }
                                }
                                Text {
                                    text: pano._nombresNivel[modelData]
                                    color: theme.ink_faint
                                    font.pixelSize: theme.tiny
                                    font.family: theme.ui
                                }
                            }
                        }
                        Text {
                            text: "·  área: filas  ·  borde claro: relacionadas con la elegida  ·  doble clic: sus datos"
                            color: theme.ink_faint
                            font.pixelSize: theme.tiny
                            font.family: theme.ui
                        }
                    }
                }

                // ── la lista ──
                ColumnLayout {
                    anchors.fill: parent
                    visible: pano.modo === "lista" && !!pano.datos && !pano.datos.error
                    spacing: 0
                    Rectangle {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 28
                        color: theme.surface
                        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }
                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 14
                            anchors.rightMargin: 14
                            spacing: 10
                            Columna { Layout.fillWidth: true; clave: "nombre"; text: "TABLA" }
                            Columna { Layout.preferredWidth: 150; clave: "filas"; text: "FILAS" }
                            Columna { Layout.preferredWidth: 70; visible: pano._listaAncha && pano._conTamanos; clave: "bytes"; text: "TAMAÑO" }
                            Columna { Layout.preferredWidth: 50; visible: pano._listaAncha; clave: "columnas"; text: "COLS." }
                            Columna { Layout.preferredWidth: 80; clave: "relaciones"; text: "RELACIONES" }
                            Columna { Layout.preferredWidth: 150; clave: "fecha"; text: "ÚLTIMA ACTIVIDAD" }
                        }
                    }
                    ListView {
                        id: lista
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        boundsBehavior: Flickable.StopAtBounds
                        model: pano.ordenada
                        ScrollBar.vertical: ThinScrollBar {}
                        delegate: Rectangle {
                            id: filaLista
                            required property var modelData
                            readonly property bool elegida: pano.elegida === modelData.nombre
                            width: lista.width
                            height: 26
                            color: elegida ? theme.accent_soft : listaRaton.containsMouse ? theme.raised : "transparent"
                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: 14
                                anchors.rightMargin: 14
                                spacing: 10
                                Row {
                                    Layout.fillWidth: true
                                    spacing: 7
                                    Icon { name: filaLista.modelData.tipo === "vista" ? "eye" : "table"; size: 12; tint: theme.ink_dim; anchors.verticalCenter: parent.verticalCenter }
                                    Text {
                                        width: Math.min(implicitWidth, filaLista.width * 0.4)
                                        text: filaLista.modelData.nombre
                                        elide: Text.ElideRight
                                        color: theme.ink
                                        font.pixelSize: theme.small
                                        font.family: theme.ui
                                    }
                                    Text {
                                        visible: filaLista.modelData.tipo === "tabla" && filaLista.modelData.clave.length === 0
                                        text: "sin clave"
                                        color: theme.ink_faint
                                        font.pixelSize: theme.tiny
                                        font.family: theme.ui
                                        anchors.verticalCenter: parent.verticalCenter
                                    }
                                }
                                // Las filas, con su barra (proporcional a la tabla más grande).
                                Item {
                                    Layout.preferredWidth: 150
                                    Layout.fillHeight: true
                                    Rectangle {
                                        anchors.verticalCenter: parent.verticalCenter
                                        width: Math.max(filaLista.modelData.filas ? 2 : 0, 70 * (filaLista.modelData.filas || 0) / pano._maxFilas)
                                        height: 6
                                        radius: 1
                                        color: theme.ink_dim
                                    }
                                    Text {
                                        x: 78
                                        anchors.verticalCenter: parent.verticalCenter
                                        text: filaLista.modelData.tipo === "vista" ? "vista"
                                              : (filaLista.modelData.exactas ? "" : "≈ ") + pano.miles(filaLista.modelData.filas)
                                        color: theme.ink_dim
                                        font.pixelSize: theme.small
                                        font.family: theme.mono
                                    }
                                }
                                Text {
                                    Layout.preferredWidth: 70
                                    visible: pano._listaAncha && pano._conTamanos
                                    text: pano.tamano(filaLista.modelData.bytes)
                                    color: theme.ink_dim
                                    font.pixelSize: theme.small
                                    font.family: theme.mono
                                }
                                Text {
                                    Layout.preferredWidth: 50
                                    visible: pano._listaAncha
                                    text: filaLista.modelData.columnas
                                    color: theme.ink_dim
                                    font.pixelSize: theme.small
                                    font.family: theme.mono
                                }
                                Text {
                                    Layout.preferredWidth: 80
                                    text: filaLista.modelData.salientes + filaLista.modelData.entrantes || "—"
                                    color: theme.ink_dim
                                    font.pixelSize: theme.small
                                    font.family: theme.mono
                                }
                                Text {
                                    Layout.preferredWidth: 150
                                    text: pano.hace(pano.ultima(filaLista.modelData)) || "—"
                                    elide: Text.ElideRight
                                    color: theme.ink_dim
                                    font.pixelSize: theme.small
                                    font.family: theme.ui
                                }
                            }
                            MouseArea {
                                id: listaRaton
                                anchors.fill: parent
                                hoverEnabled: true
                                onClicked: pano.elegida = pano.elegida === filaLista.modelData.nombre ? "" : filaLista.modelData.nombre
                                onDoubleClicked: pano.abrirTabla(filaLista.modelData.nombre, "datos")
                            }
                        }
                    }
                }
            }

            // El hueco de la ficha (en una ventana estrecha no lo hay: flota sobre el mapa).
            Item {
                Layout.preferredWidth: pano.fichaVisible && !pano.estrecha ? pano.fichaAncho : 0
                Layout.fillHeight: true
            }
        }
    }

    // ── la ficha: la tabla elegida o el resumen de la base ──
    Rectangle {
        visible: pano.fichaVisible
        x: pano.estrecha ? pano.width - width - 8 : pano.width - width
        y: pano.estrecha ? 48 : 40
        width: pano.estrecha ? Math.min(320, pano.width - 16) : pano.fichaAncho
        height: pano.estrecha ? Math.min(pano.height - 56, contenidoFicha.implicitHeight + 28) : pano.height - 40
        color: theme.surface
        radius: pano.estrecha ? theme.radius : 0
        border.width: pano.estrecha ? 1 : 0
        border.color: theme.border_strong
        Rectangle { visible: !pano.estrecha; anchors.left: parent.left; width: 1; height: parent.height; color: theme.border }

        Flickable {
            anchors.fill: parent
            anchors.leftMargin: 16
            anchors.rightMargin: 12
            anchors.topMargin: 12
            contentHeight: contenidoFicha.implicitHeight + 16
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ThinScrollBar {}

            ColumnLayout {
                id: contenidoFicha
                width: parent.width
                spacing: 6
                readonly property var t: pano.elegida ? pano.tabla(pano.elegida) : null
                readonly property var rels: pano.datos && pano.datos.relaciones ? pano.datos.relaciones : []

                // ── una tabla elegida ──
                RowLayout {
                    Layout.fillWidth: true
                    visible: !!contenidoFicha.t
                    Text {
                        Layout.fillWidth: true
                        text: pano.elegida
                        elide: Text.ElideMiddle
                        color: theme.ink
                        font.pixelSize: theme.body
                        font.family: theme.mono
                        font.weight: Font.DemiBold
                    }
                    IconButton { quiet: true; iconName: "close"; iconSize: 10; tip: "Soltar  (Esc)"; onClicked: pano.elegida = "" }
                }
                Text {
                    Layout.fillWidth: true
                    visible: !!contenidoFicha.t
                    text: !contenidoFicha.t ? "" : (contenidoFicha.t.exactas ? "" : "≈ ") + pano.miles(contenidoFicha.t.filas) + " filas"
                          + "  ·  " + contenidoFicha.t.columnas + " columnas  ·  " + contenidoFicha.t.indices + " índices"
                          + (contenidoFicha.t.bytes != null ? "  ·  " + pano.tamano(contenidoFicha.t.bytes) : "")
                    wrapMode: Text.WordWrap
                    color: theme.ink_dim
                    font.pixelSize: theme.small
                    font.family: theme.ui
                }
                Rectangle {
                    Layout.fillWidth: true
                    visible: !!contenidoFicha.t && contenidoFicha.t.tipo === "tabla" && contenidoFicha.t.clave.length === 0
                    implicitHeight: sinClaveTexto.implicitHeight + 12
                    radius: theme.radius_small
                    color: theme.accent
                    Text {
                        id: sinClaveTexto
                        x: 8
                        y: 6
                        width: parent.width - 16
                        text: "Sin clave primaria: no se puede editar ni relacionar con seguridad."
                        wrapMode: Text.WordWrap
                        color: theme.ink_inverse
                        font.pixelSize: theme.small
                        font.family: theme.ui
                    }
                }
                Titulo { visible: !!contenidoFicha.t; text: "ACTIVIDAD" }
                Text {
                    Layout.fillWidth: true
                    visible: !!contenidoFicha.t
                    text: {
                        var t = contenidoFicha.t;
                        if (!t) return "";
                        var partes = [];
                        if (t.fecha) partes.push("Lo más reciente: " + t.fecha.valor.substring(0, 10) + " (" + t.fecha.columna + "), " + pano.hace(t.fecha.valor));
                        if (t.modificada) partes.push("El servidor la modificó " + pano.hace(t.modificada) + ".");
                        if (t.escrituras !== null && t.escrituras !== undefined) partes.push(pano.miles(t.escrituras) + " escrituras desde que se reiniciaron las estadísticas.");
                        if (t.filas === 0) partes.push("Vacía.");
                        return partes.length ? partes.join("\n") : "Sin fechas en sus columnas.";
                    }
                    wrapMode: Text.WordWrap
                    color: theme.ink_dim
                    font.pixelSize: theme.small
                    font.family: theme.ui
                }
                Titulo { visible: !!contenidoFicha.t; text: "SE RELACIONA CON" }
                Repeater {
                    model: contenidoFicha.t ? contenidoFicha.rels.filter(function(r) { return r.desde === pano.elegida || r.hacia === pano.elegida; }) : []
                    delegate: RowLayout {
                        id: relacion
                        required property var modelData
                        readonly property bool sale: modelData.desde === pano.elegida
                        Layout.fillWidth: true
                        spacing: 6
                        Text { text: relacion.sale ? "→" : "←"; color: theme.ink_faint; font.pixelSize: theme.small; font.family: theme.ui }
                        Enlace {
                            Layout.fillWidth: true
                            text: (relacion.sale ? relacion.modelData.hacia : relacion.modelData.desde)
                                  + "  ·  " + (relacion.sale ? relacion.modelData.columnas : relacion.modelData.a_columnas).join(", ")
                            onPulsado: pano.elegida = relacion.sale ? relacion.modelData.hacia : relacion.modelData.desde
                        }
                        Rectangle {
                            visible: relacion.modelData.tipo === "deducida"
                            implicitWidth: deducidaTexto.implicitWidth + 10
                            implicitHeight: 16
                            radius: 8
                            color: "transparent"
                            border.width: 1
                            border.color: theme.border_strong
                            Text { id: deducidaTexto; anchors.centerIn: parent; text: "DEDUCIDA"; color: theme.ink_faint; font.pixelSize: 8; font.family: theme.ui; font.weight: Font.Bold }
                            ToolTip.visible: deducidaRaton.containsMouse
                            ToolTip.text: relacion.modelData.motivo + ": la base no la comprueba."
                            MouseArea { id: deducidaRaton; anchors.fill: parent; hoverEnabled: true }
                        }
                    }
                }
                Text {
                    visible: !!contenidoFicha.t && contenidoFicha.t.salientes + contenidoFicha.t.entrantes === 0
                    Layout.fillWidth: true
                    text: "Ninguna: ni claves foráneas ni nombres que apunten a otra tabla."
                    wrapMode: Text.WordWrap
                    color: theme.ink_faint
                    font.pixelSize: theme.small
                    font.family: theme.ui
                }
                Titulo {
                    visible: comunes.count > 0 && !!contenidoFicha.t
                    text: "COLUMNAS EN COMÚN"
                }
                Repeater {
                    id: comunes
                    model: contenidoFicha.t && pano.datos ? pano.datos.compartidas.filter(function(c) { return c.tablas.indexOf(pano.elegida) >= 0; }) : []
                    delegate: Enlace {
                        required property var modelData
                        Layout.fillWidth: true
                        text: modelData.columna + "  ·  con " + (modelData.tablas.length - 1) + (modelData.tablas.length === 2 ? " tabla más" : " tablas más")
                        onPulsado: { pano.elegida = ""; pano.columnaResaltada = modelData.columna; }
                    }
                }
                Flow {
                    Layout.fillWidth: true
                    Layout.topMargin: 8
                    visible: !!contenidoFicha.t
                    spacing: 6
                    IconButton { text: "Datos"; iconName: "table"; onClicked: pano.abrirTabla(pano.elegida, "datos") }
                    IconButton { text: "Estructura"; onClicked: pano.abrirTabla(pano.elegida, "estructura") }
                    IconButton { text: "Perfil"; iconName: "histogram"; onClicked: pano.abrirTabla(pano.elegida, "perfil") }
                    IconButton { text: "Gráfica"; onClicked: pano.abrirTabla(pano.elegida, "grafica") }
                    IconButton { text: "En el código"; iconName: "search"; onClicked: pano.usos(pano.elegida) }
                }

                // ── sin tabla elegida: el resumen de la base ──
                Titulo { visible: !contenidoFicha.t; text: "LAS MÁS GRANDES" }
                Repeater {
                    model: !contenidoFicha.t ? pano.tablas.slice().sort(function(a, b) { return (b.filas || 0) - (a.filas || 0); }).slice(0, 5) : []
                    delegate: Enlace {
                        required property var modelData
                        Layout.fillWidth: true
                        text: modelData.nombre + "  ·  " + pano.miles(modelData.filas) + " filas"
                        onPulsado: pano.elegida = modelData.nombre
                    }
                }
                Titulo {
                    visible: !contenidoFicha.t && !!pano.datos && pano.datos.compartidas.length > 0
                    text: "COLUMNAS EN COMÚN"
                }
                Text {
                    Layout.fillWidth: true
                    visible: !contenidoFicha.t && !!pano.datos && pano.datos.compartidas.length > 0
                    text: "Clic en una: se encienden las tablas que la tienen."
                    wrapMode: Text.WordWrap
                    color: theme.ink_faint
                    font.pixelSize: theme.tiny
                    font.family: theme.ui
                }
                Repeater {
                    model: !contenidoFicha.t && pano.datos ? pano.datos.compartidas.slice(0, 8) : []
                    delegate: Enlace {
                        required property var modelData
                        Layout.fillWidth: true
                        text: modelData.columna + "  ·  " + modelData.tablas.length + " tablas"
                        color: pano.columnaResaltada === modelData.columna ? theme.ink : theme.ink_dim
                        font.weight: pano.columnaResaltada === modelData.columna ? Font.DemiBold : Font.Normal
                        onPulsado: pano.columnaResaltada = pano.columnaResaltada === modelData.columna ? "" : modelData.columna
                    }
                }
                Titulo { visible: !contenidoFicha.t; text: "RELACIONES" }
                Text {
                    Layout.fillWidth: true
                    visible: !contenidoFicha.t && !!pano.datos && !!pano.datos.resumen
                    text: !pano.datos || !pano.datos.resumen ? "" :
                          pano.datos.resumen.declaradas + " por clave foránea  ·  " + pano.datos.resumen.deducidas + " deducidas de los nombres"
                          + "\n" + pano.datos.resumen.sueltas + (pano.datos.resumen.sueltas === 1 ? " tabla sin ninguna" : " tablas sin ninguna")
                          + "  ·  " + pano.datos.resumen.vacias + " vacías  ·  " + pano.datos.resumen.sin_clave + " sin clave primaria"
                          + (pano.datos.resumen.deducidas > 0 ? "\nLas deducidas salen de nombres como «cliente_id»: la base no las comprueba." : "")
                    wrapMode: Text.WordWrap
                    color: theme.ink_dim
                    font.pixelSize: theme.small
                    font.family: theme.ui
                }
                Flow {
                    Layout.fillWidth: true
                    Layout.topMargin: 8
                    visible: !contenidoFicha.t
                    spacing: 6
                    IconButton { text: "Diagrama de tablas"; iconName: "quimera"; onClicked: pano.estudiar("diagrama") }
                    IconButton { text: "Salud"; iconName: "check"; onClicked: pano.estudiar("salud") }
                }
            }
        }
    }
}
