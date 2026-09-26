// AsaVentana.qml — por dónde se agarra una `VentanaSinMarco`: el fondo de su barra.
//
// Va la primera dentro de la barra, debajo de todo lo demás: los botones y
// menús siguen recibiendo sus clics, y el hueco que queda entre ellos mueve
// la ventana, como la barra de título de Windows.
import QtQuick

Item {
    id: asa

    //: La `VentanaSinMarco` que mueve.
    property var ventana: null

    anchors.fill: parent

    // Arrastrar mueve la ventana (con el acople a los bordes de Windows);
    // doble clic maximiza o restaura.
    DragHandler {
        target: null
        onActiveChanged: {
            if (!active) return;
            if (asa.ventana._isMaximized) asa.ventana._restoreForDrag(centroid.position.x);
            asa.ventana.startSystemMove();
        }
    }
    TapHandler {
        onDoubleTapped: asa.ventana._toggleMaximized()
    }
}
