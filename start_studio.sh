#!/bin/bash
# Launch the existing WriteHERE UI and API on loopback without reinstalling the research stack.
set -euo pipefail
cd "$(dirname "$0")"
if [[ ! -x venv/bin/python ]]; then
  python3 -m venv venv
fi
if ! venv/bin/python -c 'import flask, flask_cors, flask_socketio' 2>/dev/null; then
  venv/bin/python -m pip install -r backend/requirements.txt
fi
if [[ ! -x frontend/node_modules/.bin/react-scripts ]]; then
  (cd frontend && npm ci)
fi
api_port="${REACT_APP_BACKEND_PORT:-5001}"
web_port="${PORT:-3000}"
venv/bin/python - "$api_port" "$web_port" <<'PY'
import socket, sys
for port in sys.argv[1:]:
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", int(port)))
        except OSError:
            sys.exit(f"端口 {port} 正在使用，请检查是否已经启动，或通过 REACT_APP_BACKEND_PORT 和 PORT 更改。")
PY
venv/bin/python backend/server.py --local --port "$api_port" &
backend_pid=$!
trap 'kill "$backend_pid" 2>/dev/null || true' EXIT
sleep 1
kill -0 "$backend_pid"
echo "WriteHERE 长篇工坊  http://127.0.0.1:$web_port/studio"
cd frontend
BROWSER=none HOST=127.0.0.1 PORT="$web_port" REACT_APP_BACKEND_PORT="$api_port" npm start
