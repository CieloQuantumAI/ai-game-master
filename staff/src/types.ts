export interface PuzzleStatus {
  id: string;
  public_description: string;
  tiers_total: number;
  tier_unlocked: number;
  solved: boolean;
}

export interface SessionStatus {
  session_id: string;
  room_id: string;
  room_title: string;
  team_name: string;
  group_size: number;
  occasion: string;
  player_names: string[];
  duration_min: number;
  time_remaining_seconds: number;
  started: boolean;
  muted: boolean;
  ended: boolean;
  puzzles: PuzzleStatus[];
}

export interface TranscriptLine {
  role: string;
  text: string;
  created_at: string;
}

export interface HintResponse {
  ok: boolean;
  tier: number | null;
  text: string | null;
  is_solution: boolean;
  denial_reason: string | null;
  retry_after_seconds: number | null;
}

export interface CheckInFields {
  room_id: string;
  team_name: string;
  group_size: number;
  occasion: string;
  player_names: string[];
}

/** Messages pushed by the orchestrator over /ws/staff. Staff uses these only
 * as "something changed, go refetch" triggers -- the full status always comes
 * from the REST API (see useSessionStatus), so a missed WS message never
 * leaves the dashboard showing stale data for more than one poll interval. */
export type StaffMessage =
  | { type: "session_started"; session_id: string }
  | { type: "session_ended"; session_id: string }
  | { type: "all_solved"; session_id: string }
  | { type: "connectivity_alert"; source: "kiosk" | "agent"; message: string }
  | { type: "ping" };
