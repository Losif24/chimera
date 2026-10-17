// MenuLine.qml — el separador de los menús, con aire arriba y abajo.
import QtQuick
import QtQuick.Controls.Basic

MenuSeparator {
    topPadding: 3
    bottomPadding: 3
    leftPadding: 8
    rightPadding: 8
    contentItem: Rectangle {
        implicitHeight: 1
        color: theme.border
    }
}
