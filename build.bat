@echo off
chcp 65001 >nul
setlocal

set "ROOT=%~dp0"
set "FRONTEND=%ROOT%service-manager"
set "BACKEND_STATIC=%ROOT%backend\static"

echo ========================================
echo   构建前端并部署到后端静态目录
echo ========================================
echo.

:: 1. 构建前端
echo [1/3] 进入前端目录...
cd /d "%FRONTEND%"
if errorlevel 1 (
    echo 错误: 无法进入前端目录 %FRONTEND%
    exit /b 1
)

echo [2/3] 正在构建前端 (npm run build)...
call pnpm run build
if errorlevel 1 (
    echo 错误: 前端构建失败
    exit /b 1
)

:: 2. 清理旧的静态文件并复制
echo [3/3] 复制构建产物到后端静态目录...
if exist "%BACKEND_STATIC%" (
    rmdir /s /q "%BACKEND_STATIC%"
)
xcopy /e /i /q "%FRONTEND%\dist" "%BACKEND_STATIC%"
if errorlevel 1 (
    echo 错误: 复制文件失败
    exit /b 1
)

echo.
echo ========================================
echo   构建完成! 静态文件已部署到:
echo   %BACKEND_STATIC%
echo ========================================

cd /d "%ROOT%"
