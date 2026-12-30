@echo off
rem Windows: richtet beim ersten Mal alles im Ordner .venv ein und startet dann.
cd /d "%~dp0"
if not exist .venv\Scripts\grower-cloudbuster.exe (
  echo Erster Start, das dauert ein paar Minuten ...
  py -3.13 -m venv .venv 2>nul || py -3.12 -m venv .venv 2>nul || py -3.14 -m venv .venv 2>nul || (echo Es fehlt Python 3.12, 3.13 oder 3.14: https://www.python.org/downloads/ & pause & exit /b 1)
  .venv\Scripts\python -m pip install -q -e . || (pause & exit /b 1)
)
.venv\Scripts\grower-cloudbuster.exe %*
pause
