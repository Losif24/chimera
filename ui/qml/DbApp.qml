// DbApp.qml — Chimera DB, la ventana (ChimeraDB.exe, o «ch-db»).
//
// Barra de título propia como CODE (`VentanaSinMarco`), las bases abiertas en
// árbol a la izquierda (`DbNavegador`) y, en medio, pestañas: tablas
// (`DbPestanaTabla`: datos editables, estructura y perfil), consultas
// (`DbPestanaConsulta`: el editor SQL) y el estudio de una base (`DbSalud`,
// `DbDiagrama`). Sin pestañas, la bienvenida o la ficha de la base elegida.
//
// Llega abierta desde el launcher, `ch-db archivo.db`, «Abrir con Chimera DB» del
// Explorador o soltando el archivo encima; todo acaba en `abrir(ruta)`.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import "components"

VentanaSinMarco {
    id: dbApp

    width: 1280
    height: 800
    minimumWidth: 760
    minimumHeight: 460
    // Nace oculta: `_present()` la enseña maximizada, como CODE.
    visible: false
    color: theme.background
    title: dbApp.baseActual ? dbApp.baseActual.nombre + " — Chimera DB" : "Chimera DB"

    readonly property int _alturaBarra: 30

    //: Las bases abiertas en esta ventana: [{ruta, nombre, carpeta, motor, tamano, tamanoTexto}].
    property var bases: []
    property int actual: -1
    readonly property var baseActual: dbApp.actual >= 0 && dbApp.actual < dbApp.bases.length
                                      ? dbApp.bases[dbApp.actual] : null
    //: {ruta: esquema (ver `Esquema.a_dict`) o {error}}.
    property var esquemas: ({})
    //: Sube con cada esquema que llega (el editor completa con lo nuevo).
    property int revisionEsquema: 0
    //: [{ruta, nombre, detalle, motor, conexion, id, existe}], la más reciente primero (ver `db/recientes.py`).
    property var recientes: app.recientes()
    //: Las bases a las que ya se les hizo copia al guardar esta vez: no se vuelve a proponer.
    property var copiadas: ({})
    readonly property var colores: app.coloresSintaxis()

    //: Las conexiones guardadas a servidores (ver `db/conexiones.py`).
    property var conexiones: app.conexiones()
    function recargarConexiones() { dbApp.conexiones = app.conexiones(); }
    //: El servidor propio de Chimera (ver `ui/db_servidor.py`): sus bases salen en `conexiones` con `propio`.
    property var servidorEstado: servidor.estado()

    readonly property var _motores: ({ sqlite: "SQLite", postgres: "PostgreSQL", mysql: "MySQL" })
    function nombreMotor(motor) { return dbApp._motores[motor] || motor; }
    function _mismaRuta(a, b) { return a.toLowerCase() === b.toLowerCase(); }
    function _indiceDe(ruta) {
        for (var i = 0; i < dbApp.bases.length; i++) if (dbApp._mismaRuta(dbApp.bases[i].ruta, ruta)) return i;
        return -1;
    }
    //: Cómo se llama la base de esa ruta (el nombre de la conexión, para un servidor).
    function nombreDe(ruta) {
        var i = dbApp._indiceDe(ruta);
        return i >= 0 ? dbApp.bases[i].nombre : ruta.replace(/^.*[\\\/]/, "");
    }
    function tablaDe(ruta, nombre) {
        var e = dbApp.esquemas[ruta];
        if (!e || !e.tablas) return null;
        for (var i = 0; i < e.tablas.length; i++) if (e.tablas[i].nombre === nombre) return e.tablas[i];
        return null;
    }

    // ── abrir y cerrar bases ────────────────────────────────────────────────
    //: Abre (o enseña, si ya estaba) la base de `ruta`. Devuelve si se pudo.
    function abrir(ruta) {
        var info = app.abrirBase(ruta);
        dbApp.recientes = app.recientes();
        if (!info.ok) {
            dbApp.avisar(info.error);
            return false;
        }
        dbApp._ponerBase(info);
        return true;
    }

    //: Una de «recientes»: un archivo se abre; una conexión (guardada o del servidor de
    //: Chimera) se conecta.
    function abrirReciente(r) {
        if (r.conexion) dbApp.conectar(r.id, "");
        else dbApp.abrir(r.ruta);
    }
    function _textoReciente(r) {
        if (r.existe) return r.conexion ? (r.motorNombre ? r.motorNombre + " · " : "") + r.detalle : app.rutaNativa(r.detalle);
        return r.conexion ? "esa conexión ya no existe" : "ya no está en " + app.rutaNativa(r.detalle);
    }

    //: Una conexión guardada. Sin contraseña recordada, se pide; el esquema (o el
    //: error del servidor) llega después, sin esperar aquí. Con `escrita`, la contraseña
    //: va tal cual aunque esté vacía (un servidor local que no la pide).
    function conectar(id, clave, escrita) {
        var info = escrita ? app.conectarCon(id, clave || "") : app.conectar(id, clave || "");
        if (info.pideClave) { claveVentana.pedir(info.id, info.nombre, ""); return false; }
        if (!info.ok) { dbApp.avisar(info.error); return false; }
        dbApp._ponerBase(info);
        return true;
    }

    function _ponerBase(info) {
        var i = dbApp._indiceDe(info.ruta);
        var copia = dbApp.bases.slice();
        if (i >= 0) copia[i] = info;            // con el tamaño de ahora
        else copia.push(info);
        dbApp.bases = copia;
        dbApp.actual = i >= 0 ? i : copia.length - 1;
    }

    function editarConexion(id) {
        dbApp.recargarConexiones();         // «recordada» puede haber cambiado al conectar
        for (var i = 0; i < dbApp.conexiones.length; i++)
            if (dbApp.conexiones[i].id === id) { conexionVentana.editar(dbApp.conexiones[i]); return; }
    }
    function borrarConexion(id) {
        var perfil = dbApp.conexiones.filter(function(c) { return c.id === id; })[0];
        if (!perfil) return;
        confirmar.preguntar("Borrar «" + perfil.nombre + "»",
                            "Se olvida la conexión y su contraseña guardada.",
                            "La base del servidor no se toca.", "Borrar", "trash", function() {
            var indice = dbApp._indiceDe(perfil.ruta);
            if (indice >= 0) dbApp._cerrarYa(perfil.ruta);
            app.borrarConexion(id);
            dbApp.recargarConexiones();
        });
    }

    function cerrar(indice) {
        if (indice < 0 || indice >= dbApp.bases.length) return;
        var ruta = dbApp.bases[indice].ruta;
        var pendientes = dbApp._pendientesEn(ruta);
        if (dbApp._transaccionEn(ruta)) {
            confirmar.preguntar("Cerrar «" + dbApp.bases[indice].nombre + "»",
                                "Tiene una transacción abierta sin confirmar (COMMIT)."
                                + (pendientes > 0 ? " Y " + pendientes + (pendientes === 1 ? " cambio" : " cambios") + " sin guardar en sus tablas." : ""),
                                "Al cerrarla se deshace todo lo que no se confirmó.",
                                "Deshacer y cerrar", "close", function() { dbApp._cerrarYa(ruta); });
            return;
        }
        if (pendientes > 0) {
            confirmar.preguntar("Cerrar «" + dbApp.bases[indice].nombre + "»",
                                "Hay " + pendientes + (pendientes === 1 ? " cambio" : " cambios") + " sin guardar en sus tablas.",
                                "Si la cierras ahora se pierden: no se ha escrito nada en la base.",
                                "Cerrar sin guardar", "close", function() { dbApp._cerrarYa(ruta); });
            return;
        }
        dbApp._cerrarYa(ruta);
    }
    function _cerrarYa(ruta) {
        for (var p = pestanas.count - 1; p >= 0; p--)
            if (dbApp._mismaRuta(pestanas.get(p).ruta, ruta)) pestanas.remove(p);
        app.cerrarBase(ruta);
        var indice = dbApp._indiceDe(ruta);
        var copia = dbApp.bases.slice();
        copia.splice(indice, 1);
        var esquemas = Object.assign({}, dbApp.esquemas);
        delete esquemas[ruta];
        dbApp.esquemas = esquemas;
        dbApp.actual = dbApp.actual > indice ? dbApp.actual - 1 : Math.min(dbApp.actual, copia.length - 1);
        dbApp.bases = copia;
        dbApp.pestanaActual = Math.min(dbApp.pestanaActual, pestanas.count - 1);
    }

    Connections {
        target: app
        function onEsquemaListo(ruta, datos) {
            // Una conexión que acaba de abrir ya está en recientes (ver `DbBridge.recargarEsquema`).
            if (ruta.indexOf("://") >= 0) dbApp.recientes = app.recientes();
            var copia = Object.assign({}, dbApp.esquemas);
            copia[ruta] = datos;
            dbApp.esquemas = copia;
            dbApp.revisionEsquema++;
        }
        function onEsquemaFallo(ruta, error) {
            var copia = Object.assign({}, dbApp.esquemas);
            copia[ruta] = { error: error };
            dbApp.esquemas = copia;
        }
        function onAviso(texto) { dbApp.avisar(texto); }
        function onBaseCreada(info) {
            if (!info.ok) { dbApp.avisar(info.error); return; }
            dbApp.recientes = app.recientes();
            dbApp._ponerBase(info);
        }
        function onServidorApagado(ruta, id, datos) {
            // El MySQL de XAMPP apagado: se ofrece arrancarlo (sin abrir el panel de XAMPP).
            if (dbApp._indiceDe(ruta) >= 0) dbApp._cerrarYa(ruta);
            arrancarVentana.pedir(id, datos);
        }
        function onConexionFallida(ruta, mensaje) {
            var indice = dbApp._indiceDe(ruta);
            var base = indice >= 0 ? dbApp.bases[indice] : null;
            if (indice >= 0) dbApp._cerrarYa(ruta);
            // Contraseña mala: se vuelve a pedir, con lo que dijo el servidor.
            if (base && base.id && /password|contraseña|access denied|authentication/i.test(mensaje))
                claveVentana.pedir(base.id, base.nombre, mensaje);
            else
                dbApp.avisar("No se pudo conectar: " + mensaje);
        }
    }

    // ── pestañas ────────────────────────────────────────────────────────────
    //: `ListModel` y no un array: cerrar una pestaña no rehace las demás (ni pierde su texto).
    ListModel { id: pestanas }
    property int pestanaActual: -1
    property int _siguiente: 1
    property int _consultas: 0
    readonly property var pestanaVista: dbApp.pestanaActual >= 0 && dbApp.pestanaActual < pestanas.count
                                        ? pestanas.get(dbApp.pestanaActual) : null

    function _item(indice) {
        var cargador = contenido.itemAt(indice);
        return cargador ? cargador.item : null;
    }
    function itemVisto() { return dbApp._item(dbApp.pestanaActual); }

    function abrirTabla(ruta, nombre, vista) {
        for (var i = 0; i < pestanas.count; i++) {
            var p = pestanas.get(i);
            if (p.tipo === "tabla" && dbApp._mismaRuta(p.ruta, ruta) && p.tabla === nombre) {
                dbApp.pestanaActual = i;
                var item = dbApp._item(i);
                if (item && vista) item.vista = vista;
                return;
            }
        }
        pestanas.append({ uid: dbApp._siguiente++, tipo: "tabla", ruta: ruta, tabla: nombre, titulo: nombre,
                          texto: "", vistaInicial: vista || "datos", archivo: "" });
        dbApp.pestanaActual = pestanas.count - 1;
        dbApp.actual = dbApp._indiceDe(ruta);
    }
    function nuevaConsulta(ruta, texto) {
        ruta = ruta || (dbApp.baseActual ? dbApp.baseActual.ruta : "") || dbApp.abrirPizarra();
        if (!ruta) return;
        dbApp._consultas++;
        pestanas.append({ uid: dbApp._siguiente++, tipo: "consulta", ruta: ruta, tabla: "",
                          titulo: "Consulta " + dbApp._consultas, texto: texto || "", vistaInicial: "", archivo: "" });
        dbApp.pestanaActual = pestanas.count - 1;
        dbApp.actual = dbApp._indiceDe(ruta);
    }
    //: La pizarra: una SQLite propia de Chimera para crear tablas y probar sin crear
    //: antes ninguna base. Devuelve su ruta (vacía si no se pudo).
    function abrirPizarra() {
        var info = app.abrirPizarra();
        if (!info.ok) { dbApp.avisar(info.error); return ""; }
        dbApp._ponerBase(info);
        return info.ruta;
    }
    function consultaEnPizarra() { dbApp.nuevaConsulta(dbApp.abrirPizarra(), ""); }
    //: Pruebas en SQL que se ejecutan y se deshacen (ver `DbPruebas`). Una pestaña por base.
    function abrirPruebas(ruta) {
        ruta = ruta || (dbApp.baseActual ? dbApp.baseActual.ruta : "") || dbApp.abrirPizarra();
        if (!ruta) return;
        for (var i = 0; i < pestanas.count; i++) {
            var p = pestanas.get(i);
            if (p.tipo === "pruebas" && dbApp._mismaRuta(p.ruta, ruta)) { dbApp.pestanaActual = i; return; }
        }
        pestanas.append({ uid: dbApp._siguiente++, tipo: "pruebas", ruta: ruta, tabla: "",
                          titulo: "Pruebas · " + dbApp.nombreDe(ruta), texto: "", vistaInicial: "", archivo: "" });
        dbApp.pestanaActual = pestanas.count - 1;
        dbApp.actual = dbApp._indiceDe(ruta);
    }
    function esPizarra(ruta) { return !!ruta && app.esPizarra(ruta); }
    function vaciarPizarra(ruta) {
        confirmar.preguntar("Vaciar la pizarra", "Se borran todas sus tablas, vistas e índices.",
                            "No tiene vuelta atrás.", "Vaciar", "trash", function() { app.vaciarPizarra(ruta); });
    }
    function guardarPizarraComo(ruta) {
        guardarBaseDialogo.origen = ruta;
        guardarBaseDialogo.open();
    }

    //: Todas las tablas de una base de un vistazo (ver `DbPanorama`): una pestaña por base.
    function abrirPanorama(ruta) {
        ruta = ruta || (dbApp.baseActual ? dbApp.baseActual.ruta : "");
        if (!ruta) { dbApp.avisar("Abre antes una base de datos."); return; }
        for (var i = 0; i < pestanas.count; i++) {
            var p = pestanas.get(i);
            if (p.tipo === "panorama" && dbApp._mismaRuta(p.ruta, ruta)) { dbApp.pestanaActual = i; return; }
        }
        pestanas.append({ uid: dbApp._siguiente++, tipo: "panorama", ruta: ruta, tabla: "", titulo: dbApp.nombreDe(ruta),
                          texto: "", vistaInicial: "", archivo: "" });
        dbApp.pestanaActual = pestanas.count - 1;
        dbApp.actual = dbApp._indiceDe(ruta);
    }
    //: El panel del servidor de Chimera: una pestaña por ventana. Devuelve su contenido.
    function abrirServidor() {
        for (var i = 0; i < pestanas.count; i++)
            if (pestanas.get(i).tipo === "servidor") { dbApp.pestanaActual = i; return dbApp._item(i); }
        pestanas.append({ uid: dbApp._siguiente++, tipo: "servidor", ruta: "", tabla: "", titulo: "Servidor de Chimera",
                          texto: "", vistaInicial: "", archivo: "" });
        dbApp.pestanaActual = pestanas.count - 1;
        return dbApp._item(dbApp.pestanaActual);
    }
    //: Una base de XAMPP (su MySQL apagado) con el servidor de Chimera: si ya hay copia se abre;
    //: si no, se importa (tras instalar el servidor, si hace falta) y se abre.
    function abrirConChimera(d) {
        if (d.copia) { dbApp.conectar(servidor.idDe(d.copia), ""); return; }
        var panel = dbApp.abrirServidor();
        if (panel) panel.importarYAbrir(d.origen, d.base);
    }
    //: Antes de reemplazar o borrar una base del servidor: lo que tenga abierto se cierra.
    function soltarBase(id) {
        for (var i = dbApp.bases.length - 1; i >= 0; i--)
            if (dbApp.bases[i].id === id) dbApp._cerrarYa(dbApp.bases[i].ruta);
    }
    //: «MySQL · localhost:3306/examenes», o la carpeta de un archivo SQLite.
    function detalleDe(ruta) {
        var i = dbApp._indiceDe(ruta);
        if (i < 0) return "";
        var b = dbApp.bases[i];
        return b.servidor ? (b.motorNombre || dbApp.nombreMotor(b.motor)) + " · " + b.tamanoTexto + "/" + (b.base || "")
                          : "SQLite · " + app.rutaNativa(b.carpeta);
    }
    //: Dónde se usa una tabla en el código (ver `DbUsos`): una pestaña por tabla.
    function abrirUsos(ruta, tabla) {
        for (var i = 0; i < pestanas.count; i++) {
            var p = pestanas.get(i);
            if (p.tipo === "usos" && dbApp._mismaRuta(p.ruta, ruta) && p.tabla === tabla) { dbApp.pestanaActual = i; return; }
        }
        pestanas.append({ uid: dbApp._siguiente++, tipo: "usos", ruta: ruta, tabla: tabla, titulo: tabla + " · código",
                          texto: "", vistaInicial: "", archivo: "" });
        dbApp.pestanaActual = pestanas.count - 1;
        dbApp.actual = dbApp._indiceDe(ruta);
    }
    //: «salud» o «diagrama» de una base: una pestaña de cada por base (si ya está, se enseña).
    //: «admin»: copias, bitácora, usuarios, monitor y comparar de esa base.
    //: «er» y «relacional» son el diagrama en esa notación (y la pestaña que ya hubiera, cambia a ella).
    function abrirEstudio(ruta, que) {
        ruta = ruta || (dbApp.baseActual ? dbApp.baseActual.ruta : "");
        if (!ruta) { dbApp.avisar("Abre antes una base de datos."); return; }
        var notacion = que === "er" || que === "relacional" ? que : que === "diagrama" ? "tablas" : "";
        if (notacion) que = "diagrama";
        for (var i = 0; i < pestanas.count; i++) {
            var p = pestanas.get(i);
            if (p.tipo === que && dbApp._mismaRuta(p.ruta, ruta)) {
                dbApp.pestanaActual = i;
                var item = dbApp._item(i);
                if (item && notacion) item.notacion = notacion;
                return;
            }
        }
        pestanas.append({ uid: dbApp._siguiente++, tipo: que, ruta: ruta, tabla: "",
                          titulo: que === "salud" ? "Salud" : que === "admin" ? "Administrar" : "Diagrama", texto: "", vistaInicial: notacion, archivo: "" });
        dbApp.pestanaActual = pestanas.count - 1;
        dbApp.actual = dbApp._indiceDe(ruta);
    }
    function cerrarPestana(indice) {
        if (indice < 0 || indice >= pestanas.count) return;
        var item = dbApp._item(indice);
        if (item && item.transaccionAbierta) {
            // La transacción es de la base, no de la pestaña: cerrar la pestaña la dejaría
            // abierta (con sus bloqueos) sin un sitio desde el que confirmarla.
            confirmar.preguntar("Cerrar «" + pestanas.get(indice).titulo + "»",
                                "Tiene una transacción abierta sin confirmar (COMMIT).",
                                "Si la cierras se deshace lo que no se confirmó. Para guardarlo, cancela y pulsa COMMIT.",
                                "Deshacer y cerrar", "close", function() {
                                    item.ejecutarTexto("ROLLBACK");
                                    dbApp._quitarPestana(indice);
                                });
            return;
        }
        if (item && item.pendientes > 0) {
            confirmar.preguntar("Cerrar «" + pestanas.get(indice).titulo + "»",
                                item.pendientes + (item.pendientes === 1 ? " cambio sin guardar." : " cambios sin guardar."),
                                "Si la cierras ahora se pierden: no se ha escrito nada en la base.",
                                "Cerrar sin guardar", "close", function() { dbApp._quitarPestana(indice); });
            return;
        }
        dbApp._quitarPestana(indice);
    }
    function _quitarPestana(indice) {
        pestanas.remove(indice);
        if (dbApp.pestanaActual >= pestanas.count || dbApp.pestanaActual > indice) dbApp.pestanaActual--;
        dbApp.pestanaActual = Math.min(Math.max(dbApp.pestanaActual, pestanas.count ? 0 : -1), pestanas.count - 1);
    }
    //: ¿Alguna consulta de esa base (o de cualquiera, con "") dejó una transacción abierta?
    function _transaccionEn(ruta) {
        for (var i = 0; i < pestanas.count; i++) {
            var item = dbApp._item(i);
            if (item && item.transaccionAbierta && (!ruta || dbApp._mismaRuta(pestanas.get(i).ruta, ruta))) return true;
        }
        return false;
    }
    function _pendientesEn(ruta) {
        var total = 0;
        for (var i = 0; i < pestanas.count; i++) {
            var item = dbApp._item(i);
            if (item && item.pendientes && (!ruta || dbApp._mismaRuta(pestanas.get(i).ruta, ruta))) total += item.pendientes;
        }
        return total;
    }

    // ── un .sql de CODE ─────────────────────────────────────────────────────
    //: Lo que llegó de CODE mientras se pedía la contraseña de su conexión: se ejecuta al conectar.
    property var _sqlPendiente: null
    //: {base: {tipo: sqlite, ruta} | {tipo: conexion, id}, archivo, texto, cursor, desde, hasta, modo}.
    //: Abre la base (o conecta) si hace falta y lo ejecuta en la pestaña de ese archivo.
    function ejecutarDesdeCode(m) {
        if (m.texto === undefined) {
            // El texto viene aparte (ver `db/destinos.py:guardar_texto`); leerlo lo borra.
            var texto = m.textoEn ? app.textoDeCode(m.textoEn) : null;
            if (texto === null || texto === undefined) { dbApp.avisar("No llegó el texto del archivo desde CODE."); return; }
            m = Object.assign({}, m, { texto: texto });
        }
        var base = m.base || {};
        var ruta = "";
        if (base.tipo === "sqlite") {
            if (!dbApp.abrir(base.ruta)) return;
            ruta = dbApp.baseActual.ruta;
        } else if (base.tipo === "conexion") {
            dbApp.recargarConexiones();
            var perfil = dbApp.conexiones.filter(function(c) { return c.id === base.id; })[0];
            if (!perfil) { dbApp.avisar("La conexión elegida en CODE ya no existe: elige otra allí."); return; }
            ruta = perfil.ruta;
            if (dbApp._indiceDe(ruta) < 0 && !dbApp.conectar(base.id, "")) {
                // Sin contraseña recordada: se pide, y al conectar se ejecuta.
                if (claveVentana.visible && claveVentana.conexion === base.id) dbApp._sqlPendiente = m;
                return;
            }
        } else {
            dbApp.avisar("CODE no dijo contra qué base ejecutarlo.");
            return;
        }
        // Una pestaña por archivo y base: volver a ejecutarlo la reutiliza (y su historial de resultados).
        var indice = -1;
        for (var i = 0; i < pestanas.count; i++) {
            var p = pestanas.get(i);
            if (p.tipo === "consulta" && p.archivo && dbApp._mismaRuta(p.archivo, m.archivo)
                && dbApp._mismaRuta(p.ruta, ruta)) { indice = i; break; }
        }
        if (indice < 0) {
            pestanas.append({ uid: dbApp._siguiente++, tipo: "consulta", ruta: ruta, tabla: "",
                              titulo: (m.archivo || "consulta.sql").replace(/^.*[\\\/]/, ""), texto: m.texto || "",
                              vistaInicial: "", archivo: m.archivo || "" });
            indice = pestanas.count - 1;
        }
        dbApp.pestanaActual = indice;
        dbApp.actual = dbApp._indiceDe(ruta);
        var item = dbApp._item(indice);
        if (item) item.ejecutarDesdeCode(m);
    }

    // ── el árbol y el tamaño ────────────────────────────────────────────────
    //: El árbol se puede ocultar (Ctrl+B); en una ventana estrecha se oculta solo hasta que se pida.
    property bool arbolPedido: true
    property bool _arbolForzado: false
    readonly property bool arbolVisible: dbApp.arbolPedido && (dbApp.width >= 820 || dbApp._arbolForzado)
    readonly property int anchoArbol: Math.round(Math.max(190, Math.min(300, dbApp.width * 0.2)))
    function alternarArbol() {
        if (dbApp.arbolVisible) {
            dbApp.arbolPedido = false;
            dbApp._arbolForzado = false;
        } else {
            dbApp.arbolPedido = true;
            dbApp._arbolForzado = dbApp.width < 820;
        }
    }
    Shortcut { sequence: "Ctrl+B"; onActivated: dbApp.alternarArbol() }

    //: «compacta» o «comoda» (ver `ui/db_bridge.py:DENSIDADES`): cambia en vivo.
    property string densidad: app.densidad()
    //: El tamaño de toda la interfaz (ver `ui/db_bridge.py:ESCALAS`): Qt lo aplica al abrir la ventana.
    property string escalaGuardada: app.escalaGuardada()
    readonly property string escalaActual: app.escalaActual()
    function cambiarEscala(valor) {
        app.setEscala(valor);
        dbApp.escalaGuardada = valor;
        if (valor === dbApp.escalaActual) return;
        if (dbApp._pendientesEn("") > 0) {
            dbApp.avisar("El tamaño nuevo se aplica al volver a abrir Chimera DB (hay cambios sin guardar).");
            return;
        }
        confirmar.preguntar("Tamaño de la interfaz: " + Math.round(parseFloat(valor) * 100) + " %",
                            "Se aplica al volver a abrir Chimera DB.",
                            "Se reabre ahora con las mismas bases abiertas.", "Reabrir ahora", "refresh",
                            function() {
                                app.reabrir(dbApp.bases.map(function(b) { return { ruta: b.ruta, id: b.id || "", servidor: !!b.servidor }; }));
                                dbApp.close();
                            });
    }

    // ── la ventana ──────────────────────────────────────────────────────────
    function _present() {
        if (!dbApp.visible) {
            dbApp._maximize();
            dbApp.show();
        } else if (dbApp.visibility === Window.Minimized) {
            dbApp.showNormal();
        }
        // Sin pantalla (pruebas, capturas) Qt no sabe traer al frente y lo avisa.
        if (Qt.platform.pluginName !== "offscreen") dbApp.raise();
        dbApp.requestActivate();
    }

    // El texto se queda al desvanecerse: vaciarlo encogía el recuadro mientras se iba.
    property string _aviso: ""
    property bool _avisoVisible: false
    function avisar(texto) {
        dbApp._aviso = texto;
        dbApp._avisoVisible = true;
        avisoTimer.restart();
    }
    Timer { id: avisoTimer; interval: 3600; onTriggered: dbApp._avisoVisible = false }

    // Lo que llega de las otras apps (ver `ui/ipc.py`).
    function handleMessage(m) {
        switch (m.cmd) {
        case "focus":
            dbApp._present();
            if (m.aviso) dbApp.avisar(m.aviso);
            break;
        case "abrirBase":
            dbApp.abrir(m.path);
            dbApp._present();
            break;
        case "conectar":
            // `ch-db "Nombre de la conexión"` (ver `cli/commands.py:encargo_para`).
            dbApp._present();
            dbApp.conectar(m.id, "");
            break;
        case "ejecutarSql":
            // Un .sql abierto en CODE, contra la base que se eligió allí (ver `ui/sql_en_db.py`).
            dbApp._present();
            dbApp.ejecutarDesdeCode(m);
            break;
        case "reabrir":
            // Tras cambiar el tamaño: las mismas bases que había abiertas.
            dbApp._present();
            (m.bases || []).forEach(function(b) {
                if (b.servidor) dbApp.conectar(b.id, "");
                else dbApp.abrir(b.ruta);
            });
            break;
        case "quit":
            dbApp.close();
            break;
        }
    }

    Connections {
        target: ipc
        function onMessageReceived(message) { dbApp.handleMessage(message); }
    }

    Connections {
        target: servidor
        function onEstadoCambio(e) { dbApp.servidorEstado = e; }
        // Sus bases cambian (instalar, importar, crear, borrar): el árbol las enseña al momento.
        function onTerminado(que, r) { if (r.ok) dbApp.recargarConexiones(); }
    }

    Component.onCompleted: {
        var primero = ipc.initialMessage;
        if (primero && primero.cmd) dbApp.handleMessage(primero);
        // De reserva se queda oculta: la enseña su primer encargo.
        if (!ipc.enReserva) dbApp._present();
        ipc.announceReady();
    }

    // Con cambios sin guardar en alguna tabla, se pregunta antes de salir.
    property bool _salirSinGuardar: false
    onClosing: function(cierre) {
        var tarea = servidor.ocupado();
        if ((tarea === "importar" || tarea === "instalar") && !dbApp._salirSinGuardar) {
            cierre.accepted = false;
            confirmar.preguntar("Salir de Chimera DB",
                                tarea === "importar" ? "Hay una importación en marcha." : "Se está instalando el servidor.",
                                "Si sales ahora se cancela y no queda nada a medias.", "Cancelar y salir", "close",
                                function() { dbApp._salirSinGuardar = true; dbApp.close(); });
            return;
        }
        if (dbApp._transaccionEn("") && !dbApp._salirSinGuardar) {
            cierre.accepted = false;
            confirmar.preguntar("Salir de Chimera DB",
                                "Hay una transacción abierta sin confirmar (COMMIT).",
                                "Si sales ahora se deshace todo lo que no se confirmó.",
                                "Deshacer y salir", "close", function() { dbApp._salirSinGuardar = true; dbApp.close(); });
            return;
        }
        var pendientes = dbApp._pendientesEn("");
        if (pendientes > 0 && !dbApp._salirSinGuardar) {
            cierre.accepted = false;
            confirmar.preguntar("Salir de Chimera DB",
                                "Hay " + pendientes + (pendientes === 1 ? " cambio" : " cambios") + " sin guardar.",
                                "Si sales ahora se pierden: no se ha escrito nada en la base.",
                                "Salir sin guardar", "close", function() { dbApp._salirSinGuardar = true; dbApp.close(); });
            return;
        }
        Qt.quit();
    }

    //: Entrada de los menús; `hint` es el atajo que se escribe a la derecha (ver `ThemedMenu`).
    component AccionMenu: Action {
        property string hint: ""
    }

    FileDialog {
        id: abrirDialogo
        title: "Abrir base de datos"
        nameFilters: ["Bases de datos (" + app.extensiones().join(" ") + ")", "Todos los archivos (*)"]
        onAccepted: dbApp.abrir(app.localPath(selectedFile.toString()))
    }

    // Una base SQLite nueva, vacía, donde se diga.
    FileDialog {
        id: nuevaBaseDialogo
        title: "Nueva base SQLite"
        fileMode: FileDialog.SaveFile
        defaultSuffix: "db"
        nameFilters: ["SQLite (*.db *.sqlite *.sqlite3)", "Todos los archivos (*)"]
        onAccepted: {
            var info = app.crearBase(selectedFile.toString());
            if (!info.ok) { dbApp.avisar(info.error); return; }
            dbApp.recientes = app.recientes();
            dbApp._ponerBase(info);
            dbApp.nuevaConsulta(info.ruta, "");
        }
    }
    // La pizarra (u otra base) copiada a un archivo propio; al acabar se abre la copia.
    FileDialog {
        id: guardarBaseDialogo
        property string origen: ""
        title: "Guardar la pizarra como base propia"
        fileMode: FileDialog.SaveFile
        defaultSuffix: "db"
        nameFilters: ["SQLite (*.db *.sqlite *.sqlite3)", "Todos los archivos (*)"]
        onAccepted: app.guardarComo(guardarBaseDialogo.origen, selectedFile.toString())
    }

    ConfirmarPopup { id: confirmar }

    DbConexionVentana {
        id: conexionVentana
        onGuardada: function(perfil, clave) {
            var nueva = dbApp.conexiones.filter(function(c) { return c.id === perfil.id; }).length === 0;
            dbApp.recargarConexiones();
            if (nueva) dbApp.conectar(perfil.id, clave);
            else if (dbApp._indiceDe(perfil.ruta) >= 0) dbApp.avisar("Los cambios valen al volver a conectar.");
        }
    }

    // La contraseña de una conexión que no la tiene recordada (o que el servidor rechazó).
    Ventanita {
        id: claveVentana
        property string conexion: ""
        property string nombre: ""
        property string motivo: ""
        title: "Contraseña de «" + claveVentana.nombre + "»"
        width: 440
        function pedir(id, nombre, motivo) {
            claveVentana.conexion = id;
            claveVentana.nombre = nombre;
            claveVentana.motivo = motivo;
            claveCampo.text = "";
            claveVentana.open();
            claveCampo.forceActiveFocus();
        }
        //: Vacía también vale: hay servidores (un MySQL local) sin contraseña.
        function aceptar() {
            if (claveRecordar.checked) app.recordarClave(claveVentana.conexion, claveCampo.text);
            claveVentana.close();
            var pendiente = dbApp._sqlPendiente;
            dbApp._sqlPendiente = null;
            if (dbApp.conectar(claveVentana.conexion, claveCampo.text, true) && pendiente
                && pendiente.base.id === claveVentana.conexion)
                dbApp.ejecutarDesdeCode(pendiente);
        }
        Text {
            Layout.fillWidth: true
            visible: claveVentana.motivo !== ""
            text: claveVentana.motivo
            wrapMode: Text.WordWrap
            color: theme.ink
            font.pixelSize: theme.small
            font.family: theme.ui
            font.weight: Font.DemiBold
        }
        TextField {
            id: claveCampo
            Layout.fillWidth: true
            echoMode: TextInput.Password
            color: theme.ink
            placeholderText: "vacía si el servidor no pide contraseña"
            placeholderTextColor: theme.ink_faint
            font.family: theme.ui
            font.pixelSize: theme.body
            background: Rectangle {
                radius: theme.radius_small
                color: theme.background
                border.width: 1
                border.color: claveCampo.activeFocus ? theme.accent : theme.border_strong
            }
            onAccepted: claveVentana.aceptar()
        }
        Casilla {
            id: claveRecordar
            checked: true
            text: claveCampo.text !== "" ? "Recordarla en este equipo (Administrador de credenciales de Windows)"
                                         : "Recordar que no tiene contraseña (no se volverá a preguntar)"
        }
        botones: [
            Item { Layout.fillWidth: true },
            IconButton { text: "Cancelar"; onClicked: claveVentana.close() },
            IconButton {
                accent: true
                iconName: "database"
                text: claveCampo.text !== "" ? "Conectar" : "Conectar sin contraseña"
                onClicked: claveVentana.aceptar()
            }
        ]
    }

    // El MySQL de XAMPP de una conexión está apagado (ver `DbBridge._servidor_apagado`): su base se abre
    // con el servidor de Chimera, sin XAMPP; arrancar el de XAMPP queda como segunda opción.
    Ventanita {
        id: arrancarVentana
        property string conexion: ""
        property var datos: ({})
        title: arrancarVentana.datos.texto || "El servidor no está en marcha"
        width: 520
        function pedir(id, datos) {
            arrancarVentana.conexion = id;
            arrancarVentana.datos = datos;
            arrancarVentana.open();
        }
        function conChimera() {
            arrancarVentana.close();
            if (arrancarVentana.datos.base) dbApp.abrirConChimera(arrancarVentana.datos);
            else dbApp.abrirServidor();
        }
        function conXampp() {
            arrancarVentana.close();
            app.prepararArranque(arrancarVentana.conexion, false);
            dbApp.avisar("Arrancando el MySQL de XAMPP…");
            dbApp.conectar(arrancarVentana.conexion, "");
        }
        Text {
            Layout.fillWidth: true
            text: !arrancarVentana.datos.base
                  ? "Sus datos están en " + app.rutaNativa(arrancarVentana.datos.datos || "") + ". La conexión no dice qué base "
                    + "abrir: elige cuáles traer desde el panel del servidor de Chimera."
                  : arrancarVentana.datos.copia
                  ? "«" + arrancarVentana.datos.copia + "» ya está en el servidor de Chimera"
                    + (arrancarVentana.datos.importada ? " (importada el " + arrancarVentana.datos.importada.replace("T", " ").slice(0, 16) + ")" : "")
                    + ": se abre esa copia, sin XAMPP. Para traerla de nuevo, «Importar de XAMPP» en el panel del servidor."
                  : "Chimera puede abrir «" + arrancarVentana.datos.base + "» con su propio servidor, sin XAMPP: lee sus archivos "
                    + "(en " + app.rutaNativa(arrancarVentana.datos.datos || "") + "), copia la base al servidor de Chimera y la abre allí. "
                    + "XAMPP no se toca."
                    + (arrancarVentana.datos.chimeraCreado ? "" : " Antes hay que instalar el servidor de Chimera (una descarga, una sola vez).")
            wrapMode: Text.WordWrap
            color: theme.ink_dim
            font.pixelSize: theme.small
            font.family: theme.ui
        }
        botones: [
            IconButton { text: "Arrancar el de XAMPP"; onClicked: arrancarVentana.conXampp() },
            Item { Layout.fillWidth: true },
            IconButton { text: "Cancelar"; onClicked: arrancarVentana.close() },
            IconButton {
                accent: true
                iconName: "database"
                text: arrancarVentana.datos.base ? "Abrir con Chimera" : "Ir al servidor"
                onClicked: arrancarVentana.conChimera()
            }
        ]
    }

    Shortcut { sequence: "Ctrl+O"; onActivated: abrirDialogo.open() }
    Shortcut { sequence: "Ctrl+T"; onActivated: dbApp.nuevaConsulta("", "") }
    Shortcut {
        sequence: "Ctrl+W"
        onActivated: pestanas.count > 0 ? dbApp.cerrarPestana(dbApp.pestanaActual) : dbApp.cerrar(dbApp.actual)
    }
    Shortcut { sequence: "Ctrl+Tab"; enabled: pestanas.count > 1; onActivated: dbApp.pestanaActual = (dbApp.pestanaActual + 1) % pestanas.count }
    Shortcut { sequence: "Ctrl+Shift+Tab"; enabled: pestanas.count > 1; onActivated: dbApp.pestanaActual = (dbApp.pestanaActual - 1 + pestanas.count) % pestanas.count }

    // Soltar un archivo encima lo abre.
    DropArea {
        anchors.fill: parent
        keys: ["text/uri-list"]
        onDropped: function(drop) {
            for (var i = 0; i < drop.urls.length; i++) dbApp.abrir(app.localPath(drop.urls[i].toString()));
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // ── la barra de título ──────────────────────────────────────────────
        Rectangle {
            id: barra
            Layout.fillWidth: true
            Layout.preferredHeight: dbApp._alturaBarra
            color: theme.background

            AsaVentana { ventana: dbApp }

            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }

            Row {
                id: barraIzquierda
                anchors.left: parent.left
                anchors.leftMargin: 10
                anchors.verticalCenter: parent.verticalCenter
                spacing: 6

                Image {
                    source: appIcons.db
                    width: 16
                    height: 16
                    sourceSize.width: 16 * Screen.devicePixelRatio
                    sourceSize.height: 16 * Screen.devicePixelRatio
                    anchors.verticalCenter: parent.verticalCenter
                    smooth: true
                    mipmap: true
                }

                IconButton {
                    anchors.verticalCenter: parent.verticalCenter
                    quiet: true
                    iconName: "panel-left"
                    iconSize: 13
                    active: dbApp.arbolVisible
                    tip: "Árbol de bases  (Ctrl+B)"
                    onClicked: dbApp.alternarArbol()
                }

                BarraMenus {
                    anchors.verticalCenter: parent.verticalCenter

                    ThemedMenu {
                        title: "Archivo"
                        menuWidth: 300
                        itemHeight: 26
                        checkColumn: true

                        AccionMenu { text: "Abrir base de datos…"; hint: "Ctrl+O"; onTriggered: abrirDialogo.open() }
                        AccionMenu { text: "Nueva base SQLite…"; onTriggered: nuevaBaseDialogo.open() }
                        AccionMenu { text: "Pizarra (sin crear base)"; onTriggered: dbApp.consultaEnPizarra() }
                        ThemedMenu {
                            title: "Abrir reciente"
                            menuWidth: 420
                            itemHeight: 26
                            checkColumn: true
                            onAboutToShow: dbApp.recientes = app.recientes()

                            ThemedMenuItem {
                                text: "No hay nada reciente"
                                enabled: false
                                visible: dbApp.recientes.length === 0
                                height: visible ? implicitHeight : 0
                            }
                            Repeater {
                                model: dbApp.recientes
                                delegate: ThemedMenuItem {
                                    required property var modelData
                                    text: modelData.nombre + "   " + dbApp._textoReciente(modelData)
                                    enabled: modelData.existe
                                    onTriggered: dbApp.abrirReciente(modelData)
                                }
                            }
                        }
                        AccionMenu {
                            text: "Nueva consulta"
                            hint: "Ctrl+T"
                            onTriggered: dbApp.nuevaConsulta("", "")
                        }
                        AccionMenu {
                            text: "Guardar la pizarra como base…"
                            enabled: !!dbApp.baseActual && dbApp.esPizarra(dbApp.baseActual.ruta)
                            onTriggered: dbApp.guardarPizarraComo(dbApp.baseActual.ruta)
                        }
                        AccionMenu {
                            text: "Vaciar la pizarra…"
                            enabled: !!dbApp.baseActual && dbApp.esPizarra(dbApp.baseActual.ruta)
                            onTriggered: dbApp.vaciarPizarra(dbApp.baseActual.ruta)
                        }
                        MenuLine {}
                        AccionMenu {
                            text: "Cerrar la pestaña"
                            hint: "Ctrl+W"
                            enabled: pestanas.count > 0
                            onTriggered: dbApp.cerrarPestana(dbApp.pestanaActual)
                        }
                        AccionMenu {
                            text: "Cerrar la base"
                            enabled: dbApp.actual >= 0
                            onTriggered: dbApp.cerrar(dbApp.actual)
                        }
                        MenuLine {}
                        AccionMenu { text: "Salir"; onTriggered: dbApp.close() }
                    }
                    ThemedMenu {
                        id: consultaMenu
                        title: "Consulta"
                        menuWidth: 320
                        itemHeight: 26
                        checkColumn: true
                        readonly property var editor: dbApp.pestanaVista && dbApp.pestanaVista.tipo === "consulta" ? dbApp.itemVisto() : null

                        AccionMenu {
                            text: "Ejecutar la sentencia del cursor"
                            hint: "Ctrl+Intro"
                            enabled: !!consultaMenu.editor
                            onTriggered: dbApp.itemVisto().ejecutarActual()
                        }
                        AccionMenu {
                            text: "Ejecutar todo"
                            hint: "Ctrl+Mayús+Intro"
                            enabled: !!consultaMenu.editor
                            onTriggered: dbApp.itemVisto().ejecutarTodo()
                        }
                        AccionMenu {
                            text: "Cancelar"
                            hint: "Esc"
                            enabled: !!consultaMenu.editor && consultaMenu.editor.ejecutando
                            onTriggered: dbApp.itemVisto().cancelar()
                        }
                        MenuLine {}
                        AccionMenu {
                            text: "Plan de la sentencia"
                            hint: "Ctrl+Mayús+E"
                            enabled: !!consultaMenu.editor
                            onTriggered: dbApp.itemVisto().verPlan(true)
                        }
                        AccionMenu {
                            text: "Formatear"
                            hint: "Ctrl+Mayús+F"
                            enabled: !!consultaMenu.editor
                            onTriggered: dbApp.itemVisto().formatear()
                        }
                        AccionMenu {
                            text: "Ensayo (deshacer al final)"
                            checkable: true
                            checked: !!consultaMenu.editor && consultaMenu.editor.ensayo
                            enabled: !!consultaMenu.editor
                            onTriggered: dbApp.itemVisto().ensayo = !dbApp.itemVisto().ensayo
                        }
                        AccionMenu {
                            text: "Seguir tras un error"
                            checkable: true
                            checked: !!consultaMenu.editor && consultaMenu.editor.seguir
                            enabled: !!consultaMenu.editor
                            onTriggered: dbApp.itemVisto().seguir = !dbApp.itemVisto().seguir
                        }
                        MenuLine {}
                        AccionMenu {
                            text: "Nueva consulta"
                            hint: "Ctrl+T"
                            onTriggered: dbApp.nuevaConsulta("", "")
                        }
                        AccionMenu {
                            text: "Pruebas"
                            onTriggered: dbApp.abrirPruebas("")
                        }
                    }
                    ThemedMenu {
                        title: "Base"
                        menuWidth: 300
                        itemHeight: 26
                        checkColumn: true
                        AccionMenu {
                            text: "Recargar el esquema"
                            enabled: !!dbApp.baseActual
                            onTriggered: app.recargarEsquema(dbApp.baseActual.ruta)
                        }
                        MenuLine {}
                        AccionMenu {
                            text: "Panorama: todas las tablas"
                            enabled: !!dbApp.baseActual
                            onTriggered: dbApp.abrirPanorama("")
                        }
                        AccionMenu {
                            text: "Revisar la salud de la base"
                            enabled: !!dbApp.baseActual
                            onTriggered: dbApp.abrirEstudio("", "salud")
                        }
                        AccionMenu {
                            text: "Diagrama de tablas"
                            enabled: !!dbApp.baseActual
                            onTriggered: dbApp.abrirEstudio("", "diagrama")
                        }
                        AccionMenu {
                            text: "Diagrama entidad-relación"
                            enabled: !!dbApp.baseActual
                            onTriggered: dbApp.abrirEstudio("", "er")
                        }
                        AccionMenu {
                            text: "Modelo relacional"
                            enabled: !!dbApp.baseActual
                            onTriggered: dbApp.abrirEstudio("", "relacional")
                        }
                        MenuLine {}
                        AccionMenu {
                            text: "Hacer una copia de seguridad"
                            enabled: !!dbApp.baseActual
                            onTriggered: app.copiaDeSeguridad(dbApp.baseActual.ruta)
                        }
                        AccionMenu {
                            text: "Administrar: copias, bitácora, usuarios…"
                            enabled: !!dbApp.baseActual
                            onTriggered: dbApp.abrirEstudio("", "admin")
                        }
                        AccionMenu {
                            text: "Abrir la carpeta de copias"
                            enabled: !!dbApp.baseActual
                            onTriggered: app.abrirCopias(dbApp.baseActual.ruta)
                        }
                        MenuLine {}
                        AccionMenu {
                            text: "Mostrar en la carpeta"
                            enabled: !!dbApp.baseActual
                            onTriggered: app.mostrarEnCarpeta(dbApp.baseActual.ruta)
                        }
                    }
                    ThemedMenu {
                        title: "Servidor"
                        menuWidth: 320
                        itemHeight: 26
                        checkColumn: true
                        AccionMenu { text: "Servidor de Chimera"; onTriggered: dbApp.abrirServidor() }
                        AccionMenu { text: "Importar de XAMPP…"; onTriggered: dbApp.abrirServidor() }
                        MenuLine {}
                        AccionMenu {
                            text: "Arrancarlo"
                            enabled: !!dbApp.servidorEstado.creado && !dbApp.servidorEstado.enMarcha && !dbApp.servidorEstado.ocupado
                            onTriggered: servidor.arrancar()
                        }
                        AccionMenu {
                            text: "Apagarlo"
                            enabled: !!dbApp.servidorEstado.enMarcha && !dbApp.servidorEstado.ocupado
                            onTriggered: servidor.apagar()
                        }
                    }
                    ThemedMenu {
                        title: "Ver"
                        menuWidth: 300
                        itemHeight: 26
                        checkColumn: true
                        AccionMenu {
                            text: "Árbol de bases"
                            hint: "Ctrl+B"
                            checkable: true
                            checked: dbApp.arbolVisible
                            onTriggered: dbApp.alternarArbol()
                        }
                        MenuLine {}
                        // En vivo: el alto de filas, barras y pestañas.
                        Repeater {
                            model: [{ v: "compacta", t: "Compacta: más filas a la vista" }, { v: "comoda", t: "Cómoda: más aire" }]
                            delegate: ThemedMenuItem {
                                required property var modelData
                                text: "Densidad " + modelData.t.charAt(0).toLowerCase() + modelData.t.slice(1)
                                checkable: true
                                checked: dbApp.densidad === modelData.v
                                onTriggered: { app.setDensidad(modelData.v); dbApp.densidad = modelData.v; }
                            }
                        }
                        MenuLine {}
                        // Qt sólo lo lee al abrir la ventana: se guarda y se ofrece reabrir.
                        Repeater {
                            model: app.escalas()
                            delegate: ThemedMenuItem {
                                required property string modelData
                                text: "Tamaño de la interfaz: " + Math.round(parseFloat(modelData) * 100) + " %"
                                      + (modelData === dbApp.escalaGuardada && modelData !== dbApp.escalaActual ? "  (al reabrir)" : "")
                                checkable: true
                                checked: modelData === dbApp.escalaGuardada
                                onTriggered: dbApp.cambiarEscala(modelData)
                            }
                        }
                    }
                }
            }

            Text {
                id: barraTitulo
                readonly property real _desde: barraIzquierda.x + barraIzquierda.width + 16
                readonly property real _hasta: barraDerecha.x - 16
                width: Math.max(0, Math.min(implicitWidth, _hasta - _desde))
                x: Math.max(_desde, Math.min((parent.width - width) / 2, _hasta - width))
                anchors.verticalCenter: parent.verticalCenter
                text: !dbApp.baseActual ? "Chimera DB"
                      : dbApp.baseActual.servidor
                        ? dbApp.baseActual.nombre + "  ·  " + dbApp.baseActual.tamanoTexto + "/" + (dbApp.baseActual.base || "")
                        : dbApp.baseActual.nombre + "  ·  " + app.rutaNativa(dbApp.baseActual.carpeta)
                elide: Text.ElideMiddle
                color: theme.ink_faint
                font.pixelSize: theme.small
                font.family: theme.ui
            }

            Row {
                id: barraDerecha
                anchors.right: parent.right
                anchors.top: parent.top
                spacing: 10
                // Una conexión de producción no se confunde con otra: bloque invertido, siempre a la vista.
                Rectangle {
                    visible: !!dbApp.baseActual && !!dbApp.baseActual.produccion
                    anchors.verticalCenter: parent.verticalCenter
                    width: produccionTexto.implicitWidth + 16
                    height: 20
                    radius: 3
                    color: theme.accent
                    Text {
                        id: produccionTexto
                        anchors.centerIn: parent
                        text: "PRODUCCIÓN · SÓLO LECTURA"
                        color: theme.ink_inverse
                        font.pixelSize: theme.tiny
                        font.family: theme.ui
                        font.weight: Font.Bold
                        font.letterSpacing: 1
                    }
                }
                BotonesVentana { ventana: dbApp; alto: dbApp._alturaBarra }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            DbNavegador {
                id: navegador
                visible: dbApp.arbolVisible
                Layout.preferredWidth: dbApp.arbolVisible ? dbApp.anchoArbol : 0
                Layout.fillHeight: true
                bases: dbApp.bases
                esquemas: dbApp.esquemas
                actual: dbApp.actual
                abierta: dbApp.pestanaVista && dbApp.pestanaVista.tipo === "tabla"
                         ? dbApp.pestanaVista.ruta + "|" + dbApp.pestanaVista.tabla : ""
                onElegir: function(indice) { dbApp.actual = indice; }
                onAbrirTabla: function(ruta, tabla, vista) { dbApp.abrirTabla(ruta, tabla, vista); }
                onNuevaConsulta: function(ruta, texto) { dbApp.nuevaConsulta(ruta, texto); }
                onCerrarBase: function(indice) { dbApp.cerrar(indice); }
                onAbrirBase: abrirDialogo.open()
                conexiones: dbApp.conexiones
                onNuevaConexion: function(motor) { conexionVentana.nueva(motor); }
                onConectarPerfil: function(id) { dbApp.conectar(id, ""); }
                onEditarConexion: function(id) { dbApp.editarConexion(id); }
                onBorrarConexion: function(id) { dbApp.borrarConexion(id); }
                onEstudiar: function(ruta, que) { dbApp.abrirEstudio(ruta, que); }
                onUsos: function(ruta, tabla) { dbApp.abrirUsos(ruta, tabla); }
                onPanorama: function(ruta) { dbApp.abrirPanorama(ruta); }
                servidorEstado: dbApp.servidorEstado
                onPanelServidor: dbApp.abrirServidor()
            }

            Rectangle { visible: dbApp.arbolVisible; Layout.preferredWidth: 1; Layout.fillHeight: true; color: theme.border }

            // ── en medio: las pestañas, o la bienvenida ─────────────────────
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: 0

                // La fila de pestañas.
                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: pestanas.count > 0 ? (theme.db_pestana || 34) : 0
                    visible: pestanas.count > 0
                    color: theme.surface
                    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.border }
                    ListView {
                        id: filaPestanas
                        anchors.fill: parent
                        orientation: ListView.Horizontal
                        clip: true
                        boundsBehavior: Flickable.StopAtBounds
                        model: pestanas
                        currentIndex: dbApp.pestanaActual
                        onCurrentIndexChanged: positionViewAtIndex(currentIndex, ListView.Contain)
                        delegate: Rectangle {
                            id: ficha
                            required property int index
                            required property string tipo
                            required property string titulo
                            required property string ruta
                            readonly property bool vista: ficha.index === dbApp.pestanaActual
                            readonly property var item: { pestanas.count; dbApp.pestanaActual; return dbApp._item(ficha.index); }
                            readonly property int pendientes: ficha.item && ficha.item.pendientes ? ficha.item.pendientes : 0
                            readonly property bool produccion: { dbApp.bases; var b = dbApp.bases[dbApp._indiceDe(ficha.ruta)]; return !!b && !!b.produccion; }
                            width: Math.min(240, fichaFila.implicitWidth + 20)
                            height: theme.db_pestana || 34
                            color: ficha.vista ? theme.background : fichaRaton.containsMouse ? theme.raised : "transparent"
                            Rectangle { visible: ficha.vista; width: parent.width; height: 2; color: theme.accent }
                            Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: theme.border }
                            MouseArea {
                                id: fichaRaton
                                anchors.fill: parent
                                hoverEnabled: true
                                acceptedButtons: Qt.LeftButton | Qt.MiddleButton
                                onClicked: function(evento) {
                                    if (evento.button === Qt.MiddleButton) dbApp.cerrarPestana(ficha.index);
                                    else dbApp.pestanaActual = ficha.index;
                                }
                            }
                            Row {
                                id: fichaFila
                                x: 10
                                anchors.verticalCenter: parent.verticalCenter
                                spacing: 7
                                Icon {
                                    anchors.verticalCenter: parent.verticalCenter
                                    name: ficha.tipo === "consulta" ? "code" : ficha.tipo === "salud" ? "check"
                                          : ficha.tipo === "diagrama" ? "quimera" : ficha.tipo === "usos" ? "search"
                                          : ficha.tipo === "panorama" ? "map" : ficha.tipo === "servidor" ? "database"
                                          : ficha.tipo === "pruebas" ? "bug" : ficha.tipo === "admin" ? "settings"
                                          : (dbApp.tablaDe(ficha.ruta, ficha.titulo) || {}).tipo === "vista" ? "eye" : "table"
                                    size: 12
                                    tint: ficha.vista ? theme.ink : theme.ink_faint
                                }
                                Text {
                                    anchors.verticalCenter: parent.verticalCenter
                                    width: Math.min(implicitWidth, 150)
                                    text: ficha.titulo
                                    elide: Text.ElideMiddle
                                    color: ficha.vista ? theme.ink : theme.ink_dim
                                    font.pixelSize: theme.small
                                    font.family: theme.ui
                                }
                                // Producción: un bloque invertido en la pestaña, se vea o no la cabecera.
                                Rectangle {
                                    visible: ficha.produccion
                                    anchors.verticalCenter: parent.verticalCenter
                                    width: prodFicha.implicitWidth + 8
                                    height: 14
                                    radius: 2
                                    color: theme.accent
                                    Text {
                                        id: prodFicha
                                        anchors.centerIn: parent
                                        text: "PROD"
                                        color: theme.ink_inverse
                                        font.pixelSize: theme.tiny - 1
                                        font.family: theme.ui
                                        font.weight: Font.Bold
                                        font.letterSpacing: 0.6
                                    }
                                }
                                Text {
                                    visible: dbApp.bases.length > 1
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: dbApp.nombreDe(ficha.ruta)
                                    color: theme.ink_faint
                                    font.pixelSize: theme.tiny
                                    font.family: theme.ui
                                }
                                // Con cambios sin guardar, un punto; si no, la × al pasar.
                                Rectangle {
                                    anchors.verticalCenter: parent.verticalCenter
                                    width: 16
                                    height: 16
                                    radius: theme.radius_small
                                    color: cerrarFicha.containsMouse ? theme.border_strong : "transparent"
                                    Rectangle {
                                        visible: ficha.pendientes > 0 && !cerrarFicha.containsMouse
                                        anchors.centerIn: parent
                                        width: 7; height: 7; radius: 3.5
                                        color: theme.accent
                                    }
                                    Icon {
                                        visible: ficha.pendientes === 0 || cerrarFicha.containsMouse
                                        opacity: ficha.vista || fichaRaton.containsMouse || cerrarFicha.containsMouse ? 1 : 0
                                        anchors.centerIn: parent
                                        name: "close"
                                        size: 9
                                        tint: theme.ink_dim
                                    }
                                    MouseArea {
                                        id: cerrarFicha
                                        anchors.fill: parent
                                        hoverEnabled: true
                                        onClicked: dbApp.cerrarPestana(ficha.index)
                                    }
                                }
                            }
                        }
                    }
                }

                Item {
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    Repeater {
                        id: contenido
                        model: pestanas
                        delegate: Loader {
                            required property int index
                            required property string tipo
                            required property string ruta
                            required property string tabla
                            required property string texto
                            required property string vistaInicial
                            //: El .sql de CODE de una consulta que llegó de allí (ver `ejecutarDesdeCode`).
                            required property string archivo
                            anchors.fill: parent
                            visible: index === dbApp.pestanaActual
                            sourceComponent: tipo === "consulta" ? consultaComponente : tipo === "salud" ? saludComponente
                                             : tipo === "admin" ? adminComponente
                                             : tipo === "pruebas" ? pruebasComponente
                                             : tipo === "diagrama" ? diagramaComponente
                                             : tipo === "usos" ? usosComponente
                                             : tipo === "panorama" ? panoramaComponente
                                             : tipo === "servidor" ? servidorComponente : tablaComponente
                            readonly property bool _activa: index === dbApp.pestanaActual
                            on_ActivaChanged: if (item) item.activa = _activa
                            onLoaded: item.activa = _activa
                        }
                    }

                    Component {
                        id: tablaComponente
                        DbPestanaTabla {
                            ruta: parent ? parent.ruta : ""
                            tabla: parent ? parent.tabla : ""
                            vista: parent ? parent.vistaInicial : "datos"
                            info: dbApp.tablaDe(ruta, tabla)
                            esquema: dbApp.esquemas[ruta] || null
                            colores: dbApp.colores
                            proponerCopia: !dbApp.copiadas[ruta]
                            onAviso: function(texto) { dbApp.avisar(texto); }
                            onAbrirTabla: function(nombre) { dbApp.abrirTabla(ruta, nombre, "datos"); }
                            onUsos: dbApp.abrirUsos(ruta, tabla)
                            onCopiaHecha: {
                                var copia = Object.assign({}, dbApp.copiadas);
                                copia[ruta] = true;
                                dbApp.copiadas = copia;
                            }
                        }
                    }
                    Component {
                        id: pruebasComponente
                        DbPruebas {
                            ruta: parent ? parent.ruta : ""
                            colores: dbApp.colores
                            onAviso: function(texto) { dbApp.avisar(texto); }
                        }
                    }
                    Component {
                        id: consultaComponente
                        DbPestanaConsulta {
                            ruta: parent ? parent.ruta : ""
                            textoInicial: parent ? parent.texto : ""
                            archivo: parent ? parent.archivo : ""
                            colores: dbApp.colores
                            revisionEsquema: dbApp.revisionEsquema
                            onAviso: function(texto) { dbApp.avisar(texto); }
                            onAbrirTabla: function(nombre, vista) { dbApp.abrirTabla(ruta, nombre, vista); }
                        }
                    }
                    Component {
                        id: panoramaComponente
                        DbPanorama {
                            ruta: parent ? parent.ruta : ""
                            nombreBase: dbApp.nombreDe(ruta)
                            detalleBase: dbApp.detalleDe(ruta)
                            onAbrirTabla: function(nombre, vista) { dbApp.abrirTabla(ruta, nombre, vista); }
                            onUsos: function(nombre) { dbApp.abrirUsos(ruta, nombre); }
                            onEstudiar: function(que) { dbApp.abrirEstudio(ruta, que); }
                            onAviso: function(texto) { dbApp.avisar(texto); }
                        }
                    }
                    Component {
                        id: servidorComponente
                        DbServidor {
                            onAbrirBase: function(id) { dbApp.conectar(id, ""); }
                            onAviso: function(texto) { dbApp.avisar(texto); }
                            onSoltarBase: function(id) { dbApp.soltarBase(id); }
                        }
                    }
                    Component {
                        id: usosComponente
                        DbUsos {
                            ruta: parent ? parent.ruta : ""
                            tabla: parent ? parent.tabla : ""
                            nombreBase: dbApp.nombreDe(ruta)
                            onAviso: function(texto) { dbApp.avisar(texto); }
                        }
                    }
                    Component {
                        id: saludComponente
                        DbSalud {
                            ruta: parent ? parent.ruta : ""
                            nombreBase: dbApp.nombreDe(ruta)
                            onAbrirTabla: function(nombre, vista) { dbApp.abrirTabla(ruta, nombre, vista); }
                        }
                    }
                    Component {
                        id: adminComponente
                        DbAdministrar {
                            ruta: parent ? parent.ruta : ""
                            vistaInicial: parent ? parent.vistaInicial : ""
                            nombreBase: dbApp.nombreDe(ruta)
                            base: dbApp.bases[dbApp._indiceDe(ruta)] || null
                            bases: dbApp.bases
                            onAviso: function(texto) { dbApp.avisar(texto); }
                            onAbrirGuion: function(r, texto) { dbApp.nuevaConsulta(r, texto); }
                        }
                    }
                    Component {
                        id: diagramaComponente
                        DbDiagrama {
                            ruta: parent ? parent.ruta : ""
                            notacion: parent && parent.vistaInicial ? parent.vistaInicial : "tablas"
                            nombreBase: dbApp.nombreDe(ruta)
                            onAbrirTabla: function(nombre, vista) { dbApp.abrirTabla(ruta, nombre, vista); }
                            onUsos: function(nombre) { dbApp.abrirUsos(ruta, nombre); }
                            onAviso: function(texto) { dbApp.avisar(texto); }
                        }
                    }

                    // Sin pestañas: la bienvenida (sin base) o la ficha de la base elegida.
                    ColumnLayout {
                        id: bienvenida
                        visible: pestanas.count === 0 && dbApp.baseActual === null
                        width: Math.min(parent.width - 56, 600)
                        x: Math.round((parent.width - width) / 2)
                        y: Math.max(28, Math.round((parent.height - implicitHeight) / 2) - 24)
                        spacing: 26

                        RowLayout {
                            spacing: 14
                            Image {
                                source: appIcons.db
                                Layout.preferredWidth: 40
                                Layout.preferredHeight: 40
                                sourceSize.width: 40 * Screen.devicePixelRatio
                                sourceSize.height: 40 * Screen.devicePixelRatio
                                smooth: true
                                mipmap: true
                            }
                            ColumnLayout {
                                spacing: 3
                                Layout.fillWidth: true
                                Text {
                                    text: "Chimera DB"
                                    color: theme.ink
                                    font.pixelSize: theme.title
                                    font.family: theme.ui
                                    font.weight: Font.DemiBold
                                }
                                Text {
                                    text: "Abre una base SQLite, conecta a PostgreSQL o MySQL, o trae las de XAMPP a su propio servidor: ver sus tablas, editar sus datos y consultarla."
                                    color: theme.ink_faint
                                    font.pixelSize: theme.body
                                    font.family: theme.ui
                                    wrapMode: Text.WordWrap
                                    Layout.fillWidth: true
                                }
                            }
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 2
                            RotuloSeccion { text: "EMPEZAR" }
                            AccionBienvenida {
                                Layout.fillWidth: true
                                iconName: "database"
                                texto: "Abrir un archivo SQLite…"
                                atajo: "Ctrl+O"
                                onClicked: abrirDialogo.open()
                            }
                            AccionBienvenida {
                                Layout.fillWidth: true
                                iconName: "edit"
                                texto: "Pizarra"
                                detalle: "crea tablas y prueba SQL sin crear antes una base"
                                onClicked: dbApp.consultaEnPizarra()
                            }
                            AccionBienvenida {
                                Layout.fillWidth: true
                                iconName: "plus"
                                texto: "Nueva base SQLite…"
                                detalle: "un archivo vacío, donde digas"
                                onClicked: nuevaBaseDialogo.open()
                            }
                            AccionBienvenida {
                                Layout.fillWidth: true
                                iconName: "link"
                                texto: "Conectar a PostgreSQL…"
                                onClicked: conexionVentana.nueva("postgres")
                            }
                            AccionBienvenida {
                                Layout.fillWidth: true
                                iconName: "link"
                                texto: "Conectar a MySQL…"
                                onClicked: conexionVentana.nueva("mysql")
                            }
                            AccionBienvenida {
                                Layout.fillWidth: true
                                iconName: "database"
                                texto: "Servidor de Chimera"
                                detalle: !dbApp.servidorEstado.creado ? "tus bases de XAMPP, sin XAMPP"
                                         : (dbApp.servidorEstado.enMarcha ? "en marcha" : "apagado") + " · "
                                           + (dbApp.servidorEstado.bases || []).length
                                           + ((dbApp.servidorEstado.bases || []).length === 1 ? " base" : " bases")
                                onClicked: dbApp.abrirServidor()
                            }
                        }

                        ColumnLayout {
                            readonly property var guardadas: dbApp.conexiones.filter(function(c) { return !c.propio; })
                            visible: guardadas.length > 0
                            Layout.fillWidth: true
                            spacing: 2
                            RotuloSeccion { text: "CONEXIONES GUARDADAS" }
                            Repeater {
                                model: parent.guardadas.slice(0, 6)
                                delegate: AccionBienvenida {
                                    required property var modelData
                                    Layout.fillWidth: true
                                    iconName: "database"
                                    texto: modelData.nombre
                                    detalle: dbApp.nombreMotor(modelData.motor) + " · " + modelData.host + ":" + modelData.puerto
                                             + (modelData.produccion ? " · PRODUCCIÓN" : "")
                                    onClicked: dbApp.conectar(modelData.id, "")
                                }
                            }
                        }

                        ColumnLayout {
                            visible: dbApp.recientes.length > 0
                            Layout.fillWidth: true
                            spacing: 2
                            RotuloSeccion { text: "RECIENTES" }
                            Repeater {
                                model: dbApp.recientes.slice(0, 6)
                                delegate: AccionBienvenida {
                                    required property var modelData
                                    Layout.fillWidth: true
                                    opacity: modelData.existe ? 1 : 0.5
                                    iconName: modelData.conexion ? "link" : "database"
                                    texto: modelData.nombre
                                    detalle: dbApp._textoReciente(modelData)
                                    onClicked: dbApp.abrirReciente(modelData)
                                }
                            }
                        }
                    }

                    ColumnLayout {
                        id: fichaBase
                        visible: pestanas.count === 0 && dbApp.baseActual !== null
                        readonly property var esquema: dbApp.baseActual ? dbApp.esquemas[dbApp.baseActual.ruta] : null
                        readonly property int nTablas: fichaBase.esquema && fichaBase.esquema.tablas
                                                       ? fichaBase.esquema.tablas.filter(function(t) { return t.tipo === "tabla"; }).length : 0
                        readonly property int nVistas: fichaBase.esquema && fichaBase.esquema.tablas
                                                       ? fichaBase.esquema.tablas.length - fichaBase.nTablas : 0
                        width: Math.min(parent.width - 56, 600)
                        x: Math.round((parent.width - width) / 2)
                        y: Math.max(28, Math.round((parent.height - implicitHeight) / 2) - 24)
                        spacing: 22

                        RowLayout {
                            spacing: 14
                            Rectangle {
                                Layout.preferredWidth: 40
                                Layout.preferredHeight: 40
                                radius: theme.radius
                                color: theme.surface
                                border.width: 1
                                border.color: theme.border_strong
                                Icon { anchors.centerIn: parent; name: "database"; size: 22; tint: theme.ink }
                            }
                            ColumnLayout {
                                spacing: 3
                                Layout.fillWidth: true
                                Text {
                                    Layout.fillWidth: true
                                    text: dbApp.baseActual ? dbApp.baseActual.nombre : ""
                                    elide: Text.ElideMiddle
                                    color: theme.ink
                                    font.pixelSize: theme.title
                                    font.family: theme.ui
                                    font.weight: Font.DemiBold
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: !dbApp.baseActual ? ""
                                          : dbApp.baseActual.servidor ? dbApp.baseActual.tamanoTexto + "/" + (dbApp.baseActual.base || "")
                                          : app.rutaNativa(dbApp.baseActual.carpeta)
                                    elide: Text.ElideMiddle
                                    color: theme.ink_faint
                                    font.pixelSize: theme.body
                                    font.family: theme.ui
                                }
                            }
                        }

                        // Motor, tamaño y lo que hay dentro: el motor en bloque invertido, el resto en contorno.
                        Row {
                            spacing: 8
                            Repeater {
                                model: dbApp.baseActual
                                       ? [{ t: dbApp.nombreMotor(dbApp.baseActual.motor).toUpperCase(), lleno: true },
                                          { t: dbApp.baseActual.tamanoTexto, lleno: false }]
                                         .concat(dbApp.baseActual.servidor
                                                 ? [{ t: (dbApp.baseActual.usuario || "") + " · " + (dbApp.baseActual.base || "—"), lleno: false }]
                                                 : [])
                                         .concat([
                                          { t: fichaBase.nTablas + (fichaBase.nTablas === 1 ? " tabla" : " tablas"), lleno: false },
                                          { t: fichaBase.nVistas + (fichaBase.nVistas === 1 ? " vista" : " vistas"), lleno: false }])
                                       : []
                                delegate: Rectangle {
                                    required property var modelData
                                    height: 22
                                    width: pastillaTexto.implicitWidth + 18
                                    radius: 11
                                    color: modelData.lleno ? theme.accent : "transparent"
                                    border.width: modelData.lleno ? 0 : 1
                                    border.color: theme.border_strong
                                    Text {
                                        id: pastillaTexto
                                        anchors.centerIn: parent
                                        text: modelData.t
                                        color: modelData.lleno ? theme.ink_inverse : theme.ink_dim
                                        font.pixelSize: theme.tiny
                                        font.family: theme.ui
                                        font.weight: Font.DemiBold
                                        font.letterSpacing: modelData.lleno ? 1 : 0
                                    }
                                }
                            }
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 2
                            RotuloSeccion { text: "EMPEZAR" }
                            AccionBienvenida {
                                Layout.fillWidth: true
                                iconName: "code"
                                texto: "Nueva consulta"
                                atajo: "Ctrl+T"
                                onClicked: dbApp.nuevaConsulta("", "")
                            }
                            AccionBienvenida {
                                Layout.fillWidth: true
                                iconName: "bug"
                                texto: "Pruebas"
                                detalle: "SQL que se comprueba y se deshace"
                                onClicked: dbApp.abrirPruebas("")
                            }
                            AccionBienvenida {
                                Layout.fillWidth: true
                                iconName: "table"
                                texto: "Abrir una tabla"
                                detalle: "en el árbol de la izquierda"
                                onClicked: navegador.forceActiveFocus()
                            }
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 2
                            RotuloSeccion { text: "ESTUDIAR" }
                            AccionBienvenida {
                                Layout.fillWidth: true
                                iconName: "check"
                                texto: "Salud de la base"
                                detalle: "qué conviene arreglar"
                                onClicked: dbApp.abrirEstudio("", "salud")
                            }
                            AccionBienvenida {
                                Layout.fillWidth: true
                                iconName: "quimera"
                                texto: "Diagrama de tablas"
                                detalle: "cómo se relacionan"
                                onClicked: dbApp.abrirEstudio("", "diagrama")
                            }
                            AccionBienvenida {
                                Layout.fillWidth: true
                                iconName: "share"
                                texto: "Diagrama entidad-relación"
                                detalle: "entidades, relaciones y cardinalidad"
                                onClicked: dbApp.abrirEstudio("", "er")
                            }
                            AccionBienvenida {
                                Layout.fillWidth: true
                                iconName: "book"
                                texto: "Modelo relacional"
                                detalle: "cada tabla con sus claves, listo para copiar"
                                onClicked: dbApp.abrirEstudio("", "relacional")
                            }
                            AccionBienvenida {
                                Layout.fillWidth: true
                                iconName: "settings"
                                texto: "Administrar"
                                detalle: dbApp.baseActual && dbApp.baseActual.servidor
                                         ? "copias, bitácora, usuarios, monitor y comparar"
                                         : "copias, bitácora y comparar"
                                onClicked: dbApp.abrirEstudio("", "admin")
                            }
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            visible: !!dbApp.baseActual && !!dbApp.baseActual.servidor
                            spacing: 2
                            RotuloSeccion { text: "ESTA CONEXIÓN" }
                            AccionBienvenida {
                                Layout.fillWidth: true
                                iconName: "edit"
                                texto: "Editar la conexión…"
                                onClicked: dbApp.editarConexion(dbApp.baseActual.id)
                            }
                            AccionBienvenida {
                                Layout.fillWidth: true
                                iconName: "refresh"
                                texto: "Recargar el esquema"
                                onClicked: app.recargarEsquema(dbApp.baseActual.ruta)
                            }
                            AccionBienvenida {
                                Layout.fillWidth: true
                                iconName: "close"
                                texto: "Cerrar la conexión"
                                atajo: "Ctrl+W"
                                onClicked: dbApp.cerrar(dbApp.actual)
                            }
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            visible: !!dbApp.baseActual && !dbApp.baseActual.servidor
                            spacing: 2
                            RotuloSeccion { text: "ESTE ARCHIVO" }
                            AccionBienvenida {
                                Layout.fillWidth: true
                                iconName: "save"
                                texto: "Hacer una copia de seguridad"
                                onClicked: app.copiaDeSeguridad(dbApp.baseActual.ruta)
                            }
                            AccionBienvenida {
                                Layout.fillWidth: true
                                iconName: "folder"
                                texto: "Mostrar en la carpeta"
                                onClicked: app.mostrarEnCarpeta(dbApp.baseActual.ruta)
                            }
                            AccionBienvenida {
                                Layout.fillWidth: true
                                iconName: "copy"
                                texto: "Copiar la ruta"
                                onClicked: {
                                    app.copyText(app.rutaNativa(dbApp.baseActual.ruta));
                                    dbApp.avisar("Ruta copiada");
                                }
                            }
                            AccionBienvenida {
                                Layout.fillWidth: true
                                iconName: "close"
                                texto: "Cerrar la base"
                                atajo: "Ctrl+W"
                                onClicked: dbApp.cerrar(dbApp.actual)
                            }
                        }
                    }
                }
            }
        }

        // ── el pie ──────────────────────────────────────────────────────────
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 22
            color: theme.surface
            Rectangle { anchors.top: parent.top; width: parent.width; height: 1; color: theme.border }
            Text {
                anchors.left: parent.left
                anchors.leftMargin: 12
                anchors.verticalCenter: parent.verticalCenter
                text: !dbApp.baseActual ? "Sin base abierta"
                      : dbApp.nombreMotor(dbApp.baseActual.motor) + "  ·  " + dbApp.baseActual.tamanoTexto
                        + (dbApp.baseActual.servidor ? "  ·  " + (dbApp.baseActual.base || "") : "")
                        + (dbApp.baseActual.produccion ? "  ·  sólo lectura" : "")
                color: theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.ui
            }
            Text {
                anchors.right: parent.right
                anchors.rightMargin: 12
                anchors.verticalCenter: parent.verticalCenter
                text: "Chimera DB " + appVersion
                color: theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.ui
            }
        }
    }

    // El aviso de abajo a la derecha: «no es una base», «guardado»…
    Rectangle {
        z: 50000
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.rightMargin: 16
        anchors.bottomMargin: 34
        width: Math.min(avisoTexto.implicitWidth + 28, dbApp.width - 60)
        height: 30
        radius: theme.radius
        color: theme.overlay
        border.width: 1
        border.color: theme.border_strong
        opacity: dbApp._avisoVisible ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: theme.normal } }
        Text {
            id: avisoTexto
            anchors.fill: parent
            anchors.leftMargin: 14
            anchors.rightMargin: 14
            verticalAlignment: Text.AlignVCenter
            text: dbApp._aviso
            elide: Text.ElideMiddle
            color: theme.ink
            font.pixelSize: theme.small
            font.family: theme.ui
        }
    }
}
