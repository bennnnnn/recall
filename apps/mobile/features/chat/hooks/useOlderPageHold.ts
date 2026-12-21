import { useCallback, useEffect, useRef, useState, type RefObject } from "react";
import { useLatestRef } from "@/lib/latestRef";
import {
  HELD_PAGE_WAIT_MS, HOLD_IDLE, stepOlderHold, type readHeldRows, type OlderHold, type OlderHoldEvent,
} from "@/features/chat/model/olderPageHold";

/** This view's "Load earlier" hold: the state machine in `model/olderPageHold.ts`. */
export function useOlderHold(setLoadingOlder: (loading: boolean) => void) {
  const hold = useRef<OlderHold>(HOLD_IDLE);
  const [held, setHeld] = useState(false);
  /** Steps the hold; true when the older page is read now. */
  const step = useCallback((event: OlderHoldEvent): boolean => {
    const wasHeld = hold.current.phase === "held";
    const next = stepOlderHold(hold.current, event);
    hold.current = next.hold;
    const isHeld = next.hold.phase === "held";
    if (isHeld !== wasHeld) {
      setHeld(isHeld);
      setLoadingOlder(isHeld);
    }
    return next.read;
  }, [setLoadingOlder]);
  // Whether the list's "Load earlier" row is on screen, as the list last said (`setOlderSeen`).
  const topSeen = useRef(false);
  const setOlderSeen = useCallback((seen: boolean) => { topSeen.current = seen; }, []);
  return { held, step, topSeen, setOlderSeen };
}

/**
 * Feeds the hold the thread's changes and its stall timer, and reads the page it lets go. The
 * timer measures time with no change to the unsettled rows, a stream's words included, and
 * never runs while one is live: only a stalled row is released (review of #3166). `topSeen` is
 * what the list last said of its "Load earlier" row; a change to it alone steps nothing, so
 * scrolling up never reads a page by itself.
 */
export function useOlderHoldEvents({ held, step, rows, loadOlder, topSeen }: {
  held: boolean; step: (event: OlderHoldEvent) => boolean; rows: ReturnType<typeof readHeldRows>;
  loadOlder: () => Promise<void>; topSeen: RefObject<boolean>;
}) {
  const latest = useLatestRef({ rows, loadOlder });
  const { key, overflows, trimPending, live, progress } = rows;
  useEffect(() => {
    const read = step({ type: "rows", rows: { key, overflows, trimPending }, topSeen: topSeen.current });
    if (read) void latest.current.loadOlder();
  }, [step, key, overflows, trimPending, latest, topSeen]);
  useEffect(() => {
    if (!held || live) return;
    const timer = setTimeout(() => {
      if (step({ type: "stalled", rows: latest.current.rows, topSeen: topSeen.current })) void latest.current.loadOlder();
    }, HELD_PAGE_WAIT_MS);
    return () => clearTimeout(timer);
  }, [held, live, progress, step, latest, topSeen]);
}
