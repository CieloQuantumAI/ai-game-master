# Room authoring

Room content is a single JSON file in `rooms/`, validated against `rooms/schema.json`. This doc
walks through writing one, using the included `rooms/manor.json` (*The Blackwood Manor Affair*) as
the running example.

## The golden rule

**Nothing you put in `public_description` may reveal a solution or hint at it.** Everything in
`public_description` is sent to the LLM as part of its prompt at the start of every session — it's
how Holmes knows a puzzle exists and what it looks like. Tier text is different: it's only ever
sent to the LLM at the exact moment a tier is unlocked (by a player asking, staff pressing "send
hint," or an automatic nudge), never before. Writing a `public_description` that gives away the
answer defeats the whole point of the hint ladder — treat it as "what a player sees when they walk
up to the puzzle," not "what the puzzle is about."

## File structure

Create `rooms/<your_room_id>.json`. The filename (minus `.json`) **must** match the `room_id`
field inside it.

```json
{
  "room_id": "your_room_id",
  "title": "Display Name For Staff",
  "synopsis": "One paragraph of flavor/premise. Shown to the LLM as scene-setting context.",
  "duration_min": 45,
  "min_seconds_between_hints": 45,
  "nudge_after_seconds": 180,
  "intro_remarks": ["a detail Holmes might mention while greeting the team"],
  "puzzles": [ /* ... see below ... */ ]
}
```

| Field | Required | Notes |
|---|---|---|
| `room_id` | yes | `^[a-z0-9_-]+$`, must match the filename |
| `title` | yes | Shown on the staff dashboard and spoken by Holmes |
| `synopsis` | no | Flavor text, safe for the LLM |
| `duration_min` | yes | Game length; the countdown timer starts at wake, not check-in |
| `min_seconds_between_hints` | no (default 45) | Room-wide hint cooldown; puzzles can override |
| `nudge_after_seconds` | no (default 180) | Room-wide idle time before an unprompted tier-1 nudge; puzzles can override |
| `intro_remarks` | no | A pool of flavor lines Holmes may draw on while greeting — not hints |
| `puzzles` | yes | At least one — see below |

## Puzzles and the hint ladder

Each puzzle is:

```json
{
  "id": "scorched_letter",
  "order": 1,
  "public_description": "A letter on the writing desk has been partly burned. The surviving fragment is covered in a neat row of numbers rather than words.",
  "tiers": [
    { "text": "A gentle nudge that doesn't give anything away." },
    { "text": "A more direct hint, pointing at the mechanism." },
    { "text": "The fullest hint -- may state the answer outright.", "is_solution": true }
  ]
}
```

| Field | Required | Notes |
|---|---|---|
| `id` | yes | `^[a-z0-9_-]+$`, unique within the room. This is the only identifier ever exposed to the LLM, and what staff use in dashboard API calls. |
| `order` | no | Display order on the staff dashboard; doesn't gate solve order |
| `public_description` | yes | See the golden rule above |
| `min_seconds_between_hints` | no | Overrides the room default for this puzzle |
| `nudge_after_seconds` | no | Overrides the room default for this puzzle |
| `tiers` | yes | 1–6 tiers, ordered subtlest → most direct |

Each tier is `{"text": "...", "is_solution": false}` (the `is_solution` flag defaults to `false`;
set it `true` on the final tier if it states the answer outright — this doesn't change any
behavior today, but makes the intent explicit for anyone reading the file, and staff tools may
surface it distinctly in the future).

### How the ladder actually plays out

1. A player is stuck and asks Holmes for help, or stays quiet long enough to trigger a nudge.
2. Holmes offers an in-character riddle or question of his own first (a persona rule, not
   something the room file controls) — he doesn't call for a hint on the very first ask.
3. If they're still stuck, Holmes calls `give_hint(puzzle_id)`. The orchestrator checks: is the
   puzzle already solved? Are all tiers already exhausted? Has `min_seconds_between_hints` elapsed
   since the last hint for *this puzzle*? If all clear, it releases the *next* tier's text — never
   more than one tier at a time, and never a tier out of order.
4. Staff can also press "send hint now" on the dashboard for the same puzzle — it goes through the
   exact same ladder, same rate limit, same tier order. There's no staff-only bypass.
5. A puzzle only gets marked `solved` via the staff dashboard or a room-controller API call
   (`POST /sessions/{id}/puzzles/{id}/solved`) — never by the LLM deciding players got it right.

### Tuning the ladder for a specific puzzle

A fiendish puzzle might want a longer cooldown so Holmes doesn't hand out hints too readily:

```json
{ "id": "desk_drawer", "min_seconds_between_hints": 90, "nudge_after_seconds": 300, ... }
```

A puzzle meant to be solved almost immediately (an intro/tutorial puzzle) might want a short
cooldown so a stuck team doesn't wait long:

```json
{ "id": "front_door", "min_seconds_between_hints": 20, "nudge_after_seconds": 60, ... }
```

## Writing good tiers

- **Tier 1** should be a nudge, not an instruction — something that makes a sharp player go "oh!"
  without telling them exactly what to do. Holmes will usually deliver it alongside his own
  in-character riddle, so it doesn't need to *also* be cute — just useful.
- **Middle tiers** can get progressively more direct — naming the mechanism, pointing at the right
  object, narrowing down a search area.
- **The last tier** is your safety net for a team that's genuinely stuck with time running out. It's
  fine for this one to just state the answer. Don't be precious about "ruining" it — a team that's
  reached tier 3+ is not having a good time anymore, and getting them unstuck beats a technically
  pure puzzle design.
- Write tiers as text Holmes will *say*, in his voice — he speaks them close to verbatim (see
  `agent/persona.md`), so avoid things that read fine on paper but sound stilted aloud (long lists,
  parenthetical asides, anything you wouldn't say in conversation).

## Validating your room

```sh
uv run python scripts/validate_rooms.py
```

This checks every file in `rooms/` against the schema, confirms `room_id` matches the filename,
and checks for duplicate puzzle IDs within a room. It's also the first step of CI
(`.github/workflows/ci.yml`) — a broken room file fails the build.

## Testing your room content for leakage

`orchestrator/tests/test_leakage.py` runs the actual leakage checks (no hint/solution text ever
appears in `public_context`, tiers release in order, nothing leaks across puzzles) against
whatever rooms exist in `rooms/` — add your new room and run `uv run pytest` to get the same
guarantees for free, no extra test-writing needed on your part.

## Trying it out

```sh
uv run uvicorn orchestrator.app:app --reload   # terminal 1
uv run python -m agent.agent dev                # terminal 2
cd kiosk && npm run dev                         # terminal 3
cd staff && npm run dev                         # terminal 4
```

Check in a team against your new `room_id` from the staff dashboard, then
`uv run python scripts/simulate_presence.py --direct` to wake Holmes and try your puzzles for real.
