// MenusCode.qml — la barra de menús de CODE (Archivo, Editar, Ver…).
//
// Aparte de CodeEditor.qml para crearla DESPUÉS del primer fotograma (ver `menusCarga`):
// son ~2.000 objetos, ~0,28 s medidos de los ~0,65 s de crear la ventana. Lo que usa
// (`root`, `openTabsModel`, los diálogos…) es de CodeEditor: llega por su contexto.
import QtQuick
import QtQuick.Controls.Basic

BarraMenus {
    id: titleMenus

    ThemedMenu {
        id: fileMenu
        title: "Archivo"
        menuWidth: 270
        itemHeight: 22
        checkColumn: true
        property int dirtyTabs: 0
        onAboutToShow: fileMenu.dirtyTabs = root._dirtyCount()

        MenuAction { text: "Nuevo archivo de texto"; hint: root.textoAtajo("archivo.nuevo"); onTriggered: root.newUntitled() }
        MenuAction {
            text: "Nuevo archivo…"
            hint: root.textoAtajo("archivo.nuevoEnCarpeta")
            enabled: !root._nothingOpen
            onTriggered: root._newEntry("file")
        }
        MenuAction {
            text: "Nueva carpeta…"
            enabled: !root._nothingOpen
            onTriggered: root._newEntry("folder")
        }
        MenuAction { text: "Nueva ventana"; hint: root.textoAtajo("ventana.nueva"); onTriggered: ipc.send("code", { cmd: "newWindow" }) }
        MenuLine {}
        MenuAction { text: "Abrir archivo…"; hint: root.textoAtajo("archivo.abrir"); onTriggered: root.showOpenFile() }
        MenuAction { text: "Abrir carpeta…"; hint: root.textoAtajo("carpeta.abrir"); onTriggered: openFolderDialog.open() }
        ThemedMenu {
            id: recentMenu
            title: "Abrir reciente"
            menuWidth: 340
            itemHeight: 22
            checkColumn: true
            onAboutToShow: root._recents = app.recentCodeSessions()

            MenuAction {
                text: "Reabrir editor cerrado"
                hint: root.textoAtajo("pestana.reabrir")
                enabled: root._closedTabs.length > 0
                onTriggered: root.reopenClosedTab()
            }
            MenuLine {}
            ThemedMenuItem {
                text: "No hay nada reciente"
                enabled: false
                visible: root._recents.length === 0
                height: visible ? implicitHeight : 0
            }
            Repeater {
                model: root._recents
                delegate: ThemedMenuItem {
                    required property var modelData
                    text: modelData.label
                    enabled: modelData.exists
                    onTriggered: root.openRecent(modelData)
                }
            }
            MenuLine {}
            MenuAction {
                text: "Limpiar abiertos recientemente"
                enabled: root._recents.length > 0
                onTriggered: { app.clearRecentCodeSessions(); root._recents = []; }
            }
        }
        ThemedMenu {
            title: "Cambiar de proyecto"
            menuWidth: 215
            itemHeight: 22
            checkColumn: true
            ThemedMenuItem {
                text: "No hay proyectos indexados"
                enabled: false
                visible: app.projects.names.length === 0
                height: visible ? implicitHeight : 0
            }
            Repeater {
                model: app.projects.names
                delegate: ThemedMenuItem {
                    required property string modelData
                    text: modelData
                    marked: !root.standalone && app.projects.current === modelData
                    onTriggered: root.openProject(modelData)
                }
            }
        }
        MenuLine {}
        MenuAction { text: "Guardar"; hint: root.textoAtajo("archivo.guardar"); enabled: openTabsModel.count > 0; onTriggered: root.save() }
        MenuAction { text: "Guardar como…"; hint: root.textoAtajo("archivo.guardarComo"); enabled: openTabsModel.count > 0; onTriggered: root.saveAs() }
        MenuAction { text: "Guardar todo"; hint: root.textoAtajo("archivo.guardarTodo"); enabled: fileMenu.dirtyTabs > 0; onTriggered: root.saveAll() }
        MenuLine {}
        MenuAction {
            text: "Codificación del archivo…"
            enabled: root.path !== "" && root.language !== "Imagen"
            onTriggered: root.orden("archivo.codificacion")
        }
        MenuAction {
            text: "Saltos de línea del archivo…"
            enabled: root.path !== "" && root.language !== "Imagen"
            onTriggered: root.orden("archivo.saltos")
        }
        MenuLine {}
        MenuAction {
            text: "Autoguardado"
            checkable: true
            checked: root.autosaveEnabled
            onTriggered: root.toggleAutosave()
        }
        ThemedMenu {
            title: "Preferencias"
            menuWidth: 250
            itemHeight: 22
            checkColumn: true
            MenuAction { text: "Apariencia del editor…"; onTriggered: colorsDialog.open() }
            MenuAction { text: "Atajos de teclado…"; onTriggered: atajosDialog.cargar().abrir() }
            MenuAction {
                text: "Comandos rápidos de la terminal…"
                onTriggered: { manageCommandsDialog.reload(); manageCommandsDialog.open(); }
            }
            MenuLine {}
            MenuAction { text: "Abrir la carpeta de datos de Chimera"; onTriggered: app.openDataFolder() }
        }
        MenuLine {}
        MenuAction {
            text: "Revertir archivo"
            enabled: root.dirty && root._activePane() !== null && !root._activePane().untitled
            onTriggered: root.revertFile()
        }
        MenuAction {
            text: "Cerrar editor"
            hint: root.textoAtajo("pestana.cerrar")
            enabled: openTabsModel.count > 0
            onTriggered: root.closeTab(root.currentIndex)
        }
        MenuAction {
            text: "Cerrar todas las pestañas"
            hint: root.textoAtajo("pestana.cerrarTodas")
            enabled: openTabsModel.count > 0
            onTriggered: root.closeAllTabs()
        }
        MenuAction { text: "Cerrar carpeta"; hint: root.textoAtajo("carpeta.cerrar"); enabled: !root._nothingOpen; onTriggered: root.closeFolder() }
        MenuAction { text: "Cerrar ventana"; hint: "Alt+F4"; onTriggered: root.close() }
        MenuLine {}
        MenuAction { text: "Ver en ANÁLISIS"; hint: root.textoAtajo("analisis.ver"); onTriggered: root.openInAnalysis() }
        MenuAction { text: "Ir al launcher"; onTriggered: root.returnToLauncher() }
        MenuAction { text: "Salir"; onTriggered: root.exitApp() }
    }

    ThemedMenu {
        title: "Editar"
        menuWidth: 250
        itemHeight: 22
        checkColumn: true
        MenuAction {
            text: "Deshacer"
            hint: "Ctrl+Z"
            enabled: root._activePane() ? root._activePane().canUndo : false
            onTriggered: { var p = root._activePane(); if (p) p.undo(); }
        }
        MenuAction {
            text: "Rehacer"
            hint: "Ctrl+Y"
            enabled: root._activePane() ? root._activePane().canRedo : false
            onTriggered: { var p = root._activePane(); if (p) p.redo(); }
        }
        MenuLine {}
        MenuAction {
            text: "Buscar en el archivo"
            hint: root.textoAtajo("buscar.archivo")
            enabled: root.path !== ""
            onTriggered: { var p = root._paneEditable(); if (p) p.openFind(); }
        }
        MenuAction { text: "Buscar en el proyecto"; hint: root.textoAtajo("buscar.proyecto"); onTriggered: root.openSearch() }
        MenuAction {
            text: "Reemplazar en el proyecto"
            hint: root.textoAtajo("buscar.reemplazarProyecto")
            enabled: !root._nothingOpen
            onTriggered: root.openReplace()
        }
        MenuLine {}
        MenuAction {
            text: "Comentar línea"
            hint: root.textoAtajo("linea.comentar")
            enabled: root.path !== ""
            onTriggered: { var p = root._paneEditable(); if (p) p.toggleComment(); }
        }
        MenuAction {
            text: "Duplicar línea"
            hint: root.textoAtajo("linea.duplicar")
            enabled: root.path !== ""
            onTriggered: { var p = root._paneEditable(); if (p) p.duplicateLine(); }
        }
        MenuAction {
            text: "Subir línea"
            hint: root.textoAtajo("linea.subir")
            enabled: root.path !== ""
            onTriggered: { var p = root._paneEditable(); if (p) p.moveLineUp(); }
        }
        MenuAction {
            text: "Bajar línea"
            hint: root.textoAtajo("linea.bajar")
            enabled: root.path !== ""
            onTriggered: { var p = root._paneEditable(); if (p) p.moveLineDown(); }
        }
        MenuLine {}
        MenuAction {
            text: "Plegar bloque"
            hint: root.textoAtajo("codigo.plegar")
            enabled: root.path !== ""
            onTriggered: { var p = root._paneEditable(); if (p) p.fold(); }
        }
        MenuAction {
            text: "Desplegar bloque"
            hint: root.textoAtajo("codigo.desplegar")
            enabled: root.path !== ""
            onTriggered: { var p = root._paneEditable(); if (p) p.unfold(); }
        }
        MenuAction {
            text: "Plegar todo"
            hint: root.textoAtajo("codigo.plegarTodo")
            enabled: root.path !== ""
            onTriggered: { var p = root._paneEditable(); if (p) p.foldAll(); }
        }
        MenuAction {
            text: "Desplegar todo"
            hint: root.textoAtajo("codigo.desplegarTodo")
            enabled: root.path !== ""
            onTriggered: { var p = root._paneEditable(); if (p) p.unfoldAll(); }
        }
        MenuLine {}
        MenuAction {
            text: "Añadir cursor arriba"
            hint: root.textoAtajo("cursor.arriba")
            enabled: root.path !== ""
            onTriggered: { var p = root._paneEditable(); if (p) p.addCursorVertical(-1); }
        }
        MenuAction {
            text: "Añadir cursor abajo"
            hint: root.textoAtajo("cursor.abajo")
            enabled: root.path !== ""
            onTriggered: { var p = root._paneEditable(); if (p) p.addCursorVertical(1); }
        }
        MenuAction {
            text: "Un cursor en cada aparición"
            hint: root.textoAtajo("cursor.apariciones")
            enabled: root.path !== ""
            onTriggered: { var p = root._paneEditable(); if (p) p.cursorsAtOccurrences(); }
        }
        MenuAction {
            text: "Un cursor en la siguiente aparición"
            hint: root.textoAtajo("cursor.siguiente")
            enabled: root.path !== ""
            onTriggered: root.orden("cursor.siguiente")
        }
        MenuLine {}
        MenuAction {
            text: "Ir a la llave pareja"
            hint: root.textoAtajo("codigo.parejaLlave")
            enabled: root.path !== ""
            onTriggered: root.orden("codigo.parejaLlave")
        }
        MenuAction {
            text: "Renombrar símbolo…"
            hint: root.textoAtajo("codigo.renombrar")
            enabled: root.path !== ""
            onTriggered: { var p = root._paneEditable(); if (p) p.renameSymbol(); }
        }
        MenuLine {}
        //: Cada una actúa sobre lo elegido (o sobre el archivo entero, según la orden): ver `ui/transformar.py`.
        ThemedMenu {
            id: transformarMenu
            title: "Transformar el texto"
            menuWidth: 330
            itemHeight: 22
            checkColumn: true
            readonly property bool puede: root.path !== "" && root.language !== "Imagen"
            MenuAction { text: "Ordenar líneas (A → Z)"; enabled: transformarMenu.puede; onTriggered: root.orden("texto.ordenarAsc") }
            MenuAction { text: "Ordenar líneas (Z → A)"; enabled: transformarMenu.puede; onTriggered: root.orden("texto.ordenarDesc") }
            MenuAction { text: "Quitar líneas repetidas"; enabled: transformarMenu.puede; onTriggered: root.orden("texto.quitarRepetidas") }
            MenuAction { text: "Unir líneas"; enabled: transformarMenu.puede; onTriggered: root.orden("texto.unirLineas") }
            MenuLine {}
            MenuAction { text: "Pasar a MAYÚSCULAS"; enabled: transformarMenu.puede; onTriggered: root.orden("texto.mayusculas") }
            MenuAction { text: "Pasar a minúsculas"; enabled: transformarMenu.puede; onTriggered: root.orden("texto.minusculas") }
            MenuLine {}
            MenuAction { text: "Quitar los espacios sobrantes al final de las líneas"; enabled: transformarMenu.puede; onTriggered: root.orden("texto.recortarEspacios") }
            MenuAction { text: "Convertir la sangría a espacios"; enabled: transformarMenu.puede; onTriggered: root.orden("texto.sangriaEspacios") }
            MenuAction { text: "Convertir la sangría a tabulaciones"; enabled: transformarMenu.puede; onTriggered: root.orden("texto.sangriaTabs") }
            MenuLine {}
            MenuAction { text: "Dar formato al JSON"; enabled: transformarMenu.puede; onTriggered: root.orden("texto.jsonFormatear") }
            MenuAction { text: "Compactar el JSON"; enabled: transformarMenu.puede; onTriggered: root.orden("texto.jsonCompactar") }
        }
        MenuAction {
            text: "Sangría del archivo…"
            enabled: root.path !== "" && root.language !== "Imagen"
            onTriggered: root.orden("sangria.cambiar")
        }
    }

    ThemedMenu {
        title: "Ver"
        menuWidth: 250
        itemHeight: 22
        checkColumn: true
        MenuAction {
            text: "Árbol de archivos"
            hint: root.textoAtajo("vista.arbol")
            checkable: true
            checked: root.suelto("archivos") ? root.espacio.abiertos.archivos !== false : root.sidebarOpen
            onTriggered: root.alternarArchivos()
        }
        MenuAction {
            text: "BUSCAR: nombres, funciones y comentarios"
            hint: root.textoAtajo("buscar.simbolos")
            checkable: true
            checked: root._buscarALaVista
            onTriggered: root._buscarALaVista ? root.ocultarBuscar() : root.buscarSimbolos("", "")
        }
        MenuAction {
            text: "Esquema"
            checkable: true
            checked: root.outlineOpen
            onTriggered: root.outlineOpen = !root.outlineOpen
        }
        MenuAction {
            text: "Minimapa"
            checkable: true
            checked: root.minimapOpen
            onTriggered: root.minimapOpen = !root.minimapOpen
        }
        MenuAction {
            text: "Ajuste de línea" + (root.path ? "  (" + root._extension(root.path) + ")" : "")
            hint: root.textoAtajo("vista.ajuste")
            checkable: true
            checked: root.path !== "" && root._extAjuste.indexOf(root._extension(root.path)) >= 0
            enabled: root.path !== "" && root.language !== "Imagen"
            onTriggered: root.alternarAjuste()
        }
        MenuAction {
            text: "Terminal"
            hint: root.textoAtajo("terminal.alternar")
            checkable: true
            checked: root.terminalOpen
            onTriggered: root.terminalOpen = !root.terminalOpen
        }
        MenuAction {
            text: "Problemas del proyecto"
            checkable: true
            checked: root.referencesOpen && root.referencesMode === "problems"
            onTriggered: root.toggleProblems()
        }
        MenuAction {
            text: "Quién usa cada declaración"
            checkable: true
            checked: root.mostrarUsos
            onTriggered: root.toggleUsos()
        }
        MenuAction {
            text: "Historia del archivo"
            hint: root.textoAtajo("historia.ver")
            checkable: true
            checked: root._historiaVisible
            enabled: root.path !== ""
            onTriggered: root.toggleHistoria()
        }
        MenuAction {
            text: "Quién escribió la línea actual"
            checkable: true
            checked: root.mostrarAutoria
            onTriggered: root.toggleAutoria()
        }
        MenuLine {}
        MenuAction {
            text: "Enfoque: sólo el código"
            hint: root.textoAtajo("vista.enfoque")
            checkable: true
            checked: root.modoEnfoque
            enabled: !root.modoMini
            onTriggered: root.alternarEnfoque()
        }
        MenuAction {
            text: "Modo mini"
            hint: root.textoAtajo("vista.mini")
            checkable: true
            checked: root.modoMini
            onTriggered: root.alternarMini()
        }
        MenuAction {
            text: "Siempre por encima"
            hint: root.textoAtajo("vista.encima")
            checkable: true
            checked: root.siempreEncima
            onTriggered: root.siempreEncima = !root.siempreEncima
        }
        ThemedMenu {
            title: "Paneles en su propia ventana"
            menuWidth: 230
            itemHeight: 22
            checkColumn: true
            Repeater {
                model: ["archivos", "buscar", "esquema", "terminal", "resultados"]
                delegate: ThemedMenuItem {
                    required property var modelData
                    text: modelData.charAt(0).toUpperCase() + modelData.slice(1)
                    marked: root.suelto(modelData)
                    onTriggered: root.suelto(modelData) ? root.acoplarPanel(modelData) : root.soltarPanel(modelData)
                }
            }
            MenuLine {}
            MenuAction {
                text: "Devolver todos a la ventana"
                enabled: Object.keys(root.espacio.sueltos).length > 0
                onTriggered: root.acoplarTodo()
            }
        }
        MenuLine {}
        MenuAction {
            text: root.dividido ? "Llevar la pestaña a la otra mitad" : "Dividir el editor"
            hint: root.textoAtajo("editor.dividir")
            enabled: openTabsModel.count > 1
            onTriggered: root.dividirEditor()
        }
        MenuAction {
            text: "Unir las dos mitades"
            hint: root.textoAtajo("editor.unir")
            enabled: root.dividido
            onTriggered: root.unirMitades()
        }
        MenuLine {}
        MenuAction { text: "Acercar"; hint: root.textoAtajo("vista.acercar"); onTriggered: root.zoomIn() }
        MenuAction { text: "Alejar"; hint: root.textoAtajo("vista.alejar"); onTriggered: root.zoomOut() }
        MenuAction { text: "Restablecer el zoom"; hint: root.textoAtajo("vista.restablecer"); onTriggered: root.zoomReset() }
        MenuLine {}
        MenuAction { text: "Apariencia del editor…"; onTriggered: colorsDialog.open() }
    }

    ThemedMenu {
        title: "Ir"
        menuWidth: 250
        itemHeight: 22
        checkColumn: true
        MenuAction { text: "Ir a un archivo…"; hint: root.textoAtajo("paleta.archivos"); onTriggered: root.abrirPaleta("") }
        MenuAction {
            text: "Ir a un símbolo del archivo…"
            hint: root.textoAtajo("paleta.simbolos")
            enabled: root.path !== ""
            onTriggered: root.abrirPaleta("@")
        }
        MenuAction { text: "Todas las órdenes…"; hint: root.textoAtajo("paleta.ordenes"); onTriggered: root.abrirPaleta(">") }
        MenuLine {}
        MenuAction {
            text: "Ir a la línea…"
            hint: root.textoAtajo("ir.linea")
            enabled: root.path !== "" && root.language !== "Imagen"
            onTriggered: root.irALinea()
        }
        MenuAction {
            text: "Ir a la definición"
            hint: root.textoAtajo("codigo.definicion")
            enabled: root.path !== ""
            onTriggered: { var p = root._paneEditable(); if (p) p.goToDefinition(); }
        }
        MenuAction {
            text: "Buscar referencias"
            hint: root.textoAtajo("codigo.referencias")
            enabled: root.path !== ""
            onTriggered: { var p = root._paneEditable(); if (p) p.findReferences(); }
        }
        MenuAction {
            text: "Posibles usos"
            hint: root.textoAtajo("codigo.usos")
            enabled: root.path !== ""
            onTriggered: { var p = root._paneEditable(); if (p) p.possibleUses(); }
        }
        MenuLine {}
        MenuAction {
            text: "Pestaña siguiente"
            hint: root.textoAtajo("pestana.siguiente")
            enabled: openTabsModel.count > 1
            onTriggered: root._cycleTab(1)
        }
        MenuAction {
            text: "Pestaña anterior"
            hint: root.textoAtajo("pestana.anterior")
            enabled: openTabsModel.count > 1
            onTriggered: root._cycleTab(-1)
        }
    }

    ThemedMenu {
        title: "Ejecutar"
        menuWidth: 280
        itemHeight: 22
        checkColumn: true
        MenuAction {
            text: depuracion.estado === "pausa" ? "Continuar" : "Ejecutar (para en errores y puntos)"
            hint: root.textoAtajo("ejecutar.depurar")
            enabled: depuracion.estado === "pausa" || (root._esPython && !root.depurando)
            onTriggered: root.continuarOEjecutar()
        }
        MenuAction {
            text: root._esPython ? "Ejecutar sin pausas" : "Ejecutar o reiniciar el proyecto"
            hint: root.textoAtajo("ejecutar.seguido")
            enabled: root._esPython ? !root.depurando : !root._nothingOpen
            onTriggered: root.orden("ejecutar.seguido")
        }
        MenuAction {
            text: depuracion.estado === "pausa" ? "Pasar por encima" : "Ejecutar paso a paso"
            hint: root.textoAtajo("ejecutar.paso")
            enabled: depuracion.estado === "pausa" || (root._esPython && !root.depurando)
            onTriggered: root.pasoOSobre()
        }
        MenuAction {
            text: "Entrar en la función"
            hint: root.textoAtajo("ejecutar.entrar")
            enabled: depuracion.estado === "pausa" && depuracion.motivo !== "error"
            onTriggered: root.ordenDepuracion("entrar")
        }
        MenuAction {
            text: "Salir de la función"
            hint: root.textoAtajo("ejecutar.salir")
            enabled: depuracion.estado === "pausa" && depuracion.motivo !== "error"
            onTriggered: root.ordenDepuracion("salir")
        }
        MenuLine {}
        MenuAction {
            text: "Reiniciar"
            hint: root.textoAtajo("ejecutar.reiniciar")
            enabled: root._ejecutando !== "" || root._terminalReiniciable
            onTriggered: root.orden("ejecutar.reiniciar")
        }
        MenuAction {
            text: "Detener"
            hint: root.textoAtajo("ejecutar.detener")
            enabled: root.depurando || root._terminalCorriendo
            onTriggered: root.orden("ejecutar.detener")
        }
        MenuLine {}
        MenuAction {
            text: "Poner o quitar punto de parada"
            hint: root.textoAtajo("ejecutar.punto")
            enabled: root.path !== ""
            onTriggered: { var p = root._paneEditable(); if (p) p.toggleBreakpointHere(); }
        }
        MenuAction {
            text: "Quitar todos los puntos de parada"
            enabled: root._listaPuntos.length > 0
            onTriggered: root.quitarTodosLosPuntos()
        }
        MenuLine {}
        MenuAction {
            text: "SQL en Chimera DB: la sentencia del cursor"
            hint: root.textoAtajo("sql.actual")
            enabled: root._esSql
            onTriggered: root.ejecutarSqlEnDb("actual")
        }
        MenuAction {
            text: "SQL en Chimera DB: lo elegido o todo"
            hint: root.textoAtajo("sql.todo")
            enabled: root._esSql
            onTriggered: root.ejecutarSqlEnDb("todo")
        }
        MenuAction {
            text: "Elegir la base de este archivo…"
            enabled: root._esSql
            onTriggered: root.elegirBaseSql("")
        }
        MenuLine {}
        MenuAction {
            text: "Compilar el proyecto"
            hint: root.textoAtajo("proyecto.compilar")
            enabled: !root._nothingOpen
            onTriggered: root.compilarProyecto()
        }
        MenuAction {
            text: "Ejecutar el proyecto"
            hint: root.textoAtajo("proyecto.ejecutar")
            enabled: !root._nothingOpen
            onTriggered: root.ejecutarProyecto()
        }
        MenuAction {
            text: "Configurar compilar y ejecutar…"
            enabled: !root._nothingOpen
            onTriggered: root.configurarTareas("")
        }
    }

    ThemedMenu {
        title: "Terminal"
        menuWidth: 250
        itemHeight: 22
        checkColumn: true
        MenuAction { text: "Nueva terminal"; hint: root.textoAtajo("terminal.nueva"); onTriggered: root.newTerminal("") }
        MenuAction {
            text: "Dividir: todas a la vista"
            checkable: true
            checked: terminalCarga.item ? terminalCarga.item.split : false
            onTriggered: {
                var terminal = root._terminal(); terminal.split = !terminal.split;
                root.terminalOpen = true;
            }
        }
        MenuAction {
            text: "Cargar mi perfil de PowerShell"
            checkable: true
            checked: root.terminalProfile
            onTriggered: root.toggleTerminalProfile()
        }
        MenuLine {}
        MenuAction {
            text: "Comandos del proyecto…"
            onTriggered: {
                root.terminalOpen = true;
                root._terminal().showCommandPalette();
            }
        }
        MenuAction {
            text: "Comandos rápidos…"
            onTriggered: {
                quickCommandsMenu.reload();
                quickCommandsMenu.popup(titleMenus, 0, titleMenus.height + 2);
            }
        }
        MenuAction {
            text: "Gestionar comandos…"
            onTriggered: {
                manageCommandsDialog.reload();
                manageCommandsDialog.open();
            }
        }
        MenuLine {}
        MenuAction {
            text: "Puertos: compartir un puerto…"
            onTriggered: root.mostrarPuertos(0)
        }
    }
}
