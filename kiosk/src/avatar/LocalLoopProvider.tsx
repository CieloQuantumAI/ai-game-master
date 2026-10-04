import { useEffect, useRef, useState } from "react";
import type { AvatarProviderProps, PortraitState } from "../types";
import { useAudioLevel } from "../hooks/useAudioLevel";
import "./LocalLoopProvider.css";

/** Which of the two source stills a given state should show. Everything not
 * listed here (the common case) shows "up" -- engaged, looking at the viewer. */
const DOWN_POSE_STATES: ReadonlySet<PortraitState> = new Set(["dormant", "sleeping", "thinking"]);

const BLINK_MIN_INTERVAL_MS = 2500;
const BLINK_MAX_INTERVAL_MS = 6500;
const BLINK_DURATION_MS = 140;

/**
 * Default AvatarProvider: no vendor, no streamed video, ever. Renders the two
 * source portrait stills with CSS-driven breathing/blink/parallax/color-grade
 * treatment per state, plus a mouth-region overlay scaled by the agent's live
 * audio level while speaking. This is explicitly a placeholder -- see
 * docs/handoff-checklist.md for "real animation loops" as a handoff item;
 * swap the two JPEGs in kiosk/public/portrait/ and this component keeps working
 * unchanged as long as the new assets share the same framing.
 */
export function LocalLoopProvider({ state, remoteAudioTrack }: AvatarProviderProps) {
  const audioLevel = useAudioLevel(state === "speaking" ? remoteAudioTrack : null);
  const [blinking, setBlinking] = useState(false);
  const blinkTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    function scheduleNextBlink() {
      const delay =
        BLINK_MIN_INTERVAL_MS + Math.random() * (BLINK_MAX_INTERVAL_MS - BLINK_MIN_INTERVAL_MS);
      blinkTimerRef.current = setTimeout(() => {
        setBlinking(true);
        setTimeout(() => setBlinking(false), BLINK_DURATION_MS);
        scheduleNextBlink();
      }, delay);
    }
    scheduleNextBlink();
    return () => {
      if (blinkTimerRef.current) clearTimeout(blinkTimerRef.current);
    };
  }, []);

  const showDown = DOWN_POSE_STATES.has(state);
  // Mouth overlay scale: baseline subtle presence while speaking, modulated by
  // live audio level so it visibly reacts rather than pulsing on a timer.
  const mouthScale = state === "speaking" ? 1 + Math.min(audioLevel * 2.2, 1) * 0.35 : 1;
  const mouthOpacity = state === "speaking" ? Math.min(0.15 + audioLevel * 1.8, 0.55) : 0;

  return (
    <div className="portrait-stage" data-state={state}>
      <img
        className="portrait-layer portrait-layer--up"
        style={{ opacity: showDown ? 0 : 1 }}
        src="/portrait/eyes_up.jpg"
        alt=""
        draggable={false}
      />
      <img
        className="portrait-layer portrait-layer--down"
        style={{ opacity: showDown ? 1 : 0 }}
        src="/portrait/eyes_down.jpg"
        alt=""
        draggable={false}
      />

      <div className={`portrait-blink-overlay${blinking ? " portrait-blink-overlay--active" : ""}`} />

      <div
        className="portrait-mouth-overlay"
        style={{
          transform: `translate(-50%, 0) scale(${mouthScale})`,
          opacity: mouthOpacity,
        }}
      />

      <div className="portrait-vignette" />
    </div>
  );
}
