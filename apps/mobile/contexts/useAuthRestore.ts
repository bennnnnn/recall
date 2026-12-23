import { useEffect, type MutableRefObject } from "react";

import { api, type User } from "@/lib/api";
import { accessTokenNeedsRefresh, freshAccessToken, refreshedAccount } from "@/lib/api/client";
import { cachedUserMatchesToken, clearCachedUser, mergeCachedUser, readCachedUser } from "@/lib/auth/cachedUser";
import { CorruptSessionError, getOnboarded, getSessionGeneration, getToken } from "@/lib/auth/session";
import type { SessionEnd } from "@/lib/auth/signOutCleanup";
import { tokenSubject } from "@/lib/auth/tokenSubject";
import { ensureLocale } from "@/lib/i18n";
import { deviceLanguage } from "@/lib/i18n/deviceLanguage";
import { reportCorruptSessionCleared } from "@/lib/sentry";

/**
 * The account a launch read from its stored token: who to clear and which session to end, for a
 * failed launch's Sign out and for a session the server ends before a profile is read. Its id
 * clears that account's reminder state, and, for an account deleted elsewhere, its drafts file,
 * which a plain server end keeps for the account's return (review of #3197).
 */
export type LaunchSession = { userId: string | undefined; accessToken: string | null };
export const NO_LAUNCH_SESSION: LaunchSession = { userId: undefined, accessToken: null };

type Options = {
  hydrationAttempt: number;
  isCurrent: (generation: number) => boolean;
  mountedRef: MutableRefObject<boolean>;
  launchSessionRef: MutableRefObject<LaunchSession>;
  revisionRef: MutableRefObject<number>;
  profileWrites: MutableRefObject<number>;
  setOnboarded: (onboarded: boolean) => void;
  setCurrentToken: (token: string | null) => void;
  setCurrentUser: (user: User) => void;
  setLoading: (loading: boolean) => void;
  setStartupFailed: (failed: boolean) => void;
  endSession: (userId: string | undefined, accessToken: string | null, reason?: SessionEnd) => Promise<void>;
  markRead: () => void;
};

/** The stored access token; `corrupt` when a record is there but is no session. */
async function readStoredSession(): Promise<{ token: string | null; corrupt: boolean }> {
  try {
    return { token: await getToken(), corrupt: false };
  } catch (error) {
    if (error instanceof CorruptSessionError) return { token: null, corrupt: true };
    throw error;
  }
}

/** Restores this launch's account; a retry, sign-out or unmount fences every late read. */
export function useAuthRestore({
  hydrationAttempt, isCurrent, mountedRef, launchSessionRef, revisionRef, profileWrites, setOnboarded,
  setCurrentToken, setCurrentUser, setLoading, setStartupFailed, endSession, markRead,
}: Options) {
  useEffect(() => {
    mountedRef.current = true;
    const generation = getSessionGeneration();
    let cancelled = false;
    const current = () => !cancelled && isCurrent(generation);
    let hasCachedAccount = false;
    launchSessionRef.current = NO_LAUNCH_SESSION;
    void (async () => {
      try {
        const [read, onb, cachedUser] = await Promise.all([
          readStoredSession(), getOnboarded(), readCachedUser(),
        ]);
        if (!current()) return;
        setOnboarded(onb);
        const stored = read.token;
        const cacheIsThisAccount = Boolean(
          stored && cachedUser && cachedUserMatchesToken(cachedUser, stored),
        );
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
          endSession(cachedUser?.id, null, "unreadable").catch(() => {
            console.warn("[auth] could not clear an unreadable sign-in");
          });
          reportCorruptSessionCleared();
          return;
        }
        if (!stored) return;
        // Read to clear this account's local data: its Sign out, or the server ending its session.
        launchSessionRef.current = { userId: tokenSubject(stored) ?? undefined, accessToken: stored };
        if (cachedUser && cacheIsThisAccount) {
          hasCachedAccount = true;
          setCurrentToken(stored);
          setCurrentUser(mergeCachedUser(cachedUser));
          setLoading(false);
        }
        const revision = revisionRef.current;
        const writes = profileWrites.current;
        // An expired token is refreshed first, and the refresh answers with the account.
        const refreshed = accessTokenNeedsRefresh(stored) ? await freshAccessToken(stored) : null;
        if (!current()) return;
        const me = refreshedAccount(refreshed) ?? await api.me(stored);
        // /me may have rotated credentials. Never put the startup token back.
        const currentToken = await getToken();
        if (!current() || !currentToken) return;
        setCurrentToken(currentToken);
        // A refresh callback or the store may already have supplied a newer profile.
        if (revision === revisionRef.current && writes === profileWrites.current) {
          ++revisionRef.current;
          setCurrentUser(me);
          markRead();
        }
      } catch {
        console.warn("[auth] could not validate the stored sign-in");
        // Offline launches retain a cached account. Without one, keep a
        // recoverable startup screen: read/network failures are not logout.
        if (current() && !hasCachedAccount) setStartupFailed(true);
      } finally {
        if (current()) setLoading(false);
      }
    })();
    return () => { cancelled = true; mountedRef.current = false; };
  }, [
    hydrationAttempt, isCurrent, mountedRef, launchSessionRef, revisionRef, profileWrites, setOnboarded,
    setCurrentToken, setCurrentUser, setLoading, setStartupFailed, endSession, markRead,
  ]);
}
