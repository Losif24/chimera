@echo off
cd /d "%~dp0.."
rem El launcher; desde ahi se abren CODE y ANALISIS.
python chimera.py gui
set "CODIGO=%ERRORLEVEL%"
rem Al salir se cierran tambien CODE, ANALISIS y las reservas de fondo que salieron de ESTA
rem carpeta: si quedaran vivos, el siguiente arranque los reutilizaria con el codigo viejo.
set "RAIZ=%CD%\chimera.py"
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne $PID -and $_.Name -match '^pythonw?\.exe$' -and $_.CommandLine -and $_.CommandLine.Contains($env:RAIZ) } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
if not "%CODIGO%"=="0" pause
