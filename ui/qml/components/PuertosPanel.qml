// PuertosPanel.qml — compartir un puerto de este equipo con un enlace de internet (Dev Tunnels).
//
// Es lo que VS Code llama «Puertos»: se entra con GitHub y cada puerto sale a una dirección
// `https://….devtunnels.ms`. Aquí sólo se pinta el estado de `Tuneles` (ver `ui/tuneles.py`); el
// dock crea este panel la primera vez que se abre la vista y lo deja vivo.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Item {
    id: root

    //: El `Tuneles` del dock y los servidores que sus terminales dijeron que escuchan ({puerto, url, activo}).
    property var tuneles: null
    property var detectados: null

    readonly property int margen: 14

    // Copias tipadas: `cambiado` suena con cada línea que imprime la CLI, y con ellas sólo se
    // reevalúa lo que de verdad cambió (el desplegable no se reinicia a media elección).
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
    readonly property var textos: repoPosible ? ["Sólo yo", "Quien tenga acceso a " + repo, "Cualquiera con el enlace"]
                                              : ["Sólo yo", "Cualquiera con el enlace"]
    readonly property string visibilidadElegida: valores[Math.max(0, Math.min(selector.currentIndex, valores.length - 1))]
    readonly property bool puertoValido: campoPuerto.acceptableInput && campoPuerto.text !== ""

    ListModel { id: modelo }

    // ── lo que hace ─────────────────────────────────────────────────────────
    function explicar(visibilidad) {
        if (visibilidad === "repo") return "Entran quienes tengan acceso a " + root.repo + " en GitHub, con su cuenta.";
        if (visibilidad === "publico") return "Entra cualquiera que tenga el enlace, sin cuenta. Sólo si lo que se ve es público.";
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
        if (indice >= 0) selector.currentIndex = indice;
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

    // Una pieza de sólo icono, del tamaño de las de la fila de pestañas del dock.
    component Mini: IconButton {
        implicitWidth: 24
        implicitHeight: 24
        leftPadding: 5
        rightPadding: 5
        iconSize: 14
        quiet: true
    }
    component Titulo: Text {
        Layout.fillWidth: true
        color: theme.ink
        font.pixelSize: theme.body
        font.family: theme.ui
        font.weight: Font.DemiBold
        wrapMode: Text.Wrap
    }
    component Detalle: Text {
        Layout.fillWidth: true
        color: theme.ink_dim
        font.pixelSize: theme.small
        font.family: theme.ui
        wrapMode: Text.Wrap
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
            width: Math.min(flick.width - 2 * root.margen, 780)
            spacing: 10

            // El repositorio del que sale «quien tenga acceso al repositorio» y, con la sesión abierta,
            // quién la tiene: una sola fila, para que lo compartido quede a la vista en un dock bajo.
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Icon { name: "branch"; size: 13; tint: theme.ink_faint; Layout.alignment: Qt.AlignVCenter }
                Text {
                    id: textoRepo
                    Layout.fillWidth: true
                    textFormat: Text.PlainText
                    text: root.repo !== "" ? root.repo : "Sin repositorio de GitHub"
                    color: root.repo !== "" ? theme.ink : theme.ink_faint
                    font.pixelSize: theme.small
                    font.family: theme.ui
                    elide: Text.ElideMiddle
                    ToolTip.visible: repoMouse.containsMouse
                    ToolTip.delay: 500
                    ToolTip.text: root.repo !== "" ? "El repositorio de GitHub de esta carpeta (su remoto «origin»)"
                                                   : "Esta carpeta no tiene un remoto de GitHub: sólo se puede compartir con «Sólo yo» o con cualquiera"
                    MouseArea { id: repoMouse; anchors.fill: parent; hoverEnabled: true }
                }
                Icon { visible: root.fase === "lista"; name: "check"; size: 13; tint: theme.ink; Layout.alignment: Qt.AlignVCenter }
                Text {
                    visible: root.fase === "lista"
                    Layout.maximumWidth: 220
                    textFormat: Text.PlainText
                    text: (root.usuario !== "" ? root.usuario : "Sesión abierta") + (root.proveedor !== "" ? "  ·  " + root.proveedor : "")
                    color: theme.ink_dim
                    font.pixelSize: theme.small
                    font.family: theme.ui
                    elide: Text.ElideRight
                }
                IconButton {
                    visible: root.fase === "lista"
                    text: "Cerrar sesión"
                    tip: "Cierra la sesión de GitHub en Dev Tunnels y deja de compartir todo"
                    onClicked: root.tuneles.cerrarSesion()
                }
            }

            // Lo último que dijo Dev Tunnels y hay que saber (sin sesión, puerto vacío, fallo al instalar…).
            Rectangle {
                Layout.fillWidth: true
                visible: root.mensaje !== ""
                implicitHeight: aviso.implicitHeight + 16
                radius: theme.radius
                color: theme.surface
                border.width: 1
                border.color: theme.border_strong

                RowLayout {
                    id: aviso
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.margins: 8
                    spacing: 8
                    Icon { name: "info"; size: 14; tint: theme.ink_dim; Layout.alignment: Qt.AlignTop; Layout.topMargin: 3 }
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
                        Layout.alignment: Qt.AlignTop
                        iconName: "close"
                        tip: "Quitar el aviso"
                        onClicked: root.tuneles.olvidarMensaje()
                    }
                }
            }

            // ── la herramienta y la cuenta (con la sesión abierta, basta la fila de arriba) ──
            Rectangle {
                visible: root.fase !== "lista"
                Layout.fillWidth: true
                implicitHeight: cuenta.implicitHeight + 24
                radius: theme.radius
                color: theme.surface
                border.width: 1
                border.color: theme.border

                ColumnLayout {
                    id: cuenta
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.margins: 12
                    spacing: 8

                    // Falta la CLI de Microsoft.
                    ColumnLayout {
                        visible: root.fase === "instalar"
                        Layout.fillWidth: true
                        spacing: 8
                        Titulo { text: "Falta Dev Tunnels" }
                        Detalle {
                            text: "Es la herramienta oficial de Microsoft con la que VS Code comparte puertos. "
                                  + "Chimera la baja una vez (unos 23 MB) y comprueba que esté firmada por Microsoft."
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 10
                            IconButton {
                                accent: true
                                iconName: "plus"
                                text: root.instalando ? "Descargando…" : "Instalar Dev Tunnels"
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
                        spacing: 10
                        Detalle { text: "Comprobando la sesión de GitHub…" }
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
                        spacing: 8
                        Titulo { text: "Entra con tu cuenta de GitHub" }
                        Detalle {
                            text: "Hace falta una vez. Se abre la página de GitHub y aquí se copia el código para que lo pegues."
                        }
                        IconButton {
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
                        spacing: 8
                        Titulo { text: root.codigo !== "" ? "Escribe este código en GitHub" : "Abriendo GitHub…" }
                        Text {
                            visible: root.codigo !== ""
                            text: root.codigo
                            textFormat: Text.PlainText
                            color: theme.ink
                            font.pixelSize: 24
                            font.family: theme.mono
                            font.weight: Font.DemiBold
                            font.letterSpacing: 3
                        }
                        Detalle {
                            visible: root.codigo !== ""
                            text: "Ya está copiado y se abrió la página de GitHub. Si no se abrió, pulsa «Abrir la página»."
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
                            spacing: 8
                            IconButton {
                                visible: root.codigo !== ""
                                iconName: "copy"
                                text: "Copiar el código"
                                onClicked: app.copyText(root.codigo)
                            }
                            IconButton {
                                visible: root.urlLogin !== ""
                                iconName: "external"
                                text: "Abrir la página"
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

            // ── compartir un puerto ─────────────────────────────────────────
            ColumnLayout {
                visible: root.fase === "lista"
                Layout.fillWidth: true
                spacing: 8

                GridLayout {
                    id: formulario
                    Layout.fillWidth: true
                    columns: columna.width < 470 ? 2 : 3
                    columnSpacing: 8
                    rowSpacing: 8

                    TextField {
                        id: campoPuerto
                        Layout.preferredWidth: 96
                        Layout.preferredHeight: theme.field_h || 32
                        placeholderText: "Puerto"
                        inputMethodHints: Qt.ImhDigitsOnly
                        validator: IntValidator { bottom: 1; top: 65535 }
                        color: theme.ink
                        placeholderTextColor: theme.ink_faint
                        font.pixelSize: theme.body
                        font.family: theme.mono
                        leftPadding: 10
                        rightPadding: 10
                        selectByMouse: true
                        Accessible.name: "Puerto que se va a compartir"
                        background: Rectangle {
                            radius: theme.radius
                            color: theme.background
                            border.width: 1
                            border.color: campoPuerto.activeFocus ? theme.accent : theme.border
                            Behavior on border.color { ColorAnimation { duration: theme.fast } }
                        }
                        Keys.onReturnPressed: root.compartir()
                        Keys.onEnterPressed: root.compartir()
                    }
                    Dropdown {
                        id: selector
                        Layout.fillWidth: true
                        Layout.minimumWidth: 180
                        Layout.preferredHeight: theme.field_h || 32
                        iconName: "eye"
                        model: root.textos
                        Accessible.name: "Quién puede entrar"
                    }
                    IconButton {
                        Layout.columnSpan: formulario.columns === 2 ? 2 : 1
                        Layout.alignment: Qt.AlignRight
                        accent: true
                        iconName: "share"
                        text: "Compartir"
                        enabled: root.puertoValido
                        onClicked: root.compartir()
                    }
                }

                Detalle { text: root.explicar(root.visibilidadElegida) }

                //: Los servidores que las terminales dijeron que escuchan: un clic deja su puerto escrito.
                Flow {
                    visible: root.detectados !== null && root.detectados.count > 0
                    Layout.fillWidth: true
                    Layout.preferredHeight: childrenRect.height
                    spacing: 6
                    Item {
                        width: avisoTerminales.implicitWidth + 4
                        height: theme.pill_h || 26
                        Text {
                            id: avisoTerminales
                            anchors.verticalCenter: parent.verticalCenter
                            text: "En tus terminales"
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
                            tip: model.activo ? model.url : "Ya no contesta: " + model.url
                            onToggled: root.preparar(model.puerto)
                        }
                    }
                }
            }

            // ── lo que ya se comparte ───────────────────────────────────────
            ColumnLayout {
                visible: root.fase === "lista"
                Layout.fillWidth: true
                spacing: 0

                RotuloSeccion { visible: modelo.count > 0; text: "COMPARTIDOS AHORA" }
                Detalle {
                    visible: modelo.count === 0
                    text: "Todavía no compartes nada. Escribe el puerto de tu servidor (el 3000, el 5173…) y pulsa Compartir."
                }

                Repeater {
                    model: modelo
                    delegate: Item {
                        id: fila
                        property bool copiado: false
                        readonly property string estado: model.estado
                        Layout.fillWidth: true
                        implicitHeight: contenido.implicitHeight + 16

                        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }

                        Timer { id: olvidarCopia; interval: 1400; onTriggered: fila.copiado = false }

                        RowLayout {
                            id: contenido
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.top: parent.top
                            anchors.topMargin: 8
                            spacing: 10

                            // Punto de estado: macizo = compartido; hueco y latiendo = abriendo o cerrando.
                            Item {
                                Layout.preferredWidth: 14
                                Layout.preferredHeight: 20
                                Layout.alignment: Qt.AlignTop
                                Rectangle {
                                    id: punto
                                    anchors.centerIn: parent
                                    width: 8
                                    height: 8
                                    radius: 4
                                    color: fila.estado === "activo" ? theme.ink
                                         : fila.estado === "error" ? theme.danger : "transparent"
                                    border.width: (fila.estado === "iniciando" || fila.estado === "deteniendo") ? 1.5 : 0
                                    border.color: theme.ink_dim
                                    SequentialAnimation on opacity {
                                        running: (fila.estado === "iniciando" || fila.estado === "deteniendo")
                                                 && theme.reducedMotion !== true && root.visible
                                        loops: Animation.Infinite
                                        NumberAnimation { to: 0.35; duration: 700; easing.type: Easing.InOutQuad }
                                        NumberAnimation { to: 1; duration: 700; easing.type: Easing.InOutQuad }
                                        onRunningChanged: if (!running) punto.opacity = 1
                                    }
                                }
                            }

                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 2
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 8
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
                                        color: theme.ink_dim
                                        font.pixelSize: theme.small
                                        font.family: theme.ui
                                        elide: Text.ElideRight
                                    }
                                }
                                Text {
                                    visible: model.url !== ""
                                    Layout.fillWidth: true
                                    textFormat: Text.PlainText
                                    text: model.url
                                    color: theme.ink
                                    font.pixelSize: theme.small
                                    font.family: theme.mono
                                    elide: Text.ElideMiddle
                                }
                                Text {
                                    visible: model.estado === "error"
                                    Layout.fillWidth: true
                                    textFormat: Text.PlainText
                                    text: "Dev Tunnels dice: " + model.error
                                    wrapMode: Text.Wrap
                                    color: theme.ink_dim
                                    font.pixelSize: theme.small
                                    font.family: theme.ui
                                }
                            }

                            Row {
                                Layout.alignment: Qt.AlignTop
                                spacing: 2
                                Mini {
                                    visible: model.url !== ""
                                    iconName: fila.copiado ? "check" : "copy"
                                    tip: "Copiar el enlace"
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

    ConfirmarPopup { id: confirmar }
}
