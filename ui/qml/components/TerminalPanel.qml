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
//
// Con las marcas OSC 133 de la shell (ver `terminal.py`): un punto en el margen por
// comando (bien, falló, en marcha), la línea revisada antes de Intro (subrayado y
// arreglo con Ctrl+.) y, si un comando falla, una ficha con el error y dónde está.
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
    //: Un servidor imprimió dónde escucha (`http://localhost:5173/`): el dock lo ofrece en PUERTOS.
    signal puertoVisto(int puerto, string url)
    //: Se empezó a escribir un comando: el dock carga las sugerencias.
    signal wantsSuggestions()
    //: Un comando enviado con Intro, para la historia de la carpeta.
    signal commandEntered(string command)
    //: Pestaña de programa: terminó (con su código) o se pide volver a ejecutarlo.
    signal programFinished(int code)
    signal rerunRequested()
    //: Se mandó una línea (Intro o `runCommand`), también a un programa: Chimera R la da por ocupada.
    signal lineSent()
    //: El último comando de la shell: «bien», «fallo» o "" (ninguno, o cmd sin código).
    property string lastStatus: ""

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
        if (command.trim() !== "" && root.emu.atPrompt && !root.isProgram) root.emu.markCommand(command.trim());
        root._olvidarLinea();
        root._fallo = null;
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
        // Una shell vuelve a abrirse donde se quedó (su último `cd`), no donde nació la pestaña.
        var donde = !root.isProgram && root.started ? root.emu.cwdReport : "";
        root.stop();
        root.exited = false;
        if (donde) root.cwd = donde;
        root.start();
    }

    //: Lo que corre ahora en la shell, tal como se tecleó; "" si está en el prompt, en una aplicación
    //: a pantalla completa (vim, less) o es un programa de pestaña (ése lo reinicia `restart`).
    readonly property string runningCommand: {
        root._revision;
        if (!root.started || root.exited || root.isProgram || root.emu.altActive || root.emu.atPrompt) return "";
        var lista = root.emu.commands;
        var ultimo = lista.length ? lista[lista.length - 1] : null;
        return ultimo && !ultimo.done ? ultimo.command : "";
    }
    //: Hay algo en marcha que Ctrl+C corta; y algo que se puede lanzar de nuevo (un programa, aunque ya acabara).
    readonly property bool running: root.started && !root.exited && (root.isProgram || root.runningCommand !== "")
    readonly property bool restartable: root.isProgram || root.runningCommand !== ""

    //: Reinicia el comando de la shell (un `npm run dev`): Ctrl+C —la terminal contesta sola a la pregunta
    //: de cmd, ver `interrumpir.py`— y, en cuanto vuelve el prompt, el mismo comando otra vez.
    property string _relanzar: ""
    property int _relanzarTic: 0
    property int _relanzarLibre: 0
    function restartCommand() {
        var comando = root.runningCommand;
        if (comando === "" || root._relanzar !== "") return false;
        root._relanzar = comando;
        root._relanzarTic = 0;
        root._relanzarLibre = 0;
        session.write("\x03");
        relanzarTimer.restart();
        return true;
    }
    Timer {
        id: relanzarTimer
        interval: 100
        repeat: true
        onTriggered: {
            root._relanzarTic++;
            // 15 s sin que la shell vuelva (el programa no hace caso al Ctrl+C): se deja como está.
            if (!root.started || root.exited || root._relanzarTic > 150) {
                root._relanzar = "";
                relanzarTimer.stop();
                return;
            }
            if (!root.emu.atPrompt) {
                root._relanzarLibre = 0;
                if (root._relanzarTic === 40) session.write("\x03");          // a los 4 s, otra pulsación
                return;
            }
            // El prompt lleva ya un momento: si se escribe nada más aparecer, PSReadLine aún no lee.
            root._relanzarLibre++;
            if (root._relanzarLibre < 2) return;
            var comando = root._relanzar;
            root._relanzar = "";
            relanzarTimer.stop();
            root.runCommand(comando);
        }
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
        // Sin mover la numeración: lo tecleado y los comandos se cuentan por línea absoluta.
        root.emu.clearScrollback();
        root.emu.commands = [];
        root._fallo = null;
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
    //: El margen izquierdo con el punto de cada comando (un programa no tiene comandos).
    readonly property int _gutter: root.isProgram ? root._margin : 16
    readonly property int _fitCols: Math.max(10, Math.floor((width - _gutter - _margin - 10) / Math.max(1, cellW)))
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
        onPuertoVisto: function(puerto, url) { root.puertoVisto(puerto, url); }
        onOutput: function(text) {
            var before = root.emu.trimmed;
            root.emu.feed(text);
            var replies = root.emu.takeReplies();
            if (replies) session.write(replies);
            var hechos = root.emu.takeFinished();
            if (hechos.length) root._alTerminar(hechos[hechos.length - 1]);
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
            selColor = "" + theme.selection;
        }
        var first = root._firstVisibleLine();
        var fondos = [], sueltos = [];
        // Abajo del todo se ve lo tecleado: sus colores (cmd y bash) y lo que la revisión subraya.
        var abajo = root.scrollOffset === 0;
        var entrada = abajo ? root._entradaVisible() : null, tinta = entrada ? entrada.tinta : null;
        root._ondas = entrada ? entrada.ondas : [];
        root._anclaR = entrada && entrada.ancla ? entrada.ancla[0] : -1;
        root._anclaC = entrada && entrada.ancla ? entrada.ancla[1] : -1;
        root._anclaFin = entrada ? entrada.fin : -1;
        // El cursor en bloque con foco: la letra de debajo, del color del fondo (celda invertida).
        var curR = -1, curC = -1;
        if (abajo && root.started && !root.exited && emu.cursorVisible && keyCatcher.activeFocus
                && emu.cursorShape === "block") { curR = emu.cy; curC = emu.cx; }
        var enlace = root._enlace;
        root._marcas = root.isProgram ? [] : root._marcasVisibles(first);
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
                    if (tinta && cl && !cl.f && !(a & INV) && tinta[r * cols + k]) fg = tinta[r * cols + k];
                    if (r === curR && k === curC && cl) fg = fondo;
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
                // Ctrl sobre una ruta: subrayada, como un enlace.
                if (enlace && enlace.line === line && enlace.from >= 0)
                    fondos.push(enlace.from * cw, y + ch - 1, (enlace.to - enlace.from + 1) * cw, 1, "" + theme.accent);
            }
            if (fila && fila.text !== out) fila.text = out;
        }
        root._fondos = fondos;
        root._sueltos = sueltos;
        canvas.requestPaint();
        if (!root.isProgram) margenCanvas.requestPaint();
        root._costePintado = Date.now() - t0;
    }

    // ── los comandos: un punto en el margen y una raya fina encima de cada prompt ──
    //: [fila, estado, comando] de los que se ven; estado: bien · fallo · neutro · corre · prompt.
    property var _marcas: []
    function _marcasVisibles(first) {
        var e = root.emu, salida = [], vistas = {};
        var recs = e.commandsBetween(first, first + root.rowsCount - 1);
        for (var i = 0; i < recs.length; i++) {
            var rec = recs[i], fila = rec.line - e.trimmed - first;
            var estado = !rec.done ? "corre"
                : (rec.notFound || rec.porSalida || (rec.code !== null && rec.code !== 0)) ? "fallo"
                : rec.code === 0 ? "bien" : "neutro";
            vistas[rec.line] = true;
            salida.push([fila, estado, rec]);
        }
        // El prompt de ahora: sólo la raya (aún no hay comando).
        if (e.atPrompt && e.promptStart && !vistas[e.promptStart.line]) {
            var f = e.promptStart.line - e.trimmed - first;
            if (f > 0 && f < root.rowsCount) salida.push([f, "prompt", null]);
        }
        return salida;
    }
    function _duracion(rec) {
        var ms = (rec.done ? rec.t1 : Date.now()) - rec.t0;
        if (ms < 1000) return ms + " ms";
        if (ms < 60000) return (ms / 1000).toFixed(1).replace(".", ",") + " s";
        return Math.floor(ms / 60000) + " min " + Math.round((ms % 60000) / 1000) + " s";
    }
    function _textoEstado(m) {
        var rec = m[2];
        if (!rec) return "";
        var que = m[1] === "corre" ? "En marcha"
            : m[1] === "bien" ? "Bien"
            : rec.notFound ? "No existe «" + rec.notFound + "»"
            : rec.code !== null && rec.code !== 0 ? "Falló con código " + rec.code
            : m[1] === "fallo" ? "Falló" : "Terminó (esta shell no da el código)";
        return rec.command + "\n" + que + " · " + root._duracion(rec) + "\nClic: copiar, ver la salida o repetir";
    }

    // ── el error del último comando que falló ───────────────────────────────
    //: {rec, info} con lo que sacó `app.terminalErrorDe` de la salida; null sin ficha.
    property var _fallo: null
    function _alTerminar(rec) {
        var fallo = !!rec.notFound || (rec.code !== null && rec.code !== 0);
        root._fallo = null;
        if (rec.code === 0 && !rec.notFound) { root.lastStatus = "bien"; return; }
        root.lastStatus = fallo ? "fallo" : "";
        if (root.isProgram) return;
        // Sin código (cmd) también se mira la salida: un traceback de Python es un fallo.
        var info = app.terminalErrorDe(root.emu.commandOutput(rec, 300), root.currentDir, rec.command,
                                       root.shell || root.shellName);
        // La consola ya dijo qué nombre no existe (OSC 9001): vale en cualquier idioma de Windows.
        if ((!info || !info.tipo) && rec.notFound)
            info = app.terminalErrorDe("'" + rec.notFound + "' is not recognized as an internal or external command",
                                       root.currentDir, rec.command, root.shell || root.shellName);
        if (info && info.tipo) {
            if (!fallo) { rec.porSalida = true; root.lastStatus = "fallo"; }
            root._fallo = {rec: rec, info: info};
        }
    }
    function _escribirParecido(nombre) {
        var f = root._fallo;
        if (!f) return;
        var resto = f.rec.command.replace(/^\s*\S+/, "");
        root._fallo = null;
        root.insertCommand(nombre + resto, 0);
        root._setTyped(nombre + resto);
        root._suggestDismissed = true;
        root.focusInput();
    }
    function _reEjecutar(command) {
        if (!root.started || root.exited) return;
        if (root._typed === null || !root.emu.atPrompt) { root.insertCommand(command, 0); return; }
        var erase = "";
        for (var i = 0; i < root._typed.length; i++) erase += "\x7f";
        if (erase) session.write(erase);
        root.runCommand(command);
    }

    // ── la revisión de lo tecleado (antes de Intro) ─────────────────────────
    //: Los de PSReadLine en PowerShell (ver `_PWSH_COLORES` en terminal.py): cmd y bash, iguales.
    readonly property var _tinta: ({comando: "#DCDCAA", palabra: "#C586C0", cadena: "#CE9178", numero: "#B5CEA8",
                                    variable: "#9CDCFE", comentario: "#6A9955", operador: "#D4D4D4",
                                    parametro: "#AAAAAA"})
    readonly property string _estiloShell: {
        var s = (root.shell || root.shellName || "").toLowerCase();
        return s.indexOf("bash") >= 0 ? "bash"
             : (s === "cmd" || s.indexOf("símbolo") >= 0 || s.indexOf("simbolo") >= 0) ? "cmd" : "pwsh";
    }
    //: {linea, problemas, tokens} de la última respuesta; `_problemas`, los que se enseñan ya.
    property var _revisada: null
    property var _problemas: []
    property var _ondas: []           // x, y, ancho, color · el subrayado ondulado
    property int _anclaR: -1          // celda donde empieza el primer problema
    property int _anclaC: -1
    property int _anclaFin: -1        // última fila de lo tecleado
    readonly property var _problema: root._problemas.length ? root._problemas[0] : null
    readonly property bool lintVisible: root._problema !== null && root._anclaR >= 0 && root.started && !root.exited
        && !root.isProgram && keyCatcher.activeFocus && root.scrollOffset === 0
    readonly property var _arreglable: {
        for (var i = 0; i < root._problemas.length; i++) if (root._problemas[i].arreglo) return root._problemas[i];
        return null;
    }

    function _recibirRevision(linea, rev) {
        root._revisada = {linea: linea, problemas: (rev && rev.problemas) || [], tokens: (rev && rev.tokens) || []};
        root._repaint();
        if (!root._revisada.problemas.length) { root._problemas = []; lintTimer.stop(); return; }
        // Lo que falla al final de la línea suele ser que aún no se terminó de escribir: se espera más.
        var alFinal = root._revisada.problemas.some(function(p) { return p.b >= linea.replace(/\s+$/, "").length; });
        lintTimer.interval = alFinal ? 1200 : 450;
        lintTimer.restart();
    }
    function _olvidarLinea() {
        root._problemas = [];
        root._revisada = null;
        lintTimer.stop();
        lintSinMotor.stop();
    }
    Timer {
        id: lintTimer
        interval: 450
        onTriggered: {
            if (root._revisada && root._revisada.linea === root._typed) {
                root._problemas = root._revisada.problemas;
                root._repaint();
            }
        }
    }
    //: Sin el proceso aparte, se revisa aquí al parar de escribir (no en cada tecla).
    Timer {
        id: lintSinMotor
        interval: 300
        onTriggered: {
            var linea = root._typed;
            if (linea && root.emu.atPrompt)
                root._recibirRevision(linea, app.terminalProblems(linea, root.currentDir, root.projectRoot || root.cwd,
                                                                  root.shell || root.shellName));
        }
    }
    function arreglarLinea() {
        var p = root._arreglable;
        if (!p || root._typed === null) return false;
        var nuevo = p.arreglo;
        root.insertCommand(nuevo, p.atras || 0);
        if (!(p.atras > 0)) { root._setTyped(nuevo); root._suggestDismissed = true; }
        else root._olvidarLinea();
        return true;
    }

    // Lo tecleado en pantalla, carácter a carácter con su celda [fila, col, fila, col…], para
    // subrayar o pintar un trozo donde está de verdad. Se para en lo tenue (la predicción).
    function _celdasEntrada() {
        var e = root.emu;
        if (root._inputLine < 0 || e.altActive) return null;
        var first = root._inputLine - e.trimmed - e.scrollback.length;
        if (first < 0 || first >= e.rows) return null;
        var texto = "", celdas = [];
        for (var r = first; r < e.rows; r++) {
            var row = e.screen[r];
            for (var c = r === first ? root._inputCol : 0; c < row.length; c++) {
                var cl = row[c];
                if (cl.a & Core.ATTR_DIM) return {texto: texto, celdas: celdas};
                if (cl.w === 0) continue;
                texto += cl.c;
                for (var k = 0; k < cl.c.length; k++) celdas.push(r, c);
            }
            if (!row.wrapped) break;
        }
        return {texto: texto, celdas: celdas};
    }

    //: Colores y subrayados de la línea; sólo si la pantalla enseña justo lo revisado.
    function _entradaVisible() {
        var rev = root._revisada;
        if (!rev || root._typed === null || rev.linea !== root._typed || !root.emu.atPrompt || root.isProgram) return null;
        var pinta = root._estiloShell !== "pwsh" && rev.tokens.length > 0, problemas = root._problemas;
        if (!pinta && !problemas.length) return null;
        var vista = root._celdasEntrada();
        if (!vista || vista.texto.replace(/\s+$/, "") !== rev.linea.replace(/\s+$/, "")) return null;
        var cel = vista.celdas, total = cel.length / 2, cols = root.cols, cw = root.cellW, ch = root.cellH;
        if (total === 0) return null;
        var salida = {tinta: null, ondas: [], ancla: null, fin: cel[cel.length - 2]};
        if (pinta) {
            salida.tinta = {};
            for (var t = 0; t < rev.tokens.length; t++) {
                var tk = rev.tokens[t], color = root._tinta[tk[2]];
                if (!color) continue;
                for (var i = tk[0]; i < tk[1] && i < total; i++) salida.tinta[cel[2 * i] * cols + cel[2 * i + 1]] = color;
            }
        }
        for (var p = 0; p < problemas.length; p++) {
            var pr = problemas[p], tono = pr.nivel === "error" ? "" + theme.danger : "" + theme.ink_dim;
            var a = Math.max(0, Math.min(pr.a, total - 1)), b = Math.max(a + 1, Math.min(pr.b, total));
            if (p === 0) salida.ancla = [cel[2 * a], cel[2 * a + 1]];
            // Por tramos de la misma fila (una línea larga ocupa varias).
            var fila = cel[2 * a], desde = cel[2 * a + 1], hasta = desde;
            for (var j = a + 1; j <= b; j++) {
                var fj = j < b ? cel[2 * j] : -1, cj = j < b ? cel[2 * j + 1] : -1;
                if (fj === fila && cj <= hasta + 1) { hasta = Math.max(hasta, cj); continue; }
                salida.ondas.push(desde * cw, fila * ch, (hasta - desde + 1) * cw, tono);
                fila = fj; desde = cj; hasta = cj;
            }
        }
        return salida;
    }

    // ── selección ───────────────────────────────────────────────────────────
    property bool _selActive: false
    property var _selA: ({line: 0, col: 0})
    property var _selB: ({line: 0, col: 0})
    //: {line, from, to} de la ruta o la dirección web bajo el ratón con Ctrl pulsado (se subraya).
    property var _enlace: null
    function _mirarEnlace(x, y, ctrl) {
        var nuevo = null;
        if (ctrl) {
            var at = root._cellAt(x, y), link = root.emu.linkAt(at.line, at.col);
            if (link) nuevo = {line: at.line, from: link.from, to: link.to};
        }
        var antes = root._enlace;
        if (!nuevo && !antes) return;
        if (nuevo && antes && nuevo.line === antes.line && nuevo.from === antes.from && nuevo.to === antes.to) return;
        root._enlace = nuevo;
        root._repaint();
    }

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
        var col = Math.max(0, Math.min(root.cols - 1, Math.floor((x - root._gutter) / root.cellW)));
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
        // La primera palabra: antes los comandos enteros que ya usas aquí que los nombres sueltos.
        if (/^\s*\S+$/.test(typed) && own.length) return starts.slice(0, 4).concat(own, starts.slice(4), contains).slice(0, 8);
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
        root._setTyped(item.command);           // y se revisa lo que quedó escrito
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
        // Lo subrayado era de la línea de antes: fuera ya; vuelve al parar de escribir.
        root._problemas = [];
        lintTimer.stop();
        if (!value) {
            root._contextual = null;
            root._revisada = null;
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
            lintSinMotor.restart();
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
        function onTerminalRevisada(pedido, terminal, linea, revision) {
            if (pedido === root._pedidoContextual && linea === root._typed && root.emu.atPrompt)
                root._recibirRevision(linea, revision);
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
            x: root._gutter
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
                var emu = root.emu, cw = root.cellW, ch = root.cellH;
                // Una raya finísima encima de cada prompt: separa un comando (y su salida) del anterior.
                var mk = root._marcas;
                ctx.fillStyle = theme.border;
                for (i = 0; i < mk.length; i++)
                    if (mk[i][0] > 0) ctx.fillRect(0, mk[i][0] * ch, width, 1);
                // El cursor, con la forma que pidió la shell: con foco, bloque macizo (la letra sale
                // invertida en `_componer`), raya o barra; sin foco, sólo el contorno.
                if (root.started && !root.exited && emu.cursorVisible && root.scrollOffset === 0) {
                    var cx = emu.cx * cw, cy = emu.cy * ch;
                    if (keyCatcher.activeFocus) {
                        ctx.fillStyle = root._accent;
                        if (emu.cursorShape === "underline") ctx.fillRect(cx, cy + ch - 2, cw, 2);
                        else if (emu.cursorShape === "bar") ctx.fillRect(cx, cy, 2, ch);
                        else ctx.fillRect(cx, cy, cw, ch);
                    } else {
                        ctx.strokeStyle = theme.ink_dim;
                        ctx.lineWidth = 1;
                        ctx.strokeRect(cx + 0.5, cy + 0.5, cw - 1, ch - 1);
                    }
                }
                // El subrayado ondulado de lo que la revisión ve mal (rojo si es error, gris si aviso).
                var ondas = root._ondas;
                ctx.lineWidth = 1;
                for (i = 0; i < ondas.length; i += 4) {
                    var ox = ondas[i], oy = ondas[i + 1] + ch - 2.5, ow = ondas[i + 2];
                    ctx.strokeStyle = ondas[i + 3];
                    ctx.beginPath();
                    ctx.moveTo(ox, oy);
                    for (var px = 0; px < ow; px += 2)
                        ctx.lineTo(ox + Math.min(ow, px + 2), oy + ((px / 2) % 2 === 0 ? 1.5 : -0.5));
                    ctx.stroke();
                }
            }
        }

        // El margen: un punto por comando (hueco = bien, macizo rojo = falló, anillo = en marcha).
        Canvas {
            id: margenCanvas
            visible: !root.isProgram
            x: 0
            y: root._margin
            width: root._gutter
            height: canvas.height
            renderStrategy: Canvas.Cooperative
            onPaint: {
                var ctx = getContext("2d");
                ctx.clearRect(0, 0, width, height);
                var mk = root._marcas, ch = root.cellH, cx = width / 2 + 1;
                ctx.lineWidth = 1;
                for (var i = 0; i < mk.length; i++) {
                    var estado = mk[i][1], cy = mk[i][0] * ch + ch / 2;
                    if (estado === "prompt" || mk[i][0] < 0) continue;
                    ctx.beginPath();
                    if (estado === "fallo") {
                        ctx.fillStyle = theme.danger;
                        ctx.arc(cx, cy, 3.5, 0, 2 * Math.PI);
                        ctx.fill();
                    } else if (estado === "corre") {
                        ctx.strokeStyle = theme.ink_dim;
                        ctx.arc(cx, cy, 3.5, 0, 2 * Math.PI);
                        ctx.stroke();
                        ctx.beginPath();
                        ctx.fillStyle = theme.ink_dim;
                        ctx.arc(cx, cy, 1.2, 0, 2 * Math.PI);
                        ctx.fill();
                    } else if (estado === "bien") {
                        ctx.strokeStyle = theme.ink_faint;
                        ctx.arc(cx, cy, 3, 0, 2 * Math.PI);
                        ctx.stroke();
                    } else {
                        ctx.fillStyle = theme.ink_faint;
                        ctx.arc(cx, cy, 1.8, 0, 2 * Math.PI);
                        ctx.fill();
                    }
                }
            }
        }
        MouseArea {
            id: margenMouse
            visible: !root.isProgram
            z: 2
            x: 0
            y: root._margin
            width: root._gutter
            height: canvas.height
            hoverEnabled: true
            acceptedButtons: Qt.LeftButton | Qt.RightButton
            property var marca: null
            cursorShape: marca ? Qt.PointingHandCursor : Qt.ArrowCursor
            function _en(y) {
                var fila = Math.floor(y / root.cellH);
                for (var i = 0; i < root._marcas.length; i++)
                    if (root._marcas[i][0] === fila && root._marcas[i][2]) return root._marcas[i];
                return null;
            }
            onPositionChanged: function(mouse) { marca = _en(mouse.y); }
            onExited: marca = null
            // Fuera de un punto, el clic sigue al de debajo (seleccionar desde el borde).
            onPressed: function(mouse) { if (!_en(mouse.y)) mouse.accepted = false; }
            onClicked: function(mouse) {
                var m = _en(mouse.y);
                if (!m) return;
                comandoMenu.rec = m[2];
                comandoMenu.popup();
            }
            ToolTip.visible: containsMouse && marca !== null
            ToolTip.delay: 400
            ToolTip.text: marca ? root._textoEstado(marca) : ""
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
            id: mainMouse
            anchors.fill: parent
            anchors.rightMargin: 12
            acceptedButtons: Qt.LeftButton | Qt.RightButton | Qt.MiddleButton
            hoverEnabled: true
            cursorShape: root._enlace ? Qt.PointingHandCursor : Qt.IBeamCursor
            property int _clicks: 0
            onExited: root._mirarEnlace(0, 0, false)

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
                    if (link) {
                        // Una dirección web va al navegador; lo demás, al editor.
                        if (link.url) app.abrirUrl(link.url);
                        else root.openPathRequested(link.path, link.line);
                        return;
                    }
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
                if (!pressed) { root._mirarEnlace(mouse.x, mouse.y, (mouse.modifiers & Qt.ControlModifier) !== 0); return; }
                if (!(mouse.buttons & Qt.LeftButton)) return;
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
                // Ctrl con el ratón encima de una ruta: se subraya ya, sin esperar a moverlo.
                if (key === Qt.Key_Control && mainMouse.containsMouse)
                    root._mirarEnlace(mainMouse.mouseX, mainMouse.mouseY, true);

                // Ctrl+. arregla la línea como propone la píldora de la revisión.
                if (ctrl && key === Qt.Key_Period && root.lintVisible && root._arreglable) {
                    root.arreglarLinea();
                    return;
                }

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

                // Esc con la línea vacía cierra la ficha del error.
                if (key === Qt.Key_Escape && root._fallo && root._typed === "" && !ctrl && !alt) {
                    root._fallo = null;
                    return;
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
            Keys.onReleased: function(event) {
                if (event.key === Qt.Key_Control) root._mirarEnlace(0, 0, false);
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
            // Desde aquí cuenta su duración y su resultado (el punto del margen).
            if (!root.isProgram && command !== "" && root.emu.atPrompt && !root.emu.altActive)
                root.emu.markCommand(command);
            root._olvidarLinea();
            root._fallo = null;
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
            root._olvidarLinea();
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
            root._olvidarLinea();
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
        readonly property real cursorX: root._gutter + root.emu.cx * root.cellW + (root._revision * 0)
        readonly property real cursorY: root._margin + root.emu.cy * root.cellH + (root._revision * 0)
        //: Si la píldora del error va encima de la línea, la lista sube por encima de ella.
        readonly property real techo: lintPill.visible && lintPill.arriba ? Math.min(cursorY, lintPill.y) : cursorY
        readonly property bool abajo: techo - height - 4 <= 4
        width: Math.min(root.width - 16, 480)
        height: suggestList.contentHeight + 36
        x: Math.max(8, Math.min(root.width - width - 8, cursorX - 30))
        y: abajo ? cursorY + root.cellH + 4 : techo - height - 4
        radius: theme.radius_small + 4
        color: theme.overlay
        border.width: 1
        border.color: theme.border_strong

        ListView {
            id: suggestList
            x: 4
            y: 4
            width: parent.width - 8
            height: contentHeight
            interactive: false
            model: root._matches
            delegate: Rectangle {
                id: fila
                required property var modelData
                required property int index
                // Un icono por clase: de un vistazo, carpeta, rama, opción o comando.
                readonly property string icono: ({folder: "folder", file: "file", parent: "back", root: "home",
                    editor: "code", recent: "history", branch: "branch", module: "layers", project: "book",
                    program: "run", cmdlet: "terminal", alias: "link", keyword: "code", builtin: "terminal",
                    "function": "code", flag: "settings", git: "branch", script: "run", node: "run",
                    python: "run", chimera: "quimera", build: "build", history: "history", next: "forward",
                    routine: "cycle", pattern: "cycle"})[modelData.kind] || "terminal"
                readonly property var marcas: modelData.marks || []
                readonly property bool marcada: index === root._suggestIndex
                // La primera, apenas marcada (Tab la completa); la elegida con ↑↓, con barra blanca.
                readonly property bool elegida: marcada && root._suggestChosen
                width: suggestList.width
                height: 24
                radius: theme.radius_small
                color: elegida ? theme.accent_soft : (marcada || rowMouse.containsMouse) ? theme.raised : "transparent"

                Rectangle {
                    visible: fila.elegida
                    x: 0
                    y: 5
                    width: 2
                    height: parent.height - 10
                    radius: 1
                    color: theme.accent
                }
                Icon {
                    id: kindIcon
                    x: 8
                    anchors.verticalCenter: parent.verticalCenter
                    name: fila.icono
                    size: 14
                    tint: fila.elegida ? theme.accent : theme.ink_dim
                }
                Text {
                    id: cmdText
                    anchors.left: kindIcon.right
                    anchors.leftMargin: 8
                    anchors.verticalCenter: parent.verticalCenter
                    width: Math.min(implicitWidth, parent.width * 0.62)
                    elide: Text.ElideRight
                    textFormat: fila.marcas.length ? Text.StyledText : Text.PlainText
                    text: fila.marcas.length ? root._resaltar(modelData.label, fila.marcas) : modelData.label
                    color: fila.elegida ? theme.accent : theme.ink
                    font.pixelSize: 12
                    font.family: root.fontFamily
                }
                Text {
                    anchors.left: cmdText.right
                    anchors.leftMargin: 12
                    anchors.right: parent.right
                    anchors.rightMargin: 8
                    anchors.verticalCenter: parent.verticalCenter
                    horizontalAlignment: Text.AlignRight
                    elide: Text.ElideRight
                    text: fila.modelData.detail || ({history: "usado aquí", next: "lo siguiente", routine: "rutina",
                                                     pattern: "patrón"})[fila.modelData.kind] || ""
                    color: theme.ink_faint
                    font.pixelSize: 11
                    font.family: theme.ui
                }
                MouseArea {
                    id: rowMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: { root.acceptSuggestion(index); keyCatcher.forceActiveFocus(); }
                }
            }
        }
        Rectangle {
            id: pistasRaya
            x: 1
            y: suggestList.y + suggestList.height + 4
            width: parent.width - 2
            height: 1
            color: theme.border
        }
        // Las teclas, dibujadas como teclas: qué hace cada una ahora mismo.
        Row {
            id: pistas
            x: 10
            y: pistasRaya.y + 5
            height: 18
            spacing: 12
            Repeater {
                model: root._suggestChosen ? [["Intro", "completar"], ["↑↓", "elegir"], ["Esc", "cerrar"]]
                     : root._typed === "" ? [["Tab", "completar"], ["↑↓", "elegir"], ["Esc", "cerrar"]]
                     : [["Tab", "completar"], ["↑↓", "elegir"], ["Intro", "ejecutar"], ["Esc", "cerrar"]]
                delegate: Row {
                    required property var modelData
                    spacing: 5
                    Tecla { texto: modelData[0] }
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        text: modelData[1]
                        color: theme.ink_faint
                        font.pixelSize: 11
                        font.family: theme.ui
                    }
                }
            }
        }
        Text {
            visible: root._typed === "" && pistas.width + implicitWidth + 30 < parent.width
            anchors.right: parent.right
            anchors.rightMargin: 10
            anchors.verticalCenter: pistas.verticalCenter
            text: "Lo que sueles escribir ahora"
            color: theme.ink_faint
            font.pixelSize: 11
            font.family: theme.ui
        }
    }

    // ── la píldora del error de la línea (junto a lo que falla, antes de Intro) ──
    Rectangle {
        id: lintPill
        visible: root.lintVisible
        z: 11
        readonly property bool esError: root._problema !== null && root._problema.nivel === "error"
        readonly property real anclaX: root._gutter + root._anclaC * root.cellW
        readonly property real bajoY: root._margin + (root._anclaFin + 1) * root.cellH + 3
        readonly property real sobreY: root._margin + root._anclaR * root.cellH - height - 3
        //: Debajo de lo tecleado si cabe; si no (la línea va abajo del todo), encima.
        readonly property bool arriba: bajoY + height > root.height - 4
        width: Math.min(root.width - 16, 560, pillRow.implicitWidth + 20)
        height: 28
        x: Math.max(8, Math.min(root.width - width - 8, anclaX - 10))
        y: arriba ? sobreY
           : (suggestBox.visible && suggestBox.abajo ? suggestBox.y + suggestBox.height + 4 : bajoY)
        radius: theme.radius_small + 4
        color: theme.overlay
        border.width: 1
        border.color: theme.border_strong

        Row {
            id: pillRow
            x: 10
            anchors.verticalCenter: parent.verticalCenter
            spacing: 8
            // Macizo rojo = error (no va a funcionar); anillo gris = aviso (puede que sí).
            Rectangle {
                anchors.verticalCenter: parent.verticalCenter
                width: 8
                height: 8
                radius: 4
                color: lintPill.esError ? theme.danger : "transparent"
                border.width: lintPill.esError ? 0 : 1
                border.color: theme.ink_dim
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                width: Math.min(implicitWidth, Math.min(root.width - 16, 560) - 60 - (fixBtn.visible ? fixBtn.width + 17 : 0)
                                - (masProblemas.visible ? masProblemas.implicitWidth + 8 : 0))
                elide: Text.ElideRight
                text: root._problema ? root._problema.mensaje : ""
                color: theme.ink
                font.pixelSize: 12
                font.family: theme.ui
            }
            Text {
                id: masProblemas
                visible: root._problemas.length > 1
                anchors.verticalCenter: parent.verticalCenter
                text: root._problemas.length === 2 ? "y 1 más" : "y " + (root._problemas.length - 1) + " más"
                color: theme.ink_faint
                font.pixelSize: 11
                font.family: theme.ui
            }
            Rectangle {
                visible: fixBtn.visible
                anchors.verticalCenter: parent.verticalCenter
                width: 1
                height: 14
                color: theme.border_strong
            }
            Rectangle {
                id: fixBtn
                visible: root._arreglable !== null
                anchors.verticalCenter: parent.verticalCenter
                width: fixRow.implicitWidth + 12
                height: 22
                radius: theme.radius_small
                color: fixMouse.containsMouse ? theme.raised : "transparent"
                scale: fixMouse.pressed && !theme.reducedMotion ? 0.96 : 1
                Behavior on scale { enabled: !theme.reducedMotion; NumberAnimation { duration: 150; easing.type: Easing.OutCubic } }
                Row {
                    id: fixRow
                    anchors.centerIn: parent
                    spacing: 6
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        text: root._arreglable ? (root._arreglable.etiqueta || "Arreglar") : ""
                        color: theme.accent
                        font.pixelSize: 12
                        font.family: theme.ui
                    }
                    Tecla { anchors.verticalCenter: parent.verticalCenter; texto: "Ctrl+." }
                }
                MouseArea {
                    id: fixMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: { root.arreglarLinea(); keyCatcher.forceActiveFocus(); }
                }
            }
        }
    }

    // ── la ficha del error del último comando (arriba a la derecha) ─────────
    Rectangle {
        id: falloCard
        visible: root._fallo !== null && root.started && !root.isProgram
        z: 9
        readonly property var info: root._fallo ? root._fallo.info : ({})
        anchors.top: parent.top
        anchors.topMargin: 10
        anchors.right: parent.right
        anchors.rightMargin: 20
        // Estrecha y a la derecha: lo de la izquierda (el traceback) sigue a la vista.
        width: Math.max(Math.min(root.width - 32, 300), Math.min(root.width * 0.55, 420))
        height: falloCol.implicitHeight + 22
        radius: theme.radius_small + 8
        color: theme.overlay
        border.width: 1
        border.color: theme.border_strong

        Column {
            id: falloCol
            x: 12
            y: 10
            width: parent.width - 24
            spacing: 7
            Item {
                width: parent.width
                height: 22
                Rectangle {
                    id: falloPunto
                    anchors.verticalCenter: parent.verticalCenter
                    width: 8
                    height: 8
                    radius: 4
                    color: theme.danger
                }
                Text {
                    id: falloTipo
                    anchors.left: falloPunto.right
                    anchors.leftMargin: 8
                    anchors.verticalCenter: parent.verticalCenter
                    width: Math.min(implicitWidth, parent.width - 130)
                    elide: Text.ElideRight
                    text: falloCard.info.tipo || ""
                    color: theme.ink
                    font.pixelSize: 13
                    font.weight: Font.DemiBold
                    font.family: theme.ui
                }
                Text {
                    anchors.left: falloTipo.right
                    anchors.leftMargin: 8
                    anchors.right: falloCerrar.left
                    anchors.rightMargin: 6
                    anchors.verticalCenter: parent.verticalCenter
                    elide: Text.ElideRight
                    text: falloCard.info.herramienta || ""
                    color: theme.ink_faint
                    font.pixelSize: 12
                    font.family: theme.ui
                }
                IconButton {
                    id: falloCerrar
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    implicitWidth: 22
                    implicitHeight: 22
                    iconName: "close"
                    iconSize: 12
                    quiet: true
                    tip: "Cerrar (Esc)"
                    onClicked: { root._fallo = null; keyCatcher.forceActiveFocus(); }
                }
            }
            Text {
                width: parent.width
                visible: text !== ""
                text: falloCard.info.mensaje || ""
                color: theme.ink
                wrapMode: Text.WrapAnywhere
                maximumLineCount: 2
                elide: Text.ElideRight
                font.pixelSize: 12
                font.family: root.fontFamily
            }
            // Dónde: como un enlace (abre el archivo en esa línea).
            Text {
                visible: !!falloCard.info.ruta
                width: Math.min(implicitWidth, parent.width)
                elide: Text.ElideMiddle
                text: (falloCard.info.visible || falloCard.info.ruta || "")
                      + (falloCard.info.linea ? ":" + falloCard.info.linea : "")
                color: lugarMouse.containsMouse ? theme.accent : theme.ink_dim
                font.underline: lugarMouse.containsMouse
                font.pixelSize: 12
                font.family: root.fontFamily
                MouseArea {
                    id: lugarMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: root.openPathRequested(falloCard.info.ruta, falloCard.info.linea || 0)
                }
            }
            Text {
                width: parent.width
                visible: text !== ""
                text: falloCard.info.explicacion || ""
                color: theme.ink_dim
                wrapMode: Text.Wrap
                maximumLineCount: 3
                elide: Text.ElideRight
                lineHeight: 1.15
                font.pixelSize: 12
                font.family: theme.ui
            }
            Flow {
                width: parent.width
                spacing: 6
                IconButton {
                    visible: !!falloCard.info.ruta
                    iconName: "external"
                    text: "Abrir en el editor"
                    accent: true
                    onClicked: root.openPathRequested(falloCard.info.ruta, falloCard.info.linea || 0)
                }
                Repeater {
                    model: falloCard.info.parecidos || []
                    IconButton {
                        required property var modelData
                        iconName: "edit"
                        text: "Escribir «" + modelData + "»"
                        accent: !falloCard.info.ruta && index === 0
                        required property int index
                        onClicked: root._escribirParecido(modelData)
                    }
                }
                IconButton {
                    iconName: "copy"
                    text: "Copiar el error"
                    onClicked: if (root._fallo) app.copyText(root.emu.commandOutput(root._fallo.rec, 300))
                }
            }
        }
    }

    // El menú de un punto del margen: lo de ese comando.
    ThemedMenu {
        id: comandoMenu
        property var rec: null
        menuWidth: 240
        itemHeight: 26
        checkColumn: false
        Action { property string hint: ""; text: "Copiar el comando"
                 onTriggered: if (comandoMenu.rec) app.copyText(comandoMenu.rec.command) }
        Action { property string hint: ""; text: "Copiar la salida"
                 onTriggered: if (comandoMenu.rec) app.copyText(root.emu.commandOutput(comandoMenu.rec, 2000)) }
        MenuLine {}
        Action { property string hint: ""; text: "Volver a ejecutar"; enabled: root.started && !root.exited
                 onTriggered: if (comandoMenu.rec) root._reEjecutar(comandoMenu.rec.command) }
    }

    ThemedMenu {
        id: contextMenu
        menuWidth: 290
        itemHeight: 26
        checkColumn: false
        Action { property string hint: "Ctrl+C"; text: "Copiar"; enabled: root.hasSelection(); onTriggered: root.copySelection() }
        Action { property string hint: "Ctrl+V"; text: "Pegar"; onTriggered: root.paste() }
        Action { property string hint: ""; text: "Seleccionar todo"; onTriggered: root.selectAll() }
        Action { property string hint: ""; text: "Copiar la salida del último comando"
                 enabled: root._revision >= 0 && !root.isProgram && root.emu.commands.length > 0
                 onTriggered: {
                     var recs = root.emu.commands;
                     if (recs.length) app.copyText(root.emu.commandOutput(recs[recs.length - 1], 2000));
                 } }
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
