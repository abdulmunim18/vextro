import { useCallback } from "react";

import { recordUserEvent } from "../services/recommendationService";
import { useAuth } from "./useAuth";

// Reports what a signed-in consumer views, compares, opens or searches, for
// their recommendations. Guests and other roles are not tracked, and a failed
// report never interrupts shopping.
export function useActivityTracking() {
  const { isAuthenticated, hasRole } = useAuth();
  const enabled = isAuthenticated && hasRole("consumer");

  return useCallback(
    (event) => {
      if (enabled) {
        recordUserEvent(event).catch(() => {});
      }
    },
    [enabled],
  );
}
