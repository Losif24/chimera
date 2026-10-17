// VentanaSinMarco.qml — la ventana de una app de Chimera con barra de título propia.
//
// Sin el marco del sistema, Windows deja de hacer varias cosas que hay que
// devolverle a mano: minimizar desde la barra de tareas, maximizar sin
// taparla, redimensionar por los bordes y restaurar al arrastrar. Aquí están
// una vez; cada app pone su barra (con `AsaVentana` y `BotonesVentana`) y su
// contenido. Lo único que pinta es el marco de 1 px.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Window

ApplicationWindow {
    id: ventana

    // Siempre ventana propia, no «propiedad» de otra: siendo transitoria,
    // Windows la escondía al minimizar la otra y quedaban dos a medias.
    transientParent: null
    // Con `WindowMinimizeButtonHint`: Windows sólo minimiza al pulsar el botón
    // de la barra de tareas si la ventana tiene WS_MINIMIZEBOX, y una ventana
    // sin marco no lo lleva salvo que se pida. Maximizada a mano respeta la
    // barra de tareas (comprobado, Qt 6.10).
    flags: Qt.Window | Qt.FramelessWindowHint | Qt.WindowMinimizeButtonHint | Qt.WindowMaximizeButtonHint

    //: Win+flecha, arrastrar a un borde y los diseños de Windows 11 piden estilos que Qt no
    //: pone a una ventana sin marco (ver `ventana_nativa.py`). Una vez, al verse por primera vez.
    property bool _nativaLista: false
    onVisibleChanged: {
        if (!visible || ventana._nativaLista) return;
        ventana._nativaLista = true;
        ventanaNativa.preparar(ventana);
    }
    //: Cambiar las banderas (siempre encima) puede rehacer los estilos de Windows.
    onFlagsChanged: if (visible && ventana._nativaLista) Qt.callLater(function() { ventanaNativa.preparar(ventana); })

    //: Los avisos al pararse encima (`ToolTip`) con los colores del tema: sin esto salen con los del
    //: sistema, blancos dentro de una ventana oscura. Sólo esos dos papeles de la paleta.
    palette.toolTipBase: theme.overlay
    palette.toolTipText: theme.ink

    // ── maximizar a mano ─────────────────────────────────────────────────────
    // El maximizado nativo sobre una ventana sin marco falla en Qt 6.10
    // (probado aparte): queda 24 px desplazada, pisando la barra de tareas, y
    // restaurar no vuelve a ningún tamaño. Aquí «maximizar» es ocupar el área
    // útil de la pantalla y «restaurar», volver a la geometría guardada.
    property bool _maximized: false
    property rect _normalGeometry: Qt.rect(0, 0, 0, 0)
    //: También cuenta el maximizado nativo, el que hace Windows al acoplar.
    readonly property bool _isMaximized: ventana._maximized || ventana.visibility === Window.Maximized

    function _maximize() {
        if (!ventana._maximized && ventana.visible)
            ventana._normalGeometry = Qt.rect(ventana.x, ventana.y, ventana.width, ventana.height);
        var area = pantallas.areaUtil(ventana.x + ventana.width / 2, ventana.y + ventana.height / 2);
        ventana._maximized = true;
        ventana.x = area.x;
        ventana.y = area.y;
        ventana.width = area.width;
        ventana.height = area.height;
    }

    function _restore() {
        if (ventana.visibility === Window.Maximized) { ventana.showNormal(); return; }
        ventana._maximized = false;
        var area = pantallas.areaUtil(ventana.x + ventana.width / 2, ventana.y + ventana.height / 2);
        var g = ventana._normalGeometry;
        // Sin tamaño guardado —nació maximizada— o uno que no cabe: 80 %, centrada.
        if (g.width < ventana.minimumWidth || g.width > area.width || g.height > area.height) {
            var w = Math.round(area.width * 0.8), h = Math.round(area.height * 0.8);
            g = Qt.rect(area.x + Math.round((area.width - w) / 2),
                        area.y + Math.round((area.height - h) / 2), w, h);
        }
        ventana.x = g.x;
        ventana.y = g.y;
        ventana.width = g.width;
        ventana.height = g.height;
    }

    function _toggleMaximized() {
        if (ventana._isMaximized) ventana._restore();
        else ventana._maximize();
    }

    // Arrastrar la barra con la ventana maximizada la restaura bajo el cursor
    // —el mismo punto relativo de la barra—, como hace Windows.
    function _restoreForDrag(pointerX) {
        var ratio = pointerX / Math.max(1, ventana.width);
        var globalX = ventana.x + pointerX;
        ventana._restore();
        ventana.x = Math.round(globalX - ventana.width * ratio);
        ventana.y = pantallas.areaUtil(globalX, ventana.y + 1).y;
    }

    //: Sin marco del sistema tampoco hay bordes con los que redimensionar.
    component ResizeEdge: MouseArea {
        property int edges: 0
        onPressed: ventana.startSystemResize(edges)
    }

    // Bordes para redimensionar y un marco de 1 px, sólo con la ventana sin
    // maximizar: sin marco del sistema no habría ni lo uno ni lo otro.
    Item {
        anchors.fill: parent
        z: 100000
        visible: ventana.visibility === Window.Windowed && !ventana._maximized

        Rectangle {
            anchors.fill: parent
            color: "transparent"
            border.width: 1
            border.color: theme.border_strong
        }
        ResizeEdge { edges: Qt.LeftEdge; cursorShape: Qt.SizeHorCursor; x: 0; y: 8; width: 5; height: parent.height - 16 }
        ResizeEdge { edges: Qt.RightEdge; cursorShape: Qt.SizeHorCursor; x: parent.width - 5; y: 8; width: 5; height: parent.height - 16 }
        ResizeEdge { edges: Qt.TopEdge; cursorShape: Qt.SizeVerCursor; x: 8; y: 0; width: parent.width - 16; height: 4 }
        ResizeEdge { edges: Qt.BottomEdge; cursorShape: Qt.SizeVerCursor; x: 8; y: parent.height - 5; width: parent.width - 16; height: 5 }
        ResizeEdge { edges: Qt.TopEdge | Qt.LeftEdge; cursorShape: Qt.SizeFDiagCursor; x: 0; y: 0; width: 8; height: 8 }
        ResizeEdge { edges: Qt.TopEdge | Qt.RightEdge; cursorShape: Qt.SizeBDiagCursor; x: parent.width - 8; y: 0; width: 8; height: 8 }
        ResizeEdge { edges: Qt.BottomEdge | Qt.LeftEdge; cursorShape: Qt.SizeBDiagCursor; x: 0; y: parent.height - 8; width: 8; height: 8 }
        ResizeEdge { edges: Qt.BottomEdge | Qt.RightEdge; cursorShape: Qt.SizeFDiagCursor; x: parent.width - 8; y: parent.height - 8; width: 8; height: 8 }
    }
}
