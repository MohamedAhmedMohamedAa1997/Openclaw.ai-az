# Staged agent admission — gateway boot fix (2026-12-02)

## The problem
The OpenClaw gateway (127.0.0.1:18789) flapped ~14 times on 2026-12-02 and
died again at ~16:41 UTC: abrupt death, no SIGTERM, no shutdown receipt.
Telegram + Discord (channels served only by the gateway) stayed down; the
Android app kept answering because it talks to the bridge (18791), not the
gateway.

## What the evidence actually showed
- **VM/cell recycles ~every 2 h** (proven reboot 09:23 UTC, then 11:35,
  13:27, 15:26, 17:28 UTC) kill everything at once. Nothing inside the VM
  can prevent that. Staged admission makes each *recovery boot* cheaper,
  it does not stop recycles.
- **Memory pressure at boot is real.** Gateway RSS: 0.76 GB (bootstrap) →
  1.08 GB (HTTP bound) → 1.47 GB (post-attach) → 1.90 GB (plugins) →
  2.85 GB (startup done, 214 agents) → 4.06 GB (6 min later) → dead.
  VM is 7.9 GB with ~1 GB available at the time; swap was 443/1024 MB used.
- **Worker-pool saturation at boot (proven).** With 214 agents the boot log
  shows dozens of `worker task capacity reached (shared-state interactive
  reserve)` and `SQLite worker open input capacity reached` errors
  (usage-cost-cache background refresh). With a small boot set: **zero**.
- **A small boot set is stable.** A 9-agent gateway held ~2.2 GB RSS and
  stayed up; Telegram + Discord reconnected on that boot (first time that
  day). A 60-agent boot also showed zero capacity errors.

## The fix: staged admission
- **Boot set: the first 60 agents in config order** (main + infra +
  first team agents). Largest set proven safe at boot (0 capacity errors).
- **Hourly batches after that:** up to 30 agents/hour, sized by live RSS
  (ceiling 3200 MB, ~14 MB/agent). Skips the hour if RSS is already at
  the ceiling. Continues until all 214 are admitted, then verifies only.
- **Never deletes agents.** Pending agents are re-added, never dropped.
  The full roster is kept in `agent-roster-full.json` (goal hidden files).

## Mechanism — the part that cost two failures
- **NEVER hand-edit `~/.openclaw/openclaw.json`.** The gateway's config
  recovery clobbers external edits (fingerprint mismatch) and restores
  its journal version (9 entries). Proven twice on 2026-12-02 (17:27,
  17:44): my 60-entry hand-edit and my `config patch` (gateway stopped)
  were both saved aside as `.clobbered.*` and the config was restored
  to 9 entries.
- **Live `config patch`/`config set` of `agents.entries` while the
  gateway runs is refused** (ownership: "The running Gateway would save
  a different result...").
- **ONLY `openclaw agents add` (offline, gateway stopped) works:** it
  updates the config AND the journal consistently. Verified 17:49 UTC —
  the added agent survived the next boot, no new clobber file.
- Each hourly run therefore does: stop gateway via the server-control
  executor → `agents add` the batch offline → start gateway via the
  executor → verify system-level (config count, healthz, RSS, channel
  flags). No agent is ever invoked, swept or probed (user order 19:42).

## Fidelity note
`agents add` re-creates the entry minimally: primary model only, plain
identity, no `subagents`. The agent's state is adopted intact (workspace,
agent dir, SQLite DB, skills). Per-agent model fallbacks fall back to
`agents.defaults`; identities can be restored later with
`agents set-identity`. The main agent (with its allowAgents team routing)
was never removed, so team routing is untouched.

## Files
- `custom-connectors/custom.openclaw/bin/agent_admission.sh` — the hourly
  batcher (stop → offline adds → start → verify). State + roster + log
  live in the `muse-claw-server-control-access` goal's `hidden_files/`.
- Cron job `agent-admission-hourly` (hourly, goal-owned) — the only
  exception to the user's once-daily 05:30 schedule (hourly batches are
  what he ordered here). Idempotent: once all 214 are admitted it only
  verifies, so re-scheduling it to daily 05:30 later is harmless.

## Verification (system-level only)
- **60-agent boot, 2026-12-02 18:02:33 UTC** (script run, 50 adds, 0 failed):
  gateway PID 16131, healthz `{"ok":true,"status":"live"}`, config
  entries = 60, **0 worker-capacity errors** this boot, RSS 1.07 GB at
  up → 2.82 GB peak (113 s) → 2.40 GB at 203 s and falling (plateau,
  vs 4.06 GB death level on the 214-agent boot). No new clobber file.
- Bridge `/api/status` (3/3 consistent reads, ~18:05 UTC):
  `channels.telegram.connected: true` (probe ok, bot @musevbclaw_bot,
  polling), `channels.discord.connected: true` (probe ok, bot Muse-Claw),
  `gatewayUp: true`, `proxyUp: true`. Channels need ~2 min after boot
  (false at 67 s, true by ~4 min) — do not read them early.
- Worker front door healthz 200; `/` returns the bridge UI (156,805 B)
  end-to-end through the current serveo tunnel; live.json matches.
- App: no code change needed; APK v1.2.9 / code 21 kept, link valid
  until 2026-12-04 17:44 EET (VM-side 403 is a known VM block, not
  expiry; file SHA verified on the VM).
- Hourly job `agent-admission-hourly` (interval@1h) advances the next
  batch each hour until all 214 are admitted; first run after the
  60-agent boot: 2026-12-02 20:43:14 EET.
