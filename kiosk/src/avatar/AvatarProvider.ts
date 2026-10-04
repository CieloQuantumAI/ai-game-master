import type { ComponentType } from "react";
import type { AvatarProviderProps } from "../types";
import { LocalLoopProvider } from "./LocalLoopProvider";
import { VendorAvatarProvider } from "./VendorAvatarProvider";

/**
 * Selects the avatar renderer via VITE_AVATAR_PROVIDER (default "local").
 *
 * To add a new vendor (a LiveKit avatar-plugin provider like Tavus/Anam/Simli):
 *   1. On the agent side, wrap AgentSession.start() with that vendor's
 *      AvatarSession per their LiveKit plugin docs (the vendor publishes a
 *      synced audio+video participant into the room -- see
 *      docs/architecture.md for the shape, verified against livekit-plugins
 *      docs during M3).
 *   2. On the kiosk side, extend VendorAvatarProvider.tsx to subscribe to that
 *      participant's video track (identify it by participant identity/kind)
 *      instead of the placeholder it currently falls back to.
 *   3. Set VITE_AVATAR_PROVIDER=vendor in kiosk/.env.local.
 * No other kiosk code needs to change -- everything consumes AvatarProvider
 * through this one factory and the AvatarProviderProps contract in types.ts.
 */
export function getAvatarProvider(): ComponentType<AvatarProviderProps> {
  const selected = (import.meta.env.VITE_AVATAR_PROVIDER ?? "local").toLowerCase();
  switch (selected) {
    case "vendor":
      return VendorAvatarProvider;
    case "local":
    default:
      return LocalLoopProvider;
  }
}
