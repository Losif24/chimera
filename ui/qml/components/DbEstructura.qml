// DbEstructura.qml — cómo está hecha una tabla, en poco sitio: un resumen, su línea del modelo
// relacional, las columnas en tabla (tipo, nulo, por defecto, claves y a qué apuntan), quién la
// referencia, índices, claves foráneas, disparadores y su definición en SQL (resaltada como en
// CODE, lista para copiar).
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import chimera 1.0

Flickable {
    id: estructura

    //: La tabla tal como la da `Esquema.a_dict()`.
    property var info: null
    //: La base entera (`Esquema.a_dict()`): quién la referencia y a qué clave apuntan sus foráneas.
    property var esquema: null
    //: Los colores de sintaxis de CODE (ver `DbBridge.coloresSintaxis`).
    property var colores: ({})
    //: El CREATE … de la tabla (en MySQL llega después de abrirla).
    property string definicion: ""

    signal abrirTabla(string nombre)

    contentWidth: width
    contentHeight: columna.implicitHeight + 32
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: ThinScrollBar {}

    //: Una celda de las filas de abajo: texto sin más, mono si es código.
    component Celda: Text {
        property bool mono: false
        Layout.alignment: Qt.AlignVCenter
        elide: Text.ElideRight
        color: theme.ink_dim
        font.pixelSize: theme.small
        font.family: mono ? theme.mono : theme.ui
    }
    //: El título de una columna de la tabla de columnas.
    component Titulo: Text {
        Layout.alignment: Qt.AlignVCenter
        elide: Text.ElideRight
        color: theme.ink_faint
        font.pixelSize: theme.tiny
        font.family: theme.ui
        font.weight: Font.DemiBold
        font.letterSpacing: 0.5
    }
    //: El nombre de otra tabla: se subraya al pasar y, pulsado, la abre (ver `abrir`).
    component Enlace: Text {
        id: enlace
        property bool activo: true
        signal abrir()
        Layout.alignment: Qt.AlignVCenter
        elide: Text.ElideRight
        color: enlaceRaton.containsMouse ? theme.ink : theme.ink_dim
        font.pixelSize: theme.small
        font.family: theme.mono
        font.underline: enlaceRaton.containsMouse
        MouseArea {
            id: enlaceRaton
            anchors.fill: parent
            enabled: enlace.activo
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: enlace.abrir()
        }
    }

    readonly property int _filaAlto: theme.db_fila || 24
    readonly property bool _esTabla: !!estructura.info && estructura.info.tipo !== "vista"
    function _mismo(a, b) { return String(a).toLowerCase() === String(b).toLowerCase(); }
    function _tablaDe(nombre) {
        var ts = estructura.esquema && estructura.esquema.tablas ? estructura.esquema.tablas : [];
        for (var i = 0; i < ts.length; i++) if (estructura._mismo(ts[i].nombre, nombre)) return ts[i];
        return null;
    }
    //: La clave primaria de una tabla, en orden.
    function _pk(t) {
        if (!t) return [];
        return t.columnas.filter(function(c) { return c.pk > 0; })
            .sort(function(a, b) { return a.pk - b.pk; }).map(function(c) { return c.nombre; });
    }
    readonly property var _clave: estructura._pk(estructura.info)
    //: A qué columnas apunta una foránea (SQLite deja no decirlas: entonces, a la clave de la madre).
    function _destinoDe(fk) {
        var pk = null;
        return fk.columnas.map(function(c, k) {
            if (fk.a_columnas[k]) return fk.a_columnas[k];
            if (pk === null) pk = estructura._pk(estructura._tablaDe(fk.tabla));
            return pk[k] || "?";
        });
    }
    //: ON DELETE / ON UPDATE en palabras (NO ACTION no se dice: es lo de siempre).
    function _regla(r) {
        return ({ "CASCADE": "en cascada", "SET NULL": "a NULL", "SET DEFAULT": "a su valor por defecto",
                  "RESTRICT": "lo impide" })[r] || "";
    }
    function _reglas(alBorrar, alCambiar) {
        var p = [];
        if (estructura._regla(alBorrar)) p.push("al borrar: " + estructura._regla(alBorrar));
        if (estructura._regla(alCambiar)) p.push("al cambiar: " + estructura._regla(alCambiar));
        return p.join("  ·  ");
    }
    function _e(s) { return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); }

    //: Lo que se sabe de cada columna además de su tipo: {nombre: {tabla, destino, uq, idx}}.
    readonly property var _marcas: {
        var m = {}, i = estructura.info;
        if (!i) return m;
        function de(n) { return m[n] = m[n] || { tabla: "", destino: "", uq: false, idx: false }; }
        (i.claves_foraneas || []).forEach(function(fk) {
            var a = estructura._destinoDe(fk);
            fk.columnas.forEach(function(c, k) {
                var d = de(c);
                d.tabla = fk.tabla;
                d.destino = fk.tabla + "." + a[k];
            });
        });
        (i.indices || []).forEach(function(ix) {
            if (ix.origen === "pk" || ix.columnas.length === 0) return;
            if (ix.unico && ix.columnas.length === 1) de(ix.columnas[0]).uq = true;
            else de(ix.columnas[0]).idx = true;
        });
        return m;
    }
    //: PK (con su puesto, si la clave es de varias), FK, UQ (única), IDX (con índice), GEN (generada).
    function _etiquetas(c) {
        var m = estructura._marcas[c.nombre] || {}, e = [];
        if (c.pk > 0) e.push(estructura._clave.length > 1 ? "PK" + c.pk : "PK");
        if (m.tabla) e.push("FK");
        if (m.uq) e.push("UQ");
        if (m.idx) e.push("IDX");
        if (c.generada) e.push("GEN");
        return e;
    }
    //: Las foráneas de otras tablas que apuntan aquí.
    readonly property var _entrantes: {
        var r = [], i = estructura.info;
        var ts = estructura.esquema && estructura.esquema.tablas ? estructura.esquema.tablas : [];
        if (!i) return r;
        ts.forEach(function(t) {
            (t.claves_foraneas || []).forEach(function(fk) {
                if (estructura._mismo(fk.tabla, i.nombre))
                    r.push({ tabla: t.nombre, columnas: fk.columnas, aColumnas: estructura._destinoDe(fk),
                             reglas: estructura._reglas(fk.al_borrar, fk.al_cambiar) });
            });
        });
        return r;
    }
    //: La tabla en el modelo relacional: con formato (clave subrayada, foráneas en cursiva) o en texto.
    function _relacional(formato) {
        var i = estructura.info;
        if (!i) return "";
        var m = estructura._marcas;
        var cols = i.columnas.map(function(c) {
            if (!formato) return c.nombre;
            var t = estructura._e(c.nombre);
            if (m[c.nombre] && m[c.nombre].tabla) t = "<i>" + t + "</i>";
            return c.pk > 0 ? "<u>" + t + "</u>" : t;
        });
        if (formato) return "<b>" + estructura._e(i.nombre) + "</b> (" + cols.join(", ") + ")";
        var lineas = [i.nombre + " (" + cols.join(", ") + ")"];
        lineas.push(estructura._clave.length ? "    Clave primaria: " + estructura._clave.join(", ") : "    (sin clave primaria)");
        (i.claves_foraneas || []).forEach(function(fk) {
            lineas.push("    Clave foránea: " + fk.columnas.join(", ") + " → " + fk.tabla
                        + " (" + estructura._destinoDe(fk).join(", ") + ")");
        });
        return lineas.join("\n") + "\n";
    }
    //: Las columnas con tabuladores: en Excel, Word o Docs se pegan como tabla.
    function _columnasTsv() {
        var i = estructura.info;
        if (!i) return "";
        function limpio(v) { return v === null || v === undefined ? "" : String(v).replace(/[\t\r\n]+/g, " "); }
        var filas = [["#", "Columna", "Tipo", "Nulo", "Por defecto", "Clave", "Referencia"].join("\t")];
        i.columnas.forEach(function(c, k) {
            filas.push([k + 1, limpio(c.nombre), limpio(c.tipo), c.nula && !(c.pk > 0) ? "sí" : "no", limpio(c.defecto),
                        estructura._etiquetas(c).join(" "), (estructura._marcas[c.nombre] || {}).destino || ""].join("\t"));
        });
        return filas.join("\n") + "\n";
    }
    //: El resumen de arriba, en una línea.
    readonly property string _resumen: {
        var i = estructura.info;
        if (!i) return "";
        var n = i.columnas.length, p = [n + (n === 1 ? " columna" : " columnas")];
        if (estructura._esTabla)
            p.push(estructura._clave.length === 0 ? "sin clave primaria"
                   : "clave: " + (estructura._clave.length > 1 ? "(" + estructura._clave.join(", ") + ")" : estructura._clave[0]));
        var f = i.claves_foraneas.length, x = i.indices.length, e = estructura._entrantes.length, d = i.disparadores.length;
        if (f) p.push(f + (f === 1 ? " foránea" : " foráneas"));
        if (x) p.push(x + (x === 1 ? " índice" : " índices"));
        if (e) p.push("la " + (e === 1 ? "referencia 1 foránea" : "referencian " + e + " foráneas"));
        if (d) p.push(d + (d === 1 ? " disparador" : " disparadores"));
        return p.join("  ·  ");
    }

    ColumnLayout {
        id: columna
        x: 16
        y: 14
        width: Math.min(estructura.width - 32, 1100)
        spacing: 14

        // ── el resumen ──
        Flow {
            Layout.fillWidth: true
            spacing: 6
            DbPastilla { compacta: true; lleno: true; texto: estructura._esTabla ? "TABLA" : "VISTA"; visible: !!estructura.info }
            DbPastilla { compacta: true; texto: "VIRTUAL"; visible: !!estructura.info && estructura.info.virtual }
            DbPastilla { compacta: true; texto: "SIN ROWID"; visible: !!estructura.info && estructura.info.sin_rowid }
            DbPastilla { compacta: true; texto: "SÓLO LECTURA"; visible: !!estructura.info && estructura.info.solo_lectura }
            Text {
                height: 18
                verticalAlignment: Text.AlignVCenter
                leftPadding: 2
                text: estructura._resumen
                color: theme.ink_dim
                font.pixelSize: theme.small
                font.family: theme.ui
            }
        }

        // ── su línea del modelo relacional ──
        ColumnLayout {
            Layout.fillWidth: true
            visible: estructura._esTabla
            spacing: 4
            RowLayout {
                Layout.fillWidth: true
                RotuloSeccion { text: "MODELO RELACIONAL"; Layout.fillWidth: true }
                IconButton {
                    quiet: true
                    iconName: "copy"
                    iconSize: 12
                    tip: "Copiar (con formato para Word; en texto para lo demás)"
                    onClicked: app.copiarHtml(estructura._relacional(true), estructura._relacional(false))
                }
            }
            Text {
                Layout.fillWidth: true
                Layout.leftMargin: 8
                textFormat: Text.StyledText
                text: estructura._relacional(true)
                wrapMode: Text.Wrap
                color: theme.ink
                font.pixelSize: theme.small
                font.family: theme.ui
            }
            Text {
                Layout.leftMargin: 8
                text: "Subrayado: clave primaria  ·  cursiva: clave foránea"
                color: theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.ui
            }
        }

        // ── columnas ──
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 4
            RowLayout {
                Layout.fillWidth: true
                RotuloSeccion { text: "COLUMNAS  " + (estructura.info ? estructura.info.columnas.length : 0); Layout.fillWidth: true }
                IconButton {
                    quiet: true
                    iconName: "copy"
                    iconSize: 12
                    tip: "Copiar las columnas como tabla (se pegan en Excel, Word o Docs)"
                    onClicked: app.copyText(estructura._columnasTsv())
                }
            }
            Rectangle {
                id: tablaColumnas
                //: Lo que queda para las columnas de ancho variable (las fijas: #, Nulo y Clave).
                readonly property real libre: Math.max(300, width - 2 - 16 - 24 - 34 - 76 - 6 * 10)
                Layout.fillWidth: true
                implicitHeight: filasColumnas.implicitHeight + 2
                radius: theme.radius
                color: "transparent"
                border.width: 1
                border.color: theme.border

                ColumnLayout {
                    id: filasColumnas
                    x: 1
                    y: 1
                    width: parent.width - 2
                    spacing: 0
                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: estructura._filaAlto
                        topLeftRadius: theme.radius - 1
                        topRightRadius: theme.radius - 1
                        color: theme.raised
                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 8
                            anchors.rightMargin: 8
                            spacing: 10
                            Titulo { Layout.preferredWidth: 24; text: "#" }
                            Titulo { Layout.preferredWidth: tablaColumnas.libre * 0.3; text: "NOMBRE" }
                            Titulo { Layout.preferredWidth: tablaColumnas.libre * 0.22; text: "TIPO" }
                            Titulo { Layout.preferredWidth: 34; text: "NULO" }
                            Titulo { Layout.preferredWidth: tablaColumnas.libre * 0.2; text: "POR DEFECTO" }
                            Titulo { Layout.preferredWidth: 76; text: "CLAVE" }
                            Titulo { Layout.fillWidth: true; text: "REFERENCIA" }
                        }
                        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }
                    }
                    Repeater {
                        model: estructura.info ? estructura.info.columnas : []
                        delegate: Rectangle {
                            id: filaColumna
                            required property var modelData
                            required property int index
                            readonly property var marca: estructura._marcas[modelData.nombre] || {}
                            Layout.fillWidth: true
                            implicitHeight: estructura._filaAlto
                            color: sobreFila.hovered ? Qt.rgba(theme.ink.r, theme.ink.g, theme.ink.b, 0.05)
                                 : index % 2 ? Qt.rgba(theme.ink.r, theme.ink.g, theme.ink.b, 0.02) : "transparent"
                            HoverHandler { id: sobreFila }
                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: 8
                                anchors.rightMargin: 8
                                spacing: 10
                                Celda {
                                    Layout.preferredWidth: 24
                                    mono: true
                                    text: filaColumna.index + 1
                                    color: theme.ink_faint
                                    font.pixelSize: theme.tiny
                                }
                                Celda {
                                    Layout.preferredWidth: tablaColumnas.libre * 0.3
                                    text: filaColumna.modelData.nombre
                                    color: theme.ink
                                    font.weight: filaColumna.modelData.pk > 0 ? Font.DemiBold : Font.Normal
                                }
                                Celda {
                                    Layout.preferredWidth: tablaColumnas.libre * 0.22
                                    mono: true
                                    text: filaColumna.modelData.tipo || "—"
                                }
                                Celda {
                                    Layout.preferredWidth: 34
                                    readonly property bool admite: filaColumna.modelData.nula && !(filaColumna.modelData.pk > 0)
                                    text: admite ? "sí" : "no"
                                    color: admite ? theme.ink_faint : theme.ink
                                }
                                Celda {
                                    Layout.preferredWidth: tablaColumnas.libre * 0.2
                                    mono: true
                                    text: filaColumna.modelData.defecto !== null && filaColumna.modelData.defecto !== undefined
                                          ? filaColumna.modelData.defecto : ""
                                }
                                Row {
                                    Layout.preferredWidth: 76
                                    Layout.alignment: Qt.AlignVCenter
                                    spacing: 5
                                    Repeater {
                                        model: estructura._etiquetas(filaColumna.modelData)
                                        delegate: Text {
                                            required property string modelData
                                            text: modelData
                                            color: modelData.indexOf("PK") === 0 ? theme.ink : theme.ink_faint
                                            font.pixelSize: 9
                                            font.family: theme.mono
                                            font.weight: Font.Bold
                                        }
                                    }
                                }
                                Enlace {
                                    Layout.fillWidth: true
                                    visible: filaColumna.marca.destino !== undefined && filaColumna.marca.destino !== ""
                                    text: "→ " + filaColumna.marca.destino
                                    onAbrir: estructura.abrirTabla(filaColumna.marca.tabla)
                                }
                                Item { Layout.fillWidth: true; visible: !filaColumna.marca.destino }
                            }
                        }
                    }
                }
            }
        }

        // ── quién la referencia ──
        ColumnLayout {
            Layout.fillWidth: true
            visible: estructura._entrantes.length > 0
            spacing: 0
            RotuloSeccion { text: "LA REFERENCIAN  " + estructura._entrantes.length; Layout.bottomMargin: 4 }
            Repeater {
                model: estructura._entrantes
                delegate: RowLayout {
                    id: entrante
                    required property var modelData
                    Layout.fillWidth: true
                    Layout.preferredHeight: estructura._filaAlto
                    Layout.leftMargin: 8
                    spacing: 8
                    Enlace {
                        text: entrante.modelData.tabla
                        color: theme.ink
                        onAbrir: estructura.abrirTabla(entrante.modelData.tabla)
                    }
                    Celda {
                        mono: true
                        text: "(" + entrante.modelData.columnas.join(", ") + ")  →  (" + entrante.modelData.aColumnas.join(", ") + ")"
                    }
                    Celda { Layout.fillWidth: true; text: entrante.modelData.reglas; color: theme.ink_faint }
                }
            }
        }

        // ── índices ──
        ColumnLayout {
            Layout.fillWidth: true
            visible: !!estructura.info && estructura.info.indices.length > 0
            spacing: 0
            RotuloSeccion { text: "ÍNDICES  " + (estructura.info ? estructura.info.indices.length : 0); Layout.bottomMargin: 4 }
            Repeater {
                model: estructura.info ? estructura.info.indices : []
                delegate: RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    Layout.preferredHeight: estructura._filaAlto
                    Layout.leftMargin: 8
                    spacing: 10
                    Celda { Layout.preferredWidth: tablaColumnas.libre * 0.3 + 34; text: modelData.nombre; mono: true }
                    Celda { Layout.fillWidth: true; text: modelData.columnas.join(", ") }
                    DbPastilla { compacta: true; visible: modelData.unico; texto: "ÚNICO" }
                    DbPastilla {
                        compacta: true
                        visible: modelData.origen !== ""
                        texto: modelData.origen === "pk" ? "DE LA CLAVE" : "DE UN UNIQUE"
                    }
                }
            }
        }

        // ── claves foráneas ──
        ColumnLayout {
            Layout.fillWidth: true
            visible: !!estructura.info && estructura.info.claves_foraneas.length > 0
            spacing: 0
            RotuloSeccion { text: "CLAVES FORÁNEAS  " + (estructura.info ? estructura.info.claves_foraneas.length : 0); Layout.bottomMargin: 4 }
            Repeater {
                model: estructura.info ? estructura.info.claves_foraneas : []
                delegate: RowLayout {
                    id: foranea
                    required property var modelData
                    Layout.fillWidth: true
                    Layout.preferredHeight: estructura._filaAlto
                    Layout.leftMargin: 8
                    spacing: 8
                    Celda { Layout.preferredWidth: tablaColumnas.libre * 0.3 + 34; text: foranea.modelData.columnas.join(", "); color: theme.ink }
                    Text {
                        text: "→"
                        color: theme.ink_faint
                        font.pixelSize: theme.small
                        font.family: theme.ui
                    }
                    Enlace {
                        text: foranea.modelData.tabla
                        color: theme.ink
                        activo: !!estructura._tablaDe(foranea.modelData.tabla) || !estructura.esquema
                        onAbrir: estructura.abrirTabla(foranea.modelData.tabla)
                    }
                    Celda { mono: true; text: "(" + estructura._destinoDe(foranea.modelData).join(", ") + ")" }
                    Celda {
                        Layout.fillWidth: true
                        text: estructura._reglas(foranea.modelData.al_borrar, foranea.modelData.al_cambiar)
                        color: theme.ink_faint
                    }
                }
            }
        }

        // ── disparadores ──
        ColumnLayout {
            Layout.fillWidth: true
            visible: !!estructura.info && estructura.info.disparadores.length > 0
            spacing: 6
            RotuloSeccion { text: "DISPARADORES  " + (estructura.info ? estructura.info.disparadores.length : 0) }
            Flow {
                Layout.fillWidth: true
                Layout.leftMargin: 8
                spacing: 6
                Repeater {
                    model: estructura.info ? estructura.info.disparadores : []
                    delegate: Rectangle {
                        required property string modelData
                        width: disparadorTexto.implicitWidth + 14
                        height: 20
                        radius: 10
                        color: "transparent"
                        border.width: 1
                        border.color: theme.border_strong
                        Text {
                            id: disparadorTexto
                            anchors.centerIn: parent
                            text: parent.modelData
                            color: theme.ink_dim
                            font.pixelSize: theme.tiny
                            font.family: theme.mono
                        }
                    }
                }
            }
        }

        // ── la definición ──
        ColumnLayout {
            Layout.fillWidth: true
            visible: estructura.definicion !== ""
            spacing: 6
            RowLayout {
                Layout.fillWidth: true
                RotuloSeccion { text: "DEFINICIÓN"; Layout.fillWidth: true }
                IconButton {
                    iconName: "copy"
                    text: "Copiar"
                    onClicked: app.copyText(estructura.definicion)
                }
            }
            Rectangle {
                Layout.fillWidth: true
                implicitHeight: definicion.implicitHeight + 20
                radius: theme.radius
                color: theme.surface
                border.width: 1
                border.color: theme.border
                TextEdit {
                    id: definicion
                    x: 12
                    y: 10
                    width: parent.width - 24
                    readOnly: true
                    selectByMouse: true
                    wrapMode: TextEdit.WrapAtWordBoundaryOrAnywhere
                    text: estructura.definicion
                    color: theme.ink
                    selectionColor: theme.selection
                    font.family: theme.mono
                    font.pixelSize: theme.small
                    CodeHighlighter {
                        textDocument: definicion.textDocument
                        language: "SQL"
                        conditionalColor: estructura.colores.conditional || theme.ink
                        keywordColor: estructura.colores.keyword || theme.ink
                        commentColor: estructura.colores.comment || theme.ink_faint
                        stringColor: estructura.colores.string || theme.ink
                        numberColor: estructura.colores.number || theme.ink
                        functionColor: estructura.colores.function || theme.ink
                        decoratorColor: estructura.colores.decorator || theme.ink
                    }
                }
            }
        }
    }
}
