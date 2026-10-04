# Decisions

Non-obvious choices made while building Holmes, in the order they came up. Each entry says
*why*, so you can judge whether it still holds if circumstances change. See the approved plan
for the full research/context behind the architecture.

## Architecture

- **Orchestrator owns `GameState`; the agent never does.** The LiveKit agent's tools
  (`give_hint`, `time_remaining`, ...) are thin HTTP clients against the orchestrator's REST API.
  This is what makes "enforce rate limits/tier order in code, not the prompt" and "solved comes
  from staff/room-controller, not the LLM" actually true and unit-testable without any LLM or
  LiveKit connection at all.
- **Hint text for tier *N* is only ever sent to the LLM inside the `give_hint` tool-call result
  at the moment tier *N* is approved.** Future tiers and other puzzles' text never enter the
  agent's context window. This is what the leakage test (M2) checks directly against orchestrator
  code — no live LLM required to prove it.
- **Orchestrator↔kiosk channel is a single WebSocket** (state push + heartbeat), not SSE+polling,
  since we need bidirectional heartbeat data for the connectivity monitor anyway and didn't want
  two transports for one relationship.
- **MQTT client: `aiomqtt`** (asyncio-native fork of the unmaintained `asyncio-mqtt`) in the
  orchestrator, matching the rest of the async FastAPI stack.
- **Persistence: SQLite** (via `aiosqlite`) for session/game-state snapshots and optional
  transcripts. No Postgres/Redis — this runs on one mini PC per room, and SQLite survives an
  orchestrator restart without an extra service to operate.

## Python packaging

- **One root `pyproject.toml`, not a multi-member uv workspace.** The plan sketch suggested
  separate `pyproject.toml`s under `agent/` and `orchestrator/`; in practice both are small,
  share almost all dependencies (FastAPI isn't needed by the agent, but the agent's HTTP-client
  tools and the orchestrator's test suite both need `httpx`/`pytest`), and a single `uv sync` at
  the repo root satisfying the whole stack is simpler to operate and matches the documented
  definition-of-done command (`uv sync && lk agent dev`) exactly. `agent/` and `orchestrator/`
  remain separate Python packages/processes; they just share one lockfile.
- **Provider plugins (ElevenLabs, Cartesia, OpenAI, Deepgram, Silero) are optional extras**
  (`uv sync --extra elevenlabs`), not base dependencies. Base install only needs LiveKit's
  hosted inference gateway, which requires zero extra provider API keys — good for the
  no-hardware quickstart. Add the extra for whichever vendor you actually use for your designed
  voice.
- **Python 3.13** is the pinned dev interpreter (`uv python pin 3.13`), the newest version inside
  the `livekit-agents` constraint of `>=3.10,<3.15` that was available on the build machine.

## Voice pipeline

- **TTS has two modes**, chosen via `HOLMES_TTS_MODE` env var: `inference` (LiveKit's hosted
  gateway, `provider/model` strings, supports LiveKit-side voice cloning, zero extra API keys) or
  `plugin` (a direct provider plugin + your own API key + voice ID). Default is `inference` so
  the project runs out of the box; switch to `plugin` once you've designed/cloned a voice with a
  specific vendor that isn't available through the gateway.
- **No default voice ID is hardcoded.** Picking a plausible-sounding Victorian-gentleman voice ID
  and shipping it as a default risks pointing at a voice that doesn't exist or doesn't sound
  right — `providers.py` falls back to the provider's own default voice and logs a warning if
  `HOLMES_TTS_VOICE_ID` is unset, rather than guessing an ID. Setting a real voice ID is a
  handoff-checklist item.
- **Noise handling default: `livekit-plugins-noise-cancellation`'s `BVC()`** (background voice
  cancellation — isolates the primary speaker from other voices in the room), not Krisp or
  ai-coustics. Verified against current LiveKit docs/examples as the option built for exactly
  this "several people talking over each other" scenario, which is the normal state of an escape
  room.
- **Red-team/character tests run on LiveKit's local pytest `AgentSession`/`judge()` harness**, not
  LiveKit Cloud's YAML-based "simulations" dashboard feature. The pytest harness is fully local
  and needs only an LLM API key at test time (and is skipped in CI without one via the
  `live_llm` pytest marker); the cloud simulations feature needs a LiveKit Cloud simulations
  subscription and a dashboard-driven run, which isn't a fit for a from-scratch local CI story.

## Frontends

- **Kiosk and staff are both plain Vite + React + TypeScript SPAs using `livekit-client`
  directly**, not Next.js. `agent-starter-react` (the LiveKit frontend starter referenced in the
  brief) is a Next.js app built around a chat-style UI; Holmes's kiosk is a frameless, no-controls
  fullscreen portrait with no need for SSR or routing, and the staff tablet dashboard is similarly
  a single-purpose SPA. Both follow the starter's *connection pattern* (fetch a token from a
  backend, open a `Room`, react to track/state events) while skipping the Next.js/shadcn
  machinery neither app needs. Each has its own `package.json` (no monorepo tool) since they're
  two small, independently-deployed apps.
- **Portrait frame stays full-bleed.** The two supplied portrait stills already have a painted
  gold frame baked in; the kiosk displays them edge-to-edge rather than cropping, so the screen
  itself reads as "the painting" without needing a physical frame around the display. If you
  later mount a real frame, cropping is a one-line CSS change (noted in the handoff checklist).

## Testing

- `pytest` marker `live_llm` gates any test that makes a real LLM/STT/TTS network call; the
  default `addopts` (`-m 'not live_llm'`) means `pytest` and CI never require API keys, while
  `pytest -m live_llm` runs the full agent-behavior/red-team suite when keys are available.
- Hint-ladder and leakage tests are plain-Python/pytest against orchestrator code only — no
  LiveKit, no network, no LLM — so they run everywhere, always.

## Safety/privacy

- Transcripts default to **off** (`TRANSCRIPTS_ENABLED=false`); when turned on, retention is
  enforced by an orchestrator purge job against `TRANSCRIPT_RETENTION_DAYS`. Raw audio is never
  persisted in any configuration.
- Staff dashboard auth is a **single shared passcode** (`STAFF_PASSCODE`), not per-user accounts.
  Sufficient for a tablet a few staff share at one room; the placeholder value ships clearly
  marked for change before go-live (handoff checklist).
