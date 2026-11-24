@echo off
cd /d "%~dp0"
title Ingresos MEF - Cusco

set "PY=.venv\Scripts\python.exe"
if exist "%PY%" goto :correr

echo ============================================================
echo  Primera vez: preparando el entorno. Tarda un par de minutos.
echo ============================================================
echo.

set "BASE="
where py >nul 2>&1 && set "BASE=py -3"
if defined BASE goto :tengo_python
where python >nul 2>&1 && set "BASE=python"
if defined BASE goto :tengo_python
goto :sin_python

:tengo_python
%BASE% -m venv .venv
if errorlevel 1 goto :falla_venv
"%PY%" -m pip install --upgrade pip
"%PY%" -m pip install -r requisitos.txt
if errorlevel 1 goto :falla_pip
echo.
echo Entorno listo.
echo.

:correr
"%PY%" app\interfaz_qt.py
if errorlevel 1 goto :falla_app
exit /b 0

:sin_python
echo No se encontro Python en esta maquina.
echo.
echo Instalalo desde: https://www.python.org/downloads/windows/
echo IMPORTANTE: en la primera pantalla del instalador marcar
echo             "Add python.exe to PATH".
echo.
echo Despues volve a hacer doble clic en este archivo.
echo.
pause
exit /b 1

:falla_venv
echo.
echo No se pudo crear el entorno virtual (.venv).
pause
exit /b 1

:falla_pip
echo.
echo No se pudieron instalar las dependencias. Puede ser el proxy o el
echo antivirus. El detalle esta arriba.
pause
exit /b 1

:falla_app
echo.
echo La ventana se cerro con error. El detalle esta arriba.
pause
exit /b 1
