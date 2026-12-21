@echo off
cd /d "%~dp0"
uv run --frozen --extra hardware --with pyinstaller python tools/package_ems.py
exit /b %errorlevel%
