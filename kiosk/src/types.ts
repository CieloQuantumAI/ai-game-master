/** The portrait's full state machine. "dormant"/"waking"/"sleeping" are session
 * lifecycle states driven by the orchestrator's WebSocket; "idle"/"listening"/
 * "thinking"/"speaking" are relayed from the agent's own AgentSession state;
 * "amused"/"impatient"/"triumphant" are brief emotion overlays triggered by
 * real game events (a hint given, a hint denied, the room solved) that preempt
 * whatever base state was showing, then fall back to it. See stateMachine.ts.
 */
export type PortraitState =
  | "dormant"
  | "waking"
  | "idle"
  | "listening"
  | "thinking"
  | "speaking"
  | "amused"
  | "impatient"
  | "triumphant"
  | "sleeping";

export type AgentActivityState = "idle" | "listening" | "thinking" | "speaking";
export type Emotion = "amused" | "impatient" | "triumphant";

/** Messages pushed by the orchestrator over /ws/kiosk. */
export type OrchestratorMessage =
  | {
      type: "wake";
      session_id: string;
      room_name: string;
      livekit_url: string;
      token: string;
      team_name: string;
    }
  | { type: "sleep"; session_id: string }
  | { type: "agent_state"; state: AgentActivityState }
  | { type: "emotion"; emotion: Emotion }
  | { type: "ping" };

/** The interface every avatar renderer implements -- the default local loop
 * provider and any vendor video-avatar adapter. See avatar/AvatarProvider.ts
 * for the factory and docs/architecture.md for how to add a new vendor. */
export interface AvatarProviderProps {
  state: PortraitState;
  /** The agent's published audio track, once connected -- used by the local
   * provider to drive audio-level mouth animation, and by a vendor provider
   * to know whether Holmes is actively speaking right now. */
  remoteAudioTrack: MediaStreamTrack | null;
  /** True once the kiosk is connected to the LiveKit room for this game. A
   * vendor provider should only stream live avatar video while this is true
   * AND state === "speaking"/"listening"/etc -- never during dormant/sleeping,
   * which is the cost-control requirement from the brief. */
  isInteracting: boolean;
}
