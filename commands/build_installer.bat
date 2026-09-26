@echo off
setlocal
cd /d "%~dp0.."
rem Prepara el R de Chimera R (la primera vez lo baja de CRAN), construye los
rem cinco .exe, los arranca de prueba y genera en dist\installer los dos
rem instaladores: ChimeraSetup-<version>.exe (con R) y
rem ChimeraUpdate-<version>_R-<runtime>.exe (sin R). No sube nada a GitHub.
rem   commands\build_installer.bat            con la version actual
rem   commands\build_installer.bat 3.2.0      fijando otra version
python commands\publicar.py %1 --solo-instalador
if errorlevel 1 (
  if not defined CHIMERA_NOPAUSE pause
  exit /b 1
)
if not defined CHIMERA_NOPAUSE pause
