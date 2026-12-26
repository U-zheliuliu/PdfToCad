@echo off
chcp 65001 >nul
cd /d "%~dp0"

set "PY=python"
where python >nul 2>nul
if errorlevel 1 (
    echo [错误] 没找到 python。
    pause
    exit /b 1
)

echo === 检查 PyInstaller ===
%PY% -m PyInstaller --version >nul 2>nul
if errorlevel 1 (
    echo 安装 PyInstaller…
    %PY% -m pip install pyinstaller
)

echo === 清理旧进程（否则 winerror 32 文件占用） ===
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -like '*PdfToCad*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" >nul 2>nul

set "COMMON=--noconfirm --windowed --collect-all tkinterdnd2 --hidden-import tkinterdnd2 --hidden-import pymupdf --hidden-import ezdxf --hidden-import numpy --exclude-module PyQt5 --exclude-module PyQt6 --exclude-module PySide2 --exclude-module PySide6 --exclude-module matplotlib --exclude-module scipy --exclude-module pandas --exclude-module IPython --exclude-module pytest --exclude-module pydoc_data"

echo === 打包 1/2：目录版（推荐） ===
%PY% -m PyInstaller %COMMON% --onedir --name "PDF转CAD" main.py
if errorlevel 1 goto :fail

echo === 打包 2/2：单文件版 ===
%PY% -m PyInstaller %COMMON% --onefile --name "PDF转CAD单文件" main.py
if errorlevel 1 goto :fail

echo.
echo 完成：
echo   dist\PDF转CAD\PDF转CAD.exe        （目录版，推荐，连 _internal 一起拷）
echo   dist\PDF转CAD单文件.exe            （单文件版，首启约 10 秒）
echo 提示：DWG 仍需本机安装 ODAFileConverter。
pause
exit /b 0

:fail
echo.
echo 打包失败，请把上面的报错发出来。
pause
exit /b 1
