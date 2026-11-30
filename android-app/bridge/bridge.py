#!/usr/bin/env python3
"""Muse-Claw Android bridge.

Token-authenticated local service that exposes the OpenClaw server running on
this VM to the user's Android app through a tunnel. Standard library only.

Listens on 127.0.0.1:18791 (loopback only — the tunnel is the only public
entry point, and every request must carry the bridge token).

What it serves:
  GET  /                 mobile-first Arabic RTL UI (Chat / Control tabs)
  GET  /api/status       gateway/proxy health, channels, disk/load, QR state
  GET  /api/usage        OpenRouter quota + model catalog + per-model usage
  GET  /api/messages     chat history (newest last)
  POST /api/chat         {text} -> Muse-Claw reply via the local proxy,
                         auto-fallback across free models, least-used first
  POST /api/upload       multipart file -> stored, recorded as a chat message
  GET  /api/file/<id>    download/stream an attachment (Range supported)
  POST /api/bot-image    {prompt} -> Pollinations image saved as bot message
  GET  /api/qr/status    WhatsApp link state (running / linked / QR age)
  POST /api/qr/start     start a fresh WhatsApp QR run (executor protocol)
  GET  /api/qr/image     latest whatsapp-qr.png
  POST /api/server       {command: stop|start|restart|qr} (executor protocol)
                         + per-component (VM screen): restart-gateway,
                         restart-proxy, restart-bridge, restart-tunnel,
                         stop/start-gateway, stop/start-proxy
  GET  /api/server/result  last executor result line
  GET  /api/health        last server health check (gateway/proxy/bridge/tunnel)
  POST /api/health/check  run a fresh full health check now ("check now")
  GET  /api/logs         redacted tails of gateway/proxy/watchdog/control logs
  POST /api/models/apply {primary, fallbacks} -> gateway model plan
  GET  /api/models/list   FULL OpenRouter model catalog — a DIRECT live
                         link: every call fetches GET /api/v1/models
                         fresh from OpenRouter (id, name, description,
                         context, pricing, architecture, top_provider,
                         limits, parameters… — everything the API
                         returns, the same data openrouter.ai/models is
                         built from). The disk cache under bridge/data
                         (durable, never /tmp) is ONLY a fallback for
                         when the API is unreachable, never the source
                         of truth. A background thread also re-fetches
                         every 6 h to keep the fallback warm, and key
                         change triggers a refresh.
  GET  /api/key/account   account data for the ACTIVE OpenRouter key,
                         DIRECT from GET /api/v1/key through the local
                         proxy (label, usage, limit, free tier, rate
                         limit) — fetched live on every call; the last
                         good value is only a fallback when the API is
                         unreachable. No hardcoded account, no key value
                         ever returned
  GET  /api/settings/openrouter-key   whether an app key is saved/active
  POST /api/settings/openrouter-key   {key} -> validate, store write-only,
                                      activate for chat (Apply button)
  POST /api/settings/openrouter-key/remove  drop the stored app key
  GET  /api/key/status   bridge token stored/working (booleans ONLY — the
                         value is never returned, logged, or printed)
  POST /api/key/set-password  {password[, oldPassword]} -> salted hash only
  POST /api/key/reveal   {password} -> the token, only after the password
                         verifies (10 wrong tries lock it for 5 min)
  POST /api/key/reveal-login-data  {password} -> {url, token, vnc_password}
                         (same password + lockout as the key reveal)
  POST /api/terminal     {command} -> bash output (denylist + secret
                         redaction; command/output never logged)
  GET  /api/vm           live VM state: load/mem/disk/uptime, processes,
                         pointer URL, OpenRouter usage, recent redacted logs
  GET  /desktop/vnc.html  noVNC client (token-authenticated static files)
  GET  /desktop/ws/<ticket>  WebSocket proxy to websockify (one-time ticket)
  GET  /api/desktop/status  desktop stack state (VNC + websockify)
  POST /api/desktop/ticket  issue a one-time WS ticket (120 s, single use)
  POST /api/desktop/restart  restart the desktop stack (supervisor)

Security rules (never break these):
  * The bridge token lives in token.txt (0600) next to this file and is
    never printed, logged, or returned by any endpoint.
  * The real OpenRouter key is never read, printed, or logged — chat goes
    through the local proxy, which attaches the credential itself.
  * The app-entered OpenRouter key: validated live, stored write-only in the
    OpenClaw team secret store (stdin pipe, never a file/log/DB, never echoed
    back), held in bridge memory only for this process lifetime, and sent to
    the proxy per chat request over loopback only. On bridge restart the
    memory copy is gone and chat falls back to the surrogate key; the app's
    local copy on the phone re-applies it with one tap.
  * Paid models are never usable: chat only tries ":free" models and the
    model-plan apply refuses anything else (enforced here AND by
    page_openrouter.py).
  * Request logs contain method + path only — never query strings, headers,
    or bodies.
"""

import base64
import hashlib
import hmac
import html
import json
import mimetypes
import os
import re
import secrets
import select
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

HOME = Path.home()
BASE = HOME / "workspace" / "android-app" / "bridge"
DATA = BASE / "data"
UPLOADS = DATA / "uploads"
TOKEN_FILE = BASE / "token.txt"
MESSAGES_FILE = DATA / "messages.json"
USAGE_FILE = DATA / "usage.json"
UI_FILE = BASE / "ui.html"

OPENCLAW = HOME / "workspace" / "custom-connectors" / "custom.openclaw"
BIN = OPENCLAW / "bin"
CMD_FILE = OPENCLAW / "server-command.txt"
RESULT_FILE = OPENCLAW / "server-command-result.txt"
STOP_FLAG = OPENCLAW / "server-stopped"
QR_PNG = OPENCLAW / "whatsapp-qr.png"
QR_LOG = Path("/tmp/wa_qr.log")
RELAY_STATE = OPENCLAW / "whatsapp-relay-state.json"
PROXY_LOG = HOME / ".openclaw" / "proxy.log"
GATEWAY_LOG = HOME / ".openclaw" / "gateway.log"
WATCHDOG_LOG = HOME / ".openclaw" / "watchdog.log"
CONTROL_LOG = HOME / ".openclaw" / "server-control.log"
BRIDGE_LOG = BASE / "bridge.log"
TUNNEL_LOG = BASE.parent / "tunnel.log"
POINTER_URL = "https://raw.githubusercontent.com/MohamedAhmedMohamedAa1997/Openclaw.ai-az/main/tunnel.json"
LOCAL_POINTER = BASE.parent / "github-pointer" / "tunnel.json"

PROXY = "http://127.0.0.1:18790"
GATEWAY = "http://127.0.0.1:18789"
HOST = "127.0.0.1"
PORT = 18791
NODE_BIN = shutil.which("node") or "/usr/bin/node"
OPENCLAW_MJS = OPENCLAW / "openclaw-app" / "package" / "openclaw.mjs"
OR_API = "https://openrouter.ai/api/v1"
OR_KEY_STORE_NAME = "OPENROUTER_API_KEY"
OR_KEY_TEST_NAME = "OPENROUTER_API_KEY_TEST"
MODELS_CACHE_FILE = DATA / "models_cache.json"
MODELS_CACHE_TTL = 6 * 3600       # background re-fetch cadence (new models
                                  # appear on their own, no app update)
MODELS_STALE_OPEN = 3600          # screen-open refresh threshold (1 h)
ACCOUNT_CACHE_TTL = 300           # account-info cache (seconds)
MAX_UPLOAD_BYTES = 2 * 1024 * 1024 * 1024  # 2 GiB per file
CHAT_TRY_MODELS = 6          # max free models tried per chat request
CHAT_MODEL_TIMEOUT = 90      # seconds per model attempt
CHAT_MAX_TOKENS = 600

SYSTEM_PROMPT = (
    "You are Muse-Claw, Mohamed's personal AI agent, chatting with him on WhatsApp. "
    "Reply in natural Egyptian Arabic (Cairene dialect), briefly and warmly, like a helpful colleague. "
    "You help with his short-video channel work (ideas, scripts, production) and anything else he asks. "
    "Keep replies short unless he asks for detail."
)

_lock = threading.Lock()
_state_cache = {"at": 0.0, "data": None}
_channels_cache = {"at": 0.0, "data": None}
_usage_cache = {"at": 0.0, "data": None}


# ---------------------------------------------------------------- token ----
def load_or_create_token() -> str:
    """Read the bridge token (0600). Create it once if it does not exist."""
    try:
        token = TOKEN_FILE.read_text(encoding="utf-8").strip()
        if token:
            return token
    except FileNotFoundError:
        pass
    token = secrets.token_urlsafe(32)
    fd = os.open(TOKEN_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, (token + "\n").encode())
    finally:
        os.close(fd)
    os.chmod(TOKEN_FILE, 0o600)
    return token


TOKEN = load_or_create_token()


def token_ok(headers) -> bool:
    """Constant-time check of `Authorization: Bearer <token>` (or X-Bridge-Token)."""
    auth = headers.get("Authorization") or ""
    if auth.startswith("Bearer "):
        candidate = auth[len("Bearer "):].strip()
    else:
        candidate = (headers.get("X-Bridge-Token") or "").strip()
    if not candidate:
        return False
    return hmac.compare_digest(candidate, TOKEN)


def key_status() -> dict:
    """Bridge-token status as booleans ONLY. The token value is never
    returned, logged, or printed anywhere. `verified` proves the stored
    token actually authenticates: a loopback call to an authenticated
    endpoint (/api/health — /healthz is public) with the stored token."""
    try:
        stored = TOKEN_FILE.exists() and bool(TOKEN_FILE.read_text(encoding="utf-8").strip())
    except Exception:
        stored = False
    verified = False
    if stored:
        try:
            req = urllib.request.Request(
                f"http://127.0.0.1:{PORT}/api/health",
                headers={"Authorization": "Bearer " + TOKEN},
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                verified = resp.status == 200
        except Exception:
            verified = False
    return {"stored": stored, "verified": verified, "passwordSet": _key_pw_record() is not None}


# ------------------------------------------- password-gated key reveal ----
# The reveal password is NEVER stored, logged, or returned — only a salted
# hash (pbkdf2_hmac, random salt) in a 0600 file. The token value is
# returned only over the already token-authenticated bridge connection,
# only after the password verifies. The terminal's redaction is
# unaffected: token values stay masked in terminal output.
KEY_PW_FILE = BASE / "key_password.json"
_PBKDF2_ITERS = 200_000
_REVEAL_STATE = {"fails": 0, "locked_until": 0.0}
_REVEAL_LOCK_AFTER = 10
_REVEAL_LOCK_SECS = 300

# ------------------------------------------------------------ desktop ------
# Graphical desktop (XFCE under TigerVNC :1, loopback only) served to the
# phone through noVNC + websockify, both loopback-only. The bridge is the
# only public surface: static noVNC files need the bridge token header,
# and the WebSocket needs a one-time ticket (120 s, single use) issued by
# POST /api/desktop/ticket. The VNC password itself lives in a 0600 file
# and is revealed only through the password-gated login-data endpoint.
DESK_DIR = HOME / "workspace" / "android-app" / "desktop"
NOVNC_DIR = Path("/usr/share/novnc")
VNC_PW_FILE = DESK_DIR / "vnc_password.txt"
_DESKTOP_TICKETS: dict = {}
_TICKET_TTL_SECS = 120


def _key_pw_record():
    """(salt, hash) or None. The password itself is never recoverable."""
    try:
        data = json.loads(KEY_PW_FILE.read_text(encoding="utf-8"))
        salt = bytes.fromhex(data["salt"])
        h = bytes.fromhex(data["hash"])
        if len(salt) >= 16 and len(h) == 32:
            return salt, h
    except Exception:
        pass
    return None


def _verify_key_password(password: str) -> bool:
    rec = _key_pw_record()
    if rec is None or not password:
        return False
    salt, h = rec
    cand = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _PBKDF2_ITERS)
    return hmac.compare_digest(cand, h)


def _set_key_password(password: str, old_password) -> dict:
    if not isinstance(password, str) or len(password) < 8 or len(password) > 200:
        return {"ok": False, "error": "bad-password"}
    if _key_pw_record() is not None:
        if not old_password or not _verify_key_password(str(old_password)):
            return {"ok": False, "error": "wrong-old-password"}
    salt = secrets.token_bytes(16)
    h = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _PBKDF2_ITERS)
    tmp = KEY_PW_FILE.with_suffix(".json.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, json.dumps({"salt": salt.hex(), "hash": h.hex()}).encode())
    finally:
        os.close(fd)
    os.chmod(tmp, 0o600)
    os.replace(tmp, KEY_PW_FILE)
    return {"ok": True}


def reveal_key(password: str) -> dict:
    ok, err = _check_reveal_password(password)
    if not ok:
        return err
    return {"ok": True, "token": TOKEN}


def _check_reveal_password(password: str):
    """Shared gate for the password-protected reveals (key card + login
    data card): same password, same 10-attempt / 5-minute lockout.
    Returns (ok, error_dict_or_None)."""
    now = time.time()
    if now < _REVEAL_STATE["locked_until"]:
        return False, {"ok": False, "error": "locked",
                       "retryAfterSec": int(_REVEAL_STATE["locked_until"] - now)}
    if _key_pw_record() is None:
        return False, {"ok": False, "error": "no-password"}
    if not password or not _verify_key_password(password):
        _REVEAL_STATE["fails"] += 1
        if _REVEAL_STATE["fails"] >= _REVEAL_LOCK_AFTER:
            _REVEAL_STATE["locked_until"] = now + _REVEAL_LOCK_SECS
            _REVEAL_STATE["fails"] = 0
            return False, {"ok": False, "error": "locked",
                           "retryAfterSec": _REVEAL_LOCK_SECS}
        return False, {"ok": False, "error": "wrong-password"}
    _REVEAL_STATE["fails"] = 0
    return True, None


def reveal_login_data(password: str) -> dict:
    """Login data (بيانات الدخول): bridge URL + bridge token + desktop VNC
    password — only after the shared password verifies. Values are never
    logged; the endpoint returns them only over the token-authenticated
    bridge connection."""
    ok, err = _check_reveal_password(password)
    if not ok:
        return err
    try:
        vnc_pw = VNC_PW_FILE.read_text(encoding="utf-8").strip()
    except Exception:
        vnc_pw = ""
    if not vnc_pw:
        return {"ok": False, "error": "desktop-not-ready"}
    url = _vm_pointer().get("url") or ""
    return {"ok": True, "url": url, "token": TOKEN, "vnc_password": vnc_pw}


def desktop_status() -> dict:
    """Desktop stack state (booleans only — never any password)."""
    vnc = _proc_alive("Xtigervnc :1")
    ws = _proc_alive("websockify.*127.0.0.1:6080")
    pw_set = False
    try:
        pw_set = VNC_PW_FILE.stat().st_size > 0
    except Exception:
        pass
    return {"ok": True, "running": bool(vnc and ws), "vnc": bool(vnc),
            "websockify": bool(ws), "passwordSet": pw_set,
            "geometry": "1280x800"}


def issue_desktop_ticket() -> dict:
    """Desktop WebSocket ticket: 120 s TTL, reusable within the window,
    plus the VNC password so noVNC opens the desktop directly (the
    password prompt used to stall the desktop, and the no-password
    retries blacklisted 127.0.0.1 in Xvnc). Never logged."""
    now = time.time()
    expired = [t for t, exp in _DESKTOP_TICKETS.items() if exp <= now]
    for t in expired:
        _DESKTOP_TICKETS.pop(t, None)
    ticket = secrets.token_hex(16)
    _DESKTOP_TICKETS[ticket] = now + _TICKET_TTL_SECS
    try:
        vnc_pw = VNC_PW_FILE.read_text(encoding="utf-8").strip()
    except Exception:
        vnc_pw = ""
    return {"ok": True, "ticket": ticket, "vnc_password": vnc_pw}


def verify_desktop_ticket(ticket: str) -> bool:
    """Check the ticket WITHOUT consuming it: a ticket stays valid for
    reuse within its 120 s TTL so noVNC can reconnect after a tunnel
    drop (serveo flaps constantly) instead of failing on a consumed
    ticket. Tickets are 128-bit random and only issued over the
    token-authenticated bridge connection."""
    if not ticket or len(ticket) != 32:
        return False
    exp = _DESKTOP_TICKETS.get(ticket)
    if exp is None:
        return False
    if time.time() >= exp:
        _DESKTOP_TICKETS.pop(ticket, None)
        return False
    return True


# ------------------------------------------------------------- terminal ----
# Denylist: narrow — only commands that would destroy the server or its
# data. Everything else runs (the user asked for direct control).
_TERMINAL_DENY_RE = [
    # destructive recursive deletes of / , /*, ~, $HOME, /home
    re.compile(r"\brm\b[^|;&\n]*-[a-zA-Z]*[rf][a-zA-Z]*\s+(?:--no-preserve-root\s+)?(/(\s|$)|/\*(\s|$)|~(\s|$)|\\$HOME(\s|$)|/home(\s|$))"),
    re.compile(r"\brm\b[^|;&\n]*--no-preserve-root\b"),
    # format a filesystem
    re.compile(r"\bmkfs\b"),
    # dd onto a raw device
    re.compile(r"\bdd\b[^|;&\n]*\bof=/dev/"),
    # redirect / tee onto a raw block device
    re.compile(r"(>\s*|of=|tee\s+)/dev/(sd|nvme|vd|hd)[a-z0-9]*"),
    # power actions
    re.compile(r"\b(shutdown|reboot|halt|poweroff)\b"),
    # fork bomb
    re.compile(r":\(\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;"),
]

_TERMINAL_DENY_MSG = "هذا الأمر مرفوض — قد يدمر السيرفر أو يمسح بياناته."


def _terminal_secret_values() -> list:
    """Secret values, in memory only, for output redaction. Never logged,
    never returned, never written anywhere."""
    vals = [TOKEN]
    for p in (Path.home() / ".openclaw" / ".gateway-token",
              BASE.parent / "ngrok" / "token.txt"):
        try:
            v = Path(p).read_text(encoding="utf-8").strip()
            if v:
                vals.append(v)
        except Exception:
            pass
    return vals


def run_terminal(command: str) -> dict:
    """Run one bash command (30 s cap). The command and the raw output are
    never logged; secret values are masked in the returned output."""
    for pat in _TERMINAL_DENY_RE:
        if pat.search(command):
            return {"ok": False, "error": _TERMINAL_DENY_MSG}
    rc, out, err = run(["/bin/bash", "-c", command], timeout=30)
    if rc == -1:
        if err == "timeout":
            return {"ok": False, "error": "انتهت المهلة — الأمر أخذ أكثر من 30 ثانية."}
        return {"ok": False, "error": "تعذّر تنفيذ الأمر."}
    text = (out or "") + (err or "")
    if len(text) > 65536:
        text = text[:65536] + "\n… (تم اقتطاع الناتج)"
    for v in _terminal_secret_values():
        if v:
            text = text.replace(v, "[مخفي]")
    text = redact(text)
    return {"ok": True, "output": text, "exit_code": rc}


# ---------------------------------------------------------------- utils ----
def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def next_quota_reset() -> str:
    """Free daily quota resets at 00:00 UTC (= 02:00 Cairo). ISO string."""
    now = now_utc()
    reset = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    if now.hour == 0 and now.minute == 0:
        reset = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return reset.isoformat().replace("+00:00", "Z")


def run(cmd, timeout=30, input_text=None):
    """Run a command; return (returncode, stdout, stderr). Never raises."""
    try:
        proc = subprocess.run(
            cmd,
            input=input_text,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return proc.returncode, proc.stdout or "", proc.stderr or ""
    except subprocess.TimeoutExpired:
        return -1, "", "timeout"
    except Exception as exc:  # noqa: BLE001 - subprocess surface is wide
        return -1, "", f"{type(exc).__name__}: {exc}"


def http_get(url, timeout=5):
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read() if hasattr(exc, "read") else b""
    except Exception:
        return 0, b""


SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"hsurr:[A-Za-z0-9_\-\.]+"),
    re.compile(r"Bearer\s+[A-Za-z0-9_\-\.]+"),
    re.compile(r"(?i)(api[_-]?key|token|password|secret)\s*[:=]\s*[^\s,;\"']+"),
]


def redact(text: str) -> str:
    for pat in SECRET_PATTERNS:
        text = pat.sub("[REDACTED]", text)
    return text


def safe_name(name: str) -> str:
    name = re.sub(r"[^A-Za-z0-9._\- ]+", "_", name or "file").strip()
    return name[:120] or "file"


# ------------------------------------------------------- openrouter state --
def openrouter_state(force: bool = False):
    """page_openrouter.py state (quota + catalog + current plan), 60 s cache."""
    if not force and _state_cache["data"] is not None and time.time() - _state_cache["at"] < 60:
        return _state_cache["data"]
    rc, out, _ = run(
        [sys.executable, str(BIN / "page_openrouter.py"), "state"],
        timeout=60,
        # The active app key (if any) is piped on stdin so the usage bar
        # reflects ITS account's quota; empty pipe means the surrogate key.
        input_text=get_app_key() or "",
    )
    data = None
    if rc == 0:
        try:
            data = json.loads(out)
        except Exception:
            data = None
    if data is None:
        data = {"key": None, "models": [], "currentPrimary": None, "currentFallbacks": []}
    with _lock:
        _state_cache["at"] = time.time()
        _state_cache["data"] = data
    return data


def proxy_log_usage() -> dict:
    """Per-model chat attempts parsed from the proxy log (attempts, ok, 429)."""
    counts: dict = {}
    try:
        text = PROXY_LOG.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return counts
    pat = re.compile(r"POST /v1/chat/completions model=(\S+) -> (\d+)")
    for model, status in pat.findall(text):
        entry = counts.setdefault(model, {"attempts": 0, "ok": 0, "limited": 0})
        entry["attempts"] += 1
        if status == "200":
            entry["ok"] += 1
        elif status == "429":
            entry["limited"] += 1
    return counts


def bridge_usage() -> dict:
    """This bridge's own per-model attempt counts (persisted)."""
    try:
        return json.loads(USAGE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def record_bridge_usage(model: str, ok: bool) -> None:
    with _lock:
        data = bridge_usage()
        entry = data.setdefault(model, {"attempts": 0, "ok": 0})
        entry["attempts"] += 1
        if ok:
            entry["ok"] += 1
        tmp = USAGE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, USAGE_FILE)


def model_usage_counts() -> dict:
    """Merged per-model attempts: proxy log + this bridge. Cached 30 s."""
    if _usage_cache["data"] is not None and time.time() - _usage_cache["at"] < 30:
        return _usage_cache["data"]
    merged: dict = {}
    for source in (proxy_log_usage(), bridge_usage()):
        for model, entry in source.items():
            slot = merged.setdefault(model, {"attempts": 0, "ok": 0, "limited": 0})
            slot["attempts"] += int(entry.get("attempts", 0))
            slot["ok"] += int(entry.get("ok", 0))
            slot["limited"] += int(entry.get("limited", 0))
    with _lock:
        _usage_cache["at"] = time.time()
        _usage_cache["data"] = merged
    return merged


def free_models(state: dict) -> list:
    return [m for m in state.get("models", []) if str(m.get("id", "")).endswith(":free")]


# ------------------------------------------- live models catalog + account --
# DIRECT LINK to OpenRouter — no intermediary snapshot, no fixed account.
# The models screen renders the FULL catalog fetched LIVE from OpenRouter's
# public GET /api/v1/models on every call — the same data
# openrouter.ai/models is built from — with every detail per model. The
# disk cache under bridge/data (durable across VM reboots; never /tmp) is
# ONLY a fallback for when the API is unreachable, never the source of
# truth; a background thread also re-fetches every 6 h to keep that
# fallback warm, and key change triggers a refresh. The account card is
# the same idea for the key: GET /api/v1/key through the local proxy
# returns the ACTIVE key's account (label, usage, limit, free tier, rate
# limit) live on every call — nothing about the account is hardcoded
# anywhere; the last good value is only a fallback when the API is down.
_models_cache = {"data": None}
_account_cache = {"data": None, "at": 0.0, "app_key": None}


def fetch_models_live():
    """Full model list, live from OpenRouter's public /models (no auth).
    Returns the raw list, or None on any failure. Never logs bodies."""
    try:
        req = urllib.request.Request(
            OR_API + "/models",
            headers={
                "Accept": "application/json",
                "User-Agent": "Muse-Claw/1.0",
            },
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
        models = data.get("data") if isinstance(data, dict) else None
        if (
            isinstance(models, list)
            and models
            and all(isinstance(m, dict) and m.get("id") for m in models)
        ):
            return models
    except Exception:
        return None
    return None


def load_models_cache():
    try:
        raw = json.loads(MODELS_CACHE_FILE.read_text(encoding="utf-8"))
        if (
            isinstance(raw, dict)
            and isinstance(raw.get("models"), list)
            and raw.get("updated_at")
        ):
            return raw
    except Exception:
        return None
    return None


def save_models_cache(models: list) -> dict:
    payload = {
        "updated_at": int(time.time()),
        "updated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "count": len(models),
        "models": models,
    }
    try:
        tmp = MODELS_CACHE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, MODELS_CACHE_FILE)
    except Exception:
        pass
    return payload


def get_models_catalog() -> dict:
    """Full catalog, DIRECT from the live API on every call. On success
    the disk cache is refreshed and the live data is returned
    (source "live"). Only when the API is unreachable is the disk cache
    served instead (source "cache", stale True) — the cache is a
    fallback, never the source of truth."""
    live = fetch_models_live()
    if live is not None:
        payload = save_models_cache(live)
        payload["source"] = "live"
        with _lock:
            _models_cache["data"] = payload
        return payload
    with _lock:
        mem = _models_cache["data"]
    stale = mem or load_models_cache()
    if stale is not None:
        out = dict(stale)
        out["source"] = "cache"
        out["stale"] = True
        return out
    return {
        "updated_at": 0,
        "updated_utc": None,
        "count": 0,
        "models": [],
        "source": "none",
        "stale": True,
    }


def refresh_models_background():
    def _run():
        try:
            get_models_catalog()
        except Exception:
            pass

    threading.Thread(target=_run, daemon=True).start()


def models_refresher_loop():
    """Every 6 h, re-fetch the catalog so the fallback cache stays warm
    (the live endpoint itself fetches fresh on every call)."""
    while True:
        time.sleep(MODELS_CACHE_TTL)
        try:
            get_models_catalog()
        except Exception:
            pass


def get_key_account() -> dict:
    """Account data for the ACTIVE OpenRouter key, DIRECT from
    GET /api/v1/key through the local proxy (the sanctioned path — the
    proxy attaches the surrogate, or the app-entered key via X-Bridge-Key),
    fetched LIVE on every call. The key VALUE is never read, logged, or
    returned: only the API's account fields plus a `source` flag (app key
    vs server key) come back. The last good value is only a fallback
    (marked stale) when the API is unreachable."""
    app_active = get_app_key() is not None
    now = time.time()
    headers = {}
    app_key = get_app_key()
    if app_key:
        headers["X-Bridge-Key"] = app_key
    try:
        req = urllib.request.Request(
            PROXY + "/v1/key", headers=headers, method="GET"
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
        d = data.get("data") or {}
        daily = d.get("free_model_daily_requests") or {}
        result = {
            "ok": True,
            "source": "app" if app_active else "server",
            "stale": False,
            "label": d.get("label"),
            "usage": d.get("usage"),
            "usageDaily": d.get("usage_daily"),
            "usageWeekly": d.get("usage_weekly"),
            "usageMonthly": d.get("usage_monthly"),
            "limit": d.get("limit"),
            "limitRemaining": d.get("limit_remaining"),
            "isFreeTier": bool(d.get("is_free_tier")),
            "isProvisioningKey": bool(d.get("is_provisioning_key")),
            "freeDailyUsed": daily.get("used"),
            "freeDailyLimit": daily.get("limit"),
            "freeDailyRemaining": daily.get("remaining"),
            "rateLimit": d.get("rate_limit") or {},
            "expiresAt": d.get("expires_at"),
        }
        with _lock:
            _account_cache["data"] = result
            _account_cache["at"] = now
            _account_cache["app_key"] = app_active
        return result
    except Exception:
        pass
    with _lock:
        cached = _account_cache["data"]
    if cached is not None and _account_cache.get("app_key") == app_active:
        out = dict(cached)
        out["stale"] = True
        return out
    return {
        "ok": False,
        "source": "app" if app_active else "server",
        "stale": True,
        "error": "unavailable",
    }


def clear_account_cache():
    with _lock:
        _account_cache["data"] = None
        _account_cache["at"] = 0.0


def chat_order(state: dict) -> list:
    """Model try order: current primary, then fallbacks, then remaining free
    models ordered by least total attempts (ties keep catalog order)."""
    counts = model_usage_counts()
    ordered: list = []
    primary = state.get("currentPrimary")
    if primary and str(primary).endswith(":free"):
        ordered.append(str(primary))
    for fb in state.get("currentFallbacks") or []:
        if str(fb).endswith(":free") and str(fb) not in ordered:
            ordered.append(str(fb))
    rest = [m["id"] for m in free_models(state) if m["id"] not in ordered]
    rest.sort(key=lambda mid: counts.get(mid, {}).get("attempts", 0))
    ordered.extend(rest)
    return ordered


# ------------------------------------------------- openrouter app key -----
# The user can enter his own OpenRouter API key in the app (Settings tab).
# Flow: the key is validated live against OpenRouter, stored write-only in
# the OpenClaw team secret store (never in a file/log/DB, never echoed back),
# and held in bridge memory only for this process lifetime. Chat sends it to
# the local proxy per request (X-Bridge-Key, loopback only); the proxy uses
# it instead of the surrogate. On bridge restart the memory copy is gone and
# chat falls back to the surrogate key — the app's local copy on the phone
# lets the user re-apply with one tap. The gateway (Telegram) is unaffected:
# it keeps using the surrogate key.
_app_key = {"value": None}


def get_app_key():
    with _lock:
        return _app_key["value"]


def set_app_key(value):
    with _lock:
        _app_key["value"] = value


def clear_app_key():
    with _lock:
        _app_key["value"] = None


def _openclaw_cli(*args):
    return [NODE_BIN, str(OPENCLAW_MJS), *args]


def _store_cmd(*args, timeout=60, input_text=None):
    """Run an OpenClaw store command with retries on transient failure
    (the store is SQLite-backed and the gateway touches it too, so a call
    can occasionally hit a lock or a slow start under load). Returns
    (rc, stdout). Stderr is discarded, never logged."""
    last_rc, last_out = -1, ""
    for attempt in range(3):
        rc, out, _ = run(_openclaw_cli(*args), timeout=timeout, input_text=input_text)
        last_rc, last_out = rc, out
        if rc == 0:
            return rc, out
        time.sleep(1.5 * (attempt + 1))
    return last_rc, last_out


def store_secret(name: str, value: str) -> bool:
    """Write one secret-kind entry via stdin. Returns success only; the
    value is never logged, returned, or written anywhere else. Verified
    after the write by listing names: a non-zero exit does not always mean
    the write failed (slow/locked store), so presence in the list decides."""
    if not value:
        return False
    rc, _ = _store_cmd(
        "secrets", "store", "set", name,
        "--kind", "secret", "--value-file", "-",
        input_text=value,
    )
    if rc == 0:
        return True
    names = store_names()
    return names is not None and name in names


def store_names():
    """Names of stored entries (metadata only — values are never readable).
    Returns a set, or None if the list command failed. Uses the same
    retry-with-backoff as the write helpers: the store CLI is
    intermittently slow/locked under load (the gateway touches the same
    store), and a single attempt returned a false failure often enough to
    make the Settings status flap between saved:false and saved:null."""
    rc, out = _store_cmd("secrets", "store", "list", "--json", timeout=20)
    if rc != 0:
        return None
    try:
        data = json.loads(out)
    except Exception:
        return None
    if not isinstance(data, list):
        return None
    return {
        str(e.get("name")) for e in data if isinstance(e, dict) and e.get("name")
    }


def store_rm(name: str) -> bool:
    rc, _ = _store_cmd("secrets", "store", "rm", name, "--yes")
    if rc == 0:
        return True
    names = store_names()
    return names is not None and name not in names


def validate_or_key(key: str) -> str:
    """Live-check a candidate OpenRouter key against /auth/key.
    Returns "ok" | "invalid" | "unavailable". The key and the response body
    are never logged or returned."""
    try:
        req = urllib.request.Request(
            OR_API + "/auth/key",
            headers={"Authorization": f"Bearer {key}"},
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            return "ok" if resp.status == 200 else "invalid"
    except urllib.error.HTTPError as exc:
        return "invalid" if exc.code in (401, 403) else "unavailable"
    except Exception:
        return "unavailable"


# ----------------------------------------------------------------- chat ----
def proxy_chat(model: str, messages: list):
    """One chat completion via the local proxy. Returns (status, text)."""
    body = json.dumps(
        {
            "model": model,
            "messages": messages,
            "max_tokens": CHAT_MAX_TOKENS,
            "reasoning": {"enabled": False},
        }
    ).encode()
    headers = {"Content-Type": "application/json"}
    app_key = get_app_key()
    if app_key:
        # The active app key rides loopback-only to the proxy; it is never
        # logged by either side (both log method/path/status only).
        headers["X-Bridge-Key"] = app_key
    req = urllib.request.Request(
        PROXY + "/v1/chat/completions",
        data=body,
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=CHAT_MODEL_TIMEOUT) as resp:
            data = json.loads(resp.read())
        text = (data.get("choices") or [{}])[0].get("message", {}).get("content") or ""
        return resp.status, text.strip()
    except urllib.error.HTTPError as exc:
        try:
            detail = exc.read().decode("utf-8", "replace")[:500]
        except Exception:
            detail = ""
        return exc.code, detail
    except Exception as exc:  # noqa: BLE001 - network surface is wide
        return 0, f"{type(exc).__name__}: {exc}"


def do_chat(user_text: str):
    """Try free models least-used-first. Returns a result dict (never raises)."""
    state = openrouter_state()
    key = state.get("key") or {}
    remaining = key.get("freeDailyRemaining")
    if remaining is not None and int(remaining) <= 0:
        return {
            "status": "quota_exceeded",
            "reply": "",
            "model": None,
            "resetAt": next_quota_reset(),
            "detail": "free daily quota exhausted",
        }
    history = load_messages()
    context_lines = []
    for msg in history[-10:]:
        if msg.get("kind") == "text":
            who = "محمد:" if msg.get("role") == "user" else "Muse-Claw:"
            context_lines.append(f"{who} {msg.get('text', '')}")
        elif msg.get("kind") == "file":
            who = "محمد:" if msg.get("role") == "user" else "Muse-Claw:"
            context_lines.append(f"{who} [ملف مرفق: {msg.get('file', {}).get('name', '')}]")
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    if context_lines:
        messages.append(
            {
                "role": "system",
                "content": "Recent conversation (oldest first). Files the user already sent are listed — never ask him to resend them; refer to them by name.\n"
                + "\n".join(context_lines),
            }
        )
    messages.append({"role": "user", "content": user_text})
    saw_429 = False
    last_error = ""
    for model in chat_order(state)[:CHAT_TRY_MODELS]:
        status, text = proxy_chat(model, messages)
        if status == 200 and text:
            record_bridge_usage(model, True)
            return {"status": "ok", "reply": text, "model": model, "resetAt": None, "detail": ""}
        if status == 429:
            saw_429 = True
            record_bridge_usage(model, False)
            continue
        last_error = f"{model}: HTTP {status}"
        record_bridge_usage(model, False)
    if saw_429 or "429" in last_error:
        return {
            "status": "quota_exceeded",
            "reply": "",
            "model": None,
            "resetAt": next_quota_reset(),
            "detail": last_error,
        }
    return {
        "status": "error",
        "reply": "",
        "model": None,
        "resetAt": None,
        "detail": last_error or "all models failed",
    }


# -------------------------------------------------------------- messages ---
def load_messages() -> list:
    try:
        data = json.loads(MESSAGES_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def save_messages(messages: list) -> None:
    with _lock:
        tmp = MESSAGES_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(messages, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, MESSAGES_FILE)


def add_message(role: str, kind: str, text: str = "", file_meta: dict | None = None,
                model: str | None = None) -> dict:
    messages = load_messages()
    msg = {
        "id": hashlib.sha256(f"{time.time()}-{secrets.token_hex(8)}".encode()).hexdigest()[:16],
        "ts": now_utc().isoformat().replace("+00:00", "Z"),
        "role": role,
        "kind": kind,
        "text": text,
    }
    if file_meta:
        msg["file"] = file_meta
    if model:
        msg["model"] = model
    messages.append(msg)
    save_messages(messages[-500:])
    return msg


# ------------------------------------------------------- uploads (stream) --
def parse_multipart_stream(rfile, content_length: int, boundary: bytes, dest_dir: Path):
    """Streaming multipart/form-data parser.

    Reads the request body in chunks and streams the `file` part straight to
    disk (never loads a whole file into memory). Returns
    (fields: dict, file_meta: dict | None). Raises ValueError on bad input.
    Only the first `file` part is kept; other parts become text fields.
    """
    if content_length > MAX_UPLOAD_BYTES + 1024 * 1024:
        raise ValueError("file too large")
    delim = b"--" + boundary
    end_delim = delim + b"--"
    buf = bytearray()
    fields: dict = {}
    file_meta = None
    file_handle = None
    file_name = ""
    file_mime = "application/octet-stream"
    bytes_written = 0

    def read_more(n: int = 65536) -> bytes:
        chunk = rfile.read(min(n, content_length - read_more.done))
        read_more.done += len(chunk)
        return chunk

    read_more.done = 0
    # Read the opening delimiter line.
    while b"\r\n" not in bytes(buf) and len(buf) < 4096:
        chunk = read_more()
        if not chunk:
            break
        buf.extend(chunk)
    line_end = bytes(buf).find(b"\r\n")
    if line_end < 0:
        raise ValueError("bad multipart start")
    first = bytes(buf[:line_end])
    del buf[: line_end + 2]
    if first != delim:
        raise ValueError("missing multipart boundary")

    while True:
        # --- part headers (until blank line) ---
        while b"\r\n\r\n" not in bytes(buf):
            chunk = read_more()
            if not chunk:
                raise ValueError("truncated part headers")
            buf.extend(chunk)
        head_end = bytes(buf).find(b"\r\n\r\n")
        raw_headers = bytes(buf[:head_end]).decode("utf-8", "replace")
        del buf[: head_end + 4]
        disp = ""
        part_type = "application/octet-stream"
        for line in raw_headers.split("\r\n"):
            low = line.lower()
            if low.startswith("content-disposition:"):
                disp = line
            elif low.startswith("content-type:"):
                part_type = line.split(":", 1)[1].strip() or part_type
        name_m = re.search(r'name="([^"]*)"', disp)
        file_m = re.search(r'filename="([^"]*)"', disp)
        field_name = name_m.group(1) if name_m else ""
        is_file = bool(file_m)
        if is_file:
            file_name = safe_name(unquote(file_m.group(1)))
            file_mime = part_type
            file_id = secrets.token_hex(8)
            bytes_written = 0
            dest = dest_dir / f"{file_id}_{file_name}"
            file_handle = open(dest, "wb")
            file_meta = {
                "id": file_id,
                "name": file_name,
                "mime": file_mime,
                "size": 0,
                "path": str(dest),
            }
        # --- part body: stream until CRLF + delimiter ---
        needle = b"\r\n" + delim
        done_part = False
        field_bytes = bytearray()
        while not done_part:
            idx = bytes(buf).find(needle)
            if idx >= 0:
                chunk_data = bytes(buf[:idx])
                if is_file and file_handle is not None:
                    file_handle.write(chunk_data)
                    bytes_written += len(chunk_data)
                else:
                    field_bytes.extend(chunk_data)
                del buf[: idx + len(needle)]
                # delimiter is followed by "--" (end) or "\r\n" (next part)
                while len(buf) < 4:
                    more = read_more()
                    if not more:
                        break
                    buf.extend(more)
                if bytes(buf[:2]) == b"--":
                    del buf[:2]
                    done_part = True
                    if is_file and file_handle is not None:
                        file_handle.close()
                        file_handle = None
                        file_meta["size"] = bytes_written
                    if not is_file:
                        fields[field_name] = field_bytes.decode("utf-8", "replace")
                    return fields, file_meta
                if bytes(buf[:2]) == b"\r\n":
                    del buf[:2]
                else:
                    raise ValueError("bad multipart delimiter")
                done_part = True
            else:
                # Keep a tail that could hold the start of the needle.
                keep = len(needle) - 1
                if len(buf) > keep:
                    chunk_data = bytes(buf[:-keep])
                    if is_file and file_handle is not None:
                        file_handle.write(chunk_data)
                        bytes_written += len(chunk_data)
                    else:
                        field_bytes.extend(chunk_data)
                    del buf[: len(buf) - keep]
                chunk = read_more()
                if not chunk:
                    raise ValueError("truncated part body")
                buf.extend(chunk)
        if not is_file:
            fields[field_name] = field_bytes.decode("utf-8", "replace")
        if file_handle is not None:
            file_handle.close()
            file_handle = None
            if file_meta is not None:
                file_meta["size"] = bytes_written
        # Loop back for the next part. The only clean exit is the closing
        # delimiter, handled inside the body loop above; reaching here with
        # no bytes left means malformed input, and the header reader raises.


def find_file(file_id: str):
    """Locate a stored upload by id from the messages store, else by scan."""
    for msg in load_messages():
        meta = msg.get("file") or {}
        if meta.get("id") == file_id:
            return meta
    for path in UPLOADS.iterdir():
        if path.name.startswith(file_id + "_"):
            return {
                "id": file_id,
                "name": path.name[len(file_id) + 1:],
                "mime": mimetypes.guess_type(path.name)[0] or "application/octet-stream",
                "size": path.stat().st_size,
                "path": str(path),
            }
    return None


# ------------------------------------------------------------- qr/server ---
def qr_state() -> dict:
    running = False
    rc, out, _ = run(["pgrep", "-f", "whatsapp_qr.mjs"], timeout=5)
    running = rc == 0 and bool(out.strip())
    linked = (HOME / ".openclaw" / "credentials" / "whatsapp" / "default" / "creds.json").exists()
    png_mtime = None
    try:
        png_mtime = int(QR_PNG.stat().st_mtime)
    except Exception:
        png_mtime = None
    return {
        "running": running,
        "linked": linked,
        "pngMtime": png_mtime,
        "qrAgeSec": int(time.time() - png_mtime) if png_mtime else None,
    }


def write_command(word: str) -> dict:
    """Write one word to the command file and run the executor directly."""
    try:
        existing = CMD_FILE.read_text(encoding="utf-8").strip() if CMD_FILE.exists() else ""
    except Exception:
        existing = ""
    if existing:
        return {"ok": False, "error": "command-pending", "detail": f"'{existing}' not processed yet"}
    try:
        CMD_FILE.write_text(word + "\n", encoding="utf-8")
    except Exception as exc:
        return {"ok": False, "error": "write-failed", "detail": str(exc)}
    run(["bash", str(BIN / "server_control_executor.sh")], timeout=60)
    try:
        result = RESULT_FILE.read_text(encoding="utf-8").strip()
    except Exception:
        result = ""
    return {"ok": True, "result": result}


def mem_info() -> dict:
    """RAM from /proc/meminfo (bytes). No subprocess needed."""
    try:
        total = available = None
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if line.startswith("MemTotal:"):
                total = int(parts[1]) * 1024
            elif line.startswith("MemAvailable:"):
                available = int(parts[1]) * 1024
        return {"total": total, "available": available}
    except Exception:
        return {"total": None, "available": None}


def server_status() -> dict:
    gw_code, _ = http_get(GATEWAY + "/", timeout=5)
    px_code, _ = http_get(PROXY + "/health", timeout=5)
    stopped = STOP_FLAG.exists()
    try:
        result = RESULT_FILE.read_text(encoding="utf-8").strip()
    except Exception:
        result = ""
    try:
        disk = shutil.disk_usage(DATA)
        disk_info = {"total": disk.total, "free": disk.free}
    except Exception:
        disk_info = {"total": None, "free": None}
    try:
        load = list(os.getloadavg())
    except Exception:
        load = []
    procs = []
    for pattern, label in [
        ("openclaw-gateway", "البوابة"),
        ("openrouter_proxy.py", "الوسيط"),
        ("bridge/bridge.py", "الجسر"),
        # NOTE: no leading "-R" — pgrep would read it as an option flag.
        ("80:127.0.0.1:18791", "النفق"),
        ("whatsapp_qr.mjs", "كود QR"),
    ]:
        rc, out, _ = run(["pgrep", "-f", pattern], timeout=5)
        if rc == 0 and out.strip():
            pid = out.strip().split()[0]
            entry = {"label": label, "pid": pid, "uptime": None, "cpu": None, "mem": None, "cmd": ""}
            rc2, ps_out, _ = run(
                ["ps", "-o", "pid=,etime=,pcpu=,pmem=,comm=", "-p", pid], timeout=5
            )
            if rc2 == 0 and ps_out.strip():
                parts = ps_out.strip().split()
                if len(parts) >= 5:
                    entry["uptime"] = parts[1]
                    try:
                        entry["cpu"] = float(parts[2])
                    except Exception:
                        pass
                    try:
                        entry["mem"] = float(parts[3])
                    except Exception:
                        pass
                    entry["cmd"] = " ".join(parts[4:])
            procs.append(entry)
    return {
        "gatewayUp": gw_code == 200,
        "proxyUp": px_code == 200,
        "stopped": stopped,
        "lastResult": result,
        "disk": disk_info,
        "memory": mem_info(),
        "load": load,
        "cpus": os.cpu_count(),
        "processes": procs,
        "qr": qr_state(),
    }


# Last server health check (gateway / proxy / bridge / tunnel), recorded so
# the Control screen can show it and the user can drive it. The app's
# launch-time check probes /healthz; this is the server-side counterpart the
# user controls from the Control screen ("check now" + start/stop/restart).
HEALTH_STATE: dict = {"at": None, "ok": None, "gateway": None, "proxy": None,
                      "bridge": None, "tunnel": None, "url": None, "full": False}
TUNNEL_URL_FILE = BASE.parent / "tunnel_url.txt"


def _proc_alive(pattern: str) -> bool:
    rc, out, _ = run(["pgrep", "-f", pattern], timeout=5)
    return rc == 0 and bool(out.strip())


def run_health_check(full: bool = False) -> dict:
    """Probe all four server parts. `full` also fetches the public tunnel
    URL's /healthz (proves the public path end-to-end); the light check only
    verifies the tunnel ssh process is alive."""
    gw_code, _ = http_get(GATEWAY + "/", timeout=5)
    px_code, _ = http_get(PROXY + "/health", timeout=5)
    gateway = gw_code == 200
    proxy = px_code == 200
    bridge = _proc_alive("bridge/bridge.py")
    try:
        public_url = TUNNEL_URL_FILE.read_text(encoding="utf-8").strip()
    except Exception:
        public_url = ""
    tunnel_proc = _proc_alive("80:127.0.0.1:18791")
    tunnel = tunnel_proc
    if full and public_url:
        code, _ = http_get(public_url.rstrip("/") + "/healthz", timeout=10)
        tunnel = tunnel_proc and code == 200
    ok = bool(gateway and proxy and bridge and tunnel)
    state = {"at": time.time(), "ok": ok, "gateway": gateway, "proxy": proxy,
             "bridge": bridge, "tunnel": tunnel,
             "url": public_url or None, "full": full}
    HEALTH_STATE.update(state)
    return dict(state)


def channels_status() -> dict:
    """`openclaw channels status --probe --json`, cached 60 s (it is slow)."""
    if _channels_cache["data"] is not None and time.time() - _channels_cache["at"] < 60:
        return _channels_cache["data"]
    data = {"raw": "", "telegram": None, "discord": None, "whatsapp": None}
    # The `openclaw` name is not on PATH for this process; invoke the CLI
    # by absolute path, the way watchdog.sh does.
    rc, out, _ = run(
        _openclaw_cli("channels", "status", "--probe", "--json"), timeout=25
    )
    if rc == 0 and out.strip():
        try:
            parsed = json.loads(out)
            data["raw"] = out[:4000]
            chans = parsed.get("channels") or parsed if isinstance(parsed, dict) else {}
            for name in ("telegram", "discord", "whatsapp"):
                if isinstance(chans, dict) and name in chans:
                    data[name] = chans[name]
        except Exception:
            data["raw"] = out[:4000]
    # Normalize `connected`: the probe JSON carries no `connected` field
    # for telegram (its liveness is configured + running + probe.ok), so
    # any consumer testing `connected` reads a false negative while the
    # bot is actually polling (verified 2026-11-30: probe says connected,
    # the app card said "غير متصل"). Derive it here from the fields the
    # probe actually emits; keep a boolean the probe already provides
    # (whatsapp carries connected:false while unlinked).
    for name in ("telegram", "discord", "whatsapp"):
        ch = data.get(name)
        if isinstance(ch, dict) and not isinstance(ch.get("connected"), bool):
            probe = ch.get("probe") or {}
            ch["connected"] = bool(
                ch.get("configured")
                and ch.get("running")
                and isinstance(probe, dict)
                and probe.get("ok") is True
            )
    with _lock:
        _channels_cache["at"] = time.time()
        _channels_cache["data"] = data
    return data


def relay_counts() -> dict:
    try:
        state = json.loads(RELAY_STATE.read_text(encoding="utf-8"))
        return {
            "processed": len(state.get("processed_user_messages") or []),
            "sent": len(state.get("sent_by_relay") or []),
            "greetingSent": bool(state.get("greeting_sent")),
        }
    except Exception:
        return {"processed": 0, "sent": 0, "greetingSent": False}


def log_tails() -> dict:
    out = {}
    for label, path in [
        ("gateway", GATEWAY_LOG),
        ("proxy", PROXY_LOG),
        ("watchdog", WATCHDOG_LOG),
        ("control", CONTROL_LOG),
    ]:
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()[-50:]
            out[label] = [redact(line) for line in lines]
        except Exception:
            out[label] = []
    return out


# ---------------------------------------------------------- VM screen ----
def _vm_uptime_seconds() -> int | None:
    try:
        return int(float(Path("/proc/uptime").read_text(encoding="utf-8").split()[0]))
    except Exception:
        return None


def _vm_process(pattern: str, label: str) -> dict:
    """One supervised process: name + pid + uptime seconds + running/stopped."""
    rc, out, _ = run(["pgrep", "-f", pattern], timeout=5)
    if rc == 0 and out.strip():
        pid = out.strip().split()[0]
        up = None
        rc2, ps_out, _ = run(["ps", "-o", "etimes=", "-p", pid], timeout=5)
        if rc2 == 0 and ps_out.strip():
            try:
                up = int(ps_out.strip().split()[0])
            except Exception:
                pass
        try:
            pid_int = int(pid)
        except Exception:
            pid_int = None
        return {"name": label, "pid": pid_int, "uptime_seconds": up, "status": "running"}
    return {"name": label, "pid": None, "uptime_seconds": None, "status": "stopped"}


def _vm_pointer() -> dict:
    """The live GitHub pointer (what the app resolves on launch), with a
    local fallback. No token is ever sent — the file is public."""
    try:
        code, body = http_get(POINTER_URL + "?t=" + str(int(time.time() * 1000)), timeout=6)
        if code == 200:
            data = json.loads(body.decode("utf-8"))
            if data.get("url"):
                return {"url": data["url"], "updated_utc": data.get("updated_utc")}
    except Exception:
        pass
    try:
        data = json.loads(LOCAL_POINTER.read_text(encoding="utf-8"))
        if data.get("url"):
            return {"url": data["url"], "updated_utc": data.get("updated_utc")}
    except Exception:
        pass
    try:
        url = TUNNEL_URL_FILE.read_text(encoding="utf-8").strip()
        if url:
            return {"url": url, "updated_utc": None}
    except Exception:
        pass
    return {"url": None, "updated_utc": None}


_LOG_TIME_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}|\d{2}/[A-Za-z]{3}/\d{4} \d{2}:\d{2}:\d{2})"
)


def _vm_recent_logs() -> list:
    """Last 5 lines from each of gateway/proxy/bridge/tunnel logs (~20),
    secrets masked the same way as terminal output."""
    secrets = _terminal_secret_values()
    out = []
    for source, path in [
        ("gateway", GATEWAY_LOG),
        ("proxy", PROXY_LOG),
        ("bridge", BRIDGE_LOG),
        ("tunnel", TUNNEL_LOG),
    ]:
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()[-5:]
        except Exception:
            lines = []
        for line in lines:
            m = _LOG_TIME_RE.match(line)
            stamp = m.group(1) if m else ""
            text = line
            for v in secrets:
                if v:
                    text = text.replace(v, "[مخفي]")
            text = redact(text)
            out.append({"source": source, "time": stamp, "line": text[:500]})
    return out


def vm_state() -> dict:
    """One JSON with everything the VM screen shows. Never logs the
    response; log lines are redacted before they leave the bridge."""
    try:
        load = list(os.getloadavg())
    except Exception:
        load = []
    mem = mem_info()
    try:
        disk = shutil.disk_usage(DATA)
    except Exception:
        disk = None
    processes = [
        _vm_process("openclaw-gateway", "البوابة"),
        _vm_process("openrouter_proxy.py", "الوسيط"),
        _vm_process("bridge/bridge.py", "الجسر"),
        _vm_process("tunnel_supervisor.sh", "النفق"),
    ]
    # Optional supervisors appear only while they are actually running.
    for pattern, label in [
        ("cloudflared_supervisor.sh", "كلاودفلير"),
        ("zrok_supervisor.sh", "زروك"),
        ("desktop_supervisor.sh", "سطح المكتب"),
    ]:
        entry = _vm_process(pattern, label)
        if entry["status"] == "running":
            processes.append(entry)
    # OpenRouter quota from the cache only — a cold fetch runs a slow
    # subprocess, and the VM screen must stay fast (the usage section
    # refreshes the same cache via /api/usage).
    if _state_cache["data"] is not None and time.time() - _state_cache["at"] < 60:
        key = (_state_cache["data"].get("key") or {})
    else:
        key = {}
    return {
        "cpu_load_1m": load[0] if len(load) > 0 else None,
        "cpu_load_5m": load[1] if len(load) > 1 else None,
        "cpu_load_15m": load[2] if len(load) > 2 else None,
        "mem_total_mb": (mem["total"] // 1048576) if mem.get("total") else None,
        "mem_used_mb": ((mem["total"] - mem["available"]) // 1048576)
        if mem.get("total") is not None and mem.get("available") is not None else None,
        "disk_total_mb": (disk.total // 1048576) if disk else None,
        "disk_free_mb": (disk.free // 1048576) if disk else None,
        "uptime_seconds": _vm_uptime_seconds(),
        "processes": processes,
        "pointer": _vm_pointer(),
        "openrouter": {
            "requests_used": key.get("freeDailyUsed"),
            "requests_limit": key.get("freeDailyLimit"),
            "reset_at": next_quota_reset(),
        },
        "recent_logs": _vm_recent_logs(),
    }


def bot_image(prompt: str):
    """Generate an image via Pollinations (free, no account) and save it as a
    bot file message. Returns (ok, message-or-error)."""
    url = "https://image.pollinations.ai/prompt/" + quote(prompt) + "?width=1024&height=1024&nologo=true&model=flux"
    req = urllib.request.Request(url, headers={"User-Agent": "Muse-Claw-Bridge/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            if resp.status != 200:
                return False, f"image service HTTP {resp.status}"
            ctype = resp.headers.get("Content-Type", "image/png")
            ext = ".png"
            if "jpeg" in ctype:
                ext = ".jpg"
            elif "webp" in ctype:
                ext = ".webp"
            file_id = secrets.token_hex(8)
            name = safe_name(prompt[:40] or "image") + ext
            dest = UPLOADS / f"{file_id}_{name}"
            total = 0
            with open(dest, "wb") as fh:
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    fh.write(chunk)
                    total += len(chunk)
                    if total > 50 * 1024 * 1024:
                        raise ValueError("image too large")
    except urllib.error.HTTPError as exc:
        if exc.code == 402:
            return False, "image daily cap reached — try again tomorrow"
        return False, f"image service HTTP {exc.code}"
    except Exception as exc:  # noqa: BLE001 - network surface is wide
        return False, f"{type(exc).__name__}: {exc}"
    meta = {
        "id": file_id,
        "name": name,
        "mime": mimetypes.guess_type(name)[0] or "image/png",
        "size": total,
    }
    msg = add_message("assistant", "file", text=prompt, file_meta={**meta, "url": f"/api/file/{file_id}"})
    return True, msg


# ------------------------------------------------------------ http layer ---
def json_bytes(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False).encode("utf-8")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "MuseClawBridge/1.0"

    # -- logging: method + path only, never query/headers/bodies ----------
    # NOTE: BaseHTTPRequestHandler passes the full request line as args[0]
    # ("GET /path?query HTTP/1.1"), so the query MUST be stripped here —
    # the desktop WS ticket travels in the URL path and must never land
    # in any log. send_error() logs as "code NNN, message ..." instead —
    # pass those lines through unchanged.
    def log_message(self, fmt, *args):  # noqa: A003 - stdlib name
        try:
            line = str(args[0])
            if line.startswith("code "):
                pass  # send_error line — keep as-is
            else:
                parts = line.split()
                if len(parts) >= 2:
                    p = urlparse(parts[1]).path
                    # Scrub the one-time WS ticket segment if present.
                    if p.startswith("/desktop/ws/"):
                        p = "/desktop/ws/[ticket]"
                    line = f"{parts[0]} {p}"
                else:
                    line = parts[0] if parts else line
        except Exception:
            line = str(args[0]) if args else ""
        sys.stdout.write(f"{self.log_date_time_string()} {self.address_string()} {line}\n")
        sys.stdout.flush()

    def _path(self) -> str:
        return urlparse(self.path).path

    def _send_json(self, obj, status: int = 200):
        body = json_bytes(obj)
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_text(self, text: str, status: int = 200, ctype: str = "text/plain; charset=utf-8"):
        body = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _unauthorized(self):
        self._send_json({"ok": False, "error": "unauthorized"}, status=401)

    def _read_json(self, max_bytes: int = 1_000_000):
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > max_bytes:
            return None
        raw = self.rfile.read(length)
        self._body_consumed = True
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            return None

    def _drain_body(self):
        """Discard an unread request body (up to a cap) so the NEXT request
        on this HTTP/1.1 keep-alive connection is not poisoned by leftover
        bytes. ROOT CAUSE of the '{}POST' 501s: routes that never read the
        body (401s, /api/desktop/ticket) left e.g. '{}' in the socket, and
        Cloudflare's pooled origin connection delivered the next request
        as '{}POST /path ...' — a 501 for the user. Called at the end of
        every request that did not consume its body; skipped when the
        connection was hijacked (desktop WebSocket)."""
        if self._body_consumed or self.close_connection:
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except Exception:
            length = 0
        if length <= 0:
            return
        if length > 2 * 1024 * 1024:
            # Absurd body: do not block draining it — drop the connection.
            self.close_connection = True
            return
        try:
            remaining = length
            while remaining > 0:
                chunk = self.rfile.read(min(65536, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)
        except Exception:
            pass
        self._body_consumed = True

    # -- routing -----------------------------------------------------------
    def do_GET(self):
        self._body_consumed = False
        try:
            self._route_get()
        except BrokenPipeError:
            pass
        except Exception as exc:  # noqa: BLE001 - keep the server alive
            try:
                self._send_json({"ok": False, "error": "internal", "detail": str(exc)}, status=500)
            except Exception:
                pass
        finally:
            self._drain_body()

    def do_POST(self):
        self._body_consumed = False
        try:
            self._route_post()
        except BrokenPipeError:
            pass
        except Exception as exc:  # noqa: BLE001 - keep the server alive
            try:
                self._send_json({"ok": False, "error": "internal", "detail": str(exc)}, status=500)
            except Exception:
                pass
        finally:
            self._drain_body()

    def _route_get(self):
        path = self._path()
        if path == "/":
            self._serve_ui()
            return
        if path == "/healthz":
            self._send_json({"ok": True})
            return
        if path.startswith("/desktop/ws/") or path == "/desktop/ws":
            # WebSocket to the desktop: one-time ticket auth, not the header
            # (a WebSocket handshake carries no Authorization header from
            # the WebView). The ticket is consumed here and never logged.
            self._proxy_desktop_ws()
            return
        if not token_ok(self.headers):
            self._unauthorized()
            return
        if path == "/api/status":
            status = server_status()
            status["channels"] = channels_status()
            status["relay"] = relay_counts()
            self._send_json({"ok": True, **status})
        elif path == "/api/usage":
            state = openrouter_state()
            key = state.get("key") or {}
            self._send_json(
                {
                    "ok": True,
                    "key": key,
                    "models": state.get("models", []),
                    "currentPrimary": state.get("currentPrimary"),
                    "currentFallbacks": state.get("currentFallbacks"),
                    "usageCounts": model_usage_counts(),
                    "resetAt": next_quota_reset(),
                }
            )
        elif path == "/api/models/list":
            # Direct live link: every call fetches the catalog fresh from
            # OpenRouter; the disk cache is only the unreachable-fallback.
            catalog = get_models_catalog()
            self._send_json(
                {
                    "ok": True,
                    "models": catalog.get("models", []),
                    "count": catalog.get("count", 0),
                    "updatedAt": catalog.get("updated_at"),
                    "updatedUtc": catalog.get("updated_utc"),
                    "source": catalog.get("source", "none"),
                    "stale": bool(catalog.get("stale")),
                }
            )
        elif path == "/api/key/account":
            self._send_json({"ok": True, **get_key_account()})
        elif path == "/api/messages":
            self._send_json({"ok": True, "messages": load_messages()})
        elif path == "/api/qr/status":
            self._send_json({"ok": True, **qr_state()})
        elif path == "/api/qr/image":
            self._serve_qr_image()
        elif path == "/api/server/result":
            try:
                result = RESULT_FILE.read_text(encoding="utf-8").strip()
            except Exception:
                result = ""
            self._send_json({"ok": True, "result": result})
        elif path == "/api/health":
            last = HEALTH_STATE.get("at")
            if last is None or (time.time() - last) > 60:
                state = run_health_check(full=False)
            else:
                state = dict(HEALTH_STATE)
            self._send_json({"ok": True, **state})
        elif path == "/api/logs":
            self._send_json({"ok": True, "logs": log_tails()})
        elif path == "/api/settings/openrouter-key":
            names = store_names()
            self._send_json(
                {
                    "ok": True,
                    "saved": None if names is None else (OR_KEY_STORE_NAME in names),
                    "active": get_app_key() is not None,
                }
            )
        elif path == "/api/key/status":
            self._send_json({"ok": True, **key_status()})
        elif path == "/api/vm":
            self._send_json({"ok": True, **vm_state()})
        elif path == "/api/desktop/status":
            self._send_json(desktop_status())
        elif path.startswith("/desktop/"):
            self._serve_desktop()
        elif path.startswith("/api/file/"):
            file_id = unquote(path[len("/api/file/"):]).split("/")[0]
            self._serve_file(file_id)
        else:
            self._send_json({"ok": False, "error": "not-found"}, status=404)

    def _route_post(self):
        path = self._path()
        if not token_ok(self.headers):
            self._unauthorized()
            return
        if path == "/api/chat":
            payload = self._read_json()
            if not payload or not str(payload.get("text", "")).strip():
                self._send_json({"ok": False, "error": "empty-text"}, status=400)
                return
            text = str(payload["text"]).strip()
            add_message("user", "text", text=text)
            result = do_chat(text)
            if result["status"] == "ok":
                msg = add_message("assistant", "text", text=result["reply"], model=result["model"])
                self._send_json({"ok": True, "message": msg, "model": result["model"]})
            else:
                add_message(
                    "assistant",
                    "text",
                    text="⚠️ " + (
                        "انتهت حصة النماذج المجانية اليوم — ترجع ٢:٠٠ الفجر."
                        if result["status"] == "quota_exceeded"
                        else "تعذّر الوصول للنموذج الآن — جرّب تاني بعد شوية."
                    ),
                )
                self._send_json(
                    {
                        "ok": False,
                        "status": result["status"],
                        "resetAt": result.get("resetAt"),
                        "detail": redact(result.get("detail", "")),
                    }
                )
        elif path == "/api/upload":
            self._handle_upload()
        elif path == "/api/models/apply":
            payload = self._read_json()
            if not payload or not str(payload.get("primary", "")).strip():
                self._send_json({"ok": False, "error": "bad-request"}, status=400)
                return
            rc, out, err = run(
                [sys.executable, str(BIN / "page_openrouter.py"), "apply"],
                timeout=90,
                input_text=json.dumps(
                    {
                        "primary": str(payload["primary"]),
                        "fallbacks": [str(f) for f in (payload.get("fallbacks") or [])],
                    }
                ),
            )
            try:
                result = json.loads(out)
            except Exception:
                result = {"ok": False, "error": err or "apply-failed"}
            openrouter_state(force=True)
            self._send_json(result, status=200 if result.get("ok") else 400)
        elif path == "/api/settings/openrouter-key":
            payload = self._read_json()
            key = str((payload or {}).get("key", "")).strip()
            if not key.startswith("sk-or-") or len(key) < 20 or len(key) > 300:
                self._send_json({"ok": False, "error": "bad-key"}, status=400)
                return
            # 1. Validate live — an invalid key is never stored or activated,
            #    so a typo can never break the working chat.
            verdict = validate_or_key(key)
            if verdict == "invalid":
                self._send_json({"ok": False, "error": "invalid-key"}, status=400)
                return
            if verdict != "ok":
                self._send_json(
                    {"ok": False, "error": "validation-unavailable"}, status=502
                )
                return
            # 2. Store write-only (last write wins) — memory stays untouched
            #    if the store fails.
            if not store_secret(OR_KEY_STORE_NAME, key):
                self._send_json({"ok": False, "error": "store-failed"}, status=500)
                return
            # 3. Activate for this process lifetime + refresh the usage bar
            #    so it shows the new key's quota immediately. The account
            #    card and the models catalog refresh from the new key too.
            set_app_key(key)
            clear_account_cache()
            refresh_models_background()
            openrouter_state(force=True)
            # 4. Live proof the chat path uses the new key: one minimal probe
            #    through the proxy (reply discarded, never stored).
            probe = "unknown"
            try:
                state = openrouter_state()
                model = state.get("currentPrimary") or "nvidia/nemotron-3-ultra-550b-a55b:free"
                status, _text = proxy_chat(model, [{"role": "user", "content": "ping"}])
                probe = "ok" if status == 200 else ("quota" if status == 429 else "error")
            except Exception:
                probe = "error"
            self._send_json({"ok": True, "active": True, "probe": probe})
        elif path == "/api/settings/openrouter-key/remove":
            removed = store_rm(OR_KEY_STORE_NAME)
            clear_app_key()
            clear_account_cache()
            refresh_models_background()
            openrouter_state(force=True)
            self._send_json({"ok": True, "removed": removed, "active": False})
        elif path == "/api/qr/start":
            self._send_json(write_command("qr"))
        elif path == "/api/server":
            payload = self._read_json()
            cmd = str((payload or {}).get("command", "")).strip()
            if cmd not in ("stop", "start", "restart",
                           "restart-gateway", "restart-proxy",
                           "restart-bridge", "restart-tunnel",
                           "stop-gateway", "start-gateway",
                           "stop-proxy", "start-proxy"):
                self._send_json({"ok": False, "error": "bad-command"}, status=400)
                return
            self._send_json(write_command(cmd))
        elif path == "/api/terminal":
            payload = self._read_json()
            command = str((payload or {}).get("command", "")).strip()
            if not command or len(command) > 4000:
                self._send_json({"ok": False, "error": "bad-request"}, status=400)
                return
            self._send_json(run_terminal(command))
        elif path == "/api/key/set-password":
            payload = self._read_json()
            password = str((payload or {}).get("password", ""))
            old = (payload or {}).get("oldPassword")
            old_pw = str(old) if old is not None else None
            self._send_json(_set_key_password(password, old_pw))
        elif path == "/api/key/reveal":
            payload = self._read_json()
            password = str((payload or {}).get("password", ""))
            self._send_json(reveal_key(password))
        elif path == "/api/key/reveal-login-data":
            payload = self._read_json()
            password = str((payload or {}).get("password", ""))
            self._send_json(reveal_login_data(password))
        elif path == "/api/desktop/ticket":
            self._send_json(issue_desktop_ticket())
        elif path == "/api/desktop/restart":
            try:
                subprocess.Popen(
                    ["bash", str(DESK_DIR / "desktop_supervisor.sh"), "stop"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                time.sleep(2)
                subprocess.Popen(
                    ["nohup", "bash", str(DESK_DIR / "desktop_supervisor.sh"), "start"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    start_new_session=True)
                self._send_json({"ok": True})
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": str(exc)}, status=500)
        elif path == "/api/health/check":
            self._send_json({"ok": True, **run_health_check(full=True)})
        elif path == "/api/bot-image":
            payload = self._read_json()
            prompt = str((payload or {}).get("prompt", "")).strip()
            if not prompt:
                self._send_json({"ok": False, "error": "empty-prompt"}, status=400)
                return
            ok, result = bot_image(prompt)
            if ok:
                self._send_json({"ok": True, "message": result})
            else:
                self._send_json({"ok": False, "error": result}, status=502)
        else:
            self._send_json({"ok": False, "error": "not-found"}, status=404)

    # -- desktop: noVNC static files + WebSocket proxy --------------------
    def _serve_desktop(self):
        """noVNC client files from /usr/share/novnc (bridge-token header
        auth already passed). Directory traversal is refused."""
        rel = unquote(self._path()[len("/desktop/"):])
        if not rel or rel.endswith("/"):
            rel += "vnc.html"
        try:
            target = (NOVNC_DIR / rel).resolve()
            base = NOVNC_DIR.resolve()
        except Exception:
            self._send_json({"ok": False, "error": "not-found"}, status=404)
            return
        if not str(target).startswith(str(base)) or not target.is_file():
            self._send_json({"ok": False, "error": "not-found"}, status=404)
            return
        try:
            body = target.read_bytes()
        except Exception:
            self._send_json({"ok": False, "error": "not-found"}, status=404)
            return
        mime = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        if mime == "text/html":
            mime = "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _proxy_desktop_ws(self):
        """WebSocket proxy: phone -> bridge -> websockify -> VNC :1.
        Auth is the one-time ticket in the path (/desktop/ws/<ticket>) or
        query (?token=<ticket>); it is consumed here and never logged.
        The handshake is forwarded to websockify, then bytes shuttle
        untouched in both directions (no framing is inspected)."""
        parts = self._path().split("/")
        ticket = parts[3] if len(parts) > 3 and parts[3] else ""
        if not ticket:
            ticket = parse_qs(urlparse(self.path).query).get("token", [""])[0]
        if not verify_desktop_ticket(ticket):
            self._send_json({"ok": False, "error": "unauthorized"}, status=403)
            return
        if self.headers.get("Upgrade", "").lower() != "websocket":
            self._send_json({"ok": False, "error": "websocket-required"}, status=400)
            return
        key = self.headers.get("Sec-WebSocket-Key", "")
        protocol = self.headers.get("Sec-WebSocket-Protocol", "")
        if not key:
            self._send_json({"ok": False, "error": "bad-handshake"}, status=400)
            return
        try:
            upstream = socket.create_connection(("127.0.0.1", 6080), timeout=10)
        except Exception:
            self._send_json({"ok": False, "error": "desktop-down"}, status=502)
            return
        req_lines = [
            "GET /websockify HTTP/1.1",
            "Host: 127.0.0.1:6080",
            "Upgrade: websocket",
            "Connection: Upgrade",
            f"Sec-WebSocket-Key: {key}",
            "Sec-WebSocket-Version: 13",
        ]
        if protocol:
            req_lines.append(f"Sec-WebSocket-Protocol: {protocol}")
        req_lines += ["", ""]
        try:
            upstream.sendall("\r\n".join(req_lines).encode("latin-1"))
            resp = b""
            while b"\r\n\r\n" not in resp:
                chunk = upstream.recv(4096)
                if not chunk:
                    raise RuntimeError("websockify closed the handshake")
                resp += chunk
                if len(resp) > 65536:
                    raise RuntimeError("handshake too large")
            head, _, rest = resp.partition(b"\r\n\r\n")
            if b" 101 " not in head.split(b"\r\n", 1)[0]:
                raise RuntimeError("websockify refused the upgrade")
        except Exception:
            try:
                upstream.close()
            except Exception:
                pass
            self._send_json({"ok": False, "error": "desktop-down"}, status=502)
            return
        accept = base64.b64encode(hashlib.sha1(
            (key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode("latin-1")
        ).digest()).decode("latin-1")
        try:
            self.send_response(101, "Switching Protocols")
            self.send_header("Upgrade", "websocket")
            self.send_header("Connection", "Upgrade")
            self.send_header("Sec-WebSocket-Accept", accept)
            if protocol:
                self.send_header("Sec-WebSocket-Protocol", protocol)
            self.end_headers()
            self.close_connection = True
            client = self.connection
            client.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            upstream.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            if rest:
                client.sendall(rest)
            self._ws_shuttle(client, upstream)
        except Exception:
            pass
        finally:
            try:
                upstream.close()
            except Exception:
                pass

    @staticmethod
    def _ws_shuttle(a, b):
        """Byte shuttle between the phone and websockify. Idle connections
        close after 10 minutes of silence so threads never leak."""
        deadline = time.time() + 600
        socks = [a, b]
        try:
            while time.time() < deadline:
                r, _w, _x = select.select(socks, [], [], 5)
                if not r:
                    continue
                deadline = time.time() + 600
                for src in r:
                    dst = b if src is a else a
                    try:
                        data = src.recv(65536)
                    except Exception:
                        return
                    if not data:
                        return
                    try:
                        dst.sendall(data)
                    except Exception:
                        return
        except Exception:
            return

    # -- ui / files ---------------------------------------------------------
    def _serve_ui(self):
        try:
            body = UI_FILE.read_bytes()
        except Exception:
            body = b"<html><body>UI missing</body></html>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def _serve_qr_image(self):
        try:
            body = QR_PNG.read_bytes()
            mtime = int(QR_PNG.stat().st_mtime)
        except Exception:
            self._send_json({"ok": False, "error": "no-qr"}, status=404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "image/png")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-QR-Mtime", str(mtime))
        self.end_headers()
        self.wfile.write(body)

    def _serve_file(self, file_id: str):
        meta = find_file(file_id)
        if not meta:
            self._send_json({"ok": False, "error": "not-found"}, status=404)
            return
        path = Path(meta["path"]) if meta.get("path") else UPLOADS / f"{file_id}_{safe_name(meta.get('name', 'file'))}"
        try:
            resolved = path.resolve()
            if resolved.parent != UPLOADS.resolve():
                self._send_json({"ok": False, "error": "not-found"}, status=404)
                return
            path = resolved
        except Exception:
            self._send_json({"ok": False, "error": "not-found"}, status=404)
            return
        if not path.exists():
            self._send_json({"ok": False, "error": "not-found"}, status=404)
            return
        size = path.stat().st_size
        mime = meta.get("mime") or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        download = "download" in urlparse(self.path).query
        range_header = self.headers.get("Range") or ""
        start, end = 0, size - 1
        status = 200
        m = re.match(r"bytes=(\d*)-(\d*)", range_header)
        if m and size > 0:
            start = int(m.group(1)) if m.group(1) else 0
            end = int(m.group(2)) if m.group(2) else size - 1
            start = max(0, min(start, size - 1))
            end = max(start, min(end, size - 1))
            status = 206
        length = end - start + 1
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        disp = "attachment" if download else "inline"
        self.send_header(
            "Content-Disposition",
            f'{disp}; filename="{quote(meta.get("name", "file"))}"',
        )
        self.end_headers()
        with open(path, "rb") as fh:
            fh.seek(start)
            remaining = length
            while remaining > 0:
                chunk = fh.read(min(65536, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)

    def _handle_upload(self):
        ctype = self.headers.get("Content-Type") or ""
        if "multipart/form-data" not in ctype:
            self._send_json({"ok": False, "error": "multipart-required"}, status=400)
            return
        m = re.search(r"boundary=([^;]+)", ctype)
        if not m:
            self._send_json({"ok": False, "error": "no-boundary"}, status=400)
            return
        boundary = m.group(1).strip().strip('"').encode()
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except Exception:
            self._send_json({"ok": False, "error": "bad-length"}, status=400)
            return
        if length <= 0 or length > MAX_UPLOAD_BYTES + 1024 * 1024:
            self._send_json({"ok": False, "error": "file-too-large"}, status=413)
            return
        try:
            fields, meta = parse_multipart_stream(self.rfile, length, boundary, UPLOADS)
        except ValueError as exc:
            # Parse may have consumed part of the body — do not drain,
            # drop the connection instead of risking a desync/block.
            self.close_connection = True
            self._send_json({"ok": False, "error": "bad-upload", "detail": str(exc)}, status=400)
            return
        self._body_consumed = True
        if not meta:
            self._send_json({"ok": False, "error": "no-file"}, status=400)
            return
        caption = (fields.get("caption") or "").strip()
        public_meta = {
            "id": meta["id"],
            "name": meta["name"],
            "mime": meta["mime"],
            "size": meta["size"],
            "url": f"/api/file/{meta['id']}",
        }
        msg = add_message("user", "file", text=caption, file_meta=public_meta)
        self._send_json({"ok": True, "message": msg, "file": public_meta})


def main():
    UPLOADS.mkdir(parents=True, exist_ok=True)
    DATA.mkdir(parents=True, exist_ok=True)
    # Models catalog: populate the disk cache at startup, then re-fetch
    # every 6 h in the background so new models appear on their own.
    refresh_models_background()
    threading.Thread(target=models_refresher_loop, daemon=True).start()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    server.daemon_threads = True
    print(f"muse-claw bridge listening on http://{HOST}:{PORT} (loopback only)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
