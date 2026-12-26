@echo off
chcp 65001 >nul
cd /d "%~dp0"

if "%~1"=="" (
    echo 用法：
    echo   1^) 把 PDF 文件拖到这个 bat 图标上；
    echo   2^) 或者：转换_命令行.bat 图纸.pdf
    echo   3^) 或者：转换_命令行.bat D:\图纸目录
    echo.
    pause
    exit /b 1
)

echo === 开始转换（DXF + DWG，输出到 PDF 同目录）===
python -X utf8 main.py %* --format dxf,dwg
echo.
echo 完成。按任意键关闭…
pause >nul
