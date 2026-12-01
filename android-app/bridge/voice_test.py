#!/usr/bin/env python3
"""Local voice-reply tests for v1.2.0 (no OpenRouter calls — quota is
exhausted until 02:00 Cairo Dec 2; everything here is local or ttsMP3).

1. _voice_for_reply choices (Charon vs Achird by feeling).
2. _synthesize_speech short sentence (ttsMP3 live, ~40 chars).
3. _transcribe_file on a 10 s cut of a real narration mp3 (local whisper).
4. POST /api/agent/voice with a real audio upload -> transcript + job_id,
   job reaches a terminal state (refused on exhausted quota is expected).
5. _maybe_voice_reply direct: placeholder -> voice-note file bubble.
6. Job durability across a bridge restart: a voice job created just
   before the bridge is killed must still be pollable afterwards — the
   poll returns a terminal state (error: interrupted), never
   job-not-found. Root fix for the e2e gate's voice-poll failure
   (2026-12-01): jobs were memory-only, and the gate's own reveal-cleanup
   restart landed mid-voice-section and wiped the polled job.
Usage: python3 bridge/voice_test.py
"""
import importlib.util
import json
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("bridge_mod", HERE / "bridge.py")
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)

BASE = "http://127.0.0.1:18791"
TOKEN = (HERE / "token.txt").read_text(encoding="utf-8").strip()
PASS = 0
FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"PASS: {name}")
    else:
        FAIL += 1
        print(f"FAIL: {name} {detail}")


def call(method, path, body=None, raw_headers=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Authorization", "Bearer " + TOKEN)
    if data:
        req.add_header("Content-Type", "application/json")
    if raw_headers:
        for k, v in raw_headers.items():
            req.add_header(k, v)
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read().decode())


# ---- 1. voice choice by feeling ----
check("charon: quran/tafseer reply",
      bridge._voice_for_reply("قال الله تعالى في كتابه: إن مع العسر يسرا، فاصبر واحتسب") == "charon")
check("charon: reflective dua reply",
      bridge._voice_for_reply("الدعاء والاستغفار يفتحان باب الرحمة ويطمئن بهما القلب") == "charon")
check("achird: practical advice reply",
      bridge._voice_for_reply("جرّب القاعدة دي النهاردة: اكتب ٣ حاجات عايز تخلصها قبل الضهر") == "achird")
check("achird: short greeting reply",
      bridge._voice_for_reply("تمام، خلصت لك الفكرة — دي النقاط") == "achird")
check("achird: one marker only stays achird",
      bridge._voice_for_reply("ربنا يوفقك في شغلك النهاردة") == "achird")

# ---- 2. live synthesis (short, ~40 chars) ----
res = bridge._synthesize_speech("اختبار صوتي قصير، السلام عليكم", "achird")
check("synthesize achird ok", bool(res.get("ok")), str(res)[:300])
if res.get("ok"):
    p = bridge.UPLOADS / f"{res['file_id']}_{res['name']}"
    check("synthesised mp3 on disk, non-empty", p.exists() and p.stat().st_size > 1000,
          f"size={p.stat().st_size if p.exists() else 'missing'}")
    # ttsMP3 reports FreeUsed/FreeLimit only intermittently (run 1 had
    # them, run 2 did not) — informational, never a pass/fail gate.
    print(f"   ttsMP3 reported used/limit this call: {res.get('used')}/{res.get('limit')}")
    used, limit = bridge._ttsmp3_usage_today()
    check("usage tracker recorded today", used > 0 and limit == 1000, f"{used}/{limit}")

# ---- 3. transcription of a real 10 s narration clip ----
clip = Path("/tmp/voice_test_clip.mp3")
src = Path.home() / "workspace" / "tasak_videos" / "video65_narration_instinct.mp3"
rc, _o, err = bridge.run(["ffmpeg", "-y", "-v", "error", "-ss", "5", "-t", "10",
                          "-i", str(src), str(clip)], timeout=60)
check("cut 10 s test clip", rc == 0 and clip.exists(), err[:200])
if clip.exists():
    Path("/tmp/voice_test_tr").mkdir(parents=True, exist_ok=True)
    text, terr = bridge._transcribe_file(clip, "/tmp/voice_test_tr")
    check("whisper transcribed clip (non-empty arabic)",
          bool(text) and len(text.strip()) > 5, f"text={text!r} err={terr[:100]}")
    print("   transcript:", (text or "")[:120])

# ---- 4. /api/agent/voice end to end (HTTP, local bridge) ----
def upload_multipart(path, fields=None):
    boundary = "----voicetest1234"
    body = bytearray()
    for k, v in (fields or {}).items():
        body += f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode()
    raw = Path(path).read_bytes()
    body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; "
             f"filename=\"{Path(path).name}\"\r\nContent-Type: audio/mpeg\r\n\r\n").encode()
    body += raw + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(BASE + "/api/upload", data=bytes(body), method="POST")
    req.add_header("Authorization", "Bearer " + TOKEN)
    req.add_header("Content-Type", f"multipart/form-data; boundary={boundary}")
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read().decode())

bad = None
try:
    call("POST", "/api/agent/voice", {"file_id": "no-such-id"})
    bad = "no error raised"
except urllib.error.HTTPError as e:
    bad = e.code
check("agent/voice bad file_id -> 404", bad == 404, str(bad))

up = upload_multipart(clip, {"voice_note": "1"})
fid = (up.get("file") or {}).get("id")
check("upload voice clip ok + voice_note flag",
      bool(fid) and (up.get("file") or {}).get("voice_note") is True, str(up)[:200])
if fid:
    d = call("POST", "/api/agent/voice", {"file_id": fid})
    check("agent/voice returns transcript + job_id",
          bool(d.get("ok")) and bool(d.get("job_id")) and len((d.get("transcript") or "").strip()) > 5,
          str(d)[:300])
    print("   transcript:", (d.get("transcript") or "")[:120])
    jid = d.get("job_id")
    if jid:
        status = None
        for _ in range(45):  # up to ~3 min: preflight + quota refusal is fast, poll anyway
            time.sleep(4)
            job = call("GET", f"/api/agent/job?id={jid}")["job"]
            status = job["status"]
            if status not in ("running", "needs_confirmation"):
                break
        check("voice job reaches terminal state (refused on exhausted quota is fine)",
              status in ("done", "error", "refused"), f"status={status}")
        print("   job status:", status, "| reply:", (job.get("reply") or "")[:100])

# ---- 5. voice-reply path direct (placeholder -> voice bubble) ----
# Clean stale placeholders from earlier runs first (their worker threads
# died with the test process), then track THIS run's placeholder by id.
_msgs = bridge.load_messages()
_msgs = [m for m in _msgs if m.get("text") != "🎙️ جارٍ تسجيل الرد الصوتي…"]
bridge.save_messages(_msgs)
fake_job = {"id": "voicetest", "voice_reply": True}
bridge._maybe_voice_reply(fake_job, "تمام يا محمد، خلصت لك الفكرة دي — دي أهم نقطة فيها.")
time.sleep(1)
msgs = bridge.load_messages()
ph = [m for m in msgs if m.get("text") == "🎙️ جارٍ تسجيل الرد الصوتي…"]
check("voice placeholder message appears", len(ph) == 1, f"found={len(ph)}")
ph_id = ph[-1]["id"] if ph else None
# wait for THIS placeholder to become the voice bubble (up to ~3 min)
done = None
fail_note = ""
for _ in range(45):
    time.sleep(4)
    msgs = bridge.load_messages()
    mine = [m for m in msgs if m.get("id") == ph_id]
    if not mine:
        break
    mine = mine[0]
    if mine.get("kind") == "file" and mine.get("file", {}).get("voice_note"):
        done = mine
        break
    if (mine.get("text") or "").startswith("تعذّر تسجيل"):
        fail_note = mine.get("text", "")[:150]
        break
if done:
    f = done["file"]
    p = bridge.UPLOADS / f"{f['id']}_{f['name']}"
    check("voice bubble delivered (file msg, voice_note, mp3 on disk)",
          p.exists() and p.stat().st_size > 1000, f"size={p.stat().st_size if p.exists() else 'missing'}")
    print("   voice file:", f["url"], f["size"], "bytes")
else:
    check("voice bubble delivered", False, fail_note or "placeholder never converted")

# ---- 6. job survives a bridge restart (durable jobs) ----
# New voice job, then kill the bridge immediately (before the job can
# finish) and wait for the supervisor to revive it. The poll must return
# a terminal state from the persisted job — never job-not-found.
up2 = upload_multipart(clip, {"voice_note": "1"})
fid2 = (up2.get("file") or {}).get("id")
jid2 = None
if fid2:
    d2 = call("POST", "/api/agent/voice", {"file_id": fid2})
    jid2 = d2.get("job_id")
    check("durability: second voice job created", bool(jid2), str(d2)[:200])
if jid2:
    job_file = bridge.DATA / "agent" / "jobs" / f"{jid2}.json"
    check("durability: job persisted to disk on creation", job_file.exists(),
          f"missing {job_file}")
    rc, out, _err = bridge.run(["pgrep", "-f", "bridge/bridge.p[y]"], timeout=15)
    pids = [p for p in (out or "").split() if p.strip().isdigit()]
    if pids:
        bridge.run(["kill", pids[0]], timeout=15)
        up = False
        for _ in range(12):
            time.sleep(5)
            try:
                call("GET", "/healthz")
                up = True
                break
            except Exception:
                pass
        check("durability: bridge revived after kill", up)
        if up:
            status2 = None
            err2 = ""
            try:
                job2 = call("GET", f"/api/agent/job?id={jid2}")
                status2 = (job2.get("job") or {}).get("status")
                err2 = (job2.get("job") or {}).get("error") or job2.get("error") or ""
            except urllib.error.HTTPError as e:
                status2 = f"http-{e.code}"
            check("durability: poll after restart returns terminal state, not job-not-found",
                  status2 in ("done", "error", "refused"),
                  f"status={status2} err={err2[:100]}")
            print("   job after restart:", status2, "|", err2[:100])
    else:
        check("durability: bridge PID found to kill", False, "no pgrep match")

print(f"----------------------------------------\nPASS={PASS} FAIL={FAIL}")
sys.exit(0 if FAIL == 0 else 1)
