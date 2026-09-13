@echo off
setlocal
cd /d "%~dp0.."
rem Sube a Losif24/chimera-releases el banner, las capturas y el README.
rem
rem   commands\escaparate.bat              sube lo que hay en packaging\escaparate
rem   commands\escaparate.bat --capturas   rehace antes las capturas
rem   commands\escaparate.bat --notas      rehace tambien las notas de las releases
python commands\escaparate.py %*
if errorlevel 1 (
  if not defined CHIMERA_NOPAUSE pause
  exit /b 1
)
