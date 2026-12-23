import { useEffect, useRef, useState, type MutableRefObject } from "react";

import { api, type User } from "@/lib/api";
import { accessTokenNeedsRefresh, freshAccessToken, refreshedAccount } from "@/lib/api/client";
import { cachedUserMatchesToken, clearCachedUser, mergeCachedUser, readCachedUser } from "@/lib/auth/cachedUser";
import { CorruptSessionError, getOnboarded, getSessionGeneration, getToken } from "@/lib/auth/session";
import { tokenSubject } from "@/lib/auth/tokenSubject";
import { ensureLocale } from "@/lib/i18n";
import { deviceLanguage } from "@/lib/i18n/deviceLanguage";
import { reportCorruptSessionCleared } from "@/lib/sentry";

/** The account a failed or slow launch read, for its Sign out: who to clear, which session to end. */
export type LaunchSession = { userId: string | undefined; accessToken: string | null };
export const NO_LAUNCH_SESSION: LaunchSession = { userId: undefined, accessToken: null };

type Options = {
  isCurrent: (generation: number) => boolean;
  mountedRef: MutableRefObject<boolean>;
  launchSessionRef: MutableRefObject<LaunchSession>;
  revisionRef: MutableRefObject<number>;
  setOnboarded: (onboarded: boolean) => void;
  setCurrentToken: (token: string | null) => void;
  setCurrentUser: (user: User) => void;
  setLoading: (loading: boolean) => void;
  setStartupFailed: (failed: boolean) => void;
  endSession: (userId: string | undefined, accessToken: string | null, keepOnboarded?: boolean) => Promise<void>;
  markRead: () => void;
};

/** The stored access token; `corrupt` when a record is there but is no session. */
async function readStoredSession(
  current: () => boolean, setOnboarded: Options["setOnboarded"],
): Promise<{ token: string | null; corrupt: boolean }> {
  try {
    return { token: await getToken(), corrupt: false };
  } catch (error) {
    if (error instanceof CorruptSessionError) return { token: null, corrupt: true };
    // Its Sign out opens sign-in itself: the introduction is read before that shows, so leaving
    // never passes through it on the way (review of #3163).
    const done = await getOnboarded();
    if (current()) setOnboarded(done);
    throw error;
  }
}

/** Restores this launch's account; a retry, sign-out or unmount fences every late read. */
export function useAuthRestore({
  isCurrent, mountedRef, launchSessionRef, revisionRef, setOnboarded,
  setCurrentToken, setCurrentUser, setLoading, setStartupFailed, endSession, markRead,
}: Options) {
  const [hydrationAttempt, setHydrationAttempt] = useState(0);
  const attempt = useRef(0);
  const [sessionRead, setSessionRead] = useState(false);
  /** The check failed without refusing the session (a refusal signs out first): the cache stands. */
  const [launchStands, setLaunchStands] = useState(false);
  useEffect(() => {
    mountedRef.current = true;
    const generation = getSessionGeneration();
    let cancelled = false;
    const current = () => !cancelled && attempt.current === hydrationAttempt && isCurrent(generation);
    let hasCachedAccount = false;
    launchSessionRef.current = NO_LAUNCH_SESSION;
    void (async () => {
      try {
        const read = await readStoredSession(current, setOnboarded);
        if (!current()) return;
        const stored = read.token;
        if (stored) {
          // Sign out only for a session to leave; signed out or corrupt (cleared below), Retry alone.
          setSessionRead(true);
          launchSessionRef.current = { userId: tokenSubject(stored) ?? undefined, accessToken: stored };
        } else {
          // Only the signed-out routes depend on onboarding. They never need a profile.
          const onboarded = await getOnboarded();
          if (!current()) return;
          setOnboarded(onboarded);
          if (!read.corrupt) {
            void clearCachedUser();
            void ensureLocale(deviceLanguage());
            return;
          }
        }
        const cachedUser = await readCachedUser();
        if (!current()) return;
        const cacheIsThisAccount = Boolean(stored && cachedUser && cachedUserMatchesToken(cachedUser, stored));
        if (cachedUser && !cacheIsThisAccount) {
          // Left by another account, or a sign-out whose delete failed. Its
          // language was applied before the first render (lib/launchPrefs.ts).
          void clearCachedUser();
          void ensureLocale(deviceLanguage());
        }
        if (read.corrupt) {
          // No retry can read it (it once left "error, Retry" for good, and the
          // iOS keychain keeps it through a reinstall): clear it with this
          // phone's account data, and open on sign-in. Counted, never described.
          endSession(cachedUser?.id, null, true).catch(() => {
            console.warn("[auth] could not clear an unreadable sign-in");
          });
          reportCorruptSessionCleared();
          return;
        }
        if (!stored) return;
        if (cachedUser && cacheIsThisAccount) {
          hasCachedAccount = true;
          setCurrentToken(stored);
          setCurrentUser(mergeCachedUser(cachedUser));
          setLoading(false);
        }
        const revision = revisionRef.current;
        // An expired token is refreshed first, and the refresh answers with the account.
        const refreshed = accessTokenNeedsRefresh(stored) ? await freshAccessToken(stored) : null;
        if (!current()) return;
        const me = refreshedAccount(refreshed) ?? await api.me(stored);
        if (!current()) return;
        // /me may have rotated credentials. Never put the startup token back.
        const currentToken = await getToken();
        if (!current() || !currentToken) return;
        setCurrentToken(currentToken);
        if (revision === revisionRef.current) {
          setCurrentUser(me);
          markRead();
        }
      } catch {
        console.warn("[auth] could not validate the stored sign-in");
        // Offline or a failed check, a cached account stands. Without one, keep a
        // recoverable startup screen: read/network failures are not logout.
        if (current()) (hasCachedAccount ? setLaunchStands : setStartupFailed)(true);
      } finally {
        if (current()) setLoading(false);
      }
    })();
    return () => { cancelled = true; mountedRef.current = false; };
  }, [
    hydrationAttempt, isCurrent, mountedRef, launchSessionRef, revisionRef, setOnboarded,
    setCurrentToken, setCurrentUser, setLoading, setStartupFailed, endSession, markRead,
  ]);
  // Fence an outstanding read at the tap, before React runs effect cleanups.
  const retryStartup = () => {
    attempt.current = hydrationAttempt + 1;
    setSessionRead(false);
    setStartupFailed(false);
    setLoading(true);
    setHydrationAttempt(hydrationAttempt + 1);
  };
  return { hydrationAttempt, retryStartup, sessionRead, launchStands };
}
