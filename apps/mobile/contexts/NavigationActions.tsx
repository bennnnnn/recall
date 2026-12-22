import { createContext, useContext, useLayoutEffect, useState, type ReactNode } from "react";

// A push can be ignored by the navigator without changing routes (e.g. cancellation).
const CANCELLED_PUSH_MS = 600;

function createActions() {
  let pendingUntil = 0;
  let externalUntil = 0;
  /** When a notification or file last moved the app: 0 for never. */
  let externalAt = 0;
  /** A claim's own push has not landed yet: the path change it brings keeps the claim. */
  let landing = false;
  return {
    // The claim's own push landing keeps it: a second tap ~150 ms later, on the screen it left,
    // pushed again (review of #3163). Any later path change (Back) lets the next tap through.
    reset: () => {
      if (landing) landing = false;
      else pendingUntil = 0;
    },
    // A notification or file can change the chat without changing the pathname.
    external: () => {
      externalAt = Date.now();
      externalUntil = externalAt + CANCELLED_PUSH_MS;
    },
    /** A notification or file moved the app at or after `time`. */
    externalSince: (time: number) => externalAt > 0 && externalAt >= time,
    pending: () => Date.now() < Math.max(pendingUntil, externalUntil),
    run(action: () => void) {
      if (Date.now() < pendingUntil) return;
      pendingUntil = Date.now() + CANCELLED_PUSH_MS;
      landing = true;
      try {
        action();
      } catch (error) {
        pendingUntil = 0;
        landing = false;
        throw error;
      }
    },
  };
}

const Actions = createContext<ReturnType<typeof createActions> | null>(null);

/** All forward links on a screen share one claim. Back and native gestures stay independent. */
export function NavigationActionsProvider({ children, path }: { children: ReactNode; path: string }) {
  const actions = useNavigationActions();
  useLayoutEffect(() => actions.reset(), [actions, path]);
  return <Actions.Provider value={actions}>{children}</Actions.Provider>;
}

export function useNavigationActions() {
  const shared = useContext(Actions);
  const [actions] = useState(() => shared ?? createActions());
  return actions;
}
