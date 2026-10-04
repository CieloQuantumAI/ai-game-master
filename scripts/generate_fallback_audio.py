#!/usr/bin/env python
"""Render the in-character fallback lines (assets/fallback/lines.json) to real
audio using whichever TTS provider is configured (agent/providers.py), and
update kiosk/public/fallback/manifest.json so the kiosk picks them up.

Requires real TTS credentials -- this is a one-time setup step (see
docs/handoff-checklist.md), not something that runs automatically. Until you
run it, the kiosk falls back to the offline safety-net chime
(kiosk/public/fallback/offline_tone.wav, scripts/generate_offline_tone.py),
which is committed and always present.

Usage: uv run python scripts/generate_fallback_audio.py
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent
LINES_PATH = REPO_ROOT / "assets" / "fallback" / "lines.json"
OUTPUT_DIR = REPO_ROOT / "kiosk" / "public" / "fallback"

# Run as a plain script (`uv run python scripts/generate_fallback_audio.py`),
# not a package -- put the repo root on sys.path so `agent.providers` resolves
# regardless of invocation style.
sys.path.insert(0, str(REPO_ROOT))


async def main() -> None:
    load_dotenv(REPO_ROOT / ".env.local")
    load_dotenv(REPO_ROOT / ".env")

    # Imported after load_dotenv so provider env vars are already in place,
    # and lazily so this script's --help/argument errors don't require
    # livekit-agents to import successfully first.
    from agent.providers import build_tts

    lines = json.loads(LINES_PATH.read_text(encoding="utf-8"))["lines"]
    tts = build_tts()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    filenames = []
    try:
        for i, line in enumerate(lines):
            print(f"synthesizing line {i + 1}/{len(lines)}: {line[:60]}...")
            frame = await tts.synthesize(line).collect()
            filename = f"line_{i}.wav"
            (OUTPUT_DIR / filename).write_bytes(frame.to_wav_bytes())
            filenames.append(filename)
    finally:
        await tts.aclose()

    manifest = {"lines": filenames, "offline_tone": "offline_tone.wav"}
    (OUTPUT_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"wrote {len(filenames)} fallback line(s) + manifest.json to {OUTPUT_DIR}")


if __name__ == "__main__":
    asyncio.run(main())
