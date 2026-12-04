# v1.0.5 re-bake brief — SUPERSEDED, DO NOT FOLLOW

> SUPERSEDED 2026-11-30 ~01:45 EET: ngrok is PROVEN DEAD on this VM
> (ERR_NGROK_9009 + direct-443 blocked — see
> ~/workspace/custom-connectors/custom.ngrok/CONNECTOR.md), and the user
> ordered the build on github.com at 01:35 (Cloudflare Worker path
> STOPPED). The re-bake must follow
> ~/workspace/android-app/github-pointer/DESIGN.md instead (raw-pointer
> fetch, POINTER_URL baked, no ngrok header, no poll change). The text
> below is kept as a record of the abandoned ngrok plan.

# v1.0.5 re-bake brief — run ONLY after the ngrok token lands and the URL is verified

## Trigger (all must be true before starting)
1. User pasted the REAL ngrok authtoken into the Server Control page ngrok field (dummy TEST-123-ABC gate passed first).
2. `~/workspace/android-app/ngrok/token.txt` exists (0600) and the supervisor started the agent.
3. `~/workspace/android-app/ngrok_url.txt` holds the static dev-domain URL (e.g. https://<name>.ngrok-free.app).
4. Outside verification passed: GET <url>/healthz → 200, UI → 200, no-token → 401, interstitial check with browser-like headers (no warning page).
5. KILL-TEST passed: kill the ngrok agent, supervisor restarts it, the SAME dev-domain URL answers again — record recovery time.

## Build (coordinator: reuse the v1.0.2–v1.0.4 build path, build_manual.py + ~/jdk17)
- Bake the verified ngrok URL (NOT the serveo URL) as BRIDGE_URL.
- Add the `ngrok-skip-browser-warning: true` header to every app request (interceptor + health check), same mechanism as the serveo header in v1.0.2.
- SLOW THE HEALTH POLL: every 2–5 minutes, foreground-only (never while the app is backgrounded). ngrok free cap is 20,000 req/month + 1 GB/mo — a 30 s poll left open 24/7 (~86,400/mo) would kill the tunnel in ~7 days. At 2 h/day use + 2–5 min poll it fits (~7,200/mo).
- Keep everything from v1.0.4: Telegram health fix, full OpenRouter models section, all AI-review fixes (onRenderProcessGone, cancelAutoRetry, download host-check, 8 MiB fetch cap, unconditional load after ~20 s), launch health strip + Control-screen health card.
- No code changes beyond the URL + header + poll interval unless a gate fails.

## Gates (all must pass; any failure blocks delivery)
- launch_gate 47/47, e2e 22/22, server control 9/9 (same gates as v1.0.2–v1.0.4).
- Parent verifies independently: SHA match, baked URL == ngrok_url.txt, healthz/UI 200 through the ngrok URL, no-token 401, only the ngrok URL in classes.dex.

## Deliver
- Upload via remote-storage, send the user the download link + install-immediately note.
- Update MEMORY.md (v1.0.5 SHA, URL, gates) and the dostour current-state paragraph.
- After delivery: raise the Proton recovery phrase (deferred until the app is stable — this delivery makes it stable).

## Never
- Never bake a serveo URL again. Never print/log the ngrok authtoken or any token value. Never pay. Never touch his Google/Gmail.
