#!/bin/bash
# Muse-Claw bridge tunnel supervisor (zrok, reserved share).
#
# The share is RESERVED: the name `museclaw` in the `public` namespace gives
# the stable URL https://museclaw.share.zrok.io, which survives restarts.
# (Create it once after enabling: `zrok2 create name museclaw`.)
#
# Supervision: this loop starts the share in the foreground, publishes the
# frontend URL to zrok_url.txt + zrok_state.json, and restarts it 5 s after
# ANY exit — no manual step, the share must never stop. Only one supervisor
# may run (flock on a lock file). A cron entry (every 5 min) re-starts this
# supervisor if it ever dies. If ~/.zrok is not enabled yet, the loop waits
# patiently instead of spinning.
set -u
BASE="$HOME/workspace/android-app"
LOG="$BASE/zrok.log"
URL_FILE="$BASE/zrok_url.txt"
STATE_FILE="$BASE/zrok_state.json"
LOCK_FILE="$BASE/.zrok_supervisor.lock"
ZROK="$BASE/zrok/zrok2"
TARGET="http://127.0.0.1:18791"
SHARE_LOG="$BASE/.zrok_share.log"

exec 9>"$LOCK_FILE"
if ! flock -n 9; then
  echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') supervisor already running — exiting" >> "$LOG"
  exit 0
fi

echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') zrok supervisor started (reserved share museclaw)" >> "$LOG"

write_state() {
  # $1 = status, $2 = url (may be empty)
  printf '{"status":"%s","url":"%s","updated_utc":"%s"}' "$1" "$2" "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" > "$STATE_FILE"
}

while true; do
  if [ ! -d "$HOME/.zrok2" ] && [ ! -d "$HOME/.zrok" ]; then
    echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') ~/.zrok2 not enabled yet — waiting 60s" >> "$LOG"
    write_state "not_configured" ""
    sleep 60
    continue
  fi

  : > "$SHARE_LOG"
  echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') starting zrok share public $TARGET -n public:museclaw" >> "$LOG"
  write_state "restarting" ""
  "$ZROK" share public "$TARGET" --headless -n public:museclaw >> "$SHARE_LOG" 2>&1 < /dev/null &
  SHARE_PID=$!

  # Wait up to 60 s for the share to print its frontend URL, then publish it.
  URL=""
  for _ in $(seq 1 120); do
    if grep -q "share\.zrok\.io" "$SHARE_LOG" 2>/dev/null; then
      URL=$(grep -o "https://[A-Za-z0-9.-]*\.share\.zrok\.io" "$SHARE_LOG" | head -1)
      break
    fi
    if ! kill -0 "$SHARE_PID" 2>/dev/null; then
      break
    fi
    sleep 0.5
  done
  if [ -n "$URL" ]; then
    printf '%s' "$URL" > "$URL_FILE"
    echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') public URL: $URL" >> "$LOG"
    write_state "up" "$URL"
  else
    echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') share exited before publishing a URL (see $SHARE_LOG)" >> "$LOG"
    tail -5 "$SHARE_LOG" >> "$LOG" 2>/dev/null
    write_state "blocked" ""
  fi

  wait "$SHARE_PID"
  echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') zrok share exited — restarting in 5s" >> "$LOG"
  write_state "restarting" ""
  sleep 5
done
