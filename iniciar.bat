@echo off
rem Abre a interface do VEX Maps Extractor no navegador.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\iniciar.ps1" %*
if errorlevel 1 (
  echo.
  pause
)
