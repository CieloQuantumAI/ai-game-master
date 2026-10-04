#!/usr/bin/env python
"""Generates a short, pleasant chime as the offline safety-net fallback sound.

Works with zero API keys and zero dependencies beyond the stdlib -- this is
what the kiosk plays if a connectivity problem happens before anyone has run
generate_fallback_audio.py (or if that script's output is ever missing). Not
speech, just a gentle two-note signal that something needs a moment; the
committed output lives at kiosk/public/fallback/offline_tone.wav.
"""

from __future__ import annotations

import math
import struct
import wave
from pathlib import Path

OUTPUT_PATH = (
    Path(__file__).resolve().parent.parent / "kiosk" / "public" / "fallback" / "offline_tone.wav"
)
SAMPLE_RATE = 24000
FADE_SECONDS = 0.02


def _tone(freq: float, duration_s: float, amplitude: float = 0.25) -> list[int]:
    n = max(1, int(SAMPLE_RATE * duration_s))
    fade_samples = max(1, int(SAMPLE_RATE * FADE_SECONDS))
    samples = []
    for i in range(n):
        t = i / SAMPLE_RATE
        fade = min(1.0, i / fade_samples, (n - i) / fade_samples)
        value = amplitude * fade * math.sin(2 * math.pi * freq * t) if freq > 0 else 0.0
        samples.append(int(max(-1.0, min(1.0, value)) * 32767))
    return samples


def main() -> None:
    # A gentle rising two-note chime (D5 -> G5) with a brief silent gap.
    samples = _tone(587.33, 0.18) + _tone(0.0, 0.05, 0.0) + _tone(783.99, 0.28)
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(OUTPUT_PATH), "w") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(SAMPLE_RATE)
        f.writeframes(b"".join(struct.pack("<h", s) for s in samples))
    print(f"wrote {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
