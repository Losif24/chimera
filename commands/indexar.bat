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
rem "python" puede ser otro (el de msys64 va antes en el PATH y no trae PySide6):
rem se usa el 3.13 del lanzador "py" si lo tiene; si no, el "python" de siempre.
set "PY=python"
py -3.13 -c "import PySide6" >nul 2>nul && set "PY=py -3.13"
%PY% chimera.py index "%carpeta%"
pause
