// TerminalPanel.qml — una terminal de verdad, abajo del editor.
//
// `TerminalSession` (Python) trae lo que escribe ConPTY; `TerminalCore.js` lo
// interpreta (colores, cursor, pantalla alternativa…); aquí se pinta en un
// `Canvas` y se convierten ratón y teclado en lo que la shell espera.
//
// Además: selección con el ratón, copiar y pegar, historial con barra, Ctrl+clic
// en una ruta de error para abrirla en el editor, y sugerencias de comandos del
// proyecto mientras se escribe (Ctrl+Espacio las acepta; con la línea vacía,
// enseña lo que sueles escribir ahora). Al cerrar CODE guarda lo que había en
// pantalla y lo repone encima la próxima vez.
import QtQuick
import QtQuick.Controls.Basic
import chimera 1.0
import "TerminalCore.js" as Core

Item {
    id: root

    property string cwd: ""
    //: "pwsh" · "powershell" · "cmd" · "bash"; vacío = la predeterminada.
    property string shell: ""
    property bool loadProfile: true
    property bool started: false
    //: La shell terminó (`exit`, o se cayó): la pestaña lo enseña atenuada.
    property bool exited: false
    //: El marco en ámbar: la terminal activa cuando hay varias a la vista.
    property bool highlighted: false
    property int cols: 100
    property int rowsCount: 24
    readonly property string shellName: session.shellName
    property string title: ""
    //: Un programa en vez de una shell (ejecutar un .py desde el editor).
    property var program: []
    property string programLabel: ""
    readonly property bool isProgram: !!root.program && root.program.length > 0
    //: Variables para el programa ({nombre: valor}; null la quita). Las de Chimera R.
    property var environment: ({})
    //: Lo que se escribe al terminar el programa (vacío: el de un .py).
    property string finishedText: ""

    //: Todas las sugerencias de la carpeta (las pone `TerminalDock`).
    property var suggestionSource: []
    //: La raíz del proyecto (o la carpeta suelta): `cd` a la raíz y carpetas recientes.
    property string projectRoot: ""
    //: La carpeta del archivo abierto en el editor, para ofrecerla en `cd`.
    property string editorDir: ""
    //: Donde está la shell AHORA: la avisa ella al cambiar (ver `terminal.py`).
    readonly property string currentDir: { root._revision; return root.emu.cwdReport || root.cwd; }
    onCurrentDirChanged: if (root.started && root.emu.cwdReport) app.recordTerminalDir(root.projectRoot || root.cwd, root.currentDir)

    signal activated()
    //: Ctrl+clic sobre `ruta:línea` en la salida.
    signal openPathRequested(string path, int line)
    //: Se empezó a escribir un comando: el dock carga las sugerencias.
    signal wantsSuggestions()
    //: Un comando enviado con Intro, para la historia de la carpeta.
    signal commandEntered(string command)
    //: Pestaña de programa: terminó (con su código) o se pide volver a ejecutarlo.
    signal programFinished(int code)
    signal rerunRequested()
    //: Se mandó una línea (Intro o `runCommand`), también a un programa: Chimera R la da por ocupada.
    signal lineSent()

    property var emu: Core.create(100, 24)
    property int scrollOffset: 0            // líneas por encima del final
    property int _revision: 0               // sube con cada cambio: repinta

    readonly property string fontFamily: app.terminalFontFamily()
    readonly property int fontPx: 13

    function focusInput() { keyCatcher.forceActiveFocus(); }

    // Un comando como si se hubiera tecleado entero, más Intro.
    function runCommand(command) {
        if (!root.started) return;
        root.scrollOffset = 0;
        if (command.trim() !== "") root.commandEntered(command.trim());
        root._typed = "";
        root._inputLine = -1;
        root._screenTrusted = false;
        session.write(command + "\r");
        root.lineSent();
    }

    //: Bytes tal cual al programa, sin tocar lo tecleado (el Ctrl+C del botón «Detener» de Chimera R).
    function writeRaw(data) {
        if (root.started && !root.exited) session.write(data);
    }

    function start() {
        if (started) return;
        started = true;
        exited = false;
        if (root._sizeUsable()) {
            root.cols = root._fitCols;
            root.rowsCount = root._fitRows;
        }
        root.emu = Core.create(root.cols, root.rowsCount);
        if (!root.isProgram) {
            var previa = app.takeTerminalSession(root.cwd);
            if (previa.lines && previa.lines.length) {
                root.emu.restoreText(previa.lines, root._colorPrevia);
                root.emu.restoreText(["── sesión anterior · " + previa.when + " ──", ""], root._colorPrevia);
            }
        }
        root.scrollOffset = 0;
        root._clearSelection();
        session.program = root.program;
        session.programLabel = root.programLabel;
        session.environment = root.environment;
        session.start(root.cwd, root.cols, root.rowsCount, root.shell, root.loadProfile);
        root._repaint();
    }

    function stop() {
        if (started) session.stop();
        started = false;
    }

    function restart() {
        root.stop();
        root.exited = false;
        root.start();
    }

    //: El texto de la terminal para guardarlo al cerrar (ver `TerminalDock.closeAll`).
    function sessionLines() { return root.emu.plainText(400); }
    readonly property string _colorPrevia: "#6E7681"

    //: Escribe un comando sin ejecutarlo y deja el cursor `back` columnas antes del final.
    function insertCommand(command, back) {
        if (!root.started || root.exited) return;
        root.scrollOffset = 0;
        root._marcarInicio();
        var erase = "";
        for (var i = 0; root._typed && i < root._typed.length; i++) erase += "\x7f";
        var left = "";
        for (var j = 0; j < (back || 0); j++) left += "\x1b[D";
        session.write(erase + command + left);
        // Con el cursor en medio ya no se sabe qué hay escrito: al pulsar Intro se lee de la pantalla.
        root._typed = back > 0 ? null : command;
        root._screenTrusted = back > 0;
        root._contextual = null;
        root._predictOpen = false;
        root._suggestDismissed = true;
        root._suggestChosen = false;
    }

    function clear() {
        root.emu.scrollback = [];
        root.scrollOffset = 0;
        root._clearSelection();
        session.write("\x0c");
        root._repaint();
    }

    // ── el tamaño: las columnas y filas que caben de verdad ────────────────
    //: De `TextMetrics`, que avisa al cambiar la fuente: `fm.advanceWidth("M")` se
    //: evaluaba una vez, antes de llegar la monoespaciada, y medía 11 px en vez de 8
    //: (cada palabra salía separada de la siguiente).
    readonly property real cellW: celdaMetrics.advanceWidth
    readonly property real cellH: Math.ceil(fm.height)
    readonly property int _margin: 6
    readonly property int _fitCols: Math.max(10, Math.floor((width - 2 * _margin - 10) / Math.max(1, cellW)))
    readonly property int _fitRows: Math.max(4, Math.floor((height - 2 * _margin) / Math.max(1, cellH)))
    on_FitColsChanged: resizeTimer.restart()
    on_FitRowsChanged: resizeTimer.restart()

    // Con el panel plegado (alto 0) no se encoge la shell: al volver a abrirlo
    // ConPTY ya habría tirado lo que no le cabía.
    function _sizeUsable() { return root.width >= 40 && root.height >= 40; }

    Timer {
        id: resizeTimer
        interval: 120
        onTriggered: {
            if (!root._sizeUsable()) return;
            if (root._fitCols === root.cols && root._fitRows === root.rowsCount) return;
            root.cols = root._fitCols;
            root.rowsCount = root._fitRows;
            // Al cambiar el ancho las líneas se recolocan: el inicio de lo tecleado va con ellas,
            // y una selección por números de línea ya no señalaría lo mismo.
            var inicio = root._inputLine >= 0 ? {line: root._inputLine, col: root._inputCol} : null;
            root.emu.resize(root.cols, root.rowsCount, inicio ? [inicio] : []);
            if (inicio) { root._inputLine = inicio.line; root._inputCol = inicio.col; }
            root._clearSelection();
            root.scrollOffset = Math.min(root.scrollOffset, root._maxScroll());
            if (root.started) session.resize(root.cols, root.rowsCount);
            root._repaint();
        }
    }

    FontMetrics {
        id: fm
        font.family: root.fontFamily
        font.pixelSize: root.fontPx
    }
    TextMetrics {
        id: celdaMetrics
        font.family: root.fontFamily
        font.pixelSize: root.fontPx
        text: "M"
    }

    // ── la salida ───────────────────────────────────────────────────────────
    TerminalSession {
        id: session
        onOutput: function(text) {
            var before = root.emu.trimmed;
            root.emu.feed(text);
            var replies = root.emu.takeReplies();
            if (replies) session.write(replies);
            // Si el historial perdió líneas por arriba, la selección se mueve con él.
            var dropped = root.emu.trimmed - before;
            if (dropped > 0 && root._selActive) {
                root._selA = {line: root._selA.line - dropped, col: root._selA.col};
                root._selB = {line: root._selB.line - dropped, col: root._selB.col};
            }
            if (root.emu.title !== root.title) root.title = root.emu.title;
            if (root._resyncPending) resyncTimer.restart();
            if (root.scrollOffset > 0) root.scrollOffset = Math.min(root.scrollOffset, root._maxScroll());
            root._repaint();
        }
        onFinished: function() {
            root.exited = true;
            var code = session.exitCode();
            if (root.isProgram) {
                root.emu.feed("\r\n\x1b[90m[" + (root.finishedText || "terminó · Intro para volver a ejecutar")
                              + "]\x1b[0m\r\n");
                root.programFinished(code);
            } else {
                root.emu.feed("\r\n\x1b[90m[proceso terminado" + (code >= 0 ? " con código " + code : "")
                              + " · Intro para reiniciar]\x1b[0m\r\n");
            }
            root._repaint();
        }
    }

    function _maxScroll() { return root.emu.altActive ? 0 : root.emu.scrollback.length; }
    function _firstVisibleLine() { return root.emu.lineCount() - root.rowsCount - root.scrollOffset; }

    //: Con salida a chorro llegan trozos cada pocos ms: reiniciar el reloj en cada uno
    //: aplazaba el dibujo hasta el final. Va a ritmo fijo (más lento si componer costó),
    //: y si hace rato que no se dibuja —el eco de una tecla— va ya.
    property int _costePintado: 0
    property real _ultimoComponer: 0
    function _repaint() {
        root._revision++;
        if (repaintTimer.running) return;
        var ritmo = Math.max(16, Math.min(50, 3 * root._costePintado));
        repaintTimer.interval = Math.max(1, ritmo - (Date.now() - root._ultimoComponer));
        repaintTimer.start();
    }
    Timer {
        id: repaintTimer
        interval: 16
        onTriggered: root._componer()
    }

    // El texto va en una fila de `Text` por línea (glifos en caché, como el resto de la
    // app); el Canvas sólo pinta fondos, rayas, cursor y lo que no cabe en la rejilla.
    // Con `fillText` cada letra era un trazado: ~90 ms por pantalla con salida a chorro.
    property var _fondos: []          // x, y, ancho, alto, color · seguidos
    property var _sueltos: []         // carácter, x, y, fuente, color · celda a celda
    //: Lo que va en la fila de texto; el resto (cajas, emoji, CJK, marcas que se
    //: combinan, derecha a izquierda, anchos cero) se dibuja en su celda exacta.
    function _deRejilla(code) {
        return code < 0x300 || (code >= 0x370 && code < 0x590)
               || (code >= 0x2010 && code < 0x2028) || (code >= 0x2030 && code < 0x205F)
               || (code >= 0x2070 && code < 0x2500);
    }
    function _componer() {
        var t0 = Date.now();
        root._ultimoComponer = t0;
        var emu = root.emu, cw = root.cellW, ch = root.cellH;
        var cols = root.cols, rows = root.rowsCount;
        var ink = "" + theme.ink, fondo = "" + theme.background;
        var INV = Core.ATTR_INVERSE, HID = Core.ATTR_HIDDEN, DIM = Core.ATTR_DIM,
            UND = Core.ATTR_UNDERLINE, STR = Core.ATTR_STRIKE,
            BOLD = Core.ATTR_BOLD, ITA = Core.ATTR_ITALIC, RAYA = UND | STR, FORMA = BOLD | ITA | DIM;
        var family = "'" + root.fontFamily + "'", px = root.fontPx + "px ";
        var sel = root._selActive, sa = root._selA, sb = root._selB, selColor = null;
        if (sel) {
            if (sb.line < sa.line || (sb.line === sa.line && sb.col < sa.col)) { var tmp = sa; sa = sb; sb = tmp; }
            selColor = Qt.rgba(root._accent.r, root._accent.g, root._accent.b, 0.35);
        }
        var first = root._firstVisibleLine();
        var fondos = [], sueltos = [];
        for (var r = 0; r < rows; r++) {
            var fila = filasTexto.itemAt(r);
            var line = first + r;
            var row = emu.rowAt(line);
            var out = "";
            if (row) {
                var y = r * ch;
                var n = row.length < cols ? row.length : cols;
                // Lo seleccionado de esta fila, [s0, s1]; s0 > s1 si nada.
                var s0 = 1, s1 = 0;
                if (sel && line >= sa.line && line <= sb.line) {
                    s0 = line === sa.line ? sa.col : 0;
                    s1 = line === sb.line ? sb.col : cols - 1;
                }
                // Fondos, en tramos del mismo color.
                var hasta = s1 >= s0 ? cols : n;
                var runStart = 0, runColor = "";
                for (var c = 0; c <= hasta; c++) {
                    var bgc = "";
                    if (c < hasta) {
                        if (c >= s0 && c <= s1) bgc = "sel";
                        else if (c < n) {
                            var cb = row[c];
                            bgc = (cb.a & INV) ? (cb.f || ink) : cb.b;
                        }
                    }
                    if (bgc !== runColor) {
                        if (runColor !== "")
                            fondos.push(runStart * cw, y, (c - runStart) * cw, ch, runColor === "sel" ? selColor : runColor);
                        runStart = c;
                        runColor = bgc;
                    }
                }
                // Texto: un carácter por celda (lo que no es de la rejilla deja un blanco),
                // tramos del mismo estilo bajo una sola etiqueta.
                var abierto = "", cierre = "", estFg = ink, estA = 0, blancos = "";
                var rIni = -1, rTipo = 0, rColor = "";
                for (var k = 0; k <= n; k++) {
                    var cl = k < n ? row[k] : null;
                    var a = cl ? cl.a : 0;
                    var fg = cl ? ((a & INV) ? (cl.b || fondo) : (cl.f || ink)) : "";
                    // Subrayado y tachado: rayas en el Canvas, por tramos.
                    var tipo = cl && cl.w !== 0 ? (a & RAYA) : 0;
                    if (tipo !== rTipo || (tipo && fg !== rColor)) {
                        if (rTipo & UND) fondos.push(rIni * cw, y + ch - 2, (k - rIni) * cw, 1, rColor);
                        if (rTipo & STR) fondos.push(rIni * cw, y + Math.round(ch / 2), (k - rIni) * cw, 1, rColor);
                        rIni = k; rTipo = tipo; rColor = fg;
                    }
                    if (!cl) break;
                    var c0 = cl.c;
                    if (cl.w === 0 || c0 === " " || (a & HID)) { blancos += "&nbsp;"; continue; }
                    var code = c0.charCodeAt(0);
                    if (c0.length !== 1 || (code >= 0x300 && !root._deRejilla(code))) {
                        sueltos.push(c0, k * cw, y, ((a & ITA) ? "italic " : "") + ((a & BOLD) ? "bold " : "") + px + family, fg);
                        blancos += "&nbsp;";
                        continue;
                    }
                    var forma = a & FORMA;
                    if (fg !== estFg || forma !== estA) {
                        out += cierre + blancos;
                        blancos = "";
                        abierto = ""; cierre = "";
                        if (fg !== ink || (forma & DIM)) {
                            abierto = "<font color=\"" + ((forma & DIM) && fg.length === 7 ? "#8c" + fg.substring(1) : fg) + "\">";
                            cierre = "</font>";
                        }
                        if (forma & BOLD) { abierto += "<b>"; cierre = "</b>" + cierre; }
                        if (forma & ITA) { abierto += "<i>"; cierre = "</i>" + cierre; }
                        out += abierto;
                        estFg = fg; estA = forma;
                    } else if (blancos !== "") {
                        out += blancos;
                        blancos = "";
                    }
                    out += code === 38 ? "&amp;" : code === 60 ? "&lt;" : code === 62 ? "&gt;" : c0;
                }
                out += cierre;
            }
            if (fila && fila.text !== out) fila.text = out;
        }
        root._fondos = fondos;
        root._sueltos = sueltos;
        canvas.requestPaint();
        root._costePintado = Date.now() - t0;
    }

    // ── selección ───────────────────────────────────────────────────────────
    property bool _selActive: false
    property var _selA: ({line: 0, col: 0})
    property var _selB: ({line: 0, col: 0})

    function _clearSelection() { root._selActive = false; root._repaint(); }
    function hasSelection() {
        return root._selActive && (root._selA.line !== root._selB.line || root._selA.col !== root._selB.col);
    }
    function selectedText() { return root.hasSelection() ? root.emu.selectionText(root._selA, root._selB) : ""; }
    function copySelection() {
        var text = root.selectedText();
        if (text) app.copyText(text);
        return text !== "";
    }
    function selectAll() {
        root._selA = {line: 0, col: 0};
        root._selB = {line: root.emu.lineCount() - 1, col: root.cols - 1};
        root._selActive = true;
        root._repaint();
    }
    function paste(text) {
        if (text === undefined) text = app.clipboardText();
        if (!text || !root.started || root.exited) return;
        text = text.replace(/\r\n/g, "\r").replace(/\n/g, "\r");
        root.scrollOffset = 0;
        if (text.indexOf("\r") < 0 && root._typed !== null) root._typed += text; else root._typed = null;
        session.write(root.emu.bracketedPaste ? "\x1b[200~" + text + "\x1b[201~" : text);
    }
    function _cellAt(x, y) {
        var col = Math.max(0, Math.min(root.cols - 1, Math.floor((x - root._margin) / root.cellW)));
        var row = Math.max(0, Math.min(root.rowsCount - 1, Math.floor((y - root._margin) / root.cellH)));
        return {line: root._firstVisibleLine() + row, col: col};
    }
    function _isSelected(line, col) {
        if (!root._selActive) return false;
        var a = root._selA, b = root._selB;
        if (b.line < a.line || (b.line === a.line && b.col < a.col)) { var t = a; a = b; b = t; }
        if (line < a.line || line > b.line) return false;
        if (line === a.line && col < a.col) return false;
        if (line === b.line && col > b.col) return false;
        return true;
    }

    // ── autocompletado ──────────────────────────────────────────────────────
    //: Lo tecleado desde el último Intro, o `null` si ya no se puede saber
    //: (flechas, Tab, historial: la shell cambió la línea por su cuenta).
    property var _typed: ""
    property int _suggestIndex: 0
    property bool _suggestDismissed: false
    //: Se ha elegido con ↑↓. Sólo entonces Intro completa: la lista se abre sola
    //: al escribir, y un «git status» + Intro tiene que seguir ejecutándose.
    property bool _suggestChosen: false
    //: Lo que va detrás del comando (carpetas, ramas, scripts…), de
    //: `app.terminalCompletions`; va antes que los comandos enteros.
    property var _contextual: null
    //: Dónde empezó lo tecleado (línea absoluta y columna): tras Tab o las
    //: flechas la shell reescribe la línea y se vuelve a leer de la pantalla.
    property int _inputLine: -1
    property int _inputCol: 0
    property bool _resyncPending: false
    property bool _resyncQuiet: false
    //: Ctrl+Espacio con la línea vacía: lo que sueles escribir ahora (patrones aprendidos).
    property bool _predictOpen: false
    //: Lo tecleado se releyó de la pantalla: al pulsar Intro manda la línea entera de ahí.
    property bool _screenTrusted: false
    readonly property var _matches: {
        root._revision;
        var typed = root._typed;
        if (typed === null || root.emu.altActive) return [];
        if (typed.length < 1) {
            if (!root._predictOpen) return [];
            return (root.suggestionSource || []).filter(function(it) {
                return ["next", "routine", "pattern", "history"].indexOf(it.kind) >= 0;
            }).slice(0, 8);
        }
        var own = root._contextual || [];
        var low = typed.toLowerCase(), starts = [], contains = [], seen = {};
        for (var k = 0; k < own.length; k++) seen[own[k].command] = true;
        var src = root.suggestionSource || [];
        for (var i = 0; i < src.length; i++) {
            var cmd = src[i].command, l = cmd.toLowerCase();
            if (l === low || seen[cmd]) continue;
            if (l.indexOf(low) === 0) starts.push(src[i]);
            else if (low.length >= 2 && l.indexOf(low) > 0 && own.length === 0) contains.push(src[i]);
        }
        return own.concat(starts, contains).slice(0, 8);
    }
    readonly property bool suggestionsVisible: keyCatcher.activeFocus && root.started && !root.exited && !root.isProgram
        && !root._suggestDismissed && root._matches.length > 0 && root.scrollOffset === 0

    function acceptSuggestion(index) {
        var item = root._matches[index === undefined ? root._suggestIndex : index];
        if (!item || root._typed === null) return;
        if (item.back > 0) { root.insertCommand(item.command, item.back); return; }
        root._marcarInicio();
        root._predictOpen = false;
        var erase = "";
        for (var i = 0; i < root._typed.length; i++) erase += "\x7f";
        session.write(erase + item.command);
        // Una carpeta: la lista sigue abierta para entrar en la siguiente.
        if (item.follow) { root._setTyped(item.command); return; }
        root._typed = item.command;
        root._contextual = null;
        root._suggestDismissed = true;
        root._suggestChosen = false;
    }

    function _setTyped(value) {
        var wasEmpty = !root._typed;
        root._typed = value;
        root._predictOpen = false;
        root._suggestIndex = 0;
        root._suggestChosen = false;
        root._suggestDismissed = false;
        if (!value) {
            root._contextual = null;
        } else if (root.motor) {
            // Al proceso aparte: listar carpetas o preguntar a git aquí paraba cada tecla. Mientras
            // llega, sigue lo de antes que aún encaje con lo escrito (la lista no parpadea).
            var bajo = value.toLowerCase();
            if (root._contextual) root._contextual = root._contextual.filter(function(it) {
                return it.command.toLowerCase().indexOf(bajo) === 0;
            });
            root._pedidoContextual = root.motor.completarTerminal(root._idTerminal, value, root.currentDir,
                                                                   root.projectRoot || root.cwd,
                                                                   root.shell || root.shellName, root.editorDir);
        } else {
            root._contextual = app.terminalCompletions(value, root.currentDir, root.projectRoot || root.cwd,
                                                       root.shell || root.shellName, root.editorDir);
        }
        if (wasEmpty && value) root.wantsSuggestions();
    }
    //: El proceso aparte de CODE (lo pasa `TerminalDock`); sin él, se completa aquí mismo.
    property var motor: null
    property int _pedidoContextual: 0
    readonly property string _idTerminal: "terminal-" + Math.floor(Math.random() * 1e9)
    Connections {
        target: root.motor
        function onTerminalCompletada(pedido, terminal, linea, lista) {
            if (pedido === root._pedidoContextual && linea === root._typed) root._contextual = lista;
        }
    }

    // La línea que la shell dejó escrita entre el inicio de lo tecleado y el
    // cursor (lo que haya a la derecha puede ser la predicción gris de PSReadLine).
    // Puede ocupar varias filas si no cabe: sólo si las partió el ajuste de línea.
    function _resyncFromScreen() {
        if (!root._resyncPending) return;
        root._resyncPending = false;
        var e = root.emu;
        if (root._inputLine < 0 || e.altActive) return;
        var first = root._inputLine - e.trimmed - e.scrollback.length;
        if (first < 0 || first > e.cy || (first === e.cy && e.cx < root._inputCol)) return;
        var text = "";
        for (var r = first; r <= e.cy; r++) {
            var row = e.screen[r];
            if (r < e.cy && !row.wrapped) return;
            var from = r === first ? root._inputCol : 0, to = r === e.cy ? e.cx : row.length;
            for (var c = from; c < to && c < row.length; c++) text += row[c].c;
        }
        var quiet = root._resyncQuiet;
        root._setTyped(text);
        root._screenTrusted = true;
        // El historial (↑↓) no abre la lista: sólo se sigue la pista.
        if (quiet) root._suggestDismissed = true;
    }

    Timer { id: resyncTimer; interval: 70; onTriggered: root._resyncFromScreen() }

    // Dónde empieza lo que se escribe: el cursor, justo tras el prompt.
    function _marcarInicio() {
        if (root._inputLine >= 0) return;
        root._inputLine = root.emu.trimmed + root.emu.scrollback.length + root.emu.cy;
        root._inputCol = root.emu.cx;
    }

    // La línea entera escrita tras el prompt, aunque el cursor esté en medio; se
    // para en lo tenue (la predicción gris de PSReadLine no es parte del comando).
    function _lineFromScreen() {
        var e = root.emu;
        if (root._inputLine < 0 || e.altActive) return null;
        var first = root._inputLine - e.trimmed - e.scrollback.length;
        if (first < 0 || first >= e.rows) return null;
        var text = "";
        for (var r = first; r < e.rows; r++) {
            var row = e.screen[r];
            for (var c = r === first ? root._inputCol : 0; c < row.length; c++) {
                if (row[c].a & Core.ATTR_DIM) return text.replace(/\s+$/, "");
                if (row[c].w !== 0) text += row[c].c;
            }
            if (!row.wrapped) break;
        }
        return text.replace(/\s+$/, "");
    }

    // Lo que se ejecuta al pulsar Intro. La pantalla sólo manda si ya se había
    // releído de ella (Tab, flechas, historial): si no, un eco atrasado recortaría.
    function _commandAtEnter() {
        var screen = (root._typed === null || root._screenTrusted) ? root._lineFromScreen() : null;
        if (screen) return screen.trim();
        return root._typed !== null ? root._typed.trim() : "";
    }

    function _resaltar(texto, marcas) {
        function esc(s) { return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/ /g, "&nbsp;"); }
        var salida = "", pos = 0;
        for (var i = 0; i < marcas.length; i++) {
            var a = marcas[i][0], b = marcas[i][1];
            if (a < pos || b > texto.length || a >= b) continue;
            salida += esc(texto.substring(pos, a)) + "<b><font color=\"" + root._accent + "\">"
                      + esc(texto.substring(a, b)) + "</font></b>";
            pos = b;
        }
        return salida + esc(texto.substring(pos));
    }

    // ── el dibujo ───────────────────────────────────────────────────────────
    Rectangle {
        anchors.fill: parent
        color: theme.background
        border.width: 1
        border.color: root.highlighted ? theme.accent : theme.border

        Canvas {
            id: canvas
            x: root._margin
            y: root._margin
            width: root.cols * root.cellW
            height: root.rowsCount * root.cellH
            renderStrategy: Canvas.Cooperative

            onPaint: {
                var ctx = getContext("2d");
                ctx.clearRect(0, 0, width, height);
                var f = root._fondos, i;
                for (i = 0; i < f.length; i += 5) {
                    ctx.fillStyle = f[i + 4];
                    ctx.fillRect(f[i], f[i + 1], f[i + 2], f[i + 3]);
                }
                var su = root._sueltos, fuente = "";
                ctx.textBaseline = "top";
                for (i = 0; i < su.length; i += 5) {
                    if (su[i + 3] !== fuente) { fuente = su[i + 3]; ctx.font = fuente; }
                    ctx.fillStyle = su[i + 4];
                    ctx.fillText(su[i], su[i + 1], su[i + 2]);
                }
                // El cursor: bloque con foco, marco sin él.
                var emu = root.emu, cw = root.cellW, ch = root.cellH;
                if (root.started && !root.exited && emu.cursorVisible && root.scrollOffset === 0) {
                    var cx = emu.cx * cw, cy = emu.cy * ch;
                    if (keyCatcher.activeFocus) {
                        ctx.globalAlpha = 0.55;
                        ctx.fillStyle = root._accent;
                        ctx.fillRect(cx, cy, cw, ch);
                        ctx.globalAlpha = 1.0;
                    } else {
                        ctx.strokeStyle = root._accent;
                        ctx.lineWidth = 1;
                        ctx.strokeRect(cx + 0.5, cy + 0.5, cw - 1, ch - 1);
                    }
                }
            }
        }
        Item {
            x: canvas.x
            y: canvas.y
            width: canvas.width
            height: canvas.height
            clip: true
            Repeater {
                id: filasTexto
                model: root.rowsCount
                Text {
                    y: index * root.cellH
                    height: root.cellH
                    font.family: root.fontFamily
                    font.pixelSize: root.fontPx
                    color: theme.ink
                    textFormat: Text.StyledText
                }
            }
        }

        // Barra del historial: fina, y sólo cuando hay historial que mirar.
        Rectangle {
            id: scrollTrack
            visible: root._maxScroll() > 0 || root.scrollOffset > 0
            anchors.right: parent.right
            anchors.rightMargin: 2
            y: 4
            width: 6
            height: parent.height - 8
            color: "transparent"
            readonly property int total: root.emu.lineCount() + (root._revision * 0)
            Rectangle {
                width: parent.width
                radius: 3
                color: thumbMouse.pressed ? theme.accent : theme.border_strong
                opacity: thumbMouse.containsMouse || thumbMouse.pressed || root.scrollOffset > 0 ? 0.9 : 0.5
                height: Math.max(24, scrollTrack.height * root.rowsCount / Math.max(1, scrollTrack.total))
                y: (scrollTrack.height - height)
                   * (1 - root.scrollOffset / Math.max(1, root._maxScroll()))
            }
            MouseArea {
                id: thumbMouse
                anchors.fill: parent
                hoverEnabled: true
                function _jump(mouseY) {
                    var frac = 1 - Math.max(0, Math.min(1, mouseY / scrollTrack.height));
                    root.scrollOffset = Math.round(frac * root._maxScroll());
                    root._repaint();
                }
                onPressed: function(mouse) { _jump(mouse.y); }
                onPositionChanged: function(mouse) { if (pressed) _jump(mouse.y); }
            }
        }

        // El ratón: seleccionar, desplazar, Ctrl+clic en rutas, menú.
        MouseArea {
            anchors.fill: parent
            anchors.rightMargin: 12
            acceptedButtons: Qt.LeftButton | Qt.RightButton | Qt.MiddleButton
            hoverEnabled: true
            cursorShape: Qt.IBeamCursor
            property int _clicks: 0

            onPressed: function(mouse) {
                keyCatcher.forceActiveFocus();
                if (mouse.button === Qt.RightButton) {
                    contextMenu.popup();
                    return;
                }
                if (mouse.button === Qt.MiddleButton) { root.paste(); return; }
                var at = root._cellAt(mouse.x, mouse.y);
                if (mouse.modifiers & Qt.ControlModifier) {
                    var link = root.emu.linkAt(at.line, at.col);
                    if (link) { root.openPathRequested(link.path, link.line); return; }
                }
                if (mouse.modifiers & Qt.ShiftModifier && root._selActive) {
                    root._selB = at;
                } else {
                    root._selA = at;
                    root._selB = at;
                    root._selActive = true;
                }
                root._repaint();
            }
            onPositionChanged: function(mouse) {
                if (!pressed || !(mouse.buttons & Qt.LeftButton)) return;
                if (mouse.y < 0 && root.scrollOffset < root._maxScroll()) root.scrollOffset++;
                else if (mouse.y > height && root.scrollOffset > 0) root.scrollOffset--;
                root._selB = root._cellAt(mouse.x, mouse.y);
                root._repaint();
            }
            onDoubleClicked: function(mouse) {
                var at = root._cellAt(mouse.x, mouse.y);
                var word = root.emu.wordAt(at.line, at.col);
                if (!word) return;
                root._selA = {line: at.line, col: word.from};
                root._selB = {line: at.line, col: word.to};
                root._selActive = true;
                tripleTimer.restart();
                root._repaint();
            }
            onClicked: function(mouse) {
                if (tripleTimer.running && mouse.button === Qt.LeftButton) {
                    var at = root._cellAt(mouse.x, mouse.y);
                    root._selA = {line: at.line, col: 0};
                    root._selB = {line: at.line, col: root.cols - 1};
                    root._selActive = true;
                    root._repaint();
                }
            }
            onReleased: {
                if (!root.hasSelection()) root._selActive = false;
                root._repaint();
            }
            onWheel: function(wheel) {
                var lines = wheel.angleDelta.y > 0 ? 3 : -3;
                if (root.emu.altActive) {
                    // vim, less, htop: la rueda son flechas, como en cualquier terminal.
                    var seq = lines > 0 ? "\x1b[A" : "\x1b[B";
                    session.write(seq + seq + seq);
                    return;
                }
                root.scrollOffset = Math.max(0, Math.min(root._maxScroll(), root.scrollOffset + lines));
                root._repaint();
            }
            Timer { id: tripleTimer; interval: 400 }
        }

        // El teclado.
        Item {
            id: keyCatcher
            anchors.fill: parent
            focus: true
            onActiveFocusChanged: {
                if (activeFocus) root.activated();
                if (root.started && root.emu.focusEvents) session.write(activeFocus ? "\x1b[I" : "\x1b[O");
                root._repaint();
            }

            // Casi todo va a la shell cuando la terminal tiene el foco. Se quedan
            // en la ventana los atajos que no tienen sentido dentro de una
            // consola: mostrar/ocultar terminal, cambiar de pestaña, los de
            // Ctrl+Mayús (buscar en el proyecto, guardar como…), Ctrl+S, Ctrl+B
            // (el árbol de archivos, como en VS Code) y el zoom.
            Keys.onShortcutOverride: function(event) {
                if (root._esAltGr(event)) { event.accepted = true; return; }
                var ctrl = event.modifiers & Qt.ControlModifier;
                var shift = event.modifiers & Qt.ShiftModifier;
                var k = event.key;
                var keepInWindow = (ctrl && (k === Qt.Key_QuoteLeft || k === Qt.Key_Tab || k === Qt.Key_Backtab
                                             || k === Qt.Key_S || k === Qt.Key_B || k === Qt.Key_Equal || k === Qt.Key_Plus
                                             || k === Qt.Key_Minus || k === Qt.Key_0))
                                   || (ctrl && shift && k !== Qt.Key_C && k !== Qt.Key_V)
                                   || ((event.modifiers & Qt.AltModifier) && k === Qt.Key_F4)
                                   // Ejecutar y depurar: F5, F9, F10 y F11 mandan en CODE aunque escribas aquí.
                                   || k === Qt.Key_F5 || k === Qt.Key_F9 || k === Qt.Key_F10 || k === Qt.Key_F11;
                event.accepted = !keepInWindow;
            }

            Keys.onPressed: function(event) {
                event.accepted = true;
                var mods = event.modifiers;
                var ctrl = (mods & Qt.ControlModifier) !== 0, shift = (mods & Qt.ShiftModifier) !== 0,
                    alt = (mods & Qt.AltModifier) !== 0;
                var key = event.key;
                // AltGr llega como Ctrl+Alt: sin esto «\» salía como Ctrl+\ (y la
                // shell pintaba «<»), «@» como Ctrl+@ y «[» como Esc.
                if (root._esAltGr(event)) { ctrl = false; alt = false; }

                // Portapapeles: Ctrl+C copia si hay selección (si no, interrumpe).
                if ((ctrl && shift && key === Qt.Key_C) || (ctrl && !shift && key === Qt.Key_C && root.hasSelection())) {
                    root.copySelection();
                    root._clearSelection();
                    return;
                }
                if ((ctrl && key === Qt.Key_V) || (shift && key === Qt.Key_Insert)) { root.paste(); return; }

                // Ctrl+Espacio con la línea vacía: lo que sueles escribir ahora.
                if (ctrl && key === Qt.Key_Space && !root.suggestionsVisible && root._typed === ""
                        && root.started && !root.exited && !root.isProgram) {
                    root._predictOpen = true;
                    root._suggestIndex = 0;
                    root._suggestChosen = false;
                    root._suggestDismissed = false;
                    root.wantsSuggestions();
                    return;
                }

                // Sugerencias.
                if (root.suggestionsVisible) {
                    if ((ctrl && key === Qt.Key_Space) || (key === Qt.Key_Tab && !ctrl && !shift && !alt)) {
                        root.acceptSuggestion();
                        return;
                    }
                    // ↑↓ recorren la lista (con Alt también, como antes); el
                    // historial de la shell vuelve en cuanto se cierra con Esc.
                    if ((key === Qt.Key_Down || key === Qt.Key_Up) && !ctrl && !shift) {
                        var n = root._matches.length;
                        root._suggestIndex = (root._suggestIndex + (key === Qt.Key_Down ? 1 : n - 1)) % n;
                        root._suggestChosen = true;
                        return;
                    }
                    if ((key === Qt.Key_Return || key === Qt.Key_Enter) && root._suggestChosen && !ctrl && !alt) {
                        root.acceptSuggestion();
                        return;
                    }
                    if (key === Qt.Key_Escape) {
                        root._suggestDismissed = true;
                        root._suggestChosen = false;
                        root._predictOpen = false;
                        return;
                    }
                }

                // Historial de la terminal.
                if (shift && (key === Qt.Key_PageUp || key === Qt.Key_PageDown)) {
                    var page = root.rowsCount - 1;
                    root.scrollOffset = Math.max(0, Math.min(root._maxScroll(),
                        root.scrollOffset + (key === Qt.Key_PageUp ? page : -page)));
                    root._repaint();
                    return;
                }

                if (!root.started) return;
                if (root.exited) {
                    if (key === Qt.Key_Return || key === Qt.Key_Enter) {
                        if (root.isProgram) root.rerunRequested();
                        else root.restart();
                    }
                    return;
                }

                var seq = root._sequenceFor(event, ctrl, shift, alt);
                if (seq === "") return;
                root._trackTyping(event, ctrl, alt, key);
                if (root._selActive) root._clearSelection();
                root.scrollOffset = 0;
                session.write(seq);
            }
        }
    }

    property color _accent: theme.accent

    //: Ctrl+Alt con un carácter imprimible = AltGr de un teclado español (\ @ [ ] { } ~ #).
    function _esAltGr(event) {
        var m = event.modifiers;
        if (!(m & Qt.ControlModifier) || !(m & Qt.AltModifier) || event.text.length !== 1) return false;
        var c = event.text.charCodeAt(0);
        return c >= 32 && c !== 127;
    }

    function _trackTyping(event, ctrl, alt, key) {
        // Al empezar una línea: dónde queda el cursor tras el prompt.
        if (root._typed === "") root._marcarInicio();
        if (key === Qt.Key_Return || key === Qt.Key_Enter) {
            var command = root.isProgram ? "" : root._commandAtEnter();
            if (command !== "") root.commandEntered(command);
            root.lineSent();
            root._typed = "";
            root._contextual = null;
            root._inputLine = -1;
            root._screenTrusted = false;
            root._predictOpen = false;
            root._suggestDismissed = false;
            return;
        }
        if ((ctrl && key === Qt.Key_C) || key === Qt.Key_Escape) {
            root._typed = "";
            root._contextual = null;
            root._inputLine = -1;
            root._screenTrusted = false;
            root._predictOpen = false;
            return;
        }
        if (key === Qt.Key_Backspace && !ctrl && !alt) {
            if (root._typed) root._setTyped(root._typed.slice(0, -1));
            return;
        }
        if (!ctrl && !alt && event.text.length === 1 && event.text.charCodeAt(0) >= 32) {
            if (root._typed !== null) root._setTyped(root._typed + event.text);
            return;
        }
        // Flechas, Tab, Inicio/Fin…: la shell cambia la línea; se relee de la
        // pantalla en cuanto la redibuje.
        if (key !== Qt.Key_Shift && key !== Qt.Key_Control && key !== Qt.Key_Alt && key !== Qt.Key_Meta) {
            root._typed = null;
            root._contextual = null;
            if (root._inputLine >= 0) {
                root._resyncPending = true;
                root._resyncQuiet = key === Qt.Key_Up || key === Qt.Key_Down;
                resyncTimer.restart();
            }
        }
    }

    // Las secuencias de xterm, con el mismo código de modificadores
    // (1 + Mayús·1 + Alt·2 + Ctrl·4) que esperan PSReadLine y bash.
    function _sequenceFor(event, ctrl, shift, alt) {
        var key = event.key;
        var mod = 1 + (shift ? 1 : 0) + (alt ? 2 : 0) + (ctrl ? 4 : 0);
        var csi = "\x1b[";
        function cursorKey(letter) {
            if (mod > 1) return csi + "1;" + mod + letter;
            return (root.emu.appCursor ? "\x1bO" : csi) + letter;
        }
        function tilde(num) { return mod > 1 ? csi + num + ";" + mod + "~" : csi + num + "~"; }
        switch (key) {
        case Qt.Key_Up: return cursorKey("A");
        case Qt.Key_Down: return cursorKey("B");
        case Qt.Key_Right: return cursorKey("C");
        case Qt.Key_Left: return cursorKey("D");
        case Qt.Key_Home: return cursorKey("H");
        case Qt.Key_End: return cursorKey("F");
        case Qt.Key_Insert: return tilde(2);
        case Qt.Key_Delete: return tilde(3);
        case Qt.Key_PageUp: return tilde(5);
        case Qt.Key_PageDown: return tilde(6);
        case Qt.Key_F1: return mod > 1 ? csi + "1;" + mod + "P" : "\x1bOP";
        case Qt.Key_F2: return mod > 1 ? csi + "1;" + mod + "Q" : "\x1bOQ";
        case Qt.Key_F3: return mod > 1 ? csi + "1;" + mod + "R" : "\x1bOR";
        case Qt.Key_F4: return mod > 1 ? csi + "1;" + mod + "S" : "\x1bOS";
        case Qt.Key_F5: return tilde(15);
        case Qt.Key_F6: return tilde(17);
        case Qt.Key_F7: return tilde(18);
        case Qt.Key_F8: return tilde(19);
        case Qt.Key_F9: return tilde(20);
        case Qt.Key_F10: return tilde(21);
        case Qt.Key_F11: return tilde(23);
        case Qt.Key_F12: return tilde(24);
        case Qt.Key_Return: case Qt.Key_Enter: return alt ? "\x1b\r" : "\r";
        case Qt.Key_Backspace: return ctrl ? "\x08" : (alt ? "\x1b\x7f" : "\x7f");
        case Qt.Key_Tab: return shift ? csi + "Z" : "\t";
        case Qt.Key_Backtab: return csi + "Z";
        case Qt.Key_Escape: return "\x1b";
        case Qt.Key_Shift: case Qt.Key_Control: case Qt.Key_Alt: case Qt.Key_Meta: return "";
        }
        if (ctrl) {
            if (key >= Qt.Key_A && key <= Qt.Key_Z) {
                var code = String.fromCharCode(key - Qt.Key_A + 1);
                return alt ? "\x1b" + code : code;
            }
            if (key === Qt.Key_Space || key === Qt.Key_2 || key === Qt.Key_At) return "\x00";
            if (key === Qt.Key_BracketLeft) return "\x1b";
            if (key === Qt.Key_Backslash) return "\x1c";
            if (key === Qt.Key_BracketRight) return "\x1d";
            if (key === Qt.Key_Slash || key === Qt.Key_Underscore) return "\x1f";
        }
        if (event.text === "") return "";
        return alt ? "\x1b" + event.text : event.text;
    }

    // ── sugerencias: la ventanita encima del cursor ─────────────────────────
    Rectangle {
        id: suggestBox
        visible: root.suggestionsVisible
        z: 10
        readonly property real cursorX: root._margin + root.emu.cx * root.cellW + (root._revision * 0)
        readonly property real cursorY: root._margin + root.emu.cy * root.cellH + (root._revision * 0)
        width: Math.min(root.width - 16, 440)
        height: suggestList.contentHeight + hintRow.height + 6
        x: Math.max(8, Math.min(root.width - width - 8, cursorX - 8))
        y: cursorY - height - 4 > 4 ? cursorY - height - 4 : cursorY + root.cellH + 4
        radius: 5
        color: theme.overlay
        border.width: 1
        border.color: theme.border_strong

        ListView {
            id: suggestList
            x: 3
            y: 3
            width: parent.width - 6
            height: contentHeight
            interactive: false
            model: root._matches
            delegate: Rectangle {
                id: fila
                required property var modelData
                required property int index
                readonly property string icono: ({folder: "folder", file: "file", parent: "back", root: "home",
                                                  editor: "code", recent: "refresh", branch: "share",
                                                  module: "layers", project: "book"})[modelData.kind] || ""
                readonly property var marcas: modelData.marks || []
                width: suggestList.width
                height: 20
                radius: 3
                readonly property bool marcada: index === root._suggestIndex
                // La primera sale apenas marcada (Tab la completa); al elegir con ↑↓, en ámbar.
                color: marcada && root._suggestChosen ? theme.accent_soft
                     : (marcada || rowMouse.containsMouse) ? theme.raised : "transparent"
                border.width: marcada && !root._suggestChosen ? 1 : 0
                border.color: theme.border_strong

                Rectangle {
                    id: kindBadge
                    x: 4
                    anchors.verticalCenter: parent.verticalCenter
                    width: 26
                    height: 12
                    radius: 3
                    color: "transparent"
                    border.width: fila.icono ? 0 : 1
                    border.color: theme.border_strong
                    Icon {
                        anchors.centerIn: parent
                        visible: fila.icono !== ""
                        name: fila.icono
                        size: 11
                        tint: fila.modelData.kind === "folder" || fila.modelData.kind === "branch" ? theme.accent : theme.ink_dim
                    }
                    Text {
                        visible: fila.icono === ""
                        anchors.centerIn: parent
                        text: ({script: "bat", node: "npm", python: "py", chimera: "rq", git: "git",
                                build: "build", history: "usado", next: "luego", routine: "rutina",
                                pattern: "patrón"})[modelData.kind] || modelData.kind
                        color: ["history", "next", "routine", "pattern"].indexOf(modelData.kind) >= 0
                               ? theme.accent : theme.ink_faint
                        font.pixelSize: 8
                        font.family: theme.ui
                    }
                }
                Text {
                    id: cmdText
                    anchors.left: kindBadge.right
                    anchors.leftMargin: 6
                    anchors.verticalCenter: parent.verticalCenter
                    width: Math.min(implicitWidth, parent.width * 0.62)
                    elide: Text.ElideRight
                    textFormat: fila.marcas.length ? Text.StyledText : Text.PlainText
                    text: fila.marcas.length ? root._resaltar(modelData.label, fila.marcas) : modelData.label
                    color: fila.marcada && root._suggestChosen ? theme.accent : theme.ink
                    font.pixelSize: 11
                    font.family: root.fontFamily
                }
                Text {
                    anchors.left: cmdText.right
                    anchors.leftMargin: 10
                    anchors.right: parent.right
                    anchors.rightMargin: 8
                    anchors.verticalCenter: parent.verticalCenter
                    horizontalAlignment: Text.AlignRight
                    elide: Text.ElideRight
                    text: modelData.detail
                    color: theme.ink_faint
                    font.pixelSize: 10
                    font.family: theme.ui
                }
                MouseArea {
                    id: rowMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    onClicked: { root.acceptSuggestion(index); keyCatcher.forceActiveFocus(); }
                }
            }
        }
        Text {
            id: hintRow
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 3
            anchors.right: parent.right
            anchors.rightMargin: 8
            height: 13
            text: root._suggestChosen ? "Intro o Tab completar  ·  ↑↓ elegir  ·  Esc cerrar"
                : root._typed === "" ? "Lo que sueles escribir ahora  ·  Tab completar  ·  Esc cerrar"
                                     : "↑↓ elegir  ·  Tab completar  ·  Intro ejecutar  ·  Esc cerrar"
            color: theme.ink_faint
            font.pixelSize: 9
            font.family: theme.ui
        }
    }

    ThemedMenu {
        id: contextMenu
        menuWidth: 240
        itemHeight: 26
        checkColumn: false
        Action { property string hint: "Ctrl+C"; text: "Copiar"; enabled: root.hasSelection(); onTriggered: root.copySelection() }
        Action { property string hint: "Ctrl+V"; text: "Pegar"; onTriggered: root.paste() }
        Action { property string hint: ""; text: "Seleccionar todo"; onTriggered: root.selectAll() }
        MenuLine {}
        Action { property string hint: ""; text: "Limpiar la terminal"; onTriggered: root.clear() }
        Action { property string hint: ""; text: "Reiniciar la terminal"; onTriggered: root.restart() }
    }

    Text {
        anchors.centerIn: parent
        visible: !root.started
        text: "Sin abrir todavía."
        color: theme.ink_faint
        font.pixelSize: theme.small
        font.family: theme.ui
    }
}
