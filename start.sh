#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

if command -v python3 >/dev/null 2>&1; then
    PYTHON_BIN="${PYTHON_BIN:-python3}"
elif command -v python >/dev/null 2>&1; then
    PYTHON_BIN="${PYTHON_BIN:-python}"
else
    echo "[ERROR] Python 3.10+ was not found in PATH."
    exit 1
fi

export ANIMA_HOST="${ANIMA_HOST:-0.0.0.0}"
export ANIMA_PORT="${ANIMA_PORT:-8000}"

echo "[Anima LoRA Factory] Initializing..."
"$PYTHON_BIN" backend/setup_check.py

echo
echo "[Anima LoRA Factory] Starting backend server..."
echo "Access the GUI at http://localhost:${ANIMA_PORT}"
echo "For another PC on the same LAN, open http://<server-ip>:${ANIMA_PORT}"
echo

exec "$PYTHON_BIN" backend/main.py
