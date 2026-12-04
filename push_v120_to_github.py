#!/usr/bin/env python3
"""Push v1.2.0 sources to the Muse-Claw GitHub repo.

Owner: MohamedAhmedMohamedAa1997, repo: Openclaw.ai-az,
account: c50c1fc964604a87b3d4075beaa6d8e4.
Uses `github push-files` (NOT call-tool — the 128 KB single-arg limit broke
v1.0.9's push once ui.html passed ~100 KB escaped).
Files: everything that changed in v1.2.0 (voice notes + model search).
Secret-scan first (a real OpenRouter key looks like sk-or-v1-<20+ alnum>;
placeholders and startswith("sk-or-") code checks are fine).
Logs to ~/workspace/android-app/push_v120.log. No token/key value is ever
printed or logged.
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
LOG = HOME + "/workspace/android-app/push_v120.log"

# Repo-relative paths (source-dir is ~/workspace).
FILES = [
    "android-app/bridge/ui.html",
    "android-app/bridge/bridge.py",
    "android-app/bridge/voice_test.py",
    "android-app/bridge/autoswitch_test.py",
    "android-app/bridge/bin/claw",
    "android-app/apk/build_manual.py",
    "android-app/launch_gate.sh",
    "android-app/e2e_gate.sh",
    "android-app/apk/app/src/main/java/com/museclaw/app/MainActivity.kt",
    "android-app/apk/app/src/main/AndroidManifest.xml",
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
    log("push v1.2.0 started")
    paths_file = "/tmp/push_v120_paths.txt"
    with open(paths_file, "wb") as pf:
        for repo_path in FILES:
            local = HOME + "/workspace/" + repo_path
            with open(local, encoding="utf-8") as fh:
                content = fh.read()
            if KEY_RE.search(content):
                log(f"ABORT {repo_path}: secret-scan FAILED (real-key pattern found)")
                sys.exit(1)
            log(f"{repo_path}: secret-scan clean ({len(content)} chars)")
            pf.write(repo_path.encode() + b"\0")
    before = {p: get_sha(p) for p in FILES}
    for p, s in before.items():
        log(f"{p}: current SHA = {s or '(not in repo — create)'}")
    cmd = [CLI, "push-files", "--owner", OWNER, "--repo", REPO,
           "--branch", "main",
           "--message", "v1.2.0: voice-note replies (Achird/Charon) + model search + auto-switch all models + terminal claw helpers + OpenClaw in-app controls",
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
    log(f"push v1.2.0 DONE — {changed}/{len(FILES)} files changed on main")
    print(f"CHANGED={changed} TOTAL={len(FILES)}")


if __name__ == "__main__":
    main()
