// NuevoPopup.qml — crear un archivo o una carpeta (también anidada: «modelos/usuarios») dentro del proyecto.
// Teclado: ↑↓ cambian entre archivo y carpeta, Intro crea (el archivo, además, se abre en CODE), Esc cierra.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Ventanita {
    id: root

    property string carpeta: ""
    property bool esCarpeta: false
    property string error: ""
    property string sugerenciaArchivo: "nuevo.txt"
    readonly property string sugerenciaCarpeta: "nueva_carpeta"
    signal crearPedido(string carpeta, string nombre, bool esCarpeta, bool abrir)

    //: `sugerencia` trae la extensión de los vecinos: «nuevo.py» en un proyecto de Python.
    function abrir(c, sugerencia, comoCarpeta) {
        carpeta = c;
        error = "";
        sugerenciaArchivo = sugerencia || "nuevo.txt";
        nombre.text = "";
        ponerTipo(!!comoCarpeta);
        open();
        nombre.forceActiveFocus();
    }
    //: Cambia de tipo; si el nombre era la sugerencia del otro, pone la de este.
    function ponerTipo(carpetaSi) {
        var eraSugerencia = nombre.text === "" || nombre.text === sugerenciaArchivo || nombre.text === sugerenciaCarpeta;
        esCarpeta = carpetaSi;
        if (eraSugerencia) nombre.text = carpetaSi ? sugerenciaCarpeta : sugerenciaArchivo;
        var punto = carpetaSi ? -1 : nombre.text.lastIndexOf(".");
        nombre.select(0, punto > 0 ? punto : nombre.text.length);
    }
    function crear(abrirEnCode) {
        if (nombre.text.trim() !== "") crearPedido(carpeta, nombre.text.trim(), esCarpeta, abrirEnCode && !esCarpeta);
    }

    title: "NUEVO EN  " + (carpeta === "" ? "la raíz del proyecto" : carpeta + "/")

    Row {
        spacing: 6
        Pill { label: "Archivo"; iconName: "file"; checked: !root.esCarpeta; onToggled: root.ponerTipo(false) }
        Pill { label: "Carpeta"; iconName: "folder"; checked: root.esCarpeta; onToggled: root.ponerTipo(true) }
    }

    Rectangle {
        Layout.fillWidth: true
        Layout.preferredHeight: 34
        radius: theme.radius
        color: theme.background
        border.width: 1
        border.color: root.error !== "" ? theme.danger : nombre.activeFocus ? theme.accent : theme.border_strong
        TextInput {
            id: nombre
            anchors.fill: parent
            anchors.leftMargin: 10
            anchors.rightMargin: 10
            verticalAlignment: TextInput.AlignVCenter
            color: theme.ink
            font.pixelSize: theme.body
            font.family: theme.mono
            selectByMouse: true
            selectionColor: theme.accent
            selectedTextColor: theme.ink_inverse
            clip: true
            onAccepted: root.crear(true)
            onTextChanged: root.error = ""
            Keys.onUpPressed: root.ponerTipo(!root.esCarpeta)
            Keys.onDownPressed: root.ponerTipo(!root.esCarpeta)
        }
    }

    Text {
        Layout.fillWidth: true
        text: root.error !== "" ? root.error
              : root.esCarpeta ? "Con «/» se crean varias de una vez (modelos/usuarios). Sale en la rama como bloque vacío donde soltar archivos."
              : "Intro: crear y abrirlo en CODE, sólo ese archivo."
        wrapMode: Text.WordWrap
        color: root.error !== "" ? theme.danger : theme.ink_faint
        font.pixelSize: theme.small
        font.family: theme.ui
    }
    Text {
        Layout.fillWidth: true
        visible: root.error === ""
        text: "↑↓ archivo / carpeta  ·  Intro crear  ·  Esc cerrar"
        color: theme.ink_faint
        opacity: 0.8
        font.pixelSize: theme.tiny
        font.family: theme.ui
    }

    botones: [
        Item { Layout.fillWidth: true },
        IconButton { text: "Cancelar"; onClicked: root.close() },
        IconButton { text: "Crear"; visible: !root.esCarpeta; onClicked: root.crear(false) },
        IconButton {
            iconName: root.esCarpeta ? "folder" : "code"
            accent: true
            text: root.esCarpeta ? "Crear carpeta" : "Crear y abrir en CODE"
            onClicked: root.crear(true)
        }
    ]
}
