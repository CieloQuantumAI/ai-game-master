#!/usr/bin/env bash
# Launches Chromium full-screen against the kiosk web app, with flags tuned
# for an unattended kiosk display. Needs a running X11/Wayland session, so this
# is meant to be started by desktop autostart (see
# ~/.config/autostart/holmes-kiosk.desktop, installed per
# docs/hardware-install.md) rather than a system-level systemd unit, which
# generally has no display to attach to.
set -euo pipefail

KIOSK_URL="${KIOSK_URL:-http://localhost:4170}"
PROFILE_DIR="${HOME}/.config/holmes-kiosk-chromium-profile"

exec chromium-browser \
  --kiosk \
  --noerrdialogs \
  --disable-infobars \
  --disable-session-crashed-bubble \
  --disable-translate \
  --no-first-run \
  --check-for-update-interval=31536000 \
  --autoplay-policy=no-user-gesture-required \
  --user-data-dir="${PROFILE_DIR}" \
  "${KIOSK_URL}"
