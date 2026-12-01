#!/usr/bin/env python3
"""Synthesize speech with ttsMP3 (Achird / Charon) for Telegram voice notes.

Used by the OpenClaw gateway as the `tts-local-cli` provider:
  synthesize.py --text "{{Text}}" --out "{{OutputPath}}"

Voice is chosen by the FEELING of the text (standing rule, not rotation),
with the same deterministic keyword heuristic the app bridge uses:
Charon = deep, reflective, religious content; Achird = warm practical
everyday advice (the default). `--voice` overrides the heuristic.

Quota: ttsMP3 free tier is 1000 chars/day, SHARED with the app bridge.
The balance is tracked in the bridge's usage file
(~/workspace/android-app/bridge/data/ttsmp3_usage.json) — this script reads
it before synthesizing and records the authoritative FreeUsed/FreeLimit
from each synthesis response. When the quota is exhausted it refuses
(exit 2) WITHOUT spending anything, so the caller can fall back to text.

Never clones the user's voice — replies are Achird/Charon only.
No API keys, no model calls. Network use: one POST to ttsmp3.com + one
mp3 download from its CDN (curl with resume, Content-Length verified —
the CDN drops mid-transfer often from this VM).
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

TTSMP3_URL = "https://ttsmp3.com/makemp3_ai.php"
TTSMP3_HEADERS = {
    "Content-Type": "application/x-www-form-urlencoded",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
    "Referer": "https://ttsmp3.com/ai",
    "Origin": "https://ttsmp3.com",
}
STYLE_DIR = Path("/home/hatch/workspace/tasak_videos")
USAGE_FILE = Path("/home/hatch/workspace/android-app/bridge/data/ttsmp3_usage.json")
LOCK_FILE = USAGE_FILE.with_suffix(".lock")
MAX_CHARS = 600  # voice replies are 1-3 sentences, never long narration

_CHARON_STRONG = ("قرآن", "حديث", "تأمل", "خشوع", "الموت", "الآخرة",
                  "قال الله", "قال تعالى", "عز وجل", "سبحانه")
_CHARON_MARKERS = ("دعاء", "استغفار", "توبة", "إيمان", "صلاة", "ذكر", "نبي",
                   "رسول", "صبر", "قلب", "روح", "جنة", "جنّة", "نار", "حساب",
                   "قبر", "رزق", "توكل", "يقين", "خشية", "رحمة", "غفران", "هداية",
                   "تعالى")


def voice_for_reply(text):
    """Achird or Charon, by the feeling of the reply text."""
    t = str(text or "")
    if any(w in t for w in _CHARON_STRONG):
        return "charon"
    hits = {w for w in _CHARON_MARKERS if w in t}
    return "charon" if len(hits) >= 2 else "achird"


def truncate(text):
    """Cap at MAX_CHARS, cutting at a sentence boundary when possible."""
    if len(text) <= MAX_CHARS:
        return text
    cut = text[:MAX_CHARS]
    ends = [cut.rfind(s) for s in ("؟", ".", "!", "…", "\n")]
    last = max(ends)
    return cut[: last + 1] if last > 100 else cut


def read_usage():
    try:
        rec = json.loads(USAGE_FILE.read_text(encoding="utf-8"))
        if rec.get("date") == time.strftime("%Y-%m-%d"):
            return int(rec.get("used") or 0), int(rec.get("limit") or 1000)
    except Exception:
        pass
    return 0, 1000


def record_usage(used, limit):
    """Atomic write under a lockfile (the bridge writes the same file)."""
    for _ in range(50):  # wait up to ~5s for the lock
        try:
            fd = os.open(LOCK_FILE, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            time.sleep(0.1)
    else:
        return  # lock stuck; do not block synthesis on bookkeeping
    try:
        payload = json.dumps({"date": time.strftime("%Y-%m-%d"),
                              "used": int(used), "limit": int(limit)})
        with tempfile.NamedTemporaryFile("w", dir=str(USAGE_FILE.parent),
                                        delete=False, encoding="utf-8") as tmp:
            tmp.write(payload)
            tmp_path = tmp.name
        os.replace(tmp_path, USAGE_FILE)
    except Exception:
        pass
    finally:
        try:
            os.close(fd)
            os.unlink(LOCK_FILE)
        except Exception:
            pass


def fail(msg, code=1):
    print(f"synthesize: {msg}", file=sys.stderr)
    sys.exit(code)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--text", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--voice", choices=["achird", "charon"], default=None)
    ap.add_argument("--check-only", action="store_true",
                    help="print today's usage as JSON and exit, no synthesis")
    args = ap.parse_args()

    used, limit = read_usage()
    if args.check_only:
        print(json.dumps({"used": used, "limit": limit,
                          "remaining": max(0, limit - used),
                          "date": time.strftime("%Y-%m-%d")}, ensure_ascii=False))
        return

    text = truncate(str(args.text or "").strip())
    if not text:
        fail("empty text", 2)
    if used + len(text) > limit:
        fail(f"ttsMP3 daily quota exhausted ({used}/{limit} chars used, "
             f"need {len(text)} more) — falls back to text reply", 2)

    voice = args.voice or voice_for_reply(text)
    instruction = ""
    try:
        instruction = (STYLE_DIR / f"{voice}_style.txt").read_text(
            encoding="utf-8").strip()
    except Exception:
        pass
    msg = text.replace("&", " and ")
    body = urllib.parse.urlencode(
        {"msg": msg, "instruction": instruction,
         "lang": voice.capitalize(), "speed": "1.00",
         "source": "ttsmp3"}).encode()

    data = None
    last_err = ""
    for _ in range(3):
        try:
            req = urllib.request.Request(TTSMP3_URL, data=body,
                                         headers=TTSMP3_HEADERS, method="POST")
            with urllib.request.urlopen(req, timeout=120) as resp:
                data = json.loads(resp.read())
            break
        except urllib.error.HTTPError as exc:
            fail(f"ttsMP3 service error (HTTP {exc.code})", 3)
        except Exception as exc:  # noqa: BLE001
            last_err = f"{type(exc).__name__}: {exc}"
            time.sleep(2)
    if data is None:
        fail(f"ttsMP3 unreachable after 3 attempts ({last_err})", 3)

    used2 = data.get("FreeUsed")
    limit2 = data.get("FreeLimit")
    if used2 is not None and limit2 is not None:
        record_usage(used2, limit2)
    if data.get("Error") != 0:
        fail(f"ttsMP3 refused: {data.get('Error')} "
             f"(used {used2}/{limit2} — daily voice quota done, back tomorrow)", 2)
    url = data.get("URL") or ""
    if not url:
        fail("ttsMP3 returned no audio file", 3)

    dest = Path(args.out)
    dest.parent.mkdir(parents=True, exist_ok=True)
    total = 0
    complete = False
    last_err = ""
    for _ in range(3):
        rc = subprocess.run(
            ["curl", "-sL", "--retry", "3", "--retry-all-errors",
             "-C", "-", "-o", str(dest), url],
            capture_output=True, text=True, timeout=180).returncode
        if dest.exists():
            total = dest.stat().st_size
        if rc == 0 and total > 0:
            complete = True
            break
        last_err = f"curl rc={rc}"
    if complete:
        head = subprocess.run(["curl", "-sI", "-m", "30", url],
                              capture_output=True, text=True,
                              timeout=40).stdout or ""
        want = None
        for line in head.splitlines():
            if line.lower().startswith("content-length:"):
                try:
                    want = int(line.split(":", 1)[1].strip())
                except Exception:
                    pass
        if want is not None and total != want:
            complete = False
            last_err = f"truncated ({total} of {want} bytes)"
    if not complete:
        fail(f"audio download incomplete: {last_err} — the audio was "
             f"generated (quota spent), do not re-generate; fall back to text", 4)

    print(str(dest))


if __name__ == "__main__":
    main()
