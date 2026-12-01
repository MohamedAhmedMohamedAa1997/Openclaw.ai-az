#!/usr/bin/env python3
"""OpenRouter state + model-plan helper for the server-control page.

Two modes, both print exactly one JSON object on stdout:

  state  -> {"key": {...}|null, "models": [...], "currentPrimary": str|null,
             "currentFallbacks": [str]}
            The key block comes from OpenRouter's own GET /api/v1/auth/key
            (usage totals + the free-model daily quota), reached with the
            connector's credential surrogate exactly like
            bin/openrouter_proxy.py does — the real key is never read,
            printed, or stored here. The model catalog comes from the
            local proxy's GET /v1/models (which attaches the credential
            itself), falling back to OpenRouter's public /models. The
            current model plan is read from ~/.openclaw/openclaw.json.

  apply  -> stdin: {"primary": "<model id>", "fallbacks": ["<id>", ...]}
            Writes the plan into ~/.openclaw/openclaw.json as
            agents.defaults.model and agents.entries.main.model
            ({primary: "openrouter/<id>", fallbacks: [...]}) — the shape
            the gateway's own config schema accepts, and the mechanism by
            which the gateway fails over to the next model on its own
            when one errors or runs out of quota. SAFETY RULE: the
            primary must be a free model, and by default every fallback
            must be free too (in the live catalog's ":free" set; if the
            catalog is unreachable, the ":free" suffix alone decides). A
            paid model is refused — nothing on this server may ever cost
            money. EXCEPTION (user order 2026-12-01, gateway auto-switch
            chain): when the caller passes "allow_paid_fallbacks": true,
            paid models may appear in the FALLBACKS only (free first,
            then paid, in caller order) and the 32-cap is lifted. The
            primary must still be free. This spends nothing: a paid
            fallback only answers if the account already has paid
            balance (currently $0, so paid fallbacks fail with 402 and
            the chain moves on). Never top up, never buy credits.
            Prints {"ok": true, ...} or {"ok": false, "error": "..."}.

OPENCLAW_CONFIG_PATH overrides the config path (testing only).
"""

import json
import os
import sys
import urllib.request

sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")
os.environ.setdefault("no_proxy", "127.0.0.1,localhost")

CONFIG = os.environ.get(
    "OPENCLAW_CONFIG_PATH", os.path.expanduser("~/.openclaw/openclaw.json")
)
PROXY_MODELS = "http://127.0.0.1:18790/v1/models"
OR_API = "https://openrouter.ai/api/v1"


def surrogate() -> str:
    from dynamic_credentials import dynamic_credential_entry

    return str(dynamic_credential_entry("custom.openrouter")["surrogate"]).strip()


def get_json(url: str, headers: dict | None = None, timeout: int = 40):
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def fetch_models() -> list:
    try:
        data = get_json(PROXY_MODELS).get("data", [])
        if data:
            return data
    except Exception:
        pass
    try:
        return get_json(
            OR_API + "/models",
            {"Authorization": f"Bearer {surrogate()}"},
        ).get("data", [])
    except Exception:
        return []


def shape_model(m: dict) -> dict:
    pricing = m.get("pricing") or {}
    ctx = m.get("context_length")
    return {
        "id": str(m.get("id", "")),
        "name": str(m.get("name") or m.get("id", "")),
        "contextLength": ctx if isinstance(ctx, (int, float)) else None,
        "promptPrice": str(pricing.get("prompt", "")),
        "completionPrice": str(pricing.get("completion", "")),
    }


def bare(model_id):
    if isinstance(model_id, str) and model_id.startswith("openrouter/"):
        return model_id[len("openrouter/"):]
    return model_id


def read_current(cfg: dict):
    try:
        agents = cfg.get("agents") or {}
        entry = ((agents.get("entries") or {}).get("main") or {}).get("model")
        if not isinstance(entry, dict) or not entry.get("primary"):
            entry = (agents.get("defaults") or {}).get("model") or {}
        primary = entry.get("primary")
        fallbacks = entry.get("fallbacks") or []
        return (
            bare(primary) if isinstance(primary, str) else None,
            [bare(f) for f in fallbacks if isinstance(f, str)],
        )
    except Exception:
        return None, []


def load_config() -> dict:
    try:
        with open(CONFIG, encoding="utf-8") as fh:
            parsed = json.load(fh)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def read_stdin_guarded(timeout: float = 1.0) -> str:
    """Read piped stdin without ever blocking on an open-but-quiet pipe.

    A plain sys.stdin.read() hangs forever when stdin is a held-open pipe
    with no writer activity (e.g. a shell session whose stdin stays open) —
    that froze the e2e gate for 28 minutes. select() waits at most `timeout`
    for data-or-EOF; the bridge writes its input and closes the pipe right
    after spawn, so a real piped value is always there within milliseconds.
    """
    try:
        if sys.stdin.isatty():
            return ""
        import select
        ready, _, _ = select.select([sys.stdin], [], [], timeout)
        if not ready:
            return ""
        return sys.stdin.read()
    except Exception:
        return ""


def stdin_key() -> str:
    """Optional OpenRouter key piped on stdin (the bridge passes the active
    app key). Used only for the /auth/key read in state mode. Never printed
    or logged. Empty unless stdin is a pipe carrying a well-formed key."""
    data = read_stdin_guarded().strip()
    return data if data.startswith("sk-or-") and len(data) <= 300 else ""


def do_state() -> None:
    key = None
    # The app-entered key (when the bridge pipes one in) describes ITS
    # account's quota; otherwise the connector's own credential is used.
    bearer = stdin_key() or surrogate()
    try:
        data = get_json(
            OR_API + "/auth/key",
            {"Authorization": f"Bearer {bearer}"},
        ).get("data") or {}
        free_daily = data.get("free_model_daily_requests") or {}
        key = {
            "isFreeTier": bool(data.get("is_free_tier")),
            "usageTotal": data.get("usage"),
            "usageDaily": data.get("usage_daily"),
            "usageWeekly": data.get("usage_weekly"),
            "usageMonthly": data.get("usage_monthly"),
            "limit": data.get("limit"),
            "limitRemaining": data.get("limit_remaining"),
            "freeDailyUsed": free_daily.get("used"),
            "freeDailyLimit": free_daily.get("limit"),
            "freeDailyRemaining": free_daily.get("remaining"),
            "expiresAt": data.get("expires_at"),
        }
    except Exception:
        key = None
    models = [shape_model(m) for m in fetch_models() if m.get("id")]
    primary, fallbacks = read_current(load_config())
    print(
        json.dumps(
            {
                "key": key,
                "models": models,
                "currentPrimary": primary,
                "currentFallbacks": fallbacks,
            }
        )
    )


def do_apply() -> None:
    try:
        payload = json.loads(read_stdin_guarded() or "{}")
    except Exception:
        print(json.dumps({"ok": False, "error": "bad-request"}))
        return
    primary = str(payload.get("primary") or "")
    fallbacks = [str(f) for f in (payload.get("fallbacks") or [])]
    catalog = fetch_models()
    free_ids = {
        str(m.get("id")) for m in catalog if str(m.get("id", "")).endswith(":free")
    }

    def is_free(model_id: str) -> bool:
        if free_ids:
            return model_id in free_ids
        return model_id.endswith(":free")

    # All-models chain (gateway auto-switch, user order 2026-12-01): when
    # the caller passes allow_paid_fallbacks, paid models may appear in
    # the FALLBACKS (free first, then paid, in caller order) and the
    # 32-cap is lifted. The PRIMARY must still be free. Without the flag,
    # behavior is unchanged: free-only, cap 32.
    allow_paid = bool(payload.get("allow_paid_fallbacks"))
    if not primary or not is_free(primary):
        print(json.dumps({"ok": False, "error": "primary-not-free"}))
        return
    cap = 1000 if allow_paid else 32
    clean: list[str] = []
    for fb in fallbacks:
        if fb != primary and fb not in clean and (allow_paid or is_free(fb)):
            clean.append(fb)
        if len(clean) >= cap:
            break
    cfg = load_config()
    if not cfg:
        print(json.dumps({"ok": False, "error": "config-unreadable"}))
        return
    model_obj = {
        "primary": "openrouter/" + primary,
        "fallbacks": ["openrouter/" + f for f in clean],
    }
    agents = cfg.setdefault("agents", {})
    agents.setdefault("defaults", {})["model"] = model_obj
    agents.setdefault("entries", {}).setdefault("main", {})["model"] = model_obj
    tmp_path = CONFIG + ".page-tmp"
    with open(tmp_path, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, indent=2, ensure_ascii=False)
    os.replace(tmp_path, CONFIG)
    print(json.dumps({"ok": True, "primary": primary, "fallbacks": clean}))


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "state"
    if mode == "apply":
        do_apply()
    else:
        do_state()
