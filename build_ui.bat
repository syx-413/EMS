@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

REM 修改 ui\ems_hmi.ui 后运行本脚本，重新生成 app\ui_ems_hmi.py。
set "PYTHON=%~dp0.venv\Scripts\python.exe"
if not exist "%PYTHON%" set "PYTHON=python"
set "UIC=%~dp0.venv\Scripts\pyside6-uic.exe"
if not exist "%UIC%" set "UIC=pyside6-uic"

echo [1/2] 生成 app\ui_ems_hmi.py ...
"%UIC%" ui\ems_hmi.ui -o app\ui_ems_hmi.py
if errorlevel 1 (
    echo 生成失败，请检查 ui\ems_hmi.ui 是否有语法错误。
    pause
    exit /b 1
)

echo [2/2] 语法检查 ...
"%PYTHON%" -m py_compile app\ui_ems_hmi.py app\hmi.py app\hmi_widgets.py app\ems_core.py app\db.py app\auth_ui.py app\log_page.py app\alarm_popup.py app\alarm_notifications.py app\theme.py protocols\cms_modbus.py
if errorlevel 1 (
    echo 语法检查失败。
    pause
    exit /b 1
)

echo.
echo 完成！现在可运行 run.bat 查看新界面。
pause