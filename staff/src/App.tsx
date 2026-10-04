import { useEffect, useState } from "react";
import { api } from "./api";
import { CheckInForm } from "./CheckInForm";
import { useSessionStatus } from "./hooks/useSessionStatus";
import { useStaffAuth } from "./hooks/useStaffAuth";
import { useStaffSocket } from "./hooks/useStaffSocket";
import { LiveStatus } from "./LiveStatus";
import { PasscodeGate } from "./PasscodeGate";

const WS_URL = import.meta.env.VITE_ORCHESTRATOR_WS_URL ?? "ws://localhost:8000/ws/staff";

export default function App() {
  const { authed, error, checking, submitPasscode } = useStaffAuth();

  if (!authed) {
    return <PasscodeGate error={error} checking={checking} onSubmit={submitPasscode} />;
  }

  return <Dashboard />;
}

function Dashboard() {
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [loadingCurrent, setLoadingCurrent] = useState(true);
  const [transcriptsEnabled, setTranscriptsEnabled] = useState(false);

  const { lastMessage } = useStaffSocket(WS_URL);
  const { status, refetch } = useSessionStatus(sessionId, lastMessage);

  // Recover "what game is running" on load / after a page reload.
  useEffect(() => {
    api
      .getCurrentSessionId()
      .then(setSessionId)
      .finally(() => setLoadingCurrent(false));
    api
      .getConfig()
      .then((c) => setTranscriptsEnabled(c.transcripts_enabled))
      .catch(() => {});
  }, []);

  if (loadingCurrent) {
    return <p style={{ fontFamily: "system-ui, sans-serif", padding: "2rem" }}>Loading…</p>;
  }

  if (!sessionId || !status) {
    return <CheckInForm onCheckedIn={setSessionId} />;
  }

  if (status.ended) {
    return (
      <div style={{ maxWidth: 480, margin: "3rem auto", fontFamily: "system-ui, sans-serif" }}>
        <h1>Game ended</h1>
        <p>
          {status.team_name}&apos;s game in {status.room_title} has ended.
        </p>
        <button
          onClick={() => setSessionId(null)}
          style={{
            fontSize: "1.1rem",
            padding: "0.75rem 1.25rem",
            borderRadius: 8,
            border: "none",
            background: "#2d6a4f",
            color: "white",
            fontWeight: 600,
            cursor: "pointer",
          }}
        >
          Check in the next team
        </button>
      </div>
    );
  }

  return (
    <LiveStatus
      status={status}
      onRefetch={refetch}
      onResetDone={setSessionId}
      onEndDone={refetch}
      transcriptsEnabled={transcriptsEnabled}
    />
  );
}
