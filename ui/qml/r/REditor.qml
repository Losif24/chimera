// REditor.qml — un script de R en su pestaña.
//
// Ctrl+Intro manda a la consola la orden del cursor (aunque ocupe varias líneas:
// la raya del margen dice cuál; ver `r/codigo.py`) o lo seleccionado, y baja a la
// siguiente. Ctrl+Mayús+Intro ejecuta el script entero con `source()`. Los atajos
// de siempre en R: Alt+- escribe « <- » y Ctrl+Mayús+M « |> ».
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import chimera 1.0
import "../components"

Item {
    id: guion

    property string ruta: ""
    property string titulo: ""
    property string textoInicial: ""
    property var colores: ({})
    property bool activa: false
    //: El puerto del servidor de la sesión, para completar nombres (0: R aún no contesta).
    property int puerto: 0
    readonly property bool modificado: editor.text !== guion._guardado
    property string _guardado: ""
    property var _actual: ({})

    signal aviso(string texto)
    //: Código para la consola (ver `RApp.enviar`).
    signal ejecutar(string codigo)
    signal ejecutarArchivo(string ruta)
    signal pideGuardarComo()
    signal guardado(string ruta)

    Component.onCompleted: {
        editor.text = guion.textoInicial;
        guion._guardado = editor.text;
        editor.cursorPosition = 0;
    }

    function texto() { return editor.text; }
    function enfocar() { editor.forceActiveFocus(); }
    //: Tras «Guardar como»: el script vive ya en otra ruta.
    function marcarGuardado(nuevaRuta) {
        guion.ruta = nuevaRuta;
        guion._guardado = editor.text;
    }

    // ── líneas ──────────────────────────────────────────────────────────────
    function _lineaDe(posicion) {
        var antes = editor.getText(0, posicion);
        return antes.split("\n").length - 1;
    }
    function _inicioDeLinea(linea) {
        var t = editor.text, pos = 0;
        for (var i = 0; i < linea; i++) {
            var n = t.indexOf("\n", pos);
            if (n < 0) return t.length;
            pos = n + 1;
        }
        return pos;
    }
    function _finDeLinea(linea) {
        var inicio = guion._inicioDeLinea(linea);
        var n = editor.text.indexOf("\n", inicio);
        return n < 0 ? editor.text.length : n;
    }
    function irALinea(linea) {
        editor.cursorPosition = guion._inicioDeLinea(Math.max(0, linea));
        editor.forceActiveFocus();
    }

    // ── ejecutar ────────────────────────────────────────────────────────────
    function ejecutarActual() {
        if (editor.selectionStart !== editor.selectionEnd) {
            guion.ejecutar(editor.getText(editor.selectionStart, editor.selectionEnd));
            return;
        }
        var linea = guion._lineaDe(editor.cursorPosition);
        var rango = app.ordenEn(editor.text, linea);
        if (rango.desde === undefined) return;
        guion.ejecutar(editor.getText(guion._inicioDeLinea(rango.desde), guion._finDeLinea(rango.hasta)));
        editor.cursorPosition = guion._inicioDeLinea(app.siguienteLinea(editor.text, rango.hasta));
    }
    function ejecutarTodo() {
        if (guion.ruta && guion.modificado && !guion.guardar()) return;
        if (guion.ruta) guion.ejecutarArchivo(guion.ruta);
        else guion.ejecutar(editor.text);
    }

    // ── guardar ─────────────────────────────────────────────────────────────
    function guardar() {
        if (!guion.ruta) { guion.pideGuardarComo(); return false; }
        var r = app.guardarScript(guion.ruta, editor.text);
        if (!r.ok) { guion.aviso(r.error); return false; }
        guion._guardado = editor.text;
        guion.guardado(guion.ruta);
        return true;
    }

    // ── escribir ────────────────────────────────────────────────────────────
    function _sangria(linea) {
        var m = linea.match(/^[ \t]*/);
        return m ? m[0] : "";
    }
    //: Intro: la sangría de la línea, y dos espacios más tras «{», «(» o un operador al final.
    function _nuevaLinea() {
        var inicio = guion._inicioDeLinea(guion._lineaDe(editor.cursorPosition));
        var antes = editor.getText(inicio, editor.cursorPosition);
        var sangria = guion._sangria(antes);
        if (/[{(\[]\s*$/.test(antes) || /(<-|\|>|%>%|\+|,)\s*$/.test(antes)) sangria += "  ";
        editor.remove(editor.selectionStart, editor.selectionEnd);
        editor.insert(editor.cursorPosition, "\n" + sangria);
    }
    //: Ctrl+Mayús+C: comenta o descomenta las líneas elegidas con «# ».
    function alternarComentario() {
        var desde = guion._lineaDe(Math.min(editor.selectionStart, editor.selectionEnd));
        var hasta = guion._lineaDe(Math.max(editor.selectionStart, editor.selectionEnd));
        var lineas = [];
        for (var i = desde; i <= hasta; i++)
            lineas.push(editor.getText(guion._inicioDeLinea(i), guion._finDeLinea(i)));
        var todas = lineas.every(function(l) { return /^\s*#/.test(l) || l.trim() === ""; });
        var nuevas = lineas.map(function(l) {
            if (l.trim() === "") return l;
            return todas ? l.replace(/^(\s*)# ?/, "$1") : l.replace(/^(\s*)/, "$1# ");
        });
        var a = guion._inicioDeLinea(desde), b = guion._finDeLinea(hasta);
        editor.remove(a, b);
        editor.insert(a, nuevas.join("\n"));
        editor.select(a, a + nuevas.join("\n").length);
    }

    // ── completar (lo que completa la consola con el tabulador) ─────────────
    function _completar() {
        if (!guion.puerto) return;
        var inicio = guion._inicioDeLinea(guion._lineaDe(editor.cursorPosition));
        var linea = editor.getText(inicio, editor.cursorPosition);
        var peticion = new XMLHttpRequest();
        peticion.onreadystatechange = function() {
            if (peticion.readyState !== XMLHttpRequest.DONE || peticion.status !== 200) return;
            var r;
            try { r = JSON.parse(peticion.responseText); } catch (e) { return; }
            var opciones = (r.opciones || []).filter(function(o) { return o !== r.token; });
            if (!opciones.length) { completar.close(); return; }
            completar.lista = opciones;
            completar.largo = (r.token || "").length;
            completar.elegida = 0;
            var c = editor.cursorRectangle;
            var punto = editor.mapToItem(guion, c.x, c.y + c.height + 2);
            completar.x = Math.min(punto.x, guion.width - completar.width - 8);
            completar.y = punto.y;
            completar.open();
        };
        peticion.open("GET", "http://127.0.0.1:" + guion.puerto + "/custom/chimera/completar?linea="
                             + encodeURIComponent(linea));
        peticion.send();
    }
    function _aceptar() {
        var elegida = completar.lista[completar.elegida];
        if (elegida === undefined) return;
        var fin = editor.cursorPosition;
        editor.remove(fin - completar.largo, fin);
        editor.insert(fin - completar.largo, elegida);
        completar.close();
    }

    Shortcut { sequence: "Ctrl+S"; enabled: guion.activa; onActivated: guion.guardar() }
    Shortcut { sequence: "Ctrl+Shift+S"; enabled: guion.activa; onActivated: guion.pideGuardarComo() }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: theme.db_barra || 34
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
                    tip: "La orden del cursor o lo seleccionado  (Ctrl+Intro)"
                    onClicked: guion.ejecutarActual()
                }
                IconButton {
                    iconName: "step-over"
                    text: "Todo"
                    tip: "El script entero, con source()  (Ctrl+Mayús+Intro)"
                    onClicked: guion.ejecutarTodo()
                }
                IconButton {
                    iconName: "save"
                    text: "Guardar"
                    tip: "Ctrl+S"
                    enabled: guion.modificado || !guion.ruta
                    onClicked: guion.guardar()
                }
                Text {
                    Layout.leftMargin: 8
                    Layout.fillWidth: true
                    text: guion.ruta ? app.rutaNativa(guion.ruta) : "sin guardar"
                    elide: Text.ElideMiddle
                    color: theme.ink_faint
                    font.pixelSize: theme.small
                    font.family: theme.ui
                }
                Text {
                    visible: guion.width > 760
                    text: "Alt+-  ←  ·  Ctrl+Mayús+M  |>  ·  Ctrl+Espacio completa"
                    color: theme.ink_faint
                    font.pixelSize: theme.tiny
                    font.family: theme.ui
                }
                IconButton {
                    quiet: true
                    visible: guion.ruta !== ""
                    iconName: "code"
                    iconSize: 13
                    tip: "Abrir en CODE"
                    onClicked: app.abrirEnCode(guion.ruta, guion._lineaDe(editor.cursorPosition) + 1)
                }
            }
        }

        Flickable {
            id: desplazable
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ThinScrollBar {}
            ScrollBar.horizontal: ThinScrollBar {}

            TextArea.flickable: TextArea {
                id: editor
                readonly property int anchoMargen: Math.max(3, String(editor.lineCount).length) * letra.advanceWidth + 26
                leftPadding: editor.anchoMargen + 12
                topPadding: 10
                rightPadding: 12
                bottomPadding: 40
                wrapMode: TextEdit.NoWrap
                selectByMouse: true
                persistentSelection: true
                tabStopDistance: letra.advanceWidth * 2
                color: theme.ink
                selectionColor: theme.selection
                selectedTextColor: theme.ink
                font.family: theme.mono
                font.pixelSize: theme.body
                background: Rectangle { color: theme.background }

                TextMetrics { id: letra; font: editor.font; text: "M" }

                CodeHighlighter {
                    textDocument: editor.textDocument
                    language: "R"
                    conditionalColor: guion.colores.conditional || theme.ink
                    keywordColor: guion.colores.keyword || theme.ink
                    commentColor: guion.colores.comment || theme.ink_faint
                    stringColor: guion.colores.string || theme.ink
                    numberColor: guion.colores.number || theme.ink
                    functionColor: guion.colores.function || theme.ink
                    decoratorColor: guion.colores.decorator || theme.ink
                }

                // Los números de línea: un solo texto con la misma letra (y el mismo alto de línea).
                Rectangle {
                    x: 0
                    y: 0
                    width: editor.anchoMargen
                    height: Math.max(editor.height, desplazable.height)
                    color: theme.surface
                    Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: theme.border }
                    Text {
                        x: 0
                        y: editor.topPadding
                        width: editor.anchoMargen - 12
                        horizontalAlignment: Text.AlignRight
                        text: { var n = editor.lineCount, s = []; for (var i = 1; i <= n; i++) s.push(i); return s.join("\n"); }
                        color: theme.ink_faint
                        font: editor.font
                    }
                }

                // La orden que ejecuta Ctrl+Intro: una raya junto a los números.
                Rectangle {
                    readonly property rect desde: guion._actual.desde !== undefined
                                                  ? editor.positionToRectangle(guion._inicioDeLinea(guion._actual.desde)) : Qt.rect(0, 0, 0, 0)
                    readonly property rect hasta: guion._actual.desde !== undefined
                                                  ? editor.positionToRectangle(guion._inicioDeLinea(guion._actual.hasta)) : Qt.rect(0, 0, 0, 0)
                    visible: guion._actual.desde !== undefined && editor.selectionStart === editor.selectionEnd
                    x: editor.anchoMargen + 3
                    y: desde.y
                    width: 3
                    height: hasta.y + hasta.height - desde.y
                    radius: 1.5
                    color: theme.ink_faint
                }

                onCursorPositionChanged: actualTimer.restart()
                onTextChanged: actualTimer.restart()

                Keys.onPressed: function(evento) {
                    var ctrl = (evento.modifiers & Qt.ControlModifier) !== 0;
                    var mayus = (evento.modifiers & Qt.ShiftModifier) !== 0;
                    var alt = (evento.modifiers & Qt.AltModifier) !== 0;
                    if (completar.visible) {
                        if (evento.key === Qt.Key_Down || evento.key === Qt.Key_Up) {
                            var paso = evento.key === Qt.Key_Down ? 1 : -1;
                            completar.elegida = (completar.elegida + paso + completar.lista.length) % completar.lista.length;
                            evento.accepted = true;
                            return;
                        }
                        if ((evento.key === Qt.Key_Return || evento.key === Qt.Key_Enter || evento.key === Qt.Key_Tab) && !ctrl) {
                            guion._aceptar();
                            evento.accepted = true;
                            return;
                        }
                        if (evento.key === Qt.Key_Escape) { completar.close(); evento.accepted = true; return; }
                    }
                    if (ctrl && (evento.key === Qt.Key_Return || evento.key === Qt.Key_Enter)) {
                        if (mayus) guion.ejecutarTodo(); else guion.ejecutarActual();
                        evento.accepted = true;
                    } else if (evento.key === Qt.Key_Return || evento.key === Qt.Key_Enter) {
                        guion._nuevaLinea();
                        evento.accepted = true;
                    } else if (ctrl && evento.key === Qt.Key_Space) {
                        guion._completar();
                        evento.accepted = true;
                    } else if (alt && !ctrl && evento.key === Qt.Key_Minus) {
                        editor.remove(editor.selectionStart, editor.selectionEnd);
                        editor.insert(editor.cursorPosition, " <- ");
                        evento.accepted = true;
                    } else if (ctrl && mayus && evento.key === Qt.Key_M) {
                        editor.remove(editor.selectionStart, editor.selectionEnd);
                        editor.insert(editor.cursorPosition, " |> ");
                        evento.accepted = true;
                    } else if (ctrl && mayus && evento.key === Qt.Key_C) {
                        guion.alternarComentario();
                        evento.accepted = true;
                    } else if (evento.key === Qt.Key_Tab && !ctrl) {
                        editor.remove(editor.selectionStart, editor.selectionEnd);
                        editor.insert(editor.cursorPosition, "  ");
                        evento.accepted = true;
                    }
                }
            }
        }
        Timer {
            id: actualTimer
            interval: 150
            onTriggered: guion._actual = app.ordenEn(editor.text, guion._lineaDe(editor.cursorPosition))
        }
    }

    Popup {
        id: completar
        property var lista: []
        property int elegida: 0
        property int largo: 0
        width: 280
        height: Math.min(lista.length, 10) * 24 + 8
        padding: 4
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        background: Rectangle { color: theme.overlay; radius: theme.radius_small; border.width: 1; border.color: theme.border_strong }
        contentItem: ListView {
            clip: true
            model: completar.lista
            currentIndex: completar.elegida
            onCurrentIndexChanged: positionViewAtIndex(currentIndex, ListView.Contain)
            delegate: Rectangle {
                required property var modelData
                required property int index
                width: ListView.view ? ListView.view.width : 0
                height: 24
                radius: theme.radius_small
                color: index === completar.elegida ? theme.selection : "transparent"
                Text {
                    anchors.left: parent.left
                    anchors.leftMargin: 8
                    anchors.verticalCenter: parent.verticalCenter
                    text: modelData
                    color: theme.ink
                    font.family: theme.mono
                    font.pixelSize: theme.small
                }
                MouseArea {
                    anchors.fill: parent
                    onClicked: { completar.elegida = index; guion._aceptar(); }
                }
            }
        }
    }
}
