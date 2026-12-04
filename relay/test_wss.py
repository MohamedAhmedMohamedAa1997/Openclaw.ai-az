#!/usr/bin/env python3
"""Feasibility probe: open wss:// to *.workers.dev THROUGH the sandbox proxy.

Usage: python3 test_wss.py [wss-url]
Default URL is the echo test worker. Reads the proxy (with credentials)
from HTTPS_PROXY/https_proxy env only; nothing is printed except the
echo results and any error. Exit 0 on text+binary echo success.
"""
import os
import sys
import urllib.parse

import websocket

URL = sys.argv[1] if len(sys.argv) > 1 else "wss://museclaw-relay-test.museclaw.workers.dev/echo"


def main():
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or ""
    if not proxy:
        print("FAIL: no HTTPS_PROXY in environment")
        return 1
    p = urllib.parse.urlparse(proxy)
    auth = None
    if p.username:
        auth = (urllib.parse.unquote(p.username), urllib.parse.unquote(p.password or ""))
    print("connecting", URL, "via proxy", p.hostname, p.port or 3128)
    try:
        ws = websocket.create_connection(
            URL,
            http_proxy_host=p.hostname,
            http_proxy_port=p.port or 3128,
            http_proxy_auth=auth,
            timeout=25,
        )
    except Exception as e:
        print("FAIL: connect error:", type(e).__name__, e)
        return 1
    try:
        ws.send("hello-relay")
        got = ws.recv()
        print("text echo:", repr(got))
        if got != "hello-relay":
            print("FAIL: text echo mismatch")
            return 1
        ws.send_binary(b"\x00\x01\x02binary")
        got2 = ws.recv()
        print("binary echo:", repr(got2))
        if got2 != b"\x00\x01\x02binary":
            print("FAIL: binary echo mismatch")
            return 1
        print("OK: wss through proxy works (text + binary)")
        return 0
    except Exception as e:
        print("FAIL: echo error:", type(e).__name__, e)
        return 1
    finally:
        try:
            ws.close()
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(main())
