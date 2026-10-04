import { useMemo } from "react";
import { getAvatarProvider } from "./avatar/AvatarProvider";
import { useConnectivityFallback } from "./hooks/useConnectivityFallback";
import { useLiveKitRoom } from "./hooks/useLiveKitRoom";
import { useOrchestratorSocket } from "./hooks/useOrchestratorSocket";
import { usePortraitStateMachine } from "./stateMachine";

const ORCHESTRATOR_WS_URL =
  import.meta.env.VITE_ORCHESTRATOR_WS_URL ?? "ws://localhost:8000/ws/kiosk";

export default function App() {
  const { connected: orchestratorConnected, lastMessage } = useOrchestratorSocket(ORCHESTRATOR_WS_URL);
  const { portraitState, wakeInfo, isInteracting } = usePortraitStateMachine(lastMessage);
  const { connected: liveKitConnected, remoteAudioTrack } = useLiveKitRoom(wakeInfo);

  useConnectivityFallback(orchestratorConnected, liveKitConnected, isInteracting);

  const AvatarProvider = useMemo(() => getAvatarProvider(), []);

  return (
    <div style={{ width: "100vw", height: "100vh", background: "#000" }}>
      <AvatarProvider
        state={portraitState}
        remoteAudioTrack={remoteAudioTrack}
        isInteracting={isInteracting}
      />
    </div>
  );
}
