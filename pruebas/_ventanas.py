"""
_ventanas.py — las ventanas de verdad, para `test_ventanas.py`.

Cada escenario corre en su propio proceso (Qt sólo admite una aplicación y
una plataforma por proceso) con `CHIMERA_HOME` en una carpeta temporal, y deja
el resultado en un JSON:

    python -m chimera.pruebas._ventanas carga  resultado.json   ventanas sin pantalla
    python -m chimera.pruebas._ventanas ipc    resultado.json   launcher + CODE + ANÁLISIS reales
    python -m chimera.pruebas._ventanas gpu    resultado.json   portada renderizada con la GPU
    python -m chimera.pruebas._ventanas editor resultado.json   plegar, cursores, git y reemplazar en CODE
    python -m chimera.pruebas._ventanas ejecutar resultado.json  F5 sobre un ejercicio de Python

No usa la red: `test_ventanas.py` pone `CHIMERA_SIN_RED`, y el actualizador no sale.
"""
from __future__ import annotations

import json
import os
import queue
import shutil
import sqlite3
import sys
import time
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEventLoop, QObject, QPoint, QPointF, Qt, QtMsgType, qInstallMessageHandler
from PySide6.QtGui import QGuiApplication, QWheelEvent
from PySide6.QtQml import QQmlExpression
from PySide6.QtTest import QTest

from ..cli.main import main as cli
from ..core.store import registry
from ..ui import app as uiapp
from ..ui import archivos_proyecto, ipc, tuneles
from ..ui.updater import Updater

#: Ruido de Qt que no es un fallo del programa.
INOFENSIVOS = ("QFontDatabase", "Note that Qt no longer ships fonts", "does not support raise()",
               "propagateSizeHints", "font families specified are invalid", "Using Qt multimedia with FFmpeg")

avisos: list[str] = []
checks: list[tuple[str, bool, str]] = []


def _escuchar(modo, _contexto, mensaje):
    if modo in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg) \
            and not any(r in mensaje for r in INOFENSIVOS):
        avisos.append(mensaje)


def check(nombre: str, ok, detalle="") -> None:
    checks.append((nombre, bool(ok), str(detalle)))


def esperar(ms: int, hasta=None) -> bool:
    """Deja correr el bucle de eventos `ms` (o hasta que `hasta()` sea cierto)."""
    limite = time.monotonic() + ms / 1000
    while time.monotonic() < limite:
        QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 50)
        if hasta is not None and hasta():
            return True
        time.sleep(0.01)
    return hasta() if hasta is not None else True


def js(ventana, expresion):
    e = QQmlExpression(ventana.engine.contextForObject(ventana.root), ventana.root, expresion)
    valor, _ = e.evaluate()
    if e.hasError():
        avisos.append(f"JS ({expresion[:60]}): {e.error().toString()}")
    return valor


def se_minimiza_desde_la_barra(ventana) -> bool:
    """Windows sólo minimiza al pulsar el botón de la barra de tareas si la ventana
    tiene WS_MINIMIZEBOX: la de marco nativo lo trae, una sin marco sólo con
    `WindowMinimizeButtonHint` (vale para cualquier ventana nueva)."""
    banderas = ventana.root.flags()
    return not (banderas & Qt.WindowType.FramelessWindowHint) \
        or bool(banderas & Qt.WindowType.WindowMinimizeButtonHint)


def _hijo_de_tipo(padre, tipo: str):
    """El primer descendiente cuyo tipo de QML empieza por `tipo` (`AsaVentana_QMLTYPE_3`…)."""
    for hijo in padre.childItems():
        if hijo.metaObject().className().startswith(tipo):
            return hijo
        encontrado = _hijo_de_tipo(hijo, tipo)
        if encontrado is not None:
            return encontrado
    return None


def ventana_sin_marco(v, raiz: str, app: str) -> None:
    """Lo que da `VentanaSinMarco` a una app con barra propia, con clics de verdad:
    nace maximizada al área útil, el hueco de la barra (`AsaVentana`) restaura y
    maximiza con doble clic, y el botón del medio (`BotonesVentana`) también."""
    area = js(v, f"pantallas.areaUtil({raiz}.x + 1, {raiz}.y + 1)")
    ancho = lambda: int(js(v, f"{raiz}.width"))  # noqa: E731
    maximizada = lambda: bool(js(v, f"{raiz}._isMaximized"))  # noqa: E731
    check(f"{app}: nace maximizada en el área útil", maximizada() and ancho() == area["width"],
          f"{ancho()} de {area['width']}")
    asa = _hijo_de_tipo(v.root.contentItem(), "AsaVentana")
    botones = _hijo_de_tipo(v.root.contentItem(), "BotonesVentana")
    check(f"{app}: su barra lleva el asa y los botones de ventana", asa is not None and botones is not None)
    if asa is None or botones is None:
        return

    def doble_clic_en_la_barra() -> None:
        # El hueco entre lo de la izquierda y lo de la derecha: ahí sólo está el asa.
        filas = sorted((h for h in asa.parentItem().childItems() if h.metaObject().className() == "QQuickRow"),
                       key=lambda h: h.x())
        izquierda = filas[0].x() + filas[0].width()
        punto = asa.mapToScene(QPointF((izquierda + filas[-1].x()) / 2, asa.height() / 2))
        QTest.mouseDClick(v.root, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, punto.toPoint())
        esperar(150)

    doble_clic_en_la_barra()
    check(f"{app}: doble clic en la barra la restaura", not maximizada() and ancho() < area["width"], ancho())
    doble_clic_en_la_barra()
    check(f"{app}: otro doble clic la maximiza", maximizada() and ancho() == area["width"], ancho())

    def clic_en_el_boton_del_medio() -> None:
        # Se mide cada vez: con otro ancho, los botones cambian de sitio.
        medio = botones.childItems()[1]
        centro = medio.mapToScene(QPointF(medio.width() / 2, medio.height() / 2)).toPoint()
        QTest.mouseClick(v.root, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, centro)
        esperar(150)

    clic_en_el_boton_del_medio()
    check(f"{app}: el botón de restaurar la restaura", not maximizada(), ancho())
    clic_en_el_boton_del_medio()
    check(f"{app}: y el de maximizar la maximiza", maximizada(), ancho())


def proyecto_demo() -> Path:
    raiz = registry.HOME / "demo"
    (raiz / "paquete").mkdir(parents=True, exist_ok=True)
    (raiz / "main.py").write_text("from paquete.util import doble\nprint(doble(2))\n", encoding="utf-8")
    (raiz / "paquete" / "__init__.py").write_text("", encoding="utf-8")
    (raiz / "paquete" / "util.py").write_text("def doble(x):\n    return 2 * x\n", encoding="utf-8")
    (raiz / "notas.md").write_text("# Notas\n", encoding="utf-8")
    # Sin buscar versiones al abrir el launcher.
    registry.HOME.mkdir(parents=True, exist_ok=True)
    (registry.HOME / "launcher_prefs.json").write_text('{"launcher.autoUpdate": "false"}', encoding="utf-8")
    cli(["index", str(raiz), "demo"])
    return raiz


def historial_falso(instalada: str) -> list[dict]:
    def release(tag):
        return {"tag_name": tag, "published_at": "2026-09-13T10:00:00Z", "body": "- notas",
                "assets": [{"name": f"ChimeraSetup-{tag[1:]}.exe", "size": 60_000_000,
                            "browser_download_url": "https://example.invalid/x"}]}
    return [release("v99.0.0"), release(f"v{instalada}"), release("v0.0.1")]


# ── escenarios ──────────────────────────────────────────────────────────────
def carga() -> None:
    demo = proyecto_demo().as_posix()

    v = uiapp.montar("launcher", ipc.Hub("launcher"), Updater())
    check("el launcher carga", v is not None)
    check("launcher: se minimiza desde la barra de tareas", se_minimiza_desde_la_barra(v))
    esperar(800)
    for pagina in ("library", "news", "settings", "home"):
        js(v, f"win.page = '{pagina}'")
        esperar(250)
        check(f"launcher: página {pagina}", js(v, "win.page") == pagina)
    js(v, "win.selectedApp = 'analysis'")
    esperar(250)
    check("launcher: biblioteca con el proyecto", js(v, "win.projectList.length") == 1)
    # Cada app en su puesto del carril (sale de `apps.py`), con Ctrl+1, Ctrl+2…
    check("launcher: una pestaña por app", js(v, "app.apps.join(',')") == "code,analysis,db,r,terminal",
          js(v, "app.apps.join(',')"))
    QTest.keyClick(v.root, Qt.Key.Key_3, Qt.KeyboardModifier.ControlModifier)
    esperar(250)
    check("launcher: Ctrl+3 elige DB", js(v, "win.selectedApp") == "db", js(v, "win.selectedApp"))
    check("launcher: DB enseña sus bases recientes", js(v, "win.current.continuar") == "BASES RECIENTES")
    QTest.keyClick(v.root, Qt.Key.Key_4, Qt.KeyboardModifier.ControlModifier)
    esperar(250)
    check("launcher: Ctrl+4 elige R", js(v, "win.selectedApp") == "r", js(v, "win.selectedApp"))
    check("launcher: R enseña lo último abierto en R", js(v, "win.current.continuar") == "CONTINUAR EN R")
    QTest.keyClick(v.root, Qt.Key.Key_5, Qt.KeyboardModifier.ControlModifier)
    esperar(250)
    check("launcher: Ctrl+5 elige TERMINAL", js(v, "win.selectedApp") == "terminal", js(v, "win.selectedApp"))
    check("launcher: TERMINAL enseña sus carpetas", js(v, "win.current.continuar") == "CARPETAS RECIENTES")
    js(v, "win.selectedApp = 'analysis'")
    esperar(250)
    # NOVEDADES con un historial de mentira: instalada, más nueva y anterior.
    instalada = js(v, "appVersion")
    v.updater.apply_history(historial_falso(instalada))
    v.updater.setIgnoredVersion("99.0.0")
    v.updater.apply_release(historial_falso(instalada)[0])
    js(v, "win.page = 'news'")
    esperar(400)
    check("NOVEDADES: tres versiones en el historial", js(v, "updater.history.length") == 3)
    check("NOVEDADES: la más nueva omitida no se ofrece", js(v, "updater.state") == "ignored", js(v, "updater.state"))
    check("NOVEDADES: una anterior se reconoce", js(v, "win.esAnterior('0.0.1')") is True)
    js(v, "win.page = 'home'")
    esperar(200)
    check("launcher: centrado en su área", js(v, "win.x >= win._area.x && win.y >= win._area.y"))

    # Un proyecto por dentro. Nada va a la Papelera: sería la del usuario.
    nombres = "paginaProyecto.entradas.map(function(e) { return e.name; }).join(',')"
    js(v, "win.abrirProyecto('demo')")
    esperar(300)
    check("proyecto: se abre su página", js(v, "win.page") == "project")
    check("proyecto: lista la raíz, carpetas primero", js(v, nombres) == "paquete,main.py,notas.md", js(v, nombres))
    js(v, "paginaProyecto.irA('paquete')")
    check("proyecto: entra en una carpeta", js(v, "paginaProyecto.migas.length") == 2)
    js(v, "paginaProyecto.resultado(app.createEntry(paginaProyecto.p.root, 'paquete', 'nuevo.py', false), '')")
    check("proyecto: crea un archivo", "nuevo.py" in str(js(v, nombres)), js(v, nombres))
    js(v, "paginaProyecto.resultado(app.renameEntry(paginaProyecto.p.root, 'paquete/nuevo.py', 'otro.py'), '')")
    check("proyecto: renombra un archivo", Path(demo, "paquete", "otro.py").exists())
    js(v, "paginaProyecto.seleccion = 'paquete/util.py'")
    v.root.requestActivate()
    esperar(200)
    QTest.keyClick(v.root, Qt.Key.Key_F2)
    esperar(200)
    check("proyecto: F2 renombra lo elegido", js(v, "paginaProyecto.renombrando") == "paquete/util.py")
    js(v, "paginaProyecto.renombrando = ''")
    check("proyecto: no se sale de la raíz", js(v, "app.renameEntry(paginaProyecto.p.root, '../main.py', 'x.py').ok") is False)
    js(v, "win.page = 'home'")
    v.hub.messageReceived.emit({"cmd": "abrirRuta", "path": f"{demo}/paquete/util.py"})
    esperar(300)
    check("ch <ruta>: abre el proyecto en la carpeta del archivo",
          js(v, "win.page + ':' + paginaProyecto.carpeta") == "project:paquete", js(v, "win.page + ':' + paginaProyecto.carpeta"))
    js(v, "win.pedirRenombrarProyecto(paginaProyecto.p)")
    esperar(200)
    check("proyecto: renombrar ofrece cambiar también la carpeta",
          js(v, "nombreDialog.opened && nombreDialog.carpeta === 'demo' && nombreDialog.conCarpeta") is True)
    js(v, "nombreDialog.close()")
    renombrado = json.loads(js(v, "JSON.stringify(app.renameProject('demo', 'demo-2', true))"))
    check("proyecto: se renombra, también la carpeta en disco",
          renombrado["ok"] and registry.get("demo-2") is not None and not Path(demo).exists()
          and Path(registry.get("demo-2").root).name == "demo-2", renombrado)
    js(v, "win.refreshLibrary(); win.proyectoSel = 'demo-2'; paginaProyecto.recargar()")
    check("proyecto: la página sigue tras renombrar", js(v, "paginaProyecto.entradas.length") == 3)
    js(v, "win.copiarRuta(paginaProyecto.p.root)")
    check("proyecto: copia su ruta como la escribe Windows",
          QGuiApplication.clipboard().text() == str(Path(registry.get("demo-2").root)), QGuiApplication.clipboard().text())
    renombrado = json.loads(js(v, "JSON.stringify(app.renameProject('demo-2', 'demo', true))"))
    check("proyecto: vuelve a su nombre y a su carpeta", renombrado["ok"] and registry.get("demo") is not None
          and Path(demo).is_dir(), renombrado)
    # Renombrada en el Explorador: la biblioteca la encuentra sola al refrescarse.
    Path(demo).rename(demo + "_movida")
    js(v, "win.refreshLibrary()")
    check("proyecto: renombrada fuera, se encuentra sola",
          Path(registry.get("demo").root).name == "demo_movida"
          and js(v, "win.projectList.filter(function(p) { return p.name === 'demo'; })[0].exists") is True,
          registry.get("demo").root)
    Path(demo + "_movida").rename(demo)
    js(v, "win.refreshLibrary()")
    check("proyecto: y vuelve a encontrarse", Path(registry.get("demo").root).name == "demo")

    # Eliminar un proyecto: la carpeta «a la Papelera» (aquí se borra de
    # verdad, para no llenar la del usuario) y fuera de la biblioteca.
    borrable = registry.HOME / "borrable"
    (borrable / "src").mkdir(parents=True)
    (borrable / "src" / "a.py").write_text("x = 1\n", encoding="utf-8")
    cli(["index", str(borrable), "borrable"])
    def papelera_falsa(ruta, ventana=0):
        # Recién indexado, Windows (antivirus, indexador) aún puede tener algún
        # archivo abierto un instante: la Papelera de verdad espera, esto también.
        for _ in range(30):
            try:
                shutil.rmtree(ruta)
                return
            except OSError:
                time.sleep(0.1)
        shutil.rmtree(ruta)

    avisos_bridge: list[str] = []
    v.bridge.notice.connect(avisos_bridge.append)
    papelera, archivos_proyecto.mandar_a_papelera = archivos_proyecto.mandar_a_papelera, papelera_falsa
    try:
        js(v, "app.deleteProject('borrable')")
        check("proyecto: eliminar manda la carpeta a la Papelera",
              esperar(10000, lambda: not borrable.exists()) and esperar(3000, lambda: registry.get("borrable") is None),
              " / ".join(avisos_bridge))
    finally:
        archivos_proyecto.mandar_a_papelera = papelera
    v.cerrar()
    esperar(200)

    v = uiapp.montar("code", ipc.Hub("code"), Updater(), "demo")
    check("CODE carga", v is not None)
    check("CODE: se minimiza desde la barra de tareas", se_minimiza_desde_la_barra(v))
    esperar(800)
    ventana_sin_marco(v, "codeEditor", "CODE")
    js(v, f"codeEditor.openStandalone('{demo}')")
    esperar(300)
    js(v, f"codeEditor.openFile('{demo}/main.py', 2)")
    esperar(500)
    # La raíz de un proyecto de la biblioteca se abre como ESE proyecto (sus pestañas, su índice).
    check("CODE: la carpeta de un proyecto se abre como el proyecto",
          js(v, "codeEditor.standalone") is False and js(v, "app.projects.current") == "demo",
          (js(v, "codeEditor.standalone"), js(v, "app.projects.current")))
    check("CODE: abre el archivo", str(js(v, "codeEditor.path")).endswith("main.py"))
    js(v, f"codeEditor.openFile('{demo}/notas.md')")
    esperar(400)
    check("CODE: abre Markdown en otra pestaña", js(v, "codeEditor.currentIndex") == 1)
    js(v, f"codeEditor.openFile('{demo}/paquete/util.py')")
    esperar(1500, lambda: js(v, "codeEditor._activePane().lentes.length") == 1)
    check("CODE: «usado en 1 archivo» junto a la función que usa main.py",
          js(v, "JSON.stringify(codeEditor._activePane().lentes.map(function(l) { return [l.name, l.line, l.count]; }))")
          == '[["doble",1,1]]', js(v, "JSON.stringify(codeEditor._activePane().lentes)"))
    check("CODE: la ruta dice quién depende del archivo",
          js(v, "app.dependientesDe(codeEditor.path).usedBy.map(function(f) { return f.path; }).join()") == "main.py")
    js(v, "codeEditor.toggleUsos()")
    esperar(100)
    check("CODE: Ver › Quién usa cada declaración las apaga", js(v, "codeEditor._activePane().lentes.length") == 0)
    js(v, "codeEditor.toggleUsos()")
    check("CODE: la terminal con Ctrl+Mayús+Ñ", "Ctrl+Shift+Ñ" in str(js(v, "codeEditor.atajo('terminal.alternar').join(',')")))
    v.root.requestActivate()
    esperar(300)
    abierta = js(v, "codeEditor.terminalOpen")
    QTest.keyClick(v.root, Qt.Key.Key_Ntilde, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
    esperar(300)
    check("CODE: Ctrl+Mayús+Ñ abre y cierra la terminal", js(v, "codeEditor.terminalOpen") is (not abierta))
    QTest.keyClick(v.root, Qt.Key.Key_Ntilde, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
    esperar(300)
    abierto = js(v, "codeEditor.sidebarOpen")
    QTest.keyClick(v.root, Qt.Key.Key_B, Qt.KeyboardModifier.ControlModifier)
    esperar(200)
    check("CODE: Ctrl+B oculta el árbol de archivos", js(v, "codeEditor.sidebarOpen") is (not abierto))
    QTest.keyClick(v.root, Qt.Key.Key_B, Qt.KeyboardModifier.ControlModifier)
    esperar(200)
    check("CODE: Ctrl+B lo vuelve a mostrar", js(v, "codeEditor.sidebarOpen") is abierto)
    js(v, "app.cambiarAtajo('terminal.alternar', 'Ctrl+Alt+T')")
    esperar(100)
    check("CODE: un atajo cambiado se aplica al momento", js(v, "codeEditor.atajo('terminal.alternar').join(',')") == "Ctrl+Alt+T")
    js(v, "app.restablecerAtajo('')")
    v.cerrar()
    esperar(200)

    # Varias ventanas en un proceso: un archivo suelto abre la suya, rápido,
    # y lo que es para «CODE» sigue yendo a la ventana principal.
    v = uiapp.montar("code", ipc.Hub("code", {"cmd": "openFolder", "folder": demo}), Updater())
    esperar(600)
    anfitrion = v.anfitrion
    # El límite va sobre la CPU de este proceso, lo que CODE trabaja: el reloj depende de qué
    # más corre en el equipo (al 100 % pasaba de 0,6 a 1,4 s con la CPU igual, ~0,7 s).
    # El reloj sólo guarda contra un cuelgue.
    inicio, cpu = time.monotonic(), time.process_time()
    v.hub.messageReceived.emit({"cmd": "soloArchivo", "path": f"{demo}/paquete/util.py"})
    esperar(8000, lambda: len(anfitrion.ventanas) == 2)
    tardo, gasto = time.monotonic() - inicio, time.process_time() - cpu
    check("ch-code <archivo>: otra ventana en el mismo proceso", len(anfitrion.ventanas) == 2)
    check("ch-code <archivo>: se abre con menos de 1,5 s de CPU", gasto < 1.5 and tardo < 6,
          f"CPU {gasto:.2f} s · reloj {tardo:.2f} s")
    if len(anfitrion.ventanas) == 2:
        sola = anfitrion.ventanas[1]
        esperar(300)
        check("ch-code <archivo>: sólo ese archivo", js(sola, "codeEditor.standalone") is True
              and str(js(sola, "codeEditor.path")).endswith("util.py") and js(sola, "codeEditor.sidebarOpen") is False)
        v.hub.messageReceived.emit({"cmd": "openFile", "path": f"{demo}/notas.md"})
        esperar(500)
        check("un encargo para CODE va a la ventana principal", str(js(v, "codeEditor.path")).endswith("notas.md")
              and str(js(sola, "codeEditor.path")).endswith("util.py"),
              (js(v, "codeEditor.path"), js(sola, "codeEditor.path")))
        js(sola, "codeEditor.close()")
        esperar(300)
        check("cerrar una ventana deja las demás", len(anfitrion.ventanas) == 1 and anfitrion.ventanas[0] is v)
    v.cerrar()
    esperar(200)

    v = uiapp.montar("analysis", ipc.Hub("analysis"), Updater(), "demo")
    check("ANÁLISIS carga", v is not None)
    check("ANÁLISIS: se minimiza desde la barra de tareas", se_minimiza_desde_la_barra(v))
    esperar(1000)
    check("ANÁLISIS: proyecto abierto", js(v, "app.projects.current") == "demo")
    js(v, "window.handleMessage({cmd: 'selectFile', project: 'demo', path: 'main.py'})")
    esperar(500)
    check("ANÁLISIS: selecciona el archivo pedido", js(v, "window.selected") == "main.py", js(v, "window.selected"))
    v.cerrar()
    esperar(200)

    # DB: se la llama con una base de verdad, y se le pasa algo que no lo es.
    base = registry.HOME / "tienda.db"
    con = sqlite3.connect(base)
    con.execute("CREATE TABLE clientes (id INTEGER PRIMARY KEY, nombre TEXT)")
    con.commit()
    con.close()
    no_base = registry.HOME / "notas.db"
    no_base.write_text("no soy una base", encoding="utf-8")
    v = uiapp.montar("db", ipc.Hub("db", {"cmd": "abrirBase", "path": str(base)}), Updater())
    check("DB carga", v is not None)
    check("DB: se minimiza desde la barra de tareas", se_minimiza_desde_la_barra(v))
    esperar(600)
    check("DB: abre la base con la que se la llama",
          js(v, "dbApp.bases.length") == 1 and js(v, "dbApp.baseActual.nombre") == "tienda.db",
          js(v, "JSON.stringify(dbApp.bases)"))
    check("DB: la base, en el título de la ventana", "tienda.db" in str(js(v, "dbApp.title")), js(v, "dbApp.title"))
    ventana_sin_marco(v, "dbApp", "DB")
    js(v, f"dbApp.handleMessage({{cmd: 'abrirBase', path: {json.dumps(str(no_base))}}})")
    esperar(200)
    check("DB: lo que no es una base se avisa y no se abre",
          js(v, "dbApp.bases.length") == 1 and "no es una base" in str(js(v, "dbApp._aviso")), js(v, "dbApp._aviso"))
    js(v, "dbApp.cerrar(0)")
    esperar(100)
    check("DB: cerrar la base vuelve a la bienvenida",
          js(v, "dbApp.baseActual") is None and js(v, "dbApp.bases.length") == 0)
    check("DB: la base queda en recientes", js(v, "dbApp.recientes.length") == 1
          and js(v, "dbApp.recientes[0].nombre") == "tienda.db", js(v, "JSON.stringify(dbApp.recientes)"))
    js(v, "dbApp.abrir(dbApp.recientes[0].ruta)")
    esperar(100)
    check("DB: se reabre desde recientes", js(v, "dbApp.bases.length") == 1)
    v.cerrar()
    esperar(200)


def extremo_a_extremo() -> None:
    demo = proyecto_demo()
    carpeta = registry.HOME / "suelta"
    carpeta.mkdir(exist_ok=True)
    (carpeta / "leeme.md").write_text("# hola\n", encoding="utf-8")
    listos: list[str] = []
    hub = ipc.Hub("launcher")
    check("el launcher toma su candado", hub.listen())
    hub.messageReceived.connect(lambda m: listos.append(m.get("role")) if m.get("cmd") == "ready" else None)
    v = uiapp.montar("launcher", hub, Updater())
    esperar(600)
    bridge = v.bridge

    def prefs():
        # CODE lo reescribe desde otro proceso: leer a la vez puede dar «Acceso denegado».
        archivo = registry.HOME / "launcher_prefs.json"
        for _ in range(40):
            try:
                return json.loads(archivo.read_text(encoding="utf-8")) if archivo.exists() else {}
            except (PermissionError, ValueError):
                time.sleep(0.025)
        return {}

    try:
        js(v, f"win.openApp('code', {{ cmd: 'openFolder', folder: '{carpeta.as_posix()}' }})")
        check("CODE queda «abriendo»", js(v, "app.launching.code") is True)
        check("CODE avisa de que está listo", esperar(60000, lambda: "code" in listos))
        esperar(300)
        check("el launcher lo da por abierto", js(v, "app.launching.code") is False and js(v, "app.running.code") is True)
        check("CODE abrió la carpeta pedida", esperar(5000, lambda: prefs().get("lastCodeValue", "").replace("\\", "/")
                                                     == carpeta.as_posix()), prefs().get("lastCodeValue"))
        js(v, "win.openApp('analysis', { cmd: 'openProject', name: 'demo' })")
        check("ANÁLISIS avisa de que está listo", esperar(60000, lambda: "analysis" in listos))
        check("openFile de ANÁLISIS a CODE", ipc.deliver("code", {"cmd": "openFile", "project": "demo",
                                                                  "path": "main.py", "line": 1}))
        check("CODE pasa al proyecto del archivo", esperar(20000, lambda: prefs().get("lastCodeValue") == "demo"),
              prefs().get("lastCodeValue"))
        check("selectFile a ANÁLISIS", ipc.deliver("analysis", {"cmd": "selectFile", "project": "demo",
                                                                "path": "paquete/util.py"}))
        check("los recientes llegan al launcher", esperar(10000, lambda: len(bridge.recentCode()) >= 2),
              [r["title"] for r in bridge.recentCode()])
        check("cerrar apps avisa a las dos", sorted(bridge.closeApps()) == ["analysis", "code"])
        check("las dos se cierran", esperar(20000, lambda: not bridge.anyAppRunning()))

        # CODE de reserva: el launcher lo deja listo y un archivo se ve enseguida.
        os.environ.pop("CHIMERA_SIN_RESERVA", None)
        bridge.setPref("codeAlInstante", "true")
        check("el launcher prepara CODE de reserva", esperar(90000, lambda: ipc.is_running(ipc.RESERVA)))
        esperar(8000)                               # que termine de crear su ventana
        listos.clear()
        inicio = time.monotonic()
        js(v, f"win.abrirArchivo('{carpeta.as_posix()}/leeme.md')")
        check("la reserva enseña el archivo", esperar(15000, lambda: "code" in listos))
        tardo = time.monotonic() - inicio
        check("con reserva, un archivo se ve en menos de 1,5 s", tardo < 1.5, f"{tardo:.2f} s")
        check("la reserva pasa a ser CODE", ipc.is_running("code") and not ipc.is_running(ipc.RESERVA))
        esperar(400)
        check("y el launcher se minimiza", js(v, "win.visibility === Window.Minimized") is True)
        ipc.deliver("code", {"cmd": "quit"})
        check("CODE se cierra", esperar(20000, lambda: not ipc.is_running("code")))
        bridge.setPref("codeAlInstante", "false")
    finally:
        for rol in ("code", "analysis"):
            ipc.deliver(rol, {"cmd": "quit"})
        v.cerrar()
    for rol in ("code", "analysis"):
        registro = registry.HOME / "logs" / f"{rol}.log"
        lineas = registro.read_text(encoding="utf-8", errors="replace").splitlines() if registro.exists() else []
        malas = [l for l in lineas if (" aviso " in l or " error " in l or "excepción" in l)
                 and not any(r in l for r in INOFENSIVOS)]
        check(f"registro de {rol} limpio", registro.exists() and not malas, "; ".join(malas[:3]))


def gpu() -> None:
    v = uiapp.montar("launcher", ipc.Hub("launcher"), Updater(), oculta=True)
    check("el launcher se monta oculto", v is not None)
    js(v, "portada.play()")
    check("la portada empieza a reproducirse", esperar(8000, lambda: js(v, "portada.shown") is True),
          js(v, "portada.errorString"))
    esperar(700)
    imagen = v.root.grabWindow()
    if imagen.isNull():
        checks.append(("omitida: sin render por GPU en esta máquina", True, ""))
        v.cerrar()
        return
    imagen.save(str(registry.HOME / "portada.png"))
    rect = js(v, "(function(){ var p = portada.mapToItem(null, 0, 0); "
                 "return [p.x, p.y, portada.width, portada.height].join(','); })()")
    x, y, w, h = (float(n) for n in str(rect).split(","))
    escala = imagen.width() / max(1.0, float(js(v, "win.width")))

    def brillo(x0, y0, x1, y1):
        total, n = 0.0, 0
        for i in range(12):
            for j in range(12):
                px = int((x0 + (x1 - x0) * (i + 0.5) / 12) * escala)
                py = int((y0 + (y1 - y0) * (j + 0.5) / 12) * escala)
                c = imagen.pixelColor(min(px, imagen.width() - 1), min(py, imagen.height() - 1))
                total += (c.red() + c.green() + c.blue()) / 3
                n += 1
        return total / n

    centro = brillo(x + w * 0.3, y + h * 0.3, x + w * 0.7, y + h * 0.7)
    fondo = brillo(x - w * 0.9, y + h * 0.1, x - w * 0.6, y + h * 0.3)
    check("la lámina se ve (pergamino claro sobre el fondo oscuro)", centro > fondo + 40,
          f"centro {centro:.0f}, fondo {fondo:.0f}")
    v.cerrar()


def teclear(ventana, texto: str) -> None:
    for letra in texto:
        QTest.keyClick(ventana, letra)


def terminal_real() -> None:
    """PowerShell de verdad dentro de CODE: la terminal sabe su carpeta, `cd`
    completa con Tab y entra carpeta a carpeta, y las flechas no le pierden la pista."""
    demo = proyecto_demo()
    (demo / "paquete" / "interno").mkdir()
    v = uiapp.montar("code", ipc.Hub("code", {"cmd": "openFolder", "folder": demo.as_posix()}), Updater())
    esperar(800)
    v.root.requestActivate()
    js(v, "codeEditor.terminalProfile = false; codeEditor.terminalOpen = true")
    panel = None

    def buscar():
        # Por el árbol visual: los paneles del Repeater no cuelgan de la ventana como QObject.
        nonlocal panel
        pendientes = [v.root.contentItem()]
        while pendientes:
            item = pendientes.pop()
            if item.property("projectRoot") is not None and item.property("currentDir") is not None:
                panel = item
                return True
            pendientes.extend(item.childItems())
        return False

    check("se crea la terminal", esperar(10000, buscar))
    if panel is None:
        v.cerrar()
        return

    def pj(expresion):
        # Con el panel como ámbito: en su contexto, `root` es el dock que lo creó.
        e = QQmlExpression(v.engine.contextForObject(panel), panel, expresion)
        valor, _ = e.evaluate()
        return None if e.hasError() else valor

    def carpeta():
        return os.path.normcase(str(pj("emu.cwdReport") or "").rstrip("\\/"))

    ok = esperar(40000, lambda: carpeta() == os.path.normcase(str(demo)))
    pantalla = pj("(function() { var t = []; for (var i = 0; i < emu.lineCount(); i++) t.push(emu.lineText(i)); return t.join('/'); })()")
    check("la shell avisa de su carpeta", ok,
          f"{carpeta()} · started={pj('started')} shell={pj('shellName')} cwd={pj('cwd')} · {str(pantalla)[-400:]}")
    esperar(1500)
    pj("focusInput()")
    teclear(v.root, "cd paq")
    check("cd paq propone la carpeta", esperar(5000, lambda: "cd paquete\\" in str(pj("_matches.map(function(m) { return m.command; }).join('|')"))),
          pj("_matches.map(function(m) { return m.command; }).join('|')"))
    QTest.keyClick(v.root, Qt.Key.Key_Tab)
    check("Tab completa y sigue dentro", esperar(3000, lambda: pj("_typed") == "cd paquete\\"
                                                  and "interno" in str(pj("_matches.map(function(m) { return m.command; }).join('|')"))),
          f"{pj('_typed')} · {pj('_matches.map(function(m) { return m.command; }).join(String.fromCharCode(124))')}")
    QTest.keyClick(v.root, Qt.Key.Key_Left)
    check("tras una flecha se relee la línea", esperar(3000, lambda: pj("_typed") == "cd paquete"),
          pj("JSON.stringify({typed: _typed, linea: _inputLine, col: _inputCol, cx: emu.cx, cy: emu.cy, "
             "t: emu.trimmed, sb: emu.scrollback.length, pend: _resyncPending, alt: emu.altActive})"))
    QTest.keyClick(v.root, Qt.Key.Key_End)
    QTest.keyClick(v.root, Qt.Key.Key_Return)
    check("Intro cambia de carpeta y la terminal lo sabe",
          esperar(10000, lambda: carpeta() == os.path.normcase(str(demo / "paquete"))), carpeta())
    check("apunta la carpeta como reciente",
          esperar(3000, lambda: (registry.HOME / "terminal_dirs.json").is_file()))
    teclear(v.root, "cd ")
    check("desde dentro ofrece subir a la raíz",
          esperar(5000, lambda: "raíz del proyecto" in str(pj("_matches.map(function(m) { return m.detail; }).join('|')"))),
          pj("_matches.map(function(m) { return m.detail; }).join('|')"))
    QTest.keyClick(v.root, Qt.Key.Key_Down)
    QTest.keyClick(v.root, Qt.Key.Key_Down)
    QTest.keyClick(v.root, Qt.Key.Key_Up)
    elegido = pj("_matches[_suggestIndex].command")
    check("↓ elige en la lista (no el historial)", pj("_suggestChosen") is True and pj("_suggestIndex") == 1,
          f"{pj('_suggestIndex')} · {elegido}")
    QTest.keyClick(v.root, Qt.Key.Key_Return)
    check("Intro completa lo elegido sin ejecutar",
          esperar(3000, lambda: pj("_typed") == elegido) and carpeta() == os.path.normcase(str(demo / "paquete")),
          f"{pj('_typed')} · {elegido} · {carpeta()}")
    js(v, "codeEditor.terminalOpen = false")
    v.cerrar()


MOTOR = """class Motor:
    def __init__(self):
        self.valor = 0

    def sumar(self, x):
        for i in range(x):
            self.valor += i
        return self.valor


def main():
    print(Motor().sumar(3))
"""


def editor_avanzado() -> None:
    """Plegar, varios cursores, las marcas de git y reemplazar en el proyecto,
    sobre un repositorio de verdad en una carpeta temporal."""
    import subprocess

    repo = registry.HOME / "repo"
    (repo / "sub").mkdir(parents=True)
    (repo / "motor.py").write_text(MOTOR, encoding="utf-8")
    (repo / "sub" / "usa.py").write_text("from motor import Motor\nvalor = Motor().valor\n", encoding="utf-8")
    (repo / "sub" / "abierto.py").write_text("valor = 1\n", encoding="utf-8")
    for n in range(45):                                         # un árbol más alto que su panel
        (repo / "relleno" / f"archivo_{n:02d}.py").parent.mkdir(exist_ok=True)
        (repo / "relleno" / f"archivo_{n:02d}.py").write_text("x = 1\n", encoding="utf-8")
    from PySide6.QtGui import QColor, QImage
    logo = QImage(24, 16, QImage.Format.Format_ARGB32)
    logo.fill(QColor(0, 120, 212, 160))
    logo.save(str(repo / "logo.png"))
    hay_git = shutil.which("git") is not None
    if hay_git:
        for orden in (["init", "-q", "-b", "trabajo"], ["add", "-A"],
                      ["-c", "user.name=Prueba", "-c", "user.email=p@p", "commit", "-q", "-m", "inicio"]):
            subprocess.run(["git", *orden], cwd=repo, check=True, capture_output=True)

    v = uiapp.montar("code", ipc.Hub("code", {"cmd": "openFolder", "folder": repo.as_posix()}), Updater())
    esperar(800)
    v.root.requestActivate()
    js(v, f"codeEditor.openFile('{repo.as_posix()}/sub/abierto.py')")
    esperar(300)
    js(v, f"codeEditor.openFile('{repo.as_posix()}/motor.py')")
    panel = None

    def buscar():
        nonlocal panel
        pendientes = [v.root.contentItem()]
        while pendientes:
            item = pendientes.pop()
            if item.property("extraCursors") is not None and item.property("isActive") \
                    and str(item.property("path")).endswith("motor.py"):
                panel = item
                return True
            pendientes.extend(item.childItems())
        return False

    check("CODE abre motor.py", esperar(5000, buscar))
    if panel is None:
        v.cerrar()
        return

    # El contexto de sus ids (`editor`, `tools`, `gutter`) es el del TextEdit de dentro.
    interno = None
    pendientes = list(panel.childItems())
    while pendientes and interno is None:
        item = pendientes.pop(0)
        if item.metaObject().className().startswith("QQuickTextEdit") and item.property("readOnly") is False:
            interno = item
        pendientes.extend(item.childItems())

    check("CODE: el texto del panel", interno is not None)
    if interno is None:
        v.cerrar()
        return
    ctx_interno = v.engine.contextForObject(interno)

    def pe(expresion):
        e = QQmlExpression(ctx_interno, panel, expresion)
        valor, _ = e.evaluate()
        if e.hasError():
            avisos.append(f"JS panel ({expresion[:60]}): {e.error().toString()}")
        return valor

    esperar(400)
    paso = pe("lineHeight")
    alto = pe("editor.implicitHeight")

    # ── plegar ──
    pe("toggleFold(5)")
    esperar(100)
    check("plegar: esconde el cuerpo de sumar", pe("_hidden") == 3, pe("_hidden"))
    check("plegar: el editor encoge y el paso de línea no cambia",
          pe("editor.implicitHeight") < alto - 2 * paso and abs(pe("lineHeight") - paso) < 0.01,
          f"{alto} → {pe('editor.implicitHeight')} · {paso} → {pe('lineHeight')}")
    check("plegar: el margen salta de la 5 a la 9", pe("_filas.map(function(f) { return f.line; }).slice(3, 6).join(',')") == "4,5,9",
          pe("_filas.map(function(f) { return f.line; }).join(',')"))
    check("plegar: la cabecera dice cuántas líneas esconde",
          pe("_filas.filter(function(f) { return f.folded; }).map(function(f) { return f.line + ':' + f.hidden; }).join()") == "5:3")
    pe("jumpTo(11)")
    esperar(100)
    check("plegar: la línea de verdad bajo el cursor", pe("currentLine") == 11 and pe("currentRow") == 8,
          f"{pe('currentLine')} / {pe('currentRow')}")
    pe("jumpTo(6)")
    esperar(100)
    check("plegar: entrar con el cursor despliega", pe("_hidden") == 0 and pe("currentLine") == 6)
    pe("foldAll()")
    esperar(100)
    check("plegar todo", pe("_hidden") >= 6, pe("_hidden"))
    pe("unfoldAll()")
    esperar(100)
    check("desplegar todo", pe("_hidden") == 0 and abs(pe("editor.implicitHeight") - alto) < 0.5)

    # ── el borde de un pliegue ──
    fin_sumar = MOTOR.index("def sumar(self, x):") + len("def sumar(self, x):")
    pe("toggleFold(5)")
    pe(f"editor.cursorPosition = {fin_sumar}; editor.forceActiveFocus()")
    QTest.keyClick(v.root, Qt.Key.Key_Right)
    check("pliegue: → salta lo plegado sin abrirlo", pe("currentLine") == 9 and pe("_hidden") == 3,
          f"{pe('currentLine')} / {pe('_hidden')}")
    QTest.keyClick(v.root, Qt.Key.Key_Left)
    check("pliegue: ← vuelve al final de la cabecera", pe("editor.cursorPosition") == fin_sumar and pe("_hidden") == 3)
    QTest.keyClick(v.root, Qt.Key.Key_Return)
    check("pliegue: Intro crea la línea después del bloque",
          pe("currentLine") == 9 and pe("_hidden") == 3 and pe("editor.text.split('\\n')[8]") == "    ",
          f"{pe('currentLine')} / {pe('_hidden')} / {pe('JSON.stringify(editor.text.split(String.fromCharCode(10))[8])')}")
    QTest.keyClick(v.root, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    pe(f"editor.cursorPosition = {MOTOR.index('def main')} - 1")        # principio de la línea 10, tras el pliegue
    QTest.keyClick(v.root, Qt.Key.Key_Up)
    QTest.keyClick(v.root, Qt.Key.Key_Backspace)
    check("pliegue: borrar a través del borde lo despliega antes", pe("_hidden") == 0, pe("_hidden"))
    pe("editor.undo()")
    esperar(50)
    check("pliegue: el texto sigue entero", pe("editor.text") == MOTOR)
    pe("unfoldAll(); jumpTo(7)")
    # Con la suite entera cargando la máquina, 100 ms no bastan para que se reindexen los símbolos.
    esperar(8000, lambda: js(v, "codeEditor._rutaSimbolos.length") == 2)
    check("ruta: los símbolos que contienen al cursor",
          js(v, "codeEditor._rutaSimbolos.map(function(s) { return s.name; }).join('>')") == "Motor>sumar",
          js(v, "JSON.stringify(codeEditor._rutaSimbolos)"))

    # ── varios cursores ──
    pe("jumpTo(1); editor.cursorPosition = 0; editor.forceActiveFocus()")
    pe("addCursorVertical(1); addCursorVertical(1)")
    check("cursores: dos más debajo", pe("extraCursors.length") == 2)
    QTest.keyClick(v.root, "#")
    esperar(100)
    check("cursores: se escribe en los tres",
          pe("editor.text.split('\\n').slice(0, 3).map(function(l) { return l.charAt(0); }).join('')") == "###",
          pe("editor.text.substring(0, 60)"))
    QTest.keyClick(v.root, Qt.Key.Key_Backspace)
    esperar(50)
    check("cursores: retroceso en los tres", pe("editor.text") == MOTOR)
    QTest.keyClick(v.root, "#")
    QTest.keyClick(v.root, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    esperar(100)
    check("cursores: Ctrl+Z deshace la pulsación entera", pe("editor.text") == MOTOR)
    pe("jumpTo(3); editor.select(editor.text.indexOf('valor'), editor.text.indexOf('valor') + 5)")
    pe("cursorsAtOccurrences()")
    check("cursores: Ctrl+Mayús+L en cada «valor»", pe("extraCursors.length") == 2, pe("extraCursors.length"))
    teclear(v.root, "total")
    esperar(100)
    check("cursores: renombra las tres apariciones", pe("editor.text") == MOTOR.replace("valor", "total"))
    QTest.keyClick(v.root, Qt.Key.Key_Escape)
    check("cursores: Esc los quita", pe("extraCursors.length") == 0)
    for _ in range(6):                                           # una pulsación, un paso
        if pe("editor.text") == MOTOR:
            break
        pe("editor.undo()")
    check("cursores: deshacer letra a letra vuelve al original", pe("editor.text") == MOTOR)
    # Alt+clic pone otro; el doble clic normal sigue eligiendo la palabra.
    punto = pe("(function() { var r = editor.positionToRectangle(editor.text.indexOf('sumar') + 2);"
               " var q = editor.mapToItem(null, r.x, r.y + r.height / 2); return Math.round(q.x) + ',' + Math.round(q.y); })()")
    if punto:
        from PySide6.QtCore import QPoint
        punto = [int(n) for n in str(punto).split(",")]
        pe("editor.cursorPosition = 0")
        QTest.mouseClick(v.root, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.AltModifier, QPoint(int(punto[0]), int(punto[1])))
        esperar(100)
        check("cursores: Alt+clic añade uno", pe("extraCursors.length") == 1, pe("JSON.stringify(extraCursors)"))
        QTest.mouseClick(v.root, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(int(punto[0]), int(punto[1])))
        esperar(100)
        check("cursores: un clic normal los quita", pe("extraCursors.length") == 0)
        QTest.mouseDClick(v.root, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(int(punto[0]), int(punto[1])))
        esperar(100)
        check("doble clic sigue eligiendo la palabra", pe("editor.selectedText") == "sumar", pe("editor.selectedText"))

    # ── buscar no ensucia; las sugerencias sólo salen al escribir ──
    pe("dirty = false; findQuery = 'valor'; openFind(); findNext()")
    esperar(100)
    check("buscar: elige la coincidencia sin dejar el archivo «sin guardar»",
          pe("editor.selectedText") == "valor" and pe("dirty") is False, f"{pe('editor.selectedText')} / {pe('dirty')}")
    pe("closeFind(); jumpTo(8); editor.forceActiveFocus()")
    QTest.keyClick(v.root, Qt.Key.Key_End)
    esperar(100)
    check("sugerencias: Fin tras «valor» no abre la lista", pe("completionPopup.visible") is False)
    QTest.keyClick(v.root, Qt.Key.Key_Down)
    esperar(100)
    check("sugerencias: ↓ baja de línea", pe("currentLine") == 9, pe("currentLine"))
    teclear(v.root, "se")
    esperar(100)
    check("sugerencias: escribir sí la abre", pe("completionPopup.visible") is True)
    QTest.keyClick(v.root, Qt.Key.Key_Escape)
    for _ in range(4):
        if pe("editor.text") == MOTOR:
            break
        pe("editor.undo()")
    check("sugerencias: el texto vuelve a estar como estaba", pe("editor.text") == MOTOR)

    # ── un archivo grande no puede hacer lento teclear ──
    # Dos trampas que ya pasaron: el ancho atado a `implicitWidth` y cargar escribiendo con un
    # cursor dejaban el TextEdit repintando el archivo entero (≥500 ms por letra en 12.000 líneas).
    grande = repo / "grande.py"
    grande.write_text("".join(f"def funcion_{n}(valor):\n    # comentario {n}\n    return valor * {n} + 'x'\n\n"
                              for n in range(3000)), encoding="utf-8")
    js(v, f"codeEditor.openFile('{grande.as_posix()}')")
    esperar(300)
    check("archivo grande: se ve ya, con el resto llegando por tramos",
          js(v, "codeEditor._activePane().cargando") is True and js(v, "codeEditor._activePane().totalLineas") > 100)
    esperar(15000, lambda: js(v, "codeEditor._activePane().cargando") is False)
    esperar(500)
    check("archivo grande: entero, sin cambios ni nada que deshacer",
          js(v, "codeEditor._activePane().totalLineas") >= 12000 and js(v, "codeEditor._activePane().dirty") is False
          and js(v, "codeEditor._activePane().canUndo") is False)
    grande_panel = js(v, "codeEditor._activePane()")
    grande_ed = next((h for h in grande_panel.findChildren(QObject)
                      if h.metaObject().className().startswith("QQuickTextEdit")
                      and h.property("readOnly") is False and h.property("height") > 1000), None)
    if grande_ed is not None:
        grande_ed.setProperty("cursorPosition", len(grande_ed.property("text")) // 2)
        grande_ed.forceActiveFocus()
        esperar(300)
        tiempos = []
        for letra in "abcdef":
            inicio = time.perf_counter()
            QTest.keyClick(v.root, letra)
            QCoreApplication.processEvents()
            v.root.grabWindow()
            tiempos.append(time.perf_counter() - inicio)
        mediana = sorted(tiempos)[len(tiempos) // 2] * 1000
        check("archivo de 12.000 líneas: una tecla con su fotograma en menos de 150 ms", mediana < 150,
              f"{mediana:.0f} ms")
    check("archivo grande: se encuentra su editor", grande_ed is not None)
    js(v, "codeEditor._activePane().undo(); codeEditor._activePane().dirty = false")
    js(v, "codeEditor.closeTab(codeEditor.currentIndex)")
    esperar(300)
    grande.unlink()                     # que no aparezca en las búsquedas de más abajo
    js(v, f"codeEditor.openFile('{repo.as_posix()}/motor.py')")
    esperar(300)

    # ── git ──
    if hay_git:
        pe("editor.cursorPosition = 0; editor.insert(0, 'import os\\n')")
        esperar(1200, lambda: pe("gitMarks.length") > 0)
        check("git: una línea nueva arriba", pe("gitMarks.map(function(m) { return m.kind + m.line; }).join()") == "added1",
              pe("JSON.stringify(gitMarks)"))
        pe("editor.remove(0, 10)")
        esperar(100)
        inicio = MOTOR.index("self.valor = 0")
        pe(f"editor.remove({inicio}, {inicio + 14}); editor.insert({inicio}, 'self.valor = 5')")
        esperar(1200, lambda: pe("gitMarks.length") == 1 and pe("gitMarks[0].kind") == "modified")
        check("git: cambiada con lo que había", pe("gitMarks[0].kind + gitMarks[0].line + ':' + gitMarks[0].old.trim()")
              == "modified3:self.valor = 0", pe("JSON.stringify(gitMarks)"))
        pe("gitPeek = gitMarks[0]")
        esperar(100)
        check("git: la burbuja enseña el cambio", pe("gitBubble.visible") is True)
        pe("revertGitChange(gitPeek)")
        esperar(100)
        check("git: revertir lo deja como en el commit", pe("editor.text") == MOTOR and pe("gitPeek") is None)
        esperar(800, lambda: pe("gitMarks.length") == 0)
        check("git: sin cambios, sin marcas", pe("gitMarks.length") == 0)
        (repo / "nuevo.txt").write_text("hola\n", encoding="utf-8")
        js(v, "codeEditor.refreshGit(true)")
        check("git: la rama en la barra de estado", esperar(5000, lambda: js(v, "codeEditor.gitInfo.branch") == "trabajo"))
        check("git: el árbol marca el archivo nuevo",
              esperar(5000, lambda: js(v, f"codeEditor.gitLetra({{path: '{repo.as_posix()}/nuevo.txt', isFolder: false}})") == "U"),
              js(v, "JSON.stringify(codeEditor.gitInfo)"))

    # ── buscar en una carpeta suelta (sin índice) ──
    js(v, "codeEditor.openSearch()")
    js(v, "codeEditor.runSearch('valor')")
    check("buscar: en carpeta suelta, una fila por línea", js(v, "codeEditor.referencesData.length") == 5,
          js(v, "JSON.stringify(codeEditor.referencesData)"))

    # ── reemplazar en el proyecto ──
    js(v, "codeEditor.openReplace()")
    esperar(200)
    pe("editor.insert(0, '# sin guardar\\n')")                 # motor.py con cambios: no se toca
    js(v, "codeEditor.currentIndex = 0")                        # abierto.py, limpio: se recarga
    esperar(200)
    js(v, "codeEditor.runReplacePreview('valor', 'importe')")
    check("reemplazar: vista previa de todo el proyecto", js(v, "codeEditor.referencesData.length") == 6,
          js(v, "codeEditor.referencesTitle"))
    js(v, "codeEditor.applyReplace('valor', 'importe')")
    esperar(300)
    usa = (repo / "sub" / "usa.py").read_text(encoding="utf-8")
    check("reemplazar: cambia los archivos en disco", "importe = Motor().importe" in usa, usa)
    check("reemplazar: no toca la pestaña con cambios", "self.valor" in (repo / "motor.py").read_text(encoding="utf-8"))
    check("reemplazar: recarga la pestaña limpia", "importe" in str(js(v, "codeEditor._activePane().text")))
    js(v, "codeEditor.undoReplace()")
    esperar(300)
    check("reemplazar: deshacer lo devuelve", (repo / "sub" / "usa.py").read_text(encoding="utf-8") == usa.replace("importe", "valor"))
    js(v, "codeEditor.referencesOpen = false")

    # ── el árbol: plegar o recargar no lo manda arriba ──
    pendientes, arbol = [v.root.contentItem()], None
    while pendientes and arbol is None:
        item = pendientes.pop()
        if item.metaObject().className().startswith("QQuickListView") and item.property("cacheBuffer") == 400:
            arbol = item
        pendientes.extend(item.childItems())
    if arbol is not None:
        ctx_arbol = v.engine.contextForObject(arbol)

        def pa(expresion):
            e = QQmlExpression(ctx_arbol, arbol, expresion)
            valor, _ = e.evaluate()
            if e.hasError():
                avisos.append(f"JS árbol ({expresion[:60]}): {e.error().toString()}")
            return valor

        check("árbol: las carpetas nacen cerradas",
              pa("model.every(function(r) { return !r.isFolder || !r.expanded; })") is True)
        # Todas abiertas, para que haya sitio que desplazar.
        pa("sidebar._setOpen((function() { var o = {}; sidebar._all.forEach(function(f) {"
           " if (!f.folder || f.folder === '(raíz)') return; var acc = '';"
           " f.folder.split('/').forEach(function(x) { acc = acc ? acc + '/' + x : x; o[acc] = true; }); });"
           " return o; })())")
        esperar(100)
        check("árbol: lo abierto se guarda", len(pa("app.treeOpenFolders(sidebar._treeKey)") or []) > 0)
        pa("contentY = 150")
        esperar(100)
        pa("sidebar.toggleFolder('sub')")
        esperar(200)
        plegado = pa("contentY")
        pa("sidebar.toggleFolder('sub'); sidebar.reload()")
        esperar(200)
        check("árbol: plegar, desplegar y recargar lo dejan donde estaba",
              abs(plegado - 150) < 1 and abs(pa("contentY") - 150) < 1, f"{plegado} / {pa('contentY')}")
    else:
        check("árbol: la lista del árbol", False)

    # ── imágenes: en el árbol, en su visor y a salvo de «Guardar» ──
    carpeta = repo.as_posix()
    check("imágenes: salen en el árbol con su icono",
          js(v, f"app.browseFolder('{carpeta}').some(function(f) {{ return f.name === 'logo.png' "
                "&& f.langIcon.indexOf('image://') === 0; })") is True)
    antes = (repo / "logo.png").read_bytes()
    js(v, f"codeEditor.openFile('{carpeta}/logo.png')")

    def visor():
        pendientes = [v.root.contentItem()]
        while pendientes:
            item = pendientes.pop()
            if item.property("ajustar") is not None and item.property("sello") is not None:
                return item if item.property("lista") else None
            pendientes.extend(item.childItems())
        return None

    check("imágenes: se abren en el visor, no como texto", esperar(4000, lambda: visor() is not None)
          and js(v, "codeEditor._activePane().esImagen") is True and js(v, "codeEditor.language") == "Imagen")
    js(v, "codeEditor.save()")
    esperar(200)
    check("imágenes: guardar no las toca", (repo / "logo.png").read_bytes() == antes)
    check("imágenes: el puente se niega a escribirlas como texto",
          js(v, f"app.writeFile('{carpeta}/logo.png', '', 'LF').ok") is False)

    # ── renombrado en el launcher: las pestañas siguen al archivo y a su carpeta ──
    viejo, nuevo = repo / "sub" / "abierto.py", repo / "sub" / "abierto_2.py"
    viejo.rename(nuevo)
    v.hub.messageReceived.emit({"cmd": "rutaMovida", "de": str(viejo), "a": str(nuevo)})
    check("renombrado fuera: la pestaña sigue al archivo",
          esperar(2000, lambda: js(v, f"codeEditor._tabIndexFor('{nuevo.as_posix()}')") >= 0)
          and js(v, f"codeEditor._tabIndexFor('{viejo.as_posix()}')") < 0)
    (repo / "sub").rename(repo / "sub2")
    v.hub.messageReceived.emit({"cmd": "rutaMovida", "de": str(repo / "sub"), "a": str(repo / "sub2")})
    movido = (repo / "sub2" / "abierto_2.py").as_posix()
    check("renombrado fuera: y a su carpeta, sin avisos de cambio en disco",
          esperar(2000, lambda: js(v, f"codeEditor._tabIndexFor('{movido}')") >= 0)
          and js(v, f"(function() {{ codeEditor.currentIndex = codeEditor._tabIndexFor('{movido}'); var p = codeEditor._activePane();"
                    " p.checkDisk(); return !p.loadError && !p.diskConflict && p.text.length > 0; })()") is True)

    # ── clic derecho en una pestaña: cerrar las de la derecha, todas… ──
    def items(condicion):
        pendientes, salida = [v.root.contentItem()], []
        while pendientes:
            item = pendientes.pop()
            if condicion(item):
                salida.append(item)
            pendientes.extend(item.childItems())
        return salida

    def en(item, expresion):
        e = QQmlExpression(v.engine.contextForObject(item), item, expresion)
        valor, _ = e.evaluate()
        if e.hasError():
            avisos.append(f"JS ({expresion[:60]}): {e.error().toString()}")
        return valor

    cuantas = "codeEditor._indicesDe(function() { return true; }).length"
    # Las de antes fuera sin preguntar (alguna tiene cambios y el diálogo, modal, taparía los clics).
    js(v, "codeEditor.referencesOpen = false; codeEditor._doCloseTabs(codeEditor._indicesDe(function() { return true; }).reverse())")
    esperar(200)
    for nombre in ("t1.py", "t2.py", "t3.py"):
        (repo / nombre).write_text(f"# {nombre}\n", encoding="utf-8")
        js(v, f"codeEditor.openFile('{repo.as_posix()}/{nombre}')")
        esperar(250)
    check("pestañas: tres abiertas", js(v, cuantas) == 3, js(v, cuantas))
    # Cada pestaña está en las dos listas (una por mitad); en la que no es la suya mide cero.
    pestanas = sorted(items(lambda it: it.property("iconSource") is not None and it.property("hint") is not None
                            and it.property("current") is not None and it.property("mia") is True
                            and it.width() > 0), key=lambda it: it.mapToScene(QPointF(0, 0)).x())
    if pestanas:
        centro = pestanas[0].mapToScene(QPointF(pestanas[0].width() / 2, pestanas[0].height() / 2))
        QTest.mouseClick(v.root, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier,
                         QPoint(int(centro.x()), int(centro.y())))
        esperar(300)
    # Un menú es un Popup (no un Item): se busca entre los objetos de la ventana.
    def _menus():
        return [o for o in v.root.findChildren(QObject)
                if o.property("indice") is not None and o.property("opened") is not None and o.property("menuWidth") is not None]
    esperar(5000, lambda: any(m.property("opened") is True for m in _menus()))   # con la máquina cargada tarda más de 300 ms
    menus = _menus()
    check("pestañas: clic derecho abre su menú sin cambiar de pestaña",
          bool(menus) and menus[0].property("opened") is True and menus[0].property("indice") == 0
          and js(v, "codeEditor.currentIndex") == 2, f"{len(pestanas)} pestañas · {[(m.property('indice'), m.property('opened')) for m in menus]}")
    for m in menus:
        en(m, "close()")
    js(v, "codeEditor.currentIndex = 1; codeEditor._activePane().text = codeEditor._activePane().text + 'x = 1\\n'")
    esperar(200, lambda: js(v, "codeEditor._activePane().dirty") is True)
    js(v, "codeEditor.closeTabsToRight(0)")
    esperar(300)
    check("pestañas: con cambios, una sola pregunta que deja guardar",
          js(v, "codeEditor._pendingAction !== null && codeEditor._pendingAction.type === 'tabs' && codeEditor._pendingAction.dirty === 1") is True)
    guardar = items(lambda it: it.property("text") == "Guardar y cerrar" and it.property("accent") is True)
    if guardar:
        en(guardar[0], "clicked()")
    esperar(300)
    check("pestañas: «Guardar y cerrar» guarda y cierra las de la derecha",
          js(v, cuantas) == 1 and "x = 1" in (repo / "t2.py").read_text(encoding="utf-8")
          and str(js(v, "codeEditor.path")).endswith("t1.py"), js(v, cuantas))
    js(v, f"codeEditor.openFile('{repo.as_posix()}/t3.py')")
    esperar(300)
    v.root.requestActivate()
    js(v, "codeEditor._activePane().focusEditor()")
    QTest.keyClick(v.root, Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier)
    QTest.keyClick(v.root, Qt.Key.Key_W)
    esperar(300)
    check("pestañas: Ctrl+K, W las cierra todas", js(v, cuantas) == 0, js(v, cuantas))
    v.cerrar()


EJERCICIO = """def dividir(a, b):
    return a / b

total = 10
cantidad = int(input("¿Cuántos? "))
print("media:", dividir(total, cantidad))
"""


def ejecutar_python() -> None:
    """F5 sobre un ejercicio de verdad: punto de parada, input() escrito en la
    terminal, entrar en la función, el error explicado y una vuelta que acaba bien."""
    carpeta = registry.HOME / "ejercicios"
    carpeta.mkdir(parents=True)
    archivo = carpeta / "media.py"
    archivo.write_text(EJERCICIO, encoding="utf-8")
    v = uiapp.montar("code", ipc.Hub("code", {"cmd": "openFolder", "folder": carpeta.as_posix()}), Updater())
    esperar(800)
    v.root.requestActivate()
    js(v, f"codeEditor.openFile('{archivo.as_posix()}')")
    panel = None

    def buscar(propiedad, condicion):
        pendientes = [v.root.contentItem()]
        while pendientes:
            item = pendientes.pop()
            if item.property(propiedad) is not None and condicion(item):
                return item
            pendientes.extend(item.childItems())
        return None

    check("CODE abre el ejercicio", esperar(5000, lambda: buscar("breakpoints", lambda i: i.property("isActive")) is not None))
    panel = buscar("breakpoints", lambda i: i.property("isActive"))
    if panel is None:
        v.cerrar()
        return

    # Los ids de dentro del panel (`editor`, `errorBubble`) viven en el contexto del TextEdit.
    interno = buscar("readOnly", lambda i: i.metaObject().className().startswith("QQuickTextEdit")
                     and i.property("readOnly") is False and i.parentItem() is not None)
    contexto = v.engine.contextForObject(interno) if interno is not None else v.engine.contextForObject(panel)

    def pe(expresion):
        e = QQmlExpression(contexto, panel, expresion)
        valor, _ = e.evaluate()
        if e.hasError():
            avisos.append(f"JS panel ({expresion[:60]}): {e.error().toString()}")
        return valor

    def estado():
        return js(v, "codeEditor.depurador.estado")

    def escribir_en_programa(texto):
        # La pestaña de ESTA ejecución: con Python ya elegido y el proceso vivo.
        if estado() != "corriendo":
            return False
        terminal = buscar("isProgram", lambda i: i.property("isProgram") is True and i.property("started")
                          and i.property("exited") is False)
        if terminal is None:
            return False
        e = QQmlExpression(v.engine.contextForObject(terminal), terminal, f"paste({texto!r})")
        e.evaluate()
        return True

    pe("toggleBreakpoint(6)")
    check("punto de parada puesto desde el margen", js(v, f"codeEditor.puntosDe('{archivo.as_posix()}').join()") == "6")
    js(v, "codeEditor.ejecutarPython('depurar')")
    check("F5 abre la pestaña del programa", esperar(8000, lambda: escribir_en_programa("0\n")),
          js(v, "codeEditor.depurador.estado"))
    check("se para en el punto de parada tras el input()",
          esperar(30000, lambda: estado() == "pausa"), str(estado()))
    check("la pausa: línea 6 y cantidad = 0",
          js(v, "codeEditor.depurador.linea") == 6 and pe("lineaEjecucion") == 6
          and "cantidad = 0" in str(js(v, "codeEditor.depurador.variables.map(function(x) { return x.nombre + ' = ' + x.valor; }).join('|')")),
          js(v, "JSON.stringify(codeEditor.depurador.variables)"))
    js(v, "codeEditor.depurador.orden('entrar')")
    check("entrar: dentro de dividir()",
          esperar(10000, lambda: estado() == "pausa" and js(v, "codeEditor.depurador.linea") == 2)
          and js(v, "codeEditor.depurador.pila.length") == 2, js(v, "JSON.stringify(codeEditor.depurador.pila)"))
    js(v, "codeEditor.depurador.orden('seguir')")
    check("el error para en su línea",
          esperar(10000, lambda: js(v, "codeEditor.depurador.motivo") == "error") and js(v, "codeEditor.depurador.linea") == 2)
    esperar(300)
    check("el editor marca el error con su explicación",
          pe("ejecucionError") is True and pe("lineaEjecucion") == 2
          and "dividiendo entre cero" in str(pe("errorEjecucion ? errorEjecucion.explicacion : ''"))
          and pe("errorBubble.visible") is True,
          f"{pe('ejecucionError')} · {pe('lineaEjecucion')} · {pe('JSON.stringify(errorEjecucion)')}")
    check("variables del error: a = 10, b = 0",
          "a = 10|b = 0" in str(js(v, "codeEditor.depurador.variables.map(function(x) { return x.nombre + ' = ' + x.valor; }).join('|')")))
    js(v, "codeEditor.continuarOEjecutar()")
    check("continuar tras el error termina el programa", esperar(10000, lambda: estado() == "terminado")
          and js(v, "codeEditor.depurador.resultado.error.tipo") == "ZeroDivisionError")
    check("sigue marcado tras terminar", pe("lineaEjecucion") == 2 and pe("ejecucionError") is True)
    pe("editor.insert(0, '# ')")
    check("editar quita la marca del error", esperar(1000, lambda: estado() == "") and pe("lineaEjecucion") == 0)
    pe("editor.remove(0, 2)")

    pe("toggleBreakpoint(6)")
    js(v, "codeEditor.ejecutarPython('seguido')")
    check("la segunda ejecución arranca", esperar(15000, lambda: escribir_en_programa("5\n")), str(estado()))
    check("sin pausas y con datos buenos termina bien",
          esperar(30000, lambda: estado() == "terminado") and js(v, "codeEditor.depurador.resultado.codigo") == 0
          and not js(v, "codeEditor.depurador.resultado.error"),
          js(v, "JSON.stringify(codeEditor.depurador.resultado)"))

    # Una librería que no tiene ningún Python: aviso para instalarla (aquí no se instala).
    otro = carpeta / "grafica.py"
    otro.write_text("import libreria_que_no_existe_xyz\nprint('hola')\n", encoding="utf-8")
    js(v, f"codeEditor.openFile('{otro.as_posix()}')")
    esperar(800)
    js(v, "codeEditor.ejecutarPython('seguido')")
    check("falta una librería: se avisa antes de ejecutar",
          esperar(30000, lambda: estado() == "faltan")
          and js(v, "codeEditor.depurador.paquetes.join()") == "libreria_que_no_existe_xyz",
          f"{estado()} · {js(v, 'JSON.stringify(codeEditor.depurador.paquetes)')}")
    check("la orden de instalar usa el mismo Python",
          "-m,pip,install,libreria_que_no_existe_xyz" in str(js(v, "codeEditor.depurador.ordenInstalar().argv.join()")))
    js(v, "codeEditor.depurador.ejecutarIgual()")
    check("«Ejecutar igual» corre y explica el error",
          esperar(30000, lambda: estado() == "terminado")
          and js(v, "codeEditor.depurador.resultado.error ? codeEditor.depurador.resultado.error.tipo : ''") == "ModuleNotFoundError")
    js(v, "codeEditor.terminalOpen = false")
    v.cerrar()


def editor_dividido() -> None:
    """Dos mitades: cada una enseña su pestaña, el foco y Guardar van con la mitad donde se
    escribe, Ctrl+Tab no cruza y cerrar la última de una mitad vuelve a una sola."""
    carpeta = registry.HOME / "dividir"
    carpeta.mkdir(parents=True)
    for nombre in ("a.py", "b.py", "c.py"):
        (carpeta / nombre).write_text(f"# {nombre}\n", encoding="utf-8")
    v = uiapp.montar("code", ipc.Hub("code", {"cmd": "openFolder", "folder": carpeta.as_posix()}), Updater())
    esperar(800)
    v.root.requestActivate()
    for nombre in ("a.py", "b.py", "c.py"):
        js(v, f"codeEditor.openFile('{carpeta.as_posix()}/{nombre}')")
        esperar(300)

    def visibles():
        salida, pendientes = [], [v.root.contentItem()]
        while pendientes:
            item = pendientes.pop()
            if item.metaObject().className().startswith("EditorPane"):
                # En la ventana y no en su padre: cada editor va dentro del `Loader` de su pestaña.
                if item.property("visible"):
                    salida.append((str(item.property("path")).rsplit("/", 1)[-1], round(item.mapToScene(QPointF(0, 0)).x())))
                continue
            pendientes.extend(item.childItems())
        return sorted(salida, key=lambda p: p[1])

    check("sin dividir, un editor a la vista", len(visibles()) == 1, visibles())
    js(v, "codeEditor.dividirEditor()")
    esperar(600)
    check("dividir: b.py a la izquierda y c.py a la derecha",
          [n for n, _x in visibles()] == ["b.py", "c.py"] and visibles()[1][1] > 200, visibles())
    teclear(v.root, "x")
    esperar(200)
    js(v, "codeEditor.save()")
    esperar(400)
    check("se escribe y se guarda en la mitad del foco",
          (carpeta / "c.py").read_text(encoding="utf-8").startswith("x")
          and not (carpeta / "b.py").read_text(encoding="utf-8").startswith("x"),
          (carpeta / "c.py").read_text(encoding="utf-8")[:10])
    js(v, "codeEditor.irALaMitad(0)")
    esperar(300)
    js(v, "codeEditor._cycleTab(1)")
    esperar(300)
    check("Ctrl+Tab no cruza de mitad", str(js(v, "codeEditor.path")).endswith("a.py")
          and js(v, "codeEditor.grupoFoco") == 0, js(v, "codeEditor.path"))
    check("la derecha sigue enseñando lo suyo", [n for n, _x in visibles()] == ["a.py", "c.py"], visibles())

    def ruta_x():
        pendientes = [v.root.contentItem()]
        while pendientes:
            item = pendientes.pop()
            if item.property("_desde") is not None and item.property("_hasta") is not None:
                return item.property("_desde")
            pendientes.extend(item.childItems())
        return None

    check("la ruta del archivo va sobre la mitad con foco (izquierda)", ruta_x() == 0, ruta_x())
    js(v, "codeEditor.irALaMitad(1)")
    esperar(200)
    check("la ruta del archivo va sobre la mitad con foco (derecha)", (ruta_x() or 0) > 200, ruta_x())
    js(v, "codeEditor.closeTab(codeEditor.currentIndex)")
    esperar(500)
    check("sin pestañas a la derecha, una sola mitad",
          js(v, "codeEditor.dividido") is False and len(visibles()) == 1, visibles())
    v.cerrar()


def linea_y_ajuste() -> None:
    """Ctrl+G (línea y «línea:columna»; Esc no mueve nada) y el ajuste de línea de un .md: el
    margen numera sólo la primera fila de cada línea partida y «Ln» sigue a la línea, no a la fila."""
    carpeta = registry.HOME / "ajuste"
    carpeta.mkdir(parents=True)
    larga = "palabra " * 60
    (carpeta / "notas.md").write_text(f"# Notas\n{larga}\nfin\n", encoding="utf-8")
    (carpeta / "codigo.py").write_text("\n".join(f"x{n} = {n}" for n in range(1, 21)) + "\n", encoding="utf-8")
    v = uiapp.montar("code", ipc.Hub("code", {"cmd": "openFolder", "folder": carpeta.as_posix()}), Updater())
    esperar(800)
    v.root.requestActivate()
    js(v, f"codeEditor.openFile('{carpeta.as_posix()}/codigo.py')")
    esperar(500)
    js(v, "codeEditor.irALinea()")
    esperar(200)
    teclear(v.root, "12:3")
    QTest.keyClick(v.root, Qt.Key.Key_Return)
    esperar(300)
    check("Ctrl+G lleva a línea y columna", (js(v, "codeEditor._activePane().currentLine"),
          js(v, "codeEditor._activePane().currentColumn")) == (12, 3),
          (js(v, "codeEditor._activePane().currentLine"), js(v, "codeEditor._activePane().currentColumn")))
    js(v, "codeEditor.irALinea()")
    esperar(200)
    teclear(v.root, "2")
    QTest.keyClick(v.root, Qt.Key.Key_Escape)
    esperar(300)
    check("Esc deja el cursor donde estaba", js(v, "codeEditor._activePane().currentLine") == 12,
          js(v, "codeEditor._activePane().currentLine"))

    js(v, f"codeEditor.openFile('{carpeta.as_posix()}/notas.md')")
    esperar(500)
    js(v, "codeEditor.alternarAjuste()")
    esperar(700)
    filas = js(v, "JSON.stringify(codeEditor._activePane()._filas)")
    filas = json.loads(filas) if filas else []
    check("la línea larga se parte y sólo su primera fila lleva número",
          any(f.get("cont") for f in filas) and [f["line"] for f in filas if not f.get("cont")][:3] == [1, 2, 3],
          [(f["row"], f["line"], f.get("cont")) for f in filas[:8]])
    js(v, "codeEditor._activePane().irA(3, 1)")
    esperar(200)
    check("tras la línea partida, «Ln» dice la línea y no la fila",
          js(v, "codeEditor._activePane().currentLine") == 3, js(v, "codeEditor._activePane().currentLine"))
    js(v, f"codeEditor.openFile('{carpeta.as_posix()}/codigo.py')")
    esperar(300)
    check("el código no se parte", js(v, "codeEditor._activePane().ajuste") is False)
    v.cerrar()


def compilar_y_ejecutar() -> None:
    """Compilar y ejecutar un proyecto que no es de Python: el error de compilación llega al
    panel con su archivo y su línea, y F5 en un .cpp ejecuta el proyecto."""
    carpeta = registry.HOME / "proyecto c"
    (carpeta / "src").mkdir(parents=True)
    (carpeta / "Commands").mkdir()
    (carpeta / "src" / "main.cpp").write_text("int main() {\n  return x;\n}\n", encoding="utf-8")
    (carpeta / "Commands" / "build.bat").write_text(
        "@echo off\r\necho src\\main.cpp(2,10): error C2065: 'x': identificador no declarado\r\nexit /b 2\r\n",
        encoding="utf-8")
    (carpeta / "Commands" / "run.bat").write_text("@echo off\r\necho hola desde el proyecto\r\n", encoding="utf-8")
    v = uiapp.montar("code", ipc.Hub("code", {"cmd": "openFolder", "folder": carpeta.as_posix()}), Updater())
    esperar(800)
    v.root.requestActivate()
    js(v, f"codeEditor.openFile('{carpeta.as_posix()}/src/main.cpp')")
    esperar(400)
    from ..ui import tareas
    sugerido = tareas.sugerir(carpeta)
    check("sugiere los scripts del proyecto", "build.bat" in sugerido["compilar"]
          and "run.bat" in sugerido["ejecutar"], sugerido)
    tareas.guardar(carpeta, sugerido)                                  # lo que hace «Guardar» en la ventanita
    js(v, "codeEditor._revTareas++")
    js(v, "codeEditor.compilarProyecto()")
    check("el error llega al panel", esperar(20000, lambda: js(v, "codeEditor.referencesMode") == "compilacion"),
          js(v, "codeEditor.referencesMode"))
    esperar(400)
    datos = json.loads(js(v, "JSON.stringify(codeEditor.referencesData)") or "[]")
    check("con su archivo y su línea", len(datos) == 1 and datos[0]["path"].endswith("src/main.cpp")
          and datos[0]["line"] == 2, datos)
    check("y se abre allí", js(v, "codeEditor._activePane().currentLine") == 2,
          js(v, "codeEditor._activePane().currentLine"))
    js(v, "codeEditor.continuarOEjecutar()")                        # F5 en un .cpp
    check("F5 fuera de Python ejecuta el proyecto",
          esperar(20000, lambda: "Terminó sin errores" in str(js(v, "codeEditor._toastText"))),
          js(v, "codeEditor._toastText"))
    v.cerrar()


def _panel(v, nombre: str):
    """El `EditorPane` de la pestaña `nombre` y un evaluador con sus ids (`editor`, `tools`…)."""
    panel, pendientes = None, [v.root.contentItem()]
    while pendientes and panel is None:
        item = pendientes.pop()
        if item.property("extraCursors") is not None and str(item.property("path")).endswith(nombre):
            panel = item
        pendientes.extend(item.childItems())
    if panel is None:
        return None, None
    interno, pendientes = None, list(panel.childItems())
    while pendientes and interno is None:
        item = pendientes.pop(0)
        if item.metaObject().className().startswith("QQuickTextEdit") and item.property("readOnly") is False:
            interno = item
        pendientes.extend(item.childItems())
    contexto = v.engine.contextForObject(interno)

    def pe(expresion):
        e = QQmlExpression(contexto, panel, expresion)
        valor, _ = e.evaluate()
        if e.hasError():
            avisos.append(f"JS panel ({expresion[:60]}): {e.error().toString()}")
        return valor
    return panel, pe


def _raton(v, accion, punto: QPointF, mods=Qt.KeyboardModifier.AltModifier) -> None:
    """Con `QTest.mouseEvent`: `mouseMove` no lleva teclas (y el arrastre pide Alt), y un
    `QMouseEvent` mandado a mano no pasa por el dispositivo, así que ningún manejador lo agarra."""
    boton = Qt.MouseButton.NoButton if accion == QTest.MouseAction.MouseMove else Qt.MouseButton.LeftButton
    QTest.mouseEvent(accion, v.root, boton, mods, punto.toPoint())


def _alt_arrastre(v, desde: QPointF, hasta: QPointF, soltar: bool = True) -> None:
    _raton(v, QTest.MouseAction.MousePress, desde)
    for k in range(1, 9):
        _raton(v, QTest.MouseAction.MouseMove, desde + (hasta - desde) * (k / 8))
        esperar(15)
    if soltar:
        _raton(v, QTest.MouseAction.MouseRelease, hasta)
    esperar(120)


def seleccion_en_columna() -> None:
    """Alt+arrastre: un cursor por fila con el tramo entre las dos columnas; la fila que no llega
    se salta; escribir, copiar y deshacer van a todos; Alt+clic sigue añadiendo un cursor y
    arrastrar fuera del panel hace correr la vista."""
    carpeta = registry.HOME / "columna"
    carpeta.mkdir(parents=True)
    tabla = "nombre = 'ana'\nedad   = 30\nx\nciudad = 'bogota'\n"
    (carpeta / "tabla.py").write_text(tabla, encoding="utf-8")
    (carpeta / "largo.py").write_text("".join(f"valor_{n:03d} = {n}\n" for n in range(200)), encoding="utf-8")
    v = uiapp.montar("code", ipc.Hub("code", {"cmd": "openFolder", "folder": carpeta.as_posix()}), Updater())
    esperar(800)
    v.root.requestActivate()
    js(v, f"codeEditor.openFile('{carpeta.as_posix()}/tabla.py')")
    esperar(600)
    panel, pe = _panel(v, "tabla.py")
    check("CODE abre tabla.py", panel is not None)
    if panel is None:
        v.cerrar()
        return

    def punto(linea: int, col: int) -> QPointF:
        """Borde izquierdo de la columna `col` de `linea`, en la ventana (aunque la línea sea más corta)."""
        x, y = json.loads(pe(f"JSON.stringify((function() {{ var r = editor.positionToRectangle(_offsetOfLine({linea}));"
                             f" var s = editor.mapToItem(null, r.x + ({col} - 1) * ceroMetrics.advanceWidth + 1,"
                             f" r.y + r.height / 2); return [s.x, s.y]; }})())"))
        return QPointF(x, y)

    def seleccionados():
        return json.loads(pe("JSON.stringify([editor.selectedText].concat(extraCursors.map(function(c) {"
                             " return editor.text.substring(Math.min(c.a, c.p), Math.max(c.a, c.p)); })))"))

    _alt_arrastre(v, punto(1, 8), punto(4, 9))
    check("Alt+arrastre: el «=» de cada fila, sin la que no llega",
          seleccionados() == ["=", "=", "="], seleccionados())
    check("el cursor principal va con el ratón (línea 4)", pe("currentLine") == 4, pe("currentLine"))
    teclear(v.root, ":")
    esperar(150)
    check("escribir cambia las tres a la vez",
          pe("editor.text") == tabla.replace(" = ", " : ").replace("   = ", "   : "), pe("editor.text"))
    QTest.keyClick(v.root, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    esperar(150)
    check("Ctrl+Z lo deshace de una vez", pe("editor.text") == tabla, pe("editor.text"))

    _alt_arrastre(v, punto(1, 1), punto(2, 3))
    QTest.keyClick(v.root, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    esperar(100)
    check("Ctrl+C copia el bloque, una fila por línea",
          QGuiApplication.clipboard().text() == "no\ned", QGuiApplication.clipboard().text())

    _alt_arrastre(v, punto(1, 30), punto(2, 31))
    check("a la derecha de todo: un cursor al final de cada línea",
          len(seleccionados()) == 2 and pe("extraCursors[0].p") == len("nombre = 'ana'")
          and pe("editor.cursorPosition") == len("nombre = 'ana'\nedad   = 30"),
          (pe("extraCursors.length"), pe("editor.cursorPosition")))
    teclear(v.root, ";")
    esperar(150)
    check("y escribir añade al final de las dos",
          pe("editor.text").startswith("nombre = 'ana';\nedad   = 30;\n"), pe("editor.text")[:40])
    QTest.keyClick(v.root, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    esperar(100)

    _raton(v, QTest.MouseAction.MouseClick, punto(2, 3))
    esperar(150)
    check("Alt+clic sigue añadiendo un cursor", pe("extraCursors.length") == 1, pe("extraCursors.length"))
    _raton(v, QTest.MouseAction.MouseClick, punto(3, 1), Qt.KeyboardModifier.NoModifier)
    esperar(150)
    check("un clic normal los quita", pe("extraCursors.length") == 0, pe("extraCursors.length"))

    js(v, f"codeEditor.openFile('{carpeta.as_posix()}/largo.py')")
    esperar(600)
    panel, pe = _panel(v, "largo.py")
    abajo = QPointF(punto(1, 3).x(), v.root.height() - 4)          # sobre el pie: ya fuera del texto
    _alt_arrastre(v, punto(1, 3), abajo, soltar=False)
    esperar(700)
    corrida, filas = pe("desplazamiento"), pe("extraCursors.length") + 1
    _raton(v, QTest.MouseAction.MouseRelease, abajo)
    esperar(100)
    check("arrastrar bajo el panel hace correr la vista y la columna crece",
          corrida > 0 and filas > 45, (corrida, filas))
    v.cerrar()


def sesion_restaurada() -> None:
    """Las pestañas vuelven al reabrir la carpeta: en su mitad, con el cursor y la vista donde se
    dejaron; lo borrado no vuelve; lo que no se ve no se lee hasta mirarlo; cerrar la carpeta
    las recuerda; y otra ventana en la misma carpeta no las duplica."""
    carpeta = registry.HOME / "sesion"
    carpeta.mkdir(parents=True)
    for nombre in ("a.py", "b.py", "c.py"):
        (carpeta / nombre).write_text("".join(f"{nombre[0]}{n} = {n}\n" for n in range(1, 121)), encoding="utf-8")
    (carpeta / "d.md").write_text("# d\n", encoding="utf-8")
    (registry.HOME / "otra").mkdir()
    raiz = carpeta.as_posix()
    v = uiapp.montar("code", ipc.Hub("code", {"cmd": "openFolder", "folder": raiz}), Updater())
    esperar(800)
    v.root.requestActivate()
    for nombre in ("a.py", "b.py", "c.py", "d.md"):
        js(v, f"codeEditor.openFile('{raiz}/{nombre}')")
        esperar(250)
    js(v, "codeEditor.currentIndex = 0")
    esperar(150)
    js(v, "codeEditor._activePane().irA(5, 2)")
    js(v, "codeEditor.currentIndex = 2")
    esperar(150)
    js(v, "codeEditor.dividirEditor()")                     # c.py, a la derecha
    esperar(300)
    js(v, "codeEditor.currentIndex = 1")                    # b.py, a la izquierda
    esperar(300)
    js(v, "codeEditor._activePane().irA(40, 3)")
    esperar(150)
    paso = js(v, "codeEditor._activePane().lineHeight")
    js(v, f"codeEditor._activePane().volverAVista({paso * 30})")
    esperar(2200)                                           # se guarda sola tras 1,5 s
    try:
        guardada = json.loads((registry.HOME / "sesion_code.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        guardada = {}
    sesion = next(iter(guardada.values()), {})
    check("se guarda sola: cuatro pestañas y la activa", len(sesion.get("pestanas", [])) == 4
          and sesion.get("activa") == 1, sesion)
    v.cerrar()
    (carpeta / "d.md").unlink()

    v = uiapp.montar("code", ipc.Hub("code", {"cmd": "openFolder", "folder": raiz}), Updater())
    esperar(1200)
    v.root.requestActivate()

    def pestanas():
        return json.loads(js(v, "JSON.stringify(codeEditor._indicesDe(function() { return true; }).map(function(i) {"
                                " return [codeEditor._rutaDePestana(i).split('/').pop(), codeEditor._grupoDe(i)]; }))"))

    def leidas():
        salida, pendientes = {}, [v.root.contentItem()]
        while pendientes:
            item = pendientes.pop()
            if item.property("extraCursors") is not None:
                salida[str(item.property("path")).rsplit("/", 1)[-1]] = bool(item.property("_leida"))
                continue
            pendientes.extend(item.childItems())
        return salida

    check("vuelven, cada una en su mitad y sin la borrada",
          pestanas() == [["a.py", 0], ["b.py", 0], ["c.py", 1]], pestanas())
    check("la activa, con su cursor", str(js(v, "codeEditor.path")).endswith("b.py")
          and (js(v, "codeEditor._activePane().currentLine"), js(v, "codeEditor._activePane().currentColumn")) == (40, 3),
          (js(v, "codeEditor.path"), js(v, "codeEditor._activePane().currentLine")))
    check("y la vista donde se dejó", abs(js(v, "codeEditor._activePane().desplazamiento") - paso * 30) < paso,
          (js(v, "codeEditor._activePane().desplazamiento"), paso * 30))
    # a.py, que no se ve, ni siquiera tiene editor todavía (se crea al mirarla: `cargaPestana`).
    check("lo que no se ve no se lee hasta mirarlo", leidas() == {"b.py": True, "c.py": True},
          leidas())
    js(v, "codeEditor.currentIndex = 0")
    esperar(300)
    check("al mirarla se lee, con su cursor", leidas()["a.py"]
          and js(v, "codeEditor._activePane().currentLine") == 5
          and js(v, "codeEditor._activePane().currentColumn") == 2,
          (leidas(), js(v, "codeEditor._activePane().currentLine")))

    js(v, "codeEditor.closeFolder()")
    esperar(300)
    js(v, f"codeEditor.openStandalone('{raiz}')")
    esperar(500)
    check("cerrar la carpeta las recuerda", len(pestanas()) == 3, pestanas())
    js(v, f"codeEditor.openStandalone('{(registry.HOME / 'otra').as_posix()}')")
    esperar(300)
    js(v, f"codeEditor.openStandalone('{raiz}')")
    esperar(500)
    check("ir a otra carpeta y volver no duplica pestañas", len(pestanas()) == 3, pestanas())

    otra = v.anfitrion.crear({"cmd": "openFolder", "folder": raiz})
    esperar(1000)
    check("otra ventana en la misma carpeta no las reabre",
          otra is not None and otra.root.property("_sesionAjena") is True
          and otra.root.property("currentIndex") == -1,
          otra.root.property("currentIndex") if otra is not None else None)
    v.cerrar()

    # Un proyecto registrado: sus pestañas van relativas a su raíz, también al volver.
    demo = proyecto_demo().as_posix()
    v = uiapp.montar("code", ipc.Hub("code", {"cmd": "openProject", "name": "demo"}), Updater())
    esperar(1000)
    js(v, "codeEditor.openFile('paquete/util.py')")
    esperar(300)
    js(v, "codeEditor._activePane().irA(2, 5)")
    esperar(2200)
    v.cerrar()
    v = uiapp.montar("code", ipc.Hub("code", {"cmd": "openProject", "name": "demo"}), Updater())
    esperar(1200)
    check("en un proyecto vuelven igual, relativas a su raíz",
          js(v, "codeEditor.path") == "paquete/util.py"
          and js(v, "codeEditor._rutaDePestana(codeEditor.currentIndex)") == demo + "/paquete/util.py"
          and js(v, "codeEditor._activePane().currentLine") == 2,
          (js(v, "codeEditor.path"), js(v, "codeEditor._activePane().currentLine")))
    v.cerrar()


def _es_texto(item) -> bool:
    """Un Text, TextInput o TextEdit, también los componentes propios que heredan de ellos
    (`RotuloSeccion`, un `component Titulo: Text`…): su clase se llama de otra forma."""
    return item.metaObject().className().startswith("QQuickText") or item.inherits("QQuickText")


def _texto_visible(v, texto: str, dentro: str = ""):
    """El centro (en la ventana) del primer texto visible que dice exactamente eso; con
    `dentro` (una expresión de QML que da un Item), sólo dentro de él."""
    def buscar(item):
        for hijo in item.childItems():
            if not hijo.isVisible():
                continue
            if _es_texto(hijo) and hijo.property("text") == texto:
                return hijo
            hallado = buscar(hijo)
            if hallado is not None:
                return hallado
        return None
    item = buscar(js(v, dentro) if dentro else v.root.contentItem())
    if item is None:
        return None
    return item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()


def _clic(v, texto: str, dentro: str = "") -> bool:
    punto = _texto_visible(v, texto, dentro)
    if punto is None:
        return False
    QTest.mouseClick(v.root, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, punto)
    esperar(150)
    return True


def _escribir(v, texto: str) -> None:
    for letra in texto:
        if letra == "\n":
            QTest.keyClick(v.root, Qt.Key.Key_Return)
        else:
            QTest.keyClick(v.root, letra)
    esperar(60)


def base_de_datos() -> None:
    """Chimera DB con teclas y clics de verdad: abrir una tabla desde el árbol, editar
    escribiendo, Ctrl+S y guardar con copia; el editor SQL con Ctrl+Intro, completar
    con Intro, lo que borra todo pidiendo el nombre y cancelar con Esc."""
    from ..db import copias
    from .test_db_sqlite import base_de_ejemplo
    ruta = base_de_ejemplo(registry.HOME / "tienda.db")
    con = sqlite3.connect(ruta)
    con.execute("CREATE TABLE eventos (id INTEGER PRIMARY KEY, que TEXT)")
    con.executemany("INSERT INTO eventos (que) VALUES (?)", [(f"evento {i}",) for i in range(300)])
    con.commit()
    con.close()
    v = uiapp.montar("db", ipc.Hub("db", {"cmd": "abrirBase", "path": str(ruta)}), Updater())
    check("DB carga", v is not None)
    # Sin pantalla mide 800×800, y por debajo de 820 px el árbol se oculta solo (responsive).
    js(v, "dbApp.showNormal(); dbApp.x = 0; dbApp.y = 0; dbApp.width = 1280; dbApp.height = 800")
    check("llega el esquema sin esperar en la ventana",
          esperar(4000, lambda: js(v, "Object.keys(dbApp.esquemas).length") == 1))

    # El árbol: clic en «clientes» abre su pestaña con las filas.
    check("clic en una tabla del árbol", _clic(v, "clientes"))
    esperar(3000, lambda: js(v, "dbApp.itemVisto() && dbApp.itemVisto().modelo && dbApp.itemVisto().modelo.cargadas") == 4)
    check("se abre su pestaña con sus filas", js(v, "dbApp.pestanaVista.tabla") == "clientes"
          and js(v, "dbApp.itemVisto().modelo.total") == 4, js(v, "dbApp.itemVisto().resumen"))

    # Editar escribiendo sobre la celda: no toca la base hasta guardar.
    check("clic en una celda", _clic(v, "10.5"))
    _escribir(v, "75\n")
    esperar(200)
    check("escribir sobre una celda la cambia (pendiente)", js(v, "dbApp.itemVisto().pendientes") == 1
          and _texto_visible(v, "75.0") is not None, js(v, "dbApp.itemVisto().pendientes"))
    con = sqlite3.connect(ruta)
    check("la base sigue como estaba", con.execute("SELECT saldo FROM clientes WHERE id = 1").fetchone() == (10.5,))
    QTest.keyClick(v.root, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
    esperar(400)
    check("Ctrl+S enseña el SQL antes de guardar",
          _texto_visible(v, 'UPDATE "clientes" SET "saldo" = 75.0 WHERE "rowid" = 1;') is not None)
    check("y se guarda con su botón", _clic(v, "Guardar 1 cambio"))
    # También a que la ventanita acabe de irse: mientras se desvanece se come los clics.
    esperar(3000, lambda: js(v, "dbApp.itemVisto().pendientes") == 0 and not js(v, "dbApp.itemVisto().modelo.cargando")
            and _texto_visible(v, "Guardar 1 cambio") is None)
    check("guardado en la base", con.execute("SELECT saldo FROM clientes WHERE id = 1").fetchone() == (75.0,))
    check("con una copia de seguridad antes", len(copias.listar(str(ruta))) == 1)

    # Elegir varias celdas, como en una hoja: Mayús+clic y arrastrando (lo dice el portapapeles).
    portapapeles = QGuiApplication.clipboard()

    def copiado():
        js(v, "dbApp.itemVisto().rejilla.copiar(false)")
        esperar(100)
        return portapapeles.text().splitlines()

    _clic(v, "Fulano de Tal")
    QTest.mouseClick(v.root, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier,
                     _texto_visible(v, "mengana@example.com"))
    esperar(150)
    check("Mayús+clic elige el rango", copiado() == ["Fulano de Tal\tfulano@example.com",
                                                     "Mengana de Cual\tmengana@example.com"], copiado())
    a, b = _texto_visible(v, "Fulano de Tal"), _texto_visible(v, "p@example.com")
    QTest.mousePress(v.root, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, a)
    for i in range(1, 11):
        QTest.mouseMove(v.root, QPoint(a.x() + (b.x() - a.x()) * i // 10, a.y() + (b.y() - a.y()) * i // 10))
        esperar(20)
    QTest.mouseRelease(v.root, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, b)
    esperar(150)
    check("arrastrar elige el rectángulo", len(copiado()) == 4 and copiado()[-1] == "Perengano 50%\tp@example.com",
          copiado())

    # La rueda desplaza (arrastrar ya no lo hace).
    _clic(v, "eventos")
    esperar(3000, lambda: js(v, "dbApp.itemVisto().modelo.cargadas") >= 200)
    antes = js(v, "dbApp.itemVisto().rejilla.children.length")
    centro = _texto_visible(v, "evento 3")
    rueda = QWheelEvent(QPointF(centro), QPointF(centro), QPoint(0, 0), QPoint(0, -360), Qt.MouseButton.NoButton,
                        Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
    QGuiApplication.sendEvent(v.root, rueda)
    esperar(300)
    check("la rueda desplaza la rejilla", _texto_visible(v, "evento 3") is None and _texto_visible(v, "evento 9") is not None)
    _clic(v, "clientes")
    esperar(300)

    # El editor SQL: Ctrl+T, escribir y Ctrl+Intro.
    QTest.keyClick(v.root, Qt.Key.Key_T, Qt.KeyboardModifier.ControlModifier)
    esperar(500)
    check("Ctrl+T abre una consulta", js(v, "dbApp.pestanaVista.tipo") == "consulta")
    _escribir(v, "SELECT nombre FROM clientes WHERE saldo > 20;")
    QTest.keyClick(v.root, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
    esperar(3000, lambda: js(v, "dbApp.itemVisto().resultados.length") == 1)
    check("Ctrl+Intro ejecuta y trae las filas", js(v, "dbApp.itemVisto().resultados[0].tipo") == "filas"
          and js(v, "dbApp.itemVisto().resultados[0].filas") == 3, js(v, "dbApp.itemVisto().resumen"))
    check("el resultado se ve en la rejilla", _texto_visible(v, "Perengano 50%") is not None)

    # Completar: «etiq» + Intro escribe «etiquetas».
    _escribir(v, "\nSELECT * FROM etiq")
    esperar(300)
    QTest.keyClick(v.root, Qt.Key.Key_Return)
    esperar(400)
    texto = js(v, "dbApp.itemVisto()._actual.texto")
    check("completar acepta con Intro y deja el nombre escrito", texto == "SELECT * FROM etiquetas", texto)

    # Lo que borra todo pide escribir el nombre; sin él, no se ejecuta.
    _escribir(v, ";\nDELETE FROM log")
    QTest.keyClick(v.root, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
    esperar(400)
    check("DELETE sin WHERE pide confirmar", _texto_visible(v, "Borra TODAS las filas de «log».") is not None)
    check("sin el nombre no se ejecuta", con.execute("SELECT count(*) FROM log").fetchone()[0] == 3)
    _escribir(v, "log\n")
    esperar(3000, lambda: js(v, "dbApp.itemVisto().ejecutando") is False
            and js(v, "dbApp.itemVisto().resultados[0].tipo") == "hecho")
    check("con el nombre, sí", con.execute("SELECT count(*) FROM log").fetchone()[0] == 0,
          js(v, "JSON.stringify(dbApp.itemVisto().resultados.map(function(r) { return r.tipo; }))"))

    # Una consulta eterna se corta con Esc y la ventana no se congela.
    js(v, "dbApp.itemVisto().ejecutarTexto('WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n) "
          "SELECT count(*) FROM n WHERE i < 0')")
    inicio = time.monotonic()
    esperar(400)
    check("la ventana sigue atendiendo mientras tanto", time.monotonic() - inicio < 1.5
          and js(v, "dbApp.itemVisto().ejecutando") is True)
    QTest.keyClick(v.root, Qt.Key.Key_Escape)
    check("Esc la cancela", esperar(3000, lambda: js(v, "dbApp.itemVisto().resumen") == "Cancelada."),
          js(v, "dbApp.itemVisto().resumen"))
    con.close()

    # Conexiones a servidores, sin servidor: guardarla, que el fallo se diga y la base se suelte.
    from ..db import credenciales
    credenciales.usar_memoria()
    # Al puerto 1 de esta máquina, donde no escucha nadie (nunca a un servidor de verdad).
    js(v, "conexionVentana.rellenar({motor: 'postgres', nombre: 'Servidor apagado', host: '127.0.0.1', "
          "puerto: 1, base: 'tienda', usuario: 'fulano'}, 'x')")
    js(v, "conexionVentana.guardar()")
    check("la conexión guardada sale en la lista", esperar(2000, lambda: js(v, "dbApp.conexiones.length") == 1))
    check("sin servidor, se avisa y no queda abierta",
          esperar(15000, lambda: js(v, "dbApp._avisoVisible") is True and "No se pudo conectar" in str(js(v, "dbApp._aviso"))),
          js(v, "dbApp._aviso"))
    check("y no queda en las bases abiertas",
          js(v, "dbApp.bases.filter(function(b) { return b.servidor; }).length") == 0)

    # Un servidor sin contraseña (un MySQL local): Enter con el campo vacío conecta, y se recuerda.
    from ..db import conexiones
    perfil = conexiones.guardar({"motor": "mysql", "nombre": "Local sin clave", "host": "127.0.0.1", "puerto": 1,
                                 "base": "tienda", "usuario": "root"})
    js(v, "dbApp.recargarConexiones(); dbApp._aviso = ''")
    js(v, f"dbApp.conectar('{perfil['id']}', '')")
    esperar(300)
    check("sin contraseña guardada, la pide (y deja conectar sin ella)",
          _texto_visible(v, "Conectar sin contraseña") is not None)
    QTest.keyClick(v.root, Qt.Key.Key_Return)
    esperar(300)
    check("Enter con el campo vacío conecta y lo recuerda", conexiones.perfil(perfil["id"])["sin_clave"] is True
          and _texto_visible(v, "Conectar sin contraseña") is None)
    check("(en ese puerto no hay nadie: lo dice, sin volver a pedir la contraseña)",
          esperar(15000, lambda: "No se pudo conectar" in str(js(v, "dbApp._aviso")))
          and _texto_visible(v, "Conectar sin contraseña") is None)
    v.cerrar()


def estudiar_la_base() -> None:
    """Chimera DB estudiando una base, con clics de verdad: el perfil de una tabla y
    filtrar pulsando un valor; la salud por el menú Base y abrir lo que encuentra; el
    diagrama, pasar por una tabla, elegirla, Ctrl+rueda y guardarlo como imagen."""
    from .test_db_estudio import base_de_ejemplo
    ruta = base_de_ejemplo(registry.HOME / "tienda.db")
    v = uiapp.montar("db", ipc.Hub("db", {"cmd": "abrirBase", "path": str(ruta)}), Updater())
    check("DB carga", v is not None)
    # Una pantalla de portátil: en la de 800×800 sin pantalla, las tarjetas quedaban fuera.
    js(v, "dbApp.showNormal(); dbApp.x = 0; dbApp.y = 0; dbApp.width = 1440; dbApp.height = 900")
    check("llega el esquema", esperar(4000, lambda: js(v, "Object.keys(dbApp.esquemas).length") == 1))

    # Perfil: la tercera vista de una tabla; pulsar un valor repetido filtra por él.
    check("clic en una tabla del árbol", _clic(v, "clientes"))
    esperar(3000, lambda: js(v, "dbApp.itemVisto() && dbApp.itemVisto().modelo && dbApp.itemVisto().modelo.cargadas") == 30)
    check("clic en «Perfil»", _clic(v, "Perfil"))
    check("llega el perfil", esperar(4000, lambda: js(v, "!!dbApp.itemVisto().perfil") is True))
    check("cada columna con sus cifras", _texto_visible(v, "ciudad") is not None
          and _texto_visible(v, "SIN REPETIDOS") is not None and _texto_visible(v, "15.5") is not None)
    check("sin la media de la clave ni una lista de valores que no se repiten",
          _texto_visible(v, "Cliente 13") is None and _texto_visible(v, "Ciudad Ejemplo") is not None)
    # «NULL» sólo está en la lista (el mínimo y el máximo dicen «Ciudad Ejemplo» y «Villa Ficticia»).
    check("pulsar un valor repetido", _clic(v, "NULL"))
    esperar(3000, lambda: js(v, "dbApp.itemVisto().modelo.total") == 9 and not js(v, "dbApp.itemVisto().modelo.cargando"))
    check("filtra la tabla por él", js(v, "dbApp.itemVisto().vista") == "datos"
          and js(v, "dbApp.itemVisto().modelo.total") == 9
          and js(v, "dbApp.itemVisto().modelo.filtroDonde") == "\"ciudad\" IS NULL",
          (js(v, "dbApp.itemVisto().modelo.total"), js(v, "dbApp.itemVisto().modelo.filtroDonde")))

    # Salud, por el menú Base.
    check("menú Base", _clic(v, "Base"))
    check("Revisar la salud", _clic(v, "Revisar la salud de la base"))
    check("se abre la pestaña de salud", js(v, "dbApp.pestanaVista.tipo") == "salud")
    check("llega el informe", esperar(4000, lambda: _texto_visible(v, "Filas huérfanas: 2") is not None))
    check("lo grave, en bloque y primero", js(v, "dbApp.itemVisto().datos.hallazgos[0].nivel") == "grave"
          and _texto_visible(v, "1 GRAVE") is not None)
    check("pulsar un hallazgo abre su tabla", _clic(v, "Filas huérfanas: 2"))
    check("en la vista donde se ve", js(v, "dbApp.pestanaVista.tabla") == "pedidos"
          and js(v, "dbApp.itemVisto().vista") == "datos", js(v, "dbApp.pestanaVista.tabla"))

    # Diagrama, desde el árbol: clic derecho en la base.
    punto = _texto_visible(v, "tienda.db")
    QTest.mouseClick(v.root, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, punto)
    esperar(200)
    check("en el menú de la base", _clic(v, "Diagrama de tablas"))
    dentro = "dbApp.itemVisto()"
    check("llega el diagrama", esperar(4000, lambda: js(v, "!!dbApp.itemVisto().datos") is True
                                       and _texto_visible(v, "lineas", dentro) is not None))
    check("todas las tablas y relaciones", js(v, "dbApp.itemVisto().datos.tablas.length") == 10
          and js(v, "dbApp.itemVisto().datos.aristas.length") == 7)
    js(v, "dbApp.itemVisto().zoom = 1")
    esperar(100)
    centro = _texto_visible(v, "productos", dentro)
    QTest.mouseMove(v.root, centro)
    esperar(150)
    check("pasar por una tabla la resalta", js(v, "dbApp.itemVisto().resaltada") == "productos"
          and js(v, "dbApp.itemVisto()._relacionada('lineas')") is True
          and js(v, "dbApp.itemVisto()._relacionada('clientes')") is False)
    QTest.mouseClick(v.root, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, _texto_visible(v, "clientes", dentro))
    esperar(200)
    check("un clic dice qué arrastra borrar", js(v, "dbApp.itemVisto().elegida") == "clientes"
          and _texto_visible(v, "cliente se queda en NULL") is not None
          and _texto_visible(v, "Deja de funcionar la vista ventas.") is not None,
          js(v, "dbApp.itemVisto().elegida"))
    QTest.keyClick(v.root, Qt.Key.Key_Escape)
    esperar(150)
    check("Esc la suelta", js(v, "dbApp.itemVisto().elegida") == "")
    # Arrastrar una tarjeta: se mueve, se recuerda para esa base, y «Reordenar» la devuelve.
    antes = js(v, f"{dentro}._items['notas'].x")
    desde = _texto_visible(v, "notas", dentro)
    QTest.mousePress(v.root, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, desde)
    for paso in range(1, 9):
        QTest.mouseMove(v.root, QPoint(desde.x() + paso * 10, desde.y() + paso * 5))
        esperar(20)
    QTest.mouseRelease(v.root, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                       QPoint(desde.x() + 80, desde.y() + 40))
    esperar(200)
    check("arrastrar una tarjeta la mueve (y no la elige)", js(v, f"{dentro}._items['notas'].x") > antes + 40
          and js(v, f"{dentro}.elegida") == "", (antes, js(v, f"{dentro}._items['notas'].x")))
    check("y se recuerda para esa base", js(v, f"app.posicionesDiagrama({dentro}.ruta).notas !== undefined") is True)
    js(v, f"{dentro}.reordenar()")
    esperar(800)
    check("«Reordenar» la devuelve a su sitio y lo olvida",
          js(v, f"{dentro}._items['notas'].x === {dentro}._items['notas'].modelData.x") is True
          and js(v, f"Object.keys(app.posicionesDiagrama({dentro}.ruta)).length") == 0)
    # El ratón sigue sobre la tarjeta arrastrada (y eso apaga lo que no es de ella): fuera de ahí.
    QTest.mouseMove(v.root, QPoint(5, int(js(v, "dbApp.height")) - 5))
    esperar(100)
    js(v, f"{dentro}.buscar('lin')")
    esperar(200)
    check("buscar enciende la que coincide y apaga el resto", js(v, f"{dentro}._encendida('lineas')") is True
          and js(v, f"{dentro}._encendida('clientes')") is False,
          (js(v, f"{dentro}._encendida('lineas')"), js(v, f"{dentro}._encendida('clientes')"),
           js(v, f"JSON.stringify({dentro}._halladas)")))
    js(v, f"{dentro}.buscar('')")
    js(v, f"{dentro}.zoom = 1")
    esperar(600)
    centro = _texto_visible(v, "pedidos", dentro)
    rueda = QWheelEvent(QPointF(centro), QPointF(centro), QPoint(0, 0), QPoint(0, 120), Qt.MouseButton.NoButton,
                        Qt.KeyboardModifier.ControlModifier, Qt.ScrollPhase.NoScrollPhase, False)
    QGuiApplication.sendEvent(v.root, rueda)
    esperar(150)
    check("Ctrl+rueda acerca", js(v, "dbApp.itemVisto().zoom") > 1, js(v, "dbApp.itemVisto().zoom"))
    png = registry.HOME / "diagrama.png"
    js(v, f"dbApp.itemVisto().guardarImagen('{png.as_posix()}')")
    check("se guarda como imagen", esperar(4000, lambda: png.exists() and png.stat().st_size > 5000))
    QTest.mouseDClick(v.root, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, _texto_visible(v, "productos", dentro))
    esperar(300)
    check("doble clic abre sus datos", js(v, "dbApp.pestanaVista.tabla") == "productos"
          and js(v, "dbApp.itemVisto().vista") == "datos")
    v.cerrar()


def graficar_una_tabla() -> None:
    """Chimera DB dibujando una tabla, con clics y teclas de verdad: la gráfica que sale
    sola (por mes, aunque la fecha sea TEXT); pasar y pulsar una barra filtra la tabla y
    sus filas salen debajo; con una editada sin guardar no se cambia de barra, ni se
    filtra, ni F5 la tira; guardarla rehace la gráfica con la barra elegida; Esc la
    suelta; líneas y el eje con el desplegable; el SQL a mano, que no filtra ni escribe."""
    from .test_db_graficas import base_de_ejemplo
    ruta = base_de_ejemplo(registry.HOME / "tienda.db")
    v = uiapp.montar("db", ipc.Hub("db", {"cmd": "abrirBase", "path": str(ruta)}), Updater())
    check("DB carga", v is not None)
    js(v, "dbApp.showNormal(); dbApp.x = 0; dbApp.y = 0; dbApp.width = 1440; dbApp.height = 900")
    check("llega el esquema", esperar(4000, lambda: js(v, "Object.keys(dbApp.esquemas).length") == 1))
    g, pestana = "dbApp.itemVisto().grafica", "dbApp.itemVisto()"

    def barra(serie: int, categoria: int) -> QPoint:
        lienzo = js(v, f"{g}.lienzo")
        return lienzo.mapToScene(lienzo.centroDe(serie, categoria)).toPoint()

    def quieta() -> bool:
        return js(v, f"!{g}.cargando && !{pestana}.modelo.cargando") is True

    check("clic en una tabla del árbol", _clic(v, "pedidos"))
    esperar(3000, lambda: js(v, f"{pestana} && {pestana}.modelo && {pestana}.modelo.total") == 120)
    check("clic en «Gráfica»", _clic(v, "Gráfica"))
    check("se dibuja sola, por mes aunque la fecha sea TEXT",
          esperar(4000, lambda: js(v, f"!!{g}.datos && !{g}.cargando") is True)
          and (js(v, f"{g}.ejeX"), js(v, f"{g}.agrupar"), js(v, f"{g}.datos.categorias.length")) == ("fecha", "mes", 6),
          js(v, f"{g}.datos.sql"))
    check("con su SQL a la vista", "strftime('%Y-%m', \"fecha\")" in str(js(v, f"{g}.sqlGenerado")))

    # Pasar y pulsar una barra: la tabla se filtra por ella y sus filas salen debajo.
    QTest.mouseMove(v.root, barra(0, 1))
    esperar(150)
    check("pasar por una barra dice qué es", js(v, f"{g}.lienzo.pista.titulo") == "2026-02")
    esperado = js(v, f"{g}.datos.valores[0][1]")
    QTest.mouseClick(v.root, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, barra(0, 1))
    esperar(3000, lambda: quieta() and js(v, f"{pestana}.modelo.total") == esperado)
    filtro = "strftime('%Y-%m', \"fecha\") = '2026-02'"
    check("pulsarla filtra la tabla por ella", js(v, f"{g}.categoriaElegida") == 1
          and js(v, f"{pestana}.modelo.filtroDonde") == filtro and js(v, f"{pestana}.modelo.total") == esperado,
          (js(v, f"{pestana}.modelo.filtroDonde"), js(v, f"{pestana}.modelo.total"), esperado))
    # La rejilla crea sus celdas en el fotograma siguiente: con la máquina cargada, se espera.
    check("y sus filas salen debajo", esperar(3000, lambda: _texto_visible(v, "47.5") is not None
                                              and _texto_visible(v, "2026-02-01") is not None))

    # Editar una de ellas: hasta guardar, ni otra barra, ni filtrar, ni F5 la tiran.
    check("clic en una celda de sus filas", _clic(v, "47.5"))
    _escribir(v, "48\n")
    esperar(200)
    check("editarla queda pendiente", js(v, f"{pestana}.pendientes") == 1 and _texto_visible(v, "48.0") is not None)
    check("la gráfica se bloquea y dice por qué", js(v, f"{g}.bloqueada") is True and _texto_visible(
        v, "1 cambio sin guardar en las filas de la barra: guárdalos o descártalos para cambiar la gráfica.") is not None)
    QTest.mouseClick(v.root, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, barra(0, 2))
    esperar(300)
    check("pulsar otra barra no tira lo editado", js(v, f"{g}.categoriaElegida") == 1
          and js(v, f"{pestana}.pendientes") == 1 and js(v, f"{pestana}.modelo.filtroDonde") == filtro
          and "sin guardar" in str(js(v, "dbApp._aviso")), js(v, "dbApp._aviso"))
    QTest.keyClick(v.root, Qt.Key.Key_F5)
    esperar(300)
    check("F5 tampoco", js(v, f"{pestana}.pendientes") == 1 and _texto_visible(v, "48.0") is not None)
    check("en Datos, con su filtro", _clic(v, "Datos") and _texto_visible(v, filtro) is not None)
    QTest.keyClick(v.root, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
    QTest.keyClick(v.root, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    _escribir(v, "1 = 1\n")
    esperar(300)
    check("filtrar a mano tampoco (y el buscador no miente)", js(v, f"{pestana}.pendientes") == 1
          and js(v, f"{pestana}.modelo.filtroDonde") == filtro and _texto_visible(v, filtro) is not None
          and _texto_visible(v, "1 = 1") is None)
    check("al volver a la gráfica sigue elegida", _clic(v, "Gráfica") and js(v, f"{g}.categoriaElegida") == 1)

    # Guardar: la gráfica se rehace y la barra sigue elegida.
    QTest.keyClick(v.root, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
    esperar(400)
    check("Ctrl+S enseña el SQL", _texto_visible(v, 'UPDATE "pedidos" SET "total" = 48.0 WHERE "rowid" = 22;') is not None)
    check("y se guarda con su botón", _clic(v, "Guardar 1 cambio"))
    esperar(4000, lambda: js(v, f"{pestana}.pendientes") == 0 and quieta())
    esperar(300, quieta)
    con = sqlite3.connect(ruta)
    check("guardado en la base", con.execute("SELECT total FROM pedidos WHERE id = 22").fetchone() == (48.0,))
    con.close()
    check("se rehace con la barra elegida", js(v, f"{g}.categoriaElegida") == 1 and js(v, f"{g}.bloqueada") is False
          and js(v, f"{pestana}.modelo.filtroDonde") == filtro)

    # Esc suelta la barra: la tabla vuelve entera.
    QTest.keyClick(v.root, Qt.Key.Key_Escape)
    esperar(3000, lambda: quieta() and js(v, f"{pestana}.modelo.total") == 120)
    check("Esc suelta la barra", js(v, f"{g}.categoriaElegida") == -1 and js(v, f"{pestana}.modelo.filtroDonde") == ""
          and js(v, f"{pestana}.modelo.total") == 120, js(v, f"{pestana}.modelo.filtroDonde"))

    # Líneas, y el eje X con el desplegable.
    check("clic en «Líneas»", _clic(v, "Líneas"))
    check("se dibuja con líneas", esperar(3000, lambda: js(v, f"{g}.datos.tipo") == "lineas" and quieta()))
    check("abrir el desplegable del eje", _clic(v, "fecha"))
    check("elegir «estado»", _clic(v, "estado"))
    check("se dibuja por estado", esperar(3000, lambda: js(v, f"{g}.ejeX") == "estado" and quieta()
                                          and js(v, f"{g}.datos.categorias.length") == 6),
          js(v, f"{g}.datos.categorias"))

    # El SQL escrito a mano: se dibuja, pero el clic no filtra y no deja escribir.
    # Con la máquina cargada, el dibujo por «estado» puede seguir llegando: se espera a que acabe.
    esperar(3000, quieta)
    area = js(v, f"{g}.sqlArea")
    QTest.mouseClick(v.root, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     area.mapToScene(QPointF(60, 14)).toPoint())
    esperar(2000, lambda: js(v, f"{g}.sqlArea.activeFocus") is True)
    QTest.keyClick(v.root, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    _escribir(v, "SELECT cliente, count(*) FROM pedidos GROUP BY 1")
    QTest.keyClick(v.root, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
    esperar(3000, lambda: js(v, f"{g}.datos.libre") is True and quieta())
    check("Ctrl+Intro dibuja el SQL a mano", js(v, f"{g}.datos.categorias") == ["C0", "C1", "C2", "C3", "C4"]
          and _texto_visible(v, "EDITADO A MANO") is not None,
          (js(v, f"{g}.datos.error"), js(v, f"{g}.sqlArea.text")))
    QTest.mouseClick(v.root, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, barra(0, 0))
    esperar(200)
    check("su clic no filtra y lo dice", js(v, f"{g}.categoriaElegida") == -1
          and "SQL escrito a mano" in str(js(v, "dbApp._aviso")))
    QTest.mouseClick(v.root, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     area.mapToScene(QPointF(60, 14)).toPoint())
    QTest.keyClick(v.root, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    _escribir(v, "DELETE FROM pedidos")
    QTest.keyClick(v.root, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
    esperar(3000, lambda: bool(js(v, f"{g}.datos.error")) and quieta())
    con = sqlite3.connect(ruta)
    check("y no deja escribir", "sólo lee" in str(js(v, f"{g}.datos.error"))
          and con.execute("SELECT count(*) FROM pedidos").fetchone() == (120,), js(v, f"{g}.datos.error"))
    con.close()
    check("«Volver al generado»", _clic(v, "Volver al generado")
          and esperar(3000, lambda: js(v, f"{g}.datos.libre") is False and quieta()))

    png = registry.HOME / "grafica.png"
    js(v, f"{g}.guardarImagen('{png.as_posix()}')")
    check("se guarda como imagen", esperar(4000, lambda: png.exists() and png.stat().st_size > 5000))
    v.cerrar()


def _texto_con(v, trozo: str, dentro: str = ""):
    """Como `_texto_visible`, pero con el texto que CONTIENE `trozo` (uno con formato, <b>…)."""
    def buscar(item):
        for hijo in item.childItems():
            if not hijo.isVisible():
                continue
            if _es_texto(hijo) and trozo in str(hijo.property("text") or ""):
                return hijo
            hallado = buscar(hijo)
            if hallado is not None:
                return hallado
        return None
    item = buscar(js(v, dentro) if dentro else v.root.contentItem())
    return None if item is None else item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()


def _mandados() -> list:
    """Lo que la ventana manda a las otras apps, sin abrirlas de verdad."""
    mandados: list = []
    ipc.send = lambda rol, mensaje: mandados.append((rol, dict(mensaje))) or True
    return mandados


def db_con_code() -> None:
    """Chimera DB con CODE, con clics de verdad: «dónde se usa» desde el árbol (el proyecto de
    la base se reconoce solo), filtrar por SQL y abrir una línea en CODE; desde el diagrama; una
    base de fuera pregunta dónde buscar y lo recuerda; y un .sql que llega de CODE: su pestaña,
    todo / la sentencia del cursor / lo elegido, lo que borra todo sigue pidiendo el nombre y
    «Abrir en CODE» vuelve al archivo."""
    from ..db import destinos, usos
    from .test_db_usos import proyecto_de_ejemplo
    mandados = _mandados()
    raiz = proyecto_de_ejemplo(registry.HOME / "tienda")
    registry.register(raiz, "tienda", files=6, lines=20, languages=["Python"])
    base = raiz / "tienda.db"
    con = sqlite3.connect(base)
    con.executemany("INSERT INTO clientes (nombre) VALUES (?)", [("Fulano de Tal",), ("Mengana de Cual",)])
    con.commit()
    con.close()
    v = uiapp.montar("db", ipc.Hub("db", {"cmd": "abrirBase", "path": str(base)}), Updater())
    check("DB carga", v is not None)
    js(v, "dbApp.showNormal(); dbApp.x = 0; dbApp.y = 0; dbApp.width = 1440; dbApp.height = 900")
    check("llega el esquema", esperar(4000, lambda: js(v, "Object.keys(dbApp.esquemas).length") == 1))
    item = "dbApp.itemVisto()"

    # Dónde se usa, desde el menú de la tabla en el árbol.
    QTest.mouseClick(v.root, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, _texto_visible(v, "clientes"))
    esperar(200)
    check("en el menú de la tabla", _clic(v, "Dónde se usa en el código"))
    check("se abre su pestaña y busca sola en el proyecto de la base",
          js(v, "dbApp.pestanaVista.tipo") == "usos"
          and esperar(5000, lambda: js(v, f"!!{item}.datos && !{item}.buscando") is True)
          and js(v, f"{item}.donde.proyecto") == "tienda" and js(v, f"{item}.donde.automatico") is True,
          js(v, f"JSON.stringify({item}.donde)"))
    check("lo que parece SQL, primero", js(v, f"{item}.datos.resumen.sql") == 4
          and js(v, f"{item}.filas[0].rel") == "sql/esquema.sql" and _texto_visible(v, "sql/esquema.sql") is not None)
    check("filtrar por SQL", _clic(v, "SQL  4") and js(v, f"{item}.filas.length") == 6, js(v, f"{item}.filas.length"))
    check("clic en una línea", _texto_con(v, "public.") is not None)
    QTest.mouseClick(v.root, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, _texto_con(v, "public."))
    esperar(150)
    check("la abre en CODE, en su proyecto y en esa línea", mandados[-1:] == [
        ("code", {"cmd": "openFile", "project": "tienda", "path": "sql/esquema.sql", "line": 3})], mandados[-1:])

    # Desde el diagrama: «si borras la tabla» también rompe el código.
    check("menú Base", _clic(v, "Base") and _clic(v, "Diagrama de tablas"))
    check("llega el diagrama", esperar(4000, lambda: js(v, f"!!{item}.datos") is True))
    QTest.mouseClick(v.root, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     _texto_visible(v, "clientes", item))
    esperar(200)
    check("«Dónde se usa en el código» vuelve a su pestaña", _clic(v, "Dónde se usa en el código")
          and js(v, "dbApp.pestanaVista.tipo") == "usos" and js(v, "dbApp.pestanaVista.tabla") == "clientes")

    # Una base de fuera de la biblioteca: se pregunta dónde está su código, y se recuerda.
    suelta = registry.HOME / "suelta.db"
    shutil.copyfile(base, suelta)
    js(v, f"dbApp.abrir('{suelta.as_posix()}')")
    check("llega su esquema", esperar(4000, lambda: js(v, "Object.keys(dbApp.esquemas).length") == 2))
    js(v, "dbApp.abrirUsos(dbApp.baseActual.ruta, 'clientes')")
    esperar(200)
    check("pregunta dónde buscar", js(v, f"{item}.eligiendo") is True
          and _texto_visible(v, "¿Dónde está el código que usa «suelta.db»?") is not None)
    check("elegir el proyecto con un clic", _clic(v, "tienda")
          and esperar(5000, lambda: js(v, f"!!{item}.datos && !{item}.buscando") is True)
          and js(v, f"{item}.datos.resumen.sql") == 4)
    check("y se recuerda para esa base", usos.donde_buscar(str(suelta)).get("proyecto") == "tienda")

    # Un .sql que llega de CODE (lo mismo que manda `ui/sql_en_db.py`).
    archivo = raiz / "sql" / "consulta.sql"
    texto = "SELECT nombre FROM clientes;\nSELECT count(*) FROM clientes;\n"
    archivo.write_text(texto, encoding="utf-8")
    destino = {"tipo": "sqlite", "ruta": str(base)}

    def desde_code(txt, cursor, desde, hasta, modo):
        m = destinos.mensaje(str(archivo), destino, txt, cursor, desde, hasta, modo)
        js(v, f"dbApp.handleMessage({json.dumps(m)})")
        esperar(3000, lambda: js(v, f"{item}.ejecutando") is False)
        return m

    m = desde_code(texto, 0, 0, 0, "todo")
    antes = js(v, "dbApp.pestanaActual")
    check("abre su pestaña, con el nombre del archivo", js(v, "dbApp.pestanaVista.titulo") == "consulta.sql"
          and js(v, "dbApp.pestanaVista.tipo") == "consulta")
    check("y lo ejecuta todo", js(v, f"{item}.resultados.length") == 2
          and js(v, f"{item}.resultados[1].tipo") == "filas", js(v, f"{item}.resumen"))
    check("dice de dónde viene", _texto_visible(v, "desde CODE · lo que cambies aquí no se guarda en el archivo") is not None)
    check("el texto aparte se leyó y se borró", not Path(m["textoEn"]).exists())
    desde_code(texto, texto.index("count"), 0, 0, "actual")
    check("la sentencia del cursor, en la MISMA pestaña", js(v, "dbApp.pestanaActual") == antes
          and js(v, f"{item}.resultados.length") == 1 and "count" in js(v, f"{item}.resultados[0].sql"))
    desde_code(texto, 0, 0, len("SELECT nombre FROM clientes;"), "todo")
    check("lo elegido, sólo eso", js(v, f"{item}.resultados.length") == 1
          and "nombre" in js(v, f"{item}.resultados[0].sql"))
    desde_code("DELETE FROM clientes", 0, 0, 0, "todo")
    con = sqlite3.connect(base)
    check("lo que borra todo sigue pidiendo el nombre", _texto_visible(v, "Borra TODAS las filas de «clientes».") is not None
          and con.execute("SELECT count(*) FROM clientes").fetchone() == (2,))
    con.close()
    QTest.keyClick(v.root, Qt.Key.Key_Escape)
    esperar(200)
    check("«Abrir en CODE»", _clic(v, "Abrir en CODE"))
    check("vuelve al archivo en CODE", mandados[-1:] == [
        ("code", {"cmd": "openFile", "project": "tienda", "path": "sql/consulta.sql", "line": 1})], mandados[-1:])
    v.cerrar()


def sql_desde_code() -> None:
    """CODE con un .sql, con teclas y clics de verdad: la ficha de la barra dice «Elegir base»;
    Ctrl+Intro pregunta contra cuál (la del proyecto sale), se elige con un clic y se manda a DB
    la sentencia del cursor; se recuerda; Ctrl+Mayús+Intro con algo elegido manda eso, y F5 todo."""
    from ..db import destinos
    mandados = _mandados()
    carpeta = registry.HOME / "tienda"
    (carpeta / "sql").mkdir(parents=True)
    base = carpeta / "tienda.db"
    sqlite3.connect(base).execute("CREATE TABLE clientes (id INTEGER PRIMARY KEY)").connection.close()
    archivo = carpeta / "sql" / "consulta.sql"
    texto = "SELECT 1;\nSELECT 2;\n"
    archivo.write_text(texto, encoding="utf-8")
    v = uiapp.montar("code", ipc.Hub("code", {"cmd": "openFolder", "folder": carpeta.as_posix()}), Updater())
    esperar(800)
    v.root.requestActivate()
    js(v, f"codeEditor.openFile('{archivo.as_posix()}')")
    check("CODE abre el .sql", esperar(5000, lambda: js(v, "codeEditor._esSql") is True))
    esperar(300)
    check("la barra dice contra qué base: todavía ninguna", _texto_visible(v, "Elegir base") is not None)
    js(v, "codeEditor._activePane().focusEditor()")
    QTest.keyClick(v.root, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
    esperar(300)
    check("Ctrl+Intro pregunta contra cuál", _texto_visible(v, "EJECUTAR EN CHIMERA DB  ·  consulta.sql") is not None
          and _texto_visible(v, "en el proyecto") is not None and mandados == [])
    # Por su detalle: «tienda.db» también está en el árbol de archivos.
    check("elegirla con un clic", _clic(v, "en el proyecto"))
    esperar(200)
    enviado = mandados[0][1] if mandados else {}
    check("manda a DB la sentencia del cursor", mandados[:1] and mandados[0][0] == "db"
          and enviado.get("cmd") == "ejecutarSql" and enviado.get("modo") == "actual"
          and os.path.normcase(enviado.get("base", {}).get("ruta", "")) == os.path.normcase(str(base))
          and destinos.leer_texto(enviado.get("textoEn", "")) == texto, enviado)
    check("sin tocar el texto (Ctrl+Intro no es un salto de línea)", js(v, "codeEditor._activePane().text") == texto)
    check("se recuerda para el archivo y la barra la nombra", js(v, "codeEditor._destinoSql.nombre") == "tienda.db"
          and os.path.normcase(destinos.elegido(str(archivo)).get("ruta", "")) == os.path.normcase(str(base)))
    js(v, "codeEditor._activePane().focusEditor()")
    QTest.keyClick(v.root, Qt.Key.Key_Home, Qt.KeyboardModifier.ControlModifier)
    QTest.keyClick(v.root, Qt.Key.Key_End, Qt.KeyboardModifier.ShiftModifier)
    QTest.keyClick(v.root, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
    esperar(200)
    enviado = mandados[-1][1] if len(mandados) > 1 else {}
    check("Ctrl+Mayús+Intro manda lo elegido", len(mandados) == 2 and enviado.get("modo") == "todo"
          and (enviado.get("desde"), enviado.get("hasta")) == (0, len("SELECT 1;")), enviado)
    QTest.keyClick(v.root, Qt.Key.Key_F5)
    esperar(200)
    check("F5 también, en un .sql", len(mandados) == 3 and mandados[-1][1].get("modo") == "todo")
    for _rol, m in mandados:
        destinos.leer_texto(m.get("textoEn", ""))
    v.cerrar()


def panorama_y_xampp() -> None:
    """Chimera DB con clics de verdad: el nombre de la base abre su panorama (todas las
    tablas); elegir una enciende sus relacionadas y su ficha; una columna en común enciende
    las suyas; la lista ordena; doble clic abre los datos; Ctrl+B oculta el árbol; la densidad
    cambia en vivo. Y el MySQL de XAMPP apagado: en vez del error, se ofrece abrir la base con
    el servidor de Chimera (su panel, con la base pendiente) o arrancar el de XAMPP, que se
    arranca (un XAMPP falso cuyo «mysqld» es un Python que escucha y se cierra solo)."""
    from ..db import conexiones, credenciales, servidores_locales
    from .test_db_panorama import base_sigi
    from .test_db_servidores_locales import puerto_libre, xampp_falso
    credenciales.usar_memoria()
    base = base_sigi(registry.HOME / "sigi.db")
    v = uiapp.montar("db", ipc.Hub("db", {"cmd": "abrirBase", "path": str(base)}), Updater())
    check("DB carga", v is not None)
    js(v, "dbApp.showNormal(); dbApp.x = 0; dbApp.y = 0; dbApp.width = 1366; dbApp.height = 723")
    check("llega el esquema", esperar(4000, lambda: js(v, "Object.keys(dbApp.esquemas).length") == 1))
    item = "dbApp.itemVisto()"

    check("clic en el nombre de la base", _clic(v, "sigi.db"))
    check("abre su panorama", js(v, "dbApp.pestanaVista.tipo") == "panorama"
          and esperar(5000, lambda: js(v, f"!!{item}.datos && !{item}.cargando") is True))
    check("todas las tablas en el mapa, con sus cifras", js(v, f"{item}.tablas.length") == 6
          and _texto_visible(v, "6 tablas") is not None and _texto_visible(v, "2 relaciones") is not None)
    # Dentro de la pestaña: el árbol de la izquierda también dice «criterios_alta_medica».
    # El mapa se reparte tras un temporizador: con la máquina cargada, el nombre aún no se ve.
    esperar(3000, lambda: _texto_visible(v, "criterios_alta_medica", item) is not None)
    check("clic en una tabla del mapa", _clic(v, "criterios_alta_medica", item))
    check("se elige, se encienden sus relacionadas y sale su ficha",
          js(v, f"{item}.elegida") == "criterios_alta_medica" and js(v, f"!!{item}._resalte['jugadores']") is True
          and js(v, f"!!{item}._resalte['dinanometria']") is False and _texto_visible(v, "SE RELACIONA CON") is not None
          and _texto_con(v, "jugadores  ·  cedula") is not None)
    QTest.keyClick(v.root, Qt.Key.Key_Escape)
    esperar(150)
    check("Esc la suelta", js(v, f"{item}.elegida") == "")
    check("una columna en común enciende sus tablas", _clic(v, "nombre_completo  ·  6 tablas", item)
          and js(v, f"Object.keys({item}._resalte).length") == 6)
    check("la lista, ordenada por filas", _clic(v, "Lista", item) and js(v, f"{item}.ordenada[0].nombre") in
          ("jugadores", "criterios_alta_medica", "dinanometria"))
    check("ordenar por nombre", _clic(v, "TABLA", item) and js(v, f"{item}.ordenada[0].nombre") == "bienestar_jugador")
    QTest.mouseDClick(v.root, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, _texto_visible(v, "dinanometria", item))
    esperar(300)
    check("doble clic abre sus datos", js(v, "dbApp.pestanaVista.tabla") == "dinanometria"
          and js(v, "dbApp.pestanaVista.tipo") == "tabla")

    QTest.keyClick(v.root, Qt.Key.Key_B, Qt.KeyboardModifier.ControlModifier)
    esperar(150)
    check("Ctrl+B oculta el árbol", js(v, "dbApp.arbolVisible") is False)
    QTest.keyClick(v.root, Qt.Key.Key_B, Qt.KeyboardModifier.ControlModifier)
    esperar(150)
    check("y lo vuelve a enseñar", js(v, "dbApp.arbolVisible") is True)
    check("compacta de fábrica", js(v, "theme.db_fila") == 22 and js(v, f"{item}.rejilla.altoFila") == 22)
    js(v, "app.setDensidad('comoda')")
    esperar(150)
    check("la densidad cambia en vivo", js(v, "theme.db_fila") == 26 and js(v, f"{item}.rejilla.altoFila") == 26)
    js(v, "app.setDensidad('compacta')")

    # El MySQL de XAMPP apagado (el de verdad nunca se toca).
    puerto = puerto_libre()
    raiz = xampp_falso(registry.HOME / "xampp", puerto)
    guion = registry.HOME / "servidor.py"
    # Escucha, cierra cada conexión (no habla MySQL) y se apaga solo a los 12 s.
    guion.write_text("import socket, sys, time\ns = socket.socket(); s.bind(('127.0.0.1', int(sys.argv[1]))); "
                     "s.listen(5); s.settimeout(0.5); fin = time.time() + 12\n"
                     "while time.time() < fin:\n    try:\n        s.accept()[0].close()\n"
                     "    except OSError:\n        pass\n", encoding="utf-8")
    servidores_locales.RAICES = (str(raiz),)
    servidores_locales.orden_de = lambda instalacion: [sys.executable, str(guion), str(puerto)]
    perfil = conexiones.guardar({"motor": "mysql", "nombre": "SIGI", "host": "localhost", "puerto": puerto,
                                 "base": "examenes", "usuario": "root", "sin_clave": True})
    js(v, "dbApp.recargarConexiones(); dbApp._aviso = ''")
    esperar(200)
    check("clic en la conexión guardada", _clic(v, "SIGI"))
    check("apagado: en vez del error, ofrece abrirla con Chimera (y, aparte, arrancar el de XAMPP)",
          esperar(15000, lambda: _texto_visible(v, f"MySQL no está en marcha en localhost:{puerto}.") is not None)
          and _texto_visible(v, "Abrir con Chimera") is not None and _texto_visible(v, "Arrancar el de XAMPP") is not None
          and "No se pudo" not in str(js(v, "dbApp._aviso")), js(v, "dbApp._aviso"))
    # Sin servidor de Chimera instalado: su panel, con la base apuntada para después (nada se descarga aquí).
    check("«Abrir con Chimera»", _clic(v, "Abrir con Chimera"))
    check("abre el panel del servidor con «examenes» pendiente",
          js(v, "dbApp.pestanaVista.tipo") == "servidor" and js(v, f"{item}.pendiente.base") == "examenes"
          and js(v, f"{item}.pendiente.origen.nombre") == "XAMPP"
          and _texto_con(v, "Después se importará «examenes» de XAMPP") is not None)
    check("clic otra vez en la conexión", _clic(v, "SIGI"))
    check("y otra vez lo ofrece", esperar(15000, lambda: _texto_visible(v, "Arrancar el de XAMPP") is not None))
    check("«Arrancar el de XAMPP»", _clic(v, "Arrancar el de XAMPP"))
    check("lo arranca (el puerto ya escucha)", esperar(20000, lambda: servidores_locales.escucha("localhost", puerto)))
    check("sin quedarse como costumbre de esa conexión", conexiones.perfil(perfil["id"])["arrancar_local"] is False)
    # El «servidor» falso no habla MySQL: la conexión falla después, y lo dice sin volver a ofrecer arrancar.
    check("(lo que falla después se dice tal cual)", esperar(15000, lambda: "No se pudo conectar" in str(js(v, "dbApp._aviso")))
          and _texto_visible(v, "Arrancar el de XAMPP") is None, js(v, "dbApp._aviso"))
    v.cerrar()


def cerrar_sin_cambios() -> None:
    """CODE con teclas de verdad: una pestaña restaurada sin mirar no se marca por un aviso de
    Qt sin edición; escribir y borrar lo mismo marca la pestaña, pero cerrarla no pregunta
    (guardarla dejaría el archivo igual); con un cambio de verdad, sí."""
    from PySide6.QtCore import QMetaObject
    carpeta = registry.HOME / "proyecto"
    carpeta.mkdir(parents=True)
    (carpeta / "a.py").write_text("valor = 1\n", encoding="utf-8")
    (carpeta / "b.py").write_bytes(b"otro = 2\r\n")
    # La sesión de la vez anterior: a.py a la vista y b.py restaurada sin mirar (sin leer todavía).
    from ..ui import sesion_code
    raiz = carpeta.as_posix()
    sesion_code.guardar("folder:" + str(carpeta), {
        "pestanas": [{"ruta": f"{raiz}/{n}", "grupo": 0, "linea": 1, "col": 1, "arriba": 1} for n in ("a.py", "b.py")],
        "activa": 0, "visibles": [0, -1], "division": 0.5})
    v = uiapp.montar("code", ipc.Hub("code", {"cmd": "openFolder", "folder": raiz}), Updater())
    esperar(800)
    v.root.requestActivate()

    def panel_de(nombre):
        pendientes = [v.root.contentItem()]
        while pendientes:
            item = pendientes.pop()
            if item.property("extraCursors") is not None and str(item.property("path")).endswith(nombre):
                return item
            pendientes.extend(item.childItems())
        return None

    # Qt avisa de «texto cambiado» sin que nadie escriba (en Windows, con las pestañas restauradas
    # sin mirar, cerrar CODE preguntaba por cinco archivos intactos).
    # Sin mirarla no tiene ni editor (se crea al verla: ver `cargaPestana`), así que no hay nada
    # que Qt pueda ensuciar; el aviso de Qt se prueba ya con su editor.
    check("b.py restaurada sin mirar: su pestaña está, su editor aún no",
          js(v, f"codeEditor._tabIndexFor('{raiz}/b.py')") == 1 and panel_de("b.py") is None
          and js(v, "codeEditor._pane(1)") is None,
          (js(v, f"codeEditor._tabIndexFor('{raiz}/b.py')"), panel_de("b.py") is not None, js(v, "codeEditor.path")))
    js(v, "codeEditor.currentIndex = 1")
    esperar(5000, lambda: panel_de("b.py") is not None and panel_de("b.py").property("_leida") is True)
    b = panel_de("b.py")
    check("restaurar no la marca «sin guardar»", b is not None and b.property("dirty") is False,
          b.property("dirty") if b is not None else None)
    if b is not None:
        internos = list(b.childItems())
        while internos:
            hijo = internos.pop(0)
            if hijo.metaObject().className().startswith("QQuickTextEdit") and hijo.property("readOnly") is False:
                QMetaObject.invokeMethod(hijo, "textChanged")
                break
            internos.extend(hijo.childItems())
        esperar(150)
    check("un aviso de Qt sin edición no la marca", b is not None and b.property("dirty") is False,
          b.property("dirty") if b is not None else None)
    js(v, "codeEditor.saveAll()")
    esperar(100)
    check("«Guardar todo» no la vacía", (carpeta / "b.py").read_bytes() == b"otro = 2\r\n",
          (carpeta / "b.py").read_bytes()[:40])
    js(v, "codeEditor.closeTab(1)")
    esperar(200)
    check("y cerrarla no pregunta", _texto_visible(v, "Hay cambios sin guardar") is None and panel_de("b.py") is None)

    def texto_del_panel():
        """El TextEdit del panel activo de a.py (con él se le da el foco al teclado)."""
        pendientes = [v.root.contentItem()]
        while pendientes:
            item = pendientes.pop()
            if item.property("extraCursors") is not None and item.property("isActive") \
                    and str(item.property("path")).endswith("a.py"):
                internos = list(item.childItems())
                while internos:
                    hijo = internos.pop(0)
                    if hijo.metaObject().className().startswith("QQuickTextEdit") and hijo.property("readOnly") is False:
                        return hijo
                    internos.extend(hijo.childItems())
            pendientes.extend(item.childItems())
        return None

    def abrir_y_escribir(teclas):
        js(v, f"codeEditor.openFile('{carpeta.as_posix()}/a.py')")
        esperar(5000, lambda: texto_del_panel() is not None)
        interno = texto_del_panel()
        if interno is None:
            return False
        interno.forceActiveFocus()
        QTest.keyClick(v.root, Qt.Key.Key_End)
        for tecla in teclas:
            if tecla == "\b":
                QTest.keyClick(v.root, Qt.Key.Key_Backspace)
            else:
                QTest.keyClick(v.root, tecla)
        esperar(150)
        return True

    check("abre a.py y escribe «x» y la borra", abrir_y_escribir("x\b"))
    check("la pestaña queda marcada «sin guardar»", js(v, "codeEditor.dirty") is True)
    js(v, "codeEditor.closeTab(codeEditor.currentIndex)")
    esperar(200)
    check("cerrarla no pregunta: el archivo quedaría igual",
          _texto_visible(v, "Hay cambios sin guardar") is None and js(v, "codeEditor.path") == "",
          js(v, "codeEditor.path"))
    check("abre a.py otra vez y escribe «x»", abrir_y_escribir("x"))
    js(v, "codeEditor.closeTab(codeEditor.currentIndex)")
    esperar(200)
    check("con un cambio de verdad, sí pregunta", _texto_visible(v, "Hay cambios sin guardar") is not None)
    check("«Seguir editando» lo deja abierto", _clic(v, "Seguir editando") and js(v, "codeEditor.path") != "")
    check("y el archivo no se tocó", (carpeta / "a.py").read_text(encoding="utf-8") == "valor = 1\n")
    v.cerrar()


def servidor_de_chimera() -> None:
    """El servidor propio con clics: sin instalar, su panel ofrece la descarga (aquí no se baja
    nada) y ya lista las bases de una carpeta de datos de XAMPP; con él «instalado» (sus .exe
    son de mentira), el árbol enseña sus bases y el panel cómo usarlo desde fuera; abrir una
    intenta arrancarlo y, como el motor no es de verdad, dice por qué no pudo."""
    from ..db import credenciales
    from ..db import servidor_propio as propio
    from .test_db_servidor_propio import datos_de_xampp
    from .test_db_servidores_locales import puerto_libre
    credenciales.usar_memoria()
    datos = datos_de_xampp(registry.HOME / "xampp_data")
    v = uiapp.montar("db", ipc.Hub("db", {}), Updater())
    check("DB carga", v is not None)
    js(v, "dbApp.showNormal(); dbApp.x = 0; dbApp.y = 0; dbApp.width = 1440; dbApp.height = 1400")
    esperar(200)
    check("el menú Servidor", _texto_visible(v, "Servidor") is not None)
    check("el árbol enseña el servidor, sin instalar", _texto_visible(v, "Servidor de Chimera", "navegador") is not None
          and _texto_visible(v, "sin instalar", "navegador") is not None)
    check("un clic abre su panel", _clic(v, "Servidor de Chimera", "navegador") and js(v, "dbApp.pestanaVista.tipo") == "servidor")
    item = "dbApp.itemVisto()"
    check("ofrece descargarlo, con su tamaño", _texto_con(v, "Descargar e instalar", item) is not None
          and _texto_con(v, "MB)", item) is not None)
    check("y dice que sólo escucha en este equipo", _texto_con(v, "Sólo acepta conexiones de este equipo", item) is not None)
    # Una carpeta de datos de XAMPP (en el programa se elige con el diálogo de carpetas).
    js(v, f"{item}.carpetaPropia = servidor.describirCarpeta({json.dumps(str(datos))})")
    esperar(200)
    check("lista sus bases (sin phpmyadmin ni carpetas sueltas)",
          _texto_visible(v, "tienda", item) is not None and _texto_visible(v, "mi-base", item) is not None
          and _texto_visible(v, "phpmyadmin", item) is None and _texto_visible(v, "vacia", item) is None)
    check("elegir una", _clic(v, "tienda", item) and js(v, f"{item}._carpetasElegidas.length") == 1)
    check("sin servidor, importar avisa de instalarlo antes",
          _clic(v, "Importar 1 base", item) and "Primero instala" in str(js(v, "dbApp._aviso")))

    # «Instalado»: sus .exe son de mentira (no se ejecuta nada de verdad).
    bin_ = propio.carpeta() / "motor" / "bin"
    bin_.mkdir(parents=True)
    for nombre in ("mariadbd.exe", "mariadb-install-db.exe", "mariadb-dump.exe", "mariadb.exe"):
        (bin_ / nombre).write_bytes(b"MZ")
    (propio.datos() / "mysql").mkdir(parents=True)
    propio._guardar(puerto=puerto_libre(), creado="2026-09-25T10:00:00",
                    bases=[{"nombre": "examenes", "tablas": 3, "tamano": 49152}])
    propio.anotar_importada("examenes", "XAMPP · " + str(datos), 3)
    js(v, f"dbApp.servidorEstado = servidor.estado(); dbApp.recargarConexiones(); {item}.recargar()")
    esperar(300)
    check("su panel: apagado, su base y cómo usarlo desde fuera",
          _texto_visible(v, "APAGADO", item) is not None and _texto_visible(v, "examenes", item) is not None
          and _texto_visible(v, "Contraseña", item) is not None and _texto_visible(v, "••••••••••••", item) is not None
          and _texto_visible(v, "YA EN CHIMERA", item) is None)
    check("el árbol enseña su base bajo el servidor", _texto_visible(v, "examenes", "navegador") is not None
          and _texto_visible(v, "apagado", "navegador") is not None)
    js(v, "dbApp._aviso = ''")
    # Su motor no se ejecuta: Windows abriría la ventana de «aplicación de 16 bits».
    from unittest import mock
    from ..db import servidores_locales
    from .test_db_servidores_locales import NO_ES_UN_PROGRAMA
    with mock.patch.object(servidores_locales.subprocess, "Popen", side_effect=NO_ES_UN_PROGRAMA):
        check("abrirla intenta arrancarlo y, como su motor es de mentira, lo dice",
              _clic(v, "examenes", "navegador")
              and esperar(20000, lambda: "No se pudo arrancar el servidor" in str(js(v, "dbApp._aviso"))),
              js(v, "dbApp._aviso"))
    v.cerrar()


def chimera_r() -> None:
    """Chimera R con el R de verdad (el de build): la consola arranca, lo que se ejecuta desde
    un script llega a R, y el entorno, la tabla, la gráfica y la ayuda se enteran solos."""
    from ..r import runtime
    if runtime.carpeta() is None:
        check("hay un runtime de R preparado (python packaging/r_runtime.py)", False)
        return
    carpeta = registry.HOME / "analisis"
    carpeta.mkdir(parents=True, exist_ok=True)
    script = carpeta / "coches.R"
    script.write_text("coches <- head(mtcars, 8)\n\nrapidos <- subset(coches,\n                  hp > 100)\n"
                      "plot(coches$mpg, coches$hp)\n", encoding="utf-8")
    v = uiapp.montar("r", ipc.Hub("r", {"cmd": "abrirScript", "path": str(script)}), Updater())
    check("R carga", v is not None)
    if v is None:
        return
    check("R: se minimiza desde la barra de tareas", se_minimiza_desde_la_barra(v))
    ventana_sin_marco(v, "rApp", "R")
    check("R: trae su R", js(v, "rApp.info.hay") is True and js(v, "rApp.info.version") == runtime.version())
    check("R: la consola arranca y R contesta", esperar(40000, lambda: (js(v, "rApp.puerto") or 0) > 0),
          js(v, "rApp._error"))
    check("R: la carpeta de trabajo es la del script",
          str(js(v, "rApp.carpeta")).replace("\\", "/").lower() == carpeta.as_posix().lower(), js(v, "rApp.carpeta"))
    check("R: el script abierto en su pestaña", js(v, "pestanas.count") == 1
          and js(v, "rApp.pestanaVista.titulo") == "coches.R")

    # Ctrl+Intro en la primera línea: sólo esa orden, y el cursor baja a la siguiente.
    js(v, "rApp.itemVisto().irALinea(0)")
    js(v, "rApp.itemVisto().ejecutarActual()")
    check("R: Ctrl+Intro ejecuta la orden del cursor",
          esperar(15000, lambda: js(v, "rApp.objetos.map(function(o) { return o.nombre; }).join(',')") == "coches"),
          js(v, "rApp.objetos.map(function(o) { return o.nombre; }).join(',')"))
    # La siguiente ocupa dos líneas: se manda entera.
    js(v, "rApp.itemVisto().ejecutarActual()")
    check("R: una orden de varias líneas va entera",
          esperar(15000, lambda: js(v, "rApp.objetos.length") == 2), js(v, "rApp.objetos.length"))

    js(v, "rApp.itemVisto().ejecutarTodo()")
    check("R: ejecutar el script entero dibuja la gráfica",
          esperar(20000, lambda: js(v, "rApp.graficas.length") == 1), js(v, "rApp.graficas.length"))
    check("R: la gráfica llega al panel", esperar(15000, lambda: js(v, "graficasPanel.conImagen") is True))

    js(v, "rApp.abrirDatos('global:coches', 'coches')")
    check("R: la tabla se abre en una pestaña con sus filas",
          esperar(15000, lambda: js(v, "rApp.itemVisto() && rApp.itemVisto().modelo && rApp.itemVisto().modelo.total") == 8),
          js(v, "rApp.itemVisto() && rApp.itemVisto().modelo ? rApp.itemVisto().modelo.error : 'sin modelo'"))

    js(v, "rApp.enviar('?mean')")
    check("R: ?mean se lee en el panel de ayuda",
          esperar(15000, lambda: js(v, "ayudaPanel.titulo") == "Arithmetic Mean"), js(v, "ayudaPanel.titulo"))

    js(v, "rApp.enviar('Sys.sleep(30)')")
    check("R: ocupada mientras calcula", esperar(3000, lambda: js(v, "rApp.ocupado") is True))
    esperar(800)
    js(v, "rApp.detener()")
    check("R: Detener la corta", esperar(6000, lambda: js(v, "rApp.ocupado") is False))

    js(v, "rApp.reiniciarR()")
    esperar(200)
    js(v, "confirmar.aceptar()")
    check("R: reiniciar deja la sesión vacía y R vuelve",
          esperar(40000, lambda: (js(v, "rApp.puerto") or 0) > 0 and js(v, "rApp.objetos.length") == 0))

    # F5 sobre un .R en CODE: llega como encargo, se abre aquí y se ejecuta entero.
    desde_code = carpeta / "desde_code.R"
    desde_code.write_text("desde_code <- 42\n", encoding="utf-8")
    v.hub.messageReceived.emit({"cmd": "ejecutarScript", "path": str(desde_code)})
    check("R: F5 en CODE lo ejecuta aquí",
          esperar(15000, lambda: "desde_code" in str(js(v, "rApp.objetos.map(function(o) { return o.nombre; }).join(',')")))
          and js(v, "rApp.pestanaVista.titulo") == "desde_code.R", js(v, "rApp.pestanaVista.titulo"))
    v.cerrar()


def buscar_y_espacio() -> None:
    """BUSCAR con teclas reales (escribir, Intro, Tab, Ctrl+Intro, Alt+←, Mayús+Intro), los paneles en
    su propia ventana y de vuelta (la terminal sin perder su sesión), el modo mini, encima y enfoque."""
    carpeta = registry.HOME / "buscar"
    archivos = {
        "motor.py": '"""Motor."""\n\n\nclass Calculadora:\n    def sumar(self, a, b):\n        # TODO: validar\n'
                    "        return a + b\n\n    def doble(self, x):\n        return self.sumar(x, x)\n",
        "app.py": "from motor import Calculadora\n\nprint(Calculadora().sumar(1, 2))\n",
        "pruebas/test_motor.py": "from motor import Calculadora\n\n\ndef test_sumar():\n"
                                 "    assert Calculadora().sumar(1, 1) == 2\n",
    }
    for rel, texto in archivos.items():
        ruta = carpeta / rel
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(texto, encoding="utf-8")
    v = uiapp.montar("code", ipc.Hub("code", {"cmd": "openFolder", "folder": carpeta.as_posix()}), Updater())
    esperar(800)
    v.root.requestActivate()
    buscador = js(v, "codeEditor.buscador")
    ctrl, mayus, alt = (Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.ShiftModifier,
                        Qt.KeyboardModifier.AltModifier)

    def filas():
        texto = js(v, "codeEditor.buscador._lista.map(function(f) { return f.t + ':' + (f.nombre || f.texto || f.titulo); }).join('\n')")
        return str(texto or "").split(chr(10)) if texto else []

    QTest.keyClick(v.root, Qt.Key.Key_T, ctrl)
    esperar(300)
    check("Ctrl+T abre BUSCAR en la columna, con el teclado en su campo",
          js(v, "codeEditor._buscarALaVista") is True and js(v, "codeEditor._pestanaIzquierda") == "buscar"
          and js(v, "codeEditor.buscador.conFoco") is True)
    teclear(v.root, "suma")
    esperar(8000, lambda: "sim:Calculadora.sumar" in filas())
    check("escribir busca solo", "sim:Calculadora.sumar" in filas(), filas()[:8])
    check("lo mejor, ya elegido", js(v, "codeEditor.buscador._elegida.nombre") == "Calculadora.sumar",
          js(v, "codeEditor.buscador._elegida.nombre"))
    QTest.keyClick(v.root, Qt.Key.Key_Return, mayus)
    esperar(600)
    check("Mayús+Intro enseña el archivo y el teclado sigue en BUSCAR",
          str(js(v, "codeEditor.path")).endswith("motor.py") and js(v, "codeEditor.buscador.conFoco") is True,
          (js(v, "codeEditor.path"), js(v, "codeEditor.buscador.conFoco")))
    QTest.keyClick(v.root, Qt.Key.Key_Return)
    esperar(600)
    check("Intro abre la definición en su línea",
          str(js(v, "codeEditor.path")).endswith("motor.py") and js(v, "codeEditor._activePane().currentLine") == 5,
          (js(v, "codeEditor.path"), js(v, "codeEditor._activePane().currentLine")))

    QTest.keyClick(v.root, Qt.Key.Key_T, ctrl)
    esperar(200)
    QTest.keyClick(v.root, Qt.Key.Key_Delete)
    js(v, "codeEditor.buscador.modo = 'comentarios'")
    esperar(3000, lambda: any(f.startswith("com:TODO") for f in filas()))
    check("comentarios sin escribir nada: los pendientes", any(f.startswith("com:TODO") for f in filas()), filas())
    QTest.keyClick(v.root, Qt.Key.Key_Tab)
    esperar(100)
    check("Tab cambia de modo", js(v, "codeEditor.buscador.modo") == "texto", js(v, "codeEditor.buscador.modo"))

    js(v, "codeEditor.buscador.modo = 'funciones'")
    teclear(v.root, "sumar")
    esperar(3000, lambda: "sim:Calculadora.sumar" in filas())
    QTest.keyClick(v.root, Qt.Key.Key_Return, ctrl)
    esperar(3000, lambda: js(v, "codeEditor.buscador.rel !== null"))
    resumen = js(v, "codeEditor.buscador.rel ? codeEditor.buscador.rel.resumen : ({})") or {}
    check("Ctrl+Intro: todo lo relacionado (la usan doble y la prueba)",
          js(v, "codeEditor.buscador.vista") == "relacionado" and resumen.get("loUsan") == 2
          and resumen.get("pruebas") == 1, resumen)
    QTest.keyClick(v.root, Qt.Key.Key_Left, alt)
    esperar(200)
    check("Alt+← vuelve a la búsqueda", js(v, "codeEditor.buscador.vista") == "buscar")
    js(v, "codeEditor.verRelacionado('Calculadora', '', 0)")
    esperar(3000, lambda: js(v, "codeEditor.buscador.rel !== null"))
    check("una clase: sus miembros", (js(v, "codeEditor.buscador.rel.resumen") or {}).get("miembros") == 2)

    # ── paneles en su propia ventana ──────────────────────────────────────────
    js(v, "codeEditor.soltarPanel('buscar')")
    esperar(500)
    suelta = buscador.window()
    check("BUSCAR suelto: en su propia ventana, a la vista",
          suelta is not None and suelta != v.root and suelta.isVisible())
    check("esa ventana es de CODE (sube y se minimiza con ella)", suelta is not None and suelta.transientParent() == v.root)
    check("la columna vuelve a los archivos", js(v, "codeEditor._pestanaIzquierda") == "archivos")
    js(v, "codeEditor.buscador.enfocar('doble', 'nombres')")
    esperar(3000, lambda: "sim:Calculadora.doble" in filas())
    QTest.keyClick(suelta, Qt.Key.Key_Return, mayus)
    esperar(500)
    check("Mayús+Intro enseña la línea sin quitarle el teclado al panel",
          js(v, "codeEditor._activePane().currentLine") == 9 and js(v, "codeEditor.buscador.conFoco") is True,
          (js(v, "codeEditor._activePane().currentLine"), js(v, "codeEditor.buscador.conFoco")))
    arbol = js(v, "codeEditor.sidebarOpen")
    QTest.keyClick(suelta, Qt.Key.Key_B, ctrl)
    esperar(200)
    check("los atajos de CODE valen con el teclado en la ventana suelta", js(v, "codeEditor.sidebarOpen") is (not arbol))
    QTest.keyClick(suelta, Qt.Key.Key_B, ctrl)
    esperar(200)
    js(v, "codeEditor.ocultarSuelto('buscar')")
    esperar(200)
    check("la × la oculta", not suelta.isVisible())
    QTest.keyClick(v.root, Qt.Key.Key_T, ctrl)
    esperar(300)
    check("Ctrl+T la vuelve a enseñar, suelta", suelta.isVisible() and buscador.window() == suelta)
    js(v, "codeEditor.acoplarPanel('buscar')")
    esperar(300)
    check("acoplar la devuelve a la columna", buscador.window() == v.root and not suelta.isVisible())
    check("y se recuerda", "buscar" not in json.loads(str(js(v, "app.uiPref('code.espacio')")))["sueltos"])

    check("la terminal no se crea hasta abrirla", _hijo_de_tipo(v.root.contentItem(), "TerminalDock") is None)
    js(v, "codeEditor.terminalOpen = true")
    esperar(1500)
    dock = _hijo_de_tipo(v.root.contentItem(), "TerminalDock")
    antes = dock.property("count")
    js(v, "codeEditor.soltarPanel('terminal')")
    esperar(600)
    check("la terminal suelta, en otra ventana y con la misma sesión",
          dock.window() != v.root and dock.window().isVisible() and dock.property("count") == antes and antes >= 1,
          (antes, dock.property("count")))
    js(v, "codeEditor.acoplarPanel('terminal')")
    esperar(400)
    check("y vuelve a su sitio sin reiniciarse", dock.window() == v.root and dock.property("count") == antes)
    js(v, "codeEditor.terminalOpen = false")
    esperar(200)

    # ── mini, encima y enfoque ────────────────────────────────────────────────
    js(v, "codeEditor.alternarMini()")
    esperar(400)
    area = js(v, "pantallas.areaUtil(codeEditor.x + 10, codeEditor.y + 10)")
    check("mini: media pantalla (cómoda), sin columnas y con la barra de pestañas como título",
          720 <= v.root.width() <= max(720, area["width"]) and 480 <= v.root.height() <= max(480, area["height"])
          and js(v, "codeEditor._izquierdaVisible") is False, (v.root.width(), v.root.height(), area))
    QTest.keyClick(v.root, Qt.Key.Key_T, ctrl)
    esperar(400)
    check("en mini, BUSCAR sale en su propia ventana", js(v, "codeEditor.suelto('buscar')") is True
          and buscador.window() != v.root and buscador.window().isVisible())
    js(v, "codeEditor.alternarMini()")
    esperar(400)
    check("al salir de mini vuelve como estaba", js(v, "codeEditor._isMaximized") is True
          and js(v, "codeEditor.sidebarOpen") is True and js(v, "codeEditor.modoMini") is False)
    js(v, "codeEditor.siempreEncima = true")
    esperar(100)
    check("siempre encima", bool(v.root.flags() & Qt.WindowType.WindowStaysOnTopHint)
          and se_minimiza_desde_la_barra(v))
    js(v, "codeEditor.siempreEncima = false")
    js(v, "codeEditor.alternarEnfoque()")
    esperar(200)
    enfoque = js(v, "codeEditor.sidebarOpen")
    js(v, "codeEditor.alternarEnfoque()")
    esperar(200)
    check("enfoque aparta los paneles y los devuelve", enfoque is False and js(v, "codeEditor.sidebarOpen") is True)
    js(v, "codeEditor.acoplarTodo()")
    esperar(200)
    v.cerrar()


def paleta_de_code() -> None:
    """La paleta de CODE con teclas reales: Ctrl+P archivos, Ctrl+Mayús+P y F1 órdenes (la usada
    sale arriba), Ctrl+Mayús+O y «@» símbolos, «:» línea, «#» nombres del proyecto y las pistas."""
    carpeta = registry.HOME / "paleta"
    archivos = {
        "motor.py": '"""Motor."""\n\n\nclass Calculadora:\n    def sumar(self, a, b):\n        return a + b\n'
                    "\n    def doble(self, x):\n        return self.sumar(x, x)\n",
        "app.py": "from motor import Calculadora\n\nprint(Calculadora().sumar(1, 2))\n",
        "docs/guía.md": "# Guía\n",
        "largo.py": "".join(f"valor_{n:03d} = {n}\n" for n in range(300)),
    }
    for rel, texto in archivos.items():
        ruta = carpeta / rel
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(texto, encoding="utf-8")
    v = uiapp.montar("code", ipc.Hub("code", {"cmd": "openFolder", "folder": carpeta.as_posix()}), Updater())
    esperar(800)
    v.root.requestActivate()
    ctrl, mayus = Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.ShiftModifier

    def filas():
        texto = js(v, "codeEditor.paleta.filas.map(function(f) { return f.tipo + ':' + f.texto; }).join('\\n')")
        return str(texto).split(chr(10)) if texto else []

    def abierta():
        return js(v, "codeEditor.paleta.opened") is True

    QTest.keyClick(v.root, Qt.Key.Key_P, ctrl)
    esperar(300)
    check("Ctrl+P abre la paleta", abierta())
    check("vacía enseña los prefijos (>, @, #, :)", sum(f.startswith("pista:") for f in filas()) == 4, filas())
    teclear(v.root, "guia")
    esperar(1000, lambda: filas()[:1] == ["archivo:guía.md"])
    check("escribir busca archivos, sin tildes ni mayúsculas y también los .md", filas()[:1] == ["archivo:guía.md"], filas())
    QTest.keyClick(v.root, Qt.Key.Key_Return)
    esperar(800, lambda: str(js(v, "codeEditor.path")).endswith("guía.md"))
    check("Intro lo abre", str(js(v, "codeEditor.path")).endswith("guía.md") and not abierta(), js(v, "codeEditor.path"))
    esperar(300)                                    # la paleta acaba de irse (con la modal, ningún atajo)

    QTest.keyClick(v.root, Qt.Key.Key_P, ctrl | mayus)
    esperar(300)
    check("Ctrl+Mayús+P: todas las órdenes, con su tecla", abierta() and js(v, "codeEditor.paleta.texto") == ">"
          and len(filas()) > 40 and all(f.startswith("orden:") for f in filas()), filas()[:3])
    teclear(v.root, "minimapa")
    esperar(1000, lambda: (filas() or [""])[0].startswith("orden:Minimapa"))
    antes = js(v, "codeEditor.minimapOpen")
    QTest.keyClick(v.root, Qt.Key.Key_Return)
    esperar(400)
    check("Intro la ejecuta", js(v, "codeEditor.minimapOpen") is (not antes) and not abierta())
    QTest.keyClick(v.root, Qt.Key.Key_F1)
    esperar(300)
    check("F1 también, y la última usada sale la primera", abierta() and (filas() or [""])[0].startswith("orden:Minimapa"),
          filas()[:2])
    QTest.keyClick(v.root, Qt.Key.Key_Escape)
    esperar(200)
    check("Esc la cierra sin hacer nada", not abierta() and js(v, "codeEditor.minimapOpen") is (not antes))

    QTest.keyClick(v.root, Qt.Key.Key_P, ctrl)
    esperar(200)
    teclear(v.root, "motor")
    esperar(1000, lambda: (filas() or [""])[0] == "archivo:motor.py")
    QTest.keyClick(v.root, Qt.Key.Key_Return)
    esperar(3000, lambda: len(js(v, "codeEditor._simbolos") or []) >= 3)
    esperar(300)
    QTest.keyClick(v.root, Qt.Key.Key_O, ctrl | mayus)
    esperar(300)
    check("Ctrl+Mayús+O: los símbolos del archivo", js(v, "codeEditor.paleta.texto") == "@"
          and "símbolo:Calculadora.doble" in filas(), filas())
    teclear(v.root, "dob")
    esperar(500)
    QTest.keyClick(v.root, Qt.Key.Key_Return)
    esperar(400)
    check("Intro salta a su línea", js(v, "codeEditor._activePane().currentLine") == 8,
          js(v, "codeEditor._activePane().currentLine"))
    QTest.keyClick(v.root, Qt.Key.Key_P, ctrl)
    esperar(200)
    teclear(v.root, ":5")
    esperar(400)
    check("«:5» ofrece ir a la línea 5", (filas() or [""])[0] == "línea:Ir a la línea 5", filas())
    QTest.keyClick(v.root, Qt.Key.Key_Return)
    esperar(400)
    check("y va", js(v, "codeEditor._activePane().currentLine") == 5)
    QTest.keyClick(v.root, Qt.Key.Key_P, ctrl)
    esperar(200)
    teclear(v.root, "largo")
    esperar(1500, lambda: (filas() or [""])[0] == "archivo:largo.py")
    QTest.keyClick(v.root, Qt.Key.Key_Return)
    esperar(1000)
    QTest.keyClick(v.root, Qt.Key.Key_P, ctrl)
    esperar(200)
    teclear(v.root, ":250")
    esperar(400)
    vista = js(v, "codeEditor._activePane().vistaY()")
    check("«:250» ya enseña la línea mientras se escribe", (vista or 0) > 1000, vista)
    QTest.keyClick(v.root, Qt.Key.Key_Escape)
    esperar(300)
    check("y Esc vuelve a donde estaba", js(v, "codeEditor._activePane().vistaY()") == 0
          and js(v, "codeEditor._activePane().currentLine") == 1)

    QTest.keyClick(v.root, Qt.Key.Key_P, ctrl)
    esperar(200)
    teclear(v.root, "#doble")
    esperar(8000, lambda: "nombre:doble" in filas())
    check("«#» busca el nombre en todo el proyecto (el proceso aparte)", "nombre:doble" in filas(), filas())
    QTest.keyClick(v.root, Qt.Key.Key_Escape)
    esperar(200)
    QTest.keyClick(v.root, Qt.Key.Key_P, ctrl)
    esperar(200)
    pista = next((i for i, f in enumerate(filas()) if f.startswith("pista:>")), -1)
    js(v, f"codeEditor.paleta.elegir({pista})")
    esperar(200)
    check("elegir una pista escribe su prefijo y no cierra", abierta() and js(v, "codeEditor.paleta.texto") == ">")
    QTest.keyClick(v.root, Qt.Key.Key_Escape)
    esperar(200)
    v.cerrar()


def ficha_y_ctrl_clic() -> None:
    """Pasar el ratón por un nombre enseña su ficha (firma, documentación, usos); una tecla la quita;
    con Ctrl el nombre es un enlace y Ctrl+clic va a su definición (carpeta sin índice: el motor).
    Un clic normal sólo coloca el cursor."""
    carpeta = registry.HOME / "ficha"
    carpeta.mkdir(parents=True)
    (carpeta / "motor.py").write_text('class Calculadora:\n    def sumar(self, a, b):\n'
                                      '        """Suma dos números."""\n        return a + b\n', encoding="utf-8")
    (carpeta / "app.py").write_text("from motor import Calculadora\n\ntotal = Calculadora().sumar(1, 2)\n"
                                    "print(total)\n", encoding="utf-8")
    v = uiapp.montar("code", ipc.Hub("code", {"cmd": "openFolder", "folder": carpeta.as_posix()}), Updater())
    esperar(800)
    v.root.requestActivate()
    js(v, f"codeEditor.openFile('{carpeta.as_posix()}/app.py')")
    esperar(800)
    panel, pe = _panel(v, "app.py")
    check("CODE abre app.py", panel is not None)
    if panel is None:
        v.cerrar()
        return

    def punto(linea: int, col: int) -> QPointF:
        x, y = json.loads(pe(f"JSON.stringify((function() {{ var r = editor.positionToRectangle(_offsetOfLine({linea}));"
                             f" var s = editor.mapToItem(null, r.x + ({col} - 1) * ceroMetrics.advanceWidth + 2,"
                             f" r.y + r.height / 2); return [s.x, s.y]; }})())"))
        return QPointF(x, y)

    nada = Qt.KeyboardModifier.NoModifier
    sumar = punto(3, 25)                                  # dentro de «sumar» en «Calculadora().sumar(1, 2)»
    vaiven = [0]

    def hay_ficha():
        # El proceso aparte lee la carpeta al abrirla: hasta entonces no sabe nada; se insiste moviendo.
        vaiven[0] += 1
        _raton(v, QTest.MouseAction.MouseMove, sumar + QPointF(vaiven[0] % 2, 0), nada)
        esperar(700)
        return pe("ficha !== null")
    esperar(15000, hay_ficha)
    ficha = pe("ficha ? JSON.stringify(ficha) : ''")
    datos = json.loads(ficha) if ficha else {}
    check("quieto sobre «sumar»: su ficha (firma, documentación y usos)",
          str(datos.get("firma", "")).startswith("def sumar(self, a, b)") and datos.get("doc") == "Suma dos números."
          and datos.get("usos", 0) >= 1 and pe("fichaCard.visible") is True, datos)
    QTest.keyClick(v.root, Qt.Key.Key_Right)
    esperar(150)
    check("una tecla la quita", pe("ficha === null && !fichaCard.visible") is True)

    # Ayuda de parámetros: «(» enseña la firma con el parámetro de ahora en negrita; «,» pasa al
    # siguiente; cerrar el paréntesis la quita. Al final del archivo, en una línea nueva.
    QTest.keyClick(v.root, Qt.Key.Key_End, Qt.KeyboardModifier.ControlModifier)
    QTest.keyClick(v.root, Qt.Key.Key_Return)
    teclear(v.root, "Calculadora().sumar(")
    esperar(3000, lambda: pe("firmaViva !== null") is True)
    html = str(pe("firmaViva ? firmaViva.html : ''"))
    check("«(» enseña la firma, con «a» en negrita (sin self)", "<b>" in html and ">a</font></b>" in html
          and pe("firmaCard.visible") is True, html)
    teclear(v.root, "1, ")
    esperar(400)
    html = str(pe("firmaViva ? firmaViva.html : ''"))
    check("«,» pasa a «b»", ">b</font></b>" in html, html)
    teclear(v.root, "2)")
    esperar(400)
    check("cerrar el paréntesis la quita", pe("firmaViva === null") is True)
    for _ in range(12):
        QTest.keyClick(v.root, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    esperar(200)

    # Enlace con Ctrl: primero llevar el ratón al nombre SIN Ctrl (pobla _raton),
    # luego pulsar Ctrl solo (el nuevo Keys.onPressed enciende _enlace sin
    # necesitar movimiento). Si aun así no basta, un movimiento mínimo asegura.
    _raton(v, QTest.MouseAction.MouseMove, sumar + QPointF(1, 0), nada)
    esperar(100)
    QTest.keyPress(v.root, Qt.Key.Key_Control)
    esperar(100)
    if pe("_enlace !== null && _enlace.palabra === 'sumar'") is not True:
        _raton(v, QTest.MouseAction.MouseMove, sumar, Qt.KeyboardModifier.ControlModifier)
        esperar(100)
    check("con Ctrl, el nombre es un enlace", pe("_enlace !== null && _enlace.palabra === 'sumar'") is True,
          pe("JSON.stringify(_enlace)"))
    QTest.keyRelease(v.root, Qt.Key.Key_Control)
    esperar(100)
    check("soltar Ctrl apaga el enlace", pe("_enlace === null") is True)
    _raton(v, QTest.MouseAction.MousePress, sumar, nada)
    _raton(v, QTest.MouseAction.MouseRelease, sumar, nada)
    esperar(500)
    check("un clic normal sólo coloca el cursor", str(js(v, "codeEditor.path")).endswith("app.py"))
    _raton(v, QTest.MouseAction.MousePress, sumar, Qt.KeyboardModifier.ControlModifier)
    _raton(v, QTest.MouseAction.MouseRelease, sumar, Qt.KeyboardModifier.ControlModifier)
    esperar(3000, lambda: str(js(v, "codeEditor.path")).endswith("motor.py"))
    esperar(400)
    check("Ctrl+clic va a la definición (sin índice: la sabe el proceso aparte)",
          str(js(v, "codeEditor.path")).endswith("motor.py") and js(v, "codeEditor._activePane().currentLine") == 2,
          (js(v, "codeEditor.path"), js(v, "codeEditor._activePane().currentLine")))
    # Cabeceras fijas: al desplazar dentro de un método largo, su clase y él quedan arriba.
    (carpeta / "largo.py").write_text("class Grande:\n    def metodo(self):\n"
                                      + "".join(f"        x{n} = {n}\n" for n in range(150)), encoding="utf-8")
    js(v, f"codeEditor.openFile('{carpeta.as_posix()}/largo.py')")
    esperar(800)
    _p2, pe2 = _panel(v, "largo.py")
    pe2("body.contentY = 70 * lineHeight")
    esperar(300)
    fijas = json.loads(pe2("JSON.stringify(cabecerasFijas.map(function(c) { return c.text; }))") or "[]")
    check("al desplazar, la clase y el método quedan arriba", fijas == ["class Grande:", "def metodo(self):"], fijas)
    x, y = json.loads(pe2("JSON.stringify((function() { var q = fijasVista.mapToItem(null, 60, lineHeight * 1.5);"
                          " return [q.x, q.y]; })())"))
    _raton(v, QTest.MouseAction.MousePress, QPointF(x, y), nada)
    _raton(v, QTest.MouseAction.MouseRelease, QPointF(x, y), nada)
    esperar(400)
    check("clic en una cabecera fija salta a ella", js(v, "codeEditor._activePane().currentLine") == 2,
          js(v, "codeEditor._activePane().currentLine"))
    pe2("body.contentY = 0")
    esperar(300)
    check("arriba del todo no hay cabeceras fijas", pe2("cabecerasFijas.length") == 0)
    v.cerrar()


def arbol_vivo_y_papelera() -> None:
    """Lo creado, renombrado o borrado FUERA de CODE llega solo al árbol y a Ctrl+P. Un clic deja el
    teclado en el árbol (↑↓; escribir va al editor) y Supr o el menú mandan a la Papelera tras
    preguntar (Intro acepta). Aquí la Papelera es de mentira: la de verdad es la del usuario."""
    carpeta = registry.HOME / "arbol"
    (carpeta / "src").mkdir(parents=True)
    (carpeta / "a.py").write_text("x = 1\n", encoding="utf-8")
    (carpeta / "src" / "b.py").write_text("y = 2\n", encoding="utf-8")
    (carpeta / "c.md").write_text("# c\n", encoding="utf-8")
    v = uiapp.montar("code", ipc.Hub("code", {"cmd": "openFolder", "folder": carpeta.as_posix()}), Updater())
    esperar(800)
    v.root.requestActivate()

    def nombres():
        crudo = js(v, "JSON.stringify(codeEditor.arbol._all.map(function(f) { return f.path; }))") or "[]"
        return [r.split("/")[-1] for r in json.loads(crudo)]

    def foco_en_el_arbol():
        return js(v, "codeEditor.arbol.teclado") is True

    esperar(3000, lambda: "a.py" in nombres())
    check("el árbol enseña la carpeta", {"a.py", "b.py", "c.md"} <= set(nombres()), nombres())
    (carpeta / "src" / "nuevo.py").write_text("z = 3\n", encoding="utf-8")
    check("lo creado fuera aparece solo", esperar(4000, lambda: "nuevo.py" in nombres()), nombres())
    filas = js(v, "app.paletaCode('nuevo', {carpeta: codeEditor.standaloneRoot}).map(function(f) { return f.texto; }).join(',')")
    check("y Ctrl+P lo encuentra", "nuevo.py" in str(filas), filas)
    (carpeta / "src" / "nuevo.py").rename(carpeta / "src" / "renombrado.py")
    check("renombrado fuera, también", esperar(4000, lambda: "renombrado.py" in nombres() and "nuevo.py" not in nombres()),
          nombres())
    (carpeta / "c.md").unlink()
    check("borrado fuera, también", esperar(4000, lambda: "c.md" not in nombres()), nombres())

    check("clic en a.py", _clic(v, "a.py", "codeEditor.arbol"))
    esperar(600)
    check("lo abre y el teclado se queda en el árbol",
          str(js(v, "codeEditor.path")).endswith("a.py") and foco_en_el_arbol()
          and str(js(v, "codeEditor.arbol.elegida")).endswith("a.py"), (js(v, "codeEditor.path"), foco_en_el_arbol()))
    (carpeta / "a.py").write_text("x = 7\n", encoding="utf-8")
    check("cambiado fuera, la pestaña limpia se recarga sola",
          esperar(4000, lambda: js(v, "codeEditor._activePane().textoEntre(0, 5)") == "x = 7"),
          js(v, "codeEditor._activePane().textoEntre(0, 5)"))
    teclear(v.root, "q")
    esperar(200)
    check("escribir con el árbol en el teclado va al editor",
          js(v, "codeEditor._activePane().textoEntre(0, 6)") == "qx = 7" and not foco_en_el_arbol(),
          js(v, "codeEditor._activePane().textoEntre(0, 6)"))
    (carpeta / "a.py").write_text("x = 8\n", encoding="utf-8")
    esperar(1200)
    check("con cambios propios no se pisa: avisa del conflicto",
          js(v, "codeEditor._activePane().textoEntre(0, 6)") == "qx = 7"
          and js(v, "codeEditor._activePane().diskConflict") is True)

    def borrar_de_mentira(ruta, ventana=0):
        shutil.rmtree(ruta) if Path(ruta).is_dir() else Path(ruta).unlink()
    papelera, archivos_proyecto.mandar_a_papelera = archivos_proyecto.mandar_a_papelera, borrar_de_mentira
    try:
        check("clic en la carpeta src", _clic(v, "SRC", "codeEditor.arbol"))
        esperar(300)
        QTest.keyClick(v.root, Qt.Key.Key_Down)
        esperar(100)
        check("↓ elige lo de dentro", str(js(v, "codeEditor.arbol.elegida")).endswith("src/b.py") or
              str(js(v, "codeEditor.arbol.elegida")).endswith("src/renombrado.py"), js(v, "codeEditor.arbol.elegida"))
        elegida = str(js(v, "codeEditor.arbol.elegida")).split("/")[-1]
        QTest.keyClick(v.root, Qt.Key.Key_Delete)
        esperar(300)
        check("Supr pregunta antes", _texto_visible(v, "Se puede recuperar desde la Papelera.") is not None)
        QTest.keyClick(v.root, Qt.Key.Key_Return)
        esperar(800)
        check("Intro la manda a la Papelera y desaparece del árbol",
              not (carpeta / "src" / elegida).exists() and elegida not in nombres(), nombres())
        check("y el teclado sigue en el árbol, en la de al lado", foco_en_el_arbol() and js(v, "codeEditor.arbol.elegida") != "")

        # Con el menú del clic derecho, el archivo abierto (con un cambio sin guardar): su pestaña se cierra.
        punto = _texto_visible(v, "a.py", "codeEditor.arbol")
        QTest.mouseClick(v.root, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, punto)
        esperar(300)
        check("clic derecho: «Enviar a la Papelera…»", _clic(v, "Enviar a la Papelera…"))
        esperar(300)
        check("avisa del cambio sin guardar", _texto_visible(v, "Tiene cambios sin guardar: se perderán. "
                                                                "Se puede recuperar desde la Papelera.") is not None)
        QTest.keyClick(v.root, Qt.Key.Key_Return)
        esperar(800)
        check("a.py en la Papelera y su pestaña cerrada", not (carpeta / "a.py").exists()
              and not str(js(v, "codeEditor.path")).endswith("a.py"), js(v, "codeEditor.path"))
        check("la carpeta abierta entera no se borra",
              js(v, f"app.trashPath('{carpeta.as_posix()}').ok") is False and carpeta.exists())
    finally:
        archivos_proyecto.mandar_a_papelera = papelera
    v.cerrar()


def pie_y_formato() -> None:
    """El pie de CODE y lo que cambia desde él: codificación (al abrir y al guardar), saltos de línea,
    sangría (detectada y elegida), las órdenes de texto con un solo deshacer y las reglas de guardado
    del `.editorconfig`, que sólo valen al guardar a mano."""
    carpeta = registry.HOME / "pie"
    carpeta.mkdir(parents=True)
    archivos = {
        "espacios.py": b"def a():\n    return 1\n",
        "tabs.py": b"def a():\n\treturn 1\n\nclass B:\n\tdef m(self):\n\t\treturn 2\n",
        "ansi.txt": "café con leche\n".encode("cp1252"),
        "unicode.txt": "hola ñandú\n".encode("utf-16"),
        "dos.txt": b"uno\r\ndos\r\n",
        "desorden.txt": b"pera\nmanzana\nbanana\nmanzana\n",
        "palabras.txt": b"foo bar foo baz foo\n",
        "reglas.cfg": b"a = 1   \nb = 2",
        "suelto.cfg": b"x = 1   ",
        ".editorconfig": b"[*.cfg]\nindent_style = tab\nindent_size = 8\ntrim_trailing_whitespace = true\n"
                        b"insert_final_newline = true\n",
    }
    for nombre, crudo in archivos.items():
        (carpeta / nombre).write_bytes(crudo)
    ruta = carpeta.as_posix()
    v = uiapp.montar("code", ipc.Hub("code", {"cmd": "openFolder", "folder": ruta}), Updater())
    esperar(800)
    v.root.requestActivate()
    v.root.resize(1500, 900)                      # con menos de 1040 px el pie es compacto: sin estos botones
    esperar(400)
    check("el pie cabe entero", js(v, "codeEditor._pieCompacto") is False, js(v, "codeEditor.width"))

    def abrir(nombre: str) -> None:
        js(v, f"codeEditor.openFile('{ruta}/{nombre}')")
        esperar(2000, lambda: str(js(v, "codeEditor.path")).endswith(nombre)
                and js(v, "codeEditor._activePane() !== null && !codeEditor._activePane().cargando") is True)
        esperar(150)

    def formato() -> str:
        return str(js(v, "[codeEditor.encoding, codeEditor.newline, codeEditor.sangria].join('|')"))

    def texto() -> str:
        return str(js(v, "codeEditor._activePane().text"))

    def en_disco(nombre: str) -> bytes:
        return (carpeta / nombre).read_bytes()

    abrir("espacios.py")
    check("un archivo corriente: UTF-8, LF y cuatro espacios", formato() == "UTF-8|LF|Espacios: 4", formato())
    check("los cuatro datos del pie son botones",
          all(_texto_visible(v, t) is not None for t in ("Espacios: 4", "UTF-8", "LF")))
    abrir("tabs.py")
    check("la sangría con tabulaciones se detecta sola",
          formato() == "UTF-8|LF|Tabulaciones: 4" and js(v, "codeEditor._activePane().indentOrigin") == "detectada",
          formato())
    abrir("ansi.txt")
    check("un archivo «ANSI» se abre con sus tildes y el pie dice Windows 1252",
          formato().startswith("Windows 1252|") and texto() == "café con leche\n", (formato(), texto()))
    js(v, "codeEditor._activePane().reabrirConCodificacion('DOS 850')")
    esperar(300)
    check("«Reabrir con codificación» lo lee como se pide", formato().startswith("DOS 850|") and texto() == "cafÚ con leche\n",
          (formato(), texto()))
    abrir("unicode.txt")
    check("el «Unicode» del Bloc de notas se abre como UTF-16 LE",
          formato().startswith("UTF-16 LE|") and texto() == "hola ñandú\n", (formato(), texto()))
    abrir("dos.txt")
    check("los saltos de línea de Windows se enseñan: CRLF", formato() == "UTF-8|CRLF|Espacios: 4", formato())

    # La sangría: un clic en el botón abre su menú; elegir cambia lo que mete Tab, no el texto.
    check("pulsar la sangría abre su menú", _clic(v, "Espacios: 4")
          and _texto_visible(v, "Lo que escribe la tecla Tab") is not None)
    _clic(v, "Tabulaciones: 8")
    esperar(300)
    check("elegir «Tabulaciones: 8» lo cambia, sin tocar el texto",
          formato() == "UTF-8|CRLF|Tabulaciones: 8" and js(v, "codeEditor._activePane().indentOrigin") == "elegida"
          and js(v, "codeEditor.dirty") is False, formato())

    # Los saltos de línea: el menú del pie y el archivo guardado.
    check("pulsar los saltos de línea abre su menú", _clic(v, "CRLF")
          and _texto_visible(v, "Saltos de línea al guardar") is not None)
    _clic(v, "LF  ·  Linux y macOS")
    esperar(300)
    check("elegir LF cambia el pie y deja el archivo sin guardar",
          formato().startswith("UTF-8|LF|") and js(v, "codeEditor.dirty") is True, formato())
    js(v, "codeEditor.save()")
    esperar(400)
    check("guardar escribe los saltos elegidos", en_disco("dos.txt") == b"uno\ndos\n", en_disco("dos.txt"))

    # La codificación al guardar, desde el menú del pie.
    check("pulsar la codificación abre su menú", _clic(v, "UTF-8")
          and _texto_visible(v, "Guardar con codificación") is not None)
    _clic(v, "Guardar con codificación")
    esperar(300)
    _clic(v, "UTF-16 LE")
    esperar(300)
    check("elegir UTF-16 LE cambia el pie y deja el archivo sin guardar",
          formato().startswith("UTF-16 LE|") and js(v, "codeEditor.dirty") is True, formato())
    js(v, "codeEditor.save()")
    esperar(400)
    check("guardar lo escribe en UTF-16 LE, con su marca",
          en_disco("dos.txt") == b"\xff\xfe" + "uno\ndos\n".encode("utf-16-le"), en_disco("dos.txt")[:12])

    # Las órdenes de texto: cada una, un solo paso de deshacer.
    abrir("desorden.txt")
    js(v, "codeEditor.orden('texto.ordenarAsc')")
    esperar(200)
    check("ordenar las líneas (A → Z)", texto() == "banana\nmanzana\nmanzana\npera\n", texto())
    js(v, "codeEditor.orden('texto.quitarRepetidas')")
    esperar(200)
    check("quitar las líneas repetidas", texto() == "banana\nmanzana\npera\n", texto())
    js(v, "codeEditor._activePane().undo()")
    esperar(200)
    check("deshacer devuelve la orden de un solo paso", texto() == "banana\nmanzana\nmanzana\npera\n", texto())
    js(v, "codeEditor._activePane().irA(2, 3)")
    esperar(150)
    js(v, "codeEditor.orden('texto.mayusculas')")
    esperar(200)
    check("pasar a MAYÚSCULAS sin nada elegido toca la palabra del cursor",
          texto() == "banana\nMANZANA\nmanzana\npera\n", texto())

    # Ir a la llave pareja y sumar cursores en la siguiente aparición.
    abrir("espacios.py")
    js(v, "codeEditor._activePane().irA(1, 6)")           # junto al «(» de «def a():»
    esperar(150)
    js(v, "codeEditor.orden('codigo.parejaLlave')")
    esperar(200)
    check("ir a la llave pareja salta al «)»", js(v, "codeEditor._activePane().currentColumn") == 8,
          js(v, "codeEditor._activePane().currentColumn"))
    abrir("palabras.txt")
    js(v, "codeEditor._activePane().irA(1, 2)")
    esperar(150)
    for _ in range(3):
        js(v, "codeEditor.orden('cursor.siguiente')")
        esperar(150)
    check("Ctrl+Alt+D: elige la palabra y suma un cursor por aparición",
          js(v, "codeEditor._activePane().extraCursors.length") == 2, js(v, "codeEditor._activePane().extraCursors.length"))

    # Las reglas de guardado del .editorconfig: a mano sí, en segundo plano no.
    abrir("reglas.cfg")
    check("el .editorconfig fija la sangría del archivo",
          formato().endswith("Tabulaciones: 8") and js(v, "codeEditor._activePane().indentOrigin") == "proyecto", formato())
    js(v, "codeEditor.save()")
    esperar(400)
    check("guardar a mano quita los espacios sobrantes y pone el salto final",
          en_disco("reglas.cfg") == b"a = 1\nb = 2\n", en_disco("reglas.cfg"))
    abrir("suelto.cfg")
    js(v, "codeEditor._activePane().escribir('', false)")
    check("el guardado de fondo no toca el texto", en_disco("suelto.cfg") == b"x = 1   ", en_disco("suelto.cfg"))
    v.cerrar()


class _CliFalsa:
    """Lo que `Tuneles` ve de `devtunnel`: imprime sus líneas y sigue hasta que se le mata."""

    def __init__(self, lineas):
        self._cola: queue.Queue = queue.Queue()
        for linea in lineas:
            self._cola.put(linea + "\n")
        self.matado = False
        self.stdout = self._leer()

    def _leer(self):
        while (linea := self._cola.get()) is not None:
            yield linea

    def kill(self):
        self.matado = True
        self._cola.put(None)

    def wait(self):
        return -9 if self.matado else 0


def puertos_del_dock() -> None:
    """PUERTOS dentro del dock de la terminal, con una CLI de mentira (nada sale a la red): la orden de la
    paleta lo abre, la sesión de GitHub se reconoce, compartir con «cualquiera» pregunta antes de abrir
    nada, las terminales vuelven y, al cerrar el dock, no queda ningún puerto compartido."""
    sesion = '{"status": "Logged in", "provider": "GitHub", "username": "octocat"}'
    lineas = ["Hosting port: 3000",
              "Connect via browser: https://quiet-sea-9k3f2lm-3000.usw2.devtunnels.ms",
              "Ready to accept connections for tunnel: quiet-sea-9k3f2lm.usw2"]
    lanzados: list[tuple[list[str], _CliFalsa]] = []

    def lanzar(argv):
        proceso = _CliFalsa(lineas)
        lanzados.append((argv, proceso))
        return proceso

    tuneles.ruta_cli = lambda: "devtunnel.exe"
    tuneles._correr = lambda argv, espera=20.0: sesion
    tuneles._lanzar = lanzar
    tuneles._escucha = lambda puerto: True
    tuneles._borrar_tunel = lambda exe, id_tunel: None
    demo = proyecto_demo()
    v = uiapp.montar("code", ipc.Hub("code", {"cmd": "openFolder", "folder": demo.as_posix()}), Updater())
    esperar(800)
    v.root.requestActivate()
    raiz = v.root.contentItem()
    check("el dock (y PUERTOS) no se crean hasta pedirlos", _hijo_de_tipo(raiz, "TerminalDock") is None)
    js(v, "codeEditor.terminalProfile = false")
    js(v, "codeEditor.orden('puertos.ver')")
    check("la orden «puertos.ver» abre el dock", esperar(10000, lambda: _hijo_de_tipo(raiz, "TerminalDock") is not None))
    dock = _hijo_de_tipo(raiz, "TerminalDock")
    if dock is None:
        v.cerrar()
        return

    def en(objeto, expresion):
        # Con `objeto` como ámbito: sus propiedades y funciones se nombran sin más.
        e = QQmlExpression(v.engine.contextForObject(objeto), objeto, expresion)
        valor, _ = e.evaluate()
        if e.hasError():
            avisos.append(f"JS ({expresion[:60]}): {e.error().toString()}")
        return valor

    check("el dock enseña PUERTOS", esperar(5000, lambda: dock.property("vista") == "puertos"), dock.property("vista"))
    panel = _hijo_de_tipo(dock, "PuertosPanel")
    check("PUERTOS se crea al pedirlo", panel is not None)
    tuneles_del_dock = [o for o in dock.findChildren(QObject) if o.metaObject().className() == "Tuneles"]
    check("el dock tiene su Tuneles", len(tuneles_del_dock) == 1, len(tuneles_del_dock))
    if panel is None or len(tuneles_del_dock) != 1:
        v.cerrar()
        return
    t = tuneles_del_dock[0]
    check("con la sesión de GitHub abierta queda lista para compartir",
          esperar(5000, lambda: panel.property("fase") == "lista"), (panel.property("fase"), t.sesion))
    check("sin remoto de GitHub no ofrece «quien tenga acceso al repositorio»",
          panel.property("valores").toVariant() == ["privado", "publico"], panel.property("valores").toVariant())

    en(panel, "preparar(3000)")
    check("PUERTOS deja el puerto escrito", panel.property("puertoValido") is True)
    en(panel, "compartir()")
    check("compartir un puerto abre su túnel, sólo para quien lo comparte",
          esperar(5000, lambda: len(lanzados) == 1 and t.activos == 1)
          and lanzados[0][0][1:4] == ["host", "-p", "3000"]
          and "--allow-anonymous" not in lanzados[0][0] and "--repo" not in lanzados[0][0], lanzados)
    check("llega su enlace", esperar(5000, lambda: t.lista and t.lista[0]["url"].endswith(".devtunnels.ms")), t.lista)

    en(panel, "preparar(4000)")
    en(panel, "elegir('publico')")
    check("elegir «cualquiera» queda elegido", panel.property("visibilidadElegida") == "publico")
    en(panel, "compartir()")
    popup = next((o for o in panel.findChildren(QObject) if o.metaObject().className().startswith("ConfirmarPopup")), None)
    check("abrirlo a cualquiera pregunta antes y no abre nada",
          popup is not None and esperar(2000, lambda: popup.property("visible") is True) and len(lanzados) == 1)
    if popup is not None:
        en(popup, "aceptar()")
    check("al aceptar se abre, con acceso sin cuenta",
          esperar(5000, lambda: len(lanzados) == 2) and "--allow-anonymous" in lanzados[1][0], [a for a, _ in lanzados])
    check("la pestaña cuenta lo compartido", esperar(5000, lambda: t.activos == 2), t.activos)

    clave = t.lista[0]["clave"]
    t.detener(clave)
    check("dejar de compartir lo quita de la lista y mata su CLI",
          esperar(5000, lambda: all(e["clave"] != clave for e in t.lista)) and lanzados[0][1].matado)

    en(dock, "mostrarTerminales()")
    terminal = _hijo_de_tipo(dock, "TerminalPanel")
    check("las terminales vuelven y PUERTOS se oculta",
          dock.property("vista") == "terminal" and not panel.isVisible() and terminal is not None and terminal.isVisible())

    # Lo que imprime una terminal de verdad llega a PUERTOS: el hilo lector, la señal y el dock.
    esperar(20000, lambda: terminal is not None and terminal.property("started") is True)
    en(dock, "runCommand('echo http://127.0.0.1:5199/')")

    def vistos():
        return str(en(panel, "(function() { var r = []; for (var i = 0; i < detectados.count; i++) "
                             "r.push(detectados.get(i).puerto + ' ' + detectados.get(i).url); return r.join(' | '); })()"))

    check("un servidor que dice dónde escucha aparece en PUERTOS", esperar(20000, lambda: "5199 " in vistos()), vistos())
    esperar(1500)
    check("y sólo ése: ningún puerto a medias", vistos().count(" | ") == 0, vistos())
    en(dock, "mostrarPuertos(0)")
    en(dock, "closeAll()")
    check("cerrar el dock detiene todo lo compartido",
          esperar(5000, lambda: not t.lista and all(p.matado for _a, p in lanzados)), (t.lista, len(lanzados)))
    check("y la vista vuelve a la terminal", dock.property("vista") == "terminal")
    v.cerrar()


def reiniciar_lo_que_corre() -> None:
    """Un solo Ctrl+C corta lo que corre en la terminal y Ctrl+F5 lo lanza de nuevo, sin pulsar nada más:
    el proyecto de F5 (un `.cmd` dentro de otro, como `npm` con el `next.cmd` de node_modules/.bin, que
    preguntan «¿terminar el trabajo por lotes?» una vez por capa), el botón del dock, Shift+F5, y un
    comando tecleado en una shell de cmd."""
    from ..ui import interrumpir, tareas

    carpeta = registry.HOME / "servidor"
    (carpeta / "Commands").mkdir(parents=True)
    (carpeta / "Commands" / "capa.cmd").write_bytes(b"@echo off\r\nping -n 300 127.0.0.77 >nul\r\n")
    (carpeta / "Commands" / "run.bat").write_bytes(
        b"@echo off\r\necho arranque %TIME%\r\ncmd /d /s /c \"%~dp0capa.cmd\"\r\n")
    (carpeta / "app.js").write_text("console.log('hola');\n", encoding="utf-8")
    tareas.guardar(carpeta, {"ejecutar": 'call "Commands\\run.bat"'})

    def pings() -> list[int]:
        return sorted(pid for pid, (_padre, nombre) in interrumpir.procesos().items() if nombre == "ping.exe")

    base = pings()
    v = uiapp.montar("code", ipc.Hub("code", {"cmd": "openFolder", "folder": carpeta.as_posix()}), Updater())
    esperar(800)
    v.root.requestActivate()
    js(v, "codeEditor.terminalProfile = false")
    js(v, f"codeEditor.openFile('{carpeta.as_posix()}/app.js')")
    esperar(400)
    js(v, "codeEditor._revTareas++")
    raiz = v.root.contentItem()

    def en(objeto, expresion):
        e = QQmlExpression(v.engine.contextForObject(objeto), objeto, expresion)
        valor, _ = e.evaluate()
        if e.hasError():
            avisos.append(f"JS ({expresion[:60]}): {e.error().toString()}")
        return valor

    def paneles(padre=None, salida=None):
        salida = [] if salida is None else salida
        for hijo in (padre or raiz).childItems():
            if hijo.metaObject().className().startswith("TerminalPanel"):
                salida.append(hijo)
            paneles(hijo, salida)
        return salida

    def descendientes(padre):
        for hijo in padre.childItems():
            yield hijo
            yield from descendientes(hijo)

    def arranques(panel) -> list[str]:
        return [l.strip() for l in str(en(panel, "emu.plainText(80).join('\\n')")).split("\n") if l.strip().startswith("arranque")]

    def ctrl_c() -> None:
        QTest.keyClick(v.root, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)

    # ── el proyecto de F5 ────────────────────────────────────────────────────────
    js(v, "codeEditor.continuarOEjecutar()")                          # F5 en un .js
    check("F5 abre el dock", esperar(20000, lambda: _hijo_de_tipo(raiz, "TerminalDock") is not None))
    dock = _hijo_de_tipo(raiz, "TerminalDock")
    if dock is None:
        v.cerrar()
        return
    proyecto = None

    def listo_el_proyecto():
        nonlocal proyecto
        proyecto = next((p for p in paneles() if p.property("isProgram") is True), None)
        return proyecto is not None and bool(arranques(proyecto)) and len(pings()) == len(base) + 1

    check("el proyecto corre en su pestaña (y su ping, vivo)", esperar(40000, listo_el_proyecto), (base, pings()))
    if proyecto is None:
        v.cerrar()
        return
    primero = arranques(proyecto)
    check("el dock sabe que hay algo que cortar y que reiniciar",
          esperar(5000, lambda: dock.property("puedeDetener") is True and dock.property("puedeReiniciar") is True),
          (dock.property("puedeDetener"), dock.property("puedeReiniciar")))
    esperar(1500)                                       # un Ctrl+C justo al nacer la consola llega como «^C» escrito
    en(dock, "focusInput()")
    ctrl_c()
    check("UN solo Ctrl+C corta el proyecto, con sus dos capas de .cmd",
          esperar(15000, lambda: proyecto.property("exited") is True), en(proyecto, "emu.plainText(6).join(' | ')"))
    check("y no queda ningún proceso suyo", esperar(5000, lambda: pings() == base), pings())
    check("ya no hay nada que cortar, pero sí que lanzar otra vez",
          esperar(3000, lambda: dock.property("puedeDetener") is False and dock.property("puedeReiniciar") is True))

    js(v, "codeEditor.orden('ejecutar.detener')")
    check("Shift+F5 sin nada corriendo lo dice", "No hay nada corriendo" in str(js(v, "codeEditor._toastText")),
          js(v, "codeEditor._toastText"))

    # ── Ctrl+F5 (Reiniciar) ──────────────────────────────────────────────────────
    esperar(1100)
    js(v, "codeEditor.orden('ejecutar.seguido')")                    # Ctrl+F5 en un .js: ejecuta (estaba parado)
    check("Ctrl+F5 lo ejecuta otra vez si estaba parado",
          esperar(40000, lambda: proyecto.property("exited") is False and bool(arranques(proyecto))
                  and len(pings()) == len(base) + 1), (arranques(proyecto), pings()))
    segundo = arranques(proyecto)
    check("con un arranque nuevo", bool(segundo) and segundo != primero, (primero, segundo))
    antes = pings()
    esperar(1500)
    js(v, "codeEditor.orden('ejecutar.seguido')")                    # Ctrl+F5 con el servidor corriendo
    check("Ctrl+F5 con el proyecto corriendo lo reinicia: otro proceso, no dos",
          esperar(40000, lambda: len(pings()) == len(base) + 1 and pings() != antes and bool(arranques(proyecto))
                  and arranques(proyecto) != segundo), (antes, pings(), arranques(proyecto)))
    tercero = arranques(proyecto)

    antes = pings()
    esperar(1500)
    boton = next((i for i in descendientes(dock) if i.property("iconName") == "cycle"), None)
    check("el dock lleva su botón «Reiniciar»", boton is not None and boton.property("enabled") is True)
    if boton is not None:
        centro = boton.mapToScene(QPointF(boton.width() / 2, boton.height() / 2)).toPoint()
        QTest.mouseClick(v.root, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, centro)
    check("pulsarlo reinicia el proyecto",
          esperar(40000, lambda: len(pings()) == len(base) + 1 and pings() != antes and bool(arranques(proyecto))
                  and arranques(proyecto) != tercero), (antes, pings()))

    esperar(1500)
    js(v, "codeEditor.orden('ejecutar.detener')")                    # Shift+F5
    check("Shift+F5 corta el proyecto con un solo Ctrl+C",
          esperar(15000, lambda: proyecto.property("exited") is True and pings() == base), (pings(), base))

    # ── un comando tecleado en una shell de cmd ───────────────────────────────────
    en(dock, "newTerminal('" + carpeta.as_posix() + "', 'cmd')")
    shell = None

    def hay_shell():
        nonlocal shell
        shell = next((p for p in paneles() if p.property("isProgram") is False and p.property("shell") == "cmd"), None)
        return shell is not None and shell.property("started") is True and shell.property("exited") is False

    check("se abre una shell de cmd", esperar(30000, hay_shell))
    if shell is None:
        v.cerrar()
        return
    check("la shell llega a su prompt", esperar(30000, lambda: en(shell, "emu.atPrompt") is True))
    check("la pestaña de la shell no tiene nada que reiniciar",
          esperar(3000, lambda: dock.property("puedeReiniciar") is False), dock.property("puedeReiniciar"))
    comando = "Commands\\run.bat"
    en(shell, "runCommand('" + comando.replace("\\", "\\\\") + "')")
    check("el comando corre en la shell",
          esperar(40000, lambda: bool(arranques(shell)) and len(pings()) == len(base) + 1), (arranques(shell), pings()))
    check("el panel sabe qué comando corre", en(shell, "runningCommand") == comando, en(shell, "runningCommand"))
    check("y el dock lo puede detener y reiniciar",
          esperar(5000, lambda: dock.property("puedeDetener") is True and dock.property("puedeReiniciar") is True))
    uno = arranques(shell)
    esperar(1500)
    en(dock, "focusInput()")
    ctrl_c()
    check("UN solo Ctrl+C devuelve la shell a su prompt, con sus dos capas de .cmd",
          esperar(15000, lambda: en(shell, "emu.atPrompt") is True and pings() == base),
          (en(shell, "emu.atPrompt"), pings(), en(shell, "emu.plainText(5).join(' | ')")))
    check("y la shell sigue viva", shell.property("exited") is False)

    en(shell, "runCommand('" + comando.replace("\\", "\\\\") + "')")
    check("se vuelve a ejecutar", esperar(40000, lambda: len(arranques(shell)) == 2 and len(pings()) == len(base) + 1),
          (arranques(shell), pings()))
    antes = pings()
    esperar(1500)
    js(v, "codeEditor.orden('ejecutar.reiniciar')")                  # Ctrl+Mayús+F5 con la shell delante
    check("Reiniciar corta el comando de la shell y lo escribe otra vez",
          esperar(60000, lambda: len(arranques(shell)) == 3 and len(pings()) == len(base) + 1 and pings() != antes),
          (arranques(shell), antes, pings()))
    check("y la shell sigue siendo la misma", shell.property("exited") is False and uno[0] in arranques(shell))
    en(dock, "closeAll()")
    check("cerrar el dock no deja procesos", esperar(8000, lambda: pings() == base), (pings(), base))
    v.cerrar()


def chimera_terminal() -> None:
    """Chimera Terminal («ch-t») con una shell de verdad: abre en la carpeta pedida, la
    recuerda, el panel la enseña, se estrecha a cajón y Ctrl+Mayús+T abre otra pestaña."""
    carpeta = registry.HOME / "taller"
    carpeta.mkdir(parents=True, exist_ok=True)
    v = uiapp.montar("terminal", ipc.Hub("terminal", {"cmd": "abrirCarpeta", "folder": str(carpeta)}), Updater())
    check("TERMINAL carga", v is not None)
    if v is None:
        return
    check("TERMINAL: se minimiza desde la barra de tareas", se_minimiza_desde_la_barra(v))
    ventana_sin_marco(v, "tApp", "TERMINAL")
    misma = lambda a, b: os.path.normcase(str(a or "")).rstrip("\\/") == os.path.normcase(str(b)).rstrip("\\/")  # noqa: E731
    check("TERMINAL: abre una pestaña", esperar(8000, lambda: js(v, "dock.count") == 1), js(v, "dock.count"))
    check("TERMINAL: en la carpeta pedida", esperar(15000, lambda: misma(js(v, "tApp.carpetaActual"), carpeta)),
          js(v, "tApp.carpetaActual"))
    check("TERMINAL: la carpeta queda en recientes",
          esperar(3000, lambda: any(misma(c["ruta"], carpeta) for c in js(v, "tApp.recientes") or [])),
          js(v, "JSON.stringify(tApp.recientes)"))
    js(v, f"app.fijarFavorita({json.dumps(str(carpeta))}, true)")
    check("TERMINAL: fijada, sale en favoritas", esperar(2000, lambda: len(js(v, "tApp.favoritas") or []) == 1))
    js(v, "tApp.showNormal(); tApp.width = 700")
    esperar(200)
    check("TERMINAL: estrecha, el panel pasa a cajón cerrado",
          js(v, "tApp.angosta") is True and js(v, "tApp.panelVisible") is False)
    js(v, "tApp.alternarPanel()")
    esperar(100)
    check("TERMINAL: y se abre encima", js(v, "tApp.panelVisible") is True)
    js(v, "tApp.width = 1100")
    esperar(200)
    check("TERMINAL: ancha otra vez, panel fijo", js(v, "tApp.angosta") is False and js(v, "tApp.panelVisible") is True)
    QTest.keyClick(v.root, Qt.Key.Key_T, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
    check("TERMINAL: Ctrl+Mayús+T abre otra pestaña", esperar(8000, lambda: js(v, "dock.count") == 2), js(v, "dock.count"))
    v.cerrar()
    esperar(300)


ESCENARIOS = {"carga": carga, "ipc": extremo_a_extremo, "gpu": gpu, "terminal": terminal_real,
              "pie": pie_y_formato,
              "r": chimera_r, "chterminal": chimera_terminal,
              "tareas": compilar_y_ejecutar,
              "editor": editor_avanzado, "ejecutar": ejecutar_python, "dividir": editor_dividido,
              "ajuste": linea_y_ajuste, "columna": seleccion_en_columna, "sesion": sesion_restaurada,
              "basedatos": base_de_datos, "estudiar": estudiar_la_base, "graficar": graficar_una_tabla,
              "dbcode": db_con_code, "sqlcode": sql_desde_code, "panorama": panorama_y_xampp,
              "servidor": servidor_de_chimera, "cerrar": cerrar_sin_cambios,
              "buscar": buscar_y_espacio, "paleta": paleta_de_code, "ficha": ficha_y_ctrl_clic,
              "arbol": arbol_vivo_y_papelera, "puertos": puertos_del_dock,
              "reiniciar": reiniciar_lo_que_corre}


def principal() -> int:
    nombre, salida = sys.argv[1], Path(sys.argv[2])
    qInstallMessageHandler(_escuchar)
    app = QGuiApplication(sys.argv[:1])
    try:
        ESCENARIOS[nombre]()
    except Exception as error:                     # noqa: BLE001
        import traceback
        check("sin excepciones", False, "".join(traceback.format_exception(error))[-1500:])
    salida.write_text(json.dumps({"checks": checks, "avisos": avisos}, ensure_ascii=False, indent=1),
                      encoding="utf-8")
    del app
    return 0


def exigir_home_aparte() -> None:
    """Los escenarios pisan preferencias, atajos y proyectos de `registry.HOME`: lanzados a mano,
    sin `CHIMERA_HOME`, borraron los datos reales el 18/10. Sólo con una carpeta aparte, como
    la que pone `test_ventanas.escenario`."""
    propia = os.environ.get("CHIMERA_HOME")
    real = Path(os.environ.get("APPDATA") or Path.home()) / "Chimera"
    if not propia or Path(propia).resolve() == real.resolve():
        sys.exit("_ventanas.py escribiría en tus datos reales de Chimera: se lanza con "
                 "`pytest pruebas/test_ventanas.py`, que le da una carpeta temporal.")


if __name__ == "__main__":
    exigir_home_aparte()
    os._exit(principal())
