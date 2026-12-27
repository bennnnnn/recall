import { useEffect, useState } from "react";

import { isUnfinished } from "@/lib/math/live/serverDraft";

/** Long enough that `4+3` typed at an ordinary pace never shows the sign between its keys. */
export const UNFINISHED_PAUSE_MS = 700;

/** Whether to say the calculator's draft is not finished: it is not, and has not been for a moment. */
export function useUnfinishedDraft(input: string): boolean {
  const unfinished = isUnfinished(input);
  const [waited, setWaited] = useState(false);
  useEffect(() => {
    if (!unfinished) return;
    const timer = setTimeout(() => setWaited(true), UNFINISHED_PAUSE_MS);
    return () => {
      clearTimeout(timer);
      setWaited(false);
    };
  }, [unfinished]);
  return unfinished && waited;
}
