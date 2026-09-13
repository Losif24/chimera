// IconButton.qml — el botón de la interfaz.  Icono, texto opcional y estados.
//
// Un solo componente para todos los botones de la ventana.  Cuando cada botón
// se dibujaba por su cuenta, la mitad tenía el borde de un gris y la otra mitad
// de otro, y al pasar el ratón unos se aclaraban y otros no.
//
// El ancho NO se calcula aquí.  `Button` ya sabe hacerlo —contenido más
// márgenes, o el fondo si es más grande—, y escribir esa cuenta a mano obliga a
// leer el ancho del contenido antes de que exista: Qt lo resuelve como
// «indefinido» y suelta un aviso por cada botón de la ventana.  El mínimo de los
// botones que sólo llevan icono sale del fondo, que es donde de verdad vive.
import QtQuick
import QtQuick.Controls.Basic

Button {
    id: control

    property string iconName: ""
    property bool accent: false        // el que lleva la acción principal
    property bool danger: false
    property bool active: false        // un interruptor encendido
    property int iconSize: 15
    property string tip: ""
    //: Sólo para el botón al que un layout le puede dar menos ancho del que
    //: pide —hoy uno: «Fijar conexión», con `Layout.fillWidth`—.  Ver abajo,
    //: junto al `width` del texto, por qué no puede estar siempre puesto.
    property bool elideText: false
    //: Interruptor encendido sin marco —icono ámbar y fondo suave—: en la
    //: banda de pestañas del editor, tres cajas ámbar seguidas pesaban más que
    //: la propia pestaña abierta.
    property bool quiet: false

    hoverEnabled: true
    padding: 0
    leftPadding: text ? 12 : 8
    rightPadding: text ? 12 : 8

    readonly property color edge: danger ? theme.danger
                                : (accent || active) ? theme.accent
                                : (hovered ? theme.border_strong : theme.border)
    readonly property color ink: !enabled ? theme.ink_faint
                               : danger ? theme.danger
                               : (accent || active) ? theme.accent
                               : (hovered ? theme.ink : theme.ink_dim)

    // Un botón que sólo lleva icono no necesita marco para leerse como
    // botón: el icono ya lo dice.  Con veinte de ellos en la misma fila —la
    // cabecera del editor los tiene— veinte marcos siempre encendidos son
    // veinte cajas compitiendo entre sí, y la barra entera se lee como una
    // rejilla en vez de como herramientas.  El marco vuelve en cuanto hay
    // algo que señalar: el ratón encima, el interruptor encendido
    // (`active`), la acción principal (`accent`), la peligrosa (`danger`) o
    // el botón que además lleva texto —ése sí es de los de pulsar, no una
    // herramienta de barra—.
    readonly property bool chromed: text !== "" || accent || danger || (active && !quiet)
                                    || hovered || down

    background: Rectangle {
        implicitWidth: 30
        implicitHeight: 30
        radius: theme.radius
        color: control.down ? theme.background
             : (control.active && !control.quiet) ? theme.accent_soft
             : control.hovered ? theme.raised
             : control.chromed ? theme.surface : "transparent"
        // La acción principal lleva los dos colores de Chimera, no sólo el
        // ámbar: es el único sitio de la ventana donde conviene que se note
        // que son dos —el resto de la interfaz se queda con `accent` solo.
        gradient: (control.accent && !control.down) ? accentWash : null
        border.width: control.chromed ? 1 : 0
        border.color: control.edge
        opacity: control.enabled ? 1 : 0.45
        // Un punto de hundimiento al pulsar: sin marco de por medio, es lo
        // único que queda para que el clic se note en el propio botón y no
        // sólo en lo que el clic acaba haciendo.
        scale: control.down ? 0.93 : 1.0
        Behavior on scale { NumberAnimation { duration: theme.fast; easing.type: Easing.OutQuad } }
        Behavior on color { ColorAnimation { duration: theme.fast } }
        Behavior on border.color { ColorAnimation { duration: theme.fast } }

        Gradient {
            id: accentWash
            orientation: Gradient.Horizontal
            GradientStop {
                position: 0.0
                color: Qt.rgba(theme.accent_alt.r, theme.accent_alt.g, theme.accent_alt.b,
                               control.hovered ? 0.55 : 0.40)
            }
            GradientStop {
                position: 1.0
                color: Qt.rgba(theme.accent.r, theme.accent.g, theme.accent.b,
                               control.hovered ? 0.55 : 0.40)
            }
        }
    }

    contentItem: Row {
        id: contentRow
        spacing: (control.text && control.iconName) ? 7 : 0

        Icon {
            id: icon
            name: control.iconName
            tint: control.ink
            size: control.iconSize
            anchors.verticalCenter: parent.verticalCenter
            visible: control.iconName !== ""
        }
        Text {
            text: control.text
            color: control.ink
            font.pixelSize: theme.body
            font.weight: control.accent ? Font.DemiBold : Font.Normal
            font.family: theme.ui
            anchors.verticalCenter: parent.verticalCenter
            visible: control.text !== ""
            // **El texto desaparecía.**  Este ancho salía de
            // `control.availableWidth`, que sale del ancho del botón, que sale
            // del ancho de su contenido, que sale de este mismo ancho: un
            // círculo.  Qt lo rompe por donde puede —dando cero— y el
            // resultado era que «Guardar» llevaba desde siempre sin su
            // palabra, con el icono solo.  Justo el botón de la acción
            // principal del editor.
            //
            // Un botón que se coloca por su tamaño natural no necesita
            // recorte ninguno: se le da su `implicitWidth` y el círculo
            // desaparece.  El recorte se queda para el único que sí puede
            // recibir menos ancho del que pide —el que lleva
            // `Layout.fillWidth`—, y ése lo pide con `elideText: true`; ahí no
            // hay círculo porque `control.width` lo fija el layout, no el
            // contenido.
            elide: Text.ElideRight
            width: control.elideText
                 ? Math.max(0, control.width - control.leftPadding
                            - control.rightPadding
                            - (icon.visible ? icon.width + contentRow.spacing : 0))
                 : implicitWidth
            Behavior on color { ColorAnimation { duration: theme.fast } }
        }
    }

    ToolTip.visible: hovered && (tip !== "" || text === "")
    ToolTip.delay: 500
    ToolTip.text: tip || text
}
