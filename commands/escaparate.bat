@echo off
setlocal
cd /d "%~dp0.."
rem Sube a Losif24/chimera-releases el banner, las capturas y el README.
rem
rem   commands\escaparate.bat              sube lo que hay en packaging\escaparate
rem   commands\escaparate.bat --capturas   rehace antes las capturas
rem   commands\escaparate.bat --notas      rehace tambien las notas de las releases
rem "python" puede ser otro (el de msys64 va antes en el PATH y no trae PySide6):
rem se usa el 3.13 del lanzador "py" si lo tiene; si no, el "python" de siempre.
set "PY=python"
py -3.13 -c "import PySide6" >nul 2>nul && set "PY=py -3.13"
%PY% commands\escaparate.py %*
if errorlevel 1 (
  if not defined CHIMERA_NOPAUSE pause
  exit /b 1
)
