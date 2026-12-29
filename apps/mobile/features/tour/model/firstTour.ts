/**
 * Whether the first tour is due: once for an account, right after it was made. A new account is
 * one that agreed to the AI notice, which signing up records, within the last day and holds no
 * chat, so signing in again on another phone never plays it.
 */
import { useEffect, useState } from "react";

import { useAuthOptional } from "@/contexts/AuthContext";
import { useNoChatsYet } from "@/features/chat/model/firstRun";
import type { User } from "@/lib/api";
import { createFilePref } from "@/lib/storage/filePrefs";

const NEW_FOR_MS = 24 * 60 * 60 * 1000;

/** The accounts on this phone that have had their tour. */
const toured = createFilePref<readonly string[]>(
  "recall.first-tour.txt",
  (raw) => (raw ? raw.split(",") : []),
  (ids) => ids.join(","),
);

export function isNewAccount(user: User | null, now: number = Date.now()): boolean {
  const joined = Date.parse(user?.ai_data_consent_at ?? "");
  // Either way: a phone's clock may run behind the server's.
  return Math.abs(now - joined) < NEW_FOR_MS;
}

export async function markToured(id: string): Promise<void> {
  const ids = await toured.get();
  if (!ids.includes(id)) await toured.set([...ids, id]);
}

/** The new account whose tour is due, or null; null until what it needs has been read. */
export function useFirstTourDue(): string | null {
  const auth = useAuthOptional();
  const user = auth?.user ?? null;
  // The profile kept on the phone does not say how the account signed in: until the server has
  // answered, the name page may still be due, and it comes first.
  const fresh = auth?.profileValidated && isNewAccount(user) ? user!.id : null;
  const noChats = useNoChatsYet();
  const [untoured, setUntoured] = useState<string | null>(null);
  useEffect(() => {
    if (!fresh) return;
    let live = true;
    void toured.get().then((ids) => {
      if (live) setUntoured(ids.includes(fresh) ? null : fresh);
    });
    return () => {
      live = false;
    };
  }, [fresh]);
  return noChats && untoured === fresh ? fresh : null;
}

/** For tests: a fresh install. */
export const resetTouredForTest = () => toured.set([]);
