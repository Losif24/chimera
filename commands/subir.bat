@echo off
setlocal
cd /d "%~dp0.."
rem Sube SOLO el codigo al repo privado, sin sacar version:
rem   commands\subir.bat "Mensaje del commit"
if "%~1"=="" (
  echo Uso: commands\subir.bat "Mensaje del commit"
  exit /b 1
)
git add -A
git diff --cached --quiet && (
  echo No hay cambios que subir.
  exit /b 0
)
git commit -m "%~1"
if errorlevel 1 exit /b 1
git push origin HEAD
