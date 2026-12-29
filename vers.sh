#!/usr/bin/env bash
set -e

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" >/dev/null 2>&1 && pwd)"
PYTHON="/home/sanchit/Projects/VersBot/.venv/bin/python"
APP="$DIR/vers_desktop.py"

export PYTHONPATH="$DIR:$PYTHONPATH"
export WEBKIT_DISABLE_DMABUF_RENDERER=1
export WEBKIT_DISABLE_COMPOSITING_MODE=1
unset GTK_MODULES
export GST_DEBUG=0

# Check if user requested browser mode or default desktop window
if [ "$1" = "--browser" ]; then
    xdg-open "http://127.0.0.1:5588"
    exit 0
fi

exec "$PYTHON" "$APP" "$@"
