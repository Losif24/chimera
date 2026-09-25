// DiffVista.qml — una versión del archivo frente a otra, dentro de su pestaña.
//
// Tres preguntas con la misma vista: qué cambió un commit («commit»), en qué se
// diferencia esa versión de lo que hay en el editor («ahora») y qué está sin
// confirmar («local»). Cada bloque trae su botón para devolverlo al texto del
// editor (sin guardar: Ctrl+Z lo deshace), porque mirar la historia sirve sobre
// todo para recuperar algo.
//
// El código va en un `TextEdit` de sólo lectura con el mismo resaltado y el mismo
// interlineado que el editor; números, bandas y cabeceras se dibujan encima por
// filas, y sólo las que se ven: un .cpp de 15.000 líneas entero no pesa.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import chimera 1.0

Rectangle {
    id: vista

    //: El `HistoriaArchivo` de la ventana: tiene la comparación entera y se le pide por trozos.
    property var historia: null
    //: La comparación de la pestaña, sólo lo pequeño: {modo, commit, pedido, listo, resumen,
    //: cargando, completo, deshechos, lineaFoco}. Las filas y los bloques NO viven en QML: una
    //: propiedad `var` los copiaba enteros en cada reasignación (1,5 s por acción en un commit
    //: de 9.600 filas); se piden a Python las que se ven (`historia.ventana`).
    property var comparacion: null
    //: El resumen de la última comparación: {estado, mas, menos, iguales, creado, filas…}.
    readonly property var datos: vista.comparacion ? vista.comparacion.resumen || null : null
    //: El commit que se mira (null: lo sin confirmar).
    readonly property var commit: vista.comparacion ? vista.comparacion.commit || null : null
    readonly property string modo: vista.comparacion ? vista.comparacion.modo || "commit" : "commit"
    readonly property bool cargando: vista.comparacion ? vista.comparacion.cargando === true : false
    readonly property bool completo: vista.comparacion ? vista.comparacion.completo === true : false
    //: Bloques ya deshechos en el modo «commit» (k → true): su botón pasa a «Deshecho».
    readonly property var deshechos: vista.comparacion ? vista.comparacion.deshechos || ({}) : ({})
    property string error: ""

    property string fontFamily: "Cascadia Mono"
    property int fontPx: 13
    property string language: ""
    property string conditionalColor: ""
    property string keywordColorValue: ""
    property string commentColorValue: ""
    property string stringColorValue: ""
    property string numberColorValue: ""
    property string functionColorValue: ""
    property string decoratorColorValue: ""

    signal cerrar()
    signal cambiarModo(string modo)
    signal alternarCompleto()
    signal aplicar(int k)
    signal restaurarTodo()
    signal irALinea(int linea)
    signal deshacer()

    color: theme.background
    focus: true

    //: Estrecha (árbol abierto en una ventana pequeña): fuera las cifras y el botón en corto.
    readonly property bool _estrecha: vista.width < 700
    readonly property color _verde: theme.positive
    readonly property color _rojo: theme.danger
    readonly property bool _hayDatos: vista.datos !== null && vista.datos.estado === "ok"
    //: La comparación cuyo texto YA está en las baldosas (su número de pedido; 0: ninguna) y su
    //: resumen: todo lo que se pinta encima sale de aquí, nunca de una que aún no se cargó.
    property int _cargado: 0
    property var _res: null
    readonly property int _nBloques: vista._res && vista._res.bloquesFila ? vista._res.bloquesFila.length : 0
    //: El bloque en el que está la navegación (F7 / Mayús+F7).
    property int actual: 0

    //: Lo que hace el botón de cada bloque, dicho igual en el botón y en la ayuda.
    readonly property string _accion: vista.modo === "commit" ? "Deshacer este cambio"
                                    : vista.modo === "ahora" ? "Traer esta versión" : "Revertir"
    readonly property string _ayudaAccion: vista.modo === "commit"
        ? "Quita de tu archivo lo que hizo este commit aquí (Ctrl+Z lo devuelve)"
        : vista.modo === "ahora" ? "Pone este trozo en tu archivo tal como estaba en esa versión (Ctrl+Z lo devuelve)"
        : "Deja este trozo como en el último commit (Ctrl+Z lo devuelve)"

    function irA(k) {
        if (vista._nBloques === 0) return;
        vista.actual = Math.max(0, Math.min(vista._nBloques - 1, k));
        vista._mostrarFila(vista._res.bloquesFila[vista.actual]);
    }
    function siguiente() { vista.irA(vista.actual + 1 >= vista._nBloques ? 0 : vista.actual + 1); }
    function anterior() { vista.irA(vista.actual - 1 < 0 ? vista._nBloques - 1 : vista.actual - 1); }
    //: La fila a un tercio de la altura: se ve lo de encima, que es el contexto.
    function _mostrarFila(f) {
        var y = vista._filaY(f) - cuerpo.height / 3;
        cuerpo.contentY = Math.max(0, Math.min(Math.max(0, cuerpo.contentHeight - cuerpo.height), y));
    }
    function _bloqueDeFila(f) {
        if (!vista._res) return -1;
        var filas = vista._res.bloquesFila, altos = vista._res.bloquesFilas;
        for (var i = 0; i < filas.length; i++)
            if (f >= filas[i] && f < filas[i] + altos[i]) return i;
        return -1;
    }

    // Al llegar una comparación (otro commit, o la misma tras traer un bloque): las baldosas
    // cargan su texto y el sitio se conserva si es la misma. Aquí se lee `comparacion` y no lo
    // que se calcula de ella (`datos`, `modo`…): en el manejador del mismo cambio esos enlaces
    // pueden no estar al día (la primera comparación salía VACÍA por eso).
    property string _clave: ""
    property int _focoPendiente: 0
    onComparacionChanged: {
        var c = vista.comparacion;
        if (!c || !c.listo || c.listo === vista._cargado) return;
        var r = c.resumen;
        if (!r || r.estado !== "ok") {
            vista._cargado = 0;
            vista._res = null;
            return;
        }
        var clave = r.modo + "|" + r.hash + "|" + r.completo;
        var misma = clave === vista._clave;
        var y = cuerpo.contentY;
        vista._clave = clave;
        vista._res = r;
        vista._cargado = c.listo;
        if (misma) {
            cuerpo.contentY = Math.min(y, Math.max(0, cuerpo.contentHeight - cuerpo.height));
            vista.actual = Math.min(vista.actual, Math.max(0, vista._nBloques - 1));
            return;
        }
        vista.actual = 0;
        vista._focoPendiente = c.lineaFoco || 0;
        llegarTimer.restart();
    }

    // ── el texto, en baldosas ──────────────────────────────────────────────
    // Hasta `_entero` filas va en UNA (se selecciona todo de una vez). Con más, en trozos de
    // `_porBaldosa` filas repartidos en `_huecos` que se reciclan al desplazarse: sólo se carga
    // la que asoma (~20 ms). Un `TextEdit` con 20.000 filas tardaba 2–4 s en aparecer, y un
    // tramo de 1.200 que se recargaba al llegar a su borde daba un tirón de 0,3 s.
    readonly property int _entero: 1500
    readonly property int _porBaldosa: !vista._res ? 1
                                     : vista._res.filas <= vista._entero ? Math.max(1, vista._res.filas) : 150
    readonly property int _huecos: vista._res && vista._res.filas > vista._entero ? 5 : 1
    //: La baldosa del hueco `s`: de las `_huecos` seguidas que empiezan una antes de lo que se
    //: ve, la que cae en ese hueco. Al bajar una baldosa, sólo cambia UN hueco.
    function _baldosaDe(s) {
        if (!vista._res) return -1;
        var h = vista._huecos, primera = Math.max(0, Math.floor(vista._primera / vista._porBaldosa) - 1);
        var b = primera + (((s - primera) % h) + h) % h;
        return b * vista._porBaldosa < vista._res.filas ? b : -1;
    }
    //: El relleno de arriba del texto, y lo que miden todas las filas juntas.
    readonly property int _pad: 8
    readonly property real _altoTotal: (vista._res ? vista._res.filas : 1) * vista.alto + 2 * vista._pad
    //: Del ancho que calcula Python, en píxeles enteros: atado a `implicitWidth`, Qt maquetaba
    //: el texto entero otra vez (como le pasó al editor, ver EditorPane).
    readonly property int _ancho: Math.ceil(Math.max(cuerpo.width, vista._res ? vista._res.anchoMax * cero.advanceWidth + 32 : 0))

    //: Y no `Qt.callLater`: cerrada la comparación justo después, llamaba a una vista destruida.
    Timer {
        id: llegarTimer
        interval: 0
        onTriggered: vista._llegar()
    }
    function _llegar() {
        if (!vista._cargado) return;
        if (vista._focoPendiente > 0) {
            var f = vista.historia.filaDeLinea(vista._cargado, vista._focoPendiente);
            if (f >= 0) {
                var k = vista._bloqueDeFila(f);
                if (k >= 0) vista.actual = k;
                vista._mostrarFila(f);
                return;
            }
        }
        if (vista._nBloques > 0) vista.irA(0);
        else cuerpo.contentY = 0;
    }

    Keys.onPressed: function(event) {
        var alt = event.modifiers & Qt.AltModifier, shift = event.modifiers & Qt.ShiftModifier;
        if (event.key === Qt.Key_Escape) { vista.cerrar(); event.accepted = true; }
        else if (event.key === Qt.Key_F7 && !shift || (alt && event.key === Qt.Key_Down)) { vista.siguiente(); event.accepted = true; }
        else if (event.key === Qt.Key_F7 && shift || (alt && event.key === Qt.Key_Up)) { vista.anterior(); event.accepted = true; }
        else if (event.key === Qt.Key_Z && (event.modifiers & Qt.ControlModifier)) { vista.deshacer(); event.accepted = true; }
    }

    // Tapa el editor de debajo: sin esto, un clic en un hueco le llegaba al texto oculto.
    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.AllButtons
        onPressed: vista.forceActiveFocus()
        onWheel: function(wheel) { wheel.accepted = true; }
    }

    //: Dos opciones pegadas: la elegida es un bloque blanco (lo encendido, en Chimera).
    component Opcion: Rectangle {
        id: opcion
        property string texto: ""
        property bool elegida: false
        property string ayuda: ""
        signal elegir()
        implicitWidth: opcionTexto.implicitWidth + 16
        implicitHeight: 22
        radius: theme.radius_small
        color: elegida ? theme.accent : opcionMouse.containsMouse ? theme.raised : "transparent"
        Text {
            id: opcionTexto
            anchors.centerIn: parent
            text: opcion.texto
            color: opcion.elegida ? theme.ink_inverse : opcionMouse.containsMouse ? theme.ink : theme.ink_dim
            font.pixelSize: theme.small
            font.family: theme.ui
            font.weight: opcion.elegida ? Font.DemiBold : Font.Normal
        }
        MouseArea {
            id: opcionMouse
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: opcion.elegir()
        }
        ToolTip.visible: opcionMouse.containsMouse && opcion.ayuda !== ""
        ToolTip.delay: 600
        ToolTip.text: opcion.ayuda
    }
    component Mini: IconButton {
        implicitHeight: 24
        height: 24
        iconSize: 11
        quiet: true
        leftPadding: text ? 9 : 6
        rightPadding: text ? 9 : 6
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // ── la cabecera: qué se compara, cómo, y lo que se puede hacer ────────
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 34
            color: theme.surface
            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: theme.space_3
                anchors.rightMargin: 6
                spacing: 8

                Rectangle {
                    Layout.preferredWidth: 8
                    Layout.preferredHeight: 8
                    radius: 4
                    color: vista.modo === "local" ? "transparent" : theme.ink_dim
                    border.width: vista.modo === "local" ? 1.5 : 0
                    border.color: theme.ink_dim
                }
                Text {
                    visible: vista.commit !== null
                    text: vista.commit ? vista.commit.corto : ""
                    color: theme.ink_faint
                    font.pixelSize: theme.small
                    font.family: theme.mono
                }
                Text {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 40
                    elide: Text.ElideRight
                    color: theme.ink
                    font.pixelSize: theme.body
                    font.family: theme.ui
                    text: vista.commit ? vista.commit.asunto : "Cambios sin confirmar"
                    MouseArea {
                        id: asuntoMouse
                        anchors.fill: parent
                        hoverEnabled: true
                    }
                    ToolTip.visible: asuntoMouse.containsMouse && vista.commit !== null
                    ToolTip.delay: 500
                    ToolTip.text: vista.commit
                        ? vista.commit.corto + "  ·  " + vista.commit.autor + "  ·  " + vista.commit.fechaLarga
                          + "\n\n" + vista.commit.asunto + (vista.commit.cuerpo ? "\n\n" + vista.commit.cuerpo : "")
                        : ""
                }
                Text {
                    visible: vista.commit !== null && vista.width > 760
                    text: vista.commit ? (vista.commit.tuyo ? "Tú" : vista.commit.autor) + " · " + vista.commit.cuando : ""
                    color: theme.ink_faint
                    font.pixelSize: theme.small
                    font.family: theme.ui
                }

                Row {
                    visible: vista.modo !== "local"
                    spacing: 2
                    Opcion {
                        texto: "Qué cambió"
                        elegida: vista.modo === "commit"
                        ayuda: "Lo que hizo este commit en el archivo"
                        onElegir: vista.cambiarModo("commit")
                    }
                    Opcion {
                        texto: "Frente a lo mío"
                        elegida: vista.modo === "ahora"
                        ayuda: "Esta versión comparada con lo que tienes ahora en el editor"
                        onElegir: vista.cambiarModo("ahora")
                    }
                }

                Row {
                    visible: vista._hayDatos && !vista.datos.iguales && !vista._estrecha
                    spacing: 5
                    Text {
                        text: "+" + (vista.datos ? vista.datos.mas : 0)
                        color: vista._verde
                        font.pixelSize: theme.small
                        font.family: theme.mono
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    Text {
                        text: "−" + (vista.datos ? vista.datos.menos : 0)
                        color: vista._rojo
                        font.pixelSize: theme.small
                        font.family: theme.mono
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }

                Row {
                    visible: vista._nBloques > 0
                    spacing: 0
                    Mini {
                        iconName: "back"
                        tip: "Bloque anterior  (Mayús+F7)"
                        onClicked: { vista.anterior(); vista.forceActiveFocus(); }
                        rotation: 90
                    }
                    Text {
                        visible: vista.width >= 560
                        text: (vista.actual + 1) + "/" + vista._nBloques
                        color: theme.ink_dim
                        font.pixelSize: theme.small
                        font.family: theme.mono
                        anchors.verticalCenter: parent.verticalCenter
                        leftPadding: 2
                        rightPadding: 2
                    }
                    Mini {
                        iconName: "forward"
                        tip: "Bloque siguiente  (F7)"
                        onClicked: { vista.siguiente(); vista.forceActiveFocus(); }
                        rotation: 90
                    }
                }

                Mini {
                    iconName: vista.completo ? "compress" : "expand"
                    active: vista.completo
                    tip: vista.completo ? "Sólo los cambios y 3 líneas alrededor" : "El archivo entero, con los cambios dentro"
                    onClicked: vista.alternarCompleto()
                }
                IconButton {
                    visible: vista.modo !== "commit" && vista._hayDatos && !vista.datos.iguales
                    implicitHeight: 24
                    height: 24
                    leftPadding: 10
                    rightPadding: 10
                    accent: vista.modo === "ahora"
                    text: vista.modo === "ahora" ? (vista._estrecha ? "Restaurar" : "Restaurar esta versión")
                                                 : (vista._estrecha ? "Revertir" : "Revertir todo")
                    tip: vista.modo === "ahora"
                         ? "Deja tu archivo exactamente como en esta versión. No se guarda: Ctrl+Z lo deshace"
                         : "Deja el archivo como en el último commit. No se guarda: Ctrl+Z lo deshace"
                    onClicked: vista.restaurarTodo()
                }
                Mini {
                    iconName: "close"
                    tip: "Volver al editor  (Esc)"
                    onClicked: vista.cerrar()
                }
            }
        }

        // ── lo que conviene saber antes de leer ─────────────────────────────
        Rectangle {
            readonly property string nota: {
                if (!vista._hayDatos) return "";
                var c = vista.commit;
                if (vista.modo === "commit" && vista.datos.creado) return "Este commit creó el archivo.";
                if (vista.modo === "commit" && vista.datos.borrado) return "Este commit borró el archivo.";
                if (c && c.renombrado && vista.modo === "commit")
                    return "Renombrado: antes era " + c.rutaAntes;
                if (vista.modo === "ahora" && !vista.datos.iguales)
                    return "Izquierda: " + (c ? c.corto : "") + " · derecha: lo que tienes en el editor (sin guardar incluido).";
                return "";
            }
            visible: nota !== ""
            Layout.fillWidth: true
            Layout.preferredHeight: visible ? 22 : 0
            color: theme.surface
            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }
            Text {
                anchors.left: parent.left
                anchors.leftMargin: theme.space_3
                anchors.right: parent.right
                anchors.rightMargin: theme.space_3
                anchors.verticalCenter: parent.verticalCenter
                elide: Text.ElideMiddle
                text: parent.nota
                color: theme.ink_faint
                font.pixelSize: theme.small
                font.family: theme.ui
            }
        }

        // ── el cuerpo: números | código ─────────────────────────────────────
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            FontMetrics {
                id: metricas
                font.family: vista.fontFamily
                font.pixelSize: vista.fontPx
            }
            TextMetrics {
                id: cero
                font.family: vista.fontFamily
                font.pixelSize: vista.fontPx
                text: "0"
            }
            // La regla: dos líneas con la misma letra y el mismo interlineado que las baldosas,
            // para medir lo que baja una fila sin depender del texto que haya cargado.
            TextEdit {
                id: regla
                opacity: 0
                enabled: false
                width: 20
                padding: 0
                textFormat: TextEdit.PlainText
                font.pixelSize: vista.fontPx
                font.family: vista.fontFamily
                CodeHighlighter {
                    id: reglaResaltado
                    textDocument: regla.textDocument
                    lineSpacing: 122
                }
                Component.onCompleted: reglaResaltado.loadText("0\n0")
            }

            RowLayout {
                anchors.fill: parent
                spacing: 0
                visible: vista._hayDatos && !vista.datos.iguales && !vista.datos.soloSalto

                Flickable {
                    id: margen
                    readonly property int _digitos: vista._res
                        ? String(Math.max(1, vista._res.lineasA, vista._res.lineasB)).length : 1
                    readonly property real _col: _digitos * cero.advanceWidth + 10
                    Layout.preferredWidth: _col * 2 + 18
                    Layout.fillHeight: true
                    interactive: false
                    clip: true
                    contentY: cuerpo.contentY
                    contentHeight: vista._altoTotal

                    Repeater {
                        model: vista._cuantas
                        delegate: Item {
                            required property int index
                            //: De la ventana pedida a Python (y su fila, de ella: así casan siempre).
                            readonly property var w: vista._ventana
                            readonly property int fila: w ? w.desde + index : vista._primera + index
                            readonly property string tipo: w && index < w.t.length ? w.t.charAt(index) : ""
                            visible: tipo !== ""
                            y: vista._filaY(fila)
                            width: margen.width
                            height: vista.alto
                            Rectangle {
                                anchors.fill: parent
                                visible: parent.tipo === "+" || parent.tipo === "-"
                                color: parent.tipo === "+" ? Qt.rgba(vista._verde.r, vista._verde.g, vista._verde.b, 0.16)
                                                           : Qt.rgba(vista._rojo.r, vista._rojo.g, vista._rojo.b, 0.16)
                            }
                            Rectangle {
                                anchors.fill: parent
                                visible: parent.tipo === "@"
                                color: theme.surface
                            }
                            Text {
                                x: 0
                                width: margen._col - 4
                                horizontalAlignment: Text.AlignRight
                                anchors.verticalCenter: parent.verticalCenter
                                text: parent.tipo !== "" && parent.w.a[index] > 0 ? parent.w.a[index] : ""
                                color: parent.tipo === "-" ? vista._rojo : theme.ink_faint
                                opacity: parent.tipo === "-" ? 0.9 : 0.8
                                font.pixelSize: Math.max(9, vista.fontPx - 2)
                                font.family: vista.fontFamily
                            }
                            Text {
                                x: margen._col
                                width: margen._col - 4
                                horizontalAlignment: Text.AlignRight
                                anchors.verticalCenter: parent.verticalCenter
                                text: parent.tipo !== "" && parent.w.b[index] > 0 ? parent.w.b[index] : ""
                                color: parent.tipo === "+" ? vista._verde : theme.ink_faint
                                opacity: parent.tipo === "+" ? 0.9 : 0.8
                                font.pixelSize: Math.max(9, vista.fontPx - 2)
                                font.family: vista.fontFamily
                            }
                            Text {
                                x: margen._col * 2 + 4
                                anchors.verticalCenter: parent.verticalCenter
                                text: parent.tipo === "+" ? "+" : parent.tipo === "-" ? "−" : ""
                                color: parent.tipo === "+" ? vista._verde : vista._rojo
                                font.pixelSize: vista.fontPx
                                font.family: vista.fontFamily
                            }
                        }
                    }
                }

                Rectangle { Layout.preferredWidth: 1; Layout.fillHeight: true; color: theme.border }

                Flickable {
                    id: cuerpo
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    contentWidth: Math.max(width, vista._ancho)
                    contentHeight: vista._altoTotal
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ThinScrollBar {}
                    ScrollBar.horizontal: ThinScrollBar {}

                    // Las bandas de lo quitado y lo puesto, detrás del texto.
                    Repeater {
                        model: vista._ventana ? vista._ventana.tramos : []
                        delegate: Rectangle {
                            required property var modelData
                            x: cuerpo.contentX
                            y: vista._filaY(modelData.fila)
                            width: cuerpo.width
                            height: modelData.filas * vista.alto
                            color: modelData.t === "+" ? Qt.rgba(vista._verde.r, vista._verde.g, vista._verde.b, 0.11)
                                                       : Qt.rgba(vista._rojo.r, vista._rojo.g, vista._rojo.b, 0.11)
                        }
                    }
                    // El bloque en el que está la navegación: una raya a la izquierda.
                    Rectangle {
                        visible: vista._nBloques > 0
                        readonly property int k: Math.min(vista.actual, vista._nBloques - 1)
                        x: cuerpo.contentX
                        y: vista._nBloques > 0 ? vista._filaY(vista._res.bloquesFila[k]) : 0
                        width: 2
                        height: vista._nBloques > 0 ? vista._res.bloquesFilas[k] * vista.alto : 0
                        color: theme.accent
                    }

                    Repeater {
                        model: vista._cargado ? vista._huecos : 0
                        delegate: Item {
                            id: baldosa
                            required property int index
                            readonly property int b: vista._baldosaDe(index)
                            readonly property int desde: Math.max(0, b) * vista._porBaldosa
                            readonly property int cuantas: b < 0 || !vista._res ? 0
                                                           : Math.min(vista._porBaldosa, vista._res.filas - desde)
                            //: Qué texto le toca: si cambia (otra baldosa u otra comparación), se carga.
                            //: Sin `Timer`: el alto de fila sale de la regla, no de este texto, así que
                            //: cargar aquí no mueve `_primera` (antes, «Binding loop detected»).
                            readonly property string clave: vista._cargado + ":" + b + ":" + vista._porBaldosa
                            //: Lo que está cargado de verdad: posición y palabras siguen a esto, no a
                            //: `desde`, para no pintar un instante el texto viejo en el sitio nuevo.
                            property int _desde: 0
                            property int _cuantas: 0
                            property int _inicio: 0
                            property string _cargada: ""
                            onClaveChanged: baldosa.cargar()
                            Component.onCompleted: baldosa.cargar()
                            function cargar() {
                                if (baldosa.clave === baldosa._cargada || !vista.historia) return;
                                baldosa._cargada = baldosa.clave;
                                var n = baldosa.cuantas;
                                // De una vez y con el interlineado ya puesto (la mitad que `text` +
                                // `applyLineSpacing`); el editor no carga así porque luego repintaba el
                                // documento en cada tecla (ver `loadText`), y esto es de sólo lectura.
                                resaltado.loadText(n > 0 ? vista.historia.textoDeFilas(vista._cargado, baldosa.desde,
                                                                                        baldosa.desde + n) : "");
                                baldosa._inicio = n > 0 ? vista.historia.inicioDeFila(vista._cargado, baldosa.desde) : 0;
                                baldosa._desde = baldosa.desde;
                                baldosa._cuantas = n;
                            }
                            visible: baldosa._cuantas > 0
                            y: vista._pad + baldosa._desde * vista.alto
                            width: vista._ancho
                            height: baldosa._cuantas * vista.alto

                            // Dentro de la línea, la palabra que cambió (detrás del texto).
                            Repeater {
                                model: vista._ventana ? vista._ventana.palabras.filter(function(p) {
                                    return p.fila >= baldosa._desde && p.fila < baldosa._desde + baldosa._cuantas;
                                }) : []
                                delegate: Rectangle {
                                    required property var modelData
                                    readonly property int pos: Math.max(0, Math.min(modelData.pos - baldosa._inicio,
                                                                                    textoBaldosa.length))
                                    readonly property rect r0: textoBaldosa.positionToRectangle(pos)
                                    readonly property rect r1: textoBaldosa.positionToRectangle(
                                        Math.min(pos + modelData.largo, textoBaldosa.length))
                                    x: textoBaldosa.x + r0.x
                                    y: (modelData.fila - baldosa._desde) * vista.alto - vista._lead + 1
                                    width: Math.max(2, r1.x - r0.x)
                                    height: vista.alto - 2
                                    radius: 2
                                    color: modelData.t === "+" ? Qt.rgba(vista._verde.r, vista._verde.g, vista._verde.b, 0.34)
                                                               : Qt.rgba(vista._rojo.r, vista._rojo.g, vista._rojo.b, 0.34)
                                }
                            }
                            TextEdit {
                                id: textoBaldosa
                                width: vista._ancho
                                leftPadding: 8
                                rightPadding: 8
                                topPadding: 0
                                bottomPadding: 0
                                readOnly: true
                                selectByMouse: true
                                textFormat: TextEdit.PlainText
                                wrapMode: TextEdit.NoWrap
                                color: theme.ink
                                selectionColor: theme.selection ? theme.selection : theme.accent_soft
                                selectedTextColor: theme.ink
                                font.pixelSize: vista.fontPx
                                font.family: vista.fontFamily
                                cursorVisible: false
                                CodeHighlighter {
                                    id: resaltado
                                    textDocument: textoBaldosa.textDocument
                                    language: vista.language
                                    conditionalColor: vista.conditionalColor
                                    keywordColor: vista.keywordColorValue
                                    commentColor: vista.commentColorValue
                                    stringColor: vista.stringColorValue
                                    numberColor: vista.numberColorValue
                                    functionColor: vista.functionColorValue
                                    decoratorColor: vista.decoratorColorValue
                                    indentRainbow: false
                                    lineSpacing: 122
                                }
                            }
                        }
                    }

                    // La cabecera de cada trozo: dónde está y en qué función (tapa su línea vacía).
                    Repeater {
                        model: vista._ventana ? vista._ventana.cabeceras : []
                        delegate: Rectangle {
                            required property var modelData
                            x: cuerpo.contentX
                            y: vista._filaY(modelData.fila)
                            width: cuerpo.width
                            height: vista.alto
                            color: theme.surface
                            Rectangle { width: parent.width; height: 1; color: theme.border }
                            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }
                            Text {
                                x: 10
                                anchors.verticalCenter: parent.verticalCenter
                                width: parent.width - 20
                                elide: Text.ElideRight
                                text: "⋯  línea " + modelData.linea + (modelData.titulo ? "   " + modelData.titulo : "")
                                color: theme.ink_faint
                                font.pixelSize: Math.max(10, vista.fontPx - 1)
                                font.family: vista.fontFamily
                            }
                        }
                    }

                    // El botón de cada bloque, a la derecha de su primera fila: al pasar por
                    // el bloque o si es el de la navegación.
                    Repeater {
                        model: vista._ventana ? vista._ventana.bloques : []
                        delegate: Rectangle {
                            id: chip
                            required property var modelData
                            readonly property bool hecho: vista.modo === "commit" && vista.deshechos[modelData.k] === true
                            readonly property bool aLaVista: chipMouse.containsMouse || vista._bloqueRaton === modelData.k
                                                             || vista.actual === modelData.k || hecho
                            visible: aLaVista
                            x: cuerpo.contentX + cuerpo.width - width - 14
                            y: vista._filaY(modelData.fila) + (vista.alto - height) / 2
                            z: 5
                            width: chipFila.implicitWidth + 16
                            height: Math.min(22, vista.alto + 2)
                            radius: theme.radius_small
                            color: hecho ? theme.surface : chipMouse.containsMouse ? theme.accent : theme.overlay
                            border.width: 1
                            border.color: hecho ? theme.border : chipMouse.containsMouse ? theme.accent : theme.border_strong
                            Row {
                                id: chipFila
                                anchors.centerIn: parent
                                spacing: 5
                                Icon {
                                    name: chip.hecho ? "check" : "back"
                                    size: 10
                                    tint: chipMouse.containsMouse && !chip.hecho ? theme.ink_inverse : theme.ink_dim
                                    anchors.verticalCenter: parent.verticalCenter
                                }
                                Text {
                                    text: chip.hecho ? "Deshecho" : vista._accion
                                    color: chipMouse.containsMouse && !chip.hecho ? theme.ink_inverse : theme.ink
                                    font.pixelSize: theme.small
                                    font.family: theme.ui
                                    anchors.verticalCenter: parent.verticalCenter
                                }
                            }
                            MouseArea {
                                id: chipMouse
                                anchors.fill: parent
                                anchors.margins: -2
                                hoverEnabled: true
                                enabled: !chip.hecho
                                cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    vista.actual = chip.modelData.k;
                                    vista.aplicar(chip.modelData.k);
                                    vista.forceActiveFocus();
                                }
                            }
                            ToolTip.visible: chipMouse.containsMouse
                            ToolTip.delay: 500
                            ToolTip.text: vista._ayudaAccion
                        }
                    }

                    // Mirar sin robar el clic: qué bloque está bajo el ratón, y doble clic para ir
                    // a esa línea del editor (sólo cuando la derecha ES el editor).
                    Item {
                        width: vista._ancho
                        height: vista._altoTotal
                        HoverHandler {
                            id: raton
                            onPointChanged: vista._bloqueRaton = hovered
                                ? vista._bloqueDeFila(vista._filaEn(point.position.y)) : -1
                            onHoveredChanged: if (!hovered) vista._bloqueRaton = -1
                        }
                        TapHandler {
                            acceptedButtons: Qt.LeftButton
                            onDoubleTapped: function(eventPoint) {
                                if (vista.modo === "commit" || !vista._cargado) return;
                                var n = vista.historia.lineaDeFila(vista._cargado, vista._filaEn(eventPoint.position.y));
                                if (n > 0) vista.irALinea(n);
                            }
                        }
                    }
                }
            }

            // ── sin nada que enseñar ───────────────────────────────────────
            Column {
                anchors.centerIn: parent
                spacing: 6
                visible: !vista._hayDatos || vista.datos.iguales || vista.datos.soloSalto === true
                width: Math.min(parent.width - 40, 420)
                Text {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    color: vista.error ? vista._rojo : theme.ink_dim
                    font.pixelSize: theme.body
                    font.family: theme.ui
                    text: vista.error ? vista.error
                        : vista.cargando && !vista._hayDatos ? "Comparando…"
                        : vista._hayDatos && vista.datos.soloSalto ? "Sólo cambia el salto de línea del final."
                        : vista._hayDatos && vista.datos.iguales
                          ? (vista.modo === "ahora" ? "Tu archivo es igual a esta versión."
                             : vista.modo === "local" ? "No hay nada sin confirmar."
                             : "Este commit no cambió el texto del archivo.")
                        : vista.datos && vista.datos.estado === "error" ? (vista.datos.mensaje || "No se pudo comparar.")
                        : ""
                }
                Text {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    visible: vista._hayDatos && vista.datos.iguales && vista.modo === "commit"
                    text: "Pudo ser sólo un renombrado o un cambio de permisos."
                    color: theme.ink_faint
                    font.pixelSize: theme.small
                    font.family: theme.ui
                }
            }

            // Una raya fina arriba mientras se recalcula con la vista anterior aún delante.
            Rectangle {
                visible: vista.cargando && vista._hayDatos
                width: parent.width
                height: 2
                color: theme.accent
                opacity: 0.6
                SequentialAnimation on opacity {
                    running: vista.cargando && vista._hayDatos
                    loops: Animation.Infinite
                    NumberAnimation { from: 0.15; to: 0.7; duration: 450 }
                    NumberAnimation { from: 0.7; to: 0.15; duration: 450 }
                }
            }
        }
    }

    // ── geometría de filas (la misma cuenta que `EditorPane`) ──────────────
    //: Lo que baja una fila: medido de la regla, que lleva el mismo interlineado que el texto.
    readonly property real alto: regla.lineCount > 1
        ? Math.max(1, regla.implicitHeight / regla.lineCount) : Math.max(1, metricas.height)
    readonly property real _glifo: regla.cursorRectangle.height > 0 ? regla.cursorRectangle.height : metricas.height
    readonly property real _lead: Math.max(0, (vista.alto - vista._glifo) / 2)
    function _filaY(f) { return vista._pad + f * vista.alto - vista._lead; }
    function _filaEn(y) { return Math.floor((y + vista._lead - vista._pad) / vista.alto); }

    //: Sólo lo que se ve (con margen): con miles de filas, dibujarlas todas no cabe.
    readonly property int _primera: Math.max(0, Math.floor(cuerpo.contentY / vista.alto) - 2)
    readonly property int _cuantas: Math.max(1, Math.min(500, Math.ceil(cuerpo.height / vista.alto) + 5))
    property int _bloqueRaton: -1
    //: Las filas que se ven (con margen) y lo que va encima de ellas, pedidas a Python: con
    //: miles de filas, tenerlas todas en QML costaba más que dibujarlas.
    readonly property var _ventana: vista._cargado && vista.historia
        ? vista.historia.ventana(vista._cargado, vista._primera, vista._primera + vista._cuantas) : null
}
