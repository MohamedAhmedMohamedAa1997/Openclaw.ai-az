#!/usr/bin/env python3
"""Keep the gateway auto-switch chain in sync with the LIVE OpenRouter catalog.

User order 2026-12-01: the app must update whenever new models appear on
https://openrouter.ai/models. That page lists the PUBLIC catalog (472
models on 2026-12-01), but the chain only ever holds the CHAT-USABLE
subset: GET /v1/models WITH this account's key returns 437 — the page's
extra 35 are :batch variants (Batch API only, not chat completions),
contributor-only and niche models that cannot answer a chat call. So
this script diffs the authenticated (chat-usable) catalog against the
persisted gateway plan (openclaw.json) and adds whatever is new; the
models sheet itself already lists all 472 live from the public API.

Rules:
- The current PRIMARY is never changed (free or paid — his choice stands).
- New FREE models are appended at the end of the free section; new PAID
  models at the very end. Existing order is preserved (no re-sorting).
- Fallbacks delisted from the catalog are dropped (the primary is kept
  even if delisted — the gateway fails over to the fallbacks anyway).
- Nothing is ever bought or topped up; a paid model only answers if the
  account already holds paid balance.
- Writes go through page_openrouter.py apply (allow_paid_fallbacks, cap
  1000) — the same writer the app's apply button uses.
- No change -> exit 0, prints {"changed": false}. Change -> writes,
  verifies by re-reading state, prints the summary. Failure -> exit 1.
- Appends one line per run to model-chain-sync.log (goal hidden_files).

Run on demand, or via the model-chain-sync cron (every 6 hours).
"""

import json
import os
import subprocess
import sys
from datetime import datetime, timezone

BIN = os.path.expanduser(
    "~/workspace/custom-connectors/custom.openclaw/bin"
)
LOG = os.path.expanduser(
    "~/workspace/goals/continuous-short-video-production/"
    "hidden_files/model-chain-sync.log"
)


def state():
    out = subprocess.run(
        [sys.executable, os.path.join(BIN, "page_openrouter.py")],
        capture_output=True, text=True, timeout=90,
    )
    if out.returncode != 0:
        raise RuntimeError(f"state failed: {out.stderr.strip()[:200]}")
    return json.loads(out.stdout)


def apply(primary, fallbacks):
    payload = json.dumps(
        {"primary": primary, "fallbacks": fallbacks,
         "allow_paid_fallbacks": True}
    )
    proc = subprocess.run(
        [sys.executable, os.path.join(BIN, "page_openrouter.py"), "apply"],
        input=payload, capture_output=True, text=True, timeout=120,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"apply failed: {proc.stderr.strip()[:200]}")
    res = json.loads(proc.stdout)
    if not res.get("ok"):
        raise RuntimeError(f"apply refused: {res.get('error')}")
    return res


def log_line(msg):
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as fh:
            fh.write(
                f"{datetime.now(timezone.utc).isoformat()} {msg}\n"
            )
    except Exception:
        pass


def main():
    try:
        st = state()
    except Exception as exc:  # noqa: BLE001
        log_line(f"ERROR state: {exc}")
        print(json.dumps({"ok": False, "error": str(exc)}))
        return 1
    live = [m.get("id") for m in st.get("models", []) if m.get("id")]
    live_ids = set(live)
    primary = st.get("currentPrimary")
    fallbacks = list(st.get("currentFallbacks") or [])
    if not primary:
        log_line("ERROR no current primary")
        print(json.dumps({"ok": False, "error": "no-current-primary"}))
        return 1
    chain = {primary} | set(fallbacks)
    free_live = [m for m in live if m.endswith(":free")]
    paid_live = [m for m in live if not m.endswith(":free")]
    new_free = [m for m in free_live if m not in chain]
    new_paid = [m for m in paid_live if m not in chain]
    kept = [f for f in fallbacks if f in live_ids]
    dropped = [f for f in fallbacks if f not in live_ids]
    if not new_free and not new_paid and not dropped:
        summary = {
            "ok": True, "changed": False,
            "catalog": len(live_ids), "chain": len(chain),
            "primary": primary,
        }
        log_line(f"OK no change catalog={len(live_ids)} chain={len(chain)}")
        print(json.dumps(summary))
        return 0
    free_kept = [f for f in kept if f.endswith(":free")]
    paid_kept = [f for f in kept if not f.endswith(":free")]
    new_fallbacks = free_kept + new_free + paid_kept + new_paid
    try:
        apply(primary, new_fallbacks)
    except Exception as exc:  # noqa: BLE001
        log_line(f"ERROR apply: {exc}")
        print(json.dumps({"ok": False, "error": str(exc)}))
        return 1
    try:
        st2 = state()
        ok = (
            st2.get("currentPrimary") == primary
            and list(st2.get("currentFallbacks") or []) == new_fallbacks
        )
    except Exception:
        ok = False
    summary = {
        "ok": bool(ok), "changed": True,
        "catalog": len(live_ids), "chain": len(new_fallbacks) + 1,
        "primary": primary,
        "added_free": new_free, "added_paid": new_paid,
        "dropped": dropped,
    }
    log_line(
        f"OK updated catalog={len(live_ids)} chain={len(new_fallbacks) + 1} "
        f"+free={len(new_free)} +paid={len(new_paid)} -dropped={len(dropped)}"
    )
    print(json.dumps(summary))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
