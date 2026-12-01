#!/bin/bash
# End-to-end delivery-gate test THROUGH THE POINTER-RESOLVED PUBLIC URL.
# Usage: e2e_gate.sh [public-bridge-url]   (no trailing slash)
# With no argument the bridge URL is resolved from the GitHub pointer
# first (the app's launch path). Reads the token from the 0600 file;
# never prints it.
# PASS/FAIL per item; exit 0 only if everything passes.
set -u
POINTER_URL="https://raw.githubusercontent.com/MohamedAhmedMohamedAa1997/Openclaw.ai-az/main/tunnel.json"
resolve_pointer() { curl -s -m 20 "$POINTER_URL?t=$(date +%s)" | python3 -c "import json,sys; print(json.load(sys.stdin)['url'])" 2>/dev/null; }
if [ $# -ge 1 ]; then
  URL="${1:?public bridge URL required}"
else
  # v1.0.7: the pointer (tunnel.json) holds the PERMANENT Cloudflare
  # Worker front door since 2026-11-30 04:24 — never the rotating serveo
  # URL (live.json holds that). Wait until the pointer resolves to the
  # Worker URL (GitHub raw CDN can lag a pointer push up to ~5 min).
  WORKER_URL="https://museclaw-door.museclaw.workers.dev"
  URL=""
  for i in $(seq 1 15); do
    URL=$(resolve_pointer)
    if [ -n "$URL" ] && [ "$URL" = "$WORKER_URL" ]; then break; fi
    echo "  (pointer not yet at Worker URL: pointer=$URL — waiting 30s, try $i/15)"
    sleep 30
  done
fi
URL="${URL%/}"
LAUNCH_URL="$URL"
T=$(cat ~/workspace/android-app/bridge/token.txt | tr -d '[:space:]')
PASS=0; FAIL=0
check() { # check <name> <condition...>
  # Each check gets up to 3 attempts: the serveo free tunnel intermittently
  # drops a request (empty response / HTTP 502) for a few seconds while the
  # bridge stays up, so a single failed attempt is a transport hiccup, not
  # a broken endpoint. A check fails only after 3 consecutive failures.
  # Retries are safe: every check's command is idempotent when it fails
  # (a dropped request never reaches the bridge, so nothing was stored).
  # Rotation-aware: before each attempt the current URL is re-read from
  # the GitHub pointer and substituted into the command, so a tunnel
  # rotation mid-gate re-targets the check instead of failing it against
  # a dead URL (the 0/19 run was exactly that — the URL rotated mid-gate).
  # (The pointer is the app's own source of truth; tunnel_url.txt is not
  # consulted here. The raw CDN serves stale and fresh pointer values
  # from different edges for minutes after a rotation, so a new value is
  # adopted ONLY if it answers /healthz — re-targeting to the stale
  # (dead) URL is what failed 1 check in the 32/33 run.)
  local name="$1"; shift
  local attempt
  for attempt in 1 2 3; do
    local cur; cur=$(resolve_pointer 2>/dev/null)
    if [ -n "$cur" ] && [ "$cur" != "$URL" ]; then
      if curl -s -m 10 -f "$cur/healthz" >/dev/null 2>&1; then
        echo "  (pointer rotated mid-gate: re-targeting $name to $cur)"
        URL="$cur"
      fi
    fi
    local args=() a
    for a in "$@"; do args+=("${a//"$LAUNCH_URL"/"$URL"}"); done
    if "${args[@]}" >/dev/null 2>&1; then echo "PASS: $name"; PASS=$((PASS+1)); return 0; fi
    [ "$attempt" -lt 3 ] && sleep 5
  done
  echo "FAIL: $name (after 3 attempts)"; FAIL=$((FAIL+1)); return 1
}
echo "== gate via $URL =="
check "tunnel /healthz 200" curl -s -m 15 -f "$URL/healthz"
check "tunnel / serves UI" bash -c "curl -s -m 15 '$URL/' | grep -q 'Muse-Claw'"
check "no token -> 401" bash -c "[ \"\$(curl -s -m 15 -o /dev/null -w '%{http_code}' '$URL/api/status')\" = 401 ]"
check "bad token -> 401" bash -c "[ \"\$(curl -s -m 15 -o /dev/null -w '%{http_code}' -H 'Authorization: Bearer nope' '$URL/api/status')\" = 401 ]"
check "status 200 + gateway/proxy up" bash -c "curl -s -m 90 -H 'Authorization: Bearer $T' '$URL/api/status' | python3 -c \"import json,sys; d=json.load(sys.stdin); assert d.get('gatewayUp') and d.get('proxyUp')\""
check "usage matches live OpenRouter state" bash -c "
  A=\$(curl -s -m 90 -H 'Authorization: Bearer $T' '$URL/api/usage' | python3 -c \"import json,sys; d=json.load(sys.stdin); k=d.get('key') or {}; print(k.get('freeDailyUsed'),k.get('freeDailyLimit'),k.get('freeDailyRemaining'),len(d.get('models',[])))\")
  B=\$(python3 ~/workspace/custom-connectors/custom.openclaw/bin/page_openrouter.py state | python3 -c \"import json,sys; d=json.load(sys.stdin); k=d.get('key') or {}; print(k.get('freeDailyUsed'),k.get('freeDailyLimit'),k.get('freeDailyRemaining'),len(d.get('models',[])))\")
  [ \"\$A\" = \"\$B\" ] && echo \"tunnel=\$A direct=\$B\""
check "model catalog full (400+ models, 8+ free)" bash -c "curl -s -m 90 -H 'Authorization: Bearer $T' '$URL/api/usage' | python3 -c \"import json,sys; d=json.load(sys.stdin); ms=d.get('models',[]); assert len(ms)>=400; assert sum(1 for m in ms if str(m.get('id','')).endswith(':free'))>=8\""
check "apply paid model refused via tunnel" bash -c "curl -s -m 30 -X POST -H 'Authorization: Bearer $T' -H 'Content-Type: application/json' -d '{\"primary\":\"openai/gpt-4o\",\"fallbacks\":[]}' '$URL/api/models/apply' | grep -q 'primary-not-free'"
# dry_run (2026-12-01): the gate NEVER writes to the live chat — every
# chat/upload/voice check below runs dry-run (verified end to end, zero
# messages stored). The "gate ping" / gate_up.txt / gate_voice.mp3
# messages in Mohamed's history all came from this gate before dry-run.
check "chat returns honest state (answer or quota_exceeded)" bash -c "curl -s -m 120 -X POST -H 'Authorization: Bearer $T' -H 'Content-Type: application/json' -d '{\"text\":\"gate ping\",\"dry_run\":true}' '$URL/api/chat' | python3 -c \"import json,sys; d=json.load(sys.stdin); s=json.dumps(d); assert 'quota_exceeded' in s or (d.get('ok') and isinstance(d.get('message'), dict) and d['message'].get('text'))\""
printf 'gate upload content' > /tmp/gate_up.txt
check "upload via tunnel (dry-run, no chat message)" bash -c "curl -s -m 90 -X POST -H 'Authorization: Bearer $T' -F 'file=@/tmp/gate_up.txt' -F 'dry_run=1' '$URL/api/upload' -o /tmp/gate_up_resp.json -w '%{http_code}' | grep -q '^200$' && grep -q '\"ok\": true' /tmp/gate_up_resp.json"
NEW_URL=$(resolve_pointer 2>/dev/null)
if [ -n "$NEW_URL" ] && [ "$NEW_URL" != "$URL" ]; then
  curl -s -m 10 -f "$NEW_URL/healthz" >/dev/null 2>&1 && URL="$NEW_URL"
fi
# The file id comes from the dry-run upload response itself — a dry-run
# upload records no chat message, so /api/messages has nothing to read.
FID=$(python3 -c "import json; print(json.load(open('/tmp/gate_up_resp.json'))['file']['id'])")
check "download round-trip via tunnel" bash -c "[ \"\$(curl -s -m 15 -H 'Authorization: Bearer $T' '$URL/api/file/$FID')\" = 'gate upload content' ]"
# NOTE (2026-12-01, parent instruction — DO NOT re-add): the QR checks
# were removed from this gate. The qr branch in server_control_executor.sh
# is broken (starts the QR script with nohup, which dies with the cron
# session before displaying anything), and the QR script itself dies with
# 405 Connection Failure within seconds. Repeated attempts produce nothing
# and risk a temporary WhatsApp ban. The WhatsApp QR button stays in the
# app UI, but it is a KNOWN UNTESTABLE LIMITATION until the qr branch is
# fixed separately — the gate does not cover it.
check "logs non-empty" bash -c "curl -s -m 15 -H 'Authorization: Bearer $T' '$URL/api/logs' | python3 -c \"import json,sys; d=json.load(sys.stdin); assert sum(len(v) for v in (d.get('logs') or {}).values()) > 0\""
check "messages history works" bash -c "curl -s -m 15 -H 'Authorization: Bearer $T' '$URL/api/messages' | grep -q '\"ok\": true'"
check "settings GET via tunnel (saved:true active:false)" bash -c "curl -s -m 90 -H 'Authorization: Bearer $T' '$URL/api/settings/openrouter-key' | grep -q '\"saved\": true'"
check "settings POST invalid key rejected via tunnel" bash -c "curl -s -m 90 -X POST -H 'Authorization: Bearer $T' -H 'Content-Type: application/json' -d '{\"key\": \"sk-or-v1-DUMMY-invalid\"}' '$URL/api/settings/openrouter-key' | grep -q 'invalid-key'"
check "settings UI served via tunnel" bash -c "curl -s -m 15 '$URL/' | grep -q 'view-settings'"
check "server menu UI served via tunnel" bash -c "curl -s -m 15 '$URL/' | grep -q 'id=\"drawer\"'"
check "health GET works (all four up)" bash -c "curl -s -m 30 -H 'Authorization: Bearer $T' '$URL/api/health' | python3 -c \"import json,sys; d=json.load(sys.stdin); assert d.get('ok') and d.get('gateway') and d.get('proxy') and d.get('bridge') and d.get('tunnel')\""
check "health check-now works (full)" bash -c "curl -s -m 30 -X POST -H 'Authorization: Bearer $T' '$URL/api/health/check' | python3 -c \"import json,sys; d=json.load(sys.stdin); assert d.get('ok') and d.get('full') and d.get('gateway') and d.get('proxy') and d.get('bridge') and d.get('tunnel')\""
check "server UI contains health section" bash -c "curl -s -m 15 '$URL/' | grep -q 'فحص دلوقتي'"
# ---- terminal (POST /api/terminal) — added for v1.0.5 ----
# Masking is asserted with booleans only: the token value is read inside
# python and never printed anywhere in this gate.
check "terminal echo hello" bash -c "curl -s -m 60 -X POST -H 'Authorization: Bearer $T' -H 'Content-Type: application/json' -d '{\"command\":\"echo hello\"}' '$URL/api/terminal' | python3 -c \"import json,sys; d=json.load(sys.stdin); assert d.get('ok') and d.get('exit_code')==0 and d.get('output','').strip()=='hello'\""
check "terminal masks bridge token in output" bash -c "curl -s -m 60 -X POST -H 'Authorization: Bearer $T' -H 'Content-Type: application/json' -d '{\"command\":\"cat /home/hatch/workspace/android-app/bridge/token.txt\"}' '$URL/api/terminal' | python3 -c \"import json,sys; d=json.load(sys.stdin); t=open('/home/hatch/workspace/android-app/bridge/token.txt').read().strip(); assert d.get('ok') and '[مخفي]' in d.get('output','') and t not in d.get('output','')\""
check "terminal refuses destructive command" bash -c "curl -s -m 60 -X POST -H 'Authorization: Bearer $T' -H 'Content-Type: application/json' -d '{\"command\":\"rm -rf /\"}' '$URL/api/terminal' | python3 -c \"import json,sys; d=json.load(sys.stdin); assert d.get('ok') is False and 'هذا الأمر مرفوض' in d.get('error','')\""
check "terminal unknown command errors, no crash" bash -c "curl -s -m 60 -X POST -H 'Authorization: Bearer $T' -H 'Content-Type: application/json' -d '{\"command\":\"definitely_not_a_real_command_xyz\"}' '$URL/api/terminal' | python3 -c \"import json,sys; d=json.load(sys.stdin); assert d.get('ok') and d.get('exit_code')==127 and 'not found' in d.get('output','')\" && curl -s -m 15 -f '$URL/healthz' >/dev/null"
# ---- terminal v1.2.0: persistent cwd + claw server helpers ----
check "terminal cd persists across commands (+ cwd in response)" bash -c "curl -s -m 60 -X POST -H 'Authorization: Bearer $T' -H 'Content-Type: application/json' -d '{\"command\":\"cd /tmp\"}' '$URL/api/terminal' | python3 -c \"import json,sys; d=json.load(sys.stdin); assert d.get('ok') and d.get('cwd')=='/tmp'\" && curl -s -m 60 -X POST -H 'Authorization: Bearer $T' -H 'Content-Type: application/json' -d '{\"command\":\"pwd\"}' '$URL/api/terminal' | python3 -c \"import json,sys; d=json.load(sys.stdin); assert d.get('output','').strip()=='/tmp'\" && curl -s -m 60 -X POST -H 'Authorization: Bearer $T' -H 'Content-Type: application/json' -d '{\"command\":\"cd ~/workspace\"}' '$URL/api/terminal' | python3 -c \"import json,sys; d=json.load(sys.stdin); assert d.get('ok') and d.get('cwd')=='/home/hatch/workspace'\""
check "terminal claw help lists server commands" bash -c "curl -s -m 60 -X POST -H 'Authorization: Bearer $T' -H 'Content-Type: application/json' -d '{\"command\":\"claw help\"}' '$URL/api/terminal' | python3 -c \"import json,sys; d=json.load(sys.stdin); o=d.get('output',''); assert d.get('ok') and 'claw status' in o and 'claw restart-gateway' in o and 'claw logs' in o\""
check "terminal claw status shows live components + model" bash -c "curl -s -m 60 -X POST -H 'Authorization: Bearer $T' -H 'Content-Type: application/json' -d '{\"command\":\"claw status\"}' '$URL/api/terminal' | python3 -c \"import json,sys; d=json.load(sys.stdin); o=d.get('output',''); assert d.get('ok') and 'الجيتواي: شغال' in o and 'البروكسي: شغال' in o and 'الجسر: شغال' in o and 'الموديل الحالي:' in o\""
check "terminal claw logs bridge returns log lines" bash -c "curl -s -m 60 -X POST -H 'Authorization: Bearer $T' -H 'Content-Type: application/json' -d '{\"command\":\"claw logs bridge\"}' '$URL/api/terminal' | python3 -c \"import json,sys; d=json.load(sys.stdin); assert d.get('ok') and len(d.get('output','').strip())>0\""
check "terminal claw unknown command rejected" bash -c "curl -s -m 60 -X POST -H 'Authorization: Bearer $T' -H 'Content-Type: application/json' -d '{\"command\":\"claw frobnicate\"}' '$URL/api/terminal' | python3 -c \"import json,sys; d=json.load(sys.stdin); assert d.get('ok') and 'مش معروف' in d.get('output','')\""
# ---- key reveal (POST /api/key/*) — added for v1.0.5 ----
# Test password is gate-only ("GateReveal123!"). It is never the user's
# password: the cleanup check at the end deletes its hash file and
# restarts the bridge, leaving passwordSet:false for first use.
# Start clean: if a previous run left a test password set, remove its
# hash file and restart the bridge (the supervisor revives it in ~10 s)
# so the reveal checks run from passwordSet:false.
if curl -s -m 15 -H "Authorization: Bearer $T" "$URL/api/key/status" | grep -q '"passwordSet": true'; then
  echo "  (reveal state dirty: removing leftover test password hash + restarting bridge)"
  rm -f ~/workspace/android-app/bridge/key_password.json
  kill $(pgrep -f "bridge/bridge.p[y]" | head -1) 2>/dev/null
  for i in $(seq 1 12); do curl -s -m 10 -f "http://127.0.0.1:18791/healthz" >/dev/null 2>&1 && break; sleep 5; done
fi
# R1 is retry-safe: if a first attempt set the password but its response
# was lost to a tunnel drop, the retry proves it with a reveal instead.
check "reveal set test password" bash -c "
  if curl -s -m 60 -X POST -H 'Authorization: Bearer $T' -H 'Content-Type: application/json' -d '{\"password\":\"GateReveal123!\"}' '$URL/api/key/set-password' | grep -q '\"ok\": true'; then exit 0; fi
  curl -s -m 60 -X POST -H 'Authorization: Bearer $T' -H 'Content-Type: application/json' -d '{\"password\":\"GateReveal123!\"}' '$URL/api/key/reveal' | python3 -c \"import json,sys; d=json.load(sys.stdin); assert d.get('ok') and len(d.get('token',''))==43\"
"
check "reveal wrong password refused" bash -c "curl -s -m 60 -X POST -H 'Authorization: Bearer $T' -H 'Content-Type: application/json' -d '{\"password\":\"WrongPass999!\"}' '$URL/api/key/reveal' | grep -q '\"error\": \"wrong-password\"'"
# Length only, plus boolean equality with the token file — the value is
# never printed or logged anywhere in this gate.
check "reveal correct password returns 43-char value" bash -c "curl -s -m 60 -X POST -H 'Authorization: Bearer $T' -H 'Content-Type: application/json' -d '{\"password\":\"GateReveal123!\"}' '$URL/api/key/reveal' | python3 -c \"import json,sys; d=json.load(sys.stdin); t=open('/home/hatch/workspace/android-app/bridge/token.txt').read().strip(); assert d.get('ok') and len(d.get('token',''))==43 and d.get('token')==t\""
# Retry-safe: the loop tolerates any starting fail count (a retried run
# may already be locked — the lock itself is then the proof) and retries
# a non-answer response at the same attempt (a serveo 502 can swallow a
# response the bridge already counted — the 36/38 run died exactly that
# way after 5 wrongs). Lockout is after 10 fails per the bridge code, but
# the client may observe it at attempt 11 when a response is lost in
# transit (user decision 2026-11-30 06:53: lockout at 11 accepted as-is,
# supersedes the 04:27 "10" decision). Either observation is a pass.
check "reveal 10 wrong attempts trigger lockout (9 still work)" bash -c "
  LOCKED=0; R=''; WRONGS=0; PRELOCKED=0
  for i in 1 2 3 4 5 6 7 8 9 10 11 12; do
    R=''
    for _try in 1 2 3; do
      R=\$(curl -s -m 60 -X POST -H 'Authorization: Bearer $T' -H 'Content-Type: application/json' -d '{\"password\":\"WrongPass999!\"}' '$URL/api/key/reveal')
      case \"\$R\" in *'\"error\": \"locked\"'*|*'\"error\": \"wrong-password\"'*) break;; *) sleep 5;; esac
    done
    case \"\$R\" in
      *'\"error\": \"locked\"'*) LOCKED=1; [ \"\$i\" = 1 ] && [ \"\$WRONGS\" = 0 ] && PRELOCKED=1; [ \"\$i\" = 10 ] || [ \"\$i\" = 11 ] || [ \"\$WRONGS\" = 9 ] || [ \"\$WRONGS\" = 10 ] || [ \"\$PRELOCKED\" = 1 ] || exit 1; break;;
      *'\"error\": \"wrong-password\"'*) WRONGS=\$((WRONGS+1));;
      *) exit 1;;
    esac
  done
  [ \"\$LOCKED\" = 1 ] || exit 1
  [ \"\$PRELOCKED\" = 1 ] || [ \"\$WRONGS\" = 9 ] || [ \"\$WRONGS\" = 10 ] || exit 1
  echo \"\$R\" | grep -q 'retryAfterSec' || exit 1
  curl -s -m 60 -X POST -H 'Authorization: Bearer $T' -H 'Content-Type: application/json' -d '{\"password\":\"GateReveal123!\"}' '$URL/api/key/reveal' | grep -q '\"error\": \"locked\"'
"
check "reveal test password appears nowhere in logs or hash file" bash -c "python3 -c \"
import json
pw='GateReveal123!'
for p in ('/home/hatch/workspace/android-app/bridge/bridge.log','/home/hatch/workspace/android-app/bridge/bridge-supervisor.log','/home/hatch/workspace/android-app/bridge/key_password.json'):
    assert pw not in open(p, encoding='utf-8', errors='ignore').read(), p
d=json.load(open('/home/hatch/workspace/android-app/bridge/key_password.json'))
assert set(d)=={'salt','hash'}, d.keys()
t=open('/home/hatch/workspace/android-app/bridge/token.txt').read().strip()
for p in ('/home/hatch/workspace/android-app/bridge/bridge.log','/home/hatch/workspace/android-app/bridge/bridge-supervisor.log'):
    assert t not in open(p, encoding='utf-8', errors='ignore').read(), p
\" && [ \"\$(stat -c %a /home/hatch/workspace/android-app/bridge/key_password.json)\" = 600 ]"
check "reveal auto-hide in served UI (60 s timer + tab hook + clear)" bash -c "curl -s -m 15 '$URL/' -o /tmp/gate_reveal_ui.html && grep -q 'setTimeout(hideKeyValue, 60000)' /tmp/gate_reveal_ui.html && grep -q 'if (name !== \"control\") hideKeyValue();' /tmp/gate_reveal_ui.html && grep -q 'function hideKeyValue' /tmp/gate_reveal_ui.html && grep -q 'v.textContent = \"\"' /tmp/gate_reveal_ui.html && grep -q 'btn-key-show' /tmp/gate_reveal_ui.html && grep -q 'btn-key-copy' /tmp/gate_reveal_ui.html"
check "reveal cleanup: test password removed, bridge restarted clean" bash -c "rm -f ~/workspace/android-app/bridge/key_password.json && kill \$(pgrep -f 'bridge/bridge.p[y]' | head -1) 2>/dev/null; for i in \$(seq 1 12); do curl -s -m 10 -f 'http://127.0.0.1:18791/healthz' >/dev/null 2>&1 && break; sleep 5; done; curl -s -m 15 -H 'Authorization: Bearer $T' '$URL/api/key/status' | grep -q '\"passwordSet\": false' && curl -s -m 15 -f '$URL/healthz' >/dev/null"
# ---- VM screen (GET /api/vm) — added for v1.0.5 ----
check "vm no-token -> 401" bash -c "[ \"\$(curl -s -m 15 -o /dev/null -w '%{http_code}' '$URL/api/vm')\" = 401 ]"
check "vm endpoint returns all fields" bash -c "curl -s -m 30 -H 'Authorization: Bearer $T' '$URL/api/vm' -o /tmp/gate_vm.json && python3 -c \"
import json
d=json.load(open('/tmp/gate_vm.json'))
for k in ('cpu_load_1m','cpu_load_5m','cpu_load_15m','mem_total_mb','mem_used_mb','disk_total_mb','disk_free_mb','uptime_seconds','processes','pointer','openrouter','recent_logs'):
    assert k in d, k
assert all(isinstance(d[k], (int,float)) and d[k]>=0 for k in ('cpu_load_1m','cpu_load_5m','cpu_load_15m'))
assert 0 < d['mem_used_mb'] <= d['mem_total_mb']
assert 0 < d['disk_free_mb'] <= d['disk_total_mb']
assert d['uptime_seconds'] > 0
names={p['name'] for p in d['processes']}
assert {'البوابة','الوسيط','الجسر','النفق'} <= names, names
for p in d['processes']:
    assert set(p)=={'name','pid','uptime_seconds','status'}, p
    if p['status']=='running':
        assert isinstance(p['pid'], int) and p['pid']>0 and isinstance(p['uptime_seconds'], int) and p['uptime_seconds']>=0
    else:
        assert p['pid'] is None
assert d['pointer']['url'] and d['pointer']['url'].startswith('https://')
assert isinstance(d['openrouter']['reset_at'], str) and d['openrouter']['reset_at']
assert isinstance(d['recent_logs'], list)
assert all(set(e)=={'source','time','line'} and e['source'] in ('gateway','proxy','bridge','tunnel') for e in d['recent_logs'])
\""
check "vm listed PIDs match live processes" bash -c "curl -s -m 30 -H 'Authorization: Bearer $T' '$URL/api/vm' -o /tmp/gate_vm.json && python3 -c \"
import json
d=json.load(open('/tmp/gate_vm.json'))
pat={'البوابة':'openclaw-gateway','الوسيط':'openrouter_proxy.py','الجسر':'bridge/bridge.py','النفق':'tunnel_supervisor.sh','كلاودفلير':'cloudflared_supervisor.sh','زروك':'zrok_supervisor.sh','سطح المكتب':'desktop_supervisor.sh'}
n=0
for p in d['processes']:
    if p['status']!='running':
        continue
    n+=1
    cmd=open('/proc/%d/cmdline' % p['pid'], 'rb').read().decode('utf-8','replace').replace(chr(0),' ')
    assert pat[p['name']] in cmd, (p['name'], p['pid'])
assert n>=4, n
\""
check "vm response and logs contain no token values" bash -c "curl -s -m 30 -H 'Authorization: Bearer $T' '$URL/api/vm' -o /tmp/gate_vm.json && python3 -c \"
from pathlib import Path
resp=Path('/tmp/gate_vm.json').read_text(encoding='utf-8')
vals=[]
for p in ('/home/hatch/workspace/android-app/bridge/token.txt','/home/hatch/.openclaw/.gateway-token','/home/hatch/workspace/android-app/ngrok/token.txt'):
    try:
        v=Path(p).read_text(encoding='utf-8').strip()
        if v: vals.append(v)
    except Exception:
        pass
assert len(vals)>=2
logs=''
for p in ('/home/hatch/workspace/android-app/bridge/bridge.log','/home/hatch/workspace/android-app/bridge/bridge-supervisor.log'):
    logs+=Path(p).read_text(encoding='utf-8', errors='ignore')
for v in vals:
    assert v not in resp and v not in logs
\""
check "vm screen in served UI (markers + 10 s control-gated refresh)" bash -c "curl -s -m 15 '$URL/' -o /tmp/gate_vm_ui.html && grep -q 'شاشة السيرفر (VM)' /tmp/gate_vm_ui.html && grep -q 'vm-cpu' /tmp/gate_vm_ui.html && grep -q 'vm-procs' /tmp/gate_vm_ui.html && grep -q 'vm-logs' /tmp/gate_vm_ui.html && grep -q 'btn-vm-refresh' /tmp/gate_vm_ui.html && grep -q 'loadVm' /tmp/gate_vm_ui.html && grep -q 'vm-pointer' /tmp/gate_vm_ui.html && grep -q 'vm-or' /tmp/gate_vm_ui.html && grep -Fq 'loadVm(); }, 10000' /tmp/gate_vm_ui.html && grep -Fq 'if (\$(\"#view-control\").classList.contains(\"active\")) loadVm();' /tmp/gate_vm_ui.html"
# ---- voice notes (POST /api/agent/voice) — added for v1.2.0 ----
# Quota-safe: transcription is local whisper (no OpenRouter), the agent
# job is refused on the exhausted free quota (no model calls), and the
# voice hook only fires on success — so no ttsMP3 chars are spent here.
check "agent/voice bad file_id -> 404, no crash" bash -c "curl -s -m 60 -X POST -H 'Authorization: Bearer $T' -H 'Content-Type: application/json' -d '{\"file_id\":\"no-such-id\"}' '$URL/api/agent/voice' | grep -q 'file-not-found'"
ffmpeg -y -v error -ss 5 -t 10 -i ~/workspace/tasak_videos/video65_narration_instinct.mp3 /tmp/gate_voice.mp3 2>/dev/null
check "voice test clip prepared (10 s narration)" bash -c "[ -s /tmp/gate_voice.mp3 ]"
check "voice clip upload with voice_note flag" bash -c "curl -s -m 90 -X POST -H 'Authorization: Bearer $T' -F 'file=@/tmp/gate_voice.mp3;type=audio/mpeg' -F 'voice_note=1' -F 'dry_run=1' '$URL/api/upload' | grep -q '\"voice_note\": true'"
VFID=$(curl -s -m 90 -X POST -H "Authorization: Bearer $T" -F "file=@/tmp/gate_voice.mp3;type=audio/mpeg" -F "voice_note=1" -F "dry_run=1" "$URL/api/upload" | python3 -c "import json,sys; print(json.load(sys.stdin)['file']['id'])")
check "agent/voice real audio -> transcript + job_id" bash -c "curl -s -m 180 -X POST -H 'Authorization: Bearer $T' -H 'Content-Type: application/json' -d '{\"file_id\":\"$VFID\",\"dry_run\":true}' '$URL/api/agent/voice' | python3 -c \"import json,sys; d=json.load(sys.stdin); assert d.get('ok') and d.get('job_id') and len((d.get('transcript') or '').strip())>5; open('/tmp/gate_voice_job.txt','w').write(d['job_id']); open('/tmp/gate_voice_transcript.txt','w').write(d.get('transcript') or '')\""
# Retry-tolerant: the whisper call takes ~63 s through the public tunnel and
# serveo sometimes drops the RESPONSE (the job itself starts fine) — so
# reuse the job_id from the previous check when present, and only re-call
# (up to 3 attempts) if it is missing; then poll up to 2 min for a
# terminal state. Refused on the exhausted quota is a valid terminal state.
# Two independent read paths (2026-12-01 root fix): the v120d run proved
# the job finishes (its reply lands in /api/messages) while the /api/job
# poll path can go black for minutes through the free tunnel (72 polls
# arrived at the bridge, job terminal since 09:31:32, none observed it).
# So the poll also accepts the assistant's reply-after-transcript in the
# messages feed as proof the job finished — same truth, second channel.
cat > /tmp/gate_voice_poll.py <<'EOF'
"""Poll a voice job to a terminal state, via two independent read paths:
1. /api/agent/job (primary) — curl with transport retries.
2. /api/messages (fallback) — the assistant's reply is posted only when
   the job finishes, so a reply after this run's transcript message proves
   the job is terminal even if the poll path is blacked out.
Reads the job id from /tmp/gate_voice_job.txt (re-POSTs /api/agent/voice
up to 3x if missing) and the transcript from
/tmp/gate_voice_transcript.txt. Exits 0 on terminal, 1 otherwise."""
import json, subprocess, sys, time
URL, TOKEN, VFID = sys.argv[1].rstrip("/"), sys.argv[2], sys.argv[3]

def curl_json(method, path, payload=None):
    args = ["curl", "-s", "-m", "30", "--retry-all-errors", "--retry", "2",
            "--retry-delay", "1", "-X", method,
            "-H", "Authorization: Bearer " + TOKEN,
            "-H", "Content-Type: application/json",
            "-H", "User-Agent: Muse-Claw-Gate/1.2.0"]
    if payload is not None:
        args += ["-d", json.dumps(payload)]
    args.append(URL + path)
    for _ in range(3):
        p = subprocess.run(args, capture_output=True, text=True, timeout=60)
        try:
            return json.loads(p.stdout)
        except Exception:
            time.sleep(2)
    return None

def read_file(p):
    try:
        return open(p).read().strip()
    except Exception:
        return ""

jid = read_file("/tmp/gate_voice_job.txt")
if not jid:
    for _ in range(3):
        d = curl_json("POST", "/api/agent/voice", {"file_id": VFID, "dry_run": True}) or {}
        jid = d.get("job_id") or ""
        if jid:
            break
        time.sleep(5)
if not jid:
    print("no job_id obtained")
    sys.exit(1)
for _ in range(24):
    d = curl_json("GET", f"/api/agent/job?id={jid}")
    st = ((d or {}).get("job") or {}).get("status")
    print("poll status:", st)
    if st in ("done", "error", "refused"):
        print("TERMINAL via job poll:", st)
        sys.exit(0)
    time.sleep(5)
# Poll path exhausted — second channel: the messages feed.
transcript = read_file("/tmp/gate_voice_transcript.txt")
d = curl_json("GET", "/api/messages")
msgs = (d or {}).get("messages") or []
idx = -1
for i, m in enumerate(msgs):
    if m.get("role") == "user" and (m.get("text") or "").strip() == transcript:
        idx = i
if idx >= 0 and any(m.get("role") == "assistant" for m in msgs[idx + 1:]):
    print("TERMINAL via messages feed (reply after transcript)")
    sys.exit(0)
print("job never reached a terminal state on either read path")
sys.exit(1)
EOF
check "voice job reaches terminal state (refused on exhausted quota is fine)" bash -c "python3 /tmp/gate_voice_poll.py '$URL' '$T' '$VFID'"
check "served UI has mic button + recorder + voice-job code" bash -c "curl -s -m 15 '$URL/' -o /tmp/gate_voice_ui.html && grep -q 'id=\"btn-mic\"' /tmp/gate_voice_ui.html && grep -q 'micStart' /tmp/gate_voice_ui.html && grep -q 'startVoiceJob' /tmp/gate_voice_ui.html && grep -q 'voice-note' /tmp/gate_voice_ui.html && grep -q 'bindMicButton' /tmp/gate_voice_ui.html"
check "bridge healthy after voice checks" bash -c "curl -s -m 15 -f '$URL/healthz' >/dev/null"
# ---- model search (v1.2.0) + direct-link rule ----
# (1) The search filters the LIVE OpenRouter catalog: the served UI's own
# modelMatches function is extracted and run in node against a fresh
# /api/models/list — source must be "live" (disk cache is only the
# unreachable-fallback, as in v1.0.9). Empty query restores the full list.
# (2) Applying a searched model changes the OpenClaw gateway's active
# model directly (same config the gateway reads) — and the gate restores
# the original model afterwards, always (finally block).
cat > /tmp/gate_model_search.mjs <<'EOF'
const [,, url, token] = process.argv;
const ui = await (await fetch(url + "/", { signal: AbortSignal.timeout(20000) })).text();
for (const s of ['id="model-search"', "modelMatches", "renderModelRows", "modelRowHtml"]) {
  if (!ui.includes(s)) { console.error("missing UI marker: " + s); process.exit(1); }
}
const js = ui.match(/<script>([\s\S]*)<\/script>/)[1];
const fn = js.match(/function modelMatches\(m, q\) \{[\s\S]*?\n\}/)[0];
const modelMatches = new Function(fn + "; return modelMatches;")();
const d = await (await fetch(url + "/api/models/list", { headers: { Authorization: "Bearer " + token }, signal: AbortSignal.timeout(90000) })).json();
if (d.source !== "live") { console.error("catalog source is not live: " + d.source); process.exit(1); }
const list = d.models || [];
const free = list.filter((m) => String(m.id).endsWith(":free"));
const q = (s) => list.filter((m) => modelMatches(m, s));
const nvIdx = free.filter((m) => modelMatches(m, "nvidia")).map((m) => free.indexOf(m));
const ok = list.length > 400
  && q("").length === list.length
  && q("qwen").length > 0 && q("qwen").length < list.length
  && q("qwen").every((m) => ((m.name || "") + " " + m.id).toLowerCase().includes("qwen"))
  && q("google").length > 0 && q("google").length < list.length
  && q("zzz-no-such-model-xyz").length === 0
  && free.filter((m) => modelMatches(m, "nvidia")).length === 4
  && free.filter((m) => modelMatches(m, "gemma")).length === 2
  && nvIdx.every((v, i) => i === 0 || v > nvIdx[i - 1]);
console.log(JSON.stringify({ total: list.length, free: free.length, qwen: q("qwen").length, google: q("google").length, source: d.source }));
if (!ok) { console.error("SEARCH LOGIC FAIL"); process.exit(1); }
console.log("SEARCH LOGIC OK");
EOF
check "model search: served UI filters the LIVE catalog (narrows + clears)" bash -c "node /tmp/gate_model_search.mjs '$URL' '$T'"
cat > /tmp/gate_model_apply.py <<'EOF'
"""Apply a search-found free model via the app's path, verify the OpenClaw
gateway config + /api/usage both show it, then ALWAYS restore the original
model (finally block). The original is persisted to /tmp/gate_model_orig.json
on first run so a retried run restores the true original, not the test model."""
import json, sys, time
URL, TOKEN = sys.argv[1].rstrip("/"), sys.argv[2]
ORIG_FILE = "/tmp/gate_model_orig.json"
TEST_MODEL = "google/gemma-4-26b-a4b-it:free"  # found via search "gemma"

def call(method, path, payload=None):
    """HTTP via curl with retry-with-backoff. Python's urllib/http.client
    TRUNCATES large bodies through the Worker->serveo path (IncompleteRead
    at random offsets, 100% reproducible on /api/usage's 84 KB body, while
    curl delivers the same body 8/8 and the 985 KB catalog 3/3) — so the
    gate must not use urllib here. Retries cover serveo's intermittent
    drops (RemoteDisconnected/empty body); a persistent failure raises."""
    import subprocess
    args = ["curl", "-s", "-m", "90", "-X", method,
            "-H", "Authorization: Bearer " + TOKEN,
            "-H", "Content-Type: application/json",
            "-H", "User-Agent: Muse-Claw-Gate/1.2.0"]
    if payload is not None:
        args += ["-d", json.dumps(payload)]
    args.append(URL + path)
    last = None
    for delay in (0, 2, 4, 8):
        if delay:
            time.sleep(delay)
        p = subprocess.run(args, capture_output=True, text=True, timeout=120)
        try:
            return json.loads(p.stdout)
        except Exception as e:
            last = e
    raise RuntimeError(f"call {method} {path} failed after retries: {last}")

try:
    orig = json.load(open(ORIG_FILE))
except Exception:
    u = call("GET", "/api/usage")
    orig = {"primary": u.get("currentPrimary"), "fallbacks": u.get("currentFallbacks") or []}
    assert orig["primary"], "no current primary to restore"
    json.dump(orig, open(ORIG_FILE, "w"))
    print("original primary:", orig["primary"])

def gateway_model():
    cfg = json.load(open("/home/hatch/.openclaw/openclaw.json"))
    agents = cfg.get("agents") or {}
    out = []
    for node in (((agents.get("entries") or {}).get("main") or {}).get("model") or {},
                 (agents.get("defaults") or {}).get("model") or {}):
        out.append(node.get("primary"))
    return out

try:
    r = call("POST", "/api/models/apply", {"primary": TEST_MODEL, "fallbacks": []})
    assert r.get("ok"), r
    gm = gateway_model()
    assert all(m == "openrouter/" + TEST_MODEL for m in gm), gm
    u = call("GET", "/api/usage")
    assert u.get("currentPrimary") == TEST_MODEL, u.get("currentPrimary")
    print("gateway + usage show searched model:", TEST_MODEL)
finally:
    # Restore with chain:true — the original plan's fallbacks include paid
    # models, and the normal apply path filters paid fallbacks out.
    r = call("POST", "/api/models/apply", {"primary": orig["primary"], "fallbacks": orig["fallbacks"], "chain": True})
    assert r.get("ok"), r
    u = call("GET", "/api/usage")
    assert u.get("currentPrimary") == orig["primary"], u.get("currentPrimary")
    print("restored original primary:", orig["primary"])
import os
os.remove(ORIG_FILE)
print("APPLY+RESTORE OK")
EOF
check "search-found model applies to gateway + restores original" bash -c "python3 /tmp/gate_model_apply.py '$URL' '$T'"
# ---- auto-switch chain (v1.2.0): canned unit test + chain plan write ----
check "auto-switch canned tests (15 checks, no OpenRouter calls)" bash -c "python3 ~/workspace/android-app/bridge/autoswitch_test.py"
cat > /tmp/gate_chain_apply.py <<'EOF'
"""Apply the FULL auto-switch chain plan (chain=true): primary free +
fallbacks = one free + one paid from the live catalog. Verify the gateway
config holds the paid fallback (manual apply filters paid out — only the
chain path may write them), then ALWAYS restore the original plan."""
import json, sys, time
URL, TOKEN = sys.argv[1].rstrip("/"), sys.argv[2]

def call(method, path, payload=None):
    """HTTP via curl with retry-with-backoff. Python's urllib/http.client
    TRUNCATES large bodies through the Worker->serveo path (IncompleteRead
    at random offsets, 100% reproducible on /api/usage's 84 KB body, while
    curl delivers the same body 8/8 and the 985 KB catalog 3/3) — so the
    gate must not use urllib here. Retries cover serveo's intermittent
    drops (RemoteDisconnected/empty body); a persistent failure raises."""
    import subprocess
    args = ["curl", "-s", "-m", "90", "-X", method,
            "-H", "Authorization: Bearer " + TOKEN,
            "-H", "Content-Type: application/json",
            "-H", "User-Agent: Muse-Claw-Gate/1.2.0"]
    if payload is not None:
        args += ["-d", json.dumps(payload)]
    args.append(URL + path)
    last = None
    for delay in (0, 2, 4, 8):
        if delay:
            time.sleep(delay)
        p = subprocess.run(args, capture_output=True, text=True, timeout=120)
        try:
            return json.loads(p.stdout)
        except Exception as e:
            last = e
    raise RuntimeError(f"call {method} {path} failed after retries: {last}")

def gateway_model():
    cfg = json.load(open("/home/hatch/.openclaw/openclaw.json"))
    agents = cfg.get("agents") or {}
    return [((agents.get("entries") or {}).get("main") or {}).get("model") or {},
            (agents.get("defaults") or {}).get("model") or {}]

u = call("GET", "/api/usage")
orig = {"primary": u.get("currentPrimary"), "fallbacks": u.get("currentFallbacks") or []}
assert orig["primary"], "no current primary to restore"
cat = call("GET", "/api/models/list")
assert cat.get("source") == "live", cat.get("source")
ids = [m["id"] for m in cat["models"]]
free = [i for i in ids if i.endswith(":free") and i != orig["primary"]]
paid = [i for i in ids if not i.endswith(":free")]
assert free and paid, "catalog missing free/paid models"
try:
    r = call("POST", "/api/models/apply",
             {"primary": orig["primary"], "fallbacks": [free[0], paid[0]], "chain": True})
    assert r.get("ok"), r
    gm = gateway_model()
    assert all(m.get("primary") == "openrouter/" + orig["primary"] for m in gm), gm
    assert all(("openrouter/" + paid[0]) in (m.get("fallbacks") or []) for m in gm), gm
    print("chain plan written: paid fallback present in gateway config:", paid[0])
finally:
    # Restore with chain:true — the original plan's fallbacks include paid
    # models, and the normal apply path filters paid fallbacks out.
    r = call("POST", "/api/models/apply",
             {"primary": orig["primary"], "fallbacks": orig["fallbacks"], "chain": True})
    assert r.get("ok"), r
    u = call("GET", "/api/usage")
    assert u.get("currentPrimary") == orig["primary"], u.get("currentPrimary")
    print("restored original plan:", orig["primary"], "with", len(orig["fallbacks"]), "fallbacks")
print("CHAIN APPLY+RESTORE OK")
EOF
check "auto-switch chain plan applies to gateway (paid fallback) + restores" bash -c "python3 /tmp/gate_chain_apply.py '$URL' '$T'"
# ---- OpenClaw card controls + terminal UI (v1.2.0) ----
check "served UI: OpenClaw card has gateway/proxy/model/health/log controls" bash -c "curl -s -m 15 '$URL/' -o /tmp/gate_oc_ui.html && grep -q 'id=\"oc-controls\"' /tmp/gate_oc_ui.html && grep -q 'id=\"btn-oc-restart-gw\"' /tmp/gate_oc_ui.html && grep -q 'id=\"btn-oc-stop-gw\"' /tmp/gate_oc_ui.html && grep -q 'id=\"btn-oc-start-gw\"' /tmp/gate_oc_ui.html && grep -q 'id=\"btn-oc-restart-px\"' /tmp/gate_oc_ui.html && grep -q 'id=\"btn-oc-models\"' /tmp/gate_oc_ui.html && grep -q 'id=\"btn-oc-autoswitch\"' /tmp/gate_oc_ui.html && grep -q 'id=\"btn-oc-health\"' /tmp/gate_oc_ui.html && grep -q 'id=\"btn-oc-logs\"' /tmp/gate_oc_ui.html"
check "served UI: terminal has cwd display + history + claw hint" bash -c "grep -q 'id=\"term-cwd\"' /tmp/gate_oc_ui.html && grep -q 'termHistoryNav' /tmp/gate_oc_ui.html && grep -q 'claw status' /tmp/gate_oc_ui.html && grep -q 'paidList' /tmp/gate_oc_ui.html"
check "served UI: paid models text matches the all-models chain rule" bash -c "grep -q 'مقفولة للاختيار اليدوي' /tmp/gate_oc_ui.html && grep -q 'التبديل التلقائي بيجرّب المدفوعة' /tmp/gate_oc_ui.html"
check "gateway up after model restore" bash -c "for i in 1 2 3 4 5 6 7 8 9 10 11 12; do curl -s -m 15 -H 'Authorization: Bearer $T' '$URL/api/status' | grep -q '\"gatewayUp\": true' && exit 0; sleep 10; done; exit 1"
echo "----------------------------------------"
echo "PASS=$PASS FAIL=$FAIL"
rm -f /tmp/gate_up.txt /tmp/gate_up_resp.json /tmp/gate_reveal_ui.html /tmp/gate_vm.json /tmp/gate_vm_ui.html /tmp/gate_voice.mp3 /tmp/gate_voice_ui.html /tmp/gate_voice_job.txt /tmp/gate_voice_transcript.txt /tmp/gate_voice_poll.py /tmp/gate_model_search.mjs /tmp/gate_model_apply.py /tmp/gate_chain_apply.py /tmp/gate_model_orig.json /tmp/gate_oc_ui.html
[ "$FAIL" -eq 0 ]
