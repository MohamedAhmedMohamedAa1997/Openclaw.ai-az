# Hermes Skills — Live Status — 2026-12-02 14:06–14:08 EET

- **Asked by the user:** 2026-12-02 14:04–14:05 EET ("كام skills موجود دلوقتي وشغال فعلا من ال skills الي يعرفها hermes ai وكام ناقص واكتبي الناقص واقولك هنعمل ايه" + "بس اكتب الناقص كله").
- **Checked live:** `node openclaw.mjs skills list --json`, run 2026-12-02 12:06 UTC — output `/tmp/skills_list_now.json` (66 skills).
- **Prior inventory:** `~/workspace/android-app/skills_report_2026-12-01.md` (56/66 on 2026-12-01 ~10:51 EET) and `~/workspace/android-app/skills_audit_2026-12-01.md` (31/66 before).

## Result: 39 / 66 ready, 27 missing

| | 2026-12-01 ~10:51 EET | Now (2026-12-02 14:06 EET) |
|---|---|---|
| Ready | 56 | **39** |
| Missing | 10 | **27** |

## Why 17 were lost since yesterday

`/usr/local/bin` is **completely empty now** (verified `ls -la`, total 0) — the VM reboots
(~every 2 hours; last one 2026-12-02 11:35 UTC) wipe it. All 25 binaries installed
there on 2026-12-01 are gone. The 5 npm installs survived because they live in
`~/.npm-global/bin` (home dir, persists). The sherpa runtime/model, the whisper
venv and the nano-pdf venv also survive (home dir) — only their binaries are not
on the gateway PATH.

- **Survived from yesterday's installs (7):** coding-agent (config), gemini, mcporter,
  oracle, sherpa-onnx-tts, summarize, xurl.
- **Newly ready since yesterday (1):** discord — `channels.discord` is now configured
  in `~/.openclaw/openclaw.json` and the bot + DM pairing work (2026-12-01 20:35 / 21:06 EET).
- **Lost (19):** the 18 pure-binary installs below + goplaces.
- Check: 31 original + 7 survivors + discord = 39. ✓

## Ready now (39)

add-model-provider, browser-automation, canvas, clawhub, cloud-image-bake,
coding-agent, configure-channel, control-ui, create-blobster, create-template,
creative-project, diagnose-gateway, diagram-maker, discord, gemini, gh-issues,
github, healthcheck, hyperframes, hyperframes-cli, hyperframes-registry,
mcporter, media-use, meme-maker, node-connect, node-inspect-debugger, notion,
oracle, python-debugpy, reverse-any-video, sherpa-onnx-tts, skill-creator,
spike, style-sampling, summarize, tmux, visualize, weather, xurl

## Missing — ALL 27, with the exact reason from the live check

### A. Pure missing binary — reinstallable, free, no account (18)

| Skill | Missing binary |
|---|---|
| 1password | `op` |
| blogwatcher | `blogwatcher` |
| blucli | `blu` |
| camsnap | `camsnap` |
| eightctl | `eightctl` |
| gifgrep | `gifgrep` |
| gog | `gog` |
| himalaya | `himalaya` |
| model-usage | `codexbar` |
| nano-pdf | `nano-pdf` (venv still exists at `~/workspace/.venvs/nano-pdf/bin/nano-pdf` — only needs PATH) |
| openai-whisper | `whisper` (venv still exists at `~/workspace/voice_tools/whisper_venv/bin/whisper` — only needs PATH) |
| openhue | `openhue` |
| ordercli | `ordercli` |
| sag | `sag` |
| songsee | `songsee` |
| sonoscli | `sonos` |
| spotify-player | `spogo` or `spotify_player` |
| wacli | `wacli` |

### B. Binary + key — reinstallable binary, key still blocked (1)

| Skill | Missing |
|---|---|
| goplaces | bin `goplaces` + env `GOOGLE_PLACES_API_KEY` — Google account banned/deleted from Muse; do not create |

### C. Env/account only — needs a key or account (2)

| Skill | Missing |
|---|---|
| openai-whisper-api | env `OPENAI_API_KEY` — paid OpenAI account; do not create |
| trello | env `TRELLO_API_KEY`, `TRELLO_TOKEN` — needs a Trello account; do not create |

### D. No standalone CLI — needs a desktop app (1)

| Skill | Missing |
|---|---|
| obsidian | bin `obsidian` — no standalone CLI exists; run the Obsidian desktop app once with a display, enable CLI in Settings → General, register it (SKILL.md forbids third-party clones) |

### E. macOS-only — impossible on this Linux VM (5)

| Skill | Missing |
|---|---|
| apple-notes | bin `memo` + os `darwin` |
| apple-reminders | bin `remindctl` + os `darwin` |
| bear-notes | bin `grizzly` + os `darwin` |
| peekaboo | bin `peekaboo` + os `darwin` |
| things-mac | bin `things` + os `darwin` |

## App side (bridge) — separate note

`~/workspace/android-app/bridge/skills_tools.py` exists (5 tools, verified live
2026-12-01) but was **never wired into `bridge.py`** (grep: 0 hits for
`skills_tools` / `get_weather` / `github_read`). The app agent does not have
these skills yet. Wiring is the ready-to-apply step from the 2026-12-01 report.

## Fix options (NOT done — user said he will say what to do)

1. **Reinstall the 18 + goplaces binary into a home-based dir** (e.g. `~/.local/bin`)
   and add it to the gateway PATH in `watchdog.sh` (same place the SHERPA env
   exports already live) — then a reboot cannot wipe them again. Re-run
   `skills list --json` to verify back to ~57/66 (58 with discord).
2. **Reinstall into `/usr/local/bin` again** — quick, but the next reboot wipes
   them again; would need a reinstall after every reboot.
3. **Leave as-is** — 39/66 working; the 9 blocked ones (5 macOS + goplaces key +
   openai-whisper-api + trello + obsidian) cannot be fixed from here anyway.

**Hard ceiling without new accounts/hardware:** 66 − 9 blocked = **57 ready**
(39 now + 18 reinstallable). Discord already closed its gap, so no user step
is pending for the remaining fixable ones.
