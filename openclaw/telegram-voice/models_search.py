#!/usr/bin/env python3
"""Search the LIVE OpenRouter model catalog (Telegram / gateway side).

Usage:
  models_search.py <query>          search id/name (substring, case-insensitive)
  models_search.py --free           list all free models, least-usage-first
  models_search.py --all            list every model, free first then paid

Source is ALWAYS the live catalog (proxy GET /v1/models, falling back to
OpenRouter's public /models) — never a static list, never the disk cache.
Usage counts come from the bridge usage file + the proxy log (same merge
the app uses), so "least usage" means least tried on this server.

Prints one line per model: id | free/paid | attempts ok limited |
context | prompt/completion price. No model calls, no quota spent.
"""
import json
import re
import sys
import urllib.request
from pathlib import Path

PROXY_MODELS = "http://127.0.0.1:18790/v1/models"
OR_API_MODELS = "https://openrouter.ai/api/v1/models"
USAGE_FILE = Path("/home/hatch/workspace/android-app/bridge/data/usage.json")
PROXY_LOG = Path("/home/hatch/.openclaw/proxy.log")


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


def is_free(m):
    return str(m.get("id", "")).endswith(":free")


def show(m, counts):
    u = counts.get(str(m.get("id")), {"attempts": 0, "ok": 0, "limited": 0})
    pricing = m.get("pricing") or {}
    print(f"{m.get('id')} | {'free' if is_free(m) else 'paid'} | "
          f"tried {u['attempts']} ok {u['ok']} limited {u['limited']} | "
          f"ctx {m.get('context_length')} | "
          f"${pricing.get('prompt')}/${pricing.get('completion')}")


def main():
    args = sys.argv[1:]
    models, source = fetch_models()
    if not models:
        print("models_search: live catalog unreachable (proxy + public API both failed)",
              file=sys.stderr)
        sys.exit(1)
    counts = usage_counts()
    print(f"# live catalog: {len(models)} models (source: {source})")
    if "--free" in args:
        sel = sorted([m for m in models if is_free(m)],
                     key=lambda m: (counts.get(m["id"], {}).get("attempts", 0), m["id"]))
    elif "--all" in args:
        free = sorted([m for m in models if is_free(m)],
                      key=lambda m: (counts.get(m["id"], {}).get("attempts", 0), m["id"]))
        paid = sorted([m for m in models if not is_free(m)],
                      key=lambda m: (counts.get(m["id"], {}).get("attempts", 0), m["id"]))
        sel = free + paid
    else:
        q = " ".join(args).strip().lower()
        if not q:
            print("usage: models_search.py <query> | --free | --all", file=sys.stderr)
            sys.exit(2)
        sel = [m for m in models
               if q in str(m.get("id", "")).lower() or q in str(m.get("name", "")).lower()]
        sel.sort(key=lambda m: (not is_free(m),
                                counts.get(m["id"], {}).get("attempts", 0), m["id"]))
        sel = sel[:15]
    for m in sel:
        show(m, counts)
    print(f"# shown: {len(sel)}")


if __name__ == "__main__":
    main()
