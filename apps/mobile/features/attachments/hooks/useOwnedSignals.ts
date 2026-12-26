import { useCallback, useEffect, useRef } from "react";

/**
 * A signal for each export (`next()`), all of them aborted when `owner` changes or the screen
 * goes: a download still running would open its share sheet over whatever the user went to.
 * Every one, not the last alone, as the share guard frees Share after three minutes with the
 * first still running. Aborting one that has ended does nothing.
 */
export function useOwnedSignals(owner: string | null): () => AbortSignal {
  const running = useRef<AbortController[]>([]);
  useEffect(() => () => {
    running.current.forEach((controller) => controller.abort());
    running.current = [];
  }, [owner]);
  return useCallback(() => {
    const controller = new AbortController();
    running.current.push(controller);
    return controller.signal;
  }, []);
}
