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
import shutil
import sys
import time
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEventLoop, QObject, QPoint, QPointF, Qt, QtMsgType, qInstallMessageHandler
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlExpression
from PySide6.QtTest import QTest

from ..cli.main import main as cli
from ..core.store import registry
from ..ui import app as uiapp
from ..ui import archivos_proyecto, ipc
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
    esperar(800)
    for pagina in ("library", "news", "settings", "home"):
        js(v, f"win.page = '{pagina}'")
        esperar(250)
        check(f"launcher: página {pagina}", js(v, "win.page") == pagina)
    js(v, "win.selectedApp = 'analysis'")
    esperar(250)
    check("launcher: biblioteca con el proyecto", js(v, "win.projectList.length") == 1)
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
    esperar(800)
    js(v, f"codeEditor.openStandalone('{demo}')")
    esperar(300)
    js(v, f"codeEditor.openFile('{demo}/main.py', 2)")
    esperar(500)
    check("CODE: abre la carpeta", js(v, "codeEditor.standaloneRoot").replace("\\", "/") == demo)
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
    esperar(1000)
    check("ANÁLISIS: proyecto abierto", js(v, "app.projects.current") == "demo")
    js(v, "window.handleMessage({cmd: 'selectFile', project: 'demo', path: 'main.py'})")
    esperar(500)
    check("ANÁLISIS: selecciona el archivo pedido", js(v, "window.selected") == "main.py", js(v, "window.selected"))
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
    esperar(100)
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
    esperar(1500)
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
    pestanas = sorted(items(lambda it: it.property("iconSource") is not None and it.property("hint") is not None
                            and it.property("current") is not None), key=lambda it: it.mapToScene(QPointF(0, 0)).x())
    if pestanas:
        centro = pestanas[0].mapToScene(QPointF(pestanas[0].width() / 2, pestanas[0].height() / 2))
        QTest.mouseClick(v.root, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier,
                         QPoint(int(centro.x()), int(centro.y())))
        esperar(300)
    # Un menú es un Popup (no un Item): se busca entre los objetos de la ventana.
    menus = [o for o in v.root.findChildren(QObject)
             if o.property("indice") is not None and o.property("opened") is not None and o.property("menuWidth") is not None]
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
                if item.property("visible"):
                    salida.append((str(item.property("path")).rsplit("/", 1)[-1], round(item.property("x"))))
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
    check("lo que no se ve no se lee hasta mirarlo", leidas() == {"a.py": False, "b.py": True, "c.py": True},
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


ESCENARIOS = {"carga": carga, "ipc": extremo_a_extremo, "gpu": gpu, "terminal": terminal_real,
              "tareas": compilar_y_ejecutar,
              "editor": editor_avanzado, "ejecutar": ejecutar_python, "dividir": editor_dividido,
              "ajuste": linea_y_ajuste, "columna": seleccion_en_columna, "sesion": sesion_restaurada}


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


if __name__ == "__main__":
    os._exit(principal())
