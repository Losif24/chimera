// ThemedMenu.qml — un menú contextual con la piel del resto de la ventana.
//
// `Menu`/`MenuItem` de QtQuick.Controls.Basic vienen sin ningún estilo
// propio —fondo blanco, letra del sistema—, y era el menú del grafo
// (`Main.qml`) quien escribía a mano el fondo oscuro y el `MenuItem` de
// verdad. El menú del editor (`EditorPane.qml`) necesitaba exactamente lo
// mismo; en vez de una segunda copia, los dos parten de aquí.
import QtQuick
import QtQuick.Controls.Basic

Menu {
    id: root

    //: el ancho del fondo depende de lo largo del texto más largo de cada
    //: menú en concreto —"Copiar el flujo de dependencias" pide más sitio
    //: que "Renombrar símbolo…"—, así que se deja elegir en vez de fijarlo.
    property int menuWidth: 230
    property int itemHeight: 24
    //: Sitio a la izquierda para la marca de los interruptores (`checkable`),
    //: para que todas las entradas del menú empiecen a la misma altura.
    property bool checkColumn: false
    //: Menú que flota sobre el contenido: sombra en capas bajo el borde (elevación, no estructura).
    property bool elevated: false

    topPadding: 3
    bottomPadding: 3
    overlap: 4

    //: Aparece y se va con un fundido de opacidad (sin moverse); la salida, más corta (~80 ms)
    //: para que elegir una entrada y ver su efecto no espere al menú.
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: theme.fast } }
    exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: Math.round(theme.fast * 0.7) } }

    background: Item {
        implicitWidth: root.menuWidth
        // Dos capas translúcidas (cerca y lejos); el borde de abajo sigue dibujando el canto.
        Rectangle {
            visible: root.elevated
            x: -1; y: 1; width: parent.width + 2; height: parent.height + 2
            radius: theme.radius + 1
            color: "#33000000"
        }
        Rectangle {
            visible: root.elevated
            x: -3; y: 4; width: parent.width + 6; height: parent.height + 6
            radius: theme.radius + 3
            color: "#1a000000"
        }
        Rectangle {
            anchors.fill: parent
            color: theme.overlay
            radius: theme.radius
            border.width: 1
            border.color: theme.border_strong
        }
    }

    // Sólo lo usan las entradas que llegan como `Action` o como submenú. El
    // atajo (`action.hint`) se dice, no se registra: el de verdad ya es un
    // `Shortcut` de la ventana, y dos iguales se anulan entre sí.
    delegate: ThemedMenuItem {
        implicitHeight: root.itemHeight
        checkColumn: root.checkColumn
    }
}
