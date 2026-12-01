# Skills install — Batch C (heavy / special cases)

Date: 2026-12-01. OpenClaw 2026.11.12, Linux x86_64 VM. All installs free, official sources only, no sign-ins/logins, no payments, no accounts. Binaries in `/usr/local/bin` (on gateway PATH). No `openclaw.json`, watchdog, bridge, or gateway changes made.

## 1. openai-whisper — INSTALLED

- Binary: `/usr/local/bin/whisper` → symlink to `~/workspace/voice_tools/whisper_venv/bin/whisper`
- Version: **openai-whisper 20250625** (pip), torch **2.15.0+cpu**
- Venv: `~/workspace/voice_tools/whisper_venv` (Python 3.12, 2.2 GB — CPU torch, no CUDA)
- Source: PyPI (`pip install openai-whisper`), official package
- Verified: `whisper --help` works; real transcription run — `whisper /tmp/sherpa_test.wav --model tiny --language en --output_format txt` (tiny model 72.1 MB downloaded to `~/.cache/whisper`) produced correct transcript `Hello from local TTS.` in ~45 s total (model download + load + transcribe).
- Install notes: plain `pip install openai-whisper` pulls the full CUDA torch stack (~3 GB, very slow through the proxy; killed after ~18 min with nothing installed) and the first attempt also died on `/tmp` being a 512 MB tmpfs (pip unpack filled it). Fixes applied: `TMPDIR=~/workspace/.pip-tmp`, and CPU-only torch installed first (`pip install torch --index-url https://download.pytorch.org/whl/cpu`, ~1 min), then `pip install openai-whisper` on top (~70 s). Same real package/CLI, correct torch variant for this GPU-less VM. No adapter shim was needed.

## 2. model-usage — INSTALLED

- Binary: `/usr/local/bin/codexbar`
- Version: **0.85.0** (release tag v0.85.0; tarball `VERSION` file `0.85.0`; `codexbar --version` prints just `CodexBar`)
- Source: official release tarball `https://github.com/steipete/CodexBar/releases/download/v0.85.0/CodexBarCLI-v0.85.0-linux-x86_64.tar.gz` (57,527,326 bytes)
- Verified: `codexbar --help` works; `codexbar cost --provider codex --format json` returns valid JSON (all zeros — no Codex/Claude usage logs exist on this VM, expected).
- Note: tarball's `codexbar` entry is a symlink to the 181 MB `CodexBarCLI` binary; the real binary was installed.

## 3. songsee — INSTALLED

- Binary: `/usr/local/bin/songsee`
- Version: **0.1.3** (latest release v0.1.3)
- Source: built from official source — `go install github.com/steipete/songsee/cmd/songsee@latest` with Go 1.25.5 (official tarball from go.dev, extracted to `~/workspace/go`). No release binaries exist for songsee (v0.1.3 release has zero assets; brew-only distribution otherwise), so a source build is the only Linux path.
- Verified: `songsee --help` works; functional run `songsee test_sox.wav -o songsee_test.jpg` produced a real 1920×1080 JPEG spectrogram (1,039,821 bytes).

## 4. sonoscli — INSTALLED (binary only)

- Binary: `/usr/local/bin/sonos`
- Version: **0.3.6** (release tag v0.3.6)
- Source: official release tarball `https://github.com/steipete/sonoscli/releases/download/v0.3.6/sonoscli_0.3.6_linux_amd64.tar.gz` (4,503,421 bytes)
- Verified: `sonos --help` works.
- Usage limitation: `sonos discover` fails with `write udp4 0.0.0.0:40404->239.255.255.250:1900: sendto: operation not permitted` — the VM blocks SSDP multicast, and there are no Sonos speakers on this network. Binary is installed and correct; discovery/control cannot be exercised here.

## 5. spotify-player — INSTALLED (binary only, no login)

- Binary: `/usr/local/bin/spogo` (preferred per SKILL.md)
- Version: **0.13.2** (release tag v0.13.2)
- Source: official release tarball `https://github.com/steipete/spogo/releases/download/v0.13.2/spogo_0.13.2_linux_amd64.tar.gz` (6,704,538 bytes)
- Verified: `spogo --help` works.
- Usage limitation: NO login performed (per task rules). `spogo` needs Spotify auth (browser-cookie import or OAuth) plus a Spotify Premium account before search/playback work. `spotify_player` fallback was not installed — `spogo` satisfies the skill's `anyBins` requirement.

## 6. summarize — INSTALLED

- Binary: `/usr/local/bin/summarize` → symlink to `~/.npm-global/bin/summarize`
- Version: **0.26.1**
- Source: official npm package `@steipete/summarize@0.26.1` (`npm install -g`), the project's published distribution. No Linux release binary exists — v0.26.1 GitHub release ships only macOS tarballs + browser extensions, so npm is the only official Linux path (the project is TypeScript, `bin: summarize: ./dist/cli.js`).
- Verified: `summarize --version` → `0.26.1`; `summarize --help` works; `summarize <txt> --extract` runs and correctly reports `--extract` for local files is only supported for media/PDF; `summarize <wav> --extract` correctly reports media transcription needs a local transcriber (`summarize transcriber setup`) or `GROQ_API_KEY`.
- Usage limitation: actual summarization needs a provider API key (`OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / `XAI_API_KEY` / `GEMINI_API_KEY`); none is configured and no key/account work was done.

## 7. sherpa-onnx-tts — INSTALLED (files + env paths, no binary)

- Runtime: `~/workspace/sherpa-onnx/runtime` — **sherpa-onnx v1.13.8**, Linux x64 shared
  - Source: `https://github.com/k2-fsa/sherpa-onnx/releases/download/v1.13.8/sherpa-onnx-v1.13.8-linux-x64-shared.tar.bz2` (28,156,791 bytes)
  - SHA-256 verified: `c0bdb7907d3a74bba1d55d22bf4d9fa75586cf1530614ebe88a27b9118e015c4` ✅ (matches SKILL.md)
  - Extracted with `--strip-components=1` into `runtime/`; `runtime/bin/sherpa-onnx-offline-tts` present; `sherpa-onnx-version` reports `1.13.8`
- Model: `~/workspace/sherpa-onnx/models` — **vits-piper-en_US-lessac-high** (the model the SKILL.md documents)
  - Source: `https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-piper-en_US-lessac-high.tar.bz2` (115,545,841 bytes)
  - Extracted with `--strip-components=1` into `models/`; contains `en_US-lessac-high.onnx`, `en_US-lessac-high.onnx.json`, `tokens.txt`, `espeak-ng-data/`
- Verified end-to-end: the skill's own wrapper synthesized real speech —
  `SHERPA_ONNX_RUNTIME_DIR=~/workspace/sherpa-onnx/runtime SHERPA_ONNX_MODEL_DIR=~/workspace/sherpa-onnx/models node <skill>/bin/sherpa-onnx-tts -o /tmp/sherpa_test.wav "Hello from local TTS."` → 1.858 s WAV (81,964 bytes).
- Env vars for the parent to wire (NOT wired by this batch — no `openclaw.json` edits):
  - `SHERPA_ONNX_RUNTIME_DIR=/home/hatch/workspace/sherpa-onnx/runtime`
  - `SHERPA_ONNX_MODEL_DIR=/home/hatch/workspace/sherpa-onnx/models`
  - Wrapper: `~/workspace/custom-connectors/custom.openclaw/openclaw-app/package/skills/sherpa-onnx-tts/bin/sherpa-onnx-tts`

## Gaps

None — **7 of 7 installed and verified.** No fakes, no shims.

## Environment notes (for the parent / future batches)

- `/tmp` is a **512 MB tmpfs** (100% full breaks pip and large downloads). All scratch for this batch used `~/workspace/.pip-tmp` (via `TMPDIR`) and `~/workspace/tmp_batchC`. Any future pip/Go/npm work must set `TMPDIR` to a home-based dir first.
- `/usr/local/bin` already contains sibling batches' binaries; all Batch C binaries coexist there.
- Go toolchain (for songsee source builds): `~/workspace/go/bin/go`, Go 1.25.5, `GOPATH=~/workspace/gopath`, `GOCACHE=~/workspace/.gocache`.
- No `apt-get` used anywhere. No gateway/config edits made.
