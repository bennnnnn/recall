import { useEffect, type MutableRefObject, type SetStateAction } from "react";

import { setTokenRefreshHandler, type User } from "@/lib/api";

type Options = {
  mountedRef: MutableRefObject<boolean>;
  userRef: MutableRefObject<User | null>;
  /** Advances when a read, an edit or a merge replaces the displayed profile. */
  revisionRef: MutableRefObject<number>;
  savesWaitingRef: MutableRefObject<number>;
  setCurrentToken: (token: string) => void;
  setCurrentUser: (value: SetStateAction<User | null>) => void;
  markRead: () => void;
};

/**
 * Always take the session's rotated credentials. Skip its profile if a save was pending or
 * another profile landed in the meantime. This revision is separate from the edit counter
 * so a subscription sync that needed these credentials can still publish its answer later.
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
        markRead();
        setCurrentUser((previous) => previous ? { ...previous, ...refreshedUser } : refreshedUser);
      }
    }, () => (savesWaitingRef.current > 0 ? -1 : revisionRef.current));
    return () => setTokenRefreshHandler(null);
  }, [mountedRef, userRef, revisionRef, savesWaitingRef, setCurrentToken, setCurrentUser, markRead]);
}
