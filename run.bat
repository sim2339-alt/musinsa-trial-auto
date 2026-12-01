@echo off
cd /d "%~dp0"
title Musinsa Trial Auto

set PY=
py -3 --version >nul 2>&1 && set PY=py -3
if "%PY%"=="" (python --version >nul 2>&1 && set PY=python)
if "%PY%"=="" goto NOPY

echo ============================================================
echo  Musinsa Trial Auto (http://127.0.0.1:8766)
echo ============================================================
echo.

%PY% -c "import playwright" >nul 2>&1
if errorlevel 1 goto INSTALL

%PY% -c "import os,sys;from playwright.sync_api import sync_playwright;p=sync_playwright().start();ok=os.path.exists(p.chromium.executable_path);p.stop();sys.exit(0 if ok else 1)" >nul 2>&1
if errorlevel 1 goto BROWSER

goto WEB

:INSTALL
echo [Setup] Installing requirements...
%PY% -m pip install --upgrade pip
%PY% -m pip install -r requirements.txt
if errorlevel 1 goto FAIL
echo [Setup] Installing Chromium...
%PY% -m playwright install chromium
if errorlevel 1 goto FAIL
goto WEB

:BROWSER
echo [Setup] Installing Chromium...
%PY% -m playwright install chromium
if errorlevel 1 goto FAIL
goto WEB

:WEB
echo Starting Web UI at http://127.0.0.1:8766 ...
%PY% web_ui.py
if errorlevel 1 goto FAIL
goto DONE

:NOPY
echo [ERROR] Python 3 not found. Please install Python 3 and check "Add python.exe to PATH".
pause
exit /b 1

:FAIL
echo.
echo [ERROR] Failed to start. Check the message above.
pause
exit /b 1

:DONE
pause
