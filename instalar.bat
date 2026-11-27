@echo off
rem Instala o VEX Maps Extractor. Pode rodar de novo sempre que atualizar o projeto.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\instalar.ps1" %*
set CODIGO=%ERRORLEVEL%
echo.
pause
exit /b %CODIGO%
