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

/**
 * `useLatestAttempt` per key (a Library item's id): an attempt is the latest only among
 * attempts on the same key, so a retry of one item drops only that item's stale failure.
 */
export function useLatestAttemptBy(): (key: string) => () => boolean {
  const latest = useRef(new Map<string, number>());
  return useCallback((key: string) => {
    const mine = (latest.current.get(key) ?? 0) + 1;
    latest.current.set(key, mine);
    return () => latest.current.get(key) === mine;
  }, []);
}
