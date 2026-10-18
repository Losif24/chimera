// AtajosDialog.qml — cambiar cualquier atajo de CODE y que se quede guardado.
//
// Lista las acciones de `ui/atajos.py` por grupos; «Cambiar» escucha la
// siguiente combinación de teclas (Esc cancela). Si esa combinación ya era de
// otra acción, se le quita a la otra y se avisa. Todo se guarda al momento.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Popup {
    id: root
    anchors.centerIn: Overlay.overlay
    width: Math.min(640, (parent ? parent.width : 800) - 60)
    height: Math.min(620, (parent ? parent.height : 700) - 60)
    modal: true
    padding: theme.space_4
    //: Como las ventanitas: fundido y crecer del 97 % al entrar, salida más corta.
    Overlay.modal: Rectangle { color: Qt.rgba(0, 0, 0, 0.5) }
    enter: Transition { ParallelAnimation {
        NumberAnimation { property: "opacity"; from: 0; to: 1; duration: theme.normal; easing.type: Easing.OutCubic }
        NumberAnimation { property: "scale"; from: theme.reducedMotion === true ? 1 : 0.97; to: 1; duration: theme.normal; easing.type: Easing.OutCubic }
    } }
    exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: theme.fast } }
    background: Rectangle {
        color: theme.overlay
        radius: theme.radius
        border.width: 1
        border.color: theme.border_strong
    }

    property var acciones: []
    //: La acción que está esperando teclas, o "".
    property string escuchando: ""
    property string aviso: ""

    function abrir() {
        root.recargar();
        root.escuchando = "";
        root.aviso = "";
        filtro.text = "";
        root.open();
        filtro.forceActiveFocus();
    }
    function recargar() { root.acciones = app.listaAtajos(); }
    function _texto(secuencias) {
        if (!secuencias || !secuencias.length) return "—";
        return secuencias.join("   ·   ").replace(/Shift/g, "Mayús");
    }
    readonly property var visibles: {
        var q = filtro.text.trim().toLowerCase();
        return root.acciones.filter(function(a) {
            return !q || (a.etiqueta + " " + a.grupo + " " + a.secuencias.join(" ")).toLowerCase().indexOf(q) >= 0;
        });
    }

    contentItem: ColumnLayout {
        spacing: theme.space_3

        RowLayout {
            Layout.fillWidth: true
            Text {
                text: "Atajos de teclado"
                color: theme.ink
                font.pixelSize: theme.large
                font.family: theme.ui
                font.weight: Font.DemiBold
                Layout.fillWidth: true
            }
            IconButton {
                text: "Restablecer todos"
                onClicked: { app.restablecerAtajo(""); root.recargar(); root.aviso = "Todos los atajos vuelven a los de fábrica."; }
            }
        }

        TextField {
            id: filtro
            Layout.fillWidth: true
            placeholderText: "Buscar una acción o una tecla…"
            color: theme.ink
            placeholderTextColor: theme.ink_faint
            font.pixelSize: theme.body
            font.family: theme.ui
            background: Rectangle {
                implicitHeight: 32
                color: theme.surface
                radius: theme.radius_small
                border.width: 1
                border.color: filtro.activeFocus ? theme.accent : theme.border
            }
        }

        Text {
            visible: root.aviso !== ""
            Layout.fillWidth: true
            text: root.aviso
            color: theme.accent
            wrapMode: Text.WordWrap
            font.pixelSize: theme.small
            font.family: theme.ui
        }

        ListView {
            id: lista
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 2
            model: root.visibles
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ThinScrollBar {}
            delegate: Column {
                id: fila
                required property var modelData
                required property int index
                readonly property bool escucha: root.escuchando === modelData.id
                readonly property bool abreGrupo: index === 0 || root.visibles[index - 1].grupo !== modelData.grupo
                width: lista.width - 8
                Text {
                    visible: fila.abreGrupo
                    text: fila.modelData.grupo.toUpperCase()
                    color: theme.ink_faint
                    topPadding: fila.index === 0 ? 0 : theme.space_3
                    bottomPadding: theme.space_1
                    font.pixelSize: theme.tiny
                    font.family: theme.ui
                    font.weight: Font.DemiBold
                    font.letterSpacing: 1
                }
                Rectangle {
                width: parent.width
                height: 34
                radius: theme.radius_small
                color: fila.escucha ? theme.accent_soft : (filaRaton.containsMouse ? theme.raised : "transparent")
                MouseArea { id: filaRaton; anchors.fill: parent; hoverEnabled: true }
                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: theme.space_2
                    anchors.rightMargin: theme.space_1
                    spacing: theme.space_2
                    Text {
                        Layout.fillWidth: true
                        text: fila.modelData.etiqueta + (fila.modelData.cambiado ? "  ·  cambiado" : "")
                        color: theme.ink
                        elide: Text.ElideRight
                        font.pixelSize: theme.body
                        font.family: theme.ui
                    }
                    Text {
                        text: fila.escucha ? "Pulsa la combinación…  (Esc cancela)" : root._texto(fila.modelData.secuencias)
                        color: fila.escucha ? theme.accent : theme.ink_dim
                        font.pixelSize: theme.small
                        font.family: theme.mono
                    }
                    IconButton {
                        text: fila.escucha ? "Cancelar" : "Cambiar"
                        implicitHeight: 26
                        onClicked: {
                            root.escuchando = fila.escucha ? "" : fila.modelData.id;
                            if (root.escuchando) capturador.forceActiveFocus();
                        }
                    }
                    IconButton {
                        visible: fila.modelData.cambiado
                        iconName: "refresh"
                        tip: "Volver al de fábrica (" + root._texto(fila.modelData.fabrica) + ")"
                        implicitHeight: 26
                        onClicked: { app.restablecerAtajo(fila.modelData.id); root.recargar(); }
                    }
                }
                }
            }
        }
    }

    // Recoge la combinación: sólo las teclas con algo más que un modificador.
    Item {
        id: capturador
        focus: root.escuchando !== ""
        Keys.onShortcutOverride: function(event) { event.accepted = root.escuchando !== ""; }
        Keys.onPressed: function(event) {
            if (root.escuchando === "") return;
            event.accepted = true;
            var k = event.key;
            if (k === Qt.Key_Escape) { root.escuchando = ""; return; }
            if (k === Qt.Key_Control || k === Qt.Key_Shift || k === Qt.Key_Alt || k === Qt.Key_Meta
                    || k === Qt.Key_AltGr || k === 0 || k === Qt.Key_unknown)
                return;
            var texto = app.textoTecla(k, event.modifiers);
            if (!texto) return;
            var accion = root.escuchando;
            root.escuchando = "";
            var quitada = app.cambiarAtajo(accion, texto);
            root.aviso = texto.replace(/Shift/g, "Mayús") + " guardado."
                         + (quitada ? "  Se lo he quitado a «" + quitada + "»." : "");
            root.recargar();
        }
    }
}
