import type { AvatarProviderProps } from "../types";
import { LocalLoopProvider } from "./LocalLoopProvider";

/**
 * Stub adapter for a LiveKit avatar-plugin vendor (Tavus, Anam, Simli, Beyond
 * Presence, etc). Not wired to a real vendor -- no such account/subscription
 * exists for this build (see docs/handoff-checklist.md) -- but this is the
 * complete integration shape, verified against how LiveKit's avatar plugins
 * actually work (confirmed during M3 research against livekit-plugins docs):
 *
 *   1. Agent side (agent/agent.py): before `session.start(...)`, start the
 *      vendor's AvatarSession against the same room:
 *
 *        from livekit.plugins import anam  # or tavus, simli, etc.
 *        avatar = anam.AvatarSession(persona_config=anam.PersonaConfig(...))
 *        await avatar.start(session, room=ctx.room)
 *        await avatar.wait_for_join()
 *        await session.start(agent=HolmesAgent(...), room=ctx.room, ...)
 *
 *      This publishes a synced audio+video track pair from a separate "avatar
 *      worker" participant into the room -- Holmes's own audio output gets
 *      routed through the avatar worker instead of straight to the room.
 *
 *   2. Kiosk side (here): subscribe to that participant's video track (match
 *      by participant identity/kind -- the vendor plugin's docs specify the
 *      naming convention) and render it in a <video> element sized to fill
 *      this component, exactly where LocalLoopProvider renders its <img>
 *      layers. `AvatarProviderProps` would need a `room: Room | null` field
 *      added (not just `remoteAudioTrack`) so this component can call
 *      `room.on(RoomEvent.TrackSubscribed, ...)` itself and find the video
 *      track -- a small, additive change to types.ts when a real vendor is
 *      wired up.
 *
 *   3. Respect `isInteracting`: only render the vendor's video while true
 *      (between "waking" and "sleeping"); fall back to LocalLoopProvider the
 *      rest of the time. This is the cost-control requirement from the brief
 *      -- a per-minute-billed vendor avatar must never stream during dormant
 *      downtime between games.
 *
 *   4. Enable with `VITE_AVATAR_PROVIDER=vendor` in kiosk/.env.local.
 *
 * Until a real vendor is wired up, this always defers to LocalLoopProvider so
 * selecting "vendor" without finishing the integration still renders
 * something sensible instead of a blank screen.
 */
export function VendorAvatarProvider(props: AvatarProviderProps) {
  return <LocalLoopProvider {...props} />;
}
