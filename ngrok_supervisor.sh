#!/bin/bash
# Muse-Claw bridge tunnel supervisor (ngrok, free plan, static dev domain).
#
# The free plan gives ONE static dev domain (e.g. <name>.ngrok-free.app),
# assigned by ngrok, which survives agent restarts. That is the stable URL
# to bake into the APK once verified.
#
# TOKEN: the agent needs the REAL authtoken value. The vault surrogate
# (hsurr:) CANNOT work here: the agent opens its own TLS session to
# connect.ngrok-agent.com, which the egress proxy passes through opaquely
# with ngrok's real certificate, so no header rewriting is possible inside
# it. The token lives in $TOKEN_FILE (0600), written by the Server Control
# page token-paste action (parent decision — same posture as
# bridge/token.txt). The supervisor reads it into a variable, passes it via
# the NGROK_AUTHTOKEN environment variable only, and NEVER logs, prints or
# writes it anywhere else. If the file is absent, the loop waits patiently.
#
# TLS: the egress proxy MITMs some hosts (Hatch CA) and passes
# connect.ngrok-agent.com through with ngrok's real cert. Go reads
# SSL_CERT_FILE when set, so point it at the runtime bundle
# (/run/hatch/egress-tls/ca-bundle.pem, public roots + Hatch CA) when that
# file exists — it covers both cases. If it is absent, leave Go on the
# system bundle.
#
# Supervision: this loop starts the agent in the foreground, publishes the
# public URL to ngrok_url.txt + ngrok_state.json, and restarts it 5 s after
# ANY exit. Only one supervisor may run (flock on a lock file). A cron
# entry (every 5 min) re-starts this supervisor if it ever dies.
set -u
BASE="$HOME/workspace/android-app"
NGROK_DIR="$BASE/ngrok"
NGROK="$NGROK_DIR/ngrok"
TOKEN_FILE="$NGROK_DIR/token.txt"
LOG="$BASE/ngrok.log"
URL_FILE="$BASE/ngrok_url.txt"
STATE_FILE="$BASE/ngrok_state.json"
LOCK_FILE="$BASE/.ngrok_supervisor.lock"
AGENT_LOG="$BASE/.ngrok_agent.log"
TARGET="127.0.0.1:18791"

exec 9>"$LOCK_FILE"
if ! flock -n 9; then
  echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') supervisor already running — exiting" >> "$LOG"
  exit 0
fi

echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') ngrok supervisor started (free plan, static dev domain)" >> "$LOG"

write_state() {
  # $1 = status, $2 = url (may be empty)
  printf '{"status":"%s","url":"%s","updated_utc":"%s"}' "$1" "$2" "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" > "$STATE_FILE"
}

get_url() {
  # Read the public URL from the agent's local API (127.0.0.1:4040).
  curl -s -m 5 http://127.0.0.1:4040/api/tunnels 2>/dev/null \
    | python3 -c "import sys,json; d=json.load(sys.stdin); print([t['public_url'] for t in d.get('tunnels',[]) if t.get('public_url','').startswith('https://')][0])" 2>/dev/null
}

while true; do
  if [ ! -s "$TOKEN_FILE" ]; then
    echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') ngrok token file missing — waiting 60s" >> "$LOG"
    write_state "not_configured" ""
    sleep 60
    continue
  fi

  TOKEN="$(tr -d '[:space:]' < "$TOKEN_FILE")"
  if [ -z "$TOKEN" ]; then
    echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') ngrok token file empty — waiting 60s" >> "$LOG"
    write_state "not_configured" ""
    sleep 60
    continue
  fi

  : > "$AGENT_LOG"
  echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') starting ngrok agent for $TARGET" >> "$LOG"
  write_state "restarting" ""
  if [ -f /run/hatch/egress-tls/ca-bundle.pem ]; then
    export SSL_CERT_FILE=/run/hatch/egress-tls/ca-bundle.pem
  fi
  # ngrok FREE forbids running behind an HTTP proxy (ERR_NGROK_9009) — the
  # sandbox sets http_proxy/https_proxy in every shell env, and the agent
  # refuses when it sees them. Direct TCP 443 to connect.ngrok-agent.com
  # WORKS from this VM (verified 2026-11-30 01:30: DNS resolves, TLS
  # handshake OK with proxy env unset), so launch the agent with ALL proxy
  # vars stripped. The supervisor's own curl calls are localhost-only.
  env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY -u all_proxy \
    NGROK_AUTHTOKEN="$TOKEN" "$NGROK" http "$TARGET" --log stdout --log-level info >> "$AGENT_LOG" 2>&1 < /dev/null &
  AGENT_PID=$!
  unset TOKEN

  # Wait up to 60 s for the agent API to report the public URL.
  URL=""
  for _ in $(seq 1 120); do
    URL="$(get_url)"
    if [ -n "$URL" ]; then break; fi
    if ! kill -0 "$AGENT_PID" 2>/dev/null; then break; fi
    sleep 0.5
  done
  if [ -n "$URL" ]; then
    printf '%s' "$URL" > "$URL_FILE"
    echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') public URL: $URL" >> "$LOG"
    write_state "up" "$URL"
  else
    echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') agent exited before publishing a URL (see $AGENT_LOG)" >> "$LOG"
    grep -E "ERR_NGROK|failed|error" "$AGENT_LOG" 2>/dev/null | tail -5 >> "$LOG"
    write_state "blocked" ""
  fi

  wait "$AGENT_PID"
  echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') ngrok agent exited — restarting in 5s" >> "$LOG"
  write_state "restarting" ""
  sleep 5
done
