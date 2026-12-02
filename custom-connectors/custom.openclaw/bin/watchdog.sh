#!/bin/bash
# Muse-Claw watchdog — keeps the OpenRouter proxy + OpenClaw gateway up.
# Runs from cron every 5 minutes. Loopback only; starts only what is down.
# Logs: ~/.openclaw/watchdog.log
set -u
# Rollout durability (2026-12-02): the VM is recycled ~every 2h and wipes
# /usr/local/bin; the rollout binaries live permanently in ~/.local/bin, so
# put it first on PATH — every process this watchdog starts inherits it.
export PATH="$HOME/.local/bin:$PATH"
OPENCLAW_HOME="$HOME/.openclaw"
LOG="$OPENCLAW_HOME/watchdog.log"
PROXY_PY="$HOME/workspace/custom-connectors/custom.openclaw/bin/openrouter_proxy.py"
OPENCLAW_MJS="$HOME/workspace/custom-connectors/custom.openclaw/openclaw-app/package/openclaw.mjs"
NODE_BIN="$(command -v node)"
LOCK="$OPENCLAW_HOME/watchdog.lock"

mkdir -p "$OPENCLAW_HOME"

# Boot-event logging (2026-12-02, gateway-outage root-cause fix #3): if the
# system booted <5 min ago, log the boot time once per boot to watchdog.log,
# so the next ~2-hourly Class B event is classifiable in seconds. The marker
# is keyed by boot time (unique per boot); mkdir is atomic, so concurrent
# ticks can never log twice. Runs before the server-stopped exit so a boot is
# logged even while the server is stopped.
BOOT_KEY=$(uptime -s 2>/dev/null | tr ' :' '__')
BOOT_MARKER="$OPENCLAW_HOME/boot-logged-$BOOT_KEY"
UPTIME_SECS=$(awk '{print int($1)}' /proc/uptime 2>/dev/null || echo 999999)
UPTIME_SECS=${UPTIME_SECS:-999999}
if [ -n "$BOOT_KEY" ] && [ "$UPTIME_SECS" -lt 300 ] && mkdir "$BOOT_MARKER" 2>/dev/null; then
    # Drop markers from earlier boots so they never accumulate.
    find "$OPENCLAW_HOME" -maxdepth 1 -type d -name 'boot-logged-*' ! -name "boot-logged-$BOOT_KEY" -exec rm -rf {} + 2>/dev/null || true
    echo "$(date '+%Y-%m-%d %H:%M:%S %Z') boot detected: $(uptime -s) | $(who -b)" >> "$LOG"
fi
# Temp-root guard (2026-11-29): the gateway refuses to start when a temp
# ancestor is group/world-writable without the sticky bit, and the bit has
# twice been found missing at startup (10:22, 10:56 UTC) even though it was
# set during install. Re-assert it on every watchdog tick before starting
# anything, so a lost bit can never keep the gateway down.
chmod +t "$HOME" "$OPENCLAW_HOME" "$HOME/.cache" 2>/dev/null || true
exec 9>"$LOCK"
if ! flock -n 9; then exit 0; fi

# Server-control flag (2026-11-29): when the user stops the server from the
# control page, this file exists and the watchdog must NOT restart anything.
if [ -f "$HOME/workspace/custom-connectors/custom.openclaw/server-stopped" ]; then exit 0; fi

stamp() { date '+%Y-%m-%d %H:%M:%S %Z'; }

# --- proxy (127.0.0.1:18790) ---
# Per-component stop (VM screen): when stopped-proxy exists, do not revive it.
if [ ! -f "$OPENCLAW_HOME/stopped-proxy" ] && ! curl -fsS -m 5 -o /dev/null http://127.0.0.1:18790/health 2>/dev/null; then
    echo "$(stamp) proxy down — starting" >> "$LOG"
    # 9>&- : do NOT let the daemon inherit the watchdog lock fd. (Bug found
    # 2026-11-29: the proxy started 10:49 kept fd 9 open forever, so every
    # later watchdog tick failed flock -n silently and the gateway was never
    # restarted after it died 10:56 — watchdog log ends 10:51:52.)
    nohup python3 "$PROXY_PY" 9>&- >> "$OPENCLAW_HOME/proxy.log" 2>&1 &
    sleep 2
    if curl -fsS -m 5 -o /dev/null http://127.0.0.1:18790/health 2>/dev/null; then
        echo "$(stamp) proxy up" >> "$LOG"
    else
        echo "$(stamp) proxy FAILED to start" >> "$LOG"
    fi
fi

# --- gateway (127.0.0.1:18789) ---
# Per-component stop (VM screen): when stopped-gateway exists, do not
# revive it (the proxy section above still runs).
if [ -f "$OPENCLAW_HOME/stopped-gateway" ]; then exit 0; fi
# Any HTTP response (even 401) means the gateway is up; 000 means down.
# Boot grace (2026-11-29): the gateway takes ~73s to boot and its event loop
# can stall ~5.4s during startup, so a 5s curl timeout reads 000 on a HEALTHY
# booting gateway and the next tick starts a duplicate. Use a 15s timeout for
# the down-check, and skip the check while a boot started <180s ago is still
# in flight (marker removed once the gateway answers, or after the poll ends).
STARTING_FLAG="$OPENCLAW_HOME/gateway-starting"
if [ -f "$STARTING_FLAG" ] && [ $(( $(date +%s) - $(stat -c %Y "$STARTING_FLAG") )) -lt 180 ]; then
    exit 0
fi
code=$(curl -s -m 15 -o /dev/null -w '%{http_code}' http://127.0.0.1:18789/ 2>/dev/null) || code=000
if [ "$code" = "000" ]; then
    echo "$(stamp) gateway down — starting" >> "$LOG"
    touch "$STARTING_FLAG"
    export OPENCLAW_GATEWAY_TOKEN="$(cat "$OPENCLAW_HOME/.gateway-token")"
    # 9>&- : same lock-fd bug as the proxy — the gateway must not inherit it.
    # sherpa-onnx-tts skill (2026-12-01): local offline TTS runtime + model.
    export SHERPA_ONNX_RUNTIME_DIR=/home/hatch/workspace/sherpa-onnx/runtime
    export SHERPA_ONNX_MODEL_DIR=/home/hatch/workspace/sherpa-onnx/models
    nohup "$NODE_BIN" "$OPENCLAW_MJS" gateway run 9>&- >> "$OPENCLAW_HOME/gateway.log" 2>&1 &
    unset OPENCLAW_GATEWAY_TOKEN
    # First boot takes ~150s (bootstrap ~115s + agent activation); poll up to 200s.
    for _ in $(seq 1 40); do
        sleep 5
        code=$(curl -s -m 5 -o /dev/null -w '%{http_code}' http://127.0.0.1:18789/ 2>/dev/null) || code=000
        [ "$code" != "000" ] && break
    done
    rm -f "$STARTING_FLAG"
    if [ "$code" != "000" ]; then
        echo "$(stamp) gateway up (HTTP $code)" >> "$LOG"
    else
        echo "$(stamp) gateway FAILED to start" >> "$LOG"
    fi
fi
exit 0
