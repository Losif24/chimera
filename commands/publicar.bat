@echo off
setlocal
cd /d "%~dp0.."
rem Publica Chimera sin pensar en versiones: mira que cambio desde la ultima
rem version publicada, elige la siguiente (o no hace nada, o sube solo el
rem codigo) y hace pruebas, el R de Chimera R, los cinco .exe, los dos
rem instaladores, commit + etiqueta y la release en Losif24/chimera-releases.
rem
rem Los dos instaladores (en dist\installer, y los dos van a la release):
rem   ChimeraSetup-X.Y.Z.exe                completo, con R: para instalar desde cero
rem   ChimeraUpdate-X.Y.Z_R-<runtime>.exe   sin R: el que baja el launcher si ya
rem                                         tiene ese R (ver ui\updater.py)
rem El R (packaging\r_runtime.py) se baja de CRAN la primera vez (~110 MB) y se
rem guarda en build\r_runtime; las siguientes veces se reutiliza. Sube su
rem REVISION (o R_VERSION) alli para rehacerlo: el launcher bajara el completo.
rem
rem   commands\publicar.bat                  todo automatico
rem   commands\publicar.bat --simular        solo ensena lo que haria
rem   commands\publicar.bat -m "Mensaje"     con tu mensaje de commit
rem   commands\publicar.bat --menor          fuerza 1.x+1.0 (o --mayor, --parche)
rem   commands\publicar.bat --help
rem "python" puede ser otro (el de msys64 va antes en el PATH y no trae PySide6):
rem se usa el 3.13 del lanzador "py" si lo tiene; si no, el "python" de siempre.
set "PY=python"
py -3.13 -c "import PySide6" >nul 2>nul && set "PY=py -3.13"
%PY% commands\publicar.py %*
if errorlevel 1 (
  if not defined CHIMERA_NOPAUSE pause
  exit /b 1
)
