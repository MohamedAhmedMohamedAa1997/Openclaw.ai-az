#!/bin/bash
# Muse-Claw cloudflared watchdog (runs every 5 min via cron
# museclaw-cloudflared-watchdog). Re-starts the cloudflared supervisor if it
# died. Never touches serveo, the gateway, or the proxy. Silent unless it had
# to restart the supervisor.
set -u
BASE="$HOME/workspace/android-app"
SUP="$BASE/cloudflared_supervisor.sh"
LOG="$BASE/cloudflared.log"
if pgrep -f "cloudflared_supervisor.sh" >/dev/null 2>&1; then
  exit 0
fi
echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') cloudflared watchdog: supervisor not running — restarting" >> "$LOG"
chmod +x "$SUP"
setsid nohup "$SUP" >> "$LOG" 2>&1 < /dev/null &
exit 0
