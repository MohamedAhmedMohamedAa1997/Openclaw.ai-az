#!/bin/bash
# Muse-Claw graphical desktop — durable setup (re-runnable).
# Installs the desktop stack if missing (apt state is wiped on VM reboot),
# generates the VNC password once (8 chars — the VNCAuth protocol limit),
# writes the VNC xstartup + password files, and starts the supervisor.
# The VNC password value is NEVER printed or logged.
#   plaintext (0600): ~/workspace/android-app/desktop/vnc_password.txt
#   vncpasswd file   : ~/.vnc/passwd (0600)
set -u
DESK=~/workspace/android-app/desktop
mkdir -p "$DESK" ~/.vnc ~/Desktop
# Install marker: removed at start, touched only on success — the watchdog
# treats a missing marker as "install in progress" and stays silent.
rm -f "$DESK/.install-complete"

need_install=0
for p in xfce4-session xfwm4 xfce4-panel xfdesktop4 xfconf thunar xfce4-terminal mousepad xfce4-appfinder xfce4-settings xfce4-notifyd gvfs libxfce4ui-utils novnc websockify xterm wmctrl x11-utils dbus-x11 adwaita-icon-theme python3-websocket tigervnc-tools tigervnc-standalone-server; do
  dpkg -s "$p" >/dev/null 2>&1 || need_install=1
done
if [ "$need_install" = 1 ]; then
  echo "installing desktop packages..."
  # Package lists are wiped on VM reboot, so refresh them first — without
  # this the install below fails with "Unable to locate package".
  DEBIAN_FRONTEND=noninteractive apt-get update >>"$DESK/install.log" 2>&1
  echo "apt-get update exit=$?"
  # Minimal set (132 pkgs, --no-install-recommends): the full `xfce4`
  # metapackage is 555 pkgs (xorg, bluez, cups, plymouth…) and takes over
  # an hour to fetch through the sandbox proxy. TigerVNC provides its own
  # X server, so xorg is not needed; gvfs is included explicitly because
  # Thunar needs it for trash. tigervnc-tools tigervnc-standalone-server provides vncpasswd — without
  # it vncserver starts with a random temp password instead of ours.
  DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends xfce4-session xfwm4 xfce4-panel xfdesktop4 xfconf thunar xfce4-terminal mousepad xfce4-appfinder xfce4-settings xfce4-notifyd gvfs libxfce4ui-utils novnc websockify xterm wmctrl x11-utils dbus-x11 adwaita-icon-theme python3-websocket tigervnc-tools tigervnc-standalone-server >>"$DESK/install.log" 2>&1
  echo "apt exit=$?"
fi

# VNC password: generate once, keep forever (0600). 8 chars: VNCAuth DES
# uses only the first 8 bytes of the password, so longer values would be
# silently truncated — generate exactly what the protocol uses.
if [ ! -s "$DESK/vnc_password.txt" ]; then
  python3 -c "import secrets,string; print(''.join(secrets.choice(string.ascii_letters+string.digits) for _ in range(8)))" > "$DESK/vnc_password.txt"
  chmod 600 "$DESK/vnc_password.txt"
  echo "VNC password generated (value not shown)"
fi
# vncpasswd-format file for TigerVNC (regenerated from the stored value).
printf '%s' "$(cat "$DESK/vnc_password.txt")" | vncpasswd -f > ~/.vnc/passwd
chmod 600 ~/.vnc/passwd

# xstartup: plain XFCE session; screen blanking/DPMS off (a VNC desktop
# must never go black on idle).
cat > ~/.vnc/xstartup <<'EOF'
#!/bin/sh
unset SESSION_MANAGER
unset DBUS_SESSION_BUS_ADDRESS
xset s off 2>/dev/null
xset -dpms 2>/dev/null
exec dbus-launch --exit-with-session startxfce4
EOF
chmod +x ~/.vnc/xstartup

# Start the supervisor detached (its start case runs a blocking keep-alive
# loop), wait until the VNC port answers, then mark the install complete
# so the watchdog starts treating the desktop as a live service.
nohup "$DESK/desktop_supervisor.sh" start >>"$DESK/desktop-supervisor.log" 2>&1 &
for _ in $(seq 1 30); do
  (exec 3<>/dev/tcp/127.0.0.1/5901) 2>/dev/null && break
  sleep 1
done
touch "$DESK/.install-complete"
echo "desktop setup done"
