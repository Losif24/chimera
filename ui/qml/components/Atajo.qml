// Atajo.qml — un atajo entero con sus teclas separadas: «Ctrl+Mayús+F» → [Ctrl][Mayús][F].
import QtQuick

Row {
    property string secuencia: ""
    spacing: 3
    Repeater {
        model: parent.secuencia ? parent.secuencia.split(/\+(?!$)|\s+/).filter(function(s) { return s !== ""; }) : []
        delegate: Tecla { required property var modelData; texto: modelData }
    }
}
