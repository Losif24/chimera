// Main.qml — la ventana: archivos a la izquierda, grafo en medio, informes a la derecha.
// Todo lo de la derecha se copia con un botón, y cada gesto frecuente tiene atajo.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Window
import "components"

ApplicationWindow {
    id: window

    // Tamaño al restaurar desde maximizada (arranca maximizada).
    width: 1680
    height: 980
    minimumWidth: 1080
    minimumHeight: 620
    // ANÁLISIS es su propio proceso; el launcher y CODE se hablan por `ipc`.
    // De reserva (preparada por el launcher) espera oculta a su primer encargo.
    visibility: ipc.enReserva ? Window.Hidden : Window.Maximized
    color: theme.background
    title: app.projects.current
           ? "Chimera ANÁLISIS — " + app.projects.current
           : "Chimera ANÁLISIS"

    property string selected: app.graph.selected
    property string hovered: ""
    property string toast: ""
    property string ultimoAviso: ""
    //: El grafo solo, sin paneles laterales (F11): no cambia el dibujo, sólo el sitio que le queda.
    property bool graphFullscreen: false
    //: La ficha flotante con descripción y motivo (tecla I); se recuerda entre sesiones.
    property bool fichaAmpliada: app.uiPref("fichaAmpliada") === "1"
    //: Hasta cuándo (ms) los reindexados se deben a un cambio hecho aquí: no se anuncian.
    property real cambioPropioHasta: 0
    //: El archivo cortado con Ctrl+X, a la espera de un Ctrl+V en otra carpeta ("" si ninguno).
    property string cortado: ""
    // Las teclas del mapa (flechas, Intro, Supr…) sólo cuando no se escribe ni hay un diálogo o menú abierto.
    readonly property bool escribiendo: activeFocusItem !== null && activeFocusItem.cursorPosition !== undefined
    readonly property bool hayVentanita: fileMenu.opened || folderMenu.opened || moverPopup.opened
                                         || nuevoPopup.opened || confirmar.opened || teclasPopup.opened
                                         || paleta.opened
                                         || filesModal.opened || reportsModal.opened
    readonly property bool teclasLibres: !escribiendo && !hayVentanita && !inspector.renaming

    function alternarFicha() {
        window.fichaAmpliada = !window.fichaAmpliada;
        app.setUiPref("fichaAmpliada", window.fichaAmpliada ? "1" : "0");
    }

    // La ficha del archivo elegido (compacta: también en Vecindario, que es desde donde se trabaja con él).
    function fichaDeLaSeleccion() {
        return window.selected ? app.fileInfo(window.selected) : ({});
    }

    // ── trabajar con un archivo del proyecto sin salir de ANÁLISIS ─────────
    function carpetaDe(path) {
        var corte = path.lastIndexOf("/");
        return corte >= 0 ? path.substring(0, corte) : "";
    }
    //: Un paso del diagrama de flujo es «archivo::símbolo»: las acciones de archivo van a su archivo.
    function archivoDe(path) {
        var corte = path.indexOf("::");
        return corte >= 0 ? path.substring(0, corte) : path;
    }
    function acciones(path, item, x, y) {
        path = window.archivoDe(path || "");
        if (!path) return;
        fileMenu.path = path;
        if (item) fileMenu.popup(item, Qt.point(x, y)); else fileMenu.popup();
    }
    //: «Modificar»: CODE con sólo ese archivo, sin el árbol del proyecto.
    function abrirSolo(path) {
        var ruta = app.filePath(window.archivoDe(path));
        if (ruta) ipc.send("code", { cmd: "soloArchivo", path: ruta });
    }
    function copiarRuta(path, relativa) {
        app.copyText(relativa ? path : app.filePath(path));
        window.flash(relativa ? "Ruta relativa copiada" : "Ruta copiada");
    }
    function renombrar(path) {
        path = window.archivoDe(path || "");
        if (!path) return;
        if (window.selected !== path) app.graph.select(path);
        window.hovered = "";
        inspector.info = app.fileInfo(path);
        inspector.empezarRenombre();
    }
    function confirmarRenombre(nombre) {
        var info = inspector.info;
        if (!nombre || nombre === info.name) { inspector.terminarRenombre(); return; }
        var r = app.renameFile(info.path, nombre);
        if (!r.ok) { inspector.error = r.error; return; }
        window.marcarCambioPropio();
        inspector.terminarRenombre();
        inspector.info = Object.assign({}, info, { name: nombre });
        window.flash("Renombrado: " + nombre);
    }
    function mover(path, carpeta) {
        if (path) moverPopup.abrir(window.archivoDe(path), carpeta);
    }
    function confirmarMover(path, carpeta) {
        var r = app.moveFile(path, carpeta);
        if (!r.ok) { moverPopup.error = r.error; return; }
        window.marcarCambioPropio();
        if (window.cortado === path) window.cortado = "";
        moverPopup.close();
        window.flash("Movido a " + (carpeta === "" ? "la raíz" : carpeta + "/"));
    }
    function duplicar(path) {
        var r = app.duplicateFile(window.archivoDe(path));
        if (r.ok) window.marcarCambioPropio();
        window.flash(r.ok ? "Duplicado: " + r.rel.split("/").pop() : r.error);
    }
    //: El nombre que se propone: la extensión de los vecinos (o la del archivo elegido).
    function nuevoEn(carpeta, comoCarpeta) {
        var ext = window.selected && window.selected.lastIndexOf(".") > 0
                  ? window.selected.substring(window.selected.lastIndexOf(".")) : ".txt";
        nuevoPopup.abrir(carpeta, "nuevo" + ext, !!comoCarpeta);
    }
    function crear(carpeta, nombre, esCarpeta, abrir) {
        var r = app.createEntry(carpeta, nombre, esCarpeta);
        if (!r.ok) { nuevoPopup.error = r.error; return; }
        window.marcarCambioPropio();
        nuevoPopup.close();
        window.flash(esCarpeta ? "Carpeta creada: " + nombre + " — en la rama, suelta archivos en su bloque"
                               : "Creado: " + nombre);
        if (abrir && r.path) ipc.send("code", { cmd: "soloArchivo", path: r.path });
    }
    function nuevaCarpetaEn(carpeta) { window.nuevoEn(carpeta, true); }
    //: «Crear carpeta y mover aquí», desde el diálogo de mover al escribir una ruta que no existe.
    function crearYMover(path, carpeta) {
        var r = app.createFolderAndMove(path, carpeta);
        if (!r.ok) { moverPopup.error = r.error; return; }
        window.marcarCambioPropio();
        if (window.cortado === path) window.cortado = "";
        moverPopup.close();
        window.flash("Carpeta " + carpeta + "/ creada y «" + path.split("/").pop() + "» dentro");
    }
    // ── con el teclado ─────────────────────────────────────────────────────
    //: Flechas: al archivo más cercano en esa dirección, trayéndolo a la vista si hace falta.
    function navegar(dx, dy) {
        var p = canvas.vecino(window.selected, dx, dy);
        if (!p) return;
        app.graph.select(p);
        canvas.asegurarVisible(p);
        files.revealSelected();
    }
    function cortar(path) {
        path = window.archivoDe(path);
        window.cortado = path;
        window.flash("Cortado: " + path.split("/").pop() + " — elige un archivo de otra carpeta y Ctrl+V");
    }
    //: Pegar lo cortado en `carpeta`: se confirma con el mismo diálogo de mover, ya elegida.
    function pegarEn(carpeta) {
        if (!window.cortado) return;
        if (window.carpetaDe(window.cortado) === carpeta) {
            window.flash("Ya está en esa carpeta: elige un archivo de otra");
            return;
        }
        moverPopup.abrir(window.cortado, carpeta);
    }
    function aPapelera(path) {
        path = window.archivoDe(path);
        var imp = app.fileImpact(path);
        confirmar.preguntar(
            "ENVIAR A LA PAPELERA",
            "¿Mandar <b>" + path.split("/").pop() + "</b> a la Papelera de Windows?",
            imp.usedBy > 0 ? imp.usedBy + (imp.usedBy === 1 ? " archivo lo importa" : " archivos lo importan")
                             + " (" + imp.names.join(", ") + "): dejarán de encontrarlo. Se puede recuperar desde la Papelera."
                           : "Nadie lo importa. Se puede recuperar desde la Papelera.",
            "A la Papelera", "trash",
            function() {
                var r = app.trashFile(path);
                if (r.ok) window.marcarCambioPropio();
                window.flash(r.ok ? "En la Papelera: " + path.split("/").pop() : r.error);
            });
    }

    function marcarCambioPropio() { window.cambioPropioHasta = Date.now() + 10000; }

    function flash(message) {
        window.toast = message;
        window.ultimoAviso = message;
        toastTimer.restart();
    }

    // Doble clic sobre un archivo = abrirlo en CODE (otro programa; `ipc` lo arranca si hace falta).
    // ── Ctrl+K: lo elegido en la paleta ───────────────────────────────────────
    function ejecutarPaleta(fila) {
        switch (fila.tipo) {
        case "archivo":
            app.graph.select(fila.clave);
            canvas.centreOn(fila.clave);
            break;
        case "símbolo": {
            var ruta = fila.clave.split(":")[0];
            app.graph.select(ruta);
            canvas.centreOn(ruta);
            app.reportsPane.setTab("archivo");
            break;
        }
        case "carpeta":
            if (app.graph.mode !== "rama") app.graph.setMode("rama");
            app.graph.abrirCarpeta(fila.clave);
            break;
        case "vista":
            app.graph.setMode(fila.clave);
            break;
        case "informe":
            app.reportsPane.setTab(fila.clave);
            break;
        case "orden":
            window.orden(fila.clave);
            break;
        }
    }
    function orden(clave) {
        switch (clave) {
        case "reindexar": app.projects.reindex(); break;
        case "exportar-png": case "exportar-svg": case "exportar-pdf": case "exportar-ia":
            canvas.exportarComo(clave.split("-")[1]); break;
        case "copiar-imagen": {
            var r = app.graph.copyImage();
            window.flash(r ? "Imagen copiada · " + r : "No se pudo copiar la imagen");
            break;
        }
        case "copiar-enlace":
            app.copyText(app.enlaceVista());
            window.flash("Enlace a esta vista copiado: pégalo en Ctrl+K o pásalo a ch-an");
            break;
        case "abrir-enlace": {
            var fallo = app.abrirEnlace(app.textoPortapapeles());
            if (fallo) window.flash(fallo);
            break;
        }
        case "pantalla-completa": window.graphFullscreen = !window.graphFullscreen; break;
        case "encajar": canvas.fit(); break;
        case "leyenda": canvas.alternarLeyenda(); break;
        case "enfoque": canvas.alternarEnfoque(); break;
        case "por-papel": app.graph.setByRole(!app.graph.byRole); break;
        case "anclar": app.graph.toggleAnchor(); break;
        case "atras": app.graph.back(); break;
        case "adelante": app.graph.forward(); break;
        case "subir": app.graph.subirNivel(); break;
        case "abrir-code": if (window.selected) window.openEditor(window.selected); break;
        case "lanzador": window.returnToLauncher(); break;
        case "teclas": teclasPopup.open(); break;
        }
    }

    // Un paso del flujo («archivo::símbolo») se separa: CODE recibe el archivo y la línea del paso.
    function openEditor(path, line) {
        if (path.indexOf("::") >= 0) {
            var sitio = app.graph.ubicarNodo(path);
            path = sitio.path;
            if (!line) line = sitio.line;
        }
        ipc.send("code", { cmd: "openFile", project: app.projects.current, path: path, line: line || 0 });
    }
    // Doble clic o Intro en el mapa: un módulo de la rama (carpeta/ o fuera:…) no se
    // abre en CODE (es una carpeta y daba «Permission denied»): se entra en él.
    // Un archivo se abre en la ventanita de código, junto a su ficha (CODE, desde su menú).
    function abrirOEntrar(path) {
        if (path.endsWith("/") || path.indexOf("fuera:") === 0) { app.graph.activate(path); return; }
        var linea = 0;
        if (path.indexOf("::") >= 0) {
            var sitio = app.graph.ubicarNodo(path);
            path = sitio.path;
            linea = sitio.line || 0;
        }
        // La ventanita es otra ventana: la ficha del mapa y ANÁLISIS, en pantalla.
        var b = canvas.hoveredBox, p = canvas.mapToGlobal(b.x, b.y);
        codigo.zona = Qt.rect(window.x, window.y, window.width, window.height);
        codigo.abrir(path, b.width > 0 ? Qt.rect(p.x, p.y, b.width, b.height) : b, linea);
    }

    // El botón «casa»: al launcher, abriéndolo si hace falta.
    function returnToLauncher() {
        ipc.send("launcher", { cmd: "focus" });
    }

    function _present() {
        if (window.visibility === Window.Minimized || !window.visible) window.showMaximized();
        if (Qt.platform.pluginName !== "offscreen") window.raise();  // sin pantalla no existe «al frente»
        window.requestActivate();
    }

    // Lo que llega de las otras dos apps (ver `ui/ipc.py`).
    function handleMessage(m) {
        switch (m.cmd) {
        case "focus":
            window._present();
            if (m.aviso) window.flash(m.aviso);
            break;
        case "openProject":
            if (m.name && app.projects.current !== m.name) app.projects.open(m.name);
            window._present();
            break;
        case "enlace": {
            // `ch-an "chimera://analisis/…"`: la misma vista, con el mismo encuadre.
            var fallo = app.abrirEnlace(m.url);
            if (fallo) window.flash(fallo);
            window._present();
            break;
        }
        case "selectFile":
            if (m.project && app.projects.current !== m.project && !app.projects.open(m.project)) {
                window.flash("No se ha podido abrir «" + m.project + "»");
                break;
            }
            if (m.path) app.graph.select(m.path);
            window._present();
            break;
        case "openPath": {
            // `ch-an .` o «Analizar con Chimera»: el proyecto que la contiene, o se indexa la carpeta.
            var hallado = app.projects.projectForPath(m.path);
            if (hallado.name) {
                if (app.projects.current !== hallado.name) app.projects.open(hallado.name);
                if (hallado.rel) app.graph.select(hallado.rel);
            } else {
                window.flash("Indexando " + m.path + "…");
                app.projects.add(hallado.folder);
            }
            window._present();
            break;
        }
        case "proyectoMovido":
            // Renombrado o reubicado en el launcher: el índice abierto se suelta y se reabre.
            app.projects.movido(m.viejo, m.nuevo);
            if (m.viejo !== m.nuevo && app.projects.current === m.nuevo)
                window.flash("«" + m.viejo + "» ahora se llama «" + m.nuevo + "»");
            break;
        case "addProject":
            window._present();
            projectBar.openAddProjectDialog();
            break;
        case "proyectoNuevo":
            // Lo indexó el launcher: sólo sale en la lista, sin enseñar esta ventana.
            app.projects.recargar();
            break;
        case "quit":
            Qt.quit();
            break;
        }
    }

    Connections {
        target: ipc
        function onMessageReceived(message) { window.handleMessage(message); }
    }

    Component.onCompleted: {
        var first = ipc.initialMessage;
        if (first && first.cmd) window.handleMessage(first);
        ipc.announceReady();
    }

    Timer {
        id: toastTimer
        interval: 3200
        onTriggered: window.toast = ""
    }

    // ── atajos ──────────────────────────────────────────────────────────────
    // Esc deshace lo último pendiente: primero un corte, luego la selección.
    // Cerrar ANÁLISIS cierra también la ventanita; con cambios sin guardar, primero pregunta.
    onClosing: function(close) {
        if (!codigo.abierta) return;
        if (codigo.sucio) { close.accepted = false; codigo._traer(); codigo.cerrar(); }
        else codigo.visible = false;
    }
    Shortcut { sequence: "Esc";          enabled: !window.hayVentanita && !inspector.renaming
               onActivated: {
                   if (window.cortado) { window.cortado = ""; window.flash("Corte cancelado"); }
                   else app.graph.clearSelection();
               } }
    Shortcut { sequence: "/";            onActivated: files.focusSearch() }
    Shortcut { sequence: "Ctrl+F";       onActivated: files.focusSearch() }
    Shortcut { sequence: "F";            onActivated: canvas.fit() }
    Shortcut { sequence: "F11";          onActivated: window.graphFullscreen = !window.graphFullscreen }
    // `=` junto a `+`: en un teclado normal el más lleva Shift.
    Shortcut { sequences: ["+", "="];    onActivated: canvas.zoomIn() }
    Shortcut { sequences: ["-", "_"];    onActivated: canvas.zoomOut() }
    // Con la ventanita de código delante, Ctrl+S guarda el archivo; si no, la imagen del mapa.
    Shortcut { sequence: "Ctrl+S";       onActivated: canvas.askForPng() }
    Shortcut { sequence: "Ctrl+C";       onActivated: { app.reportsPane.copy(); flash("Informe copiado"); } }
    Shortcut { sequence: "Ctrl+Shift+C"; onActivated: {
                   var r = app.graph.copyImage();
                   flash(r ? "Imagen copiada · " + r : "No se pudo copiar la imagen");
               } }
    Shortcut { sequence: "Ctrl+Shift+F"; onActivated: { app.reportsPane.copyFlow(); flash("Flujo copiado"); } }
    Shortcut { sequence: "Ctrl+R";       onActivated: app.projects.reindex() }
    Shortcut { sequence: "Alt+Left";     onActivated: app.graph.back() }
    Shortcut { sequence: "Alt+Right";    onActivated: app.graph.forward() }
    Shortcut { sequence: "Ctrl+P";       onActivated: app.graph.toggleAnchor() }
    Shortcut { sequence: "I";            onActivated: window.alternarFicha() }
    Shortcut { sequence: "L";            enabled: window.teclasLibres; onActivated: canvas.alternarLeyenda() }
    Shortcut { sequence: "F1";           onActivated: teclasPopup.open() }
    Shortcut { sequences: ["Ctrl+K", "Ctrl+Shift+P"]; onActivated: paleta.abrir("") }
    // En la rama por módulos, Retroceso sube un nivel (y Alt+↑, como en un explorador de archivos).
    Shortcut { sequences: ["Backspace", "Alt+Up"]; enabled: window.teclasLibres && app.graph.mode === "rama"
               && app.graph.ramaMigas.length > 1; onActivated: app.graph.subirNivel() }
    // Sobre el archivo elegido: renombrar, abrir sólo él en CODE, mover, duplicar, nuevo junto a él y Papelera.
    Shortcut { sequence: "F2";           enabled: window.teclasLibres && window.selected !== ""
                                         onActivated: window.renombrar(window.selected) }
    Shortcut { sequence: "Ctrl+E";       enabled: window.selected !== ""; onActivated: window.abrirSolo(window.selected) }
    Shortcut { sequence: "Ctrl+M";       enabled: window.teclasLibres && window.selected !== ""
                                         onActivated: window.mover(window.selected) }
    Shortcut { sequence: "Ctrl+D";       enabled: window.teclasLibres && window.selected !== ""
                                         onActivated: window.duplicar(window.selected) }
    Shortcut { sequence: "Ctrl+N";       enabled: window.teclasLibres
                                         onActivated: window.nuevoEn(window.carpetaDe(window.selected)) }
    Shortcut { sequence: "Ctrl+Shift+N"; enabled: window.teclasLibres
                                         onActivated: window.nuevaCarpetaEn(window.carpetaDe(window.selected)) }
    Shortcut { sequence: "Del";          enabled: window.teclasLibres && window.selected !== ""
                                         onActivated: window.aPapelera(window.selected) }
    // Cortar y pegar: el archivo cortado va a la carpeta del que esté elegido al pegar.
    Shortcut { sequence: "Ctrl+X";       enabled: window.teclasLibres && window.selected !== ""
                                         onActivated: window.cortar(window.selected) }
    Shortcut { sequence: "Ctrl+V";       enabled: window.teclasLibres && window.cortado !== ""
                                         onActivated: window.pegarEn(window.carpetaDe(window.selected)) }
    // Moverse por el mapa sin ratón: al archivo más cercano en esa dirección; Intro lo abre.
    Shortcut { sequence: "Left";         enabled: window.teclasLibres; onActivated: window.navegar(-1, 0) }
    Shortcut { sequence: "Right";        enabled: window.teclasLibres; onActivated: window.navegar(1, 0) }
    Shortcut { sequence: "Up";           enabled: window.teclasLibres; onActivated: window.navegar(0, -1) }
    Shortcut { sequence: "Down";         enabled: window.teclasLibres; onActivated: window.navegar(0, 1) }
    Shortcut { sequences: ["Return", "Enter"]; enabled: window.teclasLibres && window.selected !== ""
               onActivated: window.abrirOEntrar(window.selected) }
    Shortcut { sequences: ["Menu", "Shift+F10"]; enabled: window.teclasLibres && window.selected !== ""
                                         onActivated: window.acciones(window.selected, inspector, 40, 0) }
    // Una tecla por vista en el orden de la barra (el 0 es la décima: Estructura); el `if` cubre que haya menos.
    Shortcut { sequences: ["1","2","3","4","5","6","7","8","9","0"]
               onActivated: {
                   var elegido = app.modes[sequence === "0" ? 9 : parseInt(sequence) - 1];
                   if (elegido) app.graph.setMode(elegido.id);
               } }

    // ── cuerpo ──────────────────────────────────────────────────────────────
    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        ProjectBar {
            id: projectBar
            Layout.fillWidth: true
            onFlash: function(message) { window.flash(message); }
            onOpenCode: function(folder) { ipc.send("code", { cmd: "openFolder", folder: folder }); }
            onOpenCodeForCurrentProject: ipc.send("code", { cmd: "openProject", name: app.projects.current })
            onHome: window.returnToLauncher()
            onOpenThemeSettings: themePresetsDialog.open()
        }

        // Item liso alrededor del SplitView: las pestañas de colapsar viven fuera del borde de cada panel.
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

        SplitView {
            id: splitView
            anchors.fill: parent
            orientation: Qt.Horizontal

            handle: Rectangle {
                implicitWidth: 5
                color: SplitHandle.pressed ? theme.accent
                     : SplitHandle.hovered ? theme.border_strong : theme.border
                Behavior on color { ColorAnimation { duration: theme.fast } }
            }

            // ── izquierda: los archivos ─────────────────────────────────────
            Panel {
                id: filesPanel
                //: Fuera del todo en pantalla completa: SplitView no cuenta a un hijo invisible.
                visible: !window.graphFullscreen

                // Colapsado a una tira de iconos; se recuerda el ancho de antes para devolverlo tal cual.
                property bool collapsed: false
                // Proporcional a la ventana (con topes): a 125 % o en pantalla chica el mapa conserva su parte.
                property real expandedWidth: Math.round(Math.max(220, Math.min(300, window.width * 0.19)))
                readonly property real railWidth: 52

                // El ancho NUNCA se ata a `collapsed`: en el primer layout SplitView colapsaba solo a veces.
                SplitView.preferredWidth: expandedWidth
                SplitView.minimumWidth: 220

                function toggleCollapse() {
                    if (collapsed) {
                        collapsed = false;
                        SplitView.minimumWidth = expandedWidth;
                        SplitView.maximumWidth = expandedWidth;
                    } else {
                        expandedWidth = width;
                        collapsed = true;
                        SplitView.minimumWidth = railWidth;
                        SplitView.maximumWidth = railWidth;
                    }
                    filesBoundsTimer.restart();
                }
                // Suelta el máximo forzado para que el borde se pueda volver a arrastrar.
                Timer {
                    id: filesBoundsTimer
                    interval: 30
                    onTriggered: {
                        filesPanel.SplitView.minimumWidth = filesPanel.collapsed
                            ? filesPanel.railWidth : 220;
                        filesPanel.SplitView.maximumWidth = filesPanel.collapsed
                            ? filesPanel.railWidth : 100000;
                    }
                }

                title: collapsed ? "" : "ARCHIVOS"
                subtitle: collapsed ? "" : (app.files.visibleCount === app.files.totalCount
                          ? app.files.totalCount + " archivos"
                          : app.files.visibleCount + " de " + app.files.totalCount)

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: theme.space_2
                    spacing: theme.space_2
                    visible: !filesPanel.collapsed

                    FileList {
                        id: files
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        selectedPath: window.selected
                        onPicked: function(path) { app.graph.select(path); }
                        onActivated: function(path) { window.openEditor(path); }
                        onMenuRequested: function(path) { window.acciones(path); }
                        // Intro o Esc en la búsqueda: el teclado vuelve al mapa (flechas, F2, Ctrl+X…).
                        onSoltarFoco: canvas.forceActiveFocus()
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 4
                        IconButton {
                            //: Barra baja a la escala de la lista (26 px, icono 14).
                            Layout.preferredHeight: 26
                            iconSize: 14
                            iconName: "back"
                            enabled: app.graph.canGoBack
                            tip: "Atrás  (Alt+←)"
                            onClicked: app.graph.back()
                        }
                        IconButton {
                            Layout.preferredHeight: 26
                            iconSize: 14
                            iconName: "forward"
                            enabled: app.graph.canGoForward
                            tip: "Adelante  (Alt+→)"
                            onClicked: app.graph.forward()
                        }
                        IconButton {
                            Layout.preferredHeight: 26
                            iconSize: 14
                            iconName: "plus"
                            enabled: app.projects.current !== ""
                            tip: "Nuevo archivo junto al elegido  (Ctrl+N)"
                            onClicked: window.nuevoEn(window.carpetaDe(window.selected))
                        }
                        IconButton {
                            Layout.preferredHeight: 26
                            iconSize: 14
                            iconName: "folder"
                            enabled: app.projects.current !== ""
                            tip: "Nueva carpeta junto al elegido; «a/b» crea varias  (Ctrl+Mayús+N)"
                            onClicked: window.nuevaCarpetaEn(window.carpetaDe(window.selected))
                        }
                        IconButton {
                            Layout.preferredHeight: 26
                            iconSize: 14
                            Layout.fillWidth: true
                            //: Con el panel estrecho se queda en icono (lo dice el tooltip) en vez de «Fijar co…».
                            elideText: true
                            iconName: "pin"
                            text: width < 132 ? "" : (app.graph.anchor ? "Soltar ancla" : "Fijar conexión")
                            active: app.graph.anchor !== ""
                            enabled: window.selected !== "" || app.graph.anchor !== ""
                            tip: "Mantiene encendidas las conexiones del archivo elegido  (Ctrl+P)"
                            onClicked: app.graph.toggleAnchor()
                        }
                    }
                }

                // Colapsado: lupa y los puntos de cada papel; piden la lista en un modal, sin desplegar el panel.
                Column {
                    anchors.top: parent.top
                    anchors.topMargin: theme.space_2
                    anchors.horizontalCenter: parent.horizontalCenter
                    spacing: 3
                    visible: filesPanel.collapsed

                    Rectangle {
                        id: searchRail
                        width: 34
                        height: 28
                        radius: theme.radius_small
                        color: searchHover.containsMouse ? theme.raised : "transparent"
                        Icon {
                            anchors.centerIn: parent
                            name: "search"
                            size: 15
                            tint: searchHover.containsMouse ? theme.accent : theme.ink_faint
                        }
                        MouseArea {
                            id: searchHover
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                files.roleFilter = "";
                                app.files.setRoleFilter("");
                                filesModalList.roleFilter = "";
                                filesModal.open();
                            }
                            ToolTip.visible: containsMouse
                            ToolTip.delay: 500
                            ToolTip.text: "Buscar un archivo"
                        }
                    }

                    Rectangle {
                        width: 22; height: 1
                        anchors.horizontalCenter: parent.horizontalCenter
                        color: theme.border
                    }

                    Repeater {
                        model: app.roles
                        // El mismo punto de color que en la lista y la leyenda: un papel se reconoce por su color.
                        Rectangle {
                            id: roleDot
                            required property var modelData
                            readonly property bool active: files.roleFilter === modelData.value
                            width: 34
                            height: 28
                            radius: theme.radius_small
                            color: active ? theme.accent_soft
                                 : (hover.containsMouse ? theme.raised : "transparent")
                            border.width: active ? 1 : 0
                            border.color: theme.accent
                            Behavior on color { ColorAnimation { duration: theme.fast } }

                            Rectangle {
                                anchors.centerIn: parent
                                width: 8; height: 8; radius: 2
                                color: roleDot.modelData.value
                                       ? roleDot.modelData.color : theme.ink_faint
                                opacity: roleDot.active ? 1 : 0.7
                            }
                            MouseArea {
                                id: hover
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    files.roleFilter = roleDot.modelData.value;
                                    app.files.setRoleFilter(roleDot.modelData.value);
                                    filesModalList.roleFilter = roleDot.modelData.value;
                                    filesModal.open();
                                }
                                ToolTip.visible: containsMouse
                                ToolTip.delay: 500
                                ToolTip.text: roleDot.modelData.label
                            }
                        }
                    }
                }
            }

            // ── centro: el grafo ────────────────────────────────────────────
            Item {
                SplitView.fillWidth: true
                SplitView.minimumWidth: 380

                GraphCanvas {
                    id: canvas
                    anchors.fill: parent
                    fullscreen: window.graphFullscreen

                    onHovered: function(path) {
                        window.hovered = path;
                        if (path.indexOf("barra::") === 0) {
                            gracia.stop();
                            barraCard.info = app.graph.barraInfo(path);
                            return;
                        }
                        if (barraCard.hasInfo) { barraCard.info = ({}); }
                        if (inspector.renaming) return;
                        if (path) {
                            gracia.stop();
                            inspector.info = app.fileInfo(path);
                        } else {
                            gracia.restart();
                        }
                    }
                    onPicked: function(path) { if (path.indexOf("barra::") === 0) return; app.graph.select(path); files.revealSelected(); }
                    onActivated: function(path) { if (path.indexOf("barra::") === 0) return; window.abrirOEntrar(path); }
                    onCleared: app.graph.clearSelection()
                    onFlash: function(message) { window.flash(message); }
                    onFullscreenToggled: window.graphFullscreen = !window.graphFullscreen
                    onMenuRequested: function(path, x, y) {
                        if (path.indexOf("barra::") === 0) return;
                        window.acciones(path, canvas, x, y);
                    }
                    onZoneMenuRequested: function(folder, x, y) {
                        folderMenu.carpeta = folder;
                        folderMenu.popup(canvas, Qt.point(x, y));
                    }
                    // Soltado sobre otra carpeta: se confirma con la lista y el impacto a la vista.
                    onDropped: function(path, folder) { window.mover(path, folder); }
                }

                InspectorCard {
                    id: inspector
                    anchors.bottom: parent.bottom
                    anchors.bottomMargin: theme.space_3
                    expanded: window.fichaAmpliada
                    // Mientras se lleva un archivo a otra carpeta, la ficha no estorba.
                    oculta: canvas.carrying !== "" || barraCard.hasInfo
                    cortado: window.cortado
                    onToggleRequested: window.alternarFicha()
                    onMenuRequested: function(x, y) { window.acciones(info.path, inspector, x, y); }
                    onRenameConfirmed: function(nombre) { window.confirmarRenombre(nombre); }
                    onHoveredChanged: if (!hovered && !window.hovered && !renaming) gracia.restart()
                    // Si tapa el archivo señalado, se pasa a la derecha y se queda allí hasta señalar otro.
                    readonly property rect hueco: canvas.hoveredBox
                    property bool aLaDerecha: false
                    onHuecoChanged: if (hueco.width > 0) aLaDerecha = hueco.x < theme.space_3 + width + 8
                        && hueco.y + hueco.height > parent.height - height - theme.space_3 - 8
                    x: aLaDerecha ? parent.width - width - 54 : theme.space_3
                    Behavior on x { NumberAnimation { duration: theme.normal; easing.type: Easing.OutCubic } }
                }

                // La ficha de una barra de gráfica: se queda mientras el ratón está en la barra o en ella.
                BarraCard {
                    id: barraCard
                    anchors.bottom: parent.bottom
                    anchors.bottomMargin: theme.space_3
                    x: theme.space_3
                    onPicked: function(path) { app.graph.select(path); files.revealSelected(); }
                    onHoveredChanged: if (!hovered && !window.hovered.startsWith("barra::")) barraCierre.restart()
                }
                Timer {
                    id: barraCierre
                    interval: 350
                    onTriggered: {
                        if (barraCard.hovered || window.hovered.startsWith("barra::")) return;
                        barraCard.info = ({});
                    }
                }

                // Al dejar un archivo, la ficha espera un momento: da tiempo a llegar a ella y pulsarla.
                Timer {
                    id: gracia
                    interval: 550
                    onTriggered: {
                        if (window.hovered || inspector.hovered || inspector.renaming) return;
                        inspector.info = window.fichaDeLaSeleccion();
                    }
                }

                // El aviso flotante: abajo, justo encima de la ficha (donde se está mirando); se va solo.
                Rectangle {
                    readonly property real sobreFicha: inspector.opacity > 0.5 ? inspector.height + theme.space_3 : 0
                    anchors.horizontalCenter: parent.horizontalCenter
                    anchors.bottom: parent.bottom
                    anchors.bottomMargin: window.toast ? sobreFicha + theme.space_3 + 6 : -40
                    width: toastText.width + 30
                    height: 32
                    radius: 16
                    color: theme.overlay
                    border.width: 1
                    border.color: theme.accent
                    opacity: window.toast ? 1 : 0
                    visible: opacity > 0.01

                    Behavior on anchors.bottomMargin { NumberAnimation { duration: theme.normal; easing.type: Easing.OutCubic } }
                    //: Entra en 190 ms y se va en 110: la salida, más corta. Flota con sombra.
                    Behavior on opacity { NumberAnimation { duration: window.toast ? theme.normal : theme.fast } }
                    Rectangle { z: -1; x: -1; y: 1; width: parent.width + 2; height: parent.height + 2; radius: parent.radius + 1; color: "#40000000" }

                    Text {
                        id: toastText
                        anchors.centerIn: parent
                        // El último aviso se queda escrito mientras se desvanece: sin él quedaba una pastilla vacía.
                        text: window.ultimoAviso
                        color: theme.accent
                        font.pixelSize: theme.body
                        font.family: theme.ui
                        font.weight: Font.DemiBold
                    }
                }
            }

            // ── derecha: los informes ───────────────────────────────────────
            Panel {
                id: reportsPanel
                visible: !window.graphFullscreen
                property bool collapsed: false
                property real expandedWidth: Math.round(Math.max(340, Math.min(520, window.width * 0.31)))
                readonly property real railWidth: 52

                // Igual que en filesPanel: el ancho no se ata a `collapsed`.
                SplitView.preferredWidth: expandedWidth
                SplitView.minimumWidth: 340

                function toggleCollapse() {
                    if (collapsed) {
                        collapsed = false;
                        SplitView.minimumWidth = expandedWidth;
                        SplitView.maximumWidth = expandedWidth;
                    } else {
                        expandedWidth = width;
                        collapsed = true;
                        SplitView.minimumWidth = railWidth;
                        SplitView.maximumWidth = railWidth;
                    }
                    boundsTimer.restart();
                }
                Timer {
                    id: boundsTimer
                    interval: 30
                    onTriggered: {
                        reportsPanel.SplitView.minimumWidth = reportsPanel.collapsed
                            ? reportsPanel.railWidth : 340;
                        reportsPanel.SplitView.maximumWidth = reportsPanel.collapsed
                            ? reportsPanel.railWidth : 100000;
                    }
                }

                //: Al volver del Diagrama de flujo el informe entra con un fundido corto (110 ms).
                ReportPane {
                    id: informeDerecha
                    anchors.fill: parent
                    visible: !reportsPanel.collapsed && app.graph.mode !== "flujo"
                    onVisibleChanged: if (visible) fundidoInforme.restart()
                    NumberAnimation { id: fundidoInforme; target: informeDerecha; property: "opacity"; from: 0; to: 1; duration: theme.fast }
                    onFlash: function(message) { window.flash(message); }
                }

                // En el Diagrama de flujo, la derecha es su panel; sólo se crea entonces (lee el recorrido).
                // Asíncrono: crearlo no frena el cambio de vista, aparece unos fotogramas después.
                Loader {
                    anchors.fill: parent
                    id: cargaFlujo
                    asynchronous: true
                    active: !reportsPanel.collapsed && app.graph.mode === "flujo"
                    //: Cuando termina de crearse aparece con fundido y 6 px desde abajo (190 ms).
                    transform: Translate { id: cargaFlujoY }
                    onLoaded: entradaFlujo.restart()
                    ParallelAnimation {
                        id: entradaFlujo
                        NumberAnimation { target: cargaFlujo; property: "opacity"; from: 0; to: 1; duration: theme.normal; easing.type: Easing.OutCubic }
                        NumberAnimation { target: cargaFlujoY; property: "y"; from: theme.reducedMotion === true ? 0 : 6; to: 0; duration: theme.normal; easing.type: Easing.OutCubic }
                    }
                    sourceComponent: Component {
                        FlujoPanel {
                            onFlash: function(message) { window.flash(message); }
                            onAbrir: function(path, line) { window.openEditor(path, line); }
                        }
                    }
                }

                // Colapsado: las pestañas de siempre con su icono; elegir una abre el informe en un modal.
                Column {
                    anchors.top: parent.top
                    anchors.topMargin: theme.space_2
                    anchors.horizontalCenter: parent.horizontalCenter
                    spacing: 3
                    visible: reportsPanel.collapsed

                    Repeater {
                        model: app.tabs
                        IconButton {
                            required property var modelData
                            iconName: modelData.icon
                            active: app.reportsPane.tab === modelData.id
                            tip: modelData.label
                            onClicked: {
                                app.reportsPane.setTab(modelData.id);
                                reportsModal.open();
                            }
                        }
                    }
                }
            }
        }

        // Hermanas del SplitView dentro del Item: fuera, el ColumnLayout les reescribía x/y en cada pasada.
        // Centradas sobre el tirador de 5 px (handle de splitView).
        CollapseTab {
            visible: !window.graphFullscreen
            attachedLeft: true
            collapsed: filesPanel.collapsed
            x: Math.round(filesPanel.x + filesPanel.width + (5 - width) / 2)
            y: filesPanel.y + (filesPanel.height - height) / 2
            tip: filesPanel.collapsed ? "Mostrar los archivos" : "Colapsar a iconos"
            onActivated: filesPanel.toggleCollapse()
        }
        CollapseTab {
            visible: !window.graphFullscreen
            attachedLeft: false
            collapsed: reportsPanel.collapsed
            x: Math.round(reportsPanel.x - 5 + (5 - width) / 2)
            y: reportsPanel.y + (reportsPanel.height - height) / 2
            tip: reportsPanel.collapsed ? "Mostrar los informes" : "Colapsar a iconos"
            onActivated: reportsPanel.toggleCollapse()
        }
        }

        StatusStrip {
            Layout.fillWidth: true
            busy: app.projects.busy
            message: app.projects.busy ? app.projects.status : app.graph.status
            note: app.projects.busy ? "" : app.projects.status
        }
    }

    // Ventana aparte, sin dueño: minimizar ANÁLISIS no la minimiza.
    CodigoRapido {
        id: codigo
        onFlash: function(message) { window.flash(message); }
        onAbrirEnCode: function(path, line) { window.openEditor(path, line); }
    }

    // ── lo que pide un carril colapsado, en un modal y no expandiendo ───────
    PanelModal {
        id: filesModal
        title: "ARCHIVOS"
        onOpened: filesModalList.focusSearch()

        FileList {
            id: filesModalList
            anchors.fill: parent
            anchors.margins: theme.space_2
            selectedPath: window.selected
            onPicked: function(path) {
                app.graph.select(path);
                filesModal.close();
            }
            onActivated: function(path) {
                filesModal.close();
                window.openEditor(path);
            }
            onMenuRequested: function(path) { window.acciones(path); }
            onSoltarFoco: { filesModal.close(); canvas.forceActiveFocus(); }
        }
    }

    PanelModal {
        id: reportsModal
        title: "INFORMES"

        ReportPane {
            anchors.fill: parent
            onFlash: function(message) { window.flash(message); }
        }
    }

    ThemePresetsDialog { id: themePresetsDialog }

    // ── las acciones de un archivo: clic en la ficha, botón derecho en el mapa o en la lista ─
    ThemedMenu {
        id: fileMenu
        property string path: ""
        readonly property string nombre: path.split("/").pop()
        menuWidth: 300

        ThemedMenuItem {
            checkColumn: false
            text: "Modificar en CODE (sólo este archivo)"
            hint: "Ctrl+E"
            onTriggered: window.abrirSolo(fileMenu.path)
        }
        ThemedMenuItem {
            checkColumn: false
            text: "Abrir en CODE con el proyecto"
            hint: "doble clic"
            onTriggered: window.openEditor(fileMenu.path)
        }
        MenuSeparator { contentItem: Rectangle { implicitHeight: 1; color: theme.border } }
        ThemedMenuItem {
            checkColumn: false
            text: "Renombrar…"
            hint: "F2"
            onTriggered: window.renombrar(fileMenu.path)
        }
        ThemedMenuItem {
            checkColumn: false
            text: "Mover a otra carpeta…"
            hint: "Ctrl+M"
            onTriggered: window.mover(fileMenu.path)
        }
        ThemedMenuItem {
            checkColumn: false
            text: "Duplicar"
            hint: "Ctrl+D"
            onTriggered: window.duplicar(fileMenu.path)
        }
        ThemedMenuItem {
            checkColumn: false
            text: "Nuevo archivo junto a este…"
            hint: "Ctrl+N"
            onTriggered: window.nuevoEn(window.carpetaDe(fileMenu.path))
        }
        ThemedMenuItem {
            checkColumn: false
            text: "Nueva carpeta junto a este…"
            hint: "Ctrl+Mayús+N"
            onTriggered: window.nuevaCarpetaEn(window.carpetaDe(fileMenu.path))
        }
        ThemedMenuItem {
            checkColumn: false
            text: "Cortar (para pegarlo en otra carpeta)"
            hint: "Ctrl+X"
            onTriggered: window.cortar(fileMenu.path)
        }
        ThemedMenuItem {
            checkColumn: false
            // Sólo con algo cortado que no esté ya en esta carpeta.
            visible: window.cortado !== "" && window.carpetaDe(window.cortado) !== window.carpetaDe(fileMenu.path)
            height: visible ? implicitHeight : 0
            text: "Pegar «" + window.cortado.split("/").pop() + "» en esta carpeta"
            hint: "Ctrl+V"
            onTriggered: window.pegarEn(window.carpetaDe(fileMenu.path))
        }
        MenuSeparator { contentItem: Rectangle { implicitHeight: 1; color: theme.border } }
        ThemedMenuItem {
            checkColumn: false
            text: "Copiar la ruta"
            onTriggered: window.copiarRuta(fileMenu.path, false)
        }
        ThemedMenuItem {
            checkColumn: false
            text: "Copiar la ruta relativa"
            onTriggered: window.copiarRuta(fileMenu.path, true)
        }
        ThemedMenuItem {
            checkColumn: false
            text: "Abrir en el explorador"
            onTriggered: app.revealInExplorer(fileMenu.path)
        }
        MenuSeparator { contentItem: Rectangle { implicitHeight: 1; color: theme.border } }
        ThemedMenuItem {
            checkColumn: false
            text: "Centrar el grafo aquí"
            onTriggered: app.graph.activate(fileMenu.path)
        }
        ThemedMenuItem {
            checkColumn: false
            text: app.graph.anchor === fileMenu.path ? "Soltar el ancla" : "Anclar esta conexión"
            hint: "Ctrl+P"
            onTriggered: { app.graph.select(fileMenu.path); app.graph.toggleAnchor(); }
        }
        ThemedMenuItem {
            checkColumn: false
            text: "Copiar el flujo de dependencias"
            onTriggered: {
                app.graph.select(fileMenu.path);
                app.reportsPane.copyFlow();
                window.flash("Flujo copiado");
            }
        }
        ThemedMenuItem {
            checkColumn: false
            text: "Ver el impacto de tocarlo"
            onTriggered: { app.graph.select(fileMenu.path); app.reportsPane.setTab("impacto"); }
        }
        ThemedMenuItem {
            checkColumn: false
            text: "Ver qué hay dentro"
            onTriggered: { app.graph.select(fileMenu.path); app.reportsPane.setTab("dentro"); }
        }
        MenuSeparator { contentItem: Rectangle { implicitHeight: 1; color: theme.border } }
        ThemedMenuItem {
            checkColumn: false
            text: "Enviar a la Papelera…"
            hint: "Supr"
            onTriggered: window.aPapelera(fileMenu.path)
        }
    }

    // ── botón derecho sobre el fondo de una carpeta (Rama, Mapa de peso) ────
    ThemedMenu {
        id: folderMenu
        property string carpeta: ""
        menuWidth: 280

        ThemedMenuItem {
            checkColumn: false
            text: "Nuevo archivo en " + (folderMenu.carpeta === "" ? "la raíz" : folderMenu.carpeta.split("/").pop() + "/") + "…"
            onTriggered: window.nuevoEn(folderMenu.carpeta)
        }
        ThemedMenuItem {
            checkColumn: false
            text: "Nueva carpeta en " + (folderMenu.carpeta === "" ? "la raíz" : folderMenu.carpeta.split("/").pop() + "/") + "…"
            onTriggered: window.nuevaCarpetaEn(folderMenu.carpeta)
        }
        ThemedMenuItem {
            checkColumn: false
            visible: window.cortado !== "" && window.carpetaDe(window.cortado) !== folderMenu.carpeta
            height: visible ? implicitHeight : 0
            text: "Pegar «" + window.cortado.split("/").pop() + "» aquí"
            onTriggered: window.pegarEn(folderMenu.carpeta)
        }
        ThemedMenuItem {
            checkColumn: false
            text: "Copiar la ruta de la carpeta"
            onTriggered: {
                app.copyText(folderMenu.carpeta === "" ? app.filePath(".") : app.filePath(folderMenu.carpeta));
                window.flash("Ruta copiada");
            }
        }
    }

    MoverPopup {
        id: moverPopup
        onMoverPedido: function(path, carpeta) { window.confirmarMover(path, carpeta); }
        onCrearYMoverPedido: function(path, carpeta) { window.crearYMover(path, carpeta); }
    }
    NuevoPopup {
        id: nuevoPopup
        onCrearPedido: function(carpeta, nombre, esCarpeta, abrir) { window.crear(carpeta, nombre, esCarpeta, abrir); }
    }
    ConfirmarPopup { id: confirmar }
    TeclasPopup { id: teclasPopup }
    Paleta {
        id: paleta
        onElegido: function(fila) { window.ejecutarPaleta(fila); }
    }

    // ── sin proyecto: decir qué hacer, no dejar la ventana vacía ────────────
    //: Al aparecer, icono, título, texto y botón entran uno tras otro (100 ms entre cada uno,
    //: 300 ms cada uno, fundido y 12 px). Con animaciones reducidas, sólo el fundido.
    Rectangle {
        id: sinProyecto
        anchors.fill: parent
        color: theme.background
        visible: app.projects.current === "" && !app.projects.busy
        property real _entrada: 1
        function _paso(i) {
            var t = Math.max(0, Math.min(1, (_entrada * 600 - i * 100) / 300));
            return 1 - Math.pow(1 - t, 3);
        }
        function _baja(i) { return theme.reducedMotion === true ? 0 : 12 * (1 - _paso(i)); }
        NumberAnimation { id: entradaSinProyecto; target: sinProyecto; property: "_entrada"; from: 0; to: 1; duration: 600 }
        onVisibleChanged: if (visible) entradaSinProyecto.restart()
        Component.onCompleted: if (visible) entradaSinProyecto.restart()

        Column {
            anchors.centerIn: parent
            spacing: theme.space_3
            width: 460

            Icon {
                name: "quimera"
                size: 46
                tint: theme.accent
                anchors.horizontalCenter: parent.horizontalCenter
                opacity: sinProyecto._paso(0)
                transform: Translate { y: sinProyecto._baja(0) }
            }
            Text {
                opacity: sinProyecto._paso(1)
                transform: Translate { y: sinProyecto._baja(1) }
                text: "Todavía no hay ningún proyecto indexado"
                color: theme.ink
                font.pixelSize: theme.title
                font.family: theme.ui
                font.weight: Font.DemiBold
                anchors.horizontalCenter: parent.horizontalCenter
            }
            Text {
                width: parent.width
                opacity: sinProyecto._paso(2)
                transform: Translate { y: sinProyecto._baja(2) }
                text: "Elige una carpeta y Chimera lee el código, deduce qué "
                    + "hace cada archivo y dibuja cómo se conecta todo. No "
                    + "hace falta configurar nada."
                color: theme.ink_dim
                font.pixelSize: theme.medium
                font.family: theme.ui
                wrapMode: Text.WordWrap
                horizontalAlignment: Text.AlignHCenter
            }

            // El botón de verdad, no sólo el nombre citado en el párrafo.
            IconButton {
                anchors.horizontalCenter: parent.horizontalCenter
                iconName: "plus"
                text: "Añadir proyecto"
                accent: true
                opacity: sinProyecto._paso(3)
                transform: Translate { y: sinProyecto._baja(3) }
                enabled: !app.projects.busy
                onClicked: projectBar.openAddProjectDialog()
            }
        }
    }

    // ── seguir la selección ─────────────────────────────────────────────────
    Connections {
        target: app.graph
        function onSelectionChanged(path) {
            window.selected = path;
            if (!inspector.renaming) inspector.info = window.fichaDeLaSeleccion();
        }
        function onModeChanged() {
            if (!window.hovered && !inspector.renaming) inspector.info = window.fichaDeLaSeleccion();
        }
    }
    Connections {
        target: app.projects
        function onIndexed(name, summary) { window.flash(name + " indexado"); }
        function onSilentlyReindexed(name, summary) {
            // Si el cambio lo hizo uno mismo desde aquí, su aviso ya salió.
            if (Date.now() > window.cambioPropioHasta) window.flash("Cambios detectados — " + name + " reindexado");
        }
    }
}
