#!/usr/bin/env python3
"""Build + apply the gateway auto-switch chain over ALL models (Telegram side).

Usage:
  models_chain.py [--primary <model-id>] [--dry-run]

Order (user order 2026-12-01): free models first (least-usage-first),
then paid models (least-usage-first). The chain tries each in turn and
skips failures. The PRIMARY stays free; paid models are fallbacks only.

Hard limits: never top up, never buy credits, never spend money — a paid
fallback only answers if the account already has paid balance (right now
$0, so paid fallbacks fail with 402 and the chain moves on; nothing is
spent).

Mechanism: reuses the existing page_openrouter.py apply (same writer the
Server Control page and the app use) with allow_paid_fallbacks=true — no
parallel mechanism. The gateway hot-reloads the new plan (no restart).

Source is ALWAYS the live catalog (proxy GET /v1/models, falling back to
OpenRouter's public /models) — never a static list. Usage counts come
from the bridge usage file + the proxy log (same merge the app uses).

--dry-run prints the chain without writing anything. No model calls,
no quota spent.
"""
import argparse
import json
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

CONFIG = Path("/home/hatch/.openclaw/openclaw.json")
APPLY = Path("/home/hatch/workspace/custom-connectors/custom.openclaw/bin/page_openrouter.py")
PROXY_MODELS = "http://127.0.0.1:18790/v1/models"
OR_API_MODELS = "https://openrouter.ai/api/v1/models"
USAGE_FILE = Path("/home/hatch/workspace/android-app/bridge/data/usage.json")
PROXY_LOG = Path("/home/hatch/.openclaw/proxy.log")
GATEWAY_LOG = Path("/home/hatch/.openclaw/gateway.log")


def fetch_models():
    for url in (PROXY_MODELS, OR_API_MODELS):
        try:
            req = urllib.request.Request(url, headers={"Accept": "application/json",
                                                       "User-Agent": "Muse-Claw/1.0"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = json.loads(resp.read().decode("utf-8", "replace"))
            models = data.get("data") if isinstance(data, dict) else None
            if isinstance(models, list) and models and all(
                    isinstance(m, dict) and m.get("id") for m in models):
                return models, url
        except Exception:
            continue
    return [], None


def usage_counts():
    merged = {}
    try:
        for model, e in json.loads(USAGE_FILE.read_text(encoding="utf-8")).items():
            s = merged.setdefault(model, {"attempts": 0, "ok": 0, "limited": 0})
            s["attempts"] += int(e.get("attempts", 0))
            s["ok"] += int(e.get("ok", 0))
            s["limited"] += int(e.get("limited", 0))
    except Exception:
        pass
    try:
        pat = re.compile(r"POST /v1/chat/completions model=(\S+) -> (\d+)")
        for model, status in pat.findall(
                PROXY_LOG.read_text(encoding="utf-8", errors="replace")):
            s = merged.setdefault(model, {"attempts": 0, "ok": 0, "limited": 0})
            s["attempts"] += 1
            if status == "200":
                s["ok"] += 1
            elif status == "429":
                s["limited"] += 1
    except Exception:
        pass
    return merged


def current_primary():
    try:
        cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
        entry = ((cfg.get("agents") or {}).get("entries") or {}).get("main") or {}
        model = entry.get("model") or {}
        primary = model.get("primary") or ""
        return primary[len("openrouter/"):] if primary.startswith("openrouter/") else primary
    except Exception:
        return ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--primary", default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    models, source = fetch_models()
    if not models:
        print("models_chain: live catalog unreachable (proxy + public API both failed)",
              file=sys.stderr)
        sys.exit(1)
    counts = usage_counts()
    free = [m for m in models if str(m.get("id", "")).endswith(":free")]
    paid = [m for m in models if not str(m.get("id", "")).endswith(":free")]
    key = lambda m: (counts.get(m["id"], {}).get("attempts", 0), m["id"])
    free.sort(key=key)
    paid.sort(key=key)

    primary = args.primary or current_primary()
    free_ids = [m["id"] for m in free]
    if not primary or primary not in free_ids:
        primary = free_ids[0] if free_ids else ""
    if not primary:
        print("models_chain: no free model in the live catalog", file=sys.stderr)
        sys.exit(1)
    fallbacks = [i for i in free_ids if i != primary] + [m["id"] for m in paid]

    print(f"# live catalog: {len(models)} models ({len(free)} free, {len(paid)} paid; source: {source})")
    print(f"# primary: {primary}")
    print(f"# fallbacks: {len(fallbacks)} (free {len(free_ids) - 1} + paid {len(paid)})")
    if args.dry_run:
        print("# dry-run: chain NOT written")
        print(json.dumps({"primary": primary, "fallbacks": fallbacks}, ensure_ascii=False))
        return

    payload = json.dumps({"primary": primary, "fallbacks": fallbacks,
                          "allow_paid_fallbacks": True})
    rc = subprocess.run([sys.executable, str(APPLY), "apply"], input=payload,
                        capture_output=True, text=True, timeout=120)
    try:
        result = json.loads(rc.stdout or "{}")
    except Exception:
        result = {"ok": False, "error": rc.stderr[:300] or "apply-failed"}
    if not result.get("ok"):
        print(f"models_chain: apply failed: {result.get('error')}", file=sys.stderr)
        sys.exit(1)
    print(f"# applied: primary {result.get('primary')}, "
          f"{len(result.get('fallbacks') or [])} fallbacks")

    # Verify the gateway hot-reloaded the new plan (no restart needed).
    for _ in range(30):
        time.sleep(2)
        try:
            tail = GATEWAY_LOG.read_text(encoding="utf-8", errors="replace")[-20000:]
        except Exception:
            continue
        if "config hot reload applied" in tail and "agents.defaults.model" in tail:
            print("# verified: gateway hot-reloaded the new model plan")
            return
        if "config reload skipped" in tail.split("config hot reload applied")[-1]:
            print("# WARNING: gateway skipped the reload — check gateway.log",
                  file=sys.stderr)
            sys.exit(1)
    print("# WARNING: no hot-reload line in gateway.log within 60s — "
          "verify the plan took effect before relying on it", file=sys.stderr)


if __name__ == "__main__":
    main()
