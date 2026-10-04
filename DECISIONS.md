# Decisions

Non-obvious choices made while building Holmes, in the order they came up. Each entry says
*why*, so you can judge whether it still holds if circumstances change. See the approved plan
for the full research/context behind the architecture.

## Documentation (M10)

- **Verified `lk agent dev` against this repo's actual layout rather than assuming it "just
  works" like the quickstart's single-file template.** `lk agent dev` takes an optional
  `[entrypoint]` positional argument (confirmed via `lk agent dev --help` after installing the CLI
  locally), so `uv run lk agent dev agent/agent.py` is the correct invocation for our
  `agent/agent.py` layout (not root-level `agent.py`, which is what the quickstart template uses
  and what bare `lk agent dev` with no argument assumes). Both this and the more directly-verified
  `uv run python -m agent.agent dev` reach the identical, expected failure point
  (`api-key is required`) with no real credentials configured here — confirming entrypoint
  resolution works correctly before anything LiveKit-specific is reached. README leads with the
  `python -m agent.agent` form since it's unambiguous about which Python environment runs it, and
  notes the `lk agent dev` form as the equivalent the brief's definition-of-done wording expects.
- **`docs/architecture.md`'s diagram is a Mermaid `flowchart` in a markdown fence**, not inline SVG
  or a generated image -- this is a plain repo markdown file (GitHub and most markdown viewers
  render Mermaid fences natively), not an HTML page with inline-SVG rendering machinery. Verified
  bracket/quote/paren balance programmatically and fixed one real issue found this way: an earlier
  draft nested literal parentheses inside `[("...")]`-cylinder-shaped node labels (e.g. "provider(s)"
  inside an already-paren-delimited shape), which risks confusing Mermaid's shape-delimiter
  parsing; rewritten to avoid parens inside already-paren-shaped labels.
- **`docs/handoff-checklist.md` explicitly flags that NFC was not implemented**, even though the
  original brief mentioned "button / NFC" as alternatives -- the firmware ships the physical button
  (publishing to the same generic `holmes/button` MQTT topic an NFC reader would also use) but not
  an actual NFC reader component. Calling this out explicitly, rather than letting "button / NFC"
  in earlier docs imply both were built, is the kind of gap that's easy to paper over with vague
  language and shouldn't be.
- **`docs/privacy-notice.md` and the "Security and legal" section of the handoff checklist are
  explicit that this is not legal advice.** Recording-consent requirements vary significantly by
  jurisdiction (notably two-party-consent regions), and a generic template claiming to be
  sufficient everywhere would be irresponsible to ship as if it were a solved problem.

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

## Game state and hint ladder (M2)

- **`POST /dev/presence` and real LiveKit dispatch moved to M4, not M2.** The plan's milestone
  sketch listed `/dev/presence` alongside the core session/hint API; in practice it depends on
  MQTT debouncing and LiveKit dispatch, which don't exist until M4. M2 instead ships the
  session/hint/mute/solved/end/reset/time_remaining/public_context/pending_nudge REST surface
  that both the staff dashboard and the agent's tools call — everything that can be fully
  unit-tested without LiveKit or MQTT in the loop. Presence just becomes another caller of
  `POST /sessions` once it exists.
- **Hint denials are HTTP 200 with `"ok": false` + a `denial_reason` enum** (`solved`,
  `exhausted`, `rate_limited`, `unknown_puzzle`, `session_ended`), not HTTP error codes. These are
  expected, routine outcomes the agent's tool has to branch on every call (e.g. "rate limited, ask
  the player to look a bit longer first"), not server errors. The one real HTTP error is `404` for
  an unknown `session_id`, since that indicates a setup problem (bad dispatch metadata), not a
  normal game state.
- **Proactive nudges only ever fire for a puzzle that has never had a hint requested
  (`tier_unlocked == 0`).** Once a team has asked for a hint on a puzzle, further stagnation on it
  is their call to make by asking again — an idle timer silently advancing the ladder would erode
  the per-puzzle rate limit and the "ask before you get more" design. A delivered nudge reuses
  `request_hint` itself (so it's indistinguishable from a player-requested tier-1 hint for rate
  limiting purposes) and is delivered at-most-once via `SessionManager`'s poll-dedupe, since the
  agent reaches it through a polling tool rather than a push channel (see agent-side notes, M3).
- **SQLite writes are write-through, one row per session, whole-state JSON blob.** Games are
  human-paced (a hint every tens of seconds at most), so there's no throughput reason to batch,
  and writing on every mutation means an orchestrator crash/restart loses at most the in-flight
  request — `SessionManager.start()` reloads every non-ended session from disk, so "the local game
  timer keeps running regardless of network state" holds even across an orchestrator restart, not
  just a LiveKit outage. `time_remaining_seconds()` is a pure function of `started_at` +
  `duration_min`, so it's correct immediately on reload with no separate counter to resume.

## The Holmes agent (M3)

- **Every LiveKit API shape used in `agent/` was verified against the installed `livekit-agents`
  1.8.x package at build time** (`inspect.signature(...)` in a scratch shell), not just against
  doc summaries — doc-fetching tools here run content through a small summarizer model that can
  mis-paraphrase an API shape. Concretely this caught two things worth noting: the ElevenLabs
  plugin reads `ELEVEN_API_KEY`, not the more guessable `ELEVENLABS_API_KEY` (`.env.example` has
  the correct name); and `noise_cancellation.BVC()`/`BVCTelephony()` both return
  `livekit.rtc.NoiseCancellationOptions`, which is what `providers.build_noise_cancellation()` is
  typed to return.
- **`agent/config.py` duplicates a few settings from `orchestrator/config.py` rather than
  importing it.** The agent only ever talks to the orchestrator over HTTP (`ORCHESTRATOR_BASE_URL`),
  so it has no real dependency on the orchestrator package — keeping them decoupled means the
  agent process could run on a different machine from the orchestrator without needing that code
  importable at all.
- **Tool denial reasons map to a fixed in-character guidance string, never to fabricated content.**
  `agent/tools.py::_DENIAL_GUIDANCE` turns each `HintDenialReason` into an instruction like "it's
  too soon, encourage them to keep looking" that the LLM paraphrases in character — the LLM never
  sees the retry countdown or any other orchestrator-internal detail, only enough to react
  naturally.
- **Proactive nudges are delivered by a background polling loop inside the agent process**
  (`agent/agent.py::_nudge_poll_loop`, polling `GET .../pending_nudge` every
  `NUDGE_POLL_INTERVAL_SECONDS`), not a push from the orchestrator. The orchestrator has no
  connection into the agent process to push over (they only talk via the agent calling the
  orchestrator's HTTP API), so polling is the simplest correct option; `SessionManager`'s
  at-most-once dedupe means a slow poll interval only delays a nudge, never duplicates one.
- **Transcript capture hooks `AgentSession`'s `conversation_item_added` event** and pushes lines to
  the orchestrator's `POST /sessions/{id}/transcript` only when `TRANSCRIPTS_ENABLED=true`; the
  orchestrator never captures the conversation itself since the conversation happens in the agent
  process, not the orchestrator.
- **Red-team/character tests (`agent/tests/test_character.py`, marked `live_llm`) spin up a real
  orchestrator in-process via `httpx.ASGITransport`**, rather than requiring a separately-running
  `uvicorn` process or mocking the HTTP layer. This keeps the test fully self-contained (one
  `pytest` invocation, no fixture to start/stop a server) while still exercising the real
  `give_hint`/`public_context` wiring end-to-end against the real `manor.json` content -- only the
  LLM call itself is "live" (and thus gated behind the marker, requiring real credentials).
- **`tests/redteam_prompts.txt` is parametrized into `test_character.py` directly**, so every
  prompt gets its own judged assertion (visible individually in `pytest -m live_llm -v` output)
  rather than being checked in one aggregate loop.

## Presence, wake, and LiveKit dispatch (M4)

- **The game timer starts at wake, not at staff check-in.** `SessionState.started_at` is `None`
  from `POST /sessions` (check-in) until `start_game()` runs as part of the wake flow -- a team can
  be checked in minutes before they physically walk in and trip the presence sensor, and the
  countdown must not run during that gap. `time_remaining_seconds()` returns the full duration
  while `started_at is None`; `start_game()` is idempotent (a second presence pulse or button press
  after the game has already started never resets the clock). This required revisiting the M2
  `GameState` design (originally defaulted `started_at` to check-in time) -- worth calling out since
  it's exactly the kind of thing that's easy to get wrong building state/hint-ladder logic before
  the wake flow that drives it exists yet.
- **One pending session at a time, tracked by the orchestrator, not looked up by room/device.**
  `SessionManager._pending_session_id` is simply "whichever session was most recently checked in
  and hasn't started yet." This system serves one physical room per orchestrator instance, so
  there's never ambiguity about which session a presence/button event is for. A multi-room
  deployment would need one orchestrator instance per room anyway (one MQTT broker topic
  namespace, one kiosk) -- not a shared multi-tenant orchestrator -- so this stays simple
  deliberately rather than generalizing for a case that doesn't apply.
- **Room creation and agent dispatch happen atomically** via `CreateRoomRequest(agents=[...])`
  (`orchestrator/dispatch.py`), not a separate `create_room` then `create_dispatch` call -- Holmes
  is already configured to join before the kiosk's token even reaches the browser, rather than a
  bare room racing a separate dispatch request. Every `livekit.api` shape used here (notably that
  `CreateRoomRequest.agents` takes a list of `RoomAgentDispatch` directly, *not* wrapped in a
  `RoomAgent` message, despite a same-named `RoomAgent` type existing in the SDK) was verified via
  `inspect.signature`/runtime construction against the installed package -- mypy caught the
  `RoomAgent`-wrapping mistake before it ever reached a real LiveKit server.
- **Kiosk token grants `can_publish`/`can_subscribe` but not `can_publish_data`.** Kiosk state
  (wake/sleep, and from M5 the portrait's animation state) travels over the orchestrator's own
  WebSocket, not LiveKit room data messages, so the room grant stays minimal (mic in, Holmes's
  voice out, nothing else).
- **MQTT is off by default** (`MQTT_ENABLED=false`) so a bare `uv run uvicorn ...` or the test suite
  never spends its run retrying a broker that was never started; docker-compose's orchestrator
  service turns it on. `PresenceDebouncer` (continuous-presence-for-N-seconds, restarting on any
  flicker) is unit-tested in isolation with a short debounce window; the real MQTT wiring
  (`run_mqtt_listener`) is exercised against a real Mosquitto only by `scripts/smoke_test.py` (M9),
  not in the unit suite, since that needs a real broker to mean anything.
- **ESPHome firmware topics are explicit `mqtt.publish` actions** (`holmes/presence`,
  `holmes/button`) rather than ESPHome's auto-generated per-entity topic names, so the topic
  contract stays stable regardless of how entities get renamed on the device, and matches
  `.env.example`'s `MQTT_PRESENCE_TOPIC`/`MQTT_BUTTON_TOPIC` defaults exactly.
  **`firmware/presence.yaml` was validated against the real `esphome config` compiler** (installed
  via `uv tool install esphome`), not just hand-checked against docs -- confirms every component
  key (`ld2410` binary_sensor/sensor/number/select/switch/button fields, UART baud/parity/stop_bits)
  is real and the file compiles to a valid configuration. Also swapped the OTA component from a
  plain `password` to `encryption.key` on the compiler's own advice (same protection as the API
  encryption key, without the extra flash/RAM a password-based OTA path costs).
- **`/dev/presence` and `/dev/button` share one `_trigger_wake` helper** that maps
  `LiveKitNotConfigured` to an HTTP 503 with a clear message, rather than a raw 500 traceback --
  the most common reason this will fail in practice is "I haven't set up a LiveKit Cloud project
  yet," which deserves a clear error, not a stack trace.
- **docker-compose's orchestrator image builds from the repo's single root `pyproject.toml`**
  (verified with a real `docker build`), so it also carries the agent's dependencies
  (`livekit-agents` et al) even though the orchestrator doesn't import them -- the same tradeoff
  noted under "Python packaging" below, now visible as a larger-than-strictly-necessary image. Not
  worth splitting into two packages for a single-room mini PC; noted as a future optimization.

## Kiosk portrait and state machine (M5)

- **Kiosk state is the combination of three independent signals, not one flat enum fed by one
  channel**: lifecycle (`dormant`/`waking`/`awake`/`sleeping`, driven by `wake`/`sleep` messages),
  agent activity (`idle`/`listening`/`thinking`/`speaking`, relayed from the agent's own
  `AgentSession` `agent_state_changed` event via a new `POST /sessions/{id}/agent_state` ->
  WebSocket relay), and a transient emotion overlay (`amused`/`impatient`/`triumphant`) that
  preempts whichever base state was showing for ~3s after a real game event, then reverts. See
  `kiosk/src/stateMachine.ts`.
- **Emotions are triggered by orchestrator code reacting to real game events, never by the LLM.**
  `amused` fires on a fresh tier-1 hint, `impatient` on a rate-limited/exhausted hint denial, and
  `triumphant` when the last puzzle is marked solved (`all_solved()`) -- all decided in
  `orchestrator/api/sessions.py` from facts the orchestrator already has, not from asking the LLM
  to judge its own mood. This keeps the portrait's expressiveness grounded in truth about the game
  rather than adding a tool the LLM could misuse to manufacture a mood.
- **"waking" holds for a fixed duration (2.5s) regardless of what agent-state/emotion messages
  arrive during it.** The wake flourish is a deliberate theatrical beat; interrupting it mid-flash
  because the agent reached "listening" in 800ms would look broken, not responsive. Messages
  arriving during that window still update internal state (`agentActivity`/`emotion`), so whatever
  was most recent becomes visible the instant lifecycle flips to `awake` -- nothing is lost, just
  deferred. (This exact behavior is what a first attempt at visual verification mistook for a CSS
  bug -- see below.)
- **Visual verification used a one-time headless Playwright script** (install, screenshot every
  state via a stubbed WebSocket feeding synthetic orchestrator messages, delete the script and
  uninstall the dependency afterward) rather than keeping Playwright as a project dependency --
  there's no ongoing kiosk E2E suite planned (M9's CI is lint/typecheck/build for the frontends),
  so it wasn't worth the permanent weight. This is also what caught a real bug before it shipped:
  the first vignette implementation (a `radial-gradient` with percentage color stops) was nearly
  invisible on a portrait-orientation (narrow, tall) box, because percentage stops in a
  `radial-gradient` are relative to the farthest-corner distance, which for a narrow box is much
  larger than the distance to the left/right edges -- most of the color ramp fell outside the
  visible area. Switched to a `box-shadow: inset` vignette instead, which doesn't have that
  aspect-ratio sensitivity.
- **The mouth-animation overlay position is an approximation**, not measured against the actual
  source photos pixel-by-pixel -- it's a soft, low-opacity glow near the lower face, deliberately
  subtle enough that imprecise placement doesn't read as obviously wrong. Precise placement (or a
  real viseme system) is a "real animation loops" handoff item.
- **`AvatarProvider` is a factory (`getAvatarProvider()`) selecting between `LocalLoopProvider`
  (default) and `VendorAvatarProvider` via `VITE_AVATAR_PROVIDER`.** The vendor adapter is a
  documented stub, not a working integration against a real paid vendor account (none exists for
  this build) -- it currently just renders `LocalLoopProvider`, with the exact integration shape
  (vendor `AvatarSession` on the agent side, subscribing to the resulting video track on the kiosk
  side, `isInteracting`-gated to avoid streaming cost during downtime) documented inline for
  whoever wires up a real vendor later.
- **Known, accepted, low-priority dev dependency advisory**: `npm audit` flags the `vite`/`esbuild`
  dev-server CORS issue (moderate severity, dev-server-only, not applicable to the built static
  kiosk the mini PC actually serves). Fixing it means a Vite 6 major-version bump, which is out of
  scope for this milestone; noted here rather than silently ignored.

## Staff dashboard (M6)

- **Passcode gate is a frontend-only check against `POST /auth/staff/verify`**, not a token/header
  required on every subsequent API call. The staff tablet sits on the same trusted local network
  as everything else (same model already used for Mosquitto's `allow_anonymous true`); the goal is
  keeping a curious guest from picking up the tablet and pressing buttons, not resisting a
  network-level attacker. The passcode itself never ships in the frontend bundle -- the SPA asks
  the orchestrator "is this correct?" (constant-time compare via `secrets.compare_digest`) and
  remembers a boolean in `sessionStorage` (survives reloads during a shift, forgotten when the
  tab/browser actually closes).
- **A new `current_session_id` concept, separate from `pending_session_id`.** `pending_session_id`
  (M4) is cleared the moment a game starts, since it only means "awaiting wake." The staff
  dashboard needs to recover "what game is running" after a page reload at *any* point in a
  session's lifecycle (awaiting wake, in progress, even right up to the moment it ends), so
  `SessionManager` now tracks both: `current_session_id` is set on check-in and only cleared on
  `end_session`. `GET /sessions/current` (declared before the `/{session_id}` routes so "current"
  is never swallowed as a path parameter) is what the dashboard calls on load.
- **Live status uses 3s polling (`GET /sessions/{id}`), not a WebSocket push of full state.** The
  staff `/ws/staff` channel exists (from M4/M5: `session_started`/`session_ended`/`all_solved`/
  `ping`) and is used, but only as an "something changed, refetch now" nudge so those three events
  feel instant -- the countdown timer and puzzle tiers are simple polling plus a client-side
  per-second tick between polls for a smooth display. Simpler and just as correct as pushing every
  tick over the wire, for a tablet UI.
- **"Send hint now" calls the exact same `POST .../hint` endpoint the agent's `give_hint` tool
  calls** -- same tier order, same rate limit, same leakage guarantees. There is no separate
  staff-only hint-ladder bypass; staff requesting a hint is indistinguishable from the agent
  requesting one, which is the correct behavior (a human game master taking over should still
  respect the puzzle's designed pacing, or use "Mark solved" directly if they want to skip ahead).
- **Visual verification against a real (non-mocked) orchestrator**, not just the kiosk's synthetic
  WebSocket approach -- the staff dashboard's logic (forms, polling, button state) has no LiveKit
  dependency, so the full check-in -> live-status -> send-hint -> mark-solved loop was exercised
  against the actual FastAPI app and `manor.json` content. This caught two real things: a CORS
  configuration gap (fixed by adding `CORSMiddleware` with a permissive policy, matching the
  system's local-network trust model) and disabled buttons that were functionally disabled but
  visually identical to enabled ones (fixed by threading a `disabled` flag into the shared
  `buttonStyle()` helper for an opacity/cursor change). Also incidentally confirmed the session
  persistence/recovery path works: killing and restarting the orchestrator mid-test correctly
  recovered the in-progress "Script Test" session from SQLite via `current_session_id`.

## Reliability and fallback (M7)

- **Mute actually mutes.** Earlier milestones gave staff a mute button that only flipped a flag in
  orchestrator state; nothing stopped Holmes from still talking. `agent/agent.py::_mute_watch_loop`
  polls that flag every `MUTE_POLL_INTERVAL_SECONDS` (3s default -- snappier than the 20s nudge
  poll, since "a human needs to take over" should feel close to immediate) and calls
  `session.input.set_audio_enabled()` / `session.output.set_audio_enabled()` (the real LiveKit
  Agents API for this, verified via source inspection) to stop Holmes from both speaking and
  reacting to what players say, plus `session.interrupt()` on the mute transition itself (but not
  on unmute) so a reply already in flight doesn't finish playing after a GM hits mute.
- **Two independent connectivity-alert paths, because there are two independent failure modes.**
  (1) The orchestrator itself is unreachable: both the kiosk and staff dashboard already have their
  own WebSocket `connected` flags and notice this directly -- no relay needed, since there's nothing
  to relay through. (2) LiveKit drops while the orchestrator/local network is fine: the kiosk
  detects its own LiveKit room disconnecting, and the agent detects its own `rtc.Room` `"disconnected"`
  event; both can still reach the orchestrator in this case, so they `POST /connectivity_alert`
  (not session-scoped -- this is a one-room system, and a LiveKit outage matters even when the
  kiosk is dormant between games) which relays to the staff WebSocket as a banner. A single
  orchestrator-down failure is deliberately *not* funneled through a relay that would itself be
  unreachable during that exact failure.
- **The kiosk's fallback trigger has a 5s grace period and a 30s replay cooldown**, both evaluated
  on a steady 1s interval against ref-held connection state (not a `useEffect` keyed on the
  booleans themselves, which would only re-run when they *change* -- a sustained outage needs to be
  re-evaluated while nothing is changing). Grace avoids reacting to a momentary blip; cooldown
  avoids replaying a canned line on a loop while a real outage persists.
- **Fallback audio has two tiers.** `scripts/generate_offline_tone.py` produces a committed,
  dependency-free two-note chime (`kiosk/public/fallback/offline_tone.wav`) that works with zero
  API keys from the moment the repo is cloned. `scripts/generate_fallback_audio.py` renders the
  in-character lines in `assets/fallback/lines.json` through whichever TTS provider is configured
  (`agent/providers.py`) once real credentials exist, writing both the audio and a
  `manifest.json` the kiosk reads -- this is a handoff-checklist step, not something that runs
  automatically, since it needs real (billed) TTS access.
- **Local game timer's network-independence was actually established back in M2** (`time_remaining_seconds`
  is a pure function of `started_at` + `duration_min`, computed fresh on every call) -- M7 doesn't
  add anything here, just confirms the earlier design already satisfies this requirement and that
  none of the connectivity-monitor code touches it.
- **Systemd units assume a native (non-Docker) install on the mini PC** (`ExecStart=uv run ...`),
  distinct from `docker-compose.yml` which remains the dev-convenience path (mosquitto +
  orchestrator only). Running the orchestrator/agent natively avoids the single-root-pyproject
  image-bloat tradeoff noted elsewhere in this document, and is lighter weight for a box that's
  otherwise just driving one Chromium kiosk window. The kiosk's own browser launch
  (`scripts/kiosk-launch.sh` + `scripts/holmes-kiosk-autostart.desktop`) is deliberately *not* a
  systemd service -- it needs a running graphical session to attach a window to, which a
  system-level unit generally doesn't have; desktop autostart is the standard mechanism for this.
- **`/health` reports `mqtt_enabled`/`livekit_configured`, not just `"ok"`.** The most common
  "why isn't this working" question on a fresh install is "did I actually configure LiveKit/MQTT
  yet," and surfacing that directly in `/health` means `docs/operations.md`'s troubleshooting
  section can point here first, before anyone needs to read logs.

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
- **(M9) `scripts/smoke_test.py` adapts to whether LiveKit is configured, rather than requiring
  it.** It always boots a real orchestrator subprocess (temp SQLite DB, MQTT disabled) and runs a
  full scripted game through the REST API -- check-in, presence, leakage check, the hint ladder
  (including proving the rate limit actually blocks a second immediate request) for every puzzle
  in `manor.json`, solving, ending. It reads `/health`'s `livekit_configured` field (M7) to decide
  which of two paths to verify: with real credentials, that presence actually creates a room,
  dispatches the agent, and the kiosk receives a `"wake"` message over a real WebSocket connection
  to `/ws/kiosk`; without them, that the same attempt fails cleanly (503, not a crash) and that the
  kiosk WebSocket's heartbeat still proves the channel itself is healthy. This means the smoke test
  is honest in both environments and runs in CI (which has no LiveKit credentials either) rather
  than being a local-only, credentials-required script.
- **The kiosk WebSocket contract is verified directly via the `websockets` package**, not by
  driving the actual kiosk frontend -- this tests the real wire protocol the kiosk's
  `useOrchestratorSocket` depends on without needing Node/a browser in CI. Rendering/visual
  correctness of the kiosk itself was checked separately and manually during M5/M6 (one-time
  headless-Chromium walkthroughs, not a kept dependency or CI step) -- see those sections above.

## Safety/privacy

- Transcripts default to **off** (`TRANSCRIPTS_ENABLED=false`); when turned on, retention is
  enforced by an orchestrator purge job against `TRANSCRIPT_RETENTION_DAYS`. Raw audio is never
  persisted in any configuration.
- Staff dashboard auth is a **single shared passcode** (`STAFF_PASSCODE`), not per-user accounts.
  Sufficient for a tablet a few staff share at one room; the placeholder value ships clearly
  marked for change before go-live (handoff checklist).
- **(M8)** The transcript retention purge (above) is a real background loop
  (`orchestrator/app.py::_transcript_purge_loop`), not just a config value and a method that
  nothing calls -- it runs once immediately on orchestrator startup (cleans up any backlog right
  away) and then hourly, deletes by `created_at` cutoff regardless of whether transcripts are
  *currently* enabled (so flipping the flag off doesn't strand old data past its retention
  window), and is unit-tested directly against a seeded SQLite file rather than only exercised
  incidentally through the app lifespan.
- **(M8)** `docs/privacy-notice.md` is an explicitly-labeled **template, not legal advice** --
  it includes a "notes for the room owner" section calling out that consent requirements for
  voice processing vary by jurisdiction (notably two-party-consent regions) and that a posted sign
  may not be sufficient on its own everywhere. This is flagged as a handoff-checklist item
  requiring the owner's own legal review, not something a generic template can responsibly
  resolve.
- **(M8)** Audited the codebase directly (not just by design intent) for anything that could write
  conversation audio to disk -- no egress/recording code path exists anywhere in `agent/` or
  `orchestrator/`; the "no raw audio stored" guarantee holds by omission, which is also why it's
  worth stating explicitly in the privacy notice rather than leaving it implicit.
