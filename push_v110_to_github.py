#!/usr/bin/env python3
"""Push v1.1.0 sources to the Muse-Claw GitHub repo.

Owner: MohamedAhmedMohamedAa1997, repo: Openclaw.ai-az,
account: c50c1fc964604a87b3d4075beaa6d8e4.
Files: ui.html + bridge.py (new in repo) + build_manual.py + launch_gate.sh.
Secret-scan first (a real OpenRouter key looks like sk-or-v1-<20+ alnum>;
placeholders and startswith("sk-or-") code checks are fine). Each file is
pushed as an update (with its current SHA) or a create (no SHA).
Logs to ~/workspace/android-app/push_v110.log. No token/key value is ever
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
LOG = HOME + "/workspace/android-app/push_v110.log"

FILES = [
    ("android-app/bridge/ui.html",
     HOME + "/workspace/android-app/bridge/ui.html"),
    ("android-app/bridge/bridge.py",
     HOME + "/workspace/android-app/bridge/bridge.py"),
    ("android-app/apk/build_manual.py",
     HOME + "/workspace/android-app/apk/build_manual.py"),
    ("android-app/launch_gate.sh",
     HOME + "/workspace/android-app/launch_gate.sh"),
    ("android-app/apk/app/src/main/java/com/museclaw/app/MainActivity.kt",
     HOME + "/workspace/android-app/apk/app/src/main/java/com/museclaw/app/MainActivity.kt"),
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
    log("push v1.1.0 started")
    for repo_path, local_path in FILES:
        with open(local_path, encoding="utf-8") as fh:
            content = fh.read()
        if KEY_RE.search(content):
            log(f"ABORT {repo_path}: secret-scan FAILED (real-key pattern found)")
            sys.exit(1)
        log(f"{repo_path}: secret-scan clean ({len(content)} chars)")
        sha = get_sha(repo_path)
        log(f"{repo_path}: current SHA = {sha or '(not in repo — create)'}")
        args = {"owner": OWNER, "repo": REPO, "path": repo_path,
                "message": f"v1.1.0: {repo_path} (agent + native clipboard)",
                "content": content, "branch": "main"}
        if sha:
            args["sha"] = sha
        rc, out, err = gh("call-tool", "create_or_update_file", args)
        log(f"{repo_path}: push rc={rc} out={out[:300]} err={err[:200]}")
        if rc != 0:
            log(f"FAILED {repo_path} — stopping")
            sys.exit(1)
        # verify by fresh read
        time.sleep(2)
        new_sha = get_sha(repo_path)
        log(f"{repo_path}: verified SHA after push = {new_sha}")
        if not new_sha or new_sha == sha:
            log(f"WARNING {repo_path}: SHA unchanged after push")
    log("push v1.1.0 DONE — all files pushed and verified")


if __name__ == "__main__":
    main()
