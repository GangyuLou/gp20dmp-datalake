@echo off
cls
echo.

set PYTHON_PATH="E:\Python311\python.exe"
call %PYTHON_PATH% -u ../src/my_package/main.py .

echo.
pause
@echo on