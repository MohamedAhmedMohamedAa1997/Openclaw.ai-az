#!/usr/bin/env python3
"""Transcribe an audio file with local whisper.cpp (base model, Arabic).

Used by the OpenClaw gateway as a `tools.media` CLI entry for inbound
Telegram voice notes: `transcribe.py {{AttachmentPath}} ar`.
Prints ONLY the transcript to stdout (that is what OpenClaw takes as the
transcription). Diagnostics go to stderr; exit != 0 means failure.

No network, no API keys, no model calls — fully local.
"""
import subprocess
import sys
import tempfile
from pathlib import Path

WHISPER_CLI = Path("/home/hatch/workspace/video_tools/whisper.cpp/build/bin/whisper-cli")
WHISPER_MODEL = Path("/home/hatch/workspace/video_tools/whisper.cpp/models/ggml-base.bin")


def fail(msg, code=1):
    print(f"transcribe: {msg}", file=sys.stderr)
    sys.exit(code)


def main():
    if len(sys.argv) < 2:
        fail("usage: transcribe.py <audio-file> [lang]", 2)
    src = Path(sys.argv[1])
    lang = sys.argv[2] if len(sys.argv) > 2 else "ar"
    if not src.exists():
        fail(f"input not found: {src}", 2)
    if not WHISPER_CLI.exists() or not WHISPER_MODEL.exists():
        fail("whisper model/cli missing on this server", 1)

    with tempfile.TemporaryDirectory(prefix="tg-voice-") as td:
        td = Path(td)
        wav = td / "audio16k.wav"
        rc = subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(src),
             "-ar", "16000", "-ac", "1", str(wav)],
            capture_output=True, text=True, timeout=180,
        ).returncode
        if rc != 0 or not wav.exists():
            fail("ffmpeg could not decode the audio", 1)
        out_base = td / "audio16k"
        rc = subprocess.run(
            [str(WHISPER_CLI), "-m", str(WHISPER_MODEL), "-f", str(wav),
             "-otxt", "-of", str(out_base), "-l", lang, "-t", "2"],
            capture_output=True, text=True, timeout=600,
        ).returncode
        txt = out_base.with_suffix(".txt")
        if rc != 0 or not txt.exists():
            fail("whisper failed to transcribe", 1)
        text = txt.read_text(encoding="utf-8", errors="replace").strip()

    if not text:
        # Empty transcript: say so in Arabic so the agent can ask the user
        # to repeat, instead of handing it a silent empty string.
        print("[لا يوجد كلام واضح في الرسالة الصوتية]")
    else:
        print(text)


if __name__ == "__main__":
    main()
