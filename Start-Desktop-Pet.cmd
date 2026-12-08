@echo off
setlocal
cd /d "%~dp0"
title Desktop Pet Studio
set "VENV_PY=.venv\Scripts\python.exe"

if not exist "%VENV_PY%" (
    python -c "import sys; raise SystemExit(sys.version_info < (3, 10))" >nul 2>nul
    if errorlevel 1 (
        py -3 -m venv .venv
    ) else (
        python -m venv .venv
    )
    if errorlevel 1 goto failed
)

if exist ".venv\pet-requirements.txt" (
    fc /b requirements.txt ".venv\pet-requirements.txt" >nul
    if not errorlevel 1 goto start
)

echo Installing Pillow for Desktop Pet Studio...
"%VENV_PY%" -m pip install -r requirements.txt
if errorlevel 1 goto failed
copy /y requirements.txt ".venv\pet-requirements.txt" >nul
if errorlevel 1 goto failed

:start
"%VENV_PY%" app.py %*
if errorlevel 1 goto failed
exit /b 0

:failed
echo.
echo Desktop Pet Studio could not start. Check the message above.
echo Python 3.10 or later with Tkinter is needed. See README.md.
pause
exit /b 1
