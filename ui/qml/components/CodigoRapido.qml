// CodigoRapido.qml — doble clic en un archivo del mapa: su código, para tocar un valor y guardar.
//
// No es CODE: sin pestañas, árbol ni esquema. Es una ventana propia, sin marco ni dueño:
// minimizar ANÁLISIS no la esconde. Se arrastra por la cabecera y se estira por sus bordes.
// Ctrl+S guarda, Ctrl+F busca, Esc cierra (con cambios, pregunta en la cabecera).
import QtQuick
import QtQuick.Controls.Basic
import chimera 1.0

Window {
    id: root

    //: El archivo abierto ("" = cerrada) y el rectángulo de su ficha en el mapa (en pantalla).
    property string path: ""
    property rect origen: Qt.rect(0, 0, 0, 0)
    //: La ventana de ANÁLISIS en pantalla: la primera vez se coloca dentro de ella.
    property rect zona: Qt.rect(0, 0, 1280, 800)
    readonly property bool abierta: path !== ""
    readonly property bool sucio: editor.text !== _original && !_cargando
    signal flash(string message)
    signal abrirEnCode(string path, int line)

    property string _original: ""
    property string _newline: "LF"
    property string _encoding: ""
    property string _stamp: ""
    property bool _cargando: false
    //: "" = nada; "cerrar" = cerrar con cambios; "otro" = abrir otro con cambios; "fuera" = cambió en disco.
    property string _pregunta: ""
    property string _siguiente: ""
    property rect _siguienteOrigen: Qt.rect(0, 0, 0, 0)
    property int _siguienteLinea: 0
    //: Lo que pesa más que esto se abre en CODE: maquetar decenas de miles de líneas aquí congela.
    readonly property int _maxCaracteres: 400000

    readonly property var _prefs: app.editorPrefs()
    readonly property string _familia: _prefs.fontFamily || "Cascadia Mono"
    readonly property int _px: Math.round(theme.body * (parseFloat(_prefs.fontScale) || 1.0))

    //: Sin dueño (`transientParent: null`): Windows la minimiza y la trae aparte de ANÁLISIS.
    transientParent: null
    flags: Qt.Window | Qt.FramelessWindowHint
    title: (path.slice(path.lastIndexOf("/") + 1) || "Código") + " — Chimera"
    color: theme.canvas
    visible: false
    width: 560
    height: 480
    minimumWidth: 320
    minimumHeight: 180
    //: Movida o estirada a mano: desde entonces se queda donde y como la dejó.
    property bool _movida: false

    onClosing: function(close) { close.accepted = false; root.cerrar(); }

    Shortcut { sequences: [StandardKey.Save]; onActivated: root.guardar(false) }
    Shortcut { sequences: [StandardKey.Find]; onActivated: root.buscar() }
    Shortcut {
        sequence: "Esc"
        onActivated: {
            if (root._pregunta !== "") root._pregunta = "";
            else if (root._buscando) root._cerrarBusqueda();
            else root.cerrar();
        }
    }

    // ── dónde se pone: al lado del archivo, sin taparlo, dentro de ANÁLISIS ─
    function _colocar() {
        if (_movida) return;
        var m = theme.space_3, z = zona;
        width = Math.min(640, Math.max(360, z.width * 0.4));
        height = Math.min(520, Math.max(240, z.height - 2 * m));
        if (origen.width <= 0) {            // sin ficha a la vista (Intro desde la lista): al centro
            x = Math.round(z.x + (z.width - width) / 2); y = Math.round(z.y + (z.height - height) / 2);
            return;
        }
        var cx = origen.x + origen.width / 2, cy = origen.y + origen.height / 2;
        var derecha = origen.x + origen.width + m;
        var izquierda = origen.x - m - width;
        var fin = z.x + z.width - m;
        var nx = derecha + width <= fin ? derecha
               : izquierda >= z.x + m ? izquierda
               : (cx < z.x + z.width / 2 ? fin - width : z.x + m);
        x = Math.round(Math.max(z.x + m, Math.min(fin - width, nx)));
        y = Math.round(Math.max(z.y + m, Math.min(z.y + z.height - m - height, cy - height / 2)));
    }

    // ── abrir, guardar, cerrar ──────────────────────────────────────────
    //: `linea` (desde 1, 0 = principio): un paso del flujo abre en su línea.
    function abrir(ruta, caja, linea) {
        if (ruta === path && abierta) { _irA(linea || 0); _traer(); editor.forceActiveFocus(); return; }
        if (sucio) { _siguiente = ruta; _siguienteOrigen = caja; _siguienteLinea = linea || 0; _pregunta = "otro"; return; }
        _cargar(ruta, caja, linea || 0);
    }

    function _irA(linea) {
        if (linea <= 1) return;
        var t = editor.text, i = 0;
        for (var n = 1; n < linea && i >= 0; n++) { i = t.indexOf(String.fromCharCode(10), i); if (i >= 0) i++; }
        if (i > 0) editor.cursorPosition = i;
        flick.contentY = Math.max(0, Math.min(flick.contentHeight - flick.height,
                                              editor.cursorRectangle.y - flick.height / 3));
    }

    function _cargar(ruta, caja, linea) {
        var r = app.readFile(ruta);
        if (!r.ok) { root.flash(r.error || "No se pudo abrir."); return; }
        if (r.text.length > _maxCaracteres) {
            root.flash("Archivo grande: se abre en CODE.");
            root.abrirEnCode(ruta, 0);
            return;
        }
        _pregunta = "";
        _cargando = true;
        path = ruta;
        origen = caja;
        _newline = r.newline || "LF";
        _encoding = r.encoding || "";
        _stamp = r.stamp || "";
        highlighter.language = app.languageForPath(ruta);
        // Coloreado una sola vez: al poner el interlineado (ver `CodeHighlighter.pausar`).
        highlighter.pausar(true);
        editor.text = r.text;
        highlighter.pausar(false);
        highlighter.applyLineSpacing();
        _original = editor.text;
        _cargando = false;
        editor.cursorPosition = 0;
        flick.contentY = 0;
        flick.contentX = 0;
        _irA(linea || 0);
        if (_buscando) _buscar(false);
        _colocar();
        _traer();
        _fase = 1;
        editor.forceActiveFocus();
    }

    function guardar(aunqueCambie) {
        if (!abierta || !sucio) return;
        if (!aunqueCambie && _stamp !== "" && app.fileStamp(path) !== _stamp) { _pregunta = "fuera"; return; }
        var r = app.writeFile(path, editor.text, _newline, _encoding);
        if (!r.ok) { _avisar(r.error || "No se pudo guardar."); return; }
        _stamp = r.stamp || "";
        _encoding = r.encoding || _encoding;
        _original = editor.text;
        _pregunta = "";
        _avisar(r.aviso || "Guardado");
    }

    //: El aviso en su propia cabecera: el del mapa puede quedar tapado por la ventanita.
    property string _aviso: ""
    function _avisar(m) {
        _aviso = m;
        avisoTiempo.restart();
        if (m !== "Guardado") root.flash(m);
    }

    function cerrar() {
        if (sucio) { _pregunta = "cerrar"; return; }
        _soltar();
    }

    function _descartar() {
        var siguiente = _pregunta === "otro" ? _siguiente : "";
        var caja = _siguienteOrigen;
        _original = editor.text;            // ya no hay nada que perder
        _pregunta = "";
        if (siguiente) _cargar(siguiente, caja, _siguienteLinea);
        else _soltar();
    }

    function _recargar() {
        _original = editor.text;
        var ruta = path;
        path = "";
        _cargar(ruta, origen, editor.lineaActual + 1);
    }

    function _soltar() {
        _pregunta = "";
        _buscando = false;
        _fase = 0;
    }
    //: Al terminar de salir se vacía el documento: una ventanita cerrada no guarda 400 KB vivos.
    on_FaseChanged: if (_fase === 0 && !_cargando) { visible = false; path = ""; editor.text = ""; _original = ""; }

    //: Al frente y con el teclado, también si estaba minimizada.
    function _traer() {
        if (!visible) visible = true;
        if (visibility === Window.Minimized) showNormal();
        raise();
        requestActivate();
    }

    // ── buscar (Ctrl+F) ─────────────────────────────────────────────────
    //: Sin distinguir mayúsculas. Intro / ↓ siguiente, ↑ anterior; Esc vuelve al código
    //: con lo hallado seleccionado, listo para escribir encima.
    property bool _buscando: false
    property var _hallados: []
    property int _actual: -1

    function buscar() {
        if (!abierta) return;
        _buscando = true;
        var sel = editor.selectedText;
        if (sel !== "" && sel.indexOf(String.fromCharCode(10)) < 0 && sel.indexOf(String.fromCharCode(0x2029)) < 0)
            campo.text = sel;
        campo.focusInput();
        _buscar(true);
    }

    //: `ir`: saltar a la primera desde el cursor; sin él sólo se recuenta (se está escribiendo).
    function _buscar(ir) {
        var q = campo.text.toLowerCase(), out = [];
        if (q !== "") {
            var t = editor.text.toLowerCase(), i = t.indexOf(q);
            while (i >= 0 && out.length < 10000) { out.push(i); i = t.indexOf(q, i + q.length); }
        }
        _hallados = out;
        var desde = editor.selectionStart, k = 0;
        while (k < out.length && out[k] < desde) k++;
        _actual = out.length === 0 ? -1 : k % out.length;
        if (ir && _actual >= 0) _ir(_actual);
    }

    function _ir(k) {
        _actual = k;
        var s = _hallados[k];
        editor.select(s, s + campo.text.length);
        var r = editor.positionToRectangle(s);
        if (r.y < flick.contentY || r.y + r.height > flick.contentY + flick.height)
            flick.contentY = Math.max(0, Math.min(flick.contentHeight - flick.height, r.y - flick.height / 3));
        flick.seguir(r);
    }

    function _saltar(paso) {
        var n = _hallados.length;
        if (n === 0) return;
        _ir(((_actual + paso) % n + n) % n);
    }

    function _cerrarBusqueda() {
        _buscando = false;
        _hallados = [];
        _actual = -1;
        editor.forceActiveFocus();
    }

    //: Escribir en el código cambia las posiciones: se recuenta al parar, sin mover la selección.
    Timer { id: rebuscar; interval: 200; onTriggered: if (root._buscando) root._buscar(false) }

    // ── movimiento ──────────────────────────────────────────────────────
    //: 0 cerrada, 1 abierta. Una sola cifra mueve fundido y tamaño: si se cierra a medio
    //: abrir, vuelve desde donde está (un Behavior retoma el valor vivo, no salta).
    property real _fase: 0
    Behavior on _fase {
        NumberAnimation {
            duration: root._fase > 0.5 ? theme.fast : theme.normal
            easing.type: Easing.OutCubic
        }
    }
    opacity: _fase
    // ── superficie ──────────────────────────────────────────────────────
    //: Recta y sin borde: el fondo es el color de la ventana (`color`).

    // ── cabecera: nombre, estado y las dos acciones ─────────────────────
    Rectangle {
        id: cabecera
        anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top
        height: 40
        color: theme.overlay

        //: Arrastrar por aquí la mueve; la mueve Windows, por toda la pantalla.
        MouseArea {
            anchors.fill: parent
            cursorShape: pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
            onPressed: { root._movida = true; root.startSystemMove(); }
        }

        Column {
            anchors.left: parent.left; anchors.leftMargin: 14
            anchors.right: acciones.left; anchors.rightMargin: 10
            anchors.verticalCenter: parent.verticalCenter
            spacing: 1
            Row {
                spacing: 7
                width: parent.width
                Text {
                    id: nombre
                    text: root.path.slice(root.path.lastIndexOf("/") + 1)
                    color: theme.ink
                    font.family: theme.ui
                    font.pixelSize: theme.small + 1
                    font.weight: Font.DemiBold
                    elide: Text.ElideMiddle
                    width: Math.min(implicitWidth, parent.width - 13)
                }
                //: «Sin guardar»: un punto que crece; desaparece al guardar.
                Rectangle {
                    anchors.verticalCenter: nombre.verticalCenter
                    width: 6; height: 6; radius: 3
                    color: theme.ink
                    scale: root.sucio ? 1 : 0
                    Behavior on scale { NumberAnimation { duration: theme.fast; easing.type: Easing.OutCubic } }
                }
            }
            Text {
                width: parent.width
                text: avisoTiempo.running ? root._aviso
                    : root._pregunta === "fuera" ? "Cambió en el disco mientras lo tocabas"
                    : root._pregunta !== "" ? "Tiene cambios sin guardar"
                    : root.path.lastIndexOf("/") > 0 ? root.path.slice(0, root.path.lastIndexOf("/")) : "raíz del proyecto"
                color: root._pregunta !== "" || avisoTiempo.running ? theme.ink : theme.ink_faint
                font.family: theme.ui
                font.pixelSize: theme.tiny
                elide: Text.ElideLeft
            }
        }

        Row {
            id: acciones
            anchors.right: parent.right; anchors.rightMargin: 6
            anchors.verticalCenter: parent.verticalCenter
            spacing: 6

            // Normal: Guardar + abrir en CODE + cerrar.
            Pill {
                visible: root._pregunta === ""
                anchors.verticalCenter: parent.verticalCenter
                compacta: true
                label: "Guardar"
                checked: root.sucio
                opacity: root.sucio ? 1 : 0.45
                tip: root.sucio ? "Guardar  (Ctrl+S)" : "Nada que guardar"
                onToggled: root.guardar(false)
            }
            IconButton {
                visible: root._pregunta === ""
                anchors.verticalCenter: parent.verticalCenter
                iconName: "external"
                tip: "Abrir en CODE"
                onClicked: root.abrirEnCode(root.path, editor.lineaActual + 1)
            }
            IconButton {
                visible: root._pregunta === ""
                anchors.verticalCenter: parent.verticalCenter
                iconName: "close"
                tip: "Cerrar  (Esc)"
                onClicked: root.cerrar()
            }

            // Con cambios y a punto de perderlos: la respuesta está aquí mismo.
            Pill {
                visible: root._pregunta === "cerrar" || root._pregunta === "otro"
                anchors.verticalCenter: parent.verticalCenter
                compacta: true
                label: "Guardar"
                checked: true
                onToggled: {
                    var siguiente = root._pregunta === "otro" ? root._siguiente : "";
                    var caja = root._siguienteOrigen;
                    root.guardar(false);
                    if (root.sucio) return;           // no se guardó (o cambió en disco): se queda
                    if (siguiente) root._cargar(siguiente, caja, root._siguienteLinea); else root._soltar();
                }
            }
            Pill {
                visible: root._pregunta === "cerrar" || root._pregunta === "otro"
                anchors.verticalCenter: parent.verticalCenter
                compacta: true
                label: "Descartar"
                onToggled: root._descartar()
            }
            Pill {
                visible: root._pregunta === "fuera"
                anchors.verticalCenter: parent.verticalCenter
                compacta: true
                label: "Guardar el mío"
                checked: true
                onToggled: root.guardar(true)
            }
            Pill {
                visible: root._pregunta === "fuera"
                anchors.verticalCenter: parent.verticalCenter
                compacta: true
                label: "Ver el del disco"
                onToggled: root._recargar()
            }
        }
    }

    Timer { id: avisoTiempo; interval: 2200 }

    // ── barra de búsqueda: debajo de la cabecera, un tono distinto ──────
    Rectangle {
        id: barra
        anchors.left: parent.left; anchors.right: parent.right; anchors.top: cabecera.bottom
        height: root._buscando ? 40 : 0
        visible: root._buscando
        color: theme.surface

        FilterField {
            id: campo
            anchors.left: parent.left; anchors.leftMargin: 8
            anchors.right: cuenta.left; anchors.rightMargin: 8
            anchors.verticalCenter: parent.verticalCenter
            compact: true
            placeholder: "buscar en el archivo…"
            flechas: true
            onTextChanged: root._buscar(true)
            onAccepted: root._saltar(1)
            onNavegar: function(paso) { root._saltar(paso); }
        }
        //: «3 de 12», la cifra delante; vacío mientras no hay nada escrito.
        Text {
            id: cuenta
            anchors.right: botones.left; anchors.rightMargin: 6
            anchors.verticalCenter: parent.verticalCenter
            text: campo.text === "" ? ""
                : root._hallados.length === 0 ? "Sin resultados"
                : (root._actual + 1) + " de " + root._hallados.length
            color: root._hallados.length === 0 ? theme.ink_faint : theme.ink
            font.family: theme.ui
            font.pixelSize: theme.tiny
        }
        Row {
            id: botones
            anchors.right: parent.right; anchors.rightMargin: 6
            anchors.verticalCenter: parent.verticalCenter
            spacing: 2
            IconButton {
                iconName: "chevron-down"
                rotation: 180
                enabled: root._hallados.length > 0
                tip: "Anterior  (↑)"
                onClicked: root._saltar(-1)
            }
            IconButton {
                iconName: "chevron-down"
                enabled: root._hallados.length > 0
                tip: "Siguiente  (Intro)"
                onClicked: root._saltar(1)
            }
            IconButton {
                iconName: "close"
                tip: "Cerrar búsqueda  (Esc)"
                onClicked: root._cerrarBusqueda()
            }
        }
    }

    // ── el código: números de línea + texto ─────────────────────────────
    Item {
        id: cuerpo
        anchors.left: parent.left; anchors.right: parent.right
        anchors.top: barra.bottom; anchors.bottom: parent.bottom
        clip: true

        //: Alto de una línea, medido del propio texto (el interlineado del resaltador lo cambia).
        readonly property real alto: editor.lineCount > 0
            ? Math.max(1, (editor.implicitHeight - editor.topPadding - editor.bottomPadding) / editor.lineCount)
            : Math.max(1, metricas.height)
        FontMetrics { id: metricas; font.family: root._familia; font.pixelSize: root._px }

        //: Margen de números: sólo las líneas a la vista (un archivo de 9.000 no pinta 9.000).
        Rectangle {
            id: margen
            width: Math.max(3, String(editor.lineCount).length) * (metricas.advanceWidth("0") || 8) + 20
            anchors.top: parent.top; anchors.bottom: parent.bottom
            color: theme.surface
            Repeater {
                model: Math.ceil(cuerpo.height / cuerpo.alto) + 2
                Text {
                    readonly property int linea: Math.floor(Math.max(0, flick.contentY - editor.topPadding) / cuerpo.alto) + index
                    visible: linea < editor.lineCount
                    x: 0; width: margen.width - 10
                    y: editor.topPadding + linea * cuerpo.alto - flick.contentY
                    height: cuerpo.alto
                    verticalAlignment: Text.AlignVCenter
                    horizontalAlignment: Text.AlignRight
                    text: linea + 1
                    color: linea === editor.lineaActual ? theme.ink : theme.ink_faint
                    font.family: root._familia
                    font.pixelSize: root._px - 1
                }
            }
        }

        Flickable {
            id: flick
            anchors.left: margen.right; anchors.right: parent.right
            anchors.top: parent.top; anchors.bottom: parent.bottom
            contentWidth: editor.width
            contentHeight: editor.height
            boundsBehavior: Flickable.StopAtBounds
            clip: true
            ScrollBar.vertical: ThinScrollBar {}
            ScrollBar.horizontal: ThinScrollBar {}

            //: El cursor siempre a la vista al escribir o moverse con flechas.
            function seguir(r) {
                if (r.y < contentY) contentY = r.y;
                else if (r.y + r.height > contentY + height) contentY = r.y + r.height - height;
                if (r.x < contentX) contentX = Math.max(0, r.x - 24);
                else if (r.x + r.width > contentX + width) contentX = r.x + r.width - width + 24;
            }

            TextEdit {
                id: editor
                //: Por la altura del cursor y no contando saltos: sin ajuste de línea, una fila es una línea.
                readonly property int lineaActual: Math.max(0, Math.round((cursorRectangle.y - topPadding) / cuerpo.alto))
                width: Math.max(flick.width, implicitWidth)
                height: Math.max(flick.height, implicitHeight)
                padding: 8
                textFormat: TextEdit.PlainText
                wrapMode: TextEdit.NoWrap
                selectByMouse: true
                persistentSelection: true
                color: theme.ink
                selectionColor: theme.selection ? theme.selection : theme.border_strong
                selectedTextColor: theme.ink
                font.family: root._familia
                font.pixelSize: root._px
                tabStopDistance: 4 * (metricas.advanceWidth("0") || 8)
                onCursorRectangleChanged: flick.seguir(cursorRectangle)
                onTextChanged: if (root._buscando) rebuscar.restart()

                CodeHighlighter {
                    id: highlighter
                    textDocument: editor.textDocument
                    conditionalColor: root._prefs.conditional
                    keywordColor: root._prefs.keyword
                    commentColor: root._prefs.comment
                    stringColor: root._prefs.string
                    numberColor: root._prefs.number
                    functionColor: root._prefs.function
                    decoratorColor: root._prefs.decorator
                    lineSpacing: 122
                }
            }
        }

        //: La línea del cursor, un tono más clara (contraste, no raya).
        Rectangle {
            z: -1
            x: margen.width; width: parent.width - margen.width
            y: editor.topPadding + editor.lineaActual * cuerpo.alto - flick.contentY
            height: cuerpo.alto
            color: theme.surface
            visible: editor.activeFocus
        }
    }

    // ── estirar: los cuatro bordes y las cuatro esquinas ────────────────
    //: Franjas de 6 px (esquinas de 12); estira Windows, por toda la pantalla.
    Repeater {
        model: ["l", "r", "t", "b", "tl", "tr", "bl", "br"]
        MouseArea {
            readonly property bool izq: modelData.indexOf("l") >= 0
            readonly property bool der: modelData.indexOf("r") >= 0
            readonly property bool arr: modelData.indexOf("t") >= 0
            readonly property bool aba: modelData.indexOf("b") >= 0
            readonly property int k: (izq || der) && (arr || aba) ? 12 : 6
            z: 50
            x: izq ? 0 : der ? root.width - k : k
            y: arr ? 0 : aba ? root.height - k : k
            width: izq || der ? k : root.width - 2 * k
            height: arr || aba ? k : root.height - 2 * k
            hoverEnabled: true
            cursorShape: (izq && arr) || (der && aba) ? Qt.SizeFDiagCursor
                       : (der && arr) || (izq && aba) ? Qt.SizeBDiagCursor
                       : izq || der ? Qt.SizeHorCursor : Qt.SizeVerCursor
            onPressed: {
                root._movida = true;
                root.startSystemResize((izq ? Qt.LeftEdge : 0) | (der ? Qt.RightEdge : 0)
                                     | (arr ? Qt.TopEdge : 0) | (aba ? Qt.BottomEdge : 0));
            }
        }
    }
}
