/**
 * A sign-out the server has not heard yet. Signing out clears the phone at once, but the
 * logout request that revokes the session and forgets this device's push token can fail
 * (offline, a timeout, a 5xx). Then the server kept the token, and the signed-out
 * account's reminders kept arriving on this lock screen. The logout is written down
 * before it is sent and crossed off once the server settles it (any answer but a 5xx, a timeout's
 * 408 or a flood limit's 429, which ask for it again); one still owed is sent again at the next start,
 * on each return to the app and when our API answers again, after the wait a 408's or a 429's
 * Retry-After asked for (or its default when it sent none).
 *
 * It holds tokens, so it lives in the secure store like the session itself (lib/auth/session.ts).
 */
import { logoutSession } from "@/lib/api/logout";
import { waitEnded } from "@/lib/api/waitEnded";
import { onConnectionAnswered } from "@/lib/api/connectionFailures";
import { onReconnect } from "@/lib/network/reconnectRefresh";
import { trackPushRemoval } from "@/lib/auth/pushRemoval";
import { tokenSubject } from "@/lib/auth/tokenSubject";
import { getToken } from "@/lib/auth/session";
import { onAppStateChange } from "@/lib/foregroundRefresh";
import { SECURE_KEYS, secureDelete, secureGet, secureSet } from "@/lib/storage/secureStore";
import { reportFailure } from "@/lib/sentry";

export type ServerLogout = {
  accessToken: string;
  refreshToken: string | null;
  /** This device's Expo push token; null when it could not be read at sign-out. */
  pushToken: string | null;
};

type PendingLogout = ServerLogout & { queuedAt: number };

const PENDING_LOGOUTS_KEY = SECURE_KEYS.pendingLogouts;
/** A phone signs out of a handful of accounts at most between connections. */
const MAX_PENDING = 5;
/** The refresh token's lifetime: after it the server has ended the session itself. */
export const PENDING_LOGOUT_MAX_AGE_MS = 30 * 24 * 60 * 60_000;

/** Each store operation reads and writes inside its own catch, so none rejects. */
let storage: Promise<unknown> = Promise.resolve();
/** null until the store was read this run; false once nothing is owed. */
let hasPending: boolean | null = null;
let retrying: Promise<void> | null = null;
/** Logouts of this run not yet written down: the store could not be read when they came. */
let unsaved: PendingLogout[] = [];
/** No logout is sent again before this wait ends: the server limited the last one (its
 * Retry-After). Each answer from our API used to send it again at once, keeping the limit full.
 * Kept as a start and a length, so a clock set back ends it (review of #3197). */
let limited: { at: number; waitMs: number } | null = null;

/** Sends one logout; whether it was done, holding off the next retry when the server asks. */
async function sendLogout(accessToken: string, refreshToken: string | null, pushToken: string | null): Promise<boolean> {
  const request = logoutSession(accessToken, refreshToken, pushToken);
  const answer = pushToken ? await trackPushRemoval(accessToken, pushToken, request) : await request;
  if (answer.retryAfterMs !== null) limited = { at: Date.now(), waitMs: answer.retryAfterMs };
  return answer.done;
}

/** One read-modify-write at a time, so a logout written down is never lost to another. */
function serial<T>(operation: () => Promise<T>): Promise<T> {
  const run = storage.then(operation, operation);
  storage = run;
  return run;
}

function isPending(value: unknown): value is PendingLogout {
  if (typeof value !== "object" || value === null) return false;
  const entry = value as Record<string, unknown>;
  return (
    typeof entry.accessToken === "string" && entry.accessToken !== "" &&
    (entry.refreshToken === null || typeof entry.refreshToken === "string") &&
    (entry.pushToken === null || typeof entry.pushToken === "string") &&
    typeof entry.queuedAt === "number"
  );
}

/**
 * What is owed; null when the store could not be read (the Keychain locked in a launch before
 * the first unlock), which says nothing about what is owed, so a later try reads it again. A
 * record that is not a list of logouts reads as nothing owed.
 */
async function readPending(): Promise<PendingLogout[] | null> {
  let raw: string | null;
  try {
    raw = await secureGet(PENDING_LOGOUTS_KEY);
  } catch (error) {
    reportFailure("sign_out", error);
    return null;
  }
  try {
    const parsed: unknown = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? parsed.filter(isPending) : [];
  } catch (error) {
    reportFailure("sign_out", error);
    return [];
  }
}

async function writePending(entries: PendingLogout[]): Promise<void> {
  hasPending = entries.length > 0;
  try {
    if (entries.length === 0) await secureDelete(PENDING_LOGOUTS_KEY);
    else await secureSet(PENDING_LOGOUTS_KEY, JSON.stringify(entries));
    unsaved = [];
  } catch (error) {
    // An unwritable store (a full Keychain): this run keeps what it could not write, so a
    // logout the server did not take is still sent again (review of #3197).
    unsaved = entries;
    reportFailure("sign_out", error);
  }
}

/** The store's logouts and, after them, this run's that it does not hold yet. */
function withUnsaved(stored: PendingLogout[]): PendingLogout[] {
  const known = new Set(stored.map((entry) => entry.accessToken));
  return [...stored, ...unsaved.filter((entry) => !known.has(entry.accessToken))];
}

/**
 * Change what is owed, with this run's unsaved logouts joined in. A store that cannot be
 * read is never written: that would replace the logouts it holds. The change then applies
 * to the unsaved ones alone, which the next read joins to the store.
 */
function changeOwed(change: (owed: PendingLogout[]) => PendingLogout[]): Promise<void> {
  return serial(async () => {
    const stored = await readPending();
    if (stored === null) {
      unsaved = change(unsaved);
      if (unsaved.length > 0) hasPending = true;
      return;
    }
    await writePending(change(withUnsaved(stored)).slice(-MAX_PENDING));
  });
}

/** Cross off what was sent; it also writes down logouts the store could not take before. */
function crossOff(accessTokens: ReadonlySet<string>): Promise<void> {
  if (accessTokens.size === 0 && unsaved.length === 0) return Promise.resolve();
  return changeOwed((owed) => owed.filter((entry) => !accessTokens.has(entry.accessToken)));
}

/** Someone is signed in on this phone; a store that cannot say counts as yes. */
async function anotherSession(ending: string): Promise<boolean> {
  try {
    // A failed secure-store deletion can leave the session being revoked on disk.
    const current = await getToken();
    if (!current || current === ending) return false;
    // Only a newer session of the same account can lose its registration.
    // Keep the conservative behavior for opaque tokens or an unreadable store.
    const previous = tokenSubject(ending);
    const active = tokenSubject(current);
    return !previous || !active || previous === active;
  } catch (error) {
    reportFailure("sign_out", error);
    return true;
  }
}

/**
 * The push token a logout may forget: none once the same account signed in again, as their registration took this
 * device's token (the server forgets it by account, so the same account signing back in would lose
 * it to its own old logout). Asked after the token is read, as a sign-in may land while it is
 * (review of #3197). The session is revoked either way.
 */
async function ownPushToken(entry: ServerLogout, readPushToken: () => Promise<string | null>): Promise<string | null> {
  if (await anotherSession(entry.accessToken)) return null;
  const pushToken = entry.pushToken ?? (await readPushToken());
  return pushToken !== null && !(await anotherSession(entry.accessToken)) ? pushToken : null;
}

/**
 * Sign-out's server half: written down first, then sent, then crossed off when the server settled
 * it. Someone signed in while it was prepared (the push token read, the store written) sends it
 * without the push token, as a retry does (`ownPushToken`).
 */
export async function endServerSession(logout: Promise<ServerLogout>): Promise<void> {
  const entry: PendingLogout = { ...(await logout), queuedAt: Date.now() };
  await changeOwed((owed) => [...owed, entry]);
  if (await sendLogout(entry.accessToken, entry.refreshToken, await ownPushToken(entry, async () => null))) {
    await crossOff(new Set([entry.accessToken]));
  }
}

/** What is owed, this run's unsaved logouts included; null when the store and they say nothing. */
async function readOwed(): Promise<PendingLogout[] | null> {
  const stored = await readPending();
  if (stored === null) return unsaved.length > 0 ? [...unsaved] : null;
  return withUnsaved(stored);
}

async function retryOwed(readPushToken: () => Promise<string | null>): Promise<void> {
  const entries = await serial(readOwed);
  // Unread: still unknown, so the next return to the app or answer from our API tries again.
  hasPending = entries === null ? null : entries.length > 0;
  if (entries === null) return;
  const done = new Set<string>();
  for (const entry of entries) {
    // Only a logout past the session's lifetime is given up. One written "later" than now is from
    // before the clock was set back: still owed, and harmless to send (review of #3197).
    if (Date.now() - entry.queuedAt > PENDING_LOGOUT_MAX_AGE_MS) {
      done.add(entry.accessToken);
      continue;
    }
    if (!(await sendLogout(entry.accessToken, entry.refreshToken, await ownPushToken(entry, readPushToken)))) break;
    done.add(entry.accessToken);
  }
  await crossOff(done);
}

/**
 * Send every logout still owed; one run at a time. Stops at the first the server does not
 * settle: one that does not reach it, or one it asks for again (a 408 or a 429, which also
 * waits out its Retry-After, or its default when it sent none). `readPushToken` never rejects (it answers null when it cannot read one).
 */
export function retryPendingLogouts(readPushToken: () => Promise<string | null>): Promise<void> {
  retrying ??= retryOwed(readPushToken).finally(() => {
    retrying = null;
  });
  return retrying;
}

/** Retry now, then on each return to the app and each answer from our API while one is owed. */
export function watchPendingLogouts(readPushToken: () => Promise<string | null>): () => void {
  const retry = () => {
    if (hasPending !== false && (!limited || waitEnded(limited))) void retryPendingLogouts(readPushToken);
  };
  retry();
  const stopForeground = onAppStateChange((state) => {
    if (state === "active") retry();
  });
  const stopAnswers = onConnectionAnswered(retry);
  const stopReconnect = onReconnect(retry);
  return () => {
    stopForeground();
    stopAnswers();
    stopReconnect();
  };
}

export function resetPendingLogoutsForTest(): void {
  storage = Promise.resolve();
  hasPending = null;
  retrying = null;
  unsaved = [];
  limited = null;
}
