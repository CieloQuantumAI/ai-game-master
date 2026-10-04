import { useState } from "react";
import type { FormEvent } from "react";

interface Props {
  error: string | null;
  checking: boolean;
  onSubmit: (passcode: string) => void;
}

export function PasscodeGate({ error, checking, onSubmit }: Props) {
  const [passcode, setPasscode] = useState("");

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (passcode.trim()) onSubmit(passcode.trim());
  }

  return (
    <div style={styles.page}>
      <form onSubmit={handleSubmit} style={styles.card}>
        <h1 style={styles.title}>Holmes — Staff</h1>
        <p style={styles.subtitle}>Enter the staff passcode to continue.</p>
        <input
          type="password"
          inputMode="numeric"
          autoFocus
          value={passcode}
          onChange={(e) => setPasscode(e.target.value)}
          style={styles.input}
          placeholder="Passcode"
        />
        {error && <p style={styles.error}>{error}</p>}
        <button type="submit" disabled={checking || !passcode.trim()} style={styles.button}>
          {checking ? "Checking…" : "Unlock"}
        </button>
      </form>
    </div>
  );
}

const styles: Record<string, React.CSSProperties> = {
  page: {
    width: "100vw",
    height: "100vh",
    display: "flex",
    alignItems: "center",
    justifyContent: "center",
    background: "#15181d",
    fontFamily: "system-ui, sans-serif",
  },
  card: {
    background: "#1f232b",
    borderRadius: 16,
    padding: "2.5rem 2rem",
    width: "min(90vw, 360px)",
    boxShadow: "0 10px 40px rgba(0,0,0,0.4)",
    display: "flex",
    flexDirection: "column",
    gap: "0.75rem",
  },
  title: { color: "#f0ece2", margin: 0, fontSize: "1.5rem" },
  subtitle: { color: "#9aa0ab", margin: 0, fontSize: "0.9rem" },
  input: {
    fontSize: "1.3rem",
    padding: "0.75rem 1rem",
    borderRadius: 10,
    border: "1px solid #39404c",
    background: "#11141a",
    color: "#f0ece2",
    letterSpacing: "0.15em",
    textAlign: "center",
  },
  error: { color: "#e0796b", margin: 0, fontSize: "0.85rem" },
  button: {
    fontSize: "1.05rem",
    padding: "0.75rem 1rem",
    borderRadius: 10,
    border: "none",
    background: "#c9a24b",
    color: "#1a1a1a",
    fontWeight: 600,
    cursor: "pointer",
  },
};
