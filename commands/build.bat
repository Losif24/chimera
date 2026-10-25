@echo off
setlocal
cd /d "%~dp0.."
rem Monta Chimera en dist\Chimera: un lanzador nativo por app (Chimera.exe,
rem ChimeraCode.exe...) y la carpeta runtime con el Python oficial y Chimera
rem compilada dentro.
rem
rem Todo vive en packaging\chimera.spec, con sus porques: PyInstaller hace el
rem analisis de dependencias y el spec arma el runtime a mano.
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
echo Listo: dist\Chimera (lanzadores + runtime)
if not defined CHIMERA_NOPAUSE pause
exit /b 0
