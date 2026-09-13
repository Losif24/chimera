@echo off
setlocal
cd /d "%~dp0.."
rem Publica una version: pruebas, los tres .exe, instalador, commit + tag en el
rem repo privado y release con el instalador en Losif24/chimera-releases (lo
rem que consulta el launcher para actualizarse).
rem
rem   commands\publicar.bat 3.2.0 -m "Terminal con autocompletado y launcher nuevo"
rem   commands\publicar.bat -m "Arreglos"          (sube el ultimo numero)
rem   commands\publicar.bat 3.2.0 -m "..." --notas-archivo notas.md
rem   commands\publicar.bat --help
python commands\publicar.py %*
if errorlevel 1 (
  if not defined CHIMERA_NOPAUSE pause
  exit /b 1
)
