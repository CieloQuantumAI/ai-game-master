import { useEffect, useRef, useState } from "react";
import type { OrchestratorMessage } from "../types";

const RECONNECT_DELAY_MS = 2000;
/** No message (including our own heartbeat ping's implicit traffic) for this
 * long means the orchestrator connection is presumed dead -- this is the
 * connectivity signal the fallback/reliability behavior (M7) hooks into. */
const STALE_AFTER_MS = 10000;

export interface OrchestratorSocketState {
  connected: boolean;
  lastMessage: OrchestratorMessage | null;
}

/**
 * Connects to the orchestrator's /ws/kiosk endpoint and auto-reconnects with a
 * fixed delay on any close/error -- this kiosk has no visible controls, so
 * there is no "retry" button; it must simply keep trying forever in the
 * background. Exposes the connection flag separately from the last message so
 * a connectivity banner/fallback (M7) can react to `connected` even when no
 * game-related message has arrived in a while.
 */
export function useOrchestratorSocket(url: string): OrchestratorSocketState {
  const [connected, setConnected] = useState(false);
  const [lastMessage, setLastMessage] = useState<OrchestratorMessage | null>(null);
  const lastMessageAtRef = useRef<number>(Date.now());

  useEffect(() => {
    let socket: WebSocket | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    let staleCheckTimer: ReturnType<typeof setInterval> | null = null;
    let cancelled = false;

    function connect() {
      if (cancelled) return;
      socket = new WebSocket(url);

      socket.onopen = () => {
        setConnected(true);
        lastMessageAtRef.current = Date.now();
      };

      socket.onmessage = (event) => {
        lastMessageAtRef.current = Date.now();
        try {
          const parsed = JSON.parse(event.data) as OrchestratorMessage;
          setLastMessage(parsed);
        } catch {
          // ignore malformed frames rather than crashing the kiosk
        }
      };

      socket.onclose = () => {
        setConnected(false);
        if (!cancelled) {
          reconnectTimer = setTimeout(connect, RECONNECT_DELAY_MS);
        }
      };

      socket.onerror = () => {
        socket?.close();
      };
    }

    connect();

    // A WebSocket can look "open" while the orchestrator process is actually
    // hung; treat prolonged silence as disconnected too; onclose's own
    // reconnect loop will keep trying regardless.
    staleCheckTimer = setInterval(() => {
      if (Date.now() - lastMessageAtRef.current > STALE_AFTER_MS) {
        setConnected(false);
      }
    }, 1000);

    return () => {
      cancelled = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      if (staleCheckTimer) clearInterval(staleCheckTimer);
      socket?.close();
    };
  }, [url]);

  return { connected, lastMessage };
}
