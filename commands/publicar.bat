@echo off
setlocal
cd /d "%~dp0.."
rem Publica Chimera sin pensar en versiones: mira que cambio desde la ultima
rem version publicada, elige la siguiente (o no hace nada, o sube solo el
rem codigo) y hace pruebas, los tres .exe, instalador, commit + etiqueta y la
rem release en Losif24/chimera-releases.
rem
rem   commands\publicar.bat                  todo automatico
rem   commands\publicar.bat --simular        solo ensena lo que haria
rem   commands\publicar.bat -m "Mensaje"     con tu mensaje de commit
rem   commands\publicar.bat --menor          fuerza 1.x+1.0 (o --mayor, --parche)
rem   commands\publicar.bat --help
python commands\publicar.py %*
if errorlevel 1 (
  if not defined CHIMERA_NOPAUSE pause
  exit /b 1
)
