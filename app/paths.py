import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
# 从快捷方式启动时，当前目录可能是桌面。数据始终跟着项目根目录或打包后的程序走。
DATA_DIR = (Path(sys.executable).parent if getattr(sys, "frozen", False) else BASE_DIR) / "data"
DB_PATH = DATA_DIR / "ems.db"
