# openclaw/ — versioned snapshots of the gateway agent's workspace

These files mirror the LIVE files in `~/.openclaw/workspace/` on the
server. The live files are authoritative; these copies are the versioned
snapshots pushed with each delivery. If you edit a live script, re-copy
it here before the next push.

- `telegram-voice/` — Telegram voice + model tools (transcribe,
  synthesize, repetition_check, models_search, models_chain)
- `lessons.md` — agent lessons file
- `prompts/README.md` — prompt-library index

Deliberately NOT in this repo: `~/.openclaw/openclaw.json` (holds
SecretRefs / credentials) and `~/.openclaw/workspace/AGENTS.md`
(contains the OpenRouter key-switch secure capture link).
