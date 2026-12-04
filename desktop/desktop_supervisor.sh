#!/bin/bash
# Muse-Claw graphical desktop supervisor.
# Keeps the VNC server (:1, XFCE, loopback-only) and websockify (loopback
# WS->VNC proxy) running; restarts either if it dies. The VNC port and the
# websockify port are NEVER exposed publicly — the bridge is the only
# public surface (token-authenticated), and it proxies to websockify.
# Usage: desktop_supervisor.sh start|stop|status
set -u
DESK=~/workspace/android-app/desktop
LOG="$DESK/desktop-supervisor.log"
GEOM="1280x800"
export HOME="${HOME:-/home/hatch}"

log() { echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') $*" >> "$LOG"; }

vnc_running() { pgrep -f "Xtigervnc :1" >/dev/null 2>&1; }
ws_running() { pgrep -f "websockify.*127.0.0.1:6080" >/dev/null 2>&1; }

start_vnc() {
  vnc_running && return 0
  # A stale X lock / socket from a crashed run blocks a fresh start.
  rm -f /tmp/.X1-lock /tmp/.X11-unix/X1
  vncserver :1 -geometry "$GEOM" -depth 24 -localhost yes -SecurityTypes VncAuth >>"$LOG" 2>&1
  for _ in $(seq 1 20); do vnc_running && return 0; sleep 1; done
  log "VNC failed to start"
  return 1
}

start_ws() {
  ws_running && return 0
  nohup websockify --log-file="$DESK/websockify.log" 127.0.0.1:6080 127.0.0.1:5901 >>"$LOG" 2>&1 &
  for _ in $(seq 1 10); do ws_running && return 0; sleep 1; done
  log "websockify failed to start"
  return 1
}

case "${1:-start}" in
  start)
    mkdir -p "$DESK"
    # Install-aware: if the desktop binaries are missing (install still
    # running, or a VM reboot wiped apt), do NOT loop-restart — exit and
    # let setup_desktop.sh (via the watchdog) install first.
    if ! command -v vncserver >/dev/null 2>&1 || ! command -v websockify >/dev/null 2>&1 || ! command -v dbus-launch >/dev/null 2>&1; then
      log "desktop binaries missing — not starting (install in progress?)"
      exit 1
    fi
    start_vnc; start_ws
    # Supervisor loop: keep both alive (same pattern as the other
    # supervisors — the watchdog cron restarts THIS script if it dies).
    while true; do
      vnc_running || { log "VNC died — restarting"; start_vnc; }
      ws_running || { log "websockify died — restarting"; start_ws; }
      sleep 10
    done
    ;;
  stop)
    pkill -f "websockify.*127.0.0.1:6080" 2>/dev/null || true
    vncserver -kill :1 >>"$LOG" 2>&1 || true
    pkill -f "desktop_supervisor.s[h]" 2>/dev/null || true
    ;;
  status)
    vnc_running && echo "vnc: running" || echo "vnc: stopped"
    ws_running && echo "websockify: running" || echo "websockify: stopped"
    ;;
esac
