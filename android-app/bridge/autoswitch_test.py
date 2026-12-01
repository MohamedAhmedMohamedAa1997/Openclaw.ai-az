#!/usr/bin/env python3
"""Canned auto-switch-chain tests for v1.2.0 (no network, no OpenRouter
calls — the free quota is exhausted until 02:00 Cairo Dec 2).

Proves, with stubbed model calls:
1. Chain order: all free models first (least-used-first), then all paid
   models in live-catalog order, no duplicates.
2. Chat reaches paid models when free 429, skips their 402s, and reports
   the model that actually answered.
3. Chat with free quota out skips free entirely, tries paid, and reports
   quota_exceeded with the paid-402 detail when all fail.
4. Agent walks the same chain across calls (tried-set advances), returns
   the paid model that answered, and reports quota-exhausted-paid-
   unavailable when free 429 + paid 402.
5. Preflight lets the job proceed when paid models exist to try, refuses
   fast when none exist.
6. Manual selection still refuses paid models (apply guard intact).
Usage: python3 bridge/autoswitch_test.py
"""
import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("bridge_mod", HERE / "bridge.py")
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)

PASS = 0
FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"PASS: {name}")
    else:
        FAIL += 1
        print(f"FAIL: {name} {detail}")


FREE = ["free-a:free", "free-b:free", "free-c:free"]
PAID = ["paid-x", "paid-y", "paid-z"]
CATALOG = [{"id": m} for m in FREE + PAID]


def fake_state(remaining):
    return {"key": {"freeDailyRemaining": remaining},
            "models": CATALOG,
            "currentPrimary": "free-a:free",
            "currentFallbacks": ["free-b:free"]}


bridge.openrouter_state = lambda force=False: fake_state(bridge._t_remaining)
bridge.model_usage_counts = lambda: {}
bridge.record_bridge_usage = lambda *a, **k: None
bridge.load_messages = lambda: []
bridge.run_health_check = lambda full=False: {"gateway": True, "proxy": True,
                                              "bridge": True, "tunnel": True}
bridge._t_remaining = 5

# ---- 1. chain order ----
order = bridge.all_models_order(fake_state(5))
check("chain: free first then paid, no dupes",
      order[:3] == ["free-a:free", "free-b:free", "free-c:free"]
      and order[3:] == PAID and len(order) == len(set(order)),
      str(order))
check("agent chain: verified free first, then rest",
      bridge.agent_chain(fake_state(5))[:4] == bridge.AGENT_MODELS,
      str(bridge.agent_chain(fake_state(5))[:6]))
check("agent chain: contains paid tail",
      bridge.agent_chain(fake_state(5))[-3:] == PAID)

calls = []


def canned_chat(responses):
    calls.clear()
    def _pc(model, messages):
        calls.append(model)
        return responses.get(model, (500, ""))
    bridge.proxy_chat = _pc


def canned_agent(responses):
    def _pa(model, messages, tools=None, max_tokens=1000):
        calls.append(model)
        st, msg = responses.get(model, (500, {"_error": "boom"}))
        return st, msg, {}
    bridge.proxy_agent_chat = _pa


# ---- 2. chat reaches paid when free 429 ----
canned_chat({"free-a:free": (429, ""), "free-b:free": (429, ""),
             "free-c:free": (429, ""), "paid-x": (402, ""),
             "paid-y": (200, "paid answer")})
bridge._t_remaining = 5
r = bridge.do_chat("hello")
check("chat: free 429 -> paid answers, model reported",
      r["status"] == "ok" and r["model"] == "paid-y" and r["reply"] == "paid answer",
      str(r))
check("chat: tried free first, then paid in order",
      calls == ["free-a:free", "free-b:free", "free-c:free", "paid-x", "paid-y"],
      str(calls))

# ---- 3. chat with free quota out: free skipped, paid 402s reported ----
canned_chat({"paid-x": (402, ""), "paid-y": (402, ""), "paid-z": (402, "")})
bridge._t_remaining = 0
r = bridge.do_chat("hello")
check("chat: free-out skips free, all paid 402 -> quota_exceeded",
      r["status"] == "quota_exceeded" and "paid" in r["detail"] and "402" in r["detail"],
      str(r))
check("chat: free-out made zero free calls",
      all(c.endswith(":free") is False for c in calls), str(calls))

# ---- 3b. chat with free quota out: a paid model answers ----
canned_chat({"paid-x": (402, ""), "paid-y": (200, "paid answer 2")})
bridge._t_remaining = 0
r = bridge.do_chat("hello")
check("chat: free-out, paid answers -> ok with paid model",
      r["status"] == "ok" and r["model"] == "paid-y", str(r))

# ---- 4. agent walks the chain, tried-set advances ----
canned_agent({
    bridge.AGENT_MODELS[0]: (429, {"_error": "rate limited"}),
    bridge.AGENT_MODELS[1]: (429, {"_error": "rate limited"}),
    bridge.AGENT_MODELS[2]: (429, {"_error": "rate limited"}),
    bridge.AGENT_MODELS[3]: (429, {"_error": "rate limited"}),
    "free-a:free": (429, {"_error": "rate limited"}),
    "free-b:free": (429, {"_error": "rate limited"}),
    "free-c:free": (429, {"_error": "rate limited"}),
    "paid-x": (402, {"_error": "no balance"}),
    "paid-y": (200, {"content": "agent paid answer", "tool_calls": []}),
})
bridge._t_remaining = 5
job = {"requests_used": 0, "warnings": []}
model, msg = None, {}
for _ in range(4):  # chain advances across calls via the tried-set
    model, msg = bridge._agent_model_call(job, [{"role": "user", "content": "hi"}])
    if model is not None:
        break
check("agent: chain reaches paid, returns paid model",
      model == "paid-y" and (msg.get("content") or "") == "agent paid answer",
      f"model={model} msg={msg}")
check("agent: job model + tried-set recorded",
      job.get("model") == "paid-y" and "paid-y" in (job.get("models_tried") or []),
      str(job.get("models_tried")))
check("agent: paid warning recorded once",
      any("المدفوعة" in (w or "") for w in job.get("warnings", [])),
      str(job.get("warnings")))

# ---- 4b. agent all-fail: free 429 + paid 402 -> paid-unavailable ----
canned_agent({m: (429, {"_error": "limited"}) for m in
              bridge.AGENT_MODELS + FREE} |
             {m: (402, {"_error": "no balance"}) for m in PAID})
bridge._t_remaining = 0
job2 = {"requests_used": 0, "warnings": []}
# _agent_model_call tries 4 fresh models per call; loop until it gives up
err = None
for _ in range(6):
    model, msg = bridge._agent_model_call(job2, [{"role": "user", "content": "hi"}])
    if model is not None:
        break
    err = msg.get("_error", "")
    if "budget" in err:
        break
check("agent: free 429 + paid 402 -> quota-exhausted-paid-unavailable",
      err == "quota-exhausted-paid-unavailable", f"err={err}")

# ---- 5. preflight ----
bridge._t_remaining = 0
job3 = {"warnings": []}
ok, reason = bridge._agent_preflight(job3)
check("preflight: quota out but paid exist -> proceeds",
      ok is True, f"ok={ok} reason={reason}")
bridge.openrouter_state = lambda force=False: {"key": {"freeDailyRemaining": 0},
                                              "models": [{"id": m} for m in FREE],
                                              "currentPrimary": "free-a:free",
                                              "currentFallbacks": []}
job4 = {"warnings": []}
ok, reason = bridge._agent_preflight(job4)
check("preflight: quota out and no paid models -> refuses fast",
      ok is False and "متبقي 0" in reason, f"ok={ok} reason={reason}")

# ---- 6. manual apply still refuses paid ----
res = bridge._exec_apply_model({"primary": "paid-x", "fallbacks": []})
check("manual apply: paid primary refused (guard intact)",
      res.get("ok") is False, str(res))

print(f"----------------------------------------\nPASS={PASS} FAIL={FAIL}")
sys.exit(0 if FAIL == 0 else 1)
