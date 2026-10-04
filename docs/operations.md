# Operations

Day-to-day running of a deployed Holmes installation: starting up, what staff do between games,
and troubleshooting. For the initial physical install, see
[`docs/hardware-install.md`](hardware-install.md).

## Installing the services to run on boot

Once you've got the mini PC set up with the repo cloned to `/opt/holmes` (adjust paths in the unit
files below if you install elsewhere) and `uv sync --all-extras` run:

```sh
sudo cp scripts/systemd/holmes-orchestrator.service /etc/systemd/system/
sudo cp scripts/systemd/holmes-agent.service /etc/systemd/system/
sudo cp scripts/systemd/holmes-kiosk-server.service /etc/systemd/system/
sudo cp scripts/systemd/holmes-staff-server.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now holmes-orchestrator holmes-agent holmes-kiosk-server holmes-staff-server
```

Edit each `.service` file's `User=`/`WorkingDirectory=`/`ExecStart=` paths first if your install
location or username differs from the placeholders (`holmes` / `/opt/holmes`) — see the comments
in each file. The kiosk's Chromium browser itself is **not** a systemd service; it's a desktop
autostart entry (`scripts/holmes-kiosk-autostart.desktop`) — see
[`docs/hardware-install.md`](hardware-install.md#kiosk-display-setup).

All four services have `Restart=on-failure`, so a crash restarts them automatically; a
`StartLimitBurst` stops it from crash-looping forever if something's fundamentally broken (see
[troubleshooting](#troubleshooting) below for what to check in that case).

If you're running Mosquitto natively (not via `docker-compose.yml`), install it per your OS's
package manager and make sure it's enabled before `holmes-orchestrator` (the unit file already
lists `After=mosquitto.service`).

## Daily start-up

If everything's installed as systemd services, there's nothing to manually start — the mini PC
booting is the start-up procedure. Each morning (or at the start of a shift), a quick check:

1. **Check `/health`** from the staff tablet or mini PC: `curl http://localhost:8000/health` (or
   just watch for the staff dashboard's connectivity banner — it shows red if the orchestrator is
   unreachable). A healthy response looks like:
   ```json
   {"status": "ok", "mqtt_enabled": true, "livekit_configured": true}
   ```
   If `livekit_configured` is `false`, presence won't be able to wake Holmes at all — see
   troubleshooting below.
2. **Confirm the kiosk is up and dormant** — walk past the sensor briefly (or check the display
   directly) to confirm it's showing the dark, breathing portrait, not a browser error page.
3. **Open the staff dashboard**, enter the passcode, and confirm it loads (shows either a check-in
   form or a "no game running" state, not a connectivity banner).

## Between games

1. Staff checks in the next team via the dashboard (team name, size, occasion, names).
2. The team walks in; presence wakes Holmes automatically. If the sensor isn't installed/tuned yet,
   or for a manual override, staff can press **"Start now"** on the dashboard instead.
3. During the game: the dashboard shows live hint-tier progress per puzzle, the countdown timer,
   and lets staff mute Holmes (a human game master can always fully take over — see
   `agent/agent.py::_mute_watch_loop`), send a hint for any puzzle directly, or mark a puzzle
   solved from a physical confirmation (a prop sensor, or just staff watching).
4. At the end: **"End game"** stops the session. **"Reset room"** instead starts an entirely fresh
   session for the same team (new timer, hint ladder reset) if they want to replay, or ends the
   current booking and readies the room for the next one.

## Troubleshooting

### Staff dashboard shows a red "cannot reach the orchestrator" banner

The orchestrator process is down, crashed, or the network between the tablet and the mini PC is
broken.
- `systemctl status holmes-orchestrator` — is it running?
- `journalctl -u holmes-orchestrator -n 100 --no-pager` — what's in the log?
- Confirm the tablet can reach the mini PC at all (same Wi-Fi network, correct IP in
  `staff/.env.local`'s `VITE_ORCHESTRATOR_HTTP_URL`).

### Kiosk never wakes when a team walks in

1. Check `/health`'s `livekit_configured` — if `false`, presence detection works but *waking*
   (which requires creating a LiveKit room) fails with a clean 503; fix your `.env.local`'s
   `LIVEKIT_URL`/`LIVEKIT_API_KEY`/`LIVEKIT_API_SECRET` first.
2. Check `mqtt_enabled` — if `false` in production, the orchestrator isn't listening for the
   sensor's MQTT messages at all. Set `MQTT_ENABLED=true` in `.env.local`.
3. Confirm the sensor is actually publishing: `mosquitto_sub -h <mini-pc-ip> -t 'holmes/#' -v` and
   walk through the detection zone. Nothing arriving means a firmware/wiring/Wi-Fi problem — see
   [`docs/hardware-install.md`](hardware-install.md).
4. Confirm a team is actually checked in — presence firing with nobody checked in is a deliberate
   no-op (logged, not an error); see `orchestrator/wake.py`.
5. As a manual workaround for any of the above, staff can press **"Start now"** on the dashboard.

### Holmes doesn't respond, or responds very slowly

- Check `holmes-agent`'s logs: `journalctl -u holmes-agent -n 100 --no-pager`.
- Confirm your STT/LLM/TTS provider(s) are configured and not rate-limiting/erroring — check
  whichever provider's dashboard (LiveKit Cloud inference usage, or your direct plugin provider's
  console if `HOLMES_TTS_MODE=plugin`).
- A sudden silence mid-game may be the mute button — check the dashboard's mute toggle.
- Check the kiosk's own connectivity: if the kiosk lost its LiveKit connection, it plays a canned
  fallback line and posts a connectivity alert staff should see as a banner.

### Audio is garbled, echoing, or Holmes seems to hear himself

Almost always a physical placement issue — see
[Microphone and speaker placement](hardware-install.md#microphone-and-speaker-placement). Confirm
`HOLMES_NOISE_CANCELLATION=bvc` is set (the default) in `.env.local`.

### Staff can't log into the dashboard

Confirm they're using the current `STAFF_PASSCODE` from `.env.local` — if it was ever changed,
remember the dashboard's `sessionStorage` cache of "already authed" only persists per-browser-tab,
so a passcode change requires everyone to re-enter it once.

### Transcript/retention questions

Transcripts are off by default (`TRANSCRIPTS_ENABLED=false`). If enabled, a background job purges
lines older than `TRANSCRIPT_RETENTION_DAYS` automatically (hourly, plus once on orchestrator
startup) — see `orchestrator/app.py::_transcript_purge_loop`. No raw audio is ever stored in any
configuration.

### Something's crash-looping

`systemctl status holmes-<service>` shows "start-limit-hit" if a service failed too many times too
fast (see `StartLimitBurst`/`StartLimitIntervalSec` in the unit file). Fix the underlying issue
(check the logs), then `sudo systemctl reset-failed holmes-<service>` and
`sudo systemctl start holmes-<service>` to try again.

## Logs

| Service | Log command |
|---|---|
| Orchestrator | `journalctl -u holmes-orchestrator -f` |
| Agent | `journalctl -u holmes-agent -f` |
| Kiosk static server | `journalctl -u holmes-kiosk-server -f` |
| Staff static server | `journalctl -u holmes-staff-server -f` |
| Kiosk browser (Chromium) | Check `~/.config/holmes-kiosk-chromium-profile/` or run `scripts/kiosk-launch.sh` manually in a terminal to see stdout/stderr directly |
| ESP32 presence sensor | `esphome logs firmware/presence.yaml` (over the network once it's on Wi-Fi) |
