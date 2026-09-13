// CyclesExplorer.qml — recorre, ciclo a ciclo y conexión a conexión,
// quién depende de quién dentro de cada grupo enredado.
//
// Antes de esto un ciclo era un número en la barra de estado y una
// etiqueta suelta en la tarjeta de archivo: se sabía que algo estaba
// enredado, nunca CÓMO. Elegir un grupo y darle a «siguiente» va
// enseñando la cadena real, un enlace detrás de otro.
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

    function refresh() { root.cycles = app.cyclesData(); }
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
            readonly property bool porInclude: root.activeCycle
                && root.activeCycle.category === "circular de #include"
            height: 22
            width: catLabel.implicitWidth + 20
            radius: 11
            color: porInclude
                   ? Qt.rgba(theme.danger.r, theme.danger.g, theme.danger.b, 0.18)
                   : Qt.rgba(theme.warning.r, theme.warning.g, theme.warning.b, 0.18)
            Text {
                id: catLabel
                anchors.centerIn: parent
                text: root.activeCycle ? root.activeCycle.category : ""
                color: parent.porInclude ? theme.danger : theme.warning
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
                var via = e.byInclude && e.bySymbol ? "#include + símbolo"
                        : e.byInclude ? "#include"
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
                 + (root.activeCycle.category === "circular de #include"
                    ? ", así que no se puede entender —ni compilar— uno solo."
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
