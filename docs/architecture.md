# Architecture

Holmes is five small services talking to each other over HTTP, WebSocket, MQTT, and the LiveKit
room protocol. No single service is a monolith; each one can be read, tested, and deployed on its
own. This doc explains how they fit together and *why* the boundaries are drawn where they are —
see [`DECISIONS.md`](../DECISIONS.md) for the detailed reasoning behind each choice as it was made.

## The one rule that shapes everything else

**The orchestrator owns all game state. The agent never does.** Tier order, rate limits, solved
locking, the countdown timer — all of it lives in `orchestrator/game_state.py` as plain Python
functions with no LiveKit, no LLM, no network. The agent's tools (`give_hint`, `time_remaining`)
are thin HTTP clients against the orchestrator's REST API. This is what makes "enforce rules in
code, not the prompt" an actual, testable property of the system rather than a hopeful instruction
to an LLM.

## Component diagram

```mermaid
flowchart TB
    subgraph Sensor["ESP32 + HLK-LD2410, ESPHome"]
        LD2410["mmWave presence sensor"]
        Button["Physical button / NFC"]
    end

    subgraph MiniPC["Mini PC"]
        Mosquitto[("Mosquitto<br/>MQTT broker")]
        Orchestrator["orchestrator/<br/>FastAPI service"]
        SQLite[("SQLite<br/>sessions + transcripts")]
        Agent["agent/<br/>LiveKit voice agent"]
    end

    subgraph Displays["Displays on the local network"]
        Kiosk["kiosk/<br/>portrait web app"]
        Staff["staff/<br/>dashboard, tablet"]
    end

    LiveKit[("LiveKit Cloud<br/>or self-hosted")]
    TTSProvider[("STT / LLM / TTS<br/>providers")]

    LD2410 -- "MQTT: holmes/presence" --> Mosquitto
    Button -- "MQTT: holmes/button" --> Mosquitto
    Mosquitto -- subscribe --> Orchestrator
    Orchestrator <-- "read/write state" --> SQLite
    Orchestrator -- "create room + dispatch agent<br/>session_id as job metadata" --> LiveKit
    Orchestrator -- "mint token" --> Kiosk
    Orchestrator == "WebSocket: wake / sleep /<br/>agent_state / emotion / ping" ==> Kiosk
    Orchestrator == "WebSocket: session events /<br/>connectivity alerts / ping" ==> Staff
    Staff -- "REST: check-in, hint,<br/>solved, mute, end, reset" --> Orchestrator
    Kiosk -- "mic audio" --> LiveKit
    LiveKit -- "Holmes's voice" --> Kiosk
    Agent -- "joins on dispatch" --> LiveKit
    Agent <-- "give_hint, time_remaining,<br/>pending_nudge, agent_state,<br/>connectivity_alert" --> Orchestrator
    Agent <--> TTSProvider

    style Orchestrator fill:#355c7d,color:#fff
    style Agent fill:#6c3fa0,color:#fff
    style Kiosk fill:#2d6a4f,color:#fff
    style Staff fill:#8a5a00,color:#fff
```

## The services

### `orchestrator/` — FastAPI wake/game service

The hub. Owns:
- **`game_state.py`** — pure functions over `SessionState`/`PuzzleState`: `request_hint` (the one
  choke point every hint passes through, whatever triggered it), `mark_solved`, `start_game`,
  `time_remaining_seconds`, `check_nudge`.
- **`room_content.py`** — loads and validates `rooms/*.json` against `rooms/schema.json`, and
  exposes `public_context()`, which is provably hint-free (see `tests/test_leakage.py`).
- **`sessions.py`** — the service layer: ties game state, room content, and the SQLite store
  together; tracks which session is `pending` (checked in, awaiting wake) and `current` (the one
  the staff dashboard should show, for its whole lifetime).
- **`store.py`** — write-through SQLite persistence. A crash/restart loses at most the in-flight
  request; `SessionManager.start()` reloads every non-ended session on boot.
- **`dispatch.py`** — creates the LiveKit room (with the agent's dispatch attached atomically,
  `session_id` as job metadata) and mints the kiosk's access token.
- **`mqtt.py`** — subscribes to the presence/button topics; debounces presence (configurable
  continuous-presence window).
- **`wake.py`** — the single code path every wake trigger (MQTT presence, MQTT button,
  `POST /dev/presence`) funnels through.
- **`ws.py`** — the WebSocket hub pushing to kiosk/staff; also the connectivity heartbeat.
- **`api/`** — the REST surface: sessions (check-in/status/hint/solved/mute/start/end/reset/
  transcript/agent_state/pending_nudge/public_context), rooms, auth (staff passcode), config
  (non-secret flags), dev (presence/button simulation), alerts (connectivity).

### `agent/` — the Holmes voice agent

A LiveKit `AgentServer`/`@server.rtc_session()` worker. On dispatch, it reads `session_id` from job
metadata, fetches `public_context` from the orchestrator (room title/synopsis/puzzle public
descriptions/team info — never hint text), builds its system prompt from `persona.md` plus that
context, and starts an `AgentSession` wired to env-configured STT/LLM/TTS (`providers.py`). Its
only two tools, `give_hint` and `time_remaining` (`tools.py`), are HTTP calls to the orchestrator;
denied hints map to an in-character guidance string, never fabricated content. Background loops
poll for pending nudges and the mute flag, and relay the session's own `agent_state_changed`
events back to the orchestrator for the kiosk's portrait.

### `kiosk/` — the portrait display

A Vite+React+TS SPA with no visible controls. `useOrchestratorSocket` holds a WebSocket to the
orchestrator open with auto-reconnect; `stateMachine.ts` combines its messages (lifecycle
wake/sleep, relayed agent activity, transient emotions) into one `PortraitState`. `useLiveKitRoom`
only opens a LiveKit connection while a game should be running (`wakeInfo` non-null) — the cost
control boundary from the brief. `AvatarProvider` (`avatar/AvatarProvider.ts`) selects between the
default `LocalLoopProvider` (CSS/canvas treatment of two static portrait images, audio-level mouth
overlay) and a documented `VendorAvatarProvider` stub for a real LiveKit avatar-plugin vendor.
`useConnectivityFallback` plays a canned line when the orchestrator or LiveKit connection drops
mid-game.

### `staff/` — the tablet dashboard

A second Vite+React+TS SPA, passcode-gated (`POST /auth/staff/verify`, boolean remembered in
`sessionStorage`). Recovers "what game is running" via `GET /sessions/current` on load, then polls
`GET /sessions/{id}` every 3s for live status, nudged to refetch immediately by WebSocket events
(`session_started`/`session_ended`/`all_solved`). Every control (mute, send hint, mark solved, end,
reset) is a direct call to the same orchestrator endpoints the agent and room-controller use —
there is no separate staff-only code path with different rules.

### `firmware/` — ESP32 + HLK-LD2410 (ESPHome)

Publishes directly to `holmes/presence` and `holmes/button` via explicit `mqtt.publish` actions
(not ESPHome's auto-generated per-entity topics), so the orchestrator's topic names stay stable
regardless of how entities get renamed on the device. See
[`docs/hardware-install.md`](hardware-install.md).

## Data flow: a full game, start to finish

1. Staff checks a team in (`staff/` → `POST /sessions`): a `SessionState` is created with
   `started_at = None` — the clock hasn't started.
2. The team walks in; the LD2410 reports continuous presence for the configured debounce window →
   `orchestrator/mqtt.py`'s `PresenceDebouncer` confirms it → `wake.py::wake_pending_session` runs:
   starts the game (`started_at` set), creates the LiveKit room with the agent's dispatch attached,
   mints a kiosk token, and pushes `{"type": "wake", ...}` to the kiosk over WebSocket.
3. The kiosk connects to the LiveKit room with that token; the agent (already dispatched) joins the
   same room, fetches `public_context`, and greets the team.
4. A player asks for help. Holmes offers a riddle first (persona rule), then calls `give_hint` if
   they're still stuck — a thin HTTP call to `POST /sessions/{id}/puzzles/{id}/hint`, which is the
   only place tier text is ever released, one tier at a time, rate-limited.
5. Staff (or a room-controller device) marks a puzzle solved via the dashboard — the LLM has no
   path to this call. When the last puzzle is solved, the orchestrator pushes a `"triumphant"`
   emotion to the kiosk and an `"all_solved"` event to staff.
6. Staff ends the game; the orchestrator pushes `{"type": "sleep"}` to the kiosk, which returns to
   its dormant state after a brief fade.

Every step above except the two LiveKit-dependent ones (3 and the agent's own speech) is exercised,
with assertions, by `scripts/smoke_test.py` with zero hardware and zero API keys.
