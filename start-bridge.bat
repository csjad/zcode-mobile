@echo off
chcp 65001 >nul
title ZCode Link · 桥接服务
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    echo [错误] 没有找到 Python。请先安装 Python 3.9+，安装时勾选 "Add python.exe to PATH"。
    pause
    exit /b 1
)

echo ================================================
echo   ZCode 手机端 · 桥接服务
echo   请保持这个窗口开着；关闭窗口 = 手机端断开
echo ================================================
echo.

python "%~dp0bridge\zcode_bridge.py"

echo.
echo 服务已退出（code=%errorlevel%）。
pause
