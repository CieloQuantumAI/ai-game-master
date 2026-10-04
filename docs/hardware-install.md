# Hardware install

This covers the physical build: parts, wiring the presence sensor, setting up the kiosk display,
and where to put the microphone/speakers. For flashing and tuning the sensor firmware specifically,
see the [ESPHome section](#flashing-the-esp32) below. For day-to-day operation once everything's
installed, see [`docs/operations.md`](operations.md).

## Parts list

| Part | Notes |
|---|---|
| Mini PC | Fanless preferred (quiet room). Needs to run the orchestrator, agent, and a Chromium kiosk browser simultaneously — a modest modern mini PC (4+ cores, 8GB+ RAM) is comfortable; the voice pipeline's actual inference runs in the cloud, not locally. |
| Portrait-orientation display | Sized to fit your frame/wall space. A TV or monitor with HDMI input, rotated to portrait either physically or via OS display settings. |
| Speakers | Small powered speakers, ideally mounted near the display, not next to the microphone (see [placement](#microphone-and-speaker-placement)). |
| USB microphone | A conference-style or small array mic with reasonable room pickup. Avoid a cheap mic with heavy self-noise — background voice cancellation (BVC, see `agent/providers.py`) helps a lot but can't fix a bad mic. |
| ESP32 dev board | Any ESP32-WROOM-32-class board with enough free GPIOs for UART + button. |
| HLK-LD2410 module | mmWave presence/motion sensor. Check your specific module's datasheet for supply voltage (commonly 3.3–5V depending on variant) before wiring power. |
| Momentary push button | Optional, for a physical "ask Holmes" button. |
| Jumper wires / perfboard | For ESP32 ↔ LD2410 ↔ button wiring. |
| 5V USB power supply | For the ESP32 (and LD2410, if your module shares the 5V rail). |
| Picture frame | To house the display — the portraits in `assets/portraits/` already have a painted gold frame baked in and are shown full-bleed by default (see `DECISIONS.md`), so a plain-bezel display works fine; a real ornate frame is a nice upgrade, not a requirement. |

## Wiring the presence sensor

The HLK-LD2410 talks to the ESP32 over UART at **256000 baud** — this is fixed by the sensor
firmware and can't be changed on the ESP32 side (`firmware/presence.yaml` sets
`parity: NONE, stop_bits: 1` to match; if these don't match exactly, the UART link will not sync).

| ESP32 pin | Connects to | Notes |
|---|---|---|
| GPIO17 (TX) | LD2410 RX | Crossed — ESP32 transmits into the sensor's receive pin |
| GPIO16 (RX) | LD2410 TX | Crossed — ESP32 receives from the sensor's transmit pin |
| 5V (or 3.3V, per your module) | LD2410 VCC | Check your module's datasheet |
| GND | LD2410 GND | Common ground |

If you wire the optional physical button:

| ESP32 pin | Connects to | Notes |
|---|---|---|
| GPIO4 | One leg of the button | Other leg to GND; firmware uses the internal pull-up and treats a press as active-low |

Use hardware UART pins (not arbitrary GPIOs software-serial'd) — 256000 baud is fast enough that
software serial is unreliable. Most ESP32 dev boards expose UART2 on GPIO16/17 by default, which
is why `firmware/presence.yaml` uses them; adjust the `tx_pin`/`rx_pin` in that file if your board
needs different pins, and keep the baud/parity/stop-bits settings unchanged.

## Flashing the ESP32

1. Install [ESPHome](https://esphome.io/) (`pip install esphome`, or `uv tool install esphome` if
   you'd rather keep it isolated the way this project's own tooling does).
2. Copy `firmware/secrets.yaml.example` to `firmware/secrets.yaml` and fill in your Wi-Fi
   credentials, a generated API encryption key, a generated OTA encryption key, and your mini PC's
   address as `mqtt_broker_host`:
   ```sh
   python -c "import secrets,base64; print(base64.b64encode(secrets.token_bytes(32)).decode())"
   ```
   (run twice, once for `api_encryption_key` and once for `ota_encryption_key`)
3. Validate the config compiles: `esphome config firmware/presence.yaml`
4. Connect the ESP32 via USB and flash it: `esphome run firmware/presence.yaml` (select the USB
   port when prompted). Subsequent updates can go over-the-air once it's on Wi-Fi.
5. Confirm it's publishing: subscribe to `holmes/presence` and `holmes/button` on your broker (e.g.
   `mosquitto_sub -h <mini-pc-ip> -t 'holmes/#' -v`) and watch for `ON`/`OFF` as you walk through
   the detection zone or press the button.

### Tuning detection zones and timeout

`firmware/presence.yaml` exposes several ESPHome entities (visible via the ESPHome web server,
`esphome logs`, or Home Assistant if you use it) for tuning without re-flashing:

- **Timeout** — seconds of no detection before `has_target` drops to OFF. The orchestrator's own
  `PRESENCE_DEBOUNCE_SECONDS` (`.env.local`) then requires *continuous* presence for that many
  seconds before actually waking Holmes — the two settings work together: the sensor's timeout
  controls how quickly it reports "gone," while the orchestrator's debounce controls how long
  presence must hold before it's treated as "really here," filtering out someone just walking past.
- **Max move/still distance gate** — how far out the sensor pays attention. Start conservative
  (shorter range) and extend if you're missing people at the back of the room.
- **Gate 0–8 move/still thresholds** — per-zone sensitivity (the sensor divides its range into
  roughly 0.75m gates). Higher threshold = less sensitive for that zone. Turn on **engineering
  mode** (a switch entity) temporarily to see live per-gate energy readings while you walk the
  room, then set thresholds just above the "empty room" noise floor for each gate.
- Watch the **moving/still distance** sensors while standing in different parts of the room to
  sanity-check real-world range before finalizing thresholds.

Re-tune after the room's set dressing is finalized — furniture and large props can affect
reflections.

## Kiosk display setup

1. On the mini PC, install a lightweight desktop environment and Chromium if not already present.
2. Build the kiosk app: `cd kiosk && npm install && npm run build` (produces `kiosk/dist/`).
3. Serve it — either `npm run preview` for a quick check, or install
   `scripts/systemd/holmes-kiosk-server.service` for a persistent static server bound to
   `localhost:4170` (see [`docs/operations.md`](operations.md) for installing systemd units).
4. Set the display to portrait orientation. If your OS can't physically rotate the output, most
   display settings panels (e.g. `xrandr --output <name> --rotate left` on X11) handle this; adjust
   for your actual panel orientation.
5. Install the kiosk browser autostart: copy `scripts/holmes-kiosk-autostart.desktop` to
   `~/.config/autostart/` for the user that auto-logs in on boot, and make sure
   `scripts/kiosk-launch.sh` is executable (`chmod +x`). It launches Chromium full-screen with
   `--autoplay-policy=no-user-gesture-required` — **this flag matters**: without it, the browser
   may block Holmes's voice from playing until a user interacts with the page, which never happens
   on a kiosk with no visible controls.
6. Disable screen blanking/sleep and any OS update popups that could interrupt the kiosk (varies by
   OS — check your distribution's power management settings).
7. Reboot and confirm the kiosk comes up full-screen, dark/dormant, with no visible browser chrome.

## Microphone and speaker placement

- **Keep the microphone away from the speakers.** Even with the agent's background voice
  cancellation (`HOLMES_NOISE_CANCELLATION=bvc`, isolates the primary speaker from room chatter)
  and the LiveKit client's own echo cancellation, physical distance and avoiding direct
  line-of-sound from speaker to mic reduces the chance of Holmes hearing — and responding to —
  his own voice.
- A ceiling-mounted or shelf-mounted mic pointed down at the room generally outperforms a mic
  stuffed right next to the screen, especially for a group spread across a room.
- Test with the group size and noise level you actually expect — a room with 6 excited kids is a
  much harder acoustic environment than a quiet two-person test, and that's exactly when BVC earns
  its keep.
- Speakers should be loud enough to be heard over group chatter but not so close to the mic (or so
  loud) that they clip/distort, which hurts both intelligibility and echo cancellation.

## What's a handoff item, not covered here

Sensor zone tuning for *your specific room* (furniture, wall materials, and room shape all affect
it), exact mic/speaker hardware selection, and physical frame/mounting fabrication are all
necessarily specific to your installation — see
[`docs/handoff-checklist.md`](handoff-checklist.md).
