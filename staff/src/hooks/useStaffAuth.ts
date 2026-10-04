import { useCallback, useState } from "react";
import { api, ApiError } from "../api";

const STORAGE_KEY = "holmes_staff_authed";

/**
 * Simple shared-passcode gate (see orchestrator/api/auth.py for why this is
 * intentionally lightweight). sessionStorage so a shared tablet stays
 * authenticated across page reloads during a shift, but forgets once the
 * browser/tab is actually closed.
 */
export function useStaffAuth() {
  const [authed, setAuthed] = useState(() => sessionStorage.getItem(STORAGE_KEY) === "true");
  const [error, setError] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);

  const submitPasscode = useCallback(async (passcode: string) => {
    setChecking(true);
    setError(null);
    try {
      await api.verifyStaffPasscode(passcode);
      sessionStorage.setItem(STORAGE_KEY, "true");
      setAuthed(true);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        setError("Incorrect passcode.");
      } else {
        setError("Could not reach the orchestrator. Is it running?");
      }
    } finally {
      setChecking(false);
    }
  }, []);

  const logOut = useCallback(() => {
    sessionStorage.removeItem(STORAGE_KEY);
    setAuthed(false);
  }, []);

  return { authed, error, checking, submitPasscode, logOut };
}
