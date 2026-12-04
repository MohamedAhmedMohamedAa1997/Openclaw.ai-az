# Free tunnel comparison — Muse-Claw bridge (2026-11-30 00:25 EET)

Goal: the bridge http://127.0.0.1:18791 reachable at a STABLE URL that never
changes and never stops, free forever, for one Android phone app (WebView).

Hard constraints (proven on this VM): the sandbox DNS resolver REFUSES all SRV
queries and loopback UDP is blocked (cloudflared is blocked by this — edge
discovery needs SRV). Egress goes through a CONNECT proxy ($https_proxy,
credentials rotate per session). Plain HTTPS works (curl, Go binaries). No
cost ever, no card, no payment method. Signups use the work email only.
A browser-warning interstitial on first load is a real problem for the
Android WebView unless the app's auto-continue handles it.

## Scores (1-5, 5 best)

| # | Service | Free, no card | Stable URL (free) | Limits | Interstitial | Runs from this VM | Overall |
|---|---------|---------------|-------------------|--------|--------------|-------------------|---------|
| 1 | **zrok** | 5 ($0, no card) | 5 (reserved name free) | 5 (5 GB/24h, 7.5k req/share/5min) | 3 (one-time click-through, cookie) | 5 (proven HTTPS) | **WINNER** |
| 2 | ngrok | 5 ($0, no card) | 4 (1 static dev domain, ngrok-chosen) | 2 (1 GB/mo, 20k req/mo) | 2 (every browser visit) | 3 (unproven; agent dials TLS) | Runner-up, disqualified by cap |
| 3 | Tailscale Funnel | 5 (Personal free) | 5 (stable ts.net name) | 4 (unpublished cap) | 5 (none) | 2 (needs his account + tailnet join; unproven here) | Strong 2nd, needs his account |
| 4 | Cloudflare Tunnel | 5 ($0) | 5 (named, own domain on CF) | 5 (no published cap) | 5 (none) | 0 (BLOCKED: SRV refused, proven tonight) | Out — blocked on this VM |
| 5 | serveo | 5 (no account) | 1 (rotates ~12 min) | 3 (502 windows) | 2 (handled by app) | 5 (live now) | Stopgap only |
| 6 | localhost.run | 5 (free random) | 1 (random; custom $9/mo) | 3 | 5 (none) | 4 (CONNECT path works; direct SSH blocked) | Out — rotates + paid stable |
| 7 | Pinggy | 5 (no signup) | 1 (60-min timeout, random) | 4 (unlimited data) | 3 (one-time screening page) | 4 (plain SSH, likely works) | Out — 60-min limit |
| 8 | LocalCan | 5 | 1 (60-min sessions) | 2 (1 GB/mo) | 4 (none known) | 3 (Linux CLI unproven) | Out — 60-min limit |
| 9 | bore | 5 (no account) | 1 (random port, TCP only, no HTTPS) | 3 (none published) | 5 (none) | 3 (outbound TCP unproven) | Out — no HTTPS hostname |
| 10 | localtunnel | 5 (no account) | 2 (best-effort --subdomain, not guaranteed) | 3 (none published) | 2 (IP-as-password page, re-confirm every 7 days) | 3 (Node, unproven) | Out — unmaintained + 7-day re-confirm |

## Why zrok wins

- The ONLY candidate that is free with no card, offers a free reserved stable
  name, has limits that survive this app's usage, AND has its network path
  proven from this exact VM.
- ngrok is the closest rival but its 20,000 requests/month cap is a hard
  fail for "never stops": the app's health polling alone (~2,880 req/day
  while open) would exhaust it, and then the tunnel stops serving. zrok
  gives 5 GB per rolling 24 hours with no monthly request cap.
- Tailscale Funnel is genuinely good (stable, no interstitial) but needs the
  user's Tailscale account plus the VM joining his tailnet, and Funnel from
  this sandbox is unproven (the connector doc says client-only). It is the
  fallback if zrok fails.
- Cloudflare Tunnel would win on paper but is PROVEN blocked here (SRV).
- Everything else fails the stability requirement (60-minute sessions,
  rotating URLs, or no HTTPS hostname).

## zrok facts (official docs + pricing, verified 2026-11-30)

- Free plan $0/month, no credit card. 5 GB bandwidth per rolling 24 hours,
  25 environments, 50 share backends, 50 private access frontends.
- Rate limits on public shares: 2,000 req/IP and 7,500 req/share per
  5-minute window.
- Reserved names are a free-tier feature: `zrok2 create name museclaw` in
  the `public` namespace gives https://museclaw.share.zrok.io, which
  persists across share restarts. (v2 CLI is `zrok2`, env dir `~/.zrok2`.)
- Interstitial: unverified free accounts show an anti-phishing page on first
  visit to a public share; it sets a cookie once dismissed. Removing it
  needs a verified card — forbidden. The app's WebView auto-continue
  currently handles serveo's interstitial; whether it handles zrok's must be
  checked with browser-like headers once the share is live.

## Implementation state (2026-11-30 00:25 EET)

- DONE: binary zrok v2.0.11 installed at ~/workspace/android-app/zrok/zrok2
  (SHA verified); network path proven (plain HTTPS to api-v2.zrok.io through
  the sandbox proxy, 401 clean, no TLS/proxy error); invitation sent to the
  Proton inbox (HTTP 201); supervisor
  ~/workspace/android-app/zrok_supervisor.sh + watchdog
  ~/workspace/android-app/zrok_watchdog.sh written and cron
  museclaw-zrok-watchdog created (every 5 min).
- FIXED in this job: supervisor and watchdog checked `~/.zrok`, but zrok v2
  uses `~/.zrok2` (confirmed from the binary's own strings). Both now check
  `~/.zrok2` (with `~/.zrok` as fallback). Without this fix the supervisor
  would have waited forever after enabling.
- READY: helper ~/workspace/android-app/zrok/enable_zrok.py fetches the
  stored custom.zrok token as a surrogate and runs `zrok2 enable --headless`
  without ever printing or writing the token value.
- BLOCKED on: the custom.zrok credential (account token). A device-browser
  task is registering the account now and pasting the token into the
  custom.zrok capture link. Probing authd at 00:25 EET returned "not
  available to the sandbox" — the token is not stored yet. Do NOT send a
  second invitation or re-register.
- STILL OWED after the token lands: run enable_zrok.py; `zrok2 create name
  museclaw`; `zrok2 list names` to confirm; start the supervisor; verify
  end to end from outside the VM (https://museclaw.share.zrok.io/healthz
  200, UI 200, no-token 401; check for the interstitial with browser-like
  headers); kill-test (pkill the share, confirm supervisor restarts it and
  the URL answers /healthz again, record recovery time). Only then is the
  URL safe to bake into the next APK. Serveo stays live until then.
- Serveo live now: https://427b9bbafcad6980-87-81-226-107.serveousercontent.com
  (healthz 200). Cloudflare tunnel museclaw (c2ff8052-9c99-4b16-a837-5cc1c8b08f67)
  stays inactive/blocked; supervisor still running and reporting blocked.
