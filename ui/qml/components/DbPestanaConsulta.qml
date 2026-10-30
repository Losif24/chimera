// DbPestanaConsulta.qml — el editor SQL de una base, con sus resultados debajo.
//
// Ctrl+Intro ejecuta la sentencia del cursor (la raya del margen dice cuál);
// Ctrl+Mayús+Intro o F5, todas, de una en una y parando en la primera que falle.
// Lo que borra o cambia TODO (DELETE sin WHERE, DROP…) pide escribir su nombre.
// Se ejecuta en el hilo de la base: la ventana no se congela y Esc lo cancela.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import chimera 1.0
import "DbCifras.js" as Cifras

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
    property string vistaAbajo: "salida"
    property bool transaccionAbierta: false
    property string resumen: ""
    property var _actual: ({})

    //: Ensayo: todo dentro de una transacción que se deshace al final.
    property bool ensayo: false
    //: Seguir tras un error en vez de parar en la primera que falle.
    property bool seguir: false
    //: El .sql abierto o guardado desde aquí (vacío si no hay).
    property string archivoSql: ""
    //: El último plan: ver `db/plan.py`. Vacío hasta que se pide.
    property var plan: ({})
    property int _peticionPlan: -1
    property bool planCargando: false
    // Cuándo terminó la última ejecución (hora local), para la Salida.
    property string horaEjecucion: ""
    //: La función en cuyos paréntesis está el cursor (ver `completar.firma`): {} si ninguna.
    property var _firma: ({})

    signal aviso(string texto)
    //: Ctrl+clic en el nombre de una tabla (o en su alias) dentro del editor.
    signal abrirTabla(string nombre, string vista)

    readonly property real _msTotal: {
        var t = 0;
        for (var i = 0; i < consulta.resultados.length; i++) t += consulta.tiempoDe(consulta.resultados[i]);
        return t;
    }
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
        var s = app.sentenciaEnDe(consulta.ruta, editor.text, editor.cursorPosition);
        if (!s.texto) { consulta.aviso("No hay ninguna sentencia que ejecutar."); return; }
        consulta._conConfirmacion([s]);
    }
    function ejecutarTodo() {
        var lista = app.analizarEn(consulta.ruta, editor.text);
        if (lista.length === 0) { consulta.aviso("No hay ninguna sentencia que ejecutar."); return; }
        consulta._conConfirmacion(lista);
    }
    function ejecutarTexto(texto) {
        consulta._lanzar([{ texto: texto, inicio: -1, fin: -1 }]);
    }
    //: Sólo las sentencias de un tramo (lo elegido en CODE), con sus posiciones en el texto entero.
    function ejecutarRango(desde, hasta) {
        var lista = app.analizarEn(consulta.ruta, editor.text.substring(desde, hasta));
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
        consulta._peticion = app.ejecutarCon(consulta.ruta, lista, { ensayo: consulta.ensayo, seguir: consulta.seguir });
    }

    // ── formato, plan y archivos .sql ───────────────────────────────────────
    //: Ordena lo elegido o, si no hay nada elegido, todo el texto.
    function formatear() {
        var desde = editor.selectionStart, hasta = editor.selectionEnd;
        if (hasta <= desde) { desde = 0; hasta = editor.length; }
        var original = editor.getText(desde, hasta);
        if (!original.trim()) return;
        var nuevo = app.formatear(original, consulta.ruta);
        if (!nuevo || nuevo === original) return;
        editor.remove(desde, hasta);
        editor.insert(desde, nuevo);
        editor.select(desde, desde + nuevo.length);
    }
    //: El plan de la sentencia del cursor; `medir` la ejecuta de verdad y la deshace.
    function verPlan(medir) {
        if (consulta.planCargando) return;
        var s = app.sentenciaEnDe(consulta.ruta, editor.text, editor.cursorPosition);
        if (!s.texto) { consulta.aviso("No hay ninguna sentencia que analizar."); return; }
        consulta.planCargando = true;
        consulta.plan = ({ sql: s.texto });
        consulta.vistaAbajo = "plan";
        consulta._peticionPlan = app.analizarPlan(consulta.ruta, s.texto, medir);
    }
    function guardarSql(url) {
        var r = app.guardarSql(url, editor.text);
        if (!r.ok) { consulta.aviso(r.error); return; }
        consulta.archivoSql = r.ruta;
        consulta.aviso("Guardado en " + r.nombre + ".");
    }
    function abrirSql(url) {
        var r = app.leerSql(url);
        if (!r.ok) { consulta.aviso(r.error); return; }
        editor.text = r.texto;
        editor.cursorPosition = 0;
        consulta.archivoSql = r.ruta;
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
            consulta.horaEjecucion = Qt.formatTime(new Date(), "HH:mm:ss");
            var ms = 0, errores = 0, hechas = 0, fallo = null;
            for (var i = 0; i < lista.length; i++) {
                if (lista[i].tipo === "ensayo") continue;
                hechas++;
                ms += lista[i].msExacto !== undefined ? lista[i].msExacto : (lista[i].ms || 0);
                if (lista[i].tipo === "error") { errores++; if (!fallo) fallo = { r: lista[i], n: hechas }; }
                if (lista[i].transaccion !== undefined) consulta.transaccionAbierta = lista[i].transaccion;
            }
            var tiempo = consulta.ms(ms);
            var prefijo = consulta.ensayo ? "Ensayo (deshecho) · " : "";
            if (fallo) {
                consulta.resumen = fallo.r.mensaje === "Cancelada." ? "Cancelada."
                    : prefijo + (errores > 1 ? errores + " errores; el primero en la sentencia " : "Error en la sentencia ") + fallo.n
                      + (hechas > errores ? " · " + (hechas - errores) + " bien" : "");
                // Se señala en el editor la que falló.
                if (fallo.r.inicio >= 0 && fallo.r.fin > fallo.r.inicio) editor.select(fallo.r.inicio, fallo.r.fin);
                consulta.vistaAbajo = "salida";
            } else {
                consulta.resumen = prefijo + (hechas === 1 ? "1 sentencia" : hechas + " sentencias") + " · " + tiempo;
                var primera = -1;
                for (var j = 0; j < lista.length; j++) if (lista[j].tipo === "filas") { primera = j; break; }
                // Una sola consulta con filas va directa a la rejilla; varias, a la Salida.
                consulta.vistaAbajo = hechas === 1 && primera >= 0 ? "0" : "salida";
            }
            historialLista.recargar();
        }
        function onProgreso(peticion, hechas, total) {
            if (peticion !== consulta._peticion || !consulta.ejecutando) return;
            consulta.resumen = "Ejecutando " + hechas + " de " + total + "…";
        }
        function onPlanListo(peticion, plan) {
            if (peticion !== consulta._peticionPlan) return;
            consulta.planCargando = false;
            plan.sql = consulta.plan.sql;
            consulta.plan = plan;
            consulta.vistaAbajo = "plan";
        }
    }

    // ── cifras legibles ─────────────────────────────────────────────────────
    function ms(valor) {
        if (valor === undefined || valor === null) return "—";
        if (valor >= 1000) return (valor / 1000).toFixed(2) + " s";
        if (valor >= 10) return Math.round(valor) + " ms";
        return Number(valor).toFixed(valor >= 1 ? 1 : 3) + " ms";
    }
    function tiempoDe(r) {
        if (!r) return 0;
        return r.msExacto !== undefined ? r.msExacto : (r.ms || 0);
    }
    function parte(t, total) {
        if (!(total > 0)) return "—";
        var p = 100 * t / total;
        return (p >= 10 || p === 0 ? Math.round(p) : p.toFixed(1)) + " %";
    }
    // La primera palabra de verdad (sin comentarios): SELECT, INSERT, WITH…
    function verbo(sql) {
        var limpio = (sql || "").replace(/--.*$/gm, "").replace(/\/\*[\s\S]*?\*\//g, "").trim();
        var m = limpio.match(/^[A-Za-z]+/);
        return m ? m[0].toUpperCase() : "SQL";
    }
    // Texto plano para pegar en un informe o un chat: una línea por sentencia.
    function informeTiempos() {
        var lineas = [], total = 0, n = 0;
        for (var i = 0; i < consulta.resultados.length; i++) {
            var r = consulta.resultados[i];
            if (r.tipo === "ensayo") continue;
            n++;
            var t = consulta.tiempoDe(r);
            total += t;
            var estado = r.tipo === "error" ? "ERROR: " + r.mensaje
                : r.tipo === "filas" ? r.filas + (r.mas ? "+" : "") + " filas"
                : (r.afectadas > 0 ? r.afectadas + " filas cambiadas" : "hecho");
            lineas.push("#" + n + "  " + consulta.ms(t) + "  " + estado + "\n    " + (r.sql || "").trim().replace(/\s+/g, " "));
        }
        var servidor = consulta.resultados.length ? (consulta.resultados[0].servidor || "") : "";
        return "Tiempo total " + consulta.ms(total) + " · " + n + " sentencias"
            + (servidor ? " · " + servidor : "") + (consulta.horaEjecucion ? " · " + consulta.horaEjecucion : "")
            + "\n\n" + lineas.join("\n");
    }

    Shortcut { sequence: "Ctrl+Return"; enabled: consulta.activa; onActivated: consulta.ejecutarActual() }
    Shortcut { sequence: "Ctrl+Enter"; enabled: consulta.activa; onActivated: consulta.ejecutarActual() }
    Shortcut { sequence: "Ctrl+Shift+Return"; enabled: consulta.activa; onActivated: consulta.ejecutarTodo() }
    Shortcut { sequence: "F5"; enabled: consulta.activa; onActivated: consulta.ejecutarTodo() }
    Shortcut { sequence: "Esc"; enabled: consulta.activa && consulta.ejecutando; onActivated: consulta.cancelar() }

    // ── completar ───────────────────────────────────────────────────────────
    // Lo decide Python (`db/completar.py`): mira la sentencia entera, sus alias y
    // las claves foráneas. Aquí sólo se pinta la lista y se mete lo elegido.
    function _sugerir(forzado) {
        if (!forzado) {
            var antes = editor.getText(Math.max(0, editor.cursorPosition - 2), editor.cursorPosition);
            if (!/[.]$/.test(antes) && !/[A-Za-z0-9_]{2}$/.test(antes)) { completar.close(); return; }
        }
        var r = app.completar(consulta.ruta, editor.text, editor.cursorPosition, forzado);
        if (!r.lista || r.lista.length === 0) { completar.close(); return; }
        completar.lista = r.lista;
        completar.largo = r.largo || 0;
        completar.elegida = 0;
        var caja = editor.cursorRectangle;
        var punto = editor.mapToItem(consulta, caja.x, caja.y + caja.height + 2);
        completar.x = Math.max(4, Math.min(punto.x, consulta.width - completar.width - 8));
        completar.y = punto.y + completar.height > consulta.height - 4
                      ? Math.max(4, punto.y - caja.height - completar.height - 4) : punto.y;
        completar.open();
    }
    function _aceptar() {
        var elegida = completar.lista[completar.elegida];
        if (!elegida) return;
        var fin = editor.cursorPosition;
        var desde = Math.max(0, fin - completar.largo);
        var texto = elegida.insertar !== undefined ? elegida.insertar : elegida.texto;
        // Las plantillas de varias líneas siguen la sangría de la línea donde caen.
        var linea = editor.text.lastIndexOf("\n", desde - 1) + 1;
        var sangria = (editor.text.substring(linea, desde).match(/^[ \t]*/) || [""])[0];
        if (sangria && texto.indexOf("\n") >= 0) texto = texto.replace(/\n/g, "\n" + sangria);
        editor.remove(desde, fin);
        editor.insert(desde, texto);
        completar.close();
        app.completado(elegida.tipo || "", elegida.texto || "");
    }
    // Las letras que casan con lo escrito, en negrita (el resto, escapado tal cual).
    function _resaltar(texto, marcas) {
        var dentro = {};
        for (var i = 0; i < (marcas || []).length; i++) dentro[marcas[i]] = true;
        var out = "", abierta = false;
        for (var k = 0; k < texto.length; k++) {
            var c = texto[k], marca = !!dentro[k];
            if (marca !== abierta) { out += marca ? "<b>" : "</b>"; abierta = marca; }
            out += c === "<" ? "&lt;" : c === ">" ? "&gt;" : c === "&" ? "&amp;" : c;
        }
        return abierta ? out + "</b>" : out;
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
                    Rectangle { Layout.preferredWidth: 1; Layout.preferredHeight: 20; color: theme.border }
                    IconButton {
                        iconName: "histogram"
                        text: consulta.width > 760 ? "Plan" : ""
                        tip: "Cómo la resuelve la base, paso a paso, con tiempos y avisos  (Ctrl+Mayús+E)"
                        enabled: !consulta.ejecutando && !consulta.planCargando
                        onClicked: consulta.verPlan(true)
                    }
                    IconButton {
                        iconName: "edit"
                        text: consulta.width > 760 ? "Formatear" : ""
                        tip: "Ordena el SQL: lo elegido o, si no hay nada elegido, todo  (Ctrl+Mayús+F)"
                        onClicked: { consulta.formatear(); editor.forceActiveFocus(); }
                    }
                    IconButton {
                        iconName: "check"
                        text: consulta.width > 900 ? "Ensayo" : ""
                        active: consulta.ensayo
                        tip: consulta.ensayo ? "Ensayo ENCENDIDO: se ejecuta todo y al final se deshace; la base no cambia"
                                             : "Ensayo: ejecutar y deshacer al final, para ver qué pasaría sin cambiar nada"
                        enabled: !consulta.ejecutando
                        onClicked: consulta.ensayo = !consulta.ensayo
                    }
                    IconButton {
                        iconName: "step-over"
                        text: consulta.width > 900 ? "Seguir" : ""
                        active: consulta.seguir
                        tip: consulta.seguir ? "Si una sentencia falla, se sigue con las demás"
                                             : "Si una sentencia falla, se para ahí (pulsa para seguir con las demás)"
                        enabled: !consulta.ejecutando
                        onClicked: consulta.seguir = !consulta.seguir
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
                        visible: consulta.archivoSql !== "" && consulta.width > 700
                        Layout.maximumWidth: 180
                        text: consulta.archivoSql.replace(/^.*[\\\/]/, "")
                        elide: Text.ElideMiddle
                        color: theme.ink_dim
                        font.pixelSize: theme.small
                        font.family: theme.mono
                    }
                    IconButton {
                        quiet: true
                        iconName: "more"
                        tip: "Abrir o guardar un .sql, plan sin ejecutar"
                        onClicked: menuMas.popup()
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
                        } else if (ctrl && (evento.modifiers & Qt.ShiftModifier) && evento.key === Qt.Key_F) {
                            consulta.formatear();
                            evento.accepted = true;
                        } else if (ctrl && (evento.modifiers & Qt.ShiftModifier) && evento.key === Qt.Key_E) {
                            consulta.verPlan(true);
                            evento.accepted = true;
                        } else if (ctrl && !(evento.modifiers & Qt.ShiftModifier) && evento.key === Qt.Key_S) {
                            if (consulta.archivoSql) consulta.guardarSql(consulta.archivoSql);
                            else guardarDialogo.open();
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
                    // Tras «FROM », «JOIN », «ON », «BY »… la lista se abre sola con lo que toca.
                    Keys.onReleased: function(evento) {
                        if (evento.modifiers & Qt.ControlModifier) return;
                        if (evento.text && /[A-Za-z0-9_.]/.test(evento.text)) consulta._sugerir(false);
                        else if (evento.key === Qt.Key_Space
                                 && /\b(from|join|into|update|table|on|by)\s$/i.test(
                                        editor.getText(Math.max(0, editor.cursorPosition - 8), editor.cursorPosition)))
                            consulta._sugerir(true);
                    }

                    // Ctrl+clic en el nombre de una tabla (o en su alias): se abre la tabla.
                    TapHandler {
                        acceptedModifiers: Qt.ControlModifier
                        onTapped: function(punto) {
                            var nombre = app.tablaEn(consulta.ruta, editor.text,
                                                     editor.positionAt(punto.position.x, punto.position.y));
                            if (nombre) consulta.abrirTabla(nombre, "datos");
                        }
                    }

                    // La función en cuyos paréntesis está el cursor: qué pide (en negrita, el
                    // argumento que toca) y qué hace. Encima de la línea; en la primera, debajo.
                    Rectangle {
                        readonly property rect sitio: editor.cursorRectangle
                        visible: editor.activeFocus && !!consulta._firma.texto
                        z: 3
                        width: firmaColumna.implicitWidth + 16
                        height: firmaColumna.implicitHeight + 10
                        x: Math.max(4, Math.min(sitio.x - 10, editor.width - width - 4))
                        y: sitio.y - height - 4 >= 0 ? sitio.y - height - 4 : sitio.y + sitio.height + 4
                        radius: theme.radius_small
                        color: theme.overlay
                        border.width: 1
                        border.color: theme.border_strong
                        Column {
                            id: firmaColumna
                            x: 8
                            y: 5
                            spacing: 2
                            Text {
                                text: consulta._firma.rico || ""
                                textFormat: Text.StyledText
                                color: theme.ink
                                font.family: theme.mono
                                font.pixelSize: theme.small
                            }
                            Text {
                                visible: text !== ""
                                width: Math.min(implicitWidth, 420)
                                text: consulta._firma.descripcion || ""
                                wrapMode: Text.WordWrap
                                color: theme.ink_dim
                                font.family: theme.ui
                                font.pixelSize: theme.tiny
                            }
                        }
                    }
                }
            }
            Timer {
                id: actualTimer
                interval: 120
                onTriggered: {
                    consulta._actual = app.sentenciaEnDe(consulta.ruta, editor.text, editor.cursorPosition);
                    consulta._firma = editor.activeFocus ? app.firma(consulta.ruta, editor.text, editor.cursorPosition) : ({});
                }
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
                            var fichas = [{ id: "salida", t: "Salida" + (consulta.resultados.length ? " · " + consulta.ms(consulta._msTotal) : "") }];
                            for (var i = 0; i < consulta._conFilas.length; i++) {
                                var r = consulta._conFilas[i];
                                fichas.push({ id: String(i), t: "Resultado " + (i + 1) + " · " + r.filas + (r.mas ? "+" : "") + " filas" });
                            }
                            fichas.push({ id: "mensajes", t: "Mensajes" + (consulta.resultados.length ? " " + consulta.resultados.length : "") });
                            fichas.push({ id: "rendimiento", t: "Rendimiento" });
                            fichas.push({ id: "plan", t: consulta.planCargando ? "Plan…" : "Plan" });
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
                                readonly property string tiempo: consulta.ms(modelData.msExacto !== undefined ? modelData.msExacto : modelData.ms)
                                text: modelData.tipo === "error" ? "✗  " + modelData.mensaje
                                      : modelData.tipo === "ensayo" ? "↺  " + modelData.mensaje
                                      : modelData.tipo === "filas" ? "✓  " + modelData.filas + (modelData.mas ? "+" : "") + " filas · " + tiempo
                                      : "✓  " + (modelData.afectadas === null || modelData.afectadas === undefined || modelData.afectadas < 0 ? "Hecho" : modelData.afectadas + (modelData.afectadas === 1 ? " fila" : " filas"))
                                        + " · " + tiempo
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

                // Salida al estilo dbfiddle: cada sentencia con su SQL, su resultado y su tiempo.
                // Arriba, el total y una cascada donde cada tramo es la parte de una sentencia.
                ListView {
                    id: salida
                    anchors.fill: parent
                    visible: consulta.vistaAbajo === "salida"
                    clip: true
                    spacing: 10
                    topMargin: 12
                    bottomMargin: 16
                    leftMargin: 14
                    rightMargin: 14
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ThinScrollBar {}
                    readonly property real anchoUtil: width - leftMargin - rightMargin
                    property int resaltada: -1
                    // Tarjetas plegadas por índice; con muchas sentencias se ve el resumen de todas.
                    // Teclado: ↑↓ eligen, Espacio pliega, Intro abre la rejilla, Ctrl+C copia el SQL.
                    property var plegadas: ({})
                    readonly property bool algunaAbierta: {
                        for (var i = 0; i < count; i++) if (!plegadas[i]) return true;
                        return false;
                    }
                    function plegar(i) { var p = Object.assign({}, plegadas); p[i] = !p[i]; plegadas = p; }
                    function plegarTodas(si) { var p = {}; for (var i = 0; i < count; i++) p[i] = si; plegadas = p; }
                    currentIndex: -1
                    highlightFollowsCurrentItem: false
                    activeFocusOnTab: true
                    onModelChanged: { plegadas = {}; currentIndex = -1; }
                    onCurrentIndexChanged: if (currentIndex >= 0) positionViewAtIndex(currentIndex, ListView.Contain)
                    Keys.onPressed: function (ev) {
                        var e = currentIndex >= 0 && currentIndex < count ? model[currentIndex] : null;
                        if (!e) return;
                        if (ev.key === Qt.Key_Space) { plegar(currentIndex); ev.accepted = true; }
                        else if ((ev.key === Qt.Key_Return || ev.key === Qt.Key_Enter) && e.rejilla >= 0) {
                            consulta.vistaAbajo = String(e.rejilla); ev.accepted = true;
                        } else if (ev.key === Qt.Key_C && (ev.modifiers & Qt.ControlModifier)) {
                            app.copyText(e.r.sql || ""); consulta.aviso("SQL copiado."); ev.accepted = true;
                        }
                    }
                    model: {
                        var v = [], rejilla = 0;
                        for (var i = 0; i < consulta.resultados.length; i++) {
                            var r = consulta.resultados[i];
                            if (r.tipo === "ensayo") continue;
                            v.push({ r: r, n: v.length + 1, rejilla: r.tipo === "filas" ? rejilla++ : -1 });
                        }
                        return v;
                    }
                    readonly property var cifras: {
                        var c = { total: 0, maximo: 0, bien: 0, mal: 0, devueltas: 0, mas: false, cambiadas: 0,
                                  cpu: 0, espera: 0, servidor: "", ensayo: "" };
                        for (var i = 0; i < consulta.resultados.length; i++) {
                            var r = consulta.resultados[i];
                            if (r.tipo === "ensayo") { c.ensayo = r.mensaje; continue; }
                            var t = consulta.tiempoDe(r);
                            c.total += t;
                            c.maximo = Math.max(c.maximo, t);
                            if (r.servidor) c.servidor = r.servidor;
                            if (r.tipo === "error") { c.mal++; continue; }
                            c.bien++;
                            if (r.medida) { c.cpu += r.medida.cpu_ms || 0; c.espera += r.medida.espera_ms || 0; }
                            if (r.tipo === "filas") { c.devueltas += r.filas || 0; c.mas = c.mas || !!r.mas; }
                            else if (r.afectadas > 0) c.cambiadas += r.afectadas;
                        }
                        return c;
                    }

                    TextMetrics { id: letraTabla; font.family: theme.mono; font.pixelSize: theme.small; text: "M" }

                    header: Item {
                        width: salida.anchoUtil
                        height: cabeceraSalida.implicitHeight + 12
                        visible: salida.count > 0

                        ColumnLayout {
                            id: cabeceraSalida
                            width: parent.width
                            spacing: 10

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 18

                                Column {
                                    spacing: 0
                                    Text {
                                        text: consulta.ms(salida.cifras.total)
                                        color: theme.ink
                                        font.pixelSize: Math.round(theme.body * 1.9)
                                        font.family: theme.mono
                                        font.weight: Font.Bold
                                    }
                                    Text {
                                        text: "Tiempo de ejecución"
                                        color: theme.ink_faint
                                        font.pixelSize: theme.tiny
                                        font.family: theme.ui
                                        font.capitalization: Font.AllUppercase
                                        font.letterSpacing: 0.6
                                    }
                                }
                                Rectangle { implicitWidth: 1; Layout.fillHeight: true; Layout.topMargin: 4; Layout.bottomMargin: 4; color: theme.border }
                                Flow {
                                    Layout.fillWidth: true
                                    spacing: 18
                                    Repeater {
                                        model: {
                                            var c = salida.cifras, v = [];
                                            v.push({ n: "Sentencias", v: String(c.bien + c.mal) });
                                            v.push({ n: "Bien", v: "✓ " + c.bien });
                                            if (c.mal) v.push({ n: "Con error", v: "✗ " + c.mal });
                                            v.push({ n: "Filas devueltas", v: Cifras.numero(c.devueltas) + (c.mas ? "+" : "") });
                                            if (c.cambiadas) v.push({ n: "Filas cambiadas", v: Cifras.numero(c.cambiadas) });
                                            v.push({ n: "CPU / espera", v: consulta.ms(c.cpu) + " / " + consulta.ms(c.espera) });
                                            if (c.servidor) v.push({ n: "Motor", v: c.servidor });
                                            if (consulta.horaEjecucion) v.push({ n: "Ejecutado", v: consulta.horaEjecucion });
                                            return v;
                                        }
                                        delegate: Column {
                                            required property var modelData
                                            spacing: 1
                                            Text {
                                                text: modelData.v
                                                color: theme.ink
                                                font.pixelSize: theme.body
                                                font.family: theme.mono
                                                font.weight: Font.DemiBold
                                            }
                                            Text {
                                                text: modelData.n
                                                color: theme.ink_faint
                                                font.pixelSize: theme.tiny
                                                font.family: theme.ui
                                            }
                                        }
                                    }
                                }
                                IconButton {
                                    quiet: true
                                    visible: salida.count > 1
                                    iconName: salida.algunaAbierta ? "chevron-right" : "chevron-down"
                                    tip: salida.algunaAbierta ? "Plegar todas (sólo el resumen)" : "Desplegar todas"
                                    onClicked: salida.plegarTodas(salida.algunaAbierta)
                                }
                                IconButton {
                                    quiet: true
                                    iconName: "copy"
                                    tip: "Copiar el informe de tiempos"
                                    onClicked: { app.copyText(consulta.informeTiempos()); consulta.aviso("Informe copiado."); }
                                }
                            }

                            // Ensayo: aviso de que nada quedó guardado.
                            Rectangle {
                                Layout.fillWidth: true
                                visible: !!salida.cifras.ensayo
                                implicitHeight: ensayoTexto.implicitHeight + 12
                                radius: theme.radius_small
                                color: "transparent"
                                border.width: 1
                                border.color: theme.border_strong
                                Text {
                                    id: ensayoTexto
                                    x: 10
                                    width: parent.width - 20
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: "↺  " + salida.cifras.ensayo
                                    wrapMode: Text.WordWrap
                                    color: theme.ink_dim
                                    font.pixelSize: theme.small
                                    font.family: theme.ui
                                }
                            }

                            // La cascada: un tramo por sentencia, su ancho es su parte del total.
                            Item {
                                Layout.fillWidth: true
                                implicitHeight: 14
                                clip: true
                                Row {
                                    id: cascada
                                    spacing: 2
                                    readonly property real util: parent.width - spacing * Math.max(0, salida.count - 1)
                                    Repeater {
                                        model: salida.model
                                        delegate: Rectangle {
                                            id: tramo
                                            required property var modelData
                                            required property int index
                                            readonly property real t: consulta.tiempoDe(modelData.r)
                                            readonly property bool fallo: modelData.r.tipo === "error"
                                            width: Math.max(3, salida.cifras.total > 0 ? cascada.util * t / salida.cifras.total : cascada.util / Math.max(1, salida.count))
                                            height: 14
                                            radius: 2
                                            color: fallo ? "transparent" : salida.resaltada === index || salida.currentIndex === index ? theme.ink : theme.ink_dim
                                            border.width: fallo ? 1 : 0
                                            border.color: theme.ink
                                            Behavior on color { ColorAnimation { duration: theme.fast } }
                                            MouseArea {
                                                anchors.fill: parent
                                                hoverEnabled: true
                                                cursorShape: Qt.PointingHandCursor
                                                onEntered: salida.resaltada = tramo.index
                                                onExited: if (salida.resaltada === tramo.index) salida.resaltada = -1
                                                onClicked: { salida.currentIndex = tramo.index; salida.positionViewAtIndex(tramo.index, ListView.Beginning); }
                                            }
                                        }
                                    }
                                }
                            }
                            Text {
                                Layout.fillWidth: true
                                readonly property var elegida: salida.resaltada >= 0 && salida.resaltada < salida.count ? salida.model[salida.resaltada] : null
                                text: elegida
                                      ? "#" + elegida.n + "  " + consulta.verbo(elegida.r.sql) + " · " + consulta.ms(consulta.tiempoDe(elegida.r))
                                        + " · " + consulta.parte(consulta.tiempoDe(elegida.r), salida.cifras.total) + " del total"
                                      : "Cada tramo es una sentencia y su ancho, la parte del tiempo total. Pulsa uno para ir a ella. Teclado: ↑↓ elegir · Espacio plegar · Intro abrir en la rejilla."
                                elide: Text.ElideRight
                                color: elegida ? theme.ink : theme.ink_faint
                                font.pixelSize: theme.tiny
                                font.family: elegida ? theme.mono : theme.ui
                            }
                        }
                    }

                    delegate: Rectangle {
                        id: bloque
                        required property var modelData
                        required property int index
                        readonly property var r: modelData.r
                        readonly property real t: consulta.tiempoDe(r)
                        readonly property bool fallo: r.tipo === "error"
                        readonly property var muestra: r.tipo === "filas" && r.modelo ? r.modelo.muestra(25) : null
                        readonly property bool encima: bloqueRaton.containsMouse || salida.resaltada === index
                        readonly property bool elegida: salida.currentIndex === index
                        readonly property bool plegada: !!salida.plegadas[index]
                        width: salida.anchoUtil
                        height: bloqueColumna.implicitHeight + 24
                        radius: theme.radius
                        color: theme.surface
                        border.width: elegida && salida.activeFocus ? 2 : 1
                        border.color: elegida ? theme.ink : encima ? theme.border_strong : theme.border
                        Behavior on border.color { ColorAnimation { duration: theme.fast } }

                        MouseArea {
                            id: bloqueRaton
                            anchors.fill: parent
                            hoverEnabled: true
                            onClicked: { salida.currentIndex = bloque.index; salida.forceActiveFocus(); }
                        }

                        Column {
                            id: bloqueColumna
                            x: 14
                            y: 12
                            width: parent.width - 28
                            spacing: 10

                            // Número, verbo, estado y el tiempo bien a la vista.
                            RowLayout {
                                width: parent.width
                                spacing: 10
                                Item {
                                    implicitWidth: 16
                                    implicitHeight: 20
                                    Icon {
                                        anchors.centerIn: parent
                                        name: bloque.plegada ? "chevron-right" : "chevron-down"
                                        size: 10
                                        tint: plegarRaton.containsMouse ? theme.ink : theme.ink_faint
                                    }
                                    MouseArea {
                                        id: plegarRaton
                                        anchors.fill: parent
                                        anchors.margins: -6
                                        hoverEnabled: true
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: { salida.currentIndex = bloque.index; salida.plegar(bloque.index); }
                                    }
                                }
                                Rectangle {
                                    implicitWidth: numeroTexto.implicitWidth + 12
                                    implicitHeight: 20
                                    radius: theme.radius_small
                                    color: "transparent"
                                    border.width: 1
                                    border.color: theme.border_strong
                                    Text {
                                        id: numeroTexto
                                        anchors.centerIn: parent
                                        text: "#" + bloque.modelData.n
                                        color: theme.ink_dim
                                        font.pixelSize: theme.tiny
                                        font.family: theme.mono
                                    }
                                }
                                Text {
                                    text: consulta.verbo(bloque.r.sql)
                                    color: theme.ink
                                    font.pixelSize: theme.small
                                    font.family: theme.mono
                                    font.weight: Font.Bold
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: bloque.fallo ? "✗  Error"
                                          : bloque.r.tipo === "filas" ? "✓  " + Cifras.numero(bloque.r.filas) + (bloque.r.mas ? "+" : "") + (bloque.r.filas === 1 ? " fila" : " filas")
                                          : bloque.r.afectadas > 0 ? "✓  " + Cifras.numero(bloque.r.afectadas) + (bloque.r.afectadas === 1 ? " fila cambiada" : " filas cambiadas")
                                          : "✓  Hecho"
                                    elide: Text.ElideRight
                                    color: bloque.fallo ? theme.ink : theme.ink_dim
                                    font.pixelSize: theme.small
                                    font.family: theme.ui
                                    font.weight: bloque.fallo ? Font.DemiBold : Font.Normal
                                }
                                Text {
                                    text: consulta.parte(bloque.t, salida.cifras.total)
                                    color: theme.ink_faint
                                    font.pixelSize: theme.tiny
                                    font.family: theme.mono
                                }
                                IconButton {
                                    quiet: true
                                    visible: !!bloque.muestra && bloque.muestra.columnas.length > 0
                                    iconName: "copy"
                                    tip: "Copiar las filas como CSV, Markdown, JSON o INSERT"
                                    onClicked: {
                                        salida.currentIndex = bloque.index;
                                        menuCopiar.resultado = bloque.r;
                                        menuCopiar.popup();
                                    }
                                }
                                Rectangle {
                                    implicitWidth: tiempoTexto.implicitWidth + 16
                                    implicitHeight: 22
                                    radius: 11
                                    color: bloque.fallo ? "transparent" : theme.ink
                                    border.width: 1
                                    border.color: theme.ink
                                    Text {
                                        id: tiempoTexto
                                        anchors.centerIn: parent
                                        text: consulta.ms(bloque.t)
                                        color: bloque.fallo ? theme.ink : theme.ink_inverse
                                        font.pixelSize: theme.small
                                        font.family: theme.mono
                                        font.weight: Font.Bold
                                    }
                                }
                            }

                            // Su tiempo frente al de la más lenta.
                            Rectangle {
                                width: parent.width
                                height: 3
                                radius: 1.5
                                color: theme.raised
                                Rectangle {
                                    height: parent.height
                                    radius: 1.5
                                    width: salida.cifras.maximo > 0 ? parent.width * bloque.t / salida.cifras.maximo : 0
                                    color: bloque.fallo ? theme.ink_faint : theme.ink
                                }
                            }

                            // El SQL tal cual; pulsar lo señala en el editor, botón derecho lo copia.
                            Rectangle {
                                width: parent.width
                                visible: !bloque.plegada
                                height: sqlTexto.implicitHeight + 16
                                radius: theme.radius_small
                                color: theme.background
                                border.width: 1
                                border.color: theme.border
                                Rectangle { x: 0; width: 2; height: parent.height; radius: 1; color: bloque.fallo ? theme.ink : theme.border_strong }
                                Text {
                                    id: sqlTexto
                                    x: 12
                                    y: 8
                                    width: parent.width - 24
                                    text: (bloque.r.sql || "").trim()
                                    wrapMode: Text.WrapAnywhere
                                    maximumLineCount: 8
                                    elide: Text.ElideRight
                                    textFormat: Text.PlainText
                                    color: theme.ink
                                    font.pixelSize: theme.small
                                    font.family: theme.mono
                                }
                                MouseArea {
                                    anchors.fill: parent
                                    cursorShape: Qt.PointingHandCursor
                                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                                    onClicked: function (ev) {
                                        if (ev.button === Qt.RightButton) {
                                            app.copyText(bloque.r.sql || "");
                                            consulta.aviso("SQL copiado.");
                                        } else if (bloque.r.inicio >= 0 && bloque.r.fin > bloque.r.inicio) {
                                            editor.select(bloque.r.inicio, bloque.r.fin);
                                            editor.forceActiveFocus();
                                        }
                                    }
                                }
                            }

                            // Error: el mensaje de la base, entero.
                            Rectangle {
                                width: parent.width
                                visible: bloque.fallo && !bloque.plegada
                                height: visible ? errorTexto.implicitHeight + 16 : 0
                                radius: theme.radius_small
                                color: "transparent"
                                border.width: 1
                                border.color: theme.ink
                                Text {
                                    id: errorTexto
                                    x: 12
                                    y: 8
                                    width: parent.width - 24
                                    text: bloque.r.mensaje || ""
                                    wrapMode: Text.WordWrap
                                    textFormat: Text.PlainText
                                    color: theme.ink
                                    font.pixelSize: theme.small
                                    font.family: theme.mono
                                }
                            }

                            // Filas: tabla fija de las primeras, con rejilla de 1 px.
                            Flickable {
                                id: tablaFija
                                visible: !bloque.plegada && !!bloque.muestra && bloque.muestra.columnas.length > 0
                                width: Math.min(parent.width, contentWidth)
                                height: visible ? contentHeight : 0
                                contentWidth: marcoTabla.width
                                contentHeight: marcoTabla.height
                                flickableDirection: Flickable.HorizontalFlick
                                boundsBehavior: Flickable.StopAtBounds
                                clip: true
                                ScrollBar.horizontal: ThinScrollBar {}

                                Rectangle {
                                    id: marcoTabla
                                    readonly property var anchos: {
                                        var v = [], cols = bloque.muestra ? bloque.muestra.columnas : [];
                                        for (var i = 0; i < cols.length; i++)
                                            v.push(Math.round(Math.min(320, cols[i].ancho * letraTabla.advanceWidth + 20)));
                                        return v;
                                    }
                                    width: tablaColumna.width + 2
                                    height: tablaColumna.height + 2
                                    radius: theme.radius_small
                                    color: theme.border
                                    Column {
                                        id: tablaColumna
                                        x: 1
                                        y: 1
                                        spacing: 1
                                        Row {
                                            spacing: 1
                                            Repeater {
                                                model: bloque.muestra ? bloque.muestra.columnas : []
                                                delegate: Rectangle {
                                                    required property var modelData
                                                    required property int index
                                                    width: marcoTabla.anchos[index] || 80
                                                    height: 26
                                                    color: theme.raised
                                                    Text {
                                                        x: 10
                                                        width: parent.width - 20
                                                        anchors.verticalCenter: parent.verticalCenter
                                                        text: modelData.nombre
                                                        elide: Text.ElideRight
                                                        color: theme.ink
                                                        font.pixelSize: theme.small
                                                        font.family: theme.mono
                                                        font.weight: Font.Bold
                                                    }
                                                }
                                            }
                                        }
                                        Repeater {
                                            model: bloque.muestra ? bloque.muestra.filas : []
                                            delegate: Row {
                                                id: filaFija
                                                required property var modelData
                                                required property int index
                                                spacing: 1
                                                Repeater {
                                                    model: filaFija.modelData
                                                    delegate: Rectangle {
                                                        required property var modelData
                                                        required property int index
                                                        width: marcoTabla.anchos[index] || 80
                                                        height: 22
                                                        color: filaFija.index % 2 ? theme.surface : theme.background
                                                        Text {
                                                            x: 10
                                                            width: parent.width - 20
                                                            anchors.verticalCenter: parent.verticalCenter
                                                            text: modelData.t
                                                            elide: Text.ElideRight
                                                            textFormat: Text.PlainText
                                                            horizontalAlignment: modelData.k === "numero" ? Text.AlignRight : Text.AlignLeft
                                                            color: modelData.k === "nulo" ? theme.ink_faint : theme.ink
                                                            font.italic: modelData.k === "nulo"
                                                            font.pixelSize: theme.small
                                                            font.family: theme.mono
                                                        }
                                                    }
                                                }
                                            }
                                        }
                                    }
                                }
                            }

                            // Pie: cuántas se ven, y lo que costó por dentro.
                            RowLayout {
                                width: parent.width
                                visible: !bloque.fallo && !bloque.plegada
                                spacing: 12
                                Text {
                                    Layout.fillWidth: true
                                    text: {
                                        var m = bloque.r.medida || {}, p = [];
                                        if (m.cpu_ms !== undefined) p.push("CPU " + consulta.ms(m.cpu_ms));
                                        if (m.espera_ms !== undefined) p.push("espera " + consulta.ms(m.espera_ms));
                                        if (m.memoria) p.push("memoria " + (m.memoria.cambio > 0 ? "+" : "") + Cifras.tamano(m.memoria.cambio));
                                        if (m.bytes_resultado) p.push("≈ " + Cifras.tamano(m.bytes_resultado));
                                        if (m.filas_por_s) p.push(Cifras.numero(m.filas_por_s) + " filas/s");
                                        return p.join("  ·  ");
                                    }
                                    elide: Text.ElideRight
                                    color: theme.ink_faint
                                    font.pixelSize: theme.tiny
                                    font.family: theme.mono
                                }
                                Text {
                                    visible: bloque.modelData.rejilla >= 0
                                    text: (bloque.muestra && bloque.muestra.filas.length < bloque.r.filas
                                           ? "Se ven " + bloque.muestra.filas.length + " de " + Cifras.numero(bloque.r.filas) + (bloque.r.mas ? "+" : "") + " · "
                                           : "") + "Abrir en la rejilla →"
                                    color: verRaton.containsMouse ? theme.ink : theme.ink_dim
                                    font.pixelSize: theme.small
                                    font.family: theme.ui
                                    font.underline: verRaton.containsMouse
                                    MouseArea {
                                        id: verRaton
                                        anchors.fill: parent
                                        hoverEnabled: true
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: consulta.vistaAbajo = String(bloque.modelData.rejilla)
                                    }
                                }
                            }
                        }
                    }

                    Text {
                        anchors.centerIn: parent
                        width: parent.width - 40
                        horizontalAlignment: Text.AlignHCenter
                        visible: salida.count === 0
                        text: "Ejecuta una o varias sentencias (Ctrl+Mayús+Intro ejecuta todo) y aquí sale cada una con su resultado y su tiempo."
                        wrapMode: Text.WordWrap
                        color: theme.ink_faint
                        font.pixelSize: theme.body
                        font.family: theme.ui
                    }
                }

                // Lo que costó cada sentencia: tiempo, CPU, memoria del proceso y de la base.
                ListView {
                    id: rendimiento
                    anchors.fill: parent
                    anchors.margins: 6
                    visible: consulta.vistaAbajo === "rendimiento"
                    clip: true
                    spacing: 6
                    model: consulta.resultados.filter(function(r) { return !!r.medida; })
                    readonly property real maximo: {
                        var m = 0;
                        for (var i = 0; i < rendimiento.model.length; i++) m = Math.max(m, rendimiento.model[i].medida.total_ms || 0);
                        return m;
                    }
                    ScrollBar.vertical: ThinScrollBar {}
                    delegate: Rectangle {
                        id: ficha
                        required property var modelData
                        required property int index
                        readonly property var m: modelData.medida
                        readonly property var celdas: {
                            var c = [];
                            c.push({ n: "Tiempo total", v: consulta.ms(m.total_ms) });
                            c.push({ n: "CPU de Chimera", v: consulta.ms(m.cpu_ms) });
                            c.push({ n: "Esperando a la base", v: consulta.ms(m.espera_ms) });
                            if (m.filas !== undefined && modelData.tipo === "filas") {
                                c.push({ n: "Filas traídas", v: Cifras.numero(m.filas) + (modelData.mas ? "+" : "") });
                                c.push({ n: "Columnas", v: Cifras.numero(m.columnas) });
                                c.push({ n: "Tamaño del resultado", v: "≈ " + Cifras.tamano(m.bytes_resultado) });
                                if (m.filas_por_s) c.push({ n: "Filas por segundo", v: Cifras.numero(m.filas_por_s) });
                            }
                            if (m.afectadas !== undefined && m.afectadas !== null && m.afectadas >= 0)
                                c.push({ n: "Filas cambiadas", v: Cifras.numero(m.afectadas) });
                            if (m.memoria) {
                                c.push({ n: "Memoria antes", v: Cifras.tamano(m.memoria.antes) });
                                c.push({ n: "Memoria después", v: Cifras.tamano(m.memoria.despues) });
                                c.push({ n: "Cambio de memoria", v: (m.memoria.cambio > 0 ? "+" : "") + Cifras.tamano(m.memoria.cambio) });
                                c.push({ n: "Pico del proceso", v: Cifras.tamano(m.memoria.pico) });
                                if (m.memoria.privada) c.push({ n: "Memoria privada", v: Cifras.tamano(m.memoria.privada) });
                            }
                            var motor = m.motor || [];
                            for (var i = 0; i < motor.length; i++)
                                c.push({ n: motor[i].nombre, v: motor[i].unidad === "bytes" ? Cifras.tamano(motor[i].valor) : Cifras.numero(motor[i].valor) });
                            return c;
                        }
                        width: ListView.view.width
                        height: fichaColumna.implicitHeight + 20
                        radius: theme.radius_small
                        color: "transparent"
                        border.width: 1
                        border.color: theme.border
                        Column {
                            id: fichaColumna
                            x: 12
                            y: 10
                            width: parent.width - 24
                            spacing: 8
                            RowLayout {
                                width: parent.width
                                spacing: 10
                                Text {
                                    text: (ficha.index + 1) + "."
                                    color: theme.ink_faint
                                    font.pixelSize: theme.small
                                    font.family: theme.mono
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: (ficha.modelData.sql || "").replace(/\s+/g, " ")
                                    elide: Text.ElideRight
                                    color: theme.ink
                                    font.pixelSize: theme.small
                                    font.family: theme.mono
                                }
                                Text {
                                    text: consulta.ms(ficha.m.total_ms)
                                    color: theme.ink
                                    font.pixelSize: theme.small
                                    font.family: theme.mono
                                    font.weight: Font.DemiBold
                                }
                            }
                            // La parte de la CPU (relleno) y la de espera (hueco), a escala de la más lenta.
                            Rectangle {
                                width: parent.width
                                height: 6
                                radius: 3
                                color: theme.raised
                                Rectangle {
                                    height: parent.height
                                    radius: 3
                                    width: rendimiento.maximo > 0 ? parent.width * (ficha.m.total_ms || 0) / rendimiento.maximo : 0
                                    color: "transparent"
                                    border.width: 1
                                    border.color: theme.ink_dim
                                    Rectangle {
                                        height: parent.height
                                        radius: 3
                                        width: ficha.m.total_ms > 0 ? parent.width * Math.min(1, (ficha.m.cpu_ms || 0) / ficha.m.total_ms) : 0
                                        color: theme.ink
                                    }
                                }
                            }
                            Flow {
                                width: parent.width
                                spacing: 6
                                Repeater {
                                    model: ficha.celdas
                                    delegate: Rectangle {
                                        required property var modelData
                                        width: Math.max(150, celdaColumna.implicitWidth + 20)
                                        height: celdaColumna.implicitHeight + 12
                                        radius: theme.radius_small
                                        color: theme.surface
                                        Column {
                                            id: celdaColumna
                                            x: 10
                                            y: 6
                                            spacing: 1
                                            Text {
                                                text: modelData.n
                                                color: theme.ink_faint
                                                font.pixelSize: theme.tiny
                                                font.family: theme.ui
                                            }
                                            Text {
                                                text: modelData.v
                                                color: theme.ink
                                                font.pixelSize: theme.body
                                                font.family: theme.mono
                                            }
                                        }
                                    }
                                }
                            }
                            Text {
                                width: parent.width
                                visible: !!ficha.m.pista
                                text: ficha.m.pista || ""
                                wrapMode: Text.WordWrap
                                color: theme.ink_dim
                                font.pixelSize: theme.small
                                font.family: theme.ui
                            }
                        }
                    }
                    Text {
                        anchors.centerIn: parent
                        width: parent.width - 40
                        horizontalAlignment: Text.AlignHCenter
                        visible: rendimiento.count === 0
                        text: "Ejecuta algo y aquí sale lo que costó: tiempo, CPU, memoria y el trabajo de la base."
                        wrapMode: Text.WordWrap
                        color: theme.ink_faint
                        font.pixelSize: theme.body
                        font.family: theme.ui
                    }
                }

                // El plan: cada paso con su tiempo, sus filas y lo que conviene mirar.
                ColumnLayout {
                    id: vistaPlan
                    anchors.fill: parent
                    anchors.margins: 6
                    visible: consulta.vistaAbajo === "plan"
                    spacing: 6
                    readonly property var p: consulta.plan
                    readonly property bool hay: !!(p.pasos && p.pasos.length)

                    RowLayout {
                        Layout.fillWidth: true
                        visible: vistaPlan.hay
                        spacing: 6
                        Repeater {
                            model: {
                                var p = vistaPlan.p, c = [];
                                if (p.planificacion_ms !== undefined && p.planificacion_ms !== null) c.push({ n: "Planificar", v: consulta.ms(p.planificacion_ms) });
                                if (p.ejecucion_ms !== undefined && p.ejecucion_ms !== null) c.push({ n: "Ejecutar", v: consulta.ms(p.ejecucion_ms) });
                                if (p.total_ms !== undefined && p.total_ms !== null) c.push({ n: "Total", v: consulta.ms(p.total_ms) });
                                if (p.filas !== undefined && p.filas !== null) c.push({ n: "Filas", v: Cifras.numero(p.filas) });
                                c.push({ n: "Pasos", v: String(p.pasos ? p.pasos.length : 0) });
                                c.push({ n: "Medido", v: p.medido ? "sí (y deshecho)" : "no: estimación" });
                                return c;
                            }
                            delegate: Rectangle {
                                required property var modelData
                                Layout.preferredWidth: Math.max(96, totalColumna.implicitWidth + 20)
                                Layout.preferredHeight: totalColumna.implicitHeight + 10
                                radius: theme.radius_small
                                color: theme.surface
                                Column {
                                    id: totalColumna
                                    x: 10
                                    y: 5
                                    Text { text: modelData.n; color: theme.ink_faint; font.pixelSize: theme.tiny; font.family: theme.ui }
                                    Text { text: modelData.v; color: theme.ink; font.pixelSize: theme.body; font.family: theme.mono }
                                }
                            }
                        }
                        Item { Layout.fillWidth: true }
                        IconButton { quiet: true; iconName: "refresh"; tip: "Volver a medir"; enabled: !consulta.planCargando; onClicked: consulta.verPlan(true) }
                        IconButton { quiet: true; iconName: "copy"; tip: "Copiar el plan como texto"; onClicked: app.copyText(vistaPlan.p.texto || "") }
                    }

                    Repeater {
                        model: vistaPlan.p.avisos || []
                        delegate: Text {
                            required property var modelData
                            Layout.fillWidth: true
                            text: "•  " + modelData
                            wrapMode: Text.WordWrap
                            color: theme.ink_dim
                            font.pixelSize: theme.small
                            font.family: theme.ui
                        }
                    }

                    ListView {
                        id: pasosPlan
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        spacing: 2
                        model: vistaPlan.p.pasos || []
                        ScrollBar.vertical: ThinScrollBar {}
                        delegate: Rectangle {
                            id: paso
                            required property var modelData
                            readonly property var d: modelData
                            width: ListView.view.width
                            height: pasoColumna.implicitHeight + 12
                            radius: theme.radius_small
                            color: pasoRaton.containsMouse ? theme.raised : "transparent"
                            MouseArea { id: pasoRaton; anchors.fill: parent; hoverEnabled: true }
                            // Sangría por nivel, con una raya que une al paso con su padre.
                            Rectangle {
                                visible: paso.d.nivel > 0
                                x: 10 + (paso.d.nivel - 1) * 18 + 6
                                y: 0
                                width: 1
                                height: 14
                                color: theme.border_strong
                            }
                            Column {
                                id: pasoColumna
                                x: 10 + paso.d.nivel * 18
                                y: 6
                                width: parent.width - x - 10
                                spacing: 3
                                RowLayout {
                                    width: parent.width
                                    spacing: 8
                                    Text {
                                        text: paso.d.titulo
                                        color: theme.ink
                                        font.pixelSize: theme.small
                                        font.family: theme.ui
                                        font.weight: Font.DemiBold
                                        font.underline: paso.d.clase === "mapa"
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        text: paso.d.objeto || ""
                                        elide: Text.ElideRight
                                        color: theme.ink_dim
                                        font.pixelSize: theme.small
                                        font.family: theme.mono
                                    }
                                    Text {
                                        text: {
                                            var t = [];
                                            if (paso.d.propio_ms !== undefined && paso.d.propio_ms !== null) t.push("propio " + consulta.ms(paso.d.propio_ms));
                                            if (paso.d.tiempo_ms !== undefined && paso.d.tiempo_ms !== null) t.push("total " + consulta.ms(paso.d.tiempo_ms));
                                            if (paso.d.filas !== undefined && paso.d.filas !== null)
                                                t.push(Cifras.numero(paso.d.filas) + (paso.d.estimadas !== undefined && paso.d.estimadas !== null ? " / " + Cifras.numero(paso.d.estimadas) + " est." : "") + " filas");
                                            else if (paso.d.estimadas !== undefined && paso.d.estimadas !== null) t.push("≈ " + Cifras.numero(paso.d.estimadas) + " filas");
                                            if (paso.d.bucles > 1) t.push("× " + Cifras.numero(paso.d.bucles));
                                            if (paso.d.coste !== undefined && paso.d.coste !== null) t.push("coste " + Number(paso.d.coste).toFixed(1));
                                            return t.join("  ·  ");
                                        }
                                        color: theme.ink_faint
                                        font.pixelSize: theme.tiny
                                        font.family: theme.mono
                                    }
                                }
                                // Lo que pesa este paso frente al más caro.
                                Rectangle {
                                    width: parent.width
                                    height: 4
                                    radius: 2
                                    color: theme.raised
                                    Rectangle {
                                        width: parent.width * Math.max(0, Math.min(1, paso.d.peso || 0))
                                        height: parent.height
                                        radius: 2
                                        color: (paso.d.avisos || []).length ? theme.ink : theme.ink_dim
                                    }
                                }
                                Flow {
                                    width: parent.width
                                    spacing: 4
                                    visible: (paso.d.detalle || []).length > 0
                                    Repeater {
                                        model: paso.d.detalle || []
                                        delegate: Text {
                                            required property var modelData
                                            text: modelData.nombre + ": " + modelData.valor + "   "
                                            color: theme.ink_dim
                                            font.pixelSize: theme.tiny
                                            font.family: theme.ui
                                        }
                                    }
                                }
                                Repeater {
                                    model: paso.d.avisos || []
                                    delegate: Text {
                                        required property var modelData
                                        width: pasoColumna.width
                                        text: "▲  " + modelData
                                        wrapMode: Text.WordWrap
                                        color: theme.ink
                                        font.pixelSize: theme.small
                                        font.family: theme.ui
                                    }
                                }
                            }
                        }
                        Text {
                            anchors.centerIn: parent
                            width: parent.width - 40
                            horizontalAlignment: Text.AlignHCenter
                            visible: !vistaPlan.hay
                            text: consulta.planCargando ? "Analizando…"
                                  : vistaPlan.p.error ? "✗  " + vistaPlan.p.error
                                  : "Pon el cursor en una consulta y pulsa «Plan» (Ctrl+Mayús+E): se ejecuta, se mide y se deshace."
                            wrapMode: Text.WordWrap
                            color: vistaPlan.p.error ? theme.ink : theme.ink_faint
                            font.pixelSize: theme.body
                            font.family: theme.ui
                        }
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
    // Una fila por propuesta (las letras que casan, en negrita) y, abajo, qué es la
    // elegida: la firma de una función, el tipo y la clave de una columna, con qué
    // tablas se une una tabla… Sin animación: sale y cambia con cada tecla.
    Popup {
        id: completar
        property var lista: []
        property int elegida: 0
        property int largo: 0
        readonly property int fila: 24
        readonly property bool conAyuda: lista.some(function(p) { return !!p.ayuda; })
        readonly property var actual: lista[elegida] || ({})
        width: Math.min(480, Math.max(340, consulta.width * 0.42))
        height: Math.min(lista.length, 10) * fila + 8 + (conAyuda ? ayudaTira.height : 0)
        padding: 4
        focus: false
        closePolicy: Popup.CloseOnPressOutside
        background: Rectangle {
            color: theme.overlay
            radius: theme.radius_small + completar.padding + 1
            border.width: 1
            border.color: theme.border_strong
        }
        contentItem: Column {
            ListView {
                width: parent.width
                height: Math.min(completar.lista.length, 10) * completar.fila
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                model: completar.lista
                currentIndex: completar.elegida
                onCurrentIndexChanged: positionViewAtIndex(currentIndex, ListView.Contain)
                delegate: Rectangle {
                    required property var modelData
                    required property int index
                    width: ListView.view.width
                    height: completar.fila
                    radius: theme.radius_small
                    color: index === completar.elegida ? theme.accent_soft : "transparent"
                    Icon {
                        id: sugerenciaIcono
                        x: 6
                        anchors.verticalCenter: parent.verticalCenter
                        size: 12
                        name: modelData.tipo === "tabla" ? "table" : modelData.tipo === "vista" ? "eye"
                              : modelData.tipo === "columna" ? "minus" : modelData.tipo === "funcion" ? "build"
                              : modelData.tipo === "plantilla" ? "file" : modelData.tipo === "union" ? "link"
                              : modelData.tipo === "esquema" ? "database" : modelData.tipo === "tipo" ? "layers"
                              : modelData.tipo === "pragma" ? "settings" : modelData.tipo === "indice" ? "target"
                              : "code"
                        tint: index === completar.elegida ? theme.ink_dim : theme.ink_faint
                    }
                    Text {
                        anchors.left: sugerenciaIcono.right
                        anchors.leftMargin: 8
                        anchors.right: sugerenciaDe.left
                        anchors.rightMargin: 8
                        anchors.verticalCenter: parent.verticalCenter
                        text: consulta._resaltar(modelData.texto, modelData.marcas)
                        textFormat: Text.StyledText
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
                        width: Math.min(implicitWidth, parent.width * 0.45)
                        text: modelData.detalle
                        elide: Text.ElideRight
                        horizontalAlignment: Text.AlignRight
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
            // Qué es la elegida, en dos líneas como mucho.
            Item {
                id: ayudaTira
                visible: completar.conAyuda
                width: parent.width
                height: 38
                Rectangle { y: 3; width: parent.width; height: 1; color: theme.border }
                Text {
                    x: 8
                    y: 9
                    width: parent.width - 16
                    text: completar.actual.ayuda || ""
                    wrapMode: Text.WordWrap
                    maximumLineCount: 2
                    elide: Text.ElideRight
                    color: theme.ink_dim
                    font.pixelSize: theme.tiny
                    font.family: theme.ui
                }
            }
        }
    }

    // ── archivos .sql y lo que no cabe en la barra ──
    // Copiar lo cargado de un resultado de la pestaña Salida, en el formato elegido.
    ThemedMenu {
        id: menuCopiar
        property var resultado: null
        menuWidth: 250
        function copiar(formato, nombre) {
            var r = resultado, n = r && r.modelo ? r.modelo.copiarComo(formato) : -1;
            consulta.aviso(n < 0 ? "No hay filas que copiar."
                           : "Copiadas " + Cifras.numero(n) + (n === 1 ? " fila" : " filas") + " como " + nombre
                             + (r.mas ? " (sólo las cargadas)." : "."));
        }
        ThemedMenuItem { text: "Como tabla Markdown"; onTriggered: menuCopiar.copiar("markdown", "Markdown") }
        ThemedMenuItem { text: "Como CSV"; onTriggered: menuCopiar.copiar("csv", "CSV") }
        ThemedMenuItem { text: "Como JSON"; onTriggered: menuCopiar.copiar("json", "JSON") }
        ThemedMenuItem { text: "Como sentencias INSERT"; onTriggered: menuCopiar.copiar("insert", "INSERT") }
    }
    ThemedMenu {
        id: menuMas
        menuWidth: 280
        ThemedMenuItem { text: "Abrir un .sql…"; onTriggered: abrirDialogo.open() }
        ThemedMenuItem {
            text: consulta.archivoSql ? "Guardar" : "Guardar como .sql…"
            hint: "Ctrl+S"
            onTriggered: consulta.archivoSql ? consulta.guardarSql(consulta.archivoSql) : guardarDialogo.open()
        }
        ThemedMenuItem { visible: consulta.archivoSql !== ""; text: "Guardar como .sql…"; onTriggered: guardarDialogo.open() }
        MenuLine {}
        ThemedMenuItem { text: "Plan sin ejecutar (sólo la estimación)"; onTriggered: consulta.verPlan(false) }
        ThemedMenuItem { text: "Formatear"; hint: "Ctrl+Mayús+F"; onTriggered: consulta.formatear() }
        ThemedMenuItem { text: "Completar"; hint: "Ctrl+Espacio"; onTriggered: { editor.forceActiveFocus(); consulta._sugerir(true); } }
    }
    FileDialog {
        id: abrirDialogo
        title: "Abrir un archivo SQL"
        fileMode: FileDialog.OpenFile
        nameFilters: ["SQL (*.sql)", "Texto (*.txt)", "Todos (*)"]
        onAccepted: consulta.abrirSql(String(selectedFile))
    }
    FileDialog {
        id: guardarDialogo
        title: "Guardar el SQL"
        fileMode: FileDialog.SaveFile
        defaultSuffix: "sql"
        nameFilters: ["SQL (*.sql)", "Todos (*)"]
        onAccepted: consulta.guardarSql(String(selectedFile))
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
            text: (consulta.ensayo ? "Es un ensayo: al final se deshace (salvo los cambios de estructura en MySQL, que se quedan). "
                   : consulta.transaccionAbierta ? "Va dentro de la transacción abierta: se puede deshacer con ROLLBACK hasta el COMMIT "
                                                   + "(salvo los cambios de estructura en MySQL, que se confirman al momento). "
                   : "Se ejecuta al momento y nada lo deshace. ")
                  + "Escribe <b>" + confirmar.nombre + "</b> para confirmarlo."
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
