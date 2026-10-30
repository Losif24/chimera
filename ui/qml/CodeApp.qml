// CodeApp.qml — CODE como programa propio (ChimeraCode.exe).
//
// El editor de siempre, ahora como ventana raíz de su proceso. Lo que antes
// le pedía `Main.qml` directamente —abrir un archivo desde el grafo, volver
// al inicio— llega ahora por `ipc` desde ANÁLISIS o el launcher.
import QtQuick
import QtQuick.Window
import "components"

CodeEditor {
    id: codeEditor

    onReturnToLauncher: ipc.send("launcher", { cmd: "focus" })
    // Una de varias ventanas del mismo proceso (ver `AnfitrionCode`).
    onClosed: ipc.cerrada()

    Component.onCompleted: {
        var first = ipc.initialMessage;
        // Preparada de antemano y oculta: espera a `activar`, con el último proyecto ya
        // montado (ver `AnfitrionCode.preparar`): árbol y pestañas salen en el primer fotograma.
        if (first && first.cmd === "reserva") {
            if (app.projects.current) codeEditor.prepararReserva();
            else { codeEditor.cargarMenus(); codeEditor.precompilarLuego(); }
            return;
        }
        codeEditor.activar(first);
    }

    // Proyecto, árbol y pestañas de la última sesión ANTES de enseñar la ventana: sale con el
    // archivo que se dejó abierto, nunca con «… está abierta» mientras llegan (el árbol es al
    // instante, ver `Bridge.projectFilesAlInstante`; cada pestaña lee su archivo al verse).
    function activar(m) {
        var actual = app.projects.current;
        var mismoProyecto = !m || !m.cmd || m.cmd === "focus"
                            || (m.cmd === "openProject" && m.name === actual)
                            || (m.cmd === "openFolder" && actual !== "" && codeEditor.proyectoDeRaiz(m.folder) === actual);
        if (!mismoProyecto) codeEditor.soltarReserva();
        if (m && m.cmd && m.cmd !== "focus") codeEditor.handleMessage(m);
        else codeEditor.openLastSession();
        // Las pestañas que tenía ese proyecto (un archivo suelto o una ventana nueva, ninguna).
        codeEditor.restaurarSesion();
        codeEditor._present();
        codeEditor.trasPrimerFotograma(function() {
            codeEditor.cargarMenus();
            codeEditor.precompilarLuego();
            ipc.announceReady();
            if (!ipc.isRunning("launcher")) updater.check(false);
        });
    }

    function handleMessage(m) {
        switch (m.cmd) {
        case "focus":
            codeEditor._present();
            if (m.aviso) codeEditor.flash(m.aviso);
            break;
        case "soloArchivo":
            // `ch-code archivo` o «Abrir con Chimera CODE» sobre un archivo:
            // una ventana sólo para él, sin carpeta ni árbol.
            codeEditor.standalone = true;
            codeEditor.standaloneRoot = "";
            codeEditor.sidebarOpen = false;
            codeEditor.openFile(m.path, m.line || 0);
            break;
        case "openFile":
            // Un archivo del grafo es relativo a SU proyecto: primero ése.
            if (m.project && (codeEditor.standalone || app.projects.current !== m.project)) {
                if (app.projects.current !== m.project && !app.projects.open(m.project)) {
                    codeEditor.flash("No se ha podido abrir «" + m.project + "»");
                    break;
                }
                codeEditor.standalone = false;
            }
            codeEditor.openFile(m.path, m.line || 0);
            break;
        case "newWindow":
            codeEditor.standalone = true;
            codeEditor.standaloneRoot = "";
            codeEditor._present();
            break;
        case "openFolder":
            codeEditor.openStandalone(m.folder);
            break;
        case "openProject":
            codeEditor.openProject(m.name);
            break;
        // Renombrados hechos en el launcher: las pestañas y el árbol siguen al archivo.
        case "rutaMovida":
            codeEditor.rutaMovida(m.de, m.a);
            break;
        case "proyectoMovido":
            codeEditor.proyectoMovido(m);
            break;
        // Añadido desde el launcher: sale ya en «Cambiar de proyecto».
        case "proyectoNuevo":
            app.projects.recargar();
            break;
        case "quit":
            codeEditor.close();
            break;
        }
    }

    Connections {
        target: ipc
        function onMessageReceived(message) { codeEditor.handleMessage(message); }
        function onActivarPedido(message) { codeEditor.activar(message); }
        function onSesionLibre(clave) { codeEditor.tomarSesion(clave); }
    }

    // Abierto sin launcher: avisar una vez de que hay versión nueva.
    property bool _updateNoticed: false
    Connections {
        target: updater
        function onChanged() {
            if (codeEditor._updateNoticed || updater.state !== "available") return;
            codeEditor._updateNoticed = true;
            codeEditor.flash("Chimera " + updater.latestVersion + " disponible — actualiza desde el launcher");
        }
    }
}
