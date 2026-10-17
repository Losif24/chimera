// DbRejilla.qml — la rejilla de Chimera DB: las filas de una tabla o de una consulta.
//
// El `TableView` de Qt pide sólo las celdas que dibuja; el modelo (`ModeloDatos`,
// ui/db_modelo.py) las trae por páginas según se baja. Editar (doble clic, F2 o
// empezar a escribir) no toca la base: la celda queda marcada hasta «Revisar y
// guardar». Blanco y negro: lo pendiente se marca con una raya y lo borrado tachado.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQml.Models

Item {
    id: rejilla

    //: El `ModeloDatos` que enseña.
    property var modelo: null
    readonly property bool editable: !!rejilla.modelo && rejilla.modelo.editable
    readonly property int altoFila: theme.db_fila || 26
    //: La celda con el cursor y si la rejilla tiene el teclado (la ventana y las pruebas los miran).
    readonly property int filaActual: seleccion.currentIndex.valid ? seleccion.currentIndex.row : -1
    readonly property int columnaActual: seleccion.currentIndex.valid ? seleccion.currentIndex.column : -1
    readonly property bool conTeclado: tabla.activeFocus
    //: La fila bajo el ratón: se aclara entera, como en una hoja de cálculo.
    property int filaEncima: -1
    //: Tinta con transparencia: rayado y fila bajo el ratón, sin añadir colores.
    function _velo(a) { return Qt.rgba(theme.ink.r, theme.ink.g, theme.ink.b, a); }

    signal aviso(string texto)

    TextMetrics { id: letra; font.family: theme.mono; font.pixelSize: theme.small; text: "M" }

    function _ancho(columna) {
        if (!rejilla.modelo) return 100;
        // La línea del tipo («clave  int(11)») también tiene que caber, no sólo el nombre.
        var info = rejilla.modelo.columna(columna);
        var tipo = (info.tipo || "").length + (info.clave ? 8 : 0);
        return Math.min(420, Math.max(72, letra.advanceWidth * Math.max(rejilla.modelo.ancho(columna), tipo) + 30));
    }

    //: Filas y columnas elegidas (o la celda actual): el rectángulo que las abarca.
    function _rectangulo() {
        var indices = seleccion.selectedIndexes;
        if (indices.length === 0) {
            var actual = seleccion.currentIndex;
            return actual.valid ? { f0: actual.row, c0: actual.column, f1: actual.row, c1: actual.column } : null;
        }
        var r = { f0: 1e9, c0: 1e9, f1: -1, c1: -1 };
        for (var i = 0; i < indices.length; i++) {
            r.f0 = Math.min(r.f0, indices[i].row); r.f1 = Math.max(r.f1, indices[i].row);
            r.c0 = Math.min(r.c0, indices[i].column); r.c1 = Math.max(r.c1, indices[i].column);
        }
        return r;
    }
    function filasElegidas() {
        var r = rejilla._rectangulo();
        var filas = [];
        if (r) for (var f = r.f0; f <= r.f1; f++) filas.push(f);
        return filas;
    }
    function copiar(conCabecera) {
        var r = rejilla._rectangulo();
        if (r && rejilla.modelo) rejilla.modelo.copiar(r.f0, r.c0, r.f1, r.c1, conCabecera);
    }
    function borrarElegidas() {
        if (rejilla.editable) rejilla.modelo.borrarFilas(rejilla.filasElegidas());
    }
    function ponerNuloAqui() {
        var r = rejilla._rectangulo();
        if (!r || !rejilla.editable) return;
        for (var f = r.f0; f <= r.f1; f++)
            for (var c = r.c0; c <= r.c1; c++) rejilla.modelo.ponerNulo(f, c);
    }
    //: Lleva la vista a la fila nueva y la deja lista para escribir.
    function irAFila(fila) {
        tabla.positionViewAtRow(fila, TableView.Contain);
        seleccion.setCurrentIndex(rejilla.modelo.index(fila, 0), ItemSelectionModel.ClearAndSelect);
        tabla.forceActiveFocus();
    }

    // Elegir una celda con el ratón le da el teclado a la rejilla: si no, escribir
    // encima (editar) o Ctrl+C no llegaban hasta hacer clic en otro sitio.
    ItemSelectionModel {
        id: seleccion
        model: rejilla.modelo
        onCurrentChanged: function(actual) {
            if (!rejilla._extendiendo) rejilla._ancla = { row: actual.row, column: actual.column };
            if (!tabla.activeFocus) tabla.forceActiveFocus();
        }
    }
    //: La celda desde la que se amplía con Mayús+clic (la última elegida sin Mayús).
    property var _ancla: null
    property bool _extendiendo: false
    // Releer (guardar, filtrar) borra la celda actual sin avisar: sin esto, Mayús+clic
    // ampliaba desde una celda que ya no estaba elegida.
    Connections {
        target: rejilla.modelo
        function onModelReset() { rejilla._ancla = null; }
    }

    // La franja de títulos sigue hasta el borde aunque las columnas acaben antes.
    Rectangle {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        height: cabecera.height
        color: theme.surface
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border_strong }
    }
    Rectangle {
        anchors.left: parent.left
        anchors.top: parent.top
        width: margen.width
        height: cabecera.height
        color: theme.surface
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border_strong }
        Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: theme.border_strong }
        Text {
            anchors.centerIn: parent
            text: "#"
            color: theme.ink_faint
            font.pixelSize: theme.tiny
            font.family: theme.mono
        }
    }

    HorizontalHeaderView {
        id: cabecera
        anchors.left: tabla.left
        anchors.right: parent.right
        anchors.top: parent.top
        syncView: tabla
        clip: true
        resizableColumns: true
        delegate: Rectangle {
            id: titulo
            required property string display
            required property int column
            //: Se relee con cada cambio del modelo (orden nuevo, columnas nuevas).
            //: Sin modelo (la rejilla de la gráfica lo suelta), los títulos que quedan no leen nada.
            readonly property var info: {
                if (!rejilla.modelo) return ({});
                rejilla.modelo.columnas;
                rejilla.modelo.total;
                return rejilla.modelo.columna(titulo.column);
            }
            implicitHeight: theme.db_cabecera || 38
            readonly property bool actual: titulo.column === rejilla.columnaActual
            color: tituloToque.hovered && !!rejilla.modelo && !rejilla.modelo.esConsulta ? theme.raised : theme.surface
            Behavior on color { ColorAnimation { duration: theme.fast } }
            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border_strong }
            Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: theme.border }
            // La columna de la celda actual: raya de tinta abajo.
            Rectangle { visible: titulo.actual; anchors.bottom: parent.bottom; width: parent.width; height: 2; color: theme.ink }
            Column {
                anchors.left: parent.left
                anchors.leftMargin: 10
                anchors.right: flecha.left
                anchors.rightMargin: 4
                anchors.verticalCenter: parent.verticalCenter
                spacing: 2
                Text {
                    width: parent.width
                    text: titulo.display
                    elide: Text.ElideRight
                    color: theme.ink
                    font.pixelSize: theme.small
                    font.family: theme.ui
                    font.weight: titulo.info.clave || titulo.actual ? Font.Bold : Font.DemiBold
                }
                // La clave, en etiqueta invertida; detrás, el tipo tal cual lo da la base.
                Row {
                    width: parent.width
                    spacing: 5
                    visible: tipoTexto.text !== "" || !!titulo.info.clave
                    Rectangle {
                        visible: !!titulo.info.clave
                        width: claveTexto.implicitWidth + 8
                        height: claveTexto.implicitHeight + 1
                        anchors.verticalCenter: parent.verticalCenter
                        radius: 3
                        color: theme.ink
                        Text {
                            id: claveTexto
                            anchors.centerIn: parent
                            text: "clave"
                            color: theme.ink_inverse
                            font.pixelSize: theme.tiny - 1
                            font.family: theme.ui
                            font.weight: Font.Bold
                        }
                    }
                    Text {
                        id: tipoTexto
                        width: parent.width - (titulo.info.clave ? claveTexto.implicitWidth + 13 : 0)
                        text: (titulo.info.tipo || "").toLowerCase()
                        elide: Text.ElideRight
                        color: theme.ink_faint
                        font.pixelSize: theme.tiny
                        font.family: theme.mono
                    }
                }
            }
            Text {
                id: flecha
                anchors.right: parent.right
                anchors.rightMargin: 8
                anchors.verticalCenter: parent.verticalCenter
                text: titulo.info.orden === "asc" ? "▲" : titulo.info.orden === "desc" ? "▼" : ""
                color: theme.ink
                font.pixelSize: 8
            }
            HoverHandler { id: tituloToque }
            TapHandler { onTapped: if (rejilla.modelo) rejilla.modelo.ordenarPor(titulo.column) }
        }
    }

    VerticalHeaderView {
        id: margen
        anchors.top: tabla.top
        anchors.left: parent.left
        anchors.bottom: parent.bottom
        syncView: tabla
        clip: true
        delegate: Rectangle {
            id: margenFila
            required property string display
            required property int row
            readonly property bool actual: margenFila.row === rejilla.filaActual
            implicitWidth: Math.max(44, numero.implicitWidth + 22)
            color: margenFila.row === rejilla.filaEncima ? theme.raised : theme.surface
            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }
            Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: theme.border_strong }
            // La fila de la celda actual: raya de tinta junto a los datos.
            Rectangle { visible: margenFila.actual; anchors.right: parent.right; width: 2; height: parent.height; color: theme.ink }
            Text {
                id: numero
                anchors.right: parent.right
                anchors.rightMargin: 10
                anchors.verticalCenter: parent.verticalCenter
                text: margenFila.display
                color: margenFila.actual ? theme.ink : theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.mono
                font.weight: margenFila.actual ? Font.Bold : Font.Normal
            }
        }
    }

    TableView {
        id: tabla
        anchors.left: margen.right
        anchors.top: cabecera.bottom
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        clip: true
        model: rejilla.modelo
        selectionModel: seleccion
        selectionBehavior: TableView.SelectCells
        selectionMode: TableView.ExtendedSelection
        resizableColumns: true
        boundsBehavior: Flickable.StopAtBounds
        rowHeightProvider: function() { return rejilla.altoFila; }
        columnWidthProvider: function(columna) {
            var puesto = explicitColumnWidth(columna);
            return puesto >= 0 ? puesto : rejilla._ancho(columna);
        }
        editTriggers: rejilla.editable ? (TableView.DoubleTapped | TableView.EditKeyPressed | TableView.AnyKeyPressed)
                                       : TableView.NoEditTriggers
        // Arrastrar elige celdas, como en una hoja (no desplaza): se desplaza con la
        // rueda (Mayús = de lado) y con las barras.
        interactive: false
        ScrollBar.vertical: ThinScrollBar {}
        ScrollBar.horizontal: ThinScrollBar {}

        WheelHandler {
            acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
            onWheel: function(evento) {
                var dy = evento.pixelDelta.y !== 0 ? evento.pixelDelta.y : evento.angleDelta.y / 120 * rejilla.altoFila * 3;
                var dx = evento.pixelDelta.x !== 0 ? evento.pixelDelta.x : evento.angleDelta.x / 120 * 60;
                if (evento.modifiers & Qt.ShiftModifier) { dx = dy; dy = 0; }
                tabla.contentY = Math.max(0, Math.min(tabla.contentHeight - tabla.height, tabla.contentY - dy));
                tabla.contentX = Math.max(0, Math.min(tabla.contentWidth - tabla.width, tabla.contentX - dx));
            }
        }

        // Van dentro del TableView: sus coordenadas son las de las celdas (contentItem).
        DragHandler {
            id: arrastre
            target: null
            acceptedButtons: Qt.LeftButton
            acceptedModifiers: Qt.NoModifier
            property point desde: Qt.point(-1, -1)
            onActiveChanged: {
                if (!active) return;
                arrastre.desde = tabla.cellAtPosition(centroid.pressPosition, true);
                tabla.forceActiveFocus();
            }
            onCentroidChanged: {
                if (!active || arrastre.desde.x < 0) return;
                var hasta = tabla.cellAtPosition(centroid.position, true);
                if (hasta.x < 0 || hasta.y < 0) return;
                rejilla.modelo.elegirRango(seleccion, arrastre.desde.y, arrastre.desde.x, hasta.y, hasta.x);
                seleccion.setCurrentIndex(rejilla.modelo.index(hasta.y, hasta.x), ItemSelectionModel.NoUpdate);
                tabla.positionViewAtCell(hasta, TableView.Contain);
            }
        }
        // Mayús+clic: desde la celda de partida hasta ésta.
        TapHandler {
            acceptedButtons: Qt.LeftButton
            acceptedModifiers: Qt.ShiftModifier
            onTapped: function(punto) {
                var hasta = tabla.cellAtPosition(punto.position, true);
                var ancla = rejilla._ancla;
                if (hasta.x < 0 || !ancla) return;
                rejilla.modelo.elegirRango(seleccion, ancla.row, ancla.column, hasta.y, hasta.x);
                rejilla._extendiendo = true;
                seleccion.setCurrentIndex(rejilla.modelo.index(hasta.y, hasta.x), ItemSelectionModel.NoUpdate);
                rejilla._extendiendo = false;
                tabla.forceActiveFocus();
            }
        }

        // Coordenadas de las celdas, como el arrastre: dice qué fila aclarar.
        HoverHandler {
            onPointChanged: rejilla.filaEncima = hovered ? tabla.cellAtPosition(point.position, true).y : -1
            onHoveredChanged: if (!hovered) rejilla.filaEncima = -1
        }

        // Bajando se piden más filas (el modelo sabe si quedan).
        onContentYChanged: if (contentY + height > contentHeight - 400 && rejilla.modelo) rejilla.modelo.traerMas()

        Keys.onPressed: function(evento) {
            if (evento.matches(StandardKey.Copy)) {
                rejilla.copiar(false);
                evento.accepted = true;
            } else if (evento.key === Qt.Key_Delete && rejilla.editable) {
                rejilla.borrarElegidas();
                evento.accepted = true;
            }
        }

        delegate: Rectangle {
            id: celda
            required property string display
            required property string tipo
            required property string estado
            required property string edicion
            required property bool selected
            required property bool current
            required property int row
            required property int column

            implicitHeight: rejilla.altoFila
            color: celda.selected ? theme.accent_soft
                 : celda.estado === "nueva" ? theme.raised
                 : celda.row === rejilla.filaEncima ? rejilla._velo(0.05)
                 : celda.row % 2 ? rejilla._velo(0.022) : "transparent"

            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }
            Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: theme.border }
            // Pendiente de guardar: una raya blanca a la izquierda.
            Rectangle {
                visible: celda.estado === "editada" || celda.estado === "nueva"
                width: 2
                height: parent.height
                color: theme.accent
            }
            Text {
                anchors.fill: parent
                anchors.leftMargin: 10
                anchors.rightMargin: 10
                text: celda.tipo === "defecto" ? "por defecto" : celda.display
                horizontalAlignment: celda.tipo === "numero" ? Text.AlignRight : Text.AlignLeft
                verticalAlignment: Text.AlignVCenter
                elide: Text.ElideRight
                color: celda.tipo === "nulo" || celda.tipo === "defecto" || celda.tipo === "blob" || celda.tipo === "imagen"
                       || celda.estado === "borrada" ? theme.ink_faint : theme.ink
                font.italic: celda.tipo === "nulo" || celda.tipo === "defecto"
                font.strikeout: celda.estado === "borrada"
                font.family: celda.tipo === "numero" ? theme.mono : theme.ui
                font.pixelSize: theme.small
            }
            Rectangle {
                visible: celda.current
                anchors.fill: parent
                color: "transparent"
                border.width: tabla.activeFocus ? 2 : 1
                border.color: tabla.activeFocus ? theme.ink : theme.ink_dim
            }
            TapHandler {
                acceptedButtons: Qt.RightButton
                onTapped: function(punto) {
                    if (!celda.selected)
                        seleccion.setCurrentIndex(rejilla.modelo.index(celda.row, celda.column),
                                                  ItemSelectionModel.ClearAndSelect);
                    menuCelda.fila = celda.row;
                    menuCelda.columna = celda.column;
                    menuCelda.popup(celda, punto.position.x, punto.position.y);
                }
            }

            TableView.editDelegate: TextField {
                anchors.fill: parent
                text: celda.edicion
                leftPadding: 7
                rightPadding: 7
                horizontalAlignment: celda.tipo === "numero" ? TextInput.AlignRight : TextInput.AlignLeft
                verticalAlignment: TextInput.AlignVCenter
                color: theme.ink
                selectionColor: theme.selection
                selectedTextColor: theme.ink
                font.family: celda.tipo === "numero" ? theme.mono : theme.ui
                font.pixelSize: theme.small
                background: Rectangle { color: theme.background; border.width: 1; border.color: theme.accent }
                Component.onCompleted: selectAll()
                TableView.onCommit: rejilla.modelo.editar(celda.row, celda.column, text)
            }
        }
    }

    // Vacía, leyendo o con un error: se dice en medio.
    Text {
        anchors.centerIn: tabla
        width: Math.min(tabla.width - 40, 520)
        visible: !!rejilla.modelo && tabla.rows === 0 && text !== ""
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.WordWrap
        text: !rejilla.modelo ? "" : rejilla.modelo.error ? rejilla.modelo.error
              : rejilla.modelo.cargando || rejilla.modelo.hayMas ? "Leyendo…" : "Sin filas."
        color: rejilla.modelo && rejilla.modelo.error ? theme.ink : theme.ink_faint
        font.pixelSize: theme.body
        font.family: theme.ui
    }

    ThemedMenu {
        id: menuCelda
        property int fila: -1
        property int columna: -1
        menuWidth: 250
        itemHeight: 26
        ThemedMenuItem { text: "Copiar"; hint: "Ctrl+C"; onTriggered: rejilla.copiar(false) }
        ThemedMenuItem { text: "Copiar con los nombres de columna"; onTriggered: rejilla.copiar(true) }
        ThemedMenuItem {
            text: "Ver el valor completo"
            onTriggered: {
                valorVentana.mostrar(menuCelda.fila, menuCelda.columna);
            }
        }
        MenuLine { visible: rejilla.editable; height: visible ? implicitHeight : 0 }
        ThemedMenuItem {
            text: "Poner NULL"
            visible: rejilla.editable
            height: visible ? implicitHeight : 0
            onTriggered: rejilla.ponerNuloAqui()
        }
        ThemedMenuItem {
            text: "Deshacer los cambios de la fila"
            visible: rejilla.editable
            height: visible ? implicitHeight : 0
            onTriggered: rejilla.modelo.restaurarFilas(rejilla.filasElegidas())
        }
        ThemedMenuItem {
            text: "Borrar la fila"
            hint: "Supr"
            visible: rejilla.editable
            height: visible ? implicitHeight : 0
            onTriggered: rejilla.borrarElegidas()
        }
    }

    // El valor entero: texto (el JSON, ordenado), o la imagen y el volcado de los bytes.
    Ventanita {
        id: valorVentana
        property var f: ({})
        property string vista: "texto"
        readonly property bool binario: (valorVentana.f.bytes || 0) > 0 || valorVentana.f.tipo === "blob"
        readonly property string copiable: valorVentana.binario ? (valorVentana.f.hex || "") : (valorVentana.f.texto || "")
        width: 640
        function mostrar(fila, columna) {
            valorVentana.f = rejilla.modelo.ficha(fila, columna);
            valorVentana.vista = valorVentana.f.imagen ? "imagen" : valorVentana.binario ? "hex" : "texto";
            valorVentana.title = rejilla.modelo.columnas[columna] || "";
            valorVentana.open();
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Text {
                Layout.fillWidth: true
                text: valorVentana.f.imagen ? "Imagen " + valorVentana.f.formato + " · " + valorVentana.f.ancho + " × " + valorVentana.f.alto
                                              + " píxeles · " + valorVentana.f.bytes + " bytes"
                      : valorVentana.binario ? "Datos binarios · " + valorVentana.f.bytes + " bytes"
                      : valorVentana.f.tipo === "json" ? "JSON (ordenado para leerlo)"
                      : (valorVentana.f.texto || "").length + " caracteres"
                elide: Text.ElideRight
                color: theme.ink_dim
                font.pixelSize: theme.small
                font.family: theme.ui
            }
            IconButton {
                visible: !!valorVentana.f.imagen
                text: "Imagen"
                active: valorVentana.vista === "imagen"
                onClicked: valorVentana.vista = "imagen"
            }
            IconButton {
                visible: valorVentana.binario
                text: "Bytes"
                active: valorVentana.vista === "hex"
                onClicked: valorVentana.vista = "hex"
            }
        }

        // La imagen, encajada sin agrandarla, sobre un damero gris para ver la transparencia.
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 320
            visible: valorVentana.vista === "imagen"
            color: theme.background
            radius: theme.radius_small
            clip: true
            Grid {
                id: damero
                anchors.fill: parent
                columns: Math.max(1, Math.ceil(width / 12))
                Repeater {
                    model: valorVentana.vista === "imagen" ? damero.columns * Math.ceil(320 / 12) : 0
                    delegate: Rectangle {
                        required property int index
                        width: 12
                        height: 12
                        color: (Math.floor(index / damero.columns) + index % damero.columns) % 2 ? theme.surface : theme.raised
                    }
                }
            }
            Image {
                anchors.fill: parent
                anchors.margins: 8
                source: valorVentana.vista === "imagen" ? (valorVentana.f.imagen || "") : ""
                fillMode: Image.PreserveAspectFit
                horizontalAlignment: Image.AlignHCenter
                verticalAlignment: Image.AlignVCenter
                sourceSize.width: Math.min(valorVentana.f.ancho || 0, 2048)
                asynchronous: true
                smooth: false
                cache: false
            }
        }

        ScrollView {
            Layout.fillWidth: true
            Layout.preferredHeight: 320
            visible: valorVentana.vista !== "imagen"
            TextArea {
                readOnly: true
                text: valorVentana.vista === "hex" ? (valorVentana.f.hex || "") : (valorVentana.f.texto || "")
                wrapMode: valorVentana.vista === "hex" ? TextEdit.NoWrap : TextEdit.WrapAnywhere
                selectByMouse: true
                color: theme.ink
                font.family: theme.mono
                font.pixelSize: theme.small
                background: Rectangle { color: theme.background; radius: theme.radius_small }
            }
        }
        botones: [
            Item { Layout.fillWidth: true },
            IconButton {
                iconName: "copy"
                text: valorVentana.binario ? "Copiar los bytes" : "Copiar"
                onClicked: { app.copyText(valorVentana.copiable); valorVentana.close(); }
            }
        ]
    }
}
