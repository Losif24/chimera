#!/usr/bin/env python3
"""
chimera.py — la puerta.

Este archivo sólo despacha.  Todo vive repartido por responsabilidades, en las
carpetas que rodean a este mismo archivo:

    core/      leer el código, indexarlo y analizarlo.  Sin Qt.
    db/        las bases de datos de Chimera DB.  Sin Qt.
    r/         Chimera R: el R que va dentro y su sesión.  Sin Qt.
    report/    los informes: una estructura, varios formatos.
    render/    colores, colocación y dibujo.
    ui/        la ventana, en Qt Quick.
    cli/       la línea de órdenes.
    apps.py    las apps (launcher, CODE, ANÁLISIS, DB, R): un .exe cada una.

Se conserva como `chimera.py` y no como un módulo dentro de un paquete aparte
porque hay accesos directos y costumbre apuntando a un archivo suelto, y romper
eso para ganar una carpeta menos no compensa.

    python chimera.py --help          todos los comandos
    python chimera.py index C:/ruta   indexa y registra un proyecto
    python chimera.py gui             abre la ventana

Equivale a `python -m chimera`.

**Por qué el import es dinámico y no `from chimera.cli import main`.**  Esta
carpeta hace de dos cosas a la vez: es la raíz del proyecto Y es el paquete de
Python, sin una carpeta intermedia que las separe.  Un `from chimera.cli
import main` escrito a mano deja de funcionar en cuanto alguien renombra la
carpeta —y ya ha pasado una vez—, porque entonces no existe ningún paquete que
se llame así.  Preguntándole al sistema de archivos el nombre real de la
carpeta en la que vive este archivo, el import se ajusta solo: la carpeta se
puede llamar como sea, y esto la sigue encontrando.
"""
from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path

# En Windows, PyInstaller spawna subprocesos con --multiprocessing-fork en
# sys.argv. freeze_support() los intercepta y los arranca antes de que
# cualquier parseo de argumentos los confunda con rutas de proyecto. Sólo
# entonces se importa `multiprocessing`: son ~80 ms en cada arranque.
if any(a.startswith("--multiprocessing-fork") for a in sys.argv):
    import multiprocessing
    multiprocessing.freeze_support()

if getattr(sys, "frozen", False):
    # El .exe se construye SIN consola propia (--windowed): así el doble clic
    # abre sólo la ventana, sin un cmd detrás cuyo cierre se lleve la
    # aplicación por delante —los dos comparten consola cuando el programa
    # trae la suya, y cerrar una cierra la otra—.  Si en cambio se lanzó
    # desde una terminal ya abierta, aquí se hereda ESA consola, para que los
    # comandos de texto sigan saliendo por ahí igual que en desarrollo.
    if sys.platform == "win32":
        import ctypes
        # `CHIMERA_SIN_CONSOLA`: el arranque de prueba de `publicar`. AttachConsole
        # se salta DETACHED_PROCESS y la captura de la salida: sin esto, los avisos
        # de Qt del .exe salían en la terminal de quien publica (van a su registro).
        if not os.environ.get("CHIMERA_SIN_CONSOLA") and ctypes.windll.kernel32.AttachConsole(-1):
            ctypes.windll.kernel32.SetConsoleOutputCP(65001)
            ctypes.windll.kernel32.SetConsoleCP(65001)
            sys.stdout = open("CONOUT$", "w", encoding="utf-8",
                              errors="replace", buffering=1)
            sys.stderr = open("CONOUT$", "w", encoding="utf-8",
                              errors="replace", buffering=1)
            sys.stdin = open("CONIN$", "r", encoding="utf-8",
                             errors="replace")
        else:
            # Sin consola que heredar (doble clic): en modo --windowed
            # PyInstaller deja stdout/stderr/stdin a None, y CUALQUIER
            # print() o `.isatty()` de por medio —propio o de una
            # librería— revienta con «'NoneType' object has no attribute
            # ...» antes de que la ventana llegue a abrirse. Un sumidero
            # que no hace nada cuesta una línea; perseguir cada sitio que
            # escribe, no.
            sys.stdout = open(os.devnull, "w", encoding="utf-8", errors="replace")
            sys.stderr = open(os.devnull, "w", encoding="utf-8", errors="replace")
            sys.stdin = open(os.devnull, "r", encoding="utf-8", errors="replace")
            if len(sys.argv) <= 1:
                # Y sin comando de por medio, lo que se espera al abrir un
                # icono es la ventana, no una ayuda de texto que no tiene
                # dónde salir.
                sys.argv.append("gui")

    # Un .exe por app con el mismo contenido: el nombre decide qué ventana
    # abre (ver `apps.py`). CODE y ANÁLISIS abren la suya aun lanzados desde
    # una terminal; el launcher, desde una terminal y sin argumentos, sigue
    # dando la ayuda. Los alias (`ch`, `ch-code`…) son copias con otro nombre.
    _NOMBRE = Path(sys.executable).stem.lower()
    _APP = importlib.import_module("chimera.apps").por_exe(_NOMBRE)
    _ROL = _APP.comando if _APP is not None and _APP.rol != "launcher" else None
    if _APP is not None and _APP.rol == "launcher" and _NOMBRE == _APP.alias and len(sys.argv) <= 1:
        sys.argv.append(_APP.comando)
    # CODE y ANÁLISIS son sólo ventanas: todo lo que llegue es para ellas
    # (`ch-code .`, «Abrir con Chimera CODE», `--mensaje` del launcher).
    _ARGS = sys.argv[1:]
    if _ROL:
        sys.argv[1:] = [_ROL] + (_ARGS[1:] if _ARGS and _ARGS[0] == "gui" else _ARGS)
    elif _ARGS and _ARGS[0].startswith("--mensaje"):
        sys.argv.insert(1, "gui")

    # Con la ventana ya abierta (o la reserva de CODE), el encargo se le
    # pasa por su tubería sin cargar Qt ni la línea de órdenes.
    if importlib.import_module("chimera.entrega_rapida").intentar(sys.argv[1:]):
        sys.exit(0)

    # Empaquetado con PyInstaller: el archivo ya no vive dentro de una
    # carpeta llamada «chimera», sino en el directorio temporal de
    # extracción del propio empaquetador, así que preguntarle al sistema
    # de archivos el nombre de la carpeta ya no sirve — hay que fijarlo.
    _cli = importlib.import_module("chimera.cli")
    # El launcher con algo que no es un comando (`ch TradingTuff`, `ch C:\\ruta`):
    # es para la ventana, no para la línea de órdenes.
    if not _ROL and len(sys.argv) > 1 and not sys.argv[1].startswith("-") \
            and importlib.import_module("chimera.cli.command").REGISTRY.get(sys.argv[1]) is None:
        sys.argv.insert(1, "gui")
else:
    # Con `pythonw` (así se abren CODE y ANÁLISIS desde el launcher en
    # desarrollo) no hay salida estándar: un print() reventaría.
    if sys.stdout is None or sys.stderr is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8", errors="replace")
        sys.stderr = open(os.devnull, "w", encoding="utf-8", errors="replace")
    _RAIZ = Path(__file__).resolve().parent
    sys.path.insert(0, str(_RAIZ.parent))
    _cli = importlib.import_module(f"{_RAIZ.name}.cli")

if __name__ == "__main__":
    sys.exit(_cli.main())
