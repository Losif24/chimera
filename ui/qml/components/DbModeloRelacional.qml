// DbModeloRelacional.qml — el modelo relacional de la base, dibujado como en clase: cada tabla
// es una fila de celdas (la clave subrayada, las foráneas en cursiva) y cada clave foránea, una
// flecha hasta la columna a la que apunta, con su cardinalidad y qué pasa al borrar. El dibujo
// sale de `diagrama_svg.relacional` (el mismo que se copia o se guarda).
// - Un clic en una tabla deja encendidas sólo ella y sus vecinas; doble clic abre su estructura.
// - Pasar por una celda explica la columna; Ctrl+rueda acerca y aleja.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Window

Item {
    id: rel

    property string ruta: ""
    //: Lo que se escribe en el buscador del diagrama: lo que no lo contiene sale apagado.
    property string filtro: ""
    //: Con el tipo debajo de cada atributo.
    property bool tipos: false
    //: Colores y letra del diagrama (`DbDiagrama.paletaExportar`).
    property var paleta: ({})
    //: Lo que devuelve `DbBridge.modeloRelacional`.
    property var relaciones: []
    //: `DbBridge.estadoEsquema`: si se está leyendo, falló o la base está cerrada.
    property var estado: ({ estado: "leyendo", error: "" })
    //: La tabla pulsada: sólo ella y las que se tocan con ella quedan encendidas.
    property string foco: ""
    //: La tabla a la que se acaba de saltar: se marca un momento.
    property string marcada: ""
    //: Ctrl+rueda acerca y aleja; 1 = tamaño natural.
    property real zoom: 1
    //: Lo que devuelve `DbBridge.relacionalSvg`: {url, ancho, alto, cajas}.
    property var dibujo: ({ url: "", ancho: 0, alto: 0, cajas: [] })

    signal abrirTabla(string nombre, string vista)
    signal vaciarFiltro()

    readonly property var _vistas: {
        var f = rel.filtro.trim().toLowerCase();
        if (!f) return rel.relaciones;
        return rel.relaciones.filter(function(r) {
            return r.nombre.toLowerCase().indexOf(f) >= 0
                || r.atributos.some(function(a) { return a.nombre.toLowerCase().indexOf(f) >= 0; });
        });
    }
    readonly property int _deducidas: {
        var n = 0;
        rel.relaciones.forEach(function(r) { r.foraneas.forEach(function(fk) { if (fk.deducida) n++; }); });
        return n;
    }
    readonly property string resumen: {
        var n = rel.relaciones.length, fks = 0;
        rel.relaciones.forEach(function(r) { fks += r.foraneas.length; });
        return n === 0 ? "" : n + (n === 1 ? " relación" : " relaciones") + "  ·  " + fks
                              + (fks === 1 ? " clave foránea" : " claves foráneas")
                              + (rel._deducidas ? " (" + rel._deducidas + " deducidas)" : "")
                              + (rel._vistas.length !== n ? "  ·  " + rel._vistas.length + " a la vista" : "");
    }

    function cargar() {
        rel.estado = app.estadoEsquema(rel.ruta);
        rel.relaciones = app.modeloRelacional(rel.ruta);
        if (rel.foco && !rel.relaciones.some(function(r) { return r.nombre === rel.foco; })) rel.foco = "";
    }
    function _dibujar() {
        rel.dibujo = rel.relaciones.length ? app.relacionalSvg(rel.ruta, rel.paleta, rel.tipos, rel.filtro, rel.foco)
                                           : { url: "", ancho: 0, alto: 0, cajas: [] };
    }
    onRelacionesChanged: Qt.callLater(rel._dibujar)
    onPaletaChanged: Qt.callLater(rel._dibujar)
    onTiposChanged: Qt.callLater(rel._dibujar)
    onFiltroChanged: Qt.callLater(rel._dibujar)
    onFocoChanged: Qt.callLater(rel._dibujar)

    // Mientras se lee la estructura se pregunta de vez en cuando (por si el aviso llegó antes).
    Timer {
        interval: 700
        repeat: true
        running: rel.visible && rel.estado.estado === "leyendo"
        onTriggered: rel.cargar()
    }

    //: Lleva la vista hasta una tabla y la marca.
    function ver(nombre) {
        var c = rel._caja(nombre);
        if (!c) return;
        lienzo.contentX = Math.max(0, Math.min(lienzo.contentWidth - lienzo.width, (c.x - 24) * rel.zoom));
        lienzo.contentY = Math.max(0, Math.min(lienzo.contentHeight - lienzo.height, (c.y - 16) * rel.zoom));
        rel.marcada = nombre;
        olvidar.restart();
    }
    function _caja(nombre) {
        var cajas = rel.dibujo.cajas || [];
        for (var i = 0; i < cajas.length; i++) if (cajas[i].nombre === nombre) return cajas[i];
        return null;
    }
    //: Cambia el zoom dejando quieto el punto (x, y) de la vista.
    function acercar(factor, x, y) {
        var z = Math.max(0.3, Math.min(3, rel.zoom * factor));
        var px = (lienzo.contentX + x) / rel.zoom, py = (lienzo.contentY + y) / rel.zoom;
        rel.zoom = z;
        lienzo.contentX = Math.max(0, Math.min(lienzo.contentWidth - lienzo.width, px * z - x));
        lienzo.contentY = Math.max(0, Math.min(lienzo.contentHeight - lienzo.height, py * z - y));
    }
    //: Que quepa entero (sin pasar del 100 %).
    function ajustar() {
        if (!rel.dibujo.ancho) return;
        rel.zoom = Math.max(0.3, Math.min(1, Math.min(lienzo.width / rel.dibujo.ancho, lienzo.height / rel.dibujo.alto)));
        lienzo.contentX = 0;
        lienzo.contentY = 0;
    }
    function enfocar(nombre) { rel.foco = rel.foco === nombre ? "" : nombre; }

    //: Lo que se lee al pasar por una celda, en palabras.
    function _explica(tabla, c) {
        var t = [];
        t.push(tabla + "." + c.nombre + (c.tipo ? "  ·  " + c.tipo : ""));
        if (c.pk) t.push("Clave primaria: identifica cada fila de «" + tabla + "».");
        if (c.unica && !c.pk) t.push("No se repite entre filas.");
        if (c.destino) {
            var d = c.destino.split(".")[0];
            t.push("Apunta a " + c.destino + ": cada fila de «" + tabla + "» tiene "
                   + (c.nula ? "como mucho una" : "una") + " de «" + d + "»; una de «" + d + "» puede tener muchas.");
            var regla = { "CASCADE": "se borran también estas filas", "SET NULL": "esta columna se vacía",
                          "SET DEFAULT": "esta columna vuelve a su valor por defecto" }[(c.alBorrar || "").toUpperCase()];
            t.push("Al borrar en «" + d + "»: " + (regla || "no se deja mientras haya filas aquí que la usen") + ".");
        } else if (c.deducida) {
            t.push("Parece apuntar a " + c.deducida + " por el nombre, pero la base no lo declara: no lo comprueba.");
        }
        if (!c.pk && c.nula) t.push("Puede quedar vacía.");
        return t.join("\n");
    }

    Timer { id: olvidar; interval: 1400; onTriggered: rel.marcada = "" }

    Shortcut { sequence: "Esc"; enabled: rel.visible && rel.foco !== ""; onActivated: rel.foco = "" }

    Rectangle { anchors.fill: parent; color: rel.paleta.fondo || theme.background }

    // Sin dibujo: se dice por qué (leyendo, error, cerrada, vacía o nada casa con el filtro).
    Column {
        anchors.centerIn: parent
        width: Math.min(parent.width - 48, 460)
        spacing: 12
        visible: !lienzo.visible || rel._vistas.length === 0
        Text {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
            text: {
                var e = rel.estado.estado;
                if (e === "leyendo") return "Leyendo la estructura de la base…";
                if (e === "error") return "No se pudo leer la estructura de la base:\n" + rel.estado.error;
                if (e === "cerrada") return "La base no está conectada. Ábrela otra vez desde «Sus bases».";
                if (rel.relaciones.length === 0) return "Esta base no tiene tablas.";
                return "Ninguna tabla ni columna contiene «" + rel.filtro.trim() + "».";
            }
            color: rel.estado.estado === "error" ? theme.ink : theme.ink_dim
            font.pixelSize: theme.body
            font.family: theme.ui
        }
        Rectangle {
            anchors.horizontalCenter: parent.horizontalCenter
            visible: rel.estado.estado === "error" || (rel.estado.estado === "listo" && rel.relaciones.length > 0)
            width: reintentar.implicitWidth + 28
            height: 32
            radius: theme.radius_small
            color: botonRaton.containsMouse ? theme.raised : "transparent"
            border.width: 1
            border.color: theme.border_strong
            Text {
                id: reintentar
                anchors.centerIn: parent
                text: rel.estado.estado === "error" ? "Volver a intentar" : "Vaciar la búsqueda"
                color: theme.ink
                font.pixelSize: theme.small
                font.family: theme.ui
            }
            MouseArea {
                id: botonRaton
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: {
                    if (rel.estado.estado === "error") {
                        rel.estado = { estado: "leyendo", error: "" };
                        app.recargarEsquema(rel.ruta);
                    } else {
                        rel.vaciarFiltro();
                    }
                }
            }
        }
    }

    Flickable {
        id: lienzo
        anchors.fill: parent
        clip: true
        visible: !!rel.dibujo.url
        boundsBehavior: Flickable.StopAtBounds
        contentWidth: rel.dibujo.ancho * rel.zoom
        contentHeight: rel.dibujo.alto * rel.zoom
        ScrollBar.vertical: ThinScrollBar {}
        ScrollBar.horizontal: ThinScrollBar {}

        // Un clic en el fondo quita el foco.
        MouseArea {
            width: Math.max(lienzo.width, lienzo.contentWidth)
            height: Math.max(lienzo.height, lienzo.contentHeight)
            onClicked: rel.foco = ""
        }

        // El SVG se vuelve a dibujar a la resolución de la pantalla en cada zoom: siempre nítido.
        Image {
            width: rel.dibujo.ancho * rel.zoom
            height: rel.dibujo.alto * rel.zoom
            source: rel.dibujo.url
            sourceSize: Qt.size(Math.ceil(width * Screen.devicePixelRatio), Math.ceil(height * Screen.devicePixelRatio))
            cache: false
            smooth: true
            mipmap: false
        }

        // Cada tabla: el nombre se pulsa (foco) y cada celda se explica al pasar.
        Repeater {
            model: rel.dibujo.cajas || []
            delegate: Item {
                id: caja
                required property var modelData
                x: (modelData.x - 8) * rel.zoom
                y: (modelData.y - 4) * rel.zoom
                width: (modelData.w + 16) * rel.zoom
                height: (modelData.h + 8) * rel.zoom
                Rectangle {
                    anchors.fill: parent
                    radius: theme.radius_small
                    color: "transparent"
                    border.width: 1.5
                    border.color: theme.ink
                    opacity: rel.marcada === caja.modelData.nombre ? 1 : nombreRaton.containsMouse ? 0.35 : 0
                    Behavior on opacity { NumberAnimation { duration: theme.fast } }
                }
                MouseArea {
                    id: nombreRaton
                    width: parent.width
                    height: 28 * rel.zoom
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: rel.enfocar(caja.modelData.nombre)
                    onDoubleClicked: rel.abrirTabla(caja.modelData.nombre, "estructura")
                    ToolTip.visible: containsMouse
                    ToolTip.delay: 500
                    ToolTip.text: "«" + caja.modelData.nombre + "»: sale" + (caja.modelData.apunta === 1 ? " 1 flecha" : "n " + caja.modelData.apunta + " flechas")
                                  + " hacia otras tablas y le llega" + (caja.modelData.referenciadaPor === 1 ? " 1" : "n " + caja.modelData.referenciadaPor)
                                  + ".\nClic: ver sólo sus relaciones  ·  doble clic: abrir su estructura"
                }
                Repeater {
                    model: caja.modelData.celdas || []
                    delegate: MouseArea {
                        id: celda
                        required property var modelData
                        x: (modelData.x - caja.modelData.x + 8) * rel.zoom
                        y: 30 * rel.zoom
                        width: modelData.w * rel.zoom
                        height: caja.height - 34 * rel.zoom
                        hoverEnabled: true
                        acceptedButtons: Qt.LeftButton
                        onClicked: rel.enfocar(caja.modelData.nombre)
                        onDoubleClicked: rel.abrirTabla(caja.modelData.nombre, "estructura")
                        ToolTip.visible: containsMouse
                        ToolTip.delay: 350
                        ToolTip.text: rel._explica(caja.modelData.nombre, celda.modelData)
                    }
                }
            }
        }

        MouseArea {
            anchors.fill: parent
            acceptedButtons: Qt.NoButton
            onWheel: function(ev) {
                if (ev.modifiers & Qt.ControlModifier) {
                    rel.acercar(ev.angleDelta.y > 0 ? 1.15 : 1 / 1.15, ev.x - lienzo.contentX, ev.y - lienzo.contentY);
                    ev.accepted = true;
                } else {
                    ev.accepted = false;
                }
            }
        }
    }

    // Arriba a la derecha: qué se está viendo y cómo salir del foco; o por qué hay flechas punteadas.
    Rectangle {
        anchors.top: parent.top
        anchors.right: parent.right
        anchors.margins: 12
        visible: lienzo.visible && aviso.text !== ""
        width: Math.min(aviso.implicitWidth + 24, rel.width - 24)
        height: aviso.implicitHeight + 16
        radius: theme.radius_small
        color: theme.surface
        border.width: 1
        border.color: theme.border_strong
        Text {
            id: aviso
            anchors.fill: parent
            anchors.margins: 8
            anchors.leftMargin: 12
            anchors.rightMargin: 12
            wrapMode: Text.Wrap
            text: rel.foco
                  ? "Sólo «" + rel.foco + "» y las tablas que se tocan con ella  ·  Esc o clic en el fondo: verlas todas"
                  : rel._deducidas && rel.relaciones.every(function(r) { return !r.foraneas.some(function(f) { return !f.deducida; }); })
                    ? "Esta base no declara claves foráneas: las flechas punteadas se deducen por el nombre de las columnas."
                    : ""
            color: theme.ink
            font.pixelSize: theme.small
            font.family: theme.ui
        }
    }
}
