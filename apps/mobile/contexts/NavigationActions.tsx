import { createContext, useContext, useLayoutEffect, useState, type ReactNode } from "react";

// A push can be ignored by the navigator without changing routes (e.g. cancellation).
const CANCELLED_PUSH_MS = 600;

function createActions() {
  let pendingUntil = 0;
  let externalUntil = 0;
  return {
    reset: () => { pendingUntil = 0; },
    // A notification or file can change the chat without changing the pathname.
    external: () => { externalUntil = Date.now() + CANCELLED_PUSH_MS; },
    pending: () => Date.now() < Math.max(pendingUntil, externalUntil),
    run(action: () => void) {
      if (Date.now() < pendingUntil) return;
      pendingUntil = Date.now() + CANCELLED_PUSH_MS;
      try {
        action();
      } catch (error) {
        pendingUntil = 0;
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
