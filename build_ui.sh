#!/usr/bin/env bash
set -euo pipefail
# 在项目根目录解析输入与输出路径。命令失败时立即终止，避免把构建失败误报成成功。
cd "$(dirname "$0")"

# 可以通过 PYTHON 和 UIC 指定解释器与生成器，建议使用同一 PySide6 环境中的两个程序。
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
    # 逐个检查项目虚拟环境，均不可用时再从 PATH 查找。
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

# 只编译基础布局 ui/ems_hmi.ui。ui/exported 下的文件含运行时页面，不能替换基础布局。
echo "[1/2] 生成 app/ui/ui_ems_hmi.py ..."
# 会覆盖生成文件，控件行为和业务逻辑请维护在 app/ui/hmi.py 中。
"$UIC" ui/ems_hmi.ui -o app/ui/ui_ems_hmi.py

# compileall 检查 Python 语法。修改控件名后还要运行界面测试检查信号与事件绑定。
echo "[2/2] 语法检查 ..."
"$PYTHON" -m compileall -q main.py app protocols

echo "完成。运行 ./run.sh 查看界面。"
