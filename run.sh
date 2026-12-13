#!/usr/bin/env bash
set -euo pipefail
# 从其他目录启动时也要先切到项目根目录，确保入口和虚拟环境路径正确。
cd "$(dirname "$0")"

# 项目本地依赖优先于原有的 PYTHONPATH。更换 Python 版本时须核对扩展模块的兼容性。
export PYTHONPATH="$PWD/.python-packages${PYTHONPATH:+:$PYTHONPATH}"

# 显式设置的 PYTHON 优先。否则按下列顺序查找可执行的项目解释器，再尝试系统 Python。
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

# 让主进程接收退出信号，并将应用的退出码直接返回给调用者。
exec "$PYTHON" main.py
