// ImpactWalker.qml — quién se entera si tocas esto, anillo a anillo.
//
// El informe de texto de abajo ya decía esto; lo que no tenía era CÓMO se
// recorre: aquí cada anillo es un paso, y cada archivo lleva pegado
// cuántas veces lo ha tocado git —un anillo grande de archivos que casi
// nunca cambian pesa menos que uno pequeño que cambia cada semana, y eso
// no se ve en una lista plana.
import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: root
    spacing: theme.space_2

    property string path: ""
    property string selectedPath: ""
    signal fileClicked(string path)

    property var rings: []

    function refresh() { root.rings = root.path ? app.impactSteps(root.path) : []; }
    onPathChanged: refresh()
    Component.onCompleted: refresh()
    Connections {
        target: app.projects
        function onSilentlyReindexed() { root.refresh(); }
    }

    StepWalker {
        Layout.fillWidth: true
        visible: root.rings.length > 0
        selectedPath: root.selectedPath
        onFileClicked: function(p) { root.fileClicked(p); }
        steps: root.rings.map(function(ring) {
            var n = ring.files.length + ring.hidden;
            return {
                label: "anillo " + ring.distance + " — " + n + " archivo"
                       + (n === 1 ? "" : "s") + " a " + ring.distance
                       + (ring.distance === 1 ? " salto" : " saltos"),
                chips: ring.files.map(function(f) {
                    return {
                        path: f.path, color: f.roleColor,
                        name: f.commits > 0 ? (f.name + "  ·  " + f.commits)
                                            : f.name,
                    };
                }),
                hidden: ring.hidden,
            };
        })
    }

    Rectangle {
        Layout.fillWidth: true
        Layout.preferredHeight: 1
        color: theme.border
        visible: root.rings.length > 0
    }
}
