// DbConexionVentana.qml — crear o cambiar una conexión a PostgreSQL o MySQL.
//
// La contraseña no se guarda en ningún archivo de Chimera: si se marca
// «Recordar», va al Administrador de credenciales de Windows. «Producción»
// abre la conexión en sólo lectura en el propio servidor.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Ventanita {
    id: ventana

    //: Al guardar: (el perfil guardado, la contraseña escrita).
    signal guardada(var perfil, string clave)

    property string _id: ""
    property string motor: "postgres"
    property bool _recordadaAntes: false
    property string _prueba: ""
    property bool _probando: false
    property bool _pruebaOk: false

    title: ventana._id ? "Conexión «" + nombre.text + "»" : "Nueva conexión"
    width: 520

    readonly property var _puertos: ({ postgres: 5432, mysql: 3306 })

    function nueva(motor) {
        ventana._id = "";
        ventana.motor = motor;
        nombre.text = "";
        servidor.text = "localhost";
        puerto.text = String(ventana._puertos[motor]);
        base.text = "";
        usuario.text = motor === "postgres" ? "postgres" : "root";
        clave.text = "";
        sinClave.checked = false;
        recordar.checked = true;
        cifrado.currentIndex = 0;
        produccion.checked = false;
        limite.valor = 0;
        ventana._recordadaAntes = false;
        ventana._prueba = "";
        ventana.open();
        servidor.forceActiveFocus();
    }
    function editar(p) {
        ventana._id = p.id;
        ventana.motor = p.motor;
        nombre.text = p.nombre;
        servidor.text = p.host;
        puerto.text = String(p.puerto);
        base.text = p.base || "";
        usuario.text = p.usuario || "";
        clave.text = "";
        sinClave.checked = !!p.sin_clave;
        ventana._recordadaAntes = !!p.recordada;
        recordar.checked = !!p.recordada || !p.sin_clave;
        cifrado.currentIndex = Math.max(0, ["preferir", "exigir", "no"].indexOf(p.ssl));
        produccion.checked = !!p.produccion;
        limite.valor = p.limite || 0;
        ventana._prueba = "";
        ventana.open();
        nombre.forceActiveFocus();
    }
    //: Rellena el formulario de una vez (sin abrirlo): lo usan las pruebas.
    function rellenar(p, contrasena) {
        ventana._id = p.id || "";
        ventana.motor = p.motor || "postgres";
        nombre.text = p.nombre || "";
        servidor.text = p.host || "";
        puerto.text = String(p.puerto || "");
        base.text = p.base || "";
        usuario.text = p.usuario || "";
        clave.text = contrasena || "";
        sinClave.checked = !!p.sin_clave;
        recordar.checked = !!contrasena;
        produccion.checked = !!p.produccion;
        limite.valor = p.limite || 0;
    }
    function _datos() {
        return { id: ventana._id, motor: ventana.motor, nombre: nombre.text, host: servidor.text,
                 puerto: puerto.text, base: base.text, usuario: usuario.text,
                 ssl: ["preferir", "exigir", "no"][cifrado.currentIndex], produccion: produccion.checked,
                 limite: limite.valor, sin_clave: sinClave.checked };
    }
    function probar() {
        ventana._probando = true;
        ventana._prueba = "Probando…";
        app.probarConexion(ventana._datos(), sinClave.checked ? "" : clave.text);
    }
    function guardar() {
        var r = app.guardarConexion(ventana._datos(), sinClave.checked ? "" : clave.text, recordar.checked);
        if (!r.ok) { ventana._prueba = r.error; ventana._pruebaOk = false; return; }
        ventana.close();
        ventana.guardada(r, clave.text);
    }

    Connections {
        target: app
        function onPruebaHecha(ok, texto) {
            if (!ventana.opened) return;
            ventana._probando = false;
            ventana._pruebaOk = ok;
            ventana._prueba = ok ? "Conecta: " + texto : texto;
        }
    }

    //: Una fila del formulario: el rótulo a la izquierda y su campo.
    component Campo: RowLayout {
        property string rotulo: ""
        default property alias contenido: hueco.data
        Layout.fillWidth: true
        spacing: 12
        Text {
            Layout.preferredWidth: 110
            text: parent.rotulo
            color: theme.ink_dim
            font.pixelSize: theme.small
            font.family: theme.ui
        }
        Item {
            id: hueco
            Layout.fillWidth: true
            Layout.preferredHeight: 30
        }
    }
    component Entrada: TextField {
        anchors.fill: parent
        color: theme.ink
        placeholderTextColor: theme.ink_faint
        selectByMouse: true
        font.family: theme.ui
        font.pixelSize: theme.body
        leftPadding: 10
        background: Rectangle {
            radius: theme.radius_small
            color: theme.background
            border.width: 1
            border.color: parent.activeFocus ? theme.accent : theme.border_strong
        }
        onAccepted: ventana.guardar()
    }

    // Motor: el elegido en bloque invertido.
    Row {
        Layout.fillWidth: true
        spacing: 6
        Repeater {
            model: [{ id: "postgres", t: "PostgreSQL" }, { id: "mysql", t: "MySQL" }]
            delegate: Rectangle {
                required property var modelData
                readonly property bool elegido: ventana.motor === modelData.id
                width: motorTexto.implicitWidth + 28
                height: 30
                radius: theme.radius_small
                color: elegido ? theme.accent : motorRaton.containsMouse ? theme.raised : "transparent"
                border.width: elegido ? 0 : 1
                border.color: theme.border_strong
                Text {
                    id: motorTexto
                    anchors.centerIn: parent
                    text: modelData.t
                    color: parent.elegido ? theme.ink_inverse : theme.ink_dim
                    font.pixelSize: theme.small
                    font.family: theme.ui
                    font.weight: Font.DemiBold
                }
                MouseArea {
                    id: motorRaton
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    enabled: !ventana._id
                    onClicked: {
                        // El puerto por defecto sigue al motor si no se había tocado.
                        if (puerto.text === String(ventana._puertos[ventana.motor])) puerto.text = String(ventana._puertos[modelData.id]);
                        ventana.motor = modelData.id;
                    }
                }
            }
        }
    }

    Campo { rotulo: "Nombre"; Entrada { id: nombre; placeholderText: "como se verá en el árbol (opcional)" } }
    Campo { rotulo: "Servidor"; Entrada { id: servidor; placeholderText: "localhost, una IP o un nombre" } }
    Campo {
        rotulo: "Puerto"
        Entrada { id: puerto; validator: IntValidator { bottom: 1; top: 65535 } }
    }
    Campo {
        rotulo: "Base de datos"
        Entrada { id: base; placeholderText: ventana.motor === "mysql" ? "obligatoria en MySQL" : "la del usuario si se deja vacía" }
    }
    Campo { rotulo: "Usuario"; Entrada { id: usuario } }
    Campo {
        rotulo: "Contraseña"
        Entrada {
            id: clave
            echoMode: TextInput.Password
            enabled: !sinClave.checked
            opacity: enabled ? 1 : 0.45
            placeholderText: sinClave.checked ? "sin contraseña"
                             : ventana._recordadaAntes ? "guardada en Windows (déjala vacía para no cambiarla)" : ""
        }
    }
    // Un servidor local de desarrollo suele no tenerla: se conecta con ella vacía y no se pregunta.
    Casilla {
        id: sinClave
        text: "Sin contraseña (el servidor no la pide)"
        onCheckedChanged: if (checked) clave.text = ""
    }
    Campo {
        rotulo: "Cifrado (TLS)"
        // Tres bloques, el elegido invertido (un ComboBox de Qt salía gris claro).
        Row {
            id: cifrado
            property int currentIndex: 0
            anchors.verticalCenter: parent.verticalCenter
            spacing: 4
            Repeater {
                model: ["Si el servidor puede", "Obligatorio", "No"]
                delegate: Rectangle {
                    required property string modelData
                    required property int index
                    readonly property bool elegido: cifrado.currentIndex === index
                    width: cifradoTexto.implicitWidth + 20
                    height: 28
                    radius: theme.radius_small
                    color: elegido ? theme.accent : cifradoRaton.containsMouse ? theme.raised : "transparent"
                    border.width: elegido ? 0 : 1
                    border.color: theme.border_strong
                    Text {
                        id: cifradoTexto
                        anchors.centerIn: parent
                        text: modelData
                        color: parent.elegido ? theme.ink_inverse : theme.ink_dim
                        font.pixelSize: theme.small
                        font.family: theme.ui
                    }
                    MouseArea {
                        id: cifradoRaton
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: cifrado.currentIndex = index
                    }
                }
            }
        }
    }
    // Lo que más puede tardar cada sentencia; pasado ese tiempo el servidor la corta.
    Campo {
        rotulo: "Tiempo máximo"
        Row {
            id: limite
            property int valor: 0
            anchors.verticalCenter: parent.verticalCenter
            spacing: 4
            Repeater {
                model: [{ s: 0, t: "Sin límite" }, { s: 30, t: "30 s" }, { s: 60, t: "1 min" },
                        { s: 300, t: "5 min" }, { s: 900, t: "15 min" }, { s: 3600, t: "1 h" }]
                delegate: Rectangle {
                    required property var modelData
                    readonly property bool elegido: limite.valor === modelData.s
                    width: limiteTexto.implicitWidth + 16
                    height: 28
                    radius: theme.radius_small
                    color: elegido ? theme.accent : limiteRaton.containsMouse ? theme.raised : "transparent"
                    border.width: elegido ? 0 : 1
                    border.color: theme.border_strong
                    Text {
                        id: limiteTexto
                        anchors.centerIn: parent
                        text: modelData.t
                        color: parent.elegido ? theme.ink_inverse : theme.ink_dim
                        font.pixelSize: theme.small
                        font.family: theme.ui
                    }
                    MouseArea {
                        id: limiteRaton
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: limite.valor = modelData.s
                    }
                }
            }
        }
    }
    Casilla {
        id: recordar
        visible: !sinClave.checked
        text: "Recordar la contraseña en este equipo (Administrador de credenciales de Windows)"
    }
    Casilla {
        id: produccion
        text: "Producción: abrir SIEMPRE en sólo lectura (lo impone el servidor)"
    }
    Text {
        Layout.fillWidth: true
        visible: ventana._prueba !== ""
        text: ventana._prueba
        wrapMode: Text.WordWrap
        color: ventana._pruebaOk || ventana._probando ? theme.ink_dim : theme.ink
        font.pixelSize: theme.small
        font.family: theme.ui
        font.weight: ventana._pruebaOk || ventana._probando ? Font.Normal : Font.DemiBold
    }

    botones: [
        IconButton { text: ventana._probando ? "Probando…" : "Probar"; enabled: !ventana._probando; onClicked: ventana.probar() },
        Item { Layout.fillWidth: true },
        IconButton { text: "Cancelar"; onClicked: ventana.close() },
        IconButton { accent: true; iconName: "database"; text: ventana._id ? "Guardar" : "Guardar y conectar"; onClicked: ventana.guardar() }
    ]
}
