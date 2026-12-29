/**
 * Whether the first tour is due: once for an account, right after it was made. A new account is
 * one that agreed to the AI notice, which signing up records, within the last day and holds no
 * chat, so signing in again on another phone never plays it.
 */
import { useEffect, useState, useSyncExternalStore } from "react";

import { useAuthOptional } from "@/contexts/AuthContext";
import { getCachedChatList, getChatListFetchedAt, subscribeChatList } from "@/features/chat/model/chatListCache";
import { allChatsFromGroups } from "@/features/chat/model/listSections";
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
  const user = useAuthOptional()?.user ?? null;
  const fresh = isNewAccount(user) ? user!.id : null;
  const list = useSyncExternalStore(subscribeChatList, getCachedChatList, getCachedChatList);
  // The server's own list, not one kept from the last launch.
  const noChats = list != null && getChatListFetchedAt() != null && allChatsFromGroups(list).length === 0;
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
