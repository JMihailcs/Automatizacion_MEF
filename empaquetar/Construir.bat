@echo off
cd /d "%~dp0.."
powershell -NoProfile -ExecutionPolicy Bypass -File "empaquetar\construir.ps1"
echo.
pause
