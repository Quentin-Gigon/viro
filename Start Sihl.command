#!/bin/zsh
set -eu
cd "${0:A:h}"
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
DATA="$HOME/Library/Application Support/SihlRide"
python_bin="$(command -v python3.13 || command -v python3)"
args=()
if [[ -f "$DATA/private.json" ]]; then args=(--config "$DATA/private.json"); fi
is_running() { curl --silent --max-time 2 --fail http://127.0.0.1:8791/api/health | grep -q 'Sihl Ride'; }
if ! is_running; then
  mkdir -p -m 700 "$DATA"
  "$python_bin" bridge/server.py "${args[@]}" >>"$DATA/server.log" 2>&1 &
  server_pid=$!
  for t in {1..30}; do if is_running; then break; fi; sleep 0.2; done
  if ! is_running; then echo "Could not open Sihl Ride. See $DATA/server.log"; exit 1; fi
fi
if [[ -d '/Applications/Google Chrome.app' ]]; then
  open -a 'Google Chrome' 'http://localhost:8791/'
else
  open 'http://localhost:8791/'
fi
if [[ -n "${server_pid:-}" ]]; then echo 'Sihl Ride is ready. Close this window to stop.'; wait "$server_pid"; fi
