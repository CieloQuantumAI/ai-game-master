import { useEffect, useRef, useState } from "react";
import { Room, RoomEvent, Track } from "livekit-client";
import type { RemoteTrack } from "livekit-client";
import type { WakeInfo } from "../stateMachine";

export interface LiveKitConnectionState {
  connected: boolean;
  remoteAudioTrack: MediaStreamTrack | null;
}

const AUDIO_ELEMENT_ATTR = "data-holmes-remote-audio";

/**
 * Holds a LiveKit room connection open for exactly as long as `wakeInfo` is
 * non-null (i.e. between "waking" and "sleeping" in the portrait state
 * machine) -- this is the cost-control boundary from the brief: no LiveKit
 * connection, no agent audio, while the portrait is merely dormant.
 *
 * Publishes the kiosk's microphone (the room's own mic, picking up the
 * players) and exposes the agent's subscribed audio track so the avatar layer
 * can drive mouth animation / know when Holmes is actually making sound.
 */
export function useLiveKitRoom(wakeInfo: WakeInfo | null): LiveKitConnectionState {
  const [connected, setConnected] = useState(false);
  const [remoteAudioTrack, setRemoteAudioTrack] = useState<MediaStreamTrack | null>(null);
  const roomRef = useRef<Room | null>(null);

  useEffect(() => {
    if (!wakeInfo) {
      setConnected(false);
      setRemoteAudioTrack(null);
      return;
    }

    let cancelled = false;
    const room = new Room();
    roomRef.current = room;

    room.on(RoomEvent.Connected, () => {
      if (!cancelled) setConnected(true);
    });
    room.on(RoomEvent.Disconnected, () => {
      if (!cancelled) {
        setConnected(false);
        setRemoteAudioTrack(null);
      }
    });
    room.on(RoomEvent.TrackSubscribed, (track: RemoteTrack) => {
      if (cancelled || track.kind !== Track.Kind.Audio) return;
      setRemoteAudioTrack(track.mediaStreamTrack);
      // Kiosk hardware has a real speaker; attach a hidden <audio> element so
      // the browser actually plays the agent's voice through it.
      const element = track.attach();
      element.autoplay = true;
      element.setAttribute(AUDIO_ELEMENT_ATTR, "true");
      element.style.display = "none";
      document.body.appendChild(element);
    });

    (async () => {
      try {
        await room.connect(wakeInfo.livekitUrl, wakeInfo.token);
        if (cancelled) return;
        await room.localParticipant.setMicrophoneEnabled(true);
      } catch (err) {
        console.error("Holmes kiosk: failed to connect to LiveKit room", err);
      }
    })();

    return () => {
      cancelled = true;
      document.querySelectorAll(`[${AUDIO_ELEMENT_ATTR}]`).forEach((el) => el.remove());
      room.disconnect();
      roomRef.current = null;
    };
  }, [wakeInfo]);

  return { connected, remoteAudioTrack };
}
