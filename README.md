# Holmes

An AI game master for escape rooms: a talking Victorian-detective portrait that wakes on
presence, greets the team by name, converses by voice, and gives tiered hints — built on
[LiveKit Agents](https://docs.livekit.io/agents/) with a cascaded STT→LLM→TTS pipeline.

See [`docs/architecture.md`](docs/architecture.md) for how the pieces fit together,
[`DECISIONS.md`](DECISIONS.md) for why they're built the way they are, and
[`docs/handoff-checklist.md`](docs/handoff-checklist.md) for exactly what's done versus what you
still need to do before opening night.

## Quickstart (dev laptop, no hardware)

### Prerequisites

- [uv](https://docs.astral.sh/uv/) (Python 3.10–3.14 package/venv manager)
- [Node.js](https://nodejs.org/) 22+ and npm
- A [LiveKit Cloud](https://cloud.livekit.io/) project (free tier is fine) — or a self-hosted
  LiveKit server; see [LiveKit's self-hosting docs](https://docs.livekit.io/home/self-hosting/)
- Optional: [Docker](https://www.docker.com/) (for Mosquitto, if you want to exercise the real MQTT
  presence path instead of the hardware-free `--direct` shortcut)

### 1. Configure

```sh
cp .env.example .env.local
```

Edit `.env.local`: at minimum set `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` from your
LiveKit Cloud project's **Settings → Keys**. Everything else has a working default — see the
comments in `.env.example` for what each one does, and
[`docs/handoff-checklist.md`](docs/handoff-checklist.md) for which values you'll want to change
before a real deployment (the staff passcode, your TTS voice, etc).

```sh
cp kiosk/.env.example kiosk/.env.local
cp staff/.env.example staff/.env.local
```

The frontend defaults point at `localhost:8000`, which matches the orchestrator commands below.

### 2. Install dependencies

```sh
uv sync --all-extras
cd kiosk && npm install && cd ..
cd staff && npm install && cd ..
```

### 3. Run everything (four terminals)

```sh
# Terminal 1 — the orchestrator (wake service, game state, REST + WebSocket API)
uv run uvicorn orchestrator.app:app --reload

# Terminal 2 — the Holmes voice agent
uv run python -m agent.agent dev
# (equivalently, with LiveKit's own CLI: uv run lk agent dev agent/agent.py)

# Terminal 3 — the kiosk (portrait display)
cd kiosk && npm run dev

# Terminal 4 — the staff dashboard
cd staff && npm run dev
```

Open the kiosk at `http://localhost:4170` (it'll be dark/dormant) and the staff dashboard at
`http://localhost:4270` (passcode is `change-me-221b` by default — see `.env.local`).

### 4. Check in a team and wake Holmes — no hardware required

In the staff dashboard, check in a team for the `manor` room (the included sample room, *The
Blackwood Manor Affair*). Then, with no ESP32 attached at all:

```sh
uv run python scripts/simulate_presence.py --direct
```

The kiosk should wake, Holmes should greet the team by name over voice, and you can talk to him.
Ask for a hint, watch the staff dashboard update live, mark a puzzle solved, and end the game.

`--direct` skips MQTT entirely. If you'd rather exercise the real presence path (useful before
wiring up real hardware), run `docker compose up mosquitto` and drop `--direct` — see
`scripts/simulate_presence.py --help`.

### 5. Verify everything end-to-end

```sh
uv run pytest                        # unit + leakage tests (no API keys needed)
uv run python scripts/smoke_test.py  # boots a real orchestrator, plays a full scripted game
```

With real LLM credentials, you can also run the character/red-team suite:

```sh
uv run pytest -m live_llm
```

## Repository layout

| Path | What it is |
|---|---|
| `agent/` | The Holmes voice agent (persona, LLM/STT/TTS wiring, tools) |
| `orchestrator/` | FastAPI service: game state, hint ladder, wake/dispatch, REST + WebSocket API |
| `rooms/` | Room content as JSON, validated by `rooms/schema.json` — see [`docs/room-authoring.md`](docs/room-authoring.md) |
| `kiosk/` | The full-screen portrait web app |
| `staff/` | The staff tablet dashboard |
| `firmware/` | ESPHome config for the ESP32 + HLK-LD2410 presence sensor |
| `scripts/` | Dev/ops scripts: presence simulation, smoke test, asset generation, systemd units |
| `docs/` | Architecture, room authoring, hardware install, operations, privacy, handoff |
| `assets/` | Source portraits and the fallback-audio text script |

## Documentation

- [`docs/architecture.md`](docs/architecture.md) — how the services fit together, with a diagram
- [`docs/room-authoring.md`](docs/room-authoring.md) — how to write puzzles and hints for a new room
- [`docs/hardware-install.md`](docs/hardware-install.md) — parts list, wiring, kiosk setup, mic/speaker placement
- [`docs/operations.md`](docs/operations.md) — daily start-up and troubleshooting
- [`docs/privacy-notice.md`](docs/privacy-notice.md) — room-sign template
- [`docs/handoff-checklist.md`](docs/handoff-checklist.md) — what's done vs. what you still need to do
- [`DECISIONS.md`](DECISIONS.md) — the non-obvious choices made while building this, and why

## Status

This is a complete, tested prototype, not a finished commercial product — see
[`docs/handoff-checklist.md`](docs/handoff-checklist.md) for the concrete list of what a real
deployment still needs from you (accounts, a designed voice, hardware purchase/install, sensor
tuning, real animation loops, your own room content, and a legal read of the privacy notice).
