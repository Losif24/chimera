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

    topPadding: 3
    bottomPadding: 3
    overlap: 4

    //: Sólo aparece con un fundido corto de opacidad (sin moverse); al cerrarse, de golpe.
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: theme.fast } }

    background: Rectangle {
        implicitWidth: root.menuWidth
        color: theme.overlay
        radius: theme.radius
        border.width: 1
        border.color: theme.border_strong
    }

    // Sólo lo usan las entradas que llegan como `Action` o como submenú. El
    // atajo (`action.hint`) se dice, no se registra: el de verdad ya es un
    // `Shortcut` de la ventana, y dos iguales se anulan entre sí.
    delegate: ThemedMenuItem {
        implicitHeight: root.itemHeight
        checkColumn: root.checkColumn
    }
}
