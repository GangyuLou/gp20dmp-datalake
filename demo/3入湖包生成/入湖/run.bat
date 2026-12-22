@echo off
cls
set PYTHON_PATH="E:\Python311\python.exe"

dir %PYTHON_PATH%/b

IF %ERRORLEVEL% NEQ 0 (
    echo.
    echo "尝试切换Python路径..."
    set PYTHON_PATH="C:\Users\lougangyu\AppData\Local\Microsoft\WindowsApps\python.exe"
)

call %PYTHON_PATH% ./tasks.py
echo.

echo Python程序开始执行...

echo.
echo.
echo.
pause

@echo on