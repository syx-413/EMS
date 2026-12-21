"""Build a native portable EMS archive on Windows or Linux."""
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
dist = root / "dist"
dist.mkdir(exist_ok=True)
windows = sys.platform == "win32"
name = f"EMS-{platform.system()}-{platform.machine()}"
with tempfile.TemporaryDirectory(dir=dist) as stage:
    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--onedir", "--windowed",
        "--name", "EMS", "--specpath", stage, "--workpath", stage + "/work",
        "--distpath", stage + "/out", "--log-level", "WARN",
        "--add-data", str(root / "app/ui/check.svg") + ":app/ui",
        str(root / "main.py"),
    ], cwd=root, check=True)
    print(shutil.make_archive(str(dist / name), "zip" if windows else "gztar",
                              Path(stage) / "out", "EMS"))
