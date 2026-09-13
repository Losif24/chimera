@echo off
cd /d "%~dp0.."
if "%~1"=="" (
    echo Arrastra una carpeta de proyecto sobre este archivo.
    pause
    exit /b 1
)
set "carpeta=%~1"
if "%carpeta:~-1%"=="\" set "carpeta=%carpeta:~0,-1%"
rem una carpeta arrastrada a veces trae la barra final, y eso rompe las comillas
python chimera.py index "%carpeta%"
pause
