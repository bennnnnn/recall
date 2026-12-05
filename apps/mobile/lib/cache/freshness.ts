/**
 * How old a read may be before the app reads it again: the one age check, and the one
 * table of ages. Pure (no React Native), so a cache, a hook or a test reads it alike.
 */

/** Skip redundant list refetches when in-memory data is still fresh. */
export const CONTEXT_REFRESH_STALE_MS = 20_000;

/**
 * What the app reads again when it comes back to the foreground (`lib/foregroundRefresh.ts`),
 * and how old each may be before it is. Six AppState listeners each kept a rule of their own,
 * and a return after a few minutes sent six to nine requests (code-health audit NET-16): the
 * rules are this one table.
 */
export const FOREGROUND_STALE_MS = {
  /** The open chat's newest messages (a turn left running reloads at once). */
  chatMessages: CONTEXT_REFRESH_STALE_MS,
  /** The drawer's chats (and Home's last chat): another device may have started one. */
  chatList: CONTEXT_REFRESH_STALE_MS,
  todos: CONTEXT_REFRESH_STALE_MS,
  usage: CONTEXT_REFRESH_STALE_MS,
  /** The signed-in user (`/auth/me`): another device, the store or a chat may have changed it. */
  profile: 30_000,
  /** The model catalog: read on the Models screen's focus, not on a return. */
  models: 5 * 60_000,
  /** The device's push token at the server. */
  pushRegistration: 12 * 60 * 60_000,
  /** The account's saved place (a GPS fix and a reverse geocode): a turn trusts it this long. */
  location: 60 * 60_000,
  /** The connection check runs on every return while degraded: it clears a stale "No internet". */
  connectivity: 0,
} as const;

/**
 * Whether something read `at` is younger than `ttlMs` at `now`. Never read: not fresh. A clock
 * set back makes the age negative: not fresh either, or it would stay so until the clock caught up.
 */
export function isFresh(at: number | null | undefined, ttlMs: number, now = Date.now()): boolean {
  if (at == null) return false;
  const age = now - at;
  return age >= 0 && age < ttlMs;
}

export function isContextFresh(
  lastFetchedAt: number | undefined,
  now = Date.now(),
): boolean {
  return isFresh(lastFetchedAt, CONTEXT_REFRESH_STALE_MS, now);
}
