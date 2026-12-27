#!/bin/bash
# Starts Groundwork on a Mac or Linux.   bash start.sh        start it
#                                        bash start.sh keys   add or change your keys, then start it
cd "$(dirname "$0")" || exit 1
UV=$(command -v uv || echo "$HOME/.local/bin/uv")
if [ ! -x "$UV" ]; then
  echo "Getting uv, a free tool that installs the right Python..."
  curl -LsSf https://astral.sh/uv/install.sh | sh || exit 1
  UV="$HOME/.local/bin/uv"
fi
run() { "$UV" run --no-project --python 3.13 --with-requirements requirements.txt "$@"; }
if [ "$1" = "keys" ] || { [ ! -f "$HOME/.groundwork.env" ] && [ ! -f .env ]; }; then
  run python scripts/add_keys.py || exit 1
fi
echo "Open http://localhost:${PORT:-8000} in your browser. Press Ctrl + C here to stop."
run uvicorn app.main:app --port "${PORT:-8000}" --log-level warning
