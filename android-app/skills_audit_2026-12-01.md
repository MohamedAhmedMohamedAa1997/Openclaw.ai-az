# OpenClaw Skills Audit — 2026-12-01

- **Gateway:** OpenClaw 2026.11.12, `~/workspace/custom-connectors/custom.openclaw/openclaw-app/package/`
- **Command:** `node openclaw.mjs skills list --json` (full output saved at `/tmp/skills_list_20261201.json`)
- **Audited:** 2026-12-01 ~10:26 EET
- **Before:** **31 / 66 ready** (35 not eligible)

## Ready (31)

add-model-provider, browser-automation, canvas, clawhub, cloud-image-bake,
configure-channel, control-ui, create-blobster, create-template, creative-project,
diagnose-gateway, diagram-maker, gh-issues, github, healthcheck, hyperframes,
hyperframes-cli, hyperframes-registry, media-use, meme-maker, node-connect,
node-inspect-debugger, notion, python-debugpy, reverse-any-video, skill-creator,
spike, style-sampling, tmux, visualize, weather

Notes:
- `notion` is listed eligible (no missing env in the check) — its use still needs a
  Notion token at call time; eligibility only means no hard requirement was detected.
- `gh-issues` / `github` are eligible (`gh` CLI present).
- `browser-automation` is eligible but `userInvocable: false` (model-only skill).

## Not ready (35) — what is missing

### A. Missing binary only (25) — installable in principle

| Skill | Missing bin | Install source (from SKILL.md) |
|---|---|---|
| 1password | `op` | official 1Password CLI (brew label; Linux .tar.gz/.deb exists) |
| blogwatcher | `blogwatcher` | `go install github.com/Hyaxia/blogwatcher/cmd/blogwatcher@latest` |
| blucli | `blu` | blucli.sh (go) |
| camsnap | `camsnap` | camsnap.ai (brew label) |
| eightctl | `eightctl` | eightctl.sh (go) |
| gemini | `gemini` | Gemini CLI (brew label; npm `@google/gemini-cli` exists) |
| gifgrep | `gifgrep` | gifgrep.com (brew/go) |
| gog | `gog` | gogcli.sh (brew label) — **use needs a Google account (banned)** |
| himalaya | `himalaya` | github.com/pimalaya/himalaya releases |
| mcporter | `mcporter` | node (npm) |
| model-usage | `codexbar` | CodexBar official Linux release tarballs |
| nano-pdf | `nano-pdf` | uv |
| obsidian | `obsidian` | official Obsidian CLI (needs Obsidian 1.12.7+) |
| openai-whisper | `whisper` | brew formula (pip package openai-whisper) |
| openhue | `openhue` | OpenHue CLI (brew label) |
| oracle | `oracle` | `npx -y @steipete/oracle` |
| ordercli | `ordercli` | Foodora CLI (brew/go) |
| sag | `sag` | ElevenLabs TTS CLI (brew label) — **ElevenLabs on hold/paid** |
| songsee | `songsee` | songsee CLI (brew label) |
| sonoscli | `sonos` | Sonos CLI (go) |
| spotify-player | `spogo` or `spotify_player` | either bin (brew labels) |
| summarize | `summarize` | brew label |
| wacli | `wacli` | `go install github.com/openclaw/wacli/cmd/wacli@latest` |
| xurl | `xurl` | brew / npm |

### B. Missing binary + env/config (2)

| Skill | Missing |
|---|---|
| goplaces | bin `goplaces` + env `GOOGLE_PLACES_API_KEY` (**Google API key — banned account**) |
| sherpa-onnx-tts | env `SHERPA_ONNX_RUNTIME_DIR` + `SHERPA_ONNX_MODEL_DIR` (no bin; runtime+model downloadable free from github.com/k2-fsa/sherpa-onnx/releases) |

### C. Missing env only (2)

| Skill | Missing | Verdict |
|---|---|---|
| openai-whisper-api | env `OPENAI_API_KEY` | **GAP — paid OpenAI account, no key. Do not create.** |
| trello | env `TRELLO_API_KEY`, `TRELLO_TOKEN` | **GAP — needs a Trello account. Do not create.** |

### D. Missing config only (2)

| Skill | Missing | Verdict |
|---|---|---|
| coding-agent | config `skills.entries.coding-agent.enabled` | **Enable in config (free)** — but its workers need Codex/Claude Code/OpenCode CLIs + keys, which remain gaps. |
| discord | config `channels.discord` | **GAP — needs the user's real Discord bot token paste (pending user step, blocked item). Do NOT fake.** |

### E. macOS-only (5) — impossible on this Linux VM

| Skill | Missing |
|---|---|
| apple-notes | bin `memo` + os `darwin` |
| apple-reminders | bin `remindctl` + os `darwin` |
| bear-notes | bin `grizzly` + os `darwin` |
| peekaboo | bin `peekaboo` + os `darwin` |
| things-mac | bin `things` + os `darwin` |

## Environment facts (2026-12-01)

- No `brew`, `cargo`, or `go` installed. Available: `npm`/`npx` 10.9.4, `node` v24.22.1,
  `pip3`, `python3` 3.12.3, `git`, `curl`, `wget`, `apt-get`.
- Install target: `/usr/local/bin` (writable, on the gateway process PATH).
- Gateway process env: `PATH=/opt/hatch/bin:/opt/hatch-image/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin`.
- `~/.openclaw/skills/` holds 6 symlinks (hyperframes, hyperframes-cli,
  hyperframes-registry, media-use, reverse-any-video, style-sampling).
- Extra skills (`browser-automation`, `canvas`, `discord`, `wacli`) live in
  `~/.openclaw/plugin-skills/`.

## After-install verification (to be filled)

- Re-run `skills list --json` and record the new eligible count.
- Gateway healthz 200 after any restart.
- Per-batch install results: `skills_install_batchA.md`, `skills_install_batchB.md`,
  `skills_install_batchC.md` (under `~/workspace/android-app/`).
