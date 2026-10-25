// DbDiagrama.qml — la base dibujada, en tres notaciones: «Tablas» (tarjetas con sus columnas
// y flechas de pata de gallo), «Entidad-relación» (Chen, ver `DbDiagramaER`) y «Relacional»
// (el modelo escrito, ver `DbModeloRelacional`).
//
// - Pasar por una tabla deja a la vista sólo sus relaciones: sus flechas van por encima,
//   con pulsos que corren de la madre a la hija y las columnas que las unen.
// - Un clic dice qué arrastra borrar en ella; doble clic abre sus datos.
// - Las figuras se arrastran y se recuerda dónde se dejaron (aparte en cada notación);
//   «Reordenar» las devuelve a su sitio. Buscar una tabla la enciende y vuela hasta ella.
// - La rueda acerca y aleja hacia el ratón, sin Ctrl; Mayús+rueda desplaza de lado.
// La colocación llega de `db/diagrama.py` y `db/diagrama_er.py`; las flechas se trazan aquí.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import QtQuick.Shapes
import "DbCifras.js" as Cifras

Item {
    id: diagrama

    property string ruta: ""
    property string nombreBase: ""
    //: Lo que devuelve `DbBridge.diagramaCon` (tarjetas o figuras, según la notación).
    property var datos: null
    property bool cargando: false
    property bool activa: false
    readonly property int pendientes: 0
    property real zoom: 1
    //: tablas · er · relacional
    property string notacion: "tablas"
    //: Qué lleva cada tarjeta («todas», «claves», «ninguna») y cada entidad («todos», «clave», «ninguno»).
    property string columnas: "todas"
    property string atributos: "todos"
    //: Cardinalidad (mín, máx) en vez de la de Chen (1, N).
    property bool minmax: false
    //: Fondo blanco y tinta negra: para imprimir o pegar en un documento.
    property bool papel: false
    //: En la vista relacional, el tipo detrás de cada atributo.
    property bool tipos: false
    //: La figura bajo el ratón y la pulsada (la de «qué arrastra borrar»).
    property string resaltada: ""
    property string elegida: ""
    property var arrastre: null

    //: nombre → tarjeta. Se publica entero cuando están todas: las flechas se atan a ellas.
    property var _items: ({})
    property var _nuevas: ({})
    property int _creadas: 0
    //: Las movidas a mano: {nombre: [x, y]} (se guardan por base y notación, ver `db/diagrama.py:posiciones`).
    property var _movidas: ({})
    //: «madre>hija» de las flechas que pasan por encima de otra tarjeta: van encima, a trazos
    //: (por debajo parecería que acaban en ella).
    property var _cruza: ({})
    property real anchoLienzo: 0
    property real altoLienzo: 0
    property bool _animarPosiciones: false
    property bool _ajustarAlLlegar: true
    //: Al recargarse solo (cambió la estructura), las figuras no vuelven a entrar.
    property bool _sinEntrada: false
    property real _entradaFlechas: 0
    //: Por dónde va el pulso de las flechas vivas (0 → 1, en bucle).
    property real _fase: 0
    readonly property real _cabecera: diagrama.datos && diagrama.datos.cabecera ? diagrama.datos.cabecera : 30
    readonly property real _alturaFila: diagrama.datos && diagrama.datos.fila ? diagrama.datos.fila : 20
    readonly property bool _lienzo: diagrama.notacion !== "relacional"
    readonly property bool _er: !!diagrama.datos && diagrama.datos.notacion === "er"
    //: Lo que se coloca en el lienzo: las tarjetas o las figuras del entidad-relación.
    readonly property var _cajas: !diagrama.datos || diagrama.datos.error ? []
                                  : (diagrama._er ? diagrama.datos.nodos : diagrama.datos.tablas) || []
    //: Los colores del lienzo (y de la imagen que se guarda): los del tema o los del papel.
    //: Letra del dibujo: fija (no la de la densidad) y de 11 px como poco, para leerse alejado.
    readonly property var letra: ({ titulo: 15, nombre: 13, fila: 12, tipo: 11, marca: 10 })
    readonly property var pal: diagrama.papel
        ? { fondo: "#ffffff", tarjeta: "#ffffff", cabecera: "#efefef", borde: "#d4d4d4", bordeFuerte: "#6b6b6b",
            tinta: "#111111", tenue: "#333333", debil: "#555555", invertido: "#111111", tintaInvertida: "#ffffff" }
        : { fondo: theme.background, tarjeta: theme.surface, cabecera: theme.raised, borde: theme.border,
            bordeFuerte: theme.ink_faint, tinta: theme.ink, tenue: theme.ink, debil: theme.ink_dim,
            invertido: theme.accent, tintaInvertida: theme.ink_inverse }

    signal abrirTabla(string nombre, string vista)
    signal aviso(string texto)
    //: Borrarla también rompe el código que la usa: dónde (ver `DbUsos`).
    signal usos(string nombre)

    readonly property string _foco: diagrama.resaltada || diagrama.elegida
    //: Con quién se relaciona cada figura: {nombre: {otra: true}}. En el E-R, una entidad lo
    //: está con sus rombos y con las entidades del otro lado de cada uno.
    readonly property var _vecinos: {
        var v = {};
        function unir(a, b) { (v[a] = v[a] || {})[b] = true; (v[b] = v[b] || {})[a] = true; }
        if (!diagrama.datos || diagrama.datos.error) return v;
        if (diagrama._er) {
            var por = {};
            (diagrama.datos.lineas || []).forEach(function(l) {
                unir(l.entidad, l.relacion);
                (por[l.relacion] = por[l.relacion] || []).push(l.entidad);
            });
            for (var r in por)
                for (var i = 0; i < por[r].length; i++)
                    for (var j = i + 1; j < por[r].length; j++) unir(por[r][i], por[r][j]);
            return v;
        }
        (diagrama.datos.aristas || []).forEach(function(a) { unir(a.desde, a.hasta); });
        return v;
    }
    function _relacionada(nombre) {
        var foco = diagrama._foco;
        return !foco || nombre === foco || !!(diagrama._vecinos[foco] || {})[nombre];
    }
    //: Lo que dice el buscador: {nombre: true}, o null si no se busca nada.
    readonly property var _halladas: {
        var texto = buscador.text.trim().toLowerCase();
        if (!texto || !diagrama._lienzo || diagrama._cajas.length === 0) return null;
        var h = {};
        diagrama._cajas.forEach(function(t) { if ((t.texto || t.nombre).toLowerCase().indexOf(texto) >= 0) h[t.nombre] = true; });
        return h;
    }
    function _encendida(nombre) {
        return diagrama._relacionada(nombre) && (!diagrama._halladas || !!diagrama._halladas[nombre]);
    }
    function _caja(nombre) {
        for (var i = 0; i < diagrama._cajas.length; i++) if (diagrama._cajas[i].nombre === nombre) return diagrama._cajas[i];
        return null;
    }
    //: La tabla de una figura: en «Tablas», ella misma; en el E-R, la de la entidad o la del rombo.
    function _tablaDe(nombre) {
        if (!nombre || !diagrama._er) return nombre;
        var c = diagrama._caja(nombre);
        return c ? c.tabla : "";
    }
    //: Y al revés: la figura de una tabla (en el E-R, su entidad, si no es una tabla puente).
    function _figuraDe(tabla) { return diagrama._er ? "e:" + tabla : tabla; }
    readonly property var _figura: diagrama._er && diagrama.elegida ? diagrama._caja(diagrama.elegida) : null
    readonly property bool _rombo: !!diagrama._figura && diagrama._figura.clase === "relacion"
    //: Quién participa en el rombo elegido, con su cardinalidad.
    readonly property var _participantes: {
        if (!diagrama._rombo) return [];
        return (diagrama.datos.lineas || []).filter(function(l) { return l.relacion === diagrama.elegida; })
            .map(function(l) {
                var c = diagrama._caja(l.entidad);
                return { nombre: l.entidad, texto: c ? c.texto : l.entidad, card: l.card, min: l.min, max: l.max,
                         total: l.total, rol: l.rol };
            });
    }

    function cargar(recontar) {
        if (!diagrama.ruta) return;
        if (!diagrama._lienzo) { relacional.cargar(); return; }
        diagrama.cargando = true;
        app.diagramaCon(diagrama.ruta, { notacion: diagrama.notacion, columnas: diagrama.columnas,
                                         atributos: diagrama.atributos, recontar: !!recontar });
    }
    //: Una respuesta que ya no toca (se cambió de notación o de lo que se ve mientras llegaba).
    function _vigente(d) {
        if (d.notacion === "er") return diagrama.notacion === "er" && d.atributosVistos === diagrama.atributos;
        return diagrama.notacion === "tablas" && (d.columnasVistas || "todas") === diagrama.columnas;
    }
    //: Hasta que existe no se carga nada al cambiar de notación (lo hace `Component.onCompleted`).
    property bool _listo: false
    function _cambiar(ajustar) {
        if (!diagrama._listo) return;
        diagrama.elegir("");
        diagrama._ajustarAlLlegar = ajustar;
        diagrama.cargar(false);
    }
    onNotacionChanged: diagrama._cambiar(true)
    onColumnasChanged: diagrama._cambiar(false)
    onAtributosChanged: diagrama._cambiar(false)

    function elegir(nombre) {
        diagrama.elegida = nombre;
        var c = nombre && diagrama._er ? diagrama._caja(nombre) : null;
        var tabla = nombre && (!diagrama._er || (c && c.clase === "entidad")) ? diagrama._tablaDe(nombre) : "";
        diagrama.arrastre = tabla ? app.dependientes(diagrama.ruta, tabla) : null;
    }
    function buscar(texto) { buscador.text = texto; }

    // ── las tarjetas, según se crean ──
    function _registrar(caja) {
        var m = diagrama._movidas[caja.nombre];
        if (m) { caja.x = m[0]; caja.y = m[1]; }
        diagrama._nuevas[caja.nombre] = caja;
        if (++diagrama._creadas < diagrama._cajas.length) return;
        diagrama._items = diagrama._nuevas;
        diagrama._limites();
        diagrama._calcularCruces();
        if (diagrama._sinEntrada) {
            diagrama._sinEntrada = false;
            diagrama._entradaFlechas = 1;
        } else {
            entradaFlechas.restart();
            mostrarAyuda.restart();
        }
        if (diagrama._ajustarAlLlegar) {
            diagrama._ajustarAlLlegar = false;
            Qt.callLater(diagrama.ajustar);
        }
    }
    //: El lienzo crece si una tarjeta se arrastra más allá.
    function _limites() {
        if (!diagrama.datos) return;
        var w = diagrama.datos.ancho || 0, h = diagrama.datos.alto || 0;
        for (var n in diagrama._items) {
            var c = diagrama._items[n];
            w = Math.max(w, c.x + c.width + 40);
            h = Math.max(h, c.y + c.height + 40);
        }
        diagrama.anchoLienzo = w;
        diagrama.altoLienzo = h;
    }
    function _soltada(caja) {
        var m = Object.assign({}, diagrama._movidas);
        m[caja.nombre] = [Math.round(caja.x), Math.round(caja.y)];
        diagrama._movidas = m;
        app.guardarPosicionesDiagramaDe(diagrama.ruta, diagrama.datos.notacion, m);
        diagrama._limites();
        diagrama._calcularCruces();
    }
    //: Cada tarjeta a su sitio (deslizándose) y se olvida lo movido.
    function reordenar() {
        diagrama._movidas = {};
        app.guardarPosicionesDiagramaDe(diagrama.ruta, diagrama.datos.notacion, {});
        diagrama._animarPosiciones = true;
        for (var n in diagrama._items) {
            var c = diagrama._items[n];
            c.x = c.modelData.x;
            c.y = c.modelData.y;
        }
        finReordenar.restart();
    }
    Timer {
        id: finReordenar
        interval: 480
        onTriggered: {
            diagrama._animarPosiciones = false;
            diagrama._limites();
            diagrama._calcularCruces();
        }
    }

    // ── las flechas ──
    //: Por dónde va una flecha con las tarjetas donde estén ahora: {x1, y1, x2, y2, l1, l2, c}.
    function _geometria(mx, my, mw, hx, hy, hw, misma, a) {
        var y1 = my + (a.filaDesde >= 0 ? diagrama._cabecera + diagrama._alturaFila * (a.filaDesde + 0.5) : diagrama._cabecera / 2);
        var y2 = hy + (a.filaHasta >= 0 ? diagrama._cabecera + diagrama._alturaFila * (a.filaHasta + 0.5) : diagrama._cabecera / 2);
        var mc = mx + mw / 2, hc = hx + hw / 2, g;
        // En la misma columna (o la misma tabla): un lazo por la derecha.
        if (misma || Math.abs(mc - hc) < mw * 0.6) g = { x1: mx + mw, l1: 1, x2: hx + hw, l2: 1 };
        else if (mc < hc) g = { x1: mx + mw, l1: 1, x2: hx, l2: -1 };
        else g = { x1: mx, l1: -1, x2: hx + hw, l2: 1 };
        g.y1 = y1;
        g.y2 = y2;
        g.c = g.l1 === g.l2 ? 46 + Math.min(80, Math.abs(y2 - y1) * 0.12) : Math.max(40, Math.abs(g.x2 - g.x1) / 2);
        return g;
    }
    function _punto(g, t) {
        var u = 1 - t, c1x = g.x1 + g.l1 * g.c, c2x = g.x2 + g.l2 * g.c;
        return Qt.point(u * u * u * g.x1 + 3 * u * u * t * c1x + 3 * u * t * t * c2x + t * t * t * g.x2,
                        u * u * u * g.y1 + 3 * u * u * t * g.y1 + 3 * u * t * t * g.y2 + t * t * t * g.y2);
    }
    //: Los trazos de la pata de gallo (los círculos van aparte): en la madre | y, si la foránea
    //: es obligatoria, otra |; en la hija la pata (muchas) o | si cada madre tiene una a lo sumo.
    function _marcas(g, a) {
        var p = [[Qt.point(g.x1 + g.l1 * 6, g.y1 - 5), Qt.point(g.x1 + g.l1 * 6, g.y1 + 5)]];
        if (a.obligatoria) p.push([Qt.point(g.x1 + g.l1 * 10, g.y1 - 5), Qt.point(g.x1 + g.l1 * 10, g.y1 + 5)]);
        if (a.unica) p.push([Qt.point(g.x2 + g.l2 * 6, g.y2 - 5), Qt.point(g.x2 + g.l2 * 6, g.y2 + 5)]);
        else p.push([Qt.point(g.x2, g.y2 - 5), Qt.point(g.x2 + g.l2 * 11, g.y2), Qt.point(g.x2, g.y2 + 5)]);
        return p;
    }
    //: Se muestrea la curva: exacto no hace falta. Con miles de flechas y tarjetas no se mira.
    function _calcularCruces() {
        var r = {};
        var aristas = diagrama.datos && diagrama.datos.aristas ? diagrama.datos.aristas : [];
        var nombres = Object.keys(diagrama._items);
        if (aristas.length * nombres.length <= 250000) {
            for (var i = 0; i < aristas.length; i++) {
                var a = aristas[i], m = diagrama._items[a.desde], h = diagrama._items[a.hasta];
                if (!m || !h) continue;
                var g = diagrama._geometria(m.x, m.y, m.width, h.x, h.y, h.width, m === h, a);
                muestras:
                for (var k = 1; k < 20; k++) {
                    var p = diagrama._punto(g, k / 20);
                    for (var j = 0; j < nombres.length; j++) {
                        var c = diagrama._items[nombres[j]];
                        if (c === m || c === h) continue;
                        if (p.x >= c.x - 4 && p.x <= c.x + c.width + 4 && p.y >= c.y - 4 && p.y <= c.y + c.height + 4) {
                            r[a.desde + ">" + a.hasta] = true;
                            break muestras;
                        }
                    }
                }
            }
        }
        diagrama._cruza = r;
    }

    // ── mirar: zoom y desplazamiento, siempre volando ──
    //: (cx, cy) sin salirse; con el lienzo más pequeño que la vista, centrado.
    function _limitado(cx, cy) {
        var cw = diagrama.anchoLienzo * diagrama.zoom, ch = diagrama.altoLienzo * diagrama.zoom;
        var mx = Math.max(0, (lienzo.width - cw) / 2), my = Math.max(0, (lienzo.height - ch) / 2);
        return Qt.point(Math.max(-mx, Math.min(cx, cw - lienzo.width + mx)),
                        Math.max(-my, Math.min(cy, ch - lienzo.height + my)));
    }
    function _llevar(cx, cy) {
        var p = diagrama._limitado(cx, cy);
        lienzo.contentX = p.x;
        lienzo.contentY = p.y;
    }
    //: Desplazar a mano (rueda de lado, Mayús o Alt + rueda): corta el vuelo que hubiera.
    function _desplazar(dx, dy) {
        vuelo.stop();
        diagrama._vuelo = null;
        diagrama._llevar(lienzo.contentX + dx, lienzo.contentY + dy);
    }
    //: Un vuelo: el punto (px, py) del lienzo pasa de donde se ve ahora a (x1, y1) de la
    //: vista mientras el zoom va a `z1`. Acercar con la rueda es un vuelo con el punto quieto.
    //: El destino se guarda en proporción de la vista: si a medio vuelo se abre el panel de
    //: la derecha (elegir una tabla), sigue yendo al centro de lo que queda.
    property var _vuelo: null
    property real _t: 0
    property bool _volando: false
    function _volar(px, py, z1, x1, y1, ms) {
        vuelo.stop();
        diagrama._vuelo = { px: px, py: py, z0: diagrama.zoom, z1: Math.max(0.15, Math.min(2.5, z1)),
                            x0: px * diagrama.zoom - lienzo.contentX, y0: py * diagrama.zoom - lienzo.contentY,
                            fx: x1 / Math.max(1, lienzo.width), fy: y1 / Math.max(1, lienzo.height) };
        vuelo.duration = ms;
        vuelo.start();
    }
    on_TChanged: {
        var v = diagrama._vuelo;
        if (!v) return;
        diagrama._volando = true;
        diagrama.zoom = v.z0 + (v.z1 - v.z0) * diagrama._t;
        diagrama._volando = false;
        var x1 = v.fx * lienzo.width, y1 = v.fy * lienzo.height;
        diagrama._llevar(v.px * diagrama.zoom - (v.x0 + (x1 - v.x0) * diagrama._t),
                         v.py * diagrama.zoom - (v.y0 + (y1 - v.y0) * diagrama._t));
    }
    // Un zoom puesto desde fuera (o por el vuelo) nunca deja el lienzo fuera de sitio.
    onZoomChanged: {
        if (diagrama._volando) return;
        if (vuelo.running) { vuelo.stop(); diagrama._vuelo = null; }
        diagrama._llevar(lienzo.contentX, lienzo.contentY);
    }
    NumberAnimation {
        id: vuelo
        target: diagrama
        property: "_t"
        from: 0
        to: 1
        easing.type: Easing.OutCubic
        onFinished: diagrama._vuelo = null
    }
    //: Que quepa entero (sin pasar del 100 %), centrado.
    function ajustar() {
        if (!diagrama.datos || !diagrama.anchoLienzo) return;
        var z = Math.max(0.15, Math.min(1, Math.min((lienzo.width - 48) / diagrama.anchoLienzo,
                                                     (lienzo.height - 48) / diagrama.altoLienzo)));
        diagrama._volar(diagrama.anchoLienzo / 2, diagrama.altoLienzo / 2, z, lienzo.width / 2, lienzo.height / 2, 420);
    }
    //: Cambia el zoom dejando quieto el punto (x, y) de la vista.
    function acercar(factor, x, y) {
        var base = diagrama._vuelo ? diagrama._vuelo.z1 : diagrama.zoom;
        diagrama._volar((lienzo.contentX + x) / diagrama.zoom, (lienzo.contentY + y) / diagrama.zoom, base * factor, x, y, 160);
    }
    //: Vuela hasta una figura: al centro de la vista, y legible.
    function centrarEn(nombre) {
        var c = diagrama._items[nombre];
        if (!c) return;
        diagrama._volar(c.x + c.width / 2, c.y + c.height / 2, Math.max(diagrama.zoom, 0.8), lienzo.width / 2, lienzo.height / 2, 460);
    }
    //: PNG dibujado desde el vector (hasta 4 veces su tamaño): nítido al ampliar o imprimir.
    function guardarImagen(ruta) {
        var r = app.exportarPng(ruta, diagrama._datosExportar(), diagrama._donde(), diagrama.paletaExportar());
        diagrama.aviso(r.ok ? "Guardado: " + r.nombre : r.error);
    }
    //: La imagen al portapapeles, sin guardarla: se pega tal cual en Word, Docs o un chat.
    function copiarImagen() {
        if (!menuExportar.hayDibujo) return;
        var fallo = app.copiarDiagrama(diagrama._datosExportar(), diagrama._donde(), diagrama.paletaExportar());
        diagrama.aviso(fallo || "Imagen copiada");
    }
    function _datosExportar() {
        return diagrama._lienzo ? diagrama.datos : { notacion: "relacional", ruta: diagrama.ruta, tipos: diagrama.tipos };
    }
    function _donde() {
        var donde = {};
        if (diagrama._lienzo) for (var n in diagrama._items) donde[n] = [diagrama._items[n].x, diagrama._items[n].y];
        return donde;
    }

    // ── exportar ──
    //: Un color como #rrggbb para el SVG (los que llevan transparencia, ya mezclados con el fondo).
    function _hex(c, fondo) {
        var a = c.a === undefined ? 1 : c.a;
        return "#" + ["r", "g", "b"].map(function(k) {
            var v = Math.round((c[k] * a + fondo[k] * (1 - a)) * 255);
            return ("0" + Math.max(0, Math.min(255, v)).toString(16)).slice(-2);
        }).join("");
    }
    //: La paleta de la ventana en #rrggbb y los tamaños de letra del dibujo (`letra`).
    function paletaExportar() {
        var fondo = Qt.color(String(diagrama.pal.fondo)), paleta = {};
        for (var k in diagrama.pal) paleta[k] = diagrama._hex(Qt.color(String(diagrama.pal[k])), fondo);
        paleta.ui = theme.ui;
        paleta.mono = theme.mono;
        paleta.diminuto = diagrama.letra.fila;
        paleta.chico = diagrama.letra.nombre;
        paleta.cuerpo = diagrama.letra.titulo;
        paleta.tipo = diagrama.letra.tipo;
        paleta.marca = diagrama.letra.marca;
        paleta.radio = theme.radius;
        paleta.minmax = diagrama.minmax;
        return paleta;
    }
    function guardarSvg(url) {
        var r = app.exportarSvg(url, diagrama._datosExportar(), diagrama._donde(), diagrama.paletaExportar());
        diagrama.aviso(r.ok ? "Guardado: " + r.nombre : r.error);
    }
    function copiar(formato, nombre) {
        var texto = app.exportarModelo(diagrama.ruta, formato, diagrama.nombreBase);
        if (!texto) { diagrama.aviso("La base no está abierta."); return; }
        app.copyText(texto);
        diagrama.aviso("Copiado: " + nombre);
    }
    //: Con formato para Word o Docs (subrayados, cursivas, tablas) y en texto para lo demás.
    function copiarParaWord(formato, comoTexto, nombre) {
        var html = app.exportarModelo(diagrama.ruta, formato, diagrama.nombreBase);
        if (!html) { diagrama.aviso("La base no está abierta."); return; }
        app.copiarHtml(html, app.exportarModelo(diagrama.ruta, comoTexto, diagrama.nombreBase));
        diagrama.aviso("Copiado con formato: " + nombre);
    }
    function guardarModelo(f) {
        guardarTexto.formato = f.formato;
        guardarTexto.extension = f.extension;
        guardarTexto.nameFilters = [f.texto + " (*." + f.extension + ")"];
        guardarTexto.open();
    }

    NumberAnimation {
        id: entradaFlechas
        target: diagrama
        property: "_entradaFlechas"
        from: 0
        to: 1
        duration: 420
        easing.type: Easing.OutCubic
    }
    NumberAnimation on _fase {
        running: diagrama.activa && diagrama._foco !== "" && !diagrama._er
        from: 0
        to: 1
        duration: 1500
        loops: Animation.Infinite
    }

    Component.onCompleted: {
        diagrama._listo = true;
        diagrama.cargar(true);
    }
    Shortcut { sequence: "F5"; enabled: diagrama.activa; onActivated: diagrama.cargar(true) }
    Shortcut { sequence: "Ctrl+Shift+C"; enabled: diagrama.activa; onActivated: diagrama.copiarImagen() }
    Shortcut { sequence: "Ctrl+0"; enabled: diagrama.activa; onActivated: diagrama._ajustarVista() }
    Shortcut { sequence: "Ctrl+="; enabled: diagrama.activa; onActivated: diagrama._zoomVista(1.2) }
    Shortcut { sequence: "Ctrl+-"; enabled: diagrama.activa; onActivated: diagrama._zoomVista(1 / 1.2) }
    //: Los botones de zoom sirven también en «Relacional» (que se acerca a su manera).
    function _zoomVista(factor) {
        if (diagrama._lienzo) diagrama.acercar(factor, lienzo.width / 2, lienzo.height / 2);
        else relacional.acercar(factor, relacional.width / 2, relacional.height / 2);
    }
    function _ajustarVista() { if (diagrama._lienzo) diagrama.ajustar(); else relacional.ajustar(); }
    Shortcut { sequence: "Ctrl+F"; enabled: diagrama.activa; onActivated: buscador.focusInput() }
    Shortcut { sequence: "Esc"; enabled: diagrama.activa && diagrama.elegida !== ""; onActivated: diagrama.elegir("") }

    Connections {
        target: app
        function onDiagramaListo(ruta, datos) {
            if (ruta !== diagrama.ruta || (!datos.error && !diagrama._vigente(datos))) return;
            // Antes de publicarlo: las tarjetas se registran al crearse (ver `_registrar`).
            diagrama._items = {};
            diagrama._nuevas = {};
            diagrama._creadas = 0;
            if (!diagrama._sinEntrada) diagrama._entradaFlechas = 0;
            diagrama._movidas = datos.error ? {} : app.posicionesDiagramaDe(diagrama.ruta, datos.notacion);
            diagrama.anchoLienzo = datos.ancho || 0;
            diagrama.altoLienzo = datos.alto || 0;
            diagrama.datos = datos;
            diagrama.cargando = false;
            if (diagrama.elegida) diagrama.elegir(diagrama._caja(diagrama.elegida) ? diagrama.elegida : "");
            if (datos.error || diagrama._cajas.length === 0) diagrama._sinEntrada = false;
        }
        // Cambió la estructura (también desde la pizarra o una consulta): se vuelve a dibujar solo.
        function onEsquemaListo(ruta, datos) {
            if (ruta === diagrama.ruta) recargar.restart();
        }
        // Si no se pudo leer, «Relacional» lo dice (en vez de «no tiene tablas»).
        function onEsquemaFallo(ruta, mensaje) {
            if (ruta === diagrama.ruta && !diagrama._lienzo) relacional.cargar();
        }
        function onConexionFallida(ruta, mensaje) {
            if (ruta === diagrama.ruta && !diagrama._lienzo) relacional.cargar();
        }
    }
    Timer {
        id: recargar
        interval: 350
        onTriggered: {
            if (!diagrama._lienzo) { relacional.cargar(); return; }
            if (!diagrama.datos) return;
            diagrama._sinEntrada = true;
            diagrama.cargar(false);
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // ── la barra ──
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: theme.db_barra || 40
            color: theme.background
            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 14
                anchors.rightMargin: 8
                spacing: 6
                RotuloSeccion { text: "DIAGRAMA" }

                // Tablas | Entidad-relación | Relacional: carril segmentado, la elegida en bloque invertido.
                Rectangle {
                    Layout.leftMargin: 4
                    implicitWidth: notaciones.implicitWidth + 4
                    implicitHeight: notaciones.implicitHeight + 4
                    radius: theme.radius_small + 2
                    color: theme.raised
                    border.width: 1
                    border.color: theme.border
                    Row {
                        id: notaciones
                        anchors.centerIn: parent
                        spacing: 2
                        Repeater {
                            model: [{ id: "tablas", t: "Tablas", d: "Tarjetas con sus columnas y flechas de pata de gallo" },
                                    { id: "er", t: "Entidad-relación", d: "Modelo de Chen: entidades, relaciones, atributos y cardinalidad" },
                                    { id: "relacional", t: "Relacional", d: "Cada tabla escrita con su clave y sus claves foráneas" }]
                            delegate: Rectangle {
                                required property var modelData
                                readonly property bool elegida: diagrama.notacion === modelData.id
                                width: notacionTexto.implicitWidth + 20
                                height: theme.db_vista || 24
                                radius: theme.radius_small
                                color: elegida ? theme.accent
                                     : notacionRaton.containsMouse ? Qt.rgba(theme.ink.r, theme.ink.g, theme.ink.b, 0.07) : "transparent"
                                Behavior on color { ColorAnimation { duration: theme.fast } }
                                Text {
                                    id: notacionTexto
                                    anchors.centerIn: parent
                                    text: modelData.t
                                    color: parent.elegida ? theme.ink_inverse : theme.ink_dim
                                    font.pixelSize: theme.small
                                    font.family: theme.ui
                                    font.weight: Font.DemiBold
                                }
                                MouseArea {
                                    id: notacionRaton
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: diagrama.notacion = modelData.id
                                }
                                ToolTip.visible: notacionRaton.containsMouse
                                ToolTip.delay: 600
                                ToolTip.text: modelData.d
                            }
                        }
                    }
                }

                Text {
                    Layout.fillWidth: true
                    Layout.leftMargin: 6
                    text: {
                        if (!diagrama._lienzo) return relacional.resumen;
                        var d = diagrama.datos;
                        if (diagrama.cargando && (!d || !diagrama._vigente(d)))
                            return diagrama.notacion === "er" ? "deduciendo las entidades…" : "colocando las tablas…";
                        if (!d || d.error) return "";
                        if (d.notacion === "er")
                            return d.entidades + (d.entidades === 1 ? " entidad" : " entidades") + "  ·  "
                                + d.relaciones + (d.relaciones === 1 ? " relación" : " relaciones")
                                + (d.nm ? " (" + d.nm + " N:M)" : "")
                                + (d.debiles ? "  ·  " + d.debiles + (d.debiles === 1 ? " débil" : " débiles") : "")
                                + (d.sueltas ? "  ·  " + d.sueltas + " sin relaciones" : "");
                        return d.conectadas + d.sueltas + " tablas  ·  "
                            + d.aristas.length + (d.aristas.length === 1 ? " relación" : " relaciones")
                            + (d.islas > 1 ? "  ·  " + d.islas + " grupos" : "")
                            + (d.sueltas ? "  ·  " + d.sueltas + " sin relaciones" : "");
                    }
                    elide: Text.ElideRight
                    color: theme.ink_faint
                    font.pixelSize: theme.small
                    font.family: theme.ui
                }
                FilterField {
                    id: buscador
                    Layout.preferredWidth: Math.max(120, Math.min(220, diagrama.width * 0.18))
                    compact: true
                    escLimpia: true
                    placeholder: diagrama.notacion === "er" ? "buscar entidad…" : diagrama.notacion === "relacional" ? "buscar tabla o columna…" : "buscar tabla…"
                    shortcutHint: "Ctrl+F"
                    // Enter elige la primera que coincide y vuela hasta ella.
                    onAccepted: {
                        if (!diagrama._lienzo) {
                            if (relacional._vistas.length) relacional.ver(relacional._vistas[0].nombre);
                            return;
                        }
                        var h = diagrama._halladas ? Object.keys(diagrama._halladas) : [];
                        if (h.length === 0) return;
                        diagrama.elegir(h[0]);
                        diagrama.centrarEn(h[0]);
                    }
                    onTextChanged: vistazo.restart()
                }
                // Mientras se escribe, si sólo queda una, se va hacia ella.
                Timer {
                    id: vistazo
                    interval: 280
                    onTriggered: {
                        var h = diagrama._halladas ? Object.keys(diagrama._halladas) : [];
                        if (h.length === 1) diagrama.centrarEn(h[0]);
                    }
                }
                IconButton { quiet: true; iconName: "zoom-out"; iconSize: 14; tip: diagrama._lienzo ? "Alejar  (rueda o Ctrl+-)" : "Alejar  (Ctrl+rueda o Ctrl+-)"; onClicked: diagrama._zoomVista(1 / 1.2) }
                Text {
                    Layout.preferredWidth: 40
                    horizontalAlignment: Text.AlignHCenter
                    text: Math.round((diagrama._lienzo ? diagrama.zoom : relacional.zoom) * 100) + " %"
                    color: theme.ink_dim
                    font.pixelSize: theme.small
                    font.family: theme.mono
                }
                IconButton { quiet: true; iconName: "zoom-in"; iconSize: 14; tip: diagrama._lienzo ? "Acercar  (rueda o Ctrl+=)" : "Acercar  (Ctrl+rueda o Ctrl+=)"; onClicked: diagrama._zoomVista(1.2) }
                IconButton { quiet: true; iconName: "fit"; iconSize: 14; tip: diagrama._lienzo ? "Que quepa entero, centrado  (Ctrl+0 o doble clic en el fondo)" : "Que quepa entero  (Ctrl+0)"; onClicked: diagrama._ajustarVista() }
                IconButton {
                    quiet: true
                    iconName: "tree"
                    iconSize: 14
                    visible: diagrama._lienzo && Object.keys(diagrama._movidas).length > 0
                    tip: "Reordenar: cada figura a su sitio (olvida lo movido a mano)"
                    onClicked: diagrama.reordenar()
                }
                Rectangle { Layout.preferredWidth: 1; Layout.preferredHeight: 20; color: theme.border; Layout.leftMargin: 4; Layout.rightMargin: 4 }
                IconButton {
                    quiet: true
                    iconName: "copy"
                    iconSize: 14
                    tip: "Copiar como imagen, sin guardarla  (Ctrl+Mayús+C)"
                    enabled: menuExportar.hayDibujo
                    onClicked: diagrama.copiarImagen()
                }
                IconButton {
                    quiet: true
                    iconName: "image"
                    iconSize: 14
                    tip: "Guardar como imagen (PNG)"
                    enabled: menuExportar.hayDibujo
                    onClicked: guardarComo.open()
                }
                IconButton {
                    id: botonVer
                    quiet: true
                    iconName: "layers"
                    iconSize: 14
                    active: menuVer.visible
                    tip: "Qué se ve: columnas, atributos, cardinalidad, fondo blanco"
                    onClicked: menuVer.popup(botonVer, 0, botonVer.height + 2)
                }
                IconButton {
                    id: botonExportar
                    quiet: true
                    iconName: "share"
                    iconSize: 14
                    active: menuExportar.visible
                    tip: "Exportar: imagen, SQL, Mermaid, DBML, PlantUML, modelo relacional, diccionario de datos"
                    enabled: !!diagrama.ruta
                    onClicked: menuExportar.popup(botonExportar, 0, botonExportar.height + 2)
                }
                IconButton {
                    quiet: true
                    iconName: diagrama.cargando ? "stop" : "refresh"
                    iconSize: 14
                    tip: diagrama.cargando ? "Cancelar (contar las filas de cada tabla puede tardar)" : "Volver a leer  (F5)"
                    onClicked: diagrama.cargando ? app.cancelar(diagrama.ruta) : diagrama.cargar(true)
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            DbModeloRelacional {
                id: relacional
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: !diagrama._lienzo
                ruta: diagrama.ruta
                filtro: buscador.text
                tipos: diagrama.tipos
                paleta: diagrama.paletaExportar()
                onAbrirTabla: function(nombre, vista) { diagrama.abrirTabla(nombre, vista); }
                onVaciarFiltro: buscador.text = ""
            }

            Item {
                id: vista
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: diagrama._lienzo
                clip: true

                Text {
                    anchors.centerIn: parent
                    visible: !!diagrama.datos && (!!diagrama.datos.error || diagrama._cajas.length === 0)
                    width: Math.min(parent.width - 80, 520)
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    text: !diagrama.datos ? "" : diagrama.datos.error ? diagrama.datos.error : "Esta base no tiene tablas."
                    color: theme.ink_dim
                    font.pixelSize: theme.body
                    font.family: theme.ui
                }

                Flickable {
                    id: lienzo
                    anchors.fill: parent
                    contentWidth: diagrama.anchoLienzo * diagrama.zoom
                    contentHeight: diagrama.altoLienzo * diagrama.zoom
                    // Más pequeño que la vista: centrado.
                    leftMargin: Math.max(0, (width - contentWidth) / 2)
                    rightMargin: leftMargin
                    topMargin: Math.max(0, (height - contentHeight) / 2)
                    bottomMargin: topMargin
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ThinScrollBar {}
                    ScrollBar.horizontal: ThinScrollBar {}
                    onWidthChanged: Qt.callLater(function() { if (!vuelo.running) diagrama._llevar(lienzo.contentX, lienzo.contentY); })
                    onHeightChanged: Qt.callLater(function() { if (!vuelo.running) diagrama._llevar(lienzo.contentX, lienzo.contentY); })

                    // Un clic en el fondo suelta la figura elegida; doble clic, que quepa entero.
                    TapHandler {
                        onTapped: diagrama.elegir("")
                        onDoubleTapped: diagrama.ajustar()
                    }

                    Item {
                        id: dibujo
                        width: diagrama.anchoLienzo
                        height: diagrama.altoLienzo
                        scale: diagrama.zoom
                        transformOrigin: Item.TopLeft

                        // El fondo va en la imagen guardada (si no, sale transparente).
                        Rectangle { anchors.fill: parent; color: diagrama.pal.fondo }

                        Text {
                            visible: !!diagrama.datos && diagrama.datos.ySueltas >= 0
                            x: diagrama.datos ? diagrama.datos.xSueltas : 0
                            y: diagrama.datos ? diagrama.datos.ySueltas + 6 : 0
                            text: "SIN RELACIONES"
                            color: diagrama.pal.debil
                            opacity: diagrama._entradaFlechas
                            renderType: Text.CurveRendering
                            font.pixelSize: diagrama.letra.fila
                            font.family: theme.ui
                            font.weight: Font.DemiBold
                            font.letterSpacing: 1
                        }

                        // ── las flechas: debajo de las tarjetas, salvo las vivas y las que cruzan alguna ──
                        Repeater {
                            model: diagrama.datos && diagrama.datos.aristas ? diagrama.datos.aristas : []
                            delegate: Item {
                                id: arista
                                required property var modelData
                                readonly property Item madre: diagrama._items[modelData.desde] || null
                                readonly property Item hija: diagrama._items[modelData.hasta] || null
                                readonly property var g: arista.madre && arista.hija
                                    ? diagrama._geometria(arista.madre.x, arista.madre.y, arista.madre.width,
                                                          arista.hija.x, arista.hija.y, arista.hija.width,
                                                          arista.madre === arista.hija, arista.modelData)
                                    : null
                                readonly property bool viva: !!diagrama._foco && (modelData.desde === diagrama._foco || modelData.hasta === diagrama._foco)
                                readonly property bool apagada: (!!diagrama._foco && !viva)
                                    || (!!diagrama._halladas && !diagrama._halladas[modelData.desde] && !diagrama._halladas[modelData.hasta])
                                readonly property bool cruza: !!diagrama._cruza[modelData.desde + ">" + modelData.hasta]
                                property color tinta: arista.viva ? diagrama.pal.tinta : diagrama.pal.bordeFuerte
                                Behavior on tinta { ColorAnimation { duration: 160 } }
                                property real atenuado: arista.apagada ? 0.18 : 1
                                Behavior on atenuado { NumberAnimation { duration: 160 } }
                                visible: !!arista.g
                                z: arista.viva ? 3 : arista.cruza ? 2 : 0
                                opacity: diagrama._entradaFlechas * arista.atenuado

                                Shape {
                                    preferredRendererType: Shape.CurveRenderer
                                    ShapePath {
                                        strokeColor: arista.tinta
                                        strokeWidth: arista.viva ? 2 : 1.1
                                        strokeStyle: arista.cruza && !arista.viva ? ShapePath.DashLine : ShapePath.SolidLine
                                        dashPattern: [4, 3]
                                        fillColor: "transparent"
                                        startX: arista.g ? arista.g.x1 : 0
                                        startY: arista.g ? arista.g.y1 : 0
                                        PathCubic {
                                            x: arista.g ? arista.g.x2 : 0
                                            y: arista.g ? arista.g.y2 : 0
                                            control1X: arista.g ? arista.g.x1 + arista.g.l1 * arista.g.c : 0
                                            control1Y: arista.g ? arista.g.y1 : 0
                                            control2X: arista.g ? arista.g.x2 + arista.g.l2 * arista.g.c : 0
                                            control2Y: arista.g ? arista.g.y2 : 0
                                        }
                                    }
                                    // La pata de gallo (ver `_marcas`).
                                    ShapePath {
                                        strokeColor: arista.tinta
                                        strokeWidth: arista.viva ? 1.6 : 1.1
                                        fillColor: "transparent"
                                        PathMultiline { paths: arista.g ? diagrama._marcas(arista.g, arista.modelData) : [] }
                                    }
                                }
                                // «o»: en la madre, la foránea puede quedar vacía; en la hija, una
                                // fila de la madre puede no tener ninguna.
                                Rectangle {
                                    visible: !!arista.g && !arista.modelData.obligatoria
                                    x: arista.g ? arista.g.x1 + arista.g.l1 * 14 - 3 : 0
                                    y: arista.g ? arista.g.y1 - 3 : 0
                                    width: 6
                                    height: 6
                                    radius: 3
                                    color: diagrama.pal.fondo
                                    border.width: 1.1
                                    border.color: arista.tinta
                                }
                                Rectangle {
                                    readonly property real lejos: arista.modelData.unica ? 14 : 15
                                    visible: !!arista.g
                                    x: arista.g ? arista.g.x2 + arista.g.l2 * lejos - 3 : 0
                                    y: arista.g ? arista.g.y2 - 3 : 0
                                    width: 6
                                    height: 6
                                    radius: 3
                                    color: diagrama.pal.fondo
                                    border.width: 1.1
                                    border.color: arista.tinta
                                }
                                // Pulsos de la madre a la hija: por dónde corre la relación.
                                Repeater {
                                    model: arista.viva && arista.g ? 2 : 0
                                    delegate: Rectangle {
                                        required property int index
                                        readonly property point p: diagrama._punto(arista.g, (diagrama._fase + index * 0.5) % 1)
                                        x: p.x - 3.5
                                        y: p.y - 3.5
                                        width: 7
                                        height: 7
                                        radius: 3.5
                                        color: diagrama.pal.tinta
                                    }
                                }
                                // Qué columnas la unen, en medio de la curva.
                                Rectangle {
                                    readonly property point p: arista.g ? diagrama._punto(arista.g, 0.5) : Qt.point(0, 0)
                                    visible: arista.viva && !!arista.g
                                    x: p.x - width / 2
                                    y: p.y - height - 7
                                    width: etiqueta.implicitWidth + 14
                                    height: 20
                                    radius: 10
                                    color: diagrama.papel ? diagrama.pal.tarjeta : theme.overlay
                                    border.width: 1
                                    border.color: diagrama.pal.bordeFuerte
                                    Text {
                                        id: etiqueta
                                        anchors.centerIn: parent
                                        text: arista.modelData.columnas.join(", ") + "  →  " + arista.modelData.desde
                                              + (arista.modelData.aColumnas && arista.modelData.aColumnas.length
                                                 ? "." + arista.modelData.aColumnas.join(", ") : "")
                                              + (arista.modelData.alBorrar && arista.modelData.alBorrar !== "NO ACTION"
                                                 ? "  ·  al borrar " + arista.modelData.alBorrar : "")
                                        color: diagrama.pal.tinta
                                        renderType: Text.CurveRendering
                                        font.pixelSize: diagrama.letra.fila
                                        font.family: theme.mono
                                    }
                                }
                            }
                        }

                        // ── las tablas ──
                        Repeater {
                            model: diagrama.datos && diagrama.datos.tablas ? diagrama.datos.tablas : []
                            delegate: Rectangle {
                                id: caja
                                required property var modelData
                                required property int index
                                readonly property string nombre: modelData.nombre
                                readonly property bool enFoco: diagrama._foco === caja.nombre
                                readonly property bool elegidaAqui: diagrama.elegida === caja.nombre
                                readonly property bool hallada: !!diagrama._halladas && !!diagrama._halladas[caja.nombre]
                                //: 0 → 1 al aparecer (una tras otra, deprisa).
                                property real entrada: 0
                                property real atenuado: diagrama._encendida(caja.nombre) ? 1 : 0.28
                                Behavior on atenuado { NumberAnimation { duration: 160 } }
                                x: modelData.x
                                y: modelData.y
                                Behavior on x { enabled: diagrama._animarPosiciones; NumberAnimation { duration: 420; easing.type: Easing.OutCubic } }
                                Behavior on y { enabled: diagrama._animarPosiciones; NumberAnimation { duration: 420; easing.type: Easing.OutCubic } }
                                z: raton.drag.active ? 5 : 1
                                width: modelData.ancho
                                height: modelData.alto
                                radius: theme.radius
                                color: diagrama.pal.tarjeta
                                border.width: caja.enFoco || caja.hallada ? 1.5 : 1
                                border.color: caja.enFoco || caja.hallada || raton.containsMouse ? diagrama.pal.tinta : diagrama.pal.bordeFuerte
                                Behavior on border.color { ColorAnimation { duration: 140 } }
                                opacity: caja.entrada * caja.atenuado
                                scale: 0.92 + 0.08 * caja.entrada

                                SequentialAnimation {
                                    id: aparecer
                                    PauseAnimation { duration: Math.min(caja.index * 16, 480) }
                                    NumberAnimation { target: caja; property: "entrada"; to: 1; duration: 340; easing.type: Easing.OutCubic }
                                }
                                Component.onCompleted: {
                                    var quieta = diagrama._sinEntrada;
                                    diagrama._registrar(caja);
                                    if (quieta) caja.entrada = 1;
                                    else aparecer.start();
                                }

                                // Un halo: la que se arrastra o la que tiene el foco.
                                Rectangle {
                                    anchors.fill: parent
                                    anchors.margins: -5
                                    radius: theme.radius + 5
                                    color: "transparent"
                                    border.width: 1
                                    border.color: diagrama.pal.tinta
                                    opacity: raton.drag.active ? 0.4 : caja.enFoco ? 0.2 : 0
                                    Behavior on opacity { NumberAnimation { duration: 160 } }
                                }

                                MouseArea {
                                    id: raton
                                    property bool movida: false
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    // Arrastrar una tarjeta la mueve (el fondo sigue desplazando el lienzo).
                                    preventStealing: true
                                    drag.target: caja
                                    drag.minimumX: 0
                                    drag.minimumY: 0
                                    drag.threshold: 6
                                    cursorShape: drag.active ? Qt.ClosedHandCursor : Qt.PointingHandCursor
                                    onPressed: movida = false
                                    onPositionChanged: if (drag.active) movida = true
                                    onReleased: if (movida) diagrama._soltada(caja)
                                    onEntered: diagrama.resaltada = caja.nombre
                                    onExited: if (diagrama.resaltada === caja.nombre) diagrama.resaltada = ""
                                    onClicked: if (!movida) diagrama.elegir(caja.elegidaAqui ? "" : caja.nombre)
                                    onDoubleClicked: diagrama.abrirTabla(caja.nombre, "datos")
                                }

                                // La cabecera: en bloque invertido la elegida.
                                Rectangle {
                                    width: parent.width
                                    height: diagrama._cabecera
                                    topLeftRadius: theme.radius
                                    topRightRadius: theme.radius
                                    color: caja.elegidaAqui ? diagrama.pal.invertido : diagrama.pal.cabecera
                                    Behavior on color { ColorAnimation { duration: 160 } }
                                    Text {
                                        x: 10
                                        width: parent.width - 20 - filasTexto.implicitWidth
                                        anchors.verticalCenter: parent.verticalCenter
                                        text: caja.nombre
                                        elide: Text.ElideMiddle
                                        color: caja.elegidaAqui ? diagrama.pal.tintaInvertida : diagrama.pal.tinta
                                        renderType: Text.CurveRendering
                                        font.pixelSize: diagrama.letra.nombre
                                        font.family: theme.ui
                                        font.weight: Font.DemiBold
                                    }
                                    Text {
                                        id: filasTexto
                                        anchors.right: parent.right
                                        anchors.rightMargin: 10
                                        anchors.verticalCenter: parent.verticalCenter
                                        text: caja.modelData.filas === null || caja.modelData.filas === undefined ? ""
                                              : (diagrama.datos.aproximadas ? "≈" : "") + Cifras.numero(caja.modelData.filas)
                                        color: caja.elegidaAqui ? diagrama.pal.tintaInvertida : diagrama.pal.debil
                                        renderType: Text.CurveRendering
                                        font.pixelSize: diagrama.letra.tipo
                                        font.family: theme.mono
                                    }
                                }
                                Repeater {
                                    model: caja.modelData.columnas
                                    delegate: Item {
                                        id: columna
                                        required property var modelData
                                        required property int index
                                        x: 0
                                        y: diagrama._cabecera + index * diagrama._alturaFila
                                        width: caja.width
                                        height: diagrama._alturaFila
                                        Text {
                                            x: 8
                                            width: 24
                                            anchors.verticalCenter: parent.verticalCenter
                                            text: columna.modelData.pk ? "PK" : columna.modelData.fk ? "FK" : columna.modelData.unica ? "UQ" : ""
                                            color: columna.modelData.pk ? diagrama.pal.tinta : diagrama.pal.debil
                                            renderType: Text.CurveRendering
                                            font.pixelSize: diagrama.letra.marca
                                            font.family: theme.mono
                                            font.weight: Font.Bold
                                        }
                                        Text {
                                            x: 36
                                            width: parent.width * 0.6 - 36
                                            anchors.verticalCenter: parent.verticalCenter
                                            text: columna.modelData.nombre
                                            elide: Text.ElideRight
                                            color: columna.modelData.pk || columna.modelData.fk ? diagrama.pal.tinta : diagrama.pal.tenue
                                            renderType: Text.CurveRendering
                                            font.pixelSize: diagrama.letra.fila
                                            font.family: theme.ui
                                            font.weight: columna.modelData.pk ? Font.DemiBold : Font.Normal
                                        }
                                        Text {
                                            x: parent.width * 0.6 + 4
                                            width: parent.width * 0.4 - 14
                                            anchors.verticalCenter: parent.verticalCenter
                                            horizontalAlignment: Text.AlignRight
                                            text: columna.modelData.tipo
                                            elide: Text.ElideRight
                                            color: diagrama.pal.debil
                                            renderType: Text.CurveRendering
                                            font.pixelSize: diagrama.letra.tipo
                                            font.family: theme.mono
                                        }
                                    }
                                }
                                // Las que no caben; o, sin columnas a la vista, cuántas tiene.
                                Text {
                                    visible: caja.modelData.mas > 0
                                    x: caja.modelData.columnas.length ? 36 : 10
                                    y: diagrama._cabecera + caja.modelData.columnas.length * diagrama._alturaFila + 3
                                    text: caja.modelData.columnas.length === 0
                                          ? caja.modelData.mas + (caja.modelData.mas === 1 ? " columna" : " columnas")
                                          : "+" + caja.modelData.mas + (caja.modelData.mas === 1 ? " columna más" : " columnas más")
                                    color: diagrama.pal.debil
                                    renderType: Text.CurveRendering
                                    font.pixelSize: diagrama.letra.fila
                                    font.family: theme.ui
                                    font.italic: true
                                }
                            }
                        }

                        // ── el entidad-relación ──
                        DbDiagramaER {
                            anchors.fill: parent
                            visible: diagrama._er
                            diagrama: diagrama
                            datos: diagrama._er ? diagrama.datos : null
                        }
                    }
                }

                // La rueda acerca y aleja hacia el ratón (con o sin Ctrl); Mayús+rueda desplaza de
                // lado y Alt+rueda, de arriba abajo. Deslizar de lado en un panel táctil, desplaza.
                MouseArea {
                    anchors.fill: lienzo
                    acceptedButtons: Qt.NoButton
                    onWheel: function(rueda) {
                        var dx = rueda.angleDelta.x, dy = rueda.angleDelta.y;
                        if (rueda.modifiers & Qt.ShiftModifier) diagrama._desplazar(-(dy || dx) / 2, 0);
                        else if (rueda.modifiers & Qt.AltModifier) diagrama._desplazar(0, -(dx || dy) / 2);
                        else if (dy === 0 && dx !== 0) diagrama._desplazar(-dx / 2, 0);
                        else if (dy !== 0) diagrama.acercar(Math.pow(1.15, dy / 120), rueda.x, rueda.y);
                    }
                }

                // Lo que se puede hacer: al llegar el diagrama, y se va sola (tapaba tarjetas).
                Rectangle {
                    id: ayudaCaja
                    visible: opacity > 0 && vista.width > 620
                    opacity: 0
                    SequentialAnimation {
                        id: mostrarAyuda
                        NumberAnimation { target: ayudaCaja; property: "opacity"; to: 1; duration: 300 }
                        PauseAnimation { duration: 6000 }
                        NumberAnimation { target: ayudaCaja; property: "opacity"; to: 0; duration: 900 }
                    }
                    anchors.left: parent.left
                    anchors.bottom: parent.bottom
                    anchors.margins: 14
                    width: ayuda.implicitWidth + 20
                    height: 24
                    radius: 12
                    color: Qt.alpha(theme.surface, 0.9)
                    border.width: 1
                    border.color: theme.border
                    Text {
                        id: ayuda
                        anchors.centerIn: parent
                        text: "arrastra una figura para moverla  ·  doble clic abre sus datos  ·  rueda: acercar o alejar  ·  Mayús+rueda: de lado"
                        color: theme.ink_faint
                        font.pixelSize: theme.tiny
                        font.family: theme.ui
                    }
                }

                // ── el minimapa: todo el lienzo en pequeño; pulsar o arrastrar lleva la vista ──
                Rectangle {
                    id: mapa
                    readonly property real escala: diagrama.anchoLienzo > 0 && diagrama.altoLienzo > 0
                                                   ? Math.min(200 / diagrama.anchoLienzo, 140 / diagrama.altoLienzo) : 0
                    visible: diagrama._cajas.length > 1
                             && (lienzo.contentWidth > lienzo.width + 1 || lienzo.contentHeight > lienzo.height + 1)
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    anchors.margins: 14
                    width: diagrama.anchoLienzo * escala + 12
                    height: diagrama.altoLienzo * escala + 12
                    radius: theme.radius
                    color: Qt.alpha(theme.surface, 0.94)
                    border.width: 1
                    border.color: theme.border_strong

                    Item {
                        x: 6
                        y: 6
                        width: diagrama.anchoLienzo * mapa.escala
                        height: diagrama.altoLienzo * mapa.escala
                        Repeater {
                            model: mapa.visible ? diagrama._cajas : []
                            delegate: Rectangle {
                                required property var modelData
                                readonly property Item t: diagrama._items[modelData.nombre] || null
                                visible: !!t
                                x: t ? t.x * mapa.escala : 0
                                y: t ? t.y * mapa.escala : 0
                                width: Math.max(2, modelData.ancho * mapa.escala)
                                height: Math.max(2, modelData.alto * mapa.escala)
                                radius: 1
                                color: diagrama._foco === modelData.nombre ? theme.ink : theme.ink_faint
                                opacity: diagrama._encendida(modelData.nombre) ? 0.85 : 0.3
                            }
                        }
                        // Lo que se ve ahora.
                        Rectangle {
                            x: Math.max(0, lienzo.contentX / diagrama.zoom * mapa.escala)
                            y: Math.max(0, lienzo.contentY / diagrama.zoom * mapa.escala)
                            width: Math.min(parent.width - x, lienzo.width / diagrama.zoom * mapa.escala)
                            height: Math.min(parent.height - y, lienzo.height / diagrama.zoom * mapa.escala)
                            color: Qt.alpha(theme.ink, 0.06)
                            border.width: 1
                            border.color: theme.ink
                            radius: 2
                        }
                        MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            function llevar(m) {
                                vuelo.stop();
                                diagrama._vuelo = null;
                                diagrama._llevar(m.x / mapa.escala * diagrama.zoom - lienzo.width / 2,
                                                 m.y / mapa.escala * diagrama.zoom - lienzo.height / 2);
                            }
                            onPressed: function(m) { llevar(m); }
                            onPositionChanged: function(m) { if (pressed) llevar(m); }
                        }
                    }
                }
            }

            // ── la figura elegida: qué arrastra borrar en ella (o, un rombo, quién participa) ──
            Rectangle { Layout.preferredWidth: 1; Layout.fillHeight: true; color: theme.border; visible: panel.visible }
            Rectangle {
                id: panel
                visible: diagrama._lienzo && diagrama.elegida !== "" && (!!diagrama.arrastre || diagrama._rombo)
                Layout.preferredWidth: Math.round(Math.max(250, Math.min(340, diagrama.width * 0.3)))
                Layout.fillHeight: true
                color: theme.surface
                readonly property string tabla: diagrama._tablaDe(diagrama.elegida)
                readonly property var efectos: diagrama.arrastre && diagrama.arrastre.efectos ? diagrama.arrastre.efectos : []
                readonly property var vistas: diagrama.arrastre && diagrama.arrastre.vistas ? diagrama.arrastre.vistas : []

                Flickable {
                    anchors.fill: parent
                    contentWidth: width
                    contentHeight: panelColumna.implicitHeight + 32
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ThinScrollBar {}

                    ColumnLayout {
                        id: panelColumna
                        x: 16
                        y: 14
                        width: parent.width - 32
                        spacing: 12

                        RowLayout {
                            Layout.fillWidth: true
                            Text {
                                Layout.fillWidth: true
                                text: diagrama._figura ? diagrama._figura.texto : diagrama.elegida
                                elide: Text.ElideMiddle
                                color: theme.ink
                                font.pixelSize: theme.body
                                font.family: theme.ui
                                font.weight: Font.DemiBold
                            }
                            IconButton { quiet: true; iconName: "target"; iconSize: 12; tip: "Llevar la vista hasta ella"; onClicked: diagrama.centrarEn(diagrama.elegida) }
                            IconButton { quiet: true; iconName: "close"; iconSize: 10; tip: "Soltar  (Esc)"; onClicked: diagrama.elegir("") }
                        }
                        Flow {
                            Layout.fillWidth: true
                            visible: !diagrama._rombo
                            spacing: 6
                            IconButton { text: "Datos"; iconName: "table"; onClicked: diagrama.abrirTabla(panel.tabla, "datos") }
                            IconButton { text: "Estructura"; onClicked: diagrama.abrirTabla(panel.tabla, "estructura") }
                            IconButton { text: "Perfil"; iconName: "histogram"; onClicked: diagrama.abrirTabla(panel.tabla, "perfil") }
                        }

                        // ── un rombo del entidad-relación ──
                        ColumnLayout {
                            Layout.fillWidth: true
                            visible: diagrama._rombo
                            spacing: 8
                            RotuloSeccion {
                                text: !diagrama._figura ? "" : diagrama._figura.nombre.indexOf("nm:") === 0 ? "RELACIÓN N:M"
                                      : diagrama._figura.debil ? "RELACIÓN IDENTIFICADORA" : "RELACIÓN"
                            }
                            Text {
                                Layout.fillWidth: true
                                text: diagrama._figura ? diagrama._figura.detalle : ""
                                wrapMode: Text.WrapAtWordBoundaryOrAnywhere
                                color: theme.ink_dim
                                font.pixelSize: theme.small
                                font.family: theme.mono
                            }
                            Repeater {
                                model: diagrama._participantes
                                delegate: RowLayout {
                                    id: participante
                                    required property var modelData
                                    Layout.fillWidth: true
                                    spacing: 8
                                    DbPastilla {
                                        compacta: true
                                        lleno: participante.modelData.total
                                        texto: diagrama.minmax ? "(" + participante.modelData.min + "," + participante.modelData.max + ")"
                                                               : participante.modelData.card
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        text: participante.modelData.texto + (participante.modelData.rol ? "  (" + participante.modelData.rol + ")" : "")
                                        elide: Text.ElideRight
                                        color: theme.ink
                                        font.pixelSize: theme.small
                                        font.family: theme.mono
                                        font.underline: participanteRaton.containsMouse
                                        MouseArea {
                                            id: participanteRaton
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: {
                                                diagrama.elegir(participante.modelData.nombre);
                                                diagrama.centrarEn(participante.modelData.nombre);
                                            }
                                        }
                                    }
                                }
                            }
                            Text {
                                Layout.fillWidth: true
                                text: "Relleno: participación total (toda fila de esa tabla está en la relación)."
                                wrapMode: Text.WordWrap
                                color: theme.ink_faint
                                font.pixelSize: theme.tiny
                                font.family: theme.ui
                            }
                            IconButton {
                                iconName: "table"
                                text: "Abrir «" + panel.tabla + "»"
                                elideText: true
                                // Con el panel aún sin ancho la columna mide -32: un tope negativo
                                // dejaba el layout recolocándose sin fin (la ventana se colgaba).
                                Layout.maximumWidth: Math.max(0, panelColumna.width)
                                onClicked: diagrama.abrirTabla(panel.tabla, "datos")
                            }
                        }

                        // ── qué arrastra borrar ──
                        ColumnLayout {
                            Layout.fillWidth: true
                            visible: !diagrama._rombo
                            spacing: 12
                            RotuloSeccion { text: "SI BORRAS FILAS DE AQUÍ" }
                            Rectangle {
                                Layout.fillWidth: true
                                visible: !!diagrama.arrastre && diagrama.arrastre.bloquea
                                implicitHeight: bloqueaTexto.implicitHeight + 14
                                radius: theme.radius_small
                                color: theme.accent
                                Text {
                                    id: bloqueaTexto
                                    x: 10
                                    y: 7
                                    width: parent.width - 20
                                    text: "La base no lo dejará mientras otras filas las referencien (RESTRICT / NO ACTION)."
                                    wrapMode: Text.WordWrap
                                    color: theme.ink_inverse
                                    font.pixelSize: theme.small
                                    font.family: theme.ui
                                    font.weight: Font.DemiBold
                                }
                            }
                            Text {
                                Layout.fillWidth: true
                                visible: panel.efectos.length === 0
                                text: "Ninguna tabla la referencia: se borran sin tocar nada más."
                                wrapMode: Text.WordWrap
                                color: theme.ink_dim
                                font.pixelSize: theme.small
                                font.family: theme.ui
                            }
                            Repeater {
                                model: panel.efectos
                                delegate: RowLayout {
                                    id: efecto
                                    required property var modelData
                                    Layout.fillWidth: true
                                    Layout.leftMargin: (modelData.nivel - 1) * 16
                                    spacing: 8
                                    Text {
                                        Layout.alignment: Qt.AlignTop
                                        visible: efecto.modelData.nivel > 1
                                        text: "↳"
                                        color: theme.ink_faint
                                        font.pixelSize: theme.small
                                        font.family: theme.ui
                                    }
                                    ColumnLayout {
                                        Layout.fillWidth: true
                                        spacing: 2
                                        RowLayout {
                                            spacing: 6
                                            Text {
                                                text: efecto.modelData.tabla
                                                color: theme.ink
                                                font.underline: efectoRaton.containsMouse
                                                font.pixelSize: theme.small
                                                font.family: theme.mono
                                                MouseArea {
                                                    id: efectoRaton
                                                    anchors.fill: parent
                                                    hoverEnabled: true
                                                    cursorShape: Qt.PointingHandCursor
                                                    // Elegirla también lleva la vista hasta ella (en el E-R, a su entidad).
                                                    onClicked: {
                                                        var figura = diagrama._figuraDe(efecto.modelData.tabla);
                                                        if (!diagrama._caja(figura)) return;
                                                        diagrama.elegir(figura);
                                                        diagrama.centrarEn(figura);
                                                    }
                                                }
                                            }
                                            Rectangle {
                                                implicitWidth: reglaTexto.implicitWidth + 10
                                                implicitHeight: 16
                                                radius: 8
                                                color: efecto.modelData.bloquea ? theme.accent : "transparent"
                                                border.width: efecto.modelData.bloquea ? 0 : 1
                                                border.color: theme.border_strong
                                                Text {
                                                    id: reglaTexto
                                                    anchors.centerIn: parent
                                                    text: efecto.modelData.regla
                                                    color: efecto.modelData.bloquea ? theme.ink_inverse : theme.ink_dim
                                                    font.pixelSize: 9
                                                    font.family: theme.ui
                                                    font.weight: Font.DemiBold
                                                }
                                            }
                                        }
                                        Text {
                                            Layout.fillWidth: true
                                            text: efecto.modelData.efecto
                                            wrapMode: Text.WordWrap
                                            color: theme.ink_dim
                                            font.pixelSize: theme.small
                                            font.family: theme.ui
                                        }
                                    }
                                }
                            }

                            RotuloSeccion { text: "SI BORRAS LA TABLA"; Layout.topMargin: 6 }
                            Text {
                                Layout.fillWidth: true
                                text: panel.vistas.length === 0 ? "Ninguna vista la usa."
                                      : (panel.vistas.length === 1 ? "Deja de funcionar la vista " : "Dejan de funcionar las vistas ")
                                        + panel.vistas.join(", ") + "."
                                wrapMode: Text.WordWrap
                                color: panel.vistas.length ? theme.ink : theme.ink_dim
                                font.pixelSize: theme.small
                                font.family: theme.ui
                            }
                            IconButton {
                                iconName: "search"
                                text: "Dónde se usa en el código"
                                onClicked: diagrama.usos(panel.tabla)
                            }
                        }
                    }
                }
            }
        }
    }

    // ── qué se ve ──
    ThemedMenu {
        id: menuVer
        menuWidth: 270
        itemHeight: 26
        checkColumn: true
        elevated: true

        ThemedMenuItem { titulo: true; text: "Columnas de cada tarjeta"; visible: diagrama.notacion === "tablas"; height: visible ? implicitHeight : 0 }
        Repeater {
            model: [{ id: "todas", t: "Todas" }, { id: "claves", t: "Sólo las de las claves (PK y FK)" }, { id: "ninguna", t: "Ninguna: sólo el nombre" }]
            delegate: ThemedMenuItem {
                required property var modelData
                visible: diagrama.notacion === "tablas"
                height: visible ? implicitHeight : 0
                text: modelData.t
                marked: diagrama.columnas === modelData.id
                onTriggered: diagrama.columnas = modelData.id
            }
        }
        ThemedMenuItem { titulo: true; text: "Atributos de cada entidad"; visible: diagrama.notacion === "er"; height: visible ? implicitHeight : 0 }
        Repeater {
            model: [{ id: "todos", t: "Todos" }, { id: "clave", t: "Sólo la clave" }, { id: "ninguno", t: "Ninguno" }]
            delegate: ThemedMenuItem {
                required property var modelData
                visible: diagrama.notacion === "er"
                height: visible ? implicitHeight : 0
                text: modelData.t
                marked: diagrama.atributos === modelData.id
                onTriggered: diagrama.atributos = modelData.id
            }
        }
        ThemedMenuItem { titulo: true; text: "Cardinalidad"; visible: diagrama.notacion === "er"; height: visible ? implicitHeight : 0 }
        ThemedMenuItem {
            visible: diagrama.notacion === "er"
            height: visible ? implicitHeight : 0
            text: "1 : N  (Chen)"
            marked: !diagrama.minmax
            onTriggered: diagrama.minmax = false
        }
        ThemedMenuItem {
            visible: diagrama.notacion === "er"
            height: visible ? implicitHeight : 0
            text: "(mín, máx)  de cada entidad"
            marked: diagrama.minmax
            onTriggered: diagrama.minmax = true
        }
        ThemedMenuItem {
            visible: diagrama.notacion === "relacional"
            height: visible ? implicitHeight : 0
            text: "Mostrar el tipo de cada atributo"
            marked: diagrama.tipos
            onTriggered: diagrama.tipos = !diagrama.tipos
        }
        MenuLine { visible: diagrama._lienzo; height: visible ? implicitHeight : 0 }
        ThemedMenuItem {
            visible: diagrama._lienzo
            height: visible ? implicitHeight : 0
            text: "Fondo blanco (para imprimir)"
            marked: diagrama.papel
            onTriggered: diagrama.papel = !diagrama.papel
        }
    }

    // ── exportar ──
    ThemedMenu {
        id: menuExportar
        menuWidth: 300
        itemHeight: 26
        elevated: true
        readonly property bool hayDibujo: diagrama._lienzo
            ? !!diagrama.datos && !diagrama.datos.error && diagrama._cajas.length > 0
            : relacional.relaciones.length > 0

        ThemedMenuItem {
            iconName: "copy"
            text: "Copiar imagen  (Ctrl+Mayús+C)"
            enabled: menuExportar.hayDibujo
            onTriggered: diagrama.copiarImagen()
        }
        ThemedMenuItem {
            iconName: "image"
            text: "Imagen PNG…"
            enabled: menuExportar.hayDibujo
            onTriggered: guardarComo.open()
        }
        ThemedMenuItem {
            iconName: "image"
            text: "Imagen vectorial SVG (Word, presentaciones)…"
            enabled: menuExportar.hayDibujo
            onTriggered: guardarSvgComo.open()
        }
        MenuLine {}
        ThemedMenu {
            title: "Copiar"
            menuWidth: 300
            itemHeight: 26
            ThemedMenuItem { text: "Modelo relacional (texto)"; onTriggered: diagrama.copiar("relacional", "modelo relacional") }
            ThemedMenuItem {
                text: "Modelo relacional para Word (con formato)"
                onTriggered: diagrama.copiarParaWord("relacional_html", "relacional", "modelo relacional")
            }
            ThemedMenuItem {
                text: "Diccionario de datos para Word (con formato)"
                onTriggered: diagrama.copiarParaWord("diccionario_html", "diccionario_md", "diccionario de datos")
            }
            MenuLine {}
            ThemedMenuItem { text: "SQL que la crea (CREATE TABLE)"; onTriggered: diagrama.copiar("sql", "SQL") }
            ThemedMenuItem { text: "Mermaid (erDiagram)"; onTriggered: diagrama.copiar("mermaid", "Mermaid") }
            ThemedMenuItem { text: "DBML (dbdiagram.io)"; onTriggered: diagrama.copiar("dbml", "DBML") }
            ThemedMenuItem { text: "PlantUML"; onTriggered: diagrama.copiar("plantuml", "PlantUML") }
        }
        ThemedMenu {
            title: "Guardar como archivo"
            menuWidth: 300
            itemHeight: 26
            Repeater {
                model: app.formatosModelo()
                delegate: ThemedMenuItem {
                    required property var modelData
                    text: modelData.texto + "…"
                    onTriggered: diagrama.guardarModelo(modelData)
                }
            }
        }
    }

    FileDialog {
        id: guardarComo
        title: "Guardar el diagrama"
        fileMode: FileDialog.SaveFile
        nameFilters: ["Imagen PNG (*.png)"]
        onAccepted: {
            var ruta = app.localPath(selectedFile.toString());
            diagrama.guardarImagen(/\.png$/i.test(ruta) ? ruta : ruta + ".png");
        }
    }
    FileDialog {
        id: guardarSvgComo
        title: "Guardar el diagrama (SVG)"
        fileMode: FileDialog.SaveFile
        nameFilters: ["Imagen SVG (*.svg)"]
        onAccepted: diagrama.guardarSvg(selectedFile.toString())
    }
    FileDialog {
        id: guardarTexto
        property string formato: ""
        property string extension: ""
        title: "Exportar el modelo"
        fileMode: FileDialog.SaveFile
        onAccepted: {
            var texto = app.exportarModelo(diagrama.ruta, guardarTexto.formato, diagrama.nombreBase);
            if (!texto) { diagrama.aviso("La base no está abierta."); return; }
            var r = app.guardarTexto(selectedFile.toString(), texto, guardarTexto.extension);
            diagrama.aviso(r.ok ? "Guardado: " + r.nombre : r.error);
        }
    }
}
