#!/bin/bash
# Serveo auto-heal watchdog: the serveo edge returns 502 for minutes while
# the ssh process stays alive, so the supervisor (restart-on-exit only)
# never notices. This script probes the PUBLIC url's /healthz every minute;
# on 2 consecutive non-200s it kills the ssh tunnel by PID so the supervisor
# restarts it (usually with a fresh subdomain); the pointer updater then
# pushes the new URL and the app follows it. Silent on healthy runs.
# Env overrides (testing only): URL_OVERRIDE, DRY_RUN=1 (log what it would do).
set -u
APP_DIR="$HOME/workspace/android-app"
URL_FILE="$APP_DIR/tunnel_url.txt"
STATE_FILE="$APP_DIR/serveo_health_state"
LOG_FILE="$APP_DIR/tunnel.log"
FAIL_THRESHOLD=2
RESTART_COOLDOWN_S=180

log() { echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) [serveo-health] $*" >> "$LOG_FILE"; }

URL="${URL_OVERRIDE:-$(cat "$URL_FILE" 2>/dev/null | tr -d '[:space:]')}"
[ -n "$URL" ] || exit 0

CODE=$(curl -s -o /dev/null -w "%{http_code}" --max-time 10 "$URL/healthz" 2>/dev/null || echo "000")
if [ "$CODE" = "200" ]; then
  echo 0 > "$STATE_FILE"
  exit 0
fi

COUNT=$(cat "$STATE_FILE" 2>/dev/null || echo 0)
COUNT=$((COUNT + 1))
echo "$COUNT" > "$STATE_FILE"
log "healthz $CODE for $URL (fail $COUNT/$FAIL_THRESHOLD)"
[ "$COUNT" -lt "$FAIL_THRESHOLD" ] && exit 0

LAST_RESTART=$(stat -c %Y "$APP_DIR/.serveo-last-restart" 2>/dev/null || echo 0)
NOW=$(date +%s)
if [ $((NOW - LAST_RESTART)) -lt "$RESTART_COOLDOWN_S" ]; then
  log "restart skipped: cooldown ($((NOW - LAST_RESTART))s since last)"
  echo 0 > "$STATE_FILE"
  exit 0
fi

SSH_PID=$(pgrep -f "ssh.*serveo.net" | grep -v "$$" | head -1)
if [ -z "$SSH_PID" ]; then
  log "no ssh tunnel process found; supervisor should restart it"
  echo 0 > "$STATE_FILE"
  exit 0
fi
if [ "${DRY_RUN:-0}" = "1" ]; then
  log "DRY-RUN: would kill ssh $SSH_PID (healthz $CODE x$COUNT)"
  echo 0 > "$STATE_FILE"
  exit 0
fi
kill "$SSH_PID" 2>/dev/null
touch "$APP_DIR/.serveo-last-restart"
echo 0 > "$STATE_FILE"
log "killed ssh $SSH_PID after $COUNT consecutive healthz $CODE; supervisor restarting"
exit 0
