// ConfirmarPopup.qml — una pregunta antes de algo que cuesta deshacer (mandar a la Papelera); Intro acepta.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Ventanita {
    id: root

    property string mensaje: ""
    property string detalle: ""
    property string boton: "Aceptar"
    property string icono: ""
    property var alAceptar: null

    function preguntar(titulo, texto, extra, textoBoton, iconoBoton, accion) {
        title = titulo;
        mensaje = texto;
        detalle = extra;
        boton = textoBoton;
        icono = iconoBoton;
        alAceptar = accion;
        open();
        teclas.forceActiveFocus();
    }
    function aceptar() {
        var accion = root.alAceptar;
        root.close();
        if (accion) accion();
    }

    width: 440

    // Intro acepta y Esc cancela, sin tener que ir al ratón.
    Item {
        id: teclas
        focus: true
        Layout.preferredHeight: 0
        Keys.onReturnPressed: root.aceptar()
        Keys.onEnterPressed: root.aceptar()
    }

    Text {
        Layout.fillWidth: true
        text: root.mensaje
        textFormat: Text.StyledText
        wrapMode: Text.WordWrap
        color: theme.ink
        font.pixelSize: theme.body
        font.family: theme.ui
    }
    Text {
        Layout.fillWidth: true
        visible: root.detalle !== ""
        text: root.detalle
        textFormat: Text.StyledText
        wrapMode: Text.WordWrap
        color: theme.ink_dim
        font.pixelSize: theme.small
        font.family: theme.ui
    }

    botones: [
        Item { Layout.fillWidth: true },
        IconButton { text: "Cancelar"; onClicked: root.close() },
        IconButton {
            iconName: root.icono
            accent: true
            text: root.boton + "  (Intro)"
            onClicked: root.aceptar()
        }
    ]
}
