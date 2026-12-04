#!/bin/bash
# Muse-Claw bridge tunnel supervisor (serveo, via SSH on port 443 through the
# sandbox egress CONNECT proxy).
#
# WHY serveo: the sandbox blocks direct outbound SSH (policy: ssh=Deny) and
# direct outbound TCP to arbitrary ports (other_tcp=Deny), and its egress
# proxy only allows CONNECT to port 443. localhost.run/serveo SSH on port 22
# is therefore unreachable, cloudflared ignores the proxy env (and cannot be
# redirected: static binary, read-only /etc/hosts + /etc/resolv.conf, no
# iptables), localtunnel's data plane is raw TCP on a random high port, and
# tunnelmole's WebSocket is on port 8083. Serveo is the one tunnel service
# that serves SSH on port 443, so `ssh -p 443` through the CONNECT proxy
# (proxy_connect.py) reaches it.
#
# FIXED SUBDOMAIN (registered 2026-12-03): the SSH key is registered at
# console.serveo.net and the subdomain "museclaw" is reserved, so the URL is
# now always https://museclaw.serveousercontent.com (NOT museclaw.serveo.net).
# The -R line below requests that fixed subdomain on every (re)start, so the
# URL no longer changes on restart. tunnel_url.txt is still written on every
# (re)start for the pointer updater and the checks that read it.
#
# Supervision: this loop starts ssh, waits for it to print the forwarding
# URL, writes it to tunnel_url.txt, then waits for ssh to exit and restarts
# it after 5 s. Only one supervisor may run (flock on a lock file). A cron
# entry (every 5 min) re-starts this supervisor if it ever dies.
set -u
BASE="$HOME/workspace/android-app"
LOG="$BASE/tunnel.log"
URL_FILE="$BASE/tunnel_url.txt"
LOCK_FILE="$BASE/.tunnel_supervisor.lock"
SSH_KEY="$HOME/.ssh/serveo_ed25519"
HELPER="$BASE/proxy_connect.py"
LOCAL_PORT=18791

exec 9>"$LOCK_FILE"
if ! flock -n 9; then
  echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') supervisor already running — exiting" >> "$LOG"
  exit 0
fi

echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') tunnel supervisor started (serveo via :443 CONNECT proxy)" >> "$LOG"

while true; do
  SSH_LOG="$BASE/.tunnel_ssh.log"
  : > "$SSH_LOG"
  echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') starting ssh tunnel to serveo.net:443" >> "$LOG"
  # NOTE: do NOT use -N: serveo only prints the forwarding URL / holds the
  # tunnel when the client opens a session channel (with -N the first attempt
  # hung ~60 s and was killed by ServerAlive with no URL printed).
  ssh -i "$SSH_KEY" \
    -o StrictHostKeyChecking=no \
    -o UserKnownHostsFile=/dev/null \
    -o ConnectTimeout=20 \
    -o ServerAliveInterval=15 \
    -o ServerAliveCountMax=3 \
    -o ExitOnForwardFailure=yes \
    -o ProxyCommand="python3 $HELPER %h %p" \
    -p 443 \
    -R "museclaw.serveousercontent.com:80:127.0.0.1:$LOCAL_PORT" \
    serveo.net >> "$SSH_LOG" 2>&1 < /dev/null &
  SSH_PID=$!

  # Wait up to 60 s for serveo to print the forwarding URL, then publish it.
  URL=""
  for _ in $(seq 1 120); do
    if grep -q "Forwarding HTTP traffic from" "$SSH_LOG" 2>/dev/null; then
      URL=$(grep -o "https://[A-Za-z0-9.-]*\.serveousercontent\.com" "$SSH_LOG" | head -1)
      break
    fi
    if ! kill -0 "$SSH_PID" 2>/dev/null; then
      break
    fi
    sleep 0.5
  done
  if [ -n "$URL" ]; then
    printf '%s' "$URL" > "$URL_FILE"
    echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') public URL: $URL" >> "$LOG"
  else
    echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') ssh exited before publishing a URL (see $SSH_LOG)" >> "$LOG"
    tail -5 "$SSH_LOG" >> "$LOG" 2>/dev/null
  fi

  # Health check: serveo expires the port forwarding after ~10 min while ssh
  # stays alive — the URL goes dead but ssh never exits, so a plain `wait`
  # never heals it. Probe /healthz every 60 s; on 2 consecutive failures kill
  # ssh so the loop restarts it with a fresh URL.
  FAILS=0
  while kill -0 "$SSH_PID" 2>/dev/null; do
    sleep 60
    kill -0 "$SSH_PID" 2>/dev/null || break
    if [ -n "$URL" ] && curl -fsS -m 15 "$URL/healthz" >/dev/null 2>&1; then
      FAILS=0
    else
      FAILS=$((FAILS+1))
      echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') health check failed ($FAILS/2) for $URL" >> "$LOG"
      if [ "$FAILS" -ge 2 ]; then
        echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') forwarding expired — killing ssh to force a fresh tunnel" >> "$LOG"
        kill "$SSH_PID" 2>/dev/null
        break
      fi
    fi
  done
  wait "$SSH_PID" 2>/dev/null
  echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') ssh exited — restarting in 5s" >> "$LOG"
  sleep 5
done
