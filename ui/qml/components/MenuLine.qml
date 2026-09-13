// MenuLine.qml — el separador de los menús, con aire arriba y abajo.
import QtQuick
import QtQuick.Controls.Basic

MenuSeparator {
    topPadding: 4
    bottomPadding: 4
    leftPadding: 10
    rightPadding: 10
    contentItem: Rectangle {
        implicitHeight: 1
        color: theme.border
    }
}
