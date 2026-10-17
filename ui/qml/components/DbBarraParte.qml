// DbBarraParte.qml — barra de proporción (valor sobre total) del área de bases de datos:
// nulos del Perfil, filas por tabla en Salud. Un valor pequeño pero no nulo se ve:
// nunca menos de 2 px. Sin animación de ancho: cambia al instante.
import QtQuick

Rectangle {
    id: barra
    property real valor: 0
    property real total: 0
    //: Relleno en tinta plena (ratón encima, fila elegida).
    property bool fuerte: false

    implicitHeight: 3
    radius: height / 2
    color: theme.border

    Rectangle {
        width: barra.total > 0 ? Math.min(barra.width, Math.max(barra.valor > 0 ? 2 : 0, barra.width * barra.valor / barra.total)) : 0
        height: barra.height
        radius: barra.radius
        color: barra.fuerte ? theme.ink : theme.ink_dim
    }
}
