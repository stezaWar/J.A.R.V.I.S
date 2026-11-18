@echo off
chcp 65001 >nul
title Проверка Джарвиса
cd /d "%~dp0"
set PY=
python --version >nul 2>nul && set PY=python
if not defined PY (
    py -3 --version >nul 2>nul && set PY=py -3
)
if not defined PY (
    echo Python не найден. Сначала запустите INSTALL.bat.
    pause
    exit /b 1
)
echo Обновляю библиотеку голоса...
%PY% -m pip install --upgrade edge-tts >nul 2>nul
%PY% check.py
echo.
pause
