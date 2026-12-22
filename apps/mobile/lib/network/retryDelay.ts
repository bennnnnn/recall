const FIRST_RETRY_MS = 1_500;
/** The longest wait between two checks of a connection that is down. */
export const MAX_RETRY_MS = 60_000;
const RETRY_JITTER = 0.2;

/**
 * The wait before degraded probe `attempt` (from 0): 1.5 s doubling to a minute, ±20%.
 * A fixed 1.5 s loop sent every foreground phone to /health 40 times a minute, in step,
 * for as long as the API looked down: just when it was recovering.
 */
export function retryDelayMs(attempt: number, random: () => number = Math.random): number {
  const base = Math.min(MAX_RETRY_MS, FIRST_RETRY_MS * 2 ** attempt);
  return Math.round(base * (1 - RETRY_JITTER + 2 * RETRY_JITTER * random()));
}
