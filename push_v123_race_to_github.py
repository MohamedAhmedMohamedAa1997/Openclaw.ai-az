#!/usr/bin/env python3
"""Push the 1.2.3 mic-race + gate dry-run change to the Muse-Claw repo.

Owner: MohamedAhmedMohamedAa1997, repo: Openclaw.ai-az,
account: c50c1fc964604a87b3d4075beaa6d8e4.
Uses `github push-files` (NOT call-tool — the 128 KB single-arg limit broke
v1.0.9's push once ui.html passed ~100 KB escaped).
Files (7): bridge/ui.html, apk MainActivity.kt, apk/build_manual.py,
apk/app/build.gradle.kts, bridge/bridge.py, e2e_gate.sh,
cleanup_gate_messages.py.
Change: one tap races native MuseClawRecorder (MediaRecorder over the JS
bridge) against WebView getUserMedia — first success wins, silent switch,
no error toast even if both fail (v1.2.3/code 15); gate checks run dry-run
(chat/upload/voice) so no test message ever lands in the live chat again;
targeted cleanup removed the 107 old gate messages.
Secret-scan first (OpenRouter-key pattern + bridge-token value, booleans
only). Logs to ~/workspace/android-app/push_v123_race.log.
No token/key value is ever printed or logged.
"""
import json
import re
import subprocess
import sys
import time

HOME = "/home/hatch"
OWNER = "MohamedAhmedMohamedAa1997"
REPO = "Openclaw.ai-az"
ACCOUNT = "c50c1fc964604a87b3d4075beaa6d8e4"
CLI = "/opt/hatch/bin/github"
LOG = HOME + "/workspace/android-app/push_v123_race.log"

FILES = [
    "android-app/bridge/ui.html",
    "android-app/apk/app/src/main/java/com/museclaw/app/MainActivity.kt",
    "android-app/apk/build_manual.py",
    "android-app/apk/app/build.gradle.kts",
    "android-app/bridge/bridge.py",
    "android-app/e2e_gate.sh",
    "android-app/cleanup_gate_messages.py",
]

KEY_RE = re.compile(r"sk-or-v1-[A-Za-z0-9]{20,}")
SHA_RE = re.compile(r"SHA: ([0-9a-f]{40})")


def log(msg):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S %Z')} {msg}"
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def gh(tool, name, args):
    cmd = [CLI, tool, "--name", name,
           "--arguments-json", json.dumps(args), "--account", ACCOUNT]
    rc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    return rc.returncode, rc.stdout, rc.stderr


def get_sha(path):
    rc, out, _ = gh("call-read-tool", "get_file_contents",
                    {"owner": OWNER, "repo": REPO, "path": path, "ref": "main"})
    if rc != 0:
        return None
    try:
        data = json.loads(out)
        text = (data.get("result", {}).get("content") or [{}])[0].get("text", "")
    except Exception:
        return None
    m = SHA_RE.search(text or "")
    return m.group(1) if m else None


def main():
    log("push mic-race 1.2.3 + gate dry-run started")
    token = open(HOME + "/workspace/android-app/bridge/token.txt",
                 encoding="utf-8").read().strip()
    paths_file = "/tmp/push_v123_race_paths.txt"
    with open(paths_file, "wb") as pf:
        for repo_path in FILES:
            local = HOME + "/workspace/" + repo_path
            with open(local, encoding="utf-8") as fh:
                content = fh.read()
            if KEY_RE.search(content):
                log(f"ABORT {repo_path}: secret-scan FAILED (OpenRouter-key pattern)")
                sys.exit(1)
            if token and token in content:
                log(f"ABORT {repo_path}: secret-scan FAILED (bridge token value present)")
                sys.exit(1)
            log(f"{repo_path}: secret-scan clean ({len(content)} chars)")
            pf.write(repo_path.encode() + b"\0")
    before = {p: get_sha(p) for p in FILES}
    for p, s in before.items():
        log(f"{p}: current SHA = {s or '(not in repo — create)'}")
    cmd = [CLI, "push-files", "--owner", OWNER, "--repo", REPO,
           "--branch", "main",
           "--message", "v1.2.3: one tap races native MediaRecorder bridge vs WebView getUserMedia (first success wins, silent switch, no error toast even if both fail); gate checks dry-run (chat/upload/voice) so no test message ever lands in the live chat; targeted cleanup of old gate messages",
           "--source-dir", HOME + "/workspace",
           "--paths-file", paths_file, "--account", ACCOUNT]
    rc = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    log(f"push-files rc={rc.returncode} out={rc.stdout[:500]} err={rc.stderr[:500]}")
    if rc.returncode != 0:
        log("FAILED push-files — stopping")
        sys.exit(1)
    time.sleep(3)
    changed = 0
    for p, old in before.items():
        new = get_sha(p)
        log(f"{p}: verified SHA after push = {new}")
        if new and new != old:
            changed += 1
        elif old and new == old:
            log(f"WARNING {p}: SHA unchanged after push (content may already match)")
    # Local blob SHAs for the report (git hash-object on the same bytes).
    for p in FILES:
        r = subprocess.run(["git", "hash-object", HOME + "/workspace/" + p],
                           capture_output=True, text=True)
        log(f"{p}: local git hash-object = {r.stdout.strip()}")
    log(f"push mic-race 1.2.3 DONE — {changed}/{len(FILES)} files changed on main")
    print(f"CHANGED={changed} TOTAL={len(FILES)}")


if __name__ == "__main__":
    main()
