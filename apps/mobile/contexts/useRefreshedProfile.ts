import { useEffect, type MutableRefObject, type SetStateAction } from "react";

import { setTokenRefreshHandler, type User } from "@/lib/api";

type Options = {
  mountedRef: MutableRefObject<boolean>;
  userRef: MutableRefObject<User | null>;
  /** Moved by every change to the user (an edit, a re-read, the store's plan): the latest wins. */
  revisionRef: MutableRefObject<number>;
  savesWaitingRef: MutableRefObject<number>;
  setCurrentToken: (token: string) => void;
  setCurrentUser: (value: SetStateAction<User | null>) => void;
  markRead: () => void;
};

/**
 * A refreshed token, and the account the refresh answered with. The account is taken only when no
 * save waited while the refresh was out and nothing changed the user since it began: its profile
 * was read before them, and used to put an edited setting back.
 */
export function useRefreshedProfile({
  mountedRef, userRef, revisionRef, savesWaitingRef, setCurrentToken, setCurrentUser, markRead,
}: Options): void {
  useEffect(() => {
    setTokenRefreshHandler((accessToken, refreshedUser, began) => {
      if (!mountedRef.current) return;
      // The transport only emits after a current-generation secure write.
      // Ignore an impossible identity mismatch rather than merge accounts.
      if (userRef.current && refreshedUser && userRef.current.id !== refreshedUser.id) return;
      setCurrentToken(accessToken);
      // Begun or answered while a save waited, or before a change since (-1: begun during a save).
      if (refreshedUser && savesWaitingRef.current === 0 && (began ?? revisionRef.current) === revisionRef.current) {
        ++revisionRef.current;
        markRead();
        setCurrentUser((previous) => previous ? { ...previous, ...refreshedUser } : refreshedUser);
      }
    }, () => (savesWaitingRef.current > 0 ? -1 : revisionRef.current));
    return () => setTokenRefreshHandler(null);
  }, [mountedRef, userRef, revisionRef, savesWaitingRef, setCurrentToken, setCurrentUser, markRead]);
}
