#!/bin/bash
# Muse-Claw Android bridge — supervisor.
# Keeps bridge.py alive: if it dies (crash, reboot of the process, OOM),
# this loop restarts it within ~10 s. Started once with nohup; the parent
# agent also adds a cron entry (every 5 min) that re-starts this supervisor
# if it ever stops, following the same pattern as the OpenClaw watchdog.
set -u
# Rollout durability (2026-12-02): the VM is recycled ~every 2h and wipes
# /usr/local/bin; the rollout binaries live permanently in ~/.local/bin, so
# put it first on PATH — the bridge this supervisor starts inherits it.
export PATH="$HOME/.local/bin:$PATH"
BASE="$HOME/workspace/android-app/bridge"
LOG="$BASE/bridge-supervisor.log"
while true; do
  # Bracket trick: a plain "bridge/bridge.py" pattern also matches any
  # shell whose command line merely mentions the path (e.g. an agent's
  # pgrep/kill command), so a tick landing on such a shell skips the
  # restart and revival stalls. [.] matches only the real process.
  if ! pgrep -f "bridge/bridge[.]py" >/dev/null 2>&1; then
    echo "$(date '+%Y-%m-%d %H:%M:%S %Z') bridge not running — starting" >> "$LOG"
    nohup python3 "$BASE/bridge.py" >> "$BASE/bridge.log" 2>&1 &
  fi
  sleep 10
done
