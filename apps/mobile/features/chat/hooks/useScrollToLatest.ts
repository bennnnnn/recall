import { useCallback } from "react";

import type { LatestOutcome } from "@/features/chat/model/chatPageReads";
import { useLatestRef } from "@/lib/latestRef";

/**
 * Shows the newest message, for the scroll-to-latest button, the error card's jump, a send and a
 * live talk call: from an old message's window, the newest page first; otherwise the older window
 * lets go and the list scrolls. It reads the thread as it is when called (a call asks after its
 * checks), and is one function, so the chrome's memo holds through a stream (review of #3166).
 * `showNewest` (a call) leaves the reader's place alone when that page could not be read, or is
 * `wanted` no longer (hung up), and is then false: nothing follows it.
 */
export function useScrollToLatest(
  newerPage: unknown, jumpToLatest: (failureKey?: undefined, wanted?: () => boolean) => Promise<LatestOutcome>, preferLatest: () => void, toEnd: () => void,
): { scrollToLatest: () => Promise<boolean>; showNewest: (wanted: () => boolean) => Promise<boolean> } {
  const newer = useLatestRef(newerPage);
  const jump = useLatestRef(jumpToLatest);
  const show = useCallback(async (scrollsAnyway: boolean, wanted?: () => boolean) => {
    const old = newer.current;
    const outcome = old ? await jump.current(undefined, wanted) : "shown";
    // Another chat is open now: its list stays where it is.
    if (outcome === "left" || wanted?.() === false || (outcome === "failed" && !scrollsAnyway)) return false;
    if (!old) preferLatest();
    toEnd();
    return outcome === "shown";
  }, [newer, jump, preferLatest, toEnd]);
  const scrollToLatest = useCallback(() => show(true), [show]);
  const showNewest = useCallback((wanted: () => boolean) => show(false, wanted), [show]);
  return { scrollToLatest, showNewest };
}
