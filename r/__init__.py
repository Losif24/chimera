"""
r — Chimera R: el R que va dentro, qué trozo de un script se ejecuta y la ayuda.

Sin Qt, como `db/` y `core/`: se prueba sin abrir una ventana. La ventana
(`ui/qml/RApp.qml`) llega a esto por `ui/r_bridge.py`; lo que corre dentro de
R es `sesion.R`.
"""
