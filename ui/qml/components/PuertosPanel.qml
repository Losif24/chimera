// PuertosPanel.qml — compartir un puerto de este equipo con un enlace de internet.
//
// Se entra con GitHub y cada puerto sale a una dirección `https://….devtunnels.ms`. Aquí sólo se
// pinta el estado de `Tuneles` (ver `ui/tuneles.py`); el dock crea este panel la primera vez que se
// abre la vista y lo deja vivo. Ancho: formulario a la izquierda y lo compartido a la derecha.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Item {
    id: root

    //: El `Tuneles` del dock y los servidores que sus terminales dijeron que escuchan ({puerto, url, activo}).
    property var tuneles: null
    property var detectados: null

    readonly property int margen: theme.space_4
    //: Con sitio, formulario y lista lado a lado: lo compartido se ve sin bajar en un dock bajo.
    readonly property bool dosColumnas: columna.width >= 700

    // Copias tipadas: `cambiado` suena con cada línea que imprime la CLI, y con ellas sólo se
    // reevalúa lo que de verdad cambió (la elección no se reinicia a media escritura).
    readonly property bool cliLista: tuneles ? tuneles.cliLista : false
    readonly property bool instalando: tuneles ? tuneles.instalando : false
    readonly property int progreso: tuneles ? tuneles.progreso : 0
    readonly property string sesion: tuneles ? tuneles.sesion : "desconocida"
    readonly property string usuario: tuneles ? tuneles.usuario : ""
    readonly property string proveedor: tuneles ? tuneles.proveedor : ""
    readonly property string codigo: tuneles ? tuneles.codigoLogin : ""
    readonly property string urlLogin: tuneles ? tuneles.urlLogin : ""
    readonly property string repo: tuneles ? tuneles.repo : ""
    readonly property string mensaje: tuneles ? tuneles.mensaje : ""
    //: Qué toca enseñar arriba: instalar · comprobando · entrar · esperando el código · lista.
    readonly property string fase: !cliLista ? "instalar"
                                 : sesion === "abierta" ? "lista"
                                 : sesion === "entrando" ? "entrando"
                                 : sesion === "cerrada" ? "entrar" : "mirando"

    // «Quien tenga acceso al repositorio» sólo se ofrece con un remoto de GitHub y la sesión de GitHub.
    readonly property bool repoPosible: repo !== "" && (proveedor === "" || proveedor.toLowerCase() === "github")
    readonly property var valores: repoPosible ? ["privado", "repo", "publico"] : ["privado", "publico"]
    readonly property var etiquetas: repoPosible ? ["Sólo yo", "Mi repositorio", "Cualquiera"] : ["Sólo yo", "Cualquiera"]
    property int indiceVisibilidad: 0
    readonly property string visibilidadElegida: valores[Math.max(0, Math.min(indiceVisibilidad, valores.length - 1))]
    readonly property bool puertoValido: campoPuerto.acceptableInput && campoPuerto.text !== ""

    ListModel { id: modelo }

    // ── lo que hace ─────────────────────────────────────────────────────────
    function explicar(visibilidad) {
        if (visibilidad === "repo") return "Entran quienes tengan acceso a " + root.repo + " en GitHub, con su cuenta.";
        if (visibilidad === "publico") return "Entra cualquiera que tenga el enlace, sin cuenta. Úsalo sólo con cosas públicas.";
        return "Sólo entras tú, con esta misma cuenta de GitHub.";
    }
    function etiquetaVisibilidad(visibilidad, repo) {
        if (visibilidad === "repo") return "Acceso a " + repo;
        return visibilidad === "publico" ? "Cualquiera con el enlace" : "Sólo yo";
    }
    function etiquetaEstado(estado) {
        return estado === "activo" ? "Compartido" : estado === "iniciando" ? "Abriendo…"
             : estado === "deteniendo" ? "Cerrando…" : "No se pudo compartir";
    }

    function compartir() {
        var puerto = parseInt(campoPuerto.text, 10);
        if (!root.tuneles || !root.puertoValido) return;
        var visibilidad = root.visibilidadElegida;
        // Un puerto abierto a cualquiera no se abre de un clic: se pregunta antes.
        if (visibilidad === "publico") {
            confirmar.preguntar("COMPARTIR CON CUALQUIERA",
                "El puerto <b>" + puerto + "</b> quedará abierto a <b>cualquiera que tenga el enlace</b>, sin cuenta.",
                "Mientras esté compartido, cualquiera podrá ver y usar lo que responda ese puerto. "
                + "Se cierra al detenerlo o al cerrar CODE.",
                "Compartir con todos", "share", function() { root.tuneles.compartir(puerto, "publico"); });
            return;
        }
        root.tuneles.compartir(puerto, visibilidad);
    }

    //: Deja el puerto escrito (lo ofrece el dock al ver un servidor en una terminal) y el cursor en el campo.
    function preparar(puerto) {
        if (puerto > 0) campoPuerto.text = String(puerto);
        root.enfocar();
    }
    function enfocar() {
        if (root.fase === "lista") campoPuerto.forceActiveFocus();
        else root.forceActiveFocus();
    }
    //: Deja elegida una visibilidad («privado», «repo» o «publico») si es de las que se ofrecen.
    function elegir(visibilidad) {
        var indice = root.valores.indexOf(visibilidad);
        if (indice >= 0) root.indiceVisibilidad = indice;
    }

    //: Los de la terminal pueden haberse parado desde que se vieron: se mira cuáles contestan aún.
    function mirarPuertos() {
        if (!root.tuneles || !root.detectados || root.detectados.count === 0) return;
        var lista = [];
        for (var i = 0; i < root.detectados.count; i++) lista.push(root.detectados.get(i).puerto);
        root.tuneles.sondear(lista);
    }

    //: Pasa la lista de `Tuneles` al modelo sin recrear las filas: se cambia sólo lo que cambió, y el
    //: ratón encima de un botón no se pierde con cada línea que imprime la CLI.
    function sincronizar() {
        var lista = root.tuneles ? root.tuneles.lista : [];
        var i, j;
        for (i = modelo.count - 1; i >= 0; i--) {
            var sigue = false;
            for (j = 0; j < lista.length; j++)
                if (lista[j].clave === modelo.get(i).clave) { sigue = true; break; }
            if (!sigue) modelo.remove(i);
        }
        for (i = 0; i < lista.length; i++) {
            var e = lista[i];
            var fila = { clave: e.clave, puerto: e.puerto, visibilidad: e.visibilidad, estado: e.estado,
                         url: e.url, error: e.error, repo: e.repo };
            var pos = -1;
            for (j = 0; j < modelo.count; j++)
                if (modelo.get(j).clave === e.clave) { pos = j; break; }
            if (pos < 0) {
                modelo.append(fila);
                continue;
            }
            var actual = modelo.get(pos);
            for (var campo in fila)
                if (actual[campo] !== fila[campo]) modelo.setProperty(pos, campo, fila[campo]);
        }
    }

    Connections {
        target: root.tuneles
        function onCambiado() { root.sincronizar(); }
    }
    // Sin remoto de GitHub desaparece «Mi repositorio»: la elección no puede quedar fuera.
    onValoresChanged: if (indiceVisibilidad >= valores.length) indiceVisibilidad = 0
    onVisibleChanged: {
        if (!visible || !root.tuneles) return;
        root.mirarPuertos();
        // Quien instaló la CLI o entró desde una terminal no tiene que pulsar nada.
        if (root.fase !== "lista" && root.fase !== "entrando") root.tuneles.refrescar();
    }
    Component.onCompleted: {
        root.sincronizar();
        if (root.tuneles) root.tuneles.refrescar();
    }

    // ── piezas ──────────────────────────────────────────────────────────────
    // Una pieza de sólo icono para las acciones de cada fila.
    component Mini: IconButton {
        implicitWidth: 26
        implicitHeight: 26
        leftPadding: 6
        rightPadding: 6
        iconSize: 14
        quiet: true
    }
    component Titulo: Text {
        Layout.fillWidth: true
        textFormat: Text.PlainText
        color: theme.ink
        font.pixelSize: theme.medium
        font.family: theme.ui
        font.weight: Font.DemiBold
        wrapMode: Text.Wrap
    }
    component Detalle: Text {
        Layout.fillWidth: true
        textFormat: Text.PlainText
        color: theme.ink_dim
        font.pixelSize: theme.small
        font.family: theme.ui
        lineHeight: 1.25
        wrapMode: Text.Wrap
    }

    //: Uno de los dos pasos para dejarlo listo: número, o marca si ya está hecho.
    component Paso: RowLayout {
        id: paso
        property int numero: 1
        property string texto: ""
        property bool hecho: false
        property bool actual: false
        spacing: theme.space_2
        Rectangle {
            Layout.preferredWidth: 20
            Layout.preferredHeight: 20
            radius: 10
            color: paso.hecho || paso.actual ? theme.accent : "transparent"
            border.width: paso.hecho || paso.actual ? 0 : 1
            border.color: theme.border_strong
            Icon {
                visible: paso.hecho
                anchors.centerIn: parent
                name: "check"
                size: 12
                tint: theme.ink_inverse
            }
            Text {
                visible: !paso.hecho
                anchors.centerIn: parent
                text: paso.numero
                color: paso.actual ? theme.ink_inverse : theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.ui
                font.weight: Font.Bold
            }
        }
        Text {
            text: paso.texto
            color: paso.actual ? theme.ink : theme.ink_faint
            font.pixelSize: theme.small
            font.family: theme.ui
            font.weight: paso.actual ? Font.DemiBold : Font.Normal
        }
    }

    //: Un tramo del selector «quién puede entrar»: elegido = bloque relleno, como las pastillas.
    component Segmento: Rectangle {
        id: seg
        property string etiqueta: ""
        property bool elegido: false
        signal pulsado()
        readonly property bool solido: elegido && theme.invert === true
        readonly property color tinta: solido ? theme.ink_inverse
                                     : elegido || segMouse.containsMouse ? theme.ink : theme.ink_dim
        radius: theme.radius_small
        color: solido ? theme.accent : elegido ? theme.accent_soft : segMouse.containsMouse ? theme.raised : "transparent"
        Behavior on color { ColorAnimation { duration: theme.fast } }
        scale: segMouse.pressed && theme.reducedMotion !== true ? 0.96 : 1.0
        Behavior on scale { NumberAnimation { duration: 150; easing.type: Easing.OutQuad } }
        Accessible.role: Accessible.RadioButton
        Accessible.name: seg.etiqueta
        Accessible.checked: seg.elegido
        Accessible.onPressAction: seg.pulsado()

        Text {
            anchors.centerIn: parent
            width: Math.min(implicitWidth, seg.width - 2 * theme.space_2)
            text: seg.etiqueta
            color: seg.tinta
            font.pixelSize: theme.small
            font.family: theme.ui
            font.weight: seg.elegido ? Font.DemiBold : Font.Normal
            elide: Text.ElideRight
            horizontalAlignment: Text.AlignHCenter
            Behavior on color { ColorAnimation { duration: theme.fast } }
        }
        MouseArea {
            id: segMouse
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: seg.pulsado()
        }
    }

    Rectangle { anchors.fill: parent; color: theme.background }

    Flickable {
        id: flick
        anchors.fill: parent
        contentWidth: width
        contentHeight: columna.implicitHeight + 2 * root.margen
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ThinScrollBar {}

        ColumnLayout {
            id: columna
            x: root.margen
            y: root.margen
            width: Math.min(flick.width - 2 * root.margen, 1120)
            spacing: theme.space_3

            // Lo último que dijo la herramienta y hay que saber (sin sesión, puerto vacío, fallo al instalar…).
            Rectangle {
                Layout.fillWidth: true
                visible: root.mensaje !== ""
                implicitHeight: aviso.implicitHeight + 2 * theme.space_2
                radius: theme.radius
                color: theme.raised
                border.width: 1
                border.color: theme.border_strong

                RowLayout {
                    id: aviso
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.leftMargin: theme.space_3
                    anchors.rightMargin: theme.space_1
                    spacing: theme.space_2
                    Icon { name: "info"; size: 14; tint: theme.ink_dim; Layout.alignment: Qt.AlignVCenter }
                    Text {
                        Layout.fillWidth: true
                        textFormat: Text.PlainText
                        text: root.mensaje
                        wrapMode: Text.Wrap
                        color: theme.ink
                        font.pixelSize: theme.small
                        font.family: theme.ui
                    }
                    Mini {
                        Layout.alignment: Qt.AlignVCenter
                        iconName: "close"
                        tip: "Quitar el aviso"
                        onClicked: root.tuneles.olvidarMensaje()
                    }
                }
            }

            // ── dejarlo listo: 1 instalar · 2 entrar con GitHub ───────────────
            Rectangle {
                visible: root.fase !== "lista"
                Layout.fillWidth: true
                Layout.maximumWidth: 560
                implicitHeight: preparacion.implicitHeight + 2 * theme.space_4
                radius: theme.radius_large
                color: theme.surface
                border.width: 1
                border.color: theme.border

                ColumnLayout {
                    id: preparacion
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.margins: theme.space_4
                    spacing: theme.space_3

                    Flow {
                        Layout.fillWidth: true
                        spacing: theme.space_4
                        Paso {
                            numero: 1
                            texto: "Instalar"
                            hecho: root.cliLista
                            actual: root.fase === "instalar"
                        }
                        Paso {
                            numero: 2
                            texto: "Entrar con GitHub"
                            actual: root.fase !== "instalar"
                        }
                    }

                    // Falta la herramienta de Microsoft.
                    ColumnLayout {
                        visible: root.fase === "instalar"
                        Layout.fillWidth: true
                        spacing: theme.space_2
                        Titulo { text: "Instala la herramienta para compartir" }
                        Detalle {
                            text: "Es gratuita y de Microsoft (unos 23 MB). Se descarga una sola vez y se comprueba "
                                  + "que sea la original antes de usarla."
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            Layout.topMargin: theme.space_1
                            spacing: theme.space_3
                            IconButton {
                                accent: true
                                iconName: "plus"
                                text: root.instalando ? "Descargando…" : "Instalar"
                                enabled: !root.instalando
                                onClicked: root.tuneles.instalar()
                            }
                            Rectangle {
                                visible: root.instalando
                                Layout.fillWidth: true
                                Layout.preferredHeight: 4
                                Layout.alignment: Qt.AlignVCenter
                                radius: 2
                                color: theme.border
                                Rectangle {
                                    width: parent.width * root.progreso / 100
                                    height: parent.height
                                    radius: 2
                                    color: theme.accent
                                    Behavior on width { NumberAnimation { duration: theme.fast; easing.type: Easing.OutCubic } }
                                }
                            }
                            Text {
                                visible: root.instalando
                                text: root.progreso + " %"
                                color: theme.ink_dim
                                font.pixelSize: theme.small
                                font.family: theme.mono
                            }
                        }
                    }

                    // Comprobando quién tiene la sesión.
                    RowLayout {
                        visible: root.fase === "mirando"
                        Layout.fillWidth: true
                        spacing: theme.space_3
                        Detalle { text: "Comprobando tu sesión de GitHub…" }
                        IconButton {
                            iconName: "refresh"
                            text: "Volver a comprobar"
                            onClicked: root.tuneles.refrescar()
                        }
                    }

                    // Sin sesión.
                    ColumnLayout {
                        visible: root.fase === "entrar"
                        Layout.fillWidth: true
                        spacing: theme.space_2
                        Titulo { text: "Entra con tu cuenta de GitHub" }
                        Detalle {
                            text: "Sólo la primera vez. Se abre GitHub en el navegador y aquí te dejamos el código copiado para pegarlo."
                        }
                        IconButton {
                            Layout.topMargin: theme.space_1
                            accent: true
                            iconName: "branch"
                            text: "Entrar con GitHub"
                            onClicked: root.tuneles.iniciarSesion()
                        }
                    }

                    // Esperando a que el usuario escriba el código en GitHub.
                    ColumnLayout {
                        visible: root.fase === "entrando"
                        Layout.fillWidth: true
                        spacing: theme.space_2
                        Titulo { text: root.codigo !== "" ? "Pega este código en GitHub" : "Abriendo GitHub…" }

                        // El código y su botón de copiar, juntos: es lo único que hay que hacer.
                        Rectangle {
                            visible: root.codigo !== ""
                            Layout.preferredWidth: codigoFila.implicitWidth + theme.space_4 + theme.space_1
                            Layout.preferredHeight: 44
                            radius: theme.radius
                            color: theme.background
                            border.width: 1
                            border.color: theme.border_strong
                            RowLayout {
                                id: codigoFila
                                anchors.verticalCenter: parent.verticalCenter
                                anchors.left: parent.left
                                anchors.leftMargin: theme.space_4
                                spacing: theme.space_3
                                Text {
                                    text: root.codigo
                                    textFormat: Text.PlainText
                                    color: theme.ink
                                    font.pixelSize: 20
                                    font.family: theme.mono
                                    font.weight: Font.DemiBold
                                    font.letterSpacing: 3
                                }
                                Mini {
                                    iconName: copiadoCodigo.running ? "check" : "copy"
                                    tip: copiadoCodigo.running ? "Copiado" : "Copiar el código"
                                    onClicked: { app.copyText(root.codigo); copiadoCodigo.restart(); }
                                    Timer { id: copiadoCodigo; interval: 1400 }
                                }
                            }
                        }
                        Detalle {
                            visible: root.codigo !== ""
                            text: "Ya está copiado y GitHub se abrió en el navegador. Si no lo ves, pulsa «Abrir GitHub»."
                        }
                        Text {
                            visible: root.codigo === ""
                            Layout.fillWidth: true
                            textFormat: Text.PlainText
                            text: root.fase === "entrando" && root.tuneles ? root.tuneles.registroLogin.slice(-2).join("\n") : ""
                            wrapMode: Text.Wrap
                            color: theme.ink_faint
                            font.pixelSize: theme.small
                            font.family: theme.mono
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            Layout.topMargin: theme.space_1
                            spacing: theme.space_2
                            IconButton {
                                visible: root.urlLogin !== ""
                                accent: true
                                iconName: "external"
                                text: "Abrir GitHub"
                                onClicked: app.abrirUrl(root.urlLogin)
                            }
                            Item { Layout.fillWidth: true }
                            IconButton {
                                text: "Cancelar"
                                onClicked: root.tuneles.cancelarSesion()
                            }
                        }
                    }
                }
            }

            // ── con la sesión abierta: quién eres y de qué repositorio ────────
            RowLayout {
                visible: root.fase === "lista"
                Layout.fillWidth: true
                spacing: theme.space_2

                Rectangle {
                    Layout.preferredWidth: 8
                    Layout.preferredHeight: 8
                    Layout.alignment: Qt.AlignVCenter
                    radius: 4
                    color: theme.ink
                }
                Text {
                    Layout.maximumWidth: Math.max(80, columna.width * 0.4)
                    textFormat: Text.PlainText
                    text: "Conectado como " + (root.usuario !== "" ? root.usuario : "tu cuenta")
                          + (root.proveedor !== "" ? " (" + root.proveedor + ")" : "")
                    color: theme.ink
                    font.pixelSize: theme.small
                    font.family: theme.ui
                    elide: Text.ElideRight
                }
                Rectangle {
                    Layout.preferredWidth: 1
                    Layout.preferredHeight: 14
                    Layout.leftMargin: theme.space_1
                    Layout.rightMargin: theme.space_1
                    Layout.alignment: Qt.AlignVCenter
                    color: theme.border_strong
                }
                Icon { name: "branch"; size: 13; tint: theme.ink_faint; Layout.alignment: Qt.AlignVCenter }
                Text {
                    Layout.fillWidth: true
                    textFormat: Text.PlainText
                    text: root.repo !== "" ? root.repo : "Sin repositorio de GitHub"
                    color: root.repo !== "" ? theme.ink_dim : theme.ink_faint
                    font.pixelSize: theme.small
                    font.family: theme.ui
                    elide: Text.ElideMiddle
                    ToolTip.visible: repoMouse.containsMouse
                    ToolTip.delay: 500
                    ToolTip.text: root.repo !== "" ? "El repositorio de GitHub de esta carpeta (su remoto «origin»)"
                                                   : "Esta carpeta no tiene un remoto de GitHub: se comparte sólo contigo o con cualquiera"
                    MouseArea { id: repoMouse; anchors.fill: parent; hoverEnabled: true }
                }
                IconButton {
                    quiet: true
                    text: "Cerrar sesión"
                    tip: "Sale de tu cuenta de GitHub y deja de compartir todo"
                    onClicked: root.tuneles.cerrarSesion()
                }
            }

            // ── compartir · compartidos (lado a lado con sitio, uno bajo otro sin él) ──
            GridLayout {
                visible: root.fase === "lista"
                Layout.fillWidth: true
                columns: root.dosColumnas ? 3 : 1
                columnSpacing: theme.space_5
                rowSpacing: theme.space_5

                // Compartir un puerto: qué puerto y quién entra.
                ColumnLayout {
                    id: formulario
                    Layout.alignment: Qt.AlignTop
                    Layout.fillWidth: !root.dosColumnas
                    Layout.preferredWidth: root.dosColumnas ? Math.min(400, columna.width * 0.44) : -1
                    spacing: theme.space_2

                    RotuloSeccion { text: "PUERTO"; bottomPadding: 0 }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: theme.space_2
                        TextField {
                            id: campoPuerto
                            Layout.fillWidth: true
                            Layout.preferredHeight: theme.field_h || 32
                            placeholderText: "Ej. 3000"
                            inputMethodHints: Qt.ImhDigitsOnly
                            validator: IntValidator { bottom: 1; top: 65535 }
                            color: theme.ink
                            placeholderTextColor: theme.ink_faint
                            font.pixelSize: theme.body
                            font.family: theme.mono
                            leftPadding: theme.space_3
                            rightPadding: theme.space_3
                            selectByMouse: true
                            Accessible.name: "Puerto que se va a compartir"
                            background: Rectangle {
                                radius: theme.radius
                                color: theme.surface
                                border.width: 1
                                border.color: campoPuerto.activeFocus ? theme.accent : theme.border_strong
                                Behavior on border.color { ColorAnimation { duration: theme.fast } }
                            }
                            Keys.onReturnPressed: root.compartir()
                            Keys.onEnterPressed: root.compartir()
                        }
                        IconButton {
                            Layout.preferredHeight: theme.field_h || 32
                            accent: true
                            iconName: "share"
                            text: "Compartir"
                            enabled: root.puertoValido
                            tip: root.puertoValido ? "Crea el enlace (Intro)" : "Escribe un puerto del 1 al 65535"
                            onClicked: root.compartir()
                        }
                    }

                    //: Los servidores que las terminales dijeron que escuchan: un clic deja su puerto escrito.
                    Flow {
                        visible: root.detectados !== null && root.detectados.count > 0
                        Layout.fillWidth: true
                        Layout.preferredHeight: childrenRect.height
                        spacing: theme.space_1 + 2
                        Item {
                            width: avisoTerminales.implicitWidth + theme.space_1
                            height: theme.pill_h || 26
                            Text {
                                id: avisoTerminales
                                anchors.verticalCenter: parent.verticalCenter
                                text: "En tus terminales:"
                                color: theme.ink_faint
                                font.pixelSize: theme.small
                                font.family: theme.ui
                            }
                        }
                        Repeater {
                            model: root.detectados
                            delegate: Pill {
                                label: ":" + model.puerto
                                dot: model.activo ? theme.accent : theme.ink_faint
                                checked: campoPuerto.text === String(model.puerto)
                                opacity: model.activo ? 1 : 0.55
                                tip: model.activo ? "Usar este puerto · " + model.url : "Ya no contesta: " + model.url
                                onToggled: root.preparar(model.puerto)
                            }
                        }
                    }
                    Detalle {
                        visible: root.detectados === null || root.detectados.count === 0
                        color: theme.ink_faint
                        text: "El de tu servidor: 3000, 5173, 8000… Los que arranques en una terminal aparecen aquí."
                    }

                    RotuloSeccion { Layout.topMargin: theme.space_2; text: "QUIÉN PUEDE ENTRAR"; bottomPadding: 0 }
                    // Todas las opciones a la vista: un clic, sin abrir un desplegable. ← → con el teclado.
                    Rectangle {
                        id: selector
                        Layout.fillWidth: true
                        Layout.preferredHeight: theme.field_h || 32
                        radius: theme.radius
                        color: theme.surface
                        border.width: selector.activeFocus ? 2 : 1
                        border.color: selector.activeFocus ? theme.ink : theme.border_strong
                        activeFocusOnTab: true
                        Accessible.role: Accessible.Grouping
                        Accessible.name: "Quién puede entrar"
                        Keys.onLeftPressed: root.indiceVisibilidad = Math.max(0, root.indiceVisibilidad - 1)
                        Keys.onRightPressed: root.indiceVisibilidad = Math.min(root.valores.length - 1, root.indiceVisibilidad + 1)

                        RowLayout {
                            anchors.fill: parent
                            anchors.margins: 3
                            spacing: 2
                            Repeater {
                                model: root.etiquetas
                                delegate: Segmento {
                                    required property int index
                                    required property string modelData
                                    Layout.fillWidth: true
                                    Layout.fillHeight: true
                                    etiqueta: modelData
                                    elegido: root.indiceVisibilidad === index
                                    onPulsado: root.indiceVisibilidad = index
                                }
                            }
                        }
                    }
                    Detalle { text: root.explicar(root.visibilidadElegida) }
                }

                Rectangle {
                    visible: root.dosColumnas
                    Layout.preferredWidth: 1
                    Layout.fillHeight: true
                    color: theme.border
                }

                // ── lo que ya se comparte ───────────────────────────────────
                ColumnLayout {
                    Layout.alignment: Qt.AlignTop
                    Layout.fillWidth: true
                    spacing: theme.space_1

                    RotuloSeccion {
                        text: modelo.count > 0 ? "COMPARTIDOS AHORA · " + modelo.count : "COMPARTIDOS AHORA"
                        bottomPadding: 0
                    }

                    // Sin nada aún: qué hacer, en el mismo sitio donde saldrá la lista.
                    Rectangle {
                        visible: modelo.count === 0
                        Layout.fillWidth: true
                        Layout.topMargin: theme.space_1
                        implicitHeight: vacio.implicitHeight + 2 * theme.space_4
                        radius: theme.radius
                        color: "transparent"
                        border.width: 1
                        border.color: theme.border
                        RowLayout {
                            id: vacio
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.verticalCenter: parent.verticalCenter
                            anchors.margins: theme.space_4
                            spacing: theme.space_3
                            Icon { name: "link"; size: 18; tint: theme.ink_faint; Layout.alignment: Qt.AlignVCenter }
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 2
                                Text {
                                    Layout.fillWidth: true
                                    text: "Aún no compartes ningún puerto"
                                    color: theme.ink
                                    font.pixelSize: theme.small
                                    font.family: theme.ui
                                    font.weight: Font.DemiBold
                                    elide: Text.ElideRight
                                }
                                Detalle { text: "Escribe el puerto y pulsa Compartir: aquí saldrá su enlace." }
                            }
                        }
                    }

                    Repeater {
                        model: modelo
                        delegate: Rectangle {
                            id: fila
                            property bool copiado: false
                            readonly property string estado: model.estado
                            readonly property bool enMarcha: estado === "iniciando" || estado === "deteniendo"
                            Layout.fillWidth: true
                            implicitHeight: contenido.implicitHeight + 2 * theme.space_2
                            radius: theme.radius
                            color: filaMouse.containsMouse ? theme.raised : "transparent"
                            Behavior on color { ColorAnimation { duration: theme.fast } }

                            MouseArea { id: filaMouse; anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.NoButton }
                            Timer { id: olvidarCopia; interval: 1400; onTriggered: fila.copiado = false }

                            RowLayout {
                                id: contenido
                                anchors.left: parent.left
                                anchors.right: parent.right
                                anchors.verticalCenter: parent.verticalCenter
                                anchors.leftMargin: theme.space_2
                                anchors.rightMargin: theme.space_1
                                spacing: theme.space_3

                                // Punto de estado: macizo = compartido; hueco y latiendo = abriendo o cerrando.
                                Rectangle {
                                    id: punto
                                    Layout.preferredWidth: 8
                                    Layout.preferredHeight: 8
                                    Layout.alignment: Qt.AlignVCenter
                                    radius: 4
                                    color: fila.estado === "activo" ? theme.ink
                                         : fila.estado === "error" ? theme.danger : "transparent"
                                    border.width: fila.enMarcha ? 1.5 : 0
                                    border.color: theme.ink_dim
                                    SequentialAnimation on opacity {
                                        running: fila.enMarcha && theme.reducedMotion !== true && root.visible
                                        loops: Animation.Infinite
                                        NumberAnimation { to: 0.35; duration: 700; easing.type: Easing.InOutQuad }
                                        NumberAnimation { to: 1; duration: 700; easing.type: Easing.InOutQuad }
                                        onRunningChanged: if (!running) punto.opacity = 1
                                    }
                                }

                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 2
                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: theme.space_2
                                        Text {
                                            text: ":" + model.puerto
                                            color: theme.ink
                                            font.pixelSize: theme.body
                                            font.family: theme.mono
                                            font.weight: Font.DemiBold
                                        }
                                        Text {
                                            Layout.fillWidth: true
                                            textFormat: Text.PlainText
                                            text: root.etiquetaVisibilidad(model.visibilidad, model.repo)
                                                  + "  ·  " + root.etiquetaEstado(model.estado)
                                            color: fila.estado === "error" ? theme.danger : theme.ink_dim
                                            font.pixelSize: theme.small
                                            font.family: theme.ui
                                            elide: Text.ElideRight
                                        }
                                    }
                                    // El enlace se abre con un clic; subrayado al pasar, como un enlace.
                                    Text {
                                        visible: model.url !== ""
                                        Layout.fillWidth: true
                                        textFormat: Text.PlainText
                                        text: model.url
                                        color: enlaceMouse.containsMouse ? theme.ink : theme.ink_dim
                                        font.pixelSize: theme.small
                                        font.family: theme.mono
                                        font.underline: enlaceMouse.containsMouse
                                        elide: Text.ElideMiddle
                                        MouseArea {
                                            id: enlaceMouse
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: app.abrirUrl(model.url)
                                            ToolTip.visible: containsMouse
                                            ToolTip.delay: 500
                                            ToolTip.text: "Abrir en el navegador"
                                        }
                                    }
                                    Text {
                                        visible: model.estado === "error"
                                        Layout.fillWidth: true
                                        textFormat: Text.PlainText
                                        text: "Motivo: " + model.error
                                        wrapMode: Text.Wrap
                                        color: theme.ink_dim
                                        font.pixelSize: theme.small
                                        font.family: theme.ui
                                    }
                                }

                                Row {
                                    Layout.alignment: Qt.AlignVCenter
                                    spacing: 2
                                    Mini {
                                        visible: model.url !== ""
                                        iconName: fila.copiado ? "check" : "copy"
                                        tip: fila.copiado ? "Copiado" : "Copiar el enlace"
                                        onClicked: {
                                            app.copyText(model.url);
                                            fila.copiado = true;
                                            olvidarCopia.restart();
                                        }
                                    }
                                    Mini {
                                        visible: model.url !== ""
                                        iconName: "external"
                                        tip: "Abrir en el navegador"
                                        onClicked: app.abrirUrl(model.url)
                                    }
                                    Mini {
                                        visible: model.estado === "error"
                                        iconName: "refresh"
                                        tip: "Volver a intentarlo"
                                        onClicked: root.tuneles.compartir(model.puerto, model.visibilidad)
                                    }
                                    Mini {
                                        enabled: model.estado !== "deteniendo"
                                        iconName: model.estado === "error" ? "close" : "stop"
                                        tip: model.estado === "error" ? "Quitar de la lista" : "Dejar de compartir"
                                        onClicked: root.tuneles.detener(model.clave)
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    ConfirmarPopup { id: confirmar }
}
