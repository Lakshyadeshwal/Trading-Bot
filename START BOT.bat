@echo off
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1
if not exist data\market_data.py (
  echo The "data" folder is missing. Put these files inside your original bot folder.
  goto :fail
)
if not exist .venv\ready.txt (
  echo First run: installing. This needs internet and can take a few minutes.
  python -m venv .venv || goto :fail
  .venv\Scripts\python.exe -m pip install -r requirements.txt || goto :fail
  echo ok> .venv\ready.txt
)
.venv\Scripts\python.exe menu.py || goto :fail
exit /b 0
:fail
echo.
echo Something went wrong. Copy the message above and send it for help.
pause
