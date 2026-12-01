# OpenClaw Skills — Implementation Report — 2026-12-01

- **Asked by the user:** 2026-12-01 ~10:21 EET ("وشوف ايه ال skills الي ناقصة كلها ونفذها كلها على openclaw.ai كلها" + "ونفذها على التطبيق"). This is a NEW explicit request; it supersedes his 2026-11-30 drop ("سيبك من ده كله").
- **Also:** everything on the GitHub repo too (2026-12-01 ~10:23 EET) and everything working on Telegram too (2026-12-01 ~10:25 EET).
- **Gateway:** OpenClaw 2026.11.12, 127.0.0.1:18789. **App:** bridge agent (`~/workspace/android-app/bridge/bridge.py`, POST /api/agent).

## Result: 31/66 → 56/66 ready (+25)

| | Before (10:26 EET) | After (10:51 EET) |
|---|---|---|
| Ready | 31 | **56** |
| Not ready | 35 | **10** |

Full before-inventory: [skills_audit_2026-12-01.md](sandbox://workspace/android-app/skills_audit_2026-12-01.md).
Per-batch install logs: [skills_install_batchA.md](sandbox://workspace/android-app/skills_install_batchA.md),
[skills_install_batchB.md](sandbox://workspace/android-app/skills_install_batchB.md),
[skills_install_batchC.md](sandbox://workspace/android-app/skills_install_batchC.md).

## Newly ready on the gateway (25)

| Skill | What was done |
|---|---|
| 1password | `op` 2.42.0 (official CDN zip) |
| blogwatcher | `blogwatcher` dev (Go 1.27.4 build) |
| blucli | `blu` 0.1.10 (go install) |
| camsnap | `camsnap` 0.6.3 (release tarball, SHA verified; ffmpeg already on VM) |
| coding-agent | enabled `skills.entries.coding-agent.enabled` in `~/.openclaw/openclaw.json`; worker `codex` already at `/opt/hatch-image/bin/codex` |
| eightctl | `eightctl` 0.2.12 (go install) |
| gemini | `gemini` 0.71.1 (npm) — binary only, NOT authenticated (Google account banned) |
| gifgrep | `gifgrep` 0.4.6 (go install) |
| gog | `gog` v0.48.2 (release tarball, SHA verified) — binary only, no Google OAuth |
| goplaces | `goplaces` 0.5.0 (release tarball, SHA verified) — binary only, key still missing (see gaps) |
| himalaya | `himalaya` v3.0.0 (release tarball) |
| mcporter | `mcporter` 0.17.1 (npm) |
| model-usage | `codexbar` 0.85.0 (release tarball) |
| nano-pdf | `nano-pdf` 0.2.1 (PyPI venv `~/workspace/.venvs/nano-pdf`) |
| openai-whisper | `whisper` 20250625, torch 2.15.0+cpu (venv `~/workspace/voice_tools/whisper_venv`, 2.2 GB); real transcription verified |
| openhue | `openhue` 0.26 (release tarball) |
| oracle | `oracle` 0.23.1 (npm) |
| ordercli | `ordercli` 0.2.4 (go install) |
| sag | `sag` 0.4.6 (release tarball) — binary only, no ElevenLabs key (on hold/paid) |
| sherpa-onnx-tts | runtime v1.13.8 (SHA verified) + model vits-piper-en_US-lessac-high in `~/workspace/sherpa-onnx/`; env wired into `watchdog.sh` gateway launch and confirmed in the running gateway process (PID 40124) |
| songsee | `songsee` v0.1.3 (built from source; real 1920×1080 spectrogram verified) |
| sonoscli | `sonos` 0.3.6 (release tarball) |
| spotify-player | `spogo` 0.13.2 (release tarball) — binary only, no login |
| summarize | `summarize` 0.26.1 (npm) |
| wacli | `wacli` 0.26.1 (go install) — binary only, no WhatsApp auth |
| xurl | `xurl` 1.3.4 (npm) — binary only, no X auth |

All binaries live in `/usr/local/bin` (on the gateway PATH). Every install was
verified with `--version`/`--help` (exit 0) and, where meaningful, a real
functional run. No payments, no new accounts, no sign-ins, no use of his
accounts. Go 1.27.4 installed to `~/go` (official tarball); Go module cache
in `~/gopath`. `/tmp` is a 512 MB tmpfs — all builds used home-based TMPDIR.

## Gateway verification

- `skills list --json` after: **56/66 eligible** (full JSON: `/tmp/skills_list_after.json`).
- Gateway restarted via the server-control executor (`restart-gateway`) and
  recovered: new PID 40124, healthz 200. SHERPA env confirmed in its process
  environment. Telegram pairing, key-switch command, and the Telegram agent's
  own `tts`/`tools.media` config were untouched (config JSON re-validated).
- Note: the gateway restarted twice in this window (08:49 and ~08:53) — the
  second restart's executor result file was overwritten by a later `qr`
  command from another workstream; the gateway itself recovered via the
  watchdog both times. The QR run is not part of this work (SESSION-END RULE).

## App side — ready-to-apply (bridge.py NOT edited)

The v1.2.0 coordinator is concurrently editing `bridge.py`, so the app skills
were implemented as a ready-to-apply module instead of a blind edit:

- [bridge/skills_tools.py](sandbox://workspace/android-app/bridge/skills_tools.py) — 5 tools,
  all verified live on this VM:
  - `get_weather` — wttr.in, no key. Verified: "Cairo: Sunny +17°C…".
  - `github_read` — public GitHub API, no login (local `gh` needs `gh auth login`,
    so the tool uses api.github.com). Verified against the real repo.
  - `check_feeds` / `track_feed` — blogwatcher RSS (scan/articles/add).
    Verified: "No blogs tracked yet… No unread articles!".
  - `audio_spectrogram` — songsee, real 809,976-byte JPG generated from a
    test wav and saved as a downloadable file. Verified end-to-end.
- Apply steps are in the file header (import → extend `AGENT_TOOL_DEFS` →
  update `READONLY_HANDLERS` → restart bridge → re-run gates).
- Skills with no honest bridge tool are listed in the file's section-2 comment
  and in the gaps below — none silently dropped.

## Telegram

Skills are agent-level, not channel-level: the gateway agent (`main`) is the
same agent behind Telegram, and `~/.openclaw/openclaw.json` has no
per-channel skill filter, so **every skill that is eligible on the gateway is
reachable from Telegram** through the same agent. The only Telegram-visible
exceptions are the functional gaps below (a skill that needs a device/account
fails the same way from any channel). Voice on Telegram is implemented by a
separate workstream (Telegram voice agent); this report covers skills only.
No skill works on the gateway but is blocked from Telegram by configuration.

## Remaining gaps (10) — exact reasons, nothing faked

| Skill | Gap | What would unblock it |
|---|---|---|
| apple-notes | macOS-only (`memo` + darwin) | A Mac — impossible on this Linux VM |
| apple-reminders | macOS-only (`remindctl` + darwin) | A Mac |
| bear-notes | macOS-only (`grizzly` + darwin) | A Mac |
| peekaboo | macOS-only (`peekaboo` + darwin) | A Mac |
| things-mac | macOS-only (`things` + darwin) | A Mac |
| discord | needs `channels.discord` config | **User step (already pending):** dummy TEST-123-ABC paste → verify → real token paste → patch config → restart → pairing test |
| goplaces | needs `GOOGLE_PLACES_API_KEY` | A Google API key — his Google account is banned/deleted from Muse; do not create |
| obsidian | no standalone CLI exists | Run the Obsidian desktop app once with a display, enable CLI in Settings → General, register it (SKILL.md forbids third-party clones) |
| openai-whisper-api | needs `OPENAI_API_KEY` | A paid OpenAI account — do not create |
| trello | needs `TRELLO_API_KEY` + `TRELLO_TOKEN` | A Trello account — do not create |

## Runtime gaps (eligible but need something at use time)

These skills ARE eligible now, but a first real use still needs the item shown.
This is not an install failure.

- **gemini** — needs Google login on first use (banned account — do not run interactively without his say-so).
- **gog** — needs Google OAuth (banned account).
- **sag** — needs `ELEVENLABS_API_KEY` (ElevenLabs on hold/paid).
- **xurl** — needs X auth. **1password (`op`)** — needs a service account / desktop app.
- **oracle** — needs an API key or browser engine. **nano-pdf** — needs a Gemini API key.
- **summarize** — needs a provider API key for the summary step.
- **coding-agent** — workers need provider auth (Codex → OpenAI; Claude Code → Anthropic).
- **himalaya** — needs a mail account configured. **eightctl** — needs Eight Sleep auth.
- **ordercli** — needs a Foodora login. **spogo** — needs Spotify auth + Premium.
- **wacli** — needs WhatsApp QR auth (session ended; user relinks).
- **sonos / blu / openhue** — need the physical device on the network (Sonos speakers / BluOS / Hue bridge; VM also blocks SSDP multicast for Sonos discovery).
- **camsnap** — needs a camera (RTSP/ONVIF/webcam); ffmpeg is present.
- **sherpa-onnx-tts** — installed model is **English-only** (vits-piper-en_US-lessac-high); Arabic narration stays on ttsMP3 Achird/Charon.
- **codexbar (model-usage)** — no Codex/Claude usage logs exist on this VM (returns zeros).

## Config changes made

1. `~/.openclaw/openclaw.json`: added top-level `skills.entries.coding-agent.enabled = true` (surgical edit; JSON re-validated; Telegram/TTS/plugins intact).
2. `~/workspace/custom-connectors/custom.openclaw/bin/watchdog.sh`: added the two
   `SHERPA_ONNX_*` exports immediately before the gateway launch (syntax-checked
   with `bash -n`; confirmed live in gateway PID 40124's environment).

## GitHub

Audit, report, batch logs, and `bridge/skills_tools.py` pushed to
`MohamedAhmedMohamedAa1997/Openclaw.ai-az`, commit
`86bdd15231aa4fc4a871d646e3ea3027ecbb1453` (push log:
`~/workspace/android-app/skills_push.log`). All 6 blob SHAs verified
byte-identical to local `git hash-object` (audit 543fcf29…, report
9a717ec4…, batchA f9599192…, batchB 7dd9ecf2…, batchC 3a8f7801…,
skills_tools.py 577fdac8…). No secrets, tokens, or credential files pushed.
