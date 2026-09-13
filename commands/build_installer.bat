@echo off
setlocal
cd /d "%~dp0.."
rem Construye los tres .exe, los arranca de prueba y genera
rem dist\installer\ChimeraSetup-<version>.exe. No sube nada a GitHub.
rem   commands\build_installer.bat            con la version actual
rem   commands\build_installer.bat 3.2.0      fijando otra version
python commands\publicar.py %1 --solo-instalador
if errorlevel 1 (
  if not defined CHIMERA_NOPAUSE pause
  exit /b 1
)
if not defined CHIMERA_NOPAUSE pause
