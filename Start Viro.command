#!/bin/zsh
# Double-click to start Viro on a Mac. It starts the local server and opens the app in Chrome.
# Optional, for testing: VIRO_PORT (default 8791), SIHL_HOME (data folder), VIRO_PYTHON, VIRO_OPEN=0.
set -eu
cd "${0:A:h}"
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
DATA="${SIHL_HOME:-$HOME/Library/Application Support/SihlRide}"
PORT="${VIRO_PORT:-8791}"
URL="http://localhost:$PORT/"
python_bin="${VIRO_PYTHON:-$(command -v python3.13 || command -v python3 || true)}"
need_python() {
  echo
  echo "Viro needs Python 3.9 or newer, and this Mac does not have it yet."
  echo
  echo "  If macOS just offered to install the \"command line developer tools\", click Install,"
  echo "  wait for it to finish, then double-click Start Viro again."
  echo
  echo "  Or install Python from https://www.python.org/downloads/macos/ and try again."
  echo
  exit 1
}
[[ -n "$python_bin" ]] || need_python
# On a Mac without developer tools, /usr/bin/python3 only offers to install them and fails.
"$python_bin" -c 'import sys, sqlite3, zoneinfo; zoneinfo.ZoneInfo("Europe/Zurich"); sys.exit(sys.version_info < (3, 9))' \
  >/dev/null 2>&1 || need_python
args=(--port "$PORT")
if [[ -f "$DATA/private.json" ]]; then args+=(--config "$DATA/private.json"); fi
is_running() { curl --silent --max-time 2 --fail "http://127.0.0.1:$PORT/api/health" | grep -q 'Viro'; }
if ! is_running; then
  mkdir -p -m 700 "$DATA"
  SIHL_HOME="$DATA" "$python_bin" bridge/server.py "${args[@]}" >>"$DATA/server.log" 2>&1 &
  server_pid=$!
  for t in {1..50}; do if is_running; then break; fi; sleep 0.2; done
  if ! is_running; then
    echo "Viro could not start. Another program may be using port $PORT."
    echo "Details are in: $DATA/server.log"
    exit 1
  fi
fi
if [[ "${VIRO_OPEN:-1}" != 0 ]]; then
  if [[ -d '/Applications/Google Chrome.app' ]]; then
    open -a 'Google Chrome' "$URL"
  elif [[ -d '/Applications/Microsoft Edge.app' ]]; then
    open -a 'Microsoft Edge' "$URL"
  else
    echo "Viro needs Google Chrome or Microsoft Edge to talk to your trainer. Safari cannot."
    open "$URL"
  fi
fi
if [[ -n "${server_pid:-}" ]]; then
  echo "Viro is running at $URL"
  echo 'Keep this window open while you ride. Close it to stop Viro.'
  if ! "$python_bin" tools/landscapes.py --check >/dev/null 2>&1; then
    echo
    echo 'Viro now fetches the landscapes of the courses. That happens once and takes a few minutes.'
    echo 'You can ride meanwhile, through drawn scenery.'
    "$python_bin" tools/landscapes.py || echo 'That did not work. Viro tries again when you next start it.'
  fi
  wait "$server_pid"
else
  echo "Viro was already running at $URL"
fi
