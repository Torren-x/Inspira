@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ====================================
echo   图片灵感集 Image Inspiration Collector
echo ====================================
echo.

python --version >nul 2>&1
if errorlevel 1 (
    echo [错误] 未检测到 Python，请先安装 Python 3.10+
    pause
    exit /b 1
)

if not exist "data\images" mkdir "data\images"

if not exist ".venv" (
    echo [首次运行] 正在创建虚拟环境...
    python -m venv .venv
)

call .venv\Scripts\activate.bat

pip show PySide6 >nul 2>&1
if errorlevel 1 (
    echo [首次运行] 正在安装依赖，请稍候...
    pip install -r requirements.txt
    echo.
)

echo 正在关闭旧的运行实例...
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'pythonw.exe' -and $_.CommandLine -like '*main.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"

echo 正在启动应用...
start "" pythonw main.py
deactivate
