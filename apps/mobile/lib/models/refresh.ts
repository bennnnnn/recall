import { isFresh } from "@/lib/cache/freshness";

/** Gate for re-fetching the model catalog on app foreground. */
export function shouldRefreshModels(
  lastFetchedAt: number,
  now: number,
  ttlMs: number,
): boolean {
  // Never read, or read before a clock set back: read again rather than wait for the clock.
  return lastFetchedAt <= 0 || !isFresh(lastFetchedAt, ttlMs, now);
}
