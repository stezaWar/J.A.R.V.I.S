@echo off
chcp 65001 >nul
title Установка Джарвиса
cd /d "%~dp0"
echo ==========================================
echo    УСТАНОВКА ДЖАРВИСА
echo ==========================================
echo.

set PY=
python --version >nul 2>nul && set PY=python
if not defined PY (
    py -3 --version >nul 2>nul && set PY=py -3
)
if not defined PY (
    echo [ОШИБКА] Python не найден.
    echo.
    echo 1. Скачайте Python с https://www.python.org/downloads/
    echo 2. При установке отметьте галочку Add python.exe to PATH
    echo 3. Запустите INSTALL.bat ещё раз
    echo.
    pause
    exit /b 1
)
echo Найден Python: %PY%
echo.

echo [1/4] Устанавливаю библиотеки, это займёт пару минут...
%PY% -m pip install --upgrade pip >nul 2>nul
%PY% -m pip install --upgrade -r requirements.txt
if errorlevel 1 (
    echo.
    echo [ОШИБКА] Не удалось установить библиотеки. Проверьте интернет и запустите снова.
    pause
    exit /b 1
)

echo.
echo [2/4] Устанавливаю PyAudio для микрофона...
%PY% -m pip install pyaudio
if errorlevel 1 (
    echo Основной способ не сработал, пробую запасной...
    %PY% -m pip install pipwin
    %PY% -m pipwin install pyaudio
)
%PY% -c "import pyaudio" >nul 2>nul
if errorlevel 1 (
    echo.
    echo [ВНИМАНИЕ] PyAudio не установился, без него Джарвис не услышит микрофон.
    echo Подробности в файле README.txt, раздел Если что-то не работает.
)

echo.
echo [3/4] Создаю ярлык...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0make_shortcut.ps1"

echo.
echo [4/4] Проверяю, что всё работает...
%PY% check.py

echo.
echo ==========================================
echo    ГОТОВО. Запускайте ярлык Джарвис
echo    на рабочем столе.
echo    Если что-то не работает, запустите CHECK.bat.
echo ==========================================
pause
