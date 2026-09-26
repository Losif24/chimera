// DbPestanaConsulta.qml — el editor SQL de una base, con sus resultados debajo.
//
// Ctrl+Intro ejecuta la sentencia del cursor (la raya del margen dice cuál);
// Ctrl+Mayús+Intro o F5, todas, de una en una y parando en la primera que falle.
// Lo que borra o cambia TODO (DELETE sin WHERE, DROP…) pide escribir su nombre.
// Se ejecuta en el hilo de la base: la ventana no se congela y Esc lo cancela.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import chimera 1.0

Item {
    id: consulta

    property string ruta: ""
    property string textoInicial: ""
    //: El .sql de CODE del que llegó (vacío si se escribió aquí): ver `ejecutarDesdeCode`.
    property string archivo: ""
    property var colores: ({})
    property bool activa: false
    //: Sube cada vez que cambia el esquema de la base (para completar con lo nuevo).
    property int revisionEsquema: 0

    property bool ejecutando: false
    property int _peticion: -1
    //: [{tipo: filas|hecho|error, sql, inicio, fin, ms, filas, afectadas, mensaje, modelo}]
    property var resultados: []
    //: Qué se ve abajo: un resultado con filas (su índice), «mensajes» o «historial».
    property string vistaAbajo: "mensajes"
    property bool transaccionAbierta: false
    property string resumen: ""
    property var _actual: ({})

    signal aviso(string texto)

    readonly property var _conFilas: consulta.resultados.filter(function(r) { return r.tipo === "filas"; })

    Component.onCompleted: {
        editor.text = consulta.textoInicial;
        editor.cursorPosition = editor.length;
        editor.forceActiveFocus();
    }
    Component.onDestruction: consulta._soltarResultados()

    function _soltarResultados() {
        for (var i = 0; i < consulta.resultados.length; i++)
            if (consulta.resultados[i].modelo) app.soltarModelo(consulta.resultados[i].modelo);
    }

    // ── ejecutar ────────────────────────────────────────────────────────────
    function ejecutarActual() {
        var s = app.sentenciaEn(editor.text, editor.cursorPosition);
        if (!s.texto) { consulta.aviso("No hay ninguna sentencia que ejecutar."); return; }
        consulta._conConfirmacion([s]);
    }
    function ejecutarTodo() {
        var lista = app.analizar(editor.text);
        if (lista.length === 0) { consulta.aviso("No hay ninguna sentencia que ejecutar."); return; }
        consulta._conConfirmacion(lista);
    }
    function ejecutarTexto(texto) {
        consulta._lanzar([{ texto: texto, inicio: -1, fin: -1 }]);
    }
    //: Sólo las sentencias de un tramo (lo elegido en CODE), con sus posiciones en el texto entero.
    function ejecutarRango(desde, hasta) {
        var lista = app.analizar(editor.text.substring(desde, hasta));
        if (lista.length === 0) { consulta.aviso("No hay ninguna sentencia que ejecutar."); return; }
        for (var i = 0; i < lista.length; i++) {
            lista[i].inicio += desde;
            lista[i].fin += desde;
        }
        consulta._conConfirmacion(lista);
    }
    //: Lo que manda CODE (ver `ui/sql_en_db.py`): el texto del .sql, el cursor, lo elegido y
    //: qué ejecutar. Pasa por lo de siempre: lo que borra todo pide su nombre también así.
    function ejecutarDesdeCode(m) {
        if (consulta.ejecutando) { consulta.aviso("Ya se está ejecutando algo en esta pestaña (Esc lo cancela)."); return; }
        if (editor.text !== m.texto) editor.text = m.texto;
        var cursor = Math.max(0, Math.min(m.cursor || 0, editor.length));
        var desde = Math.max(0, Math.min(m.desde || 0, editor.length));
        var hasta = Math.max(desde, Math.min(m.hasta || 0, editor.length));
        editor.cursorPosition = cursor;
        if (m.modo === "actual") consulta.ejecutarActual();
        else if (hasta > desde) consulta.ejecutarRango(desde, hasta);
        else consulta.ejecutarTodo();
    }
    //: La línea (desde 1) del cursor, para volver a CODE al mismo sitio.
    function lineaDelCursor() {
        return editor.text.substring(0, editor.cursorPosition).split("\n").length;
    }
    function _conConfirmacion(lista) {
        if (consulta.ejecutando) return;
        var riesgosas = lista.filter(function(s) { return s.riesgo && s.riesgo.nombre; });
        if (riesgosas.length === 0) { consulta._lanzar(lista); return; }
        confirmar.lista = lista;
        confirmar.riesgosas = riesgosas;
        confirmar.abrir();
    }
    function _lanzar(lista) {
        consulta.ejecutando = true;
        consulta.resumen = lista.length === 1 ? "Ejecutando…" : "Ejecutando " + lista.length + " sentencias…";
        consulta._peticion = app.ejecutar(consulta.ruta, lista);
    }
    function cancelar() {
        if (consulta.ejecutando) app.cancelar(consulta.ruta);
    }

    Connections {
        target: app
        function onEjecutado(peticion, lista) {
            if (peticion !== consulta._peticion) return;
            consulta.ejecutando = false;
            consulta._soltarResultados();
            consulta.resultados = lista;
            var ms = 0, filas = 0, errores = 0;
            for (var i = 0; i < lista.length; i++) {
                ms += lista[i].ms || 0;
                if (lista[i].tipo === "error") errores++;
                if (lista[i].transaccion !== undefined) consulta.transaccionAbierta = lista[i].transaccion;
            }
            var ultimo = lista[lista.length - 1];
            if (errores) {
                consulta.resumen = ultimo.mensaje === "Cancelada." ? "Cancelada." : "Error en la sentencia " + lista.length;
                // Se señala en el editor la que falló.
                if (ultimo.inicio >= 0 && ultimo.fin > ultimo.inicio) editor.select(ultimo.inicio, ultimo.fin);
                consulta.vistaAbajo = "mensajes";
            } else {
                consulta.resumen = (lista.length === 1 ? "1 sentencia" : lista.length + " sentencias") + " · " + ms + " ms";
                var primera = -1;
                for (var j = 0; j < lista.length; j++) if (lista[j].tipo === "filas") { primera = j; break; }
                consulta.vistaAbajo = primera >= 0 ? String(consulta._conFilas.length - 1) : "mensajes";
            }
            historialLista.recargar();
        }
    }

    Shortcut { sequence: "Ctrl+Return"; enabled: consulta.activa; onActivated: consulta.ejecutarActual() }
    Shortcut { sequence: "Ctrl+Enter"; enabled: consulta.activa; onActivated: consulta.ejecutarActual() }
    Shortcut { sequence: "Ctrl+Shift+Return"; enabled: consulta.activa; onActivated: consulta.ejecutarTodo() }
    Shortcut { sequence: "F5"; enabled: consulta.activa; onActivated: consulta.ejecutarTodo() }
    Shortcut { sequence: "Esc"; enabled: consulta.activa && consulta.ejecutando; onActivated: consulta.cancelar() }

    // ── completar ───────────────────────────────────────────────────────────
    readonly property var _palabras: [
        "SELECT", "FROM", "WHERE", "INSERT INTO", "VALUES", "UPDATE", "SET", "DELETE FROM", "CREATE TABLE",
        "CREATE INDEX", "CREATE VIEW", "ALTER TABLE", "DROP TABLE", "JOIN", "LEFT JOIN", "INNER JOIN", "ON",
        "GROUP BY", "ORDER BY", "HAVING", "LIMIT", "OFFSET", "AND", "OR", "NOT", "NULL", "IS NULL",
        "IS NOT NULL", "LIKE", "IN", "BETWEEN", "DISTINCT", "COUNT(*)", "AS", "CASE", "WHEN", "THEN", "ELSE",
        "END", "UNION ALL", "WITH", "PRAGMA", "BEGIN", "COMMIT", "ROLLBACK", "EXPLAIN QUERY PLAN", "RETURNING"]
    readonly property var _nombres: { consulta.revisionEsquema; return app.nombres(consulta.ruta); }

    function _prefijo() {
        var antes = editor.getText(Math.max(0, editor.cursorPosition - 80), editor.cursorPosition);
        var m = antes.match(/(?:([A-Za-z_][A-Za-z0-9_]*)\.)?([A-Za-z_][A-Za-z0-9_]*)?$/);
        return { tabla: m && m[1] ? m[1] : "", palabra: m && m[2] ? m[2] : "", conPunto: !!(m && m[1] !== undefined && m[0].indexOf(".") >= 0) };
    }
    function _sugerir(forzado) {
        var p = consulta._prefijo();
        if (!forzado && !p.conPunto && p.palabra.length < 2) { completar.close(); return; }
        var buscado = p.palabra.toLowerCase();
        var vistas = {}, salida = [];
        function poner(texto, tipo, detalle) {
            if (vistas[texto.toLowerCase()] || salida.length >= 12) return;
            if (buscado && texto.toLowerCase().indexOf(buscado) !== 0) return;
            if (texto.toLowerCase() === buscado) return;
            vistas[texto.toLowerCase()] = true;
            salida.push({ texto: texto, tipo: tipo, detalle: detalle });
        }
        var nombres = consulta._nombres;
        if (p.conPunto) {
            for (var i = 0; i < nombres.length; i++)
                if (nombres[i].tipo === "columna" && nombres[i].de.toLowerCase() === p.tabla.toLowerCase())
                    poner(nombres[i].texto, "columna", "");
        } else {
            for (var j = 0; j < nombres.length; j++)
                if (nombres[j].tipo !== "columna") poner(nombres[j].texto, nombres[j].tipo, "");
            for (var k = 0; k < nombres.length; k++)
                if (nombres[k].tipo === "columna") poner(nombres[k].texto, "columna", nombres[k].de);
            for (var w = 0; w < consulta._palabras.length; w++) poner(consulta._palabras[w], "palabra", "");
        }
        if (salida.length === 0) { completar.close(); return; }
        completar.lista = salida;
        completar.largo = p.palabra.length;
        completar.elegida = 0;
        var r = editor.cursorRectangle;
        var punto = editor.mapToItem(consulta, r.x, r.y + r.height + 2);
        completar.x = Math.min(punto.x, consulta.width - completar.width - 8);
        completar.y = punto.y;
        completar.open();
    }
    function _aceptar() {
        var elegida = completar.lista[completar.elegida];
        if (!elegida) return;
        var fin = editor.cursorPosition;
        editor.remove(fin - completar.largo, fin);
        editor.insert(fin - completar.largo, elegida.texto);
        completar.close();
    }

    SplitView {
        anchors.fill: parent
        orientation: Qt.Vertical
        handle: Rectangle {
            implicitHeight: 5
            color: SplitHandle.pressed || SplitHandle.hovered ? theme.border_strong : theme.border
        }

        // ── arriba: la barra y el editor ──
        ColumnLayout {
            SplitView.preferredHeight: consulta.height * 0.45
            SplitView.minimumHeight: 120
            spacing: 0

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: theme.db_barra || 40
                color: theme.background
                Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }
                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 10
                    anchors.rightMargin: 10
                    spacing: 6
                    IconButton {
                        accent: true
                        iconName: "run"
                        text: "Ejecutar"
                        tip: "La sentencia del cursor  (Ctrl+Intro)"
                        enabled: !consulta.ejecutando
                        onClicked: consulta.ejecutarActual()
                    }
                    IconButton {
                        iconName: "step-over"
                        text: "Todo"
                        tip: "Todas, en orden  (Ctrl+Mayús+Intro o F5)"
                        enabled: !consulta.ejecutando
                        onClicked: consulta.ejecutarTodo()
                    }
                    IconButton {
                        visible: consulta.ejecutando
                        iconName: "stop"
                        text: "Cancelar"
                        tip: "Corta lo que se está ejecutando  (Esc)"
                        onClicked: consulta.cancelar()
                    }
                    Text {
                        Layout.leftMargin: 8
                        Layout.fillWidth: true
                        text: consulta.resumen
                        elide: Text.ElideRight
                        color: theme.ink_faint
                        font.pixelSize: theme.small
                        font.family: theme.ui
                    }
                    Text {
                        visible: consulta.width > 700
                        text: "Ctrl+Espacio completa"
                        color: theme.ink_faint
                        font.pixelSize: theme.tiny
                        font.family: theme.ui
                    }
                }
            }

            // Llegó de un .sql de CODE: de dónde, y que lo escrito aquí no vuelve al archivo.
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: consulta.archivo ? 32 : 0
                visible: consulta.archivo !== ""
                color: theme.surface
                Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }
                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 12
                    anchors.rightMargin: 8
                    spacing: 8
                    Icon { name: "code"; size: 12; tint: theme.ink_dim }
                    Text {
                        text: consulta.archivo.replace(/^.*[\\\/]/, "")
                        color: theme.ink
                        font.pixelSize: theme.small
                        font.family: theme.mono
                    }
                    Text {
                        Layout.fillWidth: true
                        text: "desde CODE · lo que cambies aquí no se guarda en el archivo"
                        elide: Text.ElideRight
                        color: theme.ink_faint
                        font.pixelSize: theme.small
                        font.family: theme.ui
                    }
                    IconButton {
                        quiet: true
                        iconName: "code"
                        iconSize: 13
                        text: "Abrir en CODE"
                        onClicked: app.abrirEnCode(consulta.archivo, consulta.lineaDelCursor())
                    }
                }
            }

            // Una transacción abierta (un BEGIN sin COMMIT): que no se olvide.
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: consulta.transaccionAbierta ? 36 : 0
                visible: consulta.transaccionAbierta
                color: theme.accent
                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 12
                    anchors.rightMargin: 8
                    Text {
                        Layout.fillWidth: true
                        text: "Transacción abierta: lo cambiado no es definitivo hasta COMMIT, y bloquea la base para otros."
                        elide: Text.ElideRight
                        color: theme.ink_inverse
                        font.pixelSize: theme.small
                        font.family: theme.ui
                        font.weight: Font.DemiBold
                    }
                    IconButton { text: "COMMIT"; enabled: !consulta.ejecutando; onClicked: consulta.ejecutarTexto("COMMIT") }
                    IconButton { text: "ROLLBACK"; enabled: !consulta.ejecutando; onClicked: consulta.ejecutarTexto("ROLLBACK") }
                }
            }

            ScrollView {
                id: desplazable
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                ScrollBar.vertical: ThinScrollBar {}

                TextArea {
                    id: editor
                    leftPadding: 18
                    topPadding: 10
                    rightPadding: 12
                    bottomPadding: 10
                    wrapMode: TextEdit.NoWrap
                    selectByMouse: true
                    persistentSelection: true
                    tabStopDistance: letraEditor.advanceWidth * 4
                    color: theme.ink
                    selectionColor: theme.selection
                    selectedTextColor: theme.ink
                    font.family: theme.mono
                    font.pixelSize: theme.body
                    placeholderText: "SELECT * FROM …"
                    placeholderTextColor: theme.ink_faint
                    background: Rectangle { color: theme.background }

                    TextMetrics { id: letraEditor; font: editor.font; text: "M" }

                    CodeHighlighter {
                        textDocument: editor.textDocument
                        language: "SQL"
                        conditionalColor: consulta.colores.conditional || theme.ink
                        keywordColor: consulta.colores.keyword || theme.ink
                        commentColor: consulta.colores.comment || theme.ink_faint
                        stringColor: consulta.colores.string || theme.ink
                        numberColor: consulta.colores.number || theme.ink
                        functionColor: consulta.colores.function || theme.ink
                        decoratorColor: consulta.colores.decorator || theme.ink
                    }

                    // La sentencia que ejecuta Ctrl+Intro: una raya en el margen.
                    Rectangle {
                        readonly property rect desde: consulta._actual.texto ? editor.positionToRectangle(consulta._actual.inicio) : Qt.rect(0, 0, 0, 0)
                        readonly property rect hasta: consulta._actual.texto ? editor.positionToRectangle(Math.max(consulta._actual.inicio, consulta._actual.fin - 1)) : Qt.rect(0, 0, 0, 0)
                        visible: !!consulta._actual.texto
                        x: 7
                        y: desde.y
                        width: 3
                        height: hasta.y + hasta.height - desde.y
                        radius: 1.5
                        color: consulta.ejecutando ? theme.accent : theme.ink_faint
                    }

                    onCursorPositionChanged: actualTimer.restart()
                    onTextChanged: {
                        actualTimer.restart();
                        if (editor.activeFocus && completar.visible) consulta._sugerir(false);
                    }

                    Keys.onPressed: function(evento) {
                        var ctrl = evento.modifiers & Qt.ControlModifier;
                        if (completar.visible) {
                            if (evento.key === Qt.Key_Down || evento.key === Qt.Key_Up) {
                                var paso = evento.key === Qt.Key_Down ? 1 : -1;
                                completar.elegida = (completar.elegida + paso + completar.lista.length) % completar.lista.length;
                                evento.accepted = true;
                                return;
                            }
                            if (evento.key === Qt.Key_Return || evento.key === Qt.Key_Enter || evento.key === Qt.Key_Tab) {
                                if (!ctrl) { consulta._aceptar(); evento.accepted = true; return; }
                            }
                            if (evento.key === Qt.Key_Escape) { completar.close(); evento.accepted = true; return; }
                        }
                        if (ctrl && (evento.key === Qt.Key_Return || evento.key === Qt.Key_Enter)) {
                            if (evento.modifiers & Qt.ShiftModifier) consulta.ejecutarTodo();
                            else consulta.ejecutarActual();
                            evento.accepted = true;
                        } else if (ctrl && evento.key === Qt.Key_Space) {
                            consulta._sugerir(true);
                            evento.accepted = true;
                        } else if (evento.key === Qt.Key_Escape && consulta.ejecutando) {
                            consulta.cancelar();
                            evento.accepted = true;
                        } else if (evento.key === Qt.Key_Tab && !(evento.modifiers & Qt.ShiftModifier)) {
                            editor.insert(editor.cursorPosition, "    ");
                            evento.accepted = true;
                        }
                    }
                    // Después de escribir una letra (no al mover el cursor): se proponen nombres.
                    Keys.onReleased: function(evento) {
                        if (evento.text && /[A-Za-z0-9_.]/.test(evento.text) && !(evento.modifiers & Qt.ControlModifier))
                            consulta._sugerir(false);
                    }
                }
            }
            Timer {
                id: actualTimer
                interval: 120
                onTriggered: consulta._actual = app.sentenciaEn(editor.text, editor.cursorPosition)
            }
        }

        // ── abajo: resultados, mensajes e historial ──
        ColumnLayout {
            SplitView.minimumHeight: 90
            spacing: 0

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 32
                color: theme.surface
                Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }
                Row {
                    anchors.left: parent.left
                    anchors.leftMargin: 6
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 2
                    Repeater {
                        model: {
                            var fichas = [];
                            for (var i = 0; i < consulta._conFilas.length; i++) {
                                var r = consulta._conFilas[i];
                                fichas.push({ id: String(i), t: "Resultado " + (i + 1) + " · " + r.filas + (r.mas ? "+" : "") + " filas" });
                            }
                            fichas.push({ id: "mensajes", t: "Mensajes" + (consulta.resultados.length ? " " + consulta.resultados.length : "") });
                            fichas.push({ id: "historial", t: "Historial" });
                            return fichas;
                        }
                        delegate: Rectangle {
                            required property var modelData
                            readonly property bool elegida: consulta.vistaAbajo === modelData.id
                            width: fichaTexto.implicitWidth + 20
                            height: 24
                            radius: theme.radius_small
                            color: elegida ? theme.accent : fichaRaton.containsMouse ? theme.raised : "transparent"
                            Text {
                                id: fichaTexto
                                anchors.centerIn: parent
                                text: modelData.t
                                color: parent.elegida ? theme.ink_inverse : theme.ink_dim
                                font.pixelSize: theme.small
                                font.family: theme.ui
                                font.weight: Font.DemiBold
                            }
                            MouseArea {
                                id: fichaRaton
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: consulta.vistaAbajo = modelData.id
                            }
                        }
                    }
                }
            }

            Item {
                Layout.fillWidth: true
                Layout.fillHeight: true

                Repeater {
                    model: consulta._conFilas
                    delegate: DbRejilla {
                        required property var modelData
                        required property int index
                        anchors.fill: parent
                        visible: consulta.vistaAbajo === String(index)
                        modelo: modelData.modelo
                    }
                }

                ListView {
                    id: mensajes
                    anchors.fill: parent
                    anchors.margins: 6
                    visible: consulta.vistaAbajo === "mensajes"
                    clip: true
                    model: consulta.resultados
                    spacing: 2
                    ScrollBar.vertical: ThinScrollBar {}
                    delegate: Rectangle {
                        required property var modelData
                        width: ListView.view.width
                        height: mensajeColumna.implicitHeight + 12
                        radius: theme.radius_small
                        color: mensajeRaton.containsMouse ? theme.raised : "transparent"
                        Column {
                            id: mensajeColumna
                            x: 10
                            y: 6
                            width: parent.width - 20
                            spacing: 2
                            Text {
                                width: parent.width
                                text: modelData.tipo === "error" ? "✗  " + modelData.mensaje
                                      : modelData.tipo === "filas" ? "✓  " + modelData.filas + (modelData.mas ? "+" : "") + " filas · " + modelData.ms + " ms"
                                      : "✓  " + (modelData.afectadas === null || modelData.afectadas === undefined ? "Hecho" : modelData.afectadas + (modelData.afectadas === 1 ? " fila" : " filas"))
                                        + " · " + modelData.ms + " ms"
                                wrapMode: Text.WordWrap
                                color: theme.ink
                                font.pixelSize: theme.small
                                font.family: theme.ui
                                font.weight: modelData.tipo === "error" ? Font.DemiBold : Font.Normal
                            }
                            Text {
                                width: parent.width
                                visible: !!modelData.sql
                                text: (modelData.sql || "").replace(/\s+/g, " ")
                                elide: Text.ElideRight
                                color: theme.ink_faint
                                font.pixelSize: theme.tiny
                                font.family: theme.mono
                            }
                        }
                        MouseArea {
                            id: mensajeRaton
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: modelData.inicio >= 0 ? Qt.PointingHandCursor : Qt.ArrowCursor
                            onClicked: if (modelData.inicio >= 0 && modelData.fin > modelData.inicio) {
                                editor.select(modelData.inicio, modelData.fin);
                                editor.forceActiveFocus();
                            }
                        }
                    }
                    Text {
                        anchors.centerIn: parent
                        visible: mensajes.count === 0
                        text: "Escribe una consulta y pulsa Ctrl+Intro."
                        color: theme.ink_faint
                        font.pixelSize: theme.body
                        font.family: theme.ui
                    }
                }

                ListView {
                    id: historialLista
                    anchors.fill: parent
                    anchors.margins: 6
                    visible: consulta.vistaAbajo === "historial"
                    clip: true
                    spacing: 2
                    model: []
                    ScrollBar.vertical: ThinScrollBar {}
                    function recargar() { historialLista.model = app.historial(consulta.ruta); }
                    Component.onCompleted: recargar()
                    delegate: Rectangle {
                        required property var modelData
                        width: ListView.view.width
                        height: 40
                        radius: theme.radius_small
                        color: historialRaton.containsMouse ? theme.raised : "transparent"
                        Column {
                            x: 10
                            anchors.verticalCenter: parent.verticalCenter
                            width: parent.width - 20
                            spacing: 2
                            Text {
                                width: parent.width
                                text: modelData.sql.replace(/\s+/g, " ")
                                elide: Text.ElideRight
                                color: modelData.error ? theme.ink_faint : theme.ink
                                font.pixelSize: theme.small
                                font.family: theme.mono
                            }
                            Text {
                                text: new Date(modelData.hora * 1000).toLocaleString(Qt.locale("es_CO"), "d MMM, HH:mm")
                                      + (modelData.error ? "  ·  falló: " + modelData.error
                                         : "  ·  " + modelData.ms + " ms" + (modelData.filas !== null && modelData.filas !== undefined ? "  ·  " + modelData.filas + " filas" : ""))
                                elide: Text.ElideRight
                                width: parent.width
                                color: theme.ink_faint
                                font.pixelSize: theme.tiny
                                font.family: theme.ui
                            }
                        }
                        MouseArea {
                            id: historialRaton
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            ToolTip.visible: containsMouse
                            ToolTip.delay: 700
                            ToolTip.text: "Clic: añadirla al final del editor"
                            onClicked: {
                                var separador = editor.text.length && !/\n\s*$/.test(editor.text) ? "\n\n" : "";
                                editor.insert(editor.length, separador + modelData.sql);
                                editor.select(editor.length - modelData.sql.length, editor.length);
                                editor.forceActiveFocus();
                            }
                        }
                    }
                    Text {
                        anchors.centerIn: parent
                        visible: historialLista.count === 0
                        text: "Aún no se ha ejecutado nada en esta base."
                        color: theme.ink_faint
                        font.pixelSize: theme.body
                        font.family: theme.ui
                    }
                }
            }
        }
    }

    // ── completar ──
    Popup {
        id: completar
        property var lista: []
        property int elegida: 0
        property int largo: 0
        width: 300
        height: Math.min(lista.length, 8) * 26 + 8
        padding: 4
        focus: false
        closePolicy: Popup.CloseOnPressOutside
        background: Rectangle { color: theme.overlay; radius: theme.radius; border.width: 1; border.color: theme.border_strong }
        contentItem: ListView {
            clip: true
            model: completar.lista
            currentIndex: completar.elegida
            onCurrentIndexChanged: positionViewAtIndex(currentIndex, ListView.Contain)
            delegate: Rectangle {
                required property var modelData
                required property int index
                width: ListView.view.width
                height: 26
                radius: theme.radius_small
                color: index === completar.elegida ? theme.accent_soft : "transparent"
                Icon {
                    id: sugerenciaIcono
                    x: 6
                    anchors.verticalCenter: parent.verticalCenter
                    size: 12
                    name: modelData.tipo === "tabla" ? "table" : modelData.tipo === "vista" ? "eye"
                          : modelData.tipo === "columna" ? "minus" : "code"
                    tint: theme.ink_faint
                }
                Text {
                    anchors.left: sugerenciaIcono.right
                    anchors.leftMargin: 8
                    anchors.right: sugerenciaDe.left
                    anchors.verticalCenter: parent.verticalCenter
                    text: modelData.texto
                    elide: Text.ElideRight
                    color: theme.ink
                    font.pixelSize: theme.small
                    font.family: theme.mono
                }
                Text {
                    id: sugerenciaDe
                    anchors.right: parent.right
                    anchors.rightMargin: 8
                    anchors.verticalCenter: parent.verticalCenter
                    text: modelData.detalle
                    color: theme.ink_faint
                    font.pixelSize: theme.tiny
                    font.family: theme.ui
                }
                MouseArea {
                    anchors.fill: parent
                    onClicked: { completar.elegida = index; consulta._aceptar(); editor.forceActiveFocus(); }
                }
            }
        }
    }

    // ── confirmar lo que no tiene vuelta atrás ──
    Ventanita {
        id: confirmar
        property var lista: []
        property var riesgosas: []
        readonly property string nombre: confirmar.riesgosas.length ? confirmar.riesgosas[0].riesgo.nombre : ""
        readonly property bool vale: escrito.text.trim().toLowerCase() === confirmar.nombre.toLowerCase()
        title: "Esto no tiene vuelta atrás"
        width: 500
        function abrir() {
            escrito.text = "";
            confirmar.open();
            escrito.forceActiveFocus();
        }
        function aceptar() {
            if (!confirmar.vale) return;
            confirmar.close();
            consulta._lanzar(confirmar.lista);
        }
        Repeater {
            model: confirmar.riesgosas
            delegate: Text {
                required property var modelData
                Layout.fillWidth: true
                text: modelData.riesgo.motivo
                wrapMode: Text.WordWrap
                color: theme.ink
                font.pixelSize: theme.body
                font.family: theme.ui
                font.weight: Font.DemiBold
            }
        }
        Text {
            Layout.fillWidth: true
            text: "Se ejecuta al momento, fuera de ninguna transacción. Escribe <b>" + confirmar.nombre + "</b> para confirmarlo."
            textFormat: Text.StyledText
            wrapMode: Text.WordWrap
            color: theme.ink_dim
            font.pixelSize: theme.small
            font.family: theme.ui
        }
        TextField {
            id: escrito
            Layout.fillWidth: true
            placeholderText: confirmar.nombre
            color: theme.ink
            placeholderTextColor: theme.ink_faint
            font.family: theme.mono
            font.pixelSize: theme.body
            background: Rectangle { color: theme.background; radius: theme.radius_small; border.width: 1; border.color: escrito.activeFocus ? theme.accent : theme.border_strong }
            onAccepted: confirmar.aceptar()
        }
        botones: [
            Item { Layout.fillWidth: true },
            IconButton { text: "Cancelar"; onClicked: confirmar.close() },
            IconButton { accent: true; iconName: "run"; text: "Ejecutar"; enabled: confirmar.vale; onClicked: confirmar.aceptar() }
        ]
    }
}
