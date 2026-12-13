@echo off
chcp 65001 >nul
REM 使用本地变量，避免修改调用方的解释器和生成器设置。
setlocal
cd /d "%~dp0"

REM 修改 ui\ems_hmi.ui 后运行本脚本，重新生成 app\ui\ui_ems_hmi.py。
set "PYTHON=%~dp0.venv\Scripts\python.exe"
if not exist "%PYTHON%" set "PYTHON=python"
REM 生成器优先使用虚拟环境里的版本，请核对它和运行时 PySide6 的版本。
set "UIC=%~dp0.venv\Scripts\pyside6-uic.exe"
if not exist "%UIC%" set "UIC=pyside6-uic"

REM 只编译基础布局，请勿用 ui 目录下的导出快照覆盖它。
echo [1/2] 生成 app\ui\ui_ems_hmi.py ...
"%UIC%" ui\ems_hmi.ui -o app\ui\ui_ems_hmi.py
if errorlevel 1 (
    echo 生成失败，请检查 ui\ems_hmi.ui 是否有语法错误。
    pause
    exit /b 1
)

REM 这里只检查 Python 语法，控件名称或信号变动还需要运行界面测试。
echo [2/2] 语法检查 ...
"%PYTHON%" -m compileall -q main.py app protocols
if errorlevel 1 (
    echo 语法检查失败。
    pause
    exit /b 1
)

echo.
echo 完成！现在可运行 run.bat 查看新界面。
pause
