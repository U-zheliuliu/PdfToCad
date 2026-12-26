@echo off
chcp 65001 >nul
cd /d "%~dp0"

set "PYW=pythonw"
where pythonw >nul 2>nul
if errorlevel 1 set "PYW=python"

if not exist "pdf2cad\gui.py" (
    echo [错误] 找不到 pdf2cad\gui.py，请确认 bat 与项目文件在同一目录。
    pause
    exit /b 1
)

start "" %PYW% "%~dp0main.py" %*
exit /b 0
