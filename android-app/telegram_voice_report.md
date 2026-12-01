# Telegram implementation report — @musevbclaw_bot (server side)

Date: 2026-12-01 ~10:16–10:32 EET. User orders implemented on the server in
Telegram (not just a summary sent there): voice-note conversation like
Instinct, agent parity with the app, model search + apply, auto-switch
across ALL models, skills usable via Telegram. Sources pushed to GitHub
(repo `MohamedAhmedMohamedAa1997/Openclaw.ai-az`, see §7).

No OpenRouter chat calls were made for testing (free quota exhausted,
resets 02:00 Cairo Dec 2). No scheduled tests were created (user order).
The user field-tests on his phone.

## 1. Voice notes — like Instinct on WhatsApp

### Inbound (he sends a voice note → the bot understands it)
- Native `tools.media` CLI entry in `~/.openclaw/openclaw.json`: inbound
  audio attachments are transcribed by local whisper.cpp (base model) via
  `~/.openclaw/workspace/telegram-voice/transcribe.py`
  (ffmpeg → 16 kHz wav → `whisper-cli -m ggml-base.bin -l ar`).
  `tools.media.audio = {enabled: true, language: "ar", echoTranscript: true}`
  — the transcript is echoed to him as 📝 so he sees what was understood.
- Evidence (local test, no quota): 30 s Arabic audio
  (`~/workspace/voice_clone/voice_ref_mohamed.wav`) transcribed in ~41 s to
  a coherent Arabic transcript (hadith narration, minor base-model ASR
  errors as expected). Exit 0, transcript on stdout only.

### Outbound (the bot replies with a voice note)
- Native `tts` block in `~/.openclaw/openclaw.json`: `auto: "inbound"`
  (audio only after an inbound voice message — text in → text out),
  `mode: "final"` (Telegram captions the voice note with the reply text),
  `provider: "tts-local-cli"` → `telegram-voice/synthesize.py`
  (`--text "{{Text}}" --out "{{OutputPath}}"`, `outputFormat: "mp3"`,
  `timeoutMs: 180000`). OpenClaw transcodes to Ogg/Opus for the voice
  note. `maxTextLength: 600` — replies over 600 chars fail synthesis and
  fall back to text (never a mid-sentence cut, never a summary model call).
- Voice by FEELING (standing rule, same heuristic as the app bridge):
  `synthesize.py` picks Charon for deep/reflective/religious text
  (strong words → Charon immediately; ≥2 markers → Charon) else Achird,
  reading the verbatim style prompts from
  `~/workspace/tasak_videos/{achird,charon}_style.txt`. Never his cloned
  voice — replies are Achird/Charon only. No `/tts` persona switching
  needed; the script decides per reply.
- TTS path is the same ttsMP3 direct endpoint the bridge uses
  (POST `https://ttsmp3.com/makemp3_ai.php`, browser Referer/Origin,
  `lang: Achird|Charon`, `speed: 1.00`, curl resume + Content-Length
  verify). Quota is SHARED with the app: 1000 chars/day, tracked in the
  bridge's `~/workspace/android-app/bridge/data/ttsmp3_usage.json`
  (read before synthesizing, recorded from each response's
  FreeUsed/FreeLimit; exhausted → exit 2 → text reply + short note, the
  reply never fails).
- Evidence (local tests, ~105 chars spent): Achird test
  ("جرّب القاعدة دي النهاردة…") → `/tmp/tg_test_achird.mp3`, 4.64 s,
  75,692 bytes, ffprobe OK. Charon test ("الصبر والتوبة والتوكل…") →
  `/tmp/tg_test_charon.mp3`, 6.32 s, 102,572 bytes, ffprobe OK.
  Voice heuristic verified on 3 texts (practical → Achird, reflective →
  Charon, plain → Achird). Balance check: `--check-only` reported
  187/1000 used (813 left) at test time; later reads showed 698/1000 —
  the v1.2.0 coordinator was synthesizing in parallel.
- Known flakiness (handled): one POST failed with
  `IncompleteRead` 3× in a row; retry after 5 s succeeded. Same retry
  loop as the bridge. Lesson recorded in `lessons.md`.
- Config applied with NO gateway restart (hot reload):
  `2026-12-01T08:25:09Z [reload] config hot reload applied
  (plugins.entries.tts-local-cli, tts, tools.media)`; Telegram account
  restarted by plugin-reload and polling resumed
  (`[telegram] [diag] isolated polling ingress started account=default`
  08:25:12Z). Gateway healthz `{"ok":true,"status":"live"}` after.
  First attempt was REJECTED by the gateway (`tts: Unrecognized key:
  "maxLength"`) — the correct field is `maxTextLength`; fixed and the
  reload applied. Lesson: `openclaw doctor` hung >4 min and was killed;
  validation was JSON parse + the hot-reload log instead.

## 2. Agent parity with the app (v1.1.0)

What the gateway agent now has (in `~/.openclaw/workspace/AGENTS.md`,
key-switch section untouched):
- Voice-note instructions (§1 above) + short replies (≤600 chars).
- Delegation: native OpenClaw sub-agents (`sessions_spawn`) — up to 3
  parallel, bounded tasks, results reviewed before delivery. No config
  change needed (same-agent spawning is the default).
- Repetition check: `telegram-voice/repetition_check.py` — a faithful
  port of the bridge's `check_repetition` (same normalization, Jaccard +
  phrase runs, thresholds 0.5 مكرر / 0.32 قريب). Tested: video 65's topic
  "الصحبة من طرف واحد" → مكرر 0.85 (matches the bridge); two fresh topics
  → جديد.
- Review: self-review against the dostour + repetition check before
  delivering; max 2 revision rounds; never deliver a known defect.
- Self-learning: `~/.openclaw/workspace/lessons.md` (seeded with 11
  durable lessons from the project history) + instruction to consult it
  before similar work and append after root-cause fixes.
- Prompt library: `~/.openclaw/workspace/prompts/README.md` — index with
  canonical paths (voice styles verbatim from `tasak_videos/`) + version
  log. No copies to drift.

## 3. Model search + apply + auto-switch across ALL models

- Search: `telegram-voice/models_search.py <query>` / `--free` / `--all`.
  Source is ALWAYS the live catalog (proxy `GET /v1/models`, falling back
  to OpenRouter's public `/models`) — never a static list. Usage counts
  merge the bridge usage file + the proxy log (same merge as the app).
  Tested live: 437 models, 10 free; `nemotron` search returned 9
  matches with real usage (e.g. nano-omni 87 tried / 87 ok).
- Apply: `telegram-voice/models_chain.py [--primary <id>]` builds the
  auto-switch chain and applies it through the EXISTING
  `page_openrouter.py apply` mechanism (same writer the Server Control
  page and the app use) — no parallel mechanism. Extended that script
  with opt-in `allow_paid_fallbacks`: primary must still be free;
  fallbacks may then include paid models (free first, then paid) and the
  32-cap is lifted. Without the flag, behavior is unchanged (free-only,
  cap 32) — the page/app paths are unaffected.
- Chain LIVE now (applied 2026-12-01 ~10:29 EET, hot-reloaded, no
  restart): primary `nvidia/nemotron-3.5-lightning:free` (unchanged);
  436 fallbacks = 9 free (least-usage-first: flint, super-vl,
  particle-1, lfm-3, ernie, gemma-4-26b, gemma-4-31b, ultra-550b,
  nano-omni) + 427 paid (least-usage-first). Verified in
  `openclaw.json` (defaults == entries) and in the gateway log:
  `config hot reload applied (agents.defaults.model.fallbacks,
  agents.entries.main.model.fallbacks)` 08:29:39Z.
- Rules enforced: NEVER top up, NEVER buy credits, NEVER spend money.
  Paid fallbacks only answer if the account already has paid balance
  (now $0 → they fail with 402 and the chain moves on; nothing spent).
  Chain order is free-first by design, so paid models are only reached
  after every free model fails.
- Interaction warning: the Server Control page's "تفعيل التبديل
  التلقائي" button writes a free-only 32-model chain and would REPLACE
  this all-models chain. If that happens, rebuild with
  `models_chain.py` (no args keeps the current primary).

## 4. Skills via Telegram

- Mechanism: skills are agent-level tools, not channel-level. The
  Telegram agent (`main`) has no tool allowlist in `openclaw.json`
  (no `toolsBySender`, no agent tool filter), so every eligible skill is
  invocable from Telegram exactly as from any other channel.
- State (2026-12-01 ~10:30 EET, `openclaw.mjs skills list --json`):
  66 skills total, **41 eligible** (up from 31 before the parallel
  skills workstream). 25 not eligible (missing binaries/env — e.g.
  `summarize`, `nano-pdf`, `openai-whisper`, `discord`, `wacli`).
  The parallel skills workstream owns the remaining installs.
- A `(skills)` hot reload was observed in the gateway log (08:28:20Z),
  so skill changes apply live without restart.

## 5. Explicit gaps — what the gateway CANNOT do that the app can

- No live end-to-end test yet: no voice note has gone through the bot
  (OpenRouter quota exhausted until 02:00 Dec 2; no model call can run).
  The whole voice path is verified piece by piece locally (transcribe +
  synthesize + config hot reload + polling), but the joined flow
  (voice in → transcript → agent reply → voice note out) is UNPROVEN
  until the user field-tests it.
- No native-copy boxes: the app has code/narration boxes with a native
  copy button; Telegram has code blocks (```) — same content, no
  one-tap copy button. Platform difference, not a missing function.
- No server-control UI: the app has the VM screen, terminal, desktop,
  key reveal. Via Telegram the agent can run equivalent exec/curl
  commands in chat, but there is no graphical control surface.
- No video-build tool: the gateway agent can read scripts and run the
  repetition check, but video building (template pipeline) is not wired
  as a gateway tool. It shares the filesystem, so a script could be
  added later — not done here.
- Inbound transcription is slow: whisper base on CPU took ~41 s for a
  30 s voice note. Voice replies are async by design, but the agent
  cannot answer until transcription finishes.
- Shared ttsMP3 usage file can go stale under concurrent writes (the
  bridge writes without a lock); treat it as a lower-bound estimate —
  the authoritative check is each response's FreeUsed and the service's
  own refusal.
- Full-chain walk latency: if every model fails (e.g. free quota
  exhausted + $0 balance), a turn walks up to 437 failing models before
  giving up. Each failure is fast, but the walk is long. Normal case
  (quota available) answers on the first free model.
- The chain includes ~30 `:batch` and `~`-alias entries that will fail
  fast and be skipped (kept deliberately — no silent trimming).
- `openclaw doctor` hung (>4 min, killed) — not used for validation.

## 6. Field-test checklist (for the user, on his phone)

1. Send a voice note to @musevbclaw_bot (e.g. "اقترح لي فكرة فيديو عن
   الصبر"). Expect: a 📝 transcript echo, then a voice-note reply in
   Achird or Charon with the text as caption.
2. Send a text message. Expect: a text reply only (no audio).
3. Ask: "دور على موديل اسمه gemma" — expect a live catalog search.
   Ask: "خلّي الموديل الأساسي gemma-4-26b" — expect the switch + the
   rebuilt all-models chain.
4. Send "غيّر مفتاح OpenRouter" — expect the unchanged key-switch flow
   (capture link, then "تم" + quota confirmation). This must still work
   exactly as before.
5. Ask for a video idea, then the same idea again — expect the
   repetition check to call the second one مكرر.

## 7. Files (live) + repo

Live files:
- `~/.openclaw/workspace/telegram-voice/transcribe.py`
- `~/.openclaw/workspace/telegram-voice/synthesize.py`
- `~/.openclaw/workspace/telegram-voice/repetition_check.py`
- `~/.openclaw/workspace/telegram-voice/models_search.py`
- `~/.openclaw/workspace/telegram-voice/models_chain.py`
- `~/.openclaw/workspace/lessons.md`
- `~/.openclaw/workspace/prompts/README.md`
- `~/.openclaw/workspace/AGENTS.md` (voice + parity + models + skills
  sections added; key-switch section untouched)
- `~/.openclaw/openclaw.json` (`tts` + `tools.media` added; model
  chain replaced with the all-models chain)
- `~/workspace/custom-connectors/custom.openclaw/bin/page_openrouter.py`
  (extended with `allow_paid_fallbacks`)
- This report: `~/workspace/android-app/telegram_voice_report.md`

Repo (`MohamedAhmedMohamedAa1997/Openclaw.ai-az`, `main`, via
`github push-files`, account `c50c1fc964604a87b3d4075beaa6d8e4`):
versioned snapshots of the above under `openclaw/telegram-voice/`,
`openclaw/lessons.md`, `openclaw/prompts/README.md`,
`custom-connectors/custom.openclaw/bin/page_openrouter.py`, and this
report under `android-app/telegram_voice_report.md`.
NOT pushed, deliberately: `openclaw.json` (SecretRefs / credentials)
and `~/.openclaw/workspace/AGENTS.md` (contains the key-switch secure
capture link). The repo copies are snapshots; the live files above are
authoritative.
