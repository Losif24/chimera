@echo off
setlocal
cd /d "%~dp0.."
rem Empaqueta Chimera en dist\Chimera con los TRES .exe:
rem   Chimera.exe (launcher), ChimeraCode.exe (CODE), ChimeraAnalisis.exe (ANALISIS)
rem
rem Lo que antes iba aqui como --add-data/--add-binary vive ahora en
rem packaging\chimera.spec, con sus porques: tres EXE sobre una sola carpeta
rem no se pueden describir con la linea de ordenes de PyInstaller.
rem
rem Sin pausa final si lo llama otro script (CHIMERA_NOPAUSE=1).

python -m PyInstaller packaging\chimera.spec --noconfirm --distpath dist --workpath build
if errorlevel 1 (
  echo.
  echo ERROR: fallo el empaquetado.
  if not defined CHIMERA_NOPAUSE pause
  exit /b 1
)
echo.
echo Listo: dist\Chimera\Chimera.exe, ChimeraCode.exe y ChimeraAnalisis.exe
if not defined CHIMERA_NOPAUSE pause
exit /b 0
