// ReferencesPanel.qml — una lista de sitios en el código, clicable.
//
// Sirve para las preguntas que dan una lista en vez de un salto único:
// «buscar referencias», «ir a definición» cuando hay más de una posible,
// «problemas del proyecto» y «buscar texto». El título dice cuál toca cada
// vez; la fila es la misma. Cada fila puede llevar un `badge` —un símbolo
// corto y su color— para lo que haga falta remarcar: el rombo de «esto es
// la definición», el triángulo de una violación de capas, nada si no hace
// falta ninguno.
//
// `searchable: true` cambia el título fijo por un campo de texto: la única
// de las cuatro preguntas de arriba que necesita que el propio panel pida
// algo, en vez de recibirlo ya calculado.
//
// `replaceMode` añade el campo «reemplazar por» y deja cada coincidencia
// con su casilla: lo tachado es lo que se va y lo verde lo que entra.
//
// Los resultados salen agrupados por archivo, con su cabecera plegable: con
// cuarenta coincidencias en seis archivos, se ve primero DÓNDE y luego qué.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

ColumnLayout {
    id: root

    property string title: ""
    //: El rótulo del modo: BUSCAR, REEMPLAZAR, REFERENCIAS, PROBLEMAS…
    property string modeLabel: ""
    property bool searchable: false
    //: Distinguir mayúsculas al buscar.  Lo enseña sólo el modo búsqueda;
    //: quien lo escucha decide qué hacer con él (ver `CodeEditor.qml`).
    property bool caseSensitive: false
    property string searchQuery: ""
    property string searchPlaceholder: "buscar…"
    //: [{path, line, text, isDefinition}] o [{path, line, text, badge, badgeColor}]
    //: y, al reemplazar, [{path, rel, line, col, key, before, match, after}]
    property var results: []
    property string footer: ""

    property bool replaceMode: false
    property string replaceText: ""
    property bool wholeWord: false
    //: Lo buscado es una expresión regular (sintaxis de Python, el mismo motor que busca y
    //: reemplaza: `core/analysis/search.patron`); en el reemplazo, grupos con \1 o $1.
    property bool regex: false
    //: {clave: true} de las coincidencias desmarcadas.
    property var excluded: ({})
    property bool canUndo: false

    signal jumpRequested(string path, int line)
    signal closeRequested()
    signal searchSubmitted(string query)
    signal replaceRequested()
    signal undoRequested()
    //: Sacarlo a una ventana aparte (sólo se ofrece mientras está dentro de CODE).
    property bool puedeSoltar: false
    signal soltarPedido()

    function focusSearch() { searchField.forceActiveFocus(); searchField.selectAll(); }

    //: Lo buscado cuando se pidió (no lo que se está escribiendo ahora).
    property string _buscado: ""
    //: El reemplazo con el que se calculó la vista previa: si se sigue escribiendo, lo de antes ya no vale.
    property string _reemplazado: ""
    onResultsChanged: { root._buscado = root.searchQuery; root._reemplazado = root.replaceText; }
    //: Con regex, lo que entra depende de cada coincidencia (sus grupos): la vista previa se
    //: recalcula al escribir el reemplazo, un momento después de parar.
    Timer {
        id: previaTimer
        interval: 400
        onTriggered: if (root.replaceMode && root.regex && searchField.text.length > 0)
                         root.searchSubmitted(searchField.text)
    }
    onReplaceTextChanged: if (root.replaceMode && root.regex) previaTimer.restart()
    //: {ruta: true} de los archivos plegados en la lista.
    property var _plegados: ({})

    readonly property int _marcadas: {
        var n = 0;
        for (var i = 0; i < root.results.length; i++)
            if (!root.excluded[root.results[i].key]) n++;
        return n;
    }
    //: Los grupos por archivo, en el orden en que aparece cada uno.
    readonly property var _grupos: {
        var orden = [], porRuta = {};
        for (var i = 0; i < root.results.length; i++) {
            var r = root.results[i];
            if (!porRuta[r.path]) { porRuta[r.path] = []; orden.push(r.path); }
            porRuta[r.path].push(r);
        }
        return orden.map(function(ruta) { return {path: ruta, items: porRuta[ruta]}; });
    }
    //: Lo que pinta la lista: una cabecera por archivo y sus filas debajo.
    readonly property var _filas: {
        var out = [];
        for (var g = 0; g < root._grupos.length; g++) {
            var grupo = root._grupos[g];
            out.push({header: true, path: grupo.path, count: grupo.items.length,
                      rel: grupo.items[0].rel || ""});
            if (root._plegados[grupo.path]) continue;
            for (var i = 0; i < grupo.items.length; i++) out.push(grupo.items[i]);
        }
        return out;
    }

    function _alternar(clave) {
        var siguiente = {};
        for (var k in root.excluded) siguiente[k] = true;
        if (siguiente[clave]) delete siguiente[clave]; else siguiente[clave] = true;
        root.excluded = siguiente;
    }
    //: "todo", "nada" o "parte" de las coincidencias de un archivo marcadas.
    function _marcaArchivo(ruta) {
        var total = 0, fuera = 0;
        for (var i = 0; i < root.results.length; i++) {
            if (root.results[i].path !== ruta) continue;
            total++;
            if (root.excluded[root.results[i].key]) fuera++;
        }
        return fuera === 0 ? "todo" : fuera === total ? "nada" : "parte";
    }
    function _alternarArchivo(ruta) {
        var marcar = root._marcaArchivo(ruta) !== "todo";
        var siguiente = {};
        for (var k in root.excluded) siguiente[k] = true;
        for (var i = 0; i < root.results.length; i++) {
            if (root.results[i].path !== ruta) continue;
            if (marcar) delete siguiente[root.results[i].key];
            else siguiente[root.results[i].key] = true;
        }
        root.excluded = siguiente;
    }
    function _plegar(ruta) {
        var siguiente = {};
        for (var k in root._plegados) siguiente[k] = true;
        if (siguiente[ruta]) delete siguiente[ruta]; else siguiente[ruta] = true;
        root._plegados = siguiente;
    }
    function _html(s) {
        return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/ /g, "&nbsp;");
    }
    //: El texto de una fila con lo buscado resaltado: por los tramos que da el motor (`spans`,
    //: exactos también con regex o palabra completa); sin ellos, buscando el texto tal cual.
    function _resaltar(texto, spans) {
        if (spans && spans.length > 0) {
            var trozos = "", hasta = 0;
            for (var k = 0; k < spans.length; k++) {
                var a = Math.max(hasta, spans[k][0]), b = Math.min(texto.length, spans[k][1]);
                if (b <= a) continue;
                trozos += root._html(texto.substring(hasta, a))
                        + "<font color='" + theme.accent + "'><b>" + root._html(texto.substring(a, b)) + "</b></font>";
                hasta = b;
            }
            return trozos + root._html(texto.substring(hasta));
        }
        var q = root._buscado;
        if (!root.searchable || q.length < 1) return root._html(texto);
        var hay = root.caseSensitive ? texto : texto.toLowerCase();
        var aguja = root.caseSensitive ? q : q.toLowerCase();
        var out = "", desde = 0, i;
        while ((i = hay.indexOf(aguja, desde)) >= 0) {
            out += root._html(texto.substring(desde, i))
                 + "<font color='" + theme.accent + "'><b>" + root._html(texto.substr(i, q.length)) + "</b></font>";
            desde = i + q.length;
        }
        return out + root._html(texto.substring(desde));
    }

    spacing: 0

    //: Los botones de esta cabecera, más bajos que los de un diálogo.
    component BotonPanel: IconButton {
        implicitHeight: 22
        height: 22
        leftPadding: text ? 8 : 5
        rightPadding: text ? 8 : 5
        iconSize: 11
        // Pulsar «Aa», «ab» o «.*» no se lleva el teclado: se sigue escribiendo en la búsqueda.
        focusPolicy: Qt.NoFocus
    }

    Rectangle {
        Layout.fillWidth: true
        Layout.preferredHeight: 32
        color: theme.surface

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: theme.space_2
            anchors.rightMargin: 6
            spacing: 6

            // El rótulo del modo: se sabe de un vistazo qué lista es ésta.
            Rectangle {
                visible: root.modeLabel !== ""
                Layout.preferredHeight: 18
                Layout.preferredWidth: rotulo.implicitWidth + 12
                radius: 4
                color: theme.accent_soft
                Text {
                    id: rotulo
                    anchors.centerIn: parent
                    text: root.modeLabel
                    color: theme.accent
                    font.pixelSize: theme.tiny
                    font.family: theme.ui
                    font.weight: Font.DemiBold
                    font.letterSpacing: 0.8
                }
            }
            Icon {
                visible: root.searchable
                name: "search"
                size: 12
                tint: searchField.activeFocus ? theme.accent : theme.ink_faint
            }
            TextField {
                id: searchField
                HoverHandler { cursorShape: Qt.IBeamCursor }
                visible: root.searchable
                Layout.fillWidth: true
                placeholderText: root.searchPlaceholder
                placeholderTextColor: theme.ink_faint
                text: root.searchQuery
                color: theme.ink
                font.pixelSize: theme.small
                font.family: theme.mono
                leftPadding: 4
                topPadding: 3
                bottomPadding: 3
                selectByMouse: true
                selectionColor: theme.accent
                selectedTextColor: theme.ink_inverse
                background: Item {}
                onTextChanged: root.searchQuery = text
                Keys.onReturnPressed: root.searchSubmitted(searchField.text)
                Keys.onEnterPressed: root.searchSubmitted(searchField.text)
                Keys.onEscapePressed: root.closeRequested()
            }
            Text {
                visible: !root.searchable
                Layout.fillWidth: true
                text: root.title
                elide: Text.ElideRight
                color: theme.ink_dim
                font.pixelSize: theme.small
                font.family: theme.ui
                font.weight: Font.DemiBold
            }
            BotonPanel {
                visible: root.searchable
                text: "Aa"
                active: root.caseSensitive
                tip: root.caseSensitive
                     ? "Distinguiendo mayúsculas y minúsculas"
                     : "Sin distinguir mayúsculas y minúsculas"
                onClicked: {
                    root.caseSensitive = !root.caseSensitive;
                    if (searchField.text.length > 0)
                        root.searchSubmitted(searchField.text);
                }
            }
            BotonPanel {
                visible: root.searchable
                text: "ab"
                active: root.wholeWord
                tip: root.wholeWord ? "Sólo palabras completas" : "También dentro de otras palabras"
                onClicked: {
                    root.wholeWord = !root.wholeWord;
                    if (searchField.text.length > 0)
                        root.searchSubmitted(searchField.text);
                }
            }
            BotonPanel {
                visible: root.searchable
                text: ".*"
                active: root.regex
                tip: root.regex
                     ? "Expresión regular (como en Python): \\d+, ^def, (a|b)…  En el reemplazo, grupos con \\1 o $1"
                     : "Texto tal cual  ·  pulsa para buscar con una expresión regular"
                onClicked: {
                    root.regex = !root.regex;
                    if (searchField.text.length > 0)
                        root.searchSubmitted(searchField.text);
                }
            }
            BotonPanel {
                visible: root.puedeSoltar
                iconName: "external"
                tip: "Soltar en una ventana aparte"
                onClicked: root.soltarPedido()
            }
            BotonPanel {
                iconName: "close"
                tip: "Cerrar  (Esc)"
                onClicked: root.closeRequested()
            }
        }
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }
    }

    // La segunda fila del modo reemplazar: por qué se cambia y el botón.
    Rectangle {
        visible: root.replaceMode
        Layout.fillWidth: true
        Layout.preferredHeight: 32
        color: theme.surface

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: theme.space_2
            anchors.rightMargin: 6
            spacing: 6

            Text {
                text: "→"
                color: replaceField.activeFocus ? theme.positive : theme.ink_faint
                font.pixelSize: theme.body
                font.family: theme.ui
                Layout.leftMargin: 1
            }
            TextField {
                id: replaceField
                HoverHandler { cursorShape: Qt.IBeamCursor }
                Layout.fillWidth: true
                placeholderText: root.regex ? "reemplazar por…  (grupos: \\1 o $1 · Intro aplica)"
                                            : "reemplazar por…  (Intro aplica)"
                placeholderTextColor: theme.ink_faint
                text: root.replaceText
                color: theme.ink
                font.pixelSize: theme.small
                font.family: theme.mono
                leftPadding: 4
                topPadding: 3
                bottomPadding: 3
                selectByMouse: true
                selectionColor: theme.accent
                selectedTextColor: theme.ink_inverse
                background: Item {}
                onTextChanged: root.replaceText = text
                Keys.onReturnPressed: if (root._marcadas > 0) root.replaceRequested()
                Keys.onEnterPressed: if (root._marcadas > 0) root.replaceRequested()
                Keys.onEscapePressed: root.closeRequested()
            }
            Text {
                visible: root.canUndo
                text: "Deshacer"
                color: undoMouse.containsMouse ? theme.accent : theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.ui
                font.underline: undoMouse.containsMouse
                MouseArea {
                    id: undoMouse
                    anchors.fill: parent
                    anchors.margins: -4
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: root.undoRequested()
                }
                ToolTip.visible: undoMouse.containsMouse
                ToolTip.delay: 500
                ToolTip.text: "Devuelve los archivos a como estaban antes del último reemplazo"
            }
            BotonPanel {
                text: root._marcadas > 0 ? "Reemplazar " + root._marcadas : "Reemplazar"
                enabled: root._marcadas > 0
                accent: root._marcadas > 0
                tip: "Cambia en disco las coincidencias marcadas  (Intro)"
                onClicked: root.replaceRequested()
            }
        }
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }
    }

    Text {
        visible: root.searchable && root.title !== ""
        Layout.fillWidth: true
        Layout.leftMargin: theme.space_3
        Layout.topMargin: 5
        Layout.bottomMargin: 2
        text: root.title
        color: theme.ink_faint
        font.pixelSize: theme.tiny
        font.family: theme.ui
    }

    ListView {
        id: list
        boundsBehavior: Flickable.StopAtBounds
        flickDeceleration: 3000
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        spacing: 0
        model: root._filas
        ScrollBar.vertical: ThinScrollBar {}

        delegate: Loader {
            required property var modelData
            width: list.width
            sourceComponent: modelData.header ? cabeceraArchivo : filaResultado
            property var dato: modelData
        }

        Column {
            anchors.centerIn: parent
            visible: list.count === 0
            spacing: 6
            width: Math.min(list.width - 40, 420)
            Text {
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.WordWrap
                text: root.searchable && root.searchQuery === ""
                      ? (root.replaceMode ? "Escribe qué buscar y por qué cambiarlo, y pulsa Intro."
                                          : "Escribe lo que buscas y pulsa Intro.")
                      : (root.footer !== "" ? root.footer : "Sin resultados.")
                color: theme.ink_dim
                font.pixelSize: theme.small
                font.family: theme.ui
            }
            Text {
                visible: root.searchable && root.searchQuery === ""
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.WordWrap
                text: root.replaceMode
                      ? "Verás cada cambio antes de hacerlo y podrás desmarcar los que no quieras."
                      : "Busca en el contenido de todos los archivos, no sólo en sus nombres."
                color: theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.ui
            }
        }
    }

    Component {
        id: cabeceraArchivo
        Rectangle {
            id: cab
            readonly property var d: parent ? parent.dato : ({})
            //: Sin archivo (un error del enlazador): el grupo lo dice, en vez de una cabecera vacía.
            readonly property string nombre: d.path ? d.path.split("/").pop() : "sin archivo"
            readonly property string carpeta: {
                if (!d.path) return "no señalan una línea: el enlazador, avisos generales…";
                var r = (d.rel || d.path || "").split("/");
                r.pop();
                return r.join("/");
            }
            readonly property string marca: root.replaceMode ? root._marcaArchivo(d.path) : ""
            width: parent ? parent.width : 0
            height: 26
            color: cabMouse.containsMouse ? theme.raised : "transparent"

            MouseArea {
                id: cabMouse
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: root._plegar(cab.d.path)
            }
            Row {
                anchors.left: parent.left
                anchors.leftMargin: theme.space_2
                anchors.right: contador.left
                anchors.rightMargin: 8
                anchors.verticalCenter: parent.verticalCenter
                spacing: 6
                clip: true
                Icon {
                    name: root._plegados[cab.d.path] ? "chevron-right" : "chevron-down"
                    size: 10
                    tint: theme.ink_faint
                    anchors.verticalCenter: parent.verticalCenter
                }
                // Casilla del archivo entero (todas sus coincidencias a la vez).
                Rectangle {
                    visible: root.replaceMode
                    width: 13
                    height: 13
                    radius: 3
                    anchors.verticalCenter: parent.verticalCenter
                    color: cab.marca === "todo" ? theme.accent : "transparent"
                    border.width: 1
                    border.color: cab.marca === "nada" ? theme.border_strong : theme.accent
                    Rectangle {
                        visible: cab.marca === "parte"
                        anchors.centerIn: parent
                        width: 7
                        height: 2
                        color: theme.accent
                    }
                    Icon {
                        anchors.centerIn: parent
                        visible: cab.marca === "todo"
                        name: "check"
                        size: 10
                        tint: theme.ink_inverse
                    }
                    MouseArea {
                        anchors.fill: parent
                        anchors.margins: -5
                        cursorShape: Qt.PointingHandCursor
                        onClicked: root._alternarArchivo(cab.d.path)
                    }
                }
                Image {
                    readonly property string lenguaje: cab.nombre ? app.languageForPath(cab.nombre) : ""
                    visible: source != ""
                    source: lenguaje ? app.languageIcon(lenguaje) : ""
                    width: 13
                    height: 13
                    sourceSize.width: 13 * Screen.devicePixelRatio
                    sourceSize.height: 13 * Screen.devicePixelRatio
                    anchors.verticalCenter: parent.verticalCenter
                    fillMode: Image.PreserveAspectFit
                    mipmap: true
                }
                Text {
                    text: cab.nombre
                    color: theme.ink
                    font.pixelSize: theme.small
                    font.family: theme.ui
                    font.weight: Font.DemiBold
                    anchors.verticalCenter: parent.verticalCenter
                }
                Text {
                    text: cab.carpeta
                    color: theme.ink_faint
                    font.pixelSize: theme.tiny
                    font.family: theme.ui
                    anchors.verticalCenter: parent.verticalCenter
                    elide: Text.ElideLeft
                }
            }
            Rectangle {
                id: contador
                anchors.right: parent.right
                anchors.rightMargin: theme.space_3
                anchors.verticalCenter: parent.verticalCenter
                width: contadorTexto.implicitWidth + 12
                height: 16
                radius: 8
                color: theme.raised
                Text {
                    id: contadorTexto
                    anchors.centerIn: parent
                    text: cab.d.count || 0
                    color: theme.ink_dim
                    font.pixelSize: theme.tiny
                    font.family: theme.mono
                }
            }
            ToolTip.visible: cabMouse.containsMouse
            ToolTip.delay: 700
            ToolTip.text: (cab.d.path || "") + (root._plegados[cab.d.path] ? "  ·  clic para desplegar" : "  ·  clic para plegar")
        }
    }

    Component {
        id: filaResultado
        Rectangle {
            id: rowDelegate
            readonly property var modelData: parent ? parent.dato : ({})
            readonly property string _badge: modelData.badge !== undefined ? modelData.badge
                                             : (modelData.isDefinition ? "◆" : "")
            readonly property color _badgeColor: modelData.badgeColor !== undefined
                                                 ? modelData.badgeColor : theme.accent
            readonly property bool _marcada: root.replaceMode && !root.excluded[modelData.key]
            //: Lo que entra en esta coincidencia: con regex, el del motor (con sus grupos) mientras
            //: el reemplazo siga siendo el de la vista previa; si no, lo escrito tal cual.
            readonly property string _nuevo: root.regex && modelData.nuevo !== undefined
                                             && root.replaceText === root._reemplazado
                                             ? modelData.nuevo : root.replaceText
            width: parent ? parent.width : 0
            height: 24
            color: rHover.containsMouse ? theme.raised : "transparent"

            MouseArea {
                id: rHover
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: root.jumpRequested(rowDelegate.modelData.path, rowDelegate.modelData.line)
            }

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 28
                anchors.rightMargin: theme.space_3
                spacing: 8

                // La casilla: desmarcada, esa coincidencia se queda como está.
                Rectangle {
                    visible: root.replaceMode
                    Layout.preferredWidth: 13
                    Layout.preferredHeight: 13
                    radius: 3
                    color: rowDelegate._marcada ? theme.accent : "transparent"
                    border.width: 1
                    border.color: rowDelegate._marcada ? theme.accent : theme.border_strong
                    Icon {
                        anchors.centerIn: parent
                        visible: rowDelegate._marcada
                        name: "check"
                        size: 10
                        tint: theme.ink_inverse
                    }
                    MouseArea {
                        anchors.fill: parent
                        anchors.margins: -5
                        cursorShape: Qt.PointingHandCursor
                        onClicked: root._alternar(rowDelegate.modelData.key)
                    }
                }
                Text {
                    visible: rowDelegate._badge !== ""
                    text: rowDelegate._badge
                    color: rowDelegate._badgeColor
                    font.pixelSize: theme.tiny
                }
                Text {
                    text: rowDelegate.modelData.line || ""
                    Layout.preferredWidth: 34
                    horizontalAlignment: Text.AlignRight
                    color: theme.ink_faint
                    font.pixelSize: theme.tiny
                    font.family: theme.mono
                }
                Text {
                    visible: !root.replaceMode
                    Layout.fillWidth: true
                    textFormat: Text.StyledText
                    text: root._resaltar(String(rowDelegate.modelData.text || "").trim(), rowDelegate.modelData.spans)
                    elide: Text.ElideRight
                    color: theme.ink_dim
                    font.pixelSize: theme.small
                    font.family: theme.mono
                }
                // Antes · lo que se va (tachado) · lo que entra · después.
                Text {
                    visible: root.replaceMode
                    Layout.fillWidth: true
                    textFormat: Text.StyledText
                    elide: Text.ElideRight
                    color: theme.ink_faint
                    font.pixelSize: theme.small
                    font.family: theme.mono
                    opacity: rowDelegate._marcada ? 1 : 0.55
                    text: !root.replaceMode ? ""
                        : root._html(rowDelegate.modelData.before)
                          + (rowDelegate._marcada
                             ? "<s><font color='" + theme.danger + "'>" + root._html(rowDelegate.modelData.match) + "</font></s>"
                               + "<font color='" + theme.positive + "'>" + root._html(rowDelegate._nuevo) + "</font>"
                             : "<font color='" + theme.ink_dim + "'>" + root._html(rowDelegate.modelData.match) + "</font>")
                          + root._html(rowDelegate.modelData.after)
                }
            }
            ToolTip.visible: rHover.containsMouse
            ToolTip.delay: 700
            ToolTip.text: (rowDelegate.modelData.path || "") + ":" + (rowDelegate.modelData.line || "")
        }
    }

    Text {
        visible: root.footer !== "" && list.count > 0
        Layout.fillWidth: true
        Layout.margins: theme.space_2
        text: root.footer
        wrapMode: Text.WordWrap
        color: theme.ink_faint
        font.pixelSize: theme.tiny
        font.family: theme.ui
    }
}
