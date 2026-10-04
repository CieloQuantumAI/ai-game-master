import { useEffect, useState } from "react";
import { api } from "./api";
import type { SessionStatus } from "./types";

interface Props {
  status: SessionStatus;
  onRefetch: () => void;
  onResetDone: (newSessionId: string) => void;
  onEndDone: () => void;
  transcriptsEnabled: boolean;
}

function formatSeconds(totalSeconds: number): string {
  const clamped = Math.max(0, Math.round(totalSeconds));
  const minutes = Math.floor(clamped / 60);
  const seconds = clamped % 60;
  return `${minutes}:${seconds.toString().padStart(2, "0")}`;
}

export function LiveStatus({ status, onRefetch, onResetDone, onEndDone, transcriptsEnabled }: Props) {
  // Ticks the displayed countdown smoothly between 3s polls, resyncing to the
  // server's figure every time a fresh `status` arrives.
  const [displaySeconds, setDisplaySeconds] = useState(status.time_remaining_seconds);
  useEffect(() => {
    setDisplaySeconds(status.time_remaining_seconds);
  }, [status.time_remaining_seconds]);
  useEffect(() => {
    if (status.ended || !status.started) return;
    const id = setInterval(() => setDisplaySeconds((s) => Math.max(0, s - 1)), 1000);
    return () => clearInterval(id);
  }, [status.ended, status.started]);

  const [busyPuzzle, setBusyPuzzle] = useState<string | null>(null);
  const [hintMessage, setHintMessage] = useState<string | null>(null);

  async function handleSendHint(puzzleId: string) {
    setBusyPuzzle(puzzleId);
    setHintMessage(null);
    try {
      const result = await api.sendHint(status.session_id, puzzleId);
      setHintMessage(
        result.ok
          ? `Tier ${result.tier} hint delivered.`
          : `Not sent: ${result.denial_reason?.replace("_", " ")}.`,
      );
      onRefetch();
    } finally {
      setBusyPuzzle(null);
    }
  }

  async function handleMarkSolved(puzzleId: string) {
    setBusyPuzzle(puzzleId);
    try {
      await api.markSolved(status.session_id, puzzleId);
      onRefetch();
    } finally {
      setBusyPuzzle(null);
    }
  }

  async function handleToggleMute() {
    await api.setMuted(status.session_id, !status.muted);
    onRefetch();
  }

  async function handleStart() {
    await api.startGame(status.session_id);
    onRefetch();
  }

  async function handleEnd() {
    if (!confirm(`End the game for ${status.team_name}?`)) return;
    await api.endSession(status.session_id);
    onEndDone();
  }

  async function handleReset() {
    if (!confirm(`Reset the room for ${status.team_name}? This restarts their timer from zero.`)) return;
    const newStatus = await api.resetSession(status.session_id);
    onResetDone(newStatus.session_id);
  }

  return (
    <div style={{ maxWidth: 720, margin: "2rem auto", fontFamily: "system-ui, sans-serif" }}>
      <header style={{ marginBottom: "1.5rem" }}>
        <h1 style={{ marginBottom: 0 }}>{status.room_title}</h1>
        <p style={{ color: "#555", marginTop: 4 }}>
          {status.team_name} &middot; {status.group_size} players
          {status.occasion ? ` · ${status.occasion}` : ""}
          {status.player_names.length > 0 ? ` · ${status.player_names.join(", ")}` : ""}
        </p>
      </header>

      <section style={panelStyle}>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
          <div>
            <div style={{ fontSize: "2.5rem", fontWeight: 700, fontVariantNumeric: "tabular-nums" }}>
              {formatSeconds(displaySeconds)}
            </div>
            <div style={{ color: "#777" }}>
              {status.ended ? "Game ended" : status.started ? "In progress" : "Waiting for team to enter"}
            </div>
          </div>
          <div style={{ display: "flex", gap: "0.5rem" }}>
            {!status.started && !status.ended && (
              <button onClick={handleStart} style={buttonStyle("#2d6a4f")}>
                Start now
              </button>
            )}
            <button
              onClick={handleToggleMute}
              disabled={status.ended}
              style={buttonStyle(status.muted ? "#b4231b" : "#555", status.ended)}
            >
              {status.muted ? "Unmute Holmes" : "Mute Holmes"}
            </button>
          </div>
        </div>
      </section>

      <section style={panelStyle}>
        <h2 style={{ marginTop: 0 }}>Puzzles</h2>
        {hintMessage && <p style={{ color: "#555" }}>{hintMessage}</p>}
        <table style={{ width: "100%", borderCollapse: "collapse" }}>
          <thead>
            <tr style={{ textAlign: "left", borderBottom: "1px solid #ddd" }}>
              <th style={thStyle}>Puzzle</th>
              <th style={thStyle}>Hints used</th>
              <th style={thStyle}>Solved</th>
              <th style={thStyle}></th>
            </tr>
          </thead>
          <tbody>
            {status.puzzles.map((p) => (
              <tr key={p.id} style={{ borderBottom: "1px solid #eee" }}>
                <td style={tdStyle}>
                  <strong>{p.id}</strong>
                  <div style={{ color: "#777", fontSize: "0.85rem" }}>{p.public_description}</div>
                </td>
                <td style={tdStyle}>
                  {p.tier_unlocked} / {p.tiers_total}
                </td>
                <td style={tdStyle}>{p.solved ? "✅" : ""}</td>
                <td style={{ ...tdStyle, whiteSpace: "nowrap" }}>
                  {(() => {
                    const hintDisabled =
                      p.solved || p.tier_unlocked >= p.tiers_total || busyPuzzle === p.id || status.ended;
                    const solvedDisabled = p.solved || busyPuzzle === p.id || status.ended;
                    return (
                      <>
                        <button
                          onClick={() => handleSendHint(p.id)}
                          disabled={hintDisabled}
                          style={buttonStyle("#355c7d", hintDisabled)}
                        >
                          Send hint
                        </button>{" "}
                        <button
                          onClick={() => handleMarkSolved(p.id)}
                          disabled={solvedDisabled}
                          style={buttonStyle("#2d6a4f", solvedDisabled)}
                        >
                          Mark solved
                        </button>
                      </>
                    );
                  })()}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      {transcriptsEnabled && <Transcript sessionId={status.session_id} />}

      <section style={{ ...panelStyle, display: "flex", gap: "0.5rem" }}>
        <button onClick={handleEnd} disabled={status.ended} style={buttonStyle("#b4231b", status.ended)}>
          End game
        </button>
        <button onClick={handleReset} style={buttonStyle("#8a5a00")}>
          Reset room
        </button>
      </section>
    </div>
  );
}

function Transcript({ sessionId }: { sessionId: string }) {
  const [lines, setLines] = useState<{ role: string; text: string }[]>([]);

  useEffect(() => {
    let cancelled = false;
    function poll() {
      api
        .getTranscript(sessionId)
        .then((data) => {
          if (!cancelled) setLines(data);
        })
        .catch(() => {});
    }
    poll();
    const id = setInterval(poll, 3000);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, [sessionId]);

  return (
    <section style={panelStyle}>
      <h2 style={{ marginTop: 0 }}>Transcript</h2>
      <div style={{ maxHeight: 240, overflowY: "auto", fontSize: "0.9rem" }}>
        {lines.length === 0 && <p style={{ color: "#999" }}>No conversation yet.</p>}
        {lines.map((line, i) => (
          <p key={i} style={{ margin: "0.25rem 0" }}>
            <strong>{line.role}:</strong> {line.text}
          </p>
        ))}
      </div>
    </section>
  );
}

const panelStyle: React.CSSProperties = {
  background: "#fafafa",
  border: "1px solid #e2e2e2",
  borderRadius: 10,
  padding: "1.25rem",
  marginBottom: "1.25rem",
};

const thStyle: React.CSSProperties = { padding: "0.4rem", fontSize: "0.85rem", color: "#777" };
const tdStyle: React.CSSProperties = { padding: "0.5rem 0.4rem", verticalAlign: "top" };

function buttonStyle(color: string, disabled = false): React.CSSProperties {
  return {
    background: color,
    color: "white",
    border: "none",
    borderRadius: 6,
    padding: "0.5rem 0.9rem",
    fontSize: "0.9rem",
    fontWeight: 600,
    cursor: disabled ? "not-allowed" : "pointer",
    opacity: disabled ? 0.4 : 1,
  };
}
