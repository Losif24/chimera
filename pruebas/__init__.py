"""
pruebas — comprobar el mapa sin abrir una ventana.

El reparto de este proyecto está pensado para que esto sea posible: `core`,
`report` y casi todo `render` no importan Qt, así que indexar un proyecto,
analizarlo y sacar cualquier informe se puede comprobar con una aserción en vez
de con una captura de pantalla.  Estas pruebas son el cobro de esa promesa.

Se ejecutan con:

    python chimera.py pruebas

que es `python -m unittest discover pruebas` con el camino ya puesto.  No hay
dependencias: sólo `unittest`, que viene con Python, porque una herramienta que
presume de no necesitar nada instalado no puede necesitar algo instalado para
comprobarse a sí misma.

Cada prueba construye su proyecto de mentira en una carpeta temporal y lo
indexa de verdad.  Es más lento que fabricar los datos a mano y es a propósito:
lo que se rompe no suele ser una función, es el acuerdo entre dos — el escáner
guarda `.model` y el que resuelve espera `model.py`, y cada uno por separado
está perfecto.
"""
import os
import sys

# Las ventanas de prueba van sin pantalla (`offscreen`), y esa plataforma busca
# las fuentes en la carpeta de Qt, que ya no trae ninguna: sin esto cada proceso
# avisa «QFontDatabase: Cannot find font directory». Las de Windows sirven igual.
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
# El autocompletado de la terminal pregunta al perfil de la shell qué comandos hay: eso abre
# una shell de verdad. Las pruebas usan los catálogos fijos (ver `terminal_comandos.SONDEAR`).
os.environ.setdefault("CHIMERA_SIN_SONDEO", "1")
