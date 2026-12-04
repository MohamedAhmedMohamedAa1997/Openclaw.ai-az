#!/usr/bin/env python3
"""Controlled live server-control test THROUGH THE BRIDGE (the app's path).

Exercises the Server screen's controls end to end against the live server:
  1. restart -> gateway + proxy come back up
  2. stop    -> gateway + proxy go down, bridge stays up, status shows stopped
  3. start   -> gateway + proxy come back up
Leaves the server RUNNING at the end (a final ensure-up issues start if
anything is still down). Reads the bridge token from the 0600 file; never
prints it. Exit 0 only if every step passes.
"""
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

TOKEN = Path("/home/hatch/workspace/android-app/bridge/token.txt").read_text().strip()
BASE = "http://127.0.0.1:18791"
PASS = 0
FAIL = 0


def check(name, cond):
    global PASS, FAIL
    print(("PASS: " if cond else "FAIL: ") + name, flush=True)
    if cond:
        PASS += 1
    else:
        FAIL += 1


def api(method, path, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        BASE + path, data=data, method=method,
        headers={"Authorization": "Bearer " + TOKEN,
                 "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read())
        except Exception:
            return exc.code, {}
    except Exception as exc:
        return 0, {"error": type(exc).__name__}


def status():
    st, body = api("GET", "/api/status")
    return body if st == 200 else {}


def wait_for(label, cond, timeout, interval=15):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            if cond(status()):
                print(f"  {label} after {time.time() - t0:.0f}s", flush=True)
                return True
        except Exception:
            pass
        time.sleep(interval)
    print(f"  {label} TIMEOUT after {timeout}s", flush=True)
    return False


def server_cmd(cmd):
    st, body = api("POST", "/api/server", {"command": cmd})
    print(f"  command {cmd}: HTTP {st} -> {str(body)[:120]}", flush=True)
    return st == 200 and body.get("ok")


print("== step 1: restart ==", flush=True)
check("restart command accepted", server_cmd("restart"))
check("gateway + proxy back up after restart",
      wait_for("up", lambda d: d.get("gatewayUp") and d.get("proxyUp"), 300))

print("== step 2: stop ==", flush=True)
check("stop command accepted", server_cmd("stop"))
check("gateway + proxy down after stop",
      wait_for("down", lambda d: not d.get("gatewayUp") and not d.get("proxyUp"), 180))
st, _ = api("GET", "/healthz")
check("bridge itself stays up while server stopped", st == 200)
check("status reports stopped flag", status().get("stopped") is True)

print("== step 3: start ==", flush=True)
check("start command accepted", server_cmd("start"))
check("gateway + proxy back up after start",
      wait_for("up", lambda d: d.get("gatewayUp") and d.get("proxyUp"), 300))

print("== ensure-up safety net ==", flush=True)
d = status()
if not (d.get("gatewayUp") and d.get("proxyUp")):
    print("  server still down — issuing start again", flush=True)
    server_cmd("start")
    wait_for("up", lambda x: x.get("gatewayUp") and x.get("proxyUp"), 300)
d = status()
check("server left RUNNING", bool(d.get("gatewayUp") and d.get("proxyUp")))

print(f"----------------------------------------\nPASS={PASS} FAIL={FAIL}", flush=True)
sys.exit(0 if FAIL == 0 else 1)
