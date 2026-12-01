@echo off
cd /d "%~dp0"
title Musinsa Trial Auto - Updater

set PY=
py -3 --version >nul 2>&1 && set PY=py -3
if "%PY%"=="" (python --version >nul 2>&1 && set PY=python)
if "%PY%"=="" (
  echo [ERROR] Python 3 not found.
  pause
  exit /b 1
)

%PY% updater.py
