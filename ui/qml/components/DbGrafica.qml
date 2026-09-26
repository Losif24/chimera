// DbGrafica.qml — la gráfica de una tabla. Se eligen columnas y cómo agrupar; el SQL se
// genera a la vista y se puede editar. Un clic en una barra filtra la tabla y sus filas
// salen debajo, donde se editan como siempre (con cambios pendientes): la gráfica sólo
// lee, y su consulta corre en sólo lectura (ver `db/graficas.py`).
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import chimera 1.0

Item {
    id: grafica

    property string ruta: ""
    property string tabla: ""
    //: El modelo de la pestaña: la rejilla de abajo ES la tabla (lo pendiente es lo mismo).
    property var modelo: null
    property var colores: ({})
    property bool activa: false

    //: La barra pulsada: la tabla se filtra por ella (la pestaña lo aplica).
    signal filtrar(string condicion)
    //: Soltar la barra: la tabla vuelve al filtro que tenía.
    signal restaurarFiltro(string texto, string donde)
    signal verEnDatos()
    signal aviso(string texto)

    // ── lo que se elige ──
    property var columnas: []
    property string tipo: "barras"
    property string ejeX: ""
    property string agrupar: ""
    property string medida: "cuenta"
    property string columna: ""
    property string serie: ""
    property string orden: "eje"
    property int limite: 30
    //: El filtro de la tabla al empezar: la gráfica lo respeta y cada barra se suma a él.
    property string base: ""
    property string baseTexto: ""

    property var datos: null
    property bool cargando: false
    property bool iniciada: false
    property int _peticion: -1
    property string sqlGenerado: ""
    readonly property bool sqlEditado: sqlArea.text.trim() !== "" && sqlArea.text.trim() !== grafica.sqlGenerado.trim()
    property int serieElegida: -1
    property int categoriaElegida: -1
    //: El WHERE de la barra elegida: al redibujar se busca por él (los índices pueden moverse).
    property string filtroElegido: ""
    readonly property bool hayEleccion: grafica.categoriaElegida >= 0
    readonly property int pendientes: grafica.modelo ? grafica.modelo.pendientes : 0
    //: Con lo editado en las filas de la barra sin guardar, cambiar la gráfica lo tiraría.
    readonly property bool bloqueada: grafica.hayEleccion && grafica.pendientes > 0
    readonly property alias lienzo: lienzo
    readonly property alias sqlArea: sqlArea

    function clase(nombre) {
        for (var i = 0; i < grafica.columnas.length; i++)
            if (grafica.columnas[i].nombre === nombre) return grafica.columnas[i].clase;
        return "texto";
    }
    function nombres(filtro) {
        return grafica.columnas.filter(function(c) { return !filtro || filtro.indexOf(c.clase) >= 0; })
                               .map(function(c) { return c.nombre; });
    }
    //: Cómo se puede agrupar el eje X según lo que es (una fecha en SQLite suele ser texto).
    function opcionesAgrupar() {
        if (grafica.tipo === "puntos") return [];
        var fechas = [{ t: "Día", v: "dia" }, { t: "Semana", v: "semana" }, { t: "Mes", v: "mes" }, { t: "Año", v: "anio" }];
        var c = grafica.clase(grafica.ejeX);
        if (c === "numero") return [{ t: "Cada valor", v: "" }, { t: "Intervalos", v: "intervalos" }];
        return [{ t: c === "fecha" ? "Tal cual" : "Cada valor", v: "" }].concat(fechas);
    }
    function _porDefecto(nombre) {
        var c = grafica.clase(nombre);
        return grafica.tipo === "puntos" ? "" : c === "fecha" ? "mes" : c === "numero" && grafica.tipo === "barras" ? "intervalos" : "";
    }

    //: La primera vez que se abre la vista. Sin eje: la base mira qué es cada columna (una
    //: fecha de SQLite suele ser texto) y elige; los controles se ponen con lo que vuelve.
    function iniciar() {
        grafica.base = grafica.modelo ? grafica.modelo.filtroDonde : "";
        grafica.baseTexto = grafica.modelo ? grafica.modelo.filtroTexto : "";
        grafica.iniciada = true;
        grafica.cargando = true;
        grafica._peticion = app.graficar(grafica.ruta, grafica.tabla, grafica.pedido(), "", true);
    }
    function pedido() {
        return { x: grafica.ejeX, tipo: grafica.tipo, agrupar: grafica.agrupar, medida: grafica.medida,
                 columna: grafica.columna, serie: grafica.serie, orden: grafica.orden, limite: grafica.limite,
                 donde: grafica.base };
    }
    //: Vuelve a leer. Con `mantener`, la barra elegida sigue (tras guardar cambios, p. ej.).
    function dibujar(mantener) {
        if (!grafica.iniciada) return;
        // La primera lectura falló (una transacción abierta, se canceló…): se repite entera.
        if (!grafica.columnas.length) { grafica.iniciar(); return; }
        if (!mantener && grafica.hayEleccion) {
            if (!grafica._puedeCambiar()) return;
            grafica.soltar();
        }
        grafica.cargando = true;
        grafica._peticion = app.graficar(grafica.ruta, grafica.tabla, grafica.pedido(),
                                         grafica.sqlEditado ? sqlArea.text : "", false);
    }
    //: Al volver a la vista: si en Datos se cambió el filtro, la gráfica pasa a ser la de ese.
    function alVolver() {
        if (!grafica.iniciada || !grafica.modelo) return;
        var donde = grafica.modelo.filtroDonde, texto = grafica.modelo.filtroTexto;
        if (grafica.hayEleccion) {
            if (donde === grafica.filtroElegido) return;        // sigue filtrada por la barra
            grafica.serieElegida = -1;                          // la barra ya no es lo que se ve
            grafica.categoriaElegida = -1;
            grafica.filtroElegido = "";
        } else if (donde === grafica.base && texto === grafica.baseTexto) {
            return;
        }
        grafica.base = donde;
        grafica.baseTexto = texto;
        grafica.dibujar(true);
    }
    //: Elegir otra barra (o soltarla) vuelve a filtrar la tabla, y eso tiraría lo que está sin guardar.
    function _puedeCambiar() {
        var n = grafica.pendientes;
        if (n > 0)
            grafica.aviso("Hay " + n + (n === 1 ? " cambio" : " cambios")
                          + " sin guardar en estas filas: guárdalos (Ctrl+S) o descártalos antes de cambiar la gráfica.");
        return n === 0;
    }
    function _sinFiltro() {
        grafica.aviso(grafica.datos && grafica.datos.libre
                      ? "Con el SQL escrito a mano no se sabe qué filas son las de cada barra: el clic no filtra."
                      : "Ese valor no se puede filtrar (un BLOB o un JSON): el clic no filtra.");
    }
    //: Dónde quedó, tras redibujar, lo que filtra `f` ({s, c}), o null.
    function _buscar(f) {
        var d = grafica.datos;
        if (!d || !f) return null;
        if (d.tipo === "puntos") {
            for (var i = 0; i < (d.puntos || []).length; i++)
                if (d.puntos[i].filtro === f) return { s: -1, c: i };
            return null;
        }
        for (var s = 0; s < (d.filtros || []).length; s++)
            for (var c = 0; c < d.filtros[s].length; c++)
                if (d.filtros[s][c] === f) return { s: d.series.length > 1 ? s : -1, c: c };
        return null;
    }
    //: Cambió una opción: el SQL se vuelve a generar (lo escrito a mano se deja).
    function cambiar() {
        sqlArea.text = "";
        pedirTimer.restart();
    }
    Timer { id: pedirTimer; interval: 220; onTriggered: grafica.dibujar(false) }

    function elegir(s, c) {
        var f = grafica.datos && grafica.datos.filtros && grafica.datos.filtros[s] ? grafica.datos.filtros[s][c] : "";
        if (!f) { grafica._sinFiltro(); return; }
        var serie = grafica.datos.series.length > 1 ? s : -1;
        if (grafica.categoriaElegida === c && grafica.serieElegida === serie) {
            grafica.soltar();
            return;
        }
        if (!grafica._puedeCambiar()) return;
        grafica.serieElegida = serie;
        grafica.categoriaElegida = c;
        grafica.filtroElegido = f;
        grafica.filtrar(f);
    }
    function elegirPunto(i) {
        var pt = grafica.datos.puntos[i];
        if (!pt.filtro) { grafica._sinFiltro(); return; }
        if (grafica.categoriaElegida === i) { grafica.soltar(); return; }
        if (!grafica._puedeCambiar()) return;
        grafica.serieElegida = -1;
        grafica.categoriaElegida = i;
        grafica.filtroElegido = pt.filtro;
        grafica.filtrar(pt.filtro);
    }
    function soltar() {
        if (grafica.categoriaElegida < 0 || !grafica._puedeCambiar()) return;
        grafica.serieElegida = -1;
        grafica.categoriaElegida = -1;
        grafica.filtroElegido = "";
        grafica.restaurarFiltro(grafica.baseTexto, grafica.base);
    }
    //: Lo que se ve de la barra elegida: «2026-03 · pagado».
    readonly property string rotuloElegido: {
        if (!grafica.hayEleccion || !grafica.datos) return "";
        if (grafica.datos.tipo === "puntos") return grafica.datos.puntos[grafica.categoriaElegida].etiqueta;
        var s = grafica.serieElegida >= 0 ? grafica.datos.series[grafica.serieElegida] : "";
        return grafica.datos.categorias[grafica.categoriaElegida] + (s ? "  ·  " + s : "");
    }

    Connections {
        target: app
        function onGraficaLista(peticion, datos) {
            if (peticion !== grafica._peticion) return;
            grafica.cargando = false;
            if (datos.columnas) {
                // La primera vez: qué es cada columna y lo que la base eligió dibujar.
                grafica.columnas = datos.columnas;
                var p = datos.pedido || {};
                grafica.tipo = p.tipo || "barras";
                grafica.ejeX = p.x || "";
                grafica.agrupar = p.agrupar || "";
                grafica.medida = p.medida || "cuenta";
                grafica.columna = p.columna || "";
                grafica.serie = p.serie || "";
                grafica.orden = p.orden || "eje";
                grafica.limite = p.limite || 30;
            }
            grafica.datos = datos;
            if (!datos.error && !datos.libre) {
                grafica.sqlGenerado = datos.sql;        // antes que el texto: si no, parecería editado
                sqlArea.text = datos.sql;
            }
            if (grafica.hayEleccion) {
                // La barra elegida puede haberse movido (o ya no estar) tras guardar cambios.
                var hallada = grafica._buscar(grafica.filtroElegido);
                if (hallada) {
                    grafica.serieElegida = hallada.s;
                    grafica.categoriaElegida = hallada.c;
                } else {
                    grafica.soltar();
                }
            }
        }
    }

    Shortcut { sequence: "Esc"; enabled: grafica.activa && grafica.hayEleccion; onActivated: grafica.soltar() }

    //: Una opción del panel: rótulo encima y su control.
    component Opcion: ColumnLayout {
        id: opcion
        property string rotulo: ""
        default property alias contenido: hueco.data
        Layout.fillWidth: true
        spacing: 4
        Text {
            text: opcion.rotulo
            color: theme.ink_faint
            font.pixelSize: theme.small
            font.family: theme.ui
        }
        Item {
            id: hueco
            Layout.fillWidth: true
            Layout.preferredHeight: 30
        }
    }
    //: Bloques para elegir uno: el elegido invertido.
    component Bloques: Row {
        id: bloques
        property var opciones: []
        property string valor: ""
        signal elegido(string v)
        spacing: 2
        Repeater {
            model: bloques.opciones
            delegate: Rectangle {
                required property var modelData
                readonly property bool elegida: bloques.valor === modelData.v
                width: bloqueTexto.implicitWidth + 20
                height: 28
                radius: theme.radius_small
                color: elegida ? theme.accent : bloqueRaton.containsMouse ? theme.raised : "transparent"
                border.width: elegida ? 0 : 1
                border.color: theme.border
                Text {
                    id: bloqueTexto
                    anchors.centerIn: parent
                    text: modelData.t
                    color: parent.elegida ? theme.ink_inverse : theme.ink_dim
                    font.pixelSize: theme.small
                    font.family: theme.ui
                    font.weight: Font.DemiBold
                }
                MouseArea {
                    id: bloqueRaton
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: bloques.elegido(modelData.v)
                }
            }
        }
    }
    //: Un desplegable de {t, v}: enseña el que corresponde a `valor`.
    component Elegir: Dropdown {
        id: elegir
        property var opciones: []
        property string valor: ""
        signal elegido(string v)
        anchors.fill: parent
        // Los textos sueltos: con la lista de {t, v} y `textRole`, las opciones salían vacías.
        model: elegir.opciones.map(function(o) { return o.t; })
        // Elegir con el ratón rompe el enlace de `currentIndex`: se vuelve a poner a mano.
        function _sincronizar() {
            elegir.currentIndex = Math.max(0, elegir.opciones.findIndex(function(o) { return o.v === elegir.valor; }));
        }
        onValorChanged: _sincronizar()
        onOpcionesChanged: _sincronizar()
        Component.onCompleted: _sincronizar()
        onActivated: function(i) { elegir.elegido(elegir.opciones[i].v); }
    }

    RowLayout {
        anchors.fill: parent
        spacing: 0

        // ── el panel de la izquierda: qué se dibuja ──
        Rectangle {
            Layout.preferredWidth: Math.round(Math.max(200, Math.min(280, grafica.width * 0.25)))
            Layout.fillHeight: true
            color: theme.surface
            Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: theme.border }

            Flickable {
                anchors.fill: parent
                contentHeight: panel.implicitHeight + 32
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ThinScrollBar {}

                ColumnLayout {
                    id: panel
                    x: 16
                    y: 14
                    width: parent.width - 32
                    spacing: 14
                    enabled: !grafica.bloqueada
                    opacity: enabled ? 1 : 0.4

                    Bloques {
                        opciones: [{ t: "Barras", v: "barras" }, { t: "Líneas", v: "lineas" }, { t: "Puntos", v: "puntos" }]
                        valor: grafica.tipo
                        onElegido: function(v) {
                            grafica.tipo = v;
                            if (v === "puntos") {
                                grafica.agrupar = "";
                                if (grafica.clase(grafica.ejeX) === "texto") grafica.ejeX = (grafica.nombres(["numero", "fecha"])[0] || grafica.ejeX);
                                if (grafica.clase(grafica.columna) !== "numero") grafica.columna = grafica.nombres(["numero"])[0] || "";
                            } else if (grafica.agrupar === "intervalos" && v === "lineas") {
                                grafica.agrupar = "";
                            }
                            grafica.cambiar();
                        }
                    }
                    Opcion {
                        rotulo: grafica.tipo === "puntos" ? "Eje X" : "Eje X (lo que se agrupa)"
                        Elegir {
                            opciones: grafica.nombres(grafica.tipo === "puntos" ? ["numero", "fecha"] : null).map(function(n) { return { t: n, v: n }; })
                            valor: grafica.ejeX
                            onElegido: function(v) { grafica.ejeX = v; grafica.agrupar = grafica._porDefecto(v); grafica.cambiar(); }
                        }
                    }
                    Opcion {
                        visible: grafica.tipo !== "puntos"
                        rotulo: "Agrupar"
                        Elegir {
                            opciones: grafica.opcionesAgrupar()
                            valor: grafica.agrupar
                            onElegido: function(v) { grafica.agrupar = v; grafica.cambiar(); }
                        }
                    }
                    Opcion {
                        visible: grafica.tipo !== "puntos"
                        rotulo: "Medida"
                        Elegir {
                            opciones: [{ t: "Filas (cuántas)", v: "cuenta" }, { t: "Distintos de…", v: "distintos" },
                                       { t: "Suma de…", v: "suma" }, { t: "Media de…", v: "media" },
                                       { t: "Mínimo de…", v: "minimo" }, { t: "Máximo de…", v: "maximo" }]
                            valor: grafica.medida
                            onElegido: function(v) {
                                grafica.medida = v;
                                var validas = grafica.nombres(v === "suma" || v === "media" ? ["numero"] : null);
                                if (v !== "cuenta" && validas.indexOf(grafica.columna) < 0) grafica.columna = validas[0] || "";
                                grafica.cambiar();
                            }
                        }
                    }
                    Opcion {
                        visible: grafica.tipo === "puntos" || grafica.medida !== "cuenta"
                        rotulo: grafica.tipo === "puntos" ? "Eje Y" : "De la columna"
                        Elegir {
                            opciones: grafica.nombres(grafica.tipo === "puntos" || grafica.medida === "suma" || grafica.medida === "media"
                                                      ? ["numero"] : null).map(function(n) { return { t: n, v: n }; })
                            valor: grafica.columna
                            onElegido: function(v) { grafica.columna = v; grafica.cambiar(); }
                        }
                    }
                    Opcion {
                        visible: grafica.tipo !== "puntos"
                        rotulo: "Una serie por cada valor de"
                        Elegir {
                            opciones: [{ t: "Ninguna", v: "" }].concat(grafica.nombres(null).filter(function(n) { return n !== grafica.ejeX; })
                                                                      .map(function(n) { return { t: n, v: n }; }))
                            valor: grafica.serie
                            onElegido: function(v) { grafica.serie = v; grafica.cambiar(); }
                        }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        visible: grafica.tipo !== "puntos" && grafica.agrupar !== "intervalos"
                        spacing: 10
                        Opcion {
                            // Las líneas van siempre en el orden del eje.
                            visible: grafica.tipo === "barras"
                            rotulo: "Orden"
                            Bloques {
                                opciones: [{ t: "Eje", v: "eje" }, { t: "Valor", v: "valor" }]
                                valor: grafica.orden
                                onElegido: function(v) { grafica.orden = v; grafica.cambiar(); }
                            }
                        }
                        Opcion {
                            Layout.preferredWidth: 90
                            Layout.fillWidth: false
                            rotulo: "Mostrar"
                            Elegir {
                                opciones: [10, 20, 30, 50, 100, 200, 500].map(function(n) { return { t: String(n), v: String(n) }; })
                                valor: String(grafica.limite)
                                onElegido: function(v) { grafica.limite = parseInt(v); grafica.cambiar(); }
                            }
                        }
                    }

                    // El filtro que tenía la tabla: la gráfica lo respeta (o se quita).
                    ColumnLayout {
                        Layout.fillWidth: true
                        visible: grafica.base !== "" || grafica.baseTexto !== ""
                        spacing: 6
                        Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: theme.border }
                        Text {
                            Layout.fillWidth: true
                            text: grafica.base !== "" ? "Sólo las filas de:  WHERE " + grafica.base
                                  : "La búsqueda «" + grafica.baseTexto + "» de la tabla no se aplica a la gráfica."
                            wrapMode: Text.WrapAnywhere
                            maximumLineCount: 4
                            elide: Text.ElideRight
                            color: theme.ink_dim
                            font.pixelSize: theme.small
                            font.family: grafica.base !== "" ? theme.mono : theme.ui
                        }
                        IconButton {
                            visible: grafica.base !== ""
                            quiet: true
                            text: "Toda la tabla"
                            onClicked: { grafica.soltar(); grafica.base = ""; grafica.baseTexto = ""; grafica.cambiar(); }
                        }
                    }
                }
            }

            // Por qué no se puede tocar nada: lo editado en las filas de la barra se perdería.
            Rectangle {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.margins: 12
                visible: grafica.bloqueada
                height: bloqueoTexto.implicitHeight + 16
                radius: theme.radius_small
                color: theme.accent
                Text {
                    id: bloqueoTexto
                    x: 10
                    y: 8
                    width: parent.width - 20
                    text: (grafica.pendientes === 1 ? "1 cambio sin guardar" : grafica.pendientes + " cambios sin guardar")
                          + " en las filas de la barra: guárdalos o descártalos para cambiar la gráfica."
                    wrapMode: Text.WordWrap
                    color: theme.ink_inverse
                    font.pixelSize: theme.small
                    font.family: theme.ui
                }
            }
        }

        // ── la gráfica, su SQL y las filas de lo elegido ──
        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            RowLayout {
                Layout.fillWidth: true
                Layout.preferredHeight: 34
                Layout.leftMargin: 16
                Layout.rightMargin: 8
                spacing: 8
                Text {
                    Layout.fillWidth: true
                    text: grafica.cargando && !grafica.datos ? "dibujando…"
                          : !grafica.datos || grafica.datos.error ? ""
                          : (grafica.datos.tipo === "puntos" ? grafica.datos.ejeY + " según " + grafica.datos.ejeX
                             : grafica.datos.ejeY + " por " + grafica.datos.ejeX)
                            + (grafica.datos.cortada ? "   ·   " + grafica.datos.cortada : "")
                    elide: Text.ElideRight
                    color: theme.ink_dim
                    font.pixelSize: theme.small
                    font.family: theme.ui
                }
                Text {
                    visible: grafica.cargando || (!!grafica.datos && grafica.datos.ms !== undefined)
                    text: grafica.cargando ? "leyendo…" : grafica.datos ? grafica.datos.ms + " ms" : ""
                    color: theme.ink_faint
                    font.pixelSize: theme.tiny
                    font.family: theme.mono
                }
                // En una tabla enorme puede tardar, y mientras tanto la base no atiende otra cosa.
                IconButton {
                    visible: grafica.cargando
                    quiet: true
                    text: "Cancelar"
                    onClicked: app.cancelar(grafica.ruta)
                }
                IconButton {
                    quiet: true
                    iconName: "image"
                    iconSize: 14
                    tip: "Guardar la gráfica como imagen (PNG)"
                    enabled: !!grafica.datos && !grafica.datos.error
                    onClicked: guardarComo.open()
                }
            }

            Rectangle {
                id: marco
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumHeight: 160
                color: theme.background

                GraficaDb {
                    id: lienzo
                    anchors.fill: parent
                    anchors.margins: 8
                    datos: grafica.datos || ({})
                    tinta: theme.ink
                    tenue: theme.ink_faint
                    rejilla: theme.border
                    fondo: theme.background
                    familia: theme.ui
                    mono: theme.mono
                    tamano: theme.small
                    serieElegida: grafica.serieElegida
                    categoriaElegida: grafica.categoriaElegida
                    onPulsada: function(s, c) { grafica.elegir(s, c); }
                    onPulsadoPunto: function(i) { grafica.elegirPunto(i); }
                    onPulsadoFondo: grafica.soltar()
                }

                Text {
                    anchors.centerIn: parent
                    width: Math.min(parent.width - 60, 560)
                    visible: !!grafica.datos && (!!grafica.datos.error
                             || (grafica.datos.tipo === "puntos" ? (grafica.datos.puntos || []).length === 0
                                                                 : (grafica.datos.categorias || []).length === 0))
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    text: !grafica.datos ? "" : grafica.datos.error ? grafica.datos.error : "No hay filas que dibujar."
                    color: theme.ink_dim
                    font.pixelSize: theme.body
                    font.family: theme.ui
                }

                // Lo que hay bajo el ratón.
                Rectangle {
                    id: pistaCaja
                    readonly property var p: lienzo.pista
                    visible: !!p.titulo
                    x: Math.min(lienzo.x + (p.x || 0) + 14, marco.width - width - 6)
                    y: Math.max(4, lienzo.y + (p.y || 0) - height - 10)
                    width: pistaColumna.implicitWidth + 20
                    height: pistaColumna.implicitHeight + 14
                    radius: theme.radius
                    color: theme.overlay
                    border.width: 1
                    border.color: theme.border_strong
                    Column {
                        id: pistaColumna
                        x: 10
                        y: 7
                        spacing: 2
                        Text { text: pistaCaja.p.titulo || ""; color: theme.ink; font.pixelSize: theme.small; font.family: theme.ui; font.weight: Font.DemiBold }
                        Text { text: pistaCaja.p.valor || ""; color: theme.ink_dim; font.pixelSize: theme.small; font.family: theme.mono }
                        Text {
                            text: pistaCaja.p.filtra ? "clic: ver sus filas"
                                  : grafica.datos && grafica.datos.libre ? "SQL a mano: el clic no filtra"
                                  : "este valor no se puede filtrar"
                            color: theme.ink_faint
                            font.pixelSize: theme.tiny
                            font.family: theme.ui
                        }
                    }
                }
            }

            // ── el SQL, a la vista y editable ──
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 1
                color: theme.border
            }
            RowLayout {
                Layout.fillWidth: true
                Layout.preferredHeight: 30
                Layout.leftMargin: 16
                Layout.rightMargin: 8
                spacing: 8
                RotuloSeccion { text: "SQL"; bottomPadding: 0 }
                Rectangle {
                    visible: grafica.sqlEditado
                    implicitWidth: editadoTexto.implicitWidth + 14
                    implicitHeight: 18
                    radius: 9
                    color: theme.accent
                    Text {
                        id: editadoTexto
                        anchors.centerIn: parent
                        text: "EDITADO A MANO"
                        color: theme.ink_inverse
                        font.pixelSize: theme.tiny
                        font.family: theme.ui
                        font.weight: Font.Bold
                    }
                }
                Text {
                    Layout.fillWidth: true
                    text: grafica.sqlEditado ? "devuelve x y valor (o x, serie y valor); el clic no filtrará"
                                             : "se genera con lo elegido; sólo lectura"
                    elide: Text.ElideRight
                    color: theme.ink_faint
                    font.pixelSize: theme.tiny
                    font.family: theme.ui
                }
                IconButton {
                    visible: grafica.sqlEditado
                    quiet: true
                    text: "Volver al generado"
                    onClicked: { sqlArea.text = grafica.sqlGenerado; grafica.dibujar(false); }
                }
                IconButton {
                    iconName: "run"
                    text: "Dibujar  (Ctrl+Intro)"
                    enabled: !grafica.cargando
                    onClicked: grafica.dibujar(false)
                }
            }
            ScrollView {
                Layout.fillWidth: true
                Layout.preferredHeight: 104
                clip: true
                ScrollBar.vertical: ThinScrollBar {}
                TextArea {
                    id: sqlArea
                    leftPadding: 16
                    topPadding: 6
                    wrapMode: TextEdit.NoWrap
                    selectByMouse: true
                    color: theme.ink
                    selectionColor: theme.selection
                    selectedTextColor: theme.ink
                    font.family: theme.mono
                    font.pixelSize: theme.small
                    background: Rectangle { color: theme.background }
                    CodeHighlighter {
                        textDocument: sqlArea.textDocument
                        language: "SQL"
                        conditionalColor: grafica.colores.conditional || theme.ink
                        keywordColor: grafica.colores.keyword || theme.ink
                        commentColor: grafica.colores.comment || theme.ink_faint
                        stringColor: grafica.colores.string || theme.ink
                        numberColor: grafica.colores.number || theme.ink
                        functionColor: grafica.colores.function || theme.ink
                        decoratorColor: grafica.colores.decorator || theme.ink
                    }
                    Keys.onPressed: function(evento) {
                        if ((evento.key === Qt.Key_Return || evento.key === Qt.Key_Enter) && (evento.modifiers & Qt.ControlModifier)) {
                            grafica.dibujar(false);
                            evento.accepted = true;
                        }
                    }
                }
            }

            // ── las filas de la barra elegida: la tabla misma, filtrada ──
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 1
                visible: grafica.hayEleccion
                color: theme.border_strong
            }
            RowLayout {
                Layout.fillWidth: true
                Layout.preferredHeight: 32
                Layout.leftMargin: 16
                Layout.rightMargin: 8
                visible: grafica.hayEleccion
                spacing: 8
                Rectangle {
                    implicitWidth: elegidoTexto.implicitWidth + 14
                    implicitHeight: 20
                    radius: 3
                    color: theme.accent
                    Text {
                        id: elegidoTexto
                        anchors.centerIn: parent
                        text: grafica.rotuloElegido
                        color: theme.ink_inverse
                        font.pixelSize: theme.small
                        font.family: theme.mono
                        font.weight: Font.DemiBold
                    }
                }
                Text {
                    Layout.fillWidth: true
                    text: !grafica.modelo ? "" : grafica.modelo.cargando ? "leyendo…"
                          : (grafica.modelo.total === 1 ? "1 fila" : Number(grafica.modelo.total).toLocaleString(Qt.locale("es_CO"), "f", 0) + " filas")
                            + "  ·  se editan aquí o en Datos, con cambios pendientes"
                    elide: Text.ElideRight
                    color: theme.ink_dim
                    font.pixelSize: theme.small
                    font.family: theme.ui
                }
                IconButton { quiet: true; iconName: "table"; text: "Ver en Datos"; onClicked: grafica.verEnDatos() }
                IconButton { quiet: true; iconName: "close"; iconSize: 10; tip: "Quitar el filtro  (Esc)"; onClicked: grafica.soltar() }
            }
            DbRejilla {
                id: filas
                Layout.fillWidth: true
                Layout.preferredHeight: Math.max(150, grafica.height * 0.34)
                visible: grafica.hayEleccion
                modelo: grafica.hayEleccion ? grafica.modelo : null
                onAviso: function(texto) { grafica.aviso(texto); }
            }
        }
    }

    FileDialog {
        id: guardarComo
        title: "Guardar la gráfica"
        fileMode: FileDialog.SaveFile
        nameFilters: ["Imagen PNG (*.png)"]
        onAccepted: grafica.guardarImagen(app.localPath(selectedFile.toString()))
    }
    function guardarImagen(ruta) {
        if (!/\.png$/i.test(ruta)) ruta += ".png";
        marco.grabToImage(function(resultado) {
            grafica.aviso(resultado.saveToFile(ruta) ? "Gráfica guardada" : "No se pudo guardar la imagen");
        }, Qt.size(marco.width * 2, marco.height * 2));
    }
}
