// DbDiagramaER.qml — el modelo entidad-relación (Chen) dentro del lienzo de `DbDiagrama`:
// entidades (doble rectángulo si son débiles), rombos de relación (dobles si la identifican),
// atributos en elipse (la clave subrayada; la parcial, a trazos) y la cardinalidad junto a
// cada entidad. Línea doble = participación total. Lo coloca `db/diagrama_er.py`; las líneas
// siguen la geometría de `db/diagrama_svg.py`, así el SVG sale igual que la ventana.
import QtQuick
import QtQuick.Shapes

Item {
    id: er

    //: El `DbDiagrama` que lo contiene: registro de figuras, foco, búsqueda y paleta.
    property var diagrama: null
    //: Lo que devuelve `diagrama_er.diagrama_er` (nodos y líneas).
    property var datos: null
    readonly property var pal: er.diagrama ? er.diagrama.pal : ({})
    readonly property var letra: er.diagrama ? er.diagrama.letra : ({ titulo: 15, nombre: 13, fila: 12 })
    //: Cuánto se comban las líneas repetidas entre la misma pareja (relación consigo misma).
    readonly property real comba: 70

    function control(ex, ey, rx, ry, lado) {
        var largo = Math.hypot(rx - ex, ry - ey) || 1;
        return Qt.point((ex + rx) / 2 - (ry - ey) / largo * lado * er.comba,
                        (ey + ry) / 2 + (rx - ex) / largo * lado * er.comba);
    }
    function punto(ex, ey, rx, ry, lado, t) {
        var q = er.control(ex, ey, rx, ry, lado), u = 1 - t;
        return Qt.point(u * u * ex + 2 * u * t * q.x + t * t * rx, u * u * ey + 2 * u * t * q.y + t * t * ry);
    }
    //: Dónde va la cardinalidad: 12 px después de salir de la entidad (w × h), a un lado.
    function rotulo(ex, ey, rx, ry, lado, w, h) {
        var t = 0, p;
        for (; t < 1; t += 0.01) {
            p = er.punto(ex, ey, rx, ry, lado, t);
            if (Math.abs(p.x - ex) > w / 2 || Math.abs(p.y - ey) > h / 2) break;
        }
        var salida = er.punto(ex, ey, rx, ry, lado, t);
        for (; t < 1; t += 0.01) {
            p = er.punto(ex, ey, rx, ry, lado, t);
            if (Math.hypot(p.x - salida.x, p.y - salida.y) >= 12) break;
        }
        p = er.punto(ex, ey, rx, ry, lado, t);
        var p2 = er.punto(ex, ey, rx, ry, lado, Math.min(1, t + 0.01));
        var largo = Math.hypot(p2.x - p.x, p2.y - p.y) || 1;
        var nx = -(p2.y - p.y) / largo, ny = (p2.x - p.x) / largo;
        var signo = lado ? (lado > 0 ? 1 : -1) : (ny < 0 ? 1 : -1);
        return Qt.point(p.x + nx * 9 * signo, p.y + ny * 9 * signo);
    }

    // ── las líneas entre entidades y relaciones: debajo de las figuras ──
    Repeater {
        model: er.datos && er.datos.lineas ? er.datos.lineas : []
        delegate: Item {
            id: linea
            required property var modelData
            readonly property Item e: er.diagrama._items[modelData.entidad] || null
            readonly property Item r: er.diagrama._items[modelData.relacion] || null
            readonly property real ex: linea.e ? linea.e.x + linea.e.modelData.cx : 0
            readonly property real ey: linea.e ? linea.e.y + linea.e.modelData.cy : 0
            readonly property real rx: linea.r ? linea.r.x + linea.r.modelData.cx : 0
            readonly property real ry: linea.r ? linea.r.y + linea.r.modelData.cy : 0
            readonly property point q: er.control(linea.ex, linea.ey, linea.rx, linea.ry, modelData.lado)
            readonly property bool viva: !!er.diagrama._foco
                && (modelData.entidad === er.diagrama._foco || modelData.relacion === er.diagrama._foco)
            readonly property bool apagada: (!!er.diagrama._foco && !linea.viva)
                || (!!er.diagrama._halladas && !er.diagrama._halladas[modelData.entidad] && !er.diagrama._halladas[modelData.relacion])
            property real atenuado: linea.apagada ? 0.18 : 1
            Behavior on atenuado { NumberAnimation { duration: 160 } }
            visible: !!linea.e && !!linea.r
            z: linea.viva ? 3 : 0
            opacity: er.diagrama._entradaFlechas * linea.atenuado

            Shape {
                preferredRendererType: Shape.CurveRenderer
                ShapePath {
                    strokeColor: er.pal.tinta
                    strokeWidth: linea.modelData.total ? (linea.viva ? 5 : 4.2) : (linea.viva ? 2 : 1.2)
                    fillColor: "transparent"
                    startX: linea.ex
                    startY: linea.ey
                    PathQuad { x: linea.rx; y: linea.ry; controlX: linea.q.x; controlY: linea.q.y }
                }
                // Participación total: el hueco que convierte la raya gruesa en dos.
                ShapePath {
                    strokeColor: linea.modelData.total ? er.pal.fondo : "transparent"
                    strokeWidth: linea.modelData.total ? 1.8 : -1
                    fillColor: "transparent"
                    startX: linea.ex
                    startY: linea.ey
                    PathQuad { x: linea.rx; y: linea.ry; controlX: linea.q.x; controlY: linea.q.y }
                }
            }
            Text {
                readonly property point p: linea.e && linea.r
                    ? er.rotulo(linea.ex, linea.ey, linea.rx, linea.ry, linea.modelData.lado, linea.e.modelData.w, linea.e.modelData.h)
                    : Qt.point(0, 0)
                x: p.x - implicitWidth / 2
                y: p.y - implicitHeight / 2
                text: er.diagrama.minmax ? "(" + linea.modelData.min + "," + linea.modelData.max + ")" : linea.modelData.card
                color: er.pal.tinta
                renderType: Text.CurveRendering
                font.pixelSize: er.letra.fila
                font.family: theme.ui
                font.weight: Font.Bold
            }
            // El papel, si la relación es consigo misma («jefe»).
            Text {
                readonly property point p: er.punto(linea.ex, linea.ey, linea.rx, linea.ry, linea.modelData.lado, 0.5)
                visible: linea.modelData.rol !== ""
                x: p.x - implicitWidth / 2
                y: p.y - implicitHeight - 4
                text: linea.modelData.rol
                color: er.pal.tenue
                renderType: Text.CurveRendering
                font.pixelSize: er.letra.fila
                font.family: theme.ui
                font.italic: true
            }
        }
    }

    // ── las figuras, con sus atributos alrededor ──
    Repeater {
        model: er.datos && er.datos.nodos ? er.datos.nodos : []
        delegate: Item {
            id: nodo
            required property var modelData
            required property int index
            readonly property string nombre: modelData.nombre
            readonly property bool entidad: modelData.clase === "entidad"
            readonly property bool enFoco: er.diagrama._foco === nodo.nombre
            readonly property bool elegidaAqui: er.diagrama.elegida === nodo.nombre
            readonly property bool hallada: !!er.diagrama._halladas && !!er.diagrama._halladas[nodo.nombre]
            readonly property real cx: modelData.cx
            readonly property real cy: modelData.cy
            readonly property real w: modelData.w
            readonly property real h: modelData.h
            readonly property color trazo: nodo.enFoco || nodo.hallada || raton.containsMouse ? er.pal.tinta : er.pal.tenue
            readonly property real grosor: nodo.enFoco || nodo.hallada ? 1.8 : 1.2
            //: 0 → 1 al aparecer (una tras otra, deprisa).
            property real entrada: 0
            property real atenuado: er.diagrama._encendida(nodo.nombre) ? 1 : 0.28
            Behavior on atenuado { NumberAnimation { duration: 160 } }
            x: modelData.x
            y: modelData.y
            Behavior on x { enabled: er.diagrama._animarPosiciones; NumberAnimation { duration: 420; easing.type: Easing.OutCubic } }
            Behavior on y { enabled: er.diagrama._animarPosiciones; NumberAnimation { duration: 420; easing.type: Easing.OutCubic } }
            z: raton.drag.active ? 5 : 1
            width: modelData.ancho
            height: modelData.alto
            opacity: nodo.entrada * nodo.atenuado
            scale: 0.92 + 0.08 * nodo.entrada

            SequentialAnimation {
                id: aparecer
                PauseAnimation { duration: Math.min(nodo.index * 16, 480) }
                NumberAnimation { target: nodo; property: "entrada"; to: 1; duration: 340; easing.type: Easing.OutCubic }
            }
            Component.onCompleted: {
                var quieta = er.diagrama._sinEntrada;
                er.diagrama._registrar(nodo);
                if (quieta) nodo.entrada = 1;
                else aparecer.start();
            }

            // Las rayas de los atributos, del centro de la figura al de cada elipse.
            Shape {
                visible: nodo.modelData.atributos.length > 0
                ShapePath {
                    strokeColor: er.pal.bordeFuerte
                    strokeWidth: 1
                    fillColor: "transparent"
                    PathMultiline {
                        paths: nodo.modelData.atributos.map(function(a) {
                            return [Qt.point(nodo.cx, nodo.cy), Qt.point(a.x + a.w / 2, a.y + a.h / 2)];
                        })
                    }
                }
            }
            Repeater {
                model: nodo.modelData.atributos
                delegate: Rectangle {
                    id: atributo
                    required property var modelData
                    x: modelData.x
                    y: modelData.y
                    width: modelData.w
                    height: modelData.h
                    radius: height / 2
                    color: er.pal.tarjeta
                    border.width: 1
                    border.color: modelData.mas ? er.pal.borde : er.pal.bordeFuerte
                    Text {
                        id: atributoTexto
                        anchors.centerIn: parent
                        width: Math.min(implicitWidth, parent.width * 0.8 - 6)
                        text: atributo.modelData.nombre
                        elide: Text.ElideRight
                        color: atributo.modelData.mas ? er.pal.debil : er.pal.tinta
                        renderType: Text.CurveRendering
                        font.pixelSize: er.letra.fila
                        font.family: theme.ui
                        font.italic: atributo.modelData.mas
                        font.underline: atributo.modelData.clave
                    }
                    // La clave parcial de una entidad débil: subrayada a trazos.
                    Shape {
                        visible: atributo.modelData.parcial
                        ShapePath {
                            strokeColor: er.pal.tinta
                            strokeWidth: 1
                            strokeStyle: ShapePath.DashLine
                            dashPattern: [2.5, 2]
                            fillColor: "transparent"
                            startX: atributoTexto.x
                            startY: atributoTexto.y + atributoTexto.height - 1.5
                            PathLine { x: atributoTexto.x + atributoTexto.width; y: atributoTexto.y + atributoTexto.height - 1.5 }
                        }
                    }
                }
            }

            // La entidad: un rectángulo (doble si es débil).
            Rectangle {
                visible: nodo.entidad
                x: nodo.cx - nodo.w / 2
                y: nodo.cy - nodo.h / 2
                width: nodo.w
                height: nodo.h
                radius: 2
                color: nodo.elegidaAqui ? er.pal.invertido : er.pal.tarjeta
                Behavior on color { ColorAnimation { duration: 160 } }
                border.width: nodo.grosor
                border.color: nodo.trazo
                Rectangle {
                    visible: nodo.modelData.debil
                    anchors.fill: parent
                    anchors.margins: 3.5
                    radius: 1
                    color: "transparent"
                    border.width: 1
                    border.color: nodo.elegidaAqui ? er.pal.tintaInvertida : nodo.trazo
                }
            }
            // La relación: un rombo (doble si identifica a una entidad débil).
            Shape {
                visible: !nodo.entidad
                preferredRendererType: Shape.CurveRenderer
                ShapePath {
                    strokeColor: nodo.trazo
                    strokeWidth: nodo.grosor
                    fillColor: nodo.elegidaAqui ? er.pal.invertido : er.pal.tarjeta
                    joinStyle: ShapePath.MiterJoin
                    PathPolyline {
                        path: [Qt.point(nodo.cx, nodo.cy - nodo.h / 2), Qt.point(nodo.cx + nodo.w / 2, nodo.cy),
                               Qt.point(nodo.cx, nodo.cy + nodo.h / 2), Qt.point(nodo.cx - nodo.w / 2, nodo.cy),
                               Qt.point(nodo.cx, nodo.cy - nodo.h / 2)]
                    }
                }
                ShapePath {
                    id: interior
                    readonly property real f: 1 - 10 / Math.max(20, nodo.w)
                    strokeColor: nodo.modelData.debil ? (nodo.elegidaAqui ? er.pal.tintaInvertida : nodo.trazo) : "transparent"
                    strokeWidth: nodo.modelData.debil ? 1 : -1
                    fillColor: "transparent"
                    joinStyle: ShapePath.MiterJoin
                    PathPolyline {
                        path: [Qt.point(nodo.cx, nodo.cy - nodo.h / 2 * interior.f), Qt.point(nodo.cx + nodo.w / 2 * interior.f, nodo.cy),
                               Qt.point(nodo.cx, nodo.cy + nodo.h / 2 * interior.f), Qt.point(nodo.cx - nodo.w / 2 * interior.f, nodo.cy),
                               Qt.point(nodo.cx, nodo.cy - nodo.h / 2 * interior.f)]
                    }
                }
            }
            Text {
                x: nodo.cx - width / 2
                y: nodo.cy - height / 2
                width: nodo.entidad ? nodo.w - 16 : nodo.w * 0.62
                horizontalAlignment: Text.AlignHCenter
                text: nodo.modelData.texto
                elide: Text.ElideMiddle
                color: nodo.elegidaAqui ? er.pal.tintaInvertida : er.pal.tinta
                renderType: Text.CurveRendering
                font.pixelSize: nodo.entidad ? er.letra.titulo : er.letra.nombre
                font.family: theme.ui
                font.weight: nodo.entidad ? Font.DemiBold : Font.Normal
            }

            // Sólo la figura se agarra: sobre los atributos, arrastrar sigue moviendo el lienzo.
            MouseArea {
                id: raton
                property bool movida: false
                x: nodo.cx - nodo.w / 2
                y: nodo.cy - nodo.h / 2
                width: nodo.w
                height: nodo.h
                hoverEnabled: true
                preventStealing: true
                drag.target: nodo
                drag.minimumX: 0
                drag.minimumY: 0
                drag.threshold: 6
                cursorShape: drag.active ? Qt.ClosedHandCursor : Qt.PointingHandCursor
                onPressed: movida = false
                onPositionChanged: if (drag.active) movida = true
                onReleased: if (movida) er.diagrama._soltada(nodo)
                onEntered: er.diagrama.resaltada = nodo.nombre
                onExited: if (er.diagrama.resaltada === nodo.nombre) er.diagrama.resaltada = ""
                onClicked: if (!movida) er.diagrama.elegir(nodo.elegidaAqui ? "" : nodo.nombre)
                onDoubleClicked: er.diagrama.abrirTabla(nodo.modelData.tabla, "datos")
            }
        }
    }
}
