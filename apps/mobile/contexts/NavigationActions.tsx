import { createContext, useContext, useLayoutEffect, useMemo, useState, type ReactNode } from "react";

// A push can be ignored by the navigator without changing routes (e.g. cancellation).
const CANCELLED_PUSH_MS = 600;

function createActions() {
  let pendingUntil = 0;
  let origin = "";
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
    run(path: string, action: () => void) {
      if (origin === path && Date.now() < pendingUntil) return;
      origin = path;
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

const Actions = createContext<{ path: string; actions: ReturnType<typeof createActions> } | null>(null);

/** Forward links share a guard scoped to the screen they leave. Back and native gestures stay independent. */
export function NavigationActionsProvider({ children, path }: { children: ReactNode; path: string }) {
  const [actions] = useState(createActions);
  const value = useMemo(() => ({ actions, path }), [actions, path]);
  useLayoutEffect(() => actions.reset(), [actions, path]);
  return <Actions.Provider value={value}>{children}</Actions.Provider>;
}

export function useNavigationActions() {
  const shared = useContext(Actions);
  // A covered screen stays mounted. Its handlers still belong to its original path.
  const [actions] = useState(() => {
    const guard = shared?.actions ?? createActions();
    const origin = shared?.path ?? "";
    return { ...guard, run: (action: () => void) => guard.run(origin, action) };
  });
  return actions;
}
