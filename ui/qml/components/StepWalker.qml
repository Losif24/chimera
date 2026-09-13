// StepWalker.qml — un paso a la vez, con botones a la vista.
//
// «Interactivo» aquí no significa un atajo de teclado que hay que
// adivinar: significa dos botones siempre visibles —anterior, siguiente—
// y un contador que dice dónde se está. Sirve igual para recorrer un ciclo
// arista por arista que un anillo de impacto uno detrás de otro: los dos
// se explican mejor de un paso al siguiente que todos juntos de golpe.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

ColumnLayout {
    id: root

    //: [{ label: string, chips: [{path,name,color,detail}], hidden: int }]
    property var steps: []
    property int index: 0
    property string selectedPath: ""
    signal fileClicked(string path)

    readonly property var current: steps.length > 0
        ? steps[Math.max(0, Math.min(index, steps.length - 1))] : null

    onStepsChanged: index = 0

    spacing: theme.space_2

    RowLayout {
        Layout.fillWidth: true
        spacing: theme.space_2

        IconButton {
            iconName: "back"
            enabled: root.steps.length > 0 && root.index > 0
            tip: "Paso anterior"
            onClicked: root.index -= 1
        }
        Text {
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignHCenter
            text: root.steps.length > 0
                  ? ("paso " + (root.index + 1) + " de " + root.steps.length)
                  : ""
            color: theme.ink_faint
            font.pixelSize: theme.tiny
            font.family: theme.mono
        }
        IconButton {
            iconName: "forward"
            enabled: root.steps.length > 0 && root.index < root.steps.length - 1
            tip: "Paso siguiente"
            onClicked: root.index += 1
        }
    }

    Text {
        Layout.fillWidth: true
        text: root.current ? root.current.label : ""
        wrapMode: Text.WordWrap
        color: theme.ink
        font.pixelSize: theme.body
        font.family: theme.ui
        font.weight: Font.DemiBold
    }

    Flow {
        Layout.fillWidth: true
        spacing: 6

        Repeater {
            model: root.current ? root.current.chips : []
            delegate: Pill {
                required property var modelData
                label: modelData.name
                dot: modelData.color || "transparent"
                checked: modelData.path === root.selectedPath
                onToggled: root.fileClicked(modelData.path)
            }
        }

        Text {
            visible: root.current && root.current.hidden > 0
            text: root.current ? ("y " + root.current.hidden + " más") : ""
            color: theme.ink_faint
            font.pixelSize: theme.small
            font.family: theme.ui
            height: 26
            verticalAlignment: Text.AlignVCenter
        }
    }
}
