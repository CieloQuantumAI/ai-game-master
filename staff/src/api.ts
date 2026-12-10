import type { CheckInFields, HintResponse, SessionStatus, TranscriptLine } from "./types";

const BASE_URL = import.meta.env.VITE_ORCHESTRATOR_HTTP_URL ?? "http://localhost:8000";

class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(`${BASE_URL}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
  });
  if (!resp.ok) {
    const detail = await resp.text().catch(() => "");
    throw new ApiError(resp.status, detail || resp.statusText);
  }
  if (resp.status === 204) return undefined as T;
  return (await resp.json()) as T;
}

export const api = {
  verifyStaffPasscode: (passcode: string) =>
    request<void>("/auth/staff/verify", { method: "POST", body: JSON.stringify({ passcode }) }),

  getConfig: () => request<{ transcripts_enabled: boolean }>("/config"),

  listRooms: () => request<string[]>("/rooms"),

  getCurrentSessionId: () =>
    request<{ session_id: string | null }>("/sessions/current").then((r) => r.session_id),

  checkIn: (fields: CheckInFields) =>
    request<SessionStatus>("/sessions", { method: "POST", body: JSON.stringify(fields) }),

  getStatus: (sessionId: string) => request<SessionStatus>(`/sessions/${sessionId}`),

  startGame: (sessionId: string) =>
    request<SessionStatus>(`/sessions/${sessionId}/start`, { method: "POST" }),

  // /hint/announce (not the plain /hint the agent's own tool uses) so the
  // live agent actually speaks this out loud, not just updates state.
  sendHint: (sessionId: string, puzzleId: string) =>
    request<HintResponse>(`/sessions/${sessionId}/puzzles/${puzzleId}/hint/announce`, { method: "POST" }),

  markSolved: (sessionId: string, puzzleId: string) =>
    request<void>(`/sessions/${sessionId}/puzzles/${puzzleId}/solved`, { method: "POST" }),

  setMuted: (sessionId: string, muted: boolean) =>
    request<void>(`/sessions/${sessionId}/mute`, {
      method: "POST",
      body: JSON.stringify({ muted }),
    }),

  endSession: (sessionId: string) =>
    request<void>(`/sessions/${sessionId}/end`, { method: "POST" }),

  resetSession: (sessionId: string) =>
    request<SessionStatus>(`/sessions/${sessionId}/reset`, { method: "POST" }),

  getTranscript: (sessionId: string) =>
    request<TranscriptLine[]>(`/sessions/${sessionId}/transcript`),
};

export { ApiError, BASE_URL };
