import { useRef, useState, useSyncExternalStore } from "react";

import {
  allArchivedListed,
  fetchChatList,
  fetchMoreArchivedChats,
  getCachedChatList,
  joinedNewestFirst,
  subscribeChatList,
  type ChatListPaging,
} from "@/features/chat/model/chatListCache";
import type { Chat } from "@/lib/api";
import { requireTokenSession } from "@/lib/auth/session";
import { reportFailure } from "@/lib/sentry";

const sessionChanged = (error: unknown) => error instanceof Error && error.name === "SessionChangedError";

/** The archived chats past the first page, read as the list's end is reached. */
export function useArchivedPages(token: string | null, addItems: (next: (rows: Chat[]) => Chat[]) => void) {
  const [paging, setPaging] = useState<ChatListPaging>("idle");
  // The list read again (back online) can hold every chat left: a page that failed is not missing.
  const complete = useSyncExternalStore(subscribeChatList, allArchivedListed);
  if (complete && paging === "failed") setPaging("idle");
  // What the last list read said, kept through a drop (an unarchive): whole, nothing is left to miss.
  const [whole, setWhole] = useState(false);
  if (complete !== undefined && complete !== whole) setWhole(complete);
  const reading = useRef(false);

  const loadMore = async () => {
    if (!token || reading.current) return;
    reading.current = true;
    if (paging === "failed") setPaging("loading"); // Retry answers at once; else a page has to be left
    let added = false;
    // As the drawer's list takes a page: an old chat archived since is further down (`joinedNewestFirst`).
    const add = (archived: Chat[]) =>
      addItems((rows) => {
        const shown = new Set(rows.map((row) => row.id));
        const more = archived.filter((chat) => !shown.has(chat.id));
        added ||= more.length > 0;
        return joinedNewestFirst(rows, more);
      });
    try {
      // Rows come from the cached list as it is now, never from what a read answered: an
      // unarchive or a delete can end as the read lands, and its chat would come back.
      while (!added) {
        requireTokenSession(token); // signed out: a dead token's reads would fail at once, for ever
        const list = getCachedChatList();
        if (list) {
          add(list.archived ?? []);
          if (added || !list.archived_next_cursor) break;
          setPaging("loading");
          await fetchMoreArchivedChats(token);
          continue;
        }
        // An unarchive drops the list, and with it where the next page starts. The first page read
        // again reaches further: with 51 chats, one unarchived, it is the whole list. Another
        // unarchive under this read drops it too: read once more.
        const { error } = await fetchChatList(token);
        if (error && !sessionChanged(error)) throw error;
      }
      setPaging("idle");
    } catch (error) {
      if (!sessionChanged(error)) reportFailure("chat_page", error);
      setPaging(whole || sessionChanged(error) ? "idle" : "failed"); // whole: nothing is missing
    } finally {
      reading.current = false;
    }
  };
  return { paging, loadMore };
}
