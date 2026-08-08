@echo off
chcp 65001 >nul
echo ========================================
echo   WorkBuddy 签到 - 创建每日定时任务
echo ========================================
echo.
echo 将创建 Windows 计划任务：每天早上 09:00 自动签到
echo.

set "TASK_NAME=WorkBuddy每日签到"
set "SCRIPT_DIR=%~dp0"
set "BAT_PATH=%SCRIPT_DIR%checkin.bat"

REM 删除旧任务（如果存在）
schtasks /delete /tn "%TASK_NAME%" /f 2>nul

REM 创建新任务
schtasks /create ^
  /tn "%TASK_NAME%" ^
  /tr "\"%BAT_PATH%\"" ^
  /sc daily ^
  /st 09:00 ^
  /rl limited ^
  /f

if %ERRORLEVEL% EQU 0 (
    echo.
    echo [OK] 定时任务创建成功！
    echo       任务名称: %TASK_NAME%
    echo       执行时间: 每天 09:00
    echo       脚本路径: %BAT_PATH%
    echo.
    echo 提示：要查看所有计划任务，运行: taskschd.msc
) else (
    echo.
    echo [FAIL] 创建失败，请以管理员身份运行此脚本
)

pause
