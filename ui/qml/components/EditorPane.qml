// EditorPane.qml — un archivo abierto: su texto, su resaltado, su
// minimapa y su historial de deshacer, todos juntos.
//
// Por qué existe separado de CodeEditor.qml: con pestañas, cada archivo
// abierto necesita su PROPIO `QTextDocument` —si dos pestañas compartieran
// uno, cambiar de pestaña movería el cursor y el deshacer de las dos a la
// vez, como si fueran el mismo archivo—. `CodeEditor.qml` crea uno de
// estos por pestaña, dentro de un `StackLayout`, y sólo se ve el de la
// pestaña activa; los demás se quedan vivos y ocultos, con su documento y
// su deshacer intactos, listos para cuando se vuelva a esa pestaña.
//
// Se lee a sí mismo al nacer —`Component.onCompleted` llama a
// `app.readFile(pane.diskPath)`— en vez de que el padre le pase el texto ya
// leído: así abrir una pestaña es sólo añadir una fila al modelo, sin
// coordinar el tiempo entre "cuándo existe el delegate" y "cuándo llega
// el texto que le toca".
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import chimera 1.0

Item {
    id: pane

    property string path: ""
    //: La raíz del proyecto en el que se abrió la pestaña ("" si `path` ya es
    //: absoluta). Leer y guardar van contra ella: cambiar de proyecto con la
    //: pestaña abierta resolvía la ruta relativa contra el proyecto NUEVO y
    //: guardar escribía en el archivo equivocado.
    property string fileRoot: ""
    //: «Nuevo archivo de texto»: todavía no existe en disco. No se lee, no se
    //: vigila y no se autoguarda (guardaría un archivo llamado «Sin título-1»
    //: en la carpeta del proyecto); guardar pide la ruta.
    property bool untitled: false
    readonly property string diskPath:
        (pane.fileRoot === "" || /^([A-Za-z]:[\\/]|[\\/])/.test(pane.path))
        ? pane.path : pane.fileRoot + "/" + pane.path
    property string language: ""
    //: Una imagen se abre en `VisorImagen`: ni se lee como texto ni se guarda.
    readonly property bool esImagen: /\.(png|jpe?g|gif|bmp|webp|svg|ico)$/i.test(pane.path)
    property bool dirty: false
    //: Los saltos de línea que traía el archivo —"CRLF", "LF" o "CR"—.  El
    //: editor trabaja por dentro con `\n` a secas; esto es lo que hay que
    //: devolverle al disco para no reescribir el archivo entero al guardar.
    property string newline: "LF"
    //: Con qué codificación se lee y se escribe el archivo —la que detectó `readFile`—: abrir
    //: y guardar un archivo «ANSI» o «Unicode» no le cambia ni un byte. El pie la enseña.
    property string encoding: "UTF-8"
    //: Cómo se sangra ESTE archivo: lo que diga su `.editorconfig`, si no lo que enseña el propio
    //: archivo, si no 4 espacios (ver `_ajustarSangria`). `indentWidth` es también el ancho de una
    //: tabulación en pantalla. `indentOrigin`: «predeterminada», «detectada», «proyecto» o «elegida».
    property string indentStyle: "espacios"
    property int indentWidth: 4
    property string indentOrigin: "predeterminada"
    readonly property string indentLabel: (pane.indentStyle === "tabs" ? "Tabulaciones: " : "Espacios: ") + pane.indentWidth
    //: Por qué se sangra así, en una frase: para el aviso de «Detectar» y para el botón del pie.
    readonly property string indentPorQue: pane.indentOrigin === "proyecto" ? "la fija el .editorconfig"
        : pane.indentOrigin === "detectada" ? "es la que usa el archivo"
        : pane.indentOrigin === "elegida" ? "la elegiste tú" : "el archivo no enseña cuál usa"
    //: Lo que el `.editorconfig` del proyecto fija para este archivo (`{}` si no hay).
    property var reglas: ({})
    property bool loadError: false
    property string errorText: ""
    //: La huella del archivo la última vez que se leyó o se guardó.  Si la de
    //: ahora no es ésta, algo lo tocó por fuera —otro editor, un `git
    //: checkout`, un renombrado— y lo que hay aquí ya no es lo que hay allí.
    property string diskStamp: ""
    //: Cambió por fuera Y aquí hay cosas sin guardar: las dos versiones son
    //: legítimas y sólo lo puede decidir quien escribe.
    property bool diskConflict: false
    property alias text: editor.text
    // Si ÉSTA es la pestaña que se ve ahora mismo —lo pone `CodeEditor.qml`
    // comparando su propio índice con el activo—. Sólo importa para el
    // refresco de diagnósticos de más abajo.
    property bool isActive: false

    // Compartido entre TODAS las pestañas —viene del padre, no se guarda
    // aquí—: la fuente y el zoom son una preferencia de quien edita, no
    // algo que cambie de un archivo a otro.
    property string fontFamily: "Cascadia Mono"
    property int fontPx: 13
    property color accentColor: theme.accent
    property string conditionalColor: ""
    property string keywordColorValue: ""
    property string commentColorValue: ""
    property string stringColorValue: ""
    property string numberColorValue: ""
    property string functionColorValue: ""
    property string decoratorColorValue: ""
    property bool minimapVisible: true
    //: El arcoíris de sangría: un color de fondo por nivel de indentación.
    property bool indentRainbow: true
    //: Sube tras cada edición para que las columnas del arcoíris se recalculen
    //: ya con la línea nueva maquetada (ver `guidesTimer`).
    property int _guidesRevision: 0
    Timer {
        id: guidesTimer
        interval: 30
        onTriggered: pane._guidesRevision++
    }
    property bool autosaveEnabled: false

    readonly property bool canUndo: editor.canUndo
    readonly property bool canRedo: editor.canRedo

    // ── dónde está el cursor, para el número de línea activo y la barra
    // de estado. Se cuenta sobre el texto y no sobre `cursorRectangle.y` /
    // altura de línea: el interlineado real lo fija `applyLineSpacing()`
    // directamente sobre el `QTextDocument`, y QML no tiene ese número a
    // mano para deshacer la cuenta al revés.
    //: Cuánto baja el cursor al pasar de una línea a la siguiente, en píxeles.
    //: Medido del propio editor —su alto menos el relleno, partido por las
    //: líneas que tiene— y no reconstruido a mano: el interlineado real lo
    //: pone `CodeHighlighter.applyLineSpacing()` sobre el `QTextDocument`, y
    //: ni `FontMetrics` ni el alto del cursor dan ese número.
    //: Con suelo de 1 px, y no por elegancia: mientras el archivo se carga,
    //: `lineCount` ya vale diecisiete mil y `implicitHeight` todavía es
    //: pequeño, así que el cociente sale casi cero. Quien lo divide para
    //: saber cuántas líneas caben en pantalla pedía entonces cientos de miles
    //: de renglones y la ventana se quedaba clavada al 150 % de CPU sin abrir
    //: el archivo nunca. Un instante de tránsito, pero uno que no termina.
    readonly property real lineHeight: editor.lineCount > 0
        ? Math.max(1, (editor.implicitHeight - editor.topPadding
                       - editor.bottomPadding) / editor.lineCount)
        : Math.max(1, monoMetrics.height)

    //: En qué línea está el cursor.
    //:
    //: Antes esto copiaba el texto desde el principio hasta el cursor y
    //: contaba los saltos con una expresión regular: medio megabyte copiado y
    //: recorrido EN CADA MOVIMIENTO DEL CURSOR.  Y el resultado lo leen la
    //: columna de números y la barra de estado, así que se pagaba siempre.
    //: El editor ya sabe a qué altura está el cursor; dividir por el paso
    //: entre líneas da lo mismo sin tocar el texto.
    //: Con bloques plegados, la fila en pantalla no es la línea: `currentRow`
    //: es lo que se ve (resaltado, guías) y `currentLine` el número de verdad.
    readonly property int currentRow:
        Math.max(1, Math.round(editor.cursorRectangle.y / pane.lineHeight) + 1)
    readonly property int currentLine: {
        pane._foldRevision;
        return pane._mapeado ? tools.lineOfRow(pane.currentRow) : pane.currentRow;
    }

    // ── ajuste de línea ──────────────────────────────────────────────────
    //: Las líneas largas se parten al ancho del editor (Markdown, registros). Lo decide
    //: `CodeEditor` por tipo de archivo; el código, por defecto, sigue sin partir.
    property bool ajuste: false
    //: Fila en pantalla ≠ línea: con algo plegado o con líneas partidas en varias filas,
    //: las dos se traducen con `EditorTools` (ver `rows`, `lineOfRow`, `rowOfLine`).
    readonly property bool _mapeado: pane._hidden > 0 || pane.ajuste
    onAjusteChanged: {
        tools.ponerAjuste(pane.ajuste);
        pane._remaquetar();
    }
    readonly property int currentColumn: { editor.length; return tools.columnOf(editor.cursorPosition); }
    //: Cuántos caracteres hay seleccionados (0 = nada), para el pie.
    readonly property int seleccionLargo: Math.max(0, editor.selectionEnd - editor.selectionStart)

    signal zoomInRequested()
    signal zoomOutRequested()
    signal saveRequested()

    // ── ir a definición · buscar referencias · renombrar ──────────────────
    // Cruzar de archivo no es cosa de esta pestaña —no sabe de las demás—,
    // así que sólo pide: `openRequested` para saltar a OTRO archivo (si es
    // el mismo, `jumpTo()` local basta y no hace falta pedir nada);
    // `resultsReady` para enseñar una lista —definiciones, referencias o
    // posibles usos— en el panel de abajo, con un pie opcional para el
    // aviso de «esto es una conjetura»; `renameRequested` para abrir el
    // diálogo; `notify` para un aviso corto (mismo `flash()` que ya usa
    // "Guardado").
    signal openRequested(string path, int line)
    signal resultsReady(string title, var results, string footer)
    signal renameRequested(string path, string word)
    //: «Todo lo relacionado» con la palabra del cursor (o del clic derecho): lo enseña BUSCAR.
    signal relacionadoPedido(string nombre, int linea)
    signal notify(string message)
    //: El texto de esta pestaña recibió el foco: con el editor dividido, su mitad pasa a ser la activa.
    signal enfocado()
    // Guardado propio, distinto de `saveRequested`: ESE bubblea hasta
    // `CodeEditor.save()`, que guarda la pestaña ACTIVA —correcto para
    // Ctrl+S, pero el temporizador de autoguardado de abajo puede disparar
    // sobre una pestaña que ya no es la activa si se cambió de pestaña
    // mientras esperaba—. Esta señal, en cambio, lleva quién la pide: el
    // que la escucha (`CodeEditor.qml`) guarda ESTA instancia en concreto,
    // sea o no la que se ve ahora mismo.
    signal autosaveRequested()

    Timer {
        id: autosaveTimer
        interval: 1200
        onTriggered: if (pane.dirty && !pane.untitled) pane.autosaveRequested()
    }

    // El minimapa lee de aquí, no de `editor.text` directo: es una SEGUNDA
    // copia del documento, con su propio `CodeHighlighter` —resaltado de
    // verdad, no rayas de mentira (ver `Minimap.qml`)—, y reasignarle el
    // texto entero en cada tecla obligaría a rehacer ese resaltado entero
    // en cada tecla también, con archivos grandes de sobra para notarse.
    // El minimapa no es lo que se mira mientras se escribe, así que
    // quedarse 200 ms por detrás del todo no lo nota nadie.
    property string _minimapText: ""
    //: Si esta pestaña lleva minimapa (no si se ve ahora mismo: eso depende de la pestaña).
    readonly property bool _conMinimapa: pane.minimapVisible && pane.width >= 520

    //: Cuántas líneas puede dibujar el minimapa como mucho.
    //:
    //: Su letra nunca baja de 1 px y cada renglón ocupa 1,25 de esos píxeles,
    //: así que en una columna de 600 px caben del orden de 480 líneas y NI UNA
    //: MÁS: lo que sobra queda por debajo del borde y lo recorta el panel
    //: (`clip: true`).  Aun así se le estaba dando el archivo entero, y con
    //: uno de diecisiete mil líneas eso eran cinco segundos de ventana
    //: congelada maquetando dieciséis mil quinientas líneas que nadie iba a
    //: ver.  Con el margen de sobra por si la columna crece antes de que se
    //: recalcule.
    readonly property int _minimapCap:
        Math.max(200, Math.ceil(minimap.height / 1.25) + 40)

    //: Las primeras `lines` líneas de `text` — y `text` entero si tiene menos.
    function _firstLines(text, lines) {
        var pos = -1;
        for (var i = 0; i < lines; i++) {
            pos = text.indexOf("\n", pos + 1);
            if (pos < 0) return text;
        }
        return text.substring(0, pos);
    }

    //: Por bloques (`EditorTools`): `editor.text` copiaba el archivo entero en cada pausa.
    function _minimapSlice() {
        return tools.primerasLineas(pane._minimapCap);
    }

    //: El ancho de la línea más larga, medido aquí y no con `editor.implicitWidth`: atar el
    //: ancho a eso hace que el TextEdit re-maquete el archivo ENTERO en cada tecla
    //: (270 ms por letra en un .cpp de 6.500 líneas; así, 4 ms). La letra es fija: columnas × ancho.
    property real _anchoLineas: 0
    //: Lo que ocupa el texto sin ajuste: la línea más larga, 8 + 8 de relleno y aire para el caret.
    //: En píxeles ENTEROS (ver el ancho de `editor`). La barra horizontal va por esto.
    readonly property int _anchoTexto: Math.ceil(pane._anchoLineas + 16 + 4 * ceroMetrics.advanceWidth)
    //: Las líneas del archivo entero al abrirlo: el canal de números nace con sus dígitos. Al
    //: llegar por tramos crecía al pasar de 9.999 o 99.999 líneas, el código encogía y Qt
    //: re-maquetaba todo el archivo (2,8 s de ventana parada al abrir 100.000 líneas, medido).
    property int _lineasAlAbrir: 0
    //: Lo que mide una tabulación en pantalla: tantas columnas como la sangría del archivo
    //: (antes, 80 px fijos: en un archivo con tabulaciones saltaba unas diez columnas).
    readonly property real _paradaTab: pane.indentWidth * (ceroMetrics.advanceWidth || 8)
    //: Al abrir (y al cambiar la letra): el archivo entero, por bloques.
    function _recomputeLineOffsets() {
        pane._anchoLineas = tools.anchoMaximo(ceroMetrics.advanceWidth || 8, pane._paradaTab);
    }

    Timer {
        id: minimapSyncTimer
        interval: 200
        // Al dejar de escribir: sólo lo que cambió (palabras nuevas y ancho), nunca el archivo entero.
        onTriggered: {
            pane._minimapText = pane._minimapSlice();
            pane._anchoLineas = tools.trasEscribir(ceroMetrics.advanceWidth || 8, pane._paradaTab);
        }
    }

    // ── margen: reglas, capas y ciclos ───────────────────────────────────
    // Sale del TEXTO del editor (`app.diagnosticosEnVivo`): los imports se leen
    // con su línea y columna y se resuelven con el mismo resolver del índice, así
    // que un `#include` que rompe `chimera.reglas`, va contra las capas o
    // cerraría un ciclo se marca al escribirlo, sin guardar. Antes salía del
    // índice y sólo al abrir y guardar: lo recién escrito no avisaba hasta el
    // siguiente reindexado. Sólo en la pestaña activa y 600 ms tras teclear.
    //
    // Git va aparte (`gitMarks`, más abajo). La franja de antes lanzaba un
    // `git diff` en cada apertura y guardado (275 ms en `MainWindow.cpp`);
    // ahora `git show HEAD:` se lee una vez por commit y lo demás es comparar
    // en memoria, sólo en la pestaña activa y 400 ms después de escribir.
    //: [{line, kinds, message, seguro, col, largo, destino, regla, reglas}]
    property var diagnostics: []

    function refreshDiagnostics() {
        pane.refrescarLentes();
        pane.refrescarAvisos();
    }
    function refrescarAvisos() {
        if (!pane.path || pane.untitled || pane.esImagen) { pane.diagnostics = []; return; }
        // Con la ruta en disco: una pestaña de otro proyecto pregunta a SU índice.
        pane.diagnostics = app.diagnosticosEnVivo(pane.diskPath, editor.text);
    }
    Timer {
        id: avisosTimer
        interval: 600
        onTriggered: pane.refrescarAvisos()
    }
    //: El aviso que manda en una línea: regla, luego capas, luego ciclo (su forma y su color).
    function _avisoPrincipal(d) {
        return d.kinds.indexOf("regla") >= 0 ? "regla" : d.kinds.indexOf("capa") >= 0 ? "capa" : "ciclo";
    }
    function _colorAviso(d) {
        var k = pane._avisoPrincipal(d);
        return k === "regla" ? theme.danger : k === "capa" ? theme.warning : theme.info;
    }
    //: Un clic en el aviso: la regla rota en `chimera.reglas`, o el archivo al que apunta.
    function abrirAviso(d) {
        if (d.regla > 0) pane.openRequested(d.reglas, d.regla);
        else if (d.destino) pane.openRequested(d.destino, 1);
    }

    //: Quién usa cada declaración de este archivo, según el índice: [{line, name, col, tabs, chars, count, files}].
    //: La línea sale del texto de AHORA (`app.lentesDe`), no del disco: escribir encima no las descoloca.
    property var lentes: []
    property bool lentesVisibles: true
    onLentesVisiblesChanged: pane.refrescarLentes()
    //: Escribir dentro de una línea no mueve ninguna declaración: sólo se recalcula si cambia
    //: el número de líneas (en un .cpp de 6.500 cuesta ~85 ms, no en cada pausa al teclear).
    property int _lineasLentes: -1
    function refrescarLentes() {
        pane._lineasLentes = editor.lineCount;
        if (!pane.path || pane.untitled || pane.esImagen || !pane.lentesVisibles || !app.lentesPosibles(pane.diskPath)) {
            pane.lentes = [];
            return;
        }
        // Las declaraciones del texto las lee el proceso aparte (85 ms aquí en un .cpp grande).
        if (pane.motor) pane._pedidoLentes = pane.motor.simbolosDelTexto(pane.diskPath, tools);
        else pane.lentes = app.lentesDe(pane.diskPath, editor.text);
    }

    // ── el proceso aparte de CODE (el `Explorador` de la ventana) ────────────
    property var motor: null
    property string raizCodigo: ""
    property int _pedidoMarcas: 0
    property int _pedidoLentes: 0
    property int _pedidoCompletar: 0
    Connections {
        target: pane.motor
        function onMarcasListas(pedido, ruta, lista) { if (pedido === pane._pedidoMarcas) pane.gitMarks = lista; }
        function onSimbolosDelTextoListos(pedido, ruta, lista) {
            if (pedido === pane._pedidoLentes) pane.lentes = app.lentesDeSimbolos(pane.diskPath, lista);
        }
        function onFichaLista(pedido, datos) {
            if (pedido === pane._pedidoFicha) pane.ficha = datos.defs > 0 ? datos : null;
            if (pedido === pane._pedidoFirma) {
                pane._fichaFirma = datos.defs > 0 && String(datos.firma || "").indexOf("(") >= 0 ? datos : null;
                pane.firmaViva = pane._fichaFirma && pane._llamada ? pane._armarFirma(pane._fichaFirma, pane._llamada) : null;
            }
            if (pedido !== pane._pedidoDefinicion) return;
            pane._pedidoDefinicion = 0;
            if (datos.defs > 0) pane._goTo(datos.ruta, datos.linea);
            else pane.notify("Sin definición conocida para «" + datos.corto + "»");
        }
        function onCompletado(pedido, prefijo, lista) {
            if (pedido !== pane._pedidoCompletar || prefijo !== pane._prefijoCompletar || pane._localesCompletar === null)
                return;
            pane._proyectoCompletar = lista;
            completarEspera.stop();
            pane._mostrarCandidatos();
        }
    }
    Timer {
        id: lentesTimer
        interval: 700
        onTriggered: pane.refrescarLentes()
    }

    // ── historia: otra versión encima del texto y quién escribió cada línea ──
    //: El `HistoriaArchivo` de la ventana (uno para todas las pestañas).
    property var historia: null
    //: La comparación abierta encima del texto, o null: {modo, commit, pedido, listo, resumen,
    //: cargando, completo, deshechos, lineaFoco, restaurar}. Sólo lo pequeño: las filas y los
    //: bloques se quedan en `historia` (pedido `listo`), porque una propiedad `var` los copiaba
    //: enteros en cada reasignación. Es de la pestaña: al volver a ella sigue ahí.
    property var comparacion: null
    readonly property bool comparando: pane.comparacion !== null
    signal historiaPedida(var commit, int lineaOrigen)

    //: `modo`: «commit» (qué cambió), «ahora» (esa versión frente a esto) o «local» (lo sin confirmar).
    //: Con `restaurar`, en cuanto llega la comparación se aplica entera (y se ve que quedó igual).
    function abrirComparacion(commit, modo, lineaFoco, restaurar) {
        if (!pane.historia || pane.untitled || pane.esImagen || !pane.path) return;
        var previa = pane.comparacion;
        pane.gitPeek = null;
        // Lo de antes sigue delante (con una raya de «recalculando») hasta que llega lo nuevo.
        pane.comparacion = {modo: modo, commit: commit || null, pedido: 0,
                            listo: previa ? previa.listo : 0, resumen: previa ? previa.resumen : null,
                            cargando: true, completo: previa ? previa.completo : false, deshechos: ({}),
                            lineaFoco: lineaFoco || 0, restaurar: restaurar === true};
        pane._pedirComparacion();
    }
    //: [cabecera, última] del bloque que abre `linea` (una función, por su sangría), o [].
    function rangoDe(linea) { return tools.foldRange(linea); }
    function _pedirComparacion() {
        var c = pane.comparacion;
        if (!c) return;
        var pedido = pane.historia.pedirDiferencias(pane.diskPath, c.commit || ({}), c.modo, editor.text, c.completo);
        pane.comparacion = Object.assign({}, c, {pedido: pedido, cargando: true});
    }
    function cerrarComparacion() {
        pane.comparacion = null;
        editor.forceActiveFocus();
    }
    Connections {
        target: pane.historia
        function onDiferenciasListas(pedido, resumen) {
            var c = pane.comparacion;
            if (!c || c.pedido !== pedido) return;
            pane.comparacion = Object.assign({}, c, {resumen: resumen, listo: pedido, cargando: false,
                                                     restaurar: false});
            if (c.restaurar && resumen.estado === "ok" && !resumen.iguales) pane.restaurarComparacion();
        }
        function onAutoriaLista(ruta) {
            if (ruta === pane.diskPath && pane.isActive) pane.refrescarAutoria();
        }
    }
    //: El botón de un bloque. En «commit» se busca dónde está HOY lo que hizo ese commit
    //: (puede haberse movido); en los otros dos, el bloque ya está en líneas del editor.
    function aplicarBloque(k) {
        var c = pane.comparacion;
        if (!c || !c.listo) return;
        var cambio;
        if (c.modo === "commit") {
            cambio = pane.historia.ubicarCambio(c.listo, k, editor.text);
            if (!cambio.ok) {
                pane.notify("Ese trozo ya no está como lo dejó el commit: míralo «Frente a lo mío» y tráelo de ahí");
                return;
            }
        } else {
            var b = pane.historia.bloque(c.listo, k);
            if (b.k === undefined) return;
            cambio = {linea: b.b0, cuantas: b.nb, texto: b.antes, nuevas: b.na};
        }
        pane._aplicarCambios([cambio]);
        if (c.modo === "commit") {
            var hechos = Object.assign({}, c.deshechos);
            hechos[k] = true;
            pane.comparacion = Object.assign({}, c, {deshechos: hechos});
        } else {
            pane._pedirComparacion();
        }
        pane.notify("Hecho, sin guardar  ·  Ctrl+Z lo devuelve");
    }
    function restaurarComparacion() {
        var c = pane.comparacion;
        if (!c || !c.listo) return;
        pane._aplicarCambios(pane.historia.cambiosParaRestaurar(c.listo));
        pane.notify((c.modo === "local" ? "Como en el último commit" : "Como en " + c.commit.corto)
                    + ", sin guardar  ·  Ctrl+Z lo devuelve");
        pane._pedirComparacion();
    }
    //: Todo en un paso de deshacer (`EditorTools.reemplazarLineas`), con lo plegado abierto.
    function _aplicarCambios(cambios) {
        if (!cambios || cambios.length === 0) return;
        pane.clearCursors();
        if (pane._hidden > 0) { tools.unfoldAll(); pane._remaquetar(); }
        var pos = tools.reemplazarLineas(cambios);
        if (pos >= 0) editor.cursorPosition = Math.min(pos, editor.length);
        pane.refreshGit();
    }
    //: Ctrl+Z sin salir de la comparación: deshace en el editor y vuelve a comparar.
    function deshacerDesdeComparacion() {
        if (!editor.canUndo) return;
        editor.undo();
        pane.refreshGit();
        var c = pane.comparacion;
        if (c && c.modo !== "commit") pane._pedirComparacion();
        else if (c) pane.comparacion = Object.assign({}, c, {deshechos: ({})});
    }

    //: Quién escribió la línea del cursor ({} mientras no se sabe). Sale del `git blame` de HEAD
    //: cruzado con las marcas de git del margen: lo escrito sin confirmar no tiene autor.
    property bool autoriaVisible: true
    property var autoria: ({})
    property int _lineaAutoria: 0
    property real _autoriaX: 0
    onAutoriaVisibleChanged: pane.refrescarAutoria()
    onCurrentLineChanged: {
        if (pane.autoria.estado !== undefined) pane.autoria = ({});
        if (pane.isActive && pane.autoriaVisible) autoriaTimer.restart();
    }
    Timer {
        id: autoriaTimer
        //: Más que el de git (400 ms): así las marcas que se cruzan ya son las del texto de ahora.
        interval: 450
        onTriggered: pane.refrescarAutoria()
    }
    TextMetrics {
        id: autoriaMedida
        font.pixelSize: Math.max(10, pane.fontPx - 2)
        font.family: theme.ui
    }
    function refrescarAutoria() {
        if (!pane.historia || !pane.autoriaVisible || !pane.isActive || pane.untitled || pane.esImagen
                || !pane.path || pane.loadError) {
            pane.autoria = ({});
            return;
        }
        var linea = pane.currentLine;
        var datos = pane.historia.autoriaDe(pane.diskPath, linea, pane.gitMarks);
        if (!datos || datos.estado !== "ok") { pane.autoria = ({}); return; }
        // Al final de la línea; si lleva la lente «usado en N», detrás de ella.
        var fila = tools.rows(pane.currentRow, 1);
        if (!fila.length) { pane.autoria = ({}); return; }
        var x = editor.positionToRectangle(fila[0].end).x + 28;
        for (var i = 0; i < pane.lentes.length; i++) {
            if (pane.lentes[i].line === linea) {
                autoriaMedida.text = "usado en " + pane.lentes[i].count + (pane.lentes[i].count === 1 ? " archivo" : " archivos");
                x += autoriaMedida.advanceWidth + 22;
                break;
            }
        }
        pane._autoriaX = x;
        pane._lineaAutoria = linea;
        pane.autoria = datos;
    }

    // Si un reindexado llegó mientras esta pestaña NO se veía, se anota y
    // se refresca de verdad al volver a ella —ver `onIsActiveChanged`, más
    // abajo— en vez de en el momento.
    property bool _diagnosticsStale: false

    // El reindexado automático (cada archivo tocado en disco, no sólo el
    // que se guarda desde aquí) puede cambiar qué es violación y qué no
    // —mismo patrón que ya usan `CyclesExplorer.qml`/`ImpactWalker.qml`
    // para lo mismo—: sin esto, un aviso de capas se quedaría diciendo lo
    // de antes del último reindexado silencioso hasta la próxima vez que
    // se guardara ESTE archivo en concreto.
    //
    // Sólo la pestaña ACTIVA se refresca al momento: con varias abiertas, un
    // solo reindexado disparaba la consulta en TODAS a la vez, una detrás de
    // otra, y el tirón se notaba más cuantas más pestañas hubiera.
    Connections {
        target: app.projects
        function onSilentlyReindexed() {
            if (pane.isActive) pane.refreshDiagnostics();
            else pane._diagnosticsStale = true;
        }
    }

    onIsActiveChanged: {
        if (!pane.isActive) return;
        if (!pane._leida) pane._leer();
        autoriaTimer.restart();
        if (pane._diagnosticsStale) {
            pane._diagnosticsStale = false;
            pane.refreshDiagnostics();
        }
        pane.checkDisk();
        if (pane._gitStale) gitTimer.restart();
    }

    //: El texto por `editor.text` y el interlineado después, no con `highlighter.loadText`:
    //: escrito con un cursor, el TextEdit repintaba el archivo entero en cada tecla
    //: (~150 ms en 4.500 líneas; así, ~10). Abrir tarda lo mismo.
    //: `porTramos`: un archivo grande se enseña YA con sus primeras líneas y el resto llega en
    //: trozos (ver `cargaTramos`). Maquetar 20.000 líneas de golpe congelaba la ventana 2–3 s.
    function _cargarTexto(texto, porTramos) {
        editor._edVistas = -1;          // que el textChanged de la carga se procese entero
        cargaTramos.stop();
        pane.cargando = false;
        // El ancho del archivo ENTERO antes de poner nada: cambiarlo después re-maqueta todo.
        pane._anchoLineas = tools.anchoDeTexto(texto, ceroMetrics.advanceWidth || 8, pane._paradaTab);
        pane._lineasAlAbrir = tools.lineasMedidas();
        // El resto se queda en Python (`EditorTools.primerTramo`) y se pide a trozos.
        var primero = porTramos && texto.length > 60000 ? tools.primerTramo(texto, pane._lineasPrimerTramo) : texto;
        // Se colorea UNA vez: al poner el interlineado (ver `CodeHighlighter.pausar`).
        highlighter.pausar(true);
        editor.text = primero;
        highlighter.pausar(false);
        highlighter.applyLineSpacing();
        if (primero !== texto && tools.quedaResto()) {
            pane._lineasCargadas = pane._lineasPrimerTramo;
            pane.cargando = true;
            tools.deshacerActivo(false);        // lo que llega no es una edición
            cargaTramos.start();
        }
    }

    // ── abrir por tramos ─────────────────────────────────────────────────
    //: Llegando todavía: sólo lectura y sin guardar (se guardaría a medias).
    property bool cargando: false
    //: Líneas ya puestas mientras llegan los tramos (aproximado: tramos × líneas por tramo),
    //: para la barra de progreso de arriba. No lee `editor.lineCount`.
    property int _lineasCargadas: 0
    property int _saltoPendiente: 0
    readonly property int _lineasPrimerTramo: 1500
    readonly property int _lineasPorTramo: 400
    //: Un trozo por vuelta del bucle de eventos (~40 ms): entre medias se pinta y se mueve.
    Timer {
        id: cargaTramos
        interval: 1        // con 0 y repeat, el Timer de QML no llega a dispararse
        repeat: true
        onTriggered: {
            var trozo = tools.siguienteTramo(pane._lineasPorTramo);
            if (trozo) editor.insert(editor.length, trozo);
            pane._lineasCargadas += pane._lineasPorTramo;
            if (!tools.quedaResto()) {
                stop();
                pane._terminarCarga();
            }
        }
    }
    function _terminarCarga() {
        tools.deshacerActivo(true);
        pane.cargando = false;
        editor._edVistas = tools.ediciones();
        pane.dirty = false;
        pane._recomputeLineOffsets();
        tools.refrescarPalabras();
        pane.refreshDiagnostics();
        pane._minimapText = pane._minimapSlice();
        gitTimer.restart();
        lentesTimer.restart();
        if (pane._estadoPendiente) pane._aplicarEstado();
        if (pane._saltoPendiente > 0) {
            var linea = pane._saltoPendiente;
            pane._saltoPendiente = 0;
            pane.jumpTo(linea);
        }
    }

    Component.onCompleted: {
        if (pane.cargaDiferida) cargaTimer.start();
        else pane._leer();
    }

    // ── sesión: la pestaña como se dejó (ver `CodeEditor.restaurarSesion`) ──
    //: Restaurada y sin mirar: se lee al verse. Reabrir de golpe las quince pestañas de un
    //: proyecto grande leía y maquetaba los quince archivos antes de enseñar nada.
    property bool cargaDiferida: false
    property bool _leida: false
    //: {linea, col, arriba} por aplicar: el cursor al leer el archivo, la vista al verse.
    property var _estadoPendiente: null
    readonly property real desplazamiento: body.contentY
    Timer {
        id: cargaTimer
        interval: 0
        onTriggered: if (!pane._leida && (pane.visible || pane.isActive)) pane._leer()
    }
    //: Leer va un paso después: aquí mismo tocaría el modelo de pestañas (sucia, saltos de
    //: línea) mientras se calcula `visible`, y eso es un bucle de enlaces.
    onVisibleChanged: {
        if (!pane.visible) return;
        if (!pane._leida) cargaTimer.restart();
        else if (pane._estadoPendiente) vistaTimer.restart();
    }
    function asegurarLeida() { if (!pane._leida) pane._leer(); }

    //: Lo que se guarda de esta pestaña: la línea y columna del cursor y la primera línea a la vista.
    function estadoSesion() {
        if (!pane._leida || pane._estadoPendiente) return pane._estadoPendiente || {linea: 1, col: 1, arriba: 1};
        var fila = Math.round(body.contentY / pane.lineHeight) + 1;
        return {linea: pane.currentLine, col: pane.currentColumn, arriba: Math.floor(pane._lineAtRow(fila))};
    }
    function ponerEstadoSesion(e) {
        pane._estadoPendiente = e;
        if (pane._leida) pane._aplicarEstado();
    }
    //: Saltar a otro sitio (Ctrl+G, F12, un error) manda sobre la vista guardada.
    function _olvidarEstado() {
        pane._estadoPendiente = null;
        vistaTimer.stop();
    }
    function _aplicarEstado() {
        var e = pane._estadoPendiente;
        if (!e || pane.esImagen || pane.loadError) { pane._olvidarEstado(); return; }
        // Por los bloques y no por `lineCount`, que hasta maquetar no es de fiar.
        var lineas = Math.max(1, tools.lineas());
        var linea = Math.max(1, Math.min(e.linea || 1, lineas));
        var inicio = pane._offsetOfLine(linea);
        var fin = linea < lineas ? pane._offsetOfLine(linea + 1) - 1 : editor.length;
        editor.cursorPosition = Math.max(inicio, Math.min(inicio + (e.col || 1) - 1, fin));
        vistaTimer.intentos = 0;
        vistaTimer.restart();
    }
    //: La vista, cuando el texto está maquetado: antes el alto de línea no es el de verdad.
    Timer {
        id: vistaTimer
        interval: 16
        property int intentos: 0
        onTriggered: {
            var e = pane._estadoPendiente;
            if (!e || !pane.visible) return;
            if (editor.lineCount < 1 || pane.lineHeight < monoMetrics.height * 0.8) {
                if (++vistaTimer.intentos < 60) vistaTimer.restart();
                return;
            }
            var y = (pane._rowOf(Math.max(1, e.arriba || 1)) - 1) * pane.lineHeight;
            body.contentY = Math.max(0, Math.min(Math.max(0, body.contentHeight - body.height), y));
            pane._estadoPendiente = null;
        }
    }

    function _leer() {
        pane._leida = true;
        var result = pane.untitled ? {ok: true, text: "", error: "", newline: "LF", stamp: ""}
                   : pane.esImagen ? {ok: true, text: "", error: "", newline: "LF", stamp: app.fileStamp(pane.diskPath)}
                   : app.readFile(pane.diskPath);
        pane.loadError = !result.ok;
        pane.errorText = result.ok ? "" : result.error;
        pane.newline = result.newline || "LF";
        pane.encoding = result.encoding || "UTF-8";
        pane.reglas = pane.untitled || pane.esImagen ? ({}) : app.editorconfigDe(pane.diskPath);
        pane.diskStamp = result.stamp || "";
        var texto = result.ok ? result.text : "";
        pane._ajustarSangria(texto);
        pane._cargarTexto(texto, true);
        // Al principio del archivo, no al final.  Cargar con un cursor lo
        // dejaba donde terminaba de escribir: sin esto, abrir un
        // archivo dejaba el cursor en la última línea —la barra de estado
        // decía «Ln 17248» nada más abrir— y el editor daba por visitado
        // todo el documento.
        editor.cursorPosition = 0;
        pane.dirty = false;
        if (pane.cargando) {                    // lo demás, cuando termine de llegar
            minimapFirstFill.start();
            return;
        }
        pane._recomputeLineOffsets();
        tools.refrescarPalabras();
        pane.refreshDiagnostics();
        // El minimapa, un fotograma después.  Es una SEGUNDA copia del
        // documento entero, con su propio resaltado, y llenarla aquí mismo
        // significa que el archivo no aparece hasta que también ella está
        // maquetada: en uno de diecisiete mil líneas son tres segundos de
        // ventana en blanco de más, y el minimapa no es lo que se mira al
        // abrir un archivo. Un fotograma no lo nota nadie en uno normal.
        minimapFirstFill.start();
        gitTimer.restart();
        if (pane._estadoPendiente) pane._aplicarEstado();
    }

    Timer {
        id: minimapFirstFill
        interval: 0
        onTriggered: pane._minimapText = pane._minimapSlice()
    }

    // ── ¿lo han tocado por fuera? ────────────────────────────────────────
    // Se pregunta al volver a esta pestaña y al volver a la ventana, que son
    // los dos momentos en que puede haber pasado algo mientras no se miraba.
    // No con un vigilante permanente: son dos `stat()` en el instante justo,
    // frente a un hilo escuchando el sistema de archivos para el 99 % de los
    // ratos en que no cambia nada.
    function checkDisk() {
        // Al volver a la ventana puede haber un commit nuevo hecho por fuera.
        gitTimer.restart();
        // Sin leer todavía no hay nada que comparar: se leerá lo de ahora al verla.
        if (!pane._leida || !pane.path || pane.untitled || pane.loadError || pane.diskConflict) return;
        var ahora = app.fileStamp(pane.diskPath);
        if (ahora === "" || ahora === pane.diskStamp) return;
        // Limpio: no hay nada que perder, se recarga y ya. Es lo que hace
        // cualquier editor, y lo contrario —dejar a la vista un archivo que
        // en disco ya no existe así— es peor que el parpadeo de recargarlo.
        if (!pane.dirty) {
            pane.reload();
            pane.notify("Recargado: había cambiado en disco");
            return;
        }
        pane.diskConflict = true;
    }

    //: «Me quedo con lo mío»: no guarda nada todavía —eso sigue siendo
    //: Ctrl+S—, sólo acepta la versión de disco como conocida para que el
    //: aviso no vuelva a saltar por el mismo cambio.
    function keepMine() {
        pane.diskConflict = false;
        pane.diskStamp = app.fileStamp(pane.diskPath);
    }

    //: Con una comparación delante, deshacer también la vuelve a calcular (si no, enseñaría lo de antes).
    function undo() { if (pane.comparando) pane.deshacerDesdeComparacion(); else editor.undo(); }
    function redo() {
        editor.redo();
        if (pane.comparando) { pane.refreshGit(); if (pane.comparacion.modo !== "commit") pane._pedirComparacion(); }
    }
    function focusEditor() { editor.forceActiveFocus(); }
    //: Una tecla pulsada con el teclado en el árbol (tras abrir el archivo con un clic): al texto.
    //: `texto` vacío = Retroceso.
    function escribirDesdeFuera(texto) {
        if (pane.esImagen || pane.cargando || editor.readOnly) return;
        editor.forceActiveFocus();
        if (editor.selectedText) editor.remove(editor.selectionStart, editor.selectionEnd);
        else if (!texto && editor.cursorPosition > 0) editor.remove(editor.cursorPosition - 1, editor.cursorPosition);
        if (texto) editor.insert(editor.cursorPosition, texto);
    }
    //: El cursor y lo elegido, en posiciones de `text` (para mandar un .sql a Chimera DB).
    function cursorYSeleccion() {
        return { cursor: editor.cursorPosition, desde: editor.selectionStart, hasta: editor.selectionEnd };
    }
    //: Si el teclado está en el texto de esta pestaña (el panel es un `Item`, no un `FocusScope`).
    readonly property bool conFoco: editor.activeFocus

    // Vuelve a leer el archivo del disco y sustituye el texto — para cuando
    // algo AJENO a este editor lo cambió por debajo (un renombrado, por
    // ejemplo). Sólo se llama sobre una pestaña que ya se sabe LIMPIA
    // —`renameDialog`, el único que la llama hoy, se niega a renombrar si
    // hay algo sin guardar de por medio—: esto no avisa antes de tirar
    // cambios, los tiraría sin más.
    function reload() {
        if (pane.untitled) return;
        if (!pane._leida) { cargaTimer.stop(); pane._leer(); return; }
        if (pane.esImagen) {                  // el visor se relee solo al cambiar la huella
            pane.diskStamp = app.fileStamp(pane.diskPath);
            pane.diskConflict = false;
            return;
        }
        pane.releerCon(app.readFile(pane.diskPath));
    }

    //: Pone en el editor lo que devolvió `readFile` / `readFileAs` (releer, revertir, «Reabrir con
    //: codificación»): el texto, los saltos de línea, la codificación y la sangría del archivo.
    function releerCon(result) {
        if (!result.ok) return;
        // Por el mismo camino que al abrir: con el interlineado puesto otra vez.
        pane.newline = result.newline || "LF";
        pane.encoding = result.encoding || "UTF-8";
        pane.reglas = pane.untitled ? ({}) : app.editorconfigDe(pane.diskPath);
        pane.diskStamp = result.stamp || "";
        pane.diskConflict = false;
        pane.clearCursors();
        if (pane._hidden > 0) tools.unfoldAll();
        pane._ajustarSangria(result.text);
        pane._cargarTexto(result.text);
        pane._hidden = 0;
        pane._foldRevision++;
        gitTimer.restart();
        editor.cursorPosition = 0;
        pane.dirty = false;
        pane._minimapText = pane._minimapSlice();
        pane._recomputeLineOffsets();
        tools.refrescarPalabras();
        pane.refreshDiagnostics();
    }

    // ── sangría, codificación, guardado y órdenes de texto ───────────────────
    //: Cómo se sangra este archivo, por este orden: lo que se eligió a mano, lo que dice su
    //: `.editorconfig`, lo que enseña el propio archivo y, si no hay nada, 4 espacios. Se llama
    //: ANTES de poner el texto: lo que mide una tabulación cambia el ancho de cada línea.
    function _ajustarSangria(texto) {
        if (pane.indentOrigin === "elegida") return;
        var propia = texto === undefined ? tools.detectarSangria() : tools.detectarSangriaEn(texto);
        var dicen = pane.reglas || ({});
        var estilo = propia.estilo || "espacios", ancho = propia.ancho || 4;
        var origen = propia.estilo ? "detectada" : "predeterminada";
        if (dicen.estilo || dicen.ancho) {
            if (dicen.estilo && dicen.estilo !== estilo) { estilo = dicen.estilo; ancho = 4; }
            if (dicen.ancho) ancho = dicen.ancho;
            origen = "proyecto";
        }
        pane.indentStyle = estilo;
        pane.indentWidth = ancho;
        pane.indentOrigin = origen;
    }

    //: Con el texto ya puesto, un ancho nuevo cambia lo que mide cada tabulación: se remide todo.
    function _sangriaCambio() {
        pane._recomputeLineOffsets();
        pane._guidesRevision++;
    }

    //: «Sangría» del pie: de aquí en adelante Tab mete esto, y una tabulación mide `ancho` columnas
    //: en pantalla. El texto no cambia (para eso está `convertirSangria`).
    function ponerSangria(estilo, ancho) {
        pane.indentStyle = estilo;
        pane.indentWidth = ancho;
        pane.indentOrigin = "elegida";
        pane._sangriaCambio();
    }

    //: Pasa la sangría de TODO el archivo a espacios o a tabulaciones, en un solo paso de deshacer.
    function convertirSangria(estilo) {
        var hecho = pane.transformar(estilo === "tabs" ? "sangriaTabs" : "sangriaEspacios", true);
        if (hecho) pane.ponerSangria(estilo, pane.indentWidth);
    }

    //: «Detectar la sangría»: olvida lo elegido y vuelve a mirar el archivo (y su `.editorconfig`).
    function detectarSangriaDeNuevo() {
        pane.indentOrigin = "predeterminada";
        pane._ajustarSangria();
        pane._sangriaCambio();
        pane.notify(pane.indentLabel + " · " + pane.indentPorQue);
    }

    //: Los saltos de línea con los que se escribirá el archivo. El texto de dentro no cambia, el
    //: archivo sí: la pestaña queda «sin guardar».
    function ponerSaltos(salto) {
        if (salto === pane.newline) return;
        pane.newline = salto;
        pane.dirty = true;
    }

    //: «Reabrir con codificación»: lee otra vez el archivo de disco como se pide. Lo escrito sin
    //: guardar se perdería, así que no lo hace si lo hay.
    function reabrirConCodificacion(nombre) {
        if (pane.untitled || pane.esImagen || pane.cargando) return;
        if (pane.dirty) {
            pane.notify("Hay cambios sin guardar: guárdalos o descártalos antes de reabrir con otra codificación");
            return;
        }
        var leido = app.readFileAs(pane.diskPath, nombre);
        if (!leido.ok) { pane.notify(leido.error); return; }
        pane.releerCon(leido);
        pane.notify("Reabierto como " + pane.encoding);
    }

    //: «Guardar con codificación»: de aquí en adelante el archivo se escribe así. Cuenta como un
    //: cambio sin guardar aunque el texto sea el mismo: lo que cambia son los bytes.
    function ponerCodificacion(nombre) {
        if (nombre === pane.encoding) return;
        pane.encoding = nombre;
        pane.dirty = true;
    }

    //: Un archivo nuevo (sin título) que se guarda por primera vez toma de su `.editorconfig` los
    //: saltos de línea y la codificación. Uno que ya existía conserva los suyos.
    function tomarReglasDeArchivoNuevo(rutaAbsoluta) {
        var reglasNuevas = app.editorconfigDe(rutaAbsoluta);
        if (reglasNuevas.saltos) pane.newline = reglasNuevas.saltos;
        if (reglasNuevas.codificacion) pane.encoding = reglasNuevas.codificacion;
    }
    //: Y con la ruta ya puesta, sus reglas de guardado y su sangría.
    function estrenarRuta() {
        pane.reglas = app.editorconfigDe(pane.diskPath);
        pane._ajustarSangria();
        pane._sangriaCambio();
    }

    //: Lo que el `.editorconfig` pide al guardar A MANO: sin espacios al final de las líneas y con
    //: (o sin) salto de línea final. Son cambios de texto de verdad, así que se pueden deshacer;
    //: el guardado de fondo (autoguardar, antes de ejecutar) nunca los hace. Devuelve las frases
    //: de lo que cambió, para el aviso de «Guardado».
    function aplicarReglasDeGuardado() {
        var dicen = pane.reglas || ({}), hecho = [];
        if (pane.untitled || pane.esImagen || pane.cargando || editor.readOnly) return hecho;
        var ordenes = [];
        if (dicen.recortar === true) ordenes.push("recortarEspacios");
        if (dicen.saltoFinal === true) ordenes.push("saltoFinalPoner");
        else if (dicen.saltoFinal === false) ordenes.push("saltoFinalQuitar");
        if (ordenes.length > 0 && pane._hidden > 0) pane.unfoldAll();
        for (var i = 0; i < ordenes.length; i++) {
            var r = tools.transformar(ordenes[i], 0, 0, pane.indentWidth, pane.indentStyle === "tabs");
            if (r.ok && r.cambiado) hecho.push(r.mensaje);
        }
        return hecho;
    }

    //: El ÚNICO camino de esta pestaña al disco: guardar, guardar todo, guardar como, el autoguardado,
    //: guardar antes de ejecutar… `ruta` vacía = el archivo de siempre. `aMano`: lo pidió quien
    //: escribe, y sólo entonces valen las reglas de guardado del proyecto. Devuelve lo de `writeFile`
    //: más `notas`: las frases para el aviso (lo que se arregló y si hubo que cambiar de codificación).
    function escribir(ruta, aMano) {
        var notas = aMano ? pane.aplicarReglasDeGuardado() : [];
        var r = app.writeFile(ruta || pane.diskPath, pane.text, pane.newline, pane.encoding);
        if (r.ok) {
            if (r.encoding && r.encoding !== pane.encoding) pane.encoding = r.encoding;
            if (r.aviso) notas.push(r.aviso);
        }
        r.notas = notas;
        return r;
    }

    //: Una orden de texto de Editar → Transformar (ver `ui/transformar.py`) sobre lo elegido, o
    //: sobre lo que la orden pida si no hay nada elegido. Un solo paso de deshacer. `callada`: sin
    //: aviso (lo usa «convertir la sangría», que da el suyo). Devuelve si se pudo hacer.
    function transformar(nombre, callada) {
        if (pane.esImagen || pane.loadError) return false;
        if (pane.cargando || editor.readOnly) {
            pane.notify("Todavía se está abriendo: espera un momento");
            return false;
        }
        if (pane._hidden > 0) pane.unfoldAll();
        var r = tools.transformar(nombre, editor.selectionStart, editor.selectionEnd,
                                  pane.indentWidth, pane.indentStyle === "tabs");
        if (r.cambiado) {
            pane.clearCursors();
            if (r.inicio >= 0) editor.select(r.inicio, r.fin);
        }
        if (!callada || !r.ok) pane.notify(r.mensaje);
        return r.ok;
    }

    //: Ctrl+Mayús+\ : salta a la pareja de la llave que hay junto al cursor; otra vez, y vuelve.
    function goToMatchingBracket() {
        var desde = pane.cursorBracket, pareja = pane.matchedBracket;
        if (desde < 0 || pareja < 0) {
            pane.notify("No hay ningún paréntesis, corchete o llave con pareja junto al cursor");
            return;
        }
        var abre = pane._open.indexOf(tools.texto(desde, desde + 1)) >= 0;
        pane.clearCursors();
        if (pane._hidden > 0 && tools.unfoldAt(pareja)) pane._remaquetar();
        editor.cursorPosition = abre ? pareja + 1 : pareja;
        pane.mostrarLinea(tools.lineaDe(pareja));
    }

    // El desplazamiento de carácter donde empieza una línea (1-indexada).
    // Compartido por `jumpTo()` —saltar el cursor ahí— y por los avisos del
    // margen —saber a qué altura en píxeles pintar cada uno—, que antes
    // cada uno hacía su propia cuenta por separado. Lee `_lineOffsets`
    // —ver el porqué junto a `minimapSyncTimer`— y sólo recorre el texto a
    // mano si de verdad hace falta: una línea más allá de lo que la tabla
    // llegó a ver la última vez que se recalculó, dentro de la ventana de
    // 200 ms en la que puede haber quedado corta.
    function _offsetOfLine(line) { return tools.inicioDeLinea(line); }

    // La altura en píxeles de una línea, en las coordenadas del MARGEN
    // —no las de `editor`—: el `+8` es el mismo que ya usa el tramo que
    // resalta la línea activa un poco más abajo (`editor.cursorRectangle.y
    // + 8`), y tiene que ser el mismo número o los avisos del margen
    // saldrían a una altura distinta a la de esa franja.
    //
    // Aritmética y no `editor.positionToRectangle()`, que era lo que había:
    // esa función le pregunta al documento por la posición de un carácter, y
    // cada llamada vive dentro de un ENLACE que se reevalúa cada vez que la
    // maquetación cambia. Con mil quinientas marcas en el margen —las tenía
    // `MainWindow.cpp`— eso eran mil quinientas
    // consultas al documento en cada pasada de maquetación,
    // mientras el archivo todavía se estaba maquetando. La ventana se quedaba
    // al 150 % de CPU sin llegar a abrir el archivo NUNCA. Multiplicar por el
    // paso entre líneas da el mismo número sin preguntar nada, y de paso
    // garantiza que las marcas caen exactamente donde los números.
    function _yForLine(line) {
        pane._foldRevision;
        return pane._rowTop(pane._rowOf(line));
    }

    //: Cada renglón lleva el texto arriba y el interlineado debajo. Lo que
    //: acompaña a una fila (número, bandas, guías, marcas) se centra en el
    //: renglón VISUAL: el texto con la mitad del aire encima y la otra debajo.
    //: Antes unos iban al renglón entero y otros al texto, y no casaban.
    readonly property real _glyphHeight: editor.cursorRectangle.height > 0
                                         ? editor.cursorRectangle.height : monoMetrics.height
    readonly property real _lead: Math.max(0, (pane.lineHeight - pane._glyphHeight) / 2)
    function _rowTop(row) {
        return editor.topPadding + (row - 1) * pane.lineHeight - pane._lead;
    }
    //: La línea de una fila con decimales (para el minimapa): con lo plegado
    //: en medio, la fila 6,5 puede ser la línea 40,5.
    function _lineAtRow(row) {
        var entera = Math.max(1, Math.floor(row));
        var base = pane._mapeado ? tools.lineOfRow(entera) : entera;
        return base + (row - Math.floor(row));
    }
    //: La fila de una línea (la de su cabecera si está plegada).
    function _rowOf(line) {
        return pane._mapeado ? tools.rowOfLine(line) : line;
    }

    // Saltar a la línea de un símbolo del esquema, con la línea centrada
    // en vez de justo en el borde.
    // ── ir a una línea (Ctrl+G, ver `CodeEditor.irALinea`) ─────────────────
    //: Cuántas líneas tiene el documento, contando las plegadas.
    readonly property int totalLineas: editor.lineCount + pane._hidden
    //: Dónde está la vista, para volver con Esc si al final no se salta.
    function vistaY() { return body.contentY; }
    function volverAVista(y) { body.contentY = y; }
    //: Línea y columna desde 1; la columna no se sale de su línea.
    function irA(line, col) {
        pane.jumpTo(line);
        if (col > 1) {
            var inicio = pane._offsetOfLine(line);
            var fin = line < pane.totalLineas ? pane._offsetOfLine(line + 1) - 1 : editor.length;
            editor.cursorPosition = Math.max(inicio, Math.min(inicio + col - 1, fin));
        }
    }

    function jumpTo(line) {
        if (pane.cargando && line > tools.lineas()) { pane._saltoPendiente = line; return; }
        pane._olvidarEstado();
        editor.forceActiveFocus();
        pane.clearCursors();
        if (pane._hidden > 0 && tools.unfoldAt(pane._offsetOfLine(line))) pane._remaquetar();
        editor.cursorPosition = pane._offsetOfLine(line);
        var rect = editor.positionToRectangle(editor.cursorPosition);
        body.contentY = Math.max(0, Math.min(body.contentHeight - body.height,
                                              rect.y - body.height / 2));
    }

    // Salta si el destino es ESTE archivo; si es otro, lo pide fuera —esta
    // pestaña no sabe abrir ni cambiar a otras—.
    function _goTo(path, line) {
        // De otro proyecto la ruta llega entera: también es «este archivo».
        if (path === pane.path || path.replace(/\\/g, "/").toLowerCase() === pane.diskPath.replace(/\\/g, "/").toLowerCase())
            pane.jumpTo(line);
        else pane.openRequested(path, line);
    }

    // Las tres acciones de abajo se piden con una posición —del clic
    // derecho— o sin ella —F12/Mayús+F12/F2, sobre donde esté el cursor
    // ahora—; esto reúne en un sitio la regla «sin posición, la de
    // siempre», que las tres repetían igual.
    function _wordNear(pos) {
        return pane._wordAt(pos === undefined ? editor.cursorPosition : pos);
    }

    // ── ir a definición (F12 · menú del botón derecho) ─────────────────────
    // Sin adivinar cuando hay más de una: dos clases sin relación con un
    // método del mismo nombre nunca han sido «la misma cosa», así que aquí
    // se enseñan las dos —en el panel de abajo, igual que las referencias—
    // y se deja elegir en vez de saltar a la primera.
    function goToDefinition(pos) {
        var word = pane._wordNear(pos);
        if (!word) return;
        var candidates = app.definitionsOf(pane.diskPath, word);
        if (candidates.length === 0 && pane.motor && pane.raizCodigo) {
            var desde = pos === undefined ? editor.cursorPosition : pos;
            pane._pedidoDefinicion = pane.motor.ficha(pane.raizCodigo, word, pane.diskPath, tools.lineaDe(desde));
        } else if (candidates.length === 0) {
            pane.notify("Sin definición conocida para «" + word + "»");
        } else if (candidates.length === 1) {
            pane._goTo(candidates[0].path, candidates[0].line);
        } else {
            var results = candidates.map(function(c) {
                return { path: c.path, line: c.line,
                         text: c.sig || (c.kind + "  " + c.name), isDefinition: true };
            });
            pane.resultsReady("¿Cuál «" + word + "»?  (" + candidates.length + " definiciones)", results, "");
        }
    }

    // ── la ficha al pasar el ratón · Ctrl+clic = ir a la definición ─────────
    // Quieto medio segundo sobre un nombre: qué es, su firma, su documentación y cuántas veces
    // sale (`explorar.ficha`, en el proceso aparte). Con Ctrl, el nombre se subraya como un enlace.
    property var ficha: null
    property int _pedidoFicha: 0
    property int _pedidoDefinicion: 0
    property var _fichaRango: null
    property point _raton: Qt.point(-1, -1)
    property var _enlace: null
    //: {a, b, palabra} del nombre bajo (x, y) del editor, o null si ahí no hay texto.
    function _palabraBajo(x, y) {
        var pos = editor.positionAt(x, y);
        var r = editor.positionToRectangle(pos);
        if (y < r.y - 1 || y > r.y + r.height + 1 || x > r.x + ceroMetrics.advanceWidth * 1.2) return null;
        var a = tools.wordStart(pos), b = tools.wordEnd(pos);
        if (b - a < 2) return null;
        var palabra = tools.texto(a, b);
        return /^[A-Za-z_$][\w$]*$/.test(palabra) ? {a: a, b: b, palabra: palabra} : null;
    }
    //: {a, b, url} de la dirección web bajo (x, y) del editor, o null: Ctrl+clic la abre en el navegador.
    function _urlBajo(x, y) {
        var pos = editor.positionAt(x, y);
        var r = editor.positionToRectangle(pos);
        if (y < r.y - 1 || y > r.y + r.height + 1 || x > r.x + ceroMetrics.advanceWidth * 1.2) return null;
        var u = tools.urlEn(pos);
        return u.url ? u : null;
    }
    function _pedirFicha() {
        if (!pane.motor || !pane.raizCodigo || completionPopup.visible || !fichaHover.containsMouse) return;
        var p = pane._palabraBajo(pane._raton.x, pane._raton.y);
        if (!p || (pane._fichaRango && pane._fichaRango[0] === p.a && pane.ficha)) return;
        pane._fichaRango = [p.a, p.b];
        pane._pedidoFicha = pane.motor.ficha(pane.raizCodigo, p.palabra, pane.diskPath, tools.lineaDe(p.a));
    }
    function ocultarFicha() {
        fichaTimer.stop();
        pane._pedidoFicha = 0;
        pane._fichaRango = null;
        pane.ficha = null;
    }
    function _ratonMovido(punto, mods) {
        pane._raton = punto;
        var ctrl = (mods & Qt.ControlModifier) !== 0;
        pane._enlace = ctrl ? (pane._urlBajo(punto.x, punto.y) || pane._palabraBajo(punto.x, punto.y)) : null;
        if (pane._fichaRango) {
            var p = pane._palabraBajo(punto.x, punto.y);
            if (!p || p.a !== pane._fichaRango[0]) fichaSalida.restart();
            else fichaSalida.stop();
        }
        fichaTimer.restart();
    }
    Timer { id: fichaTimer; interval: 550; onTriggered: pane._pedirFicha() }
    //: Un respiro antes de irse: da tiempo a llevar el ratón a la ficha (tiene enlaces).
    Timer { id: fichaSalida; interval: 280; onTriggered: if (!fichaCard.encima) pane.ocultarFicha() }

    // ── ayuda de parámetros: «(» o «,» dentro de una llamada enseña su firma ─────
    // Con el parámetro que toca en negrita; sigue al cursor mientras esté dentro de los
    // paréntesis y se va al salir o con Esc. La firma la da el proceso aparte (`ficha`).
    property var firmaViva: null            // {html}
    property var _llamada: null             // {nombre, arg, metodo, inicio}
    property var _fichaFirma: null
    property int _pedidoFirma: 0
    readonly property var _noLlamadas: ({"if": 1, "for": 1, "while": 1, "switch": 1, "catch": 1, "elif": 1,
                                         "return": 1, "and": 1, "or": 1, "not": 1, "in": 1, "sizeof": 1,
                                         "typeof": 1, "with": 1, "assert": 1, "foreach": 1})
    Timer { id: firmaTimer; interval: 90; onTriggered: pane._actualizarFirma() }
    //: La «(» sin cerrar más cercana antes del cursor (en su línea), sin mirar dentro de cadenas.
    function _llamadaAbierta(antes) {
        var limpio = antes.replace(/"(?:[^"\\]|\\.)*"?|'(?:[^'\\]|\\.)*'?/g, function(m) {
            return m.charAt(0) + Array(m.length).join(" ");
        });
        var prof = 0, comas = 0;
        for (var i = limpio.length - 1; i >= 0; i--) {
            var c = limpio.charAt(i);
            if (c === ")" || c === "]" || c === "}") prof++;
            else if (c === "(" || c === "[" || c === "{") {
                if (prof > 0) { prof--; continue; }
                if (c !== "(") return null;
                var previo = limpio.substring(0, i);
                var m = /([A-Za-z_$][\w$]*)\s*$/.exec(previo);
                if (!m) return null;
                var delante = previo.substring(0, m.index);
                return {nombre: m[1], arg: comas, inicio: i, metodo: /(\.|->)\s*$/.test(delante)};
            } else if (c === "," && prof === 0) comas++;
        }
        return null;
    }
    //: Los parámetros de una firma («def f(a, b=1)» → antes, [a, b=1], después), por comas de fuera.
    function _parametros(firma) {
        var a = firma.indexOf("(");
        var prof = 0, actual = "", lista = [], i;
        for (i = a + 1; i < firma.length; i++) {
            var c = firma.charAt(i);
            if (c === "(" || c === "[" || c === "{" || c === "<") prof++;
            else if (c === ")" || c === "]" || c === "}" || c === ">") {
                if (prof === 0) break;
                prof--;
            }
            if (c === "," && prof === 0) { lista.push(actual.trim()); actual = ""; continue; }
            actual += c;
        }
        if (actual.trim()) lista.push(actual.trim());
        return {antes: firma.substring(0, a + 1), lista: lista, despues: i < firma.length ? firma.substring(i) : ""};
    }
    function _armarFirma(datos, llamada) {
        function esc(t) { return String(t).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); }
        var partes = pane._parametros(String(datos.firma));
        var indice = llamada.arg;
        if (partes.lista.length && /^(self|cls)\b/.test(partes.lista[0]) && llamada.metodo) indice++;
        var html = esc(partes.antes);
        for (var k = 0; k < partes.lista.length; k++) {
            var trozo = esc(partes.lista[k]);
            html += (k ? ", " : "") + (k === indice ? "<b><font color=\"" + theme.ink + "\">" + trozo + "</font></b>" : trozo);
        }
        return {html: html + esc(partes.despues), doc: datos.doc || "", total: partes.lista.length};
    }
    function cerrarFirma() {
        firmaTimer.stop();
        pane.firmaViva = null;
        pane._llamada = null;
        pane._fichaFirma = null;
        pane._pedidoFirma = 0;
    }
    function _actualizarFirma() {
        if (!editor.activeFocus || pane.extraCursors.length > 0 || pane.cargando || !pane.motor || !pane.raizCodigo) {
            pane.cerrarFirma();
            return;
        }
        var pos = editor.cursorPosition;
        var lim = tools.limitesDeLinea(pos);
        var antes = tools.texto(Math.max(lim.start, pos - 400), pos);
        var ll = pane._llamadaAbierta(antes);
        if (!ll || pane._noLlamadas[ll.nombre]) { pane.cerrarFirma(); return; }
        ll.inicio += pos - antes.length;                          // en el documento
        var misma = pane._llamada && pane._llamada.nombre === ll.nombre && pane._llamada.inicio === ll.inicio;
        if (misma) {
            pane._llamada = ll;
            if (pane._fichaFirma) pane.firmaViva = pane._armarFirma(pane._fichaFirma, ll);
            return;
        }
        // Sólo se abre al escribir «(» o «,»; pasar por encima con las flechas no la saca.
        var ultimo = antes.replace(/\s+$/, "").slice(-1);
        if (ultimo !== "(" && ultimo !== ",") { pane.cerrarFirma(); return; }
        pane._llamada = ll;
        pane._fichaFirma = null;
        pane.firmaViva = null;
        pane._pedidoFirma = pane.motor.ficha(pane.raizCodigo, ll.nombre, pane.diskPath, tools.lineaDe(pos));
    }

    // ── buscar referencias (Mayús+F12) ─────────────────────────────────────
    function findReferences(pos) {
        var word = pane._wordNear(pos);
        if (!word) return;
        var results = app.referencesOf(pane.diskPath, word);
        if (results.length === 0) {
            pane.notify("Sin referencias seguras de «" + word + "» — o el nombre "
                        + "es ambiguo y no se ha pedido desde su definición");
            return;
        }
        pane.resultsReady(results.length + " referencias a «" + word + "»", results, "");
    }

    // ── posibles usos de un método (heurística, Ctrl+F12) ──────────────────
    // Sólo tiene sentido cuando la palabra resuelve a UNA definición
    // concreta —si es ambigua, «ir a definición» ya enseña las candidatas
    // y hay que elegir una primero—: sin eso no habría de qué clase buscar
    // construcciones. Cada resultado se marca con «?» en vez del rombo de
    // una referencia segura, y el pie deja clarísimo que es una conjetura.
    function possibleUses(pos) {
        var word = pane._wordNear(pos);
        if (!word) return;
        var candidates = app.definitionsOf(pane.diskPath, word);
        if (candidates.length !== 1) {
            pane.notify(candidates.length === 0
                ? "Sin definición conocida para «" + word + "»"
                : "«" + word + "» es ambiguo — ve primero a la definición que quieres (F12) y pide esto desde ahí");
            return;
        }
        var results = app.possibleMethodUses(candidates[0].path, word);
        if (results.length === 0) {
            pane.notify("Sin usos posibles de «" + word + "» — ni siquiera con la heurística");
            return;
        }
        var marked = results.map(function(r) {
            return { path: r.path, line: r.line, text: r.text,
                     badge: r.isDefinition ? "◆" : "?",
                     badgeColor: r.isDefinition ? theme.accent : theme.ink_dim };
        });
        pane.resultsReady("¿Posibles usos de «" + word + "»?  (" + results.length + ")", marked,
                          "Conjetura, no un hecho verificado: puede fallar con una variable "
                          + "reasignada, una subclase, u otra clase con un método igual que "
                          + "también se construya en el mismo archivo.");
    }

    // ── renombrar símbolo (F2) ──────────────────────────────────────────────
    // Sólo pide abrir el diálogo con la palabra: el diálogo mismo (en
    // `CodeEditor.qml`, que es quien tiene sitio para un `Dialog` de
    // verdad) es quien llama a `renamePreview`/`applyRename` con
    // `pane.path` como el archivo desde el que se pidió.
    function renameSymbol(pos) {
        var word = pane._wordNear(pos);
        if (word) pane.renameRequested(pane.diskPath, word);
    }

    // ── la llave que hace pareja con la que está junto al cursor ──────────
    // Deliberadamente un escaneo simple del texto, sin distinguir si una
    // llave vive dentro de una cadena o un comentario: el 99 % de las
    // veces que se usa esto es sobre código de verdad, y el escaneo
    // simple ya acierta ahí.
    readonly property string _open: "([{"
    readonly property string _close: ")]}"
    readonly property string _quoteChars: "\"'`"
    //: Lo que mete Tab y lo que suma una línea nueva tras abrir un bloque: una tabulación o los
    //: espacios de este archivo (ver `indentStyle`).
    readonly property string _indentUnit: pane.indentStyle === "tabs" ? "\t" : new Array(pane.indentWidth + 1).join(" ")
    //: Con `EditorTools`, que lee un bloque: leer `editor.text` aquí costaba ~150 ms por tecla
    //: en archivos grandes (el enlace se evalúa en plena pulsación). `length`: borrar con Supr.
    property int cursorBracket: { editor.length; return tools.bracketNear(editor.cursorPosition, _open + _close); }
    property int matchedBracket: { editor.length; return cursorBracket >= 0 ? tools.matchBracket(cursorBracket, _open, _close) : -1; }

    // Enlace declarativo, no `TextEdit.onCursorPositionChanged` —igual que
    // `cursorBracket`, un renglón más arriba, que sí se refresca en cada
    // movimiento del cursor por este mismo camino—: por la razón que sea,
    // el handler de señal directo del `TextEdit` no llegaba a dispararse.
    // Sin guion bajo delante a propósito: un nombre que empieza por `_`
    // no genera de forma fiable su `onXxxChanged` —ahí es donde estaba
    // el problema de verdad—.
    property int completionCursorWatch: editor.cursorPosition
    onCompletionCursorWatchChanged: {
        pane._cursorMoved();
        pane._movido = true;
        trasCambioTimer.restart();
        firmaTimer.restart();
    }
    //: La lista sólo se abre al escribir o borrar: con Fin o un clic al final de una
    //: palabra salía sola y se quedaba con Abajo e Intro (no bajaba ni partía la línea).
    property bool _escrito: false
    property bool _movido: false
    function _trasCambio() {
        if (pane._escrito && pane._movido) pane._updateCompletion();
        else pane._hideCompletion();
        pane._escrito = false;
        pane._movido = false;
    }
    //: Un temporizador de la pestaña y no `Qt.callLater`: cerrada justo después de teclear,
    //: el `callLater` pendiente corría sobre la pestaña ya destruida («is not a function»).
    Timer {
        id: trasCambioTimer
        interval: 0
        onTriggered: pane._trasCambio()
    }

    // ── comodidad al escribir: sangría automática, pares que se cierran
    // solos, mover/duplicar/comentar línea ── Toda esta aritmética de
    // posiciones se probó aparte, con Node, antes de tocar este archivo
    // —no hay forma de comprobarla en caliente aquí—: el prototipo y sus
    // pruebas quedaron fuera del proyecto, en el scratchpad de la sesión
    // que lo escribió, pero el porqué de cada rareza (como el `lastChar
    // === ""` de `_handleNewline`) se queda aquí, en el sitio que
    // importa.

    // Los límites de la línea que contiene `pos` —para sangrar al pulsar
    // Intro y para Inicio inteligente—. Distinto de `_linesInRange`, más
    // abajo: ésa opera sobre un TRAMO (una selección de varias líneas),
    // ésta sobre una sola posición.
    //: Todo por bloques (`EditorTools`): `editor.text` copiaba el archivo entero en cada Intro,
    //: Retroceso o paréntesis (2–4 copias por tecla: en un archivo grande, la tecla se trababa).
    function _lineBounds(pos) { return tools.limitesDeLinea(pos); }
    function _car(pos) { return pos >= 0 && pos < editor.length ? tools.texto(pos, pos + 1) : ""; }

    function _indentOf(lineText) {
        var m = lineText.match(/^[ \t]*/);
        return m ? m[0] : "";
    }

    // Todas las líneas COMPLETAS que toca el tramo [start,end) —para
    // indentar, comentar, duplicar o mover un bloque—. Si `end` cae justo
    // al principio de una línea (se arrastró la selección hasta el borde
    // izquierdo de la siguiente sin coger ni un carácter suyo), esa línea
    // se deja fuera: es lo que espera cualquiera que haya seleccionado
    // "hasta el principio de la de abajo" sin querer tocarla también.
    function _linesInRange(start, end) { return tools.lineasDeTramo(start, end); }

    // ── Tab/Mayús+Tab con selección: indentar/desindentar el bloque ───────
    function indentBlock() {
        var hasSel = editor.selectionStart !== editor.selectionEnd;
        var origPos = editor.cursorPosition;
        var range = pane._linesInRange(hasSel ? editor.selectionStart : origPos,
                                        hasSel ? editor.selectionEnd : origPos);
        var slice = tools.texto(range.start, range.end);
        var out = slice.split("\n").map(function(l) { return pane._indentUnit + l; }).join("\n");
        editor.remove(range.start, range.end);
        editor.insert(range.start, out);
        if (hasSel) editor.select(range.start, range.start + out.length);
        else editor.cursorPosition = origPos + pane._indentUnit.length;
    }

    function outdentBlock() {
        var hasSel = editor.selectionStart !== editor.selectionEnd;
        var origPos = editor.cursorPosition;
        var range = pane._linesInRange(hasSel ? editor.selectionStart : origPos,
                                        hasSel ? editor.selectionEnd : origPos);
        var slice = tools.texto(range.start, range.end);
        var lines = slice.split("\n");
        var cutFirst = 0;
        var quitar = new RegExp("^(?: {1," + pane.indentWidth + "}|\\t)");
        var out = lines.map(function(l, i) {
            var m = l.match(quitar);
            var cut = m ? m[0].length : 0;
            if (i === 0) cutFirst = cut;
            return l.slice(cut);
        }).join("\n");
        editor.remove(range.start, range.end);
        editor.insert(range.start, out);
        if (hasSel) editor.select(range.start, range.start + out.length);
        else editor.cursorPosition = Math.max(range.start, origPos - cutFirst);
    }

    // ── duplicar línea (Ctrl+D) ─────────────────────────────────────────
    function duplicateLine() {
        var hasSel = editor.selectionStart !== editor.selectionEnd;
        var origPos = editor.cursorPosition;
        var range = pane._linesInRange(hasSel ? editor.selectionStart : origPos,
                                        hasSel ? editor.selectionEnd : origPos);
        var block = tools.texto(range.start, range.end);
        editor.insert(range.end, "\n" + block);
        var shift = block.length + 1;
        if (hasSel) editor.select(range.start + shift, range.start + shift + block.length);
        else editor.cursorPosition = origPos + shift;
    }

    // ── mover línea arriba/abajo (Alt+↑/↓) ──────────────────────────────
    function _swapLines(dir) {
        var hasSel = editor.selectionStart !== editor.selectionEnd;
        var pos = editor.cursorPosition;
        var range = pane._linesInRange(hasSel ? editor.selectionStart : pos,
                                        hasSel ? editor.selectionEnd : pos);
        if (dir < 0) {
            if (range.start === 0) return;                  // ya está arriba del todo
            var prevStart = tools.limitesDeLinea(range.start - 1).start;
            var block = tools.texto(range.start, range.end);
            var prevLine = tools.texto(prevStart, range.start - 1);
            editor.remove(prevStart, range.end);
            editor.insert(prevStart, block + "\n" + prevLine);
            if (hasSel) editor.select(prevStart, prevStart + block.length);
            else editor.cursorPosition = pos + (prevStart - range.start);
        } else {
            // `range.end + 1 >= length` cubre DOS casos a la vez: ya es la
            // última línea, o la "línea siguiente" no es más que el final
            // del archivo tras un salto ya al final — no hay nada de
            // verdad que intercambiar en ninguno de los dos.
            if (range.end + 1 >= editor.length) return;
            var nextEnd = tools.limitesDeLinea(range.end + 1).end;
            var block2 = tools.texto(range.start, range.end);
            var nextLine = tools.texto(range.end + 1, nextEnd);
            editor.remove(range.start, nextEnd);
            editor.insert(range.start, nextLine + "\n" + block2);
            var shift2 = nextLine.length + 1;
            if (hasSel) editor.select(range.start + shift2, range.start + shift2 + block2.length);
            else editor.cursorPosition = pos + shift2;
        }
    }
    function moveLineUp() { pane._swapLines(-1); }
    function moveLineDown() { pane._swapLines(1); }

    // ── comentar/descomentar (Ctrl+/) ───────────────────────────────────
    // El token —"//", "#"...— sale de `LanguageSpec.line_comment`, el
    // mismo dato que ya decide todo lo demás por lenguaje: no una tabla
    // nueva en QML que se puede desalinear de la de verdad.
    property string _lineCommentToken: ""
    property string _lineCommentForLang: ""
    function _ensureCommentToken() {
        if (pane._lineCommentForLang !== pane.language) {
            pane._lineCommentForLang = pane.language;
            pane._lineCommentToken = pane.language ? app.lineCommentFor(pane.language) : "";
        }
    }

    function toggleComment() {
        pane._ensureCommentToken();
        var token = pane._lineCommentToken;
        if (!token) return;
        var hasSel = editor.selectionStart !== editor.selectionEnd;
        var origPos = editor.cursorPosition;
        var range = pane._linesInRange(hasSel ? editor.selectionStart : origPos,
                                        hasSel ? editor.selectionEnd : origPos);
        var slice = tools.texto(range.start, range.end);
        var lines = slice.split("\n");
        var prefix = token + " ";
        var nonBlank = lines.filter(function(l) { return l.trim().length > 0; });
        var allCommented = nonBlank.length > 0 && nonBlank.every(function(l) {
            return l.trim().indexOf(token) === 0;
        });

        var out;
        if (allCommented) {
            out = lines.map(function(l) {
                var idx = l.indexOf(token);
                if (idx < 0) return l;
                var rest = l.slice(idx + token.length);
                if (rest.charAt(0) === " ") rest = rest.slice(1);
                return l.slice(0, idx) + rest;
            }).join("\n");
        } else {
            out = lines.map(function(l) {
                if (l.trim().length === 0) return l;
                var indent = pane._indentOf(l);
                return indent + prefix + l.slice(indent.length);
            }).join("\n");
        }

        editor.remove(range.start, range.end);
        editor.insert(range.start, out);
        if (hasSel) editor.select(range.start, range.start + out.length);
        else editor.cursorPosition = Math.max(range.start, origPos + (out.length - slice.length));
    }

    // ── pares que se cierran solos: ( [ { " ' ` ─────────────────────────
    function _closerFor(ch) {
        var idx = pane._open.indexOf(ch);
        if (idx >= 0) return pane._close.charAt(idx);
        if (pane._quoteChars.indexOf(ch) >= 0) return ch;
        return "";
    }

    function _handleAutoPair(ch) {
        var hasSelection = editor.selectionStart !== editor.selectionEnd;
        var closer = pane._closerFor(ch);

        // Selección activa + carácter de apertura: envuelve la selección
        // entera («foo» → «(foo)»), no la sustituye — el gesto que
        // cualquiera espera al escribir un paréntesis o una comilla con
        // algo seleccionado.
        if (hasSelection && closer !== "") {
            var start = editor.selectionStart, end = editor.selectionEnd;
            var selected = tools.texto(start, end);
            editor.remove(start, end);
            editor.insert(start, ch + selected + closer);
            editor.select(start + 1, start + 1 + selected.length);
            return true;
        }
        if (hasSelection) return false;

        var pos = editor.cursorPosition;
        var before = pane._car(pos - 1);
        var after = pane._car(pos);
        var isWord = /[A-Za-z0-9_]/;

        // Escribir el cierre justo delante del que ya se auto-insertó:
        // pasa por encima en vez de duplicarlo.
        if ((pane._quoteChars.indexOf(ch) >= 0 || pane._close.indexOf(ch) >= 0) && after === ch) {
            editor.cursorPosition = pos + 1;
            return true;
        }
        if (closer === "") return false;              // un cierre suelto sin pareja: nada especial
        if (isWord.test(after)) return false;          // justo delante de una palabra: no envolver a medias
        if (pane._quoteChars.indexOf(ch) >= 0 && isWord.test(before)) return false;  // apóstrofo tras palabra

        editor.insert(pos, ch + closer);
        editor.cursorPosition = pos + 1;
        return true;
    }

    function _handlePairBackspace() {
        if (editor.selectionStart !== editor.selectionEnd) return false;
        var pos = editor.cursorPosition;
        if (pos <= 0 || pos >= editor.length) return false;
        var before = pane._car(pos - 1);
        var after = pane._car(pos);
        var oi = pane._open.indexOf(before);
        var isBracketPair = oi >= 0 && pane._close.charAt(oi) === after;
        var isQuotePair = pane._quoteChars.indexOf(before) >= 0 && after === before;
        if (isBracketPair || isQuotePair) {
            editor.remove(pos - 1, pos + 1);
            // Explícito y no fiado de dónde deja el cursor `remove()` por
            // su cuenta —mismo criterio que el resto de estas funciones—.
            editor.cursorPosition = pos - 1;
            return true;
        }
        return false;
    }

    // ── Intro: mantiene la sangría, la aumenta tras abrir bloque ────────
    function _handleNewline() {
        var pos = editor.cursorPosition;
        if (editor.selectionStart !== editor.selectionEnd) {
            pos = editor.selectionStart;
            editor.remove(editor.selectionStart, editor.selectionEnd);
        }
        var bounds = pane._lineBounds(pos);
        var before = tools.texto(bounds.start, pos);
        var trimmedBefore = before.replace(/[ \t]+$/, "");
        var indent = pane._indentOf(before);
        var lastChar = trimmedBefore.charAt(trimmedBefore.length - 1);
        var afterChar = pane._car(pos);

        // `"abc".indexOf("")` da 0 en JS —una cadena vacía "encaja" en
        // cualquier posición—, así que sin el `lastChar === ""` de
        // delante, el cursor al principio de una línea (nada antes que
        // recortar) se leía como si estuviera detrás de un `(` y añadía
        // sangría de más sin que nadie hubiera abierto nada.
        var openIdx = lastChar === "" ? -1 : pane._open.indexOf(lastChar);
        var closesRightHere = openIdx >= 0 && pane._close.charAt(openIdx) === afterChar;
        var opensBlock = openIdx >= 0 || (pane.language === "Python" && lastChar === ":");

        if (closesRightHere) {
            // `{|}` recién autocerrado: parte en tres líneas, con el
            // cierre dedentado a como estaba la línea de arriba.
            var inner = indent + pane._indentUnit;
            editor.insert(pos, "\n" + inner + "\n" + indent);
            editor.cursorPosition = pos + 1 + inner.length;
            return;
        }
        var nextIndent = opensBlock ? indent + pane._indentUnit : indent;
        editor.insert(pos, "\n" + nextIndent);
        editor.cursorPosition = pos + 1 + nextIndent.length;
    }

    // ── Inicio inteligente: primero al primer carácter no en blanco,
    // otra vez a la columna 0 ──────────────────────────────────────────
    function _smartHome(extend) {
        var pos = editor.cursorPosition;
        var bounds = pane._lineBounds(pos);
        var line = tools.texto(bounds.start, bounds.end);
        var firstNonBlank = bounds.start + pane._indentOf(line).length;
        var target = pos === firstNonBlank ? bounds.start : firstNonBlank;
        if (extend) editor.moveCursorSelection(target, TextEdit.SelectCharacters);
        else editor.cursorPosition = target;
    }

    // ── buscar y reemplazar dentro del archivo (Ctrl+F) ─────────────────
    // Aparte del buscador de proyecto (Ctrl+Mayús+F, `CodeEditor.qml`):
    // ése busca en TODOS los archivos y no toca el cursor; esto busca en
    // ÉSTE, con la barra flotando encima del propio editor.
    property bool findVisible: false
    property string findQuery: ""
    //: Lo lee `_recomputeFindMatches` desde siempre; hasta ahora NADIE lo
    //: escribía —ni un botón, ni un atajo—, así que buscar era siempre
    //: insensible a mayúsculas y este interruptor era una promesa muerta.
    //: Ahora lo cambia el botón «Aa» de la barra de búsqueda.
    property bool findCaseSensitive: false
    property var _findPositions: []
    property int findCurrent: -1

    function openFind() {
        var sel = editor.selectedText;
        if (sel && sel.indexOf("\n") < 0) pane.findQuery = sel;
        pane.findVisible = true;
        pane._recomputeFindMatches();
    }
    function closeFind() {
        pane.findVisible = false;
        editor.forceActiveFocus();
    }

    function _recomputeFindMatches() {
        var positions = [];
        var q = pane.findQuery;
        if (q.length > 0) positions = tools.posicionesDe(q, pane.findCaseSensitive);
        pane._findPositions = positions;
        if (positions.length === 0) { pane.findCurrent = -1; return; }
        // Se queda en la coincidencia más cercana a donde ya estaba el
        // cursor, no siempre en la primera del archivo — así teclear una
        // letra más de la búsqueda no manda la vista al principio cada vez.
        var pos = editor.cursorPosition;
        var next = -1;
        for (var i = 0; i < positions.length; i++) {
            if (positions[i] >= pos) { next = i; break; }
        }
        pane.findCurrent = next >= 0 ? next : 0;
        pane._selectCurrentMatch();
    }

    function _selectCurrentMatch() {
        if (pane.findCurrent < 0 || pane.findCurrent >= pane._findPositions.length) return;
        var start = pane._findPositions[pane.findCurrent];
        var end = start + pane.findQuery.length;
        editor.select(start, end);
        var rect = editor.positionToRectangle(start);
        body.contentY = Math.max(0, Math.min(body.contentHeight - body.height,
                                              rect.y - body.height / 2));
    }

    function findNext() {
        if (pane._findPositions.length === 0) return;
        pane.findCurrent = (pane.findCurrent + 1) % pane._findPositions.length;
        pane._selectCurrentMatch();
    }
    function findPrevious() {
        if (pane._findPositions.length === 0) return;
        pane.findCurrent = (pane.findCurrent - 1 + pane._findPositions.length) % pane._findPositions.length;
        pane._selectCurrentMatch();
    }
    function replaceCurrent(withText) {
        if (pane.findCurrent < 0) return;
        var start = pane._findPositions[pane.findCurrent];
        editor.remove(start, start + pane.findQuery.length);
        editor.insert(start, withText);
        editor.cursorPosition = start + withText.length;
        pane._recomputeFindMatches();
    }
    function replaceAll(withText) {
        if (pane._findPositions.length === 0 || pane.findQuery.length === 0) return;
        // De atrás hacia adelante: reemplazar desde el principio movería
        // las posiciones de las coincidencias que quedan por delante, y
        // la lista ya calculada dejaría de valer a la segunda vuelta.
        for (var i = pane._findPositions.length - 1; i >= 0; i--) {
            var start = pane._findPositions[i];
            editor.remove(start, start + pane.findQuery.length);
            editor.insert(start, withText);
        }
        pane._recomputeFindMatches();
    }

    // ── autocompletado local: palabras, símbolos, palabras clave y
    // estructuras ── Nada de esto sale de la máquina, ni una llamada a
    // ningún servicio: cuatro fuentes propias, por este orden de
    // prioridad —lo más concreto primero—: 1) estructuras del lenguaje,
    // una plantilla entera («def» → el esqueleto de una función); 2)
    // símbolos del proyecto indexado, si lo hay —mismo buscador que ya
    // usa la pestaña «Dentro», en blanco sin proyecto detrás—; 3)
    // palabras clave del lenguaje —las mismas que ya usa el resaltado de
    // sintaxis—; 4) palabras que ya aparecen en este archivo. Tab acepta
    // la marcada (las flechas mueven cuál); Escape la descarta.
    readonly property var _snippetsByLanguage: ({
        "Python": [
            { trigger: "def", label: "función", body: "def nombre(args):\n    ▮" },
            { trigger: "class", label: "clase", body: "class Nombre:\n    def __init__(self):\n        ▮" },
            { trigger: "for", label: "bucle for", body: "for elemento in iterable:\n    ▮" },
            { trigger: "if", label: "condicional", body: "if condicion:\n    ▮" },
        ],
        "C/C++": [
            { trigger: "struct", label: "estructura", body: "struct Nombre {\n    ▮\n};" },
            { trigger: "class", label: "clase", body: "class Nombre {\npublic:\n    Nombre() {\n        ▮\n    }\n};" },
            { trigger: "for", label: "bucle for", body: "for (int i = 0; i < n; i++) {\n    ▮\n}" },
            { trigger: "if", label: "condicional", body: "if (condicion) {\n    ▮\n}" },
        ],
        "C#": [
            { trigger: "class", label: "clase", body: "class Nombre {\n    ▮\n}" },
            { trigger: "void", label: "método", body: "void Nombre() {\n    ▮\n}" },
            { trigger: "for", label: "bucle for", body: "for (int i = 0; i < n; i++) {\n    ▮\n}" },
            { trigger: "if", label: "condicional", body: "if (condicion) {\n    ▮\n}" },
        ],
        "JavaScript/TypeScript": [
            { trigger: "function", label: "función", body: "function nombre(args) {\n    ▮\n}" },
            { trigger: "class", label: "clase", body: "class Nombre {\n    constructor() {\n        ▮\n    }\n}" },
            { trigger: "for", label: "bucle for", body: "for (let i = 0; i < length; i++) {\n    ▮\n}" },
            { trigger: "if", label: "condicional", body: "if (condicion) {\n    ▮\n}" },
        ],
        "Java/Kotlin": [
            { trigger: "class", label: "clase", body: "class Nombre {\n    ▮\n}" },
            { trigger: "void", label: "método", body: "void nombre() {\n    ▮\n}" },
            { trigger: "for", label: "bucle for", body: "for (int i = 0; i < n; i++) {\n    ▮\n}" },
            { trigger: "if", label: "condicional", body: "if (condicion) {\n    ▮\n}" },
        ],
        "Go": [
            { trigger: "func", label: "función", body: "func nombre() {\n    ▮\n}" },
            { trigger: "struct", label: "estructura", body: "type Nombre struct {\n    ▮\n}" },
            { trigger: "for", label: "bucle for", body: "for i := 0; i < n; i++ {\n    ▮\n}" },
            { trigger: "if", label: "condicional", body: "if condicion {\n    ▮\n}" },
        ],
        "Rust": [
            { trigger: "fn", label: "función", body: "fn nombre() {\n    ▮\n}" },
            { trigger: "struct", label: "estructura", body: "struct Nombre {\n    ▮\n}" },
            { trigger: "for", label: "bucle for", body: "for elemento in iterable {\n    ▮\n}" },
            { trigger: "if", label: "condicional", body: "if condicion {\n    ▮\n}" },
        ],
        "Swift": [
            { trigger: "func", label: "función", body: "func nombre() {\n    ▮\n}" },
            { trigger: "class", label: "clase", body: "class Nombre {\n    ▮\n}" },
            { trigger: "for", label: "bucle for", body: "for elemento in iterable {\n    ▮\n}" },
            { trigger: "if", label: "condicional", body: "if condicion {\n    ▮\n}" },
        ],
        "Dart": [
            { trigger: "class", label: "clase", body: "class Nombre {\n    ▮\n}" },
            { trigger: "void", label: "método", body: "void nombre() {\n    ▮\n}" },
            { trigger: "for", label: "bucle for", body: "for (int i = 0; i < n; i++) {\n    ▮\n}" },
            { trigger: "if", label: "condicional", body: "if (condicion) {\n    ▮\n}" },
        ],
        "PHP": [
            { trigger: "function", label: "función", body: "function nombre() {\n    ▮\n}" },
            { trigger: "class", label: "clase", body: "class Nombre {\n    ▮\n}" },
            { trigger: "for", label: "bucle for", body: "for ($i = 0; $i < $n; $i++) {\n    ▮\n}" },
            { trigger: "if", label: "condicional", body: "if (condicion) {\n    ▮\n}" },
        ],
        "Ruby": [
            { trigger: "def", label: "método", body: "def nombre\n  ▮\nend" },
            { trigger: "class", label: "clase", body: "class Nombre\n  def initialize\n    ▮\n  end\nend" },
            { trigger: "for", label: "bucle for", body: "for elemento in iterable\n  ▮\nend" },
            { trigger: "if", label: "condicional", body: "if condicion\n  ▮\nend" },
        ],
    })

    readonly property string _cursorMarker: "▮"
    readonly property int _minWordLength: 2
    readonly property int _maxCandidates: 24
    //: Lo que se está completando: la palabra, lo de aquí (al momento) y lo del proyecto (llega del
    //: proceso aparte unos ms después y se mezcla). `_localesCompletar` null = lista cerrada.
    property string _prefijoCompletar: ""
    property int _inicioCompletar: -1
    property var _localesCompletar: null
    property var _proyectoCompletar: []
    property bool _justAccepted: false
    // La lista de palabras clave de un lenguaje no cambia mientras se
    // edita: cruzar a Python a pedir la misma tabla en cada tecla es
    // trabajo repetido de balde, así que se guarda aquí la primera vez.
    property var _keywordCache: ({})

    //: Leyendo sólo la línea (`EditorTools`): con `editor.text` cada tecla convertía el archivo entero.
    function _wordStart(pos) { return tools.wordStart(pos); }

    // La otra mitad de `_wordStart`: desde `pos`, cuánto sigue la palabra
    // hacia adelante. Junta las dos para sacar la palabra ENTERA bajo un
    // clic o el cursor, caiga donde caiga dentro de ella —`_wordStart` sólo
    // mira hacia atrás, que es lo único que necesitaba el autocompletado—.
    function _wordEnd(pos) { return tools.wordEnd(pos); }
    function _wordAt(pos) {
        var start = pane._wordStart(pos);
        var end = pane._wordEnd(pos);
        return start < end ? tools.texto(start, end) : "";
    }

    function _keywordsFor(language) {
        if (!(language in pane._keywordCache)) {
            pane._keywordCache[language] = app.keywordsForLanguage(language);
        }
        return pane._keywordCache[language];
    }

    //: Como `explorar.puntuar` (Python): exacto > empieza por > contiene (mejor tras «_» o en una
    //: mayúscula) > sus letras en orden («gtv» → getTotalValue). [puntos, marcas] o null.
    function _frontera(t, i) {
        if (i === 0) return true;
        var a = t.charCodeAt(i - 1), b = t.charCodeAt(i);
        var aDig = a >= 48 && a <= 57, bDig = b >= 48 && b <= 57;
        var aLetra = aDig || (a >= 65 && a <= 90) || (a >= 97 && a <= 122);
        return !aLetra || (b >= 65 && b <= 90 && a >= 97 && a <= 122) || aDig !== bDig;
    }
    function _puntuar(q, texto) {
        var n = texto.toLowerCase();
        if (n === q) return [10000, [[0, texto.length]]];
        if (n.indexOf(q) === 0) return [8000 - n.length, [[0, q.length]]];
        var i = n.indexOf(q);
        if (i >= 0) return [(pane._frontera(texto, i) ? 6500 : 5000) - i - n.length, [[i, i + q.length]]];
        if (q.length < 2) return null;
        var marcas = [], desde = 0, saltos = 0, fronteras = 0;
        for (var k = 0; k < q.length; k++) {
            var j = n.indexOf(q.charAt(k), desde);
            if (j < 0) return null;
            for (var f = j; f >= 0; f = n.indexOf(q.charAt(k), f + 1)) {
                if (pane._frontera(texto, f)) { j = f; break; }
            }
            saltos += j - desde;
            if (pane._frontera(texto, j)) fronteras++;
            if (marcas.length && marcas[marcas.length - 1][1] === j) marcas[marcas.length - 1][1] = j + 1;
            else marcas.push([j, j + 1]);
            desde = j + 1;
        }
        if (fronteras * 2 < q.length && saltos > texto.length / 2) return null;
        return [3000 + fronteras * 60 - saltos * 4 - n.length, marcas];
    }

    //: Lo de aquí, al momento: plantillas, palabras clave y palabras del archivo (también por
    //: iniciales). Los nombres del proyecto llegan del proceso aparte (ver `_mostrarCandidatos`).
    function _computeCandidates(word) {
        var q = word.toLowerCase(), out = [];
        var snips = pane._snippetsByLanguage[pane.language] || [];
        for (var s = 0; s < snips.length; s++) {
            var snip = snips[s];
            if (snip.trigger.toLowerCase().indexOf(q) === 0)
                out.push({ text: snip.trigger, insert: snip.body, kind: "snippet", detalle: snip.label,
                           puntos: 8200 - snip.trigger.length, marcas: [[0, q.length]] });
        }
        var kw = pane._keywordsFor(pane.language);
        for (var k = 0; k < kw.length; k++) {
            if (kw[k] === word) continue;
            var r = pane._puntuar(q, kw[k]);
            if (r) out.push({ text: kw[k], insert: kw[k], kind: "keyword", detalle: "palabra clave",
                              puntos: r[0] + 150, marcas: r[1] });
        }
        var pal = tools.palabrasParecidas(word, 30);
        for (var w = 0; w < pal.length; w++)
            out.push({ text: pal[w].texto, insert: pal[w].texto, kind: "word", detalle: "en el archivo",
                       puntos: pal[w].puntos, marcas: pal[w].marcas });
        return out;
    }

    //: Junta lo de aquí y lo del proyecto, uno por nombre (gana el que más dice: el del proyecto
    //: trae tipo, firma y archivo), del que mejor casa al que peor.
    function _mostrarCandidatos() {
        var q = pane._prefijoCompletar.toLowerCase(), lista = [], donde = {};
        function meter(c) {
            if (c.text === pane._prefijoCompletar && c.kind !== "snippet") return;
            var i = donde[c.text];
            if (i === undefined) { donde[c.text] = lista.length; lista.push(c); return; }
            var antes = lista[i];
            if (c.kind === "symbol" && antes.kind !== "snippet") {
                c.puntos = Math.max(c.puntos, antes.puntos);
                lista[i] = c;
            } else if (c.puntos > antes.puntos && antes.kind !== "symbol") {
                lista[i] = c;
            }
        }
        (pane._localesCompletar || []).forEach(meter);
        var proyecto = pane._proyectoCompletar || [];
        for (var i = 0; i < proyecto.length; i++) {
            var p = proyecto[i], r = pane._puntuar(q, p.texto);
            if (!r) continue;
            meter({ text: p.texto, insert: p.texto, kind: "symbol", tipo: p.tipo, letra: p.letra,
                    detalle: p.rel.split("/").pop() + (p.veces > 1 ? "  +" + (p.veces - 1) : ""),
                    firma: p.firma, doc: p.doc, puntos: r[0] + 300 + (30 - Math.min(30, i)) * 4, marcas: r[1] });
        }
        lista.sort(function(a, b) { return b.puntos - a.puntos || a.text.length - b.text.length; });
        if (lista.length > pane._maxCandidates) lista = lista.slice(0, pane._maxCandidates);
        if (lista.length === 0) { pane._hideCompletion(); return; }
        var elegido = completionPopup.visible && completionPopup.candidates.length
                      ? completionPopup.candidates[completionPopup.selectedIndex].text : "";
        completionPopup.candidates = lista;
        var sigue = -1;
        for (var k = 0; elegido && k < lista.length; k++) if (lista[k].text === elegido) { sigue = k; break; }
        completionPopup.selectedIndex = sigue >= 0 && pane._proyectoCompletar.length ? sigue : 0;
        pane._showCompletionAt(pane._inicioCompletar);
    }

    function _updateCompletion(forzar) {
        // Programado por `_acceptCompletion()` mismo: sin esto, el cursor
        // que ella misma deja justo detrás de lo insertado volvería a abrir
        // una lista para esa misma palabra nada más cerrarse la anterior.
        if (pane._justAccepted) { pane._justAccepted = false; return; }
        if (pane.extraCursors.length > 0) { pane._hideCompletion(); return; }
        var pos = editor.cursorPosition;
        var wordStart = pane._wordStart(pos);
        var word = tools.texto(wordStart, pos);
        if (word.length < (forzar ? 1 : pane._minWordLength) || /^[0-9]/.test(word)) { pane._hideCompletion(); return; }
        if (word !== pane._prefijoCompletar) pane._proyectoCompletar = (pane._proyectoCompletar || []).filter(function(p) {
            return pane._puntuar(word.toLowerCase(), p.texto) !== null;
        });
        pane._prefijoCompletar = word;
        pane._inicioCompletar = wordStart;
        pane._localesCompletar = pane._computeCandidates(word);
        if (pane.motor && pane.raizCodigo) {
            pane._pedidoCompletar = pane.motor.completar(pane.raizCodigo, pane.diskPath, word);
            completarEspera.restart();
        } else {
            pane._mostrarCandidatos();
        }
    }
    //: Si el proceso aparte tarda (está leyendo la carpeta), se enseña lo de aquí sin esperarle.
    Timer {
        id: completarEspera
        interval: 25
        onTriggered: if (pane._localesCompletar !== null) pane._mostrarCandidatos()
    }

    function _hideCompletion() {
        completarEspera.stop();
        pane._localesCompletar = null;
        pane._proyectoCompletar = [];
        pane._prefijoCompletar = "";
        if (completionPopup.candidates.length > 0) completionPopup.candidates = [];
        completionPopup.visible = false;
    }

    function _showCompletionAt(wordStart) {
        var rect = editor.positionToRectangle(wordStart);
        var belowY = body.y + rect.y - body.contentY + rect.height + 4;
        var fitsBelow = belowY + completionPopup.height <= pane.height;
        completionPopup.x = Math.max(0, Math.min(
            body.x + rect.x - body.contentX - 26, pane.width - completionPopup.width - 4));
        completionPopup.y = fitsBelow
            ? belowY
            : Math.max(0, body.y + rect.y - body.contentY - completionPopup.height - 4);
        completionPopup.visible = true;
    }

    function _acceptCompletion() {
        if (completionPopup.candidates.length === 0) return;
        var candidate = completionPopup.candidates[completionPopup.selectedIndex];
        var wordStart = pane._wordStart(editor.cursorPosition);
        pane._justAccepted = true;
        editor.remove(wordStart, editor.cursorPosition);
        editor.cursorPosition = wordStart;
        if (candidate.kind === "snippet") {
            pane._insertSnippet(wordStart, candidate.insert);
        } else {
            editor.insert(wordStart, candidate.insert);
            editor.cursorPosition = wordStart + candidate.insert.length;
        }
        pane._hideCompletion();
        editor.forceActiveFocus();
    }

    // La sangría de la línea donde se inserta se repite en cada línea
    // siguiente de la plantilla —si no, un «for» insertado dentro de una
    // función de dos niveles saldría pegado al margen izquierdo, no
    // dentro de ella—. El marcador de cursor se busca y se quita después
    // de sangrar, nunca antes: es un carácter más, cuenta para la sangría
    // de su propia línea igual que cualquier otro.
    function _insertSnippet(pos, template) {
        var fullText = editor.text;
        var lineStart = fullText.lastIndexOf("\n", pos - 1) + 1;
        var indent = fullText.substring(lineStart, pos).match(/^[ \t]*/)[0];
        var withIndent = template.split("\n").map(function(line, i) {
            return i === 0 ? line : indent + line;
        }).join("\n");
        var markerIndex = withIndent.indexOf(pane._cursorMarker);
        var clean = markerIndex >= 0
            ? withIndent.slice(0, markerIndex) + withIndent.slice(markerIndex + pane._cursorMarker.length)
            : withIndent;
        editor.insert(pos, clean);
        editor.cursorPosition = pos + (markerIndex >= 0 ? markerIndex : clean.length);
    }

    // ── plegar bloques ──────────────────────────────────────────────────
    // El texto sigue entero en el documento: `EditorTools` (ui/edicion.py)
    // oculta bloques, y aquí se fuerza la maquetación —el TextEdit no se
    // entera solo— y se traduce entre filas de pantalla y líneas.
    property int _hidden: 0
    property int _foldRevision: 0
    readonly property int _filasDesde: Math.max(1, gutter._firstLine - 1)
    //: Las filas del margen: [{row, line, foldable, folded, hidden, end}].
    readonly property var _filas: {
        pane._guidesRevision; pane._foldRevision; editor.lineCount;
        return tools.rows(pane._filasDesde, gutter._visibleLines + 3);
    }

    //: La cabecera cuya flecha tiene el ratón encima: su bloque se ilumina
    //: para ver qué se va a plegar antes de pulsar.
    property int _hoverFold: 0
    readonly property var _hoverRange: {
        pane._foldRevision;
        return pane._hoverFold > 0 ? tools.foldRange(pane._hoverFold) : [];
    }
    readonly property var _plegadas: pane._filas.filter(function(f) { return f.folded; })

    function _remaquetar() {
        // Cambiar el relleno obliga al TextEdit a maquetar de nuevo.
        editor._empuje = editor._empuje ? 0 : 1;
        pane._hidden = tools.hiddenCount();
        pane._foldRevision++;
        guidesTimer.restart();
    }
    function _cursorMoved() {
        if (pane._moviendoCursores) return;
        if (pane.extraCursors.length > 0) pane.extraCursors = [];
        if (pane._hidden > 0 && tools.unfoldAt(editor.cursorPosition)) pane._remaquetar();
    }
    //: Tras plegar, el cursor no puede quedarse dentro de lo escondido.
    function _sacarCursor() {
        var visible = tools.visibleAt(editor.cursorPosition);
        if (visible !== editor.cursorPosition) {
            pane._moviendoCursores = true;
            editor.cursorPosition = visible;
            pane._moviendoCursores = false;
        }
    }
    function toggleFold(line) {
        if (!tools.toggle(line)) return;
        pane._sacarCursor();
        pane._remaquetar();
    }
    function fold() {
        if (tools.fold(pane.currentLine) <= 0) return;
        pane._sacarCursor();
        pane._remaquetar();
    }
    function unfold() { if (tools.unfold(pane.currentLine)) pane._remaquetar(); }

    // ── ejecutar y depurar (lo manda `CodeEditor`, ver `ui/depuracion.py`) ──
    //: Las líneas con punto de parada de este archivo.
    property var breakpoints: []
    readonly property var _bpSet: {
        var s = {};
        for (var i = 0; i < pane.breakpoints.length; i++) s[pane.breakpoints[i]] = true;
        return s;
    }
    //: La línea donde está parado el programa (0 = ninguna) y si es por un error.
    property int lineaEjecucion: 0
    property bool ejecucionError: false
    //: {tipo, mensaje, explicacion, codigo} del error, y las variables de ese momento.
    property var errorEjecucion: null
    property var variablesEjecucion: []
    property bool _burbujaErrorCerrada: false
    //: Colores de verdad para teñir con alfa: el tema los da como texto y `.r` no existe en un texto.
    property color _rojo: theme.danger
    property color _ambar: theme.warning
    onErrorEjecucionChanged: pane._burbujaErrorCerrada = false
    //: Se pide poner o quitar un punto (el panel no guarda la lista: la lleva CODE).
    signal breakpointsEdited(var lines)
    //: Se tocó el texto con un error marcado: la marca ya no vale.
    signal editadoTrasError()

    function toggleBreakpoint(line) {
        var lista = pane.breakpoints.filter(function(n) { return n !== line; });
        if (lista.length === pane.breakpoints.length) lista.push(line);
        pane.breakpointsEdited(lista.sort(function(a, b) { return a - b; }));
    }
    function toggleBreakpointHere() { pane.toggleBreakpoint(pane.currentLine); }

    //: Lleva la vista a una línea sin mover el cursor (la del programa en pausa).
    //: El cursor a la línea y a la vista SIN quitarle el teclado a quien lo tenga (el panel BUSCAR).
    function verLinea(line) {
        if (pane.cargando && line > tools.lineas()) { pane._saltoPendiente = line; return; }
        pane.clearCursors();
        pane.mostrarLinea(line);
        editor.cursorPosition = pane._offsetOfLine(line);
    }
    //: El texto entre dos posiciones (lo elegido, para BUSCAR).
    function textoEntre(desde, hasta) { return hasta > desde ? tools.texto(desde, hasta) : ""; }

    function mostrarLinea(line) {
        pane._olvidarEstado();
        if (pane._hidden > 0 && tools.unfoldAt(pane._offsetOfLine(line))) pane._remaquetar();
        var y = pane._rowTop(pane._rowOf(line));
        if (y < body.contentY + pane.lineHeight || y > body.contentY + body.height - 3 * pane.lineHeight)
            body.contentY = Math.max(0, Math.min(body.contentHeight - body.height, y - body.height / 3));
    }

    // Los puntos de parada siguen a su línea al insertar o borrar líneas encima.
    Connections {
        target: tools
        function onLineasMovidas(desde, delta, alInicio) {
            if (pane.breakpoints.length === 0) return;
            var lista = [], cambio = false;
            for (var i = 0; i < pane.breakpoints.length; i++) {
                var n = pane.breakpoints[i];
                var mueve = alInicio ? n >= desde : n > desde;
                if (delta < 0 && n > desde && n <= desde - delta) { cambio = true; continue; }   // borrada
                if (mueve) { n += delta; cambio = true; }
                if (lista.indexOf(n) < 0) lista.push(n);
            }
            if (cambio) pane.breakpointsEdited(lista);
        }
    }

    //: Las cabeceras (por sangría) que contienen `line`, para la ruta de símbolos.
    function enclosingLines(line) {
        pane._guidesRevision;
        return tools.enclosingHeaders(line);
    }

    //: Teclas que tocan el borde de algo plegado (un solo cursor). Las flechas
    //: lo saltan sin abrirlo, Intro al final de la cabecera crea la línea
    //: DESPUÉS del bloque, y borrar a través del borde lo despliega antes (si
    //: no, el texto se uniría con una línea oculta y desaparecería).
    function _teclaPliegue(event) {
        if (event.modifiers & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier)) return false;
        var pos = editor.cursorPosition, destino = -1;
        var hay = editor.selectionStart !== editor.selectionEnd;
        var extender = (event.modifiers & Qt.ShiftModifier) !== 0;
        var flechas = {};
        flechas[Qt.Key_Right] = "right"; flechas[Qt.Key_Left] = "left";
        flechas[Qt.Key_Up] = "up"; flechas[Qt.Key_Down] = "down";
        if (flechas[event.key] !== undefined && (!hay || extender)) {
            destino = tools.skipFold(pos, flechas[event.key]);
            if (destino < 0) return false;
            if (extender) editor.moveCursorSelection(destino, TextEdit.SelectCharacters);
            else editor.cursorPosition = destino;
            return true;
        }
        if ((event.key === Qt.Key_Return || event.key === Qt.Key_Enter) && !hay) {
            destino = tools.newlineAfterFold(pos);
            if (destino < 0) return false;
            pane._remaquetar();
            editor.cursorPosition = destino;
            return true;
        }
        if (event.key === Qt.Key_Backspace && !hay && pos > 0 && tools.unfoldAt(pos - 1)) pane._remaquetar();
        if (event.key === Qt.Key_Delete && !hay && tools.skipFold(pos, "right") >= 0
                && tools.unfold(pane.currentLine)) pane._remaquetar();
        return false;
    }
    function foldAll() {
        tools.foldAll();
        pane._sacarCursor();
        pane._remaquetar();
    }
    function unfoldAll() {
        if (pane._hidden === 0) return;
        tools.unfoldAll();
        pane._remaquetar();
    }

    // ── varios cursores ─────────────────────────────────────────────────
    // El cursor del TextEdit es el principal y `extraCursors` los demás
    // ({a: ancla, p: posición}). Cada tecla se aplica a todos en un solo
    // paso de deshacer (`EditorTools`); lo que no se sabe repartir entre
    // todos (Ctrl+D, deshacer…) va sólo al principal y los demás se van.
    property var extraCursors: []
    property bool _moviendoCursores: false

    function clearCursors() { if (pane.extraCursors.length > 0) pane.extraCursors = []; }
    function selectedText() { return editor.selectedText; }

    function _primario() {
        var p = editor.cursorPosition;
        var a = editor.selectionStart === editor.selectionEnd ? p
              : (p === editor.selectionStart ? editor.selectionEnd : editor.selectionStart);
        return {a: a, p: p};
    }
    function _todos() { return [pane._primario()].concat(pane.extraCursors); }

    //: Coloca el resultado de una operación: el primero es el principal.
    function _colocar(lista) {
        if (!lista || lista.length === 0) return;
        var principal = lista[0], vistos = {}, extras = [];
        vistos[principal.p] = true;
        for (var i = 1; i < lista.length; i++) {
            if (lista[i].dup || vistos[lista[i].p]) continue;
            vistos[lista[i].p] = true;
            extras.push({a: lista[i].a, p: lista[i].p});
        }
        pane._moviendoCursores = true;
        editor.cursorPosition = principal.a;
        if (principal.a !== principal.p) editor.moveCursorSelection(principal.p, TextEdit.SelectCharacters);
        pane._moviendoCursores = false;
        pane.extraCursors = extras;
    }

    function addCursorAt(pos) {
        var extras = pane.extraCursors.slice();
        for (var i = 0; i < extras.length; i++) {
            if (extras[i].p === pos) {           // Alt+clic sobre uno que ya está: se quita
                extras.splice(i, 1);
                pane.extraCursors = extras;
                return;
            }
        }
        if (pos === editor.cursorPosition) return;
        extras.push(pane._primario());
        pane._moviendoCursores = true;
        editor.cursorPosition = pos;
        pane._moviendoCursores = false;
        pane.extraCursors = extras;
    }

    function addCursorVertical(delta) {
        var todos = pane._todos(), borde = todos[0].p, i;
        for (i = 1; i < todos.length; i++)
            borde = delta < 0 ? Math.min(borde, todos[i].p) : Math.max(borde, todos[i].p);
        var nuevo = tools.vertical(borde, delta);
        if (nuevo === borde) return;
        for (i = 0; i < todos.length; i++) if (todos[i].p === nuevo) return;
        pane.extraCursors = pane.extraCursors.concat([{a: nuevo, p: nuevo}]);
    }

    //: Ctrl+Mayús+L: un cursor en cada aparición de lo seleccionado (o de la palabra).
    function cursorsAtOccurrences() {
        var texto = editor.selectedText;
        if (!texto) {
            var s = pane._wordStart(editor.cursorPosition), e = pane._wordEnd(editor.cursorPosition);
            if (s === e) return;
            pane._moviendoCursores = true;
            editor.select(s, e);
            pane._moviendoCursores = false;
            texto = editor.selectedText;
        }
        if (texto.indexOf("\u2029") >= 0 || texto.indexOf("\n") >= 0) return;   // sólo dentro de una línea
        var lista = tools.occurrences(texto, true), extras = [];
        for (var i = 0; i < lista.length; i++)
            if (lista[i][0] !== editor.selectionStart) extras.push({a: lista[i][0], p: lista[i][1]});
        pane.extraCursors = extras;
        if (extras.length > 0) pane.notify((extras.length + 1) + " cursores");
    }

    //: Ctrl+Alt+D: sin nada elegido, elige la palabra del cursor; con ella elegida, suma un cursor
    //: en la SIGUIENTE aparición (dando la vuelta al llegar al final). Una palabra entera sólo
    //: casa con palabras enteras; un trozo elegido a mano, con cualquier trozo igual.
    function addNextOccurrence() {
        var texto = editor.selectedText;
        if (!texto) {
            var s = pane._wordStart(editor.cursorPosition), e = pane._wordEnd(editor.cursorPosition);
            if (s === e) return;
            pane._moviendoCursores = true;
            editor.select(s, e);
            pane._moviendoCursores = false;
            return;
        }
        if (texto.indexOf(" ") >= 0 || texto.indexOf("\n") >= 0) return;
        var entera = pane._wordStart(editor.selectionStart) === editor.selectionStart
                  && pane._wordEnd(editor.selectionStart) === editor.selectionEnd;
        var lista = tools.occurrences(texto, true).filter(function(m) {
            return !entera || (pane._wordStart(m[0]) === m[0] && pane._wordEnd(m[0]) === m[1]);
        });
        var todos = pane._todos(), tomadas = {}, tope = 0, i;
        for (i = 0; i < todos.length; i++) {
            tomadas[Math.min(todos[i].a, todos[i].p)] = true;
            tope = Math.max(tope, todos[i].a, todos[i].p);
        }
        var elegida = null;
        for (i = 0; i < lista.length && elegida === null; i++)          // desde el último cursor…
            if (lista[i][0] >= tope && !tomadas[lista[i][0]]) elegida = lista[i];
        for (i = 0; i < lista.length && elegida === null; i++)          // …y vuelta al principio
            if (!tomadas[lista[i][0]]) elegida = lista[i];
        if (elegida === null) {
            pane.notify(lista.length > 1 ? "Ya tienes cursor en las " + lista.length + " apariciones"
                                         : "No hay más apariciones");
            return;
        }
        pane.extraCursors = pane.extraCursors.concat([{a: elegida[0], p: elegida[1]}]);
        pane.mostrarLinea(tools.lineaDe(elegida[0]));
        pane.notify((pane.extraCursors.length + 1) + " de " + lista.length + " apariciones");
    }

    // ── selección en columna (Alt+arrastre) ────────────────────────────
    //: Un cursor por fila entre `desde` y `hasta` (coordenadas del texto), cada uno con el tramo
    //: entre las dos x: en píxeles, así una tabulación cuenta lo que ocupa en pantalla. Las filas
    //: que no llegan al borde izquierdo se saltan; si no llega ninguna, uno al final de cada una.
    //: Después, escribir, borrar, copiar y pegar van a todos (ver `_multiTecla`).
    function _filaEn(y) {
        return Math.max(1, Math.min(Math.max(1, editor.lineCount),
                                    Math.floor((y - editor.topPadding + pane._lead) / pane.lineHeight) + 1));
    }
    function _yDeFila(f) { return editor.topPadding + (f - 1) * pane.lineHeight + pane._glyphHeight / 2; }
    function seleccionColumna(desde, hasta) {
        var f0 = pane._filaEn(desde.y), f1 = pane._filaEn(hasta.y);
        var x0 = Math.max(editor.leftPadding, desde.x), x1 = Math.max(editor.leftPadding, hasta.x);
        var izquierda = Math.min(x0, x1), media = ceroMetrics.advanceWidth / 2;
        var filas = [], llegan = 0;
        for (var f = Math.min(f0, f1); f <= Math.max(f0, f1); f++) {
            var y = pane._yDeFila(f);
            var a = editor.positionAt(x0, y), p = editor.positionAt(x1, y);
            var llega = editor.positionToRectangle(Math.min(a, p)).x >= izquierda - media;
            filas.push({a: a, p: p, llega: llega});
            if (llega) llegan++;
        }
        var lista = filas.filter(function(c) { return llegan === 0 || c.llega; });
        if (lista.length === 0) return;
        // El principal, en la fila del ratón: el cursor de la barra de estado es ése.
        if (f1 >= f0) lista.reverse();
        pane._colocar(lista);
    }
    //: Lo que se arrastró hasta ahora: sólo se recalcula si el ratón cambia de fila o de columna.
    property string _firmaColumna: ""
    function _arrastreColumna() {
        var s = columnaDrag.centroid.scenePosition;
        var hasta = capaCursores.mapFromItem(null, s.x, s.y);
        var desde = columnaDrag.centroid.pressPosition;
        // En medias letras y no por la fila del ratón: si ésa es corta, las largas siguen cambiando.
        var firma = [pane._filaEn(hasta.y), Math.floor((hasta.x - editor.leftPadding) / (ceroMetrics.advanceWidth / 2)),
                     Math.round(desde.x), Math.round(desde.y)].join(",");
        if (firma === pane._firmaColumna) return;
        pane._firmaColumna = firma;
        pane.seleccionColumna(desde, hasta);
    }

    //: Una tecla con varios cursores. `true` si se ha encargado de ella.
    function _multiTecla(event) {
        var mods = event.modifiers, k = event.key;
        var ctrl = (mods & Qt.ControlModifier) !== 0, alt = (mods & Qt.AltModifier) !== 0;
        var shift = (mods & Qt.ShiftModifier) !== 0;
        if (k === Qt.Key_Escape) { pane.clearCursors(); return true; }
        var flechas = {};
        flechas[Qt.Key_Left] = "left"; flechas[Qt.Key_Right] = "right"; flechas[Qt.Key_Up] = "up";
        flechas[Qt.Key_Down] = "down"; flechas[Qt.Key_Home] = "home"; flechas[Qt.Key_End] = "end";
        var todos = pane._todos(), hecho = null;
        pane._moviendoCursores = true;
        if ((k === Qt.Key_Backspace || k === Qt.Key_Delete) && !ctrl) {
            hecho = tools.deleteAt(todos, k === Qt.Key_Delete);
        } else if ((k === Qt.Key_Return || k === Qt.Key_Enter) && !ctrl) {
            hecho = tools.newlineEach(todos);
        } else if (k === Qt.Key_Tab && !ctrl) {
            hecho = tools.insertAll(todos, pane._indentUnit);
        } else if (flechas[k] !== undefined && !ctrl && !alt) {
            hecho = tools.moveAll(todos, flechas[k], shift);
        } else if (ctrl && !alt && (k === Qt.Key_C || k === Qt.Key_X)) {
            var orden = todos.slice().sort(function(x, y) { return Math.min(x.a, x.p) - Math.min(y.a, y.p); });
            tools.setClipboardText(orden.map(function(c) {
                return editor.text.substring(Math.min(c.a, c.p), Math.max(c.a, c.p));
            }).join("\n"));
            if (k === Qt.Key_X) hecho = tools.insertAll(todos, "");
            else { pane._moviendoCursores = false; return true; }
        } else if (ctrl && !alt && k === Qt.Key_V) {
            // Tantas líneas como cursores: una para cada uno, de arriba abajo.
            var clip = tools.clipboardText().replace(/\r\n/g, "\n");
            var partes = clip.split("\n");
            if (partes.length === todos.length + 1 && partes[partes.length - 1] === "") partes.pop();
            if (partes.length === todos.length && todos.length > 1) {
                var indices = todos.map(function(c, i) { return i; }).sort(function(x, y) {
                    return Math.min(todos[x].a, todos[x].p) - Math.min(todos[y].a, todos[y].p);
                });
                var textos = [];
                for (var j = 0; j < indices.length; j++) textos[indices[j]] = partes[j];
                hecho = tools.insertEach(todos, textos);
            } else {
                hecho = tools.insertAll(todos, clip);
            }
        } else if (event.text.length > 0 && event.text.charCodeAt(0) >= 32
                   && event.text.charCodeAt(0) !== 127 && (!ctrl || alt)) {
            // Ctrl+Alt con texto es AltGr en un teclado español ([ { @ …).
            hecho = tools.insertAll(todos, event.text);
        }
        pane._moviendoCursores = false;
        if (hecho === null) return false;
        pane._colocar(hecho);
        return true;
    }

    // ── git: lo cambiado desde el último commit ─────────────────────────
    //: [{line, count, kind: added|modified|deleted, old, oldCount, atEnd}]
    property var gitMarks: []
    property bool _gitStale: true
    //: La marca que se está enseñando en la burbuja (o null).
    property var gitPeek: null
    Timer {
        id: gitTimer
        interval: 400
        onTriggered: pane.refreshGit()
    }
    function refreshGit() {
        if (!pane.isActive) { pane._gitStale = true; return; }
        pane._gitStale = false;
        if (pane.untitled || pane.loadError || !pane.path || pane.esImagen) { pane.gitMarks = []; return; }
        // difflib contra HEAD en el proceso aparte: aquí eran cientos de ms en cada pausa.
        if (pane.motor) pane._pedidoMarcas = pane.motor.marcasGit(pane.diskPath, tools);
        else pane.gitMarks = app.gitLineMarks(pane.diskPath, editor.text);
    }
    function _esPeek(m) {
        var v = pane.gitPeek;
        return v !== null && m.line === v.line && m.kind === v.kind && m.count === v.count;
    }
    function revertGitChange(marca) {
        pane.gitPeek = null;
        pane.clearCursors();
        if (pane._hidden > 0) { tools.unfoldAll(); pane._remaquetar(); }
        var pos = tools.revertChange(marca);
        if (pos >= 0) editor.cursorPosition = Math.min(pos, editor.length);
        pane.refreshGit();
        editor.forceActiveFocus();
    }

    //: Los botones de las barras flotantes (buscar, git): más bajos que los de un diálogo.
    component BotonBarra: IconButton {
        implicitHeight: 26
        height: 26
        leftPadding: text ? 9 : 6
        rightPadding: text ? 9 : 6
    }

    FontMetrics {
        id: monoMetrics
        font.family: pane.fontFamily
        font.pixelSize: pane.fontPx
    }
    //: El ancho de un carácter como propiedad que avisa: `advanceWidth("0")` en un
    //: binding no se recalcula al cambiar la fuente o el zoom.
    TextMetrics {
        id: ceroMetrics
        font.family: pane.fontFamily
        font.pixelSize: pane.fontPx
        text: "0"
        // Otra letra u otro zoom: el ancho de la línea más larga cambia con ella.
        onMetricsChanged: pane._recomputeLineOffsets()
    }

    // ── la franja de aviso ───────────────────────────────────────────────
    // Dos cosas que hasta ahora no se veían en ninguna parte.
    //
    // `loadError`/`errorText` existían desde siempre y NADIE los pintaba: un
    // archivo que no es UTF-8 se rechaza —con razón, ver `Bridge.readFile`—,
    // pero lo que se abría era una pestaña vacía sin una palabra de por qué.
    //
    // Y el conflicto de disco, que es la otra forma de perder trabajo: el
    // archivo cambió por fuera y aquí hay cosas sin guardar. Las dos
    // versiones son legítimas, así que el programa no elige — pregunta.
    Rectangle {
        id: aviso
        visible: pane.loadError || pane.diskConflict
        //: Rara y importante: entra con un fundido (190 ms) en vez de saltar; el hueco que
        //: abre es el mismo de siempre (no se anima la altura: movería el código).
        onVisibleChanged: if (visible && theme.reducedMotion !== true) entradaAviso.restart()
        NumberAnimation { id: entradaAviso; target: aviso; property: "opacity"; from: 0; to: 1; duration: theme.normal; easing.type: Easing.OutCubic }
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        height: visible ? 30 : 0
        color: pane.loadError ? Qt.rgba(theme.danger.r, theme.danger.g,
                                        theme.danger.b, 0.14)
                              : Qt.rgba(pane._ambar.r, pane._ambar.g,
                                        pane._ambar.b, 0.14)

        Rectangle {
            anchors.left: parent.left
            width: 2
            height: parent.height
            color: pane.loadError ? theme.danger : theme.warning
        }

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: theme.space_3
            anchors.rightMargin: theme.space_2
            spacing: theme.space_3

            Icon {
                name: "warning"
                size: 13
                tint: pane.loadError ? theme.danger : theme.warning
                Layout.alignment: Qt.AlignVCenter
            }
            Text {
                Layout.fillWidth: true
                elide: Text.ElideRight
                color: theme.ink
                font.pixelSize: theme.small
                font.family: theme.ui
                text: pane.loadError
                      ? pane.errorText
                      : "Este archivo ha cambiado en disco y aquí hay cambios sin guardar."
            }
            IconButton {
                visible: pane.diskConflict
                text: "Recargar del disco"
                iconName: "refresh"
                iconSize: 12
                tip: "Tira lo que hay escrito aquí y vuelve a leer el archivo"
                onClicked: pane.reload()
            }
            IconButton {
                visible: pane.diskConflict
                text: "Conservar lo mío"
                iconName: "save"
                iconSize: 12
                tip: "Deja el aviso: lo de aquí se guardará encima al pulsar Guardar"
                onClicked: pane.keepMine()
            }
        }
    }

    RowLayout {
        anchors.fill: parent
        //: La franja empuja el contenido hacia abajo en vez de taparlo: un
        //: aviso que esconde la primera línea del archivo es otro problema.
        anchors.topMargin: aviso.height
        spacing: 0

        Flickable {
            id: gutter
            //: El sitio del aviso de capas/ciclos, a la izquierda del
            //: número.  Eran 15 px porque compartía carril con la franja de
            //: git; sin ella el aviso se pega al borde y sobran dos.
            readonly property int _markerWidth: 13
            //: El ancho sale de cuántos dígitos tiene la última línea, no de
            //: medir un texto con diecisiete mil números dentro.
            readonly property int _digits: String(Math.max(1, editor.lineCount + pane._hidden, pane._lineasAlAbrir)).length
            readonly property real _numbersWidth: _digits * ceroMetrics.advanceWidth + 8
            //: Detrás de los números: la raya de git y la flecha de plegar.
            readonly property real _gitX: _markerWidth + _numbersWidth + 4
            readonly property real _foldX: _gitX + 6
            readonly property int _foldWidth: 14
            Layout.preferredWidth: _foldX + _foldWidth + 2
            Layout.fillHeight: true
            interactive: false      // sigue al editor, no se toca sola
            clip: true
            contentY: body.contentY
            contentHeight: editor.implicitHeight + 16

            //: La primera línea que asoma por arriba y cuántas caben de una
            //: vez.  Es lo único que se dibuja; ver el porqué en el `Repeater`.
            readonly property int _firstLine:
                Math.max(1, Math.floor(body.contentY / pane.lineHeight))
            //: Y con techo: por muy raro que se ponga el cociente durante la
            //: carga, aquí no se piden más renglones de los que cabrían en
            //: una pantalla enorme. Es la segunda red bajo el mismo agujero.
            readonly property int _visibleLines: Math.max(1, Math.min(400,
                Math.ceil(body.height / pane.lineHeight) + 2))

            // El mismo tramo que resalta el cuerpo (más abajo), pero del
            // lado del número: sin esto la línea activa se notaba en el
            // texto y el número se quedaba mudo al lado, como si fueran
            // dos cosas sin relación.
            Rectangle {
                visible: pane.path !== ""
                x: 0
                y: editor.cursorRectangle.y - pane._lead
                width: gutter.width
                height: pane.lineHeight
                color: theme.raised
                // Sigue a la MISMA velocidad que el caret (ver más abajo,
                // junto a `caret`): sin esto la franja salta de golpe a la
                // línea nueva mientras el caret todavía va deslizándose
                // hacia allá, y las dos cosas que deberían leerse como una
                // sola —«aquí estoy»— se separan. Con animaciones reducidas, sin deslizar.
                Behavior on y { NumberAnimation { duration: theme.reducedMotion === true ? 0 : 70; easing.type: Easing.OutQuad } }
            }

            // El aviso: un cuadrado si rompe `chimera.reglas`, un triángulo si
            // va contra las capas, un rombo si es parte de un ciclo —los
            // colores del resto de la ventana para lo mismo—, HUECO si la
            // flecha es deducida (el proyecto no confirma adónde apunta, como
            // los trazos del mapa). El porqué, en la burbuja; un clic abre la
            // regla rota o el archivo al que apunta.
            Repeater {
                model: pane.diagnostics
                delegate: Item {
                    id: diagMarker
                    required property var modelData
                    readonly property string _tipo: pane._avisoPrincipal(modelData)
                    x: 2
                    y: pane._yForLine(modelData.line)
                    width: 8
                    height: pane.lineHeight

                    Text {
                        anchors.centerIn: parent
                        text: diagMarker._tipo === "regla" ? (diagMarker.modelData.seguro ? "■" : "□")
                            : diagMarker._tipo === "capa" ? (diagMarker.modelData.seguro ? "▲" : "△")
                            : (diagMarker.modelData.seguro ? "◆" : "◇")
                        font.pixelSize: 8
                        color: pane._colorAviso(diagMarker.modelData)
                        opacity: diagMarker.modelData.seguro ? 1.0 : 0.75
                    }
                    MouseArea {
                        id: diagHover
                        anchors.fill: parent
                        anchors.margins: -3
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: pane.abrirAviso(diagMarker.modelData)
                    }
                    ToolTip.visible: diagHover.containsMouse
                    ToolTip.delay: 300
                    ToolTip.text: diagMarker.modelData.message
                                  + (diagMarker.modelData.regla > 0 ? "\nClic: abrir la regla"
                                     : diagMarker.modelData.destino ? "\nClic: abrir el archivo" : "")
                }
            }

            // Sólo se dibujan los números QUE SE VEN.
            //
            // Antes esto era un único `Text` con el archivo entero: los
            // diecisiete mil números unidos por `<br>`, en texto enriquecido,
            // con el activo envuelto en `<font><b>`.  Y su enlace dependía de
            // `pane.currentLine`, así que **bajar una línea con la flecha
            // reconstruía la cadena completa y obligaba a Qt a rehacer la
            // maquetación del archivo entero**.  Medido: 2,7 ms en un archivo
            // de 120 líneas, 41 ms en uno de 6 400, **121 ms en
            // `MainWindow.cpp`** —ocho pulsaciones por segundo—.  Era la razón
            // de que escribir en un archivo grande se sintiera pegajoso.
            //
            // Un `Repeater` sobre las cuarenta y pico líneas visibles cuesta
            // lo mismo en un archivo de cien líneas que en uno de veinte mil.
            // El número activo ya no reconstruye nada: sólo cambia de color el
            // que toca.  Y texto llano en vez de enriquecido, que Qt maqueta
            // mucho más rápido.
            //: Las flechas de plegar sólo aparecen con el ratón encima del
            //: margen (las de lo ya plegado, siempre).
            HoverHandler { id: gutterHover }

            // Filas y no líneas: con algo plegado, la fila 6 puede ser la
            // línea 40 (`pane._filas`, de `EditorTools.rows`).
            Repeater {
                model: gutter._visibleLines
                delegate: Item {
                    id: filaMargen
                    required property int index
                    readonly property int row: gutter._firstLine + index
                    readonly property var info: pane._filas[row - pane._filasDesde]
                    readonly property int line: info ? info.line : row
                    //: La continuación de una línea partida (ajuste de línea) no lleva número ni marcas.
                    visible: info !== undefined && !info.cont
                    y: pane._rowTop(row)
                    width: gutter.width
                    height: pane.lineHeight

                    // Clic en el hueco de la izquierda o sobre el número: punto de parada.
                    MouseArea {
                        id: puntoMouse
                        width: gutter._markerWidth + gutter._numbersWidth
                        height: parent.height
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: pane.toggleBreakpoint(filaMargen.line)
                    }
                    Rectangle {
                        readonly property bool puesto: !!pane._bpSet[filaMargen.line]
                        visible: puesto || puntoMouse.containsMouse
                        x: 2
                        anchors.verticalCenter: parent.verticalCenter
                        width: 9
                        height: 9
                        radius: 4.5
                        color: theme.danger
                        opacity: puesto ? 1 : 0.35
                    }
                    // La línea donde está parado el programa: una flecha encima del punto.
                    Canvas {
                        id: flechaEjecucion
                        visible: pane.lineaEjecucion === filaMargen.line && pane.lineaEjecucion > 0
                        x: 1
                        anchors.verticalCenter: parent.verticalCenter
                        width: 12
                        height: 12
                        property color tinta: pane.ejecucionError ? theme.danger : theme.accent
                        onTintaChanged: requestPaint()
                        onVisibleChanged: if (visible) requestPaint()
                        onPaint: {
                            var ctx = getContext("2d");
                            ctx.reset();
                            ctx.fillStyle = tinta;
                            ctx.beginPath();
                            ctx.moveTo(0, 3); ctx.lineTo(6, 3); ctx.lineTo(6, 0); ctx.lineTo(12, 6);
                            ctx.lineTo(6, 12); ctx.lineTo(6, 9); ctx.lineTo(0, 9);
                            ctx.closePath();
                            ctx.fill();
                        }
                    }
                    ToolTip.visible: puntoMouse.containsMouse
                    ToolTip.delay: 900
                    ToolTip.text: pane._bpSet[filaMargen.line] ? "Quitar el punto de parada  (F9)"
                                                                : "Poner un punto de parada: al ejecutar, el programa se para aquí  (F9)"

                    Text {
                        x: gutter._markerWidth
                        width: gutter._numbersWidth
                        height: parent.height
                        verticalAlignment: Text.AlignVCenter
                        horizontalAlignment: Text.AlignRight
                        text: filaMargen.line
                        //: El de la línea donde está el cursor, en blanco y
                        //: negrita; el resto tenue.  De reojo se ve en qué línea
                        //: se está sin tener que buscar el cursor primero.
                        color: filaMargen.line === pane.currentLine ? theme.ink : theme.ink_faint
                        font.pixelSize: pane.fontPx
                        font.family: pane.fontFamily
                        font.weight: filaMargen.line === pane.currentLine ? Font.DemiBold
                                                                          : Font.Normal
                    }
                    Item {
                        id: flecha
                        readonly property bool plegada: !!filaMargen.info && filaMargen.info.folded
                        //: Aparecen y se van con un fundido corto (110 ms) al entrar el ratón en el margen.
                        visible: !!filaMargen.info && filaMargen.info.foldable
                        opacity: plegada || gutterHover.hovered ? 1 : 0
                        Behavior on opacity { NumberAnimation { duration: theme.fast } }
                        x: gutter._foldX
                        width: gutter._foldWidth
                        height: parent.height
                        Rectangle {
                            anchors.centerIn: parent
                            width: 14
                            height: 14
                            radius: 3
                            color: flechaMouse.containsMouse ? theme.overlay : "transparent"
                        }
                        Icon {
                            anchors.centerIn: parent
                            name: flecha.plegada ? "chevron-right" : "chevron-down"
                            size: 10
                            tint: flechaMouse.containsMouse ? theme.ink
                                : flecha.plegada ? pane.accentColor : theme.ink_faint
                        }
                        MouseArea {
                            id: flechaMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: pane.toggleFold(filaMargen.line)
                            onContainsMouseChanged: {
                                if (containsMouse) pane._hoverFold = filaMargen.line;
                                else if (pane._hoverFold === filaMargen.line) pane._hoverFold = 0;
                            }
                        }
                        ToolTip.visible: flechaMouse.containsMouse
                        ToolTip.delay: 600
                        ToolTip.text: flecha.plegada
                                      ? "Desplegar " + filaMargen.info.hidden + (filaMargen.info.hidden === 1 ? " línea" : " líneas")
                                      : "Plegar el bloque"
                    }
                }
            }

            Rectangle {
                visible: pane._hoverRange.length === 2
                x: gutter._foldX + gutter._foldWidth / 2
                y: visible ? pane._rowTop(pane._rowOf(pane._hoverRange[0]) + 1) : 0
                width: 1
                height: visible ? (pane._rowOf(pane._hoverRange[1]) - pane._rowOf(pane._hoverRange[0])) * pane.lineHeight : 0
                color: pane.accentColor
                opacity: 0.55
            }

            // Git: verde lo nuevo, ámbar lo cambiado y un triángulo rojo donde
            // se borraron líneas. Un clic enseña lo que había y deja revertirlo.
            Repeater {
                model: pane.gitMarks
                delegate: Item {
                    id: marcaGit
                    required property var modelData
                    readonly property bool borrada: modelData.kind === "deleted"
                    readonly property int filaIni: { pane._foldRevision; return pane._rowOf(modelData.line); }
                    readonly property int filaFin: {
                        pane._foldRevision;
                        return borrada ? filaIni : pane._rowOf(modelData.line + modelData.count - 1);
                    }
                    readonly property color tinta: modelData.kind === "added" ? theme.positive
                                                 : borrada ? theme.danger : theme.info
                    x: gutter._gitX - (borrada ? 2 : 0)
                    // Un píxel de aire arriba y abajo: dos trozos seguidos no se funden en uno.
                    y: borrada ? pane._rowTop(filaIni + (modelData.atEnd ? 1 : 0)) - 4
                               : pane._rowTop(filaIni) + 1
                    width: borrada ? 7 : 3
                    height: borrada ? 8 : (filaFin - filaIni + 1) * pane.lineHeight - 2

                    Rectangle {
                        visible: !marcaGit.borrada
                        anchors.fill: parent
                        radius: 1
                        color: marcaGit.tinta
                        opacity: gitMouse.containsMouse || pane._esPeek(marcaGit.modelData) ? 1 : 0.8
                    }
                    Canvas {
                        visible: marcaGit.borrada
                        anchors.fill: parent
                        property color tinta: marcaGit.tinta
                        onTintaChanged: requestPaint()
                        onPaint: {
                            var ctx = getContext("2d");
                            ctx.reset();
                            ctx.fillStyle = tinta;
                            ctx.beginPath();
                            ctx.moveTo(0, 0);
                            ctx.lineTo(width, height / 2);
                            ctx.lineTo(0, height);
                            ctx.closePath();
                            ctx.fill();
                        }
                    }
                    MouseArea {
                        id: gitMouse
                        anchors.fill: parent
                        anchors.leftMargin: -3
                        anchors.rightMargin: -3
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: pane.gitPeek = pane._esPeek(marcaGit.modelData) ? null : marcaGit.modelData
                    }
                }
            }
        }

        Rectangle { Layout.preferredWidth: 1; Layout.fillHeight: true; color: theme.border }

        Flickable {
            id: body
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            contentWidth: pane.ajuste ? width : Math.max(width, pane._anchoTexto)
            contentHeight: editor.implicitHeight
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ThinScrollBar {}
            ScrollBar.horizontal: ThinScrollBar {}

            // Rueda con Ctrl: cambia el zoom en vez de desplazar.
            WheelHandler {
                acceptedModifiers: Qt.ControlModifier
                onWheel: function(event) {
                    if (event.angleDelta.y > 0) pane.zoomInRequested();
                    else pane.zoomOutRequested();
                }
            }

            // El «efecto al estar en una línea»: un tramo de fondo detrás
            // del texto que sigue al cursor verticalmente, del ancho del
            // panel entero. Antes del `TextEdit` en el árbol a propósito:
            // en QML lo declarado después se pinta encima, y esto tiene
            // que quedar DETRÁS de las letras. `x` sigue a `contentX`
            // porque son hijos del mismo `Flickable`: sin eso el tramo se
            // queda fijo en el contenido y se sale de la vista al hacer
            // scroll horizontal.
            Rectangle {
                visible: pane.path !== ""
                x: body.contentX
                y: editor.cursorRectangle.y - pane._lead
                width: body.width
                height: pane.lineHeight
                color: theme.raised
                // Misma velocidad que el caret y que la franja del margen
                // —ver los comentarios junto a `caret`—. `x` NO lleva
                // animación a propósito: ese sigue al scroll horizontal, y
                // un scroll que se retrasa detrás del dedo en el trackpad
                // se nota mal, no bien.
                Behavior on y { NumberAnimation { duration: theme.reducedMotion === true ? 0 : 70; easing.type: Easing.OutQuad } }
            }

            // La línea donde está parado el programa: ámbar, o roja si es un error.
            Rectangle {
                visible: pane.lineaEjecucion > 0
                x: body.contentX
                y: visible ? pane._rowTop(pane._rowOf(pane.lineaEjecucion)) : 0
                width: body.width
                height: pane.lineHeight
                color: pane.ejecucionError ? Qt.rgba(pane._rojo.r, pane._rojo.g, pane._rojo.b, 0.16)
                                           : Qt.rgba(pane.accentColor.r, pane.accentColor.g, pane.accentColor.b, 0.16)
                Rectangle {
                    width: 2
                    height: parent.height
                    color: pane.ejecucionError ? theme.danger : pane.accentColor
                }
            }

            // El bloque que plegaría la flecha bajo el ratón, y cada cabecera
            // plegada con un tinte: se ve de lejos que ahí dentro hay más.
            Rectangle {
                visible: pane._hoverRange.length === 2
                x: body.contentX
                y: visible ? pane._rowTop(pane._rowOf(pane._hoverRange[0])) : 0
                width: body.width
                height: visible ? (pane._rowOf(pane._hoverRange[1]) - pane._rowOf(pane._hoverRange[0]) + 1) * pane.lineHeight : 0
                color: Qt.rgba(pane.accentColor.r, pane.accentColor.g, pane.accentColor.b, 0.06)
            }
            Repeater {
                model: pane._plegadas
                delegate: Rectangle {
                    required property var modelData
                    x: body.contentX
                    y: pane._rowTop(modelData.row)
                    width: body.width
                    height: pane.lineHeight
                    color: Qt.rgba(pane.accentColor.r, pane.accentColor.g, pane.accentColor.b, 0.07)
                }
            }

            // La selección de cada cursor extra, detrás del texto como la del principal.
            Repeater {
                model: pane.extraCursors
                delegate: Item {
                    id: selExtra
                    required property var modelData
                    readonly property int ini: Math.min(modelData.a, modelData.p)
                    readonly property int fin: Math.max(modelData.a, modelData.p)
                    readonly property rect r1: { pane._foldRevision; pane.lineHeight; return editor.positionToRectangle(ini); }
                    readonly property rect r2: { pane._foldRevision; pane.lineHeight; return editor.positionToRectangle(fin); }
                    readonly property color tinta: Qt.rgba(pane.accentColor.r, pane.accentColor.g, pane.accentColor.b, 0.35)
                    visible: ini !== fin
                    Rectangle {           // primera (o única) línea
                        x: editor.x + selExtra.r1.x
                        y: editor.y + selExtra.r1.y
                        width: selExtra.r1.y === selExtra.r2.y ? selExtra.r2.x - selExtra.r1.x
                                                                : editor.width - selExtra.r1.x
                        height: selExtra.r1.height
                        color: selExtra.tinta
                    }
                    Rectangle {           // las de en medio
                        visible: selExtra.r2.y - selExtra.r1.y > selExtra.r1.height + 0.5
                        x: editor.x + editor.leftPadding
                        y: editor.y + selExtra.r1.y + selExtra.r1.height
                        width: editor.width - editor.leftPadding
                        height: selExtra.r2.y - selExtra.r1.y - selExtra.r1.height
                        color: selExtra.tinta
                    }
                    Rectangle {           // la última
                        visible: selExtra.r2.y > selExtra.r1.y
                        x: editor.x + editor.leftPadding
                        y: editor.y + selExtra.r2.y
                        width: selExtra.r2.x - editor.leftPadding
                        height: selExtra.r2.height
                        color: selExtra.tinta
                    }
                }
            }

            // Las guías de sangría como hilos: una línea de un píxel por nivel,
            // casi invisible y desvanecida en los extremos. Sólo se enciende
            // la del bloque del cursor —con el color de su nivel, un nudo
            // arriba y un codo abajo donde termina—; en la cabecera de un
            // bloque (`def …:`) se enciende su cuerpo. Sólo lo visible.
            Item {
                id: guias
                anchors.fill: parent
                property color _tinta: theme.ink
                readonly property color reposo: Qt.rgba(_tinta.r, _tinta.g, _tinta.b, 0.12)
                readonly property var tramos: {
                    pane.lineHeight; pane.fontPx; pane.fontFamily;
                    if (!pane.indentRainbow || pane.path === "") return [];
                    return highlighter.indentGuidesRows(pane._filas);
                }
                readonly property int activo: {
                    var lista = guias.tramos, cur = pane.currentRow, niveles = 0, mejor = -1, i;
                    for (i = 0; i < lista.length; i++) {
                        if (lista[i].line <= cur && cur < lista[i].line + lista[i].rows) {
                            niveles++;
                            if (mejor < 0 || lista[i].level > lista[mejor].level) mejor = i;
                        }
                    }
                    for (i = 0; i < lista.length; i++)
                        if (lista[i].line === cur + 1 && lista[i].level === niveles) return i;
                    return mejor;
                }
                Repeater {
                    model: guias.tramos
                    delegate: Item {
                        id: hilo
                        required property var modelData
                        required property int index
                        readonly property bool encendido: index === guias.activo
                        property color tinta: encendido ? modelData.color : guias.reposo
                        Behavior on tinta { ColorAnimation { duration: 140 } }
                        readonly property real borde: Math.min(0.45, pane.lineHeight * 0.5 / Math.max(1, height))
                        x: editor.leftPadding + Math.round(modelData.x)
                        y: pane._rowTop(modelData.line)
                        width: 1
                        height: modelData.rows * pane.lineHeight
                        Rectangle {
                            anchors.fill: parent
                            gradient: Gradient {
                                GradientStop { position: 0; color: hilo.encendido ? hilo.tinta : "transparent" }
                                GradientStop { position: hilo.borde; color: hilo.tinta }
                                GradientStop { position: 1 - hilo.borde; color: hilo.tinta }
                                GradientStop { position: 1; color: "transparent" }
                            }
                        }
                        Rectangle {
                            visible: hilo.encendido
                            x: -2; y: -2
                            width: 5; height: 5; radius: 2.5
                            color: hilo.tinta
                        }
                        Rectangle {
                            visible: hilo.encendido && hilo.modelData.rows > 1
                            y: hilo.height - Math.round(pane.lineHeight * 0.5)
                            width: Math.max(4, Math.round(pane.lineHeight * 0.35)); height: 1
                            color: hilo.tinta
                        }
                    }
                }
            }

            TextEdit {
                id: editor
                onActiveFocusChanged: if (activeFocus) pane.enfocado()
                //: 0 o 1: ver `pane._remaquetar`. Por el relleno y no por el ancho: así el
                //: ancho útil del texto cambia 1 px y el TextEdit re-maqueta (sólo al plegar).
                property int _empuje: 0
                //: Sin `implicitWidth` (ver `_anchoLineas`): 8 + 8 de relleno fijo y aire para el caret.
                //: En píxeles ENTEROS: con decimales, el documento lo guarda redondeado, «¿cambió el
                //: ancho?» sale siempre que sí y el TextEdit re-maqueta el archivo en cada tecla.
                // Con ajuste de línea, el ancho del hueco (sin barra horizontal): el texto se parte ahí.
                // Sin ajuste, nunca más estrecho que el escritorio: maximizar, restaurar o redimensionar
                // no le cambia el ancho, y cambiarlo re-maqueta el archivo ENTERO (~800 ms en uno
                // grande, medido). Lo que sobra a la derecha no se ve: `contentWidth` va por `_anchoTexto`.
                width: pane.ajuste ? Math.floor(body.width)
                                   : Math.max(Math.ceil(body.width), pane._anchoTexto, Screen.desktopAvailableWidth)
                padding: 8
                topPadding: 8
                rightPadding: 8 + _empuje
                readOnly: pane.esImagen || pane.cargando
                tabStopDistance: pane._paradaTab
                selectByMouse: true
                // La selección de un IDE: un azul oscuro con el texto de siempre encima.
                selectionColor: theme.selection ? theme.selection : pane.accentColor
                selectedTextColor: theme.selection ? theme.ink : theme.ink_inverse
                color: theme.ink
                font.pixelSize: pane.fontPx
                font.family: pane.fontFamily
                textFormat: TextEdit.PlainText
                // `Wrap` y no `WrapAnywhere`: parte entre palabras y sólo corta una palabra que no cabe.
                wrapMode: pane.ajuste ? TextEdit.Wrap : TextEdit.NoWrap
                //: Otro ancho reparte de nuevo las filas sin tocar el texto: el mapa de filas se rehace.
                onLineCountChanged: if (pane.ajuste) { tools.invalidarFilas(); pane._foldRevision++; }
                onWidthChanged: if (pane.ajuste) { tools.invalidarFilas(); pane._foldRevision++; }
                // El caret de `TextEdit` es una barra que salta y
                // parpadea de golpe —lo pinta Qt por su cuenta en cuanto
                // hay foco—; se apaga aquí para dibujar uno propio más
                // abajo (`caret`), que sigue leyendo `cursorRectangle`
                // igual de bien esté visible o no éste.
                cursorVisible: false
                //: Qt avisa de `textChanged` también al seleccionar desde código (buscar, sangrar):
                //: sin comparar, Ctrl+F dejaba el archivo «sin guardar». Por las ediciones que cuenta
                //: `EditorTools` y no por el texto: leer `editor.text` aquí costaba ~150 ms por tecla.
                //: Una pestaña restaurada y sin leer también avisa, con su documento vacío: marcarla
                //: «sin guardar» dejaba que Guardar todo o el autoguardado escribieran ese vacío.
                property int _edVistas: -1
                onTextChanged: {
                    if (!pane._leida || pane.cargando) return;
                    var ediciones = tools.ediciones();
                    if (ediciones === editor._edVistas) return;
                    editor._edVistas = ediciones;
                    pane._escrito = true;
                    trasCambioTimer.restart();
                    if (editor.lineCount !== pane._lineasLentes && (pane.lentes.length > 0 || pane.isActive))
                        lentesTimer.restart();
                    if (pane.ejecucionError) pane.editadoTrasError();
                    if (!pane._loading) pane.dirty = true;
                    minimapSyncTimer.restart();
                    guidesTimer.restart();
                    gitTimer.restart();
                    if (pane.isActive) avisosTimer.restart();
                    if (pane.autoria.estado !== undefined) pane.autoria = ({});
                    if (pane.isActive && pane.autoriaVisible) autoriaTimer.restart();
                    if (pane.autosaveEnabled) autosaveTimer.restart();
                    if (!pane._moviendoCursores && pane.extraCursors.length > 0) pane.extraCursors = [];
                    if (pane.gitPeek !== null) pane.gitPeek = null;
                    if (pane._hidden > 0) pane._hidden = tools.hiddenCount();
                }
                property bool _loading: false

                Keys.onPressed: function(event) {
                    if (pane.ficha !== null || pane._fichaRango !== null) pane.ocultarFicha();
                    // Ctrl sin mover el ratón: encender el enlace bajo el
                    // cursor ahora mismo, sin esperar a que Qt mande un
                    // movimiento que no va a ocurrir.
                    if (event.key === Qt.Key_Control && fichaHover.containsMouse) {
                        pane._enlace = pane._palabraBajo(pane._raton.x, pane._raton.y);
                    }
                    if (event.key === Qt.Key_Escape && pane.firmaViva !== null) pane.cerrarFirma();
                    if (event.key === Qt.Key_Space && (event.modifiers & Qt.ControlModifier)) {
                        pane._updateCompletion(true);
                        event.accepted = true;
                        return;
                    }
                    if (event.key === Qt.Key_Escape && pane.gitPeek !== null) {
                        pane.gitPeek = null;
                        event.accepted = true;
                        return;
                    }
                    if (pane.extraCursors.length > 0 && !completionPopup.visible && pane._multiTecla(event)) {
                        event.accepted = true;
                        return;
                    }
                    if (pane._hidden > 0 && !completionPopup.visible && pane._teclaPliegue(event)) {
                        event.accepted = true;
                        return;
                    }
                    // Tab: si hay una sugerencia en pantalla, ESO es lo que
                    // hace Tab —aceptarla, pedido tal cual—; si no la hay
                    // pero hay algo seleccionado, indenta el BLOQUE entero
                    // (cada línea, sin perder la selección); si no hay ni
                    // sugerencia ni selección, inserta la sangría en el
                    // cursor, como antes.
                    if (event.key === Qt.Key_Tab) {
                        if (completionPopup.visible) {
                            pane._acceptCompletion();
                        } else if (editor.selectionStart !== editor.selectionEnd) {
                            pane.indentBlock();
                        } else {
                            editor.insert(editor.cursorPosition, pane._indentUnit);
                        }
                        event.accepted = true;
                        return;
                    }
                    // Mayús+Tab llega como `Key_Backtab`, no como `Key_Tab`
                    // con el modificador puesto — así lo entrega Qt, no es
                    // un despiste dejarlo aparte.
                    if (event.key === Qt.Key_Backtab) {
                        pane.outdentBlock();
                        event.accepted = true;
                        return;
                    }
                    if (completionPopup.visible) {
                        if (event.key === Qt.Key_Down) {
                            completionPopup.selectedIndex =
                                Math.min(completionPopup.selectedIndex + 1, completionPopup.candidates.length - 1);
                            event.accepted = true;
                            return;
                        }
                        if (event.key === Qt.Key_Up) {
                            completionPopup.selectedIndex = Math.max(completionPopup.selectedIndex - 1, 0);
                            event.accepted = true;
                            return;
                        }
                        if (event.key === Qt.Key_PageDown || event.key === Qt.Key_PageUp) {
                            var paso = event.key === Qt.Key_PageDown ? 9 : -9;
                            completionPopup.selectedIndex = Math.max(0, Math.min(completionPopup.candidates.length - 1,
                                                                                 completionPopup.selectedIndex + paso));
                            event.accepted = true;
                            return;
                        }
                        if (event.key === Qt.Key_Escape) {
                            pane._hideCompletion();
                            event.accepted = true;
                            return;
                        }
                        if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                            pane._acceptCompletion();
                            event.accepted = true;
                            return;
                        }
                    }
                    // Intro: sangría automática — ver `_handleNewline`. Va
                    // ANTES del autocierre de pares porque Intro no es un
                    // carácter que se auto-cierre, y después de la rama de
                    // arriba porque, con la sugerencia en pantalla, Intro
                    // ya se ha resuelto ahí (acepta, no sangra).
                    if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                        pane._handleNewline();
                        event.accepted = true;
                        return;
                    }
                    // Retroceso entre un par recién autocerrado —`(|)`,
                    // `"|"`— borra los dos de una vez, no sólo el de la
                    // izquierda. Si no hace pareja, se deja pasar: el
                    // retroceso normal del `TextEdit` se encarga.
                    if (event.key === Qt.Key_Backspace
                            && !(event.modifiers & (Qt.ControlModifier | Qt.ShiftModifier))) {
                        if (pane._handlePairBackspace()) {
                            event.accepted = true;
                            return;
                        }
                    }
                    // Inicio: primero al primer carácter no en blanco de la
                    // línea; si ya se estaba ahí, a la columna 0 de verdad.
                    if (event.key === Qt.Key_Home) {
                        pane._smartHome((event.modifiers & Qt.ShiftModifier) !== 0);
                        event.accepted = true;
                        return;
                    }
                    // Un carácter de apertura o cierre de par: `(`, `"`...
                    // —ver `_handleAutoPair`—. `event.text`, no una lista de
                    // `Qt.Key_*`: es el carácter tal cual lo entrega el
                    // teclado, sin tener que enumerar cada tecla de
                    // puntuación por nombre.
                    if (event.text.length === 1
                            && !(event.modifiers & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier))
                            && "()[]{}\"'`".indexOf(event.text) >= 0) {
                        if (pane._handleAutoPair(event.text)) {
                            event.accepted = true;
                            return;
                        }
                    }
                    if (event.matches(StandardKey.Save)) {
                        pane.saveRequested();
                        event.accepted = true;
                        return;
                    }
                    // Ctrl+Z / Ctrl+Y explícitos: no depender de qué
                    // combinación traiga StandardKey.Undo/Redo en este Qt
                    // en concreto —pedido tal cual, letra a letra—.
                    if (event.key === Qt.Key_Z && (event.modifiers & Qt.ControlModifier)
                            && !(event.modifiers & Qt.ShiftModifier)) {
                        editor.undo();
                        event.accepted = true;
                        return;
                    }
                    if (event.key === Qt.Key_Y && (event.modifiers & Qt.ControlModifier)) {
                        editor.redo();
                        event.accepted = true;
                        return;
                    }
                }
                // Soltar Ctrl sin mover el ratón: apagar el enlace.
                Keys.onReleased: function(event) {
                    if (event.key === Qt.Key_Control) pane._enlace = null;
                }

                CodeHighlighter {
                    id: highlighter
                    textDocument: editor.textDocument
                    language: pane.language
                    conditionalColor: pane.conditionalColor
                    keywordColor: pane.keywordColorValue
                    commentColor: pane.commentColorValue
                    stringColor: pane.stringColorValue
                    numberColor: pane.numberColorValue
                    functionColor: pane.functionColorValue
                    decoratorColor: pane.decoratorColorValue
                    indentRainbow: pane.indentRainbow
                    indentWidth: pane.indentWidth
                    //: Más prieto que el 140 % de antes: caben más líneas, como en un IDE.
                    lineSpacing: 122
                }

                EditorTools {
                    id: tools
                    textDocument: editor.textDocument
                }


                // El menú de las tres acciones, con el botón derecho.
                // `acceptedButtons: Qt.RightButton` a propósito, y nada de
                // botón izquierdo aquí: el `TextEdit` de debajo ya sabe
                // colocar el cursor y arrastrar una selección con el
                // izquierdo por su cuenta (`selectByMouse: true`), y no vale
                // la pena competir con eso por encima —un Ctrl+clic para «ir
                // a definición» se probó y se quitó: no hay manera de
                // comprobar en caliente, sin abrir la ventana, que no le
                // rompe el clic normal a nadie, así que se deja F12 —mismo
                // resultado, sin ese riesgo— como la vía de teclado y el
                // menú de aquí abajo como la de ratón.
                MouseArea {
                    anchors.fill: parent
                    acceptedButtons: Qt.RightButton
                    onPressed: function(mouse) {
                        editor.cursorPosition = editor.positionAt(mouse.x, mouse.y);
                        contextMenu.popup();
                    }
                }

                ThemedMenu {
                    id: contextMenu
                    menuWidth: 260
                    MenuItem {
                        text: "Ir a definición   (F12)"
                        onTriggered: pane.goToDefinition()
                    }
                    MenuItem {
                        text: "Buscar referencias   (Mayús+F12)"
                        onTriggered: pane.findReferences()
                    }
                    MenuItem {
                        text: "Posibles usos (heurística)   (Ctrl+F12)"
                        onTriggered: pane.possibleUses()
                    }
                    MenuItem {
                        text: "Renombrar símbolo…   (F2)"
                        onTriggered: pane.renameSymbol()
                    }
                    MenuItem {
                        text: "Todo lo relacionado   (Alt+F12)"
                        onTriggered: {
                            var palabra = pane._wordNear();
                            if (palabra) pane.relacionadoPedido(palabra, pane.currentLine);
                        }
                    }
                }
            }

            // Alt+clic: otro cursor. Encima del texto y no dentro: dentro, el
            // TextEdit le quita el clic. Sólo reacciona con Alt, así que el clic,
            // el doble clic y el arrastre normales siguen yendo al texto.
            Item {
                id: capaCursores
                anchors.fill: editor
                // Alt+arrastre: selección en columna. Al pasar el umbral de arrastre le quita el
                // clic al TapHandler de abajo, así que un Alt+clic sigue siendo otro cursor.
                DragHandler {
                    id: columnaDrag
                    target: null
                    acceptedModifiers: Qt.AltModifier
                    acceptedButtons: Qt.LeftButton
                    onActiveChanged: {
                        if (active) {
                            editor.forceActiveFocus();
                            pane._firmaColumna = "";
                            pane._arrastreColumna();
                        }
                        columnaScroll.running = active;
                    }
                    onCentroidChanged: if (active) pane._arrastreColumna()
                }
                // Fuera del panel, la vista corre hacia el ratón (y la columna con ella).
                Timer {
                    id: columnaScroll
                    interval: 40
                    repeat: true
                    onTriggered: {
                        var s = columnaDrag.centroid.scenePosition;
                        var v = body.mapFromItem(null, s.x, s.y), lh = pane.lineHeight;
                        var dy = v.y < 0 ? v.y : v.y > body.height ? v.y - body.height : 0;
                        var dx = v.x < 0 ? v.x : v.x > body.width ? v.x - body.width : 0;
                        if (dy === 0 && dx === 0) return;
                        body.contentY = Math.max(0, Math.min(Math.max(0, body.contentHeight - body.height),
                                                             body.contentY + Math.max(-3 * lh, Math.min(3 * lh, dy))));
                        body.contentX = Math.max(0, Math.min(Math.max(0, body.contentWidth - body.width),
                                                             body.contentX + Math.max(-40, Math.min(40, dx))));
                        pane._arrastreColumna();
                    }
                }
                TapHandler {
                    acceptedModifiers: Qt.AltModifier
                    acceptedButtons: Qt.LeftButton
                    gesturePolicy: TapHandler.WithinBounds
                    onTapped: function(eventPoint) {
                        editor.forceActiveFocus();
                        pane.addCursorAt(editor.positionAt(eventPoint.position.x, eventPoint.position.y));
                    }
                }
                // Ctrl+clic: una dirección web, al navegador; un nombre, a su definición.
                // Agarre pasivo: el clic también coloca el cursor.
                TapHandler {
                    acceptedModifiers: Qt.ControlModifier
                    acceptedButtons: Qt.LeftButton
                    onTapped: function(eventPoint) {
                        pane.ocultarFicha();
                        var url = pane._urlBajo(eventPoint.position.x, eventPoint.position.y);
                        if (url) { app.abrirUrl(url.url); return; }
                        pane.goToDefinition(editor.positionAt(eventPoint.position.x, eventPoint.position.y));
                    }
                }
                // Un clic sin Alt quita los extra aunque caiga donde ya estaba el
                // cursor. Sólo mira (agarre pasivo): el clic sigue llegando al texto.
                PointHandler {
                    acceptedModifiers: Qt.NoModifier
                    acceptedButtons: Qt.LeftButton
                    onActiveChanged: if (active) pane.clearCursors()
                }
            }

            // Con Ctrl, el nombre bajo el ratón se lee como un enlace (Ctrl+clic va a su definición).
            Rectangle {
                readonly property rect desde: pane._enlace ? editor.positionToRectangle(pane._enlace.a) : Qt.rect(0, 0, 0, 0)
                readonly property rect hasta: pane._enlace ? editor.positionToRectangle(pane._enlace.b) : Qt.rect(0, 0, 0, 0)
                visible: pane._enlace !== null
                x: editor.x + desde.x
                y: editor.y + desde.y + desde.height - 1
                width: Math.max(0, hasta.x - desde.x)
                height: 1
                color: theme.ink
            }

            // la llave que hace pareja con la que está junto al cursor
            Rectangle {
                visible: pane.cursorBracket >= 0 && pane.matchedBracket >= 0
                color: Qt.rgba(pane.accentColor.r, pane.accentColor.g, pane.accentColor.b, 0.30)
                radius: 2
                x: editor.x + (visible ? editor.positionToRectangle(pane.cursorBracket).x : 0)
                y: editor.y + (visible ? editor.positionToRectangle(pane.cursorBracket).y : 0)
                width: ceroMetrics.advanceWidth
                height: monoMetrics.height
            }
            Rectangle {
                visible: pane.cursorBracket >= 0 && pane.matchedBracket >= 0
                color: Qt.rgba(pane.accentColor.r, pane.accentColor.g, pane.accentColor.b, 0.30)
                radius: 2
                x: editor.x + (visible ? editor.positionToRectangle(pane.matchedBracket).x : 0)
                y: editor.y + (visible ? editor.positionToRectangle(pane.matchedBracket).y : 0)
                width: ceroMetrics.advanceWidth
                height: monoMetrics.height
            }

            // ── el caret: una barra blanca simple (sin resplandor, pedido)
            // que se desliza en vez de saltar y parpadea normal. Encima de
            // TODO lo demás de `body` a propósito: es lo primero que hay
            // que ver, no algo que una selección o un aviso puedan tapar.
            //
            // 70 ms y no los 90 de antes: tecleando rápido, cada letra
            // reinicia el deslizamiento antes de que el anterior termine
            // —las letras llegan más seguido que eso—, así que el caret se
            // queda siempre un poco por detrás de dónde ya está escribiendo
            // de verdad. Por debajo de unos 60-70 ms deja de notarse ese
            // arrastre sin que el movimiento se sienta como un salto.
            // `OutQuad` en vez de `OutCubic`: frena menos al final, así que
            // el primer tramo del movimiento —el que más se nota— sale más
            // rápido todavía.
            Rectangle {
                id: caret
                visible: pane.path !== "" && editor.activeFocus
                x: editor.x + editor.cursorRectangle.x
                y: editor.y + editor.cursorRectangle.y
                width: 2
                height: editor.cursorRectangle.height
                // Blanco sobre fondo oscuro; con un tema claro, la tinta del tema.
                property color _fondo: theme.surface
                color: _fondo.hslLightness < 0.5 ? "#FFFFFF" : theme.ink

                // Con animaciones reducidas, el caret salta sin deslizarse.
                Behavior on x { NumberAnimation { duration: theme.reducedMotion === true ? 0 : 70; easing.type: Easing.OutQuad } }
                Behavior on y { NumberAnimation { duration: theme.reducedMotion === true ? 0 : 70; easing.type: Easing.OutQuad } }

                SequentialAnimation {
                    id: blink
                    running: caret.visible
                    loops: Animation.Infinite
                    PauseAnimation { duration: 530 }
                    PropertyAction { target: caret; property: "opacity"; value: 0 }
                    PauseAnimation { duration: 530 }
                    PropertyAction { target: caret; property: "opacity"; value: 1 }
                }

                // Un caret que se apaga a media palabra molesta más de lo
                // que ayuda: cada movimiento —tecleando o con las
                // flechas— lo deja opaco y reinicia el parpadeo desde
                // cero, igual que hace cualquier editor de verdad.
                Connections {
                    target: editor
                    function onCursorPositionChanged() {
                        caret.opacity = 1.0;
                        blink.restart();
                    }
                    function onTextChanged() {
                        caret.opacity = 1.0;
                        blink.restart();
                    }
                }
            }

            // El puntero de texto («I») en TODA la zona de código.
            //
            // `TextEdit` con `selectByMouse` ya pone el suyo —medido con la
            // API de cursor de Windows sobre un montaje aparte, no
            // supuesto—, pero sólo dentro de sus propios límites: el hueco
            // por debajo de la última línea y el de la derecha de una línea
            // corta son del `Flickable`, no del `TextEdit`, y ahí volvía la
            // flecha. Justo la mitad del panel en un archivo de veinte
            // líneas.
            //
            // De ahí que esto no se ancle al padre sino al TROZO VISIBLE de
            // `body`: el contenido del `Flickable` mide lo que mide el
            // texto, así que `anchors.fill: parent` se quedaba corto por
            // abajo exactamente en el hueco que hacía falta cubrir.
            // `contentX/contentY` porque estas coordenadas son las del
            // contenido, no las de la ventana —el mismo motivo por el que
            // la franja de la línea activa, más arriba, sigue a `contentX`—.
            //
            // `acceptedButtons: Qt.NoButton`: sólo se ocupa del puntero. El
            // clic y el arrastre de selección atraviesan y llegan a
            // `editor`, que sigue debajo, tal cual antes de que esto
            // existiera.
            //
            // Es también quien ve pasar el ratón por el texto: la ficha y el enlace con Ctrl.
            MouseArea {
                id: fichaHover
                x: body.contentX
                y: body.contentY
                width: body.width
                height: body.height
                hoverEnabled: true
                acceptedButtons: Qt.NoButton
                cursorShape: pane._enlace !== null ? Qt.PointingHandCursor : Qt.IBeamCursor
                onPositionChanged: function(mouse) { pane._ratonMovido(mapToItem(editor, mouse.x, mouse.y), mouse.modifiers); }
                onExited: { pane._enlace = null; fichaSalida.restart(); }
            }

            // Los carets de los cursores extra: iguales al principal y con su parpadeo.
            Repeater {
                model: pane.extraCursors
                delegate: Rectangle {
                    required property var modelData
                    readonly property rect r: { pane._foldRevision; pane.lineHeight; return editor.positionToRectangle(modelData.p); }
                    visible: caret.visible
                    x: editor.x + r.x
                    y: editor.y + r.y
                    width: 2
                    height: r.height
                    color: caret.color
                    opacity: caret.opacity
                }
            }

            // El subrayado del aviso bajo lo escrito —el nombre del import—: ondulado si es seguro,
            // a trazos si es deducido, del color de su marca. La caja ocupa el renglón entero para que
            // pasar el ratón enseñe el porqué; `HoverHandler` no se queda los clics, que siguen al texto.
            Repeater {
                model: pane.diagnostics
                delegate: Item {
                    id: onda
                    required property var modelData
                    readonly property int fila: { pane._foldRevision; return pane._rowOf(modelData.line); }
                    readonly property bool aLaVista: modelData.col >= 0 && modelData.largo > 0
                        && (!pane._mapeado || tools.lineOfRow(fila) === modelData.line)
                    readonly property rect desde: {
                        pane._foldRevision; pane.lineHeight;
                        return editor.positionToRectangle(pane._offsetOfLine(modelData.line) + modelData.col);
                    }
                    readonly property rect hasta: {
                        pane._foldRevision; pane.lineHeight;
                        return editor.positionToRectangle(pane._offsetOfLine(modelData.line)
                                                          + modelData.col + modelData.largo);
                    }
                    readonly property color tinta: pane._colorAviso(modelData)
                    visible: aLaVista && pane.path !== "" && hasta.x > desde.x
                    x: editor.x + desde.x
                    y: editor.y + pane._rowTop(fila)
                    width: hasta.x - desde.x
                    height: pane.lineHeight
                    Canvas {
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.bottom: parent.bottom
                        height: 4
                        onWidthChanged: requestPaint()
                        onPaint: {
                            var ctx = getContext("2d");
                            ctx.reset();
                            ctx.strokeStyle = onda.tinta;
                            ctx.lineWidth = 1;
                            ctx.globalAlpha = onda.modelData.seguro ? 0.95 : 0.7;
                            ctx.beginPath();
                            if (onda.modelData.seguro) {
                                ctx.moveTo(0, 3);
                                for (var x = 2; x <= width + 2; x += 2)
                                    ctx.lineTo(x, (x / 2) % 2 === 0 ? 3 : 0.5);
                            } else {
                                for (var d = 0; d < width; d += 5) {
                                    ctx.moveTo(d, 2.5);
                                    ctx.lineTo(Math.min(width, d + 3), 2.5);
                                }
                            }
                            ctx.stroke();
                        }
                    }
                    HoverHandler { id: ondaHover }
                    ToolTip.visible: ondaHover.hovered
                    ToolTip.delay: 350
                    ToolTip.text: onda.modelData.message
                }
            }

            // «usado en N archivos» al final de cada declaración que otros usan: se sabe
            // qué se rompe antes de tocarla. Un clic abre cada uso (lo mismo que Mayús+F12).
            Repeater {
                model: pane.lentes
                delegate: Item {
                    id: lente
                    required property var modelData
                    readonly property int fila: { pane._foldRevision; return pane._rowOf(modelData.line); }
                    // Una declaración escondida dentro de un pliegue no enseña nada.
                    readonly property bool aLaVista: !pane._mapeado || tools.lineOfRow(fila) === modelData.line
                    readonly property rect fin: {
                        pane._foldRevision; pane.lineHeight;
                        return editor.positionToRectangle(pane._offsetOfLine(modelData.line) + modelData.tabs + modelData.chars);
                    }
                    // Si la cabecera está plegada, después de su «⋯ N líneas».
                    readonly property var pliegue: {
                        var lista = pane._plegadas;
                        for (var i = 0; i < lista.length; i++) if (lista[i].line === modelData.line) return lista[i];
                        return null;
                    }
                    TextMetrics {
                        id: anchoPliegue
                        font.pixelSize: Math.max(10, pane.fontPx - 2)
                        font.family: theme.ui
                        font.weight: Font.DemiBold
                        text: lente.pliegue ? "⋯  " + lente.pliegue.hidden + (lente.pliegue.hidden === 1 ? " línea" : " líneas") : ""
                    }
                    visible: aLaVista && pane.path !== ""
                    x: editor.x + fin.x + 18 + (pliegue ? anchoPliegue.advanceWidth + 16 + 10 : 0)
                    y: editor.y + pane._rowTop(fila) + Math.round((pane.lineHeight - height) / 2)
                    width: textoLente.implicitWidth
                    height: textoLente.implicitHeight
                    Text {
                        id: textoLente
                        text: "usado en " + lente.modelData.count
                              + (lente.modelData.count === 1 ? " archivo" : " archivos")
                        color: lenteMouse.containsMouse ? theme.ink : theme.ink_faint
                        opacity: lenteMouse.containsMouse ? 1 : 0.8
                        font.pixelSize: Math.max(10, pane.fontPx - 2)
                        font.family: theme.ui
                        font.underline: lenteMouse.containsMouse
                    }
                    MouseArea {
                        id: lenteMouse
                        anchors.fill: parent
                        anchors.margins: -3
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: pane.findReferences(pane._offsetOfLine(lente.modelData.line) + lente.modelData.col)
                    }
                    ToolTip.visible: lenteMouse.containsMouse
                    ToolTip.delay: 400
                    ToolTip.text: "«" + modelData.name + "» lo usan: " + modelData.files.join(", ")
                                  + (modelData.count > modelData.files.length ? "…" : "")
                                  + "\nClic: cada uso, línea a línea  (Mayús+F12)"
                }
            }

            // Quién escribió la línea del cursor, al final y en tenue: el porqué de una línea
            // está en su commit, y un clic lo abre en esa misma línea. No sale al seleccionar
            // (se lee lo seleccionado) ni mientras se escribe (vuelve en la pausa).
            Item {
                id: autoriaEtiqueta
                readonly property var a: pane.autoria
                visible: a.estado === "ok" && pane._lineaAutoria === pane.currentLine && pane.isActive
                         && editor.selectionStart === editor.selectionEnd && pane.path !== ""
                x: editor.x + pane._autoriaX
                y: editor.y + pane._rowTop(pane.currentRow) + Math.round((pane.lineHeight - height) / 2)
                width: autoriaTexto.implicitWidth
                height: autoriaTexto.implicitHeight
                Text {
                    id: autoriaTexto
                    text: {
                        var a = autoriaEtiqueta.a;
                        if (a.estado !== "ok") return "";
                        if (a.sinConfirmar) return "Sin confirmar";
                        var asunto = a.asunto.length > 64 ? a.asunto.substring(0, 63) + "…" : a.asunto;
                        return (a.tuyo ? "Tú" : a.autor) + ", " + a.cuando + "  ·  " + asunto;
                    }
                    color: autoriaMouse.containsMouse ? theme.ink : theme.ink_faint
                    opacity: autoriaMouse.containsMouse ? 1 : 0.7
                    font.pixelSize: Math.max(10, pane.fontPx - 2)
                    font.family: theme.ui
                    font.underline: autoriaMouse.containsMouse
                }
                MouseArea {
                    id: autoriaMouse
                    anchors.fill: parent
                    anchors.margins: -3
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        var a = autoriaEtiqueta.a;
                        if (a.sinConfirmar) pane.abrirComparacion(null, "local", pane.currentLine);
                        else pane.historiaPedida(a, a.lineaOrigen || 0);
                    }
                }
                ToolTip.visible: autoriaMouse.containsMouse
                ToolTip.delay: 400
                ToolTip.text: {
                    var a = autoriaEtiqueta.a;
                    if (a.estado !== "ok") return "";
                    if (a.sinConfirmar) return "Esta línea aún no está en ningún commit.\nClic: ver todo lo sin confirmar";
                    return a.corto + "  ·  " + a.autor + "  ·  " + a.fechaLarga + "\n" + a.asunto
                           + "\n\nClic: qué cambió en ese commit, en esta línea";
                }
            }

            // «··· N líneas» al final de cada cabecera plegada; un clic la despliega.
            // Después del puntero de texto para que el clic y la mano lleguen aquí.
            Repeater {
                model: pane._plegadas
                delegate: Rectangle {
                    id: insignia
                    required property var modelData
                    readonly property rect fin: { pane._foldRevision; pane.lineHeight; return editor.positionToRectangle(modelData.end); }
                    x: editor.x + fin.x + 10
                    y: editor.y + pane._rowTop(modelData.row) + Math.round((pane.lineHeight - height) / 2)
                    height: Math.max(14, Math.round(pane._glyphHeight + 2))
                    width: etiquetaPliegue.implicitWidth + 16
                    radius: 4
                    color: Qt.rgba(pane.accentColor.r, pane.accentColor.g, pane.accentColor.b,
                                   insigniaMouse.containsMouse ? 0.24 : 0.12)
                    border.width: 1
                    border.color: Qt.rgba(pane.accentColor.r, pane.accentColor.g, pane.accentColor.b,
                                          insigniaMouse.containsMouse ? 0.9 : 0.35)
                    Behavior on color { ColorAnimation { duration: 90 } }
                    Text {
                        id: etiquetaPliegue
                        anchors.centerIn: parent
                        text: "⋯  " + insignia.modelData.hidden
                              + (insignia.modelData.hidden === 1 ? " línea" : " líneas")
                        color: insigniaMouse.containsMouse ? theme.ink : pane.accentColor
                        font.pixelSize: Math.max(10, pane.fontPx - 2)
                        font.family: theme.ui
                        font.weight: Font.DemiBold
                    }
                    MouseArea {
                        id: insigniaMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: pane.toggleFold(insignia.modelData.line)
                    }
                    ToolTip.visible: insigniaMouse.containsMouse
                    ToolTip.delay: 500
                    ToolTip.text: "Clic para desplegar"
                }
            }
        }

        //: Con la condición del minimapa y no con `minimap.visible`, que es falso con la pestaña oculta:
        //: la raya salía del layout, el código ganaba 1 px y Qt re-maquetaba el archivo entero al
        //: cambiar de pestaña (3 s con 100.000 líneas, medido).
        Rectangle {
            visible: pane._conMinimapa
            Layout.preferredWidth: 1
            Layout.fillHeight: true
            color: theme.border
        }

        Minimap {
            id: minimap
            visible: pane._conMinimapa
            Layout.preferredWidth: Math.round(Math.max(64, Math.min(minimap.anchoMaximo, pane.width * 0.075)))
            Layout.fillHeight: true
            sourceText: pane._minimapText
            totalLines: editor.lineCount + pane._hidden
            language: pane.language
            fontFamily: pane.fontFamily
            viewportColor: theme.raised
            borderColor: theme.border_strong
            conditionalColor: pane.conditionalColor
            keywordColorValue: pane.keywordColorValue
            commentColorValue: pane.commentColorValue
            stringColorValue: pane.stringColorValue
            numberColorValue: pane.numberColorValue
            functionColorValue: pane.functionColorValue
            decoratorColorValue: pane.decoratorColorValue
            viewStartLine: { pane._foldRevision; return pane._lineAtRow(body.contentY / pane.lineHeight + 1); }
            viewEndLine: { pane._foldRevision; return pane._lineAtRow((body.contentY + body.height) / pane.lineHeight); }
            onJumpToLine: function(line) {
                var y = (pane._rowOf(Math.max(1, Math.round(line))) - 1) * pane.lineHeight - body.height / 2;
                body.contentY = Math.max(0, Math.min(body.contentHeight - body.height, y));
            }
        }
    }

    // Hermano del `RowLayout`, no hijo de `body`: `body` recorta
    // (`clip: true`) todo lo que se salga de su borde, y una sugerencia
    // pedida cerca del final de una línea larga —o de la última línea
    // visible— se cortaría a la mitad ahí dentro. Aquí, en las
    // coordenadas de `pane` directamente, no la recorta nadie.
    //: Su sombra, de hermana (la lista recorta a sus hijas): flota igual que la barra de buscar.
    //: Aparece y se va de golpe, como la lista: al escribir no se anima nada.
    Rectangle {
        visible: completionPopup.visible
        z: 999
        x: completionPopup.x - 2; y: completionPopup.y + 3
        width: completionPopup.width + 4; height: completionPopup.height + 4
        radius: completionPopup.radius + 2
        color: "#33000000"
    }
    Rectangle {
        id: completionPopup
        visible: false
        z: 1000
        width: Math.max(260, Math.min(460, pane.width - 16))
        height: listaCompletar.height + 6 + (detalleCompletar.visible ? detalleCompletar.height + 7 : 0)
        radius: theme.radius_small + 1
        color: theme.overlay
        border.width: 1
        border.color: theme.border_strong
        clip: true

        property var candidates: []
        property int selectedIndex: 0
        readonly property var elegido: candidates.length > 0
                                       ? candidates[Math.max(0, Math.min(selectedIndex, candidates.length - 1))] : null

        function _html(t) { return String(t).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); }
        function marcado(t, marcas) {
            if (!marcas || !marcas.length) return completionPopup._html(t);
            var out = "", hasta = 0;
            for (var k = 0; k < marcas.length; k++) {
                var a = Math.max(hasta, marcas[k][0]), b = Math.min(t.length, marcas[k][1]);
                if (b <= a) continue;
                out += completionPopup._html(t.substring(hasta, a)) + "<b><font color='" + theme.ink + "'>"
                     + completionPopup._html(t.substring(a, b)) + "</font></b>";
                hasta = b;
            }
            return out + completionPopup._html(t.substring(hasta));
        }
        function colorDe(c) {
            if (c.kind === "keyword") return theme.info;
            if (c.kind === "snippet") return theme.ink_dim;
            if (c.kind === "word") return theme.ink_faint;
            var t = ({"clase": "#4EC9B0", "componente": "#4EC9B0", "enum": "#4EC9B0", "tabla": "#4EC9B0",
                      "método": "#B180D7", "función": "#B180D7", "señal": "#B180D7", "propiedad": "#75BEFF",
                      "variable": "#75BEFF", "alias": "#75BEFF", "id": "#9CDCFE"})[c.tipo];
            return t || theme.ink_dim;
        }

        ListView {
            id: listaCompletar
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: 3
            height: Math.min(10, count) * 22
            model: completionPopup.candidates
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            currentIndex: completionPopup.selectedIndex
            highlightMoveDuration: 0
            ScrollBar.vertical: ThinScrollBar {}

            delegate: Rectangle {
                id: filaCompletar
                required property var modelData
                required property int index
                width: ListView.view.width
                height: 22
                radius: 3
                color: index === completionPopup.selectedIndex ? theme.raised : "transparent"
                Rectangle {
                    id: letraCompletar
                    x: 6
                    anchors.verticalCenter: parent.verticalCenter
                    width: 13
                    height: 13
                    radius: 3
                    color: "transparent"
                    border.width: 1
                    border.color: completionPopup.colorDe(filaCompletar.modelData)
                    Text {
                        anchors.centerIn: parent
                        text: filaCompletar.modelData.kind === "symbol" ? (filaCompletar.modelData.letra || "·")
                            : filaCompletar.modelData.kind === "keyword" ? "k"
                            : filaCompletar.modelData.kind === "snippet" ? "▤" : "w"
                        color: completionPopup.colorDe(filaCompletar.modelData)
                        font.pixelSize: 8
                        font.family: theme.mono
                        font.weight: Font.DemiBold
                    }
                }
                Text {
                    anchors.left: letraCompletar.right
                    anchors.leftMargin: 7
                    anchors.right: detalleFila.left
                    anchors.rightMargin: 8
                    anchors.verticalCenter: parent.verticalCenter
                    text: completionPopup.marcado(filaCompletar.modelData.text, filaCompletar.modelData.marcas)
                    textFormat: Text.StyledText
                    elide: Text.ElideRight
                    color: theme.ink_dim
                    font.pixelSize: theme.small
                    font.family: theme.mono
                }
                Text {
                    id: detalleFila
                    anchors.right: parent.right
                    anchors.rightMargin: 8
                    anchors.verticalCenter: parent.verticalCenter
                    width: Math.min(implicitWidth, filaCompletar.width * 0.4)
                    text: filaCompletar.modelData.detalle || ""
                    elide: Text.ElideLeft
                    color: theme.ink_faint
                    font.pixelSize: theme.tiny
                    font.family: theme.ui
                }
                MouseArea {
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onEntered: completionPopup.selectedIndex = filaCompletar.index
                    onClicked: pane._acceptCompletion()
                }
            }
        }

        // La elegida: su firma y lo que dice su comentario (si es del proyecto).
        Column {
            id: detalleCompletar
            readonly property var c: completionPopup.elegido
            visible: !!c && !!(c.firma || c.doc)
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: listaCompletar.bottom
            anchors.topMargin: 4
            anchors.leftMargin: 9
            anchors.rightMargin: 9
            spacing: 2
            Rectangle { width: parent.width; height: 1; color: theme.border }
            Text {
                width: parent.width
                visible: !!detalleCompletar.c && !!detalleCompletar.c.firma
                text: detalleCompletar.c ? detalleCompletar.c.firma || "" : ""
                elide: Text.ElideRight
                color: theme.ink_dim
                font.pixelSize: theme.tiny
                font.family: theme.mono
            }
            Text {
                width: parent.width
                visible: !!detalleCompletar.c && !!detalleCompletar.c.doc
                text: detalleCompletar.c ? detalleCompletar.c.doc || "" : ""
                wrapMode: Text.WordWrap
                maximumLineCount: 2
                elide: Text.ElideRight
                color: theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.ui
            }
        }
    }

    // La ficha del nombre bajo el ratón (ver `_pedirFicha`). Aquí, fuera del Flickable, como la
    // lista de completar: dentro se cortaría por el borde. Se va al escribir o desplazar.
    Connections {
        target: body
        function onContentYChanged() {
            if (pane.ficha !== null || pane._fichaRango !== null) pane.ocultarFicha();
            fijasTimer.restart();
        }
    }

    // ── cabeceras fijas: al desplazar, la clase o la función en la que se está queda arriba ──
    // Clic en una = saltar a ella. Hija del Flickable y no de su contenido: no se mueve con el texto.
    //: [{line, text, x}] de fuera adentro (como mucho tres).
    property var cabecerasFijas: []
    function _calcularFijas() {
        if (pane.esImagen || body.contentY <= 1) {
            if (pane.cabecerasFijas.length) pane.cabecerasFijas = [];
            return;
        }
        var primera = pane._filaEn(body.contentY - editor.y);
        var fijas = [];
        // Dos vueltas: lo que tapan las propias cabeceras también cuenta como «ya no se ve».
        for (var vuelta = 0; vuelta < 2; vuelta++) {
            var fila = primera + fijas.length;
            var todas = tools.enclosingHeaders(pane._mapeado ? tools.lineOfRow(fila) : fila).slice(-3);
            fijas = [];
            for (var i = 0; i < todas.length; i++)
                if (pane._rowOf(todas[i].line) < primera + fijas.length + 1) fijas.push(todas[i]);
        }
        var salida = [];
        for (var k = 0; k < fijas.length; k++) {
            var ini = tools.inicioDeLinea(fijas[k].line);
            var lim = tools.limitesDeLinea(ini);
            var crudo = tools.texto(lim.start, lim.end);
            var sangria = crudo.length - crudo.replace(/^\s+/, "").length;
            salida.push({line: fijas[k].line, text: fijas[k].text, x: editor.positionToRectangle(ini + sangria).x});
        }
        if (JSON.stringify(salida) !== JSON.stringify(pane.cabecerasFijas)) pane.cabecerasFijas = salida;
    }
    Timer { id: fijasTimer; interval: 30; onTriggered: pane._calcularFijas() }
    Column {
        id: fijasVista
        parent: body
        z: 20
        width: body.width
        visible: pane.cabecerasFijas.length > 0
        Repeater {
            model: pane.cabecerasFijas
            delegate: Rectangle {
                id: fija
                required property var modelData
                width: fijasVista.width
                height: pane.lineHeight
                color: fijaRaton.containsMouse ? theme.raised : theme.background
                Text {
                    x: editor.x + fija.modelData.x - body.contentX
                    width: Math.max(0, fija.width - x - 8)
                    anchors.verticalCenter: parent.verticalCenter
                    text: fija.modelData.text
                    textFormat: Text.PlainText
                    font.family: pane.fontFamily
                    font.pixelSize: pane.fontPx
                    color: theme.ink
                    elide: Text.ElideRight
                }
                MouseArea {
                    id: fijaRaton
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: pane.jumpTo(fija.modelData.line)
                }
            }
        }
        Rectangle { width: fijasVista.width; height: 1; color: theme.border }
    }
    Rectangle {
        id: firmaCard
        readonly property point ancla: {
            pane.firmaViva; editor.cursorRectangle; body.contentY; body.contentX;
            var r = editor.cursorRectangle;
            return editor.mapToItem(pane, r.x, r.y);
        }
        visible: pane.firmaViva !== null && editor.activeFocus
        z: 950
        width: Math.min(firmaTexto.implicitWidth + 16, pane.width - 16)
        height: firmaColumna.implicitHeight + 8
        x: Math.max(8, Math.min(ancla.x - 12, pane.width - width - 8))
        y: ancla.y - height - 3 >= 0 ? ancla.y - height - 3 : ancla.y + pane.lineHeight + 3
        radius: theme.radius_small + 1
        color: theme.overlay
        border.width: 1
        border.color: theme.border_strong
        Column {
            id: firmaColumna
            x: 8
            y: 4
            width: firmaCard.width - 16
            spacing: 2
            Text {
                id: firmaTexto
                width: Math.min(implicitWidth, pane.width - 32)
                text: pane.firmaViva ? pane.firmaViva.html : ""
                textFormat: Text.StyledText
                color: theme.ink_dim
                font.pixelSize: theme.small
                font.family: theme.mono
                elide: Text.ElideRight
            }
            Text {
                visible: text !== ""
                width: parent.width
                text: pane.firmaViva ? String(pane.firmaViva.doc).split("\n")[0] : ""
                textFormat: Text.PlainText
                color: theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.ui
                elide: Text.ElideRight
            }
        }
    }
    component FichaEnlace: Item {
        id: enlace
        property string texto
        property string tecla
        signal pulsado()
        implicitWidth: filaEnlace.implicitWidth
        implicitHeight: filaEnlace.implicitHeight
        Row {
            id: filaEnlace
            spacing: 4
            Text {
                text: enlace.texto
                color: theme.ink
                font.pixelSize: theme.tiny
                font.family: theme.ui
                font.underline: enlaceRaton.containsMouse
            }
            Text { text: enlace.tecla; color: theme.ink_faint; font.pixelSize: theme.tiny; font.family: theme.ui }
        }
        MouseArea {
            id: enlaceRaton
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: enlace.pulsado()
        }
    }
    Rectangle {
        id: fichaCard
        readonly property bool encima: fichaRatonCard.hovered
        readonly property var f: pane.ficha
        readonly property point ancla: {
            pane.ficha;
            if (!pane._fichaRango) return Qt.point(0, 0);
            var r = editor.positionToRectangle(pane._fichaRango[0]);
            return editor.mapToItem(pane, r.x, r.y);
        }
        visible: f !== null && pane._fichaRango !== null
        z: 900
        //: Aparece con fundido y 4 px de bajada (190 ms); cambiar de símbolo con la ficha ya
        //: abierta no la vuelve a animar.
        onVisibleChanged: if (visible && theme.reducedMotion !== true) entradaFicha.restart()
        transform: Translate { id: fichaY }
        ParallelAnimation {
            id: entradaFicha
            NumberAnimation { target: fichaCard; property: "opacity"; from: 0; to: 1; duration: theme.normal; easing.type: Easing.OutCubic }
            NumberAnimation { target: fichaY; property: "y"; from: -4; to: 0; duration: theme.normal; easing.type: Easing.OutCubic }
        }
        Rectangle { z: -1; x: -1; y: 1; width: parent.width + 2; height: parent.height + 2; radius: parent.radius + 1; color: "#33000000" }
        Rectangle { z: -2; x: -3; y: 4; width: parent.width + 6; height: parent.height + 6; radius: parent.radius + 3; color: "#1a000000" }
        width: Math.min(480, pane.width - 16)
        height: fichaColumna.implicitHeight + 12
        x: Math.max(8, Math.min(ancla.x - 8, pane.width - width - 8))
        y: ancla.y + pane.lineHeight + height + 6 <= pane.height ? ancla.y + pane.lineHeight + 2
                                                                  : Math.max(4, ancla.y - height - 2)
        radius: theme.radius_small + 1
        color: theme.overlay
        border.width: 1
        border.color: theme.border_strong

        HoverHandler {
            id: fichaRatonCard
            onHoveredChanged: if (hovered) fichaSalida.stop(); else fichaSalida.restart()
        }
        Column {
            id: fichaColumna
            x: 8
            y: 6
            width: fichaCard.width - 16
            spacing: 4
            Row {
                width: parent.width
                spacing: 6
                Rectangle {
                    anchors.verticalCenter: parent.verticalCenter
                    width: 13
                    height: 13
                    radius: 3
                    color: "transparent"
                    border.width: 1
                    border.color: theme.ink_dim
                    Text {
                        anchors.centerIn: parent
                        text: fichaCard.f ? (fichaCard.f.letra || "·") : ""
                        color: theme.ink_dim
                        font.pixelSize: 8
                        font.family: theme.mono
                        font.weight: Font.DemiBold
                    }
                }
                Text {
                    width: parent.width - 19
                    text: fichaCard.f ? (fichaCard.f.firma || fichaCard.f.nombre || "") : ""
                    textFormat: Text.PlainText
                    color: theme.ink
                    font.pixelSize: theme.small
                    font.family: theme.mono
                    elide: Text.ElideRight
                }
            }
            Text {
                visible: !!(fichaCard.f && fichaCard.f.doc)
                width: parent.width
                text: fichaCard.f ? (fichaCard.f.doc || "") : ""
                textFormat: Text.PlainText
                color: theme.ink_dim
                font.pixelSize: theme.small
                font.family: theme.ui
                wrapMode: Text.Wrap
                maximumLineCount: 4
                elide: Text.ElideRight
            }
            Text {
                width: parent.width
                text: {
                    var f = fichaCard.f;
                    if (!f) return "";
                    return f.tipo + " · " + f.rel + ":" + f.linea
                           + (f.defs > 1 ? " · " + f.defs + " definiciones" : "")
                           + " · " + f.usos + (f.usos === 1 ? " uso" : " usos") + " en " + f.archivos
                           + (f.archivos === 1 ? " archivo" : " archivos");
                }
                textFormat: Text.PlainText
                color: theme.ink_faint
                font.pixelSize: theme.tiny
                font.family: theme.ui
                elide: Text.ElideMiddle
            }
            Row {
                spacing: 14
                FichaEnlace {
                    texto: "Ir a la definición"
                    tecla: "F12 · Ctrl+clic"
                    onPulsado: { var f = pane.ficha; pane.ocultarFicha(); if (f) pane._goTo(f.ruta, f.linea); }
                }
                FichaEnlace {
                    texto: "Todo lo relacionado"
                    tecla: "Alt+F12"
                    onPulsado: {
                        var f = pane.ficha, linea = pane._fichaRango ? tools.lineaDe(pane._fichaRango[0]) : pane.currentLine;
                        pane.ocultarFicha();
                        if (f) pane.relacionadoPedido(f.corto, linea);
                    }
                }
            }
        }
    }

    // ── la burbuja del error: qué pasó, por qué y qué valían las variables ──
    // Compacta: una línea de título, el porqué y las variables en fichas.
    Rectangle {
        id: errorBubble
        readonly property var err: pane.errorEjecucion
        readonly property real _debajo: aviso.height + pane._rowTop(pane._rowOf(pane.lineaEjecucion) + 1) - body.contentY + 3
        visible: pane.ejecucionError && err !== null && pane.lineaEjecucion > 0 && !pane._burbujaErrorCerrada
                 && _debajo > 0 && _debajo < pane.height
        z: 1001
        x: gutter.width + 8
        y: _debajo + height <= pane.height - 4 ? _debajo : Math.max(4, _debajo - height - pane.lineHeight - 6)
        width: Math.min(500, pane.width - x - 16)
        height: errorColumna.implicitHeight + 12
        radius: 6
        color: theme.overlay
        border.width: 1
        border.color: Qt.rgba(pane._rojo.r, pane._rojo.g, pane._rojo.b, 0.55)

        Rectangle {
            width: 2
            height: parent.height - 10
            anchors.verticalCenter: parent.verticalCenter
            x: 1
            radius: 1
            color: theme.danger
        }

        ColumnLayout {
            id: errorColumna
            anchors.fill: parent
            anchors.leftMargin: 10
            anchors.rightMargin: 6
            anchors.topMargin: 6
            anchors.bottomMargin: 6
            spacing: 3

            RowLayout {
                Layout.fillWidth: true
                spacing: 6
                Text {
                    Layout.fillWidth: true
                    elide: Text.ElideRight
                    text: errorBubble.err ? errorBubble.err.tipo + "  ·  línea " + pane.lineaEjecucion
                                            + (errorBubble.err.mensaje ? "  ·  " + errorBubble.err.mensaje : "") : ""
                    color: theme.danger
                    font.pixelSize: theme.small
                    font.family: theme.ui
                    font.weight: Font.DemiBold
                }
                IconButton {
                    width: 18
                    height: 18
                    implicitHeight: 18
                    leftPadding: 4
                    rightPadding: 4
                    iconName: "close"
                    iconSize: 9
                    quiet: true
                    tip: "Ocultar la explicación (la línea sigue marcada)"
                    onClicked: pane._burbujaErrorCerrada = true
                }
            }
            Text {
                Layout.fillWidth: true
                text: errorBubble.err ? errorBubble.err.explicacion : ""
                wrapMode: Text.WordWrap
                color: theme.ink
                font.pixelSize: theme.small
                font.family: theme.ui
            }
            Flow {
                Layout.fillWidth: true
                Layout.topMargin: 2
                visible: pane.variablesEjecucion.length > 0
                spacing: 4
                Repeater {
                    model: pane.variablesEjecucion.slice(0, 8)
                    delegate: Rectangle {
                        required property var modelData
                        height: 16
                        width: Math.min(errorColumna.width, chipTexto.implicitWidth + 10)
                        radius: 3
                        color: theme.surface
                        border.width: 1
                        border.color: theme.border
                        Text {
                            id: chipTexto
                            anchors.left: parent.left
                            anchors.leftMargin: 5
                            anchors.right: parent.right
                            anchors.rightMargin: 5
                            anchors.verticalCenter: parent.verticalCenter
                            elide: Text.ElideRight
                            textFormat: Text.PlainText
                            text: modelData.nombre + " = " + modelData.valor
                            color: theme.ink_dim
                            font.pixelSize: theme.tiny
                            font.family: pane.fontFamily
                        }
                    }
                }
            }
        }
    }

    // ── la burbuja de un cambio de git: lo que había y «Revertir» ─────────
    Rectangle {
        id: gitBubble
        readonly property var marca: pane.gitPeek
        readonly property int _filaIni: marca ? pane._rowOf(marca.line) : 1
        readonly property int _filaFin: marca && marca.kind !== "deleted"
                                        ? pane._rowOf(marca.line + marca.count - 1) : _filaIni
        readonly property real _debajo: aviso.height + pane._rowTop(_filaFin + 1) - body.contentY + 4
        readonly property var _viejas: marca && marca.old !== "" ? marca.old.split("\n") : []
        visible: marca !== null
        z: 1000
        x: gutter.width + 10
        y: _debajo + height <= pane.height - 4 ? _debajo
           : Math.max(4, _debajo - height - pane.lineHeight * (_filaFin - _filaIni + 1) - 8)
        width: Math.min(560, pane.width - x - 16)
        height: gitColumna.implicitHeight + 14
        radius: theme.radius
        color: theme.overlay
        border.width: 1
        border.color: theme.border_strong

        ColumnLayout {
            id: gitColumna
            anchors.fill: parent
            anchors.margins: 7
            spacing: 6

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Rectangle {
                    Layout.preferredWidth: 3
                    Layout.preferredHeight: 14
                    radius: 1
                    color: !gitBubble.marca ? "transparent"
                         : gitBubble.marca.kind === "added" ? theme.positive
                         : gitBubble.marca.kind === "deleted" ? theme.danger : theme.info
                }
                Text {
                    Layout.fillWidth: true
                    elide: Text.ElideRight
                    color: theme.ink
                    font.pixelSize: theme.small
                    font.family: theme.ui
                    text: {
                        var m = gitBubble.marca;
                        if (!m) return "";
                        var n = function(k) { return k + (k === 1 ? " línea" : " líneas"); };
                        if (m.kind === "added") return n(m.count) + " nueva" + (m.count === 1 ? "" : "s") + " desde el último commit";
                        if (m.kind === "deleted") return n(m.oldCount) + " borrada" + (m.oldCount === 1 ? "" : "s");
                        return "Cambiado: " + n(m.oldCount) + " antes, " + n(m.count) + " ahora";
                    }
                }
                BotonBarra {
                    text: "Revertir"
                    iconName: "back"
                    iconSize: 11
                    tip: "Dejar este trozo como está en el último commit (se deshace con Ctrl+Z)"
                    onClicked: pane.revertGitChange(gitBubble.marca)
                }
                BotonBarra {
                    iconName: "close"
                    iconSize: 11
                    tip: "Cerrar  (Esc)"
                    onClicked: pane.gitPeek = null
                }
            }
            Rectangle {
                visible: gitBubble._viejas.length > 0
                Layout.fillWidth: true
                Layout.preferredHeight: viejasTexto.implicitHeight + 10
                radius: theme.radius_small
                color: Qt.rgba(pane._rojo.r, pane._rojo.g, pane._rojo.b, 0.10)
                clip: true
                Text {
                    id: viejasTexto
                    x: 8
                    y: 5
                    width: parent.width - 16
                    textFormat: Text.PlainText
                    wrapMode: Text.NoWrap
                    elide: Text.ElideRight
                    maximumLineCount: 15
                    color: theme.ink_dim
                    font.pixelSize: Math.max(10, pane.fontPx - 1)
                    font.family: pane.fontFamily
                    text: gitBubble._viejas.slice(0, 14).join("\n")
                          + (gitBubble._viejas.length > 14 ? "\n… y " + (gitBubble._viejas.length - 14) + " más" : "")
                }
            }
        }
    }

    // ── abriendo un archivo grande: progreso arriba, sin tocar el código ──
    //: Una raya de 2 px que se llena (escala, no ancho) y una etiqueta «Abriendo · 40 %».
    //: Sólo existe mientras llegan los tramos: en reposo no se pinta nada.
    Item {
        id: progresoCarga
        readonly property real fraccion: pane._lineasAlAbrir > 0
                                         ? Math.min(1, pane._lineasCargadas / pane._lineasAlAbrir) : 0
        visible: opacity > 0
        opacity: pane.cargando ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: theme.normal } }
        z: 950
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.topMargin: aviso.height
        height: 26
        Rectangle {
            width: parent.width
            height: 2
            color: theme.accent
            opacity: 0.85
            transform: Scale {
                xScale: progresoCarga.fraccion
                Behavior on xScale { NumberAnimation { duration: theme.normal; easing.type: Easing.OutCubic } }
            }
        }
        Rectangle {
            anchors.right: parent.right
            anchors.rightMargin: 10
            anchors.top: parent.top
            anchors.topMargin: 8
            width: textoCarga.implicitWidth + 16
            height: 20
            radius: theme.radius_small
            color: theme.overlay
            border.width: 1
            border.color: theme.border_strong
            Text {
                id: textoCarga
                anchors.centerIn: parent
                text: "Abriendo · " + Math.round(progresoCarga.fraccion * 100) + " %"
                color: theme.ink_dim
                font.pixelSize: theme.small
                font.family: theme.ui
                font.features: { "tnum": 1 }
            }
        }
    }

    // ── buscar / reemplazar en este archivo (Ctrl+F) ────────────────────
    // Hermana del `RowLayout`, como `completionPopup`: flota encima del
    // editor sin que nadie la recorte.
    Rectangle {
        id: findBar
        visible: pane.findVisible
        z: 1000
        anchors.top: parent.top
        anchors.right: parent.right
        anchors.margins: 10
        width: Math.max(260, Math.min(420, pane.width - 24))
        height: findColumn.implicitHeight + 12
        radius: theme.radius
        color: theme.overlay
        border.width: 1
        border.color: theme.border_strong

        onVisibleChanged: if (visible) {
            findField.forceActiveFocus();
            if (theme.reducedMotion !== true) entradaBuscar.restart();
        }
        //: Baja 6 px con fundido al abrirse (190 ms); al cerrarse, de golpe.
        transform: Translate { id: buscarY }
        ParallelAnimation {
            id: entradaBuscar
            NumberAnimation { target: findBar; property: "opacity"; from: 0; to: 1; duration: theme.normal; easing.type: Easing.OutCubic }
            NumberAnimation { target: buscarY; property: "y"; from: -6; to: 0; duration: theme.normal; easing.type: Easing.OutCubic }
        }
        //: Flota sobre el código: sombra en dos capas (elevación) bajo el borde.
        Rectangle { z: -1; x: -1; y: 1; width: parent.width + 2; height: parent.height + 2; radius: parent.radius + 1; color: "#33000000" }
        Rectangle { z: -2; x: -3; y: 4; width: parent.width + 6; height: parent.height + 6; radius: parent.radius + 3; color: "#1a000000" }

        ColumnLayout {
            id: findColumn
            anchors.fill: parent
            anchors.margins: 6
            spacing: 4

            RowLayout {
                Layout.fillWidth: true
                spacing: 6
                TextField {
                    id: findField
                    HoverHandler { cursorShape: Qt.IBeamCursor }
                    Layout.fillWidth: true
                    text: pane.findQuery
                    placeholderText: "Buscar en el archivo…"
                    font.family: theme.mono
                    font.pixelSize: theme.small
                    color: theme.ink
                    selectByMouse: true
                    background: Rectangle {
                        color: theme.surface
                        radius: theme.radius_small
                        border.width: 1
                        border.color: findField.activeFocus ? theme.accent : theme.border
                    }
                    onTextChanged: { pane.findQuery = text; pane._recomputeFindMatches(); }
                    Keys.onPressed: function(event) {
                        if (event.key === Qt.Key_Escape) {
                            pane.closeFind();
                            event.accepted = true;
                        } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                            if (event.modifiers & Qt.ShiftModifier) pane.findPrevious();
                            else pane.findNext();
                            event.accepted = true;
                        }
                    }
                }
                Text {
                    text: pane.findQuery.length === 0 ? ""
                        : pane._findPositions.length > 0
                            ? (pane.findCurrent + 1) + "/" + pane._findPositions.length
                            : "0/0"
                    color: theme.ink_faint
                    font.pixelSize: theme.small
                    font.family: theme.mono
                }
                //: Distinguir mayúsculas. Con texto en vez de icono a
                //: propósito: «Aa» es lo que enseña este interruptor en
                //: todos los editores, y un icono nuevo aquí habría que
                //: aprenderlo.
                BotonBarra {
                    text: "Aa"
                    active: pane.findCaseSensitive
                    tip: pane.findCaseSensitive
                         ? "Distinguiendo mayúsculas y minúsculas"
                         : "Sin distinguir mayúsculas y minúsculas"
                    onClicked: {
                        pane.findCaseSensitive = !pane.findCaseSensitive;
                        pane._recomputeFindMatches();
                    }
                }
                BotonBarra {
                    iconName: "back"
                    iconSize: 12
                    tip: "Anterior  (Mayús+Intro)"
                    enabled: pane._findPositions.length > 0
                    onClicked: pane.findPrevious()
                }
                BotonBarra {
                    iconName: "forward"
                    iconSize: 12
                    tip: "Siguiente  (Intro)"
                    enabled: pane._findPositions.length > 0
                    onClicked: pane.findNext()
                }
                BotonBarra {
                    iconName: "close"
                    iconSize: 12
                    tip: "Cerrar  (Esc)"
                    onClicked: pane.closeFind()
                }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 6
                TextField {
                    id: replaceField
                    HoverHandler { cursorShape: Qt.IBeamCursor }
                    Layout.fillWidth: true
                    placeholderText: "Reemplazar por…"
                    font.family: theme.mono
                    font.pixelSize: theme.small
                    color: theme.ink
                    selectByMouse: true
                    background: Rectangle {
                        color: theme.surface
                        radius: theme.radius_small
                        border.width: 1
                        border.color: replaceField.activeFocus ? theme.accent : theme.border
                    }
                    Keys.onPressed: function(event) {
                        if (event.key === Qt.Key_Escape) {
                            pane.closeFind();
                            event.accepted = true;
                        } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                            pane.replaceCurrent(replaceField.text);
                            event.accepted = true;
                        }
                    }
                }
                BotonBarra {
                    text: "Uno"
                    tip: "Reemplazar la coincidencia actual"
                    enabled: pane._findPositions.length > 0
                    onClicked: pane.replaceCurrent(replaceField.text)
                }
                BotonBarra {
                    text: "Todo"
                    tip: "Reemplazar todas las coincidencias"
                    enabled: pane._findPositions.length > 0
                    onClicked: pane.replaceAll(replaceField.text)
                }
            }
        }
    }

    //: Otra versión del archivo, encima del texto (que sigue debajo, intacto y editable al volver).
    Loader {
        id: comparacionLoader
        anchors.fill: parent
        z: 90
        active: pane.comparando
        onLoaded: item.forceActiveFocus()
        sourceComponent: Component {
            DiffVista {
                historia: pane.historia
                comparacion: pane.comparacion
                fontFamily: pane.fontFamily
                fontPx: pane.fontPx
                language: pane.language
                conditionalColor: pane.conditionalColor
                keywordColorValue: pane.keywordColorValue
                commentColorValue: pane.commentColorValue
                stringColorValue: pane.stringColorValue
                numberColorValue: pane.numberColorValue
                functionColorValue: pane.functionColorValue
                decoratorColorValue: pane.decoratorColorValue
                onCerrar: pane.cerrarComparacion()
                onCambiarModo: function(modo) { pane.abrirComparacion(pane.comparacion.commit, modo, 0); }
                onAlternarCompleto: {
                    pane.comparacion = Object.assign({}, pane.comparacion, {completo: !pane.comparacion.completo});
                    pane._pedirComparacion();
                }
                onAplicar: function(k) { pane.aplicarBloque(k); }
                onRestaurarTodo: pane.restaurarComparacion()
                onIrALinea: function(linea) { pane.cerrarComparacion(); pane.jumpTo(linea); }
                onDeshacer: pane.deshacerDesdeComparacion()
            }
        }
    }

    //: Una imagen no se edita: el visor tapa el panel entero (margen, minimapa, búsqueda).
    Loader {
        anchors.fill: parent
        z: 100
        active: pane.esImagen
        sourceComponent: Component {
            VisorImagen {
                ruta: pane.diskPath
                sello: pane.diskStamp
            }
        }
    }
}
