import { useEffect, useState } from "react";
import type { StaffMessage } from "../types";

const RECONNECT_DELAY_MS = 2000;

/** Connects to the orchestrator's /ws/staff endpoint with auto-reconnect.
 * Used only as a "something changed, refetch now" signal (see
 * useSessionStatus) -- the dashboard's source of truth is always the REST API,
 * so a missed or delayed message here never leaves the UI stuck. */
export function useStaffSocket(url: string): { connected: boolean; lastMessage: StaffMessage | null } {
  const [connected, setConnected] = useState(false);
  const [lastMessage, setLastMessage] = useState<StaffMessage | null>(null);

  useEffect(() => {
    let socket: WebSocket | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    let cancelled = false;

    function connect() {
      if (cancelled) return;
      socket = new WebSocket(url);
      socket.onopen = () => setConnected(true);
      socket.onmessage = (event) => {
        try {
          setLastMessage(JSON.parse(event.data) as StaffMessage);
        } catch {
          // ignore malformed frames
        }
      };
      socket.onclose = () => {
        setConnected(false);
        if (!cancelled) reconnectTimer = setTimeout(connect, RECONNECT_DELAY_MS);
      };
      socket.onerror = () => socket?.close();
    }

    connect();
    return () => {
      cancelled = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      socket?.close();
    };
  }, [url]);

  return { connected, lastMessage };
}
