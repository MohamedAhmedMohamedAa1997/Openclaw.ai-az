#!/bin/bash
# Watchdog for the ngrok tunnel (Muse-Claw bridge).
# Run every 5 min from cron. Silent unless the tunnel stays down.
# Exits 0 silently when ngrok is not configured yet (no token file).
set -u
BASE="$HOME/workspace/android-app"
LOG="$BASE/ngrok.log"
URL_FILE="$BASE/ngrok_url.txt"
TOKEN_FILE="$BASE/ngrok/token.txt"

# Not configured yet: nothing to watch.
[ -s "$TOKEN_FILE" ] || exit 0

supervisor_running() {
  pgrep -f "ngrok_supervisor.s[h]" >/dev/null 2>&1
}

start_supervisor() {
  nohup "$BASE/ngrok_supervisor.sh" >> "$LOG" 2>&1 &
}

wait_healthy() {
  # Wait up to 60 s for the public URL to answer /healthz with {"ok": true}.
  for _ in $(seq 1 12); do
    if [ -f "$URL_FILE" ]; then
      URL=$(cat "$URL_FILE")
      if [ -n "$URL" ] && curl -s -m 15 "$URL/healthz" 2>/dev/null | grep -q '"ok": *true'; then
        return 0
      fi
    fi
    sleep 5
  done
  return 1
}

if ! supervisor_running; then
  echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') ngrok watchdog: supervisor not running — starting it" >> "$LOG"
  start_supervisor
  wait_healthy || echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') ngrok watchdog: tunnel still not healthy after supervisor start" >> "$LOG"
  exit 0
fi

# Supervisor alive: verify the public URL actually answers.
if [ -f "$URL_FILE" ]; then
  URL=$(cat "$URL_FILE")
  if [ -n "$URL" ] && curl -s -m 15 "$URL/healthz" 2>/dev/null | grep -q '"ok": *true'; then
    exit 0
  fi
fi

echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') ngrok watchdog: URL unhealthy — killing agent so the supervisor restarts it" >> "$LOG"
pkill -f "ngrok http 127.0.0.1:1879[1]" 2>/dev/null
wait_healthy || echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') ngrok watchdog: tunnel still not healthy after restart" >> "$LOG"
exit 0
