#!/bin/sh
set -eu
cd "$(dirname "$0")"
uv run --frozen --extra hardware --with pyinstaller python tools/package_ems.py
