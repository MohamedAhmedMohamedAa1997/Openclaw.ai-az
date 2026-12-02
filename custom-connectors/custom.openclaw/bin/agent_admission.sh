#!/bin/bash
# Staged agent admission — hourly batcher (2026-12-02, revised).
# Re-admits OpenClaw agents in batches until the full 214-agent roster is
# back in the gateway config. NEVER deletes agents.
#
# MECHANISM (proven 2026-12-02, two clobber lessons):
#  - NEVER hand-edit ~/.openclaw/openclaw.json: the gateway's config recovery
#    clobbers external edits (fingerprint mismatch) and restores its journal
#    version (9 entries). `openclaw config patch/set` while the gateway is
#    STOPPED also gets clobbered on next boot (patch does not update the
#    journal). Live patch/set of agents.entries while RUNNING is refused
#    (ownership).
#  - ONLY `openclaw agents add` (offline, gateway stopped) updates the config
#    AND the journal consistently: verified 17:49 UTC — the added agent
#    survived the next boot, no new clobber file.
#  - Fidelity note: `agents add` re-creates the entry minimally (primary
#    model only, plain identity, no subagents). Agent state (workspace, agent
#    dir, SQLite DB, skills) is adopted intact. Per-agent model fallbacks
#    fall back to agents.defaults; identities can be restored later with
#    `agents set-identity`. Main agent (with its allowAgents) was never
#    removed, so the team routing is untouched.
#  - NO agent testing: verification is system-level only (config entry count,
#    gateway healthz + RSS, bridge /api/status channel flags). Never invoke,
#    sweep or probe individual agents.
#
# FLOW per run:
#  1. flock; read state (pending list). Exit 0 if none pending.
#  2. Size the batch from last measured RSS (ceiling 3200 MB, ~14 MB/agent,
#     cap MAX_BATCH/hour; TARGET env overrides for a manual catch-up run).
#  3. Stop the gateway via the server-control executor.
#  4. `agents add` each agent in the batch (offline), updating state after
#     each success so a partial run resumes cleanly.
#  5. Start the gateway via the executor; wait for healthz (up to ~4 min).
#  6. Verify system-level: config count, healthz, RSS; log one line.
# Usage: agent_admission.sh [TARGET_COUNT]  (TARGET_COUNT = admit up to this
# total, e.g. 60 for the initial catch-up; omit for hourly RSS-sized batches)
set -u
HID="$HOME/workspace/goals/muse-claw-server-control-access/hidden_files"
CFG="$HOME/.openclaw/openclaw.json"
ROSTER="$HID/agent-roster-full.json"
STATE="$HID/agent-admission-state.json"
LOG="$HID/agent-admission.log"
LOCK="$HID/agent-admission.lock"
RSS_CEILING_MB=3200
PER_AGENT_MB=14
MAX_BATCH=30
CONN="$HOME/workspace/custom-connectors/custom.openclaw"
EXEC="$CONN/bin/server_control_executor.sh"
CMD_FILE="$CONN/server-command.txt"
CLI="$CONN/openclaw-app/package/openclaw.mjs"
TARGET="${1:-}"

stamp() { date -u '+%Y-%m-%d %H:%M:%S UTC'; }
log() { echo "$(stamp) $*" >> "$LOG"; }

exec 9>"$LOCK" || exit 1
if ! flock -n 9; then log "already running — skipping"; exit 0; fi

[ -f "$ROSTER" ] || { log "ERROR: roster file missing"; exit 1; }
[ -f "$STATE" ] || { log "ERROR: state file missing"; exit 1; }

# --- decide batch (python: reads state, sizes from last RSS, writes batch list) ---
python3 - "$ROSTER" "$STATE" "$LOG" "$RSS_CEILING_MB" "$PER_AGENT_MB" "$MAX_BATCH" "$TARGET" << 'PYEOF'
import json, sys
roster_path, state_path, log_path, ceiling, per_agent, max_batch, target = sys.argv[1:8]
ceiling, per_agent, max_batch = int(ceiling), int(per_agent), int(max_batch)
def stamp():
    import time
    return time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime())
def log(msg):
    with open(log_path, 'a') as f:
        f.write(f"{stamp()} {msg}\n")
with open(roster_path) as f:
    roster = json.load(f)
with open(state_path) as f:
    state = json.load(f)
pending = state.get('pending', [])
admitted = state.get('admitted', [])
if not pending:
    log("all 214 agents admitted — verify only")
    open('/tmp/admission_batch.json', 'w').write('[]')
    sys.exit(0)
if target:
    want = int(target) - len(admitted)
    n = max(0, min(len(pending), want))
else:
    last_rss = state.get('last_rss_mb') or 2200
    headroom = ceiling - last_rss
    n = max(0, min(max_batch, len(pending), headroom // per_agent))
if n <= 0:
    log(f"batch size 0 (admitted={len(admitted)} pending={len(pending)} last_rss={state.get('last_rss_mb')}) — skipping")
    open('/tmp/admission_batch.json', 'w').write('[]')
    sys.exit(0)
batch = pending[:n]
with open('/tmp/admission_batch.json', 'w') as f:
    json.dump(batch, f)
log(f"batch planned: {len(batch)} agents (admitted={len(admitted)} -> {len(admitted)+len(batch)}, pending after={len(pending)-len(batch)})")
PYEOF

BATCH_JSON=$(cat /tmp/admission_batch.json 2>/dev/null || echo '[]')
[ "$BATCH_JSON" = "[]" ] && { log "run done (nothing to admit)"; exit 0; }

# --- stop the gateway via the executor (if running) ---
if pgrep -f "openclaw-gatewa[y]" >/dev/null 2>&1; then
  log "stopping gateway via executor for offline adds"
  printf 'stop-gateway\n' > "$CMD_FILE"
  bash "$EXEC" >/dev/null 2>&1
  for _ in $(seq 1 12); do
    sleep 5
    pgrep -f "openclaw-gatewa[y]" >/dev/null 2>&1 || break
  done
  if pgrep -f "openclaw-gatewa[y]" >/dev/null 2>&1; then
    log "ERROR: gateway still running after stop — aborting (no adds)"
    exit 1
  fi
fi

# --- add the batch offline, one agent at a time; state after each success ---
python3 - "$ROSTER" "$STATE" "$LOG" << 'PYEOF'
import json, subprocess, sys, time
roster_path, state_path, log_path = sys.argv[1:4]
def stamp():
    return time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime())
def log(msg):
    with open(log_path, 'a') as f:
        f.write(f"{stamp()} {msg}\n")
with open(roster_path) as f:
    roster = json.load(f)
with open(state_path) as f:
    state = json.load(f)
with open('/tmp/admission_batch.json') as f:
    batch = json.load(f)
CLI = '/home/hatch/workspace/custom-connectors/custom.openclaw/openclaw-app/package/openclaw.mjs'
added, failed = [], []
for aid in batch:
    e = roster['entries'][aid]
    model = (e.get('model') or {}).get('primary', '')
    cmd = ['node', CLI, 'agents', 'add', aid,
           '--agent-dir', e['agentDir'],
           '--workspace', e['workspace'],
           '--model', model,
           '--non-interactive', '--json']
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        ok = '"agentId"' in r.stdout and aid in r.stdout
    except Exception as ex:
        r = None
        ok = False
        log(f"add {aid}: EXCEPTION {ex}")
    if ok:
        added.append(aid)
        state['admitted'] = state.get('admitted', []) + [aid]
        state['pending'] = [p for p in state.get('pending', []) if p != aid]
        state['updated_utc'] = time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime())
        with open(state_path, 'w') as f:
            json.dump(state, f, indent=1)
    else:
        failed.append(aid)
        out = (r.stdout + r.stderr)[:300] if r else ''
        log(f"add {aid}: FAILED {out}")
        break  # stop on first failure; state already saved for the rest
log(f"offline adds: {len(added)} ok, {len(failed)} failed (admitted={len(state['admitted'])}/214 pending={len(state['pending'])})")
with open('/tmp/admission_added.json', 'w') as f:
    json.dump(added, f)
PYEOF

# --- start the gateway via the executor (always, even if adds failed) ---
log "starting gateway via executor"
printf 'start-gateway\n' > "$CMD_FILE"
bash "$EXEC" >/dev/null 2>&1
UP=0
for _ in $(seq 1 48); do
  sleep 5
  if curl -fsS -m 5 -o /dev/null http://127.0.0.1:18789/healthz 2>/dev/null; then UP=1; break; fi
done
if [ "$UP" = "1" ]; then
  GPID=$(pgrep -f "openclaw-gatewa[y]" | head -1)
  RSS_KB=$(ps -o rss= -p "$GPID" 2>/dev/null | tr -d ' ')
  RSS_MB=$(( ${RSS_KB:-0} / 1024 ))
  CNT=$(python3 -c "import json; print(len(json.load(open('$CFG'))['agents']['entries']))" 2>/dev/null)
  python3 - "$STATE" "$RSS_MB" << 'PYEOF'
import json, sys
state_path, rss = sys.argv[1], int(sys.argv[2])
with open(state_path) as f:
    state = json.load(f)
state['last_rss_mb'] = rss
with open(state_path, 'w') as f:
    json.dump(state, f, indent=1)
PYEOF
  log "gateway up (healthz 200); config entries=$CNT; RSS=${RSS_MB} MB"
else
  log "ERROR: gateway did not come up after start — needs manual check"
  exit 1
fi
log "run done"
exit 0
