#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if [[ -z "${PYTHON:-}" ]]; then
    for candidate in .venv-linux/bin/python venv/bin/python .venv/bin/python; do
        if [[ -x "$candidate" ]]; then
            PYTHON="$candidate"
            break
        fi
    done
fi
if [[ -z "${PYTHON:-}" ]]; then
    if command -v python3 >/dev/null 2>&1; then
        PYTHON=python3
    else
        PYTHON=python
    fi
fi

if [[ -z "${UIC:-}" ]]; then
    for candidate in .venv-linux/bin/pyside6-uic venv/bin/pyside6-uic .venv/bin/pyside6-uic; do
        if [[ -x "$candidate" ]]; then
            UIC="$candidate"
            break
        fi
    done
fi
if [[ -z "${UIC:-}" ]]; then
    if command -v pyside6-uic >/dev/null 2>&1; then
        UIC=pyside6-uic
    else
        echo "未找到 pyside6-uic，请先安装 PySide6。" >&2
        exit 1
    fi
fi

echo "[1/2] 生成 app/ui_ems_hmi.py ..."
"$UIC" ui/ems_hmi.ui -o app/ui_ems_hmi.py

echo "[2/2] 语法检查 ..."
"$PYTHON" -m py_compile app/ui_ems_hmi.py app/hmi.py app/hmi_widgets.py app/ems_core.py app/db.py app/auth_ui.py app/log_page.py app/alarm_popup.py app/alarm_notifications.py app/theme.py protocols/cms_modbus.py

echo "完成。运行 ./run.sh 查看界面。"