@echo off
chcp 65001 >nul
cd /d "%~dp0"
title 무신사 체험단 자동 신청

set PY=
py -3 --version >nul 2>&1 && set PY=py -3
if "%PY%"=="" (python --version >nul 2>&1 && set PY=python)
if "%PY%"=="" goto NOPY

echo ============================================================
echo  무신사 체험단 자동 신청 (포트 8766)
echo ============================================================
echo.

%PY% -c "import playwright" >nul 2>&1
if errorlevel 1 goto INSTALL

%PY% -c "import os,sys;from playwright.sync_api import sync_playwright;p=sync_playwright().start();ok=os.path.exists(p.chromium.executable_path);p.stop();sys.exit(0 if ok else 1)" >nul 2>&1
if errorlevel 1 goto BROWSER

goto WEB

:INSTALL
echo [설치] 처음 한 번만 필요한 프로그램을 내려받습니다 (인터넷 필요, 몇 분).
echo.
%PY% -m pip install --upgrade pip
%PY% -m pip install -r requirements.txt
if errorlevel 1 goto FAIL
echo.
echo [설치] 브라우저(크로미움)를 내려받습니다.
%PY% -m playwright install chromium
if errorlevel 1 goto FAIL
echo.
goto WEB

:BROWSER
echo [설치] 브라우저(크로미움)를 내려받습니다.
%PY% -m playwright install chromium
if errorlevel 1 goto FAIL
echo.
goto WEB

:WEB
echo  잠시 뒤 브라우저에 조종판이 열립니다.  주소: http://127.0.0.1:8766
echo   · 이 검은 창을 닫거나 Ctrl+C 를 누르면 조종판이 꺼집니다.
echo ============================================================
echo.
%PY% web_ui.py
if errorlevel 1 goto FAIL
goto DONE

:NOPY
echo [오류] Python 3.x 를 찾지 못했습니다. https://www.python.org/downloads/ 에서 설치 후 "Add python.exe to PATH" 를 체크해 주세요.
pause
exit /b 1

:FAIL
echo.
echo [오류] 실행에 실패했습니다. 위 메시지를 확인해 주세요.
pause
exit /b 1

:DONE
pause
