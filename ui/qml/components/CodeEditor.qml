// CodeEditor.qml — el IDE de Chimera.
//
// Ventana propia, no una tarjeta flotando encima de la principal, sin el marco
// del sistema: minimizar, maximizar y redimensionar vienen de `VentanaSinMarco`,
// que es un `ApplicationWindow` —no un `Window` a secas— porque el diálogo de
// «hay cambios sin guardar» es un `Dialog`, y un `Dialog` necesita el `Overlay`
// que sólo trae `ApplicationWindow` —con `Window` a secas se dibuja sin fondo
// oscurecido y sin bloquear el resto.
//
// Varios archivos a la vez, en pestañas —cada una con su propio `EditorPane`
// (ver ese archivo): su propio documento, su propio deshacer, su propio
// scroll—.  Cambiar de pestaña no relee nada ni pierde nada: el `EditorPane`
// de la pestaña anterior se queda vivo y oculto, no se destruye.
//
// Tres columnas, igual que la ventana principal: árbol de archivos del
// proyecto a la izquierda, el texto en medio, el esquema de la pestaña
// ACTIVA a la derecha. Las dos de los lados se ocultan con un botón —a veces
// se quiere el proyecto entero a mano, a veces sólo el archivo, sin nada
// alrededor que distraiga.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import chimera 1.0

// La barra de título es la propia (`titleBar`): junta en una sola fila de
// 30 px lo que antes eran dos —título de Windows y botones—.
VentanaSinMarco {
    id: root

    // Mostrar la ventana: maximizada la primera vez (y si estaba oculta);
    // si ya está a la vista, se respeta el tamaño que le haya dado el usuario.
    function _present() {
        if (!root.visible) {
            // Una ventana más sale en la pantalla de la última usada, no siempre en la principal.
            root._maximize(typeof ipc.cercaDe === "function" ? ipc.cercaDe() : null);
            root.show();
        } else if (root.visibility === Window.Minimized) {
            // Como estaba: maximizada por Windows (Win+↑) vuelve maximizada, no a su tamaño normal.
            if (!ventanaNativa.desminimizar(root)) root.showNormal();
        }
        // Sin pantalla (pruebas, capturas) Qt no sabe traer al frente y lo avisa.
        if (Qt.platform.pluginName !== "offscreen") root.raise();
        root.requestActivate();
    }

    // `trabajo()` con el bucle de eventos libre un par de fotogramas: la ventana
    // ya se pintó y lo que tarda no retrasa lo primero que se ve. Con un
    // temporizador y no `frameSwapped`, que llega desde el hilo de render.
    property var _trasFotograma: []
    function trasPrimerFotograma(trabajo) {
        root._trasFotograma.push(trabajo);
        if (!trasFotogramaTimer.running) trasFotogramaTimer.start();
    }
    Timer {
        id: trasFotogramaTimer
        interval: 40
        onTriggered: {
            var pendientes = root._trasFotograma;
            root._trasFotograma = [];
            for (var i = 0; i < pendientes.length; i++) pendientes[i]();
        }
    }

    // ── qué archivos hay abiertos y cuál se ve ─────────────────────────────
    // `ListModel`, no un array de JS a secas: cerrar la pestaña 2 de 5 tiene
    // que destruir SÓLO el `EditorPane` de esa pestaña y dejar los otros
    // cuatro con su documento y su deshacer intactos. Un array de JS
    // reasignado entero no distingue eso de los cinco `Repeater` volviendo a
    // nacer desde cero —cada uno perdería su deshacer al primer cierre de
    // una pestaña que no fuera la última—; `ListModel.remove()` sí.
    // Al volver a esta ventana —de otro editor, de la consola, de donde
    // sea— es cuando tiene sentido preguntar si el archivo que se está
    // mirando sigue siendo el que hay en disco: es justo el rato en el que
    // ha podido cambiar sin que nadie lo viera.  El otro momento —volver a
    // una pestaña— lo mira el propio panel (`EditorPane.onIsActiveChanged`).
    onActiveChanged: {
        if (!root.active) return;
        var pane = root._activePane();
        if (pane) pane.checkDisk();
    }
    //: Cuándo se leyó el árbol. Lo de fuera lo trae el vigía (`vigia_carpeta.py`) al momento:
    //: releer al volver a la ventana era un recorrido del disco más compitiendo con ella.
    property real _arbolLeido: 0

    ListModel { id: openTabsModel }
    property int currentIndex: -1

    // ── dos mitades (editor dividido) ─────────────────────────────────────
    // Cada pestaña es de una mitad (`grupo`: 0 izquierda, 1 derecha) y cada una enseña la
    // suya; `currentIndex` sigue siendo la del foco, así que guardar, buscar o depurar
    // actúan donde se escribe sin cambiar nada más. Una pestaña vive en UNA sola mitad:
    // dos editores del mismo archivo serían dos documentos que se pisarían al guardar.
    property int _revGrupos: 0
    //: La ruta que enseña cada mitad mientras el foco está en la otra.
    property var _vistaDe: ["", ""]
    //: Qué parte del ancho es de la mitad izquierda (el asa la cambia; doble clic, a la mitad).
    property real fraccionDivision: 0.5
    readonly property int grupoFoco: { root._revGrupos; return root._grupoDe(root.currentIndex); }
    readonly property bool dividido: {
        root._revGrupos;
        for (var i = 0; i < openTabsModel.count; i++) if (openTabsModel.get(i).grupo === 1) return true;
        return false;
    }
    Connections {
        target: openTabsModel
        function onCountChanged() { root._revGrupos++; root._sesionCambio(); }
        function onDataChanged() { root._revGrupos++; root._sesionCambio(); }
    }
    onCurrentIndexChanged: {
        root._sesionCambio();
        if (root.currentIndex < 0 || root.currentIndex >= openTabsModel.count) return;
        var vista = root._vistaDe.slice();
        vista[root._grupoDe(root.currentIndex)] = openTabsModel.get(root.currentIndex).path;
        root._vistaDe = vista;
        // Dividido, la pestaña de antes sigue a la vista y conservaría el teclado: se escribiría
        // en una mitad mientras Guardar actúa sobre la otra. El foco va con la pestaña.
        // (Salvo que se esté eligiendo en BUSCAR: ahí la pestaña sólo enseña.)
        if (root.dividido && !buscarPanel.conFoco) {
            var pane = root._activePane();
            if (pane && !pane.conFoco) root._enfocarActiva();
        }
    }
    function _grupoDe(i) {
        return i >= 0 && i < openTabsModel.count ? (openTabsModel.get(i).grupo || 0) : 0;
    }
    //: La pestaña que se ve en la mitad `g`: la del foco si es de ahí; si no, la última que se miró.
    function _visibleDe(g) {
        root._revGrupos;
        if (root.currentIndex >= 0 && root._grupoDe(root.currentIndex) === g) return root.currentIndex;
        var ultima = -1;
        for (var i = 0; i < openTabsModel.count; i++) {
            if ((openTabsModel.get(i).grupo || 0) !== g) continue;
            if (openTabsModel.get(i).path === root._vistaDe[g]) return i;
            ultima = i;
        }
        return ultima;
    }
    //: Cambia una pestaña de sitio dentro de su mitad (arrastrar o el menú). La abierta sigue
    //: abierta: se busca por su ruta, que no cambia; los editores no se rehacen (el Repeater mueve).
    function moverPestana(de, a) {
        if (de === a || de < 0 || a < 0 || de >= openTabsModel.count || a >= openTabsModel.count) return;
        if (root._grupoDe(de) !== root._grupoDe(a)) return;
        var activa = root.currentIndex >= 0 && root.currentIndex < openTabsModel.count
                     ? openTabsModel.get(root.currentIndex).path : "";
        openTabsModel.move(de, a, 1);
        for (var i = 0; i < openTabsModel.count; i++) {
            if (openTabsModel.get(i).path !== activa) continue;
            if (root.currentIndex !== i) root.currentIndex = i;
            break;
        }
        root._revGrupos++;
        root._sesionCambio();
    }
    //: La pestaña de al lado en la misma mitad (`paso` -1 izquierda, +1 derecha), o -1.
    function _vecinaEnGrupo(i, paso) {
        var g = root._grupoDe(i);
        for (var j = i + paso; j >= 0 && j < openTabsModel.count; j += paso)
            if (root._grupoDe(j) === g) return j;
        return -1;
    }
    //: Lleva una pestaña a la otra mitad (y el foco con ella). Con una sola pestaña en su
    //: mitad no hay nada que dividir: se dice cómo, en vez de dejar la otra mitad vacía.
    function moverALaOtraMitad(index) {
        if (index < 0 || index >= openTabsModel.count) return;
        var origen = root._grupoDe(index);
        var enSuMitad = root._indicesDe(function(i) { return root._grupoDe(i) === origen; }).length;
        if (enSuMitad < 2 && !root.dividido) {
            root.flash("Abre otro archivo y vuelve a pulsar " + root.textoAtajo("editor.dividir")
                       + ": la pestaña activa pasa a la otra mitad");
            return;
        }
        openTabsModel.setProperty(index, "grupo", 1 - origen);
        root._normalizarGrupos();
        root.currentIndex = -1;                 // que `onCurrentIndexChanged` apunte su mitad nueva
        root.currentIndex = index;
        root._enfocarActiva();
    }
    function dividirEditor() { if (root.currentIndex >= 0) root.moverALaOtraMitad(root.currentIndex); }

    // ── ajuste de línea, por tipo de archivo ──────────────────────────────
    // Se activa para la extensión de la pestaña (Alt+Z) y se recuerda: un .md o un .log se
    // leen partidos; el código, que se lee en columnas, no cambia salvo que se pida.
    property var _extAjuste: String(app.uiPref("code.ajusteLinea") || "").split(",").filter(function(e) { return e !== ""; })
    function _extension(ruta) {
        var nombre = String(ruta || "").split(/[\\/]/).pop();
        var punto = nombre.lastIndexOf(".");
        return punto > 0 ? nombre.substring(punto).toLowerCase() : "(sin extensión)";
    }
    function alternarAjuste() {
        if (!root.path) return;
        var ext = root._extension(root.path);
        var lista = root._extAjuste.slice();
        var i = lista.indexOf(ext);
        if (i >= 0) lista.splice(i, 1); else lista.push(ext);
        root._extAjuste = lista;
        app.setUiPref("code.ajusteLinea", lista.join(","));
        root.flash((i >= 0 ? "Sin ajuste de línea" : "Ajuste de línea") + " para los " + ext);
    }
    function unirMitades() {
        for (var i = 0; i < openTabsModel.count; i++) openTabsModel.setProperty(i, "grupo", 0);
    }
    //: El foco a la mitad `g` (Ctrl+1 / Ctrl+2), a la pestaña que se ve en ella.
    function irALaMitad(g) {
        var i = root._visibleDe(g);
        if (i < 0) return;
        root.currentIndex = i;
        root._enfocarActiva();
    }
    //: Si la izquierda se queda sin pestañas, la derecha pasa a ser la única: nunca un hueco vacío.
    function _normalizarGrupos() {
        var hay = [false, false];
        for (var i = 0; i < openTabsModel.count; i++) hay[openTabsModel.get(i).grupo || 0] = true;
        if (!hay[0] && hay[1]) root.unirMitades();
    }
    function _enfocarActiva() {
        Qt.callLater(function() { var p = root._activePane(); if (p) p.focusEditor(); });
    }
    //: Abrir un archivo en la otra mitad (Alt+clic en el árbol, «Abrir a un lado»).
    function abrirAUnLado(filePath) {
        var otra = 1 - root.grupoFoco;
        var existente = root._tabIndexFor(filePath);
        if (existente < 0) {
            root.openFile(filePath, 0, openTabsModel.count > 0 ? otra : 0);
        } else if (root.dividido && root._grupoDe(existente) === otra) {
            root.currentIndex = existente;
            root._enfocarActiva();
        } else {
            root.moverALaOtraMitad(existente);
        }
    }

    readonly property var _activeTabData: (root.currentIndex >= 0 && root.currentIndex < openTabsModel.count)
        ? openTabsModel.get(root.currentIndex) : null
    readonly property string path: root._activeTabData ? root._activeTabData.path : ""
    //: La de la pestaña activa en disco: lo que se pregunta al índice (el de SU proyecto).
    readonly property string rutaDisco: { root.path; return root.currentIndex >= 0 && root.currentIndex < openTabsModel.count
                                                            ? root._rutaDePestana(root.currentIndex) : ""; }
    //: Los saltos de línea del archivo que se ve — para el pie, y para que
    //: guardar los devuelva tal y como estaban.
    readonly property string newline:
        root._activeTabData ? (root._activeTabData.newline || "LF") : "LF"
    //: Con qué codificación se lee y se guarda, y cómo se sangra (el pie las enseña y las cambia).
    readonly property string encoding:
        root._activeTabData ? (root._activeTabData.encoding || "UTF-8") : "UTF-8"
    readonly property string sangria:
        root._activeTabData ? (root._activeTabData.sangria || "Espacios: 4") : "Espacios: 4"
    readonly property string language: root._activeTabData ? root._activeTabData.language : ""
    readonly property bool dirty: root._activeTabData ? root._activeTabData.dirty : false
    //: Relativa a la carpeta abierta en modo CODE: la ruta absoluta entera no
    //: cabía, y `revealFolder` espera rutas del árbol, que son relativas.
    readonly property var _breadcrumbParts: {
        if (!root.path) return [];
        var p = root.path;
        if (root.standalone && root.standaloneRoot) {
            var base = root.standaloneRoot.replace(/\\/g, "/").replace(/\/+$/, "") + "/";
            if (p.indexOf(base) === 0) p = p.slice(base.length);
        }
        return p.split("/");
    }
    //: El alto de la banda de arriba: pestañas, cabecera del árbol y del
    //: esquema miden lo mismo y se leen como una sola franja.
    readonly property int _barHeight: 26
    readonly property int _titleHeight: 30
    //: Los paneles de los lados crecen con la ventana, con suelo y techo: en
    //: una pantalla grande el código gana el sitio, en una pequeña no se ahoga.
    readonly property int _sidebarAncho: root._pestanaIzquierda === "buscar"
        ? Math.round(Math.max(270, Math.min(400, root.width * 0.24)))
        : Math.round(Math.max(190, Math.min(260, root.width * 0.14)))
    //: La historia pide más sitio que el esquema: el mensaje de cada commit tiene que leerse.
    readonly property int _outlineAncho: root.panelDerecho === "historia" && !root._panelDepuracion
                                         ? Math.round(Math.max(260, Math.min(340, root.width * 0.2)))
                                         : Math.round(Math.max(180, Math.min(250, root.width * 0.12)))
    //: El esquema se aparta solo si no cabe (y no hay nada que enseñar sin
    //: carpeta); vuelve al ensanchar. El árbol, sólo en ventanas muy estrechas.
    readonly property bool _outlineVisible: (root.outlineOpen && !root._nothingOpen && root.width >= 1080)
                                            || (root._panelDepuracion && root.width >= 760)
    readonly property bool _sidebarVisible: root.sidebarOpen && root.width >= 620
    //: Pie compacto: fuera lo accesorio (zoom, saltos de línea, codificación).
    readonly property bool _pieCompacto: root.width < 1040
    readonly property string _windowCaption: {
        var folder = root.standalone
            ? root.standaloneRoot.replace(/[\\/]+$/, "").split(/[\\/]/).pop()
            : app.projects.current;
        var parts = folder ? [folder, "Chimera"] : ["Chimera"];
        if (root.path) parts.push(root.path.split("/").pop() + (root.dirty ? "  ●" : ""));
        return parts.join("  —  ");
    }
    //: El rótulo de la barra de título: proyecto en gris, archivo en claro y un punto si hay cambios,
    //: sin la palabra «Chimera» (ya está el sello al lado). `_windowCaption` queda para el título del sistema.
    readonly property string _rotuloBarra: {
        function esc(t) { return String(t).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); }
        var folder = root.standalone
            ? root.standaloneRoot.replace(/[\\/]+$/, "").split(/[\\/]/).pop()
            : app.projects.current;
        var archivo = root.path ? root.path.split("/").pop() : "";
        var gris = "<font color=\"" + theme.ink_faint + "\">";
        var texto = folder ? gris + esc(folder) + "</font>" : "";
        if (archivo) texto += (folder ? gris + "  /  </font>" : "") + esc(archivo)
                              + (root.dirty ? gris + "  ●</font>" : "");
        return texto !== "" ? texto : gris + "Chimera</font>";
    }

    // Dos pestañas con el mismo nombre (dos `__init__.py`): cada una enseña
    // su carpeta al lado, como VS Code.
    function _tabHint(index) {
        if (index < 0 || index >= openTabsModel.count) return "";
        // De otro proyecto (se cambió de proyecto con ella abierta): su nombre, para no confundirla.
        var otro = root._proyectoDePestana(index);
        if (otro) return otro;
        var parts = openTabsModel.get(index).path.split("/");
        var name = parts[parts.length - 1];
        for (var i = 0; i < openTabsModel.count; i++) {
            if (i !== index && openTabsModel.get(i).path.split("/").pop() === name)
                return parts.length > 1 ? parts[parts.length - 2] : "";
        }
        return "";
    }

    //: Los de la barra flotante del depurador: pequeños, para no tapar código.
    component BotonDepurar: IconButton {
        width: 22
        height: 22
        implicitHeight: 22
        iconSize: 11
        leftPadding: 5
        rightPadding: 5
        quiet: true
    }

    //: Los botones de las bandas de arriba: un punto más pequeños que los
    //: de un diálogo, para que quepan en 36 px con aire.
    component BarButton: IconButton {
        width: 26
        height: 26
        iconSize: 13
        leftPadding: 6
        rightPadding: 6
        quiet: true
    }

    //: El asa entre paneles: 5 px para agarrarla y una sola raya de 1 px a la
    //: vista (2 px al pasar). Las bandas grises de 5 px pesaban más que los paneles.
    component Asa: Item {
        id: asa
        property bool vertical: false
        implicitWidth: vertical ? 0 : 5
        implicitHeight: vertical ? 5 : 0
        readonly property bool _activa: asa.SplitHandle.pressed || asa.SplitHandle.hovered
        Rectangle {
            anchors.centerIn: parent
            width: asa.vertical ? parent.width : (asa._activa ? 2 : 1)
            height: asa.vertical ? (asa._activa ? 2 : 1) : parent.height
            color: asa.SplitHandle.pressed ? theme.accent
                 : asa.SplitHandle.hovered ? theme.border_strong : theme.border
            Behavior on color { ColorAnimation { duration: theme.fast } }
        }
    }

    // ── espacio de trabajo: paneles sueltos, BUSCAR, modo mini y enfoque ─────
    // Cada panel puede salir a una ventana propia (`PanelSuelto`, por encima de ésta) y volver.
    // Qué está suelto, dónde y si va encima se guarda en `code.espacio`.
    readonly property var _titulosModulo: ({archivos: "ARCHIVOS", buscar: "BUSCAR", esquema: "ESQUEMA",
                                            terminal: "TERMINAL", resultados: "RESULTADOS"})
    property var espacio: root._leerEspacio()
    function _leerEspacio() {
        var e = {};
        try { e = JSON.parse(app.uiPref("code.espacio") || "{}") || {}; } catch (error) { e = {}; }
        return {sueltos: e.sueltos || {}, geo: e.geo || {}, encima: e.encima || {}, abiertos: e.abiertos || {}};
    }
    function _cambiarEspacio(cambio) {
        var e = JSON.parse(JSON.stringify(root.espacio));
        cambio(e);
        root.espacio = e;
        app.setUiPref("code.espacio", JSON.stringify(e));
    }
    function suelto(m) { return !!root.espacio.sueltos[m]; }
    function soltarPanel(m) {
        root._cambiarEspacio(function(e) { e.sueltos[m] = true; e.abiertos[m] = true; });
        root.mostrarPanel(m);
    }
    function acoplarPanel(m) {
        root._cambiarEspacio(function(e) { delete e.sueltos[m]; });
        root.mostrarPanel(m);
        root.requestActivate();
    }
    function acoplarTodo() { root._cambiarEspacio(function(e) { e.sueltos = {}; }); }
    //: Que se vea, esté donde esté (en su sitio o suelto).
    function mostrarPanel(m) {
        if (m === "archivos" || m === "buscar") {
            if (root.suelto(m)) {
                if (root.espacio.abiertos[m] !== true) root._cambiarEspacio(function(e) { e.abiertos[m] = true; });
            } else {
                root.panelIzquierdo = m;
                root.sidebarOpen = true;
            }
        } else if (m === "esquema") root.outlineOpen = true;
        else if (m === "terminal") root.terminalOpen = true;
        else if (m === "resultados") root.referencesOpen = true;
        var v = root._ventanaDe(m);
        if (v && root.suelto(m)) Qt.callLater(function() {
            if (Qt.platform.pluginName !== "offscreen") v.raise();
            v.requestActivate();
        });
    }
    //: La × de un panel suelto: se oculta y sigue suelto para la próxima vez.
    function ocultarSuelto(m) {
        if (m === "archivos" || m === "buscar") root._cambiarEspacio(function(e) { e.abiertos[m] = false; });
        else if (m === "esquema") root.outlineOpen = false;
        else if (m === "terminal") root.terminalOpen = false;
        else if (m === "resultados") root.referencesOpen = false;
        root.requestActivate();
    }
    function alternarEncimaSuelto(m) { root._cambiarEspacio(function(e) { e.encima[m] = !e.encima[m]; }); }
    function _ventanaDe(m) {
        return ({archivos: ventanaArchivos, buscar: ventanaBuscar, esquema: ventanaEsquema,
                 terminal: ventanaTerminal, resultados: ventanaResultados})[m] || null;
    }
    function _sueltoVisible(m) {
        if (!root.visible || !root.suelto(m)) return false;
        if (m === "archivos") return root.espacio.abiertos.archivos !== false;
        if (m === "buscar") return root.espacio.abiertos.buscar === true;
        if (m === "esquema") return root.outlineOpen || root._panelDepuracion;
        if (m === "terminal") return root.terminalOpen;
        return root.referencesOpen;
    }
    function guardarGeometria(m, v) {
        root._cambiarEspacio(function(e) { e.geo[m] = {x: v.x, y: v.y, w: v.width, h: v.height}; });
    }
    //: La primera vez que sale: donde se dejó o, si no, junto al borde que le toca de esta ventana.
    function _colocarSuelto(m, v) {
        var g = root.espacio.geo[m];
        var area = pantallas.areaUtil(g ? g.x + 20 : root.x + root.width / 2, g ? g.y + 10 : root.y + root.height / 2);
        if (g && g.x >= area.x - 40 && g.y >= area.y - 10 && g.x < area.x + area.width - 60
                && g.y < area.y + area.height - 40) {
            v.width = Math.max(v.minimumWidth, g.w);
            v.height = Math.max(v.minimumHeight, g.h);
            v.x = g.x;
            v.y = g.y;
            return;
        }
        var lado = m === "archivos" || m === "buscar", abajo = m === "terminal" || m === "resultados";
        var w = lado ? 320 : abajo ? Math.min(760, Math.round(Math.max(480, root.width * 0.6))) : 280;
        var h = abajo ? 300 : Math.min(Math.round(Math.max(360, root.height * 0.75)), 680);
        v.width = w;
        v.height = h;
        v.x = Math.max(area.x, Math.min(area.x + area.width - w, lado ? root.x + 24 : root.x + root.width - w - 24));
        v.y = Math.max(area.y, Math.min(area.y + area.height - h, abajo ? root.y + root.height - h - 40 : root.y + 64));
    }

    //: Qué enseña la columna de la izquierda: «archivos» o «buscar» (de los que no están sueltos).
    property string panelIzquierdo: app.uiPref("code.panelIzquierdo") === "buscar" ? "buscar" : "archivos"
    onPanelIzquierdoChanged: app.setUiPref("code.panelIzquierdo", root.panelIzquierdo)
    readonly property string _pestanaIzquierda: !root.suelto(root.panelIzquierdo) ? root.panelIzquierdo
                                              : root.panelIzquierdo === "archivos" ? "buscar" : "archivos"
    readonly property bool _izquierdaVisible: root._sidebarVisible && (!root.suelto("archivos") || !root.suelto("buscar"))
    readonly property bool _derechaVisible: root._outlineVisible && !root.suelto("esquema")
    readonly property bool _terminalDentro: root.terminalOpen && !root.suelto("terminal")
    readonly property bool _resultadosDentro: root.referencesOpen && !root.suelto("resultados")
    readonly property bool _esquemaALaVista: root.suelto("esquema") ? root._sueltoVisible("esquema") : root._outlineVisible
    readonly property bool _buscarALaVista: root._sueltoVisible("buscar")
                                           || (root._izquierdaVisible && root._pestanaIzquierda === "buscar")
    //: Con la ventana estrecha, los interruptores de paneles de la barra de título se apartan (siguen en Ver).
    readonly property bool _barraEstrecha: root.width < 820
    readonly property string _nombreCarpeta: root.standalone
        ? root.standaloneRoot.replace(/[\\/]+$/, "").split(/[\\/]/).pop() : (app.projects.current || "")
    //: Dónde busca BUSCAR: la carpeta abierta o, con un archivo suelto, la suya.
    readonly property string _raizBusqueda: root._openFolderPath()
        || (root.rutaDisco ? root.rutaDisco.replace(/\\/g, "/").replace(/\/[^\/]*$/, "") : "")

    //: Ctrl+B y el botón del árbol: el árbol de archivos, esté en la columna o suelto.
    function alternarArchivos() {
        if (root.suelto("archivos")) {
            var abierto = root.espacio.abiertos.archivos !== false;
            root._cambiarEspacio(function(e) { e.abiertos.archivos = !abierto; });
        } else if (root.sidebarOpen && root._pestanaIzquierda !== "archivos") {
            root.panelIzquierdo = "archivos";
        } else {
            root.sidebarOpen = !root.sidebarOpen;
            if (root.sidebarOpen) root.panelIzquierdo = "archivos";
        }
    }
    //: BUSCAR (Ctrl+T). Si la columna no cabe (ventana estrecha o modo mini), sale suelto.
    function buscarSimbolos(texto, modo) {
        if (!root.suelto("buscar") && (root.modoMini || root.width < 620)) root.soltarPanel("buscar");
        else root.mostrarPanel("buscar");
        Qt.callLater(function() { buscarPanel.enfocar(texto || "", modo || ""); });
    }
    //: Todo lo relacionado con un nombre (Alt+F12, el menú del editor).
    function verRelacionado(nombre, ruta, linea) {
        if (!nombre) return;
        root.buscarSimbolos("", "");
        Qt.callLater(function() { buscarPanel.verRelacionado(nombre, ruta || root.rutaDisco, linea || 0); });
    }
    function relacionadoDelCursor() {
        var p = root._activePane();
        var palabra = p ? p._wordNear() : "";
        if (palabra) root.verRelacionado(palabra, root.rutaDisco, p.currentLine);
        else root.buscarSimbolos("", "");
    }
    //: Lo elegido en el editor, si es corto y de una línea (para empezar a buscar con ello).
    function _seleccionCorta() {
        var p = root._activePane();
        if (!p) return "";
        var s = p.cursorYSeleccion();
        if (s.hasta <= s.desde || s.hasta - s.desde > 80) return "";
        var t = p.textoEntre(s.desde, s.hasta);
        return t.indexOf("\n") >= 0 ? "" : t;
    }
    //: Un resultado de BUSCAR en el editor. Sin `enfocar` el teclado se queda en el panel.
    function verEnEditor(ruta, linea, enfocar) {
        var tab = root._pathForTab(ruta);
        if (enfocar) {
            root.openFile(tab, linea);
            return;
        }
        var existente = root._tabIndexFor(tab);
        if (existente >= 0) {
            root.currentIndex = existente;
        } else {
            openTabsModel.append({path: tab, fileRoot: root._currentFileRoot(), untitled: false,
                                  language: root._lenguajeDe(tab), dirty: false, newline: "LF",
                                  encoding: "UTF-8", sangria: "Espacios: 4",
                                  grupo: root.grupoFoco, diferida: false});
            root.currentIndex = openTabsModel.count - 1;
            root._rememberSession();
        }
        Qt.callLater(function() {
            var pane = root._activePane();
            if (pane && linea) pane.verLinea(linea);
        });
    }

    // ── modo mini, enfoque y siempre encima ──────────────────────────────────
    //: Mini: una ventana ágil (media pantalla) con las pestañas y el código; lo suelto sigue a su lado.
    property bool modoMini: false
    property var _antesDeMini: null
    //: Enfoque: sólo el código; lo de dentro se aparta y vuelve al salir.
    property bool modoEnfoque: false
    property var _antesDeEnfoque: null
    property bool siempreEncima: app.uiPref("code.encima") === "true"
    onSiempreEncimaChanged: app.setUiPref("code.encima", root.siempreEncima ? "true" : "false")
    flags: Qt.Window | Qt.FramelessWindowHint | Qt.WindowMinimizeButtonHint | Qt.WindowMaximizeButtonHint
           | (root.siempreEncima ? Qt.WindowStaysOnTopHint : 0)

    function _paneles() {
        return {sidebarOpen: root.sidebarOpen, outlineOpen: root.outlineOpen, terminalOpen: root.terminalOpen,
                referencesOpen: root.referencesOpen, minimapOpen: root.minimapOpen};
    }
    //: Aparta lo que está DENTRO de la ventana; lo suelto se queda como está.
    function _apartarPaneles(minimapa) {
        root.sidebarOpen = false;
        if (!root.suelto("esquema")) root.outlineOpen = false;
        if (!root.suelto("terminal")) root.terminalOpen = false;
        if (!root.suelto("resultados")) root.referencesOpen = false;
        if (minimapa) root.minimapOpen = false;
    }
    function _reponerPaneles(p) {
        if (!p) return;
        root.sidebarOpen = p.sidebarOpen;
        root.outlineOpen = p.outlineOpen;
        root.terminalOpen = p.terminalOpen;
        root.referencesOpen = p.referencesOpen;
        root.minimapOpen = p.minimapOpen;
    }
    function alternarEnfoque() {
        if (root.modoMini) return;
        if (!root.modoEnfoque) {
            root._antesDeEnfoque = root._paneles();
            root._apartarPaneles(false);
            root.modoEnfoque = true;
        } else {
            root.modoEnfoque = false;
            root._reponerPaneles(root._antesDeEnfoque);
            root._antesDeEnfoque = null;
        }
    }
    function alternarMini() {
        if (!root.modoMini) {
            if (root.modoEnfoque) root.alternarEnfoque();
            root._antesDeMini = {paneles: root._paneles(), maximizada: root._isMaximized, normal: root._normalGeometry,
                                 x: root.x, y: root.y, w: root.width, h: root.height};
            root._apartarPaneles(true);
            root.modoMini = true;
            var g = {};
            try { g = JSON.parse(app.uiPref("code.mini") || "{}") || {}; } catch (error) { g = {}; }
            var area = pantallas.areaUtil(g.w ? g.x + 20 : root.x + root.width / 2,
                                          g.w ? g.y + 10 : root.y + root.height / 2);
            // Ágil pero cómoda: ~la mitad de la pantalla (lo guardado, nunca por debajo de 720×480).
            var w = Math.min(area.width, Math.max(720, g.w || Math.min(1120, Math.max(760, Math.round(area.width * 0.48)))));
            var h = Math.min(area.height, Math.max(480, g.h || Math.min(820, Math.max(500, Math.round(area.height * 0.66)))));
            var dentro = g.w && g.x >= area.x - 40 && g.y >= area.y - 10
                         && g.x < area.x + area.width - 60 && g.y < area.y + area.height - 40;
            root._maximized = false;
            if (root.visibility === Window.Maximized) root.showNormal();
            root._ponerGeometria(dentro ? g.x : area.x + area.width - w - 24,
                                 dentro ? g.y : area.y + area.height - h - 24, w, h);
        } else {
            app.setUiPref("code.mini", JSON.stringify({x: root.x, y: root.y, w: root.width, h: root.height}));
            var a = root._antesDeMini;
            root.modoMini = false;
            if (a) {
                root._reponerPaneles(a.paneles);
                root._ponerGeometria(a.x, a.y, a.w, a.h);
                if (a.maximizada) {
                    root._maximize();
                    root._normalGeometry = a.normal;
                }
            }
            root._antesDeMini = null;
        }
        Qt.callLater(function() { var p = root._activePane(); if (p) p.focusEditor(); });
    }
    // En mini lo de dentro no cabe: lo que se abre sale suelto.
    onSidebarOpenChanged: if (root.modoMini && root.sidebarOpen) { root.sidebarOpen = false; root.soltarPanel(root.panelIzquierdo); }
    onOutlineOpenChanged: if (root.modoMini && root.outlineOpen && !root.suelto("esquema")) root.soltarPanel("esquema")
    onReferencesOpenChanged: if (root.modoMini && root.referencesOpen && !root.suelto("resultados")) root.soltarPanel("resultados")

    property bool sidebarOpen: true
    //: Oculto de entrada: el sitio es para el código (se abre con su botón).
    property bool outlineOpen: false
    property bool terminalOpen: false
    property bool minimapOpen: true
    // El panel de abajo para «ir a definición» (cuando hay más de una) y
    // «buscar referencias»: una fila más del mismo `SplitView` vertical de
    // la terminal, independiente de ella —se puede tener las dos abiertas
    // a la vez, cada una con su alto—.
    property bool referencesOpen: false
    property string referencesTitle: ""
    //: [{path, line, text, isDefinition}] o [{path, line, text, badge, badgeColor}]
    property var referencesData: []
    property bool referencesSearchable: false
    property string referencesFooter: ""
    //: "" · "problems" · "search" — qué hay puesto ahora mismo, para saber
    //: qué refrescar cuando termina un reindexado en segundo plano.
    property string referencesMode: ""

    // Punto único por el que pasa TODO lo que enseña el panel de abajo —
    // referencias, definiciones, problemas, búsqueda—: sin esto, cada
    // camino tenía que acordarse a mano de resetear `referencesSearchable`
    // y `referencesMode`, y quedarse en modo búsqueda después de pedir
    // «buscar referencias» era fácil de dejar pasar.
    function showResults(title, results, opts) {
        opts = opts || {};
        root.referencesTitle = title;
        root.referencesData = results;
        root.referencesSearchable = !!opts.searchable;
        root.referencesFooter = opts.footer || "";
        root.referencesMode = opts.mode || "";
        root.referencesOpen = true;
    }

    function openSearch() {
        root.showResults("", [], {searchable: true, mode: "search"});
        Qt.callLater(function() { referencesPanel.focusSearch(); });
    }

    function runSearch(query) {
        // Carpeta suelta: sin índice, se busca en el disco.
        var p = referencesPanel;
        var result = root.standalone
            ? app.searchFolder(root._openFolderPath(), query, p.caseSensitive, p.wholeWord, p.regex)
            : app.searchText(query, p.caseSensitive, p.wholeWord, p.regex);
        root.referencesData = result.hits;
        if (result.error) {
            // Una expresión regular a medio escribir: se dice qué le pasa, no «sin resultados».
            root.referencesTitle = "";
            root.referencesFooter = "Expresión regular no válida: " + result.error;
        } else if (query.trim().length < 2) {
            root.referencesTitle = "";
            root.referencesFooter = "";
        } else if (result.total === 0) {
            root.referencesTitle = "";
            root.referencesFooter = "Sin resultados para «" + query + "».";
        } else {
            root.referencesTitle = result.total + " resultado"
                + (result.total === 1 ? "" : "s") + " de «" + query + "»";
            root.referencesFooter = result.total > result.hits.length
                ? "Mostrando los primeros " + result.hits.length + "." : "";
        }
    }

    // ── reemplazar en todo el proyecto (Ctrl+Mayús+H) ────────────────────
    // Lee y escribe los archivos del disco (`ui/reemplazar.py`), también en
    // una carpeta suelta. Las pestañas con cambios sin guardar no se tocan;
    // las limpias que cambian se recargan.
    function openReplace() {
        var p = root._activePane();
        var sel = p ? p.selectedText() : "";
        root.showResults("", [], {searchable: true, mode: "replace"});
        referencesPanel.canUndo = app.replaceCanUndo();
        Qt.callLater(function() {
            if (sel && sel.indexOf("\u2029") < 0) referencesPanel.searchQuery = sel;
            referencesPanel.focusSearch();
        });
    }

    function runReplacePreview(query, replacement) {
        referencesPanel.excluded = ({});
        var r = app.replacePreview(root._openFolderPath(), query, replacement,
                                   referencesPanel.caseSensitive, referencesPanel.wholeWord, referencesPanel.regex);
        root.referencesData = r.hits;
        if (r.error) {
            root.referencesTitle = "";
            root.referencesFooter = "Expresión regular no válida: " + r.error;
        } else if (query.length === 0) {
            root.referencesTitle = "";
            root.referencesFooter = "";
        } else if (r.total === 0) {
            root.referencesTitle = "";
            root.referencesFooter = "Sin coincidencias de «" + query + "».";
        } else {
            root.referencesTitle = r.total + (r.total === 1 ? " coincidencia" : " coincidencias")
                + " en " + r.files + (r.files === 1 ? " archivo" : " archivos");
            root.referencesFooter = r.truncated
                ? "Se ven las primeras " + r.hits.length + "; «Reemplazar» cambia todas menos las desmarcadas." : "";
        }
    }

    //: Los paneles abiertos de archivos reales, separados en limpios y con cambios.
    function _panelesAbiertos() {
        var limpios = [], sucios = [];
        for (var i = 0; i < openTabsModel.count; i++) {
            var pane = root._pane(i);
            if (!pane || pane.untitled) continue;
            (pane.dirty ? sucios : limpios).push(pane);
        }
        return {limpios: limpios, sucios: sucios};
    }
    function _recargarCambiados(rutas) {
        var cambiadas = {};
        for (var i = 0; i < rutas.length; i++) cambiadas[rutas[i].toLowerCase()] = true;
        var abiertos = root._panelesAbiertos().limpios;
        for (var j = 0; j < abiertos.length; j++) {
            if (cambiadas[abiertos[j].diskPath.replace(/\\/g, "/").toLowerCase()]) abiertos[j].reload();
        }
    }

    function applyReplace(query, replacement) {
        var abiertos = root._panelesAbiertos();
        var r = app.replaceApply(root._openFolderPath(), query, replacement,
                                 referencesPanel.caseSensitive, referencesPanel.wholeWord, referencesPanel.regex,
                                 Object.keys(referencesPanel.excluded),
                                 abiertos.sucios.map(function(p) { return p.diskPath; }));
        if (r.error) { root.flash("No se reemplazó nada: " + r.error); return; }
        root._recargarCambiados(r.changed);
        referencesPanel.canUndo = r.files > 0;
        root.flash(r.count + (r.count === 1 ? " reemplazo en " : " reemplazos en ") + r.files
                   + (r.files === 1 ? " archivo" : " archivos")
                   + (r.skipped.length ? "  ·  " + r.skipped.length + " sin tocar (cambios sin guardar)" : ""));
        root.runReplacePreview(query, replacement);
        root.refreshGit(true);
    }

    function undoReplace() {
        var r = app.replaceUndo();
        root._recargarCambiados(r.restored);
        referencesPanel.canUndo = false;
        root.flash("Reemplazo deshecho en " + r.restored.length + (r.restored.length === 1 ? " archivo" : " archivos")
                   + (r.skipped.length ? "  ·  " + r.skipped.length + " cambiados después, sin tocar" : ""));
        if (referencesPanel.searchQuery) root.runReplacePreview(referencesPanel.searchQuery, referencesPanel.replaceText);
        root.refreshGit(true);
    }

    // ── ejecutar y depurar Python (ver `ui/depuracion.py`) ──────────────
    // F5 ejecuta el archivo en una pestaña de la terminal (input() funciona
    // ahí); si hay un error o un punto de parada, se para en esa línea con sus
    // variables. Ctrl+F5 sin pausas; F10 empieza parado en la primera línea.
    Depuracion {
        id: depuracion
        onPausado: root._alPausar()
        onTerminado: root._alTerminar()
        onPreparado: function(datos) {
            root._terminal().runProgram("py:" + root._clave(root._ejecutando), datos.argv, datos.cwd,
                                    root._ejecutando.replace(/\\/g, "/").split("/").pop());
            root.terminalOpen = true;
        }
        onFallo: function(mensaje) { errorNote.text = mensaje; }
    }
    //: Tras instalar librerías, lo que había que ejecutar: {ruta, modo}.
    property var _instalando: null
    //: Para mirarlo desde fuera (las pruebas de `pruebas/_ventanas.py`).
    property alias depurador: depuracion
    //: BUSCAR, para las pruebas (su id vive dentro de la columna).
    property alias buscador: buscarPanel
    //: La paleta (Ctrl+P), creada al abrirla por primera vez (ver `Perezoso`).
    readonly property var paleta: paletaCode.objeto
    property alias arbol: sidebar
    //: {clave de ruta: {ruta, lineas}}: los puntos de parada de cada archivo.
    property var puntos: ({})
    //: La ruta en disco de lo último que se ejecutó (para reiniciar).
    property string _ejecutando: ""
    property var _varsAntes: ({})
    //: {nombre: true} de las variables que cambiaron desde la pausa anterior.
    property var _varsCambiadas: ({})
    readonly property bool depurando: depuracion.estado === "corriendo" || depuracion.estado === "pausa"
                                      || depuracion.estado === "preparando"
    readonly property bool _panelDepuracion: depuracion.estado !== ""
    readonly property bool _esPython: /\.pyw?$/i.test(root.path)
    //: El error con el que terminó (vacío si no hubo): leerlo siempre por aquí,
    //: que durante un cambio de estado `resultado.error` puede no existir aún.
    readonly property var _errorFinal: (depuracion.resultado && depuracion.resultado.error) || ({})
    readonly property bool _terminoConError: depuracion.estado === "terminado" && !!root._errorFinal.tipo

    function _clave(ruta) { return (ruta || "").replace(/\\/g, "/").toLowerCase(); }
    //: El proyecto de la pestaña `index` si no es el activo; "" si lo es (o es una carpeta suelta).
    function _proyectoDePestana(index) {
        var raiz = (openTabsModel.get(index).fileRoot || "").replace(/[\\/]+$/, "");
        if (!raiz || root._clave(raiz) === root._clave(root._currentFileRoot().replace(/[\\/]+$/, ""))) return "";
        var lista = app.projects.details;
        for (var i = 0; i < lista.length; i++)
            if (root._clave(lista[i].root.replace(/[\\/]+$/, "")) === root._clave(raiz)) return lista[i].name;
        return raiz.split(/[\\/]/).pop();
    }
    //: Cierra las pestañas de otros proyectos (pregunta una vez si hay cambios sin guardar).
    function closeOtherProjectTabs() {
        var lista = [];
        for (var i = 0; i < openTabsModel.count; i++)
            if (root._proyectoDePestana(i)) lista.push(i);
        if (lista.length > 0) root.closeTabs(lista);
    }
    readonly property bool _hayDeOtrosProyectos: {
        openTabsModel.count; app.projects.current;
        for (var i = 0; i < openTabsModel.count; i++) if (root._proyectoDePestana(i)) return true;
        return false;
    }
    function puntosDe(ruta) {
        var e = root.puntos[root._clave(ruta)];
        return e ? e.lineas : [];
    }
    function ponerPuntosDe(ruta, lineas) {
        var nuevo = {};
        for (var k in root.puntos) nuevo[k] = root.puntos[k];
        if (lineas.length) nuevo[root._clave(ruta)] = {ruta: ruta, lineas: lineas.slice().sort(function(a, b) { return a - b; })};
        else delete nuevo[root._clave(ruta)];
        root.puntos = nuevo;
        depuracion.ponerPuntos(root._puntosParaDepurar());
    }
    function _puntosParaDepurar() {
        var salida = {};
        for (var k in root.puntos) salida[root.puntos[k].ruta] = root.puntos[k].lineas;
        return salida;
    }
    function quitarTodosLosPuntos() {
        root.puntos = {};
        depuracion.ponerPuntos({});
    }
    readonly property var _listaPuntos: {
        var salida = [];
        for (var k in root.puntos) {
            var e = root.puntos[k];
            for (var i = 0; i < e.lineas.length; i++)
                salida.push({ruta: e.ruta, linea: e.lineas[i], nombre: e.ruta.replace(/\\/g, "/").split("/").pop()});
        }
        return salida;
    }
    //: La línea marcada en un archivo: donde está parado, o donde falló.
    function _lineaEjecucionPara(ruta) {
        var estado = depuracion.estado;
        if (estado !== "pausa" && !root._terminoConError) return 0;
        return root._clave(depuracion.archivoPausa) === root._clave(ruta) ? depuracion.linea : 0;
    }

    function ejecutarPython(modo) {
        var pane = root._activePane();
        if (!pane || !/\.pyw?$/i.test(pane.path)) {
            root.flash("Abre un archivo de Python (.py) para ejecutarlo");
            return;
        }
        if (pane.untitled) { root.saveAs(); return; }
        root.ejecutarRuta(pane.diskPath, modo);
    }
    function ejecutarRuta(ruta, modo) {
        // Lo que se ejecuta es el disco: primero se guarda lo que haya abierto sin guardar.
        for (var i = 0; i < openTabsModel.count; i++) {
            var pane = root._pane(i);
            if (pane && !pane.untitled && pane.dirty && root._clave(pane.diskPath) === root._clave(ruta)) {
                var escrito = pane.escribir("", false);
                if (escrito.ok) { pane.dirty = false; pane.diskStamp = escrito.stamp || ""; }
            }
        }
        errorNote.text = "";
        root._ejecutando = ruta;
        root._varsAntes = {};
        root._varsCambiadas = {};
        depuracion.ponerPuntos(root._puntosParaDepurar());
        // La raíz de la carpeta abierta, si el archivo está dentro: sus imports valen desde ahí.
        // Si no (una pestaña de otro proyecto), la de SU proyecto registrado.
        var base = root._openFolderPath();
        var dentro = base && root._clave(ruta).indexOf(root._clave(base) + "/") === 0;
        depuracion.ejecutar(ruta, modo, dentro ? base : app.raizProyectoDe(ruta));
    }
    //: `pip install` de lo que falta, con el mismo Python, y luego se ejecuta solo.
    function instalarLibrerias() {
        var orden = depuracion.ordenInstalar();
        if (!orden.argv) return;
        root._instalando = {ruta: root._ejecutando, modo: depuracion.modo || "depurar"};
        depuracion.olvidar();
        root._terminal().runProgram("pip:" + root._clave(root._ejecutando), orden.argv, orden.cwd, orden.texto);
        root.terminalOpen = true;
    }
    function _alTerminarPrograma(clave, codigo) {
        if (clave.indexOf("tarea:") === 0) { root._alTerminarTarea(clave, codigo); return; }
        if (clave.indexOf("pip:") === 0) {
            var pendiente = root._instalando;
            root._instalando = null;
            if (codigo === 0 && pendiente) {
                root.flash("Librerías instaladas: ejecutando…");
                root.ejecutarRuta(pendiente.ruta, pendiente.modo);
            } else if (pendiente) {
                errorNote.text = "No se pudieron instalar las librerías. En la terminal está el motivo.";
            }
            return;
        }
        depuracion.procesoTerminado(codigo);
    }
    function continuarOEjecutar() {
        if (depuracion.estado === "pausa") depuracion.orden("seguir");
        else if (root.depurando) return;
        // En un .sql, F5 lo ejecuta en Chimera DB (como en su editor).
        else if (root._esSql) root.ejecutarSqlEnDb("todo");
        // En un .R, en Chimera R: con su consola, sus gráficas y sus tablas.
        else if (root._esR) root.ejecutarEnR();
        // Fuera de un archivo de Python, F5 ejecuta el proyecto (TradingTuff, un .sln, npm…).
        else if (!root._esPython) root.ejecutarProyecto();
        else root.ejecutarPython("depurar");
    }

    // ── un .R, en Chimera R ────────────────────────────────────────────────
    // CODE no lleva R: guarda el archivo y se lo pasa a Chimera R, que lo abre y lo ejecuta
    // con source() en su consola (se abre si no lo estaba).
    readonly property bool _esR: /\.r$/i.test(root.path)
    function ejecutarEnR() {
        var pane = root._activePane();
        if (!pane || pane.untitled || !/\.r$/i.test(pane.path)) {
            root.flash("Guárdalo como .R para ejecutarlo en Chimera R");
            return;
        }
        if (pane.dirty) {
            var escrito = pane.escribir("", false);
            if (!escrito.ok) { root.flash("No se pudo guardar antes de ejecutar"); return; }
            pane.dirty = false;
            pane.diskStamp = escrito.stamp || "";
        }
        var ok = ipc.send("r", { cmd: "ejecutarScript", path: pane.diskPath });
        root.flash(ok ? "En Chimera R · " + pane.diskPath.replace(/\\/g, "/").split("/").pop() : "No se pudo abrir Chimera R");
    }

    // ── un .sql, en Chimera DB (ver `ui/sql_en_db.py`) ─────────────────────
    // CODE no abre bases: manda el texto a DB, que lo ejecuta contra la base elegida para
    // ESE archivo (se pregunta la primera vez) con todo lo suyo. Ctrl+Intro, la sentencia
    // del cursor; Ctrl+Mayús+Intro o F5, lo elegido o el archivo entero.
    SqlEnDb { id: sqlEnDb }
    readonly property bool _esSql: /\.sql$/i.test(root.path)
    readonly property var _destinoSql: {
        sqlEnDb.revision; root.currentIndex; root.path;
        var pane = root._activePane();
        return root._esSql && pane && !pane.untitled ? sqlEnDb.elegido(pane.diskPath) : ({});
    }
    function ejecutarSqlEnDb(modo) {
        var pane = root._activePane();
        if (!pane || pane.untitled || !/\.sql$/i.test(pane.path)) {
            root.flash("Guárdalo como .sql para ejecutarlo en Chimera DB");
            return;
        }
        var destino = sqlEnDb.elegido(pane.diskPath);
        if (!destino.tipo) { root.elegirBaseSql(modo); return; }
        var s = pane.cursorYSeleccion();
        var ok = sqlEnDb.ejecutar(pane.diskPath, destino, pane.text, s.cursor, s.desde, s.hasta, modo);
        root.flash(!ok ? "No se pudo abrir Chimera DB"
                   : (modo === "actual" ? "La sentencia del cursor, en Chimera DB · " : "En Chimera DB · ") + destino.nombre);
    }
    //: Contra qué base va este .sql; con `luego` («actual»/«todo»), se ejecuta al elegirla.
    function elegirBaseSql(luego) {
        var pane = root._activePane();
        if (!pane || pane.untitled) return;
        destinoSqlPopup.cargar().abrir(pane.diskPath,
                              sqlEnDb.destinos(pane.diskPath, root._nothingOpen ? "" : root._openFolderPath()),
                              root._destinoSql.clave || "", luego || "");
    }

    // ── compilar y ejecutar el proyecto (ver `ui/tareas.py`) ──────────────
    // Dos comandos por proyecto, en las preferencias de Chimera: Ctrl+Mayús+B compila,
    // Ctrl+Mayús+R (y F5 fuera de Python) ejecuta. La salida va a la terminal; si falla, sus
    // errores al panel de abajo con clic para ir a la línea. Sin configurar, se pregunta.
    property int _revTareas: 0
    readonly property var _tareas: {
        root._revTareas; root.standaloneRoot; app.projects.current;     // de otro proyecto, otros comandos
        return root._nothingOpen ? ({}) : app.tareasProyecto(root._openFolderPath(), false);
    }
    readonly property bool _hayCompilar: !!root._tareas.compilar
    readonly property bool _hayEjecutar: !!root._tareas.ejecutar
    //: clave → cuándo empezó, para decir cuánto tardó.
    property var _tareaInicio: ({})
    function compilarProyecto() { root._lanzarTarea("compilar"); }
    function ejecutarProyecto() { root._lanzarTarea("ejecutar"); }
    function configurarTareas(pedido) {
        if (root._nothingOpen) { root.flash("Abre un proyecto o una carpeta primero"); return; }
        var tareas = tareasPopup.cargar();
        tareas.atajos = {compilar: root.textoAtajo("proyecto.compilar"),
                         ejecutar: root.textoAtajo("proyecto.ejecutar")};
        tareas.abrir(root._openFolderPath(), pedido || "");
    }
    function _lanzarTarea(accion) {
        if (root._nothingOpen) { root.flash("Abre un proyecto o una carpeta primero"); return; }
        var tarea = app.prepararTarea(root._openFolderPath(), accion);
        if (tarea.error) { root.configurarTareas(accion); return; }
        // Se compila lo del disco: antes, lo abierto con cambios se guarda (como Visual Studio).
        for (var i = 0; i < openTabsModel.count; i++) {
            var pane = root._pane(i);
            if (pane && !pane.untitled && pane.dirty) {
                var escrito = pane.escribir("", false);
                if (escrito.ok) { pane.dirty = false; pane.diskStamp = escrito.stamp || ""; }
            }
        }
        var clave = "tarea:" + accion;
        var inicio = Object.assign({}, root._tareaInicio);
        inicio[clave] = Date.now();
        root._tareaInicio = inicio;
        root._terminal().runProgram(clave, tarea.argv, tarea.cwd, accion === "compilar" ? "Compilar" : "Ejecutar");
        root.terminalOpen = true;
    }
    function _alTerminarTarea(clave, codigo) {
        var accion = clave.substring("tarea:".length);
        var segundos = ((Date.now() - (root._tareaInicio[clave] || Date.now())) / 1000).toFixed(1);
        var errores = app.erroresDeCompilacion(root._terminal().textoDe(clave, 6000), root._openFolderPath());
        var nErrores = errores.filter(function(e) { return e.tipo === "error"; }).length;
        var nAvisos = errores.length - nErrores;
        if (codigo === 0) {
            root.flash("✓ " + (accion === "compilar" ? "Compilado" : "Terminó sin errores") + " · " + segundos + " s"
                       + (nAvisos ? "  ·  " + nAvisos + (nAvisos === 1 ? " aviso" : " avisos") : ""));
            // Los errores de la compilación anterior ya no son verdad: fuera (o sólo los avisos de ahora).
            if (root.referencesMode === "compilacion") {
                if (nAvisos > 0) root._mostrarCompilacion(errores, 0, nAvisos, segundos);
                else root.referencesOpen = false;
            }
            return;
        }
        if (errores.length === 0) {
            root.flash((accion === "compilar" ? "La compilación falló" : "Terminó") + " con código " + codigo
                       + " · el detalle está en la terminal");
            return;
        }
        root._mostrarCompilacion(errores, nErrores, nAvisos, segundos);
        if (errores[0].path) root.openFile(root._pathForTab(errores[0].path), errores[0].line);
    }
    function _mostrarCompilacion(errores, nErrores, nAvisos, segundos) {
        var partes = [];
        if (nErrores) partes.push(nErrores + (nErrores === 1 ? " error" : " errores"));
        if (nAvisos) partes.push(nAvisos + (nAvisos === 1 ? " aviso" : " avisos"));
        root.showResults(partes.join(" · ") + " al compilar · " + segundos + " s",
                         errores.map(function(e) {
                             return {path: e.path, rel: e.rel || "", line: e.line,
                                     text: (e.codigo ? e.codigo + ": " : "") + e.mensaje,
                                     badge: e.tipo === "error" ? "✕" : "▲",
                                     badgeColor: e.tipo === "error" ? theme.danger : theme.warning};
                         }),
                         {mode: "compilacion", footer: "Clic en uno: se abre en su línea. La salida entera, en la terminal «Compilar»."});
    }
    function pasoOSobre() {
        if (depuracion.estado === "pausa") depuracion.orden(depuracion.motivo === "error" ? "seguir" : "sobre");
        else if (!root.depurando) root.ejecutarPython("paso");
    }
    function ordenDepuracion(orden) {
        if (depuracion.estado === "pausa" && depuracion.motivo !== "error") depuracion.orden(orden);
    }
    function detenerPython() {
        if (depuracion.estado === "preparando" || depuracion.estado === "faltan") { depuracion.olvidar(); return; }
        if (!root.depurando) return;
        if (terminalCarga.item) terminalCarga.item.stopProgram("py:" + root._clave(root._ejecutando));
        depuracion.procesoTerminado(-1);
    }
    function reiniciarPython() {
        if (!root._ejecutando) return;
        var ruta = root._ejecutando, modo = depuracion.modo || "depurar";
        root.detenerPython();
        root.ejecutarRuta(ruta, modo);
    }

    // Fuera de Python, Ctrl+F5 y Ctrl+Mayús+F5 vuelven a lanzar lo que corre en la terminal de delante (el
    // servidor de un proyecto de Next o Nest): se corta y arranca de nuevo, sin teclear nada. Si no corre
    // nada, se ejecuta el proyecto.
    function reiniciarProyecto() {
        var dock = terminalCarga.item;
        if (dock && dock.reiniciar()) { root.terminalOpen = true; return; }
        root.ejecutarProyecto();
    }
    function detenerProyecto() {
        var dock = terminalCarga.item;
        if (!dock || !dock.detener()) root.flash("No hay nada corriendo en la terminal");
    }
    //: Intro en una pestaña de programa que terminó, o «Reiniciar»: se lanza otra vez como la primera
    //: (una tarea del proyecto prepara su comando de nuevo; lo demás es un .py).
    function _volverAEjecutar(clave) {
        if (clave.indexOf("tarea:") === 0) root._lanzarTarea(clave.substring("tarea:".length));
        else root.reiniciarPython();
    }
    readonly property bool _terminalReiniciable: terminalCarga.item ? terminalCarga.item.puedeReiniciar : false
    readonly property bool _terminalCorriendo: terminalCarga.item ? terminalCarga.item.puedeDetener : false
    function _alPausar() {
        var antes = root._varsAntes, habia = Object.keys(antes).length > 0, ahora = {}, cambiadas = {};
        var vars = depuracion.variables;
        for (var i = 0; i < vars.length; i++) {
            ahora[vars[i].nombre] = vars[i].valor;
            if (habia && antes[vars[i].nombre] !== vars[i].valor) cambiadas[vars[i].nombre] = true;
        }
        root._varsAntes = ahora;
        root._varsCambiadas = cambiadas;
        root._irALinea(depuracion.archivoPausa, depuracion.linea);
    }
    function _alTerminar() {
        var res = depuracion.resultado, nombre = root._ejecutando.replace(/\\/g, "/").split("/").pop();
        if (res.error && res.error.linea) root._irALinea(res.error.archivo, res.error.linea);
        else if (res.detenido) root.flash("■ " + nombre + " detenido");
        else if (res.codigo === 0) root.flash("✓ " + nombre + " terminó sin errores · " + Number(res.segundos).toFixed(2) + " s");
        else root.flash(nombre + " terminó con código " + res.codigo);
    }
    //: Enseña una línea de un archivo (abriéndolo si hace falta) sin mover el cursor.
    function _irALinea(ruta, linea) {
        if (!ruta || !linea) return;
        var indice = -1;
        for (var i = 0; i < openTabsModel.count; i++) {
            if (!openTabsModel.get(i).untitled && root._clave(root._rutaDePestana(i)) === root._clave(ruta)) { indice = i; break; }
        }
        if (indice < 0) root.openFile(root._pathForTab(ruta));
        else root.currentIndex = indice;
        Qt.callLater(function() {
            var activo = root._activePane();
            if (activo) activo.mostrarLinea(linea);
        });
    }

    // ── símbolos del archivo: esquema, ruta y cuál contiene al cursor ────
    //: El esquema del archivo activo. Del índice si lo sabe; si no, lo lee el proceso aparte y
    //: llega por señal: escanear aquí un .cpp de 20.000 líneas congelaba la ventana 1,4 s al abrirlo.
    property var _simbolos: []
    property string _simbolosDe: ""
    function _pedirSimbolos() {
        var ruta = root.rutaDisco;
        root._simbolosDe = ruta;
        if (!ruta) { root._simbolos = []; return; }
        var r = app.simbolosRapidos(ruta);
        if (r.listo) root._simbolos = r.lista;
        else motorCodigo.simbolos(root._raizBusqueda, ruta);
    }

    // El proceso aparte de CODE (ver `ui/explorar.py`): el esquema sin índice, los nombres del
    // autocompletado, las marcas de git, las lentes y lo que completa la terminal. Nada de eso
    // corre en el hilo de la ventana.
    Explorador {
        id: motorCodigo
        onSimbolosListos: function(pedido, ruta, lista) { if (ruta === root._simbolosDe) root._simbolos = lista; }
        onResultados: function(pedido, datos) { if (pedido === root._pedidoPaleta) root._filasDelMotor(datos); }
    }

    // ── la paleta: Ctrl+P archivos · Ctrl+Mayús+P o F1 órdenes · @ símbolos · # proyecto · : línea ──
    // Las filas las arma `paleta_code.py`; «#» las trae el proceso aparte, como BUSCAR.
    //: Lo último que se miró, lo más reciente primero (sólo esta sesión).
    property var _vistos: []
    onPathChanged: {
        if (!root.path || !root._activeTabData || root._activeTabData.untitled) return;
        var v = root._vistos.filter(function(r) { return r !== root.path; });
        v.unshift(root.path);
        root._vistos = v.slice(0, 30);
    }
    //: Las órdenes elegidas en la paleta, la última primero: salen arriba la próxima vez.
    property var _ordenesUsadas: []
    property int _pedidoPaleta: 0
    //: Dónde estaba la vista al abrir la paleta: moverse por «@» o «:» la enseña, Esc vuelve.
    property var _vistaPaleta: null
    function abrirPaleta(prefijo) {
        if (sidebar._all.length === 0) sidebar.reload(true);
        var pane = root._paneEditable();
        root._vistaPaleta = pane ? {pane: pane, y: pane.vistaY()} : null;
        root.requestActivate();                 // desde una ventana suelta: el teclado, aquí
        paletaCode.cargar().abrir(prefijo);
    }
    function _filasPaleta(texto) {
        var t = texto.replace(/^\s+/, "");
        if (t.charAt(0) === "#") {
            var q = t.slice(1).trim();
            root._pedidoPaleta = q && root._raizBusqueda ? motorCodigo.buscar(root._raizBusqueda, q, "nombres", {}) : 0;
            if (q && root._raizBusqueda) return paletaCode.objeto.filas;     // se queda lo de antes hasta que llegue
            return [{tipo: "aviso", texto: root._raizBusqueda ? "Escribe un nombre: función, clase, variable…"
                                                              : "Abre una carpeta para buscar en todo el proyecto",
                     clave: "", detalle: "", pista: "", marcas: []}];
        }
        root._pedidoPaleta = 0;
        var abiertos = [];
        for (var i = 0; i < openTabsModel.count; i++)
            if (!openTabsModel.get(i).untitled) abiertos.push(openTabsModel.get(i).path);
        var pane = root._paneEditable();
        return app.paletaCode(texto, {
            carpeta: root.standalone ? root.standaloneRoot : "",
            base: root.standalone ? root._openFolderPath() : "",
            abiertos: abiertos, vistos: root._vistos, actual: root.path,
            ocultas: root._ordenesOcultas(), usadas: root._ordenesUsadas,
            simbolos: root._simbolos, lineas: pane ? pane.totalLineas : 0
        });
    }
    function _filasDelMotor(datos) {
        var paleta = paletaCode.objeto;
        if (!paleta || !paleta.opened || paleta.texto.replace(/^\s+/, "").charAt(0) !== "#") return;
        var filas = [], src = datos.filas || [];
        for (var i = 0; i < src.length && filas.length < 50; i++) {
            var f = src[i];
            if (f.t !== "sim") continue;
            var marcas = [], tramos = f.marcas || [];
            for (var m = 0; m < tramos.length; m++)
                for (var k = tramos[m][0]; k < tramos[m][1]; k++) marcas.push(k);
            var donde = (f.dentro ? f.dentro + " · " : "") + f.rel + ":" + f.linea;
            filas.push({tipo: "nombre", texto: f.corto, clave: f.ruta, linea: f.linea, detalle: donde,
                        pista: f.tipo, marcas: marcas});
        }
        if (!filas.length)
            filas.push({tipo: "aviso", texto: "Nada con ese nombre en el proyecto", clave: "", detalle: "",
                        pista: "", marcas: []});
        paleta.filas = filas;
        paleta.actual = 0;
    }
    function _elegidoPaleta(fila) {
        switch (fila.tipo) {
        case "archivo": root.openFile(fila.clave); break;
        case "nombre": root.verEnEditor(fila.clave, fila.linea, true); break;
        case "símbolo":
        case "línea": {
            var pane = root._activePane();
            if (pane) pane.jumpTo(fila.linea);
            break;
        }
        case "orden": {
            var usadas = root._ordenesUsadas.filter(function(x) { return x !== fila.clave; });
            usadas.unshift(fila.clave);
            root._ordenesUsadas = usadas.slice(0, 12);
            // Un paso después: la paleta acaba de cerrarse y lo elegido puede abrir otro diálogo.
            Qt.callLater(function() { root.orden(fila.clave); });
            break;
        }
        }
    }
    //: Con una carpeta abierta, el proceso la lee por adelantado: BUSCAR y el autocompletado
    //: están listos sin esperar (y no le cuesta nada a la ventana).
    Timer {
        id: prepararTimer
        interval: 1500
        onTriggered: if (root._raizBusqueda) motorCodigo.preparar(root._raizBusqueda)
    }
    on_RaizBusquedaChanged: { prepararTimer.restart(); root._vigilarArbol(); }
    //: El vigía de la carpeta (`vigia_carpeta.py`): lo creado, borrado o renombrado fuera de CODE
    //: llega solo al árbol, a Ctrl+P y (con `preparar`) a BUSCAR y al autocompletado.
    function _vigilarArbol() { app.vigilarArbol(root.standalone ? root.standaloneRoot : "", root._openFolderPath()); }
    Connections {
        target: app
        function onArbolCambiado(clave, filas) {
            if (clave !== (root.standalone ? root.standaloneRoot : "")) return;
            sidebar._all = filas;
            root._arbolLeido = Date.now();
            prepararTimer.restart();
            var paleta = paletaCode.objeto;
            if (paleta && paleta.opened && paleta.texto.charAt(0) !== "#") paleta.buscar();
        }
        //: Lo escrito por fuera en un archivo abierto: sin cambios propios se recarga ya (ver `checkDisk`).
        function onArchivosTocados(rutas) {
            var tocadas = {};
            for (var k = 0; k < rutas.length; k++) tocadas[rutas[k].toLowerCase()] = true;
            for (var i = 0; i < openTabsModel.count; i++) {
                if (openTabsModel.get(i).untitled || !tocadas[root._rutaDePestana(i).toLowerCase()]) continue;
                var pane = root._pane(i);
                if (pane) pane.checkDisk();
            }
        }
    }

    // ── a la Papelera (Supr en el árbol, o su menú) ─────────────────────────
    //: Pregunta (Intro acepta) y manda a la Papelera de Windows: se puede recuperar. Las pestañas
    //: de lo borrado se cierran; si alguna tenía cambios sin guardar, se avisa antes.
    function aPapelera(ruta, esCarpeta) {
        if (!ruta) return;
        var nombre = ruta.replace(/[\\/]+$/, "").split("/").pop();
        // Las carpetas del árbol van relativas aunque los archivos de una carpeta suelta no: en absoluto.
        var absoluta = root._rutaDeFila(ruta), bajo = absoluta.toLowerCase();
        var dentro = function(i) {
            var p = root._rutaDePestana(i).toLowerCase();
            return p === bajo || (esCarpeta && p.indexOf(bajo + "/") === 0);
        };
        var pestanas = root._indicesDe(dentro);
        var sucias = pestanas.filter(function(i) { return openTabsModel.get(i).dirty; }).length;
        var detalle = (esCarpeta ? "La carpeta y todo lo que tiene dentro. " : "")
                      + (sucias ? (sucias === 1 ? "Tiene cambios sin guardar: se perderán. "
                                                : sucias + " pestañas tienen cambios sin guardar: se perderán. ") : "")
                      + "Se puede recuperar desde la Papelera.";
        confirmarCode.cargar().preguntar("ENVIAR A LA PAPELERA",
                                "¿Mandar <b>" + nombre + "</b> a la Papelera de Windows?",
                                detalle, "A la Papelera", "trash", function() {
            var r = app.trashPath(absoluta);
            if (!r.ok) { root.flash(r.error); return; }
            root._doCloseTabs(root._indicesDe(dentro).sort(function(a, b) { return b - a; }));
            var fila = sidebar._indiceDe(ruta);
            sidebar.reload();
            if (!root.standalone) app.projects.reindex();
            sidebar.elegirCercana(fila);
            root.flash("En la Papelera: " + nombre);
        });
    }
    //: [{name, kind, line}] de fuera adentro: dónde está el cursor.
    readonly property var _rutaSimbolos: {
        var pane = root._activePane();
        var lista = root._simbolos;
        if (!pane || !root.path || lista.length === 0) return [];
        var linea = pane.currentLine, i, salida = [];
        if (/^título /.test(lista[0].kind)) {
            // Markdown: el último título de cada nivel por encima del cursor.
            var pila = [];
            for (i = 0; i < lista.length && lista[i].line <= linea; i++) {
                var nivel = parseInt(lista[i].kind.slice(7)) || 1;
                while (pila.length && pila[pila.length - 1].nivel >= nivel) pila.pop();
                pila.push({nivel: nivel, s: lista[i]});
            }
            return pila.map(function(e) { return {name: e.s.name.trim(), kind: e.s.kind, line: e.s.line}; });
        }
        // Por NOMBRE y no por número de línea: el índice tiene las líneas del
        // disco, y con cambios sin guardar por encima ya no casan.
        var cabeceras = pane.enclosingLines(linea);
        for (i = 0; i < cabeceras.length; i++) {
            var cab = cabeceras[i], mejor = null;
            // Las palabras de la cabecera, una vez: una RegExp por símbolo (cientos) en cada
            // cambio de línea se notaba al bajar con las flechas.
            var palabras = {};
            (cab.text.match(/[A-Za-z0-9_]+/g) || []).forEach(function(p) { palabras[p] = true; });
            for (var j = 0; j < lista.length; j++) {
                var corto = root.partesDeSimbolo(lista[j]).nombre;
                if (!corto) continue;
                var esta = /^[A-Za-z0-9_]+$/.test(corto) ? palabras[corto] === true
                         : new RegExp("(^|[^A-Za-z0-9_])" + corto.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")
                                      + "($|[^A-Za-z0-9_])").test(cab.text);
                if (!esta) continue;
                if (!mejor || Math.abs(lista[j].line - cab.line) < Math.abs(mejor.line - cab.line)) mejor = lista[j];
            }
            if (mejor) salida.push({name: root.partesDeSimbolo(mejor).nombre, kind: mejor.kind,
                                    line: cab.line, symbolLine: mejor.line});
        }
        return salida;
    }
    readonly property int _simboloActual: {
        var ruta = root._rutaSimbolos;
        if (!ruta.length) return -1;
        var ultimo = ruta[ruta.length - 1];
        return ultimo.symbolLine !== undefined ? ultimo.symbolLine : ultimo.line;
    }
    //: «Carrito.agregar» → nivel 1, «agregar»; «  Título» (Markdown) → por sus espacios.
    function partesDeSimbolo(s) {
        var nombre = s.name || "";
        var espacios = nombre.length - nombre.replace(/^ +/, "").length;
        nombre = nombre.trim();
        var trozos = nombre.split(/\.|::/);
        return {nivel: Math.min(4, Math.floor(espacios / 2) + trozos.length - 1), nombre: trozos[trozos.length - 1]};
    }
    function letraDeTipo(kind) {
        if (/^título/.test(kind)) return "#";
        return ({"clase": "C", "struct": "S", "registro": "R", "enum": "E", "namespace": "N",
                 "método": "m", "función": "ƒ", "interfaz": "I", "trait": "T"})[kind] || "•";
    }
    function colorDeTipo(kind) {
        // Los de los iconos de símbolo de VS Code, sin su naranja.
        var c = ({"clase": "#4EC9B0", "struct": "#4EC9B0", "registro": "#4EC9B0", "interfaz": "#75BEFF",
                  "trait": "#75BEFF", "enum": "#4EC9B0", "namespace": "#9D9D9D", "método": "#B180D7",
                  "función": "#B180D7"})[kind];
        return Qt.color(c || (/^título/.test(kind) ? "#B8B8B8" : "#7A7A7A"));
    }

    // ── git: rama, cuántos cambios y el estado de cada archivo del árbol ──
    property var gitInfo: ({branch: "", changes: 0, files: {}, folders: {}, untracked: {}, stamp: ""})
    function refreshGit(fresh) {
        var base = root._openFolderPath();
        if (!base) { root.gitInfo = {branch: "", changes: 0, files: {}, folders: {}, untracked: {}, stamp: ""}; return; }
        app.requestGitStatus(base, !!fresh);
    }
    Connections {
        target: app
        function onGitStatusReady(base, info) {
            // Sin cambios, sin reasignar: el árbol no se repinta cada 5 s.
            if (base === root._openFolderPath() && info.stamp !== root.gitInfo.stamp) {
                root.gitInfo = info;
                // Un commit hecho en la terminal cambia el estado: si movió HEAD, la historia se relee
                // (la misma: archivo o función).
                if (root._historiaVisible) historiaArchivo.refrescar();
            }
        }
    }
    Timer {
        interval: 5000
        repeat: true
        triggeredOnStart: true
        running: root.visible && root.active && !root._nothingOpen
        onTriggered: root.refreshGit(false)
    }
    //: La letra de git de una fila del árbol ("M", "U", "A", "D"…; "•" en una carpeta con cambios).
    function gitLetra(fila) {
        var info = root.gitInfo;
        if (!info.changes) return "";
        var p = fila.path.replace(/\\/g, "/");
        var abs = /^([A-Za-z]:\/|\/)/.test(p) ? p : root._openFolderPath() + "/" + p;
        abs = abs.toLowerCase();
        if (!fila.isFolder && info.files[abs]) return info.files[abs];
        if (fila.isFolder && info.folders[abs]) return "•";
        // Dentro de una carpeta nueva entera (git la da como una sola entrada).
        for (var corte = abs.length; corte > 0; corte = abs.lastIndexOf("/", corte - 1)) {
            if (info.untracked[abs.substring(0, corte)]) return fila.isFolder ? "•" : "U";
        }
        return "";
    }
    function gitColor(letra) {
        return letra === "M" || letra === "R" ? theme.info
             : letra === "U" || letra === "A" ? theme.positive
             : letra === "D" ? theme.danger : theme.ink_faint;
    }

    function refreshProblems() {
        // Las formas del margen del editor: ■ regla, ▲ capas, ◆ ciclo; huecas si son deducidas.
        var items = app.projectDiagnostics().map(function(d) {
            var tipo = d.kinds.indexOf("regla") >= 0 ? "regla" : d.kinds.indexOf("capa") >= 0 ? "capa" : "ciclo";
            var forma = tipo === "regla" ? (d.seguro ? "■" : "□")
                      : tipo === "capa" ? (d.seguro ? "▲" : "△") : (d.seguro ? "◆" : "◇");
            return { path: d.path, line: d.line, text: d.message, badge: forma,
                     badgeColor: tipo === "regla" ? theme.danger : tipo === "capa" ? theme.warning : theme.info };
        });
        root.showResults(items.length + " problema" + (items.length === 1 ? "" : "s")
                         + " en el proyecto", items, {mode: "problems"});
    }

    function toggleProblems() {
        if (root.referencesOpen && root.referencesMode === "problems") {
            root.referencesOpen = false;
        } else {
            root.refreshProblems();
        }
    }

    Connections {
        target: app.projects
        function onSilentlyReindexed() {
            if (root.referencesOpen && root.referencesMode === "problems") root.refreshProblems();
        }
    }
    // Modo CODE: el editor abierto sobre una carpeta cualquiera, sin pasar
    // por ningún proyecto de Chimera. `standaloneRoot` es esa carpeta —de
    // ahí sale el árbol lateral (Bridge.browseFolder) y el directorio de
    // arranque de la terminal, en vez de Bridge.projectFiles() y la raíz
    // del proyecto actual—.
    property bool standalone: false
    property string standaloneRoot: ""
    // Qué hacer si se confirma «descartar cambios»: cerrar una pestaña
    // concreta, o cerrar la ventana entera con varias pestañas sucias.
    property var _pendingAction: null

    // Los cinco colores del resaltado, leídos una vez de lo que ya haya
    // guardado el usuario —o de fábrica, la primera vez—, y compartidos por
    // TODAS las pestañas: la personalización es del editor, no de un
    // archivo suelto.
    property var _savedColors: app.editorPrefs()
    property string conditionalColor: _savedColors.conditional
    property string keywordColorValue: _savedColors.keyword
    property string commentColorValue: _savedColors.comment
    property string stringColorValue: _savedColors.string
    property string numberColorValue: _savedColors.number
    property string functionColorValue: _savedColors.function
    property string decoratorColorValue: _savedColors.decorator
    property string fontFamily: _savedColors.fontFamily || "Cascadia Mono"
    property real fontScale: parseFloat(_savedColors.fontScale) || 1.0

    readonly property int editorFontPx: Math.round(theme.body * root.fontScale)
    readonly property real _minFontScale: 0.6
    readonly property real _maxFontScale: 3.0

    function zoomIn() { root.fontScale = Math.min(root._maxFontScale, Math.round((root.fontScale + 0.1) * 100) / 100); root._saveColors(); zoomHud.mostrar(); }
    function zoomOut() { root.fontScale = Math.max(root._minFontScale, Math.round((root.fontScale - 0.1) * 100) / 100); root._saveColors(); zoomHud.mostrar(); }
    function zoomReset() { root.fontScale = 1.0; root._saveColors(); zoomHud.mostrar(); }

    function _saveColors() {
        app.setEditorPrefs({
            conditional: root.conditionalColor,
            keyword: root.keywordColorValue,
            comment: root.commentColorValue,
            string: root.stringColorValue,
            number: root.numberColorValue,
            function: root.functionColorValue,
            decorator: root.decoratorColorValue,
            fontFamily: root.fontFamily,
            fontScale: root.fontScale,
            // Cadena "true"/"false" a propósito, no el booleano de JS: en
            // Python `str(True)` da "True" con mayúscula, y `autosaveEnabled`
            // lo compara contra "true" en minúscula al releerlo.
            autosave: root.autosaveEnabled ? "true" : "false",
            terminalProfile: root.terminalProfile ? "true" : "false",
            usos: root.mostrarUsos ? "true" : "false",
            autoria: root.mostrarAutoria ? "true" : "false",
        });
    }

    title: (root.path ? root.path.split("/").pop() : "Editor")
           + (root.dirty ? " ●" : "") + "  —  Chimera"
    width: 1240
    height: 820
    minimumWidth: root.modoMini ? 520 : 560
    minimumHeight: root.modoMini ? 320 : 360
    color: theme.background

    signal flash(string message)
    // El aviso también aquí: la ventana de Análisis, que es quien lo pintaba,
    // está oculta en modo CODE y «Guardado» no lo veía nadie.
    property string _toastText: ""
    property bool _toastShown: false
    onFlash: function(message) {
        root._toastText = message;
        root._toastShown = true;
        toastTimer.restart();
    }
    Timer {
        id: toastTimer
        interval: 2600
        onTriggered: root._toastShown = false
    }
    // Volver a la pestaña ANÁLISIS/CODE del arranque —pedido tal cual:
    // poder ir a ANÁLISIS «porque sí» sin cerrar el programa—. Quien
    // decide qué hacer con esto es `Main.qml`, que es quien tiene la
    // ventana de Análisis Y el `Launcher`; aquí sólo se avisa.
    signal returnToLauncher()
    // Se cierra DE VERDAD —ni «volver al selector» (eso es `hide()`, no
    // dispara `onClosing`) ni el rebote de `Descartar cambios` contra sí
    // mismo—. Si se llegó aquí directo desde el selector, sin pasar nunca
    // por Análisis, cerrar esto es cerrar lo único que había abierto de
    // verdad: `Main.qml` decide con esto si le toca salir del programa
    // entero o dejar la ventana de Análisis tal cual, con su sesión real.
    signal closed()

    // Atajos configurables (Archivo → Preferencias → Atajos de teclado…): los de
    // fábrica están en `ui/atajos.py`; los cambios, en `atajos.json`.
    property var _atajos: app.atajos()
    function atajo(id) { return root._atajos[id] || []; }
    function textoAtajo(id) {
        var s = root.atajo(id);
        if (!s.length) return "";
        return s[0].replace(/Shift/g, "Mayús").replace(/,\s*/g, " ").replace(/\bUp\b/, "↑").replace(/\bDown\b/, "↓");
    }
    Connections {
        target: app
        function onAtajosChanged() { root._atajos = app.atajos(); }
    }

    //: Guardar desde CUALQUIER sitio de la ventana.  Lo había, pero dentro
    //: del `Keys.onPressed` del texto: con el foco en el árbol de archivos o
    //: en el buscador —donde está justo después de abrir algo— Ctrl+S no
    //: hacía nada y el archivo se quedaba sin guardar sin decir ni pío.
    Shortcut { sequences: root.atajo("archivo.guardar"); onActivated: root.orden("archivo.guardar") }
    Shortcut { sequences: root.atajo("terminal.alternar"); onActivated: root.orden("terminal.alternar") }
    Shortcut { sequences: root.atajo("terminal.nueva"); onActivated: root.orden("terminal.nueva") }
    // Dos secuencias para acercar a propósito: "Ctrl++" es lo que se lee,
    // pero el teclado en realidad manda Ctrl+Shift+= en la fila de
    // números —sin las dos, el zoom sólo funciona desde el teclado
    // numérico—.
    Shortcut { sequences: root.atajo("vista.acercar"); onActivated: root.orden("vista.acercar") }
    Shortcut { sequences: root.atajo("vista.alejar"); onActivated: root.orden("vista.alejar") }
    Shortcut { sequences: root.atajo("vista.restablecer"); onActivated: root.orden("vista.restablecer") }
    // Como en VS Code: Ctrl+B esconde el explorador y deja el código a lo ancho.
    Shortcut { sequences: root.atajo("vista.arbol"); onActivated: root.orden("vista.arbol") }
    Shortcut { sequences: root.atajo("pestana.cerrar"); onActivated: root.orden("pestana.cerrar") }
    Shortcut { sequences: root.atajo("pestana.cerrarTodas"); onActivated: root.orden("pestana.cerrarTodas") }
    // Los del menú Archivo, con las teclas de VS Code.
    Shortcut { sequences: root.atajo("archivo.nuevo"); onActivated: root.orden("archivo.nuevo") }
    Shortcut { sequences: root.atajo("archivo.nuevoEnCarpeta"); onActivated: root.orden("archivo.nuevoEnCarpeta") }
    Shortcut { sequences: root.atajo("ventana.nueva"); onActivated: root.orden("ventana.nueva") }
    Shortcut { sequences: root.atajo("analisis.ver"); onActivated: root.orden("analisis.ver") }
    Shortcut { sequences: root.atajo("historia.ver"); onActivated: root.orden("historia.ver") }
    Shortcut { sequences: root.atajo("archivo.abrir"); onActivated: root.orden("archivo.abrir") }
    Shortcut { sequences: root.atajo("carpeta.abrir"); onActivated: root.orden("carpeta.abrir") }
    Shortcut { sequences: root.atajo("pestana.reabrir"); onActivated: root.orden("pestana.reabrir") }
    Shortcut { sequences: root.atajo("archivo.guardarComo"); onActivated: root.orden("archivo.guardarComo") }
    Shortcut { sequences: root.atajo("archivo.guardarTodo"); onActivated: root.orden("archivo.guardarTodo") }
    Shortcut { sequences: root.atajo("carpeta.cerrar"); onActivated: root.orden("carpeta.cerrar") }
    // Sin marco del sistema, Alt+F4 no siempre llega como cierre de ventana.
    Shortcut { sequence: "Alt+F4"; onActivated: root.close() }
    Shortcut { sequences: root.atajo("pestana.siguiente"); onActivated: root.orden("pestana.siguiente") }
    Shortcut { sequences: root.atajo("pestana.anterior"); onActivated: root.orden("pestana.anterior") }
    Shortcut { sequences: root.atajo("ir.linea"); onActivated: root.orden("ir.linea") }
    Shortcut { sequences: root.atajo("vista.ajuste"); onActivated: root.orden("vista.ajuste") }
    Shortcut { sequences: root.atajo("editor.dividir"); onActivated: root.orden("editor.dividir") }
    Shortcut { sequences: root.atajo("editor.unir"); onActivated: root.orden("editor.unir") }
    Shortcut { sequences: root.atajo("editor.mitadIzquierda"); onActivated: root.orden("editor.mitadIzquierda") }
    Shortcut { sequences: root.atajo("editor.mitadDerecha"); onActivated: root.orden("editor.mitadDerecha") }
    // Mismas teclas que casi cualquier editor de código: no hay nada que
    // aprender de nuevo aquí a propósito.
    Shortcut { sequences: root.atajo("codigo.definicion"); onActivated: root.orden("codigo.definicion") }
    Shortcut { sequences: root.atajo("codigo.referencias"); onActivated: root.orden("codigo.referencias") }
    Shortcut { sequences: root.atajo("codigo.usos"); onActivated: root.orden("codigo.usos") }
    Shortcut { sequences: root.atajo("codigo.renombrar"); onActivated: root.orden("codigo.renombrar") }
    Shortcut { sequences: root.atajo("buscar.proyecto"); onActivated: root.orden("buscar.proyecto") }
    Shortcut { sequences: root.atajo("buscar.simbolos"); onActivated: root.orden("buscar.simbolos") }
    Shortcut { sequences: root.atajo("buscar.relacionado"); onActivated: root.orden("buscar.relacionado") }
    Shortcut { sequences: root.atajo("buscar.pendientes"); onActivated: root.orden("buscar.pendientes") }
    Shortcut { sequences: root.atajo("vista.mini"); onActivated: root.orden("vista.mini") }
    Shortcut { sequences: root.atajo("vista.enfoque"); onActivated: root.orden("vista.enfoque") }
    Shortcut { sequences: root.atajo("vista.encima"); onActivated: root.orden("vista.encima") }
    // Buscar/reemplazar DENTRO del archivo abierto — distinto de
    // Ctrl+Mayús+F, que busca en el proyecto entero y no toca el cursor.
    Shortcut { sequences: root.atajo("buscar.archivo"); onActivated: root.orden("buscar.archivo") }
    Shortcut { sequences: root.atajo("linea.comentar"); onActivated: root.orden("linea.comentar") }
    Shortcut { sequences: root.atajo("linea.duplicar"); onActivated: root.orden("linea.duplicar") }
    Shortcut { sequences: root.atajo("linea.subir"); onActivated: root.orden("linea.subir") }
    Shortcut { sequences: root.atajo("linea.bajar"); onActivated: root.orden("linea.bajar") }
    Shortcut { sequences: root.atajo("codigo.plegar"); onActivated: root.orden("codigo.plegar") }
    Shortcut { sequences: root.atajo("codigo.desplegar"); onActivated: root.orden("codigo.desplegar") }
    Shortcut { sequences: root.atajo("codigo.plegarTodo"); onActivated: root.orden("codigo.plegarTodo") }
    Shortcut { sequences: root.atajo("codigo.desplegarTodo"); onActivated: root.orden("codigo.desplegarTodo") }
    Shortcut { sequences: root.atajo("cursor.arriba"); onActivated: root.orden("cursor.arriba") }
    Shortcut { sequences: root.atajo("cursor.abajo"); onActivated: root.orden("cursor.abajo") }
    Shortcut { sequences: root.atajo("cursor.apariciones"); onActivated: root.orden("cursor.apariciones") }
    Shortcut { sequences: root.atajo("cursor.siguiente"); onActivated: root.orden("cursor.siguiente") }
    Shortcut { sequences: root.atajo("codigo.parejaLlave"); onActivated: root.orden("codigo.parejaLlave") }
    Shortcut { sequences: root.atajo("buscar.reemplazarProyecto"); onActivated: root.orden("buscar.reemplazarProyecto") }
    Shortcut { sequences: root.atajo("ejecutar.depurar"); onActivated: root.orden("ejecutar.depurar") }
    Shortcut { sequences: root.atajo("sql.actual"); enabled: root._esSql; onActivated: root.orden("sql.actual") }
    Shortcut { sequences: root.atajo("sql.todo"); enabled: root._esSql; onActivated: root.orden("sql.todo") }
    Shortcut { sequences: root.atajo("ejecutar.seguido"); onActivated: root.orden("ejecutar.seguido") }
    Shortcut { sequences: root.atajo("ejecutar.paso"); onActivated: root.orden("ejecutar.paso") }
    Shortcut { sequences: root.atajo("ejecutar.entrar"); onActivated: root.orden("ejecutar.entrar") }
    Shortcut { sequences: root.atajo("ejecutar.salir"); onActivated: root.orden("ejecutar.salir") }
    Shortcut { sequences: root.atajo("ejecutar.detener"); onActivated: root.orden("ejecutar.detener") }
    Shortcut { sequences: root.atajo("ejecutar.reiniciar"); onActivated: root.orden("ejecutar.reiniciar") }
    Shortcut { sequences: root.atajo("ejecutar.punto"); onActivated: root.orden("ejecutar.punto") }
    Shortcut { sequences: root.atajo("proyecto.compilar"); onActivated: root.orden("proyecto.compilar") }
    Shortcut { sequences: root.atajo("proyecto.ejecutar"); onActivated: root.orden("proyecto.ejecutar") }
    Shortcut { sequences: root.atajo("paleta.archivos"); onActivated: root.orden("paleta.archivos") }
    Shortcut { sequences: root.atajo("paleta.ordenes"); onActivated: root.orden("paleta.ordenes") }
    Shortcut { sequences: root.atajo("paleta.simbolos"); onActivated: root.orden("paleta.simbolos") }

    //: Lo que hace cada acción (las de `atajos.py` y las de los menús): un solo sitio para las
    //: teclas, la paleta (Ctrl+Mayús+P / F1) y las ventanas sueltas.
    function orden(id) {
        switch (id) {
        case "archivo.guardar": root.save(); break;
        case "terminal.alternar": root.terminalOpen = !root.terminalOpen; break;
        case "terminal.nueva": root.newTerminal(""); break;
        case "puertos.ver": root.mostrarPuertos(0); break;
        case "vista.acercar": root.zoomIn(); break;
        case "vista.alejar": root.zoomOut(); break;
        case "vista.restablecer": root.zoomReset(); break;
        case "vista.arbol": root.alternarArchivos(); break;
        case "pestana.cerrar": root.closeTab(root.currentIndex); break;
        case "pestana.cerrarTodas": root.closeAllTabs(); break;
        case "archivo.nuevo": root.newUntitled(); break;
        case "archivo.nuevoEnCarpeta": if (!root._nothingOpen) root._newEntry("file"); break;
        case "ventana.nueva": ipc.send("code", { cmd: "newWindow" }); break;
        case "analisis.ver": root.openInAnalysis(); break;
        case "historia.ver": if (root.path !== "") root.toggleHistoria(); break;
        case "archivo.abrir": root.showOpenFile(); break;
        case "carpeta.abrir": openFolderDialog.open(); break;
        case "pestana.reabrir": root.reopenClosedTab(); break;
        case "archivo.guardarComo": root.saveAs(); break;
        case "archivo.guardarTodo": root.saveAll(); break;
        case "carpeta.cerrar": if (!root._nothingOpen) root.closeFolder(); break;
        case "pestana.siguiente": root._cycleTab(1); break;
        case "pestana.anterior": root._cycleTab(-1); break;
        case "ir.linea": root.irALinea(); break;
        case "vista.ajuste": root.alternarAjuste(); break;
        case "editor.dividir": root.dividirEditor(); break;
        case "editor.unir": if (root.dividido) root.unirMitades(); break;
        case "editor.mitadIzquierda": root.irALaMitad(0); break;
        case "editor.mitadDerecha": if (root.dividido) root.irALaMitad(1); break;
        case "codigo.definicion": { var p = root._paneEditable(); if (p) p.goToDefinition(); } break;
        case "codigo.referencias": { var p = root._paneEditable(); if (p) p.findReferences(); } break;
        case "codigo.usos": { var p = root._paneEditable(); if (p) p.possibleUses(); } break;
        case "codigo.renombrar": {
            // Con el teclado en el árbol, F2 es renombrar el ARCHIVO elegido; en el editor, el símbolo.
            if (sidebar.teclado && sidebar.elegida !== "") { sidebar.renombrarElegida(); break; }
            var p = root._paneEditable(); if (p) p.renameSymbol();
        } break;
        case "buscar.proyecto": root.openSearch(); break;
        case "buscar.simbolos": root.buscarSimbolos(root._seleccionCorta(), ""); break;
        case "buscar.relacionado": root.relacionadoDelCursor(); break;
        case "buscar.pendientes": root.buscarSimbolos("", "comentarios"); break;
        case "vista.mini": root.alternarMini(); break;
        case "vista.enfoque": root.alternarEnfoque(); break;
        case "vista.encima": root.siempreEncima = !root.siempreEncima; break;
        case "buscar.archivo": { var p = root._paneEditable(); if (p) p.openFind(); } break;
        case "linea.comentar": { var p = root._paneEditable(); if (p) p.toggleComment(); } break;
        case "linea.duplicar": { var p = root._paneEditable(); if (p) p.duplicateLine(); } break;
        case "linea.subir": { var p = root._paneEditable(); if (p) p.moveLineUp(); } break;
        case "linea.bajar": { var p = root._paneEditable(); if (p) p.moveLineDown(); } break;
        case "codigo.plegar": { var p = root._paneEditable(); if (p) p.fold(); } break;
        case "codigo.desplegar": { var p = root._paneEditable(); if (p) p.unfold(); } break;
        case "codigo.plegarTodo": { var p = root._paneEditable(); if (p) p.foldAll(); } break;
        case "codigo.desplegarTodo": { var p = root._paneEditable(); if (p) p.unfoldAll(); } break;
        case "cursor.arriba": { var p = root._paneEditable(); if (p) p.addCursorVertical(-1); } break;
        case "cursor.abajo": { var p = root._paneEditable(); if (p) p.addCursorVertical(1); } break;
        case "cursor.apariciones": { var p = root._paneEditable(); if (p) p.cursorsAtOccurrences(); } break;
        case "cursor.siguiente": { var p = root._paneEditable(); if (p) p.addNextOccurrence(); } break;
        case "codigo.parejaLlave": { var p = root._paneEditable(); if (p) p.goToMatchingBracket(); } break;
        case "buscar.reemplazarProyecto": root.openReplace(); break;
        case "ejecutar.depurar": root.continuarOEjecutar(); break;
        case "sql.actual": if (root._esSql) { root.ejecutarSqlEnDb("actual"); } break;
        case "sql.todo": if (root._esSql) { root.ejecutarSqlEnDb("todo"); } break;
        case "ejecutar.seguido":
            if (root.depurando) break;
            if (root._esPython) root.ejecutarPython("seguido");
            else root.reiniciarProyecto();
            break;
        case "ejecutar.paso": root.pasoOSobre(); break;
        case "ejecutar.entrar": root.ordenDepuracion("entrar"); break;
        case "ejecutar.salir": root.ordenDepuracion("salir"); break;
        case "ejecutar.detener":
            if (root.depurando || depuracion.estado === "preparando" || depuracion.estado === "faltan") root.detenerPython();
            else root.detenerProyecto();
            break;
        case "ejecutar.reiniciar":
            if (root.depurando || (root._esPython && root._ejecutando)) root.reiniciarPython();
            else root.reiniciarProyecto();
            break;
        case "ejecutar.punto": { var p = root._paneEditable(); if (p) p.toggleBreakpointHere(); } break;
        case "proyecto.compilar": root.compilarProyecto(); break;
        case "proyecto.ejecutar": root.ejecutarProyecto(); break;
        // Las que sólo estaban en los menús (`paleta_code.EXTRAS`).
        case "menu.nuevaCarpeta": if (!root._nothingOpen) root._newEntry("folder"); break;
        case "menu.revertir": if (root.path) root.revertFile(); break;
        case "menu.autoguardado": root.toggleAutosave(); break;
        case "menu.copiarRuta": if (root.rutaDisco) { app.copyText(root.rutaDisco); root.flash("Ruta copiada"); } break;
        case "menu.copiarRelativa": if (root.path) { app.copyText(root._breadcrumbParts.join("/")); root.flash("Ruta relativa copiada"); } break;
        case "menu.revelarArbol": if (root.path) sidebar.revealFolder(root._breadcrumbParts.slice(0, -1).join("/")); break;
        case "menu.revelarSistema": if (root.path) app.revealInExplorer(root._rutaDePestana(root.currentIndex)); break;
        case "menu.esquema": root.outlineOpen = !root.outlineOpen; break;
        case "menu.minimapa": root.minimapOpen = !root.minimapOpen; break;
        case "menu.apariencia": colorsDialog.open(); break;
        case "menu.atajos": atajosDialog.cargar().abrir(); break;
        case "menu.comandosTerminal": manageCommandsDialog.reload(); manageCommandsDialog.open(); break;
        case "menu.carpetaDatos": app.openDataFolder(); break;
        case "menu.launcher": root.returnToLauncher(); break;
        case "menu.cerrarVentana": root.close(); break;
        // La sangría, la codificación y los saltos de línea: los menús del pie (`abrirMenuDelPie`).
        case "sangria.cambiar": root.abrirMenuDelPie(sangriaMenu, pieSangria); break;
        case "sangria.detectar": { var p = root._paneEditable(); if (p) p.detectarSangriaDeNuevo(); } break;
        case "archivo.codificacion": root.abrirMenuDelPie(codificacionMenu, pieCodificacion); break;
        case "archivo.saltos": root.abrirMenuDelPie(saltosMenu, pieSaltos); break;
        // Editar → Transformar (ver `ui/transformar.py`): «texto.» + el nombre de la orden.
        case "texto.ordenarAsc": case "texto.ordenarDesc": case "texto.quitarRepetidas":
        case "texto.unirLineas": case "texto.mayusculas": case "texto.minusculas":
        case "texto.recortarEspacios": case "texto.jsonFormatear": case "texto.jsonCompactar":
        case "texto.sangriaEspacios": case "texto.sangriaTabs":
            { var p = root._paneEditable(); if (p) p.transformar(id.substring(6), false); } break;
        // La paleta misma.
        case "paleta.archivos": root.abrirPaleta(""); break;
        case "paleta.ordenes": root.abrirPaleta(">"); break;
        case "paleta.simbolos": root.abrirPaleta("@"); break;
        }
    }
    //: Las que ahora no harían nada: la paleta no las ofrece.
    function _ordenesOcultas() {
        var fuera = [];
        if (!root._esSql) fuera.push("sql.actual", "sql.todo");
        if (!root.dividido) fuera.push("editor.unir", "editor.mitadDerecha");
        if (!root.path) fuera.push("historia.ver", "menu.revertir", "menu.copiarRuta", "menu.copiarRelativa",
                                   "menu.revelarArbol", "menu.revelarSistema", "paleta.simbolos",
                                   "texto.*", "sangria.*", "archivo.codificacion", "archivo.saltos",
                                   "codigo.parejaLlave", "cursor.siguiente");
        if (root._nothingOpen) fuera.push("carpeta.cerrar", "archivo.nuevoEnCarpeta", "menu.nuevaCarpeta");
        if (!root.depurando) fuera.push("ejecutar.paso", "ejecutar.entrar", "ejecutar.salir");
        return fuera;
    }

    //: Dentro de la mitad del foco: con el editor dividido, Ctrl+Tab no salta a la otra.
    function _cycleTab(direction) {
        var g = root.grupoFoco;
        var mias = root._indicesDe(function(i) { return root._grupoDe(i) === g; });
        if (mias.length < 2) return;
        var n = mias.length, k = Math.max(0, mias.indexOf(root.currentIndex));
        root.currentIndex = mias[((k + direction) % n + n) % n];
    }

    // El `EditorPane` de la pestaña que se ve ahora mismo. `Repeater.itemAt`
    // y no un array propio: el `Repeater` ya sabe qué instancia corresponde
    // a cada fila del `ListModel`, aunque se hayan cerrado pestañas por en
    // medio.
    function _activePane() { return root._pane(root.currentIndex); }
    //: El editor de la pestaña `i`; null si es de la sesión y aún no se ha mirado (ver `cargaPestana`).
    function _pane(i) {
        var carga = editorRepeater.itemAt(i);
        return carga ? carga.item : null;
    }
    //: Cursor y vista de las pestañas restauradas cuyo editor aún no existe: se le ponen al
    //: crearse y, mientras, son las que se guardan con la sesión.
    property var _estadosSinVer: ({})
    //: Tras restaurar, el editor de las pestañas a la vista (las demás, al mirarlas).
    function _crearVisibles() {
        for (var i = 0; i < openTabsModel.count; i++) {
            var carga = editorRepeater.itemAt(i);
            if (carga && carga._aLaVista && !carga._vista) { carga._asentado = false; carga._vista = true; }
        }
    }
    function _alCrearPane(pane, ruta) {
        var estado = root._estadosSinVer[ruta];
        if (!estado) return;
        delete root._estadosSinVer[ruta];
        pane.ponerEstadoSesion(estado);
    }

    // ── abrir, cerrar, guardar ───────────────────────────────────────────
    // El botón CODE de la barra de arriba: el editor sobre una carpeta
    // cualquiera, sin proyecto de por medio. Sólo cambia qué carpeta enseña
    // el árbol lateral —las pestañas que ya hubiera abiertas se quedan tal
    // cual, no hay motivo para cerrarlas de golpe—.
    function openStandalone(folderUrl) {
        // La raíz de un proyecto de la biblioteca se abre COMO ese proyecto: sus pestañas son
        // las de «project:nombre», y como carpeta suelta salía vacía («… está abierta») aunque
        // la última vez se dejara un archivo abierto (`ch-code`, «Abrir con», recientes).
        var proyecto = root.proyectoDeRaiz(folderUrl);
        if (proyecto && (app.projects.current === proyecto || app.projects.open(proyecto))) {
            root.openCurrentProject();
            return;
        }
        root.standalone = true;
        // Ruta normal desde ya, no la URL cruda: browseFolder() la acepta
        // tal cual, pero la terminal la usa directo como directorio de
        // arranque, y ahí una `file:///` no vale.
        root.standaloneRoot = app.localPath(folderUrl);
        root._rememberSession();
        sidebar.reload(true);
        root._present();
    }

    //: El proyecto de la biblioteca cuya raíz es justo esta carpeta ("" si ninguno).
    function proyectoDeRaiz(folderUrl) {
        var hallado = app.projects.projectForPath(app.localPath(folderUrl));
        return hallado.name && !hallado.rel ? hallado.name : "";
    }

    // Con qué se está en CODE —proyecto registrado o carpeta suelta—, para
    // volver a entrar ahí la próxima vez (`openLastSession`). Se llama al
    // abrir carpeta, al abrir proyecto y al abrir un archivo desde Análisis.
    function _rememberSession() {
        if (root.standalone && root.standaloneRoot)
            app.setLastCodeSession("folder", root.standaloneRoot);
        else if (!root.standalone && app.projects.current)
            app.setLastCodeSession("project", app.projects.current);
    }

    // ── la sesión: las pestañas de cada proyecto o carpeta (ver `ui/sesion_code.py`) ──
    // Al entrar en un proyecto (al arrancar o al cambiar a él) vuelven sus pestañas, con el
    // cursor y la vista donde se dejaron; lo borrado desde entonces no vuelve. Con otras
    // pestañas ya abiertas se añaden las que falten sin cambiar la activa. Se guarda sola
    // (1,5 s después del último cambio), al salir y al cerrar la carpeta.
    //: «project:nombre» o «folder:ruta»: también la del árbol (`sidebar._treeKey`).
    readonly property string _claveActual: root.standalone
        ? (root.standaloneRoot ? "folder:" + root.standaloneRoot : "")
        : (app.projects.current ? "project:" + app.projects.current : "")
    //: En la que se está guardando ("" = ninguna). La ve `ipc.sesionEnOtra` desde otras ventanas.
    property string claveSesion: ""
    //: Otra ventana de CODE ya tenía abierto este proyecto: sus pestañas son de ella.
    property bool _sesionAjena: false
    //: Ésta guarda la sesión de su proyecto; las demás ventanas en él, no (ver `ipc.sesionEnOtra`).
    readonly property bool sesionPropia: root.claveSesion !== "" && !root._sesionAjena
    //: Lo que enseña y si tiene algo dentro: `AnfitrionCode._destino` manda ahí lo que ya está
    //: abierto, y otro proyecto pedido desde fuera, a una ventana nueva si ésta está ocupada.
    readonly property string claveVentana: root._claveActual
    readonly property bool ocupada: !root._nothingOpen || openTabsModel.count > 0
    //: Hasta el primer encargo no: la ventana de reserva nace oculta y sin saber a qué va.
    property bool _sesionIniciada: false
    property bool _restaurando: false
    on_ClaveActualChanged: if (root._sesionIniciada) Qt.callLater(root.restaurarSesion)

    Timer {
        id: sesionTimer
        interval: 1500
        onTriggered: root._guardarSesion()
    }
    function _sesionCambio() {
        if (root.claveSesion && !root._restaurando) sesionTimer.restart();
    }
    Connections {
        // Con `count`: el panel de la pestaña activa puede nacer después de cambiar a ella.
        target: { editorRepeater.count; return root._activePane(); }
        ignoreUnknownSignals: true
        function onCurrentLineChanged() { root._sesionCambio(); }
        function onDesplazamientoChanged() { root._sesionCambio(); }
    }
    onFraccionDivisionChanged: root._sesionCambio()

    function restaurarSesion() {
        root._sesionIniciada = true;
        var clave = root._claveActual;
        if (clave === root.claveSesion) return;
        var soltada = root.sesionPropia ? root.claveSesion : "";
        if (root.claveSesion) root._guardarSesion();       // la de antes, con sus pestañas
        root.claveSesion = clave;
        root._sesionAjena = clave !== "" && ipc.sesionEnOtra(clave);
        if (soltada) ipc.sesionSoltada(soltada);           // otra ventana en ella pasa a guardarla
        if (clave === "" || root._sesionAjena) return;
        var sesion = app.sesionCode(clave);
        if (sesion.pestanas && sesion.pestanas.length > 0) root._restaurar(sesion);
        root._sesionCambio();
    }

    //: La dueña de esta sesión se cerró o se fue a otra (`ipc.sesionLibre`): desde ahora la
    //: guarda ésta, con SUS pestañas. Lo que queda es lo de la última ventana en cerrarse.
    function tomarSesion(clave) {
        if (clave !== root.claveSesion || !root._sesionAjena) return;
        root._sesionAjena = false;
        root._sesionCambio();
    }

    function _raizDeClave(clave) {
        if (clave.indexOf("folder:") === 0) return clave.slice(7);
        var nombre = clave.slice(8), lista = app.projects.details;
        for (var i = 0; i < lista.length; i++) if (lista[i].name === nombre) return lista[i].root;
        return "";
    }

    //: Sólo las pestañas de archivos de DENTRO: una de otro proyecto es de la sesión de aquél.
    function _guardarSesion() {
        sesionTimer.stop();
        var clave = root.claveSesion;
        if (!clave || root._sesionAjena) return;
        var raiz = root._raizDeClave(clave).replace(/\\/g, "/").replace(/\/+$/, "").toLowerCase();
        if (!raiz) return;
        var pestanas = [], nuevo = {};
        for (var i = 0; i < openTabsModel.count; i++) {
            if (openTabsModel.get(i).untitled) continue;
            var ruta = root._rutaDePestana(i);
            if (ruta.toLowerCase().indexOf(raiz + "/") !== 0) continue;
            var pane = root._pane(i);
            var e = pane ? pane.estadoSesion()
                         : (root._estadosSinVer[openTabsModel.get(i).path] || {linea: 1, col: 1, arriba: 1});
            nuevo[i] = pestanas.length;
            pestanas.push({ruta: ruta, grupo: root._grupoDe(i), linea: e.linea, col: e.col, arriba: e.arriba});
        }
        function en(i) { return nuevo[i] !== undefined ? nuevo[i] : -1; }
        app.guardarSesionCode(clave, {pestanas: pestanas, activa: en(root.currentIndex),
                                      visibles: [en(root._visibleDe(0)), root.dividido ? en(root._visibleDe(1)) : -1],
                                      division: root.fraccionDivision});
    }

    function _restaurar(sesion) {
        var vacia = openTabsModel.count === 0, lista = sesion.pestanas, indices = [], pendientes = [], k;
        root._restaurando = true;
        if (vacia) {
            // Lo que enseña cada mitad, antes de crear las pestañas: así sólo se leen ésas.
            var vista = ["", ""];
            for (var g = 0; g < 2; g++) {
                k = sesion.visibles[g];
                if (k >= 0 && k < lista.length) vista[g] = root._pathForTab(lista[k].ruta);
            }
            root._vistaDe = vista;
            root.fraccionDivision = sesion.division;
        }
        for (k = 0; k < lista.length; k++) {
            var t = lista[k], ya = root._tabIndexFor(t.ruta);
            if (ya >= 0) { indices.push(ya); continue; }
            var ruta = root._pathForTab(t.ruta);
            openTabsModel.append({path: ruta, fileRoot: root._currentFileRoot(), untitled: false,
                                  language: root._lenguajeDe(ruta), dirty: false, newline: "LF",
                                  encoding: "UTF-8", sangria: "Espacios: 4",
                                  grupo: vacia ? t.grupo : root.grupoFoco, diferida: true});
            indices.push(openTabsModel.count - 1);
            pendientes.push({indice: openTabsModel.count - 1, estado: t});
        }
        root._normalizarGrupos();
        if (vacia) root.currentIndex = indices[sesion.activa >= 0 ? sesion.activa : 0];
        root._restaurando = false;
        root._crearVisibles();
        // Los paneles nacen al final de este ciclo (ver `openFile`).
        Qt.callLater(function() {
            for (var j = 0; j < pendientes.length; j++) {
                var pane = root._pane(pendientes[j].indice);
                if (pane) pane.ponerEstadoSesion(pendientes[j].estado);
                else root._estadosSinVer[openTabsModel.get(pendientes[j].indice).path] = pendientes[j].estado;
            }
            if (vacia) root._enfocarActiva();
        });
    }

    //: Nada abierto: ni carpeta ni proyecto. El centro lo dice y ofrece abrir.
    readonly property bool _nothingOpen: root.standalone ? root.standaloneRoot === ""
                                                         : app.projects.current === ""

    // Lo que elige «CODE» en el arranque: la sesión de la última vez, sin
    // preguntar nada. Si ya no existe (proyecto olvidado, carpeta borrada),
    // el proyecto activo; si tampoco hay, el editor vacío con «Abrir carpeta…».
    function openLastSession() {
        var last = app.lastCodeSession();
        if (last.kind === "project" && app.projects.names.indexOf(last.value) >= 0
                && (app.projects.current === last.value || app.projects.open(last.value))) {
            root.openCurrentProject();
            return;
        }
        if (last.kind === "folder" && app.folderExists(last.value)) {
            root.standalone = true;
            root.standaloneRoot = last.value;
            sidebar.reload(true);
            root._present();
            return;
        }
        root.openCurrentProject();
    }

    // El botón CODE de ANÁLISIS, cuando YA hay un proyecto abierto: abre
    // ESE proyecto directamente —para tocar algo que se acaba de mirar en
    // el grafo—, no una carpeta cualquiera. `standalone` se queda en
    // `false` a propósito: así el árbol usa `Bridge.projectFiles()` (el
    // índice de verdad, con papel y color por archivo) en vez de
    // `Bridge.browseFolder()` (un recorrido en crudo), y el resto de CODE
    // —ir a definición, referencias, diagnósticos— funciona igual que
    // abriendo un archivo con doble clic desde el grafo.
    function openCurrentProject() {
        root.standalone = false;
        root._rememberSession();
        sidebar.reload(true);
        root._present();
    }

    //: La reserva, oculta: el árbol y las pestañas del proyecto ya abierto (la que se ve,
    //: leída), sin enseñar ni recordar nada. Volver a él es enseñar la ventana.
    function prepararReserva() {
        root.standalone = false;
        sidebar.reload(true);
        root.restaurarSesion();
        root.cargarMenus();
        root.precompilarLuego();
    }
    //: La barra de menús (`menusCarga`), ya con la ventana a la vista. De una vez y no repartida
    //: entre fotogramas: los `Repeater` de un menú creados así salen desordenados (Qt avisa
    //: «Cannot stack … before …»). En la reserva ya está hecha antes de enseñarse.
    function cargarMenus() {
        menusCarga.active = true;
    }

    //: Los diálogos que se dejaron para el primer uso, compilados ya de fondo (hilo de carga
    //: de Qt): la ventana no los espera al abrir y ellos no se hacen esperar al pedirlos.
    function precompilarDiferidos() {
        var diferidos = [paletaCode, confirmarCode, atajosDialog, destinoSqlPopup, tareasPopup];
        for (var i = 0; i < diferidos.length; i++) diferidos[i].precompilar();
    }
    Timer { id: precompilarTimer; interval: 1500; onTriggered: root.precompilarDiferidos() }
    function precompilarLuego() { precompilarTimer.restart(); }

    //: Si el encargo es otra cosa, esas pestañas (sin tocar) se cierran antes de atenderlo:
    //: una ventana recién abierta no mezcla las de dos proyectos.
    function soltarReserva() {
        if (!root.claveSesion) return;
        var todas = [];
        for (var i = openTabsModel.count - 1; i >= 0; i--) todas.push(i);
        root.claveSesion = "";
        root._doCloseTabs(todas);
    }

    // Cambiar a otro proyecto YA registrado, sin volver a ANÁLISIS —el
    // menú «Cambiar de proyecto» de la barra—. `app.projects.open()` es el
    // mismo puente que usa el desplegable de ANÁLISIS: cambia la sesión
    // entera, así que ANÁLISIS también pasa a ver este proyecto si se
    // vuelve ahí —una sola noción de «proyecto activo» en todo el
    // programa, no dos que se puedan desalinear—.
    function openProject(name) {
        // `projects.open()` da `false` si ya es el activo: elegirlo desde CODE
        // (estando en una carpeta suelta) no hacía nada.
        if (app.projects.current !== name && !app.projects.open(name)) {
            root.flash("No se ha podido abrir «" + name + "»");
            return;
        }
        root.openCurrentProject();
    }

    property bool autosaveEnabled: root._savedColors.autosave === "true"
    function toggleAutosave() {
        root.autosaveEnabled = !root.autosaveEnabled;
        root._saveColors();
    }

    // Perfil de PowerShell (oh-my-posh, Terminal-Icons…) en las terminales
    // nuevas. Encendido de fábrica: sólo se apaga si se guardó "false".
    property bool terminalProfile: root._savedColors.terminalProfile !== "false"
    function toggleTerminalProfile() {
        root.terminalProfile = !root.terminalProfile;
        root._saveColors();
    }

    // «usado en N archivos» junto a cada declaración (ver `EditorPane.lentes`). Encendido de fábrica.
    property bool mostrarUsos: root._savedColors.usos !== "false"
    function toggleUsos() {
        root.mostrarUsos = !root.mostrarUsos;
        root._saveColors();
    }

    // ── historia del archivo (ver `ui/historia.py`) ──────────────────────────
    // Una para toda la ventana: el panel enseña la del archivo activo y cada pestaña le pide
    // sus comparaciones y la autoría de su línea.
    HistoriaArchivo { id: historiaArchivo }
    //: Qué enseña la columna derecha: «esquema» o «historia» (DEPURACIÓN manda sobre las dos).
    property string panelDerecho: "esquema"
    readonly property bool _historiaVisible: root._esquemaALaVista && !root._panelDepuracion
                                             && root.panelDerecho === "historia"
    onPanelDerechoChanged: root._syncPanelWidths()
    function verPanelDerecho(cual) {
        root.panelDerecho = cual;
        root.outlineOpen = true;
    }
    function toggleHistoria() {
        if (root._historiaVisible) root.outlineOpen = false;
        else root.verPanelDerecho("historia");
    }
    //: Guardada por commit de HEAD en `HistoriaArchivo`: volver a un archivo no relanza git.
    function _cargarHistoria() {
        if (root._historiaVisible && root.rutaDisco) historiaArchivo.cargar(root.rutaDisco, false);
    }
    on_HistoriaVisibleChanged: root._cargarHistoria()
    onRutaDiscoChanged: { root._cargarHistoria(); root._pedirSimbolos(); }
    //: La autoría de una línea abre su commit: el panel, y las diferencias en esa misma línea.
    function verCommit(commit, linea) {
        var p = root._activePane();
        if (!p || !commit) return;
        root.verPanelDerecho("historia");
        p.abrirComparacion(commit, "commit", linea);
        historiaPanel.mostrar(commit.hash);
    }
    //: La función del cursor, para «ƒ nombre» en el panel: {nombre, linea} (sin títulos de Markdown).
    readonly property var _funcionActual: {
        var ruta = root._rutaSimbolos;
        if (!ruta.length) return null;
        var s = ruta[ruta.length - 1];
        if (/^título/.test(s.kind || "")) return null;
        return {nombre: root.partesDeSimbolo(s).nombre, linea: s.symbolLine !== undefined ? s.symbolLine : s.line};
    }
    //: Quién escribió la línea del cursor, al final de ella. Encendido de fábrica.
    property bool mostrarAutoria: root._savedColors.autoria !== "false"
    function toggleAutoria() {
        root.mostrarAutoria = !root.mostrarAutoria;
        root._saveColors();
    }
    //: Las órdenes de edición van a la pestaña sólo si se está editando: con una comparación
    //: delante, Ctrl+D o F2 tocarían el texto de debajo sin que se viera.
    function _paneEditable() {
        var p = root._activePane();
        return p && !p.comparando ? p : null;
    }
    //: Sube con cada reindexado: lo que sale del índice (quién depende del archivo) se vuelve a pedir.
    property int _reindexados: 0
    Connections {
        target: app.projects
        function onSilentlyReindexed() { root._reindexados++; sidebar.reload(true); root._pedirSimbolos(); }
        function onIndexed() { root._reindexados++; }
        function onOpened() { root._reindexados++; }
    }

    // El árbol siempre da rutas de CARPETA relativas a su propia raíz —
    // incluso en modo standalone, donde los ARCHIVOS sí llegan absolutos
    // (ver `Bridge.browseFolder`, que pone `path` absoluto pero `folder`
    // relativo)—: para crear algo DENTRO de una carpeta del árbol hay que
    // completarla contra la raíz que toque antes de pedírselo al bridge.
    function _targetFolder(treeFolderPath) {
        if (!treeFolderPath) return root.standalone ? root.standaloneRoot : "";
        return root.standalone ? root.standaloneRoot + "/" + treeFolderPath : treeFolderPath;
    }

    //: La carpeta del árbol ("" = raíz) de la fila elegida: ella misma, o la del archivo.
    function _carpetaElegida() {
        var filas = tree.model || [];
        var i = sidebar._indiceDe(sidebar.elegida);
        if (i < 0) return "";
        var f = filas[i];
        if (f.isFolder) return f.path;
        return (!f.folder || f.folder === "(raíz)") ? "" : f.folder;
    }

    //: Nuevo archivo o carpeta: la ubicación parte de lo elegido en el árbol, pero se puede
    //: escribir otra (relativa a lo abierto o absoluta, con sugerencias) o elegirla con «Examinar».
    function nuevaEntrada(modo, carpetaArbol) {
        if (carpetaArbol === undefined) carpetaArbol = root._carpetaElegida();
        newEntryDialog.mode = modo;
        newEntryDialog.base = root._openFolderPath();
        newEntryDialog.ubicacionInicial = carpetaArbol;
        newEntryDialog.open();
    }

    // La ruta absoluta de una carpeta del árbol, para mandarla a la
    // terminal —a diferencia de `_targetFolder()`, que a propósito deja
    // las de modo proyecto SIN completar porque el bridge de crear
    // archivo/carpeta ya sabe resolverlas contra la raíz del proyecto por
    // su cuenta; una shell de verdad no—.
    function _absoluteFolder(treeFolderPath) {
        var base = root.standalone ? root.standaloneRoot : root._projectRoot();
        return treeFolderPath ? base + "/" + treeFolderPath : base;
    }

    // Una terminal más, en el panel de abajo —abriéndolo si estaba plegado—.
    // Se añade ANTES de abrir el panel: al abrirse, el panel crea una por su
    // cuenta si no hay ninguna, y saldrían dos.
    function newTerminal(folder) {
        root._terminal().newTerminal(folder);
        root.terminalOpen = true;
    }

    //: PUERTOS, dentro del dock de la terminal: compartir un puerto con un enlace de internet.
    //: Se cambia de vista antes de abrir el panel, para que no se enfoque la terminal por un instante.
    function mostrarPuertos(puerto) {
        var dock = root._terminal();
        dock.ensureOne();
        dock.mostrarPuertos(puerto || 0);
        root.terminalOpen = true;
    }

    // "Abrir terminal aquí", del árbol: una terminal NUEVA que arranca en esa
    // carpeta —para un archivo, la que lo contiene—, sin tocar lo que corre
    // en las que ya había. Ruta ABSOLUTA siempre.
    function openTerminalAt(treePath, isFolder) {
        var absoluteFolder;
        if (root.standalone && !isFolder) {
            // En standalone los ARCHIVOS del árbol ya llegan con ruta
            // absoluta (`Bridge.browseFolder`) — a diferencia de las
            // carpetas, que son relativas incluso en este modo.
            var parts = treePath.split("/");
            parts.pop();
            absoluteFolder = parts.join("/");
        } else {
            var folderPath = isFolder ? treePath : treePath.split("/").slice(0, -1).join("/");
            absoluteFolder = root._absoluteFolder(folderPath);
        }
        root.newTerminal(absoluteFolder);
    }

    // Comandos de un clic para lo que se repite todos los días —"más
    // funciones, escalable", pedido tal cual—. A propósito sólo de
    // sólo-lectura y universales (`git`, nada de `chimera.py`): CODE
    // puede tener abierto CUALQUIER proyecto, no sólo este, así que nada
    // de aquí puede asumir de qué carpeta se trata. Añadir uno nuevo es
    // añadir una fila a esta lista, nada más.
    readonly property var _quickCommands: [
        { label: "git status", command: "git status" },
        { label: "git diff", command: "git diff" },
        { label: "git log  (últimos 10)", command: "git log --oneline -10" },
    ]

    // En la terminal activa: con varias abiertas, la que se tocó la última.
    function runQuickCommand(command) {
        root.terminalOpen = true;
        var terminal = root._terminal(); terminal.runCommandIn(command, terminal.cwd);
    }

    //: Por la ruta en DISCO: la misma ruta relativa en dos proyectos son dos archivos, y un
    //: archivo de otro proyecto (de F12 o de un renombrado) no abre una segunda pestaña.
    function _tabIndexFor(filePath) {
        var buscada = root._rutaEnDisco(filePath).toLowerCase();
        for (var i = 0; i < openTabsModel.count; i++)
            if (root._rutaDePestana(i).toLowerCase() === buscada) return i;
        return -1;
    }
    function _rutaEnDisco(filePath) {
        var p = filePath.replace(/\\/g, "/");
        if (/^([A-Za-z]:\/|\/)/.test(p)) return p;
        var raiz = root._currentFileRoot().replace(/\\/g, "/");
        return raiz ? raiz + "/" + p : p;
    }

    function _currentFileRoot() { return root.standalone ? "" : root._projectRoot(); }

    // ── renombrados hechos fuera (el launcher) ──────────────────────────────
    //: `ruta` es `de` o está dentro: la misma bajo `a`. Si no, "". Sin mayúsculas (Windows).
    function _bajo(ruta, de, a) {
        var r = ruta.replace(/\\/g, "/").replace(/\/+$/, "");
        var d = de.replace(/\\/g, "/").replace(/\/+$/, "");
        if (r.toLowerCase() === d.toLowerCase()) return a.replace(/\\/g, "/");
        if (r.toLowerCase().indexOf(d.toLowerCase() + "/") === 0) return a.replace(/\\/g, "/") + r.slice(d.length);
        return "";
    }
    //: Un archivo o carpeta cambió de nombre en disco: las pestañas de dentro
    //: siguen abiertas con la ruta nueva (sin releer: el contenido es el mismo).
    function rutaMovida(de, a) {
        var tocadas = 0;
        for (var i = 0; i < openTabsModel.count; i++) {
            var t = openTabsModel.get(i);
            if (t.untitled) continue;
            var raiz = (t.fileRoot || "").replace(/\\/g, "/");
            var raizNueva = raiz ? root._bajo(raiz, de, a) : "";
            if (raizNueva) {                     // se movió la raíz entera: lo relativo vale igual
                openTabsModel.setProperty(i, "fileRoot", raizNueva);
                tocadas++;
                continue;
            }
            var absoluta = raiz && !/^([A-Za-z]:[\\/]|[\\/])/.test(t.path) ? raiz + "/" + t.path : t.path;
            var nueva = root._bajo(absoluta, de, a);
            if (!nueva) continue;
            var ruta = raiz && nueva.toLowerCase().indexOf(raiz.toLowerCase() + "/") === 0 ? nueva.slice(raiz.length + 1) : nueva;
            openTabsModel.setProperty(i, "path", ruta);
            openTabsModel.setProperty(i, "language", app.languageForPath(nueva));
            tocadas++;
        }
        var carpeta = root.standaloneRoot ? root._bajo(root.standaloneRoot, de, a) : "";
        if (carpeta) {
            root.standaloneRoot = carpeta;
            root._rememberSession();
        }
        if (tocadas > 0 || carpeta) {
            sidebar.reload();
            root.refreshGit(true);
        }
    }
    function proyectoMovido(m) {
        var eraActual = !root.standalone && app.projects.current === m.viejo;
        app.projects.movido(m.viejo, m.nuevo);
        var movida = !!m.raizVieja && !!m.raizNueva
                     && m.raizVieja.replace(/\\/g, "/").toLowerCase() !== m.raizNueva.replace(/\\/g, "/").toLowerCase();
        if (movida)
            root.rutaMovida(m.raizVieja, m.raizNueva);
        else if (!root.standalone)
            sidebar.reload();
        if (eraActual) {
            root._rememberSession();
            if (m.viejo !== m.nuevo) root.flash("«" + m.viejo + "» ahora se llama «" + m.nuevo + "»");
        }
    }

    //: La ruta de verdad de una fila del árbol: las carpetas (y los archivos de
    //: un proyecto) van relativas a lo abierto; los de una carpeta suelta, absolutas.
    function _rutaDeFila(ruta) {
        if (/^([A-Za-z]:[\\/]|[\\/])/.test(ruta)) return ruta.replace(/\\/g, "/");
        return root._openFolderPath() + (ruta ? "/" + ruta : "");
    }
    //: La ruta absoluta del archivo de una pestaña (las de un proyecto van relativas a su raíz).
    function _rutaDePestana(indice) {
        var t = openTabsModel.get(indice);
        var raiz = (t.fileRoot || "").replace(/\\/g, "/");
        return raiz && !/^([A-Za-z]:[\\/]|[\\/])/.test(t.path) ? raiz + "/" + t.path : t.path.replace(/\\/g, "/");
    }
    function copiarRutaDeFila(ruta, relativa) {
        var absoluta = root._rutaDeFila(ruta);
        var base = root._openFolderPath();
        var texto = relativa && absoluta.toLowerCase().indexOf(base.toLowerCase() + "/") === 0
                    ? absoluta.slice(base.length + 1) : absoluta;
        if (Qt.platform.os === "windows") texto = texto.replace(/\//g, "\\");
        app.copyText(texto);
        root.flash((relativa ? "Ruta relativa copiada: " : "Ruta copiada: ") + texto);
    }

    // Tras un renombrado que tocó `filePath`: si hay una pestaña abierta
    // con ese archivo, releerla del disco — si no, se quedaría enseñando
    // el nombre viejo hasta que alguien la cerrara y volviera a abrirla,
    // como si el renombrado no hubiera pasado por ahí. `renameDialog` ya
    // se negó a renombrar si esa pestaña tenía cambios sin guardar, así
    // que aquí siempre está limpia: no hay nada que perder al releerla.
    function _reloadIfOpen(filePath) {
        var idx = root._tabIndexFor(filePath);
        if (idx < 0) return;
        var pane = root._pane(idx);
        if (pane) pane.reload();
    }

    // Abrir un archivo YA NO puede perder trabajo de otro: cada uno vive en
    // su propia pestaña. Si ya está abierto, sólo se cambia a ella —ni se
    // relee ni se pierde el sitio por donde se iba—.
    //
    // `line`, opcional: para «ir a definición»/«buscar referencias» sobre un
    // archivo que aún no estaba abierto —si ya lo estaba, `_tabIndexFor` lo
    // encuentra igual y el salto de línea llega abajo lo mismo—.
    //: `grupo`, opcional: la mitad donde abrirla (por omisión, la del foco).
    //: `enArbol`: abierto con un clic en el árbol; el teclado se queda ahí (↑↓, Supr…) y lo que se
    //: escriba pasa al editor (ver `sidebar.teclaArbol`).
    function openFile(filePath, line, grupo, enArbol) {
        var existing = root._tabIndexFor(filePath);
        if (existing >= 0) {
            root.currentIndex = existing;
        } else {
            openTabsModel.append({path: filePath, fileRoot: root._currentFileRoot(),
                                  untitled: false, language: root._lenguajeDe(filePath), dirty: false,
                                  newline: "LF", encoding: "UTF-8", sangria: "Espacios: 4",
                                  grupo: grupo === undefined ? root.grupoFoco : grupo,
                                  diferida: false});
            root.currentIndex = openTabsModel.count - 1;
        }
        root._rememberSession();
        // El árbol lateral es una foto propia (ver `Bridge.projectFiles`) que
        // nadie más refresca por su cuenta: sin esto, abrir el editor por
        // primera vez lo dejaba vacío. Sólo si está vacío: re-recorrer la
        // carpeta en CADA archivo abierto costaba ~0,2 s en un proyecto grande.
        if (sidebar._all.length === 0) sidebar.reload(true);
        // Maximizada de fábrica, pedido tal cual: `_present()` le da el tamaño
        // ANTES de mostrarla, sin parpadeo del tamaño pequeño de por medio.
        root._present();
        // Un paso más tarde: el `EditorPane` de una pestaña recién creada
        // no existe todavía en este mismo instante —el `Repeater` lo crea
        // al final del ciclo actual—, así que pedirle el foco —o saltar de
        // línea— ahora mismo no encontraría a nadie.
        Qt.callLater(function() {
            var pane = root._activePane();
            if (!pane) return;
            if (enArbol) arbolTeclas.forceActiveFocus();
            else pane.focusEditor();
            if (line) pane.jumpTo(line);
        });
    }

    //: Un .md no está en el índice: su lenguaje sale de la extensión.
    function _lenguajeDe(filePath) {
        return root.standalone ? app.languageForPath(filePath)
                               : (app.fileInfo(filePath).lang || app.languageForPath(filePath));
    }

    //: La marca «sin guardar» sólo dice que se tocó el texto: se escribió y se borró lo mismo,
    //: se deshizo, o quedó de una pestaña rehecha. Antes de preguntar por ella, se compara con
    //: su archivo; si guardarla no cambiaría nada, se desmarca y no hay aviso.
    function _confirmarSucias(indices) {
        for (var k = 0; k < indices.length; k++) {
            var i = indices[k];
            if (i < 0 || i >= openTabsModel.count || !openTabsModel.get(i).dirty) continue;
            var pane = root._pane(i);
            if (!pane || pane.esImagen || pane.loadError) continue;
            // Sin leer, nadie ha podido escribir en ella (y guardarla dejaría el archivo vacío).
            var igual = !pane._leida
                     || (pane.untitled ? pane.text === ""
                                       : app.igualQueEnDisco(pane.diskPath, pane.text, pane.newline, pane.encoding));
            if (!igual) continue;
            pane.dirty = false;
            openTabsModel.setProperty(i, "dirty", false);
        }
    }

    function closeTab(index) {
        if (index < 0 || index >= openTabsModel.count) return;
        root._confirmarSucias([index]);
        if (openTabsModel.get(index).dirty) {
            root._pendingAction = {type: "tab", index: index};
            confirmDialog.open();
            return;
        }
        root._doCloseTab(index);
    }

    //: Cerrar varias de una vez (clic derecho en una pestaña): las que tengan
    //: cambios se preguntan UNA vez, no una por pestaña.
    function closeTabs(indices) {
        var lista = indices.filter(function(i) { return i >= 0 && i < openTabsModel.count; })
                           .sort(function(a, b) { return b - a; });
        if (lista.length === 0) return;
        root._confirmarSucias(lista);
        var sucias = lista.filter(function(i) { return openTabsModel.get(i).dirty; }).length;
        if (sucias > 0) {
            root._pendingAction = {type: "tabs", indices: lista, dirty: sucias};
            confirmDialog.open();
            return;
        }
        root._doCloseTabs(lista);
    }
    function _indicesDe(filtro) {
        var salida = [];
        for (var i = 0; i < openTabsModel.count; i++) if (filtro(i)) salida.push(i);
        return salida;
    }
    function closeAllTabs() { root.closeTabs(root._indicesDe(function() { return true; })); }
    function closeOtherTabs(index) { root.closeTabs(root._indicesDe(function(i) { return i !== index; })); }
    function closeTabsToRight(index) { root.closeTabs(root._indicesDe(function(i) { return i > index; })); }
    function closeSavedTabs() { root.closeTabs(root._indicesDe(function(i) { return !openTabsModel.get(i).dirty; })); }
    //: De la última a la primera: cerrar una no mueve las que quedan por cerrar.
    function _doCloseTabs(lista) {
        for (var k = 0; k < lista.length; k++) root._doCloseTab(lista[k]);
    }
    //: «Guardar y cerrar»: guarda las que tienen ruta; las «Sin título» se quedan
    //: abiertas (necesitan «Guardar como») y también las que no se pudieron guardar.
    function _guardarYCerrar(lista) {
        var cerrar = [], quedan = 0;
        for (var k = 0; k < lista.length; k++) {
            var pane = root._pane(lista[k]);
            if (pane && pane.dirty) {
                if (pane.untitled) { quedan++; continue; }
                var escrito = pane.escribir("", true);
                if (!escrito.ok) {
                    errorNote.text = "No se ha podido guardar " + pane.path + ": " + escrito.error;
                    quedan++;
                    continue;
                }
                pane.dirty = false;
                pane.diskStamp = escrito.stamp || "";
                pane.diskConflict = false;
            }
            cerrar.push(lista[k]);
        }
        root._doCloseTabs(cerrar);
        root.refreshGit(true);
        if (quedan > 0)
            root.flash(quedan === 1 ? "Una pestaña sigue abierta: sin título o no se pudo guardar"
                                    : quedan + " pestañas siguen abiertas: sin título o no se pudieron guardar");
    }

    function _doCloseTab(index) {
        var wasCurrent = index === root.currentIndex;
        var closing = openTabsModel.get(index);
        if (!closing.untitled) {
            // Lista NUEVA y no `push` sobre la misma: reasignar el mismo
            // array no avisa a QML y «Reabrir editor cerrado» seguía apagado.
            root._closedTabs = root._closedTabs.concat([{path: closing.path,
                                                          fileRoot: closing.fileRoot || ""}]).slice(-20);
        }
        var grupo = closing.grupo || 0;
        openTabsModel.remove(index);
        root._normalizarGrupos();
        if (openTabsModel.count === 0) { root.currentIndex = -1; return; }
        if (index < root.currentIndex) {
            root.currentIndex -= 1;
        } else if (root.currentIndex >= openTabsModel.count) {
            root.currentIndex = openTabsModel.count - 1;
        }
        // Con el editor dividido, cerrar la del foco deja el foco en SU mitad (la vecina de
        // allí), no en la fila que ocupó el hueco, que puede ser de la otra.
        if (wasCurrent && root.dividido && root._grupoDe(root.currentIndex) !== grupo) {
            var mismas = root._indicesDe(function(i) { return root._grupoDe(i) === grupo; });
            if (mismas.length > 0) {
                var cerca = mismas.filter(function(i) { return i < index; });
                root.currentIndex = cerca.length > 0 ? cerca[cerca.length - 1] : mismas[0];
            }
        }
        // si `wasCurrent` y no era la última, `currentIndex` no se toca:
        // la fila que ocupó el hueco es la que hay que ver ahora, y ya es
        // ese mismo número.
        if (wasCurrent) Qt.callLater(function() {
            var pane = root._activePane();
            if (pane) pane.focusEditor();
        });
    }

    // Cerrar la ventana con pestañas sucias pregunta una vez por todas, no
    // una por pestaña: alguien con cinco archivos tocados no quiere
    // confirmar cinco veces seguidas para salir.
    function _dirtyCount() {
        var n = 0;
        for (var i = 0; i < openTabsModel.count; i++) if (openTabsModel.get(i).dirty) n++;
        return n;
    }
    //: Las de verdad sin guardar, tras compararlas con su archivo (ver `_confirmarSucias`).
    function _sinGuardarDeVerdad() {
        root._confirmarSucias(root._indicesDe(function() { return true; }));
        return root._dirtyCount();
    }

    // ── Archivo ──────────────────────────────────────────────────────────────
    property int _untitledCounter: 0
    //: [{path, fileRoot}] de las pestañas cerradas, para «Reabrir editor cerrado».
    property var _closedTabs: []
    property var _recents: []
    //: «Salir»: cerrar esta ventana y, si se cierra de verdad, el programa.
    property bool _quitAfterClose: false

    function newUntitled() {
        root._untitledCounter += 1;
        openTabsModel.append({path: "Sin título-" + root._untitledCounter, fileRoot: "",
                              untitled: true, language: "", dirty: false, newline: "LF",
                              encoding: "UTF-8", sangria: "Espacios: 4",
                              grupo: root.grupoFoco, diferida: false});
        root.currentIndex = openTabsModel.count - 1;
        root._present();
        Qt.callLater(function() { var p = root._activePane(); if (p) p.focusEditor(); });
    }

    function _newEntry(mode) { root.nuevaEntrada(mode); }

    function _openFolderPath() {
        var base = root.standalone ? root.standaloneRoot : root._projectRoot();
        return base.replace(/\\/g, "/").replace(/\/+$/, "");
    }

    // Dentro del proyecto abierto, ruta relativa: así el archivo va con su
    // índice (esquema, ir a definición). Fuera, absoluta.
    function _pathForTab(absolutePath) {
        var abs = absolutePath.replace(/\\/g, "/");
        if (!root.standalone) {
            var base = root._openFolderPath();
            if (base && abs.toLowerCase().indexOf(base.toLowerCase() + "/") === 0)
                return abs.slice(base.length + 1);
        }
        return abs;
    }

    function showOpenFile() {
        var folder = root._openFolderPath();
        if (folder) openFileDialog.currentFolder = "file:///" + folder;
        openFileDialog.open();
    }

    function openRecent(entry) {
        if (entry.kind === "project") root.openProject(entry.value);
        else root.openStandalone(entry.value);
    }

    function save() {
        var pane = root._activePane();
        if (pane && pane.untitled) { root.saveAs(); return; }
        root._saveActive();
    }

    function saveAs(index) {
        if (index === undefined) index = root.currentIndex;
        var pane = root._pane(index);
        if (!pane || pane.esImagen) return;
        var folder = pane.untitled ? root._openFolderPath()
            : pane.diskPath.replace(/\\/g, "/").split("/").slice(0, -1).join("/");
        var name = pane.untitled ? pane.path + ".txt" : pane.path.split("/").pop();
        saveAsDialog.tabIndex = index;
        if (folder) saveAsDialog.currentFolder = "file:///" + folder;
        saveAsDialog.selectedFile = "file:///" + (folder ? folder + "/" : "") + name;
        saveAsDialog.open();
    }

    function _saveAsTo(index, absolutePath) {
        var pane = root._pane(index);
        if (!pane || !absolutePath) return;
        if (pane.cargando) { root.flash("Termina de abrirse en un momento: guárdalo entonces"); return; }
        pane.asegurarLeida();               // una restaurada sin mirar aún guardaría un archivo vacío
        // Un archivo nuevo toma los saltos y la codificación de su .editorconfig; uno que ya existía, los suyos.
        if (pane.untitled) pane.tomarReglasDeArchivoNuevo(absolutePath);
        var result = pane.escribir(absolutePath, true);
        if (!result.ok) { errorNote.text = "No se ha podido guardar: " + result.error; return; }
        var shown = root._pathForTab(absolutePath);
        openTabsModel.setProperty(index, "path", shown);
        openTabsModel.setProperty(index, "fileRoot", root._currentFileRoot());
        openTabsModel.setProperty(index, "untitled", false);
        openTabsModel.setProperty(index, "language", app.languageForPath(shown));
        pane.dirty = false;
        pane.diskStamp = result.stamp || "";
        pane.diskConflict = false;
        pane.estrenarRuta();                // las reglas de SU carpeta, ya con la ruta puesta
        root._rememberSession();
        sidebar.reload();
        root.refreshGit(true);
        root.flash(root._conNotas("Guardado como " + shown.split("/").pop(), result));
        pieGuardado.destello();
    }
    //: «Guardado» y, si al guardar se arregló algo (espacios del final, otra codificación), el qué.
    function _conNotas(frase, resultado) {
        return resultado.notas && resultado.notas.length > 0 ? frase + "  ·  " + resultado.notas.join("  ·  ") : frase;
    }

    // Las sin título se quedan: cada una necesita su ruta (Guardar como).
    function saveAll() {
        var saved = 0, pending = 0;
        for (var i = 0; i < openTabsModel.count; i++) {
            var pane = root._pane(i);
            if (!pane || !pane.dirty) continue;
            if (pane.untitled) { pending++; continue; }
            var result = pane.escribir("", true);
            if (!result.ok) {
                errorNote.text = "No se ha podido guardar " + pane.path + ": " + result.error;
                continue;
            }
            pane.dirty = false;
            pane.diskStamp = result.stamp || "";
            pane.diskConflict = false;
            pane.refreshDiagnostics();
            buscarPanel.motor.tocar(pane.diskPath);
            saved++;
        }
        if (saved > 0) root.refreshGit(true);
        root.flash(saved + (saved === 1 ? " archivo guardado" : " archivos guardados")
                   + (pending ? "  ·  " + pending + " sin título sin guardar" : ""));
    }

    function revertFile() {
        var pane = root._activePane();
        if (!pane || pane.untitled) return;
        pane.reload();
        root.flash("Revertido a lo que hay en disco");
    }

    function reopenClosedTab() {
        if (root._closedTabs.length === 0) return;
        var tab = root._closedTabs[root._closedTabs.length - 1];
        root._closedTabs = root._closedTabs.slice(0, -1);
        var sameRoot = (tab.fileRoot || "") === root._currentFileRoot()
                       || /^([A-Za-z]:[\\/]|[\\/])/.test(tab.path);
        root.openFile(sameRoot ? tab.path : tab.fileRoot + "/" + tab.path);
    }

    function closeFolder() {
        if (root._sinGuardarDeVerdad() > 0) {
            root._pendingAction = {type: "closeFolder"};
            confirmDialog.open();
            return;
        }
        root._doCloseFolder();
    }

    function _doCloseFolder() {
        // Antes de cerrar sus pestañas: al volver a abrir la carpeta, vuelven.
        root._guardarSesion();
        var soltada = root.sesionPropia ? root.claveSesion : "";
        root.claveSesion = "";
        if (soltada) ipc.sesionSoltada(soltada);
        while (openTabsModel.count > 0) root._doCloseTab(openTabsModel.count - 1);
        root.standalone = true;
        root.standaloneRoot = "";
        app.setLastCodeSession("", "");
        sidebar.reload();
    }

    // «Ver en ANÁLISIS»: el archivo actual en el grafo de su proyecto (la
    // otra app, por `ipc`); en una carpeta suelta sólo la trae al frente.
    function openInAnalysis() {
        var tab = root.currentIndex >= 0 && root.currentIndex < openTabsModel.count
                  ? openTabsModel.get(root.currentIndex) : null;
        if (root.standalone || !app.projects.current) {
            ipc.send("analysis", { cmd: "focus" });
            return;
        }
        var message = { cmd: "selectFile", project: app.projects.current, path: "" };
        if (tab && !tab.untitled && (tab.fileRoot || "") === root._projectRoot()) message.path = tab.path;
        ipc.send("analysis", message);
    }

    function exitApp() {
        root._quitAfterClose = true;
        root.close();
    }

    function requestClose() {
        if (root._sinGuardarDeVerdad() > 0) {
            root._pendingAction = {type: "window"};
            confirmDialog.open();
            return;
        }
        root.close();
    }

    function _saveActive() {
        var pane = root._activePane();
        if (!pane || pane.esImagen || pane.cargando) return;
        var result = pane.escribir("", true);
        if (result.ok) {
            pane.dirty = false;
            // La huella de lo que acaba de quedar en disco: sin esto, el
            // propio guardado se vería a la vuelta como «alguien tocó el
            // archivo por fuera».
            pane.diskStamp = result.stamp || "";
            pane.diskConflict = false;
            pane.refreshDiagnostics();
            root.refreshGit(true);
            buscarPanel.motor.tocar(pane.diskPath);
            root._pedirSimbolos();
            root.flash(root._conNotas("Guardado", result));
            pieGuardado.destello();
        } else {
            errorNote.text = "No se ha podido guardar: " + result.error;
        }
    }

    function openColorsDialog() { colorsDialog.open(); }

    function jumpTo(line) {
        var pane = root._activePane();
        if (pane) pane.jumpTo(line);
    }

    onClosing: function(closeEvent) {
        if (root._sinGuardarDeVerdad() > 0) {
            closeEvent.accepted = false;
            root._pendingAction = {type: "window"};
            confirmDialog.open();
            return;
        }
        // Si la dueña ya no está (y no le pasó el relevo), la guarda ésta: es la última en ella.
        if (root._sesionAjena && !ipc.sesionEnOtra(root.claveSesion)) root._sesionAjena = false;
        root._guardarSesion();
        // `close()` sólo OCULTA esta ventana —es un `Item` fijo de
        // Main.qml, no algo creado con `Qt.createComponent`— así que
        // `Component.onDestruction` no llega a dispararse hasta que se
        // cierra el programa entero. La consola es un proceso de verdad
        // aparte: si no se avisa aquí mismo, al cerrar el editor se queda
        // una `cmd.exe` huérfana corriendo de fondo indefinidamente.
        if (terminalCarga.item) terminalCarga.item.closeAll();
        // Y se cierra el panel con ella: si se queda «abierto» de nombre
        // con el proceso ya muerto, la próxima vez que se abra el editor
        // se ve una terminal muerta en vez de volver a arrancar sola.
        root.terminalOpen = false;
        root.closed();
        if (root._quitAfterClose) ipc.cerrarTodas();
        // Lo que abre CODE la próxima vez (y su reserva) es lo de la última ventana en cerrarse;
        // con «Salir», ésta: las demás se acaban de cerrar en la línea de arriba.
        root._rememberSession();
    }

    //: La terminal, creada ahora si aún no lo estaba (ver `terminalCarga`).
    function _terminal() {
        terminalCarga.active = true;
        return terminalCarga.item;
    }

    function _projectRoot() {
        var name = app.projects.current;
        var list = app.projects.details;
        for (var i = 0; i < list.length; i++) {
            if (list[i].name === name) return list[i].root;
        }
        return "";
    }

    // Cerrar un panel de `SplitView` no es asignar su ancho una vez: sólo
    // `preferredWidth` no mueve nada pasado el primer layout —el mismo
    // motivo que ya llevó a la ventana principal a este mismo truco con su
    // panel de archivos—. Lo que de verdad lo mueve es forzar mínimo Y
    // máximo al MISMO valor exacto (sin margen que negociar), y sólo
    // DESPUÉS, un instante más tarde, soltar el máximo para que se pueda
    // volver a arrastrar con libertad si se reabre.  Sin `Component.
    // onCompleted`: en una ventana que arranca oculta —ésta— disparaba
    // antes de que el `SplitView` de dentro existiera de verdad, y la
    // ventana entera dejaba de aparecer, sin un solo error por consola.
    function _syncPanelWidths() {
        var sw = root._izquierdaVisible ? root._sidebarAncho : 0;
        columnaIzquierda.SplitView.minimumWidth = sw;
        columnaIzquierda.SplitView.maximumWidth = sw;
        var ow = root._derechaVisible ? root._outlineAncho : 0;
        columnaDerecha.SplitView.minimumWidth = ow;
        columnaDerecha.SplitView.maximumWidth = ow;
        var th = root._terminalDentro ? 260 : 0;
        huecoTerminal.SplitView.minimumHeight = th;
        huecoTerminal.SplitView.maximumHeight = th;
        if (root.terminalOpen) root._terminal().ensureOne();
        var rh = root._resultadosDentro ? 220 : 0;
        huecoResultados.SplitView.minimumHeight = rh;
        huecoResultados.SplitView.maximumHeight = rh;
        panelBoundsTimer.restart();
    }
    on_IzquierdaVisibleChanged: _syncPanelWidths()
    on_PestanaIzquierdaChanged: _syncPanelWidths()
    on_DerechaVisibleChanged: _syncPanelWidths()
    on_TerminalDentroChanged: _syncPanelWidths()
    on_ResultadosDentroChanged: _syncPanelWidths()
    onTerminalOpenChanged: {
        if (root.modoMini && root.terminalOpen && !root.suelto("terminal")) root.soltarPanel("terminal");
        _syncPanelWidths();
        if (root.terminalOpen) {
            root._terminal().focusInput();
            if (root.suelto("terminal")) Qt.callLater(function() { ventanaTerminal.requestActivate(); });
        }
    }

    Timer {
        id: panelBoundsTimer
        interval: 30
        onTriggered: {
            columnaIzquierda.SplitView.minimumWidth = root._izquierdaVisible ? 170 : 0;
            columnaIzquierda.SplitView.maximumWidth = root._izquierdaVisible ? 100000 : 0;
            columnaDerecha.SplitView.minimumWidth = root._derechaVisible ? 160 : 0;
            columnaDerecha.SplitView.maximumWidth = root._derechaVisible ? 100000 : 0;
            huecoTerminal.SplitView.minimumHeight = root._terminalDentro ? 150 : 0;
            huecoTerminal.SplitView.maximumHeight = root._terminalDentro ? 100000 : 0;
            huecoResultados.SplitView.minimumHeight = root._resultadosDentro ? 120 : 0;
            huecoResultados.SplitView.maximumHeight = root._resultadosDentro ? 100000 : 0;
        }
    }

    // `theme.accent` es el string plano que llega de Python ("#E8B339"), no
    // un `color` de QML: leer `theme.accent.r` a pelo da `undefined` y el
    // resaltado sale negro sobre negro, invisible sobre este fondo. Una
    // propiedad declarada `color` fuerza la conversión de verdad al
    // asignarla; de ahí en adelante `.r/.g/.b` son números reales.
    property color accentColor: theme.accent

    //: Cuántos avisos tiene el archivo abierto.  Sale de la pestaña activa,
    //: que ya los pide al índice para pintarlos en su margen.
    readonly property int _fileProblems: {
        var pane = root._activePane();
        return pane && pane.diagnostics ? pane.diagnostics.length : 0;
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // ── la barra de título: la de Windows y la cabecera, en una ──────────
        Rectangle {
            id: titleBar
            visible: !root.modoMini
            Layout.fillWidth: true
            Layout.preferredHeight: root.modoMini ? 0 : root._titleHeight
            color: theme.background

            AsaVentana { ventana: root }

            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }

            Row {
                id: titleLeft
                anchors.left: parent.left
                anchors.leftMargin: 10
                anchors.verticalCenter: parent.verticalCenter
                spacing: 6

                Image {
                    source: Qt.resolvedUrl("../../../icon/chimera-sello.png")
                    width: 16
                    height: 16
                    sourceSize.width: 16 * Screen.devicePixelRatio
                    sourceSize.height: 16 * Screen.devicePixelRatio
                    anchors.verticalCenter: parent.verticalCenter
                    fillMode: Image.PreserveAspectFit
                    smooth: true
                    mipmap: true
                }

                // La barra de menús va en `MenusCode.qml` y se crea tras el primer fotograma
                // (`cargarMenus`): la ventana no espera a sus ~2.000 objetos.
                Loader {
                    id: menusCarga
                    anchors.verticalCenter: parent.verticalCenter
                    active: false
                    source: active ? "MenusCode.qml" : ""
                }
            }

            // Centrado en la ventana mientras quepa entre los menús y los botones.
            Text {
                id: titleCaption
                readonly property real _minX: titleLeft.x + titleLeft.width + 16
                readonly property real _maxRight: titleRight.x - 16
                width: Math.max(0, Math.min(implicitWidth, _maxRight - _minX))
                x: Math.max(_minX, Math.min((parent.width - width) / 2, _maxRight - width))
                anchors.verticalCenter: parent.verticalCenter
                text: root._rotuloBarra
                textFormat: Text.StyledText
                elide: Text.ElideRight
                color: theme.ink
                font.pixelSize: theme.small
                font.family: theme.ui
            }

            Row {
                id: titleRight
                anchors.right: parent.right
                anchors.top: parent.top
                spacing: 0

                Row {
                    anchors.verticalCenter: parent.verticalCenter
                    rightPadding: 8
                    spacing: 2

                    //: El minimapa es de un archivo: sin ninguno abierto el botón no hacía nada
                    //: visible. Va el primero para que al aparecer no mueva a los demás.
                    BarButton {
                        iconName: "map"
                        visible: root.path !== "" && !root._barraEstrecha
                        active: root.minimapOpen
                        tip: (root.minimapOpen ? "Ocultar" : "Mostrar") + " el minimapa"
                        onClicked: root.minimapOpen = !root.minimapOpen
                    }
                    BarButton {
                        iconName: "panel-left"
                        visible: !root._barraEstrecha
                        active: root.suelto("archivos") ? root.espacio.abiertos.archivos !== false : root.sidebarOpen
                        tip: (active ? "Ocultar" : "Mostrar") + " el árbol de archivos"
                             + (root.textoAtajo("vista.arbol") ? "  (" + root.textoAtajo("vista.arbol") + ")" : "")
                        onClicked: root.alternarArchivos()
                    }
                    BarButton {
                        iconName: "panel-bottom"
                        visible: !root._barraEstrecha
                        active: root.terminalOpen
                        tip: (root.terminalOpen ? "Ocultar" : "Mostrar") + " la terminal"
                             + (root.textoAtajo("terminal.alternar") ? "  (" + root.textoAtajo("terminal.alternar") + ")" : "")
                        onClicked: root.terminalOpen = !root.terminalOpen
                    }
                    BarButton {
                        iconName: "panel-right"
                        visible: !root._barraEstrecha
                        active: root.outlineOpen
                        tip: (root.outlineOpen ? "Ocultar" : "Mostrar") + " el esquema"
                             + (root.outlineOpen && !root._outlineVisible && !root._nothingOpen
                                ? "  (ahora apartado: la ventana es estrecha)" : "")
                        onClicked: root.outlineOpen = !root.outlineOpen
                    }
                    Rectangle {
                        visible: !root._barraEstrecha
                        width: 1; height: 14; color: theme.border
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    BarButton {
                        iconName: "search"
                        active: root._buscarALaVista
                        tip: "BUSCAR: nombres, funciones, clases, comentarios y texto  (" + root.textoAtajo("buscar.simbolos")
                             + ")\nBuscar y reemplazar en el proyecto: " + root.textoAtajo("buscar.proyecto")
                        onClicked: root._buscarALaVista ? root.ocultarBuscar() : root.buscarSimbolos("", "")
                    }
                    BarButton {
                        iconName: "warning"
                        visible: !root._barraEstrecha
                        active: root.referencesOpen && root.referencesMode === "problems"
                        tip: "Problemas del proyecto: violaciones de capas y ciclos"
                        onClicked: root.toggleProblems()
                    }
                    BarButton {
                        iconName: "history"
                        visible: root.path !== "" && !root._barraEstrecha
                        active: root._historiaVisible
                        tip: "Historia del archivo: quién lo cambió, cuándo y qué"
                             + (root.textoAtajo("historia.ver") ? "  (" + root.textoAtajo("historia.ver") + ")" : "")
                        onClicked: root.toggleHistoria()
                    }
                    BarButton {
                        iconName: "mini"
                        tip: "Modo mini: una ventana pequeña sólo para escribir  (" + root.textoAtajo("vista.mini") + ")"
                        onClicked: root.alternarMini()
                    }
                    BarButton {
                        iconName: "settings"
                        tip: "Ajustes, proyecto y apariencia"
                        onClicked: gearMenu.popup()
                    }
                }

                BotonesVentana { ventana: root; alto: root._titleHeight }
            }
        }

        // ── el cuerpo: árbol · pestañas de edición · esquema ────────────
        //
        // `SplitView` y no `RowLayout`: con `RowLayout` el árbol y el
        // esquema se llevaban dos tercios del ancho cada uno —pase lo que
        // pase con `Layout.preferredWidth`, aquí nunca se llegó a ver por
        // qué— y el editor se quedaba con un hueco de 1 píxel. `SplitView`
        // es además el mismo mecanismo que ya usa la ventana principal para
        // sus columnas, así que de paso los bordes se pueden arrastrar.
        SplitView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            orientation: Qt.Horizontal

            // El asa en reposo iba de `theme.background`: NEGRO SOBRE NEGRO.
            // O sea que no había ninguna línea entre el árbol, el código y el
            // esquema — tres paneles distintos fundidos en un solo campo
            // negro, que es buena parte de por qué la ventana se veía plana.
            // Con `theme.border` hay un pelo de línea que dice dónde acaba uno
            // y empieza el siguiente, y sigue saliendo el gris fuerte al pasar
            // el ratón y el ámbar al arrastrar.
            handle: Asa {}

            // La columna de la izquierda: ARCHIVOS y BUSCAR en pestañas (los que no están sueltos).
            ColumnLayout {
                id: columnaIzquierda
                SplitView.preferredWidth: root._sidebarAncho
                SplitView.minimumWidth: 170
                visible: root._izquierdaVisible
                spacing: 0

                Rectangle {
                    id: cabeceraIzq
                    //: Estrecha, las pestañas pasan a icono: «nuevo archivo» y «nueva carpeta» no se
                    //: esconden nunca (antes desaparecían bajo 230 px y no había cómo crear nada).
                    readonly property bool estrecha: columnaIzquierda.width < 230
                    Layout.fillWidth: true
                    Layout.preferredHeight: root._barHeight
                    color: theme.surface
                    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }

                    Row {
                        id: filaPestanasIzq
                        anchors.left: parent.left
                        anchors.leftMargin: 6
                        anchors.right: herramientasIzquierda.left
                        anchors.rightMargin: 4
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 2
                        clip: true
                        Repeater {
                            id: repPestanasIzq
                            model: ["archivos", "buscar"].filter(function(m) { return !root.suelto(m); })
                            delegate: Rectangle {
                                id: pestanaIzq
                                required property var modelData
                                readonly property bool elegida: root._pestanaIzquierda === modelData
                                //: Si no caben, se reparten el sitio a partes iguales (el texto se acorta con «…»):
                                //: antes se pisaban y se cortaba una letra.
                                width: cabeceraIzq.estrecha ? 24
                                     : Math.min(pestanaIzqTexto.implicitWidth + 14,
                                                Math.max(30, (filaPestanasIzq.width - filaPestanasIzq.spacing
                                                              * (repPestanasIzq.count - 1)) / Math.max(1, repPestanasIzq.count)))
                                height: cabeceraIzq.estrecha ? 20 : 16
                                radius: theme.radius_small
                                color: elegida ? theme.accent : pestanaIzqRaton.containsMouse ? theme.raised : "transparent"
                                Behavior on color { ColorAnimation { duration: theme.fast } }
                                //: Se hunde al 96 % al pulsar (150 ms), como los demás botones.
                                scale: pestanaIzqRaton.pressed && theme.reducedMotion !== true ? 0.96 : 1
                                Behavior on scale { NumberAnimation { duration: 150; easing.type: Easing.OutQuad } }
                                Icon {
                                    visible: cabeceraIzq.estrecha
                                    anchors.centerIn: parent
                                    name: pestanaIzq.modelData === "buscar" ? "search" : "tree"
                                    size: 12
                                    tint: pestanaIzqTexto.color
                                }
                                Text {
                                    id: pestanaIzqTexto
                                    visible: !cabeceraIzq.estrecha
                                    anchors.centerIn: parent
                                    width: Math.min(implicitWidth, pestanaIzq.width - 10)
                                    elide: Text.ElideRight
                                    text: pestanaIzq.modelData === "buscar" ? "BUSCAR"
                                                                           : (root._nombreCarpeta || "archivos").toUpperCase()
                                    color: pestanaIzq.elegida ? theme.ink_inverse
                                         : pestanaIzqRaton.containsMouse ? theme.ink : theme.ink_dim
                                    font.pixelSize: theme.tiny
                                    font.family: theme.ui
                                    font.weight: Font.DemiBold
                                    font.letterSpacing: 0.5
                                }
                                MouseArea {
                                    id: pestanaIzqRaton
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: {
                                        root.panelIzquierdo = pestanaIzq.modelData;
                                        if (pestanaIzq.modelData === "buscar") buscarPanel.enfocar("", "");
                                    }
                                    onDoubleClicked: root.soltarPanel(pestanaIzq.modelData)
                                }
                                ToolTip.visible: pestanaIzqRaton.containsMouse
                                ToolTip.delay: 700
                                ToolTip.text: (pestanaIzq.modelData === "buscar"
                                               ? "Nombres, funciones, comentarios y texto  (" + root.textoAtajo("buscar.simbolos") + ")"
                                               : "Los archivos  (" + root.textoAtajo("vista.arbol") + ")")
                                              + "\ndoble clic: en su propia ventana"
                            }
                        }
                    }
                    Row {
                        id: herramientasIzquierda
                        anchors.right: parent.right
                        anchors.rightMargin: 4
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 2
                        BarButton {
                            visible: root._pestanaIzquierda === "archivos" && !root._nothingOpen
                            iconName: "file-plus"
                            tip: "Nuevo archivo en " + (root._carpetaElegida() || "la raíz")
                            onClicked: root.nuevaEntrada("file")
                        }
                        BarButton {
                            visible: root._pestanaIzquierda === "archivos" && !root._nothingOpen
                            iconName: "folder-plus"
                            tip: "Nueva carpeta en " + (root._carpetaElegida() || "la raíz")
                            onClicked: root.nuevaEntrada("folder")
                        }
                        BarButton {
                            iconName: "external"
                            iconSize: 11
                            tip: "Soltar en una ventana aparte"
                            onClicked: root.soltarPanel(root._pestanaIzquierda)
                        }
                    }
                }

                Item {
                    id: huecoIzquierda
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    // árbol de archivos del proyecto —una foto propia, no el modelo
                    // de la ventana principal: ver por qué en `Bridge.projectFiles`.
                    ColumnLayout {
                        id: sidebar
                        parent: root.suelto("archivos") ? ventanaArchivos.hueco : huecoIzquierda
                        anchors.fill: parent
                        visible: root.suelto("archivos") || root._pestanaIzquierda === "archivos"
                        spacing: 0
                        //: Al volver a esta pestaña, el árbol entra con un fundido corto (110 ms).
                        onVisibleChanged: if (visible && theme.reducedMotion !== true) fundidoArbol.restart()
                        NumberAnimation { id: fundidoArbol; target: sidebar; property: "opacity"; from: 0; to: 1; duration: theme.fast; easing.type: Easing.OutCubic }

                        property var _all: []
                        //: {rutaDeCarpeta: true} = abierta. Todo nace cerrado y lo que se
                        //: abre se recuerda por proyecto o carpeta (`app.treeOpenFolders`).
                        property var _open: ({})
                        //: La carpeta que se acaba de abrir o cerrar y cuándo: sus filas nuevas entran
                        //: con fundido y su flecha gira. Pasados 300 ms no cuenta (filas que crea el scroll).
                        property string _tocada: ""
                        property double _tocadaEn: 0
                        function _reciente() { return sidebar._tocada !== "" && Date.now() - sidebar._tocadaEn < 300; }
                        //: La carpeta del archivo abierto y su nivel: su guía se enciende en las filas
                        //: que cuelgan de ella (como la guía activa del código). -1 = en la raíz.
                        readonly property string _carpetaAbierta: root.path.lastIndexOf("/") > 0
                                                                  ? root.path.substring(0, root.path.lastIndexOf("/")) : ""
                        readonly property int _nivelAbierta: _carpetaAbierta === "" ? -1 : _carpetaAbierta.split("/").length - 1
                        readonly property string _treeKey: root._claveActual
                        function _loadOpen() {
                            var next = {}, saved = sidebar._treeKey ? app.treeOpenFolders(sidebar._treeKey) : [];
                            for (var i = 0; i < saved.length; i++) next[saved[i]] = true;
                            sidebar._open = next;
                        }
                        on_TreeKeyChanged: sidebar._loadOpen()
                        Component.onCompleted: sidebar._loadOpen()
                        function _setOpen(next) {
                            sidebar._open = next;
                            if (sidebar._treeKey) app.setTreeOpenFolders(sidebar._treeKey, Object.keys(next));
                        }
                        //: `alInstante`: lo de la última vez ya y el disco de fondo (abrir, volver a la
                        //: ventana). Sin él, exacto: tras crear, renombrar o borrar desde aquí.
                        function reload(alInstante) {
                            root._vigilarArbol();
                            root._arbolLeido = Date.now();
                            if (root.standalone)
                                sidebar._all = alInstante ? app.browseFolderAlInstante(root.standaloneRoot)
                                                          : app.browseFolder(root.standaloneRoot);
                            else
                                sidebar._all = alInstante ? app.projectFilesAlInstante() : app.projectFiles();
                        }

                        // Abre las carpetas ancestro de `folderPath` y encuadra la
                        // lista ahí —lo que pide un clic en un tramo de las
                        // breadcrumbs—. Sólo cambia qué está plegado; si el filtro
                        // de búsqueda está activo, la lista sigue en modo lista
                        // plana y no hay «ahí» al que desplazarse, y no pasa nada.
                        function revealFolder(folderPath) {
                            root.mostrarPanel("archivos");
                            var next = {};
                            for (var k in sidebar._open) next[k] = true;
                            var parts = folderPath.split("/");
                            var acc = "";
                            for (var i = 0; i < parts.length; i++) {
                                acc = acc ? acc + "/" + parts[i] : parts[i];
                                next[acc] = true;
                            }
                            sidebar._setOpen(next);
                            Qt.callLater(function() {
                                var flat = tree.model;
                                for (var j = 0; j < flat.length; j++) {
                                    if (flat[j].isFolder && flat[j].path === folderPath) {
                                        tree.positionViewAtIndex(j, ListView.Center);
                                        return;
                                    }
                                }
                            });
                        }

                        // Un árbol de verdad, carpeta por carpeta —no una lista
                        // plana con la ruta completa colgando del nombre—, salvo
                        // mientras se busca: ahí gana encontrar rápido, no la
                        // jerarquía, igual que en la barra lateral de la ventana
                        // principal.
                        function _buildTree(files) {
                            var root = { children: {}, files: [] };
                            for (var i = 0; i < files.length; i++) {
                                var f = files[i];
                                var parts = (!f.folder || f.folder === "(raíz)") ? [] : f.folder.split("/");
                                var node = root;
                                for (var p = 0; p < parts.length; p++) {
                                    var part = parts[p];
                                    if (!node.children[part]) node.children[part] = { children: {}, files: [] };
                                    node = node.children[part];
                                }
                                // Una carpeta vacía (`vacia`) sólo abre su rama: no es un archivo.
                                if (!f.vacia) node.files.push(f);
                            }
                            return root;
                        }
                        function _flattenTree(node, depth, prefix, out) {
                            var names = Object.keys(node.children).sort(function(a, b) { return a.localeCompare(b); });
                            for (var i = 0; i < names.length; i++) {
                                var name = names[i];
                                var full = prefix ? prefix + "/" + name : name;
                                var expanded = !!sidebar._open[full];
                                out.push({ isFolder: true, name: name, depth: depth, path: full, expanded: expanded });
                                if (expanded) sidebar._flattenTree(node.children[name], depth + 1, full, out);
                            }
                            var files = node.files.slice().sort(function(a, b) { return a.name.localeCompare(b.name); });
                            for (var j = 0; j < files.length; j++) {
                                var f = files[j];
                                out.push({ isFolder: false, name: f.name, depth: depth, path: f.path,
                                           roleColor: f.roleColor, folder: f.folder,
                                           langIcon: f.langIcon });
                            }
                        }
                        //: La fila elegida (clic o flechas): sobre ella actúan Intro y Supr.
                        property string elegida: ""
                        //: Marcadas con Ctrl/Mayús+clic: se arrastran juntas a otra app (o Ctrl+C las copia
                        //: como archivos). `ancla` = desde dónde cuenta Mayús. Ruta → true.
                        property var marcadas: ({})
                        property string ancla: ""
                        readonly property int nMarcadas: Object.keys(sidebar.marcadas).length
                        function alternarMarca(ruta, sola) {
                            var m = {};
                            for (var k in sidebar.marcadas) m[k] = true;
                            // La primera Ctrl+clic se lleva también la que ya estaba elegida, como en el Explorador
                            // (la casilla no: marca sólo la suya).
                            if (!sola && sidebar.nMarcadas === 0 && sidebar.elegida && sidebar.elegida !== ruta) m[sidebar.elegida] = true;
                            if (m[ruta]) delete m[ruta]; else m[ruta] = true;
                            sidebar.marcadas = m;
                            sidebar.ancla = ruta;
                        }
                        function marcarHasta(ruta) {
                            var filas = tree.model || [];
                            var a = sidebar._indiceDe(sidebar.ancla || sidebar.elegida), b = sidebar._indiceDe(ruta);
                            if (a < 0) a = b;
                            var m = {};
                            for (var i = Math.min(a, b); i <= Math.max(a, b); i++) m[filas[i].path] = true;
                            sidebar.marcadas = m;
                        }
                        function limpiarMarcas() { if (sidebar.nMarcadas) sidebar.marcadas = {}; }
                        //: Lo que se lleva un arrastre o Ctrl+C: las marcadas (si la fila va entre ellas) o sólo ella.
                        function rutasDe(ruta) {
                            var lista = ruta && !sidebar.marcadas[ruta] ? [ruta] : Object.keys(sidebar.marcadas);
                            if (!lista.length && ruta) lista = [ruta];
                            return lista.map(function(r) { return root._rutaDeFila(r); });
                        }
                        function arrastrar(ruta) {
                            var n = app.arrastrarArchivos(sidebar.rutasDe(ruta));
                            if (n === 0) root.flash("Ese archivo ya no está en el disco");
                        }
                        function copiarArchivos(ruta) {
                            var n = app.copiarArchivos(sidebar.rutasDe(ruta));
                            root.flash(n === 0 ? "No hay archivos que copiar"
                                       : n === 1 ? "Archivo copiado: pégalo con Ctrl+V en el chat o la carpeta"
                                       : n + " archivos copiados: pégalos con Ctrl+V en el chat o la carpeta");
                        }
                        //: La ruta que se está renombrando en línea ("" = ninguna) y el motivo del último rechazo.
                        property string renombrando: ""
                        property string renombrarError: ""
                        function renombrarElegida() {
                            var i = sidebar._indiceDe(sidebar.elegida);
                            if (i < 0) return;
                            sidebar.renombrarError = "";
                            sidebar.renombrando = (tree.model || [])[i].path;
                            tree.positionViewAtIndex(i, ListView.Contain);
                        }
                        //: Cuándo se abrió el campo: perder el foco justo al abrirse (un menú o el árbol
                        //: que lo recuperan) no cuenta como «hacer clic fuera».
                        property double renombrarDesde: 0
                        function terminarRenombrar(sinFoco) {
                            sidebar.renombrando = "";
                            sidebar.renombrarError = "";
                            if (!sinFoco) arbolTeclas.forceActiveFocus();
                        }
                        //: Pide el cambio al disco; pestañas, árbol, git e índice se ponen al día al instante.
                        //: `sinFoco`: al hacer clic fuera, el foco se queda donde se hizo clic.
                        function confirmarRenombrar(de, nombreNuevo, sinFoco) {
                            var viejo = de.slice(de.lastIndexOf("/") + 1);
                            nombreNuevo = nombreNuevo.trim();
                            if (nombreNuevo === "" || nombreNuevo === viejo) { sidebar.terminarRenombrar(sinFoco); return; }
                            var deAbs = root._rutaDeFila(de);
                            var r = app.renamePath(deAbs, nombreNuevo);
                            if (!r.ok) { sidebar.renombrarError = r.error; return; }
                            var aAbs = r.a.replace(/\\/g, "/");
                            root.rutaMovida(deAbs, aAbs);
                            sidebar.renombrando = "";
                            sidebar.renombrarError = "";
                            var relNueva = de.slice(0, de.lastIndexOf("/") + 1) + aAbs.slice(aAbs.lastIndexOf("/") + 1);
                            sidebar.reload(true);
                            root.refreshGit(true);
                            if (!root.standalone) app.projects.reindex();
                            sidebar.elegida = relNueva;
                            Qt.callLater(function() {
                                var j = sidebar._indiceDe(relNueva);
                                if (j >= 0) sidebar.elegir(j);
                                if (!sinFoco) arbolTeclas.forceActiveFocus();
                            });
                        }
                        //: El teclado del árbol vive aquí y no en el ListView: éste pasa el foco a una fila, y
                        //: las filas se rehacen al abrir una carpeta o al cambiar algo en disco (se perdía).
                        Item {
                            id: arbolTeclas
                            Layout.preferredWidth: 0
                            Layout.preferredHeight: 0
                            activeFocusOnTab: true
                            Keys.onPressed: function(e) { if (sidebar.teclaArbol(e)) e.accepted = true; }
                        }
                        //: El teclado está en el árbol.
                        readonly property bool teclado: arbolTeclas.activeFocus
                        function _indiceDe(ruta) {
                            var filas = tree.model || [];
                            for (var i = 0; i < filas.length; i++) if (filas[i].path === ruta) return i;
                            return -1;
                        }
                        function elegir(i) {
                            var filas = tree.model || [];
                            if (!filas.length) return;
                            i = Math.max(0, Math.min(filas.length - 1, i));
                            sidebar.elegida = filas[i].path;
                            tree.positionViewAtIndex(i, ListView.Contain);
                        }
                        //: Tras borrar: la fila que ocupaba su sitio (o la de encima), para seguir con Supr.
                        function elegirCercana(i) {
                            if (i < 0) { sidebar.elegida = ""; return; }
                            Qt.callLater(function() { sidebar.elegir(i); arbolTeclas.forceActiveFocus(); });
                        }
                        function teclaArbol(e) {
                            var filas = tree.model || [];
                            var i = sidebar._indiceDe(sidebar.elegida);
                            var f = i >= 0 ? filas[i] : null;
                            var mods = e.modifiers & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier);
                            switch (e.key) {
                            case Qt.Key_Down: sidebar.elegir(i + 1); return true;
                            case Qt.Key_Up: sidebar.elegir(i < 0 ? 0 : i - 1); return true;
                            case Qt.Key_Home: sidebar.elegir(0); return true;
                            case Qt.Key_End: sidebar.elegir(filas.length - 1); return true;
                            case Qt.Key_Right:
                                if (f && f.isFolder && !f.expanded) sidebar.toggleFolder(f.path);
                                else if (f && f.isFolder) sidebar.elegir(i + 1);
                                return true;
                            case Qt.Key_Left:
                                if (f && f.isFolder && f.expanded) { sidebar.toggleFolder(f.path); return true; }
                                if (f && f.path.indexOf("/") > 0) {
                                    var padre = f.isFolder ? f.path.slice(0, f.path.lastIndexOf("/")) : f.folder;
                                    var j = sidebar._indiceDe(padre);
                                    if (j >= 0) sidebar.elegir(j);
                                }
                                return true;
                            case Qt.Key_Return:
                            case Qt.Key_Enter:
                                if (f && f.isFolder) sidebar.toggleFolder(f.path);
                                else if (f) root.openFile(f.path);
                                return true;
                            case Qt.Key_F2:
                                if (f && !mods) { sidebar.renombrarElegida(); return true; }
                                return false;
                            case Qt.Key_Delete:
                                if (f && !mods) { root.aPapelera(f.path, f.isFolder); return true; }
                                return false;
                            case Qt.Key_C:
                                if (mods === Qt.ControlModifier && (f || sidebar.nMarcadas)) {
                                    sidebar.copiarArchivos(f && sidebar.marcadas[f.path] ? f.path : (sidebar.nMarcadas ? "" : f.path));
                                    return true;
                                }
                                return false;
                            case Qt.Key_A:
                                if (mods === Qt.ControlModifier && filas.length) {
                                    var todas = {};
                                    for (var t = 0; t < filas.length; t++) if (!filas[t].isFolder) todas[filas[t].path] = true;
                                    sidebar.marcadas = todas;
                                    return true;
                                }
                                return false;
                            case Qt.Key_Escape: {
                                if (sidebar.nMarcadas) { sidebar.limpiarMarcas(); return true; }
                                var p = root._activePane();
                                if (p) p.focusEditor();
                                return true;
                            }
                            }
                            // Escribir con el árbol en el teclado (tras abrir con un clic) va al editor.
                            var pane = root._paneEditable();
                            if (pane && !mods && (e.key === Qt.Key_Backspace || (e.text.length === 1 && e.text.charCodeAt(0) >= 32))) {
                                pane.escribirDesdeFuera(e.key === Qt.Key_Backspace ? "" : e.text);
                                return true;
                            }
                            return false;
                        }
                        function toggleFolder(path) {
                            sidebar._tocada = path;
                            sidebar._tocadaEn = Date.now();
                            var next = {};
                            for (var k in sidebar._open) next[k] = true;
                            if (next[path]) delete next[path]; else next[path] = true;
                            sidebar._setOpen(next);
                        }
                        //: Las filas que enseña el árbol: la lista plana mientras se busca, el árbol si no.
                        function filas() {
                            var q = filterField.text.trim().toLowerCase();
                            if (q) {
                                return sidebar._all.filter(function(f) {
                                    return !f.vacia && (f.name.toLowerCase().indexOf(q) >= 0
                                                        || f.folder.toLowerCase().indexOf(q) >= 0);
                                }).map(function(f) {
                                    return { isFolder: false, name: f.name, depth: 0,
                                             path: f.path, roleColor: f.roleColor,
                                             folder: f.folder, langIcon: f.langIcon };
                                });
                            }
                            var out = [];
                            sidebar._flattenTree(sidebar._buildTree(sidebar._all), 0, "", out);
                            return out;
                        }
                        // Plegar, desplegar o recargar dejan la lista donde estaba; buscar, arriba.
                        on_AllChanged: tree.rehacer(true)
                        on_OpenChanged: tree.rehacer(true)

                        // Su cabecera, sólo suelto: dentro hace de cabecera la de la columna.
                        Rectangle {
                            visible: root.suelto("archivos")
                            Layout.fillWidth: true
                            Layout.preferredHeight: root._barHeight
                            color: theme.surface

                            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }

                            Text {
                                anchors.left: parent.left
                                anchors.leftMargin: theme.space_3
                                anchors.right: sidebarTools.left
                                anchors.rightMargin: theme.space_2
                                anchors.verticalCenter: parent.verticalCenter
                                text: ((root.standalone
                                        ? root.standaloneRoot.replace(/[\\/]+$/, "").split(/[\\/]/).pop()
                                        : app.projects.current) || "archivos").toUpperCase()
                                elide: Text.ElideRight
                                color: theme.ink_dim
                                font.pixelSize: theme.tiny
                                font.family: theme.ui
                                font.weight: Font.DemiBold
                                font.letterSpacing: 1.1
                            }
                            Row {
                                id: sidebarTools
                                anchors.right: parent.right
                                anchors.rightMargin: 4
                                anchors.verticalCenter: parent.verticalCenter
                                spacing: 2
                                BarButton {
                                    iconName: "file-plus"
                                    tip: "Nuevo archivo en " + (root._carpetaElegida() || "la raíz")
                                    onClicked: root.nuevaEntrada("file")
                                }
                                BarButton {
                                    iconName: "folder-plus"
                                    tip: "Nueva carpeta en " + (root._carpetaElegida() || "la raíz")
                                    onClicked: root.nuevaEntrada("folder")
                                }
                            }
                        }

                        FilterField {
                            id: filterField
                            visible: !root._nothingOpen
                            compact: true
                            Layout.fillWidth: true
                            Layout.preferredHeight: 24
                            Layout.leftMargin: 8
                            Layout.rightMargin: 8
                            Layout.topMargin: 6
                            Layout.bottomMargin: 4
                            placeholder: "buscar archivo…"
                        }

                        //: Con varias marcadas: cuántas, y la tira entera se arrastra como ellas.
                        Rectangle {
                            id: tiraMarcadas
                            visible: sidebar.nMarcadas > 0 && !root._nothingOpen
                            Layout.fillWidth: true
                            Layout.preferredHeight: 24
                            Layout.leftMargin: 8
                            Layout.rightMargin: 8
                            Layout.bottomMargin: 4
                            radius: theme.radius_small
                            color: tiraArrastre.containsMouse ? theme.raised : "transparent"
                            border.width: 1
                            border.color: theme.ink_dim
                            Behavior on color { ColorAnimation { duration: theme.fast } }
                            Text {
                                anchors.left: parent.left
                                anchors.leftMargin: 8
                                anchors.right: tiraBotones.left
                                anchors.verticalCenter: parent.verticalCenter
                                elide: Text.ElideRight
                                text: sidebar.nMarcadas === 1 ? "1 marcado · arrástralo a otra app" : sidebar.nMarcadas + " marcados · arrástralos a otra app"
                                color: theme.ink
                                font.pixelSize: theme.small
                                font.family: theme.ui
                            }
                            MouseArea {
                                id: tiraArrastre
                                anchors.fill: parent
                                hoverEnabled: true
                                preventStealing: true
                                cursorShape: Qt.OpenHandCursor
                                property point _desde
                                property bool _arrastro: false
                                onPressed: function(mouse) { _desde = Qt.point(mouse.x, mouse.y); _arrastro = false; }
                                onPositionChanged: function(mouse) {
                                    if (_arrastro || !(mouse.buttons & Qt.LeftButton)) return;
                                    if (Math.abs(mouse.x - _desde.x) + Math.abs(mouse.y - _desde.y) < Qt.styleHints.startDragDistance) return;
                                    _arrastro = true;
                                    sidebar.arrastrar("");
                                }
                            }
                            Row {
                                id: tiraBotones
                                anchors.right: parent.right
                                anchors.verticalCenter: parent.verticalCenter
                                BarButton {
                                    height: 22
                                    iconName: "copy"
                                    tip: "Copiarlos (Ctrl+C) para pegarlos en un chat o una carpeta"
                                    onClicked: sidebar.copiarArchivos("")
                                }
                                BarButton {
                                    height: 22
                                    iconName: "close"
                                    tip: "Quitar la marca (Esc)"
                                    onClicked: sidebar.limpiarMarcas()
                                }
                            }
                        }

                        // Sin carpeta: el árbol explica qué va ahí en vez de quedarse vacío.
                        Column {
                            visible: root._nothingOpen
                            Layout.fillWidth: true
                            Layout.topMargin: 18
                            Layout.leftMargin: 14
                            Layout.rightMargin: 14
                            spacing: 10
                            Text {
                                width: parent.width
                                text: "Abre una carpeta para ver aquí sus archivos."
                                wrapMode: Text.WordWrap
                                color: theme.ink_faint
                                font.pixelSize: theme.small
                                font.family: theme.ui
                                lineHeight: 1.2
                            }
                            IconButton {
                                text: "Abrir carpeta…"
                                iconName: "folder"
                                iconSize: 12
                                height: 26
                                accent: true
                                onClicked: openFolderDialog.open()
                            }
                        }

                        ListView {
                            id: tree
                            boundsBehavior: Flickable.StopAtBounds
                            flickDeceleration: 3000
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            clip: true
                            spacing: 0
                            cacheBuffer: 400
                            ScrollBar.vertical: ThinScrollBar {}
                            //: El modelo es una lista nueva en cada cambio y un ListView al que le
                            //: cambian el modelo vuelve arriba: abrir o cerrar una carpeta al fondo
                            //: del árbol te mandaba al principio. Se repone la posición a mano.
                            model: []
                            function rehacer(conservar) {
                                var y = tree.contentY;
                                tree.model = sidebar.filas();
                                if (!conservar) return;
                                tree.forceLayout();
                                var tope = tree.originY + Math.max(0, tree.contentHeight - tree.height);
                                tree.contentY = Math.max(tree.originY, Math.min(y, tope));
                            }
                            Component.onCompleted: tree.rehacer(false)
                            Connections {
                                target: filterField
                                function onTextChanged() { tree.rehacer(false); }
                            }

                            delegate: Rectangle {
                                id: filaArbol
                                width: tree.width
                                height: 22
                                radius: theme.radius_small
                                // `theme.raised` y no `theme.background` como
                                // antes: cuando el fondo de la ventana era un gris
                                // casi negro, pintar la fila de `background` al pasar
                                // por encima SÍ se veía. Con la paleta en negro puro,
                                // `background` es exactamente el mismo negro que hay
                                // debajo: la fila «se encendía» a un color idéntico
                                // al que ya tenía y el ratón no producía ninguna
                                // señal. La fila abierta se sigue distinguiendo de la
                                // que sólo tiene el ratón encima por su texto en
                                // ámbar y en negrita, no por el fondo.
                                readonly property bool elegidaAqui: sidebar.teclado && modelData.path === sidebar.elegida
                                //: Marcada (Ctrl/Mayús+clic): fondo y borde claro, y queda así sin el ratón encima.
                                readonly property bool marcadaAqui: sidebar.marcadas[modelData.path] === true
                                color: marcadaAqui || (!modelData.isFolder && modelData.path === root.path) ? theme.raised
                                     : (tHover.containsMouse || elegidaAqui ? theme.raised : "transparent")
                                border.width: elegidaAqui || marcadaAqui ? 1 : 0
                                border.color: marcadaAqui ? theme.ink_dim : theme.ink_faint
                                Behavior on color { ColorAnimation { duration: theme.fast } }

                                //: Lo que cuelga de la carpeta recién abierta entra con fundido y 4 px
                                //: de bajada (190 ms). Sólo opacidad y transform; el árbol no se mueve.
                                transform: Translate { id: entradaFilaY }
                                Component.onCompleted: {
                                    if (theme.reducedMotion === true || !sidebar._reciente()) return;
                                    if (modelData.path.indexOf(sidebar._tocada + "/") === 0) entradaFila.start();
                                    else if (modelData.path === sidebar._tocada) giroFlecha.start();
                                }
                                ParallelAnimation {
                                    id: entradaFila
                                    NumberAnimation { target: filaArbol; property: "opacity"; from: 0; to: 1; duration: theme.normal; easing.type: Easing.OutCubic }
                                    NumberAnimation { target: entradaFilaY; property: "y"; from: -4; to: 0; duration: theme.normal; easing.type: Easing.OutCubic }
                                }

                                // Guías de nivel: una raya tenue por carpeta de encima, como
                                // en el código. Se ve de un vistazo qué cuelga de qué.
                                readonly property int _guiaViva: sidebar._nivelAbierta >= 0
                                    && modelData.path.indexOf(sidebar._carpetaAbierta + "/") === 0 ? sidebar._nivelAbierta : -1
                                Repeater {
                                    model: modelData.depth
                                    delegate: Rectangle {
                                        required property int index
                                        x: 12 + index * 15
                                        width: 1
                                        height: filaArbol.height
                                        color: index === filaArbol._guiaViva ? (theme.muted || theme.border_strong) : theme.border
                                    }
                                }

                                Icon {
                                    id: flechaCarpeta
                                    visible: modelData.isFolder
                                    name: modelData.isFolder && modelData.expanded ? "chevron-down" : "chevron-right"
                                    size: 11
                                    tint: theme.ink_faint
                                    x: 7 + modelData.depth * 15
                                    anchors.verticalCenter: parent.verticalCenter
                                    //: La flecha de la carpeta recién tocada gira desde donde estaba (110 ms).
                                    NumberAnimation {
                                        id: giroFlecha
                                        target: flechaCarpeta; property: "rotation"
                                        from: modelData.expanded ? -90 : 90; to: 0
                                        duration: theme.fast; easing.type: Easing.OutCubic
                                    }
                                }
                                Icon {
                                    visible: modelData.isFolder
                                    name: "folder"
                                    size: 13
                                    tint: theme.ink_faint
                                    x: 23 + modelData.depth * 15
                                    anchors.verticalCenter: parent.verticalCenter
                                }
                                // Dos marcas, en dos sitios, para que no se lean
                                // como una sola: pegada al borde de la fila, una raya
                                // con el PAPEL del archivo (gráfico, lógica, datos…);
                                // dentro, el logo del LENGUAJE.
                                //
                                // Las filas de CARPETA no traen `roleColor` —el papel
                                // es de un archivo, no de una carpeta— y aunque esta
                                // barra está oculta en ellas (`visible: !isFolder`),
                                // el enlace se evalúa igual: sin el `|| theme.border`
                                // eran cuatro «Unable to assign [undefined] to QColor»
                                // por cada repintado del árbol.
                                Rectangle {
                                    visible: !modelData.isFolder
                                    width: 2
                                    height: parent.height - 8
                                    radius: 1
                                    x: 1
                                    anchors.verticalCenter: parent.verticalCenter
                                    color: modelData.roleColor || theme.border
                                    opacity: modelData.path === root.path ? 1 : (tHover.containsMouse ? 0.7 : 0.3)
                                }

                                // El logo de verdad —el de Python, el de C++— y no un
                                // punto de color. El proyecto ya tiene diecinueve en
                                // `resources/icons` y se usaban en UN solo sitio: el
                                // círculo del arranque, en el grafo. Aquí, que es la
                                // lista que se mira todo el rato, cada archivo se
                                // reconocía leyendo su extensión letra a letra. La
                                // dirección la resuelve Python (`_lang_icon_url`)
                                // desde la carpeta del paquete, así que también la
                                // encuentra el .exe.
                                Image {
                                    visible: !modelData.isFolder
                                             && (modelData.langIcon || "") !== ""
                                    source: modelData.langIcon || ""
                                    x: 12 + modelData.depth * 15
                                    width: 14
                                    height: 14
                                    sourceSize.width: 14 * Screen.devicePixelRatio
                                    sourceSize.height: 14 * Screen.devicePixelRatio
                                    anchors.verticalCenter: parent.verticalCenter
                                    fillMode: Image.PreserveAspectFit
                                    smooth: true
                                    mipmap: true
                                    //: El abierto a plena luz y los demás un punto
                                    //: apagados: con ochenta filas, ochenta logos a
                                    //: tope de color compiten con el nombre, que es
                                    //: lo que de verdad se lee.
                                    opacity: modelData.path === root.path ? 1.0 : 0.72
                                }

                                //: Un lenguaje sin logo —un .bat, un .txt— no deja un
                                //: hueco: lleva un punto, que es lo que tenía toda la
                                //: lista hasta ahora.
                                Rectangle {
                                    visible: !modelData.isFolder
                                             && (modelData.langIcon || "") === ""
                                    x: 15 + modelData.depth * 15
                                    width: 6
                                    height: 6
                                    radius: 3
                                    anchors.verticalCenter: parent.verticalCenter
                                    color: theme.ink_faint
                                    opacity: 0.7
                                }
                                //: Git: la letra a la derecha (M cambiado, U nuevo…) y el nombre de su color.
                                readonly property string _git: root.gitLetra(modelData)
                                //: Casilla al pasar el ratón (y en todas mientras haya marcadas), como las del Explorador:
                                //: marcar varias sólo con el ratón, sin Ctrl ni Mayús.
                                readonly property bool _casilla: sidebar.renombrando !== modelData.path
                                    && (tHover.containsMouse || casillaRaton.containsMouse || sidebar.nMarcadas > 0)
                                Text {
                                    visible: sidebar.renombrando !== modelData.path
                                    anchors.left: parent.left
                                    anchors.leftMargin: modelData.depth * 15 + (modelData.isFolder ? 42 : 32)
                                    anchors.right: parent.right
                                    anchors.rightMargin: (parent._git !== "" ? 22 : 8) + (parent._casilla ? 18 : 0)
                                    anchors.verticalCenter: parent.verticalCenter
                                    elide: Text.ElideMiddle
                                    text: modelData.isFolder ? modelData.name.toUpperCase() : modelData.name
                                    font.pixelSize: modelData.isFolder ? theme.tiny : theme.small
                                    font.family: theme.ui
                                    font.weight: (modelData.isFolder || modelData.path === root.path) ? Font.DemiBold : Font.Normal
                                    font.letterSpacing: modelData.isFolder ? 0.6 : 0
                                    color: modelData.isFolder ? theme.ink_faint
                                         : modelData.path === root.path ? theme.accent
                                         : parent._git !== "" ? root.gitColor(parent._git) : theme.ink_dim
                                }
                                Text {
                                    visible: parent._git !== ""
                                    anchors.right: parent.right
                                    anchors.rightMargin: 8 + (parent._casilla ? 18 : 0)
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: parent._git
                                    color: modelData.isFolder ? theme.ink_dim : root.gitColor(parent._git)
                                    opacity: modelData.isFolder ? 0.8 : 1
                                    font.pixelSize: theme.tiny
                                    font.family: theme.mono
                                    font.weight: Font.DemiBold
                                }
                                MouseArea {
                                    id: tHover
                                    anchors.fill: parent
                                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    //: Arrastrar la fila FUERA de CODE (al chat, al correo, a una carpeta) la
                                    //: adjunta; con varias marcadas van todas. El ListView no roba el gesto.
                                    preventStealing: true
                                    property point _desde
                                    property bool _arrastro: false
                                    onPressed: function(mouse) { _desde = Qt.point(mouse.x, mouse.y); _arrastro = false; }
                                    onPositionChanged: function(mouse) {
                                        if (_arrastro || !(mouse.buttons & Qt.LeftButton) || sidebar.renombrando !== "") return;
                                        if (Math.abs(mouse.x - _desde.x) + Math.abs(mouse.y - _desde.y) < Qt.styleHints.startDragDistance) return;
                                        _arrastro = true;
                                        sidebar.arrastrar(modelData.path);
                                    }
                                    onClicked: function(mouse) {
                                        if (_arrastro) return;
                                        if (mouse.button === Qt.LeftButton && (mouse.modifiers & (Qt.ControlModifier | Qt.ShiftModifier))) {
                                            arbolTeclas.forceActiveFocus();
                                            if (mouse.modifiers & Qt.ShiftModifier) sidebar.marcarHasta(modelData.path);
                                            else sidebar.alternarMarca(modelData.path);
                                            sidebar.elegida = modelData.path;
                                            return;
                                        }
                                        if (mouse.button === Qt.LeftButton) { sidebar.limpiarMarcas(); sidebar.ancla = modelData.path; }
                                        sidebar.elegida = modelData.path;
                                        if (mouse.button === Qt.RightButton) {
                                            sidebarFileMenu.targetPath = modelData.path;
                                            sidebarFileMenu.targetIsFolder = modelData.isFolder;
                                            sidebarFileMenu.targetName = modelData.name;
                                            sidebarFileMenu.targetLogo = modelData.isFolder ? "" : (modelData.langIcon || "");
                                            sidebarFileMenu.popup();
                                            return;
                                        }
                                        // El foco ANTES: plegar rehace las filas y ésta deja de existir a media función.
                                        if (modelData.isFolder) { arbolTeclas.forceActiveFocus(); sidebar.toggleFolder(modelData.path); }
                                        else if (mouse.modifiers & Qt.AltModifier) root.abrirAUnLado(modelData.path);
                                        else root.openFile(modelData.path, 0, undefined, true);
                                    }
                                    // Doble clic: abierto y a escribir.
                                    onDoubleClicked: if (!modelData.isFolder) root.openFile(modelData.path)
                                }
                                Rectangle {
                                    visible: filaArbol._casilla
                                    anchors.right: parent.right
                                    anchors.rightMargin: 6
                                    anchors.verticalCenter: parent.verticalCenter
                                    width: 13
                                    height: 13
                                    radius: 3
                                    color: filaArbol.marcadaAqui ? theme.accent : "transparent"
                                    border.width: filaArbol.marcadaAqui ? 0 : 1
                                    border.color: casillaRaton.containsMouse ? theme.ink_dim : theme.border_strong
                                    Behavior on color { ColorAnimation { duration: theme.fast } }
                                    Icon {
                                        anchors.centerIn: parent
                                        visible: filaArbol.marcadaAqui
                                        name: "check"
                                        size: 11
                                        tint: theme.ink_inverse
                                    }
                                    MouseArea {
                                        id: casillaRaton
                                        anchors.fill: parent
                                        anchors.margins: -4
                                        hoverEnabled: true
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: {
                                            arbolTeclas.forceActiveFocus();
                                            sidebar.alternarMarca(modelData.path, true);
                                        }
                                    }
                                }
                                //: Renombrar en línea: el campo ocupa el sitio del nombre. Intro confirma, Esc cancela.
                                Rectangle {
                                    id: campoRenombrar
                                    visible: sidebar.renombrando === modelData.path
                                    anchors.left: parent.left
                                    anchors.leftMargin: modelData.depth * 15 + (modelData.isFolder ? 38 : 28)
                                    anchors.right: parent.right
                                    anchors.rightMargin: 6
                                    anchors.verticalCenter: parent.verticalCenter
                                    height: 20
                                    radius: theme.radius_small
                                    color: theme.surface
                                    border.width: 1
                                    border.color: sidebar.renombrarError !== "" ? theme.danger : theme.accent
                                    onVisibleChanged: if (visible) {
                                        sidebar.renombrarDesde = Date.now();
                                        editorNombre.text = modelData.name;
                                        editorNombre.forceActiveFocus();
                                        var punto = modelData.name.lastIndexOf(".");
                                        editorNombre.select(0, !modelData.isFolder && punto > 0 ? punto : modelData.name.length);
                                    }
                                    TextInput {
                                        id: editorNombre
                                        anchors.fill: parent
                                        anchors.leftMargin: 5
                                        anchors.rightMargin: 5
                                        verticalAlignment: TextInput.AlignVCenter
                                        clip: true
                                        selectByMouse: true
                                        color: theme.ink
                                        selectionColor: theme.accent_soft
                                        selectedTextColor: theme.ink
                                        font.pixelSize: theme.small
                                        font.family: theme.ui
                                        onTextEdited: sidebar.renombrarError = ""
                                        Keys.onReturnPressed: sidebar.confirmarRenombrar(modelData.path, text)
                                        Keys.onEnterPressed: sidebar.confirmarRenombrar(modelData.path, text)
                                        Keys.onEscapePressed: sidebar.terminarRenombrar()
                                        // Clic fuera = guardar (como el Explorador). Justo al abrirse, se recupera el foco.
                                        onActiveFocusChanged: {
                                            if (activeFocus || !campoRenombrar.visible || sidebar.renombrarError !== "") return;
                                            if (Date.now() - sidebar.renombrarDesde < 400) {
                                                Qt.callLater(function() { if (campoRenombrar.visible) editorNombre.forceActiveFocus(); });
                                                return;
                                            }
                                            sidebar.confirmarRenombrar(modelData.path, text, true);
                                        }
                                    }
                                    ToolTip {
                                        visible: campoRenombrar.visible && sidebar.renombrarError !== ""
                                        text: sidebar.renombrarError
                                        y: parent.height + 2
                                    }
                                }
                                ToolTip.visible: tHover.containsMouse && !modelData.isFolder
                                ToolTip.delay: 700
                                ToolTip.text: modelData.isFolder ? "" : modelData.folder
                            }
                        }

                        ThemedMenu {
                            id: sidebarFileMenu
                            property string targetPath: ""
                            property bool targetIsFolder: false
                            property string targetName: ""
                            property string targetLogo: ""
                            property bool renombrarAlCerrar: false
                            onClosed: if (renombrarAlCerrar) {
                                renombrarAlCerrar = false;
                                Qt.callLater(function() {
                                    sidebar.elegida = sidebarFileMenu.targetPath;
                                    sidebar.renombrarElegida();
                                });
                            }
                            menuWidth: 252
                            itemHeight: 26
                            elevated: true

                            MenuCabecera {
                                text: sidebarFileMenu.targetName
                                logo: sidebarFileMenu.targetLogo
                                iconName: sidebarFileMenu.targetIsFolder ? "folder" : "file"
                                detalle: sidebarFileMenu.targetIsFolder ? "Carpeta"
                                       : (sidebarFileMenu.targetName.indexOf(".") > 0
                                          ? "Archivo ." + sidebarFileMenu.targetName.split(".").pop().toLowerCase() : "Archivo")
                            }
                            MenuLine {}
                            // En un archivo: en su carpeta, al lado.
                            ThemedMenuItem {
                                text: "Nuevo archivo aquí…"
                                iconName: "file-plus"
                                checkColumn: false
                                onTriggered: root.nuevaEntrada("file", root._carpetaElegida())
                            }
                            ThemedMenuItem {
                                text: "Nueva carpeta aquí…"
                                iconName: "folder-plus"
                                checkColumn: false
                                onTriggered: root.nuevaEntrada("folder", root._carpetaElegida())
                            }
                            ThemedMenuItem {
                                text: "Abrir a un lado"
                                hint: "Alt+clic"
                                iconName: "split"
                                checkColumn: false
                                visible: !sidebarFileMenu.targetIsFolder
                                height: visible ? implicitHeight : 0
                                onTriggered: root.abrirAUnLado(sidebarFileMenu.targetPath)
                            }
                            ThemedMenuItem {
                                text: "Abrir terminal aquí"
                                iconName: "terminal"
                                checkColumn: false
                                onTriggered: root.openTerminalAt(sidebarFileMenu.targetPath, sidebarFileMenu.targetIsFolder)
                            }
                            MenuLine {}
                            ThemedMenuItem {
                                text: "Renombrar"
                                hint: "F2"
                                iconName: "edit"
                                checkColumn: false
                                // Al terminar de cerrarse el menú: al cerrarse devuelve el foco al árbol,
                                // y si el campo ya estaba abierto lo perdía y se cerraba solo.
                                onTriggered: sidebarFileMenu.renombrarAlCerrar = true
                            }
                            // Sólo tiene sentido con un proyecto de verdad detrás
                            // —el modo CODE (`root.standalone`) no tiene índice con
                            // el que saber qué imports reescribir—, así que ahí ni
                            // se ofrece.
                            ThemedMenuItem {
                                text: "Mover a otra capa…"
                                iconName: "move"
                                checkColumn: false
                                visible: !sidebarFileMenu.targetIsFolder && !root.standalone
                                height: visible ? implicitHeight : 0
                                onTriggered: { moveDialog.targetPath = sidebarFileMenu.targetPath; moveDialog.open(); }
                            }
                            ThemedMenuItem {
                                text: "Propiedades"
                                iconName: "info"
                                checkColumn: false
                                onTriggered: propiedadesCode.cargar().mostrar(root._rutaDeFila(sidebarFileMenu.targetPath))
                            }
                            MenuLine {}
                            ThemedMenuItem {
                                readonly property int n: sidebar.marcadas[sidebarFileMenu.targetPath] ? sidebar.nMarcadas : 1
                                text: n > 1 ? "Copiar los " + n + " archivos" : "Copiar el archivo"
                                iconName: "copy"
                                checkColumn: false
                                onTriggered: sidebar.copiarArchivos(sidebarFileMenu.targetPath)
                            }
                            ThemedMenuItem {
                                text: "Copiar la ruta"
                                iconName: "copy"
                                checkColumn: false
                                onTriggered: root.copiarRutaDeFila(sidebarFileMenu.targetPath, false)
                            }
                            ThemedMenuItem {
                                text: "Copiar la ruta relativa"
                                iconName: "link"
                                checkColumn: false
                                onTriggered: root.copiarRutaDeFila(sidebarFileMenu.targetPath, true)
                            }
                            ThemedMenuItem {
                                text: "Mostrar en el Explorador"
                                iconName: "external"
                                checkColumn: false
                                onTriggered: app.revealInExplorer(root._rutaDeFila(sidebarFileMenu.targetPath))
                            }
                            MenuLine {}
                            ThemedMenuItem {
                                text: "Enviar a la Papelera…"
                                hint: "Supr"
                                iconName: "trash"
                                checkColumn: false
                                danger: true
                                onTriggered: root.aPapelera(sidebarFileMenu.targetPath, sidebarFileMenu.targetIsFolder)
                            }
                        }
                    }

                    ExplorarPanel {
                        id: buscarPanel
                        parent: root.suelto("buscar") ? ventanaBuscar.hueco : huecoIzquierda
                        anchors.fill: parent
                        visible: root.suelto("buscar") || root._pestanaIzquierda === "buscar"
                        //: Igual que el árbol: entra con un fundido corto al elegir BUSCAR.
                        onVisibleChanged: if (visible && theme.reducedMotion !== true) fundidoBuscar.restart()
                        NumberAnimation { id: fundidoBuscar; target: buscarPanel; property: "opacity"; from: 0; to: 1; duration: theme.fast; easing.type: Easing.OutCubic }
                        raiz: root._raizBusqueda
                        rutaActiva: root.rutaDisco
                        activo: root._buscarALaVista
                        onAbrir: function(ruta, linea, enfocar) { root.verEnEditor(ruta, linea, enfocar); }
                        onSalir: {
                            if (root.suelto("buscar")) root.requestActivate();
                            var p = root._activePane();
                            if (p) p.focusEditor();
                        }
                    }
                }
            }

            // el centro: la pestaña abierta se une a su ruta y al código de
            // debajo; la terminal, más abajo, con su propio asa.
            ColumnLayout {
                SplitView.fillWidth: true
                SplitView.minimumWidth: 320
                spacing: 0

                // ── pestañas ────────────────────────────────────────────────
                // La abierta lleva el MISMO negro que la ruta y el editor, sin
                // raya debajo y con una línea ámbar arriba: se lee como la
                // solapa de lo que hay debajo. Las demás quedan en la banda.
                Rectangle {
                    id: tabBar
                    Layout.fillWidth: true
                    Layout.preferredHeight: root._barHeight
                    color: theme.surface

                    // Antes que las pestañas: la abierta la tapa.
                    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }

                    // En mini no hay barra de título: el hueco de la banda mueve la ventana y el
                    // doble clic sale del modo mini.
                    Item {
                        anchors.fill: parent
                        visible: root.modoMini
                        DragHandler {
                            target: null
                            onActiveChanged: if (active) root.startSystemMove()
                        }
                        TapHandler { onDoubleTapped: root.alternarMini() }
                    }

                    Text {
                        visible: openTabsModel.count === 0
                        anchors.left: parent.left
                        anchors.leftMargin: theme.space_3
                        anchors.right: tabTools.left
                        anchors.rightMargin: theme.space_2
                        anchors.verticalCenter: parent.verticalCenter
                        text: root._nothingOpen ? "ningún archivo abierto"
                              : ((root.standalone ? root.standaloneRoot.replace(/[\\/]+$/, "").split(/[\\/]/).pop()
                                                  : app.projects.current) + "  ·  ningún archivo abierto")
                        color: theme.ink_faint
                        font.pixelSize: theme.small
                        font.family: theme.ui
                        elide: Text.ElideRight
                    }

                    // Una pestaña, la misma en las dos mitades: cada lista enseña las de SU mitad
                    // (las otras miden cero). La abierta de la mitad con el foco lleva la raya de
                    // acento; la abierta de la otra, una raya apagada.
                    Component {
                        id: pestanaDelegado
                        Rectangle {
                            id: tab
                            // `ListView.view` y `model` pueden quedarse vacíos mientras la fila se destruye.
                            readonly property var lista: ListView.view
                            readonly property bool mia: !!lista && (model.grupo || 0) === lista.grupo
                            readonly property bool current: !!lista && index === root._visibleDe(lista.grupo)
                            readonly property bool enfocada: index === root.currentIndex
                            readonly property bool hovered: tabMouse.containsMouse || closeMouse.containsMouse
                            readonly property string hint: root._tabHint(index)
                            readonly property string iconSource: model.language ? app.languageIcon(model.language) : ""
                            visible: mia
                            width: !mia ? 0 : Math.min(220, Math.max(96, tabName.implicitWidth
                                   + (hint ? tabHintText.implicitWidth + 6 : 0)
                                   + (iconSource ? 21 : 0) + 50))
                            height: lista ? lista.height : 0
                            z: tabMouse._arrastrando ? 2 : 0
                            color: tab.current ? theme.background
                                 : tab.hovered ? theme.raised : "transparent"
                            Behavior on color { ColorAnimation { duration: theme.fast } }
                            Accessible.role: Accessible.PageTab
                            Accessible.name: model.path.split("/").pop() + (model.dirty ? " (sin guardar)" : "")
                            Accessible.selected: tab.current

                            //: La raya crece desde el centro al elegir la pestaña (escala y fundido,
                            //: 110 ms: no re-maqueta nada). Con animaciones reducidas, de golpe.
                            Rectangle {
                                x: 10
                                width: parent.width - 20
                                height: 2
                                radius: 1
                                color: tab.enfocada || !root.dividido ? theme.accent : theme.border_strong
                                opacity: tab.current ? 1 : 0
                                visible: opacity > 0
                                transform: Scale {
                                    origin.x: (tab.width - 20) / 2
                                    xScale: tab.current || theme.reducedMotion === true ? 1 : 0.3
                                    Behavior on xScale { NumberAnimation { duration: theme.fast; easing.type: Easing.OutCubic } }
                                }
                                Behavior on opacity { NumberAnimation { duration: theme.fast } }
                                Behavior on color { ColorAnimation { duration: theme.fast } }
                            }
                            Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: theme.border }

                            Row {
                                anchors.left: parent.left
                                anchors.leftMargin: 12
                                anchors.verticalCenter: parent.verticalCenter
                                spacing: 6

                                Image {
                                    visible: tab.iconSource !== ""
                                    source: tab.iconSource
                                    width: 14
                                    height: 14
                                    sourceSize.width: 14 * Screen.devicePixelRatio
                                    sourceSize.height: 14 * Screen.devicePixelRatio
                                    anchors.verticalCenter: parent.verticalCenter
                                    fillMode: Image.PreserveAspectFit
                                    smooth: true
                                    mipmap: true
                                    opacity: tab.current ? 1.0 : 0.7
                                }
                                Text {
                                    id: tabName
                                    text: model.path.split("/").pop()
                                    elide: Text.ElideMiddle
                                    width: Math.min(implicitWidth, tab.width - 50
                                           - (tab.iconSource ? 21 : 0)
                                           - (tab.hint ? tabHintText.implicitWidth + 6 : 0))
                                    color: tab.current ? theme.ink
                                         : tab.hovered ? theme.ink_dim : theme.ink_faint
                                    font.pixelSize: theme.small
                                    font.family: theme.ui
                                    anchors.verticalCenter: parent.verticalCenter
                                    Behavior on color { ColorAnimation { duration: theme.fast } }
                                }
                                Text {
                                    id: tabHintText
                                    visible: tab.hint !== ""
                                    text: tab.hint
                                    color: theme.ink_faint
                                    font.pixelSize: theme.small
                                    font.family: theme.ui
                                    anchors.verticalCenter: parent.verticalCenter
                                }
                            }

                            MouseArea {
                                id: tabMouse
                                anchors.fill: parent
                                hoverEnabled: true
                                acceptedButtons: Qt.LeftButton | Qt.MiddleButton | Qt.RightButton
                                //: Arrastrar con el botón izquierdo la cambia de sitio: pasa a la de al lado
                                //: cuando el ratón cruza el centro de esa (sin vaivén con anchos distintos).
                                //: La lista no se queda el arrastre para desplazarse (la rueda sigue moviéndola).
                                preventStealing: true
                                cursorShape: _arrastrando ? Qt.ClosedHandCursor : Qt.ArrowCursor
                                property real _x0: 0
                                property bool _arrastrando: false
                                onPressed: function(mouse) { _x0 = mouse.x; _arrastrando = false; }
                                onReleased: _arrastrando = false
                                onPositionChanged: function(mouse) {
                                    if (!(mouse.buttons & Qt.LeftButton) || !tab.lista) return;
                                    if (!_arrastrando && Math.abs(mouse.x - _x0) < 8) return;
                                    _arrastrando = true;
                                    var p = tabMouse.mapToItem(tab.lista.contentItem, mouse.x, tab.height / 2);
                                    var destino = tab.lista.indexAt(p.x, p.y);
                                    if (destino < 0 || destino === index) return;
                                    var otra = tab.lista.itemAtIndex(destino);
                                    if (!otra) return;
                                    var centro = otra.x + otra.width / 2;
                                    if ((destino > index && p.x > centro) || (destino < index && p.x < centro))
                                        root.moverPestana(index, destino);
                                }
                                onClicked: function(mouse) {
                                    if (mouse.button === Qt.MiddleButton) root.closeTab(index);
                                    else if (mouse.button === Qt.RightButton) {
                                        pestanaMenu.indice = index;
                                        pestanaMenu.popup(tab, mouse.x, mouse.y);   // donde se hizo clic, no donde crea Qt que está el ratón
                                    } else root.currentIndex = index;
                                }
                            }
                            ToolTip.visible: tabMouse.containsMouse
                            ToolTip.delay: 600
                            ToolTip.text: model.path

                            // Donde va el aspa: un punto si hay cambios sin
                            // guardar; el aspa, al pasar el ratón o en la
                            // abierta ya guardada.
                            //: 22 px a la vista y 26 px para el ratón (el centro no se mueve): el aspa de 18 px
                            //: obligaba a afinar la puntería justo donde se cierra sin guardar.
                            Rectangle {
                                id: closeBtn
                                readonly property bool showClose: tab.hovered || (tab.current && !model.dirty)
                                anchors.right: parent.right
                                anchors.rightMargin: 6
                                anchors.verticalCenter: parent.verticalCenter
                                width: 22
                                height: 22
                                radius: theme.radius_small
                                color: closeMouse.containsMouse ? theme.overlay : "transparent"
                                Behavior on color { ColorAnimation { duration: theme.fast } }

                                //: El punto de «sin guardar» aparece con un pequeño crecimiento la
                                //: primera vez (raro); el cambio punto↔aspa al pasar el ratón, de golpe.
                                Rectangle {
                                    readonly property bool sucia: !!model.dirty
                                    visible: sucia && !closeBtn.showClose
                                    anchors.centerIn: parent
                                    width: 8
                                    height: 8
                                    radius: 4
                                    color: theme.ink_dim
                                    scale: sucia || theme.reducedMotion === true ? 1 : 0.25
                                    Behavior on scale { NumberAnimation { duration: 150; easing.type: Easing.OutCubic } }
                                }
                                Icon {
                                    visible: closeBtn.showClose
                                    anchors.centerIn: parent
                                    name: "close"
                                    size: 10
                                    tint: closeMouse.containsMouse ? theme.ink
                                        : tab.current ? theme.ink_dim : theme.ink_faint
                                }
                                MouseArea {
                                    id: closeMouse
                                    anchors.fill: parent
                                    anchors.margins: -2
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: root.closeTab(index)
                                    ToolTip.visible: containsMouse
                                    ToolTip.delay: 500
                                    ToolTip.text: model.dirty ? "Cerrar (tiene cambios sin guardar)  (Ctrl+W)"
                                                              : "Cerrar  (Ctrl+W)"
                                }
                            }
                        }
                    }

                    ListView {
                        id: tabsList
                        //: La mitad cuyas pestañas enseña (0: izquierda o todo sin dividir).
                        readonly property int grupo: 0
                        anchors.left: parent.left
                        anchors.top: parent.top
                        anchors.bottom: parent.bottom
                        width: root.dividido ? editorStack.anchoIzquierda
                             : root.modoMini ? Math.min(contentWidth, tabTools.x - theme.space_1) : tabTools.x - theme.space_1
                        orientation: ListView.Horizontal
                        boundsBehavior: Flickable.StopAtBounds
                        clip: true
                        model: openTabsModel
                        // Sigue a la pestaña abierta: con muchas, la que se elige
                        // desde el árbol no se queda fuera de vista.
                        currentIndex: root._visibleDe(grupo)
                        highlightMoveDuration: 0
                        delegate: pestanaDelegado
                        //: Abrir: la pestaña entra con fundido y un 6 % de escala (190 ms); cerrar:
                        //: las vecinas se deslizan a su sitio (110 ms). Sólo transform y opacidad.
                        add: Transition { ParallelAnimation {
                            NumberAnimation { property: "opacity"; from: 0; to: 1; duration: theme.normal; easing.type: Easing.OutCubic }
                            NumberAnimation { property: "scale"; from: theme.reducedMotion === true ? 1 : 0.94; to: 1; duration: theme.normal; easing.type: Easing.OutCubic }
                        } }
                        //: Una entrada interrumpida no deja la pestaña a medio fundir.
                        displaced: Transition { ParallelAnimation {
                            NumberAnimation { property: "x"; duration: theme.fast; easing.type: Easing.OutCubic }
                            NumberAnimation { properties: "opacity,scale"; to: 1; duration: theme.fast }
                        } }
                        move: Transition { NumberAnimation { property: "x"; duration: theme.fast; easing.type: Easing.OutCubic } }
                        moveDisplaced: Transition { NumberAnimation { property: "x"; duration: theme.fast; easing.type: Easing.OutCubic } }
                    }

                    // Con el editor dividido: la raya del asa sigue por la banda y, a su
                    // derecha, las pestañas de la otra mitad.
                    Rectangle {
                        visible: root.dividido
                        x: editorStack.anchoIzquierda + 2
                        width: 1
                        height: parent.height
                        color: theme.border
                    }
                    ListView {
                        id: tabsListDerecha
                        readonly property int grupo: 1
                        visible: root.dividido
                        x: editorStack.anchoIzquierda + 5
                        anchors.top: parent.top
                        anchors.bottom: parent.bottom
                        width: Math.max(0, tabTools.x - theme.space_1 - x)
                        orientation: ListView.Horizontal
                        boundsBehavior: Flickable.StopAtBounds
                        clip: true
                        model: openTabsModel
                        currentIndex: root._visibleDe(grupo)
                        highlightMoveDuration: 0
                        delegate: pestanaDelegado
                        add: Transition { ParallelAnimation {
                            NumberAnimation { property: "opacity"; from: 0; to: 1; duration: theme.normal; easing.type: Easing.OutCubic }
                            NumberAnimation { property: "scale"; from: theme.reducedMotion === true ? 1 : 0.94; to: 1; duration: theme.normal; easing.type: Easing.OutCubic }
                        } }
                        displaced: Transition { ParallelAnimation {
                            NumberAnimation { property: "x"; duration: theme.fast; easing.type: Easing.OutCubic }
                            NumberAnimation { properties: "opacity,scale"; to: 1; duration: theme.fast }
                        } }
                        move: Transition { NumberAnimation { property: "x"; duration: theme.fast; easing.type: Easing.OutCubic } }
                        moveDisplaced: Transition { NumberAnimation { property: "x"; duration: theme.fast; easing.type: Easing.OutCubic } }
                    }

                    // Cuando no caben: un fundido en el borde cortado dice
                    // «hay más» en vez de partir una pestaña en seco.
                    Rectangle {
                        visible: tabsList.contentX + tabsList.width < tabsList.contentWidth - 1
                        anchors.right: tabsList.right
                        width: 28
                        height: parent.height - 1
                        gradient: Gradient {
                            orientation: Gradient.Horizontal
                            GradientStop { position: 0.0; color: "transparent" }
                            GradientStop { position: 1.0; color: theme.surface }
                        }
                    }
                    Rectangle {
                        visible: tabsList.contentX > 1
                        anchors.left: tabsList.left
                        width: 28
                        height: parent.height - 1
                        gradient: Gradient {
                            orientation: Gradient.Horizontal
                            GradientStop { position: 0.0; color: theme.surface }
                            GradientStop { position: 1.0; color: "transparent" }
                        }
                    }

                    Row {
                        id: tabTools
                        anchors.right: parent.right
                        anchors.rightMargin: 6
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 2

                        // Paneles, búsqueda y ajustes viven en la barra de título;
                        // aquí sólo lo que se usa mientras se escribe.
                        BarButton {
                            iconName: root.depurando ? "stop" : "run"
                            visible: root._esPython || root.depurando
                            active: true
                            tip: root.depurando ? "Detener la ejecución  (" + root.textoAtajo("ejecutar.detener") + ")"
                                 : "Ejecutar: si hay un error o un punto de parada, se para ahí  ("
                                   + root.textoAtajo("ejecutar.depurar") + ")"
                            onClicked: root.depurando ? root.detenerPython() : root.ejecutarPython("depurar")
                        }
                        BarButton {
                            iconName: "step-into"
                            visible: root._esPython && !root.depurando
                            tip: "Ejecutar paso a paso desde la primera línea  (" + root.textoAtajo("ejecutar.paso") + ")"
                            onClicked: root.ejecutarPython("paso")
                        }
                        // Un .sql: contra qué base (clic para cambiarla) y ejecutarlo en Chimera DB.
                        Rectangle {
                            id: baseSql
                            visible: root._esSql && !root.depurando
                            anchors.verticalCenter: parent.verticalCenter
                            width: baseSqlFila.implicitWidth + 16
                            height: 22
                            radius: theme.radius_small
                            color: baseSqlRaton.containsMouse ? theme.raised : "transparent"
                            border.width: 1
                            border.color: theme.border
                            Row {
                                id: baseSqlFila
                                anchors.centerIn: parent
                                spacing: 6
                                Icon { name: "database"; size: 11; tint: theme.ink_dim; anchors.verticalCenter: parent.verticalCenter }
                                Text {
                                    anchors.verticalCenter: parent.verticalCenter
                                    width: Math.min(implicitWidth, 180)
                                    text: root._destinoSql.nombre || "Elegir base"
                                    elide: Text.ElideMiddle
                                    color: root._destinoSql.nombre ? theme.ink : theme.ink_dim
                                    font.pixelSize: theme.small
                                    font.family: theme.ui
                                }
                                // Producción: en DB es sólo lectura, y aquí tiene que verse.
                                Rectangle {
                                    visible: !!root._destinoSql.produccion
                                    anchors.verticalCenter: parent.verticalCenter
                                    width: prodSqlTexto.implicitWidth + 8
                                    height: 16
                                    radius: 3
                                    color: theme.accent
                                    Text {
                                        id: prodSqlTexto
                                        anchors.centerIn: parent
                                        text: "PROD"
                                        color: theme.ink_inverse
                                        font.pixelSize: theme.tiny
                                        font.family: theme.ui
                                        font.weight: Font.Bold
                                    }
                                }
                                Icon { name: "chevron-down"; size: 10; tint: theme.ink_faint; anchors.verticalCenter: parent.verticalCenter }
                            }
                            MouseArea {
                                id: baseSqlRaton
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: root.elegirBaseSql("")
                            }
                            ToolTip.visible: baseSqlRaton.containsMouse
                            ToolTip.delay: 600
                            ToolTip.text: root._destinoSql.detalle ? root._destinoSql.detalle + " · clic para cambiarla"
                                                                   : "Contra qué base se ejecuta este archivo en Chimera DB"
                        }
                        BarButton {
                            iconName: "run"
                            active: true
                            visible: root._esSql && !root.depurando
                            tip: "Ejecutar en Chimera DB: lo elegido o todo  (" + root.textoAtajo("sql.todo")
                                 + " o F5) · la sentencia del cursor: " + root.textoAtajo("sql.actual")
                            onClicked: root.ejecutarSqlEnDb("todo")
                        }
                        BarButton {
                            iconName: "run"
                            active: true
                            visible: root._esR && !root.depurando
                            tip: "Ejecutar en Chimera R, con su consola, gráficas y tablas  (F5)"
                            onClicked: root.ejecutarEnR()
                        }
                        // Fuera de Python, los comandos del proyecto (si están configurados).
                        BarButton {
                            iconName: "build"
                            visible: !root._esPython && !root._esSql && !root._esR && !root.depurando && root._hayCompilar && root.path !== ""
                            tip: "Compilar el proyecto  (" + root.textoAtajo("proyecto.compilar") + ")"
                            onClicked: root.compilarProyecto()
                        }
                        BarButton {
                            iconName: "run"
                            active: true
                            visible: !root._esPython && !root._esSql && !root._esR && !root.depurando && root._hayEjecutar && root.path !== ""
                            tip: "Ejecutar el proyecto  (" + root.textoAtajo("proyecto.ejecutar") + " o F5)"
                            onClicked: root.ejecutarProyecto()
                        }
                        Rectangle {
                            visible: root._esPython || root._esSql || root._esR || root.depurando
                                     || (root.path !== "" && (root._hayCompilar || root._hayEjecutar))
                            width: 1
                            height: 14
                            color: theme.border
                            anchors.verticalCenter: parent.verticalCenter
                        }
                        BarButton {
                            iconName: "more"
                            visible: root.terminalOpen && !root.modoMini
                            tip: "Comandos rápidos de la terminal…"
                            onClicked: {
                                quickCommandsMenu.reload();
                                quickCommandsMenu.popup();
                            }
                        }
                        BarButton {
                            iconName: "back"
                            visible: !root.modoMini
                            tip: "Deshacer  (Ctrl+Z)"
                            enabled: root._activePane() ? root._activePane().canUndo : false
                            onClicked: { var p = root._activePane(); if (p) p.undo(); }
                        }
                        BarButton {
                            iconName: "forward"
                            visible: !root.modoMini
                            tip: "Rehacer  (Ctrl+Y)"
                            enabled: root._activePane() ? root._activePane().canRedo : false
                            onClicked: { var p = root._activePane(); if (p) p.redo(); }
                        }
                        BarButton {
                            iconName: "save"
                            active: root.dirty
                            tip: "Guardar cambios  (Ctrl+S)"
                            enabled: root.dirty
                            onClicked: root.save()
                        }
                        // Modo mini: lo imprescindible de la barra de título, pequeño.
                        Rectangle {
                            visible: root.modoMini
                            width: 1
                            height: 14
                            color: theme.border
                            anchors.verticalCenter: parent.verticalCenter
                        }
                        BarButton {
                            visible: root.modoMini
                            iconName: "search"
                            active: root._buscarALaVista
                            tip: "BUSCAR  (" + root.textoAtajo("buscar.simbolos") + ")"
                            onClicked: root._buscarALaVista ? root.ocultarBuscar() : root.buscarSimbolos("", "")
                        }
                        BarButton {
                            visible: root.modoMini
                            iconName: "pin"
                            active: root.siempreEncima
                            tip: (root.siempreEncima ? "Ya no por encima" : "Siempre por encima") + " de las demás ventanas  ("
                                 + root.textoAtajo("vista.encima") + ")"
                            onClicked: root.siempreEncima = !root.siempreEncima
                        }
                        BarButton {
                            visible: root.modoMini
                            iconName: "expand"
                            tip: "Salir del modo mini  (" + root.textoAtajo("vista.mini") + ")"
                            onClicked: root.alternarMini()
                        }
                        BarButton {
                            visible: root.modoMini
                            iconName: "win-minimize"
                            tip: "Minimizar"
                            onClicked: root.showMinimized()
                        }
                        BarButton {
                            visible: root.modoMini
                            iconName: "close"
                            tip: "Cerrar"
                            onClicked: root.close()
                        }
                    }
                }

                // ── la ruta del archivo abierto, pegada a su pestaña ────────
                Rectangle {
                    id: rutaBarra
                    Layout.fillWidth: true
                    Layout.preferredHeight: 20
                    visible: root.path !== "" && !root.modoMini
                    color: theme.background
                    // Dividido, la ruta va sobre la mitad con foco: si no, la de la derecha se
                    // leía encima del archivo de la izquierda.
                    readonly property real _desde: root.dividido && root.grupoFoco === 1 ? editorStack.anchoIzquierda + 5 : 0
                    readonly property real _hasta: root.dividido && root.grupoFoco === 0 ? editorStack.width - editorStack.anchoIzquierda : 0

                    // Quién depende de este archivo (del índice): cuánto se arriesga al tocarlo,
                    // sin salir del editor. Un clic los lista; cada uno se abre aquí.
                    Item {
                        id: dependientes
                        readonly property var datos: { root._reindexados; return root.rutaDisco ? app.dependientesDe(root.rutaDisco) : ({}); }
                        readonly property int cuantos: datos.usedBy ? datos.usedBy.length : -1
                        //: En una ruta estrecha, «5 dependen»: la frase entera va en el tooltip.
                        readonly property bool corta: parent.width - rutaBarra._desde - rutaBarra._hasta < 560
                        readonly property string frase: (cuantos === 0 ? "nadie depende de este archivo"
                                                         : cuantos === 1 ? "1 archivo depende de este"
                                                         : cuantos + " archivos dependen de este")
                                                        + (datos.inCycle ? "  ·  en un ciclo" : "")
                        visible: cuantos >= 0
                        anchors.right: parent.right
                        anchors.rightMargin: theme.space_3 + rutaBarra._hasta
                        anchors.verticalCenter: parent.verticalCenter
                        width: filaDependientes.implicitWidth
                        height: filaDependientes.implicitHeight
                        Row {
                            id: filaDependientes
                            spacing: 5
                            Icon {
                                name: "quimera"
                                size: 10
                                tint: dependientesMouse.containsMouse ? theme.ink : theme.ink_faint
                                anchors.verticalCenter: parent.verticalCenter
                            }
                            Text {
                                text: !dependientes.corta ? dependientes.frase
                                      : dependientes.cuantos === 1 ? "1 depende" : dependientes.cuantos + " dependen"
                                color: dependientesMouse.containsMouse ? theme.ink : theme.ink_faint
                                font.pixelSize: theme.small
                                font.family: theme.ui
                                font.underline: dependientesMouse.containsMouse && dependientes.cuantos > 0
                                anchors.verticalCenter: parent.verticalCenter
                            }
                        }
                        // Fuera de la fila: dentro, su ancho dependía del de la fila y la maquetación no paraba.
                        MouseArea {
                            id: dependientesMouse
                            anchors.fill: parent
                            anchors.margins: -4
                            hoverEnabled: true
                            cursorShape: dependientes.cuantos > 0 ? Qt.PointingHandCursor : Qt.ArrowCursor
                            onClicked: if (dependientes.cuantos > 0) dependientesMenu.popup(dependientes, 0, dependientes.height + 4)
                            ToolTip.visible: containsMouse
                            ToolTip.delay: 500
                            ToolTip.text: dependientes.frase + (dependientes.cuantos > 0 ? "\nClic: la lista, para abrir cualquiera" : "")
                        }
                        ThemedMenu {
                            id: dependientesMenu
                            menuWidth: 340
                            itemHeight: 26
                            Repeater {
                                model: dependientes.datos.usedBy ? dependientes.datos.usedBy.slice(0, 30) : []
                                delegate: ThemedMenuItem {
                                    required property var modelData
                                    checkColumn: false
                                    text: modelData.name
                                    hint: modelData.folder === "(raíz)" ? "" : modelData.folder
                                    onTriggered: root.openFile(modelData.path)
                                }
                            }
                            ThemedMenuItem {
                                checkColumn: false
                                enabled: false
                                visible: dependientes.cuantos > 30
                                height: visible ? implicitHeight : 0
                                text: "… y " + (dependientes.cuantos - 30) + " más"
                            }
                            MenuLine {}
                            MenuAction {
                                text: "Ver el impacto en ANÁLISIS"
                                onTriggered: root.openInAnalysis()
                            }
                        }
                    }

                    Row {
                        id: rutaFila
                        anchors.left: parent.left
                        anchors.leftMargin: theme.space_3 + rutaBarra._desde
                        anchors.right: dependientes.visible ? dependientes.left : parent.right
                        anchors.rightMargin: theme.space_3
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 5
                        clip: true

                        Repeater {
                            model: root._breadcrumbParts
                            delegate: Row {
                                spacing: 5
                                anchors.verticalCenter: parent.verticalCenter
                                readonly property bool isLast: index === root._breadcrumbParts.length - 1

                                Image {
                                    visible: isLast && root.language !== "" && source != ""
                                    source: isLast && root.language ? app.languageIcon(root.language) : ""
                                    width: 13
                                    height: 13
                                    sourceSize.width: 13 * Screen.devicePixelRatio
                                    sourceSize.height: 13 * Screen.devicePixelRatio
                                    anchors.verticalCenter: parent.verticalCenter
                                    fillMode: Image.PreserveAspectFit
                                    smooth: true
                                    mipmap: true
                                }
                                // Los tramos llevan a esa carpeta en el árbol.
                                Text {
                                    text: modelData
                                    color: isLast ? (root.dirty ? theme.ink : theme.ink_dim)
                                         : crumbMouse.containsMouse ? theme.accent : theme.ink_faint
                                    font.pixelSize: theme.small
                                    font.family: theme.ui
                                    font.underline: crumbMouse.containsMouse
                                    anchors.verticalCenter: parent.verticalCenter
                                    Behavior on color { ColorAnimation { duration: theme.fast } }

                                    MouseArea {
                                        id: crumbMouse
                                        visible: !isLast
                                        hoverEnabled: true
                                        anchors.fill: parent
                                        anchors.margins: -2
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: sidebar.revealFolder(
                                            root._breadcrumbParts.slice(0, index + 1).join("/"))
                                    }
                                }
                                Icon {
                                    visible: !isLast
                                    name: "chevron-right"
                                    size: 9
                                    tint: theme.ink_faint
                                    anchors.verticalCenter: parent.verticalCenter
                                }
                                Text {
                                    visible: isLast && root.dirty
                                    text: "·  sin guardar"
                                    color: theme.ink_faint
                                    font.pixelSize: theme.small
                                    font.family: theme.ui
                                    anchors.verticalCenter: parent.verticalCenter
                                }
                            }
                        }
                        // Los símbolos que contienen al cursor: se sabe dónde se está
                        // sin mirar el esquema, y un clic lleva a su cabecera.
                        Repeater {
                            model: root._rutaSimbolos
                            delegate: Row {
                                required property var modelData
                                spacing: 5
                                anchors.verticalCenter: parent.verticalCenter
                                Icon {
                                    name: "chevron-right"
                                    size: 9
                                    tint: theme.ink_faint
                                    anchors.verticalCenter: parent.verticalCenter
                                }
                                Rectangle {
                                    width: 13
                                    height: 13
                                    radius: 3
                                    anchors.verticalCenter: parent.verticalCenter
                                    color: Qt.rgba(root.colorDeTipo(modelData.kind).r, root.colorDeTipo(modelData.kind).g,
                                                   root.colorDeTipo(modelData.kind).b, 0.16)
                                    Text {
                                        anchors.centerIn: parent
                                        text: root.letraDeTipo(modelData.kind)
                                        color: root.colorDeTipo(modelData.kind)
                                        font.pixelSize: 9
                                        font.family: theme.mono
                                        font.weight: Font.Bold
                                    }
                                }
                                Text {
                                    text: modelData.name
                                    color: simboloMouse.containsMouse ? theme.accent : theme.ink_dim
                                    font.pixelSize: theme.small
                                    font.family: theme.mono
                                    anchors.verticalCenter: parent.verticalCenter
                                    MouseArea {
                                        id: simboloMouse
                                        anchors.fill: parent
                                        anchors.margins: -2
                                        hoverEnabled: true
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: root.jumpTo(modelData.line)
                                    }
                                }
                            }
                        }
                    }
                }

                Text {
                    id: errorNote
                    visible: text !== ""
                    Layout.fillWidth: true
                    padding: theme.space_2
                    color: theme.danger
                    wrapMode: Text.WordWrap
                    font.pixelSize: theme.small
                    font.family: theme.ui
                }

                SplitView {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    orientation: Qt.Vertical

                    handle: Asa { vertical: true }

                    Item {
                        SplitView.fillHeight: true

                        // ── la bienvenida: sin carpeta, o con carpeta y ningún archivo ──
                        // Lo que se puede hacer desde aquí, con su atajo al lado (así
                        // se aprenden sin buscarlos), lo reciente y los atajos que
                        // más tiempo ahorran. Sin sesión que recuperar, CODE no abre
                        // un diálogo por su cuenta: se ofrece aquí.
                        Flickable {
                            id: bienvenida
                            visible: openTabsModel.count === 0
                            anchors.fill: parent
                            clip: true
                            boundsBehavior: Flickable.StopAtBounds
                            contentHeight: Math.max(height, bienvenidaCol.implicitHeight + 80)
                            ScrollBar.vertical: ThinScrollBar {}
                            property var recientes: []
                            function recargar() {
                                // La misma carpeta con barras de un tipo y de otro, una vez.
                                var vistas = {};
                                bienvenida.recientes = app.recentCodeSessions().filter(function(r) {
                                    var clave = r.kind + ":" + r.value.replace(/\\/g, "/").replace(/\/+$/, "").toLowerCase();
                                    if (!r.exists || vistas[clave]) return false;
                                    vistas[clave] = true;
                                    return true;
                                }).slice(0, 5);
                            }
                            onVisibleChanged: if (visible) { recargar(); entrar(); }
                            Component.onCompleted: { recargar(); entrar(); }

                            //: Entrada escalonada (rara: sin pestañas abiertas): cabecera, acciones y
                            //: atajos, 100 ms uno tras otro, 300 ms cada uno, fundido y 12 px de subida.
                            //: Sólo opacidad y transform: no re-maqueta. Con animaciones reducidas, nada.
                            property real _entrada: 1
                            function entrar() {
                                if (theme.reducedMotion === true) { _entrada = 1; return; }
                                entradaBienvenida.restart();
                            }
                            function _paso(i) {
                                var t = Math.max(0, Math.min(1, (_entrada * 500 - i * 100) / 300));
                                return 1 - Math.pow(1 - t, 3);
                            }
                            NumberAnimation {
                                id: entradaBienvenida
                                target: bienvenida; property: "_entrada"; from: 0; to: 1; duration: 500
                            }

                            ColumnLayout {
                                id: bienvenidaCol
                                width: Math.min(bienvenida.width - 56,
                                                bienvenida.width >= 760 && bienvenida.recientes.length > 0 ? 820 : 600)
                                x: Math.round((bienvenida.width - width) / 2)
                                y: Math.max(28, Math.round((bienvenida.height - implicitHeight) / 2) - 24)
                                spacing: 26

                                RowLayout {
                                    spacing: 14
                                    opacity: bienvenida._paso(0)
                                    transform: Translate { y: 12 * (1 - bienvenida._paso(0)) }
                                    Image {
                                        source: Qt.resolvedUrl("../../../icon/chimera-sello.png")
                                        Layout.preferredWidth: 40
                                        Layout.preferredHeight: 40
                                        sourceSize.width: 40 * Screen.devicePixelRatio
                                        sourceSize.height: 40 * Screen.devicePixelRatio
                                        fillMode: Image.PreserveAspectFit
                                        smooth: true
                                        mipmap: true
                                    }
                                    ColumnLayout {
                                        spacing: 3
                                        Layout.fillWidth: true
                                        Text {
                                            text: root._nothingOpen ? "Empieza a programar"
                                                  : "«" + ((root.standalone ? root.standaloneRoot.replace(/[\\/]+$/, "").split(/[\\/]/).pop()
                                                                            : app.projects.current) || "") + "» está abierta"
                                            color: theme.ink
                                            font.pixelSize: theme.title
                                            font.family: theme.ui
                                            font.weight: Font.DemiBold
                                            Layout.fillWidth: true
                                            elide: Text.ElideRight
                                        }
                                        Text {
                                            text: root._nothingOpen
                                                  ? "Abre la carpeta de tu proyecto, o crea un archivo y guárdalo donde quieras."
                                                  : "Elige un archivo del árbol de la izquierda, o crea uno nuevo."
                                            color: theme.ink_faint
                                            font.pixelSize: theme.body
                                            font.family: theme.ui
                                            wrapMode: Text.WordWrap
                                            Layout.fillWidth: true
                                        }
                                    }
                                }

                                GridLayout {
                                    Layout.fillWidth: true
                                    opacity: bienvenida._paso(1)
                                    transform: Translate { y: 12 * (1 - bienvenida._paso(1)) }
                                    columns: bienvenida.width >= 760 && bienvenida.recientes.length > 0 ? 2 : 1
                                    columnSpacing: 32
                                    rowSpacing: 22

                                    ColumnLayout {
                                        Layout.fillWidth: true
                                        Layout.preferredWidth: 1
                                        Layout.alignment: Qt.AlignTop
                                        spacing: 2
                                        RotuloSeccion { text: "EMPEZAR" }
                                        AccionBienvenida {
                                            Layout.fillWidth: true
                                            iconName: "folder"
                                            texto: root._nothingOpen ? "Abrir carpeta…" : "Abrir otra carpeta…"
                                            atajo: root.textoAtajo("carpeta.abrir")
                                            onClicked: openFolderDialog.open()
                                        }
                                        AccionBienvenida {
                                            Layout.fillWidth: true
                                            iconName: "file"
                                            texto: "Abrir archivo…"
                                            atajo: root.textoAtajo("archivo.abrir")
                                            onClicked: root.showOpenFile()
                                        }
                                        AccionBienvenida {
                                            Layout.fillWidth: true
                                            iconName: "plus"
                                            texto: "Nuevo archivo"
                                            atajo: root.textoAtajo("archivo.nuevo")
                                            onClicked: root.newUntitled()
                                        }
                                        AccionBienvenida {
                                            visible: !root._nothingOpen
                                            Layout.fillWidth: true
                                            iconName: "file"
                                            texto: "Ir a un archivo por su nombre"
                                            atajo: root.textoAtajo("paleta.archivos")
                                            onClicked: root.abrirPaleta("")
                                        }
                                        AccionBienvenida {
                                            Layout.fillWidth: true
                                            iconName: "chevron-right"
                                            texto: "Todo lo que CODE sabe hacer"
                                            atajo: root.textoAtajo("paleta.ordenes")
                                            onClicked: root.abrirPaleta(">")
                                        }
                                        AccionBienvenida {
                                            visible: !root._nothingOpen
                                            Layout.fillWidth: true
                                            iconName: "target"
                                            texto: "Buscar nombres, funciones y comentarios"
                                            atajo: root.textoAtajo("buscar.simbolos")
                                            onClicked: root.buscarSimbolos("", "")
                                        }
                                        AccionBienvenida {
                                            visible: !root._nothingOpen
                                            Layout.fillWidth: true
                                            iconName: "search"
                                            texto: "Buscar en el proyecto"
                                            atajo: root.textoAtajo("buscar.proyecto")
                                            onClicked: root.openSearch()
                                        }
                                        AccionBienvenida {
                                            Layout.fillWidth: true
                                            iconName: "terminal"
                                            texto: "Abrir la terminal"
                                            atajo: root.textoAtajo("terminal.alternar")
                                            onClicked: root.terminalOpen = true
                                        }
                                    }

                                    ColumnLayout {
                                        visible: bienvenida.recientes.length > 0
                                        Layout.fillWidth: true
                                        Layout.preferredWidth: 1
                                        Layout.alignment: Qt.AlignTop
                                        spacing: 2
                                        RotuloSeccion { text: "RECIENTES" }
                                        Repeater {
                                            model: bienvenida.recientes
                                            delegate: AccionBienvenida {
                                                required property var modelData
                                                Layout.fillWidth: true
                                                iconName: modelData.kind === "project" ? "quimera" : "folder"
                                                texto: modelData.kind === "project" ? modelData.value
                                                       : modelData.value.replace(/[\\/]+$/, "").split(/[\\/]/).pop()
                                                detalle: modelData.kind === "project" ? "proyecto" : modelData.value
                                                onClicked: root.openRecent(modelData)
                                            }
                                        }
                                    }
                                }

                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 6
                                    opacity: bienvenida._paso(2)
                                    transform: Translate { y: 12 * (1 - bienvenida._paso(2)) }
                                    RotuloSeccion { text: "ATAJOS QUE AHORRAN TIEMPO" }
                                    Flow {
                                        Layout.fillWidth: true
                                        spacing: 8
                                        Repeater {
                                            model: [
                                                {k: root.textoAtajo("buscar.proyecto"), d: "buscar en todos los archivos"},
                                                {k: root.textoAtajo("buscar.reemplazarProyecto"), d: "reemplazar en todos"},
                                                {k: "Alt+clic", d: "otro cursor"},
                                                {k: "Alt+arrastrar", d: "seleccionar en columna"},
                                                {k: root.textoAtajo("cursor.apariciones"), d: "editar todas las apariciones"},
                                                {k: "Ctrl+clic", d: "ir a la definición (o " + root.textoAtajo("codigo.definicion") + ")"},
                                                {k: "F1", d: "todas las órdenes"},
                                                {k: root.textoAtajo("codigo.plegar"), d: "plegar un bloque"},
                                                {k: root.textoAtajo("vista.arbol"), d: "mostrar u ocultar el árbol"},
                                                {k: root.textoAtajo("linea.comentar"), d: "comentar líneas"}
                                            ].filter(function(a) { return a.k !== ""; })
                                            delegate: Rectangle {
                                                required property var modelData
                                                height: 28
                                                width: consejoFila.implicitWidth + 16
                                                radius: 6
                                                color: theme.surface
                                                border.width: 1
                                                border.color: theme.border
                                                Row {
                                                    id: consejoFila
                                                    anchors.centerIn: parent
                                                    spacing: 8
                                                    Atajo { secuencia: modelData.k; anchors.verticalCenter: parent.verticalCenter }
                                                    Text {
                                                        text: modelData.d
                                                        color: theme.ink_dim
                                                        font.pixelSize: theme.small
                                                        font.family: theme.ui
                                                        anchors.verticalCenter: parent.verticalCenter
                                                    }
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }

                        // ── la barra del depurador, flotando sobre el código ──
                        // Compacta y arriba a la derecha: el código de al lado sigue a la vista.
                        Rectangle {
                            id: barraDepurar
                            readonly property bool enPausa: depuracion.estado === "pausa"
                            readonly property bool enError: enPausa && depuracion.motivo === "error"
                            readonly property bool preparando: depuracion.estado === "preparando"
                            visible: root.depurando
                            z: 60
                            //: Al empezar a depurar baja 6 px con fundido (190 ms); al acabar, de golpe.
                            onVisibleChanged: if (visible && theme.reducedMotion !== true) entradaDepurar.restart()
                            transform: Translate { id: depurarY }
                            ParallelAnimation {
                                id: entradaDepurar
                                NumberAnimation { target: barraDepurar; property: "opacity"; from: 0; to: 1; duration: theme.normal; easing.type: Easing.OutCubic }
                                NumberAnimation { target: depurarY; property: "y"; from: -6; to: 0; duration: theme.normal; easing.type: Easing.OutCubic }
                            }
                            anchors.right: parent.right
                            anchors.rightMargin: root.minimapOpen ? 96 : 18
                            anchors.top: parent.top
                            anchors.topMargin: 6
                            height: 28
                            width: barraFila.implicitWidth + 10
                            radius: 6
                            color: theme.overlay
                            border.width: 1
                            border.color: enError ? theme.danger : enPausa ? theme.accent : theme.border_strong

                            Row {
                                id: barraFila
                                anchors.centerIn: parent
                                spacing: 1

                                Row {
                                    anchors.verticalCenter: parent.verticalCenter
                                    spacing: 5
                                    rightPadding: 6
                                    leftPadding: 3
                                    Rectangle {
                                        id: puntoDepurar
                                        width: 6
                                        height: 6
                                        radius: 3
                                        anchors.verticalCenter: parent.verticalCenter
                                        color: barraDepurar.enError ? theme.danger
                                             : barraDepurar.enPausa ? theme.accent : theme.positive
                                        //: Late sólo mientras corre; en pausa, con animaciones reducidas o
                                        //: al pararse, queda entero (antes podía quedarse a medio apagar).
                                        SequentialAnimation on opacity {
                                            id: latido
                                            running: !barraDepurar.enPausa && barraDepurar.visible
                                                     && theme.reducedMotion !== true
                                            loops: Animation.Infinite
                                            NumberAnimation { to: 0.3; duration: 500 }
                                            NumberAnimation { to: 1; duration: 500 }
                                            onRunningChanged: if (!running) puntoDepurar.opacity = 1
                                        }
                                    }
                                    Text {
                                        text: barraDepurar.preparando ? "Preparando…"
                                            : barraDepurar.enError ? "Error · línea " + depuracion.linea
                                            : barraDepurar.enPausa ? "Pausa · línea " + depuracion.linea
                                            : "Ejecutando"
                                        color: barraDepurar.enError ? theme.danger : barraDepurar.enPausa ? theme.accent : theme.ink_dim
                                        font.pixelSize: theme.tiny
                                        font.family: theme.ui
                                        font.weight: Font.DemiBold
                                        anchors.verticalCenter: parent.verticalCenter
                                    }
                                }
                                BotonDepurar {
                                    anchors.verticalCenter: parent.verticalCenter
                                    iconName: barraDepurar.enPausa ? "run" : "pause"
                                    active: barraDepurar.enPausa
                                    enabled: barraDepurar.enPausa || (depuracion.trazado && !barraDepurar.preparando)
                                    tip: barraDepurar.enError ? "Terminar: el programa acaba con este error  (F5)"
                                         : barraDepurar.enPausa ? "Continuar hasta el siguiente punto  (F5)"
                                         : "Pausar donde vaya el programa (con puntos de parada puestos)"
                                    onClicked: depuracion.orden(barraDepurar.enPausa ? "seguir" : "pausar")
                                }
                                BotonDepurar {
                                    anchors.verticalCenter: parent.verticalCenter
                                    iconName: "step-over"
                                    enabled: barraDepurar.enPausa && !barraDepurar.enError
                                    tip: "Pasar por encima: ejecuta esta línea y para en la siguiente  (F10)"
                                    onClicked: depuracion.orden("sobre")
                                }
                                BotonDepurar {
                                    anchors.verticalCenter: parent.verticalCenter
                                    iconName: "step-into"
                                    enabled: barraDepurar.enPausa && !barraDepurar.enError
                                    tip: "Entrar: si esta línea llama a una función tuya, para dentro  (F11)"
                                    onClicked: depuracion.orden("entrar")
                                }
                                BotonDepurar {
                                    anchors.verticalCenter: parent.verticalCenter
                                    iconName: "step-out"
                                    enabled: barraDepurar.enPausa && !barraDepurar.enError
                                    tip: "Salir: termina la función actual y para al volver  (Mayús+F11)"
                                    onClicked: depuracion.orden("salir")
                                }
                                Rectangle { width: 1; height: 12; color: theme.border; anchors.verticalCenter: parent.verticalCenter }
                                BotonDepurar {
                                    anchors.verticalCenter: parent.verticalCenter
                                    iconName: "refresh"
                                    tip: "Reiniciar  (Ctrl+Mayús+F5)"
                                    onClicked: root.reiniciarPython()
                                }
                                BotonDepurar {
                                    anchors.verticalCenter: parent.verticalCenter
                                    iconName: "stop"
                                    danger: true
                                    tip: "Detener  (Mayús+F5)"
                                    onClicked: root.detenerPython()
                                }
                            }
                        }

                        // ── faltan librerías: instalarlas con el mismo Python y ejecutar ──
                        Rectangle {
                            id: tarjetaLibrerias
                            visible: depuracion.estado === "faltan"
                            z: 60
                            anchors.right: parent.right
                            anchors.rightMargin: root.minimapOpen ? 96 : 18
                            anchors.top: parent.top
                            anchors.topMargin: 6
                            width: Math.min(parent.width - 40, 460)
                            height: librariasCol.implicitHeight + 16
                            radius: 6
                            color: theme.overlay
                            border.width: 1
                            border.color: theme.border_strong
                            ColumnLayout {
                                id: librariasCol
                                anchors.fill: parent
                                anchors.margins: 8
                                spacing: 6
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 6
                                    Icon { name: "warning"; size: 11; tint: theme.warning }
                                    Text {
                                        Layout.fillWidth: true
                                        wrapMode: Text.WordWrap
                                        text: "A tu Python " + depuracion.version + " le falta"
                                              + (depuracion.paquetes.length === 1 ? " " : "n ")
                                              + depuracion.paquetes.join(", ")
                                        color: theme.ink
                                        font.pixelSize: theme.small
                                        font.family: theme.ui
                                        font.weight: Font.DemiBold
                                    }
                                    BarButton {
                                        width: 18
                                        height: 18
                                        iconSize: 9
                                        iconName: "close"
                                        tip: "Cancelar"
                                        onClicked: depuracion.olvidar()
                                    }
                                }
                                Text {
                                    Layout.fillWidth: true
                                    wrapMode: Text.WordWrap
                                    text: "El archivo las importa. Se instalan con pip en ese mismo Python y después se ejecuta solo."
                                    color: theme.ink_faint
                                    font.pixelSize: theme.tiny
                                    font.family: theme.ui
                                }
                                Row {
                                    spacing: 6
                                    IconButton {
                                        height: 22
                                        implicitHeight: 22
                                        leftPadding: 9
                                        rightPadding: 9
                                        iconName: "run"
                                        iconSize: 10
                                        text: "Instalar y ejecutar"
                                        accent: true
                                        onClicked: root.instalarLibrerias()
                                    }
                                    IconButton {
                                        height: 22
                                        implicitHeight: 22
                                        leftPadding: 9
                                        rightPadding: 9
                                        text: "Ejecutar igual"
                                        onClicked: depuracion.ejecutarIgual()
                                    }
                                }
                            }
                        }

                        // Todas las pestañas viven a la vez —ocultas salvo la que
                        // enseña cada mitad—, y no se destruyen al cambiar: es lo que
                        // conserva el deshacer y el sitio de scroll de cada una. Un
                        // `Item` y no un `StackLayout`: con el editor dividido se ven DOS.
                        Item {
                            id: editorStack
                            anchors.fill: parent
                            //: El ancho de la mitad izquierda; sin dividir, todo.
                            readonly property real anchoIzquierda: root.dividido
                                ? Math.round(Math.max(220, Math.min(width - 225, (width - 5) * root.fraccionDivision)))
                                : width

                            Repeater {
                                id: editorRepeater
                                model: openTabsModel
                                delegate: Loader {
                                    id: cargaPestana
                                    readonly property int grupoPestana: model.grupo || 0
                                    readonly property bool _aLaVista: index === root._visibleDe(grupoPestana)
                                    //: Su editor existe desde la primera vez que se ve (y ya no se va: guarda el
                                    //: deshacer): una sesión de 13 pestañas creaba 13 editores al abrir CODE para
                                    //: enseñar uno (~0,4 s medidos). Las abiertas a mano, ya. Sin enlace a propósito.
                                    property bool _vista: false
                                    //: Creado al cambiar a ella: oculto e inactivo un instante y luego a la
                                    //: vista, que es como lee y pone el cursor bien (creado ya visible caía
                                    //: una línea más abajo, medido). Mientras se restaura no se decide nada:
                                    //: cada pestaña nueva parecía la visible (ver `_crearVisibles`).
                                    property bool _asentado: true
                                    Component.onCompleted: if (!root._restaurando) _vista = _aLaVista || !model.diferida
                                    on_ALaVistaChanged: if (_aLaVista && !_vista && !root._restaurando) { _asentado = false; _vista = true; }
                                    onLoaded: {
                                        root._alCrearPane(item, model.path);
                                        if (!_asentado) Qt.callLater(function() { cargaPestana._asentado = true; });
                                    }
                                    active: _vista
                                    x: root.dividido && grupoPestana === 1 ? editorStack.anchoIzquierda + 5 : 0
                                    readonly property real _anchoSitio: !root.dividido ? editorStack.width
                                           : grupoPestana === 1 ? editorStack.width - editorStack.anchoIzquierda - 5
                                           : editorStack.anchoIzquierda
                                    //: Oculta y con su editor ya hecho, se queda con el tamaño que tenía: al maximizar
                                    //: o redimensionar sólo se re-maqueta la que se ve (cada pestaña abierta rehacía su
                                    //: editor y su minimapa). Al volver a verse toma el de ahora; sin editor, el vivo.
                                    property real _anchoQuieto: 0
                                    property real _altoQuieto: 0
                                    Binding {
                                        target: cargaPestana; property: "_anchoQuieto"
                                        value: cargaPestana._anchoSitio
                                        when: cargaPestana.visible || cargaPestana.item === null
                                        restoreMode: Binding.RestoreNone
                                    }
                                    Binding {
                                        target: cargaPestana; property: "_altoQuieto"
                                        value: editorStack.height
                                        when: cargaPestana.visible || cargaPestana.item === null
                                        restoreMode: Binding.RestoreNone
                                    }
                                    width: _anchoQuieto
                                    height: _altoQuieto
                                    visible: _aLaVista && _asentado
                                    sourceComponent: EditorPane {
                                        // Escribir en la otra mitad le da el foco (y con él, guardar, buscar…).
                                        // Sólo si se ve: al activarse la ventana, Qt devuelve el foco al editor
                                        // que lo tenía, ya oculto, y un archivo abierto desde ANÁLISIS se cerraba a la vista.
                                        onEnfocado: if (visible && root.currentIndex !== index) root.currentIndex = index
                                        ajuste: root._extAjuste.indexOf(root._extension(model.path)) >= 0
                                        path: model.path
                                        fileRoot: model.fileRoot || ""
                                        untitled: model.untitled || false
                                        cargaDiferida: model.diferida || false
                                        language: model.language
                                        breakpoints: root.puntosDe(diskPath)
                                        lineaEjecucion: root._lineaEjecucionPara(diskPath)
                                        ejecucionError: lineaEjecucion > 0
                                                        && (depuracion.motivo === "error" || root._terminoConError)
                                        errorEjecucion: ejecucionError ? depuracion.error : null
                                        variablesEjecucion: lineaEjecucion > 0 ? depuracion.variables : []
                                        onBreakpointsEdited: function(lines) { root.ponerPuntosDe(diskPath, lines); }
                                        onEditadoTrasError: if (depuracion.estado === "terminado") depuracion.olvidar()
                                        minimapVisible: root.minimapOpen
                                        fontFamily: root.fontFamily
                                        fontPx: root.editorFontPx
                                        accentColor: root.accentColor
                                        conditionalColor: root.conditionalColor
                                        keywordColorValue: root.keywordColorValue
                                        commentColorValue: root.commentColorValue
                                        stringColorValue: root.stringColorValue
                                        numberColorValue: root.numberColorValue
                                        functionColorValue: root.functionColorValue
                                        decoratorColorValue: root.decoratorColorValue
                                        isActive: index === root.currentIndex && cargaPestana._asentado
                                        autosaveEnabled: root.autosaveEnabled
                                        lentesVisibles: root.mostrarUsos
                                        historia: historiaArchivo
                                        motor: motorCodigo
                                        raizCodigo: root._raizBusqueda
                                        autoriaVisible: root.mostrarAutoria
                                        onHistoriaPedida: function(commit, linea) { root.verCommit(commit, linea); }
                                        onAutosaveRequested: {
                                            // Guarda ESTA pestaña, sea o no la
                                            // activa —ver el porqué en la propia
                                            // señal, EditorPane.qml—. Sin toast: el
                                            // autoguardado es silencioso a
                                            // propósito, no un "Guardado" cada
                                            // 1,2 s mientras se teclea sin parar.
                                            var result = escribir("", false);
                                            if (result.ok) {
                                                dirty = false;
                                                diskStamp = result.stamp || "";
                                                diskConflict = false;
                                                refreshDiagnostics();
                                            }
                                        }
                                        onNewlineChanged: {
                                            if (index >= 0 && index < openTabsModel.count) {
                                                openTabsModel.setProperty(index, "newline", newline);
                                            }
                                        }
                                        //: `setProperty` avisa (`dataChanged`) aunque el valor sea el mismo, y `indentLabel`
                                        //: suena al crearse el editor, dentro de la cuenta de `_aLaVista`: sólo si cambia.
                                        onEncodingChanged: {
                                            if (index >= 0 && index < openTabsModel.count
                                                    && openTabsModel.get(index).encoding !== encoding) {
                                                openTabsModel.setProperty(index, "encoding", encoding);
                                            }
                                        }
                                        onIndentLabelChanged: {
                                            if (index >= 0 && index < openTabsModel.count
                                                    && openTabsModel.get(index).sangria !== indentLabel) {
                                                openTabsModel.setProperty(index, "sangria", indentLabel);
                                            }
                                        }
                                        onDirtyChanged: {
                                            if (index >= 0 && index < openTabsModel.count) {
                                                openTabsModel.setProperty(index, "dirty", dirty);
                                            }
                                        }
                                        onZoomInRequested: root.zoomIn()
                                        onZoomOutRequested: root.zoomOut()
                                        onSaveRequested: root.save()
                                        onOpenRequested: function(path, line) { root.openFile(path, line); }
                                        onResultsReady: function(title, results, footer) {
                                            root.showResults(title, results, {footer: footer});
                                        }
                                        onRenameRequested: function(path, word) {
                                            renameDialog.fromPath = path;
                                            renameDialog.wordToRename = word;
                                            renameDialog.open();
                                        }
                                        onNotify: function(message) { root.flash(message); }
                                        onRelacionadoPedido: function(nombre, linea) { root.verRelacionado(nombre, diskPath, linea); }
                                    }
                                }
                            }

                            // El asa entre las dos mitades: arrastrar reparte el ancho; doble clic, a partes iguales.
                            Item {
                                id: asaDivision
                                visible: root.dividido
                                x: editorStack.anchoIzquierda
                                width: 5
                                height: parent.height
                                // Como las asas de los paneles (`asa`): una raya que engorda al tocarla.
                                Rectangle {
                                    anchors.centerIn: parent
                                    width: asaMouse.pressed || asaMouse.containsMouse ? 2 : 1
                                    height: parent.height
                                    color: asaMouse.pressed ? theme.accent
                                         : asaMouse.containsMouse ? theme.border_strong : theme.border
                                    Behavior on color { ColorAnimation { duration: theme.fast } }
                                }
                                MouseArea {
                                    id: asaMouse
                                    anchors.fill: parent
                                    anchors.leftMargin: -2
                                    anchors.rightMargin: -2
                                    hoverEnabled: true
                                    cursorShape: Qt.SplitHCursor
                                    onPositionChanged: function(mouse) {
                                        if (!pressed) return;
                                        var x = mapToItem(editorStack, mouse.x, 0).x;
                                        root.fraccionDivision = Math.max(0.15, Math.min(0.85, x / Math.max(1, editorStack.width)));
                                    }
                                    onDoubleClicked: root.fraccionDivision = 0.5
                                    ToolTip.visible: containsMouse && !pressed
                                    ToolTip.delay: 700
                                    ToolTip.text: "Arrastra para repartir el ancho · doble clic: a partes iguales"
                                }
                            }
                        }
                    }

                    Item {
                        id: huecoTerminal
                        SplitView.preferredHeight: 260
                        visible: root._terminalDentro

                        // La terminal no se compila ni se crea hasta que se abre o se usa
                        // (ejecutar, compilar): ~0,2 s menos al abrir CODE. Ver `_terminal()`.
                        Loader {
                            id: terminalCarga
                            parent: root.suelto("terminal") ? ventanaTerminal.hueco : huecoTerminal
                            anchors.fill: parent
                            visible: root.terminalOpen
                            active: false
                            source: active ? "TerminalDock.qml" : ""
                            //: Al abrirla, su contenido aparece con un fundido corto y 6 px de subida
                            //: (110 ms); el hueco no se anima: crecer el panel re-maquetaría el editor.
                            opacity: root.terminalOpen ? 1 : 0
                            Behavior on opacity { NumberAnimation { duration: theme.fast; easing.type: Easing.OutCubic } }
                            transform: Translate {
                                y: root.terminalOpen || theme.reducedMotion === true ? 0 : 6
                                Behavior on y { NumberAnimation { duration: theme.fast; easing.type: Easing.OutCubic } }
                            }
                        }
                        Binding { target: terminalCarga.item; property: "puedeSoltar"; value: !root.suelto("terminal"); when: terminalCarga.item !== null }
                        Binding { target: terminalCarga.item; property: "cwd"; value: root.standalone ? root.standaloneRoot : root._projectRoot(); when: terminalCarga.item !== null }
                        Binding {
                            target: terminalCarga.item
                            property: "editorDir"
                            when: terminalCarga.item !== null
                            value: {
                                root.currentIndex;
                                var pane = root._activePane();
                                return pane && pane.path ? pane.path.replace(/[\\/][^\\/]*$/, "") : "";
                            }
                        }
                        Binding { target: terminalCarga.item; property: "atajoReiniciar"; value: root.textoAtajo("ejecutar.reiniciar"); when: terminalCarga.item !== null }
                        Binding { target: terminalCarga.item; property: "loadProfile"; value: root.terminalProfile; when: terminalCarga.item !== null }
                        Binding { target: terminalCarga.item; property: "motor"; value: motorCodigo; when: terminalCarga.item !== null }
                        Connections {
                            target: terminalCarga.item
                            function onSoltarPedido() { root.soltarPanel("terminal"); }
                            function onOpenPathRequested(path, line) { root.openFile(path, line); }
                            function onProgramFinished(key, code) { root._alTerminarPrograma(key, code); }
                            function onRerunRequested(key) { root._volverAEjecutar(key); }
                            function onHideRequested() {
                                root.terminalOpen = false;
                                var pane = root._activePane();
                                if (pane) pane.focusEditor();
                            }
                        }
                    }

                    Item {
                        id: huecoResultados
                        SplitView.preferredHeight: 220
                        visible: root._resultadosDentro

                        ReferencesPanel {
                            id: referencesPanel
                            parent: root.suelto("resultados") ? ventanaResultados.hueco : huecoResultados
                            anchors.fill: parent
                            visible: root.referencesOpen
                            puedeSoltar: !root.suelto("resultados")
                            onSoltarPedido: root.soltarPanel("resultados")
                            title: root.referencesTitle
                            results: root.referencesData
                            searchable: root.referencesSearchable
                            replaceMode: root.referencesMode === "replace"
                            modeLabel: ({replace: "REEMPLAZAR", search: "BUSCAR", problems: "PROBLEMAS",
                                         compilacion: "COMPILAR"})[root.referencesMode]
                                       || (root.referencesSearchable ? "BUSCAR" : "RESULTADOS")
                            searchPlaceholder: replaceMode ? "buscar en todos los archivos…  (Intro)"
                                                           : "buscar texto en el proyecto…  (Intro)"
                            footer: root.referencesFooter
                            // Los del enlazador no tienen archivo: se leen, no se abren.
                            onJumpRequested: function(path, line) { if (path) root.openFile(root._pathForTab(path), line); }
                            onCloseRequested: root.referencesOpen = false
                            onSearchSubmitted: function(query) {
                                if (replaceMode) root.runReplacePreview(query, replaceText);
                                else root.runSearch(query);
                            }
                            onReplaceRequested: root.applyReplace(searchQuery, replaceText)
                            onUndoRequested: root.undoReplace()
                        }
                    }
                }
            }

            // esquema del archivo: lo que declara, en el orden en que
            // aparece —de la pestaña ACTIVA—.
            Item {
                id: columnaDerecha
                SplitView.preferredWidth: root._outlineAncho
                SplitView.minimumWidth: 160
                visible: root._derechaVisible

                ColumnLayout {
                    id: outlineCol
                    parent: root.suelto("esquema") ? ventanaEsquema.hueco : columnaDerecha
                    anchors.fill: parent
                    spacing: 0

                    Rectangle {
                        visible: !root._panelDepuracion
                        Layout.fillWidth: true
                        Layout.preferredHeight: root._barHeight
                        color: theme.surface

                        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }

                        // Dos pestañas: lo que declara el archivo y su historia; la elegida, en bloque blanco.
                        Row {
                            anchors.left: parent.left
                            anchors.leftMargin: 6
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: 2
                            Repeater {
                                model: [{id: "esquema", texto: "ESQUEMA", tip: "Lo que declara el archivo"},
                                        {id: "historia", texto: "HISTORIA",
                                         tip: "Quién cambió el archivo, cuándo y qué  (" + root.textoAtajo("historia.ver") + ")"}]
                                delegate: Rectangle {
                                    id: pestanaDerecha
                                    required property var modelData
                                    readonly property bool elegida: root.panelDerecho === modelData.id
                                    width: pestanaDerechaTexto.implicitWidth + 14
                                    height: 18
                                    radius: theme.radius_small
                                    color: elegida ? theme.accent : pestanaDerechaMouse.containsMouse ? theme.raised : "transparent"
                                    Text {
                                        id: pestanaDerechaTexto
                                        anchors.centerIn: parent
                                        text: pestanaDerecha.modelData.texto
                                        color: pestanaDerecha.elegida ? theme.ink_inverse
                                             : pestanaDerechaMouse.containsMouse ? theme.ink : theme.ink_dim
                                        font.pixelSize: theme.tiny
                                        font.family: theme.ui
                                        font.weight: Font.DemiBold
                                        font.letterSpacing: 1.1
                                    }
                                    MouseArea {
                                        id: pestanaDerechaMouse
                                        anchors.fill: parent
                                        hoverEnabled: true
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: root.verPanelDerecho(pestanaDerecha.modelData.id)
                                    }
                                    ToolTip.visible: pestanaDerechaMouse.containsMouse
                                    ToolTip.delay: 700
                                    ToolTip.text: pestanaDerecha.modelData.tip
                                }
                            }
                        }
                        Text {
                            visible: root.panelDerecho === "esquema" && outline.count > 0
                            anchors.right: parent.right
                            anchors.rightMargin: theme.space_3 + (soltarEsquema.visible ? 22 : 0)
                            anchors.verticalCenter: parent.verticalCenter
                            text: outline.count
                            color: theme.ink_faint
                            font.pixelSize: theme.tiny
                            font.family: theme.mono
                        }
                        BarButton {
                            visible: root.panelDerecho === "historia" && root.rutaDisco !== ""
                            anchors.right: parent.right
                            anchors.rightMargin: 2 + (soltarEsquema.visible ? 24 : 0)
                            anchors.verticalCenter: parent.verticalCenter
                            iconName: "refresh"
                            tip: "Volver a leer la historia"
                            onClicked: historiaArchivo.cargar(root.rutaDisco, true)
                        }
                        BarButton {
                            id: soltarEsquema
                            visible: !root.suelto("esquema")
                            anchors.right: parent.right
                            anchors.rightMargin: 2
                            anchors.verticalCenter: parent.verticalCenter
                            iconName: "external"
                            iconSize: 11
                            tip: "Soltar en una ventana aparte"
                            onClicked: root.soltarPanel("esquema")
                        }
                    }

                    HistoriaPanel {
                        id: historiaPanel
                        visible: !root._panelDepuracion && root.panelDerecho === "historia"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        historia: historiaArchivo
                        pane: root._activePane()
                        ruta: root.rutaDisco
                        funcion: root._funcionActual
                        onAbrir: function(commit, modo) {
                            var p = root._activePane();
                            if (p) p.abrirComparacion(commit, modo, modo === "local" ? p.currentLine : 0);
                        }
                        onRestaurar: function(commit) {
                            var p = root._activePane();
                            if (p) p.abrirComparacion(commit, "ahora", 0, true);
                        }
                    }

                    ListView {
                        id: outline
                        visible: !root._panelDepuracion && root.panelDerecho === "esquema"
                        Layout.topMargin: theme.space_1
                        boundsBehavior: Flickable.StopAtBounds
                        flickDeceleration: 3000
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        spacing: 1
                        // Directo de `root.path`: se recalcula solo en cuanto
                        // cambia de pestaña o se guarda, sin que nadie tenga que
                        // acordarse de llamar a un `reload()` a mano.
                        model: root._simbolos
                        ScrollBar.vertical: ThinScrollBar {}

                        delegate: Rectangle {
                            id: filaEsquema
                            readonly property var partes: root.partesDeSimbolo(modelData)
                            readonly property bool actual: root._simboloActual === modelData.line
                            width: outline.width
                            height: 22
                            radius: theme.radius_small
                            color: oHover.containsMouse ? theme.raised
                                 : actual ? Qt.rgba(root.accentColor.r, root.accentColor.g, root.accentColor.b, 0.10)
                                 : "transparent"
                            Behavior on color { ColorAnimation { duration: theme.fast } }

                            Rectangle {
                                visible: filaEsquema.actual
                                width: 2
                                height: parent.height - 8
                                radius: 1
                                anchors.verticalCenter: parent.verticalCenter
                                color: theme.accent
                            }
                            Rectangle {
                                id: tipoEsquema
                                x: 10 + filaEsquema.partes.nivel * 12
                                width: 14
                                height: 14
                                radius: 3
                                anchors.verticalCenter: parent.verticalCenter
                                color: Qt.rgba(root.colorDeTipo(modelData.kind).r, root.colorDeTipo(modelData.kind).g,
                                               root.colorDeTipo(modelData.kind).b, 0.16)
                                Text {
                                    anchors.centerIn: parent
                                    text: root.letraDeTipo(modelData.kind)
                                    color: root.colorDeTipo(modelData.kind)
                                    font.pixelSize: 9
                                    font.family: theme.mono
                                    font.weight: Font.Bold
                                }
                            }
                            Text {
                                anchors.left: tipoEsquema.right
                                anchors.leftMargin: 7
                                anchors.right: parent.right
                                anchors.rightMargin: 8
                                anchors.verticalCenter: parent.verticalCenter
                                elide: Text.ElideRight
                                text: filaEsquema.partes.nombre
                                font.pixelSize: theme.small
                                font.family: theme.mono
                                color: filaEsquema.actual ? theme.ink : theme.ink_dim
                            }
                            MouseArea {
                                id: oHover
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: root.jumpTo(modelData.line)
                            }
                            ToolTip.visible: oHover.containsMouse
                            ToolTip.delay: 500
                            ToolTip.text: modelData.kind + "  ·  línea " + modelData.line
                                          + (modelData.sig ? "\n" + modelData.sig : "")
                        }

                        Text {
                            anchors.centerIn: parent
                            visible: outline.count === 0
                            text: root.path === "" ? "Abre un archivo para ver\nsu esquema."
                                                   : "Este archivo no declara\nclases ni funciones."
                            horizontalAlignment: Text.AlignHCenter
                            color: theme.ink_faint
                            font.pixelSize: theme.small
                            font.family: theme.ui
                        }
                    }

                    // ── DEPURACIÓN: el resultado, las variables, la pila y los puntos ──
                    Rectangle {
                        visible: root._panelDepuracion
                        Layout.fillWidth: true
                        Layout.preferredHeight: root._barHeight
                        color: theme.surface
                        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }
                        Row {
                            anchors.left: parent.left
                            anchors.leftMargin: theme.space_3
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: 6
                            Icon { name: "bug"; size: 12; tint: theme.ink_dim; anchors.verticalCenter: parent.verticalCenter }
                            Text {
                                text: "DEPURACIÓN"
                                color: theme.ink_dim
                                font.pixelSize: theme.tiny
                                font.family: theme.ui
                                font.weight: Font.DemiBold
                                font.letterSpacing: 1.1
                                anchors.verticalCenter: parent.verticalCenter
                            }
                        }
                        BarButton {
                            visible: !root.depurando
                            anchors.right: parent.right
                            anchors.rightMargin: 4
                            anchors.verticalCenter: parent.verticalCenter
                            iconName: "close"
                            tip: "Cerrar y volver al esquema"
                            onClicked: depuracion.olvidar()
                        }
                    }

                    ColumnLayout {
                        visible: root._panelDepuracion
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.leftMargin: 8
                        Layout.rightMargin: 8
                        Layout.topMargin: 8
                        spacing: 8

                        // Cómo terminó.
                        Rectangle {
                            id: tarjetaResultado
                            readonly property var res: depuracion.resultado
                            readonly property bool conError: root._terminoConError
                            readonly property color tinta: conError ? theme.danger
                                                         : res.detenido ? theme.ink_faint : theme.positive
                            visible: depuracion.estado === "terminado"
                            Layout.fillWidth: true
                            implicitHeight: resultadoCol.implicitHeight + 16
                            radius: 6
                            color: Qt.rgba(tinta.r, tinta.g, tinta.b, 0.10)
                            border.width: 1
                            border.color: Qt.rgba(tinta.r, tinta.g, tinta.b, 0.45)
                            ColumnLayout {
                                id: resultadoCol
                                anchors.fill: parent
                                anchors.margins: 8
                                spacing: 4
                                Text {
                                    Layout.fillWidth: true
                                    wrapMode: Text.WordWrap
                                    text: tarjetaResultado.conError
                                          ? "✗ " + root._errorFinal.tipo + " en la línea " + root._errorFinal.linea
                                          : tarjetaResultado.res.detenido ? "■ Detenido"
                                          : tarjetaResultado.res.codigo === 0 ? "✓ Terminó sin errores"
                                          : "Terminó con código " + tarjetaResultado.res.codigo
                                    color: tarjetaResultado.tinta
                                    font.pixelSize: theme.small
                                    font.family: theme.ui
                                    font.weight: Font.DemiBold
                                }
                                Text {
                                    visible: tarjetaResultado.conError
                                    Layout.fillWidth: true
                                    wrapMode: Text.WordWrap
                                    text: root._errorFinal.explicacion || ""
                                    color: theme.ink_dim
                                    font.pixelSize: theme.small
                                    font.family: theme.ui
                                }
                                Text {
                                    visible: !tarjetaResultado.conError && !tarjetaResultado.res.detenido
                                    text: "en " + Number(tarjetaResultado.res.segundos || 0).toFixed(2) + " s"
                                    color: theme.ink_faint
                                    font.pixelSize: theme.tiny
                                    font.family: theme.ui
                                }
                                Text {
                                    visible: tarjetaResultado.conError
                                    text: "Ir a la línea"
                                    color: irMouse.containsMouse ? theme.accent : theme.ink_dim
                                    font.pixelSize: theme.tiny
                                    font.family: theme.ui
                                    font.underline: true
                                    MouseArea {
                                        id: irMouse
                                        anchors.fill: parent
                                        hoverEnabled: true
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: root._irALinea(root._errorFinal.archivo, root._errorFinal.linea)
                                    }
                                }
                            }
                        }
                        Text {
                            visible: depuracion.estado === "corriendo" || depuracion.estado === "preparando"
                                     || depuracion.estado === "faltan"
                            Layout.fillWidth: true
                            wrapMode: Text.WordWrap
                            text: depuracion.estado === "preparando" ? "Buscando tu Python y comprobando las librerías…"
                                : depuracion.estado === "faltan" ? "Faltan librerías: " + depuracion.paquetes.join(", ")
                                  + ". Instálalas desde el aviso de arriba."
                                : "Ejecutando con Python " + depuracion.version
                                  + ". Si el programa te pide datos, escríbelos en la terminal de abajo."
                            color: theme.ink_faint
                            font.pixelSize: theme.small
                            font.family: theme.ui
                        }

                        RotuloSeccion {
                            visible: depuracion.variables.length > 0
                            text: "VARIABLES" + (depuracion.funcion && depuracion.funcion !== "<module>"
                                                 ? "  ·  en " + depuracion.funcion + "()" : "")
                        }
                        ListView {
                            id: listaVariables
                            visible: depuracion.variables.length > 0
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.minimumHeight: 44
                            clip: true
                            boundsBehavior: Flickable.StopAtBounds
                            model: depuracion.variables
                            ScrollBar.vertical: ThinScrollBar {}
                            delegate: Rectangle {
                                id: filaVariable
                                required property var modelData
                                readonly property bool cambiada: !!root._varsCambiadas[modelData.nombre]
                                width: listaVariables.width
                                height: 22
                                radius: 4
                                color: varMouse.containsMouse ? theme.raised
                                     : cambiada ? theme.accent_soft : "transparent"
                                Text {
                                    id: nombreVariable
                                    x: 6
                                    width: Math.min(implicitWidth, filaVariable.width * 0.42)
                                    anchors.verticalCenter: parent.verticalCenter
                                    elide: Text.ElideRight
                                    text: filaVariable.modelData.nombre
                                    color: theme.ink
                                    font.pixelSize: theme.small
                                    font.family: theme.mono
                                }
                                Text {
                                    anchors.left: nombreVariable.right
                                    anchors.leftMargin: 6
                                    anchors.right: parent.right
                                    anchors.rightMargin: 6
                                    anchors.verticalCenter: parent.verticalCenter
                                    elide: Text.ElideRight
                                    textFormat: Text.PlainText
                                    text: "= " + filaVariable.modelData.valor
                                    color: filaVariable.cambiada ? theme.accent : theme.ink_dim
                                    font.pixelSize: theme.small
                                    font.family: theme.mono
                                }
                                MouseArea { id: varMouse; anchors.fill: parent; hoverEnabled: true }
                                ToolTip.visible: varMouse.containsMouse
                                ToolTip.delay: 400
                                ToolTip.text: filaVariable.modelData.nombre + "  ·  " + filaVariable.modelData.tipo
                                              + (filaVariable.cambiada ? "  ·  cambió en este paso" : "")
                                              + "\n" + filaVariable.modelData.valor
                            }
                        }
                        Item {
                            visible: !listaVariables.visible
                            Layout.fillHeight: true
                            Layout.fillWidth: true
                        }

                        RotuloSeccion {
                            visible: depuracion.pila.length > 1
                            text: "LLAMADAS"
                        }
                        Repeater {
                            model: depuracion.pila.length > 1 ? depuracion.pila.slice(0, 6) : []
                            delegate: Rectangle {
                                required property var modelData
                                required property int index
                                Layout.fillWidth: true
                                implicitHeight: 22
                                radius: 4
                                color: pilaMouse.containsMouse ? theme.raised : index === 0 ? theme.accent_soft : "transparent"
                                Text {
                                    anchors.left: parent.left
                                    anchors.leftMargin: 6
                                    anchors.right: parent.right
                                    anchors.rightMargin: 6
                                    anchors.verticalCenter: parent.verticalCenter
                                    elide: Text.ElideMiddle
                                    text: (modelData.funcion === "<module>" ? "(el archivo)" : modelData.funcion + "()")
                                          + "   " + modelData.archivo.split("/").pop() + ":" + modelData.linea
                                    color: index === 0 ? theme.ink : theme.ink_dim
                                    font.pixelSize: theme.small
                                    font.family: theme.mono
                                }
                                MouseArea {
                                    id: pilaMouse
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: root._irALinea(modelData.archivo, modelData.linea)
                                }
                            }
                        }

                        RotuloSeccion { text: "PUNTOS DE PARADA" }
                        Text {
                            visible: root._listaPuntos.length === 0
                            Layout.fillWidth: true
                            wrapMode: Text.WordWrap
                            text: "Haz clic a la izquierda de un número de línea (o pulsa F9) y el programa se parará ahí."
                            color: theme.ink_faint
                            font.pixelSize: theme.tiny
                            font.family: theme.ui
                            bottomPadding: 8
                        }
                        Repeater {
                            model: root._listaPuntos
                            delegate: Rectangle {
                                required property var modelData
                                Layout.fillWidth: true
                                implicitHeight: 22
                                radius: 4
                                color: puntoFilaMouse.containsMouse ? theme.raised : "transparent"
                                Rectangle {
                                    x: 7
                                    anchors.verticalCenter: parent.verticalCenter
                                    width: 8
                                    height: 8
                                    radius: 4
                                    color: theme.danger
                                }
                                Text {
                                    x: 22
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: modelData.nombre + ":" + modelData.linea
                                    color: theme.ink_dim
                                    font.pixelSize: theme.small
                                    font.family: theme.mono
                                }
                                MouseArea {
                                    id: puntoFilaMouse
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: root._irALinea(modelData.ruta, modelData.linea)
                                }
                                BarButton {
                                    visible: puntoFilaMouse.containsMouse || hovered
                                    anchors.right: parent.right
                                    anchors.verticalCenter: parent.verticalCenter
                                    width: 20
                                    height: 20
                                    iconSize: 10
                                    iconName: "close"
                                    tip: "Quitar este punto"
                                    onClicked: root.ponerPuntosDe(modelData.ruta,
                                        root.puntosDe(modelData.ruta).filter(function(n) { return n !== modelData.linea; }))
                                }
                            }
                        }
                        Item { Layout.preferredHeight: 6 }
                    }
                }
            }
        }

        // ── pie: qué archivo, en qué lenguaje, dónde está el cursor ───────
        // Línea, sangría, codificación y saltos de línea son los del archivo y se pueden cambiar:
        // cada uno es un `PieBoton` que abre «Ir a la línea» o su menú (`abrirMenuDelPie`).
        Rectangle {
            id: pieFondo
            visible: !root.modoMini
            Layout.fillWidth: true
            Layout.preferredHeight: 24
            color: theme.surface

            Rectangle { width: parent.width; height: 1; color: theme.border }

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: theme.space_3
                anchors.rightMargin: theme.space_3
                spacing: theme.space_4

                //: Al guardar, «guardado» se enciende en blanco y se apaga despacio (~1 s): se
                //: ve que el guardado llegó sin mirar el aviso. Sólo color: el pie no se mueve.
                Text {
                    id: pieGuardado
                    property real _brillo: 0
                    function destello() { destelloGuardado.restart(); }
                    visible: root.path !== ""
                    text: root.dirty ? "●  sin guardar" : "guardado"
                    color: root.dirty ? theme.ink
                         : Qt.tint(theme.ink_faint, Qt.rgba(theme.ink.r, theme.ink.g, theme.ink.b, _brillo))
                    font.pixelSize: theme.small
                    font.family: theme.ui
                    SequentialAnimation {
                        id: destelloGuardado
                        NumberAnimation { target: pieGuardado; property: "_brillo"; to: 1; duration: theme.fast }
                        PauseAnimation { duration: 600 }
                        NumberAnimation { target: pieGuardado; property: "_brillo"; to: 0; duration: theme.slow; easing.type: Easing.OutCubic }
                    }
                }

                // Cómo va la ejecución; un clic abre la terminal.
                Item {
                    id: estadoEjecucion
                    readonly property var res: depuracion.resultado
                    readonly property color tinta: depuracion.estado === "pausa"
                        ? (depuracion.motivo === "error" ? theme.danger : theme.accent)
                        : depuracion.estado === "corriendo" || depuracion.estado === "preparando" ? theme.positive
                        : depuracion.estado === "faltan" ? theme.warning
                        : root._terminoConError ? theme.danger : res.detenido ? theme.ink_faint : theme.positive
                    visible: depuracion.estado !== ""
                    Layout.preferredWidth: estadoEjecucionFila.implicitWidth
                    Layout.fillHeight: true
                    Row {
                        id: estadoEjecucionFila
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 5
                        Icon {
                            name: depuracion.estado === "pausa" ? "pause"
                                  : depuracion.estado === "corriendo" || depuracion.estado === "preparando" ? "run"
                                  : depuracion.estado === "faltan" ? "warning"
                                  : root._terminoConError ? "warning" : estadoEjecucion.res.detenido ? "stop" : "check"
                            size: 11
                            tint: estadoEjecucion.tinta
                            anchors.verticalCenter: parent.verticalCenter
                        }
                        Text {
                            text: depuracion.estado === "preparando" ? "Preparando Python…"
                                : depuracion.estado === "faltan" ? "Faltan librerías: " + depuracion.paquetes.join(", ")
                                : depuracion.estado === "corriendo" ? "Ejecutando " + root._ejecutando.split("/").pop()
                                  + (depuracion.version ? " · Python " + depuracion.version : "")
                                : depuracion.estado === "pausa"
                                  ? (depuracion.motivo === "error" ? "Error en la línea " : "En pausa · línea ") + depuracion.linea
                                : root._terminoConError
                                  ? root._errorFinal.tipo + " · línea " + root._errorFinal.linea
                                : estadoEjecucion.res.detenido ? "Detenido"
                                : estadoEjecucion.res.codigo === 0
                                  ? "Terminó bien · " + Number(estadoEjecucion.res.segundos || 0).toFixed(2) + " s"
                                : "Terminó con código " + estadoEjecucion.res.codigo
                            color: estadoEjecucion.tinta
                            font.pixelSize: theme.small
                            font.family: theme.ui
                            anchors.verticalCenter: parent.verticalCenter
                        }
                    }
                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: root.terminalOpen = true
                    }
                }

                // La rama de git y cuántos archivos tienen cambios sin commit.
                Row {
                    id: ramaGit
                    visible: root.gitInfo.branch !== ""
                    spacing: 5
                    Layout.alignment: Qt.AlignVCenter
                    Icon {
                        name: "branch"
                        size: 12
                        tint: theme.ink_faint
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    Text {
                        text: root.gitInfo.branch
                        color: theme.ink_dim
                        font.pixelSize: theme.small
                        font.family: theme.mono
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    Text {
                        visible: root.gitInfo.changes > 0
                        text: "·  " + root.gitInfo.changes + (root.gitInfo.changes === 1 ? " cambio" : " cambios")
                        color: theme.ink_faint
                        font.pixelSize: theme.small
                        font.family: theme.ui
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }

                // Los avisos de ESTE archivo —capas rotas y ciclos—, que ya
                // se calculan para pintar el margen izquierdo y hasta ahora
                // no se decían en ningún sitio donde se vieran: había que
                // encontrar el triangulito en el margen para enterarse de que
                // había algo. Pulsa y abre el panel de problemas.
                Item {
                    visible: root.path !== "" && root._fileProblems > 0
                    Layout.preferredWidth: avisos.implicitWidth + 12
                    Layout.fillHeight: true

                    Rectangle {
                        anchors.fill: parent
                        anchors.topMargin: 2
                        anchors.bottomMargin: 2
                        radius: theme.radius_small
                        color: avisoMouse.containsMouse ? theme.raised : "transparent"
                        Behavior on color { ColorAnimation { duration: theme.fast } }
                    }
                    Row {
                        id: avisos
                        anchors.centerIn: parent
                        spacing: 5
                        Icon {
                            name: "warning"
                            size: 11
                            tint: theme.warning
                            anchors.verticalCenter: parent.verticalCenter
                        }
                        Text {
                            text: root._fileProblems
                            color: theme.warning
                            font.pixelSize: theme.small
                            font.family: theme.mono
                            anchors.verticalCenter: parent.verticalCenter
                        }
                    }
                    MouseArea {
                        id: avisoMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: root.toggleProblems()
                        ToolTip.visible: containsMouse
                        ToolTip.delay: 400
                        ToolTip.text: root._fileProblems === 1
                            ? "1 aviso en este archivo — capas o ciclos"
                            : root._fileProblems + " avisos en este archivo — capas o ciclos"
                    }
                }

                Item { Layout.fillWidth: true }

                // El zoom vive aquí, como en VS Code: en la banda de pestañas
                // quitaba sitio a las pestañas, que es lo que se mira ahí.
                Row {
                    //: En una imagen manda el zoom del visor; éste es el de la letra.
                    visible: !root._pieCompacto && root.language !== "Imagen"
                    spacing: 2
                    Layout.alignment: Qt.AlignVCenter
                    IconButton {
                        width: 20
                        height: 20
                        leftPadding: 4
                        rightPadding: 4
                        iconSize: 11
                        iconName: "zoom-out"
                        tip: "Alejar  (Ctrl+-  ·  Ctrl+rueda)"
                        enabled: root.fontScale > root._minFontScale
                        onClicked: root.zoomOut()
                    }
                    Text {
                        text: Math.round(root.fontScale * 100) + "%"
                        color: zoomResetMouse.containsMouse ? theme.ink : theme.ink_faint
                        font.pixelSize: theme.small
                        font.family: theme.mono
                        anchors.verticalCenter: parent.verticalCenter
                        horizontalAlignment: Text.AlignHCenter
                        width: 34
                        MouseArea {
                            id: zoomResetMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: root.zoomReset()
                            ToolTip.visible: containsMouse
                            ToolTip.delay: 500
                            ToolTip.text: "Restablecer el zoom  (Ctrl+0)"
                        }
                    }
                    IconButton {
                        width: 20
                        height: 20
                        leftPadding: 4
                        rightPadding: 4
                        iconSize: 11
                        iconName: "zoom-in"
                        tip: "Acercar  (Ctrl++  ·  Ctrl+rueda)"
                        enabled: root.fontScale < root._maxFontScale
                        onClicked: root.zoomIn()
                    }
                }
                Rectangle {
                    visible: !root._pieCompacto && root.language !== "Imagen"
                    Layout.preferredWidth: 1
                    Layout.preferredHeight: 12
                    Layout.alignment: Qt.AlignVCenter
                    color: theme.border
                }

                //: Una imagen no tiene líneas ni codificación: su pie lo lleva el visor. Con el pie
                //: compacto sólo queda la posición.
                RowLayout {
                    visible: root.path !== "" && root.language !== "Imagen"
                    spacing: 2
                    Layout.fillHeight: true

                    PieBoton {
                        id: pieLinea
                        texto: "Ln " + (root._activePane() ? root._activePane().currentLine : 1)
                               + ", Col " + (root._activePane() ? root._activePane().currentColumn : 1)
                        plantilla: "Ln 00000, Col 000"
                        alDerecha: true
                        tip: "Ir a la línea…  (" + root.textoAtajo("ir.linea") + ")"
                        Layout.fillHeight: true
                        onPulsado: root.irALinea()
                    }
                    //: Con algo seleccionado, cuántos caracteres (sale a la izquierda de la posición).
                    Text {
                        readonly property int largo: root._activePane() ? (root._activePane().seleccionLargo || 0) : 0
                        visible: largo > 0
                        text: "Selección: " + largo
                        color: theme.ink_dim
                        font.pixelSize: theme.small
                        font.family: theme.mono
                        Layout.alignment: Qt.AlignVCenter
                    }
                    PieBoton {
                        id: pieSangria
                        visible: !root._pieCompacto
                        texto: root.sangria
                        tip: "Sangría: " + root.sangria + (root._activePane() ? " (" + root._activePane().indentPorQue + ")" : "")
                             + ". Pulsa para cambiarla"
                        Layout.fillHeight: true
                        onPulsado: root.orden("sangria.cambiar")
                    }
                    PieBoton {
                        id: pieCodificacion
                        visible: !root._pieCompacto
                        texto: root.encoding
                        tip: "Codificación del archivo (" + root.encoding + "). Pulsa para reabrirlo o guardarlo con otra"
                        Layout.fillHeight: true
                        onPulsado: root.orden("archivo.codificacion")
                    }
                    PieBoton {
                        id: pieSaltos
                        visible: !root._pieCompacto
                        texto: root.newline
                        tip: "Saltos de línea del archivo (" + root.newline + "). Pulsa para cambiarlos"
                        Layout.fillHeight: true
                        onPulsado: root.orden("archivo.saltos")
                    }
                }
                Rectangle {
                    visible: root.path !== "" && root.language !== ""
                    Layout.preferredWidth: 1
                    Layout.preferredHeight: 12
                    Layout.alignment: Qt.AlignVCenter
                    color: theme.border
                }
                //: El lenguaje con su logo, el mismo que el árbol. Escrito
                //: solo era la palabra más olvidable del pie; con el logo
                //: delante se reconoce sin leerlo.
                Image {
                    visible: root.language !== "" && source != ""
                    source: root.language ? app.languageIcon(root.language) : ""
                    Layout.preferredWidth: 13
                    Layout.preferredHeight: 13
                    Layout.alignment: Qt.AlignVCenter
                    sourceSize.width: 13 * Screen.devicePixelRatio
                    sourceSize.height: 13 * Screen.devicePixelRatio
                    fillMode: Image.PreserveAspectFit
                    smooth: true
                    mipmap: true
                    opacity: 0.9
                }
                Text {
                    visible: root.language !== ""
                    text: root.language
                    color: theme.ink_dim
                    font.pixelSize: theme.small
                    font.family: theme.ui
                    font.weight: Font.DemiBold
                }
                Text {
                    visible: openTabsModel.count > 1 && !root._pieCompacto
                    text: (root.currentIndex + 1) + " / " + openTabsModel.count
                    color: theme.ink_faint
                    font.pixelSize: theme.small
                    font.family: theme.mono
                }
            }
        }
    }

    // Cambiar de carpeta/proyecto SIN salir de CODE —el botón de la barra
    // superior—: antes sólo se podía desde ANÁLISIS o desde el selector de
    // arranque, y una IDE de verdad deja elegir otro sitio sin volver atrás.
    // ── los paneles sueltos (ver «espacio de trabajo») ───────────────────────
    //: Un panel en su ventana. Se coloca ANTES de verse (así no salta de sitio al aparecer).
    component Suelto: PanelSuelto {
        id: suelta
        property string modulo: ""
        readonly property bool _quiere: !!editor && editor._sueltoVisible(modulo)
        property bool _colocada: false
        on_QuiereChanged: if (_quiere && !_colocada) { editor._colocarSuelto(modulo, suelta); _colocada = true; }
        visible: _quiere && _colocada
        titulo: editor ? editor._titulosModulo[modulo] || "" : ""
        encima: !!editor && !!editor.espacio.encima[modulo]
        onAcoplarPedido: editor.acoplarPanel(modulo)
        onOcultarPedido: editor.ocultarSuelto(modulo)
        onEncimaPedido: editor.alternarEncimaSuelto(modulo)
        onGeometriaCambiada: editor.guardarGeometria(modulo, suelta)
    }
    Suelto { id: ventanaArchivos; editor: root; modulo: "archivos" }
    Suelto { id: ventanaBuscar; editor: root; modulo: "buscar" }
    Suelto { id: ventanaEsquema; editor: root; modulo: "esquema" }
    Suelto { id: ventanaTerminal; editor: root; modulo: "terminal" }
    Suelto { id: ventanaResultados; editor: root; modulo: "resultados" }
    function ocultarBuscar() {
        if (root.suelto("buscar")) root.ocultarSuelto("buscar");
        else if (root._pestanaIzquierda === "buscar") root.sidebarOpen = false;
    }

    // ── los menús del pie: sangría, codificación y saltos de línea ──────────────
    //: Se abren encima de su botón (el pie está pegado al borde de abajo), con el borde derecho
    //: de los dos alineado. Con el pie compacto, o si el botón no se ve, pegados al borde derecho.
    function abrirMenuDelPie(menu, boton) {
        var pane = root._paneEditable();
        if (!pane || !root.path || root.language === "Imagen") return;
        var delBoton = boton.visible && boton.width > 0;
        var referencia = delBoton ? boton : pieFondo;
        var x = delBoton ? boton.width - menu.menuWidth : pieFondo.width - menu.menuWidth - theme.space_2;
        menu.popup(referencia, x, -menu.implicitHeight - theme.space_1);
    }
    //: Un nombre de la lista de codificaciones, con una frase llana al pararse encima. Un componente
    //: de archivo no ve los `id` de este: la actual llega por `actual`.
    component EntradaCodificacion: ThemedMenuItem {
        required property var modelData
        property string actual: ""
        text: modelData.nombre
        marked: modelData.nombre === actual
        ToolTip.visible: hovered && modelData.detalle !== ""
        ToolTip.delay: 500
        ToolTip.text: modelData.detalle
    }

    ThemedMenu {
        id: sangriaMenu
        menuWidth: 300
        itemHeight: 26
        checkColumn: true
        //: La pestaña de la que se abrió, mirada al abrir (la lista de editores se crea sobre la marcha).
        property var pane: null
        onAboutToShow: sangriaMenu.pane = root._activePane()
        readonly property string estilo: pane ? pane.indentStyle : "espacios"
        readonly property int ancho: pane ? pane.indentWidth : 4

        ThemedMenuItem { titulo: true; text: "Lo que escribe la tecla Tab" }
        Repeater {
            model: [{estilo: "espacios", ancho: 2}, {estilo: "espacios", ancho: 3}, {estilo: "espacios", ancho: 4},
                    {estilo: "espacios", ancho: 8}, {estilo: "tabs", ancho: 2}, {estilo: "tabs", ancho: 4},
                    {estilo: "tabs", ancho: 8}]
            delegate: ThemedMenuItem {
                required property var modelData
                text: (modelData.estilo === "tabs" ? "Tabulaciones: " : "Espacios: ") + modelData.ancho
                marked: modelData.estilo === sangriaMenu.estilo && modelData.ancho === sangriaMenu.ancho
                onTriggered: { if (sangriaMenu.pane) sangriaMenu.pane.ponerSangria(modelData.estilo, modelData.ancho); }
            }
        }
        MenuLine {}
        ThemedMenuItem { titulo: true; text: "Lo que ya está escrito" }
        ThemedMenuItem { text: "Convertir la sangría a espacios"; onTriggered: root.orden("texto.sangriaEspacios") }
        ThemedMenuItem { text: "Convertir la sangría a tabulaciones"; onTriggered: root.orden("texto.sangriaTabs") }
        MenuLine {}
        ThemedMenuItem { text: "Detectar la sangría del archivo"; onTriggered: root.orden("sangria.detectar") }
    }

    ThemedMenu {
        id: saltosMenu
        menuWidth: 300
        itemHeight: 26
        checkColumn: true
        property var pane: null
        onAboutToShow: saltosMenu.pane = root._activePane()

        ThemedMenuItem { titulo: true; text: "Saltos de línea al guardar" }
        Repeater {
            model: [{clave: "LF", texto: "LF  ·  Linux y macOS"}, {clave: "CRLF", texto: "CRLF  ·  Windows"},
                    {clave: "CR", texto: "CR  ·  Mac antiguo"}]
            delegate: ThemedMenuItem {
                required property var modelData
                text: modelData.texto
                marked: modelData.clave === root.newline
                onTriggered: { if (saltosMenu.pane) saltosMenu.pane.ponerSaltos(modelData.clave); }
            }
        }
    }

    ThemedMenu {
        id: codificacionMenu
        menuWidth: 300
        itemHeight: 26
        checkColumn: true
        property var pane: null
        onAboutToShow: codificacionMenu.pane = root._activePane()
        readonly property var lista: app.encodings()

        ThemedMenu {
            title: "Reabrir con codificación"
            menuWidth: 300
            itemHeight: 26
            checkColumn: true
            Repeater {
                model: codificacionMenu.lista
                delegate: EntradaCodificacion {
                    actual: root.encoding
                    onTriggered: { if (codificacionMenu.pane) codificacionMenu.pane.reabrirConCodificacion(modelData.nombre); }
                }
            }
        }
        ThemedMenu {
            title: "Guardar con codificación"
            menuWidth: 300
            itemHeight: 26
            checkColumn: true
            Repeater {
                model: codificacionMenu.lista
                delegate: EntradaCodificacion {
                    actual: root.encoding
                    onTriggered: { if (codificacionMenu.pane) codificacionMenu.pane.ponerCodificacion(modelData.nombre); }
                }
            }
        }
    }

    //: El de una pestaña: cerrar esa, las demás, las de la derecha, las
    //: guardadas o todas, y su ruta. No cambia de pestaña (como VS Code).
    ThemedMenu {
        id: pestanaMenu
        property int indice: -1
        readonly property var datos: indice >= 0 && indice < openTabsModel.count ? openTabsModel.get(indice) : null

        MenuAction {
            text: "Cerrar"
            hint: root.textoAtajo("pestana.cerrar")
            onTriggered: root.closeTab(pestanaMenu.indice)
        }
        MenuAction {
            text: "Cerrar las demás"
            enabled: openTabsModel.count > 1
            onTriggered: root.closeOtherTabs(pestanaMenu.indice)
        }
        MenuAction {
            text: "Cerrar las de la derecha"
            enabled: pestanaMenu.indice >= 0 && pestanaMenu.indice < openTabsModel.count - 1
            onTriggered: root.closeTabsToRight(pestanaMenu.indice)
        }
        MenuAction {
            text: "Cerrar las guardadas"
            onTriggered: root.closeSavedTabs()
        }
        MenuAction {
            text: "Cerrar las de otros proyectos"
            enabled: root._hayDeOtrosProyectos
            onTriggered: root.closeOtherProjectTabs()
        }
        MenuAction {
            text: "Cerrar todas"
            hint: root.textoAtajo("pestana.cerrarTodas")
            onTriggered: root.closeAllTabs()
        }
        MenuLine {}
        MenuAction {
            text: !root.dividido ? "Dividir: llevarla a la derecha"
                  : root._grupoDe(pestanaMenu.indice) === 0 ? "Llevarla a la mitad derecha"
                  : "Llevarla a la mitad izquierda"
            hint: pestanaMenu.indice === root.currentIndex ? root.textoAtajo("editor.dividir") : ""
            enabled: openTabsModel.count > 1
            onTriggered: root.moverALaOtraMitad(pestanaMenu.indice)
        }
        //: Lo mismo que arrastrarla, sin arrastrar.
        MenuAction {
            text: "Moverla a la izquierda"
            enabled: root._vecinaEnGrupo(pestanaMenu.indice, -1) >= 0
            onTriggered: root.moverPestana(pestanaMenu.indice, root._vecinaEnGrupo(pestanaMenu.indice, -1))
        }
        MenuAction {
            text: "Moverla a la derecha"
            enabled: root._vecinaEnGrupo(pestanaMenu.indice, 1) >= 0
            onTriggered: root.moverPestana(pestanaMenu.indice, root._vecinaEnGrupo(pestanaMenu.indice, 1))
        }
        MenuLine {}
        MenuAction {
            text: "Copiar la ruta"
            enabled: pestanaMenu.datos !== null && !pestanaMenu.datos.untitled
            onTriggered: root.copiarRutaDeFila(root._rutaDePestana(pestanaMenu.indice), false)
        }
        MenuAction {
            text: "Copiar la ruta relativa"
            enabled: pestanaMenu.datos !== null && !pestanaMenu.datos.untitled
            onTriggered: root.copiarRutaDeFila(root._rutaDePestana(pestanaMenu.indice), true)
        }
        MenuAction {
            text: "Mostrar en el Explorador"
            enabled: pestanaMenu.datos !== null && !pestanaMenu.datos.untitled
            onTriggered: app.revealInExplorer(root._rutaDePestana(pestanaMenu.indice))
        }
    }

    FileDialog {
        id: openFileDialog
        title: "Abrir archivo"
        fileMode: FileDialog.OpenFiles
        onAccepted: {
            for (var i = 0; i < selectedFiles.length; i++)
                root.openFile(root._pathForTab(app.localPath(String(selectedFiles[i]))));
        }
    }

    FileDialog {
        id: saveAsDialog
        property int tabIndex: -1
        title: "Guardar como"
        fileMode: FileDialog.SaveFile
        onAccepted: root._saveAsTo(saveAsDialog.tabIndex, app.localPath(String(selectedFile)))
    }

    FolderDialog {
        id: openFolderDialog
        title: "Carpeta a abrir en el editor"
        onAccepted: root.openStandalone(selectedFolder)
    }

    ThemedMenu {
        id: projectsMenu
        menuWidth: 220
        Repeater {
            model: app.projects.names
            delegate: MenuItem {
                required property string modelData
                text: modelData
                onTriggered: root.openProject(modelData)
            }
        }
    }

    ThemedMenu {
        id: gearMenu
        menuWidth: 300

        MenuItem {
            text: "Abrir otra carpeta…"
            onTriggered: openFolderDialog.open()
        }
        MenuItem {
            text: "Cambiar de proyecto…"
            enabled: app.projects.names.length > 0
            onTriggered: projectsMenu.popup()
        }
        MenuItem {
            text: root.autosaveEnabled
                  ? "Autoguardado: activado  —  desactivar"
                  : "Autoguardado: desactivado  —  activar"
            onTriggered: root.toggleAutosave()
        }
        MenuItem {
            text: "Personalizar apariencia del editor…"
            onTriggered: colorsDialog.open()
        }
        //: «Volver a elegir ANÁLISIS o CODE» estaba aquí y se ha quitado: ya
        //: es el botón de la casa de la barra de proyecto, en la ventana de
        //: Análisis, con ese mismo texto de ayuda. Un menú que ofrece lo que
        //: ya hay a un clic en otro sitio no da una salida más: da una
        //: decisión más que tomar. La señal `returnToLauncher` sigue viva
        //: —`Main.qml` la escucha— por si vuelve a hacer falta desde aquí.
    }

    ThemedMenu {
        id: quickCommandsMenu
        menuWidth: 240
        //: los del usuario, releídos cada vez que se abre el menú —para
        //: que lo que se acaba de añadir en `manageCommandsDialog` salga
        //: ya la próxima vez, sin tener que cerrar y volver a abrir CODE—.
        property var customCommands: []
        function reload() { quickCommandsMenu.customCommands = app.terminalCommands(); }

        Repeater {
            model: root._quickCommands
            delegate: MenuItem {
                required property var modelData
                text: modelData.label
                onTriggered: root.runQuickCommand(modelData.command)
            }
        }
        MenuSeparator {
            visible: quickCommandsMenu.customCommands.length > 0
            contentItem: Rectangle { implicitHeight: 1; color: theme.border }
        }
        Repeater {
            model: quickCommandsMenu.customCommands
            delegate: MenuItem {
                required property var modelData
                text: modelData.label
                onTriggered: root.runQuickCommand(modelData.command)
            }
        }
        MenuSeparator {
            contentItem: Rectangle { implicitHeight: 1; color: theme.border }
        }
        MenuItem {
            text: "Gestionar comandos…"
            onTriggered: {
                manageCommandsDialog.reload();
                manageCommandsDialog.open();
            }
        }
    }

    Dialog {
        id: confirmDialog
        //: Cerrar pestañas deja además guardar; cerrar la ventana o la carpeta, no.
        readonly property bool conGuardar: root._pendingAction !== null
                                           && (root._pendingAction.type === "tab" || root._pendingAction.type === "tabs")
        anchors.centerIn: parent
        modal: true
        width: conGuardar ? 560 : 380
        title: "Hay cambios sin guardar"
        header: CabeceraDialogo { texto: confirmDialog.title }
        padding: theme.space_3

        background: Rectangle {
            color: theme.overlay
            radius: theme.radius
            border.width: 1
            border.color: theme.border_strong
        }
        contentItem: Text {
            text: {
                var action = root._pendingAction;
                if (!action) return "";
                if (action.type === "tab") {
                    return "Se van a perder los cambios de "
                        + openTabsModel.get(action.index).path + " si sigues.";
                }
                if (action.type === "tabs") {
                    return (action.dirty === 1 ? "Una de las pestañas que se cierran tiene cambios sin guardar."
                                               : action.dirty + " de las pestañas que se cierran tienen cambios sin guardar.")
                        + " Guárdalos o descártalos.";
                }
                var n = root._dirtyCount();
                return n === 1
                    ? "Hay un archivo con cambios sin guardar. Se perderán si sigues."
                    : "Hay " + n + " archivos con cambios sin guardar. Se perderán si sigues.";
            }
            wrapMode: Text.WordWrap
            color: theme.ink_dim
            font.pixelSize: theme.body
            font.family: theme.ui
        }
        footer: Item {
            implicitHeight: footerRow.implicitHeight + theme.space_3
            Row {
                id: footerRow
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.margins: theme.space_2
                spacing: theme.space_2
                IconButton {
                    // Ancho explícito a propósito: dentro de este `Row` —sin
                    // Layout de por medio— el cálculo automático de
                    // IconButton se queda corto y el texto sale sin sitio
                    // donde dibujarse.
                    width: 168
                    iconName: "back"
                    text: "Seguir editando"
                    onClicked: {
                        root._quitAfterClose = false;
                        confirmDialog.close();
                    }
                }
                IconButton {
                    width: 178
                    iconName: "trash"
                    text: "Descartar cambios"
                    danger: true
                    onClicked: {
                        confirmDialog.close();
                        var action = root._pendingAction;
                        root._pendingAction = null;
                        if (!action) return;
                        if (action.type === "tab") {
                            root._doCloseTab(action.index);
                        } else if (action.type === "tabs") {
                            root._doCloseTabs(action.indices);
                        } else if (action.type === "closeFolder") {
                            root._doCloseFolder();
                        } else {
                            // Sin esto, `root.close()` dispara `onClosing`
                            // otra vez, que vuelve a ver `_dirtyCount() > 0`
                            // —nadie había limpiado el estado sucio de las
                            // pestañas, sólo se había decidido no guardar—
                            // y cancela el cierre para reabrir ESTE MISMO
                            // diálogo: un bucle donde «Descartar cambios»
                            // no llegaba a cerrar nunca la ventana.
                            for (var i = 0; i < openTabsModel.count; i++) {
                                openTabsModel.setProperty(i, "dirty", false);
                            }
                            root.close();
                        }
                    }
                }
                IconButton {
                    visible: confirmDialog.conGuardar
                    width: 168
                    iconName: "save"
                    text: "Guardar y cerrar"
                    accent: true
                    onClicked: {
                        confirmDialog.close();
                        var action = root._pendingAction;
                        root._pendingAction = null;
                        if (!action) return;
                        root._guardarYCerrar(action.type === "tab" ? [action.index] : action.indices);
                    }
                }
            }
        }
    }

    // ── personalizar la apariencia del editor ───────────────────────────────
    Dialog {
        id: colorsDialog
        anchors.centerIn: parent
        modal: true
        width: 420
        title: "Apariencia del editor"
        header: CabeceraDialogo { texto: colorsDialog.title }
        padding: theme.space_3

        background: Rectangle {
            color: theme.overlay
            radius: theme.radius
            border.width: 1
            border.color: theme.border_strong
        }

        contentItem: ColumnLayout {
            spacing: theme.space_3

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 6
                Text {
                    text: "Fuente"
                    color: theme.ink_dim
                    font.pixelSize: theme.small
                    font.family: theme.ui
                }
                Dropdown {
                    id: fontDropdown
                    Layout.fillWidth: true
                    model: app.monospaceFonts()
                    currentIndex: Math.max(0, model.indexOf(root.fontFamily))
                    onActivated: function(index) {
                        root.fontFamily = model[index];
                        root._saveColors();
                    }
                }
            }

            Repeater {
                model: [
                    { label: "Condicionales  (if · else · for · while…)", prop: "conditionalColor" },
                    { label: "Otras palabras clave  (def · class · import…)", prop: "keywordColorValue" },
                    { label: "Comentarios", prop: "commentColorValue" },
                    { label: "Cadenas de texto", prop: "stringColorValue" },
                    { label: "Números", prop: "numberColorValue" },
                    { label: "Funciones  (nombre antes de un paréntesis)", prop: "functionColorValue" },
                    { label: "Decoradores  (@algo)", prop: "decoratorColorValue" },
                ]

                delegate: ColumnLayout {
                    id: colorRow
                    Layout.fillWidth: true
                    property string prop: modelData.prop
                    spacing: 6

                    Text {
                        text: modelData.label
                        color: theme.ink_dim
                        font.pixelSize: theme.small
                        font.family: theme.ui
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6

                        Repeater {
                            model: theme.categorical
                            delegate: Rectangle {
                                width: 22
                                height: 22
                                radius: 5
                                color: modelData
                                border.width: root[colorRow.prop].toLowerCase() === modelData.toLowerCase() ? 2
                                              : (swatchHover.containsMouse ? 1 : 0)
                                border.color: theme.ink
                                Behavior on border.width { NumberAnimation { duration: theme.fast } }
                                MouseArea {
                                    id: swatchHover
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: {
                                        root[colorRow.prop] = modelData;
                                        root._saveColors();
                                    }
                                }
                            }
                        }

                        Item { Layout.fillWidth: true }

                        TextField {
                            id: hexField
                            HoverHandler { cursorShape: Qt.IBeamCursor }
                            Layout.preferredWidth: 92
                            text: root[colorRow.prop]
                            font.family: theme.mono
                            font.pixelSize: theme.small
                            color: theme.ink
                            selectByMouse: true
                            leftPadding: 8
                            rightPadding: 8
                            background: Rectangle {
                                color: theme.surface
                                radius: theme.radius_small
                                border.width: 1
                                border.color: hexField.activeFocus ? theme.accent : theme.border
                            }
                            onEditingFinished: {
                                if (/^#[0-9a-fA-F]{6}$/.test(text)) {
                                    root[colorRow.prop] = text;
                                    root._saveColors();
                                } else {
                                    text = root[colorRow.prop];   // no era un hex válido: se descarta
                                }
                            }
                        }
                    }
                }
            }
        }

        footer: Item {
            implicitHeight: colorsFooterRow.implicitHeight + theme.space_3
            Row {
                id: colorsFooterRow
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.margins: theme.space_2
                spacing: theme.space_2
                IconButton {
                    width: 150
                    iconName: "refresh"
                    text: "Restablecer"
                    tip: "Volver a los colores de fábrica"
                    onClicked: {
                        var fabrica = app.editorColorDefaults();
                        root.conditionalColor = fabrica.conditional;
                        root.keywordColorValue = fabrica.keyword;
                        root.commentColorValue = fabrica.comment;
                        root.stringColorValue = fabrica.string;
                        root.numberColorValue = fabrica.number;
                        root.functionColorValue = fabrica.function;
                        root.decoratorColorValue = fabrica.decorator;
                        root.fontFamily = "Cascadia Mono";
                        root.fontScale = 1.0;
                        root._saveColors();
                    }
                }
                IconButton {
                    width: 90
                    iconName: "close"
                    text: "Cerrar"
                    onClicked: colorsDialog.close()
                }
            }
        }
    }

    Perezoso {
        id: destinoSqlPopup
        archivo: "DestinoSqlPopup.qml"
        padre: root.contentItem
        onCreado: function(popup) {
            popup.elegido.connect(function(destino, luego) {
                var elegido = sqlEnDb.elegir(popup.ruta, destino);
                if (!elegido.tipo) { root.flash("Ese archivo no es una base SQLite"); return; }
                if (luego) root.ejecutarSqlEnDb(luego);
                else root.flash("Este archivo se ejecutará contra " + elegido.nombre);
            });
            popup.abrirDb.connect(function() {
                ipc.send("db", { cmd: "focus", aviso: "Las conexiones nuevas se crean con «+» en el árbol" });
            });
        }
    }

    Perezoso {
        id: tareasPopup
        archivo: "TareasPopup.qml"
        padre: root.contentItem
        onCreado: function(popup) {
            popup.guardarPedido.connect(function(datos, luego) {
                app.guardarTareas(popup.raiz, datos);
                root._revTareas++;
                if (luego === "compilar") root.compilarProyecto();
                else if (luego === "ejecutar") root.ejecutarProyecto();
                else root.flash("Guardado: compilar y ejecutar de este proyecto");
            });
        }
    }

    // ── ir a una línea (Ctrl+G) ──────────────────────────────────────────────
    // Arriba, sobre el código, sin tapar la línea: «42» o «42:7» (línea y columna).
    // Mientras se escribe se enseña la línea sin mover el cursor; Intro va allí y Esc
    // (o clic fuera) deja la vista donde estaba.
    function irALinea() {
        var p = root._paneEditable();
        if (!p || !root.path) return;
        irALineaPopup.panel = p;
        irALineaPopup.vistaAntes = p.vistaY();
        irALineaPopup.aceptado = false;
        irALineaCampo.text = "";
        irALineaPopup.open();
        irALineaCampo.forceActiveFocus();
    }
    Popup {
        id: irALineaPopup
        property var panel: null
        property real vistaAntes: 0
        property bool aceptado: false
        //: [línea, columna] de lo escrito, o null si no es un número de línea.
        readonly property var destino: {
            var m = /^\s*(\d+)\s*(?:[:,]\s*(\d+))?\s*$/.exec(irALineaCampo.text);
            if (!m || !panel) return null;
            return [Math.max(1, Math.min(panel.totalLineas, parseInt(m[1]))), m[2] ? parseInt(m[2]) : 1];
        }
        parent: Overlay.overlay
        x: Math.round((parent.width - width) / 2)
        y: 64
        width: 380
        padding: theme.space_2
        focus: true
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: theme.fast } }
        background: Rectangle {
            color: theme.overlay
            radius: theme.radius
            border.width: 1
            border.color: theme.border_strong
        }
        contentItem: ColumnLayout {
            spacing: 6
            TextField {
                id: irALineaCampo
                HoverHandler { cursorShape: Qt.IBeamCursor }
                Layout.fillWidth: true
                placeholderText: "Ir a la línea…"
                placeholderTextColor: theme.ink_faint
                font.family: theme.mono
                font.pixelSize: theme.body
                color: theme.ink
                selectByMouse: true
                leftPadding: 8; rightPadding: 8; topPadding: 6; bottomPadding: 6
                background: Rectangle {
                    color: theme.surface
                    radius: theme.radius_small
                    border.width: 1
                    border.color: irALineaCampo.activeFocus ? theme.accent : theme.border
                }
                onTextChanged: {
                    var d = irALineaPopup.destino;
                    if (d && irALineaPopup.panel) irALineaPopup.panel.mostrarLinea(d[0]);
                }
                Keys.onReturnPressed: irALineaPopup.aceptar()
                Keys.onEnterPressed: irALineaPopup.aceptar()
            }
            Text {
                Layout.fillWidth: true
                text: !irALineaPopup.panel ? ""
                      : irALineaCampo.text.trim() !== "" && !irALineaPopup.destino
                        ? "Escribe un número de línea (o «línea:columna»)"
                        : "Línea de 1 a " + irALineaPopup.panel.totalLineas + "  ·  «línea:columna» también  ·  ahora en la "
                          + irALineaPopup.panel.currentLine
                color: irALineaCampo.text.trim() !== "" && !irALineaPopup.destino ? theme.warning : theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.ui
                elide: Text.ElideRight
            }
        }
        function aceptar() {
            var d = irALineaPopup.destino;
            if (!d || !irALineaPopup.panel) return;
            irALineaPopup.aceptado = true;
            irALineaPopup.panel.irA(d[0], d[1]);
            irALineaPopup.close();
        }
        onClosed: {
            var p = irALineaPopup.panel;
            if (!p) return;
            if (!irALineaPopup.aceptado) p.volverAVista(irALineaPopup.vistaAntes);
            p.focusEditor();
        }
    }

    // ── renombrar símbolo (F2) ───────────────────────────────────────────────
    // La vista previa se recalcula en cada tecla —sin `Timer` de por
    // medio—, igual que ya hace `FileList.qml` con `findSymbols`: es una
    // consulta de sólo lectura sobre, como mucho, un puñado de archivos ya
    // acotados por el grafo, no un barrido del proyecto entero.
    Dialog {
        id: renameDialog
        anchors.centerIn: parent
        modal: true
        width: 460
        title: "Renombrar «" + renameDialog.wordToRename + "»"
        header: CabeceraDialogo { texto: renameDialog.title }
        padding: theme.space_3

        property string fromPath: ""
        property string wordToRename: ""
        //: lo último que contestó `app.renamePreview`, o null si aún no se
        //: ha preguntado nada esta vez.
        property var preview: null

        background: Rectangle {
            color: theme.overlay
            radius: theme.radius
            border.width: 1
            border.color: theme.border_strong
        }

        onOpened: {
            nameField.text = renameDialog.wordToRename;
            nameField.selectAll();
            nameField.forceActiveFocus();
            renameDialog._refresh();
        }

        function _refresh() {
            renameDialog.preview = app.renamePreview(
                renameDialog.fromPath, renameDialog.wordToRename, nameField.text);
        }

        // Ningún archivo afectado puede tener cambios sin guardar: escribir
        // encima de un archivo con una pestaña abierta y sucia dejaría esa
        // pestaña enseñando el texto VIEJO como si nada, lista para
        // machacar el renombrado en cuanto alguien pulsara Ctrl+S ahí.
        readonly property var dirtyAffected: {
            var out = [];
            if (!renameDialog.preview || !renameDialog.preview.ok) return out;
            var files = renameDialog.preview.files;
            for (var i = 0; i < files.length; i++) {
                var idx = root._tabIndexFor(files[i].path);
                if (idx >= 0 && openTabsModel.get(idx).dirty) out.push(files[i].path);
            }
            return out;
        }
        readonly property bool canApply: renameDialog.preview && renameDialog.preview.ok
                                         && renameDialog.dirtyAffected.length === 0

        contentItem: ColumnLayout {
            spacing: theme.space_3

            TextField {
                id: nameField
                HoverHandler { cursorShape: Qt.IBeamCursor }
                Layout.fillWidth: true
                font.family: theme.mono
                font.pixelSize: theme.body
                color: theme.ink
                selectByMouse: true
                leftPadding: 8; rightPadding: 8; topPadding: 7; bottomPadding: 7
                background: Rectangle {
                    color: theme.surface
                    radius: theme.radius_small
                    border.width: 1
                    border.color: nameField.activeFocus ? theme.accent : theme.border
                }
                onTextChanged: renameDialog._refresh()
                Keys.onReturnPressed: if (renameDialog.canApply) renameButton.clicked()
            }

            Text {
                visible: renameDialog.preview !== null && !renameDialog.preview.ok
                Layout.fillWidth: true
                text: renameDialog.preview ? renameDialog.preview.error : ""
                wrapMode: Text.WordWrap
                color: theme.danger
                font.pixelSize: theme.small
                font.family: theme.ui
            }

            Text {
                visible: renameDialog.dirtyAffected.length > 0
                Layout.fillWidth: true
                text: "Guarda primero — tienen cambios sin guardar: "
                      + renameDialog.dirtyAffected.join(", ")
                wrapMode: Text.WordWrap
                color: theme.warning
                font.pixelSize: theme.small
                font.family: theme.ui
            }

            Text {
                visible: renameDialog.preview !== null && renameDialog.preview.ok
                        && renameDialog.preview.warning !== "" && renameDialog.dirtyAffected.length === 0
                Layout.fillWidth: true
                text: renameDialog.preview ? renameDialog.preview.warning : ""
                wrapMode: Text.WordWrap
                color: theme.warning
                font.pixelSize: theme.small
                font.family: theme.ui
            }

            ColumnLayout {
                Layout.fillWidth: true
                visible: renameDialog.preview !== null && renameDialog.preview.ok
                spacing: 3

                Text {
                    text: renameDialog.preview
                          ? renameDialog.preview.total + " apariciones en "
                            + renameDialog.preview.files.length + " archivo"
                            + (renameDialog.preview.files.length === 1 ? "" : "s")
                          : ""
                    color: theme.ink_dim
                    font.pixelSize: theme.small
                    font.family: theme.ui
                    font.weight: Font.DemiBold
                }

                Repeater {
                    model: renameDialog.preview ? renameDialog.preview.files.slice(0, 12) : []
                    delegate: RowLayout {
                        Layout.fillWidth: true
                        spacing: theme.space_2
                        Text {
                            Layout.fillWidth: true
                            text: modelData.path
                            elide: Text.ElideMiddle
                            color: theme.ink_faint
                            font.pixelSize: theme.tiny
                            font.family: theme.mono
                        }
                        Text {
                            text: modelData.count
                            color: theme.ink_faint
                            font.pixelSize: theme.tiny
                            font.family: theme.mono
                        }
                    }
                }
                Text {
                    visible: renameDialog.preview && renameDialog.preview.ok
                            && renameDialog.preview.files.length > 12
                    text: renameDialog.preview
                          ? "…  y " + (renameDialog.preview.files.length - 12) + " más"
                          : ""
                    color: theme.ink_faint
                    font.pixelSize: theme.tiny
                    font.family: theme.ui
                }
            }
        }

        footer: Item {
            implicitHeight: renameFooterRow.implicitHeight + theme.space_3
            Row {
                id: renameFooterRow
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.margins: theme.space_2
                spacing: theme.space_2
                IconButton {
                    width: 110
                    iconName: "close"
                    text: "Cancelar"
                    onClicked: renameDialog.close()
                }
                IconButton {
                    id: renameButton
                    width: 160
                    text: "Renombrar"
                    accent: true
                    enabled: renameDialog.canApply
                    onClicked: {
                        var result = app.applyRename(renameDialog.fromPath,
                                                     renameDialog.wordToRename, nameField.text);
                        if (!result.ok) {
                            root.flash("No se pudo renombrar: " + result.error);
                            return;
                        }
                        renameDialog.close();
                        root.flash("Renombrado en " + result.files.length + " archivo"
                                   + (result.files.length === 1 ? "" : "s"));
                        for (var i = 0; i < result.files.length; i++) {
                            root._reloadIfOpen(result.files[i]);
                        }
                        // El proyecto del archivo, que puede no ser el activo.
                        if (!result.project || result.project === app.projects.current) app.projects.reindex();
                        else app.projects.pedir_reindexado(result.project);
                    }
                }
            }
        }
    }

    // ── mover un archivo a otra capa (menú del árbol de la izquierda) ──────
    Dialog {
        id: moveDialog
        anchors.centerIn: parent
        modal: true
        width: 480
        title: "Mover «" + (moveDialog.targetPath ? moveDialog.targetPath.split("/").pop() : "") + "»"
        header: CabeceraDialogo { texto: moveDialog.title }
        padding: theme.space_3

        property string targetPath: ""
        property var preview: null

        background: Rectangle {
            color: theme.overlay
            radius: theme.radius
            border.width: 1
            border.color: theme.border_strong
        }

        onOpened: {
            layerField.text = "";
            moveDialog.preview = null;
            layerField.forceActiveFocus();
        }

        function _refresh() {
            moveDialog.preview = layerField.text.trim() === "" ? null
                : app.movePlan(moveDialog.targetPath, layerField.text);
        }

        // Igual que en `renameDialog`: ni el archivo que se mueve ni
        // ninguno de los que se reescriben pueden tener una pestaña
        // abierta y sucia — escribir encima la dejaría enseñando el
        // texto viejo, lista para machacar el movimiento al guardar ahí.
        readonly property var dirtyAffected: {
            var out = [];
            if (!moveDialog.preview || !moveDialog.preview.ok) return out;
            var paths = [moveDialog.targetPath];
            for (var i = 0; i < moveDialog.preview.rewrites.length; i++) {
                paths.push(moveDialog.preview.rewrites[i].path);
            }
            for (var j = 0; j < paths.length; j++) {
                var idx = root._tabIndexFor(paths[j]);
                if (idx >= 0 && openTabsModel.get(idx).dirty && out.indexOf(paths[j]) < 0) {
                    out.push(paths[j]);
                }
            }
            return out;
        }
        readonly property bool canApply: moveDialog.preview && moveDialog.preview.ok
                                         && moveDialog.dirtyAffected.length === 0

        contentItem: ColumnLayout {
            spacing: theme.space_3

            Text {
                Layout.fillWidth: true
                text: moveDialog.targetPath
                elide: Text.ElideMiddle
                color: theme.ink_faint
                font.pixelSize: theme.small
                font.family: theme.mono
            }

            TextField {
                id: layerField
                HoverHandler { cursorShape: Qt.IBeamCursor }
                Layout.fillWidth: true
                placeholderText: "capa de destino  (p. ej. ui, core…)"
                font.family: theme.mono
                font.pixelSize: theme.body
                color: theme.ink
                selectByMouse: true
                leftPadding: 8; rightPadding: 8; topPadding: 7; bottomPadding: 7
                background: Rectangle {
                    color: theme.surface
                    radius: theme.radius_small
                    border.width: 1
                    border.color: layerField.activeFocus ? theme.accent : theme.border
                }
                onTextChanged: moveDialog._refresh()
                Keys.onReturnPressed: if (moveDialog.canApply) moveButton.clicked()
            }

            Text {
                visible: moveDialog.preview !== null && !moveDialog.preview.ok
                Layout.fillWidth: true
                text: moveDialog.preview ? moveDialog.preview.error : ""
                wrapMode: Text.WordWrap
                color: theme.danger
                font.pixelSize: theme.small
                font.family: theme.ui
            }

            Text {
                visible: moveDialog.dirtyAffected.length > 0
                Layout.fillWidth: true
                text: "Guarda primero — tienen cambios sin guardar: "
                      + moveDialog.dirtyAffected.join(", ")
                wrapMode: Text.WordWrap
                color: theme.warning
                font.pixelSize: theme.small
                font.family: theme.ui
            }

            ColumnLayout {
                Layout.fillWidth: true
                visible: moveDialog.preview !== null && moveDialog.preview.ok
                spacing: 3

                Text {
                    Layout.fillWidth: true
                    text: moveDialog.preview ? "Nueva ruta: " + moveDialog.preview.newPath : ""
                    elide: Text.ElideMiddle
                    color: theme.ink_dim
                    font.pixelSize: theme.small
                    font.family: theme.mono
                    font.weight: Font.DemiBold
                }
                Text {
                    visible: moveDialog.preview && moveDialog.preview.rewrites.length > 0
                    text: moveDialog.preview
                          ? moveDialog.preview.rewrites.length + " import"
                            + (moveDialog.preview.rewrites.length === 1 ? "" : "s")
                            + " se actualizan solos:"
                          : ""
                    color: theme.ink_dim
                    font.pixelSize: theme.tiny
                    font.family: theme.ui
                }
                Repeater {
                    model: moveDialog.preview ? moveDialog.preview.rewrites.slice(0, 10) : []
                    delegate: Text {
                        Layout.fillWidth: true
                        text: modelData.path + "  →  " + modelData.after.trim()
                        elide: Text.ElideRight
                        color: theme.positive
                        font.pixelSize: theme.tiny
                        font.family: theme.mono
                    }
                }
                Text {
                    visible: moveDialog.preview && moveDialog.preview.manual.length > 0
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    text: moveDialog.preview
                          ? moveDialog.preview.manual.length + " archivo"
                            + (moveDialog.preview.manual.length === 1 ? "" : "s")
                            + " mencionan el archivo movido y NO se tocan — revísalos a "
                            + "mano: " + moveDialog.preview.manual.join(", ")
                          : ""
                    color: theme.warning
                    font.pixelSize: theme.tiny
                    font.family: theme.ui
                }
            }
        }

        footer: Item {
            implicitHeight: moveFooterRow.implicitHeight + theme.space_3
            Row {
                id: moveFooterRow
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.margins: theme.space_2
                spacing: theme.space_2
                IconButton {
                    width: 110
                    iconName: "close"
                    text: "Cancelar"
                    onClicked: moveDialog.close()
                }
                IconButton {
                    id: moveButton
                    width: 130
                    text: "Mover"
                    accent: true
                    enabled: moveDialog.canApply
                    onClicked: {
                        var result = app.applyMove(moveDialog.targetPath, layerField.text);
                        if (!result.ok) {
                            root.flash("No se pudo mover: " + result.error);
                            return;
                        }
                        moveDialog.close();
                        root.flash("Movido a " + result.newPath
                                   + (result.manual.length > 0
                                      ? "  ·  " + result.manual.length + " a revisar a mano"
                                      : ""));
                        var wasOpenIdx = root._tabIndexFor(moveDialog.targetPath);
                        if (wasOpenIdx >= 0) root._doCloseTab(wasOpenIdx);
                        for (var i = 0; i < result.changedPaths.length; i++) {
                            if (result.changedPaths[i] !== result.newPath) {
                                root._reloadIfOpen(result.changedPaths[i]);
                            }
                        }
                        sidebar.reload();
                        app.projects.reindex();
                        if (wasOpenIdx >= 0) root.openFile(result.newPath);
                    }
                }
            }
        }
    }

    // ── nuevo archivo / nueva carpeta ────────────────────────────────────────
    //: Dónde y cómo se llama, los dos editables. «Ubicación» acepta una ruta relativa a lo
    //: abierto o absoluta (otra unidad, fuera del proyecto) y sugiere carpetas como una terminal;
    //: el nombre puede llevar subcarpetas («src/util/x.py»): se crean las que falten.
    Dialog {
        id: newEntryDialog
        anchors.centerIn: parent
        modal: true
        width: 480
        title: newEntryDialog.mode === "folder" ? "Nueva carpeta" : "Nuevo archivo"
        header: CabeceraDialogo { texto: newEntryDialog.title }
        padding: theme.space_3

        property string mode: "file"          // "file" | "folder"
        property string base: ""              // la carpeta abierta, absoluta ("" = ninguna)
        property string ubicacionInicial: ""  // la carpeta del árbol elegida, relativa a `base`
        property string error: ""
        property var sugerencias: []
        property int sugerida: -1

        function _limpia(t) { return t.trim().replace(/\\/g, "/"); }
        function _esAbsoluta(t) { return /^([A-Za-z]:\/|\/)/.test(t); }
        //: La carpeta donde caerá, absoluta.
        function carpetaFinal() {
            var u = _limpia(ubicacionField.text).replace(/\/+$/, "");
            if (_esAbsoluta(u) || /^[A-Za-z]:$/.test(u)) return /^[A-Za-z]:$/.test(u) ? u + "/" : u;
            if (!base) return "";
            return u ? base + "/" + u : base;
        }
        function rutaFinal() {
            var n = _limpia(entryNameField.text).replace(/\/+$/, "");
            if (!n) return "";
            if (_esAbsoluta(n)) return n;
            var c = carpetaFinal();
            if (!c) return "";
            return (c.slice(-1) === "/" ? c : c + "/") + n.replace(/^\/+/, "");
        }
        function sugerir() {
            sugerencias = base || _esAbsoluta(_limpia(ubicacionField.text))
                ? app.sugerirCarpetas(base, _limpia(ubicacionField.text)) : [];
            sugerida = -1;
        }
        function aceptarSugerencia(i) {
            if (i < 0 || i >= sugerencias.length) return;
            ubicacionField.text = sugerencias[i].ruta + "/";
            ubicacionField.cursorPosition = ubicacionField.text.length;
            sugerir();
        }
        //: Con «Examinar»: dentro de lo abierto queda relativa, fuera, absoluta.
        function ponerCarpeta(abs) {
            abs = abs.replace(/\\/g, "/").replace(/\/+$/, "");
            var b = base.toLowerCase();
            if (b && abs.toLowerCase() === b) ubicacionField.text = "";
            else if (b && abs.toLowerCase().indexOf(b + "/") === 0) ubicacionField.text = abs.slice(base.length + 1);
            else ubicacionField.text = abs;
            entryNameField.forceActiveFocus();
        }

        background: Rectangle {
            color: theme.overlay
            radius: theme.radius
            border.width: 1
            border.color: theme.border_strong
        }

        onOpened: {
            ubicacionField.text = newEntryDialog.ubicacionInicial;
            entryNameField.text = "";
            newEntryDialog.error = "";
            newEntryDialog.sugerencias = [];
            entryNameField.forceActiveFocus();
        }

        contentItem: ColumnLayout {
            spacing: theme.space_2

            Text {
                text: "Nombre"
                color: theme.ink_dim
                font.pixelSize: theme.small
                font.family: theme.ui
            }
            TextField {
                id: entryNameField
                HoverHandler { cursorShape: Qt.IBeamCursor }
                Layout.fillWidth: true
                placeholderText: newEntryDialog.mode === "folder" ? "nombre-de-carpeta  (o a/b/c)" : "archivo.py  (o carpeta/archivo.py)"
                font.family: theme.mono
                font.pixelSize: theme.body
                color: theme.ink
                selectByMouse: true
                leftPadding: 8; rightPadding: 8; topPadding: 7; bottomPadding: 7
                background: Rectangle {
                    color: theme.surface
                    radius: theme.radius_small
                    border.width: 1
                    border.color: entryNameField.activeFocus ? theme.accent : theme.border
                }
                onTextChanged: newEntryDialog.error = ""
                Keys.onReturnPressed: if (createEntryButton.enabled) createEntryButton.clicked()
                Keys.onEnterPressed: if (createEntryButton.enabled) createEntryButton.clicked()
            }

            Text {
                Layout.topMargin: theme.space_1
                text: "Ubicación"
                color: theme.ink_dim
                font.pixelSize: theme.small
                font.family: theme.ui
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: theme.space_2
                TextField {
                    id: ubicacionField
                    HoverHandler { cursorShape: Qt.IBeamCursor }
                    Layout.fillWidth: true
                    placeholderText: newEntryDialog.base ? "la raíz  (o src/, o C:/otra/carpeta)" : "C:/ruta/de/la/carpeta"
                    font.family: theme.mono
                    font.pixelSize: theme.body
                    color: theme.ink
                    selectByMouse: true
                    leftPadding: 8; rightPadding: 8; topPadding: 7; bottomPadding: 7
                    background: Rectangle {
                        color: theme.surface
                        radius: theme.radius_small
                        border.width: 1
                        border.color: ubicacionField.activeFocus ? theme.accent : theme.border
                    }
                    onTextEdited: { newEntryDialog.error = ""; newEntryDialog.sugerir(); }
                    onActiveFocusChanged: if (activeFocus) newEntryDialog.sugerir()
                    Keys.onDownPressed: newEntryDialog.sugerida = Math.min(newEntryDialog.sugerida + 1, newEntryDialog.sugerencias.length - 1)
                    Keys.onUpPressed: newEntryDialog.sugerida = Math.max(newEntryDialog.sugerida - 1, -1)
                    Keys.onTabPressed: function(e) {
                        if (newEntryDialog.sugerencias.length) {
                            newEntryDialog.aceptarSugerencia(Math.max(newEntryDialog.sugerida, 0));
                            e.accepted = true;
                        } else e.accepted = false;
                    }
                    Keys.onReturnPressed: {
                        if (newEntryDialog.sugerida >= 0) newEntryDialog.aceptarSugerencia(newEntryDialog.sugerida);
                        else if (createEntryButton.enabled) createEntryButton.clicked();
                    }
                    Keys.onEscapePressed: function(e) {
                        if (newEntryDialog.sugerencias.length) { newEntryDialog.sugerencias = []; e.accepted = true; }
                        else e.accepted = false;
                    }
                }
                IconButton {
                    width: 104
                    iconName: "folder"
                    text: "Examinar"
                    onClicked: {
                        var c = newEntryDialog.carpetaFinal();
                        if (c) ubicacionDialog.currentFolder = "file:///" + c;
                        ubicacionDialog.open();
                    }
                }
            }

            //: Carpetas que completan lo escrito: clic, Tab o ↑↓ + Intro.
            Rectangle {
                Layout.fillWidth: true
                visible: ubicacionField.activeFocus && newEntryDialog.sugerencias.length > 0
                Layout.preferredHeight: visible ? Math.min(listaSugerencias.contentHeight, 6 * 24) + 8 : 0
                color: theme.surface
                radius: theme.radius_small
                border.width: 1
                border.color: theme.border
                ListView {
                    id: listaSugerencias
                    anchors.fill: parent
                    anchors.margins: 4
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    model: newEntryDialog.sugerencias
                    currentIndex: newEntryDialog.sugerida
                    onCurrentIndexChanged: if (currentIndex >= 0) positionViewAtIndex(currentIndex, ListView.Contain)
                    delegate: Rectangle {
                        width: ListView.view.width
                        height: 24
                        radius: theme.radius_small
                        color: index === newEntryDialog.sugerida || filaSug.containsMouse ? theme.raised : "transparent"
                        Row {
                            anchors.left: parent.left
                            anchors.leftMargin: 6
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: 6
                            Icon { name: "folder"; size: 13; tint: theme.ink_dim; anchors.verticalCenter: parent.verticalCenter }
                            Text {
                                text: modelData.nombre
                                color: theme.ink
                                font.pixelSize: theme.small
                                font.family: theme.mono
                                anchors.verticalCenter: parent.verticalCenter
                            }
                        }
                        MouseArea {
                            id: filaSug
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: newEntryDialog.aceptarSugerencia(index)
                        }
                    }
                }
            }

            //: Dónde quedará exactamente, siempre a la vista.
            Text {
                Layout.fillWidth: true
                Layout.topMargin: theme.space_1
                text: newEntryDialog.rutaFinal()
                      ? "Se creará: " + newEntryDialog.rutaFinal()
                      : (newEntryDialog.carpetaFinal() ? "En: " + newEntryDialog.carpetaFinal() : "Escribe una ubicación completa")
                elide: Text.ElideMiddle
                color: theme.ink_faint
                font.pixelSize: theme.small
                font.family: theme.mono
            }

            Text {
                visible: newEntryDialog.error !== ""
                Layout.fillWidth: true
                text: newEntryDialog.error
                wrapMode: Text.WordWrap
                color: theme.danger
                font.pixelSize: theme.small
                font.family: theme.ui
            }
        }

        footer: Item {
            implicitHeight: newEntryFooterRow.implicitHeight + theme.space_3
            Row {
                id: newEntryFooterRow
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.margins: theme.space_2
                spacing: theme.space_2
                IconButton {
                    width: 100
                    iconName: "close"
                    text: "Cancelar"
                    onClicked: newEntryDialog.close()
                }
                IconButton {
                    id: createEntryButton
                    width: 110
                    text: "Crear"
                    accent: true
                    enabled: newEntryDialog.rutaFinal() !== ""
                    onClicked: {
                        var esCarpeta = newEntryDialog.mode === "folder";
                        var result = app.crearEnRuta(newEntryDialog.rutaFinal(), esCarpeta);
                        if (!result.ok) {
                            newEntryDialog.error = result.error;
                            return;
                        }
                        newEntryDialog.close();
                        var abs = result.path;
                        var base = root._openFolderPath();
                        var dentroDeLoAbierto = base && abs.toLowerCase().indexOf(base.toLowerCase() + "/") === 0;
                        if (!dentroDeLoAbierto) {
                            // Fuera de lo abierto: no sale en el árbol; el archivo se abre igual.
                            if (esCarpeta) root.flash("Carpeta creada en " + abs);
                            else { root.openFile(abs); root.flash("Creado fuera de la carpeta abierta: " + abs); }
                            return;
                        }
                        sidebar.reload();
                        if (!root.standalone) app.projects.reindex();
                        // Que se vea dónde quedó: su carpeta abierta y la fila elegida.
                        var rel = abs.slice(base.length + 1);
                        var corte = rel.lastIndexOf("/");
                        if (esCarpeta) {
                            sidebar.revealFolder(rel);
                            sidebar.elegida = rel;          // lo siguiente que se cree, dentro
                            return;
                        }
                        if (corte > 0) sidebar.revealFolder(rel.slice(0, corte));
                        sidebar.elegida = root.standalone ? abs : rel;
                        root.openFile(root._pathForTab(abs));
                    }
                }
            }
        }
    }

    FolderDialog {
        id: ubicacionDialog
        title: "Dónde crearlo"
        onAccepted: newEntryDialog.ponerCarpeta(app.localPath(selectedFolder))
    }

    // Diálogos que no se ven al abrir: se compilan y crean al primer uso (ver `Perezoso`).
    Perezoso { id: atajosDialog; archivo: "AtajosDialog.qml"; padre: root.contentItem }
    Perezoso { id: confirmarCode; archivo: "ConfirmarPopup.qml"; padre: root.contentItem }
    Perezoso { id: propiedadesCode; archivo: "PropiedadesPopup.qml"; padre: root.contentItem }
    Perezoso {
        id: paletaCode
        archivo: "Paleta.qml"
        padre: root.contentItem
        onCreado: function(paleta) {
            paleta.fuente = function(texto) { return root._filasPaleta(texto); };
            paleta.indicacion = "Archivo por su nombre…  o  > orden  ·  @ símbolo  ·  # proyecto  ·  : línea";
            paleta.ayuda = "";
            paleta.altoFila = 26;
            paleta.letraCampo = 13;
            paleta.ancho = 600;
            paleta.elegido.connect(function(fila) { root._elegidoPaleta(fila); });
            paleta.resaltada.connect(function(fila) {
                var v = root._vistaPaleta;
                if (v && v.pane === root._paneEditable() && (fila.tipo === "símbolo" || fila.tipo === "línea") && fila.linea > 0)
                    v.pane.mostrarLinea(fila.linea);
            });
            paleta.cancelada.connect(function() {
                var v = root._vistaPaleta;
                if (v && v.pane === root._paneEditable()) { v.pane.volverAVista(v.y); v.pane.focusEditor(); }
            });
        }
    }

    // ── comandos rápidos del usuario ─────────────────────────────────────────
    Dialog {
        id: manageCommandsDialog
        anchors.centerIn: parent
        modal: true
        width: 420
        title: "Comandos rápidos"
        header: CabeceraDialogo { texto: manageCommandsDialog.title }
        padding: theme.space_3

        property var commands: []
        function reload() { manageCommandsDialog.commands = app.terminalCommands(); }

        background: Rectangle {
            color: theme.overlay
            radius: theme.radius
            border.width: 1
            border.color: theme.border_strong
        }

        onOpened: {
            newCommandLabel.text = "";
            newCommandText.text = "";
        }

        contentItem: ColumnLayout {
            spacing: theme.space_3

            Text {
                visible: manageCommandsDialog.commands.length === 0
                Layout.fillWidth: true
                text: "Todavía no tienes ninguno propio —los de fábrica "
                      + "(git status, git diff…) no se listan aquí, no hace "
                      + "falta gestionarlos—."
                wrapMode: Text.WordWrap
                color: theme.ink_faint
                font.pixelSize: theme.small
                font.family: theme.ui
            }

            Repeater {
                model: manageCommandsDialog.commands
                delegate: RowLayout {
                    required property var modelData
                    required property int index
                    Layout.fillWidth: true
                    spacing: theme.space_2

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 1
                        Text {
                            Layout.fillWidth: true
                            text: modelData.label
                            elide: Text.ElideRight
                            color: theme.ink
                            font.pixelSize: theme.small
                            font.family: theme.ui
                        }
                        Text {
                            Layout.fillWidth: true
                            text: modelData.command
                            elide: Text.ElideRight
                            color: theme.ink_faint
                            font.pixelSize: theme.tiny
                            font.family: theme.mono
                        }
                    }
                    IconButton {
                        iconName: "trash"
                        iconSize: 13
                        tip: "Quitar"
                        onClicked: {
                            app.removeTerminalCommand(index);
                            manageCommandsDialog.reload();
                        }
                    }
                }
            }

            Rectangle { Layout.fillWidth: true
                        Layout.preferredHeight: 1
                        color: theme.border }

            Text {
                text: "Añadir uno nuevo"
                color: theme.ink_dim
                font.pixelSize: theme.small
                font.family: theme.ui
                font.weight: Font.DemiBold
            }
            TextField {
                id: newCommandLabel
                HoverHandler { cursorShape: Qt.IBeamCursor }
                Layout.fillWidth: true
                placeholderText: "nombre  (p. ej. «pruebas rápidas»)"
                font.family: theme.ui
                font.pixelSize: theme.body
                color: theme.ink
                selectByMouse: true
                leftPadding: 8; rightPadding: 8; topPadding: 7; bottomPadding: 7
                background: Rectangle {
                    color: theme.surface
                    radius: theme.radius_small
                    border.width: 1
                    border.color: newCommandLabel.activeFocus ? theme.accent : theme.border
                }
            }
            TextField {
                id: newCommandText
                HoverHandler { cursorShape: Qt.IBeamCursor }
                Layout.fillWidth: true
                placeholderText: "comando  (p. ej. «npm test»)"
                font.family: theme.mono
                font.pixelSize: theme.body
                color: theme.ink
                selectByMouse: true
                leftPadding: 8; rightPadding: 8; topPadding: 7; bottomPadding: 7
                background: Rectangle {
                    color: theme.surface
                    radius: theme.radius_small
                    border.width: 1
                    border.color: newCommandText.activeFocus ? theme.accent : theme.border
                }
                Keys.onReturnPressed: if (addCommandButton.enabled) addCommandButton.clicked()
            }
        }

        footer: Item {
            implicitHeight: manageCommandsFooterRow.implicitHeight + theme.space_3
            Row {
                id: manageCommandsFooterRow
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.margins: theme.space_2
                spacing: theme.space_2
                IconButton {
                    width: 100
                    iconName: "close"
                    text: "Cerrar"
                    onClicked: manageCommandsDialog.close()
                }
                IconButton {
                    id: addCommandButton
                    width: 110
                    text: "Añadir"
                    accent: true
                    enabled: newCommandLabel.text.trim() !== "" && newCommandText.text.trim() !== ""
                    onClicked: {
                        if (app.addTerminalCommand(newCommandLabel.text, newCommandText.text)) {
                            newCommandLabel.text = "";
                            newCommandText.text = "";
                            manageCommandsDialog.reload();
                        }
                    }
                }
            }
        }
    }

    //: Al cambiar el zoom (Ctrl+rueda, Ctrl+±), su cifra en grande en el centro un momento:
    //: con la rueda no hace falta mirar el pie. Fundido y un 4 % de escala; se va sola en 0,8 s.
    Rectangle {
        id: zoomHud
        property bool _a: false
        function mostrar() { zoomHud._a = true; zoomHudFin.restart(); }
        Timer { id: zoomHudFin; interval: 800; onTriggered: zoomHud._a = false }
        z: 50001
        anchors.centerIn: parent
        width: zoomHudTexto.implicitWidth + 36
        height: 52
        radius: theme.radius_large
        color: theme.overlay
        border.width: 1
        border.color: theme.border_strong
        opacity: _a ? 1 : 0
        visible: opacity > 0
        scale: _a || theme.reducedMotion === true ? 1 : 0.96
        Behavior on opacity { NumberAnimation { duration: zoomHud._a ? theme.fast : theme.normal; easing.type: Easing.OutCubic } }
        Behavior on scale { NumberAnimation { duration: theme.fast; easing.type: Easing.OutCubic } }
        Text {
            id: zoomHudTexto
            anchors.centerIn: parent
            text: Math.round(root.fontScale * 100) + " %"
            color: theme.ink
            font.pixelSize: 22
            font.family: theme.ui
            font.weight: Font.DemiBold
            font.features: { "tnum": 1 }
        }
    }

    Rectangle {
        z: 50000
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.rightMargin: 16
        anchors.bottomMargin: 34
        width: toastLabel.implicitWidth + 28
        height: 30
        radius: theme.radius
        color: theme.overlay
        border.width: 1
        border.color: theme.border_strong
        opacity: root._toastShown ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: root._toastShown ? theme.normal : theme.fast; easing.type: Easing.OutCubic } }
        //: Sube 8 px al aparecer (190 ms) y se va más rápido (110 ms); con sombra en capas: flota.
        transform: Translate {
            y: root._toastShown || theme.reducedMotion === true ? 0 : 8
            Behavior on y { NumberAnimation { duration: root._toastShown ? theme.normal : theme.fast; easing.type: Easing.OutCubic } }
        }
        Rectangle {
            z: -1
            x: -2; y: 3; width: parent.width + 4; height: parent.height + 4
            radius: parent.radius + 2
            color: "#40000000"
        }
        Text {
            id: toastLabel
            anchors.centerIn: parent
            text: root._toastText
            color: theme.ink
            font.pixelSize: theme.small
            font.family: theme.ui
        }
    }
}
