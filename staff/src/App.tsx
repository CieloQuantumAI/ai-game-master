import { useEffect, useState } from "react";
import { api } from "./api";
import { CheckInForm } from "./CheckInForm";
import { useSessionStatus } from "./hooks/useSessionStatus";
import { useStaffAuth } from "./hooks/useStaffAuth";
import { useStaffSocket } from "./hooks/useStaffSocket";
import { LiveStatus } from "./LiveStatus";
import { PasscodeGate } from "./PasscodeGate";

const WS_URL = import.meta.env.VITE_ORCHESTRATOR_WS_URL ?? "ws://localhost:8000/ws/staff";
const ALERT_AUTO_DISMISS_MS = 30000;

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
  const [alertMessage, setAlertMessage] = useState<string | null>(null);

  const { connected: wsConnected, lastMessage } = useStaffSocket(WS_URL);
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

  // Connectivity alerts from the kiosk/agent (e.g. "lost the LiveKit room"),
  // relayed through the orchestrator -- auto-dismisses so an old alert
  // doesn't sit on screen forever after the problem resolves itself.
  useEffect(() => {
    if (lastMessage?.type !== "connectivity_alert") return;
    setAlertMessage(`${lastMessage.source === "kiosk" ? "Kiosk" : "Holmes"}: ${lastMessage.message}`);
    const timer = setTimeout(() => setAlertMessage(null), ALERT_AUTO_DISMISS_MS);
    return () => clearTimeout(timer);
  }, [lastMessage]);

  const banner = !wsConnected ? (
    <ConnectivityBanner text="Cannot reach the orchestrator. Checking game state will not work until it reconnects." />
  ) : alertMessage ? (
    <ConnectivityBanner text={alertMessage} onDismiss={() => setAlertMessage(null)} />
  ) : null;

  if (loadingCurrent) {
    return (
      <>
        {banner}
        <p style={{ fontFamily: "system-ui, sans-serif", padding: "2rem" }}>Loading…</p>
      </>
    );
  }

  if (!sessionId || !status) {
    return (
      <>
        {banner}
        <CheckInForm onCheckedIn={setSessionId} />
      </>
    );
  }

  if (status.ended) {
    return (
      <>
        {banner}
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
      </>
    );
  }

  return (
    <>
      {banner}
      <LiveStatus
        status={status}
        onRefetch={refetch}
        onResetDone={setSessionId}
        onEndDone={refetch}
        transcriptsEnabled={transcriptsEnabled}
      />
    </>
  );
}

function ConnectivityBanner({ text, onDismiss }: { text: string; onDismiss?: () => void }) {
  return (
    <div
      style={{
        background: "#b4231b",
        color: "white",
        padding: "0.6rem 1rem",
        fontFamily: "system-ui, sans-serif",
        fontSize: "0.95rem",
        display: "flex",
        alignItems: "center",
        justifyContent: "space-between",
      }}
    >
      <span>⚠ {text}</span>
      {onDismiss && (
        <button
          onClick={onDismiss}
          style={{ background: "none", border: "none", color: "white", cursor: "pointer", fontWeight: 700 }}
        >
          ✕
        </button>
      )}
    </div>
  );
}
