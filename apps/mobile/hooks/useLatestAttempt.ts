import { useCallback, useRef } from "react";

/**
 * Starts an attempt of one action and returns whether it is still the latest. A failure
 * worded after its button is free (the connection check takes seconds, `noAnswerKey`) is
 * dropped once a later attempt began: a retry that saved is never followed by the first
 * one's toast.
 */
export function useLatestAttempt(): () => () => boolean {
  const latest = useRef(0);
  return useCallback(() => {
    latest.current += 1;
    const mine = latest.current;
    return () => latest.current === mine;
  }, []);
}
