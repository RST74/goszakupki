@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0" || goto fail
title Goszakupki
set "PY=venv\Scripts\python.exe"
set "BASE=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
set "PYTHONUTF8=1"
if exist "%PY%" goto run
echo [1/3] Подготовка Python 3.12...
py -3.12 -V >nul 2>&1
if not errorlevel 1 goto launcher
if exist "%BASE%" goto local
where winget.exe >nul 2>&1 || goto missing
echo Устанавливаем Python 3.12 для текущего пользователя через WinGet.
winget install --id Python.Python.3.12 --exact --source winget --scope user || goto missing
if exist "%BASE%" goto local
py -3.12 -V >nul 2>&1 || goto missing
:launcher
py -3.12 -m venv venv || goto fail
goto run
:local
"%BASE%" -m venv venv || goto fail
:run
"%PY%" -X utf8 launch.py || goto fail
exit /b 0
:missing
echo Установите Python 3.12 x64 с Python Launcher и Tcl/Tk, затем повторите запуск.
echo https://www.python.org/downloads/release/python-31210/
:fail
echo Не удалось завершить запуск. Проверьте сообщение выше и доступ к сети.
pause
exit /b 1
