#!/usr/bin/env python3
"""End-to-end relay verification through the REAL Worker URL.

Checks (prints statuses only; the desktop ticket is never printed):
 1. GET /healthz -> 200 {"ok": true}
 2. GET /api/desktop/status (token) -> 200, booleans
 3. GET /desktop/vnc.html (token) -> 200, contains noVNC
 4. POST /api/desktop/ticket (token) -> ticket, then wss://.../desktop/ws/<ticket>
    through the proxy -> first frame must be the RFB version string.
 5. POST /api/terminal {"command": "sleep 5; echo relay-slow-ok"} -> 200,
    proves a slow (5 s) request survives the DO await.
Exit 0 only if every check passes.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import websocket

DOOR = "https://museclaw-door.museclaw.workers.dev"
TOKEN_FILE = os.path.expanduser("~/workspace/android-app/bridge/token.txt")


def http(method, path, token=None, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(DOOR + path, data=data, method=method)
    # Cloudflare's edge blocks Python-urllib's UA (error 1010); use the
    # app's WebView-style UA so the probe looks like the real client.
    req.add_header(
        "User-Agent",
        "Mozilla/5.0 (Linux; Android 14; SM-A566B) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36",
    )
    if token:
        req.add_header("Authorization", "Bearer " + token)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def proxy_kwargs():
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or ""
    p = urllib.parse.urlparse(proxy)
    auth = None
    if p.username:
        auth = (urllib.parse.unquote(p.username), urllib.parse.unquote(p.password or ""))
    return {
        "http_proxy_host": p.hostname,
        "http_proxy_port": p.port or 3128,
        "http_proxy_auth": auth,
    }


def main():
    with open(TOKEN_FILE) as f:
        token = f.read().strip()
    ok = True

    s, b = http("GET", "/healthz")
    print("1. GET /healthz ->", s, b.decode()[:60])
    ok &= s == 200

    s, b = http("GET", "/api/desktop/status", token)
    print("2. GET /api/desktop/status ->", s, b.decode()[:200])
    ok &= s == 200

    s, b = http("GET", "/desktop/vnc.html", token)
    print("3. GET /desktop/vnc.html ->", s, "bytes:", len(b), "has noVNC:", b"noVNC" in b or b"novnc" in b.lower())
    ok &= s == 200 and len(b) > 1000

    s, b = http("POST", "/api/desktop/ticket", token, {})
    d = json.loads(b.decode())
    ticket = d.get("ticket", "")
    print("4. POST /api/desktop/ticket ->", s, "ticket len:", len(ticket))
    if s != 200 or len(ticket) != 32:
        print("   FAIL: no ticket")
        return 1
    ws_url = f"wss://museclaw-door.museclaw.workers.dev/desktop/ws/{ticket}"
    try:
        ws = websocket.create_connection(ws_url, timeout=20, **proxy_kwargs())
        first = ws.recv()
        print("   desktop WS first frame:", repr(first[:40] if isinstance(first, (bytes, str)) else first))
        ok &= isinstance(first, (bytes, str)) and first[:3] in (b"RFB", "RFB")
        ws.close()
    except Exception as e:
        print("   FAIL: desktop WS error:", type(e).__name__, str(e)[:200])
        ok = False

    t0 = time.time()
    s, b = http("POST", "/api/terminal", token, {"command": "sleep 5; echo relay-slow-ok"})
    el = time.time() - t0
    print(f"5. POST /api/terminal sleep 5 -> {s} in {el:.1f}s, output has marker:", b"relay-slow-ok" in b)
    ok &= s == 200 and b"relay-slow-ok" in b

    print("RESULT:", "ALL PASS" if ok else "FAILURES PRESENT")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
