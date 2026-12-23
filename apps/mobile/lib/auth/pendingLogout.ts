/**
 * A sign-out the server has not heard yet. Signing out clears the phone at once, but the
 * logout request that revokes the session and forgets this device's push token can fail
 * (offline, a timeout, a 5xx). Then the server kept the token, and the signed-out
 * account's reminders kept arriving on this lock screen. The logout is written down
 * before it is sent and crossed off once the server answers; one still owed is sent again
 * at the next start, on each return to the app, when our API answers again and, while the
 * app is in front, on a timer that backs off (the update screen makes no other call).
 *
 * It holds tokens, so it lives in the secure store like the session itself (lib/auth/session.ts).
 */
import { AppState } from "react-native";
import { createListenerSet } from "@/lib/listenerSet";
import { logoutSession } from "@/lib/api/client";
import { onConnectionAnswered } from "@/lib/api/connectionFailures";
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
/** How long a logout waits for this device's push token: past it, it counts as unread. */
export const PUSH_TOKEN_READ_MS = 5000;
/** A phone signs out of a handful of accounts at most between connections. */
const MAX_PENDING = 5;
/** The refresh token's lifetime: after it the server has ended the session itself. */
export const PENDING_LOGOUT_MAX_AGE_MS = 30 * 24 * 60 * 60_000;

/** Each store operation reads and writes inside its own catch, so none rejects. */
let storage: Promise<unknown> = Promise.resolve();
let deferred: PendingLogout[] = [];
/** null until the store was read this run; false once nothing is owed. */
let hasPending: boolean | null = null;
const failedLogout = createListenerSet();
let retrying: Promise<void> | null = null;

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

// Never overwrite a locked Keychain. Merge only after a successful read.
async function mergedPending(): Promise<PendingLogout[] | null> {
  const stored = await readPending();
  if (stored === null) {
    hasPending = null;
    return null;
  }
  if (!deferred.length) return stored;
  const merged = [...stored, ...deferred].slice(-MAX_PENDING);
  await writePending(merged);
  return merged;
}

async function writePending(entries: PendingLogout[]): Promise<void> {
  hasPending = entries.length > 0;
  try {
    if (entries.length === 0) await secureDelete(PENDING_LOGOUTS_KEY);
    else await secureSet(PENDING_LOGOUTS_KEY, JSON.stringify(entries));
    deferred = [];
  } catch (error) {
    // A failed removal leaves a durable queue to retry, even if memory is empty.
    hasPending = null;
    // Keep any deferred entries for the next successful write.
    reportFailure("sign_out", error);
  }
}

function crossOff(accessTokens: ReadonlySet<string>): Promise<void> {
  if (accessTokens.size === 0) return Promise.resolve();
  return serial(async () => {
    deferred = deferred.filter((entry) => !accessTokens.has(entry.accessToken));
    const owed = await readPending();
    // Unread, so nothing is written over what it may hold.
    if (owed !== null) await writePending([...owed, ...deferred].slice(-MAX_PENDING).filter((entry) => !accessTokens.has(entry.accessToken)));
  });
}

/**
 * This device's push token, or null once `read` has not answered in `PUSH_TOKEN_READ_MS`
 * (it may wait on Expo's servers): a stalled read must not hold a logout, or the retries
 * behind it, for good. A late answer is ignored. Never rejects.
 */
export function pushTokenWithin(read: () => Promise<string | null>): Promise<string | null> {
  return new Promise((resolve) => {
    const timer = setTimeout(() => resolve(null), PUSH_TOKEN_READ_MS);
    const settle = (token: string | null) => {
      clearTimeout(timer);
      resolve(token);
    };
    read().then(settle, (error: unknown) => {
      reportFailure("sign_out", error);
      settle(null);
    });
  });
}

/** Sign-out's server half: written down first, then sent, then crossed off when the server answered. */
export async function endServerSession(
  logout: Promise<ServerLogout>,
  push?: { read: () => Promise<string | null>; queued: () => void },
): Promise<void> {
  const entry: PendingLogout = { ...(await logout), queuedAt: Date.now() };
  const durable = await serial(async () => {
    deferred = [...deferred, entry].slice(-MAX_PENDING);
    await mergedPending();
    // Retry a transient keychain failure before releasing the last copy.
    if (push && deferred.includes(entry)) await mergedPending();
    return !deferred.includes(entry);
  });
  // An in-memory entry cannot survive a killed app. If the store remains
  // unavailable, release the barrier only on a confirmed server logout.
  if (durable) push?.queued();
  if (push) {
    const token = await pushTokenWithin(push.read);
    if (token) {
      entry.pushToken = token;
      await serial(async () => {
        const pending = await mergedPending();
        if (pending?.some((item) => item.accessToken === entry.accessToken)) {
          await writePending(pending.map((item) => item.accessToken === entry.accessToken ? entry : item));
        }
      });
    }
  }
  const sent = push && !durable
    ? await logoutSession(entry.accessToken, entry.refreshToken, entry.pushToken, true)
    : await logoutSession(entry.accessToken, entry.refreshToken, entry.pushToken);
  if (sent) await crossOff(new Set([entry.accessToken]));
  if (hasPending !== false) failedLogout.emit();
  if (push && !durable) {
    if (!sent && deferred.includes(entry)) throw new Error("Could not save the pending logout");
    push.queued();
  }
}

async function retryOwed(readPushToken: () => Promise<string | null>): Promise<void> {
  const entries = await serial(mergedPending);
  // Unread: still unknown, so the next return to the app or answer from our API tries again.
  hasPending = entries === null ? null : entries.length > 0;
  if (entries === null) return;
  const done = new Set<string>();
  for (const entry of entries) {
    const age = Date.now() - entry.queuedAt;
    // A clock correction can make a recent queue entry appear to be in the future.
    if (age > PENDING_LOGOUT_MAX_AGE_MS) {
      done.add(entry.accessToken);
      continue;
    }
    // Always this device's token: the server removes only a registration this logout's own
    // session made (account/lifecycle.py), so one a later sign-in made, of this account or
    // another, stays however late this arrives.
    const pushToken = entry.pushToken ?? (await pushTokenWithin(readPushToken));
    if (!(await logoutSession(entry.accessToken, entry.refreshToken, pushToken))) break;
    done.add(entry.accessToken);
  }
  await crossOff(done);
}

/**
 * Send every logout still owed; one run at a time. Stops at the first that does not reach
 * the server. `readPushToken` may reject or stall: past `PUSH_TOKEN_READ_MS` it counts as unread.
 */
export function retryPendingLogouts(readPushToken: () => Promise<string | null>): Promise<void> {
  retrying ??= retryOwed(readPushToken).finally(() => {
    retrying = null;
  });
  return retrying;
}

/** The update screen can outlive every API caller. Back off while a logout is owed
 * and foregrounded, without relying on another request to detect recovery. */
export function watchPendingLogouts(readPushToken: () => Promise<string | null>): () => void {
  let foreground = AppState.currentState !== "background";
  let stopped = false;
  let delay = 5000;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const cancel = () => {
    clearTimeout(timer);
    timer = undefined;
  };
  const schedule = () => {
    // Unread (null) is not "nothing owed": keep trying until the store answers.
    if (stopped || !foreground || timer !== undefined || hasPending === false) return;
    timer = setTimeout(() => {
      delay = Math.min(60_000, delay * 2);
      retry();
    }, delay);
  };
  const retry = () => {
    cancel();
    if (stopped || !foreground || hasPending === false) return;
    void retryPendingLogouts(readPushToken).then(() => {
      if (hasPending === false) delay = 5000;
      schedule();
    });
  };
  const stopFailures = failedLogout.subscribe(schedule);
  const stopForeground = onAppStateChange((state) => {
    foreground = state === "active";
    if (foreground) retry();
    else cancel();
  });
  const stopAnswers = onConnectionAnswered(retry);
  retry();
  return () => {
    stopped = true;
    cancel();
    stopFailures();
    stopForeground();
    stopAnswers();
  };
}

export function resetPendingLogoutsForTest(): void {
  deferred = [];
  storage = Promise.resolve();
  hasPending = null;
  retrying = null;
}
