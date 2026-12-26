@echo off
chcp 65001 >nul
cd /d "%~dp0"

set "SENDTO=%APPDATA%\Microsoft\Windows\SendTo"
set "TARGET=%~dp0转换_命令行.bat"

if not exist "%SENDTO%" (
    echo [错误] 找不到「发送到」目录：%SENDTO%
    pause
    exit /b 1
)

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('%SENDTO%\PDF转CAD.lnk');" ^
  "$s.TargetPath='%TARGET%';" ^
  "$s.WorkingDirectory='%~dp0';" ^
  "$s.IconLocation='%TARGET%';" ^
  "$s.Save()"

if errorlevel 1 (
    echo 安装失败。
    pause
    exit /b 1
)

echo 已添加：右键 PDF 文件 -> 发送到 -> PDF转CAD
pause
