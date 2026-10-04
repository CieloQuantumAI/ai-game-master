import { useEffect, useRef } from "react";

interface FallbackManifest {
  lines: string[];
  offline_tone: string;
}

const ORCHESTRATOR_HTTP_URL = import.meta.env.VITE_ORCHESTRATOR_HTTP_URL ?? "http://localhost:8000";
/** Ignore brief blips -- a few seconds of flakiness shouldn't trigger a canned
 * line; only a sustained drop while a game is actually in progress. */
const DISCONNECT_GRACE_MS = 5000;
/** Don't nag on a loop while the problem persists. */
const REPLAY_COOLDOWN_MS = 30000;
const CHECK_INTERVAL_MS = 1000;

/**
 * The connectivity monitor from the brief: if the orchestrator WebSocket or
 * the LiveKit room drops while a game should be in progress, play a canned
 * in-character line from kiosk/public/fallback/ (falling back to an offline
 * chime if no TTS-rendered lines exist yet -- see
 * scripts/generate_fallback_audio.py) and tell the orchestrator so staff sees
 * an alert, all without blocking on anything the orchestrator itself needs to
 * be up for. The local game timer isn't touched by any of this -- it already
 * lives entirely client-side of the orchestrator's state (see
 * orchestrator/game_state.py), so a dropped connection here never pauses it.
 */
export function useConnectivityFallback(
  orchestratorConnected: boolean,
  liveKitConnected: boolean,
  isInteracting: boolean,
): void {
  const stateRef = useRef({ orchestratorConnected, liveKitConnected, isInteracting });
  stateRef.current = { orchestratorConnected, liveKitConnected, isInteracting };

  const manifestRef = useRef<FallbackManifest | null>(null);
  const disconnectedSinceRef = useRef<number | null>(null);
  const lastPlayedAtRef = useRef(0);
  const alertSentRef = useRef(false);

  useEffect(() => {
    fetch("/fallback/manifest.json")
      .then((r) => r.json())
      .then((m: FallbackManifest) => {
        manifestRef.current = m;
      })
      .catch(() => {
        // No manifest yet is fine -- playFallbackClip falls back to the
        // always-present offline tone by filename convention.
      });
  }, []);

  useEffect(() => {
    const interval = setInterval(() => {
      const { orchestratorConnected: oc, liveKitConnected: lc, isInteracting: ii } = stateRef.current;
      const problem = ii && (!oc || !lc);

      if (!problem) {
        disconnectedSinceRef.current = null;
        alertSentRef.current = false;
        return;
      }
      if (disconnectedSinceRef.current === null) disconnectedSinceRef.current = Date.now();
      if (Date.now() - disconnectedSinceRef.current < DISCONNECT_GRACE_MS) return;

      if (Date.now() - lastPlayedAtRef.current > REPLAY_COOLDOWN_MS) {
        playFallbackClip(manifestRef.current);
        lastPlayedAtRef.current = Date.now();
      }
      if (!alertSentRef.current) {
        alertSentRef.current = true;
        const reason = !oc ? "Kiosk lost its connection to the orchestrator." : "Kiosk lost its LiveKit room connection.";
        postConnectivityAlert(reason);
      }
    }, CHECK_INTERVAL_MS);
    return () => clearInterval(interval);
  }, []);
}

function playFallbackClip(manifest: FallbackManifest | null): void {
  const lines = manifest?.lines ?? [];
  const filename =
    lines.length > 0 ? lines[Math.floor(Math.random() * lines.length)] : (manifest?.offline_tone ?? "offline_tone.wav");
  const audio = new Audio(`/fallback/${filename}`);
  audio.play().catch(() => {
    // Autoplay can be blocked in some browser contexts; nothing more to do
    // from here. Kiosk Chromium should be launched with autoplay allowed
    // (see docs/hardware-install.md).
  });
}

function postConnectivityAlert(message: string): void {
  // Best-effort: if the orchestrator is the thing that's unreachable, this
  // fails silently -- staff's own dashboard independently notices that.
  fetch(`${ORCHESTRATOR_HTTP_URL}/connectivity_alert`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ source: "kiosk", message }),
  }).catch(() => {});
}
