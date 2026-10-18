// CyclesExplorer.qml — recorre, ciclo a ciclo y conexión a conexión, quién depende de quién.
// Lo que rompe la compilación va en bloque invertido; lo que sólo enreda, con contorno.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

ColumnLayout {
    id: root
    spacing: theme.space_3

    property string selectedPath: ""
    signal fileClicked(string path)

    property var cycles: []
    property int chosen: 0

    readonly property var activeCycle: cycles.length > 0
        ? cycles[Math.max(0, Math.min(chosen, cycles.length - 1))] : null

    onCyclesChanged: chosen = 0

    // Sólo a la vista: oculto (casi siempre) se apunta que hay que releer y se relee al enseñarse.
    property bool _sucio: true
    function refresh() {
        if (!root.visible) { root._sucio = true; return; }
        root._sucio = false;
        root.cycles = app.cyclesData();
    }
    onVisibleChanged: if (visible && _sucio) refresh()
    Component.onCompleted: refresh()
    Connections {
        target: app.graph
        function onSceneChanged() { root.refresh(); }
    }

    Text {
        visible: root.cycles.length === 0
        Layout.fillWidth: true
        text: "Ningún archivo depende de otro que a su vez dependa de él, "
             + "directa o indirectamente. No hay nada que recorrer aquí."
        wrapMode: Text.WordWrap
        color: theme.ink_dim
        font.pixelSize: theme.body
        font.family: theme.ui
    }

    Flow {
        Layout.fillWidth: true
        spacing: 6
        visible: root.cycles.length > 1

        Repeater {
            model: root.cycles
            delegate: Pill {
                required property var modelData
                required property int index
                label: "grupo " + (index + 1) + " · " + modelData.size
                checked: index === root.chosen
                onToggled: root.chosen = index
            }
        }
    }

    Row {
        Layout.fillWidth: true
        spacing: 6
        visible: root.activeCycle !== null

        Rectangle {
            readonly property bool rompe: root.activeCycle !== null && root.activeCycle.rompe
            height: 22
            width: catLabel.implicitWidth + 20
            radius: 11
            color: rompe ? theme.ink : "transparent"
            Behavior on color { ColorAnimation { duration: theme.fast } }
            border.width: rompe ? 0 : 1
            border.color: theme.ink_dim
            Text {
                id: catLabel
                anchors.centerIn: parent
                text: root.activeCycle ? root.activeCycle.etiqueta : ""
                color: parent.rompe ? theme.canvas : theme.ink
                Behavior on color { ColorAnimation { duration: theme.fast } }
                font.pixelSize: theme.tiny
                font.family: theme.ui
                font.weight: Font.DemiBold
            }
        }
    }

    StepWalker {
        Layout.fillWidth: true
        visible: root.activeCycle !== null
        selectedPath: root.selectedPath
        onFileClicked: function(path) { root.fileClicked(path); }
        steps: {
            if (!root.activeCycle) return [];
            return root.activeCycle.edges.map(function(e) {
                var palabra = root.activeCycle.palabra;
                var via = e.byInclude && e.bySymbol ? palabra + " + símbolo"
                        : e.byInclude ? palabra
                        : "símbolo";
                return {
                    label: e.srcName + "  depende de  " + e.dstName
                          + "   ·   por " + via,
                    chips: [
                        { path: e.src, name: e.srcName, color: e.srcColor },
                        { path: e.dst, name: e.dstName, color: e.dstColor },
                    ],
                    hidden: 0,
                };
            });
        }
    }

    Text {
        visible: root.activeCycle !== null
        Layout.fillWidth: true
        text: root.activeCycle
              ? (root.activeCycle.size + " archivos enredados entre sí: "
                 + "desde cualquiera de ellos se llega a cualquier otro"
                 + (root.activeCycle.rompe
                    ? ", así que no se puede entender —ni " + (root.activeCycle.palabra === "import" ? "cargar" : "compilar") + "— uno solo."
                    : ". No rompe la compilación, pero sí el entendimiento: "
                      + "ninguno se explica sin los demás."))
              : ""
        wrapMode: Text.WordWrap
        color: theme.ink_faint
        font.pixelSize: theme.small
        font.family: theme.ui
    }

    Item { Layout.fillHeight: true }     // empuja todo hacia arriba
}
