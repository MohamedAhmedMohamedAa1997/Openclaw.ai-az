#!/usr/bin/env python3
"""Test helper: run one agent job against the local bridge and poll to completion.
Usage: agent_test.py '<arabic text>' [file_id] [--timeout SECONDS]
Prints job id, status, steps, requests used, and the final reply.
"""
import json
import sys
import time
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:18791"
TOKEN = Path("/home/hatch/workspace/android-app/bridge/token.txt").read_text().strip()


def call(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Authorization", "Bearer " + TOKEN)
    if data:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    timeout = 180
    for a in sys.argv[1:]:
        if a.startswith("--timeout="):
            timeout = int(a.split("=", 1)[1])
    if not args:
        print("usage: agent_test.py '<text>' [file_id]")
        return 2
    text = args[0]
    body = {"text": text}
    if len(args) > 1:
        body["file_id"] = args[1]
    d = call("POST", "/api/agent", body)
    job_id = d["job_id"]
    print("job:", job_id)
    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(4)
        job = call("GET", f"/api/agent/job?id={job_id}")["job"]
        steps = [(s["label"], s["status"]) for s in job.get("steps", [])]
        print(f"[{job['status']}] req={job.get('requests_used')} steps={steps}")
        if job["status"] not in ("running", "needs_confirmation"):
            print("STATUS:", job["status"])
            if job.get("pending_action"):
                print("PENDING:", json.dumps(job["pending_action"], ensure_ascii=False))
            print("REPLY:", job.get("reply") or "")
            if job.get("error"):
                print("ERROR:", job["error"])
            return 0
        if job["status"] == "needs_confirmation":
            print("!! needs confirmation — stopping poll, job left paused")
            return 3
    print("TIMEOUT waiting for job")
    return 4


if __name__ == "__main__":
    raise SystemExit(main())
