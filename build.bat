@echo off
REM 
REM  
REM 

echo [1/2] Установка PyInstaller...
py -m pip install --upgrade pyinstaller
if errorlevel 1 goto error

echo [2/2] Сборка EXE...
REM  --onefile  : один exe-файл
REM  --noconsole: без чёрного окна консоли
REM  --name     : имя итогового файла
py -m PyInstaller --onefile --noconsole --name PCLocker locker.py
if errorlevel 1 goto error

echo.
echo Готово! Файл лежит здесь: dist\PCLocker.exe
pause
exit /b 0

:error
echo.
echo Произошла ошибка при сборке.
pause
exit /b 1
