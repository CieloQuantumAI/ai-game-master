import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { SessionStatus, StaffMessage } from "../types";

const POLL_INTERVAL_MS = 3000;

/**
 * Polls GET /sessions/{id} on a fixed interval -- simple and correct for a
 * staff tablet, no need for a more elaborate push-based sync. `refreshSignal`
 * lets the WS hook (see useStaffSocket) trigger an immediate out-of-band
 * refetch on session_started/session_ended/all_solved, so those feel instant
 * rather than waiting up to POLL_INTERVAL_MS.
 */
export function useSessionStatus(
  sessionId: string | null,
  refreshSignal: StaffMessage | null,
): { status: SessionStatus | null; refetch: () => void } {
  const [status, setStatus] = useState<SessionStatus | null>(null);
  const sessionIdRef = useRef(sessionId);
  sessionIdRef.current = sessionId;

  const refetch = useCallback(() => {
    const id = sessionIdRef.current;
    if (!id) return;
    api
      .getStatus(id)
      .then(setStatus)
      .catch(() => {
        // transient network/orchestrator hiccup -- keep showing the last known
        // status rather than clearing it; next poll tick will try again.
      });
  }, []);

  useEffect(() => {
    if (!sessionId) {
      setStatus(null);
      return;
    }
    refetch();
    const interval = setInterval(refetch, POLL_INTERVAL_MS);
    return () => clearInterval(interval);
  }, [sessionId, refetch]);

  useEffect(() => {
    if (refreshSignal && refreshSignal.type !== "ping") refetch();
  }, [refreshSignal, refetch]);

  return { status, refetch };
}
