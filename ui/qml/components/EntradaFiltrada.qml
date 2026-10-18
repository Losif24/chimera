// EntradaFiltrada.qml — `populate` de las listas que se rehacen al escribir (filtro, buscador).
//
// Cada tecla rehace la lista entera: las filas visibles arrancan al 35 % y se encienden en
// 110 ms, una tras otra cada 12 ms (como mucho 8 de retraso: ~200 ms en total). Sólo
// opacidad: no se mueve nada ni se re-maqueta. Con animaciones reducidas, de golpe.
import QtQuick

Transition {
    id: root
    SequentialAnimation {
        PropertyAction { property: "opacity"; value: theme.reducedMotion === true ? 1 : 0.35 }
        PauseAnimation { duration: theme.reducedMotion === true ? 0 : Math.min(root.ViewTransition.index, 8) * 12 }
        NumberAnimation { property: "opacity"; to: 1; duration: theme.fast; easing.type: Easing.OutCubic }
    }
}
