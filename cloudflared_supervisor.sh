#!/bin/bash
# Muse-Claw Cloudflare named-tunnel supervisor (locally-managed tunnel
# "museclaw", c2ff8052-9c99-4b16-a837-5cc1c8b08f67 -> bridge 127.0.0.1:18791).
#
# CURRENT STATE (2026-11-29, verified): the tunnel EXISTS in the Cloudflare
# account, but cloudflared CANNOT connect from this VM. Root cause, found by
# direct testing: cloudflared's edge discovery needs the SRV record
# _v2-origintunneld._tcp.argotunnel.com (or _us-v2-... with --region us).
# The sandbox DNS resolver (198.19.0.1 / fd8b:4f84:7d32:99::1) REFUSES all
# SRV queries (verified: gmail XMPP SRV also empty, UDP and TCP). All other
# UDP sends from this VM fail (EPERM/timeout) except to that resolver, so no
# local DoH forwarder on 127.0.0.1:53 can work either (loopback UDP blocked).
# --dns-resolver-addrs does NOT feed edge discovery (proven: with the flag
# set, the lookup still went to the resolv.conf server). QUIC is impossible
# (UDP blocked), so the config forces protocol http2 over TCP (direct TCP to
# the edge on 443 works). The binary is static (no CGO), so use-vc and other
# libc resolver tricks do not apply.
# Fix options (parent decision): run cloudflared on a host whose resolver
# answers SRV (e.g. outside this sandbox), or get the sandbox resolver to
# answer SRV. Until then this supervisor keeps retrying with backoff and
# publishes the blocked state — it does NOT spin hot.
#
# Supervision: this loop runs cloudflared, records the outcome in
# cloudflared_state.json, and backs off 120 s after a fast (<60 s) failure.
# Only one supervisor may run (flock on a lock file). A cron entry (every
# 5 min, museclaw-cloudflared-watchdog) re-starts this supervisor if it dies.
# Serveo is untouched by this script.
set -u
BASE="$HOME/workspace/android-app"
LOG="$BASE/cloudflared.log"
STATE="$BASE/cloudflared_state.json"
LOCK_FILE="$BASE/.cloudflared_supervisor.lock"
CF="$BASE/cloudflared"
CONFIG="$HOME/.cloudflared/config.yml"
TUNNEL_ID="c2ff8052-9c99-4b16-a837-5cc1c8b08f67"
TUNNEL_ADDR="$TUNNEL_ID.cfargotunnel.com"

exec 9>"$LOCK_FILE"
if ! flock -n 9; then
  echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') cloudflared supervisor already running — exiting" >> "$LOG"
  exit 0
fi

write_state() {
  # $1=status $2=last_exit $3=last_error $4=last_start
  python3 - "$1" "$2" "$3" "$4" <<'PYEOF'
import json, sys, datetime
status, last_exit, last_error, last_start = sys.argv[1:5]
state = {
    "tunnel_id": "c2ff8052-9c99-4b16-a837-5cc1c8b08f67",
    "tunnel_address": "c2ff8052-9c99-4b16-a837-5cc1c8b08f67.cfargotunnel.com",
    "tunnel_name": "museclaw",
    "bridge": "http://127.0.0.1:18791",
    "status": status,
    "blocked_reason": "cloudflared edge discovery needs the SRV record _v2-origintunneld._tcp.argotunnel.com; the sandbox DNS resolver refuses all SRV queries and all other UDP DNS from this VM is blocked, so the connector cannot reach the Cloudflare edge from here",
    "last_start": last_start,
    "last_exit": last_exit,
    "last_error": last_error,
    "updated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
}
with open("/home/hatch/workspace/android-app/cloudflared_state.json", "w") as f:
    json.dump(state, f, indent=2)
PYEOF
}

echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') cloudflared supervisor started (tunnel $TUNNEL_ID, protocol http2)" >> "$LOG"
write_state "starting" "" "" "$(date -u '+%Y-%m-%dT%H:%M:%SZ')"

while true; do
  START_TS=$(date +%s)
  START_ISO=$(date -u '+%Y-%m-%dT%H:%M:%SZ')
  echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') starting cloudflared (tunnel $TUNNEL_ID)" >> "$LOG"
  # --no-autoupdate: never self-update mid-run. Log goes to the shared log file.
  "$CF" tunnel --config "$CONFIG" --no-autoupdate run >> "$LOG" 2>&1
  EXIT_CODE=$?
  END_TS=$(date +%s)
  RUNTIME=$((END_TS - START_TS))
  LAST_ERR=$(grep -E "ERR (edge discovery|Initiating shutdown)" "$LOG" | tail -1 | sed 's/^[0-9T:Z-]* *[A-Z]* *//' | head -c 300)
  echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') cloudflared exited code=$EXIT_CODE after ${RUNTIME}s" >> "$LOG"
  if [ "$RUNTIME" -ge 60 ]; then
    write_state "down" "$EXIT_CODE" "$LAST_ERR" "$START_ISO"
    sleep 5
  else
    # Fast failure (the DNS block): back off so we do not spin.
    write_state "blocked" "$EXIT_CODE" "$LAST_ERR" "$START_ISO"
    sleep 120
  fi
done
