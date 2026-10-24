// TerminalCore.js — el intérprete VT de la terminal, sin nada de interfaz.
//
// Recibe el texto que manda ConPTY y mantiene la pantalla (celdas con color y
// atributos), el historial, el cursor y los modos. `TerminalPanel.qml` sólo lo
// pinta y le pasa teclas. Aparte, y sin Qt, para poder probarlo con QJSEngine.
//
// Cubre lo que usan de verdad PowerShell con oh-my-posh, cmd, Git Bash,
// PyInstaller, git, npm, pytest y programas de pantalla completa: colores de
// 16/256/24 bits, cursivas, subrayado, inverso, región de scroll, insertar y
// borrar líneas y caracteres, pantalla alternativa, ajuste diferido de línea,
// guardar/restaurar cursor, pegado entre corchetes y las preguntas que la
// shell espera que se contesten (DA1, posición del cursor).
.pragma library

// Los de la terminal de VS Code: git, pytest o pip se ven igual que allí.
var ANSI = [
    "#000000", "#CD3131", "#0DBC79", "#E5E510", "#2472C8", "#BC3FBC", "#11A8CD", "#E5E5E5",
    "#666666", "#F14C4C", "#23D18B", "#F5F543", "#3B8EEA", "#D670D6", "#29B8DB", "#FFFFFF"
];

var ATTR_BOLD = 1, ATTR_DIM = 2, ATTR_ITALIC = 4, ATTR_UNDERLINE = 8,
    ATTR_INVERSE = 16, ATTR_STRIKE = 32, ATTR_HIDDEN = 64;

function hex2(n) { var s = (n & 255).toString(16); return s.length < 2 ? "0" + s : s; }
function rgb(r, g, b) { return "#" + hex2(r) + hex2(g) + hex2(b); }

function color256(n) {
    if (n < 16) return ANSI[n];
    if (n < 232) {
        n -= 16;
        var steps = [0, 95, 135, 175, 215, 255];
        return rgb(steps[Math.floor(n / 36) % 6], steps[Math.floor(n / 6) % 6], steps[n % 6]);
    }
    var v = 8 + (n - 232) * 10;
    return rgb(v, v, v);
}

// Ancho en celdas: 0 para marcas que se combinan con la anterior, 2 para CJK y
// emoji, 1 para el resto —incluidos los glifos de uso privado de Nerd Fonts,
// que ConPTY también cuenta como uno—.
function cpWidth(cp) {
    if (cp < 0x300) return 1;
    if ((cp >= 0x300 && cp <= 0x36f) || (cp >= 0x200b && cp <= 0x200f) || cp === 0x20e3
            || (cp >= 0xfe00 && cp <= 0xfe0f) || (cp >= 0x1f3fb && cp <= 0x1f3ff)
            || (cp >= 0xe0100 && cp <= 0xe01ef))
        return 0;
    if ((cp >= 0x1100 && cp <= 0x115f) || (cp >= 0x2e80 && cp <= 0x303e)
            || (cp >= 0x3041 && cp <= 0x33ff) || (cp >= 0x3400 && cp <= 0x4dbf)
            || (cp >= 0x4e00 && cp <= 0x9fff) || (cp >= 0xa000 && cp <= 0xa4cf)
            || (cp >= 0xac00 && cp <= 0xd7a3) || (cp >= 0xf900 && cp <= 0xfaff)
            || (cp >= 0xfe30 && cp <= 0xfe4f) || (cp >= 0xff00 && cp <= 0xff60)
            || (cp >= 0xffe0 && cp <= 0xffe6) || (cp >= 0x1f300 && cp <= 0x1f64f)
            || (cp >= 0x1f680 && cp <= 0x1f6ff) || (cp >= 0x1f900 && cp <= 0x1f9ff)
            || (cp >= 0x1fa70 && cp <= 0x1faff) || (cp >= 0x20000 && cp <= 0x3fffd))
        return 2;
    return 1;
}

function Emulator(cols, rows) {
    this.cols = Math.max(2, cols);
    this.rows = Math.max(2, rows);
    this.maxScrollback = 5000;
    this.scrollback = [];
    this.trimmed = 0;
    this.fg = ""; this.bg = ""; this.attr = 0;
    this.primary = this._blankScreen();
    this.screen = this.primary;
    this.altActive = false;
    this.savedPrimary = null;
    this.cx = 0; this.cy = 0; this.wrapPending = false;
    this.top = 0; this.bottom = this.rows - 1;
    this.saved = null;
    this.autowrap = true;
    this.cursorVisible = true;
    this.appCursor = false;
    this.bracketedPaste = false;
    this.focusEvents = false;
    this.pending = "";
    this.title = "";
    this.cwdReport = "";
    this.replies = [];
    this.cursorShape = "block";              // DECSCUSR: block · underline · bar
    // Los comandos que marca la shell (OSC 133): líneas con `trimmed`, como las marcas de `resize`.
    this.promptStart = null;                 // {line, col} del último 133;A
    this.inputStart = null;                  // {line, col} del último 133;B: ahí empieza lo tecleado
    this.atPrompt = false;
    this.commands = [];
    this.finished = [];                      // los que acaban de terminar, para el panel
}

Emulator.prototype._blankCell = function (bg) {
    return { c: " ", f: "", b: bg || "", a: 0, w: 1 };
};
Emulator.prototype._blankRow = function (bg) {
    var row = new Array(this.cols);
    for (var i = 0; i < this.cols; i++) row[i] = this._blankCell(bg);
    row.wrapped = false;
    return row;
};
Emulator.prototype._blankScreen = function () {
    var s = [];
    for (var r = 0; r < this.rows; r++) s.push(this._blankRow(""));
    return s;
};

// ── la entrada ──────────────────────────────────────────────────────────────
Emulator.prototype.feed = function (text) {
    var s = this.pending + text;
    this.pending = "";
    var n = s.length, i = 0;
    while (i < n) {
        var ch = s.charCodeAt(i);
        if (ch === 0x1b) {
            if (i + 1 >= n) { this.pending = s.slice(i); break; }
            var nx = s.charAt(i + 1);
            if (nx === "[") {
                var j = i + 2;
                while (j < n) {
                    var cc = s.charCodeAt(j);
                    if (cc >= 0x40 && cc <= 0x7e) break;
                    j++;
                }
                if (j >= n) {
                    // Una CSI partida entre dos trozos: se guarda y se sigue
                    // cuando llegue el resto (antes salía como basura).
                    if (n - i < 256) this.pending = s.slice(i);
                    break;
                }
                this._csi(s.slice(i + 2, j), s.charAt(j));
                i = j + 1;
            } else if (nx === "]") {
                var k = i + 2, end = -1, stLen = 1;
                while (k < n) {
                    var c2 = s.charCodeAt(k);
                    if (c2 === 7) { end = k; stLen = 1; break; }
                    if (c2 === 0x1b) {
                        if (k + 1 >= n) break;
                        if (s.charAt(k + 1) === "\\") { end = k; stLen = 2; break; }
                    }
                    k++;
                }
                if (end < 0) {
                    if (n - i < 8192) this.pending = s.slice(i);
                    break;
                }
                this._osc(s.slice(i + 2, end));
                i = end + stLen;
            } else if (nx === "P" || nx === "_" || nx === "^" || nx === "X") {
                var st = s.indexOf("\x1b\\", i + 2);
                if (st < 0) { if (n - i < 8192) this.pending = s.slice(i); break; }
                i = st + 2;
            } else if (nx === "(" || nx === ")" || nx === "*" || nx === "+" || nx === "#" || nx === "%") {
                if (i + 2 >= n) { this.pending = s.slice(i); break; }
                i += 3;
            } else {
                this._esc(nx);
                i += 2;
            }
            continue;
        }
        if (ch < 0x20 || ch === 0x7f) {
            this._control(ch);
            i++;
            continue;
        }
        var cp = ch, len = 1;
        if (ch >= 0xd800 && ch <= 0xdbff) {
            if (i + 1 >= n) { this.pending = s.slice(i); break; }
            var lo = s.charCodeAt(i + 1);
            if (lo >= 0xdc00 && lo <= 0xdfff) {
                cp = (ch - 0xd800) * 0x400 + (lo - 0xdc00) + 0x10000;
                len = 2;
            }
        }
        this._print(len === 1 ? s.charAt(i) : s.substr(i, 2), cp);
        i += len;
    }
};

Emulator.prototype.takeReplies = function () {
    var r = this.replies.join("");
    this.replies = [];
    return r;
};

Emulator.prototype._control = function (ch) {
    switch (ch) {
    case 13: this.cx = 0; this.wrapPending = false; break;
    case 10: case 11: case 12: this._index(); this.wrapPending = false; break;
    case 8:
        if (this.wrapPending) this.wrapPending = false;
        else if (this.cx > 0) this.cx--;
        break;
    case 9:
        this.cx = Math.min(this.cols - 1, (Math.floor(this.cx / 8) + 1) * 8);
        this.wrapPending = false;
        break;
    default: break;   // BEL y el resto: nada que dibujar
    }
};

Emulator.prototype._esc = function (c) {
    switch (c) {
    case "7": this._saveCursor(); break;
    case "8": this._restoreCursor(); break;
    case "D": this._index(); break;
    case "E": this.cx = 0; this._index(); break;
    case "M": this._reverseIndex(); break;
    case "c": this.reset(); break;
    default: break;
    }
};

//: Al limpiar la pantalla (cls, `nest start --watch`, `tsc --watch`) se van los comandos acabados; el que
//: sigue corriendo se queda: sin él, Reiniciar y Detener creían que no había nada en marcha.
//: Sin punto en el margen (su línea ya no está) y su salida, desde lo limpio.
Emulator.prototype._comandoEnMarcha = function () {
    var last = this.commands.length ? this.commands[this.commands.length - 1] : null;
    if (!last || last.done) return [];
    last.line = -1; last.inputLine = -1; last.inputCol = 0;
    last.inputEnd = this.trimmed + this.scrollback.length - 1;
    return [last];
};

Emulator.prototype.reset = function () {
    this.fg = ""; this.bg = ""; this.attr = 0;
    this.primary = this._blankScreen();
    this.screen = this.primary;
    this.altActive = false;
    this.clearScrollback();
    this.commands = this._comandoEnMarcha();
    this.cursorShape = "block";
    this.cx = 0; this.cy = 0; this.wrapPending = false;
    this.top = 0; this.bottom = this.rows - 1;
    this.autowrap = true; this.cursorVisible = true; this.appCursor = false;
    this.bracketedPaste = false;
};

Emulator.prototype._print = function (text, cp) {
    var w = cpWidth(cp);
    if (w === 0) {
        // Se pega a la celda anterior (acentos combinados, selectores de emoji).
        var px = this.wrapPending ? this.cx : Math.max(0, this.cx - 1);
        var prev = this.screen[this.cy][px];
        if (prev.w === 0 && px > 0) prev = this.screen[this.cy][px - 1];
        prev.c += text;
        return;
    }
    if (this.wrapPending && this.autowrap) {
        this.screen[this.cy].wrapped = true;
        this.cx = 0;
        this._index();
    }
    this.wrapPending = false;
    if (this.cx + w > this.cols) {
        if (this.autowrap) {
            this.screen[this.cy].wrapped = true;
            this.cx = 0;
            this._index();
        } else {
            this.cx = this.cols - w;
        }
    }
    var row = this.screen[this.cy];
    row[this.cx] = { c: text, f: this.fg, b: this.bg, a: this.attr, w: w };
    if (w === 2 && this.cx + 1 < this.cols)
        row[this.cx + 1] = { c: "", f: this.fg, b: this.bg, a: this.attr, w: 0 };
    this.cx += w;
    if (this.cx >= this.cols) {
        this.cx = this.cols - 1;
        this.wrapPending = this.autowrap;
    }
};

// ── desplazamiento ──────────────────────────────────────────────────────────
Emulator.prototype._index = function () {
    if (this.cy === this.bottom) this._scrollUp(1);
    else if (this.cy < this.rows - 1) this.cy++;
};
Emulator.prototype._reverseIndex = function () {
    if (this.cy === this.top) this._scrollDown(1);
    else if (this.cy > 0) this.cy--;
};
Emulator.prototype._scrollUp = function (n) {
    n = Math.min(n, this.bottom - this.top + 1);
    for (var k = 0; k < n; k++) {
        var gone = this.screen.splice(this.top, 1)[0];
        if (!this.altActive && this.top === 0) this._pushScrollback(gone);
        this.screen.splice(this.bottom, 0, this._blankRow(this.bg));
    }
};
Emulator.prototype._scrollDown = function (n) {
    n = Math.min(n, this.bottom - this.top + 1);
    for (var k = 0; k < n; k++) {
        this.screen.splice(this.bottom, 1);
        this.screen.splice(this.top, 0, this._blankRow(this.bg));
    }
};
Emulator.prototype._pushScrollback = function (row) {
    // Sin las celdas vacías del final: con cinco mil líneas de historial la
    // memoria se iba en espacios en blanco.
    var last = row.length - 1;
    while (last >= 0 && row[last].c === " " && row[last].b === "" && row[last].a === 0) last--;
    var compact = row.slice(0, last + 1);
    compact.wrapped = row.wrapped;
    compact.span = row.length;           // lo que ocupaba: al recolocar, sus blancos del final cuentan
    this.scrollback.push(compact);
    if (this.scrollback.length > this.maxScrollback) {
        this.scrollback.shift();
        this.trimmed++;
    }
};

// ── cursor ──────────────────────────────────────────────────────────────────
Emulator.prototype._saveCursor = function () {
    this.saved = { cx: this.cx, cy: this.cy, fg: this.fg, bg: this.bg, attr: this.attr,
                   wrap: this.wrapPending };
};
Emulator.prototype._restoreCursor = function () {
    if (!this.saved) { this.cx = 0; this.cy = 0; return; }
    this.cx = Math.min(this.saved.cx, this.cols - 1);
    this.cy = Math.min(this.saved.cy, this.rows - 1);
    this.fg = this.saved.fg; this.bg = this.saved.bg; this.attr = this.saved.attr;
    this.wrapPending = this.saved.wrap;
};
Emulator.prototype._moveTo = function (row, col) {
    this.cy = Math.max(0, Math.min(this.rows - 1, row));
    this.cx = Math.max(0, Math.min(this.cols - 1, col));
    this.wrapPending = false;
};

// ── borrar ──────────────────────────────────────────────────────────────────
Emulator.prototype._eraseCells = function (row, from, to) {
    var line = this.screen[row];
    if (!line) return;
    for (var c = Math.max(0, from); c <= Math.min(this.cols - 1, to); c++)
        line[c] = this._blankCell(this.bg);
    if (to >= this.cols - 1) line.wrapped = false;
};

// ── CSI ─────────────────────────────────────────────────────────────────────
Emulator.prototype._csi = function (raw, final) {
    var priv = "";
    if (raw.length && "?>=<".indexOf(raw.charAt(0)) >= 0) { priv = raw.charAt(0); raw = raw.slice(1); }
    var inter = "";
    while (raw.length && raw.charCodeAt(raw.length - 1) >= 0x20 && raw.charCodeAt(raw.length - 1) <= 0x2f) {
        inter = raw.charAt(raw.length - 1) + inter;
        raw = raw.slice(0, -1);
    }
    var parts = raw.length ? raw.replace(/:/g, ";").split(";") : [];
    var p = [];
    for (var i = 0; i < parts.length; i++) p.push(parts[i] === "" ? NaN : parseInt(parts[i], 10));
    var n = (p.length && !isNaN(p[0]) && p[0] > 0) ? p[0] : 1;

    if (inter === " " && final === "q") {       // DECSCUSR: la forma del cursor que pide el programa
        var ps = (p.length && !isNaN(p[0])) ? p[0] : 0;
        this.cursorShape = ps <= 2 ? "block" : ps <= 4 ? "underline" : "bar";
        return;
    }
    if (inter !== "") return;
    if (priv === "?") { this._decPrivate(p, final); return; }
    if (priv === ">") {
        if (final === "c") this.replies.push("\x1b[>0;10;1c");
        return;
    }
    if (priv !== "") return;

    switch (final) {
    case "m": this._sgr(p); break;
    case "A": this._moveTo(this.cy - n, this.cx); break;
    case "B": case "e": this._moveTo(this.cy + n, this.cx); break;
    case "C": case "a": this._moveTo(this.cy, this.cx + n); break;
    case "D": this._moveTo(this.cy, this.cx - n); break;
    case "E": this._moveTo(this.cy + n, 0); break;
    case "F": this._moveTo(this.cy - n, 0); break;
    case "G": case "`": this._moveTo(this.cy, n - 1); break;
    case "d": this._moveTo(n - 1, this.cx); break;
    case "H": case "f":
        this._moveTo((p.length > 0 && !isNaN(p[0]) ? p[0] : 1) - 1,
                     (p.length > 1 && !isNaN(p[1]) ? p[1] : 1) - 1);
        break;
    case "J": {
        var mode = (p.length && !isNaN(p[0])) ? p[0] : 0;
        if (mode === 0) {
            this._eraseCells(this.cy, this.cx, this.cols - 1);
            for (var r = this.cy + 1; r < this.rows; r++) this._eraseCells(r, 0, this.cols - 1);
        } else if (mode === 1) {
            for (var r1 = 0; r1 < this.cy; r1++) this._eraseCells(r1, 0, this.cols - 1);
            this._eraseCells(this.cy, 0, this.cx);
        } else {
            for (var r2 = 0; r2 < this.rows; r2++) this._eraseCells(r2, 0, this.cols - 1);
            // cls / Clear-Host / clear: con el historial se van también sus comandos.
            if (mode === 3 && !this.altActive) { this.clearScrollback(); this.commands = this._comandoEnMarcha(); this.promptStart = null; this.inputStart = null; }
        }
        break;
    }
    case "K": {
        var m = (p.length && !isNaN(p[0])) ? p[0] : 0;
        if (m === 0) this._eraseCells(this.cy, this.cx, this.cols - 1);
        else if (m === 1) this._eraseCells(this.cy, 0, this.cx);
        else this._eraseCells(this.cy, 0, this.cols - 1);
        break;
    }
    case "X": this._eraseCells(this.cy, this.cx, this.cx + n - 1); break;
    case "@": {
        var row = this.screen[this.cy];
        for (var a = 0; a < n; a++) { row.splice(this.cx, 0, this._blankCell(this.bg)); row.pop(); }
        break;
    }
    case "P": {
        var row2 = this.screen[this.cy];
        for (var d = 0; d < n; d++) { row2.splice(this.cx, 1); row2.push(this._blankCell(this.bg)); }
        break;
    }
    case "L":
        if (this.cy >= this.top && this.cy <= this.bottom) {
            var saveTop = this.top; this.top = this.cy;
            this._scrollDown(n);
            this.top = saveTop;
            this.cx = 0;
        }
        break;
    case "M":
        if (this.cy >= this.top && this.cy <= this.bottom) {
            var saveTop2 = this.top; this.top = this.cy;
            var alt = this.altActive; this.altActive = true;   // lo borrado no va al historial
            this._scrollUp(n);
            this.altActive = alt;
            this.top = saveTop2;
            this.cx = 0;
        }
        break;
    case "S": { var alt2 = this.altActive; if (this.top !== 0) this.altActive = true; this._scrollUp(n); this.altActive = alt2; break; }
    case "T": this._scrollDown(n); break;
    case "r": {
        var t = (p.length > 0 && !isNaN(p[0]) ? p[0] : 1) - 1;
        var b = (p.length > 1 && !isNaN(p[1]) ? p[1] : this.rows) - 1;
        if (t < b && b < this.rows) { this.top = t; this.bottom = b; }
        else { this.top = 0; this.bottom = this.rows - 1; }
        this._moveTo(0, 0);
        break;
    }
    case "s": this._saveCursor(); break;
    case "u": this._restoreCursor(); break;
    case "c":
        if (!p.length || p[0] === 0 || isNaN(p[0])) this.replies.push("\x1b[?1;2c");
        break;
    case "n":
        if (p[0] === 5) this.replies.push("\x1b[0n");
        else if (p[0] === 6) this.replies.push("\x1b[" + (this.cy + 1) + ";" + (this.cx + 1) + "R");
        break;
    case "t":
        if (p[0] === 18) this.replies.push("\x1b[8;" + this.rows + ";" + this.cols + "t");
        break;
    default: break;
    }
};

Emulator.prototype._decPrivate = function (p, final) {
    if (final === "n" && p[0] === 6) {
        this.replies.push("\x1b[?" + (this.cy + 1) + ";" + (this.cx + 1) + "R");
        return;
    }
    if (final !== "h" && final !== "l") return;
    var on = final === "h";
    for (var i = 0; i < p.length; i++) {
        switch (p[i]) {
        case 1: this.appCursor = on; break;
        case 7: this.autowrap = on; if (!on) this.wrapPending = false; break;
        case 25: this.cursorVisible = on; break;
        case 1004: this.focusEvents = on; break;
        case 2004: this.bracketedPaste = on; break;
        case 47: case 1047: case 1049:
            if (on && !this.altActive) {
                if (p[i] === 1049) this._saveCursor();
                this.savedPrimary = this.primary;
                this.screen = this._blankScreen();
                this.altActive = true;
            } else if (!on && this.altActive) {
                this.screen = this.primary;
                this.altActive = false;
                if (p[i] === 1049) this._restoreCursor();
            }
            this.top = 0; this.bottom = this.rows - 1;
            break;
        default: break;
        }
    }
};

Emulator.prototype._sgr = function (p) {
    if (p.length === 0) p = [0];
    for (var i = 0; i < p.length; i++) {
        var v = isNaN(p[i]) ? 0 : p[i];
        if (v === 0) { this.fg = ""; this.bg = ""; this.attr = 0; }
        else if (v === 1) this.attr |= ATTR_BOLD;
        else if (v === 2) this.attr |= ATTR_DIM;
        else if (v === 3) this.attr |= ATTR_ITALIC;
        else if (v === 4 || v === 21) this.attr |= ATTR_UNDERLINE;
        else if (v === 7) this.attr |= ATTR_INVERSE;
        else if (v === 8) this.attr |= ATTR_HIDDEN;
        else if (v === 9) this.attr |= ATTR_STRIKE;
        else if (v === 22) this.attr &= ~(ATTR_BOLD | ATTR_DIM);
        else if (v === 23) this.attr &= ~ATTR_ITALIC;
        else if (v === 24) this.attr &= ~ATTR_UNDERLINE;
        else if (v === 27) this.attr &= ~ATTR_INVERSE;
        else if (v === 28) this.attr &= ~ATTR_HIDDEN;
        else if (v === 29) this.attr &= ~ATTR_STRIKE;
        else if (v >= 30 && v <= 37) this.fg = ANSI[v - 30];
        else if (v === 39) this.fg = "";
        else if (v >= 40 && v <= 47) this.bg = ANSI[v - 40];
        else if (v === 49) this.bg = "";
        else if (v >= 90 && v <= 97) this.fg = ANSI[8 + v - 90];
        else if (v >= 100 && v <= 107) this.bg = ANSI[8 + v - 100];
        else if (v === 38 || v === 48 || v === 58) {
            var mode = p[i + 1], color = "";
            if (mode === 5) { color = color256((p[i + 2] | 0) & 255); i += 2; }
            else if (mode === 2) {
                // «38;2;r;g;b» o, con espacio de color, «38:2::r:g:b».
                var off = (p.length >= i + 6 && isNaN(p[i + 2])) ? 1 : 0;
                color = rgb(p[i + 2 + off] | 0, p[i + 3 + off] | 0, p[i + 4 + off] | 0);
                i += 4 + off;
            }
            if (v === 38) this.fg = color;
            else if (v === 48) this.bg = color;
        }
    }
};

Emulator.prototype._osc = function (body) {
    var semi = body.indexOf(";");
    var code = semi < 0 ? body : body.slice(0, semi);
    var arg = semi < 0 ? "" : body.slice(semi + 1);
    if (code === "0" || code === "2") this.title = arg;
    else if (code === "7") {
        var m = arg.match(/^file:\/\/[^\/]*\/(.*)$/);
        if (m) this.cwdReport = decodeURIComponent(m[1]).replace(/^([A-Za-z]:)/, "$1");
    } else if (code === "9" && arg.indexOf("9;") === 0) {
        this.cwdReport = arg.slice(2).replace(/^"|"$/g, "");
    } else if (code === "133" && !this.altActive) {
        var here = { line: this.trimmed + this.scrollback.length + this.cy, col: this.cx };
        var kind = arg.charAt(0), last = this.commands.length ? this.commands[this.commands.length - 1] : null;
        if (kind === "A") { this.promptStart = here; this.atPrompt = true; }
        else if (kind === "B") { this.inputStart = here; this.atPrompt = true; }
        else if (kind === "C") { this.atPrompt = false; }
        else if (kind === "D" && last && !last.done) {
            // Sin código (cmd): sin veredicto, salvo que conhost avisara de que no existe.
            var v = parseInt(arg.slice(2), 10);
            last.done = true;
            last.t1 = Date.now();
            last.code = !isNaN(v) ? v : (last.notFound ? 1 : null);
            last.endLine = here.line;
            this.finished.push(last);
        }
    } else if (code === "9001") {
        // conhost: `9001;CmdNotFound;nombre` cuando cmd no encuentra el comando.
        var bits = arg.split(";"), pend = this.commands.length ? this.commands[this.commands.length - 1] : null;
        if (bits[0] === "CmdNotFound" && pend && !pend.done) pend.notFound = bits[1] || "?";
    }
};

// ── los comandos (OSC 133) ──────────────────────────────────────────────────
//: El historial se vacía sin mover la numeración: lo que había queda «recortado».
Emulator.prototype.clearScrollback = function () {
    this.trimmed += this.scrollback.length;
    this.scrollback = [];
};

//: El panel lo llama al pulsar Intro en el prompt: desde dónde se tecleó, hasta qué fila
//: llega (si la línea no cupo) y el texto. Lo cierra el 133;D siguiente.
Emulator.prototype.markCommand = function (command) {
    if (this.altActive) return null;
    var base = this.trimmed + this.scrollback.length, cur = base + this.cy;
    var start = this.inputStart;
    if (!start || start.line > cur || cur - start.line > 40) start = { line: cur, col: 0 };
    var head = this.promptStart && this.promptStart.line <= start.line && start.line - this.promptStart.line <= 6
               ? this.promptStart.line : start.line;
    var end = start.line - this.trimmed;
    while (this.rowAt(end) && this.rowAt(end).wrapped && this.rowAt(end + 1)) end++;
    var prev = this.commands.length ? this.commands[this.commands.length - 1] : null;
    if (prev && !prev.done) { prev.done = true; prev.t1 = Date.now(); prev.endLine = head; }
    var rec = { line: head, inputLine: start.line, inputCol: start.col, inputEnd: end + this.trimmed,
                endLine: -1, command: command, t0: Date.now(), t1: 0, done: false, code: null, notFound: "" };
    this.commands.push(rec);
    if (this.commands.length > 400) this.commands.shift();
    this.atPrompt = false;
    return rec;
};

Emulator.prototype.takeFinished = function () {
    var f = this.finished;
    this.finished = [];
    return f;
};

//: Los comandos con alguna fila entre `from` y `to` (índices de `rowAt`, sin `trimmed`).
Emulator.prototype.commandsBetween = function (from, to) {
    var out = [];
    if (this.altActive) return out;
    for (var i = 0; i < this.commands.length; i++) {
        var r = this.commands[i], at = r.line - this.trimmed;
        if (r.line >= this.trimmed && at >= from && at <= to) out.push(r);
    }
    return out;
};

//: Lo que escribió el comando, sin la línea tecleada; las últimas `maxLines` líneas.
Emulator.prototype.commandOutput = function (rec, maxLines) {
    if (!rec || rec.inputEnd < this.trimmed - 1) return "";
    var from = rec.inputEnd + 1 - this.trimmed;
    var to = (rec.endLine >= 0 ? rec.endLine : this.trimmed + this.scrollback.length + this.cy) - this.trimmed - 1;
    if (to - from + 1 > (maxLines || 400)) from = to - (maxLines || 400) + 1;
    if (to < from) return "";
    return this.selectionText({ line: from, col: 0 }, { line: to, col: 100000 });
};

// ── tamaño ──────────────────────────────────────────────────────────────────
//: `marks` ([{line, col}], línea absoluta con `trimmed`) se recolocan con el texto al cambiar el ancho.
Emulator.prototype.resize = function (cols, rows, marks) {
    cols = Math.max(2, cols); rows = Math.max(2, rows);
    if (cols === this.cols && rows === this.rows) return;
    // La pantalla alternativa (vim, less) la repinta su programa: ahí basta con recortar.
    if (cols !== this.cols && !this.altActive) {
        // Los comandos y el prompt se recolocan con su texto, como las marcas del panel.
        var own = [], fields = ["line", "inputLine", "inputEnd", "endLine"];
        for (var ci = 0; ci < this.commands.length; ci++) {
            var rec = this.commands[ci];
            for (var fi = 0; fi < fields.length; fi++)
                if (rec[fields[fi]] >= 0)
                    own.push({ line: rec[fields[fi]], col: fields[fi] === "inputLine" ? rec.inputCol : 0,
                               rec: rec, field: fields[fi] });
        }
        if (this.promptStart) own.push({ line: this.promptStart.line, col: this.promptStart.col, rec: this, field: "promptStart" });
        if (this.inputStart) own.push({ line: this.inputStart.line, col: this.inputStart.col, rec: this, field: "inputStart" });
        this._reflow(cols, (marks || []).concat(own));
        var keep = [];
        for (var oi = 0; oi < own.length; oi++) {
            var o = own[oi];
            if (o.rec === this) { this[o.field] = o.line >= 0 ? { line: o.line, col: o.col } : null; continue; }
            o.rec[o.field] = o.line;
            if (o.field === "inputLine") o.rec.inputCol = o.col;
        }
        for (var ck = 0; ck < this.commands.length; ck++)
            if (this.commands[ck].line >= 0 || !this.commands[ck].done) keep.push(this.commands[ck]);
        this.commands = keep;
    }
    var screens = this.altActive ? [this.screen, this.primary] : [this.screen];
    for (var si = 0; si < screens.length; si++) {
        var scr = screens[si];
        var isCurrent = si === 0;
        while (scr.length > rows) {
            // Sobran filas: primero las vacías de debajo del cursor; luego las
            // de arriba, que van al historial.
            if (isCurrent && this.cy < scr.length - 1) { scr.pop(); continue; }
            var gone = scr.shift();
            if (!this.altActive || !isCurrent) this._pushScrollback(gone);
            if (isCurrent) this.cy = Math.max(0, this.cy - 1);
        }
        for (var r = 0; r < scr.length; r++) {
            var row = scr[r];
            if (row.length > cols) row.length = cols;
            while (row.length < cols) row.push(this._blankCell(""));
        }
    }
    this.cols = cols;
    this.rows = rows;
    for (var sj = 0; sj < screens.length; sj++)
        while (screens[sj].length < rows) screens[sj].push(this._blankRow(""));
    this.top = 0; this.bottom = rows - 1;
    this.cx = Math.min(this.cx, cols - 1);
    this.cy = Math.min(this.cy, rows - 1);
    this.wrapPending = false;
};

function _blank(cell) { return cell.c === " " && cell.b === "" && cell.a === 0; }

// Las celdas de una línea lógica en filas de `cols`; un carácter ancho no se parte, pasa entero.
function _split(cells, cols) {
    var rows = [], starts = [], i = 0;
    do {
        var end = Math.min(cells.length, i + cols);
        if (end < cells.length && end > i + 1 && cells[end - 1].w === 2) end--;
        rows.push(cells.slice(i, end));
        starts.push(i);
        i = end;
    } while (i < cells.length);
    return { rows: rows, starts: starts };
}

//: Recoloca las líneas partidas por el ajuste al ancho nuevo, como conhost con su búfer. Cortar las
//: filas perdía para siempre lo que no cabía, y el cursor quedaba en otra fila que la de ConPTY:
//: lo siguiente se escribía encima de lo que no tocaba. Historial y pantalla van por separado
//: (ConPTY sólo tiene la pantalla), y en ella sólo hasta la última fila escrita o la del cursor.
Emulator.prototype._reflow = function (cols, marks) {
    var oldCols = this.cols, sb = this.scrollback, scr = this.screen, self = this;
    var watch = [], byRow = {};
    for (var m = 0; m < marks.length; m++) {
        var idx = marks[m].line - this.trimmed;
        if (idx >= 0) watch.push({ i: idx, col: marks[m].col, mark: marks[m] });
        else marks[m].line = -1;
    }
    var cursor = { i: sb.length + this.cy, col: this.cx + (this.wrapPending ? 1 : 0), cursor: true };
    watch.push(cursor);
    // Por fila: con cientos de comandos marcados, recorrer todas las marcas en cada fila pesaba.
    for (var wi = 0; wi < watch.length; wi++) (byRow[watch[wi].i] = byRow[watch[wi].i] || []).push(watch[wi]);
    var out = [];

    // La línea lógica de las filas viejas `first`..`last` (índices del conjunto historial+pantalla).
    function place(first, last, cells, starts, wrappedEnd) {
        var parts = _split(cells, cols), base = out.length, need = parts.rows.length;
        var where = [], here = [];
        for (var ri = first; ri <= last; ri++) if (byRow[ri]) here = here.concat(byRow[ri]);
        for (var w = 0; w < here.length; w++) {
            var it = here[w];
            var off = starts[it.i - first] + it.col, k = parts.starts.length - 1;
            while (k > 0 && parts.starts[k] > off) k--;
            var col = off - parts.starts[k];
            var pos = { row: k + Math.floor(col / cols), col: col % cols };
            need = Math.max(need, pos.row + 1);
            where.push([it, pos]);
        }
        // El cursor pasado el texto (tras el espacio del prompt) puede caer en una fila más.
        while (parts.rows.length < need) parts.rows.push([]);
        for (var p = 0; p < parts.rows.length; p++) {
            parts.rows[p].wrapped = p < parts.rows.length - 1 ? true : wrappedEnd;
            out.push(parts.rows[p]);
        }
        for (var q = 0; q < where.length; q++) {
            where[q][0].outRow = base + where[q][1].row;
            where[q][0].outCol = where[q][1].col;
        }
    }

    function watched(i) { return byRow[i] !== undefined; }

    function range(rows, offset, count, compacted) {
        var r = 0;
        while (r < count) {
            if (compacted && !rows[r].wrapped && rows[r].length <= cols && !watched(offset + r)) {
                out.push(rows[r]);           // cabe tal cual: la mayor parte del historial no se toca
                r++;
                continue;
            }
            var first = r, cells = [], starts = [];
            for (;;) {
                var row = rows[r];
                starts.push(cells.length);
                var wrapped = row.wrapped && r < count - 1;
                var n = row.length;
                if (!wrapped && !row.wrapped) while (n > 0 && _blank(row[n - 1])) n--;
                for (var c = 0; c < n; c++) cells.push(row[c]);
                // En el historial las filas van sin los blancos del final: una partida recupera los
                // que ocupaba (`span`), no hasta el ancho: la cortada en la frontera es más corta.
                if (row.wrapped && compacted) {
                    var span = row.span === undefined ? oldCols : row.span;
                    for (var b = n; b < span; b++) cells.push(self._blankCell(""));
                }
                r++;
                if (!wrapped) break;
            }
            place(offset + first, offset + r - 1, cells, starts, !!rows[r - 1].wrapped);
        }
    }

    range(sb, 0, sb.length, true);
    var sbOut = out.length;
    var lastRow = this.cy;
    for (var s = scr.length - 1; s > lastRow; s--) {
        var used = false;
        for (var c2 = 0; c2 < scr[s].length && !used; c2++) used = !_blank(scr[s][c2]);
        if (used) { lastRow = s; break; }
    }
    range(scr, sb.length, lastRow + 1, false);

    // Lo que no cabe en la pantalla sube al historial, como hace conhost.
    var screenRows = out.length - sbOut, over = Math.max(0, screenRows - this.rows);
    var newSb = [];
    for (var a = 0; a < sbOut + over; a++) {
        var src = out[a], last = src.length - 1;
        while (last >= 0 && _blank(src[last])) last--;
        var compact = last === src.length - 1 ? src : src.slice(0, last + 1);
        compact.wrapped = src.wrapped;
        if (compact !== src || src.span === undefined) compact.span = src.length;
        newSb.push(compact);
    }
    var newScreen = [];
    for (var z = sbOut + over; z < out.length; z++) {
        var full = out[z];
        while (full.length < cols) full.push(this._blankCell(""));
        newScreen.push(full);
    }
    this.cols = cols;                        // `_blankRow` usa el ancho nuevo
    while (newScreen.length < this.rows) newScreen.push(this._blankRow(""));
    var drop = Math.max(0, newSb.length - this.maxScrollback);
    if (drop) { newSb.splice(0, drop); this.trimmed += drop; }

    for (var v = 0; v < watch.length; v++) {
        var it2 = watch[v];
        if (it2.cursor) continue;
        if (it2.outRow === undefined) { it2.mark.line = -1; continue; }
        var at = it2.outRow - drop;
        it2.mark.line = at >= 0 ? this.trimmed + at : -1;
        it2.mark.col = it2.outCol;
    }
    this.scrollback = newSb;
    this.screen = this.primary = newScreen;
    this.cy = Math.max(0, Math.min(this.rows - 1, (cursor.outRow === undefined ? this.cy : cursor.outRow - sbOut - over)));
    this.cx = cursor.outRow === undefined ? Math.min(this.cx, cols - 1) : cursor.outCol;
    this.cols = cols;
    this.wrapPending = false;
};

// ── lectura: líneas, selección, enlaces ─────────────────────────────────────
Emulator.prototype.lineCount = function () {
    return this.altActive ? this.rows : this.scrollback.length + this.rows;
};
Emulator.prototype.rowAt = function (abs) {
    if (this.altActive) return this.screen[abs] || null;
    if (abs < this.scrollback.length) return this.scrollback[abs] || null;
    return this.screen[abs - this.scrollback.length] || null;
};
Emulator.prototype.cursorLine = function () {
    return (this.altActive ? 0 : this.scrollback.length) + this.cy;
};
Emulator.prototype.lineText = function (abs, from, to) {
    var row = this.rowAt(abs);
    if (!row) return "";
    var out = "";
    var end = (to === undefined) ? row.length - 1 : Math.min(to, row.length - 1);
    for (var c = Math.max(0, from || 0); c <= end; c++) {
        if (row[c].w === 0) continue;
        out += row[c].c;
    }
    return out;
};
Emulator.prototype.selectionText = function (a, b) {
    var start = a, end = b;
    if (b.line < a.line || (b.line === a.line && b.col < a.col)) { start = b; end = a; }
    var out = "";
    for (var l = start.line; l <= end.line; l++) {
        var from = l === start.line ? start.col : 0;
        var to = l === end.line ? end.col : 100000;
        var text = this.lineText(l, from, to);
        var row = this.rowAt(l);
        var wrapped = row && row.wrapped && l !== end.line;
        out += wrapped ? text : text.replace(/\s+$/, "");
        if (l !== end.line && !wrapped) out += "\r\n";
    }
    return out;
};
Emulator.prototype.wordAt = function (abs, col) {
    var row = this.rowAt(abs);
    if (!row || col >= row.length) return null;
    var isWord = function (cell) { return cell && cell.c !== " " && cell.c !== ""; };
    if (!isWord(row[col])) return null;
    var s = col, e = col;
    while (s > 0 && isWord(row[s - 1])) s--;
    while (e < row.length - 1 && (isWord(row[e + 1]) || (row[e + 1] && row[e + 1].w === 0))) e++;
    return { from: s, to: e };
};

// ── enlaces web ─────────────────────────────────────────────────────────────
// Las reglas de `ui/enlaces.py` (que es quien los abre): `http(s)://…` y `localhost:3000`
// o `192.168.1.5:8080` sin esquema. Sin «lookbehind», que QML no tiene.
var WEB_URL = /https?:\/\/[^\s\x00-\x1f<>"'`\\^{}|]+/ig;
var WEB_LOCAL = /((?:localhost|\d{1,3}(?:\.\d{1,3}){3}):\d{2,5})(?!\w)(\/[^\s\x00-\x1f<>"'`\\^{}|]*)?/ig;

function _count(s, ch) { return s.split(ch).length - 1; }
function _blankChar(ch) { return ch <= " " || ch === " "; }

// Quita lo que una frase pega al final de un enlace: `.`, `,`, un `)` sin su `(`…
function cleanUrl(url) {
    while (url.length) {
        var end = url.charAt(url.length - 1);
        if (".,;:!?".indexOf(end) >= 0
                || (end === ")" && _count(url, ")") > _count(url, "("))
                || (end === "]" && _count(url, "]") > _count(url, "["))) url = url.slice(0, -1);
        else break;
    }
    return url;
}

// `999.1.1.1` o el puerto 99999 no son direcciones: no se subrayan.
function urlOk(url) {
    var m = /^(?:https?:\/\/)?(?:[^\/?#@]*@)?(\[[^\]]*\]|[^\/?#:]*)(?::(\d*))?/i.exec(url);
    if (!m || !m[1]) return false;
    if (m[2] && parseInt(m[2], 10) > 65535) return false;
    var ip = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/.exec(m[1]);
    return !ip || (+ip[1] < 256 && +ip[2] < 256 && +ip[3] < 256 && +ip[4] < 256);
}

// El enlace web que cubre el índice `target` de `text`: {url, start, end}, o null. Mira sólo el
// trozo sin espacios que lo rodea (ningún enlace los lleva): una línea larga no cuesta más.
function webLinkAt(text, target) {
    if (text.indexOf(":") < 0 || _blankChar(text.charAt(target))) return null;
    var lo = target, hi = target + 1, m, u;
    while (lo > 0 && target - lo < 2000 && !_blankChar(text.charAt(lo - 1))) lo--;
    while (hi < text.length && hi - target < 2000 && !_blankChar(text.charAt(hi))) hi++;
    var piece = text.slice(lo, hi), t = target - lo;
    WEB_URL.lastIndex = 0;
    while ((m = WEB_URL.exec(piece)) !== null) {
        if (m.index > t) break;
        u = cleanUrl(m[0]);
        if (t < m.index + u.length)
            return urlOk(u) ? { url: u, start: lo + m.index, end: lo + m.index + u.length } : null;
    }
    WEB_LOCAL.lastIndex = 0;
    while ((m = WEB_LOCAL.exec(piece)) !== null) {
        if (m.index > t) break;
        if (m.index > 0 && /[\w.\/:@-]/.test(piece.charAt(m.index - 1))) { WEB_LOCAL.lastIndex = m.index + 1; continue; }
        u = cleanUrl(m[0]);
        if (t < m.index + u.length)
            return urlOk(u) ? { url: u, start: lo + m.index, end: lo + m.index + u.length } : null;
    }
    return null;
}

// Las columnas que ocupa [start, end) en ESTA fila: el panel lo subraya al pasar con Ctrl.
function _cols(map, start, end) {
    var from = -1, to = -1;
    for (var q = start; q < end; q++)
        if (map[q] >= 0) { if (from < 0) from = map[q]; to = map[q]; }
    return { from: from, to: to };
}

// Un enlace bajo la columna `col`: una dirección web (`url`) o una ruta con línea opcional
// (`path`, `line`): la de un error de compilación, un traceback de Python o un `archivo:línea`.
Emulator.prototype.linkAt = function (abs, col) {
    if (!this.rowAt(abs)) return null;
    // Con las filas que el ajuste de línea partió: una ruta larga ocupa varias, pero no todas
    // (una línea enorme sin cortes recorría todas sus filas en cada movimiento del ratón).
    var span = Math.max(2, Math.ceil(2000 / this.cols)), first = abs, last = abs;
    while (first > 0 && abs - first < span && this.rowAt(first - 1) && this.rowAt(first - 1).wrapped) first--;
    while (last - abs < span && this.rowAt(last) && this.rowAt(last).wrapped && this.rowAt(last + 1)) last++;
    var text = "", map = [], target = -1;
    for (var l = first; l <= last; l++) {
        var row = this.rowAt(l);
        for (var c = 0; c < row.length; c++) {
            if (row[c].w === 0) continue;
            if (l === abs && c === col) target = map.length;
            for (var k = 0; k < row[c].c.length; k++) { text += row[c].c.charAt(k); map.push(l === abs ? c : -1); }
        }
    }
    if (target < 0) return null;
    // Una dirección web va antes: `127.0.0.1:5000` se leía como la ruta «127.0.0.1» y su línea.
    var web = webLinkAt(text, target);
    if (web) {
        var wc = _cols(map, web.start, web.end);
        return { path: "", line: 0, url: web.url, from: wc.from, to: wc.to };
    }
    // Las rutas se buscan sólo cerca del cursor: la segunda expresión es lenta en líneas enormes.
    var lo = Math.max(0, target - 300), part = text.slice(lo, target + 300);
    var patterns = [
        /File "([^"]+)", line (\d+)/g,
        /((?:[A-Za-z]:[\\\/]|\.{1,2}[\\\/])?[\w\-. \\\/]*[\w\-]\.[A-Za-z0-9]{1,8})(?:[:(](\d+)(?::\d+)?\)?)?/g
    ];
    for (var pi = 0; pi < patterns.length; pi++) {
        var re = patterns[pi], m;
        re.lastIndex = 0;
        while ((m = re.exec(part)) !== null) {
            var at = lo + m.index;
            if (target >= at && target < at + m[0].length) {
                var path = m[1].replace(/^\s+|\s+$/g, "");
                if (path.length < 3 || /^\d+(\.\d+)*$/.test(path)) return null;
                var pc = _cols(map, at, at + m[0].length);
                return { path: path, line: m[2] ? parseInt(m[2], 10) : 0, url: "", from: pc.from, to: pc.to };
            }
            if (m[0].length === 0) re.lastIndex++;
        }
    }
    return null;
};

// ── la sesión anterior: se guarda en texto plano y vuelve encima del historial ──
Emulator.prototype.plainText = function (maxLines) {
    var rows = this.scrollback.concat(this.primary), lines = [], cur = "";
    for (var r = 0; r < rows.length; r++) {
        var row = rows[r];
        for (var c = 0; c < row.length; c++) if (row[c].w !== 0) cur += row[c].c;
        if (row.wrapped) continue;
        lines.push(cur.replace(/\s+$/, ""));
        cur = "";
    }
    while (lines.length && lines[lines.length - 1] === "") lines.pop();
    return lines.slice(-maxLines);
};
//: Directo al historial, sin pasar por la pantalla: el primer borrado de ConPTY no lo toca.
Emulator.prototype.restoreText = function (lines, color) {
    for (var i = 0; i < lines.length; i++) {
        var row = [], chars = Array.from(lines[i]);
        for (var k = 0; k < chars.length; k++) {
            var w = cpWidth(chars[k].codePointAt(0));
            if (w === 0) { if (row.length) row[row.length - 1].c += chars[k]; continue; }
            if (row.length + w > this.cols) { row.wrapped = true; this._pushScrollback(row); row = []; }
            row.push({ c: chars[k], f: color, b: "", a: 0, w: w });
            if (w === 2) row.push({ c: "", f: color, b: "", a: 0, w: 0 });
        }
        row.wrapped = false;
        this._pushScrollback(row);
    }
};

function create(cols, rows) { return new Emulator(cols, rows); }
