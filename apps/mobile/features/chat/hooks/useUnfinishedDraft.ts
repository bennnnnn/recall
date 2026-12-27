import { useEffect, useState } from "react";

import { isUnfinished } from "@/lib/math/live/serverDraft";

/** Long enough that `4+3` typed at an ordinary pace never shows the sign between its keys. */
const UNFINISHED_PAUSE_MS = 700;

/** Whether to say the calculator's draft is not finished: it is not, and no key has changed it for a moment. */
export function useUnfinishedDraft(input: string): boolean {
  const unfinished = isUnfinished(input);
  const [pausedOn, setPausedOn] = useState<string | null>(null);
  useEffect(() => {
    if (!unfinished) return;
    const timer = setTimeout(() => setPausedOn(input), UNFINISHED_PAUSE_MS);
    return () => {
      clearTimeout(timer);
      setPausedOn(null);
    };
  }, [unfinished, input]);
  return unfinished && pausedOn === input;
}
