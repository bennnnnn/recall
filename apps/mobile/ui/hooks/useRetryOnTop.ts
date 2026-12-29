import { useCallback, type RefObject } from "react";

import { useIsOnTop } from "../overlay/useAndroidBack";

/**
 * A retry offered on a toast, which outlives the screen it was said on: runs what `run` holds,
 * and does nothing once another screen covers this one (Allow on "Microphone is off", tapped in
 * Settings, started a call behind it).
 */
export function useRetryOnTop(run: RefObject<() => void>): () => void {
  const isOnTop = useIsOnTop();
  return useCallback(() => {
    if (isOnTop()) run.current();
  }, [isOnTop, run]);
}
