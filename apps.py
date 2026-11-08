"""
apps.py — las apps de Chimera, en UN sitio.

Cada app es un .exe sobre la misma carpeta (`packaging/chimera.spec`) y el
nombre del .exe decide qué ventana abre (`chimera.py`). Antes, la lista estaba
copiada a mano en una decena de archivos; ahora la leen todos de aquí. Lo que
no puede leer Python —el instalador de Inno y las fichas del launcher— lo
vigila `pruebas/test_apps.py`: una app nueva que falte ahí hace fallar las pruebas.

Sólo biblioteca estándar y nada que tarde en importarse: lo usa también
`entrega_rapida.py`, el camino que pasa un encargo sin cargar Qt.
"""
from __future__ import annotations

from collections import namedtuple

#: rol          nombre interno: tuberías, registros, prefs, `appRole` en QML
#: comando      `python chimera.py <comando>` en desarrollo
#: exe          el .exe instalado (sin extensión)
#: alias        su copia con nombre corto, para Win+R y la terminal
#: titulo       nombre de la aplicación y de su acceso en el menú Inicio
#: nombre       como se la nombra en los avisos («No se pudo abrir CODE»)
#: icono        .ico de la ventana y del .exe, en `icon/`
#: imagen       su sello en PNG, en `icon/` (tarjetas del launcher)
#: qml          su ventana raíz, en `ui/qml/`
#: aumid        AppUserModelID: su propio botón en la barra de tareas
#: descripcion  la «Descripción» del .exe en Propiedades
App = namedtuple("App", "rol comando exe alias titulo nombre icono imagen qml aumid descripcion")

APPS = (
    App("launcher", "gui", "Chimera", "ch", "Chimera", "el launcher", "Chimera.ico",
        "chimera-sello.png", "LauncherApp.qml", "Losif24.Chimera.Launcher", "Chimera — launcher"),
    App("code", "code", "ChimeraCode", "ch-code", "Chimera CODE", "CODE", "ChimeraCode.ico",
        "chimera-code.png", "CodeApp.qml", "Losif24.Chimera.Code", "Chimera CODE — editor"),
    App("analysis", "analisis", "ChimeraAnalisis", "ch-an", "Chimera ANÁLISIS", "ANÁLISIS",
        "ChimeraAnalisis.ico", "chimera-analisis.png", "Main.qml", "Losif24.Chimera.Analysis",
        "Chimera ANÁLISIS — grafo"),
    App("db", "db", "ChimeraDB", "ch-db", "Chimera DB", "DB", "ChimeraDB.ico", "chimera-db.png",
        "DbApp.qml", "Losif24.Chimera.Db", "Chimera DB — bases de datos"),
    App("r", "r", "ChimeraR", "ch-r", "Chimera R", "R", "ChimeraR.ico", "chimera-r.png",
        "RApp.qml", "Losif24.Chimera.R", "Chimera R — análisis de datos"),
    App("terminal", "terminal", "ChimeraTerminal", "ch-t", "Chimera Terminal", "TERMINAL",
        "ChimeraTerminal.ico", "chimera-terminal.png", "TerminalApp.qml", "Losif24.Chimera.Terminal",
        "Chimera Terminal — terminal"),
)

POR_ROL = {app.rol: app for app in APPS}
#: Las que abre el launcher, en el orden de sus pestañas.
VENTANAS = tuple(app.rol for app in APPS if app.rol != "launcher")


def por_exe(nombre: str) -> App | None:
    """La app de un .exe por su nombre sin extensión (`ChimeraCode`, `ch-code`…)."""
    nombre = nombre.lower()
    for app in APPS:
        if nombre in (app.exe.lower(), app.alias):
            return app
    return None
