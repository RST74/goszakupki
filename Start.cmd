@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0" || goto fail
title Goszakupki
set "PY=venv\Scripts\python.exe"
if exist "%PY%" goto deps
echo Создаём окружение Python 3.12...
py -3.12 -m venv venv || goto fail
:deps
"%PY%" -c "import bs4, requests, dotenv" >nul 2>&1
if not errorlevel 1 goto run
echo Устанавливаем зависимости. Для этого нужен интернет.
"%PY%" -m pip install -r requirements.txt || goto fail
:run
echo Оставьте это окно открытым во время работы. Для выхода нажмите Ctrl+C.
"%PY%" -X utf8 cabinet.py --open --port 0 || goto fail
exit /b 0
:fail
echo Проверьте установку Python 3.12 с py.exe, доступ к сети и сообщение выше.
pause
exit /b 1
