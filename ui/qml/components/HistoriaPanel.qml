// HistoriaPanel.qml — la historia del archivo que se edita, en la columna derecha.
//
// De arriba abajo, lo que se pregunta al abrir la historia de algo: de qué
// (el archivo o sólo la función del cursor), cuánto y quién (el resumen), cuándo
// (el pulso: cada commit es una barra en el tiempo, verde lo que entró y rojo lo
// que salió) y qué (la lista). Un clic en un commit abre sus diferencias en la
// propia pestaña; el botón derecho, restaurar o copiar.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Item {
    id: panel

    //: El `HistoriaArchivo` de la ventana.
    property var historia: null
    //: La pestaña activa (EditorPane): su comparación abierta y sus marcas de git.
    property var pane: null
    //: La ruta en disco del archivo activo.
    property string ruta: ""
    //: La función donde está el cursor ({nombre, linea}) o null.
    property var funcion: null

    signal abrir(var commit, string modo)
    signal restaurar(var commit)

    readonly property var _commits: panel.historia ? panel.historia.commits : []
    readonly property var _resumen: panel.historia ? panel.historia.resumen : ({})
    readonly property string _estado: panel.historia ? panel.historia.estado : ""
    readonly property bool _tramo: panel.historia !== null && panel.historia.alcance.tipo === "tramo"
    //: Lo que se ve abierto en la pestaña: el hash, "local" o "".
    readonly property string _abierto: {
        var c = panel.pane ? panel.pane.comparacion : null;
        if (!c) return "";
        return c.modo === "local" ? "local" : (c.commit ? c.commit.hash : "");
    }
    readonly property color _verde: theme.positive
    readonly property color _rojo: theme.danger
    readonly property color _acento: theme.accent
    //: Lo sin confirmar de la pestaña, de sus marcas de git: {mas, menos}.
    readonly property var _local: {
        var marcas = panel.pane ? panel.pane.gitMarks : [];
        var mas = 0, menos = 0;
        for (var i = 0; i < marcas.length; i++) {
            if (marcas[i].kind !== "deleted") mas += marcas[i].count;
            if (marcas[i].kind !== "added") menos += marcas[i].oldCount;
        }
        return {mas: mas, menos: menos, hay: marcas.length > 0};
    }

    function verArchivo() {
        if (panel.historia && panel.ruta) panel.historia.cargar(panel.ruta, false);
    }
    //: Hasta dónde llega la función se mide al pedirla (por su sangría), no a cada paso del cursor.
    function verFuncion() {
        if (!panel.historia || !panel.ruta || !panel.funcion || !panel.pane) return;
        var r = panel.pane.rangoDe(panel.funcion.linea);
        var desde = r.length ? r[0] : panel.funcion.linea;
        var hasta = r.length ? r[1] : panel.funcion.linea;
        panel.historia.cargarTramo(panel.ruta, desde, hasta, panel.funcion.nombre, panel.pane.text);
    }
    //: Abrir un commit desde fuera (la autoría de una línea): se enseña en la lista.
    function mostrar(hash) {
        for (var i = 0; i < panel._commits.length; i++) {
            if (panel._commits[i].hash === hash) { lista.positionViewAtIndex(i, ListView.Contain); return; }
        }
    }
    // La lista llega después que la comparación (se abrió desde la autoría): se busca al llegar.
    on_CommitsChanged: if (panel._abierto && panel._abierto !== "local") Qt.callLater(panel.mostrar, panel._abierto)
    function _nombreDe(c) { return c.tuyo ? "Tú" : c.autor; }

    // ── de qué: el archivo o la función del cursor ─────────────────────────
    component Opcion: Rectangle {
        id: opcion
        property string texto: ""
        property bool elegida: false
        property string ayuda: ""
        signal elegir()
        implicitWidth: Math.min(opcionTexto.implicitWidth + 16, 200)
        implicitHeight: 22
        radius: theme.radius_small
        color: elegida ? theme.accent : opcionMouse.containsMouse ? theme.raised : "transparent"
        border.width: elegida ? 0 : 1
        border.color: theme.border
        Text {
            id: opcionTexto
            anchors.centerIn: parent
            width: Math.min(implicitWidth, opcion.width - 12)
            elide: Text.ElideRight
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

    ColumnLayout {
        anchors.fill: parent
        anchors.topMargin: 8
        spacing: 0
        visible: panel.ruta !== ""

        Row {
            Layout.leftMargin: 10
            Layout.rightMargin: 10
            Layout.fillWidth: true
            spacing: 4
            Opcion {
                texto: "Archivo"
                elegida: !panel._tramo
                ayuda: "Todos los commits que tocaron el archivo (siguiendo sus renombrados)"
                onElegir: panel.verArchivo()
            }
            Opcion {
                readonly property string nombre: panel._tramo ? panel.historia.alcance.nombre
                                                 : panel.funcion ? panel.funcion.nombre : ""
                visible: nombre !== ""
                texto: "ƒ  " + nombre
                elegida: panel._tramo
                ayuda: panel._tramo
                       ? "Sólo los commits que tocaron «" + nombre + "» (líneas " + panel.historia.alcance.desde
                         + "–" + panel.historia.alcance.hasta + ")"
                       : "Sólo los commits que tocaron la función donde está el cursor"
                onElegir: panel.verFuncion()
            }
        }

        // ── cuánto y quién ────────────────────────────────────────────────
        ColumnLayout {
            visible: panel._estado === "ok"
            Layout.fillWidth: true
            Layout.leftMargin: 12
            Layout.rightMargin: 12
            Layout.topMargin: 10
            spacing: 3

            RowLayout {
                Layout.fillWidth: true
                spacing: 6
                Text {
                    Layout.fillWidth: true
                    elide: Text.ElideRight
                    text: {
                        var r = panel._resumen;
                        if (!r.total) return "";
                        var autores = r.autores ? r.autores.length : 0;
                        return r.total + (r.truncado ? "+" : "") + (r.total === 1 ? " cambio" : " cambios")
                               + "  ·  " + autores + (autores === 1 ? " autor" : " autores");
                    }
                    color: theme.ink
                    font.pixelSize: theme.body
                    font.family: theme.ui
                    font.weight: Font.DemiBold
                }
                // ▲ / ▼: la misma cuenta que «LOS QUE MÁS CUESTA TOCAR» de ANÁLISIS.
                Text {
                    visible: (panel._resumen.tendencia || 0) !== 0
                    text: panel._resumen.tendencia > 0 ? "▲ se calienta" : "▼ quieto"
                    color: theme.ink_dim
                    font.pixelSize: theme.small
                    font.family: theme.ui
                    MouseArea { id: tendenciaMouse; anchors.fill: parent; hoverEnabled: true }
                    ToolTip.visible: tendenciaMouse.containsMouse
                    ToolTip.delay: 400
                    ToolTip.text: panel._resumen.tendencia > 0
                        ? panel._resumen.recientes + " cambios en los últimos " + panel._resumen.dias
                          + " días: más de lo que le toca para el ritmo del proyecto"
                        : "Ningún cambio en los últimos " + panel._resumen.dias + " días, aunque el proyecto sí se mueve"
                }
            }
            Text {
                Layout.fillWidth: true
                elide: Text.ElideRight
                text: {
                    var r = panel._resumen;
                    if (!r.primero) return "";
                    var desde = (r.primero.creacion ? "creado " : "desde ") + r.primero.cuando
                                + (r.primero.creacion ? " por " + (r.primero.tuyo ? "ti" : r.primero.autor) : "");
                    return desde + "  ·  último " + r.ultimo.cuando;
                }
                color: theme.ink_dim
                font.pixelSize: theme.small
                font.family: theme.ui
            }
            // Con más de un autor: cuánto ha escrito cada uno, de un vistazo.
            Flow {
                visible: panel._resumen.autores !== undefined && panel._resumen.autores.length > 1
                Layout.fillWidth: true
                Layout.topMargin: 3
                spacing: 8
                Repeater {
                    model: panel._resumen.autores ? panel._resumen.autores.slice(0, 5) : []
                    delegate: Row {
                        required property var modelData
                        spacing: 4
                        Rectangle {
                            width: 16; height: 16; radius: 8
                            color: modelData.tuyo ? theme.accent : theme.raised
                            border.width: 1
                            border.color: theme.border_strong
                            anchors.verticalCenter: parent.verticalCenter
                            Text {
                                anchors.centerIn: parent
                                text: modelData.nombre ? modelData.nombre.charAt(0).toUpperCase() : "?"
                                color: modelData.tuyo ? theme.ink_inverse : theme.ink_dim
                                font.pixelSize: 9
                                font.family: theme.ui
                                font.weight: Font.DemiBold
                            }
                        }
                        Text {
                            text: (modelData.tuyo ? "Tú" : modelData.nombre) + "  " + modelData.commits
                            color: theme.ink_dim
                            font.pixelSize: theme.small
                            font.family: theme.ui
                            anchors.verticalCenter: parent.verticalCenter
                        }
                    }
                }
            }
        }

        // ── cuándo: el pulso ──────────────────────────────────────────────
        Item {
            id: pulso
            visible: panel._estado === "ok" && panel._commits.length > 0
            Layout.fillWidth: true
            Layout.leftMargin: 12
            Layout.rightMargin: 12
            Layout.topMargin: 10
            Layout.preferredHeight: 70
            property int encima: -1                   // el commit bajo el ratón (índice)
            readonly property real _t0: panel._commits.length ? panel._commits[panel._commits.length - 1].fecha : 0
            readonly property real _t1: panel._commits.length ? Math.max(panel._commits[0].fecha, Date.now() / 1000) : 1
            function xDe(fecha) {
                var ancho = lienzo.width - 4;
                if (pulso._t1 <= pulso._t0) return lienzo.width / 2;
                return 2 + (fecha - pulso._t0) / (pulso._t1 - pulso._t0) * ancho;
            }
            function masCercano(x) {
                var mejor = -1, distancia = 1e9;
                for (var i = 0; i < panel._commits.length; i++) {
                    var d = Math.abs(pulso.xDe(panel._commits[i].fecha) - x);
                    if (d < distancia) { distancia = d; mejor = i; }
                }
                return distancia <= 8 ? mejor : -1;
            }

            Text {
                id: pulsoEtiqueta
                anchors.top: parent.top
                width: parent.width
                elide: Text.ElideRight
                readonly property var c: pulso.encima >= 0 ? panel._commits[pulso.encima] : null
                text: c ? c.corto + "  ·  " + c.cuando + "  ·  +" + c.mas + " −" + c.menos
                        : "Una barra por commit: verde entró, rojo salió"
                color: c ? theme.ink_dim : theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: c ? theme.mono : theme.ui
            }
            Canvas {
                id: lienzo
                anchors.top: pulsoEtiqueta.bottom
                anchors.topMargin: 4
                width: parent.width
                height: 42
                property var _dibujo: [panel._commits, panel._abierto, pulso.encima, width]
                on_DibujoChanged: requestPaint()
                onPaint: {
                    var ctx = getContext("2d");
                    ctx.reset();
                    var lista = panel._commits, medio = Math.round(height / 2) + 0.5;
                    var maxMas = 1, maxMenos = 1;
                    for (var i = 0; i < lista.length; i++) {
                        maxMas = Math.max(maxMas, lista[i].mas);
                        maxMenos = Math.max(maxMenos, lista[i].menos);
                    }
                    var tope = Math.max(maxMas, maxMenos), alto = medio - 2;
                    ctx.strokeStyle = theme.border;
                    ctx.lineWidth = 1;
                    ctx.beginPath(); ctx.moveTo(0, medio); ctx.lineTo(width, medio); ctx.stroke();
                    // Raíz cuadrada: con un commit de 12.000 líneas, los de 3 seguirían viéndose.
                    for (var k = lista.length - 1; k >= 0; k--) {
                        var c = lista[k], x = Math.round(pulso.xDe(c.fecha)) + 0.5;
                        var elegido = c.hash === panel._abierto, encima = k === pulso.encima;
                        var arriba = c.mas > 0 ? Math.max(2, Math.sqrt(c.mas / tope) * alto) : 0;
                        var abajo = c.menos > 0 ? Math.max(2, Math.sqrt(c.menos / tope) * alto) : 0;
                        if (elegido || encima) {
                            ctx.fillStyle = Qt.rgba(panel._acento.r, panel._acento.g, panel._acento.b, elegido ? 0.12 : 0.06);
                            ctx.fillRect(x - 3.5, 0, 7, height);
                        }
                        ctx.globalAlpha = elegido || encima ? 1 : 0.75;
                        ctx.fillStyle = panel._verde;
                        if (arriba) ctx.fillRect(x - 1, medio - arriba, 2, arriba);
                        ctx.fillStyle = panel._rojo;
                        if (abajo) ctx.fillRect(x - 1, medio + 1, 2, abajo);
                        if (!arriba && !abajo) {           // una fusión o un renombrado: un punto
                            ctx.fillStyle = theme.ink_faint;
                            ctx.fillRect(x - 1, medio - 1, 2, 2);
                        }
                        ctx.globalAlpha = 1;
                    }
                }
                MouseArea {
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: pulso.encima >= 0 ? Qt.PointingHandCursor : Qt.ArrowCursor
                    onPositionChanged: function(m) { pulso.encima = pulso.masCercano(m.x); }
                    onExited: pulso.encima = -1
                    onClicked: function(m) {
                        var k = pulso.masCercano(m.x);
                        if (k < 0) return;
                        lista.positionViewAtIndex(k, ListView.Contain);
                        panel.abrir(panel._commits[k], "commit");
                    }
                }
            }
            Text {
                anchors.left: parent.left
                anchors.bottom: parent.bottom
                text: panel._commits.length ? panel._commits[panel._commits.length - 1].cuando : ""
                color: theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.ui
            }
            Text {
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                text: "hoy"
                color: theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.ui
            }
        }

        Rectangle {
            visible: pulso.visible
            Layout.fillWidth: true
            Layout.topMargin: 8
            Layout.preferredHeight: 1
            color: theme.border
        }

        // ── lo sin confirmar: fuera de la lista (cambia a cada tecla; dentro, la movería) ──
        Rectangle {
            id: filaLocal
            readonly property bool abierta: panel._abierto === "local"
            visible: panel._local.hay && panel._estado !== "sin_git"
            Layout.fillWidth: true
            Layout.preferredHeight: visible ? 40 : 0
            color: abierta ? Qt.rgba(panel._acento.r, panel._acento.g, panel._acento.b, 0.08) : localMouse.containsMouse ? theme.raised : "transparent"
            Rectangle {
                visible: filaLocal.abierta
                width: 2; height: parent.height - 8; radius: 1
                anchors.verticalCenter: parent.verticalCenter
                color: theme.accent
            }
            Rectangle {
                x: 12; y: 12
                width: 9; height: 9; radius: 4.5
                color: "transparent"
                border.width: 1.5
                border.color: theme.ink_dim
            }
            Rectangle {
                visible: panel._commits.length > 0
                x: 16; y: 23
                width: 1; height: parent.height - 23
                color: theme.border_strong
            }
            Column {
                x: 30
                y: 6
                width: parent.width - 30 - 10
                spacing: 2
                Text {
                    text: "Sin confirmar"
                    color: theme.ink
                    font.pixelSize: theme.body
                    font.family: theme.ui
                }
                Row {
                    spacing: 6
                    Text {
                        text: "aún en ningún commit"
                        color: theme.ink_faint
                        font.pixelSize: theme.small
                        font.family: theme.ui
                        elide: Text.ElideRight
                        width: Math.max(0, filaLocal.width - 30 - 10 - cuentaLocal.implicitWidth - 12)
                    }
                    Text {
                        id: cuentaLocal
                        text: "+" + panel._local.mas + " −" + panel._local.menos
                        color: theme.ink_dim
                        font.pixelSize: theme.tiny
                        font.family: theme.mono
                    }
                }
            }
            MouseArea {
                id: localMouse
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: panel.abrir(null, "local")
            }
        }

        // ── qué: la lista ─────────────────────────────────────────────────
        ListView {
            id: lista
            visible: panel._estado === "ok"
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            flickDeceleration: 3000
            model: panel._commits
            ScrollBar.vertical: ThinScrollBar {}
            keyNavigationEnabled: true
            currentIndex: -1
            highlightFollowsCurrentItem: false
            Keys.onReturnPressed: if (lista.currentIndex >= 0) panel.abrir(panel._commits[lista.currentIndex], "commit")
            Keys.onUpPressed: lista.currentIndex = Math.max(0, lista.currentIndex - 1)
            Keys.onDownPressed: lista.currentIndex = Math.min(lista.count - 1, lista.currentIndex + 1)

            delegate: Rectangle {
                id: fila
                required property var modelData
                required property int index
                readonly property bool abierta: panel._abierto === modelData.hash
                readonly property bool enFoco: lista.activeFocus && lista.currentIndex === index
                width: lista.width
                height: 46
                color: abierta ? Qt.rgba(panel._acento.r, panel._acento.g, panel._acento.b, 0.08) : filaMouse.containsMouse || enFoco ? theme.raised : "transparent"

                Rectangle {
                    visible: fila.abierta
                    width: 2; height: parent.height - 8; radius: 1
                    anchors.verticalCenter: parent.verticalCenter
                    color: theme.accent
                }
                // El hilo del tiempo: de un commit al siguiente.
                Rectangle {
                    x: 16
                    y: fila.index === 0 && !filaLocal.visible ? 16 : 0
                    width: 1
                    height: fila.index === lista.count - 1 ? 16 : fila.height - y
                    color: theme.border_strong
                }
                Rectangle {
                    x: 12; y: 12
                    width: 9; height: 9; radius: 4.5
                    color: fila.abierta ? theme.accent : fila.modelData.fusion ? theme.background : theme.ink_faint
                    border.width: fila.modelData.fusion || fila.abierta ? 1.5 : 0
                    border.color: fila.abierta ? theme.accent : theme.ink_faint
                }
                Text {
                    id: asunto
                    x: 30
                    y: 6
                    width: parent.width - x - 10
                    elide: Text.ElideRight
                    text: fila.modelData.asunto || "(sin mensaje)"
                    color: fila.abierta || filaMouse.containsMouse ? theme.ink : theme.ink_dim
                    font.pixelSize: theme.body
                    font.family: theme.ui
                }
                Text {
                    id: cuenta
                    anchors.right: parent.right
                    anchors.rightMargin: 10
                    y: 25
                    textFormat: Text.StyledText
                    text: fila.modelData.binario ? "<font color='" + theme.ink_faint + "'>binario</font>"
                        : (fila.modelData.mas ? "<font color='" + panel._verde + "'>+" + fila.modelData.mas + "</font>" : "")
                          + (fila.modelData.mas && fila.modelData.menos ? " " : "")
                          + (fila.modelData.menos ? "<font color='" + panel._rojo + "'>−" + fila.modelData.menos + "</font>" : "")
                    font.pixelSize: theme.tiny
                    font.family: theme.mono
                }
                Text {
                    x: 30
                    y: 25
                    width: cuenta.x - x - 8
                    elide: Text.ElideRight
                    text: panel._nombreDe(fila.modelData) + "  ·  " + fila.modelData.cuando + "  ·  " + fila.modelData.corto
                          + (fila.modelData.renombrado ? "  ·  ↪ renombrado" : "")
                    color: theme.ink_faint
                    font.pixelSize: theme.small
                    font.family: theme.ui
                }
                MouseArea {
                    id: filaMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    cursorShape: Qt.PointingHandCursor
                    onClicked: function(m) {
                        lista.currentIndex = fila.index;
                        if (m.button === Qt.RightButton) {
                            menuCommit.commit = fila.modelData;
                            menuCommit.popup(fila, m.x, m.y);
                        } else {
                            panel.abrir(fila.modelData, "commit");
                        }
                    }
                    onDoubleClicked: panel.abrir(fila.modelData, "ahora")
                }
                ToolTip.visible: filaMouse.containsMouse
                ToolTip.delay: 800
                ToolTip.text: fila.modelData.corto + "  ·  " + fila.modelData.autor + " <" + fila.modelData.correo + ">"
                              + "\n" + fila.modelData.fechaLarga
                              + (fila.modelData.renombrado ? "\nRenombrado desde " + fila.modelData.rutaAntes : "")
                              + "\n\n" + fila.modelData.asunto
                              + (fila.modelData.cuerpo ? "\n\n" + fila.modelData.cuerpo : "")
                              + "\n\nClic: qué cambió  ·  doble clic: frente a lo tuyo  ·  botón derecho: más"
            }

            footer: Text {
                visible: panel._resumen.truncado === true
                width: lista.width
                height: visible ? 30 : 0
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
                text: "Sólo los " + panel._commits.length + " más recientes"
                color: theme.ink_faint
                font.pixelSize: theme.small
                font.family: theme.ui
            }
        }

        // ── cargando: el esqueleto de la lista, no un rótulo que salta ────────
        Column {
            visible: panel._estado === "cargando"
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.topMargin: 14
            spacing: 14
            Repeater {
                model: 5
                delegate: Item {
                    required property int index
                    width: parent.width
                    height: 30
                    Rectangle { x: 12; y: 4; width: 9; height: 9; radius: 4.5; color: theme.raised }
                    Rectangle { x: 30; y: 2; height: 10; radius: 3; color: theme.raised
                                width: Math.max(40, (panel.width - 60) * (0.85 - 0.12 * (index % 3))) }
                    Rectangle { x: 30; y: 18; height: 8; radius: 3; color: theme.raised; opacity: 0.7
                                width: Math.max(30, (panel.width - 60) * 0.45) }
                }
            }
            SequentialAnimation on opacity {
                running: panel._estado === "cargando"
                loops: Animation.Infinite
                NumberAnimation { from: 1; to: 0.45; duration: 600 }
                NumberAnimation { from: 0.45; to: 1; duration: 600 }
            }
        }

        // ── sin historia ─────────────────────────────────────────────────
        Item {
            visible: panel._estado === "sin_git" || panel._estado === "sin_seguimiento" || panel._estado === "error"
            Layout.fillWidth: true
            Layout.fillHeight: true
            Column {
                anchors.centerIn: parent
                width: parent.width - 32
                spacing: 6
                Icon {
                    anchors.horizontalCenter: parent.horizontalCenter
                    name: "history"
                    size: 22
                    tint: theme.ink_faint
                }
                Text {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    text: panel._estado === "sin_git" ? "Esta carpeta no usa git."
                        : panel._estado === "error" ? "No se pudo leer la historia."
                        : panel._tramo ? "Estas líneas aún no están en ningún commit."
                        : "Este archivo aún no tiene commits."
                    color: theme.ink_dim
                    font.pixelSize: theme.body
                    font.family: theme.ui
                }
                Text {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    text: panel._estado === "sin_git" ? "Con un repositorio, aquí se ve quién cambió qué y se recupera cualquier versión."
                        : panel._estado === "error" ? ""
                        : "Su historia empieza con el primer commit que lo incluya."
                    color: theme.ink_faint
                    font.pixelSize: theme.small
                    font.family: theme.ui
                }
            }
        }
    }

    Text {
        anchors.centerIn: parent
        visible: panel.ruta === ""
        text: "Abre un archivo para ver\nsu historia."
        horizontalAlignment: Text.AlignHCenter
        color: theme.ink_faint
        font.pixelSize: theme.small
        font.family: theme.ui
    }

    ThemedMenu {
        id: menuCommit
        property var commit: null
        menuWidth: 290
        itemHeight: 26
        Action { text: "Ver qué cambió"; onTriggered: panel.abrir(menuCommit.commit, "commit") }
        Action { text: "Comparar con lo que tengo"; onTriggered: panel.abrir(menuCommit.commit, "ahora") }
        Action {
            text: "Restaurar el archivo a esta versión"
            onTriggered: panel.restaurar(menuCommit.commit)
        }
        MenuLine {}
        Action { text: "Copiar el hash"; onTriggered: panel.historia.copiar(menuCommit.commit.hash) }
        Action {
            text: "Copiar el mensaje"
            onTriggered: panel.historia.copiar(menuCommit.commit.asunto
                                               + (menuCommit.commit.cuerpo ? "\n\n" + menuCommit.commit.cuerpo : ""))
        }
    }
}
