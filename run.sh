#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
PY=$(command -v python3 || command -v python)
$PY -c "import playwright" 2>/dev/null || { $PY -m pip install -r requirements.txt && $PY -m playwright install chromium; }
echo "조종판 주소: http://127.0.0.1:8766"
exec $PY web_ui.py
