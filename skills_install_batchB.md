# Skills Install — Batch B (npm / misc CLIs)

Date: 2026-12-01 · OpenClaw 2026.11.12 · VM: Linux x86_64
Rules followed: free only; no payments; no new accounts; no sign-ins/logins; no use of the user's accounts; no `apt-get`; no edits to openclaw.json / watchdog / bridge.py; no gateway restart. Binaries installed to `/usr/local/bin` (npm globals symlinked there — `~/.npm-global/bin` is not on PATH).

## Summary: 8 installed, 1 gap

| Skill | Status | Path | Version |
|---|---|---|---|
| 1password | ✅ INSTALLED | `/usr/local/bin/op` | 2.42.0 |
| gemini | ✅ INSTALLED | `/usr/local/bin/gemini` → `~/.npm-global/bin/gemini` | 0.71.1 |
| mcporter | ✅ INSTALLED | `/usr/local/bin/mcporter` → `~/.npm-global/bin/mcporter` | 0.17.1 |
| nano-pdf | ✅ INSTALLED | `/usr/local/bin/nano-pdf` → `~/workspace/.venvs/nano-pdf/bin/nano-pdf` | 0.2.1 |
| obsidian | ❌ GAP | — | — |
| openhue | ✅ INSTALLED | `/usr/local/bin/openhue` | 0.26 |
| oracle | ✅ INSTALLED | `/usr/local/bin/oracle` → `~/.npm-global/bin/oracle` | 0.23.1 |
| sag | ✅ INSTALLED | `/usr/local/bin/sag` | 0.4.6 |
| xurl | ✅ INSTALLED | `/usr/local/bin/xurl` → `~/.npm-global/bin/xurl` | 1.3.4 |

## Installed — details

### 1password — ✅ INSTALLED
- **Binary:** `/usr/local/bin/op`, version **2.42.0** (`op --version`)
- **Source:** official 1Password CDN zip `https://cache.agilebits.com/dist/1P/op2/pkg/v2.42.0/op_linux_amd64_v2.42.0.zip` (version 2.42.0 taken from the official Homebrew cask metadata; the `downloads.1password.com/linux/tar/...` tarball URL pattern 404s for this version)
- **Auth:** none performed. No sign-in, no service-account token, no desktop app on this VM. `op` will need a service account or desktop-app integration before any secret read.

### gemini — ✅ INSTALLED
- **Binary:** `/usr/local/bin/gemini` → `/home/hatch/.npm-global/bin/gemini`, version **0.71.1** (`gemini --version`)
- **Source:** npm global `npm i -g @google/gemini-cli`
- **Auth:** none performed. NOT authenticated with any Google account (user's Google account is banned/deleted from Muse). `gemini` will prompt for login on first use — do not run it interactively without his say-so.

### mcporter — ✅ INSTALLED
- **Binary:** `/usr/local/bin/mcporter` → `/home/hatch/.npm-global/bin/mcporter`, version **0.17.1** (`mcporter --version`)
- **Source:** npm global `npm i -g mcporter` (per SKILL.md `install` metadata, kind `node`)

### nano-pdf — ✅ INSTALLED
- **Binary:** `/usr/local/bin/nano-pdf` → `/home/hatch/workspace/.venvs/nano-pdf/bin/nano-pdf`, version **0.2.1** (`pip show nano-pdf`; the CLI has no `--version` flag, `--help` works)
- **Source:** PyPI `nano-pdf` installed with pip inside a venv at `~/workspace/.venvs/nano-pdf` (`uv` and `pipx` are not installed on this VM, so the venv route from the task brief was used; no system pip)
- **Note:** nano-pdf edits PDFs via Gemini 3 Pro Image, so actual use needs a Gemini API key — install only, no key configured.

### openhue — ✅ INSTALLED
- **Binary:** `/usr/local/bin/openhue`, version **0.26** (`openhue version`)
- **Source:** official GitHub release tarball `https://github.com/openhue/openhue-cli/releases/latest/download/openhue_Linux_x86_64.tar.gz`
- **Usage limitation (not an install failure):** no Philips Hue bridge on this network. `openhue --help`/`version` work; any `get`/`set` command will fail until a bridge is paired (`openhue setup` requires pressing the physical button on the bridge). Not run.

### oracle — ✅ INSTALLED
- **Binary:** `/usr/local/bin/oracle` → `/home/hatch/.npm-global/bin/oracle`, version **0.23.1** (`oracle --version`)
- **Source:** npm global `npm i -g @steipete/oracle` (SKILL.md also documents `npx -y @steipete/oracle --help`)
- **Auth:** none performed. No API key passed; no `OPENAI_API_KEY` set. Runs will need an API key or browser engine.

### sag — ✅ INSTALLED
- **Binary:** `/usr/local/bin/sag`, version **0.4.6** (`sag --version`)
- **Source:** official GitHub release tarball `https://github.com/steipete/sag/releases/download/v0.4.6/sag_0.4.6_linux_amd64.tar.gz` (SKILL.md lists brew only; Linux tarball is the official release asset)
- **Auth:** none performed. ElevenLabs is on hold/paid — no account, no API key created. `sag` will fail on any speak call until `ELEVENLABS_API_KEY` is provided.

### xurl — ✅ INSTALLED
- **Binary:** `/usr/local/bin/xurl` → `/home/hatch/.npm-global/bin/xurl`, version **1.3.4** (`xurl --version`)
- **Source:** npm global `npm i -g @xdevplatform/xurl` (per SKILL.md `install` metadata, kind `node`)
- **Auth:** none performed. No X account authentication; `~/.xurl` holds no tokens. `xurl auth status` will report unauthenticated.

## GAP — details

### obsidian — ❌ GAP (honest, not installed)
- **Reason:** the official Obsidian CLI is not distributed as a standalone binary. Per https://obsidian.md/cli and the SKILL.md, the install path is: (1) install the Obsidian desktop app, (2) enable **Command line interface** in Settings → General **in the GUI**, (3) register it — the app then copies the CLI binary to `~/.local/bin/obsidian`. The CLI also requires the Obsidian app to be **running** for any command.
- **What was tried:** downloaded the official Obsidian 1.15.1 AppImage (`obsidianmd/obsidian-releases`, v1.15.1) and extracted it. The AppImage contains only a **0-byte placeholder** file `obsidian-cli`; the real CLI binary is not embedded in the AppImage (`app.asar` / `obsidian.asar` contain no `obsidian-cli` payload). There is no `obsidianmd/obsidian-cli` repo or standalone release asset.
- **Why not worked around:** enabling the CLI requires launching the Electron GUI and clicking through Settings, and the CLI needs a running desktop session — not available in this headless batch. The SKILL.md explicitly forbids substituting the third-party `obsidian-cli` unless the user asks for it, so no third-party clone was installed.
- **What would unblock it:** run the Obsidian desktop app once on a machine with a display, enable the CLI in Settings → General, register it, and copy `~/.local/bin/obsidian` to this VM (or run the app on this VM's desktop session). No vault work is possible via the official CLI until then.
- **Cleanup:** the 0-byte placeholder was NOT left in `/usr/local/bin` (removed); the AppImage and extraction were deleted from `/tmp`.

## Verification (final pass, 2026-12-01)
- `op --version` → 2.42.0
- `gemini --version` → 0.71.1
- `mcporter --version` → 0.17.1
- `nano-pdf --help` → works (no `--version` flag; 0.2.1 via pip)
- `openhue version` → 0.26
- `oracle --version` → 0.23.1
- `sag --version` → sag 0.4.6
- `xurl --version` → xurl version 1.3.4
- `obsidian` → not on PATH (gap, see above)
