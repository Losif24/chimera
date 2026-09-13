// ProjectBar.qml — la barra de arriba: qué proyecto se está mirando.
//
// El selector va arriba del todo a propósito: la pregunta «¿de qué proyecto
// estoy hablando?» tiene que contestarse sin buscarla.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts

Rectangle {
    id: bar

    signal flash(string message)
    // Abrir el editor sobre una carpeta cualquiera, sin pasar por ningún
    // proyecto —pedido tal cual: "arriba una opción de CODE"—. La carpeta
    // se elige aquí (mismo FolderDialog nativo que ya usa "Añadir
    // proyecto") pero abrirla es cosa de Main.qml, que es quien tiene el
    // editor —de ahí la señal en vez de resolverlo aquí mismo.
    signal openCode(string folder)
    // El botón CODE cuando YA hay un proyecto abierto: nada que elegir —el
    // editor se abre directo sobre ESE proyecto, para tocar algo que se
    // acaba de mirar en el grafo—. Resolverlo es cosa de Main.qml, que es
    // quien tiene el editor, igual que `openCode`.
    signal openCodeForCurrentProject()
    // Volver a la pestaña ANÁLISIS/CODE del arranque —pedido tal cual:
    // poder ir a CODE «porque sí» sin cerrar el programa—.
    signal home()
    // El diálogo vive en `Main.qml` —es de toda la ventana, no de esta
    // barra— así que aquí sólo se pide que se abra.
    signal openThemeSettings()

    height: 48
    color: theme.surface

    // La pantalla de «ningún proyecto abierto» (Main.qml) explica qué
    // hacer citando este mismo botón entre comillas, pero es texto suelto
    // sin nada detrás — así que lleva un botón de verdad al lado que abre
    // el MISMO diálogo, y esta función es cómo lo alcanza desde fuera sin
    // duplicar el `FolderDialog`.
    function openAddProjectDialog() { folderDialog.open(); }

    Rectangle {
        anchors.bottom: parent.bottom
        width: parent.width
        height: 1
        color: theme.border
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: theme.space_3
        anchors.rightMargin: theme.space_3
        spacing: theme.space_2

        Dropdown {
            id: picker
            Layout.preferredWidth: 250
            iconName: "folder"
            model: app.projects.names
            enabled: !app.projects.busy && count > 0
            onActivated: app.projects.open(currentText)

            // El desplegable se construye DESPUES de que el programa haya
            // abierto el ultimo proyecto, asi que arrancaba enseñando el
            // primero de la lista mientras la ventana mostraba otro.
            Component.onCompleted:
                currentIndex = app.projects.names.indexOf(app.projects.current)

            // Se vuelve a leer la lista cuando cambia, pero sin disparar
            // `activated`: si no, recargar el desplegable reabriría el proyecto
            // en bucle cada vez que termina un indexado.
            Connections {
                target: app.projects
                function onListChanged() {
                    picker.model = app.projects.names;
                    picker.currentIndex = app.projects.names.indexOf(app.projects.current);
                }
                function onOpened(name) {
                    picker.currentIndex = app.projects.names.indexOf(name);
                }
            }
        }

        Text {
            Layout.fillWidth: true
            Layout.leftMargin: theme.space_2
            text: {
                var list = app.projects.details;
                for (var i = 0; i < list.length; i++)
                    if (list[i].name === app.projects.current)
                        return list[i].root + "   ·   " + list[i].files
                             + " archivos   ·   indexado el " + list[i].when
                             + (list[i].stale ? "   ·   el código se ha tocado desde entonces" : "");
                return "Ningún proyecto abierto";
            }
            color: theme.ink_faint
            font.pixelSize: theme.small
            font.family: theme.mono
            elide: Text.ElideMiddle
        }

        IconButton {
            // Ancho explícito a propósito —igual que los botones del
            // diálogo de "hay cambios sin guardar" en CodeEditor.qml—:
            // dentro de un RowLayout con un Text de Layout.fillWidth como
            // hermano, el cálculo automático de IconButton entra en un
            // ciclo (Text.width depende de control.availableWidth, que
            // depende del ancho del propio botón, que depende de
            // Text.width…) y se queda con el texto invisible, sólo el
            // icono. Se vio en vivo: implicitWidth salía en 39 para
            // "Reindexar", el ancho de un botón sin texto.
            Layout.preferredWidth: 122
            iconName: "refresh"
            text: "Reindexar"
            enabled: !app.projects.busy && app.projects.current !== ""
            tip: "Vuelve a leer el proyecto entero  (Ctrl+R)"
            onClicked: app.projects.reindex()
        }
        IconButton {
            Layout.preferredWidth: 168
            iconName: "plus"
            text: "Añadir proyecto"
            accent: true
            enabled: !app.projects.busy
            onClicked: folderDialog.open()
        }
        IconButton {
            iconName: "trash"
            danger: true
            enabled: !app.projects.busy && app.projects.current !== ""
            tip: "Olvidar este proyecto. Borra el índice; el código no se toca."
            onClicked: confirm.open()
        }

        Rectangle {
            // Ver la nota de la misma raya en `CodeEditor.qml`: dentro de un
            // layout el tamaño lo pone el layout. Ésta además no llevaba
            // `Layout.alignment`, así que se estiraba de arriba abajo de la
            // barra en vez de quedarse en los 22 px que dice el número.
            Layout.preferredWidth: 1
            Layout.preferredHeight: 22
            Layout.alignment: Qt.AlignVCenter
            Layout.leftMargin: 2
            Layout.rightMargin: 2
            color: theme.border
        }

        IconButton {
            Layout.preferredWidth: 92
            iconName: "code"
            text: "CODE"
            tip: app.projects.current !== ""
                 ? "Abrir «" + app.projects.current + "» en el editor, para tocar algo"
                 : "Abrir una carpeta en el editor, sin elegir proyecto"
            onClicked: app.projects.current !== "" ? bar.openCodeForCurrentProject()
                                                    : codeFolderDialog.open()
        }

        IconButton {
            iconName: "home"
            tip: "Ir al launcher de Chimera"
            onClicked: bar.home()
        }
        IconButton {
            iconName: "settings"
            tip: "Tema de la interfaz — presets de color"
            onClicked: bar.openThemeSettings()
        }
    }

    FolderDialog {
        id: folderDialog
        title: "Carpeta del proyecto"
        onAccepted: app.projects.add(selectedFolder)
    }

    FolderDialog {
        id: codeFolderDialog
        title: "Carpeta a abrir en el editor"
        onAccepted: bar.openCode(selectedFolder)
    }

    Dialog {
        id: confirm
        anchors.centerIn: Overlay.overlay
        modal: true
        title: "Olvidar «" + app.projects.current + "»"
        standardButtons: Dialog.Yes | Dialog.No
        onAccepted: {
            var name = app.projects.current;
            app.projects.forget(name);
            bar.flash("Olvidado: " + name);
        }

        background: Rectangle {
            color: theme.overlay
            radius: theme.radius_large
            border.width: 1
            border.color: theme.border_strong
        }
        header: Text {
            text: confirm.title
            color: theme.ink
            font.pixelSize: theme.medium
            font.family: theme.ui
            font.weight: Font.DemiBold
            padding: theme.space_4
        }
        contentItem: Text {
            text: "Se borra el índice y sale de la lista.\nEl código fuente no se toca."
            color: theme.ink_dim
            font.pixelSize: theme.body
            font.family: theme.ui
            leftPadding: theme.space_4
            rightPadding: theme.space_4
            bottomPadding: theme.space_2
        }
    }
}
