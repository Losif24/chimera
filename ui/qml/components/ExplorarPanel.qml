// ExplorarPanel.qml — BUSCAR: nombres, funciones, clases, comentarios y texto de la carpeta abierta,
// y todo lo relacionado con un nombre (definición, quién lo usa, a quién usa, miembros, apariciones,
// comentarios y pruebas). Busca al escribir, en un hilo (ver `ui/explorar.py`).
//
// Teclado: ↑↓ eligen · Intro abre · Mayús+Intro abre sin salir de aquí · Ctrl+Intro o Alt+→
// todo lo relacionado · Alt+← vuelve · Tab cambia de modo · Esc limpia y vuelve al código.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import chimera 1.0

Rectangle {
    id: panel
    color: theme.background

    //: Dónde buscar: la carpeta del proyecto o la abierta.
    property string raiz: ""
    //: El archivo del editor: decide a qué definición se refiere un nombre repetido.
    property string rutaActiva: ""
    //: Visible en algún sitio: sólo entonces se lee la carpeta por adelantado.
    property bool activo: false
    property alias motor: motor

    signal abrir(string ruta, int linea, bool enfocar)
    signal salir()

    property string modo: "todo"
    property bool mayusculas: false
    property bool palabra: false
    property bool regex: false
    //: "buscar" o "relacionado".
    property string vista: "buscar"
    property var datos: ({})
    property var rel: null
    //: Lo que se fue mirando en «relacionado»: [{nombre, ruta, linea}]; Alt+← vuelve.
    property var pila: []
    property var _plegados: ({})
    property int seleccion: -1
    property bool _esperando: false
    property int _pedidoBuscar: 0
    property int _pedidoRel: 0

    readonly property var modos: [
        {id: "todo", t: "Todo"}, {id: "nombres", t: "Nombres"}, {id: "funciones", t: "Funciones"},
        {id: "clases", t: "Clases"}, {id: "comentarios", t: "Comentarios"}, {id: "texto", t: "Texto"}]

    //: Lo que pinta la lista: las filas sin las de los grupos plegados.
    readonly property var _lista: {
        var fuente = panel.vista === "relacionado" ? (panel.rel ? panel.rel.filas || [] : [])
                                                   : (panel.datos.filas || []);
        var out = [];
        for (var i = 0; i < fuente.length; i++) {
            var f = fuente[i];
            if (f.t !== "grupo" && panel._plegados[f.g]) continue;
            out.push(f);
        }
        return out;
    }
    //: El teclado está en su campo (para las pruebas).
    readonly property bool conFoco: entrada.activeFocus
    readonly property var _elegida: panel.seleccion >= 0 && panel.seleccion < panel._lista.length
                                    ? panel._lista[panel.seleccion] : null

    function enfocar(texto, modo) {
        if (modo) panel.modo = modo;
        if (panel.vista === "relacionado") panel._volverABuscar();
        if (texto !== undefined && texto !== null && texto !== "") entrada.text = texto;
        else if (modo === "comentarios") entrada.text = "";      // los pendientes: sin filtro
        entrada.forceActiveFocus();
        entrada.selectAll();
        if (texto) panel._buscarYa();
    }
    function verRelacionado(nombre, ruta, linea) {
        nombre = String(nombre || "").trim();
        if (nombre.length < 2) return;
        var e = {nombre: nombre, ruta: ruta || "", linea: linea || 0};
        panel.pila = panel.vista === "relacionado" ? panel.pila.concat([e]) : [e];
        panel.vista = "relacionado";
        panel._plegados = {};
        panel._pedirRel(e);
        entrada.forceActiveFocus();
    }
    function atras() {
        if (panel.vista !== "relacionado") return;
        if (panel.pila.length > 1) {
            panel.pila = panel.pila.slice(0, panel.pila.length - 1);
            panel._pedirRel(panel.pila[panel.pila.length - 1]);
        } else {
            panel._volverABuscar();
        }
    }
    function _volverABuscar() {
        panel.vista = "buscar";
        panel.pila = [];
        panel.rel = null;
        panel._plegados = {};
        panel.seleccion = panel._primeraFila(0, 1);
    }
    function _irAPila(i) {
        if (i < 0 || i >= panel.pila.length - 1) return;
        panel.pila = panel.pila.slice(0, i + 1);
        panel._pedirRel(panel.pila[i]);
    }

    // ── pedir ─────────────────────────────────────────────────────────────
    function _buscarYa() {
        if (!panel.raiz) return;
        var q = entrada.text;
        if (q.trim() === "" && panel.modo !== "comentarios") {
            panel.datos = ({});
            panel._esperando = false;
            return;
        }
        panel._pedidoBuscar = motor.buscar(panel.raiz, q, panel.modo,
                                           {mayusculas: panel.mayusculas, palabra: panel.palabra, regex: panel.regex});
        panel._esperando = panel._pedidoBuscar > 0;
    }
    function _pedirRel(e) {
        panel.rel = null;
        panel.seleccion = -1;
        panel._pedidoRel = motor.relacionado(panel.raiz, e.nombre, e.ruta, e.linea);
        panel._esperando = panel._pedidoRel > 0;
    }
    function _cambiarModo(paso) {
        var i = 0;
        for (var k = 0; k < panel.modos.length; k++) if (panel.modos[k].id === panel.modo) i = k;
        panel.modo = panel.modos[(i + paso + panel.modos.length) % panel.modos.length].id;
    }
    onModoChanged: { if (panel.vista === "relacionado") panel._volverABuscar(); panel._buscarYa(); }
    onRaizChanged: { panel.datos = ({}); panel._volverABuscar(); if (panel.activo) motor.preparar(panel.raiz); panel._buscarYa(); }
    onActivoChanged: if (panel.activo && panel.raiz) motor.preparar(panel.raiz)

    Explorador {
        id: motor
        onResultados: function(pedido, datos) {
            if (pedido !== panel._pedidoBuscar) return;
            panel._esperando = false;
            panel.datos = datos;
            panel._plegados = {};
            panel.seleccion = panel._primeraFila(0, 1);
            lista.positionViewAtBeginning();
        }
        onRelacionadoListo: function(pedido, datos) {
            if (pedido !== panel._pedidoRel) return;
            panel._esperando = false;
            panel.rel = datos;
            panel.seleccion = panel._primeraFila(0, 1);
            lista.positionViewAtBeginning();
        }
    }
    Timer {
        id: espera
        interval: 110
        onTriggered: panel._buscarYa()
    }

    // ── elegir y abrir ────────────────────────────────────────────────────
    function _primeraFila(desde, paso) {
        var l = panel._lista;
        for (var i = desde; i >= 0 && i < l.length; i += paso) if (l[i].t !== "grupo") return i;
        return -1;
    }
    function _mover(paso) {
        var l = panel._lista;
        if (l.length === 0) return;
        var i = panel.seleccion < 0 ? (paso > 0 ? -1 : l.length) : panel.seleccion;
        var destino = Math.max(0, Math.min(l.length - 1, i + paso));
        var dir = paso > 0 ? 1 : -1;
        var j = panel._primeraFila(destino, dir);
        if (j < 0) j = panel._primeraFila(destino, -dir);
        if (j >= 0) {
            panel.seleccion = j;
            lista.positionViewAtIndex(j, ListView.Contain);
        }
    }
    function _abrirFila(f, enfocar) {
        if (!f || !f.ruta) return;
        panel.abrir(f.ruta, f.linea || 0, enfocar);
    }
    function _abrirSeleccion(enfocar) { panel._abrirFila(panel._elegida, enfocar); }
    function _relacionadoDeFila(f) {
        if (!f) return;
        if (f.t === "sim") panel.verRelacionado(f.nombre, f.ruta, f.linea);
    }
    function _relacionadoDeSeleccion() {
        var f = panel._elegida;
        if (f && f.t === "sim") panel._relacionadoDeFila(f);
        else if (entrada.text.trim().length >= 2 && /^[\w.$:]+$/.test(entrada.text.trim()))
            panel.verRelacionado(entrada.text.trim(), panel.rutaActiva, 0);
    }
    function _plegar(g) {
        var s = {};
        for (var k in panel._plegados) s[k] = true;
        if (s[g]) delete s[g]; else s[g] = true;
        panel._plegados = s;
    }
    function _irAGrupo(g) {
        var l = panel._lista;
        for (var i = 0; i < l.length; i++) {
            if (l[i].t === "grupo" && l[i].g === g) {
                lista.positionViewAtIndex(i, ListView.Beginning);
                panel.seleccion = panel._primeraFila(i, 1);
                return;
            }
        }
    }
    function _tecla(e) {
        var ctrl = (e.modifiers & Qt.ControlModifier) !== 0, alt = (e.modifiers & Qt.AltModifier) !== 0;
        var mayus = (e.modifiers & Qt.ShiftModifier) !== 0;
        switch (e.key) {
        case Qt.Key_Down: panel._mover(1); break;
        case Qt.Key_Up: panel._mover(-1); break;
        case Qt.Key_PageDown: panel._mover(12); break;
        case Qt.Key_PageUp: panel._mover(-12); break;
        case Qt.Key_Return:
        case Qt.Key_Enter:
            if (ctrl) panel._relacionadoDeSeleccion(); else panel._abrirSeleccion(!mayus);
            break;
        case Qt.Key_Tab: panel._cambiarModo(1); break;
        case Qt.Key_Backtab: panel._cambiarModo(-1); break;
        case Qt.Key_Right:
            if (!alt) return;
            panel._relacionadoDeSeleccion();
            break;
        case Qt.Key_Left:
            if (!alt) return;
            panel.atras();
            break;
        case Qt.Key_Backspace:
            if (entrada.text !== "" || panel.vista !== "relacionado") return;
            panel.atras();
            break;
        case Qt.Key_Escape:
            if (panel.vista === "relacionado") panel.atras();
            else if (entrada.text !== "") entrada.text = "";
            else panel.salir();
            break;
        default:
            return;
        }
        e.accepted = true;
    }

    // ── texto con lo que casa resaltado ───────────────────────────────────
    function _html(s) {
        return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    }
    function _marcar(texto, marcas, espacios) {
        var esc = espacios ? function(s) { return panel._html(s).replace(/ /g, "&nbsp;"); } : panel._html;
        if (!marcas || marcas.length === 0) return esc(texto);
        var out = "", hasta = 0;
        for (var k = 0; k < marcas.length; k++) {
            var a = Math.max(hasta, marcas[k][0]), b = Math.min(texto.length, marcas[k][1]);
            if (b <= a) continue;
            out += esc(texto.substring(hasta, a)) + "<b><font color='" + theme.ink + "'>"
                 + esc(texto.substring(a, b)) + "</font></b>";
            hasta = b;
        }
        return out + esc(texto.substring(hasta));
    }
    function colorDe(tipo) {
        // Los de los iconos de símbolo de un IDE (como el ESQUEMA); el resto, gris.
        var c = ({"clase": "#4EC9B0", "componente": "#4EC9B0", "enum": "#4EC9B0", "tabla": "#4EC9B0",
                  "vista": "#4EC9B0", "método": "#B180D7", "función": "#B180D7", "señal": "#B180D7",
                  "propiedad": "#75BEFF", "variable": "#75BEFF", "id": "#9CDCFE", "macro": "#9D9D9D",
                  "namespace": "#9D9D9D", "alias": "#75BEFF"})[tipo];
        return Qt.color(c || "#8A8A8A");
    }
    function _sitio(f) {
        if (!f.rel) return "";
        var nombre = f.rel.split("/").pop();
        return f.linea ? nombre + ":" + f.linea : nombre;
    }
    function _num(n) { return Number(n || 0).toLocaleString(Qt.locale("es_ES"), "f", 0); }

    readonly property bool _estrecho: panel.width < 250

    //: Los mandos pequeños de este panel (Aa, ab, .*, ‹).
    component Chip: Rectangle {
        id: chip
        property string texto: ""
        property bool encendido: false
        property string tip: ""
        signal pulsado()
        implicitWidth: chipTexto.implicitWidth + 10
        implicitHeight: 18
        radius: theme.radius_small
        color: chip.encendido ? theme.accent : chipRaton.containsMouse ? theme.raised : "transparent"
        border.width: chip.encendido ? 0 : 1
        border.color: chipRaton.containsMouse ? theme.border_strong : theme.border
        Text {
            id: chipTexto
            anchors.centerIn: parent
            text: chip.texto
            color: chip.encendido ? theme.ink_inverse : chipRaton.containsMouse ? theme.ink : theme.ink_dim
            font.pixelSize: theme.tiny
            font.family: theme.ui
            font.weight: chip.encendido ? Font.DemiBold : Font.Normal
        }
        MouseArea {
            id: chipRaton
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: chip.pulsado()
        }
        ToolTip.visible: chipRaton.containsMouse && chip.tip !== ""
        ToolTip.delay: 600
        ToolTip.text: chip.tip
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // ── el campo ──────────────────────────────────────────────────────
        Rectangle {
            id: campo
            Layout.fillWidth: true
            Layout.preferredHeight: 24
            Layout.leftMargin: 8
            Layout.rightMargin: 8
            Layout.topMargin: 6
            radius: theme.radius_small + 1
            color: theme.background
            border.width: 1
            border.color: entrada.activeFocus ? theme.accent : campoHover.hovered ? theme.border_strong : theme.border
            Behavior on border.color { ColorAnimation { duration: theme.fast } }
            HoverHandler { id: campoHover; cursorShape: Qt.IBeamCursor }

            Icon {
                id: lupa
                anchors.left: parent.left
                anchors.leftMargin: 7
                anchors.verticalCenter: parent.verticalCenter
                name: panel.vista === "relacionado" ? "target" : "search"
                size: 12
                tint: entrada.activeFocus ? theme.accent : theme.ink_faint
            }
            TextInput {
                id: entrada
                anchors.left: lupa.right
                anchors.leftMargin: 6
                anchors.right: limpiar.left
                anchors.rightMargin: 4
                anchors.verticalCenter: parent.verticalCenter
                color: theme.ink
                font.pixelSize: theme.small
                font.family: theme.ui
                selectByMouse: true
                selectionColor: theme.accent
                selectedTextColor: theme.ink_inverse
                clip: true
                onTextChanged: {
                    if (panel.vista === "relacionado" && text !== "") panel._volverABuscar();
                    espera.restart();
                }
                Keys.onShortcutOverride: function(e) {
                    // Esc y Ctrl+Intro son de este panel aunque la ventana tenga atajos con ellos.
                    var intro = e.key === Qt.Key_Return || e.key === Qt.Key_Enter;
                    e.accepted = e.key === Qt.Key_Escape || (intro && (e.modifiers & Qt.ControlModifier))
                                 || e.key === Qt.Key_Tab || e.key === Qt.Key_Backtab;
                }
                Keys.onPressed: function(e) { panel._tecla(e); }
                Text {
                    anchors.fill: parent
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                    visible: entrada.text === ""
                    text: panel.vista === "relacionado" && panel.pila.length
                          ? "todo sobre «" + panel.pila[panel.pila.length - 1].nombre + "» — escribe para buscar otra cosa"
                          : panel.modo === "comentarios" ? "texto de un comentario (vacío: pendientes)"
                          : panel.modo === "texto" ? "texto en los archivos…"
                          : "nombre, función o comentario…"
                    color: theme.ink_faint
                    font: entrada.font
                }
            }
            Item {
                id: limpiar
                anchors.right: parent.right
                anchors.rightMargin: 4
                anchors.verticalCenter: parent.verticalCenter
                width: 16
                height: 16
                visible: entrada.text !== ""
                Icon {
                    anchors.centerIn: parent
                    name: "close"
                    size: 9
                    tint: limpiarRaton.containsMouse ? theme.ink : theme.ink_faint
                }
                MouseArea {
                    id: limpiarRaton
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: { entrada.text = ""; entrada.forceActiveFocus(); }
                }
            }
        }

        // ── modos (o la ficha de lo relacionado) ──────────────────────────
        Flow {
            visible: panel.vista === "buscar"
            Layout.fillWidth: true
            Layout.leftMargin: 8
            Layout.rightMargin: 8
            Layout.topMargin: 5
            spacing: 3
            Repeater {
                model: panel.modos
                delegate: Chip {
                    required property var modelData
                    texto: modelData.t
                    encendido: panel.modo === modelData.id
                    tip: ({todo: "Nombres, comentarios y texto a la vez",
                           nombres: "Todo lo declarado: funciones, clases, propiedades, variables…",
                           funciones: "Funciones y métodos", clases: "Clases, tipos, enums y componentes",
                           comentarios: "Lo escrito en comentarios y docstrings · vacío: TODO, FIXME…",
                           texto: "Cualquier texto de los archivos"})[modelData.id] + "  (Tab cambia)"
                    onPulsado: { panel.modo = modelData.id; entrada.forceActiveFocus(); }
                }
            }
            Item { width: 4; height: 18; visible: panel.modo === "texto" }
            Chip {
                visible: panel.modo === "texto"
                texto: "Aa"; encendido: panel.mayusculas
                tip: panel.mayusculas ? "Distinguiendo mayúsculas" : "Sin distinguir mayúsculas"
                onPulsado: { panel.mayusculas = !panel.mayusculas; panel._buscarYa(); }
            }
            Chip {
                visible: panel.modo === "texto"
                texto: "ab"; encendido: panel.palabra
                tip: "Sólo palabras completas"
                onPulsado: { panel.palabra = !panel.palabra; panel._buscarYa(); }
            }
            Chip {
                visible: panel.modo === "texto"
                texto: ".*"; encendido: panel.regex
                tip: "Expresión regular (como en Python)"
                onPulsado: { panel.regex = !panel.regex; panel._buscarYa(); }
            }
        }

        // La ficha de lo que se está mirando: qué es, dónde, su firma, su comentario y las cifras.
        ColumnLayout {
            id: ficha
            visible: panel.vista === "relacionado"
            Layout.fillWidth: true
            Layout.leftMargin: 8
            Layout.rightMargin: 8
            Layout.topMargin: 6
            spacing: 3
            readonly property var cab: panel.rel && panel.rel.cabecera ? panel.rel.cabecera : ({})
            readonly property var cifras: panel.rel && panel.rel.resumen ? panel.rel.resumen : ({})

            RowLayout {
                Layout.fillWidth: true
                spacing: 5
                Chip {
                    texto: "‹"
                    tip: "Volver  (Alt+←)"
                    onPulsado: panel.atras()
                }
                Rectangle {
                    visible: !!ficha.cab.tipo
                    width: 14
                    height: 14
                    radius: 3
                    color: "transparent"
                    border.width: 1
                    border.color: panel.colorDe(ficha.cab.tipo)
                    Text {
                        anchors.centerIn: parent
                        text: ficha.cab.letra || ""
                        color: panel.colorDe(ficha.cab.tipo)
                        font.pixelSize: 9
                        font.family: theme.mono
                        font.weight: Font.DemiBold
                    }
                }
                Text {
                    Layout.fillWidth: true
                    text: panel.pila.length ? panel.pila[panel.pila.length - 1].nombre : ""
                    elide: Text.ElideRight
                    color: theme.ink
                    font.pixelSize: theme.small
                    font.family: theme.mono
                    font.weight: Font.DemiBold
                }
                Text {
                    visible: !!ficha.cab.rel && !panel._estrecho
                    text: (ficha.cab.tipo || "") + " · " + panel._sitio(ficha.cab)
                    color: theme.ink_faint
                    font.pixelSize: theme.tiny
                    font.family: theme.ui
                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: panel._abrirFila(ficha.cab, true)
                    }
                }
            }
            Text {
                visible: !!ficha.cab.firma
                Layout.fillWidth: true
                text: ficha.cab.firma || ""
                elide: Text.ElideRight
                color: theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.mono
            }
            Text {
                visible: !!ficha.cab.doc
                Layout.fillWidth: true
                text: ficha.cab.doc || ""
                wrapMode: Text.WordWrap
                maximumLineCount: 3
                elide: Text.ElideRight
                color: theme.ink_dim
                font.pixelSize: theme.tiny
                font.family: theme.ui
                lineHeight: 1.15
            }
            Text {
                visible: panel.rel !== null && !ficha.cab.tipo && !panel._esperando
                Layout.fillWidth: true
                text: "Sin definición en la carpeta: se enseña dónde aparece."
                wrapMode: Text.WordWrap
                color: theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.ui
            }
            Flow {
                Layout.fillWidth: true
                spacing: 3
                Repeater {
                    model: [{g: "usos", n: ficha.cifras.usos, t: "apariciones"},
                            {g: "usos", n: ficha.cifras.archivos, t: "archivos"},
                            {g: "loUsan", n: ficha.cifras.loUsan, t: "lo usan"},
                            {g: "usa", n: ficha.cifras.usa, t: "usa a"},
                            {g: "miembros", n: ficha.cifras.miembros, t: "miembros"},
                            {g: "comentarios", n: ficha.cifras.comentarios, t: "en comentarios"},
                            {g: "pruebas", n: ficha.cifras.pruebas, t: "pruebas"}].filter(function(c) { return c.n > 0; })
                    delegate: Chip {
                        required property var modelData
                        texto: panel._num(modelData.n) + " " + modelData.t
                        tip: "Ir a la lista"
                        onPulsado: panel._irAGrupo(modelData.g)
                    }
                }
            }
            // Lo que se fue mirando: un clic vuelve ahí.
            Flow {
                visible: panel.pila.length > 1
                Layout.fillWidth: true
                spacing: 2
                Repeater {
                    model: panel.pila
                    delegate: Text {
                        required property var modelData
                        required property int index
                        readonly property bool ultimo: index === panel.pila.length - 1
                        text: (index > 0 ? "› " : "") + modelData.nombre
                        color: ultimo ? theme.ink_dim : pilaRaton.containsMouse ? theme.ink : theme.ink_faint
                        font.pixelSize: theme.tiny
                        font.family: theme.mono
                        MouseArea {
                            id: pilaRaton
                            anchors.fill: parent
                            hoverEnabled: true
                            enabled: !parent.ultimo
                            cursorShape: Qt.PointingHandCursor
                            onClicked: panel._irAPila(index)
                        }
                    }
                }
            }
        }

        // ── cómo va: cifras, lectura o error ──────────────────────────────
        Text {
            Layout.fillWidth: true
            Layout.leftMargin: 9
            Layout.rightMargin: 8
            Layout.topMargin: 4
            Layout.bottomMargin: 3
            elide: Text.ElideRight
            color: (panel.datos.error || "") !== "" ? theme.ink : theme.ink_faint
            font.pixelSize: theme.tiny
            font.family: theme.ui
            text: {
                if (!panel.raiz) return "";
                if (motor.estado === "leyendo") return "Leyendo la carpeta…  " + motor.progreso;
                if (panel.vista === "buscar" && (panel.datos.error || "") !== "") return "Expresión no válida: " + panel.datos.error;
                var c = motor.cifras;
                var base = c.simbolos !== undefined
                           ? panel._num(c.simbolos) + " nombres · " + panel._num(c.archivos) + " archivos" : "";
                var d = panel.vista === "relacionado" ? panel.rel : panel.datos;
                if (panel._esperando) return base ? base + " · buscando…" : "Buscando…";
                return d && d.ms !== undefined ? base + " · " + d.ms + " ms" : base;
            }
        }
        //: Buscando o leyendo la carpeta: un tramo claro recorre la raya (sólo mientras dura;
        //: en reposo no se anima nada). Entra despacio: una búsqueda de pocos ms no parpadea.
        Rectangle {
            id: rayaOcupado
            readonly property bool ocupado: panel._esperando || motor.estado === "leyendo"
            Layout.fillWidth: true
            Layout.preferredHeight: 1
            color: theme.border
            clip: true
            Rectangle {
                id: tramoOcupado
                width: Math.max(40, rayaOcupado.width * 0.3)
                height: 1
                color: theme.ink_dim
                x: theme.reducedMotion === true ? 0 : -width
                opacity: rayaOcupado.ocupado ? 1 : 0
                visible: opacity > 0
                Behavior on opacity { NumberAnimation { duration: theme.slow } }
                NumberAnimation on x {
                    running: tramoOcupado.visible && theme.reducedMotion !== true
                    loops: Animation.Infinite
                    from: -tramoOcupado.width
                    to: rayaOcupado.width
                    duration: 900
                    easing.type: Easing.InOutQuad
                }
            }
        }

        // ── la lista ──────────────────────────────────────────────────────
        ListView {
            id: lista
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            flickDeceleration: 3000
            cacheBuffer: 300
            model: panel._lista
            currentIndex: panel.seleccion
            highlightFollowsCurrentItem: false
            ScrollBar.vertical: ThinScrollBar {}

            delegate: Loader {
                id: fila
                required property var modelData
                required property int index
                width: lista.width
                readonly property bool elegida: index === panel.seleccion
                sourceComponent: modelData.t === "grupo" ? filaGrupo
                               : modelData.t === "arch" ? filaArchivo
                               : modelData.t === "sim" ? filaSimbolo : filaLinea
            }

            // Sin nada que enseñar: qué hacer aquí.
            Column {
                anchors.top: parent.top
                anchors.topMargin: 18
                anchors.horizontalCenter: parent.horizontalCenter
                width: Math.min(parent.width - 24, 300)
                spacing: 8
                visible: lista.count === 0 && !panel._esperando
                Text {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    color: theme.ink_dim
                    font.pixelSize: theme.small
                    font.family: theme.ui
                    text: !panel.raiz ? "Abre una carpeta para buscar en ella."
                        : panel.vista === "relacionado" ? "Nada relacionado con ese nombre."
                        : entrada.text.trim() !== "" ? "Nada con «" + entrada.text.trim() + "»."
                        : panel.modo === "comentarios" ? "Sin pendientes (TODO, FIXME…) en la carpeta."
                        : "Escribe un nombre, una función o un trozo de comentario."
                }
                Column {
                    visible: !!panel.raiz && entrada.text.trim() === "" && panel.vista === "buscar"
                    anchors.horizontalCenter: parent.horizontalCenter
                    spacing: 3
                    Repeater {
                        model: [["↑ ↓", "elegir"], ["Intro", "abrir"], ["Mayús+Intro", "ver sin salir"],
                                ["Ctrl+Intro", "todo lo relacionado"], ["Tab", "cambiar de modo"]]
                        delegate: Row {
                            required property var modelData
                            spacing: 6
                            Text {
                                width: 74
                                horizontalAlignment: Text.AlignRight
                                text: modelData[0]
                                color: theme.ink_dim
                                font.pixelSize: theme.tiny
                                font.family: theme.mono
                            }
                            Text {
                                text: modelData[1]
                                color: theme.ink_faint
                                font.pixelSize: theme.tiny
                                font.family: theme.ui
                            }
                        }
                    }
                }
                Chip {
                    visible: !!panel.raiz && entrada.text.trim() === "" && panel.vista === "buscar" && panel.modo !== "comentarios"
                    anchors.horizontalCenter: parent.horizontalCenter
                    texto: "Ver los pendientes (TODO, FIXME…)"
                    onPulsado: panel.modo = "comentarios"
                }
            }
        }
    }

    // ── filas ─────────────────────────────────────────────────────────────
    Component {
        id: filaGrupo
        Rectangle {
            readonly property var f: parent ? parent.modelData : ({})
            height: 22
            color: theme.background
            Icon {
                x: 6
                anchors.verticalCenter: parent.verticalCenter
                name: panel._plegados[f.g] ? "chevron-right" : "chevron-down"
                size: 9
                tint: theme.ink_faint
            }
            Text {
                x: 18
                anchors.verticalCenter: parent.verticalCenter
                text: (f.titulo || "") + "  <font color='" + theme.ink_faint + "'>" + panel._num(f.total) + "</font>"
                textFormat: Text.StyledText
                color: theme.ink_dim
                font.pixelSize: theme.tiny
                font.family: theme.ui
                font.weight: Font.DemiBold
                font.letterSpacing: 0.8
            }
            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: panel._plegar(f.g)
            }
            Text {
                visible: !!f.mas
                anchors.right: parent.right
                anchors.rightMargin: 8
                anchors.verticalCenter: parent.verticalCenter
                text: "ver todo"
                color: masRaton.containsMouse ? theme.ink : theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.ui
                font.underline: masRaton.containsMouse
                MouseArea {
                    id: masRaton
                    anchors.fill: parent
                    anchors.margins: -4
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: panel.modo = f.mas
                }
            }
        }
    }

    //: El fondo común: elegida, encima o nada; un clic elige y enseña, doble clic abre.
    component FondoFila: Rectangle {
        id: fondo
        property var f: ({})
        property bool elegida: false
        property int indice: -1
        readonly property alias encima: raton.containsMouse
        color: fondo.elegida ? theme.raised : raton.containsMouse ? Qt.rgba(1, 1, 1, 0.04) : "transparent"
        Rectangle {
            visible: fondo.elegida
            width: 2
            height: parent.height
            color: theme.accent
        }
        MouseArea {
            id: raton
            anchors.fill: parent
            hoverEnabled: true
            acceptedButtons: Qt.LeftButton | Qt.RightButton
            onClicked: function(m) {
                panel.seleccion = fondo.indice;
                if (m.button === Qt.RightButton) {
                    menuFila.fila = fondo.f;
                    menuFila.popup();
                    return;
                }
                panel._abrirFila(fondo.f, false);
            }
            onDoubleClicked: panel._abrirFila(fondo.f, true)
        }
    }

    Component {
        id: filaSimbolo
        FondoFila {
            id: s
            f: parent ? parent.modelData : ({})
            elegida: parent ? parent.elegida : false
            indice: parent ? parent.index : -1
            height: s.elegida && (f.firma || f.doc || f.dentro) ? 36 : 21
            Rectangle {
                id: letra
                x: 9
                y: 4
                width: 13
                height: 13
                radius: 3
                color: "transparent"
                border.width: 1
                border.color: panel.colorDe(s.f.tipo)
                opacity: s.f.prueba ? 0.55 : 1
                Text {
                    anchors.centerIn: parent
                    text: s.f.letra || "·"
                    color: panel.colorDe(s.f.tipo)
                    font.pixelSize: 8
                    font.family: theme.mono
                    font.weight: Font.DemiBold
                }
            }
            // El nombre manda; el sitio va detrás, en gris, y es lo que se corta si no cabe.
            Text {
                id: nombreSim
                anchors.left: letra.right
                anchors.leftMargin: 6
                anchors.right: irRel.visible ? irRel.left : parent.right
                anchors.rightMargin: irRel.visible ? 4 : 8
                y: 3
                text: panel._marcar(s.f.corto || "", s.f.marcas, false)
                      + (s.f.veces > 1 ? " <font color='" + theme.ink_faint + "'>×" + s.f.veces + "</font>" : "")
                      + "&nbsp;&nbsp;<font color='" + theme.ink_faint + "'>" + panel._html(panel._sitio(s.f)) + "</font>"
                textFormat: Text.StyledText
                elide: Text.ElideRight
                color: s.f.prueba ? theme.ink_faint : theme.ink_dim
                font.pixelSize: theme.small
                font.family: theme.mono
            }
            // → todo lo relacionado con este nombre.
            Rectangle {
                id: irRel
                visible: s.encima || s.elegida
                anchors.right: parent.right
                anchors.rightMargin: 3
                y: 2
                width: 17
                height: 17
                radius: 3
                color: irRaton.containsMouse ? theme.accent : "transparent"
                Icon {
                    anchors.centerIn: parent
                    name: "forward"
                    size: 9
                    tint: irRaton.containsMouse ? theme.ink_inverse : theme.ink_dim
                }
                MouseArea {
                    id: irRaton
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: panel._relacionadoDeFila(s.f)
                }
                ToolTip.visible: irRaton.containsMouse
                ToolTip.delay: 500
                ToolTip.text: "Todo lo relacionado  (Ctrl+Intro)"
            }
            // Elegida: dónde vive (su clase o función) y su comentario o su firma.
            Text {
                visible: s.elegida && !!(s.f.firma || s.f.doc || s.f.dentro)
                anchors.left: nombreSim.left
                anchors.right: parent.right
                anchors.rightMargin: 8
                y: 20
                text: (s.f.dentro ? "<font color='" + theme.ink_dim + "'>" + panel._html(s.f.dentro) + "</font>  " : "")
                      + panel._html(s.f.doc ? s.f.doc : s.f.firma || "")
                textFormat: Text.StyledText
                elide: Text.ElideRight
                color: theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: s.f.doc ? theme.ui : theme.mono
            }
        }
    }

    Component {
        id: filaLinea
        FondoFila {
            id: l
            f: parent ? parent.modelData : ({})
            elegida: parent ? parent.elegida : false
            indice: parent ? parent.index : -1
            height: l.elegida && (l.f.dentro || l.f.rel) ? 36 : 21
            readonly property bool comentario: l.f.t === "com"
            // Comentario: su etiqueta (TODO…) en bloque o «//»; aparición: qué clase de uso es.
            Rectangle {
                id: marca
                x: 9
                y: 4
                visible: l.comentario || l.f.t === "uso"
                width: visible ? marcaTexto.implicitWidth + (l.f.etiqueta ? 8 : 2) : 0
                height: 13
                radius: 2
                color: l.f.etiqueta ? theme.ink_dim : "transparent"
                Text {
                    id: marcaTexto
                    anchors.centerIn: parent
                    text: l.f.etiqueta ? l.f.etiqueta
                        : l.comentario ? "//"
                        : ({"llamada": "( )", "import": "imp", "herencia": "◁", "uso": "{ }", "declaración": "dcl"})[l.f.clase] || "·"
                    color: l.f.etiqueta ? theme.background : theme.ink_faint
                    font.pixelSize: 8
                    font.family: theme.mono
                    font.weight: Font.DemiBold
                }
            }
            Text {
                id: textoLinea
                anchors.left: marca.visible ? marca.right : parent.left
                anchors.leftMargin: marca.visible ? 6 : 9
                anchors.right: sitioLinea.left
                anchors.rightMargin: 6
                y: 3
                text: panel._marcar(l.f.texto || "", l.f.marcas, !l.comentario)
                textFormat: Text.StyledText
                elide: Text.ElideRight
                color: l.f.prueba ? theme.ink_faint : theme.ink_dim
                font.pixelSize: l.comentario ? theme.small : theme.tiny + 1
                font.family: l.comentario ? theme.ui : theme.mono
            }
            Text {
                id: sitioLinea
                anchors.right: parent.right
                anchors.rightMargin: 8
                y: 4
                width: Math.min(implicitWidth, l.width * 0.38)
                text: panel._sitio(l.f)
                elide: Text.ElideLeft
                color: theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.ui
            }
            // Elegida: en qué función o clase está y la ruta entera.
            Text {
                visible: l.elegida
                anchors.left: textoLinea.left
                anchors.right: parent.right
                anchors.rightMargin: 8
                y: 20
                text: (l.f.dentro ? "<font color='" + theme.ink_dim + "'>" + panel._html(l.f.dentro) + "</font>  " : "")
                      + panel._html(l.f.rel || "")
                textFormat: Text.StyledText
                elide: Text.ElideMiddle
                color: theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.ui
            }
        }
    }

    Component {
        id: filaArchivo
        FondoFila {
            id: a
            f: parent ? parent.modelData : ({})
            elegida: parent ? parent.elegida : false
            indice: parent ? parent.index : -1
            height: 21
            Text {
                x: 9
                y: 3
                width: parent.width - 60
                text: a.f.rel || ""
                elide: Text.ElideMiddle
                color: theme.ink_dim
                font.pixelSize: theme.small
                font.family: theme.ui
            }
            Text {
                anchors.right: parent.right
                anchors.rightMargin: 8
                y: 4
                text: a.f.usos ? "×" + a.f.usos : ""
                color: theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.mono
            }
        }
    }

    ThemedMenu {
        id: menuFila
        property var fila: null
        menuWidth: 230
        itemHeight: 24
        MenuItem {
            text: "Abrir"
            onTriggered: panel._abrirFila(menuFila.fila, true)
        }
        MenuItem {
            text: "Todo lo relacionado"
            enabled: !!menuFila.fila && menuFila.fila.t === "sim"
            height: enabled ? implicitHeight : 0
            onTriggered: panel._relacionadoDeFila(menuFila.fila)
        }
        MenuItem {
            text: "Copiar el nombre"
            enabled: !!menuFila.fila && menuFila.fila.t === "sim"
            height: enabled ? implicitHeight : 0
            onTriggered: app.copyText(menuFila.fila.nombre)
        }
        MenuItem {
            text: "Copiar la ruta y la línea"
            onTriggered: if (menuFila.fila) app.copyText(menuFila.fila.rel + (menuFila.fila.linea ? ":" + menuFila.fila.linea : ""))
        }
    }
}
