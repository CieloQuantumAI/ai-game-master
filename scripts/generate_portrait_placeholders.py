#!/usr/bin/env python
"""Generate optimized placeholder portrait images for the kiosk from the two
source stills in assets/portraits/.

The kiosk's LocalLoopProvider does all actual "loop" animation (breathing,
blink, parallax, state color grading) live in CSS/JS from these two stills --
this script only resizes/re-encodes them for web delivery. Re-run it if you
drop in new/better source portraits later (see docs/hardware-install.md and
docs/handoff-checklist.md for "real animation loops" as a handoff item).
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
SOURCE_DIR = REPO_ROOT / "assets" / "portraits"
OUTPUT_DIR = REPO_ROOT / "kiosk" / "public" / "portrait"

# (source filename substring to match, output name, description)
# "eyes_up" = looking at the viewer, magnifying glass raised -- used for every
# engaged state (idle/listening/speaking/amused/impatient/triumphant).
# "eyes_down" = examining the glass -- used for thinking/dormant/sleeping/waking.
SOURCES = [
    ("image (2)", "eyes_up"),
    ("12_18PM", "eyes_down"),
]

MAX_HEIGHT = 1920
JPEG_QUALITY = 90


def find_source(substring: str) -> Path:
    matches = [p for p in SOURCE_DIR.glob("*.png") if substring in p.name] + [
        p for p in SOURCE_DIR.glob("*.jpg") if substring in p.name
    ]
    if not matches:
        raise FileNotFoundError(f"no source portrait matching {substring!r} in {SOURCE_DIR}")
    return matches[0]


def process(src: Path, dest: Path) -> None:
    with Image.open(src) as opened:
        converted: Image.Image = opened.convert("RGB")
    if converted.height > MAX_HEIGHT:
        ratio = MAX_HEIGHT / converted.height
        converted = converted.resize(
            (round(converted.width * ratio), MAX_HEIGHT), Image.Resampling.LANCZOS
        )
    dest.parent.mkdir(parents=True, exist_ok=True)
    converted.save(dest, "JPEG", quality=JPEG_QUALITY, optimize=True)
    print(f"{src.name} -> {dest.relative_to(REPO_ROOT)} ({converted.width}x{converted.height})")


def main() -> None:
    for substring, name in SOURCES:
        src = find_source(substring)
        process(src, OUTPUT_DIR / f"{name}.jpg")


if __name__ == "__main__":
    main()
