"""
chimera_arranque.py — el puente entre el lanzador nativo y el programa.

El lanzador de `packaging\\lanzador\\` (Chimera.exe, ChimeraCode.exe…) no lleva
nada dentro: arranca el Python oficial de `runtime\\` con

    pythonw.exe -m chimera_arranque "<ruta del lanzador>" <argumentos>

Aquí recuperamos esa ruta, hacemos como si el programa se hubiera lanzado desde
ese .exe (`sys.frozen`, `sys.executable`, `sys.argv[0]`) y corremos `chimera.py`
tal cual. Así TODO lo que ya miraba `sys.frozen` / `sys.executable` (el nombre
del .exe que elige la ventana, el .exe hermano que se abre, la carpeta `r`, las
rutas antiguas…) sigue funcionando sin tocar una línea. Antes esto lo hacía
PyInstaller con un .exe nuevo y sin firmar cada versión, y Defender lo ponía en
cuarentena; ahora el .exe (el lanzador) no cambia nunca y el Python va firmado.
"""
import os
import runpy
import sys

# argv: ["chimera_arranque", "<ruta del lanzador>", <lo que escribió el usuario>].
# Sin la ruta no sabemos qué ventana abrir ni dónde está la instalación: paramos.
if len(sys.argv) < 2:
    raise SystemExit("chimera_arranque necesita la ruta del lanzador como primer argumento.")
_lanzador = sys.argv.pop(1)

# El programa se cree empaquetado y lanzado desde el .exe: el mismo estado que
# dejaba PyInstaller. `_MEIPASS` no se usa en el código, así que no hace falta.
sys.frozen = True
sys.executable = _lanzador
sys.argv[0] = _lanzador
sys._MEIPASS = os.path.dirname(os.path.abspath(__file__))  # la carpeta `runtime`

# `chimera.py` va al lado de este módulo, en la raíz de `runtime` (lo copia el
# spec). Se corre como «__main__» para que su despacho (consola, nombre del
# .exe, comando) sea idéntico al del antiguo .exe.
_chimera = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chimera.pyc")
if not os.path.exists(_chimera):
    _chimera = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chimera.py")
runpy.run_path(_chimera, run_name="__main__")
