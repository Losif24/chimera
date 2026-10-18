// InspectorCard.qml — la ficha del archivo señalado: se lee de un vistazo y se trabaja desde ella.
// Clic: acciones (copiar ruta, renombrar, mover, abrir sólo ese archivo en CODE…); F2 renombra aquí mismo.
import QtQuick
import QtQuick.Layouts

Rectangle {
    id: card

    property var info: ({})
    property bool expanded: false
    property bool renaming: false
    property string error: ""
    property int importadores: 0
    //: Escondida sin perder lo que enseña (mientras se arrastra un archivo por el mapa).
    property bool oculta: false
    //: El archivo cortado (Ctrl+X): si es este, la ficha lo dice.
    property string cortado: ""
    readonly property bool hovered: sobre.hovered || nombreEditor.activeFocus
    readonly property bool hasInfo: info && info.path !== undefined
    readonly property bool hasDetail: hasInfo && (info.doc !== "" || info.proof !== "")

    signal toggleRequested()
    signal menuRequested(real x, real y)
    signal renameConfirmed(string nombre)

    //: Cambia el nombre por un campo editable, con la parte sin extensión ya seleccionada.
    function empezarRenombre() {
        if (!hasInfo) return;
        error = "";
        importadores = app.fileImpact(info.path).usedBy;
        renaming = true;
        nombreEditor.text = info.name;
        nombreEditor.forceActiveFocus();
        var punto = info.name.lastIndexOf(".");
        nombreEditor.select(0, punto > 0 ? punto : info.name.length);
    }
    function terminarRenombre() { renaming = false; error = ""; }

    width: Math.max(250, Math.min(380, column.implicitWidth + 24))
    height: column.implicitHeight + 16
    radius: theme.radius
    color: Qt.alpha(theme.overlay, 0.97)
    border.width: 1
    border.color: renaming ? theme.accent : sobre.hovered ? theme.ink_faint : theme.border_strong
    opacity: hasInfo && !oculta ? 1 : 0
    visible: opacity > 0.01
    onInfoChanged: if (renaming && (!hasInfo)) terminarRenombre()

    Behavior on opacity { NumberAnimation { duration: theme.fast } }
    Behavior on height { NumberAnimation { duration: theme.fast; easing.type: Easing.OutCubic } }
    Behavior on border.color { ColorAnimation { duration: theme.fast } }
    //: Al aparecer sube 4 px a la vez que el fundido; flota sobre el mapa: sombra en dos capas.
    transform: Translate {
        y: card.hasInfo && !card.oculta || theme.reducedMotion === true ? 0 : 4
        Behavior on y { NumberAnimation { duration: theme.fast; easing.type: Easing.OutCubic } }
    }
    Rectangle { z: -1; x: -1; y: 1; width: parent.width + 2; height: parent.height + 2; radius: parent.radius + 1; color: "#33000000" }
    Rectangle { z: -2; x: -3; y: 4; width: parent.width + 6; height: parent.height + 6; radius: parent.radius + 3; color: "#1a000000" }

    // Pasivo: sabe si el ratón está encima aunque esté sobre uno de los botones de dentro.
    HoverHandler { id: sobre }

    // Toda la ficha es un botón: un clic abre las acciones del archivo.
    MouseArea {
        id: raton
        anchors.fill: parent
        hoverEnabled: true
        enabled: !card.renaming
        cursorShape: Qt.PointingHandCursor
        onClicked: function(mouse) { card.menuRequested(mouse.x, mouse.y); }
    }

    Rectangle {
        width: 3
        height: parent.height - 14
        radius: 1.5
        anchors.verticalCenter: parent.verticalCenter
        color: card.hasInfo ? card.info.roleColor : "transparent"
    }

    ColumnLayout {
        id: column
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.leftMargin: 13
        anchors.rightMargin: 6
        anchors.topMargin: 8
        spacing: 3

        // ── renglón 1: logo, nombre (o el campo para renombrar), papel y botones ─
        RowLayout {
            Layout.fillWidth: true
            spacing: 6

            Image {
                source: card.hasInfo && card.info.langIcon ? card.info.langIcon : ""
                visible: source != ""
                sourceSize.width: 28
                sourceSize.height: 28
                Layout.preferredWidth: 14
                Layout.preferredHeight: 14
                smooth: true
                mipmap: true
            }
            Text {
                Layout.fillWidth: true
                Layout.maximumWidth: 200
                visible: !card.renaming
                text: card.hasInfo ? card.info.name : ""
                color: theme.ink
                font.pixelSize: theme.medium
                font.family: theme.ui
                font.weight: Font.DemiBold
                elide: Text.ElideMiddle
            }
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredWidth: 220
                Layout.preferredHeight: 22
                visible: card.renaming
                radius: theme.radius_small
                color: theme.background
                border.width: 1
                border.color: card.error !== "" ? theme.danger : theme.accent
                TextInput {
                    id: nombreEditor
                    anchors.fill: parent
                    anchors.leftMargin: 6
                    anchors.rightMargin: 6
                    verticalAlignment: TextInput.AlignVCenter
                    color: theme.ink
                    font.pixelSize: theme.body
                    font.family: theme.mono
                    selectByMouse: true
                    selectionColor: theme.accent
                    selectedTextColor: theme.ink_inverse
                    clip: true
                    onAccepted: card.renameConfirmed(text.trim())
                    onTextChanged: card.error = ""
                    Keys.onEscapePressed: card.terminarRenombre()
                    onActiveFocusChanged: if (!activeFocus && card.renaming) card.terminarRenombre()
                }
            }
            Chip { texto: card.hasInfo ? card.info.role : ""; tinta: card.hasInfo ? card.info.roleColor : theme.ink_faint }
            Chip { texto: "en un ciclo"; tinta: theme.danger; visible: card.hasInfo && card.info.inCycle }
            Chip { texto: "cortado"; tinta: theme.ink; visible: card.hasInfo && card.cortado === card.info.path }
            Boton {
                icono: "more"
                pista: "Acciones del archivo"
                visible: !card.renaming
                onPulsado: {
                    var p = mapToItem(card, width / 2, height);
                    card.menuRequested(p.x, p.y);
                }
            }
            Boton {
                icono: "chevron-down"
                pista: card.expanded ? "Plegar  (I)" : "Descripción y motivo  (I)"
                visible: card.hasDetail && !card.renaming
                girado: card.expanded
                onPulsado: card.toggleRequested()
            }
        }

        // ── un paso del diagrama de flujo: la función y su línea, encima de la ficha de su archivo ─
        Text {
            Layout.fillWidth: true
            Layout.maximumWidth: 350
            visible: card.hasInfo && card.info.simbolo !== undefined
            text: card.hasInfo && card.info.simbolo !== undefined
                  ? card.info.simbolo + (card.info.linea > 0 ? "   ·   línea " + card.info.linea : "")
                    + "   ·   doble clic para abrirlo en CODE"
                  : ""
            color: theme.ink_dim
            font.pixelSize: theme.small
            font.family: theme.mono
            elide: Text.ElideRight
        }

        // ── renglón 2: carpeta y las tres cifras en línea ────────────────────
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Text {
                Layout.maximumWidth: 120
                text: card.hasInfo ? card.info.folder : ""
                visible: text !== ""
                color: theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.mono
                elide: Text.ElideMiddle
            }
            Text {
                Layout.fillWidth: true
                textFormat: Text.StyledText
                text: !card.hasInfo ? "" :
                      "usado por " + card.cifra(card.info.usedBy) + "  ·  depende de "
                      + card.cifra(card.info.dependsOn)
                      // Las que el proyecto no confirma (a trazos en el lienzo), dichas aparte.
                      + (card.info.deducidas > 0 ? "  ·  " + card.cifra(card.info.deducidas)
                         + (card.info.deducidas === 1 ? " deducida" : " deducidas") : "")
                      + "  ·  " + card.cifra(card.info.lines) + " líneas"
                color: theme.ink_faint
                font.pixelSize: theme.small
                font.family: theme.ui
            }
        }

        // ── renombrando: el aviso de impacto y cómo terminar ─────────────────
        Text {
            Layout.fillWidth: true
            Layout.maximumWidth: 350
            Layout.topMargin: 2
            visible: card.renaming
            wrapMode: Text.WordWrap
            textFormat: Text.StyledText
            color: card.error !== "" ? theme.danger : theme.ink_faint
            font.pixelSize: theme.tiny
            font.family: theme.ui
            text: card.error !== "" ? card.error
                  : (card.importadores > 0
                     ? card.cifra(card.importadores) + (card.importadores === 1 ? " archivo lo importa" : " archivos lo importan")
                       + ": sus imports no se cambian solos.  "
                     : "") + "Intro guarda · Esc cancela"
        }

        // ── desplegado: la descripción, por qué se clasificó así y los atajos ─
        Rectangle {
            Layout.fillWidth: true
            Layout.topMargin: 3
            Layout.preferredHeight: 1
            color: theme.border
            visible: card.expanded && !card.renaming
        }
        Text {
            Layout.fillWidth: true
            Layout.maximumWidth: 350
            visible: card.expanded && !card.renaming && card.hasInfo && card.info.doc !== ""
            text: card.hasInfo ? card.info.doc : ""
            color: theme.ink_dim
            font.pixelSize: theme.small
            font.family: theme.ui
            wrapMode: Text.WordWrap
            maximumLineCount: 3
            elide: Text.ElideRight
        }
        Text {
            Layout.fillWidth: true
            Layout.maximumWidth: 350
            visible: card.expanded && !card.renaming && card.hasInfo && card.info.proof !== ""
            text: card.hasInfo ? "clasificado así porque " + card.info.proof : ""
            color: theme.ink_faint
            font.pixelSize: theme.tiny
            font.family: theme.ui
            wrapMode: Text.WordWrap
            maximumLineCount: 2
            elide: Text.ElideRight
        }
        Text {
            Layout.fillWidth: true
            Layout.maximumWidth: 350
            Layout.bottomMargin: 1
            visible: card.expanded && !card.renaming
            text: "clic: acciones  ·  F2 renombrar  ·  Ctrl+E abrir sólo este en CODE  ·  F1 todas las teclas  ·  "
                  + "mantén pulsado un archivo en el mapa para llevarlo a otra carpeta"
            color: theme.ink_faint
            opacity: 0.8
            font.pixelSize: theme.tiny
            font.family: theme.ui
            wrapMode: Text.WordWrap
        }
    }

    // La cifra en blanco y en negrita; la palabra que la acompaña, tenue.
    function cifra(n) {
        return "<b><font color=\"" + theme.ink + "\">" + n + "</font></b>";
    }

    component Chip: Rectangle {
        property string texto: ""
        property color tinta: theme.ink_faint
        implicitWidth: chipText.implicitWidth + 12
        implicitHeight: 16
        radius: 8
        color: "transparent"
        border.width: 1
        border.color: tinta
        Text {
            id: chipText
            anchors.centerIn: parent
            text: parent.texto
            color: parent.tinta
            font.pixelSize: theme.tiny
            font.family: theme.ui
            font.weight: Font.DemiBold
        }
    }

    component Boton: Rectangle {
        id: boton
        property string icono: ""
        property string pista: ""
        property bool girado: false
        signal pulsado()
        Layout.preferredWidth: 22
        Layout.preferredHeight: 20
        radius: theme.radius_small
        color: zona.containsMouse ? theme.raised : "transparent"
        Icon {
            anchors.centerIn: parent
            name: boton.icono
            size: 12
            tint: zona.containsMouse ? theme.ink : theme.ink_faint
            rotation: boton.girado ? 180 : 0
            Behavior on rotation { NumberAnimation { duration: theme.fast } }
        }
        MouseArea {
            id: zona
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: boton.pulsado()
        }
    }
}
