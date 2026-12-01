#!/usr/bin/env python3
"""Remove e2e-gate test artifacts from the bridge chat history (targeted).

The gate (e2e_gate.sh) posted "gate ping" + gate_up.txt + gate_voice.mp3
into the LIVE chat on many runs (2026-11-29..2026-12-01), plus the quota
replies and agent replies they triggered. The gate is dry-run now, so no
new artifacts appear — this removes the old ones.

TARGETED: only messages matching the gate-artifact rules below are
removed. Every real user message, every agent reply to a real message,
and every quota reply that followed a REAL message is kept. The old
version of this script refused unless the WHOLE history was gate
artifacts; that can never hold again now that real messages exist.

Rules (a message is removed iff it matches one):
  (a) user text exactly "gate ping" or "gate agent ping"
  (b) user file message with file name gate_up.txt / gate_voice.mp3
  (c) assistant text mentioning "gate ping" / "gate_up.txt" / "gate_voice"
      (agent replies to gate artifacts)
  (d) assistant quota text ("..." below) IMMEDIATELY following a removed
      message in the original order — chains, so a run of quota replies
      after one gate ping all go. A quota reply after a REAL message is
      kept: its predecessor is not removed.

Safety: the script prints the full removal list first and asserts every
removed message matches its rule; it re-reads messages.json right before
writing and aborts if the file changed since it was read (a chat message
landing mid-cleanup must never be lost). The bridge loads messages.json
from disk on every request (no in-memory cache), so the tmp+replace
write is safe. Run only when no gate is running.
"""
import hashlib
import json
import sys
from pathlib import Path

BASE = Path("/home/hatch/workspace/android-app/bridge")
MESSAGES = BASE / "data" / "messages.json"
UPLOADS = BASE / "data" / "uploads"
QUOTA_TEXT = "⚠️ انتهت حصة النماذج المجانية اليوم — ترجع ٢:٠٠ الفجر."
GATE_TEXTS = {"gate ping", "gate agent ping"}
GATE_FILES = {"gate_up.txt", "gate_voice.mp3"}
GATE_MENTIONS = ("gate ping", "gate_up.txt", "gate_voice")


def rule(m: dict, prev_removed: bool):
    """Return the rule letter removing this message, or None."""
    text = m.get("text") or ""
    role = m.get("role")
    if role == "user" and text in GATE_TEXTS:
        return "a"
    f = m.get("file") or {}
    if role == "user" and f.get("name") in GATE_FILES:
        return "b"
    if role == "assistant" and any(g in text for g in GATE_MENTIONS):
        return "c"
    if role == "assistant" and text == QUOTA_TEXT and prev_removed:
        return "d"
    return None


def main() -> int:
    raw = MESSAGES.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    data = json.loads(raw.decode("utf-8"))
    msgs = data if isinstance(data, list) else data.get("messages", [])
    removed = []  # (index, rule, message)
    prev_removed = False
    for i, m in enumerate(msgs):
        r = rule(m, prev_removed)
        if r:
            removed.append((i, r, m))
            prev_removed = True
        else:
            prev_removed = False
    # Defensive: every removed message must match its rule by construction;
    # re-verify, and refuse if a real user message ever slipped in.
    for _i, r, m in removed:
        if m.get("role") == "user" and r not in ("a", "b"):
            print(f"REFUSED: user message matched rule {r}: {m.get('id')}")
            return 1
    if not removed:
        print("nothing to remove")
        return 0
    print(f"removing {len(removed)} gate message(s) of {len(msgs)}:")
    for i, r, m in removed:
        print(f"  [{r}] {m.get('ts')} {m.get('role')}: {(m.get('text') or '')[:60]!r} "
              f"{(m.get('file') or {}).get('name', '')}")
    kept = [m for i, m in enumerate(msgs) if i not in {j for j, _, _ in removed}]
    # Race guard: abort if a message landed while we worked.
    raw2 = MESSAGES.read_bytes()
    if hashlib.sha256(raw2).hexdigest() != digest:
        print("ABORTED: messages.json changed during cleanup; nothing written")
        return 2
    file_ids = [
        (m.get("file") or {}).get("id")
        for _i, _r, m in removed
        if (m.get("file") or {}).get("id")
    ]
    removed_files = 0
    for fid in file_ids:
        for p in UPLOADS.glob(fid + "*"):
            p.unlink()
            removed_files += 1
    tmp = MESSAGES.with_suffix(".tmp")
    tmp.write_text(json.dumps(kept, ensure_ascii=False), encoding="utf-8")
    tmp.replace(MESSAGES)
    print(f"kept {len(kept)} message(s); removed {removed_files} uploaded test file(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
