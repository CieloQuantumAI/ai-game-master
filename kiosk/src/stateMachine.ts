import { useEffect, useRef, useState } from "react";
import type { AgentActivityState, Emotion, OrchestratorMessage, PortraitState } from "./types";

const WAKING_DURATION_MS = 2500;
const SLEEPING_DURATION_MS = 3000;
const EMOTION_DURATION_MS = 3000;

export interface WakeInfo {
  sessionId: string;
  roomName: string;
  livekitUrl: string;
  token: string;
  teamName: string;
}

export interface PortraitStateMachineResult {
  portraitState: PortraitState;
  wakeInfo: WakeInfo | null;
  /** True exactly when the kiosk should hold a live LiveKit connection open --
   * i.e. everything between "waking" and "sleeping" inclusive. Dormant has no
   * wakeInfo at all, so there's nothing to connect to anyway. */
  isInteracting: boolean;
}

type Lifecycle = "dormant" | "waking" | "awake" | "sleeping";

/**
 * Combines three independent signals from the orchestrator into one
 * PortraitState for the avatar to render:
 *   - lifecycle (dormant/waking/awake/sleeping), driven by wake/sleep messages
 *   - agent activity (idle/listening/thinking/speaking), relayed from the
 *     agent's own AgentSession state
 *   - a transient emotion overlay (amused/impatient/triumphant) that preempts
 *     the agent activity for a few seconds after a real game event, then
 *     reverts automatically
 *
 * This is plain client-side state, not persisted -- a kiosk page reload mid-
 * game simply starts back at "dormant" until the next orchestrator message
 * arrives (the orchestrator doesn't replay history on connect). That's an
 * acceptable gap for a prototype; see docs/handoff-checklist.md.
 */
export function usePortraitStateMachine(
  lastMessage: OrchestratorMessage | null,
): PortraitStateMachineResult {
  const [lifecycle, setLifecycle] = useState<Lifecycle>("dormant");
  const [agentActivity, setAgentActivity] = useState<AgentActivityState>("idle");
  const [emotion, setEmotion] = useState<Emotion | null>(null);
  const [wakeInfo, setWakeInfo] = useState<WakeInfo | null>(null);

  const wakingTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const sleepingTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const emotionTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    if (lastMessage === null) return;

    switch (lastMessage.type) {
      case "wake": {
        setWakeInfo({
          sessionId: lastMessage.session_id,
          roomName: lastMessage.room_name,
          livekitUrl: lastMessage.livekit_url,
          token: lastMessage.token,
          teamName: lastMessage.team_name,
        });
        setAgentActivity("idle");
        setEmotion(null);
        setLifecycle("waking");
        if (wakingTimerRef.current) clearTimeout(wakingTimerRef.current);
        wakingTimerRef.current = setTimeout(() => setLifecycle("awake"), WAKING_DURATION_MS);
        break;
      }
      case "sleep": {
        setLifecycle("sleeping");
        if (sleepingTimerRef.current) clearTimeout(sleepingTimerRef.current);
        sleepingTimerRef.current = setTimeout(() => {
          setLifecycle("dormant");
          setWakeInfo(null);
        }, SLEEPING_DURATION_MS);
        break;
      }
      case "agent_state": {
        setAgentActivity(lastMessage.state);
        break;
      }
      case "emotion": {
        setEmotion(lastMessage.emotion);
        if (emotionTimerRef.current) clearTimeout(emotionTimerRef.current);
        emotionTimerRef.current = setTimeout(() => setEmotion(null), EMOTION_DURATION_MS);
        break;
      }
      case "ping":
        break;
    }
  }, [lastMessage]);

  useEffect(
    () => () => {
      if (wakingTimerRef.current) clearTimeout(wakingTimerRef.current);
      if (sleepingTimerRef.current) clearTimeout(sleepingTimerRef.current);
      if (emotionTimerRef.current) clearTimeout(emotionTimerRef.current);
    },
    [],
  );

  let portraitState: PortraitState;
  if (lifecycle === "dormant") portraitState = "dormant";
  else if (lifecycle === "waking") portraitState = "waking";
  else if (lifecycle === "sleeping") portraitState = "sleeping";
  else portraitState = emotion ?? agentActivity;

  return {
    portraitState,
    wakeInfo,
    isInteracting: lifecycle === "waking" || lifecycle === "awake" || lifecycle === "sleeping",
  };
}
