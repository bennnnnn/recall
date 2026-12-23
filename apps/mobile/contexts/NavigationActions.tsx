import { createContext, useContext, useLayoutEffect, useMemo, useState, type ReactNode } from "react";

// A push can be ignored by the navigator without changing routes (e.g. cancellation).
const CANCELLED_PUSH_MS = 600;

function createActions() {
  let pendingUntil = 0;
  let externalUntil = 0;
  /** When a notification or file last moved the app: 0 for never. */
  let externalAt = 0;
  /** A claim's own push has not landed yet: the path change it brings keeps the claim. */
  let landing = false;
  /** The path now, and the screen the claim was made on. */
  let path = "";
  let origin: string | null = null;
  return {
    path: () => path,
    /** The path now, seen as the provider renders: a screen that path opens renders in the same
     * pass, before any effect, and takes it as its own. */
    see: (next: string) => { path = next; },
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
    /** Runs a forward move from the screen at `from`, unless that screen's last one is still
     * landing: a tap on the screen it opened, or any other, goes through (review of #3163). */
    run(action: () => void, from: string) {
      if (Date.now() < pendingUntil && from === origin) return;
      pendingUntil = Date.now() + CANCELLED_PUSH_MS;
      origin = from;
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

/**
 * One claim for the app: a forward link's second tap on the same screen, while the first one's
 * push lands, does nothing. A tap on another screen (the one just opened) goes through. Back and
 * native gestures stay independent.
 */
export function NavigationActionsProvider({ children, path }: { children: ReactNode; path: string }) {
  const [actions] = useState(createActions);
  actions.see(path);
  useLayoutEffect(() => actions.reset(), [actions, path]);
  return <Actions.Provider value={actions}>{children}</Actions.Provider>;
}

/** The claim, its moves made from the screen this component mounted on. */
export function useNavigationActions() {
  const shared = useContext(Actions);
  const [actions] = useState(() => shared ?? createActions());
  const [home] = useState(() => actions.path());
  return useMemo(() => ({
    ...actions,
    run: (action: () => void) => actions.run(action, home),
  }), [actions, home]);
}
