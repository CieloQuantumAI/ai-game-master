import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { api } from "./api";

interface Props {
  onCheckedIn: (sessionId: string) => void;
}

export function CheckInForm({ onCheckedIn }: Props) {
  const [rooms, setRooms] = useState<string[]>([]);
  const [roomId, setRoomId] = useState("");
  const [teamName, setTeamName] = useState("");
  const [groupSize, setGroupSize] = useState(4);
  const [occasion, setOccasion] = useState("");
  const [playerNamesText, setPlayerNamesText] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .listRooms()
      .then((list) => {
        setRooms(list);
        if (list.length > 0) setRoomId(list[0]);
      })
      .catch(() => setError("Could not load rooms from the orchestrator."));
  }, []);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      const playerNames = playerNamesText
        .split(",")
        .map((n) => n.trim())
        .filter(Boolean);
      const status = await api.checkIn({
        room_id: roomId,
        team_name: teamName.trim(),
        group_size: groupSize,
        occasion: occasion.trim(),
        player_names: playerNames,
      });
      onCheckedIn(status.session_id);
    } catch {
      setError("Check-in failed. Confirm the orchestrator is running and try again.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div style={{ maxWidth: 480, margin: "3rem auto", fontFamily: "system-ui, sans-serif" }}>
      <h1>Check in a team</h1>
      <form onSubmit={handleSubmit} style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
        <label>
          Room
          <select value={roomId} onChange={(e) => setRoomId(e.target.value)} required style={inputStyle}>
            {rooms.map((r) => (
              <option key={r} value={r}>
                {r}
              </option>
            ))}
          </select>
        </label>

        <label>
          Team name
          <input
            value={teamName}
            onChange={(e) => setTeamName(e.target.value)}
            required
            style={inputStyle}
            placeholder="The Baskerville Birthday Crew"
          />
        </label>

        <label>
          Group size
          <input
            type="number"
            min={1}
            max={20}
            value={groupSize}
            onChange={(e) => setGroupSize(Number(e.target.value))}
            required
            style={inputStyle}
          />
        </label>

        <label>
          Occasion (optional)
          <input
            value={occasion}
            onChange={(e) => setOccasion(e.target.value)}
            style={inputStyle}
            placeholder="Priya's 10th birthday"
          />
        </label>

        <label>
          Player names (optional, comma-separated)
          <input
            value={playerNamesText}
            onChange={(e) => setPlayerNamesText(e.target.value)}
            style={inputStyle}
            placeholder="Priya, Sam, Jordan"
          />
        </label>

        {error && <p style={{ color: "#b4231b" }}>{error}</p>}

        <button type="submit" disabled={submitting || !roomId || !teamName.trim()} style={buttonStyle}>
          {submitting ? "Checking in…" : "Check in"}
        </button>
      </form>
    </div>
  );
}

const inputStyle: React.CSSProperties = {
  display: "block",
  width: "100%",
  boxSizing: "border-box",
  fontSize: "1rem",
  padding: "0.6rem",
  marginTop: "0.3rem",
  borderRadius: 6,
  border: "1px solid #ccc",
};

const buttonStyle: React.CSSProperties = {
  fontSize: "1.1rem",
  padding: "0.75rem",
  borderRadius: 8,
  border: "none",
  background: "#2d6a4f",
  color: "white",
  fontWeight: 600,
  cursor: "pointer",
};
