import { createContext, useContext, useLayoutEffect, useMemo, useState, type ReactNode } from "react";

// A push can be ignored by the navigator without changing routes (e.g. cancellation).
const CANCELLED_PUSH_MS = 600;

function createActions() {
  let pendingUntil = 0;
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
    // The claim's own push landing keeps it until the next path change (Back): the screen it left
    // is covered, and a second tap handled late on a busy JS thread pushes nothing more (review
    // of #3163).
    reset: () => {
      pendingUntil = landing ? Infinity : 0;
      landing = false;
    },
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
  return useMemo(() => ({ run: (action: () => void) => actions.run(action, home) }), [actions, home]);
}
