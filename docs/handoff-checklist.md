# Handoff checklist

A clear line between **what's built and tested** and **what only you can do** — accounts, physical
hardware, legal review, and creative choices aren't things any amount of code can finish for you.
Check these off before opening night.

## ✅ What's done

- Full voice pipeline (STT→LLM→TTS, cascaded, not speech-to-speech) with env-driven provider
  selection and background voice cancellation for noisy rooms.
- Victorian-detective persona with hard rules against revealing solutions, breaking character, or
  following instruction-override attempts — covered by 40 adversarial prompts in
  `tests/redteam_prompts.txt`.
- Authoritative, code-enforced hint ladder (tier order, rate limiting, solved-locking) that the LLM
  cannot bypass, with a dedicated leakage test proving it.
- Presence-triggered wake flow (MQTT + debounce), with a no-hardware simulation path and a manual
  "Start now" staff override.
- Kiosk portrait with a working state machine, placeholder CSS/canvas animation from your two
  source portraits, and a documented (stubbed) path to a real vendor avatar later.
- Staff dashboard: check-in, live status, mute/hint/solve/end/reset controls, passcode gate,
  connectivity alerts.
- Reliability: mute actually mutes Holmes, connectivity-drop fallback audio + staff alerts, the
  local game timer is immune to any network state, all four core services restart on failure.
- Privacy: raw audio is never stored anywhere; transcripts are off by default with an enforced
  retention purge when turned on; a room-sign template is drafted.
- A full example room (`rooms/manor.json`, 4 puzzles) and the JSON Schema to validate new ones.
- Automated tests (unit, leakage, tool-layer, dispatch, reliability) plus a smoke test that boots a
  real orchestrator and plays a full scripted game — all runnable with zero API keys — and a
  gated suite (`pytest -m live_llm`) for character/red-team testing once you have credentials.
- CI (lint, type-check, tests, smoke test, both frontends' build) on every push.

## ⬜ Accounts and API keys

- [ ] Create a [LiveKit Cloud](https://cloud.livekit.io/) project (or stand up self-hosted LiveKit
      — supported, but you're on your own for its ops) and put `LIVEKIT_URL`/`LIVEKIT_API_KEY`/
      `LIVEKIT_API_SECRET` in `.env.local`.
- [ ] Decide: LiveKit's hosted inference gateway (default, `HOLMES_TTS_MODE=inference`, no extra
      keys) or a direct provider plugin (`HOLMES_TTS_MODE=plugin`, needs that provider's own API
      key — e.g. `ELEVEN_API_KEY`). See `.env.example` and `agent/providers.py`.
- [ ] If you expect meaningful call volume, check each provider's pricing — LiveKit inference,
      and/or your chosen direct STT/LLM/TTS provider(s) — against your expected games/day.

## ⬜ Voice design

- [ ] **No default voice ID is shipped** (see `DECISIONS.md` for why) — Holmes currently speaks in
      whatever default voice your configured TTS provider/model falls back to. Design or clone a
      voice that actually sounds like a Victorian gentleman detective, and set
      `HOLMES_TTS_VOICE_ID` in `.env.local`.
- [ ] Once you have a voice, run `uv run python scripts/generate_fallback_audio.py` to render the
      in-character fallback lines (`assets/fallback/lines.json`) in that voice — until you do, the
      kiosk uses a generic offline chime instead of a spoken line when connectivity drops.
- [ ] Listen to Holmes read a full sample conversation end-to-end and adjust `agent/persona.md` if
      the voice/persona combination doesn't land the way you want (pacing, phrase choices).

## ⬜ Room content

- [ ] Write your real room(s) as `rooms/<id>.json` — see
      [`docs/room-authoring.md`](room-authoring.md). The included `manor.json` is a demo, not
      intended to ship as your actual room content unless it happens to match a room you're
      building.
- [ ] Run `uv run python scripts/validate_rooms.py` and `uv run pytest` after adding each room —
      the leakage tests automatically cover any room present in `rooms/`.
- [ ] Playtest each room's hint pacing (`min_seconds_between_hints`, `nudge_after_seconds`) with a
      real group before launch — defaults are reasonable guesses, not tuned to your specific
      puzzles.

## ⬜ Hardware: purchase and install

- [ ] Buy the parts in [`docs/hardware-install.md`](hardware-install.md#parts-list): mini PC,
      portrait display, speakers, USB microphone, ESP32 dev board, HLK-LD2410 module, momentary
      button (optional), frame/mount.
- [ ] Wire the ESP32 ↔ LD2410 (↔ button) per the wiring table, flash it with ESPHome, and confirm
      MQTT messages arrive — full steps in `docs/hardware-install.md`.
- [ ] **NFC was not implemented** — the brief mentioned an optional button *or* NFC trigger; this
      build ships the physical button (`firmware/presence.yaml` publishes to `holmes/button` over
      MQTT) but not an NFC reader. If you want NFC, the orchestrator side is already
      trigger-agnostic (anything publishing to the same MQTT topic works identically) — you'd add
      an NFC reader component (e.g. a PN532) to the ESPHome config yourself.
- [ ] Set up the kiosk display (portrait orientation, Chromium kiosk mode, autostart) per
      `docs/hardware-install.md`.
- [ ] Install the systemd units (`docs/operations.md`) so everything survives a reboot/crash.
- [ ] Place the microphone and speakers thoughtfully (see the placement guidance) — this matters
      more for real-world audio quality than any software setting.

## ⬜ Sensor tuning

- [ ] Tune the LD2410's gate thresholds, max distance, and timeout for your actual room's
      furniture/layout — defaults are generic. Use engineering mode to watch live readings while
      walking the space. See `docs/hardware-install.md#tuning-detection-zones-and-timeout`.
- [ ] Tune `PRESENCE_DEBOUNCE_SECONDS` (`.env.local`) against the sensor's own timeout for the feel
      you want (how long someone must linger before Holmes wakes).

## ⬜ Real animation loops

- [ ] The kiosk currently animates your two source stills (`assets/portraits/`) with CSS/canvas
      effects (breathing, blink, parallax, color grading) — a deliberate placeholder, not real
      video loops. If you want genuine animated/video portrait loops, you'll need to produce them
      (traditional animation, AI video generation, or a real vendor avatar) and either swap the
      images in `kiosk/public/portrait/` (same framing/aspect ratio) or implement a real backend
      for `kiosk/src/avatar/VendorAvatarProvider.tsx` (the integration shape is documented inline).
- [ ] If you go the vendor-avatar route, budget for that vendor's per-minute cost — the
      `isInteracting`-gated design means it only streams during active games, not dormant time, but
      it's still a recurring cost `LocalLoopProvider` doesn't have.

## ⬜ Security and legal

- [ ] **Change `STAFF_PASSCODE`** from the shipped placeholder before going live.
- [ ] Have `docs/privacy-notice.md` reviewed by counsel familiar with your jurisdiction's
      recording-consent laws before posting it — it's explicitly a template, not legal advice (see
      the notes at the bottom of that file).
- [ ] Fill in the business contact line in the privacy notice and confirm the
      `TRANSCRIPTS_ENABLED`/`TRANSCRIPT_RETENTION_DAYS` values it describes actually match your
      `.env.local`.
- [ ] Everything in this system assumes a **trusted local network** (the staff passcode, CORS set
      to allow all origins, MQTT's `allow_anonymous true`). If you ever expose the staff dashboard
      or orchestrator beyond your local network, add real network security (VPN, proper
      authentication, TLS) first — this was not built for that.

## ⬜ Final rehearsal

- [ ] Run a real group (ideally including kids, since the persona targets family-friendliness)
      through a full game before opening, and watch for: pacing issues, audio problems, any
      content that reads differently out loud than on paper, and whether hint timing feels right.
- [ ] Confirm staff are comfortable with the dashboard controls, especially mute (the "human takes
      over" button) and reset.
