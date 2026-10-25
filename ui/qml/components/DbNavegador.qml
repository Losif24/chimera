// DbNavegador.qml — las bases abiertas y lo que tienen dentro, en árbol:
// base › Tablas › cada tabla (y lo mismo con las vistas).
//
// Un solo ListView con el árbol aplanado en filas: ligero con cientos de tablas
// y sin árboles de Qt anidados. Lo desplegado se recuerda mientras dura la ventana.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Rectangle {
    id: navegador

    //: [{ruta, nombre, motor, tamanoTexto}] (ver `DbApp.bases`).
    property var bases: []
    //: {ruta: esquema | {error}} (ver `DbApp.esquemas`).
    property var esquemas: ({})
    property int actual: -1
    //: La tabla que se está viendo (se resalta), «ruta|tabla».
    property string abierta: ""
    //: Las conexiones guardadas a servidores (ver `db/conexiones.py`); las no abiertas salen abajo.
    //: Las del servidor de Chimera (`propio`) van en su sección.
    property var conexiones: []
    //: El del servidor de Chimera (ver `ui/db_servidor.py:estado`).
    property var servidorEstado: ({})

    signal elegir(int indice)
    signal abrirTabla(string ruta, string tabla, string vista)
    signal nuevaConsulta(string ruta, string texto)
    signal cerrarBase(int indice)
    signal abrirBase()
    signal nuevaConexion(string motor)
    signal conectarPerfil(string id)
    signal editarConexion(string id)
    signal borrarConexion(string id)
    //: «salud» o «diagrama» de una base (ver `DbApp.abrirEstudio`).
    signal estudiar(string ruta, string que)
    //: Dónde se usa esa tabla en el código del proyecto (ver `DbUsos`).
    signal usos(string ruta, string tabla)
    //: Todas las tablas de la base de un vistazo (ver `DbPanorama`).
    signal panorama(string ruta)
    //: El panel del servidor de Chimera (ver `DbServidor`).
    signal panelServidor()

    color: theme.surface

    property var _plegadas: ({})
    function _plegada(clave) { return !!navegador._plegadas[clave]; }
    function _alternar(clave) {
        var copia = Object.assign({}, navegador._plegadas);
        copia[clave] = !copia[clave];
        navegador._plegadas = copia;
    }

    readonly property var filas: {
        var salida = [], filtro = buscador.text.trim().toLowerCase();
        for (var i = 0; i < navegador.bases.length; i++) {
            var b = navegador.bases[i];
            var esquema = navegador.esquemas[b.ruta];
            salida.push({ tipo: "base", nivel: 0, ruta: b.ruta, nombre: b.nombre, indice: i, servidor: !!b.servidor,
                          produccion: !!b.produccion, id: b.id || "",
                          detalle: b.produccion ? "PRODUCCIÓN" : b.propio ? "CHIMERA" : b.tamanoTexto,
                          plegada: navegador._plegada(b.ruta) });
            if (navegador._plegada(b.ruta) && !filtro) continue;
            if (!esquema) { salida.push({ tipo: "nota", nivel: 1, texto: "leyendo el esquema…" }); continue; }
            if (esquema.error) { salida.push({ tipo: "nota", nivel: 1, texto: esquema.error }); continue; }
            var grupos = [["tabla", "Tablas"], ["vista", "Vistas"]];
            for (var g = 0; g < grupos.length; g++) {
                var objetos = esquema.tablas.filter(function(t) {
                    return t.tipo === grupos[g][0] && (!filtro || t.nombre.toLowerCase().indexOf(filtro) >= 0);
                });
                if (objetos.length === 0) continue;
                var clave = b.ruta + "|" + grupos[g][0];
                salida.push({ tipo: "grupo", nivel: 1, ruta: b.ruta, nombre: grupos[g][1], detalle: String(objetos.length),
                              clave: clave, plegada: navegador._plegada(clave) && !filtro });
                if (navegador._plegada(clave) && !filtro) continue;
                for (var k = 0; k < objetos.length; k++)
                    salida.push({ tipo: "objeto", nivel: 2, ruta: b.ruta, nombre: objetos[k].nombre,
                                  esVista: objetos[k].tipo === "vista", nombreSql: objetos[k].nombre_sql || "",
                                  detalle: objetos[k].columnas.length + (objetos[k].columnas.length === 1 ? " col" : " cols") });
            }
        }
        var abiertas = {};
        for (var a = 0; a < navegador.bases.length; a++) abiertas[navegador.bases[a].ruta] = true;
        // El servidor de Chimera, siempre a la vista (es la puerta para dejar XAMPP), y sus bases no abiertas.
        var e = navegador.servidorEstado || {};
        var propias = navegador.conexiones.filter(function(c) {
            return c.propio && !abiertas[c.ruta] && (!filtro || c.nombre.toLowerCase().indexOf(filtro) >= 0);
        });
        if (!filtro || propias.length) {
            salida.push({ tipo: "servidor", nivel: 0, nombre: "Servidor de Chimera", clave: "|servidor",
                          detalle: e.ocupado ? "trabajando…" : !e.creado ? "sin instalar" : e.enMarcha ? "en marcha" : "apagado",
                          enMarcha: !!e.enMarcha, plegada: navegador._plegada("|servidor") && !filtro });
            if (!navegador._plegada("|servidor") || filtro)
                for (var s = 0; s < propias.length; s++)
                    salida.push({ tipo: "perfil", nivel: 1, id: propias[s].id, nombre: propias[s].nombre,
                                  ruta: propias[s].ruta, propio: true, detalle: "" });
        }
        // Las conexiones guardadas que no están abiertas: un clic las abre.
        var libres = navegador.conexiones.filter(function(c) {
            return !c.propio && !abiertas[c.ruta] && (!filtro || c.nombre.toLowerCase().indexOf(filtro) >= 0);
        });
        if (libres.length) {
            salida.push({ tipo: "grupo", nivel: 0, nombre: "Conexiones guardadas", detalle: String(libres.length),
                          clave: "|conexiones", plegada: navegador._plegada("|conexiones") && !filtro });
            if (!navegador._plegada("|conexiones") || filtro)
                for (var c = 0; c < libres.length; c++)
                    salida.push({ tipo: "perfil", nivel: 0, id: libres[c].id, nombre: libres[c].nombre, ruta: libres[c].ruta,
                                  detalle: libres[c].produccion ? "PRODUCCIÓN"
                                           : libres[c].motor === "mysql" ? "MySQL" : "PostgreSQL" });
        }
        return salida;
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        RowLayout {
            Layout.fillWidth: true
            Layout.preferredHeight: theme.db_pestana || 34
            Layout.leftMargin: 14
            Layout.rightMargin: 8
            RotuloSeccion {
                text: "BASES" + (navegador.bases.length ? "  " + navegador.bases.length : "")
                bottomPadding: 0
                Layout.fillWidth: true
            }
            IconButton {
                id: masBoton
                iconName: "plus"
                quiet: true
                iconSize: 14
                tip: "Abrir un archivo o conectar a un servidor"
                onClicked: menuNueva.popup(masBoton, 0, masBoton.height + 2)
            }
        }

        FilterField {
            id: buscador
            visible: navegador.bases.length > 0 || navegador.conexiones.length > 0
            Layout.fillWidth: true
            Layout.leftMargin: 8
            Layout.rightMargin: 8
            Layout.bottomMargin: 6
            compact: true
            escLimpia: true
            placeholder: "filtrar tablas…"
        }

        ListView {
            id: lista
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            model: navegador.filas
            ScrollBar.vertical: ThinScrollBar {}
            delegate: Rectangle {
                id: fila
                required property var modelData
                readonly property bool elegida: modelData.tipo === "base" ? modelData.indice === navegador.actual
                                                : modelData.tipo === "objeto" && navegador.abierta === modelData.ruta + "|" + modelData.nombre
                width: ListView.view.width
                height: modelData.tipo === "base" || modelData.tipo === "servidor" ? (theme.db_arbol_base || 34) : (theme.db_arbol || 26)
                color: fila.elegida ? theme.accent_soft : filaRaton.containsMouse && modelData.tipo !== "nota" ? theme.raised : "transparent"

                Icon {
                    id: flecha
                    visible: fila.modelData.tipo === "base" || fila.modelData.tipo === "grupo" || fila.modelData.tipo === "servidor"
                    x: 6 + fila.modelData.nivel * 14
                    anchors.verticalCenter: parent.verticalCenter
                    name: fila.modelData.plegada ? "chevron-right" : "chevron-down"
                    size: 10
                    tint: theme.ink_faint
                }
                Icon {
                    id: icono
                    visible: fila.modelData.tipo !== "grupo" && fila.modelData.tipo !== "nota"
                    opacity: fila.modelData.tipo === "perfil" ? 0.6 : 1
                    x: 20 + fila.modelData.nivel * 14
                    anchors.verticalCenter: parent.verticalCenter
                    name: fila.modelData.tipo === "objeto" ? (fila.modelData.esVista ? "eye" : "table") : "database"
                    size: fila.modelData.tipo === "objeto" ? 13 : 15
                    tint: fila.elegida ? theme.ink : theme.ink_dim
                }
                Text {
                    anchors.left: parent.left
                    anchors.leftMargin: (fila.modelData.tipo === "grupo" ? 20 : fila.modelData.tipo === "nota" ? 22 : 40)
                                        + fila.modelData.nivel * 14
                    anchors.right: detalle.left
                    anchors.rightMargin: 6
                    anchors.verticalCenter: parent.verticalCenter
                    text: fila.modelData.tipo === "nota" ? fila.modelData.texto : fila.modelData.nombre
                    elide: Text.ElideMiddle
                    color: fila.modelData.tipo === "nota" || fila.modelData.tipo === "perfil" ? theme.ink_faint
                           : fila.modelData.tipo === "grupo" ? theme.ink_faint
                           : fila.elegida ? theme.ink : theme.ink_dim
                    font.pixelSize: fila.modelData.tipo === "grupo" ? theme.tiny
                                    : fila.modelData.tipo === "base" || fila.modelData.tipo === "servidor" ? theme.body : theme.small
                    font.family: theme.ui
                    font.weight: fila.modelData.tipo === "base" || fila.modelData.tipo === "grupo" || fila.modelData.tipo === "servidor"
                                 ? Font.DemiBold : Font.Normal
                    font.letterSpacing: fila.modelData.tipo === "grupo" ? 1 : 0
                    font.capitalization: fila.modelData.tipo === "grupo" ? Font.AllUppercase : Font.MixedCase
                    font.italic: fila.modelData.tipo === "nota"
                }
                Text {
                    id: detalle
                    anchors.right: parent.right
                    anchors.rightMargin: 10
                    anchors.verticalCenter: parent.verticalCenter
                    text: fila.modelData.detalle || ""
                    color: fila.modelData.enMarcha ? theme.ink : theme.ink_faint
                    font.pixelSize: theme.tiny
                    font.family: theme.ui
                }
                MouseArea {
                    id: filaRaton
                    anchors.fill: parent
                    hoverEnabled: true
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    onClicked: function(evento) {
                        var d = fila.modelData;
                        if (evento.button === Qt.RightButton) {
                            if (d.tipo === "base") {
                                menuBase.indice = d.indice; menuBase.ruta = d.ruta;
                                menuBase.servidor = d.servidor; menuBase.id = d.id;
                                menuBase.popup();
                            }
                            if (d.tipo === "perfil") { menuPerfil.id = d.id; menuPerfil.propio = !!d.propio; menuPerfil.popup(); }
                            if (d.tipo === "servidor") menuServidor.popup();
                            if (d.tipo === "objeto") {
                                menuObjeto.ruta = d.ruta; menuObjeto.nombre = d.nombre; menuObjeto.nombreSql = d.nombreSql;
                                menuObjeto.popup();
                            }
                            return;
                        }
                        // La flecha pliega; el nombre abre el panorama de la base (todas sus tablas).
                        if (d.tipo === "base" && evento.x < flecha.x + 16) navegador._alternar(d.ruta);
                        else if (d.tipo === "base") { navegador.elegir(d.indice); navegador.panorama(d.ruta); }
                        else if (d.tipo === "grupo") navegador._alternar(d.clave);
                        else if (d.tipo === "servidor" && evento.x < flecha.x + 16) navegador._alternar(d.clave);
                        else if (d.tipo === "servidor") navegador.panelServidor();
                        else if (d.tipo === "objeto") navegador.abrirTabla(d.ruta, d.nombre, "datos");
                        else if (d.tipo === "perfil") navegador.conectarPerfil(d.id);
                    }
                }
            }
        }

        Text {
            visible: navegador.bases.length === 0 && navegador.conexiones.length === 0
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.margins: 14
            verticalAlignment: Text.AlignTop
            text: "Ninguna todavía. Abre un archivo SQLite (Ctrl+O o soltándolo en la ventana) o conecta a un servidor con el «+»."
            wrapMode: Text.WordWrap
            color: theme.ink_faint
            font.pixelSize: theme.small
            font.family: theme.ui
        }
    }

    ThemedMenu {
        id: menuObjeto
        property string ruta: ""
        property string nombre: ""
        //: Con las comillas de su motor (MySQL usa `…`; ahí "…" sería un texto) y su esquema.
        property string nombreSql: ""
        menuWidth: 240
        itemHeight: 26
        ThemedMenuItem { text: "Ver los datos"; onTriggered: navegador.abrirTabla(menuObjeto.ruta, menuObjeto.nombre, "datos") }
        ThemedMenuItem { text: "Ver la estructura"; onTriggered: navegador.abrirTabla(menuObjeto.ruta, menuObjeto.nombre, "estructura") }
        ThemedMenuItem { text: "Perfil de las columnas"; onTriggered: navegador.abrirTabla(menuObjeto.ruta, menuObjeto.nombre, "perfil") }
        ThemedMenuItem { text: "Gráfica"; onTriggered: navegador.abrirTabla(menuObjeto.ruta, menuObjeto.nombre, "grafica") }
        ThemedMenuItem { text: "Dónde se usa en el código"; onTriggered: navegador.usos(menuObjeto.ruta, menuObjeto.nombre) }
        ThemedMenuItem {
            text: "Consultar en el editor"
            onTriggered: navegador.nuevaConsulta(menuObjeto.ruta, "SELECT *\nFROM "
                + (menuObjeto.nombreSql || "\"" + menuObjeto.nombre.replace(/"/g, '""') + "\"") + "\nLIMIT 100;")
        }
        MenuLine {}
        ThemedMenuItem { text: "Copiar el nombre"; onTriggered: app.copyText(menuObjeto.nombre) }
    }

    ThemedMenu {
        id: menuBase
        property int indice: -1
        property string ruta: ""
        property bool servidor: false
        property string id: ""
        menuWidth: 260
        itemHeight: 26
        ThemedMenuItem { text: "Nueva consulta"; hint: "Ctrl+T"; onTriggered: navegador.nuevaConsulta(menuBase.ruta, "") }
        ThemedMenuItem { text: "Recargar el esquema"; onTriggered: app.recargarEsquema(menuBase.ruta) }
        MenuLine {}
        ThemedMenuItem { text: "Panorama: todas las tablas"; onTriggered: navegador.panorama(menuBase.ruta) }
        ThemedMenuItem { text: "Revisar la salud de la base"; onTriggered: navegador.estudiar(menuBase.ruta, "salud") }
        ThemedMenuItem { text: "Diagrama de tablas"; onTriggered: navegador.estudiar(menuBase.ruta, "diagrama") }
        ThemedMenuItem { text: "Diagrama entidad-relación"; onTriggered: navegador.estudiar(menuBase.ruta, "er") }
        ThemedMenuItem { text: "Modelo relacional"; onTriggered: navegador.estudiar(menuBase.ruta, "relacional") }
        MenuLine {}
        ThemedMenuItem {
            text: "Hacer una copia de seguridad"
            visible: !menuBase.servidor
            height: visible ? implicitHeight : 0
            onTriggered: app.copiaDeSeguridad(menuBase.ruta)
        }
        ThemedMenuItem {
            text: "Abrir la carpeta de copias"
            visible: !menuBase.servidor
            height: visible ? implicitHeight : 0
            onTriggered: app.abrirCopias(menuBase.ruta)
        }
        ThemedMenuItem {
            text: "Mostrar en la carpeta"
            visible: !menuBase.servidor
            height: visible ? implicitHeight : 0
            onTriggered: app.mostrarEnCarpeta(menuBase.ruta)
        }
        ThemedMenuItem {
            text: "Editar la conexión…"
            visible: menuBase.servidor
            height: visible ? implicitHeight : 0
            onTriggered: navegador.editarConexion(menuBase.id)
        }
        MenuLine {}
        ThemedMenuItem { text: "Cerrar la base"; onTriggered: navegador.cerrarBase(menuBase.indice) }
    }

    ThemedMenu {
        id: menuPerfil
        property string id: ""
        //: Una base del servidor de Chimera: no se edita ni se borra aquí (desde su panel).
        property bool propio: false
        menuWidth: 220
        itemHeight: 26
        ThemedMenuItem { text: "Conectar"; onTriggered: navegador.conectarPerfil(menuPerfil.id) }
        ThemedMenuItem {
            text: menuPerfil.propio ? "Panel del servidor" : "Editar…"
            onTriggered: menuPerfil.propio ? navegador.panelServidor() : navegador.editarConexion(menuPerfil.id)
        }
        MenuLine { visible: !menuPerfil.propio; height: visible ? implicitHeight : 0 }
        ThemedMenuItem {
            text: "Borrar la conexión…"
            visible: !menuPerfil.propio
            height: visible ? implicitHeight : 0
            onTriggered: navegador.borrarConexion(menuPerfil.id)
        }
    }

    ThemedMenu {
        id: menuServidor
        menuWidth: 240
        itemHeight: 26
        ThemedMenuItem { text: "Panel del servidor"; onTriggered: navegador.panelServidor() }
        ThemedMenuItem { text: "Importar de XAMPP…"; onTriggered: navegador.panelServidor() }
        MenuLine {}
        ThemedMenuItem {
            text: "Arrancarlo"
            enabled: !!navegador.servidorEstado.creado && !navegador.servidorEstado.enMarcha && !navegador.servidorEstado.ocupado
            onTriggered: servidor.arrancar()
        }
        ThemedMenuItem {
            text: "Apagarlo"
            enabled: !!navegador.servidorEstado.enMarcha && !navegador.servidorEstado.ocupado
            onTriggered: servidor.apagar()
        }
    }

    ThemedMenu {
        id: menuNueva
        menuWidth: 280
        itemHeight: 26
        ThemedMenuItem { text: "Abrir un archivo SQLite…"; hint: "Ctrl+O"; onTriggered: navegador.abrirBase() }
        MenuLine {}
        ThemedMenuItem { text: "Nueva conexión a PostgreSQL…"; onTriggered: navegador.nuevaConexion("postgres") }
        ThemedMenuItem { text: "Nueva conexión a MySQL…"; onTriggered: navegador.nuevaConexion("mysql") }
        MenuLine {}
        ThemedMenuItem { text: "Servidor de Chimera (bases de XAMPP)…"; onTriggered: navegador.panelServidor() }
    }
}
