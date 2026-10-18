// FlujoPanel.qml — el lado derecho del Diagrama de flujo: desde dónde se empieza, hasta dónde se sigue,
// cómo copiarlo, qué archivos toca, el recorrido paso a paso, las librerías de fuera y lo pendiente
// de confirmar (que el diagrama no dibuja ni se copia).
// Todo sale de `app.graph.flujo*` (el núcleo): aquí no se deduce nada; pulsar un paso o un archivo lo abre en CODE.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

ColumnLayout {
    id: root
    spacing: 0

    signal flash(string message)
    //: Abrir `path` en CODE en la línea `line` (Main.qml tiene el `ipc`).
    signal abrir(string path, int line)

    readonly property var entradas: app.graph.flujoEntradas
    readonly property var pasos: app.graph.flujoPasos
    readonly property var archivos: app.graph.flujoArchivos
    readonly property var sinConfirmar: app.graph.flujoSinConfirmar
    readonly property var externas: app.graph.flujoExternas
    //: Lo más que se pinta de «Pendientes de confirmar»: el resto se cuenta.
    readonly property int topeSinConfirmar: 300
    property int indice: 0
    readonly property var actual: pasos.length > 0 ? pasos[Math.max(0, Math.min(indice, pasos.length - 1))] : null

    onPasosChanged: indice = 0
    onIndiceChanged: lista.positionViewAtIndex(indice, ListView.Contain)

    function nombreDe(ruta) { return ruta.split("/").pop(); }
    // Copiar la imagen (entera o lo que se ve) y decirlo en el aviso de la ventana.
    function copiar(parte) {
        var r = app.graph.copiarImagen(parte);
        root.flash(r ? "Imagen copiada · " + r : "No se pudo copiar la imagen");
    }
    function carpetaDe(ruta) { var c = ruta.lastIndexOf("/"); return c > 0 ? ruta.substring(0, c) : ""; }
    // El tipo de un paso como lo dice el diagrama: en llano y con el color de la raya de su tarjeta
    // (los mismos que TIPO_COLOR de render/flujo.py; las funciones corrientes, en gris).
    function tipoLlano(t) { return (t || "").indexOf("senal") === 0 || (t || "").indexOf("señal") === 0 ? "senal" : (t || ""); }
    function tipoTexto(t) {
        var nombres = { entrada: "entrada", funcion: "función", metodo: "método", proceso: "proceso",
                        ipc: "IPC", senal: "señal", qml: "QML", datos: "datos", externo: "de fuera" };
        var llano = tipoLlano(t);
        return nombres[llano] !== undefined ? nombres[llano] : llano;
    }
    function tipoColor(t) {
        var colores = { entrada: theme.accent, proceso: theme.warning, ipc: theme.info, senal: theme.positive,
                        qml: "#B388FF", datos: "#E04A9B", externo: theme.ink_faint };
        var llano = tipoLlano(t);
        return colores[llano] !== undefined ? colores[llano] : theme.muted;
    }
    // Un paso: se señala en el diagrama y, si se pide, se abre en CODE en su línea.
    function irAPaso(i, abrirlo) {
        if (i < 0 || i >= pasos.length) return;
        indice = i;
        app.graph.select(pasos[i].id);
        if (abrirlo) root.abrir(pasos[i].archivo, pasos[i].linea);
    }

    // Lo elegido en el diagrama mueve el paso a paso hasta ese paso.
    Connections {
        target: app.graph
        function onSelectionChanged(path) {
            for (var i = 0; i < root.pasos.length; i++)
                if (root.pasos[i].id === path) { root.indice = i; return; }
        }
    }

    // ── cabecera: entrada y profundidad ─────────────────────────────────────
    ColumnLayout {
        Layout.fillWidth: true
        Layout.margins: theme.space_3
        spacing: theme.space_2

        RotuloSeccion { text: "PUNTO DE ENTRADA" }
        Dropdown {
            id: selector
            Layout.fillWidth: true
            iconName: "flujo"
            model: root.entradas
            textRole: "etiqueta"
            enabled: root.entradas.length > 0
            displayText: root.entradas.length > 0 ? currentText
                         : app.graph.flujoCargando ? "Buscando puntos de entrada…" : "Sin puntos de entrada"
            onActivated: function(i) { app.graph.setFlujoEntrada(root.entradas[i].id); }

            // Se pone a mano y no con un binding: elegir en la lista rompía el binding y, al cambiar
            // de proyecto, se quedaba enseñando la entrada del anterior (como el selector de ProjectBar).
            function sincronizar() {
                var i = 0;
                while (i < root.entradas.length && root.entradas[i].id !== app.graph.flujoEntrada) i++;
                currentIndex = i < root.entradas.length ? i : -1;
            }
            Component.onCompleted: sincronizar()
            Connections {
                target: app.graph
                function onFlujoChanged() { Qt.callLater(selector.sincronizar); }   // tras releer la lista
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: theme.space_2
            Text {
                Layout.fillWidth: true
                text: "Seguir " + app.graph.flujoProfundidad
                      + (app.graph.flujoProfundidad === 1 ? " llamada" : " llamadas") + " hacia dentro"
                color: theme.ink_dim
                font.pixelSize: theme.small
                font.family: theme.ui
            }
            IconButton {
                text: "−"
                enabled: app.graph.flujoProfundidad > app.graph.flujoProfundidadMin
                tip: "Menos profundidad: el diagrama se queda más cerca de la entrada"
                onClicked: app.graph.setFlujoProfundidad(app.graph.flujoProfundidad - 1)
            }
            IconButton {
                text: "+"
                enabled: app.graph.flujoProfundidad < app.graph.flujoProfundidadMax
                tip: "Más profundidad: se siguen las llamadas un nivel más"
                onClicked: app.graph.setFlujoProfundidad(app.graph.flujoProfundidad + 1)
            }
        }

        // Copiar: sólo lo demostrado. La imagen va nítida (PNG y SVG); si la entera no se lee, lo visible.
        RowLayout {
            Layout.fillWidth: true
            visible: root.pasos.length > 0
            spacing: theme.space_2
            IconButton {
                iconName: "image"
                text: "Imagen entera"
                tip: "Copiar el diagrama entero como imagen, para pegarlo en Word, Docs, Notion o un chat"
                onClicked: root.copiar("entera")
            }
            IconButton {
                iconName: "eye"
                text: "Lo que se ve"
                tip: "Copiar sólo la parte del diagrama que se ve ahora: se lee mejor si el diagrama es grande"
                onClicked: root.copiar("visible")
            }
            IconButton {
                iconName: "copy"
                text: "Texto"
                tip: "Copiar el recorrido como texto: los pasos en orden, con su archivo y su línea"
                onClicked: root.flash(app.graph.copiarRecorrido() ? "Recorrido copiado como texto"
                                                                  : "No hay recorrido que copiar")
            }
            Item { Layout.fillWidth: true }
        }

        // El núcleo corta los recorridos enormes: se dice, para no tomar lo visto por el todo.
        Text {
            Layout.fillWidth: true
            visible: app.graph.flujoRecortado
            text: "El recorrido es muy grande y se ha cortado. Baja la profundidad o elige otra entrada "
                  + "para verlo entero."
            wrapMode: Text.WordWrap
            color: theme.ink
            font.pixelSize: theme.small
            font.family: theme.ui
        }
    }

    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: theme.border }

    // ── sin nada que enseñar: decir por qué ────────────────────────────────
    RowLayout {
        Layout.fillWidth: true
        Layout.margins: theme.space_3
        visible: root.pasos.length === 0
        spacing: theme.space_2

        //: Mientras lee el código, el aro con punto del pie (sólo gira a la vista y sin animaciones
        //: reducidas). El texto entra con un fundido corto cada vez que cambia el motivo.
        Item {
            id: aroFlujo
            visible: app.graph.flujoCargando
            Layout.alignment: Qt.AlignTop
            Layout.topMargin: 3
            implicitWidth: 12
            implicitHeight: 12
            Rectangle {
                anchors.centerIn: parent
                width: 10; height: 10; radius: 5
                color: "transparent"
                border.width: 2
                border.color: Qt.alpha(theme.accent, 0.25)
                Rectangle {
                    x: (parent.width - width) / 2
                    width: 4; height: 4; radius: 2
                    color: theme.accent
                }
                RotationAnimation on rotation {
                    running: aroFlujo.visible && theme.reducedMotion !== true
                    loops: Animation.Infinite
                    from: 0; to: 360; duration: 900
                }
            }
        }

        Text {
            id: motivoVacio
            Layout.fillWidth: true
            onTextChanged: fundidoMotivo.restart()
            NumberAnimation { id: fundidoMotivo; target: motivoVacio; property: "opacity"; from: 0.3; to: 1; duration: theme.normal; easing.type: Easing.OutCubic }
            text: app.graph.flujoCargando
                  ? "Leyendo el código para seguir el recorrido… La primera vez tarda unos segundos; "
                    + "después queda guardado mientras no cambie ningún archivo."
                  : !app.graph.flujoDisponible
                    ? "El diagrama de flujo no está disponible para este proyecto. Reindexarlo (Ctrl+R) puede arreglarlo."
                    : root.entradas.length === 0
                      ? "No se ha encontrado ningún punto de entrada (un main, el arranque de la app…): "
                        + "no hay desde dónde empezar a recorrer el programa."
                      : "Desde esta entrada no sale ninguna llamada que se pueda demostrar."
            wrapMode: Text.WordWrap
            color: theme.ink_dim
            font.pixelSize: theme.body
            font.family: theme.ui
        }
    }

    // Una sola lista que sólo crea lo que se ve: un recorrido puede tener cientos de pasos.
    // Arriba (header) los archivos y los mandos; en medio los pasos; abajo (footer) lo de fuera y lo pendiente.
    ListView {
        id: lista
        Layout.fillWidth: true
        Layout.fillHeight: true
        visible: root.pasos.length > 0
        clip: true
        model: root.pasos
        spacing: 2
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ThinScrollBar {}

        header: Column {
            width: lista.width
            spacing: theme.space_2
            bottomPadding: theme.space_2

            Item { width: 1; height: theme.space_1 || 4 }
            RotuloSeccion {
                x: theme.space_3
                text: "ARCHIVOS · UNA CALLE CADA UNO · " + root.archivos.length
            }
            Repeater {
                model: root.archivos
                delegate: Fila {
                    required property var modelData
                    width: lista.width
                    titulo: root.nombreDe(modelData.archivo)
                    detalle: root.carpetaDe(modelData.archivo)
                    cifra: modelData.pasos === 0 ? "sin pasos propios"
                           : modelData.pasos + (modelData.pasos === 1 ? " paso" : " pasos")
                    pista: "Abrir " + modelData.archivo + " en CODE"
                    onPulsada: root.abrir(modelData.archivo, modelData.linea)
                }
            }

            RotuloSeccion {
                x: theme.space_3
                topPadding: theme.space_3
                text: "PASO A PASO · " + root.pasos.length
            }
            // Los mismos mandos que StepWalker: anterior, dónde se está y siguiente.
            RowLayout {
                x: theme.space_3
                width: lista.width - 2 * theme.space_3
                spacing: theme.space_2
                IconButton {
                    iconName: "back"
                    enabled: root.indice > 0
                    tip: "Paso anterior"
                    onClicked: root.irAPaso(root.indice - 1, false)
                }
                Text {
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignHCenter
                    text: "paso " + (root.indice + 1) + " de " + root.pasos.length
                    color: theme.ink_faint
                    font.pixelSize: theme.tiny
                    font.family: theme.mono
                }
                IconButton {
                    iconName: "forward"
                    enabled: root.indice < root.pasos.length - 1
                    tip: "Paso siguiente"
                    onClicked: root.irAPaso(root.indice + 1, false)
                }
                IconButton {
                    iconName: "code"
                    enabled: root.actual !== null
                    tip: "Abrir este paso en CODE"
                    onClicked: root.irAPaso(root.indice, true)
                }
            }
            // El paso actual con su prueba: la línea del código que demuestra cómo se llega a él.
            Text {
                x: theme.space_3
                width: lista.width - 2 * theme.space_3
                visible: root.actual !== null && root.actual.prueba !== ""
                text: root.actual ? root.actual.prueba : ""
                wrapMode: Text.WrapAnywhere
                maximumLineCount: 4
                elide: Text.ElideRight
                color: theme.ink_dim
                font.pixelSize: theme.small
                font.family: theme.mono
            }
        }

        delegate: Fila {
            required property var modelData
            required property int index
            width: lista.width
            numero: index + 1
            titulo: modelData.simbolo !== "" ? modelData.simbolo : root.nombreDe(modelData.archivo)
            detalle: modelData.archivo + (modelData.linea > 0 ? ":" + modelData.linea : "")
            cifra: root.tipoTexto(modelData.tipo)
            marca: root.tipoColor(modelData.tipo)
            elegida: index === root.indice
            pista: modelData.prueba !== "" ? modelData.prueba : "Abrir en CODE"
            onPulsada: root.irAPaso(index, true)
        }

        footer: Column {
            width: lista.width
            spacing: theme.space_2
            topPadding: theme.space_3
            bottomPadding: theme.space_3
            visible: root.externas.length > 0 || root.sinConfirmar.length > 0
            height: visible ? implicitHeight : 0

            // Lo de fuera del proyecto: no son pasos del recorrido, se resume por librería.
            RotuloSeccion {
                x: theme.space_3
                visible: root.externas.length > 0
                text: "LIBRERÍAS DE FUERA · " + root.externas.length
            }
            Repeater {
                model: root.externas
                delegate: Fila {
                    required property var modelData
                    width: lista.width
                    titulo: modelData.libreria
                    detalle: "la primera en " + modelData.archivo + (modelData.linea > 0 ? ":" + modelData.linea : "")
                    cifra: modelData.llamadas + (modelData.llamadas === 1 ? " llamada" : " llamadas")
                    enabled: modelData.archivo !== ""
                    pista: "Abrir la primera llamada a " + modelData.libreria + " en CODE"
                    onPulsada: root.abrir(modelData.archivo, modelData.linea)
                }
            }

            RotuloSeccion {
                x: theme.space_3
                visible: root.sinConfirmar.length > 0
                topPadding: root.externas.length > 0 ? theme.space_3 : 0
                text: "PENDIENTES DE CONFIRMAR · " + root.sinConfirmar.length
            }
            Text {
                x: theme.space_3
                width: lista.width - 2 * theme.space_3
                visible: root.sinConfirmar.length > 0
                text: "Estas llamadas están en el código, pero no se ha podido demostrar a qué función llegan. "
                      + "Por eso no salen en el diagrama, ni al copiarlo o guardarlo: sólo se une lo demostrado."
                wrapMode: Text.WordWrap
                color: theme.ink_faint
                font.pixelSize: theme.small
                font.family: theme.ui
            }
            Repeater {
                model: root.sinConfirmar.slice(0, root.topeSinConfirmar)
                delegate: Fila {
                    required property var modelData
                    width: lista.width
                    titulo: modelData.texto
                    nota: modelData.motivo
                    detalle: (modelData.desde ? "desde " + modelData.desde + "  ·  " : "")
                             + modelData.archivo + (modelData.linea > 0 ? ":" + modelData.linea : "")
                    tenue: true
                    enabled: modelData.archivo !== ""
                    pista: "Abrir donde aparece, en CODE"
                    onPulsada: root.abrir(modelData.archivo, modelData.linea)
                }
            }
            Text {
                x: theme.space_3
                visible: root.sinConfirmar.length > root.topeSinConfirmar
                text: "y " + (root.sinConfirmar.length - root.topeSinConfirmar) + " más"
                color: theme.ink_faint
                font.pixelSize: theme.small
                font.family: theme.ui
            }
        }
    }

    // Una fila de lista: número opcional, nombre, ruta tenue y una cifra a la derecha; un clic la abre.
    // Un paso lleva además, a la izquierda, la raya del color de su tipo (como su tarjeta en el diagrama).
    component Fila: Item {
        id: fila
        property int numero: 0
        property color marca: "transparent"
        property string titulo: ""
        property string detalle: ""
        property string cifra: ""
        //: Una línea más, debajo del detalle: por qué está pendiente (`Llamada.motivo`).
        property string nota: ""
        property string pista: ""
        property bool elegida: false
        property bool tenue: false
        signal pulsada()
        implicitHeight: filaTexto.implicitHeight + 10

        Rectangle {
            anchors.fill: parent
            anchors.leftMargin: theme.space_2
            anchors.rightMargin: theme.space_2
            radius: theme.radius_small
            color: fila.elegida ? theme.accent_soft
                 : zonaFila.containsMouse && fila.enabled ? theme.raised : "transparent"
            border.width: fila.elegida ? 1 : 0
            border.color: theme.accent
            Behavior on color { ColorAnimation { duration: theme.fast } }
        }
        Rectangle {
            visible: fila.marca.a > 0
            anchors.left: parent.left
            anchors.leftMargin: theme.space_2 + 3
            anchors.verticalCenter: parent.verticalCenter
            width: 3
            height: Math.max(10, parent.height - 14)
            radius: 1.5
            color: fila.marca
            opacity: fila.enabled ? 0.9 : 0.4
        }

        RowLayout {
            id: filaTexto
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            anchors.leftMargin: theme.space_2 + 8
            anchors.rightMargin: theme.space_2 + 8
            spacing: 8
            Text {
                visible: fila.numero > 0
                Layout.preferredWidth: 26
                text: fila.numero
                horizontalAlignment: Text.AlignRight
                color: theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.mono
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 1
                Text {
                    Layout.fillWidth: true
                    text: fila.titulo
                    color: fila.tenue ? theme.ink_dim : (fila.elegida ? theme.accent : theme.ink)
                    Behavior on color { ColorAnimation { duration: theme.fast } }
                    font.pixelSize: theme.small
                    font.family: theme.mono
                    font.weight: fila.elegida ? Font.DemiBold : Font.Normal
                    elide: Text.ElideRight
                }
                Text {
                    Layout.fillWidth: true
                    visible: fila.nota !== ""
                    text: fila.nota
                    color: theme.ink_dim
                    font.pixelSize: theme.tiny
                    font.family: theme.ui
                    wrapMode: Text.WordWrap
                    maximumLineCount: 2
                    elide: Text.ElideRight
                }
                Text {
                    Layout.fillWidth: true
                    visible: fila.detalle !== ""
                    text: fila.detalle
                    color: theme.ink_faint
                    font.pixelSize: theme.tiny
                    font.family: theme.mono
                    elide: Text.ElideMiddle
                }
            }
            Text {
                visible: fila.cifra !== ""
                text: fila.cifra
                color: theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.ui
            }
        }
        MouseArea {
            id: zonaFila
            anchors.fill: parent
            hoverEnabled: true
            enabled: fila.enabled
            cursorShape: Qt.PointingHandCursor
            onClicked: fila.pulsada()
            ToolTip.visible: containsMouse && fila.pista !== ""
            ToolTip.delay: 500
            ToolTip.text: fila.pista
        }
    }
}
