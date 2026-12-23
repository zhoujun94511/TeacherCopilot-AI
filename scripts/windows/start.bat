@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion
cd /d "%~dp0\..\.."

:menu
cls
echo ============================================================
echo        TeacherCopilot-AI Windows 一键启动与运维控制台
echo ============================================================
echo.
echo   [1] 一键启动 Docker 全栈服务（推荐，自动体检并初始化）
echo   [2] 启动 Docker 全栈 + 自动还原最新备份（Mac 迁移数据）
echo   [3] 一键启动本地源码开发模式（无需 Docker，自动建 .venv）
echo   [4] 查看数据库状态（init_db.py status）
echo   [5] 一键备份当前数据库（backups\db\）
echo   [6] 放行 Windows 防火墙端口（手机局域网直连，需管理员）
echo   [7] 安全停止全部服务
echo   [8] 打包 Android Debug APK（自动注入本机局域网 IP）
echo   [9] 打包 Android Release APK（R8 裁剪，自动读取 release.properties）
echo   [0] 退出
echo.
set /p choice=请输入序号 [0-9]: 

if "%choice%"=="1" (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup_and_start.ps1" -Mode docker
    pause
    goto menu
)
if "%choice%"=="2" (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup_and_start.ps1" -Mode docker -RestoreBackup
    pause
    goto menu
)
if "%choice%"=="3" (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup_and_start.ps1" -Mode local
    pause
    goto menu
)
if "%choice%"=="4" (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0db_tool.ps1" -Action status
    pause
    goto menu
)
if "%choice%"=="5" (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0db_tool.ps1" -Action backup -Tag win-manual
    pause
    goto menu
)
if "%choice%"=="6" (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0open_firewall.ps1"
    pause
    goto menu
)
if "%choice%"=="7" (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0stop_all.ps1" -KillLocalDev
    pause
    goto menu
)
if "%choice%"=="8" (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_android.ps1" -BuildType debug -UseLanIp
    pause
    goto menu
)
if "%choice%"=="9" (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_android.ps1" -BuildType release
    pause
    goto menu
)
if "%choice%"=="0" exit /b 0

echo 无效输入，请重新选择。
timeout /t 2 >nul
goto menu
