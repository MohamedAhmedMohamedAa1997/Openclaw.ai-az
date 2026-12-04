#!/bin/bash
# Relay client supervisor: keeps relay_client.py running; restarts on exit.
# Mirrors tunnel_supervisor.sh (flock, 5 s restart delay). Logs carry no
# secrets (the client logs method/path/status only, tickets redacted).
BASE="$HOME/workspace/android-app/relay"
LOG="$BASE/relay_supervisor.log"
CLIENT="$BASE/relay_client.py"

exec 9>"$BASE/.relay_supervisor.lock"
if ! flock -n 9; then
  echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') relay supervisor already running — exiting" >> "$LOG"
  exit 0
fi

echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') relay supervisor started" >> "$LOG"
while true; do
  echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') starting relay client" >> "$LOG"
  "$BASE/venv/bin/python" "$CLIENT" >> "$BASE/relay_client.log" 2>&1
  echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') relay client exited ($?) — restarting in 5s" >> "$LOG"
  sleep 5
done
