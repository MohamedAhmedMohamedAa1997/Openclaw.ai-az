#!/usr/bin/env python3
"""VM relay client: one persistent wss:// to the Cloudflare DO relay, and
forwards multiplexed HTTP + desktop-WebSocket traffic to the local bridge.

Control socket: wss://museclaw-door.museclaw.workers.dev/__relay
  (through the sandbox CONNECT proxy; header X-Relay-Secret = bridge token).
HTTP: {"type":"req", id, method, path, headers, body_b64} -> ack immediately,
  run against http://127.0.0.1:18791, reply {"type":"res", id, status, headers,
  body_b64} (or {"type":"err", id} if the bridge is unreachable).
Desktop WS: {"type":"ws-open", session, path} -> open ws://127.0.0.1:18791<path>;
  frames both ways as {"type":"ws-frame", session, data_b64};
  {"type":"ws-close", session} closes the bridge side.
Auto-reconnect with backoff (1s..30s). Logs method/path/status only — never
headers, bodies, query strings, or the token (the desktop ticket is redacted
from every logged path, like the bridge does).
"""
import base64
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import websocket

DOOR = "wss://museclaw-door.museclaw.workers.dev/__relay"
BRIDGE = "http://127.0.0.1:18791"
TOKEN_FILE = os.path.expanduser("~/workspace/android-app/bridge/token.txt")

# Headers that must never be forwarded to the bridge (hop-by-hop or set by
# urllib itself). Everything else (incl. Authorization) goes through verbatim.
DROP_HEADERS = {
    "host", "connection", "keep-alive", "transfer-encoding", "content-length",
    "accept-encoding", "upgrade", "sec-websocket-key", "sec-websocket-version",
    "sec-websocket-protocol", "sec-websocket-extensions",
}


def log(*a):
    print(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "[relay]", *a, flush=True)


def redact_path(path):
    """Drop the query string; redact a desktop WS ticket if present."""
    p = (path or "").split("?", 1)[0]
    parts = p.split("/")
    if len(parts) > 3 and parts[1] == "desktop" and parts[2] == "ws":
        return "/desktop/ws/[ticket]"
    return p


def read_token():
    with open(TOKEN_FILE) as f:
        return f.read().strip()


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


class RelayClient:
    def __init__(self):
        self.ws = None
        self.send_lock = threading.Lock()
        self.sessions = {}  # session id -> bridge websocket
        self.sessions_lock = threading.Lock()
        self.executor = ThreadPoolExecutor(max_workers=8)
        self.running = True

    def send(self, obj):
        data = json.dumps(obj)
        with self.send_lock:
            if self.ws is not None:
                self.ws.send(data)

    def bridge_http(self, method, path, headers, body):
        url = BRIDGE + path
        h = {k: v for k, v in headers.items() if k.lower() not in DROP_HEADERS}
        req = urllib.request.Request(
            url, data=body if body else None, method=method, headers=h
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()
        except Exception:
            return None

    def handle_req(self, msg):
        rid = msg["id"]
        self.send({"type": "ack", "id": rid})  # ack before doing the work
        try:
            body = base64.b64decode(msg.get("body_b64") or "")
        except Exception:
            body = b""
        r = self.bridge_http(msg["method"], msg["path"], msg.get("headers") or {}, body)
        if r is None:
            log("req", msg["method"], redact_path(msg["path"]), "-> bridge unreachable")
            self.send({"type": "err", "id": rid})
            return
        status, headers, data = r
        log("req", msg["method"], redact_path(msg["path"]), "->", status, len(data), "bytes")
        self.send({
            "type": "res", "id": rid, "status": status, "headers": headers,
            "body_b64": base64.b64encode(data).decode(),
        })

    def bridge_ws_recv_loop(self, session, bws):
        try:
            while self.running:
                data = bws.recv()
                if isinstance(data, str):
                    data = data.encode()
                self.send({
                    "type": "ws-frame", "session": session,
                    "data_b64": base64.b64encode(data).decode(),
                })
        except Exception:
            pass
        finally:
            with self.sessions_lock:
                if self.sessions.get(session) is bws:
                    del self.sessions[session]
            try:
                bws.close()
            except Exception:
                pass
            self.send({"type": "ws-close", "session": session})
            log("ws session", session, "closed")

    def handle_ws_open(self, msg):
        session, path = msg["session"], msg["path"]
        try:
            bws = websocket.create_connection(
                "ws://127.0.0.1:18791" + path, timeout=10
            )
        except Exception as e:
            log("ws-open", session, redact_path(path), "FAILED", type(e).__name__)
            self.send({"type": "ws-close", "session": session})
            return
        with self.sessions_lock:
            self.sessions[session] = bws
        log("ws-open", session, redact_path(path))
        threading.Thread(
            target=self.bridge_ws_recv_loop, args=(session, bws), daemon=True
        ).start()

    def handle_ws_frame(self, msg):
        with self.sessions_lock:
            bws = self.sessions.get(msg["session"])
        if not bws:
            return
        try:
            bws.send_binary(base64.b64decode(msg.get("data_b64") or ""))
        except Exception:
            pass

    def handle_ws_close(self, msg):
        with self.sessions_lock:
            bws = self.sessions.pop(msg["session"], None)
        if bws:
            try:
                bws.close()
            except Exception:
                pass
            log("ws-close", msg["session"])

    def dispatch(self, raw):
        try:
            msg = json.loads(raw if isinstance(raw, str) else raw.decode())
        except Exception:
            log("bad message, ignoring")
            return
        t = msg.get("type")
        if t == "req":
            self.executor.submit(self.handle_req, msg)
        elif t == "ws-open":
            threading.Thread(target=self.handle_ws_open, args=(msg,), daemon=True).start()
        elif t == "ws-frame":
            self.handle_ws_frame(msg)
        elif t == "ws-close":
            self.handle_ws_close(msg)

    def close_sessions(self):
        with self.sessions_lock:
            sessions = list(self.sessions.values())
            self.sessions.clear()
        for bws in sessions:
            try:
                bws.close()
            except Exception:
                pass

    def keepalive_loop(self):
        """Ping the DO every 15 s so the control socket never idles out.
        A failed ping means the socket is dead: close it so the recv loop
        raises and the client reconnects."""
        while self.running:
            time.sleep(15)
            ws = self.ws
            if ws is None:
                continue
            try:
                with self.send_lock:
                    ws.send(json.dumps({"type": "ping"}))
            except Exception:
                log("keepalive ping failed; closing socket")
                try:
                    ws.close()
                except Exception:
                    pass
                return

    def run_once(self):
        token = read_token()
        ws = websocket.create_connection(
            DOOR, header={"X-Relay-Secret": token}, timeout=30, **proxy_kwargs()
        )
        self.ws = ws
        log("connected to relay")
        try:
            while self.running:
                try:
                    raw = ws.recv()
                except websocket.WebSocketTimeoutException:
                    # Idle, not dead: the keepalive ping proves liveness.
                    continue
                self.dispatch(raw)
        finally:
            self.ws = None
            self.close_sessions()
            try:
                ws.close()
            except Exception:
                pass
            log("relay socket closed")

    def run(self):
        threading.Thread(target=self.keepalive_loop, daemon=True).start()
        backoff = 1
        while self.running:
            t0 = time.time()
            try:
                self.run_once()
            except Exception as e:
                log("relay error:", type(e).__name__, str(e)[:200])
            if not self.running:
                break
            # A long-lived connection means the drop was transient: reset
            # the backoff so the next reconnect stays fast instead of
            # growing to 30 s while the socket keeps dropping.
            if time.time() - t0 > 30:
                backoff = 1
            log("reconnecting in", backoff, "s")
            time.sleep(backoff)
            backoff = min(backoff * 2, 30)


def main():
    client = RelayClient()
    try:
        client.run()
    except KeyboardInterrupt:
        client.running = False
    return 0


if __name__ == "__main__":
    sys.exit(main())
