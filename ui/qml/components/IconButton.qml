// IconButton.qml — el botón de la interfaz: icono, texto opcional y estados, uno solo para todos.
// El ancho lo calcula `Button`; escribirlo a mano leía el contenido antes de existir.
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
    //: Sólo para el botón al que un layout puede dar menos ancho del que pide («Fijar conexión»).
    property bool elideText: false
    //: Interruptor encendido sin marco: icono de acento y fondo suave (pestañas del editor).
    property bool quiet: false

    hoverEnabled: true
    padding: 0
    leftPadding: text ? 12 : 8
    rightPadding: text ? 12 : 8

    //: Con `theme.invert`, lo principal y lo encendido son un bloque macizo de acento con tinta inversa.
    readonly property bool solid: theme.invert === true && !danger && (accent || (active && !quiet))
    //: En blanco y negro lo peligroso no va en rojo: se reconoce porque pide confirmación antes.
    readonly property bool rojo: danger && theme.invert !== true

    readonly property color edge: rojo ? theme.danger
                                : danger ? (hovered ? theme.ink_dim : theme.border_strong)
                                : (accent || active) ? theme.accent
                                : (hovered ? theme.border_strong : theme.border)
    readonly property color ink: !enabled ? theme.ink_faint
                               : solid ? theme.ink_inverse
                               : rojo ? theme.danger
                               : (accent || active) ? theme.accent
                               : (hovered ? theme.ink : theme.ink_dim)

    // Sólo icono = sin marco hasta que haya algo que señalar: veinte marcos seguidos son una rejilla.
    readonly property bool chromed: text !== "" || accent || danger || (active && !quiet)
                                    || hovered || down

    background: Rectangle {
        implicitWidth: theme.control_h || 30
        implicitHeight: theme.control_h || 30
        radius: theme.radius
        color: control.solid ? (control.down ? Qt.darker(theme.accent, 1.25)
                                : control.hovered ? Qt.darker(theme.accent, 1.1) : theme.accent)
             : control.down ? theme.background
             : (control.active && !control.quiet) ? theme.accent_soft
             : control.hovered ? theme.raised
             : control.chromed ? theme.surface : "transparent"
        // Sin invertir (CODE), la acción principal conserva su degradado de dos tonos.
        gradient: (control.accent && !control.down && !control.solid) ? accentWash : null
        //: Con el foco del teclado, un marco de 2 px que se ve sobre cualquier fondo (en el bloque
        //: macizo, de la tinta inversa); con el ratón no sale.
        border.width: control.visualFocus ? 2 : (control.chromed && !control.solid ? 1 : 0)
        border.color: control.visualFocus ? (control.solid ? theme.ink_inverse : theme.ink) : control.edge
        opacity: control.enabled ? 1 : 0.45
        // Un punto de hundimiento al pulsar: el clic se nota en el propio botón. Nunca desactivado;
        // con animaciones reducidas queda el cambio de fondo, que no se mueve.
        scale: (control.down && control.enabled && theme.reducedMotion !== true) ? 0.96 : 1.0
        Behavior on scale { NumberAnimation { duration: 150; easing.type: Easing.OutQuad } }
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

        IconoFundido {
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
            // Ancho natural salvo con `elideText`: atarlo a `availableWidth` era un círculo que lo dejaba en cero.
            elide: Text.ElideRight
            width: control.elideText
                 ? Math.max(0, control.width - control.leftPadding - control.rightPadding
                            - (icon.visible ? icon.width + contentRow.spacing : 0))
                 : implicitWidth
            Behavior on color { ColorAnimation { duration: theme.fast } }
        }
    }

    //: Los de sólo icono se anuncian con su ayuda, sin el atajo entre paréntesis.
    Accessible.name: text !== "" ? text : (tip !== "" ? tip.replace(/\s+\(.*\)$/, "") : iconName)
    Accessible.description: tip
    ToolTip.visible: hovered && (tip !== "" || text === "")
    ToolTip.delay: 500
    ToolTip.text: tip || text
}
