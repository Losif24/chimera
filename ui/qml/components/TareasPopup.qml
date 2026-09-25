// TareasPopup.qml — cómo se compila y se ejecuta ESTE proyecto (ver `ui/tareas.py`).
// Dos comandos de cmd, la carpeta donde corren y si ejecutar compila antes; vienen rellenos con
// lo que se deduce del proyecto la primera vez. Se guardan en las preferencias, no en el repo.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Ventanita {
    id: root

    property string raiz: ""
    //: Lo que se pidió al abrir («compilar», «ejecutar» o nada): se hace al guardar.
    property string accion: ""
    property var sugerido: ({})
    property bool compilarAntes: false
    //: Los textos de los atajos ({compilar, ejecutar}), los pone quien abre la ventanita.
    property var atajos: ({})
    signal guardarPedido(var datos, string luego)

    function abrir(raizProyecto, pedido) {
        raiz = raizProyecto;
        accion = pedido || "";
        var t = app.tareasProyecto(raiz, true);
        sugerido = t.sugerido || {};
        campoCompilar.text = t.guardado ? (t.compilar || "") : (sugerido.compilar || "");
        campoEjecutar.text = t.guardado ? (t.ejecutar || "") : (sugerido.ejecutar || "");
        campoCarpeta.text = t.carpeta || "";
        compilarAntes = t.guardado ? !!t.compilarAntes : false;
        open();
        campoCompilar.enfocar();
    }
    function usarSugerencia() {
        campoCompilar.text = sugerido.compilar || "";
        campoEjecutar.text = sugerido.ejecutar || "";
    }
    function guardar(luego) {
        guardarPedido({compilar: campoCompilar.text, ejecutar: campoEjecutar.text,
                       carpeta: campoCarpeta.text, compilarAntes: root.compilarAntes}, luego);
        close();
    }

    width: 640
    title: "COMPILAR Y EJECUTAR  ·  " + root.raiz.replace(/[\\/]+$/, "").split(/[\\/]/).pop()

    //: Una fila: etiqueta arriba y el comando, en monoespaciada.
    component Campo: ColumnLayout {
        id: campo
        property string etiqueta: ""
        property string ayuda: ""
        property alias text: entrada.text
        function enfocar() { entrada.forceActiveFocus(); entrada.selectAll(); }
        Layout.fillWidth: true
        spacing: 4
        Text {
            text: campo.etiqueta
            color: theme.ink_dim
            font.pixelSize: theme.small
            font.family: theme.ui
        }
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 32
            radius: theme.radius
            color: theme.background
            border.width: 1
            border.color: entrada.activeFocus ? theme.accent : theme.border_strong
            TextInput {
                id: entrada
                anchors.fill: parent
                anchors.leftMargin: 10
                anchors.rightMargin: 10
                verticalAlignment: TextInput.AlignVCenter
                color: theme.ink
                font.pixelSize: theme.small
                font.family: theme.mono
                selectByMouse: true
                selectionColor: theme.accent
                selectedTextColor: theme.ink_inverse
                clip: true
                onAccepted: root.guardar(root.accion)
                Text {
                    visible: entrada.text === "" && !entrada.activeFocus
                    anchors.verticalCenter: parent.verticalCenter
                    text: campo.ayuda
                    color: theme.ink_faint
                    font: entrada.font
                }
            }
        }
    }

    Campo {
        id: campoCompilar
        etiqueta: "Compilar" + (root.atajos.compilar ? "  ·  " + root.atajos.compilar : "")
        ayuda: "p. ej.  call \"Commands\\build_release.bat\"   o   cmake --build build"
    }
    Campo {
        id: campoEjecutar
        etiqueta: "Ejecutar" + (root.atajos.ejecutar ? "  ·  " + root.atajos.ejecutar : "")
                  + "  (y F5 fuera de un archivo de Python)"
        ayuda: "p. ej.  \"x64\\Release\\MiApp.exe\"   o   npm start"
    }
    Campo {
        id: campoCarpeta
        etiqueta: "Carpeta donde corren"
        ayuda: "vacío: la raíz del proyecto"
    }
    Row {
        spacing: 6
        Pill {
            label: "Compilar antes de ejecutar"
            iconName: root.compilarAntes ? "check" : ""
            checked: root.compilarAntes
            onToggled: root.compilarAntes = !root.compilarAntes
        }
    }
    Text {
        Layout.fillWidth: true
        visible: !!root.sugerido.motivo
        textFormat: Text.StyledText
        text: "Deducido de " + (root.sugerido.motivo || "") + ".  <u>Usar lo deducido</u>"
        wrapMode: Text.WordWrap
        color: sugerenciaMouse.containsMouse ? theme.ink : theme.ink_faint
        font.pixelSize: theme.small
        font.family: theme.ui
        MouseArea {
            id: sugerenciaMouse
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: root.usarSugerencia()
        }
    }
    Text {
        Layout.fillWidth: true
        text: "Corren como en cmd: comillas, &&, %VARIABLES%. La salida va a la terminal y, si falla, "
              + "los errores al panel de abajo, con clic para ir a la línea. Se guardan en las "
              + "preferencias de Chimera, no en el proyecto."
        wrapMode: Text.WordWrap
        color: theme.ink_faint
        opacity: 0.8
        font.pixelSize: theme.tiny
        font.family: theme.ui
    }

    botones: [
        Item { Layout.fillWidth: true },
        IconButton { text: "Cancelar"; onClicked: root.close() },
        IconButton { text: "Guardar"; visible: root.accion !== ""; onClicked: root.guardar("") },
        IconButton {
            accent: true
            iconName: root.accion === "compilar" ? "build" : root.accion === "ejecutar" ? "run" : "save"
            text: root.accion === "compilar" ? "Guardar y compilar"
                  : root.accion === "ejecutar" ? "Guardar y ejecutar" : "Guardar"
            onClicked: root.guardar(root.accion)
        }
    ]
}
