@echo off
cd /d "%~dp0.."
rem El launcher; desde ahi se abren CODE y ANALISIS.
python chimera.py gui
if errorlevel 1 pause
