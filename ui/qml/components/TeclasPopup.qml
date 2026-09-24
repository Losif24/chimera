// TeclasPopup.qml — la chuleta de teclado de ANÁLISIS (F1): todo lo que se hace con el ratón, también sin él.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Ventanita {
    id: root

    readonly property var grupos: [
        { titulo: "MOVERSE", teclas: [
            ["← ↑ → ↓", "al archivo más cercano en esa dirección"],
            ["/  ·  Ctrl+F", "buscar; ↑↓ recorren resultados, Intro vuelve al mapa"],
            ["Alt+← / Alt+→", "atrás / adelante en lo visitado"],
            ["1 … 7", "cambiar de vista"],
            ["F  ·  + / −  ·  F11", "encajar, acercar/alejar, pantalla completa"],
            ["L", "cómo se lee: qué es cada color y cada línea"] ] },
        { titulo: "EL ARCHIVO ELEGIDO", teclas: [
            ["Intro", "abrirlo en CODE con el proyecto"],
            ["Ctrl+E", "modificarlo en CODE, sólo ese archivo"],
            ["Menú  ·  Mayús+F10", "todas sus acciones"],
            ["F2", "renombrar (Intro guarda, Esc cancela)"],
            ["I", "ficha: descripción y motivo"],
            ["Ctrl+P", "anclar sus conexiones"] ] },
        { titulo: "ORGANIZAR", teclas: [
            ["Ctrl+X  →  Ctrl+V", "cortar y pegar en la carpeta del archivo elegido"],
            ["Ctrl+M", "mover (escribe una ruta nueva para crearla)"],
            ["Ctrl+N  ·  Ctrl+Mayús+N", "archivo nuevo · carpeta nueva"],
            ["Ctrl+D", "duplicar"],
            ["Supr", "a la Papelera (pregunta antes)"],
            ["mantener pulsado", "llevarlo con el ratón a otra carpeta"] ] }
    ]

    title: "TECLADO"
    width: 560

    Repeater {
        model: root.grupos
        ColumnLayout {
            required property var modelData
            Layout.fillWidth: true
            spacing: 4
            Text {
                text: modelData.titulo
                color: theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.ui
                font.weight: Font.DemiBold
                font.letterSpacing: 1.1
            }
            Repeater {
                model: modelData.teclas
                RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: 12
                    Rectangle {
                        Layout.preferredWidth: 170
                        Layout.preferredHeight: 22
                        radius: theme.radius_small
                        color: theme.raised
                        border.width: 1
                        border.color: theme.border_strong
                        Text {
                            anchors.centerIn: parent
                            text: modelData[0]
                            color: theme.ink
                            font.pixelSize: theme.small
                            font.family: theme.mono
                        }
                    }
                    Text {
                        Layout.fillWidth: true
                        text: modelData[1]
                        color: theme.ink_dim
                        font.pixelSize: theme.small
                        font.family: theme.ui
                        elide: Text.ElideRight
                    }
                }
            }
        }
    }

    botones: [
        Item { Layout.fillWidth: true },
        IconButton { text: "Cerrar  (Esc)"; onClicked: root.close() }
    ]
}
