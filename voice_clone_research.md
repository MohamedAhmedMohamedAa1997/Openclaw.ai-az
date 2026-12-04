# Voice-clone research — Muse-Claw app speaks in Mohamed's voice
Date: 2026-12-01. Research only — nothing installed, no signups attempted, no OpenRouter calls used.
Question: can the app (1) reply with voice and (2) send voice notes in Mohamed's own voice (Egyptian Arabic)?

## TL;DR — ranked recommendation

1. **TOP CHOICE: Chatterbox Multilingual V3 (Resemble AI, open source, MIT)** — Arabic officially supported (23 languages), 0.5B params, zero-shot clone from ~10 s of reference audio, PyTorch + ONNX + ggml (chatterbox.cpp) CPU paths. Cleanest license (MIT — no non-commercial restriction) and the lightest memory footprint, which matters on this VM.
2. **RUNNER-UP: Coqui XTTS-v2** — best-documented Arabic support, 6 s sample, proven clone quality, simple Python API. Held back by the CPML licence (non-commercial — a problem for a monetised channel) and ~4–4.5 GB peak RAM, which this VM probably cannot spare alongside running services.
3. **Habibi-TTS EGY (F5-TTS architecture)** — the only option built for Egyptian dialect specifically, Apache-2.0 for the EGY checkpoint. Parked: PyTorch CPU speed is documented as unusable (7 min 40 s for an 8-word sentence); the ONNX export exists but CPU speed is unverified. Revisit if a GPU appears or the ONNX path benchmarks well.
4. **Fish Audio — DO NOT BUILD ON.** Its free S2.1 Pro API window was stated by Fish Audio to end **Nov 30, 2026** (yesterday). The free web plan (8,000 credits/mo, ~7 min, no API access) is too small and personal-use-only. Re-verify on fish.audio before ever relying on it.
5. **ElevenLabs — OFF THE TABLE** (user decision, on hold since Nov 26; Creator plan $22/mo). Never propose it again.

**Sample needed: none new.** Mohamed already sent two long voice samples (2026-11-26, verified on disk — see below). The clone needs only a **clean 10–30 s cut** from sample 1. Do not ask him to record anything.

## Reference samples — verified on disk 2026-12-01

| File | Length | Format | Content check |
|---|---|---|---|
| `~/workspace/user/files/_______________________elevenlabs_1_iaqr.mp3` | 1951 s (32.5 min) | MP3, 24 kHz, mono, 40 kbps | 60 s clip at 10:00 transcribed with whisper.cpp base: continuous Egyptian-Arabic narration, single speaker ("في صحيح البخاري إن النبي ﷺ قال…") — Islamic content, his own voice |
| `~/workspace/user/files/_____________________elevenlabs_2_pt4d.mp3` | 2275 s (37.9 min) | MP3, 24 kHz, mono, 35 kbps | Same speaker/session style; hold out for similarity testing |

Audio quality of the 60 s probe: mean volume −17.3 dB, max 0.0 dB (peaks touch 0 dB — slightly hot, normalise before use), 14 short pauses in 60 s (narration cadence — fine; trim silences when cutting the reference clip). Both files are already 24 kHz mono, which is exactly what XTTS, F5-TTS and Chatterbox expect — no resampling needed.

**Important naming note:** the filenames contain "elevenlabs" but these are Mohamed's own voice recordings he sent on 2026-11-26. They are NOT ElevenLabs output and must never be sent to ElevenLabs or any third-party cloning service. All cloning stays local on this VM.

## Option evaluations

### 1. Chatterbox Multilingual V3 — TOP CHOICE
- **Arabic evidence:** official language list includes Arabic (ar) among 23 languages, out of the box (Resemble AI announcement; HF `faceNony/chatterbox`; ONNX README language list includes `ar`). V3 (latest) improves speaker similarity and reduces hallucinations vs V2. An Arabic-focused LoRA fine-tune also exists (`juliardi/chatterbox-multilingual-finetuned-arabic` — better diacritics/pronunciation, MSA + dialects; reference 6+ s) if base Arabic quality is weak.
- **Sample needed:** ~5–10 s of reference audio (NVIDIA model card: "just 5 seconds"; docs: ~10 s). We will cut a clean 30 s segment for stability — the model uses the first ~10 s effectively.
- **Model size:** 0.5B Llama backbone; PyTorch weights ~1–2 GB download from Hugging Face (`ResembleAI/chatterbox`).
- **Licence:** MIT — the only candidate with no commercial-use restriction. Safe for his monetised channel.
- **CPU speed (the deciding factor):** PyTorch CPU is slow for a 0.5B autoregressive model. The ONNX Runtime reference on a 4-thread Apple M4 measured RTF 14.55 for multilingual; the ggml port `chatterbox.cpp` (Q4_0) measured RTF 0.82 on a 16-thread Ryzen 9 and 4.32 on a 4-thread M4. This VM has 4 vCPUs in a shared cell (effective ~1.5 cores under load), so honest estimates for **30 s of speech: PyTorch CPU 5–10 min; chatterbox.cpp Q4_0 3–5 min; ONNX Runtime 5–10+ min.** Must be measured — see the test plan. Either way it is **async, not live conversation**: fine for a voice reply in chat, unusable for real-time voice chat.
- **RAM:** smallest of the candidates; Q4 ggml weights ~0.5 GB. The only option likely to fit alongside the running gateway/proxy/bridge (only ~1.3 GB RAM free at check time, ~2.8 GB reclaimable from cache).
- **Python call:** `pip install chatterbox-tts torch --index-url https://download.pytorch.org/whl/cpu`, then `from chatterbox.mtl_tts import ChatterboxMultilingualTTS; model = ChatterboxMultilingualTTS.from_pretrained(device="cpu"); wav = model.generate(text, language_id="ar", audio_prompt_path="ref.wav", exaggeration=0.5, cfg_weight=0.5)`.
- **Caveats:** outputs carry Resemble AI's Perth neural watermark (inaudible, survives MP3) by default — check whether it can be disabled for his own voice; multilingual quality for Egyptian dialect specifically is unbenchmarked (MSA is the safe case); `cfg_weight=0` recommended when the reference clip's language differs from the target.

### 2. Coqui XTTS-v2 — RUNNER-UP
- **Arabic evidence:** official model card lists Arabic (ar) among 17 supported languages; cross-language cloning; 24 kHz output.
- **Sample needed:** 6 s minimum (official); 20–30 s recommended in practice for a stable clone.
- **Model size:** ~1.86 GB checkpoint (750M params per some sources; 400M per others — the download is ~1.9 GB).
- **Licence:** Coqui Public Model License — **non-commercial**. His channel is monetised, so cloned-voice audio in videos would breach it; app replies to himself are arguably personal use, but the licence line is blurry. This alone demotes it below Chatterbox.
- **CPU speed:** measured RTF 1.41 on a 32-thread EPYC, 3.3–3.8× on a laptop CPU, 5.3× in an 8-core CPU benchmark. On this VM: **30 s of speech ≈ 4–7 min** (estimate, must measure). Cold start ~68 s on CPU.
- **RAM:** peak ~4–4.5 GB (model + conditioning latents). With only ~1.3 GB free now, it will very likely OOM unless the gateway/proxy are stopped during generation. A separate concern: Coqui's `TTS` package pins old transformers versions — it needs an isolated venv (same pattern as the existing `whisperx_venv`).
- **Python call:** `pip install TTS`, then `from TTS.api import TTS; tts = TTS("tts_models/multilingual/multi-dataset/xtts_v2", gpu=False); tts.tts_to_file(text="...", speaker_wav="ref.wav", language="ar", file_path="out.wav")`.

### 3. Habibi-TTS / F5-TTS (Egyptian dialect) — PARKED
- **Arabic evidence:** the strongest dialect match on paper. Habibi-TTS (SWivid) is an F5-TTS fine-tune family with a dedicated **EGY (Egyptian)** specialised checkpoint, Apache-2.0 licensed; the Unified model supports dialect control (`EGY`/`MSA`/`SAU`/…). Reference clip 3–15 s (typically 5–10 s) + its transcript. ONNX exports exist (`Phoonnx/phoonnx-f5tts`: `habibi-tts-egy/`, Apache-2.0).
- **Why parked:** PyTorch CPU speed is documented as unusable — a real case in `jarvis-x/WINDOWS-VOICE-SETUP.md` records **7 min 40 s to synthesise an 8-word sentence on CPU**. F5-TTS is diffusion-transformer, GPU-first by design (quoted RTF 0.15 is GPU-only). The ONNX export could be much faster, but no CPU benchmark was found — unverified. Also note the EGY checkpoint's own card admits its training data was ~85% MSA and only ~13% genuine Egyptian, so it drifts toward MSA grammar.
- **Revisit if:** the ONNX path benchmarks under ~2× RTF on this VM, or a GPU becomes available. Until then, do not install it (torch + F5-TTS stack is heavy: ~2–3 GB + a 1.35–2.6 GB checkpoint).

### 4. Fish Audio (S2.1 Pro / S1) — DO NOT BUILD ON
- **Arabic evidence:** 83 languages incl. Arabic; clone from 10–15 s of reference audio; quality leader on public TTS-Arena benchmarks.
- **Free tier status (checked 2026-12-01):** the official blog states free S2.1 Pro API access ran **through November 30, 2026** — i.e. it ended yesterday. The pricing page still says the free model "can be called without any credit", but that contradicts the blog's end date, so it is **unverified right now**. Free web plan: 8,000 credits/mo (~7 min), 500 chars/generation, personal non-commercial use only, **no API access**. API beyond the free model is pay-as-you-go ($15 per 1M UTF-8 bytes; Arabic costs more because it is 3–4 bytes/char).
- **Signup:** email, Google or GitHub; no phone number, no card for the free plan — signup itself is not the blocker, the expired free API window is.
- **Verdict:** keep as a fallback to re-verify on fish.audio; do not design the app around it. If the free API is confirmed alive, it would be the fastest path (API call, ~90 ms time-to-first-audio) — but it sends his voice to a third party, which the local options avoid.

### Others considered (brief)
- **OpenAudio S1-mini** (Fish Speech open weights, CC-BY-NC-SA-4.0): 10–30 s sample, local inference possible, but same GPU-first class as F5-TTS and non-commercial licence — no advantage over Chatterbox here.
- **Kokoro-82M / Piper:** fast on CPU but **not voice cloners** (fixed voices; Kokoro has no Arabic voice, Piper's Arabic voices are MSA/Gulf, no Egyptian). Not suitable for "his voice".
- **CosyVoice 2 / Seed-VC / IndexTTS:** no verified Arabic (Egyptian) support found in this pass — not evaluated further.

## How to measure similarity — the quality test (required)
A free cloning attempt in November was judged "far from his voice", so no integration happens before a measured test. Procedure:

1. **Cut the reference:** from sample 1, take a clean 30 s stretch with continuous speech (the 600–630 s region is verified good). Trim leading/trailing silence, normalise to −16 dBFS, save as 24 kHz mono WAV `voice_ref_mohamed.wav`. Keep the exact clip + transcript on file so the test is repeatable.
2. **Fixed test sentence (Egyptian, from his own content):** «السلام عليكم ورحمة الله، أنا محمد، ودي رسالة تجريبية بصوتي، لو سمعتها قولي رأيك» — generate it with each candidate (Chatterbox first, XTTS second).
3. **Objective similarity:** compute speaker embeddings of (a) the clone, (b) a held-out real clip from sample 2 (never used as reference), with a free CPU speaker-verification model — SpeechBrain ECAPA-TDNN (`speechbrain/spkrec-ecapa-voxceleb`) or Resemblyzer — and report cosine similarity. Rule of thumb: ≥0.75 = same-speaker territory, 0.60–0.75 = recognisable but off, <0.60 = the November outcome (reject). Also compute a same-speaker baseline: two different real clips from samples 1 vs 2 (expect ~0.85+).
4. **Intelligibility:** transcribe the clone with the existing whisper.cpp base model and compute word error rate against the intended sentence — target WER < 10%.
5. **Human verdict (decisive):** Mohamed listens to the 30 s test and rates similarity 1–5. His ears override the numbers; if he says it is not him, the candidate is rejected even if the embedding score passes.
6. **A/B:** same sentence in Achird (current app voice) vs clone vs real, blind order.

## Top choice — install & run steps (Chatterbox Multilingual V3)
Do NOT run these yet — this is the plan for the build step, after the user approves.

```bash
# 1. Isolated venv (system python3 has no torch; never use system pip — reboots wipe it)
python3 -m venv ~/workspace/voice_clone/chatterbox_venv
~/workspace/voice_clone/chatterbox_venv/bin/pip install --upgrade pip
~/workspace/voice_clone/chatterbox_venv/bin/pip install chatterbox-tts torch torchaudio \
  --index-url https://download.pytorch.org/whl/cpu
# 2. Model downloads itself from Hugging Face on first use (~1-2 GB).
#    Set a durable cache so reboots don't lose it:
export HF_HOME=~/workspace/voice_clone/hf-cache
# 3. Prepare the reference clip (ffmpeg; trim silence, normalise, 24 kHz mono)
ffmpeg -y -ss 600 -t 30 -i ~/workspace/user/files/_______________________elevenlabs_1_iaqr.mp3 \
  -af "silenceremove=start_periods=1:start_threshold=-40dB,loudnorm=I=-16:TP=-1.5:LRA=11" \
  -ar 24000 -ac 1 ~/workspace/voice_clone/voice_ref_mohamed.wav
# 4. Generate (test script ~/workspace/voice_clone/clone_test.py)
~/workspace/voice_clone/chatterbox_venv/bin/python clone_test.py \
  --ref ~/workspace/voice_clone/voice_ref_mohamed.wav \
  --text "السلام عليكم ورحمة الله، أنا محمد، ودي رسالة تجريبية بصوتي، لو سمعتها قولي رأيك" \
  --out /tmp/clone_test_chatterbox.wav
```
`clone_test.py` (core): `from chatterbox.mtl_tts import ChatterboxMultilingualTTS; model = ChatterboxMultilingualTTS.from_pretrained(device="cpu"); wav = model.generate(text, language_id="ar", audio_prompt_path=ref, exaggeration=0.5, cfg_weight=0.5)` then save with torchaudio at 24 kHz.
**If PyTorch CPU is too slow** (>10 min for 30 s), switch to the ggml fast path: build `chatterbox.cpp` (`github.com/ogad-tether/chatterbox.cpp`, cmake, Q4_0 weights) — same model, same reference clip, several times faster on CPU — and re-run the same similarity test before deciding.

## Expected timings on this VM (estimates — measure in the test)
- Chatterbox PyTorch CPU: 30 s of speech ≈ **5–10 min** (plus ~1–2 min model load).
- Chatterbox via chatterbox.cpp Q4_0: 30 s ≈ **3–5 min**.
- XTTS-v2 CPU: 30 s ≈ **4–7 min** (plus ~68 s cold start), if it fits in RAM at all.
- Habibi-TTS PyTorch CPU: unusable (hours per sentence class) — do not attempt.
- All options are **async**: the app shows "جارٍ تسجيل الرد الصوتي…" and delivers the voice note when ready. None of them supports live real-time voice conversation on this VM — that is a hard limit of CPU-only cloning, not a bug.

## Risks / limits
- **RAM is the tightest constraint:** only ~1.3 GB free at check time (7.7 GB total, gateway + bridge + relay running). Chatterbox Q4 is the only option that comfortably fits; XTTS likely needs services stopped during generation. Never run generation while the gateway is mid-restart.
- **Egyptian dialect is unbenchmarked** for every candidate — all "Arabic" claims are mostly MSA. The similarity test with his real Egyptian speech is the only honest check; expect MSA-leaning pronunciation on some words.
- **Watermark:** Chatterbox embeds an inaudible Perth watermark by default — harmless for app replies, but verify whether it can be disabled; disclose it if the audio is ever used in videos.
- **Licences:** Chatterbox MIT is clean. XTTS CPML and F5-TTS/Habibi CC-BY-NC variants restrict commercial use — his channel is monetised, so cloned audio from those must not go into videos.
- **Fish Audio free API:** stated to end Nov 30, 2026 — treat as expired until re-verified on fish.audio.
- **Voice data stays local:** the reference clip and all generation happen on this VM; no third-party service ever receives his voice (unlike any API option).
- **Consent:** cloning his own voice, at his request, for his own app — consent is explicit. Never clone anyone else's voice with this setup.
- **Disk:** 131 GB free — model downloads (1–3 GB each) are not a problem. **Do not install torch into system python3** (reboots wipe system pip packages; use the venv above).

## Bridge integration sketch (for the build step, not now)
- Store the reference clip per user: `~/workspace/android-app/bridge/data/agent/<user_id>/voice_ref.wav` (never in the repo, never in a chat log).
- New bridge worker `voice_clone.py` (subprocess, own venv) + endpoint `POST /api/agent/voice {text}` → returns a job id; app polls `GET /api/agent/voice/<job>` → `{status, audio_url}` when done; audio served as a voice-note file in chat.
- Agent flow: user sends a voice note → whisper transcribes → agent replies in text → if the user asked for a voice reply (or the agent-mode "reply with voice" toggle is on), the reply text is synthesised in his cloned voice and sent as a voice note. Text replies stay instant; voice replies are async by design.

## Sources (checked 2026-12-01)
- XTTS-v2 model card (HF `a2s-ai/XTTS-v2`): 17 languages incl. Arabic, 6 s sample, 24 kHz, CPML.
- XTTS-v2 CPU benchmarks: dev.to EPYC 9334 run (RTF 1.41, ~4 GB); Medium CPU benchmark (RTF 5.31, 8 cores); DSEgrp18 XTTS adapter (3.3–3.8× RTF on laptop CPU, 68 s cold start).
- F5-TTS / Habibi-TTS: `vantaige.io` F5-TTS overview; HF `Phoonnx/phoonnx-f5tts` (Habibi EGY Apache-2.0, ONNX); HF `MAdel121/f5-tts-egyptian-arabic` (EGY fine-tune notes, 85% MSA data); `jarvis-x/WINDOWS-VOICE-SETUP.md` (7 min 40 s for 8 words on CPU).
- Chatterbox: HF `faceNony/chatterbox` (Multilingual V3, 23 languages incl. Arabic); HF `juliardi/chatterbox-multilingual-finetuned-arabic` (Arabic LoRA, 6+ s ref); NVIDIA NVIGI Chatterbox model card (5 s reference); `github.com/ogad-tether/chatterbox.cpp` (CPU RTF table: ggml Q4_0 0.82 Ryzen 9 / 4.32 M4-4t; ONNX RT 14.55 M4-4t).
- Fish Audio: official blog `fish.audio/blog/s2-1-pro-free-api` (free access through Nov 30, 2026); official pricing `fish.audio/plan` (Free 8,000 credits/mo, no card, no API access); ToolChase/TokenMix reviews (API $15/1M bytes, pay-as-you-go).
