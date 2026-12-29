import { useEffect, useState } from "react";

import { useLatestRef } from "@/lib/latestRef";

/** One thing the tour does, `after` ms from the one before it. */
export type Step = { after: number; run: () => void };

/**
 * Plays `steps` in order while `playing`; stopped (the app behind a system prompt, or away), the
 * step it was waiting for waits its full time again. `instant` plays them with no waits: Reduce
 * Motion shows where the scene ends.
 */
export function useScript(steps: readonly Step[], { playing, instant }: { playing: boolean; instant: boolean }): void {
  const [next, setNext] = useState(0);
  const latest = useLatestRef(steps);
  const after = steps[next]?.after;
  useEffect(() => {
    if (!playing || after === undefined) return;
    const timer = setTimeout(() => {
      // Instant: every step left in one commit, so nothing between here and the end is drawn.
      const due = latest.current.slice(next, instant ? undefined : next + 1);
      for (const step of due) step.run();
      setNext(next + due.length);
    }, instant ? 0 : after);
    return () => clearTimeout(timer);
  }, [after, instant, latest, next, playing]);
}
