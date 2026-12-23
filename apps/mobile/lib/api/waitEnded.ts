/**
 * A wait begun `at`, `waitMs` long, is over. A clock moved back since makes the time gone by
 * negative, and ends the wait too: kept as an end time, it held for as long as the clock was
 * set back (a client clock doubt's wait, a limited logout's Retry-After; review of #3197).
 */
export function waitEnded(wait: { at: number; waitMs: number }, now: number = Date.now()): boolean {
  const elapsed = now - wait.at;
  return elapsed < 0 || elapsed >= wait.waitMs;
}
