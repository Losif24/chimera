@echo off
cd /d "%~dp0.."
rem El launcher; desde ahi se abren CODE y ANALISIS.
rem "python" puede ser otro (el de msys64 va antes en el PATH y no trae PySide6):
rem se usa el 3.13 del lanzador "py" si lo tiene; si no, el "python" de siempre.
set "PY=python"
py -3.13 -c "import PySide6" >nul 2>nul && set "PY=py -3.13"
%PY% chimera.py gui
set "CODIGO=%ERRORLEVEL%"
rem Al salir se cierran tambien CODE, ANALISIS y las reservas de fondo que salieron de ESTA
rem carpeta: si quedaran vivos, el siguiente arranque los reutilizaria con el codigo viejo.
set "RAIZ=%CD%\chimera.py"
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne $PID -and $_.Name -match '^pythonw?\.exe$' -and $_.CommandLine -and $_.CommandLine.Contains($env:RAIZ) } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
if not "%CODIGO%"=="0" pause
