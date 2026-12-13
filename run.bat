@echo off
REM 切换到脚本所在盘符和目录，支持双击启动和包含空格的路径。
cd /d "%~dp0"
REM 优先使用项目虚拟环境。若回退到系统 Python，请确认已安装 PySide6。
set "PYTHON=%~dp0.venv\Scripts\python.exe"
if not exist "%PYTHON%" set "PYTHON=python"
REM 主入口与 Linux 共用 main.py。窗口退出后暂停，方便查看运行报错。
"%PYTHON%" main.py
pause