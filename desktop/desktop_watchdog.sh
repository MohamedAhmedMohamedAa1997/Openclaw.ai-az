#!/bin/bash
# Muse-Claw graphical desktop watchdog (runs every 5 min via cron).
# INSTALL-AWARE: while the desktop is still being installed (first install
# or a post-reboot reinstall), the desktop is EXPECTED down — the watchdog
# exits silently and never alerts, and never loop-restarts the supervisor.
# The install is signalled by the marker file
#   ~/workspace/android-app/desktop/.install-complete
# which setup_desktop.sh removes at start and touches only on success.
# Silent no-op when healthy. If the VNC server or websockify is down
# AFTER a completed install, restart the supervisor. Never prints any
# token or password.
set -u
DESK=~/workspace/android-app/desktop
LOG="$DESK/desktop-watchdog.log"
MARKER="$DESK/.install-complete"

sup_running() { pgrep -f "desktop_supervisor.s[h]" >/dev/null 2>&1; }
vnc_ok() { pgrep -f "Xtigervnc :1" >/dev/null 2>&1 && (exec 3<>/dev/tcp/127.0.0.1/5901) 2>/dev/null; }
ws_ok() { pgrep -f "websockify.*127.0.0.1:6080" >/dev/null 2>&1 && (exec 3<>/dev/tcp/127.0.0.1/6080) 2>/dev/null; }
bins_ok() { command -v vncserver >/dev/null 2>&1 && command -v websockify >/dev/null 2>&1 && command -v startxfce4 >/dev/null 2>&1 && command -v dbus-launch >/dev/null 2>&1; }
install_running() { pgrep -f "apt-get|dpkg --configure|setup_desktop.s[h]" >/dev/null 2>&1; }

# --- install in progress (or never installed): expected-down, stay silent ---
if [ ! -f "$MARKER" ] || ! bins_ok; then
  if install_running; then
    # An install is already running — do nothing, next tick re-checks.
    exit 0
  fi
  # No install running but the desktop is not installed (e.g. a VM reboot
  # wiped the apt packages): kick off the durable setup detached and
  # wait for the next tick. Never alert for this state.
  echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') desktop not installed — starting setup" >> "$LOG"
  nohup bash "$DESK/setup_desktop.sh" >> "$DESK/install.log" 2>&1 &
  exit 0
fi

if vnc_ok && ws_ok; then
  exit 0
fi
echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') desktop unhealthy (vnc/ws down) — restarting supervisor" >> "$LOG"
# Stop any half-dead supervisor, then start a fresh one.
pkill -f "desktop_supervisor.s[h]" 2>/dev/null || true
sleep 2
nohup "$DESK/desktop_supervisor.sh" start >> "$DESK/desktop-supervisor.log" 2>&1 &
# Verify recovery (one supervisor tick is 10 s).
sleep 15
if vnc_ok && ws_ok; then
  echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') desktop recovered" >> "$LOG"
  exit 0
fi
echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') desktop STILL down after restart" >> "$LOG"
# The desktop stopped and a plain restart did not bring it back — install
# the desktop files again right away (re-runnable: only missing packages
# are installed, xstartup/passwd rewritten, supervisor restarted).
if ! install_running; then
  echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') desktop down after restart — starting setup to reinstall" >> "$LOG"
  nohup bash "$DESK/setup_desktop.sh" >> "$DESK/install.log" 2>&1 &
fi
exit 1
