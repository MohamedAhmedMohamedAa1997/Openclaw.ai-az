# Skills Install — Batch A (Go-style CLIs)

Date: 2026-12-01 ~08:44 EET · VM: Linux x86_64 · Installer: subagent (batch A)
Toolchain: Go 1.27.4 installed from the official golang.org tarball to `~/go` (no Go was pre-installed; `apt-get` not used).
Install target: `/usr/local/bin` (on the gateway PATH). All binaries verified with `--version` and `--help` (exit 0).

## Result: 10/10 INSTALLED, 0 gaps

| # | Skill | Binary | Path | Version | Source |
|---|-------|--------|------|---------|--------|
| 1 | blogwatcher | `blogwatcher` | `/usr/local/bin/blogwatcher` | `dev` (unstamped — built via `go install`, no ldflags version) | `go install github.com/Hyaxia/blogwatcher/cmd/blogwatcher@latest` |
| 2 | blucli | `blu` | `/usr/local/bin/blu` | 0.1.10 | `go install github.com/steipete/blucli/cmd/blu@latest` |
| 3 | camsnap | `camsnap` | `/usr/local/bin/camsnap` | 0.6.3 | GitHub release https://github.com/steipete/camsnap/releases/download/v0.6.3/camsnap_0.6.3_linux_amd64.tar.gz (SHA-256 verified against release checksums.txt) |
| 4 | eightctl | `eightctl` | `/usr/local/bin/eightctl` | 0.2.12 | `go install github.com/steipete/eightctl/cmd/eightctl@latest` |
| 5 | gifgrep | `gifgrep` | `/usr/local/bin/gifgrep` | 0.4.6 | `go install github.com/steipete/gifgrep/cmd/gifgrep@latest` |
| 6 | himalaya | `himalaya` | `/usr/local/bin/himalaya` | v3.0.0 (linux musl x86_64) | GitHub release https://github.com/pimalaya/himalaya/releases/download/v3.0.0/himalaya.x86_64-linux.tgz (release ships no checksums file) |
| 7 | wacli | `wacli` | `/usr/local/bin/wacli` | 0.26.1 | `go install github.com/openclaw/wacli/cmd/wacli@latest` |
| 8 | ordercli | `ordercli` | `/usr/local/bin/ordercli` | 0.2.4 | `go install github.com/steipete/ordercli/cmd/ordercli@latest` |
| 9 | gog | `gog` | `/usr/local/bin/gog` | v0.48.2 (a0e091ae, 2026-11-28) | GitHub release https://github.com/openclaw/gogcli/releases/download/v0.48.2/gogcli_0.48.2_linux_amd64.tar.gz (SHA-256 verified against release checksums.txt) |
| 10 | goplaces | `goplaces` | `/usr/local/bin/goplaces` | 0.5.0 | GitHub release https://github.com/openclaw/goplaces/releases/download/v0.5.0/goplaces_0.5.0_linux_amd64.tar.gz (SHA-256 verified against release checksums.txt) |

## Notes / caveats

- **Repo moves:** `steipete/goplaces` and `steipete/gogcli` have moved to the `openclaw` GitHub org (`openclaw/goplaces`, `openclaw/gogcli`); the SKILL.md homepages still point at the old names. Releases were taken from the new org locations.
- **gog (Google Workspace CLI):** binary installed ONLY. No OAuth, no credentials, no account used — the user's Google account is banned/deleted from Muse. `gog` will not function until an operator performs OAuth setup; that is out of scope for this batch.
- **goplaces:** binary installed ONLY. It requires `GOOGLE_PLACES_API_KEY` to do anything; no key was created (that is a separate gap for the parent to decide).
- **ordercli:** binary installed ONLY. No Foodora account created, no login performed.
- **eightctl:** requires Eight Sleep auth (`EIGHTCTL_EMAIL`/`EIGHTCTL_PASSWORD` or config) to do anything; none configured.
- **wacli:** installed only; no WhatsApp auth (`wacli auth` QR login) performed.
- **himalaya:** installed only; no mail account configured.
- **camsnap:** requires `ffmpeg` on PATH for capture; release binary installed, ffmpeg not checked/installed by this batch.
- **blogwatcher version:** reports `dev` because `go install @latest` builds without version ldflags. Binary works (`--help` exit 0).
- **Build hiccup (fixed):** the first `go install` run failed for eightctl with "no space left on device" because `/tmp` is a 512 MB tmpfs at 100% and Go uses it as its build work dir. Re-ran with `TMPDIR=$HOME/tmp-go` (home disk, 130 GB free) and all builds succeeded. Go module cache lives in `~/gopath` (~475 MB+); Go toolchain in `~/go`.
- **No config touched:** `openclaw.json`, watchdog scripts, `bridge.py` untouched; gateway not restarted; `openclaw.mjs skills list` not run (parent runs it once at the end).
- **Other binaries in `/usr/local/bin`** (`codexbar`, `gemini`, `mcporter`, `openhue`, `op`, `oracle`, `sag`, `sonos`, `spogo`, `xurl`, `nano-pdf`) were installed by parallel batches/other work, not this batch.

## Verification (all `--version` + `--help` exit 0)

```
blogwatcher → dev
blu         → 0.1.10
camsnap     → 0.6.3
eightctl    → 0.2.12
gifgrep     → gifgrep 0.4.6
himalaya    → himalaya v3.0.0 +gmail +imap +jmap +maildir +mbox +msgraph +pimdir +rustls-ring +sieve +smtp
wacli       → wacli 0.26.1
ordercli    → ordercli version 0.2.4
gog         → v0.48.2 (a0e091ae 2026-11-28T21:05:52Z)
goplaces    → 0.5.0
```
