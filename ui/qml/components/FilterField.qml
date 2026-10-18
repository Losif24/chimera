// FilterField.qml — el buscador.  Con lupa, con botón de limpiar y con atajo.
import QtQuick
import QtQuick.Controls.Basic

Rectangle {
    id: field

    property alias text: input.text
    property string placeholder: "buscar…"
    property string shortcutHint: ""
    //: Más bajo y con letra de lista: el del árbol de CODE.
    property bool compact: false
    //: Esc borra lo escrito y, vacío, suelta el campo (en vez de llegar a los atajos de la ventana).
    property bool escLimpia: false
    signal accepted()
    //: Con `flechas`, ↑ / ↓ con el cursor dentro avisan para mover una selección (−1 / +1).
    property bool flechas: false
    signal navegar(int paso)
    signal soltado()

    implicitHeight: compact ? 24 : (theme.field_h || 32)
    radius: compact ? theme.radius_small + 1 : theme.radius
    color: theme.background
    border.width: 1
    border.color: input.activeFocus ? theme.accent
                : fieldHover.hovered ? theme.border_strong : theme.border
    Behavior on border.color { ColorAnimation { duration: theme.fast } }

    // El puntero de texto en TODO el recuadro, no sólo sobre las letras ya
    // escritas: el `TextInput` de dentro sólo ocupa el hueco entre la lupa
    // y el aspa, así que sin esto el puntero cambiaba a mitad de camino y
    // los bordes del campo se sentían como si no fueran parte de él.  El
    // aspa de limpiar, que se declara más abajo y queda por encima, sigue
    // poniendo su manita: gana el hijo de más arriba, no el padre.
    HoverHandler {
        id: fieldHover
        cursorShape: Qt.IBeamCursor
    }

    function focusInput() { input.forceActiveFocus(); input.selectAll(); }
    function clear() { input.text = ""; }

    Icon {
        id: glass
        name: "search"
        size: field.compact ? 12 : 15
        tint: input.activeFocus ? theme.accent : theme.ink_faint
        anchors.left: parent.left
        anchors.leftMargin: field.compact ? 7 : 9
        anchors.verticalCenter: parent.verticalCenter
    }

    TextInput {
        id: input
        anchors.left: glass.right
        anchors.leftMargin: field.compact ? 6 : 8
        anchors.right: trailing.left
        anchors.rightMargin: 6
        anchors.verticalCenter: parent.verticalCenter
        color: theme.ink
        font.pixelSize: field.compact ? theme.small : theme.body
        font.family: theme.ui
        selectByMouse: true
        selectionColor: theme.accent
        selectedTextColor: theme.ink_inverse
        clip: true
        onAccepted: field.accepted()
        Keys.onUpPressed: function(event) {
            if (field.flechas) field.navegar(-1); else event.accepted = false;
        }
        Keys.onDownPressed: function(event) {
            if (field.flechas) field.navegar(1); else event.accepted = false;
        }
        Keys.onShortcutOverride: function(event) {
            if (field.escLimpia && event.key === Qt.Key_Escape) event.accepted = true;
        }
        Keys.onEscapePressed: function(event) {
            if (!field.escLimpia) { event.accepted = false; return; }
            if (input.text !== "") input.text = "";
            else { input.focus = false; field.soltado(); }
        }

        Text {
            anchors.fill: parent
            verticalAlignment: Text.AlignVCenter
            text: field.placeholder
            color: theme.ink_faint
            font: input.font
            visible: input.text === "" && !input.activeFocus
        }
    }

    Item {
        id: trailing
        anchors.right: parent.right
        anchors.rightMargin: 7
        anchors.verticalCenter: parent.verticalCenter
        width: 22
        height: 22

        Text {
            anchors.centerIn: parent
            text: field.shortcutHint
            color: theme.ink_faint
            font.pixelSize: theme.tiny
            font.family: theme.mono
            visible: input.text === "" && field.shortcutHint !== ""
        }
        Icon {
            anchors.centerIn: parent
            name: "close"
            size: field.compact ? 10 : 13
            //: Vaciar el filtro no es peligroso: al pasar se aclara, sin rojo.
            tint: clearMouse.containsMouse ? theme.ink : theme.ink_faint
            visible: input.text !== ""
        }
        MouseArea {
            id: clearMouse
            anchors.fill: parent
            hoverEnabled: true
            enabled: input.text !== ""
            cursorShape: Qt.PointingHandCursor
            onClicked: field.clear()
        }
    }
}
