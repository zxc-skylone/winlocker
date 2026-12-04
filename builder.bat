@echo off
REM 
cd /d "%~dp0"
py builder.py
if errorlevel 1 (
  echo Не удалось запустить. Проверь, установлен ли Python: python --version
  pause
)
